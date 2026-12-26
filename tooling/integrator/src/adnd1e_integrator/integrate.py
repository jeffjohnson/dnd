"""Transactional integration of Approved bundles into canonical state.

Implements the sixteen-step sequence in `agents/integrator/INSTRUCTIONS.md`
under "Transactional integration". The whole batch succeeds or canonical state
is restored byte-for-byte; there is no partial application.

Preconditions are checked before the snapshot is taken, so a bundle that fails
verification never reaches a write at all.
"""

from __future__ import annotations

import datetime as _dt
import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import TOOL_NAME, __version__
from .bundles import Bundle
from .canonical import EDGE_COLUMNS, CanonicalGraph, CanonicalPaths, Registry, read_csv_rows
from .checksums import checksum_file
from .derive import apply_derived_polarity, load_role_profile, rebuild_nodes
from .invariants import assertion_key, approved_prefixes, check, check_derived_state
from .vocabulary import load_vocabulary
from .migration import (
    MODEL_V2, MODEL_V3, MigrationError, MigrationPlan, check_baselines,
    check_before_images, check_declared_counts, check_normalization_labels,
    LABEL_ENDPOINTS,
    check_incident_sets, check_merge_incident_sets, check_merge_registry,
    check_registry_targets, merge_locator_observations, read_plan)
from .operations import EdgeUpdate, NodeRegistration, Operations, OperationError, read_operations
from .snapshot import Transaction


class IntegrationError(RuntimeError):
    """Raised when a batch must not be applied. Triggers rollback."""


@dataclass
class Precondition:
    name: str
    passed: bool
    detail: str
    blocking: bool = True

    def as_dict(self) -> dict:
        return {"check": self.name, "result": "pass" if self.passed else "fail",
                "blocking": self.blocking, "detail": self.detail}


@dataclass
class BundleVerification:
    bundle: Bundle
    checks: list[Precondition] = field(default_factory=list)
    rows: list[dict[str, str]] = field(default_factory=list)
    declared_rows: int | None = None
    operations: Operations = field(default_factory=Operations)
    plan: MigrationPlan | None = None

    @property
    def blocking_failures(self) -> list[Precondition]:
        return [c for c in self.checks if not c.passed and c.blocking]

    @property
    def advisories(self) -> list[Precondition]:
        return [c for c in self.checks if not c.passed and not c.blocking]


def verify_bundle(bundle: Bundle, root: Path) -> BundleVerification:
    """Steps 1 and 2: approval, checksums, schema version, component integrity."""
    verification = BundleVerification(bundle=bundle)
    add = verification.checks.append

    review = bundle.review or yaml.safe_load(bundle.review_path.read_text(encoding="utf-8"))
    bundle.review = review

    # -- approval ------------------------------------------------------------
    disposition = review.get("overall_disposition")
    add(Precondition(
        "review disposition is approved",
        disposition == "approved",
        f"overall_disposition={disposition!r}"))
    # `overall_disposition` alone is not the approval. A Review carries its
    # lifecycle state in `status`, and the two must agree: a document still
    # `proposed`, or withdrawn to `revision_required`, has not approved anything
    # no matter what disposition its body reports.
    add(Precondition(
        "review status is approved and agrees with the disposition",
        review.get("status") == "approved" == disposition,
        f"status={review.get('status')!r} overall_disposition={disposition!r}"))
    add(Precondition(
        "review is approval-ready",
        bool(review.get("approval_ready")),
        f"approval_ready={review.get('approval_ready')!r}"))
    add(Precondition(
        "review reports no unresolved architectural escalation",
        not review.get("architectural_escalations"),
        f"{len(review.get('architectural_escalations') or [])} open escalation(s)"))
    add(Precondition(
        "review approved no heuristic or unset polarity",
        not (review.get("reviewer_checklist") or {}).get("heuristic_or_unset_approved"),
        "invariant 16"))

    handoff = review.get("handoff") or (bundle.manifest.get("handoff") if bundle.manifest else None)
    if handoff:
        add(Precondition(
            "handoff routes to integrator and is ready",
            handoff.get("next_role") == "integrator" and handoff.get("readiness") == "ready",
            f"next_role={handoff.get('next_role')!r} readiness={handoff.get('readiness')!r}"))
        add(Precondition(
            "handoff names no blocking id",
            not handoff.get("blocking_ids"),
            f"blocking_ids={handoff.get('blocking_ids')!r}"))
    else:
        add(Precondition(
            "handoff block present", False,
            "legacy artifact predating WORK_QUEUES 1.0; routing inferred from the "
            "approved disposition", blocking=False))

    # -- component checksums -------------------------------------------------
    if bundle.manifest_path is not None:
        manifest = bundle.manifest
        add(Precondition(
            "manifest declares approves.review_id and gup_id",
            bool((manifest.get("approves") or {}).get("review_id")
                 and (manifest.get("approves") or {}).get("gup_id")),
            "approved-bundle.schema.json required fields"))

        approves = manifest.get("approves") or {}
        expected_review = approves.get("review_checksum")
        actual_review = checksum_file(bundle.review_path)
        add(Precondition(
            "declared review checksum matches the Review on disk",
            expected_review == actual_review,
            f"declared={expected_review} actual={actual_review}"))

        for component in manifest.get("components", []):
            path = root / component["path"]
            add(Precondition(
                f"component checksum matches: {component['path']}",
                path.exists() and checksum_file(path) == component["checksum"],
                f"declared={component['checksum']} "
                f"actual={checksum_file(path) if path.exists() else 'MISSING'}"))
            if component.get("kind") == "edges" and "rows" in component:
                verification.declared_rows = component["rows"]
    else:
        add(Precondition(
            "Approved manifest present", False,
            "legacy bundle without a manifest; components grouped under "
            "WORK_QUEUES legacy rule 6", blocking=False))

    # -- the Review's own pinned upstream inputs -----------------------------
    reviewed = review.get("reviewed_gup") or {}
    for label, key, path_key in (
        ("GUP YAML", "checksum", "path"),
        ("GUP edge CSV", "edge_csv_checksum", "edge_csv_path"),
    ):
        declared, rel = reviewed.get(key), reviewed.get(path_key)
        if not declared or not rel:
            continue
        path = root / rel
        actual = checksum_file(path) if path.exists() else "MISSING"
        add(Precondition(
            f"review-pinned {label} still matches on disk",
            actual == declared,
            f"{rel}: declared={declared} actual={actual}"))

    gur = (review.get("input_provenance") or {}).get("gur") or {}
    if gur.get("path") and gur.get("expected_checksum"):
        path = root / gur["path"]
        actual = checksum_file(path) if path.exists() else "MISSING"
        add(Precondition(
            "review-pinned GUR still matches on disk",
            actual == gur["expected_checksum"],
            f"{gur['path']}: declared={gur['expected_checksum']} actual={actual}",
            # An upstream interpretive artifact edited after publication is an
            # append-only violation owned by its author. It cannot be repaired
            # during integration, and it is only load-bearing for rows this
            # bundle actually contributes -- so it is reported, not blocking.
            blocking=False))

    # -- schema version ------------------------------------------------------
    add(Precondition(
        "artifact schema_version is 1.0",
        str(review.get("schema_version")) == "1.0",
        f"schema_version={review.get('schema_version')!r}"))

    if bundle.is_direct_migration:
        _verify_direct_migration(bundle, root, verification, review, add)
        return verification

    # -- edge component ------------------------------------------------------
    rows = read_csv_rows(bundle.edges_path)
    verification.rows = rows
    header = list(rows[0].keys()) if rows else _header_of(bundle.edges_path)
    add(Precondition(
        "edge CSV header matches the production columns",
        header == EDGE_COLUMNS,
        f"{len(header)} columns"))

    if verification.declared_rows is not None:
        add(Precondition(
            "declared row count matches the CSV",
            verification.declared_rows == len(rows),
            f"declared={verification.declared_rows} actual={len(rows)}"))

    summary = review.get("summary") or {}
    if "approved" in summary:
        expected = summary["approved"] + summary.get("approved_with_revision", 0)
        add(Precondition(
            "review approved-row count matches the CSV",
            expected == len(rows),
            f"review approved {expected} row(s), CSV carries {len(rows)}"))

    checklist = review.get("reviewer_checklist") or {}
    for label, key in (("canonical", "canonical_files_modified"), ("GUP", "gup_files_modified")):
        if key in checklist:
            add(Precondition(
                f"reviewer did not modify {label} files",
                checklist[key] is False,
                f"{key}={checklist[key]!r}"))

    # -- operation index -----------------------------------------------------
    try:
        verification.operations = read_operations(bundle.manifest, review, len(rows))
        add(Precondition(
            "operation index classifies every CSV row exactly once",
            True,
            str(verification.operations.summary())))
    except (OperationError, KeyError) as error:
        add(Precondition("operation index classifies every CSV row exactly once",
                         False, str(error)))
        return verification

    for note in verification.operations.inferred:
        add(Precondition("operation classification is declared, not inferred",
                         False, note, blocking=False))

    # A node this batch must register may only be referenced by a row the manifest
    # marked pending; an ordinary addition that needs a new node is misclassified.
    registered = {r.node_id for r in verification.operations.registrations}
    if registered:
        for csv_row in verification.operations.additions:
            row = rows[csv_row - 1]
            needed = registered & {row["source_id"], row["target_id"]}
            if needed:
                add(Precondition(
                    f"addition at CSV row {csv_row} does not depend on an unregistered node",
                    False,
                    f"row references {sorted(needed)}, which this batch registers; it "
                    "belongs in pending_additions"))

    return verification


def _unresolved_endpoints(
    verifications: list[BundleVerification], approved: set[str],
) -> list[tuple[BundleVerification, Precondition]]:
    """Invariant 1 across the whole batch, before the snapshot is taken.

    The applier checks this too, but only mid-transaction and only one endpoint
    at a time: it aborts on the first, so a bundle short of several approved
    identities returns to its author across as many round trips. Reporting the
    whole set up front makes the remediation a single pass.

    Registrations are unioned across every bundle in the batch, because a batch
    may legitimately have one bundle register an identity another references --
    which is why this cannot be a per-bundle precondition.

    Constitution 3.2: the registry, not the graph, is the list of approved node
    IDs, and it is deliberately a superset, so an approved identity sitting at
    degree 0 is still a legal endpoint.
    """
    available = set(approved)
    for verification in verifications:
        available |= {r.node_id for r in verification.operations.registrations}
        if verification.plan is not None:
            available |= {a.node_id for a in verification.plan.additions}
            available |= {r.canonical_id for r in verification.plan.replacements}

    failures = []
    for verification in verifications:
        unresolved: dict[str, list[int]] = {}
        for csv_row, row in enumerate(verification.rows, start=1):
            for side in ("source_id", "target_id"):
                if row[side] and row[side] not in available:
                    unresolved.setdefault(row[side], []).append(csv_row)
        if unresolved:
            listed = "; ".join(
                f"{node_id} (row{'s' if len(r) > 1 else ''} {', '.join(map(str, r))})"
                for node_id, r in sorted(unresolved.items()))
            failures.append((verification, Precondition(
                "every edge endpoint is an approved node or registered by this batch",
                False,
                f"{len(unresolved)} unresolved endpoint id(s): {listed}")))
    return failures


def _apply_migration(graph: CanonicalGraph, registry: Registry,
                     verification: BundleVerification, batch: "Batch",
                     integration_id: str, prefixes) -> None:
    """Execute one `decision_migration_v1` plan in the order DEC-2026-0035 fixes.

    Registry first, then repoints, then removals in *descending* baseline line
    order -- removing a row shifts every later physical locator, so taking the
    highest line first keeps the remaining ones addressing what they were
    measured against. Every operation was already matched against its full
    before-image in `verify_bundle`; the re-checks here are the compare-and-swap
    that makes a mid-batch surprise abort rather than corrupt.
    """
    plan = verification.plan
    bundle_id = verification.bundle.bundle_id

    for addition in plan.additions:
        if addition.node_id in registry.ids:
            raise IntegrationError(
                f"{bundle_id}: node {addition.node_id} is already registered (invariant 4)")
        if addition.node_id[: addition.node_id.find("_") + 1] not in prefixes:
            raise IntegrationError(
                f"{bundle_id}: node {addition.node_id} does not use an approved "
                "prefix (invariant 3)")
        registry.add({"id": addition.node_id, "label": addition.label,
                      "kind": addition.kind, "degree": "0", "roles": ""})
        batch.registrations.append({
            "id": addition.node_id, "label": addition.label, "kind": addition.kind,
            "basis": "decision_migration", "authority": addition.authority,
            # A migration registers an approved identity on a Decision's
            # authority, not because a row in this batch needs it as an
            # endpoint, so nothing depends on it at registration time.
            "edges_depending_on_it": [],
            "bundle_id": bundle_id, "review_id": verification.bundle.review_id,
            "integration_id": integration_id,
        })

    for merge in plan.merges:
        # v2: N retired registry rows become exactly one canonical row. The
        # survivor must be absent and every retired identity present with the
        # declared label -- the advisory registry_csv_row is deliberately not
        # consulted here (DEC-2026-0038 makes it informational).
        if merge.canonical_id in registry.ids:
            raise IntegrationError(
                f"{bundle_id}: merge target {merge.canonical_id} is already registered; "
                "a v2 merge consolidates into a previously absent identity (invariant 4)")
        if merge.canonical_id[: merge.canonical_id.find("_") + 1] not in prefixes:
            raise IntegrationError(
                f"{bundle_id}: merge target {merge.canonical_id} does not use an approved "
                "prefix (invariant 3)")
        for retired in merge.retired:
            current = next((r for r in registry.rows
                            if r.values["id"] == retired.node_id), None)
            if current is None:
                raise IntegrationError(
                    f"{bundle_id}: retired ID {retired.node_id} is not in the registry; "
                    "there is no identity to merge")
            if current.values["label"] != retired.label:
                raise IntegrationError(
                    f"{bundle_id}: retired ID {retired.node_id} is labelled "
                    f"{current.values['label']!r} but the plan declares {retired.label!r}; "
                    "a label mismatch is never advisory")
        registry.rows = [r for r in registry.rows
                         if r.values["id"] not in {x.node_id for x in merge.retired}]
        registry.add({"id": merge.canonical_id, "label": merge.canonical_label,
                      "kind": merge.kind, "degree": "0", "roles": ""})
        batch.node_merges.append({
            "canonical_id": merge.canonical_id,
            "canonical_label": merge.canonical_label,
            "kind": merge.kind,
            "authority": merge.authority,
            "retired": [{"id": r.node_id, "label": r.label,
                         "advisory_registry_csv_row": r.registry_csv_row}
                        for r in merge.retired],
            "incident_rows": list(merge.incident_rows),
            "bundle_id": bundle_id, "integration_id": integration_id,
        })

    for replacement in plan.replacements:
        if replacement.retired_id not in registry.ids:
            raise IntegrationError(
                f"{bundle_id}: {replacement.retired_id} is not registered; there is no "
                "identity to retire")
        if replacement.canonical_id in registry.ids:
            raise IntegrationError(
                f"{bundle_id}: {replacement.canonical_id} is already registered; the "
                "replacement would duplicate an approved identity (invariant 4)")
        registry.replace(replacement.retired_id, {
            "id": replacement.canonical_id, "label": replacement.canonical_label,
            "kind": replacement.kind, "degree": "0", "roles": ""})
        batch.node_replacements.append({
            "retired_id": replacement.retired_id, "retired_label": replacement.retired_label,
            "canonical_id": replacement.canonical_id,
            "canonical_label": replacement.canonical_label,
            "authority": replacement.authority,
            "incident_rows": list(replacement.incident_rows),
            "bundle_id": bundle_id, "integration_id": integration_id,
        })

    for repoint in plan.repoints:
        edge = graph.edges[repoint.canonical_index]
        differing = [c for c in EDGE_COLUMNS if edge.get(c, "") != repoint.before[c]]
        if differing:
            raise IntegrationError(
                f"{bundle_id}: canonical row {repoint.canonical_row} no longer matches its "
                f"before-image on {differing}; rolling back")
        for field_name, delta in repoint.changes.items():
            edge[field_name] = delta["to"]
        batch.repoints.append({
            "canonical_row": repoint.canonical_row,
            "authority": repoint.authority,
            "changes": {f: dict(d) for f, d in repoint.changes.items()},
            "assertion": f"{edge['source_id']} {edge['edge_type']} {edge['target_id']}",
            "bundle_id": bundle_id, "integration_id": integration_id,
        })

    for normalization in plan.normalizations:
        edge = graph.edges[normalization.canonical_index]
        differing = [c for c in EDGE_COLUMNS if edge.get(c, "") != normalization.before[c]]
        if differing:
            raise IntegrationError(
                f"{bundle_id}: canonical row {normalization.canonical_row} no longer matches "
                f"its before-image on {differing}; rolling back")
        for field_name, delta in normalization.changes.items():
            edge[field_name] = delta["to"]
        batch.normalizations.append({
            "canonical_row": normalization.canonical_row,
            "authority": normalization.authority,
            "changes": {f: dict(d) for f, d in normalization.changes.items()},
            "endpoints": {f: normalization.before[LABEL_ENDPOINTS[f]]
                          for f in normalization.changes},
            "assertion": f"{edge['source_id']} {edge['edge_type']} {edge['target_id']}",
            "bundle_id": bundle_id, "integration_id": integration_id,
        })

    for removal in sorted(plan.removals, key=lambda r: r.canonical_row, reverse=True):
        edge = graph.edges[removal.canonical_index]
        differing = [c for c in EDGE_COLUMNS if edge.get(c, "") != removal.before[c]]
        if differing:
            raise IntegrationError(
                f"{bundle_id}: canonical row {removal.canonical_row} no longer matches its "
                f"before-image on {differing}; rolling back")
        graph.edges.pop(removal.canonical_index)
        batch.removals.append({
            "canonical_row": removal.canonical_row,
            "authority": removal.authority,
            "assertion": f"{removal.before['source_id']} {removal.before['edge_type']} "
                         f"{removal.before['target_id']}",
            "citation": f"{removal.before['book']} p{removal.before['page'] or '-'} / "
                        f"{removal.before['section']}",
            "bundle_id": bundle_id, "integration_id": integration_id,
        })

    for merge in plan.merges:
        if not merge.require_no_remaining:
            continue
        for retired in merge.retired:
            if retired.node_id in registry.ids:
                raise IntegrationError(
                    f"{bundle_id}: retired ID {retired.node_id} is still in the registry "
                    "after its merge")
            surviving = [
                i + 2 for i, edge in enumerate(graph.edges)
                if retired.node_id in (edge.get("source_id"), edge.get("target_id"))
            ]
            if surviving:
                raise IntegrationError(
                    f"{bundle_id}: retired ID {retired.node_id} still appears as an endpoint "
                    f"on canonical row(s) {surviving}; the merge incident set was incomplete")

    # Nothing may survive that still names a retired identity -- not in the
    # registry, not as an endpoint. This is the check that turns an incomplete
    # incident set into a rollback instead of a dangling reference.
    for replacement in plan.replacements:
        if not replacement.require_no_remaining:
            continue
        if replacement.retired_id in registry.ids:
            raise IntegrationError(
                f"{bundle_id}: retired ID {replacement.retired_id} is still in the registry")
        surviving = [
            i + 2 for i, edge in enumerate(graph.edges)
            if replacement.retired_id in (edge.get("source_id"), edge.get("target_id"))
        ]
        if surviving:
            raise IntegrationError(
                f"{bundle_id}: retired ID {replacement.retired_id} still appears as an "
                f"endpoint on canonical row(s) {surviving}; the incident set was incomplete")


def _verify_direct_migration(bundle: Bundle, root: Path, verification: BundleVerification,
                             review: dict, add) -> None:
    """Preconditions for `decision_migration_v1` (WORK_QUEUES 1.8 rules 33, 34).

    All of these run before the snapshot, so a plan that fails any of them never
    reaches a write. The operation plan is read only from the checksummed GUP
    component -- never from the manifest, which is provenance and routing
    metadata rather than a second plan that could quietly widen the first.
    """
    manifest = bundle.manifest or {}

    add(Precondition(
        "direct migration declares artifact_kind decision_migration",
        manifest.get("artifact_kind") == "decision_migration",
        f"artifact_kind={manifest.get('artifact_kind')!r}"))

    add(Precondition(
        "direct migration carries no edge CSV",
        bundle.edges_path is None,
        "an edge CSV is forbidden in this bundle shape"))

    components = manifest.get("components") or []
    migration_components = [c for c in components if c.get("kind") == "decision_migration"]
    validation_components = [c for c in components if c.get("kind") == "validation"]
    # Exactly two, and nothing else. Counting only the two required kinds let a
    # third component ride along unexamined: every component is checksummed, so
    # an extra one is well-formed by construction and would otherwise be silent.
    add(Precondition(
        "direct migration names exactly one migration and one validation component",
        len(components) == 2 and len(migration_components) == 1
        and len(validation_components) == 1,
        f"{len(components)} component(s), kinds="
        f"{sorted(str(c.get('kind')) for c in components)}"))

    approves = manifest.get("approves") or {}
    add(Precondition(
        "direct migration pins both approval checksums",
        bool(approves.get("gup_checksum") and approves.get("review_checksum")),
        "approves.gup_checksum and approves.review_checksum are mandatory for this model"))

    if len(migration_components) != 1:
        return

    component = migration_components[0]
    plan_path = root / component["path"]
    actual = checksum_file(plan_path) if plan_path.exists() else "MISSING"

    # The manifest may not name a plan other than the one the Review approved.
    add(Precondition(
        "migration component is the GUP the Review approved",
        component["path"] == (review.get("reviewed_gup") or {}).get("path")
        and actual == approves.get("gup_checksum"),
        f"component={component['path']} "
        f"reviewed={(review.get('reviewed_gup') or {}).get('path')} "
        f"approves.gup_checksum={approves.get('gup_checksum')} actual={actual}"))

    if not plan_path.exists():
        add(Precondition("migration plan is readable", False, f"{component['path']} is missing"))
        return

    try:
        plan = read_plan(yaml.safe_load(plan_path.read_text(encoding="utf-8")))
    except (MigrationError, KeyError, TypeError, ValueError) as error:
        add(Precondition("migration plan is a well-formed decision_migration_v1 operation set",
                         False, str(error)))
        return
    verification.plan = plan
    add(Precondition("migration plan is a well-formed decision_migration_v1 operation set",
                     True, str(plan.summary())))

    # -- authority Decisions -------------------------------------------------
    declared_decisions = {d["id"]: d for d in manifest.get("authority_decisions") or []}
    add(Precondition(
        "manifest names exactly the plan's authority Decisions",
        set(declared_decisions) == set(plan.authority),
        f"manifest={sorted(declared_decisions)} plan={sorted(plan.authority)}"))
    provenance = {entry["id"]: entry for entry in plan_provenance_decisions(plan_path)}
    # The manifest pins its own copy of each Decision checksum. Verifying only
    # the plan's copy left that one unchecked, so a forged manifest checksum
    # passed while the bundle still looked internally consistent. Chain it:
    # manifest agrees with the reviewed plan, and the plan agrees with disk.
    for decision_id, declared in sorted(declared_decisions.items()):
        pinned = provenance.get(decision_id)
        add(Precondition(
            f"manifest authority Decision checksum matches the reviewed plan: {decision_id}",
            pinned is not None and declared.get("checksum") == pinned.get("checksum"),
            f"manifest={declared.get('checksum')} "
            f"plan={(pinned or {}).get('checksum', 'ABSENT')}"))
    for entry in provenance.values():
        path = root / entry["path"]
        actual_decision = checksum_file(path) if path.exists() else "MISSING"
        add(Precondition(
            f"authority Decision matches on disk: {entry['id']}",
            actual_decision == entry["checksum"],
            f"declared={entry['checksum']} actual={actual_decision}"))

    # -- baselines, before-images, incident sets -----------------------------
    edges_path = root / plan.canonical_source
    registry_path = root / plan.registry_source
    if not edges_path.exists() or not registry_path.exists():
        add(Precondition("migration baselines exist", False,
                         f"{plan.canonical_source} / {plan.registry_source}"))
        return

    graph_rows = read_csv_rows(edges_path)
    registry = Registry.load(registry_path)
    problems = check_baselines(
        plan, checksum_file(edges_path), len(graph_rows),
        checksum_file(registry_path), len(registry.rows))
    add(Precondition("migration baselines match the pinned canonical and registry state",
                     not problems, "; ".join(problems) or "both baselines current"))

    problems = check_before_images(plan, graph_rows)
    add(Precondition("every enumerated before-image matches canonical exactly",
                     not problems, "; ".join(problems) or
                     f"{len(plan.repoints)} repoint(s), "
                     f"{len(plan.normalizations)} normalization(s), "
                     f"{len(plan.removals)} removal(s)"))

    if plan.model == MODEL_V3:
        # DEC-2026-0050 acceptance test 6. The replacement half reuses the v1
        # incident-set rule; what is new is that a filled label is looked up, not
        # authored, and that the plan's own counts must agree with what it
        # carries.
        problems = check_normalization_labels(plan, registry.rows)
        add(Precondition("every normalized label is the endpoint's current registry label",
                         not problems, "; ".join(problems) or
                         f"{sum(len(n.changes) for n in plan.normalizations)} label field(s)"))

        problems = check_declared_counts(plan, _plan_document(plan_path).get("counts") or {})
        add(Precondition("the plan's declared counts match the operations it carries",
                         not problems, "; ".join(problems) or "counts agree"))

    if plan.model == MODEL_V2:
        problems = check_merge_incident_sets(plan, graph_rows)
        add(Precondition("each merge enumerates its complete incident row set",
                         not problems, "; ".join(problems) or
                         f"{len(plan.merges)} merge(s), "
                         f"{sum(len(m.incident_rows) for m in plan.merges)} incident row(s)"))

        problems = check_merge_registry(plan, registry.rows)
        add(Precondition("every retired identity exists and no survivor identity does",
                         not problems, "; ".join(problems) or
                         f"{sum(len(m.retired) for m in plan.merges)} retired identity(ies)"))

        for observation in merge_locator_observations(plan, registry.rows):
            # DEC-2026-0038 makes a moved advisory locator informational. It is
            # recorded rather than dropped, and never blocking.
            add(Precondition("advisory registry_csv_row still points at its row",
                             False, observation, blocking=False))
    else:
        problems = check_incident_sets(plan, graph_rows)
        add(Precondition("each replacement enumerates its complete incident row set",
                         not problems, "; ".join(problems) or
                         f"{len(plan.replacements)} replacement(s)"))

        problems = check_registry_targets(plan, registry.ids)
        add(Precondition("registry additions are absent and retired IDs are present",
                         not problems, "; ".join(problems) or "registry targets consistent"))

    # -- the Reviewer's own count of what it approved ------------------------
    summary = review.get("summary") or {}
    if "operations_reviewed" in summary:
        planned = plan.operation_count
        add(Precondition(
            "review operation count matches the plan",
            summary["operations_reviewed"] == planned,
            f"review approved {summary['operations_reviewed']}, plan carries {planned}"))


def _plan_document(plan_path: Path) -> dict:
    """The raw reviewed plan, for fields the parsed plan deliberately drops."""
    return yaml.safe_load(plan_path.read_text(encoding="utf-8")) or {}


def plan_provenance_decisions(plan_path: Path) -> list[dict]:
    """The Decision inputs the plan itself pinned, with their checksums."""
    document = yaml.safe_load(plan_path.read_text(encoding="utf-8")) or {}
    return (document.get("provenance") or {}).get("decision_inputs") or []


def _apply_update(
    graph: CanonicalGraph,
    verification: BundleVerification,
    update: EdgeUpdate,
    existing_keys: dict,
    batch: "Batch",
    integration_id: str,
    ruleset_id: str | None = None,
) -> None:
    """Compare-and-swap one canonical row. Any surprise aborts the whole batch."""
    bundle_id = verification.bundle.bundle_id
    if not 0 <= update.canonical_index < len(graph.edges):
        raise IntegrationError(
            f"{bundle_id}: update {update.ref} names canonical line "
            f"{update.canonical_line}, which is outside the {len(graph.edges)}-row file")

    current = graph.edges[update.canonical_index]
    patch = {c: verification.rows[update.csv_row - 1].get(c, "") for c in EDGE_COLUMNS}

    # Identity check. The line number alone could point at a neighbour, so the
    # endpoints must agree before anything is rewritten.
    #
    # An update may legitimately repoint or reverse an edge, and then the patch
    # row's endpoints are the *new* ones. What the canonical row must match is
    # the endpoint the manifest declares it currently holds: the `canonical`
    # side of the change where one is declared, the patch value otherwise. A
    # mistaken line number is still caught, because an undeclared endpoint has
    # to match the patch exactly and a declared one has to match its stated
    # precondition.
    expected_endpoints = tuple(
        update.changes[c]["canonical"] if c in update.changes else patch[c]
        for c in ("source_id", "target_id"))
    if (current["source_id"], current["target_id"]) != expected_endpoints:
        raise IntegrationError(
            f"{bundle_id}: update {update.ref} targets canonical line "
            f"{update.canonical_line} "
            f"({current['source_id']} -> {current['target_id']}) but the manifest expects "
            f"{expected_endpoints[0]} -> {expected_endpoints[1]}")

    # Declared preconditions: every changed field must still hold its expected
    # canonical value, or the row moved under the Reviewer's feet.
    stale = {f: {"expected": c["canonical"], "actual": current[f]}
             for f, c in update.changes.items() if current[f] != c["canonical"]}
    if stale:
        raise IntegrationError(
            f"{bundle_id}: update {update.ref} failed its compare-and-swap on canonical "
            f"line {update.canonical_line}: {stale}")

    # The patch row must equal the canonical row with exactly the declared
    # changes applied — nothing else may ride along in the CSV.
    expected = dict(current)
    expected.update({f: c["patch"] for f, c in update.changes.items()})
    drift = {f: {"declared": expected[f], "csv": patch[f]}
             for f in EDGE_COLUMNS if expected[f] != patch[f]}
    if drift:
        raise IntegrationError(
            f"{bundle_id}: update {update.ref} CSV row carries changes the manifest does "
            f"not declare: {drift}")

    before = dict(current)
    key_before = assertion_key(current, ruleset_id)
    graph.edges[update.canonical_index] = expected
    key_after = assertion_key(expected, ruleset_id)
    if key_after != key_before:
        if key_after in existing_keys:
            raise IntegrationError(
                f"{bundle_id}: update {update.ref} would collide with canonical row "
                f"{existing_keys[key_after]} (invariant 12)")
        existing_keys.pop(key_before, None)
        existing_keys[key_after] = update.canonical_line

    batch.updated.append({
        **update.as_dict(),
        "assertion_before": f"{before['source_id']} {before['edge_type']} {before['target_id']}",
        "assertion_after": f"{expected['source_id']} {expected['edge_type']} {expected['target_id']}",
        "bundle_id": bundle_id,
        "packet_id": verification.bundle.packet_id,
        "gup_id": verification.bundle.gup_id,
        "review_id": verification.bundle.review_id,
        "integration_id": integration_id,
    })


def _header_of(path: Path) -> list[str]:
    text = path.read_bytes().decode("utf-8")
    first = text.splitlines()[0] if text.strip() else ""
    return first.split(",") if first else []


def next_integration_id(manifests_dir: Path, day: str, reports_dir: Path | None = None) -> str:
    """The next unused integration ID for `day`.

    Counting manifests alone was wrong twice over. A rejected batch writes a
    record but no manifest, so today's rejections were invisible and the next
    integration would reuse their exact ID -- two different artifacts under one
    identifier. And counting rather than taking the maximum reuses an ID whenever
    one is skipped. Scan both directories and take the highest sequence seen.
    """
    seen = set()
    for directory in (manifests_dir, reports_dir):
        if directory is None or not directory.exists():
            continue
        for path in directory.glob(f"INT-{day}-*"):
            sequence = path.name[len(f"INT-{day}-"):][:3]
            if sequence.isdigit():
                seen.add(int(sequence))
    return f"INT-{day}-{(max(seen) if seen else 0) + 1:03d}"


@dataclass
class Batch:
    integration_id: str
    verifications: list[BundleVerification]
    pre_counts: dict
    post_counts: dict = field(default_factory=dict)
    added: list[dict] = field(default_factory=list)
    updated: list[dict] = field(default_factory=list)
    registrations: list[dict] = field(default_factory=list)
    registrations_redeclared: list[dict] = field(default_factory=list)
    node_replacements: list[dict] = field(default_factory=list)
    node_merges: list[dict] = field(default_factory=list)
    node_retirements: list[dict] = field(default_factory=list)
    repoints: list[dict] = field(default_factory=list)
    normalizations: list[dict] = field(default_factory=list)
    removals: list[dict] = field(default_factory=list)
    registrations_without_edges: list[dict] = field(default_factory=list)
    registry_resync: list[dict] = field(default_factory=list)
    registry_preexisting_drift: list[dict] = field(default_factory=list)
    polarity_corrections: list[dict] = field(default_factory=list)
    node_deltas: list[dict] = field(default_factory=list)
    baseline: dict = field(default_factory=dict)
    after: dict = field(default_factory=dict)
    rejected: list[dict] = field(default_factory=list)
    snapshot: dict = field(default_factory=dict)
    release: dict = field(default_factory=dict)


DEC_0141_EXPECTED_ACTIVATIONS = (
    (
        "item_mirror_of_mischief",
        "Mirror of Mischief",
        "item",
        "",
        (
            "5d95d9712773eca1abc4d32307995528b25549d65076e20b297f350a6c9deda3",
            "31164106f56734fea297edec19894771852d3396b9b70f6aab0029eea531d565",
        ),
    ),
    (
        "item_potion_of_forgetfulness",
        "Potion of Forgetfulness",
        "item",
        "",
        (
            "5ae24f275f7f69a33b9dc1a43c07fbdde0ab94ea0083dd0fd3ee3c8b997fd819",
        ),
    ),
)


def validate_dec_0141_activations(registry, manifest: dict, review: dict) -> None:
    """Validate the exact two approved degree-0 registry activations for DEC-2026-0141 before any write."""
    reg_by_id = {entry.values["id"]: entry.values for entry in registry.rows}
    for source_name, doc in (("manifest", manifest), ("review", review)):
        acts = doc.get("registered_activations_verified")
        if not isinstance(acts, list) or len(acts) != len(DEC_0141_EXPECTED_ACTIVATIONS):
            raise IntegrationError(
                f"DEC-2026-0141 {source_name} requires exactly 2 registered_activations_verified entries"
            )
        seen = set()
        for act, (exp_id, exp_label, exp_kind, exp_sub, exp_refs) in zip(acts, DEC_0141_EXPECTED_ACTIVATIONS):
            if act.get("id") in seen:
                raise IntegrationError(f"DEC-2026-0141 duplicate activation {act.get('id')!r}")
            seen.add(act.get("id"))
            if (
                act.get("id") != exp_id
                or act.get("label") != exp_label
                or act.get("kind") != exp_kind
                or act.get("subtype", "") != exp_sub
                or act.get("baseline_registry_degree") != 0
                or tuple(act.get("edges_depending_on_it") or ()) != exp_refs
            ):
                raise IntegrationError(f"DEC-2026-0141 {source_name} activation mismatch for {exp_id}")
            cur = reg_by_id.get(exp_id)
            if cur is None:
                raise IntegrationError(f"DEC-2026-0141 activation {exp_id} missing from registry")
            if (
                cur.get("label") != exp_label
                or cur.get("kind") != exp_kind
                or cur.get("subtype", "") != exp_sub
                or str(cur.get("degree", "")) != "0"
                or cur.get("roles", "") != ""
            ):
                raise IntegrationError(f"DEC-2026-0141 registry entry {exp_id} is not at baseline degree 0: {cur}")
    if str((reg_by_id.get("item_house_ale") or {}).get("degree", "")) != "0":
        raise IntegrationError("DEC-2026-0141 requires item_house_ale to remain at registry degree 0")


DEC_0148_EXPECTED_REGISTRATIONS = (
    (
        "item_holy_symbol",
        "Holy Symbol",
        "item",
        "",
        (
            "9241716cfbae36c82ef8d3a68617ac3e92e3e47e8dbbfe31dd456e3f9e473e38",
            "b920aca883d070d3908435be1d9e15bd425db3ffb257cb74e1a6c5f9ec13f36e",
        ),
    ),
    (
        "item_thieves_tools",
        "Thieves\u2019 Tools",
        "item",
        "",
        (
            "5c73a3c40dbd3373f10c1c327796b714a9062b5462e854236dfdf35168624466",
            "3da92146d94135d33527a5e70d9e6fd12def27203369348e709d5548337447d2",
        ),
    ),
)

DEC_0148_EXPECTED_ACTIVATIONS = (
    (
        "lang_celestial",
        "Celestial",
        "lang",
        "",
        ("0b205bfffeafaff9e9d9307a3d84bccef828dad0e3748e199ae1c38a9e5cb182",),
    ),
)


def validate_dec_0148_release_ops(registry, manifest: dict, review: dict) -> None:
    """Validate the exact two registrations and one degree-0 activation for DEC-2026-0148 before any write."""
    reg_by_id = {entry.values["id"]: entry.values for entry in registry.rows}
    for source_name, doc in (("manifest", manifest), ("review", review)):
        acts = doc.get("registered_activations_verified")
        if not isinstance(acts, list) or len(acts) != len(DEC_0148_EXPECTED_ACTIVATIONS):
            raise IntegrationError(
                f"DEC-2026-0148 {source_name} requires exactly 1 registered_activations_verified entry"
            )
        seen = set()
        for act, (exp_id, exp_label, exp_kind, exp_sub, exp_refs) in zip(acts, DEC_0148_EXPECTED_ACTIVATIONS):
            if act.get("id") in seen:
                raise IntegrationError(f"DEC-2026-0148 duplicate activation {act.get('id')!r}")
            seen.add(act.get("id"))
            if (
                act.get("id") != exp_id
                or act.get("label") != exp_label
                or act.get("kind") != exp_kind
                or act.get("subtype", "") != exp_sub
                or act.get("baseline_registry_degree") != 0
                or tuple(act.get("edges_depending_on_it") or ()) != exp_refs
            ):
                raise IntegrationError(f"DEC-2026-0148 {source_name} activation mismatch for {exp_id}")
            cur = reg_by_id.get(exp_id)
            if cur is None:
                raise IntegrationError(f"DEC-2026-0148 activation {exp_id} missing from registry")
            if (
                cur.get("label") != exp_label
                or cur.get("kind") != exp_kind
                or cur.get("subtype", "") != exp_sub
                or str(cur.get("degree", "")) != "0"
                or cur.get("roles", "") != ""
            ):
                raise IntegrationError(f"DEC-2026-0148 registry entry {exp_id} is not at baseline degree 0: {cur}")

    if (manifest.get("node_operations") or {}).get("count") != len(DEC_0148_EXPECTED_REGISTRATIONS):
        raise IntegrationError("DEC-2026-0148 manifest requires node_operations.count == 2")
    for source_name, doc in (("manifest", manifest), ("review", review)):
        decs = doc.get("node_registry_decisions")
        if not isinstance(decs, list) or len(decs) != len(DEC_0148_EXPECTED_REGISTRATIONS):
            raise IntegrationError(
                f"DEC-2026-0148 {source_name} requires exactly 2 node_registry_decisions entries"
            )
        seen_reg = set()
        for dec, (exp_id, exp_label, exp_kind, exp_sub, exp_refs) in zip(decs, DEC_0148_EXPECTED_REGISTRATIONS):
            nid = dec.get("proposed_id")
            if nid in seen_reg:
                raise IntegrationError(f"DEC-2026-0148 duplicate registration {nid!r}")
            seen_reg.add(nid)
            if nid in reg_by_id:
                raise IntegrationError(f"DEC-2026-0148 registration {nid!r} already exists in registry")
            if (
                nid != exp_id
                or dec.get("proposed_label") != exp_label
                or dec.get("kind") != exp_kind
                or dec.get("subtype", "") != exp_sub
                or dec.get("disposition") != "approved"
                or tuple(dec.get("edges_depending_on_it") or ()) != exp_refs
            ):
                raise IntegrationError(f"DEC-2026-0148 {source_name} registration mismatch for {exp_id}")

    if str((reg_by_id.get("item_house_ale") or {}).get("degree", "")) != "0":
        raise IntegrationError("DEC-2026-0148 requires item_house_ale to remain at registry degree 0")


def validate_dec_0152_activation(registry, manifest, review):
    """Permit only the reviewed summons of the existing degree-zero Grimlow."""
    nid = "monster_grimlow"
    ref = "aaaaaa3b0f4e3ff543f5d999cab725bad304b320529d69daeb04365a22890ff3"
    current = [r.values for r in registry.rows if r.values["id"] == nid]
    if current != [dict(id=nid, label="Grimlow", kind="monster", subtype="", degree="0", roles="")]:
        raise IntegrationError("DEC-2026-0152 requires registered Grimlow at degree zero")
    approved = manifest.get("registered_activations_verified")
    if (not isinstance(approved, list) or len(approved) != 1 or not isinstance(approved[0], dict)
            or approved != review.get("registered_activations_verified")
            or any(approved[0].get(k) != current[0][k] for k in ("id", "label", "kind", "subtype"))
            or approved[0].get("baseline_registry_degree") != 0
            or approved[0].get("edges_depending_on_it") != [ref]
            or manifest.get("operation_index", {}).get("additions", [])[61:62] != [dict(ref=ref, csv_row=62)]):
        raise IntegrationError("DEC-2026-0152 activation or summon drift")


def validate_dec_0156_activation(registry, manifest, review):
    """Require exact first-group monster identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0156.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "1cd1b37f904e1dd1f9550c02af857ab6b41d170c0a9ab70bc105c7bedf70fa2b":
        raise IntegrationError("DEC-2026-0156 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 10 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs):
        raise IntegrationError("DEC-2026-0156 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0156 activation mismatch for {nid}")


def validate_dec_0157_activation(registry, manifest, review):
    """Require exact second-group monster identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0157.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "7ef49bf8aaa1956386e3d4aca0ecc8c793b12b844fc6fc20aad646b3a6398487":
        raise IntegrationError("DEC-2026-0157 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 14 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs):
        raise IntegrationError("DEC-2026-0157 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0157 activation mismatch for {nid}")


def validate_dec_0158_activation(registry, manifest, review):
    """Require exact third-group monster identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0158.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "ee7f925d786eba9933d2c2602f1a10bd8a4f4e70ea74e111d0400994b126bd0e":
        raise IntegrationError("DEC-2026-0158 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 17 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs):
        raise IntegrationError("DEC-2026-0158 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0158 activation mismatch for {nid}")


def validate_dec_0159_activation(registry, manifest, review):
    """Require exact fourth-group monster identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0159.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "c59b2fead9bc40d607bfadfa6ea82bf6cc982c7e9d7bb4fff55eb4b7a44d3a7b":
        raise IntegrationError("DEC-2026-0159 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 12 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs):
        raise IntegrationError("DEC-2026-0159 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0159 activation mismatch for {nid}")


def validate_dec_0161_activation(registry, manifest, review):
    """Require exact CS1 identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0162.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "cb38525ec2298e71d2b738ae6fcf4368f6461479885c0ab9bd4777e7addfc015":
        raise IntegrationError("DEC-2026-0161 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 8 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs[:159]
            or manifest["operation_index"].get("pending_additions") != refs[159:]):
        raise IntegrationError("DEC-2026-0161 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0161 activation mismatch for {nid}")
    decisions = review.get("node_registry_decisions")
    if not isinstance(decisions, list) or len(decisions) != 4 or manifest.get("node_registry_decisions") != decisions:
        raise IntegrationError("DEC-2026-0161 registration drift")
    for approved, expected in zip(decisions, spec["registrations"], strict=True):
        if (not isinstance(approved, dict) or approved.get("proposed_id") != expected["id"]
                or expected["id"] in registry.ids or approved.get("proposed_label") != expected["label"]
                or approved.get("kind") != expected["kind"] or approved.get("disposition") != "approved"
                or approved.get("edges_depending_on_it") != expected["edges_depending_on_it"]):
            raise IntegrationError("DEC-2026-0161 registration mismatch")


def validate_dec_0163_activation(registry, manifest, review):
    """Require exact CS2 identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0163.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "8a0373c9a7e39edfbe77074c3be1df0d9dae600a7db8246329876f31a4cd0f84":
        raise IntegrationError("DEC-2026-0163 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 11 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs[:180]
            or manifest["operation_index"].get("pending_additions") != refs[180:]):
        raise IntegrationError("DEC-2026-0163 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0163 activation mismatch for {nid}")
    decisions = review.get("node_registry_decisions")
    if not isinstance(decisions, list) or len(decisions) != 6 or manifest.get("node_registry_decisions") != decisions:
        raise IntegrationError("DEC-2026-0163 registration drift")
    for approved, expected in zip(decisions, spec["registrations"], strict=True):
        if (not isinstance(approved, dict) or approved.get("proposed_id") != expected["id"]
                or expected["id"] in registry.ids or approved.get("proposed_label") != expected["label"]
                or approved.get("kind") != expected["kind"] or approved.get("disposition") != "approved"
                or approved.get("edges_depending_on_it") != expected["edges_depending_on_it"]):
            raise IntegrationError("DEC-2026-0163 registration mismatch")


def validate_dec_0164_activation(registry, manifest, review):
    """Require exact CS3 identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0164.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "dff4b33e6eb0eb7b5e664e68f0a3647b1ebfd07eaabedabc4c73bafb5f7ab538":
        raise IntegrationError("DEC-2026-0164 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 5 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs[:69]
            or manifest["operation_index"].get("pending_additions") != refs[69:]):
        raise IntegrationError("DEC-2026-0164 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0164 activation mismatch for {nid}")
    decisions = review.get("node_registry_decisions")
    if not isinstance(decisions, list) or len(decisions) != 1 or manifest.get("node_registry_decisions") != decisions:
        raise IntegrationError("DEC-2026-0164 registration drift")
    for approved, expected in zip(decisions, spec["registrations"], strict=True):
        if (not isinstance(approved, dict) or approved.get("proposed_id") != expected["id"]
                or expected["id"] in registry.ids or approved.get("proposed_label") != expected["label"]
                or approved.get("subtype") != expected["subtype"] or approved.get("kind") != expected["kind"] or approved.get("disposition") != "approved"
                or approved.get("edges_depending_on_it") != expected["edges_depending_on_it"]):
            raise IntegrationError("DEC-2026-0164 registration mismatch")


def validate_dec_0165_activation(registry, manifest, review):
    """Require exact cumulative follow-ups identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0165.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "243852641021559369e38e50b3f15b1757d79ce7bd5d48e6052d7ebfedcc2179":
        raise IntegrationError("DEC-2026-0165 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 5 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs[:93]
            or manifest["operation_index"].get("pending_additions") != refs[93:]):
        raise IntegrationError("DEC-2026-0165 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0165 activation mismatch for {nid}")
    decisions = review.get("node_registry_decisions")
    if not isinstance(decisions, list) or len(decisions) != 2 or manifest.get("node_registry_decisions") != decisions:
        raise IntegrationError("DEC-2026-0165 registration drift")
    for approved, expected in zip(decisions, spec["registrations"], strict=True):
        if (not isinstance(approved, dict) or approved.get("proposed_id") != expected["id"]
                or expected["id"] in registry.ids or approved.get("proposed_label") != expected["label"]
                or approved.get("subtype") != expected["subtype"] or approved.get("kind") != expected["kind"] or approved.get("disposition") != "approved"
                or approved.get("edges_depending_on_it") != expected["edges_depending_on_it"]):
            raise IntegrationError("DEC-2026-0165 registration mismatch")


def validate_dec_0166_activation(registry, manifest, review):
    """Require exact residual monsters identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0167.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "cbc1bd135bf82a9bf070d1c8906891f0b84822ac6d43fb9273c8bc3c5b86a87f":
        raise IntegrationError("DEC-2026-0166 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 150 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs[:1257]
            or manifest["operation_index"].get("pending_additions") != refs[1257:]):
        raise IntegrationError("DEC-2026-0166 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0166 activation mismatch for {nid}")
    decisions = review.get("node_registry_decisions")
    if not isinstance(decisions, list) or len(decisions) != 3 or manifest.get("node_registry_decisions") != decisions:
        raise IntegrationError("DEC-2026-0166 registration drift")
    for approved, expected in zip(decisions, spec["registrations"], strict=True):
        if (not isinstance(approved, dict) or approved.get("proposed_id") != expected["id"]
                or expected["id"] in registry.ids or approved.get("proposed_label") != expected["label"]
                or approved.get("subtype") != expected["subtype"] or approved.get("kind") != expected["kind"] or approved.get("disposition") != "approved"
                or approved.get("edges_depending_on_it") != expected["edges_depending_on_it"]):
            raise IntegrationError("DEC-2026-0166 registration mismatch")


def validate_dec_0168_activation(registry, manifest, review):
    """Require exact residual Core identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0169.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "dca89799407af6c14fa1aa68e150c8a7c600d6951cda740a1af5ab46ea5be0f6":
        raise IntegrationError("DEC-2026-0168 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 21 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs[:54]
            or manifest["operation_index"].get("pending_additions") != refs[54:]):
        raise IntegrationError("DEC-2026-0168 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0168 activation mismatch for {nid}")
    decisions = review.get("node_registry_decisions")
    if not isinstance(decisions, list) or len(decisions) != 16 or manifest.get("node_registry_decisions") != decisions:
        raise IntegrationError("DEC-2026-0168 registration drift")
    for approved, expected in zip(decisions, spec["registrations"], strict=True):
        if (not isinstance(approved, dict) or approved.get("proposed_id") != expected["id"]
                or expected["id"] in registry.ids or approved.get("proposed_label") != expected["label"]
                or approved.get("subtype") != expected["subtype"] or approved.get("kind") != expected["kind"] or approved.get("disposition") != "approved"
                or approved.get("edges_depending_on_it") != expected["edges_depending_on_it"]):
            raise IntegrationError("DEC-2026-0168 registration mismatch")


def validate_dec_0171_activation(registry, manifest, review):
    """Require exact remaining supplement identities and all incident references."""
    import hashlib
    import yaml
    path = Path(__file__).resolve().parents[4] / "rulesets/shadowdark/escalations/decisions/DEC-2026-0173.yaml"
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "8b12ca1ccdae4613cd6350318ac93d9087bfed252d13306e70f4fb9ec4ab41e5":
        raise IntegrationError("DEC-2026-0171 authority drift")
    spec = yaml.safe_load(raw)["canonical_migration"]
    refs = [dict(ref=x["assertion_id"], csv_row=x["csv_row"]) for x in spec["additions"]]
    acts = manifest.get("registered_activations_verified")
    if (not isinstance(acts, list) or len(acts) != 5 or acts != review.get("registered_activations_verified")
            or manifest.get("operation_index", {}).get("additions") != refs[:72]
            or manifest["operation_index"].get("pending_additions") != refs[72:]):
        raise IntegrationError("DEC-2026-0171 activation or reference drift")
    for expected, actual in zip(spec["registered_activations"], acts, strict=True):
        nid = expected["id"]
        matches = [r.values for r in registry.rows if r.values["id"] == nid]
        if (len(matches) != 1 or matches[0] != {k: expected[k] for k in matches[0]}
                or matches[0]["degree"] != "0" or not isinstance(actual, dict)
                or any(actual.get(k) != expected[k] for k in
                       ("id", "label", "kind", "subtype", "baseline_registry_degree", "edges_depending_on_it"))):
            raise IntegrationError(f"DEC-2026-0171 activation mismatch for {nid}")
    decisions = review.get("node_registry_decisions")
    if not isinstance(decisions, list) or len(decisions) != 111 or manifest.get("node_registry_decisions") != decisions:
        raise IntegrationError("DEC-2026-0171 registration drift")
    for approved, expected in zip(decisions, spec["registrations"], strict=True):
        if (not isinstance(approved, dict) or approved.get("proposed_id") != expected["id"]
                or expected["id"] in registry.ids or approved.get("proposed_label") != expected["label"]
                or approved.get("subtype") != expected["subtype"] or approved.get("kind") != expected["kind"] or approved.get("disposition") != "approved"
                or approved.get("edges_depending_on_it") != expected["edges_depending_on_it"]):
            raise IntegrationError("DEC-2026-0171 registration mismatch")


def integrate(
    root: Path,
    ruleset_id: str,
    bundles: list[Bundle],
    integration_id: str | None = None,
    dry_run: bool = False,
    record_writer=None,
    *, shadowdark_stage=False,
) -> Batch:
    """Apply a batch. Raises IntegrationError -- and rolls back -- on any failure."""
    # DEC-2026-0130, DEC-2026-0139, DEC-2026-0140, and DEC-2026-0141 require bounded runners.
    # Generic standalone or unguarded dispatch would violate atomic pairing or activation guards.
    for bundle in bundles:
        manifest = bundle.manifest or {}
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0130-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0130-")
                or str(manifest.get("lineage_id")).startswith("MIG-DEC-2026-0130-")
                or "DEC-2026-0130" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0130 requires the bounded joint runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0139-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0139-")
                or str(manifest.get("lineage_id")).startswith("MIG-DEC-2026-0139-")
                or "DEC-2026-0139" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0139 requires the bounded joint runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0140-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0140-")
                or str(manifest.get("lineage_id")).startswith("MIG-DEC-2026-0140-")
                or "DEC-2026-0140" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0140 requires the bounded joint runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0141-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0141-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0141"
                or "DEC-2026-0141" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0141 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0152-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0152-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0152"
                or "DEC-2026-0152" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0152 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0156-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0156-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0156"
                or "DEC-2026-0156" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0156 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0157-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0157-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0157"
                or "DEC-2026-0157" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0157 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0158-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0158-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0158"
                or "DEC-2026-0158" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0158 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0171-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0171-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0171"
                or {"DEC-2026-0171","DEC-2026-0172","DEC-2026-0173"}.intersection(manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0171 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0168-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0168-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0168"
                or {"DEC-2026-0168","DEC-2026-0169"}.intersection(manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0168 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0166-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0166-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0166"
                or {"DEC-2026-0166","DEC-2026-0167"}.intersection(manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0166 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0165-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0165-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0165"
                or {"DEC-2026-0165"}.intersection(manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0165 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0164-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0164-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0164"
                or {"DEC-2026-0164"}.intersection(manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0164 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0163-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0163-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0163"
                or {"DEC-2026-0163"}.intersection(manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0163 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0161-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0161-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0161"
                or {"DEC-2026-0161", "DEC-2026-0162"}.intersection(manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0161 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0159-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0159-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0159"
                or "DEC-2026-0159" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0159 requires the bounded activation runner")
        if (bundle.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0148-")
                or str(bundle.gup_id).startswith("GUP-MIG-DEC-2026-0148-")
                or str(manifest.get("lineage_id")) == "MIG-DEC-2026-0148"
                or "DEC-2026-0148" in (manifest.get("authority") or [])):
            raise IntegrationError("DEC-2026-0148 requires the bounded class-effects runner")
    paths = CanonicalPaths(root=root, ruleset_id=ruleset_id)
    # DEC-2026-0092: every vocabulary comes from the ruleset actually being
    # integrated, read before anything else so a constitution that does not
    # declare one fails here rather than part-way through a transaction.
    vocabulary = load_vocabulary(root, ruleset_id)
    prefixes = vocabulary.prefixes
    profile = load_role_profile(root / "rulesets" / ruleset_id / "profiles" / "roles.yaml")
    # An explicitly empty mapping is valid bootstrap configuration: it records
    # that no corpus-based thresholds exist, so a genesis derives no roles.
    thresholds = profile.get("thresholds") or {}
    tier2_enabled = bool(profile.get("tier2"))
    genesis = paths.is_genesis
    general_rules = set(json.loads(
        (root / "rulesets" / ruleset_id / "registries" / "general_rules.json")
        .read_text(encoding="utf-8")).keys())

    # -- steps 1 and 2, before anything is written ---------------------------
    verifications = [verify_bundle(b, root) for b in bundles]
    blocking = [(v.bundle.bundle_id, c) for v in verifications for c in v.blocking_failures]

    # Endpoint resolution is a property of the batch, not of one bundle, so it
    # is measured here rather than in verify_bundle -- but still before the
    # snapshot, so a batch that fails it never reaches a write.
    # NOTE: endpoint resolution (invariant 1) is deliberately *not* checked here.
    # The applier enforces it inside the transaction and rolls back correctly; a
    # pre-snapshot version would only improve reporting, by listing every
    # unresolved endpoint instead of aborting on the first. That is worth having,
    # but it has to be measured against the real registry, and the shared rewind
    # fixture presents a registry with cross-bundle registrations stripped -- a
    # state production never produces. Landing it meant either weakening the
    # check or reworking that fixture, and neither is worth trading for a
    # diagnostics nicety. `_unresolved_endpoints` is kept for reporting use.

    day = _dt.date.today().strftime("%Y%m%d")
    integration_id = integration_id or next_integration_id(
        paths.manifests_dir, day, paths.manifests_dir.parent / "reports")

    graph = CanonicalGraph.load(paths, allow_genesis=True)

    def pre_checksum(path: Path) -> str | None:
        # A genesis has no prior bytes to pin. `None` states that honestly;
        # a placeholder digest would claim a baseline that never existed.
        return checksum_file(path) if path.exists() else None

    pre_counts = {
        "edges": len(graph.edges),
        "nodes": len(graph.nodes),
        "registry": len(Registry.load(paths.registry).rows),
        "edges_checksum": pre_checksum(paths.edges),
        "nodes_checksum": pre_checksum(paths.nodes),
        "graph_json_checksum": pre_checksum(paths.graph_json),
        "registry_checksum": pre_checksum(paths.registry),
        "genesis": genesis,
    }
    batch = Batch(integration_id=integration_id, verifications=verifications, pre_counts=pre_counts)

    # DEC-2026-0111 pins the existing registry and permits no registry repairs.
    # Only the dedicated release path stages its dependent evidence and links.
    joint = any(b.bundle_id.startswith(("APPROVED-GUP-MIG-DEC-2026-0112-",
                                   "APPROVED-GUP-MIG-DEC-2026-0113-"))
           or (b.manifest or {}).get("operation_model") == "decision_migration_v4"
           for b in bundles)
    focus = any(b.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0114-") for b in bundles)
    luck = any(b.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0115-") for b in bundles)
    focus_0116 = any(b.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0116-") for b in bundles)
    focus_0118 = any(b.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0118-") for b in bundles)
    dec_0119 = any(b.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0119-") for b in bundles)
    dec_0120 = any(b.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0120-") for b in bundles)
    dec_0121 = any(b.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0121-") for b in bundles)
    dec_0123 = any(b.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0123-") for b in bundles)
    dec_0122 = any(b.bundle_id.startswith("APPROVED-GUP-MIG-DEC-2026-0122-") for b in bundles)
    if joint or focus or luck or focus_0116 or focus_0118 or dec_0119 or dec_0120 or dec_0121 or dec_0122 or dec_0123:
        from . import release_cleanup
        if not (shadowdark_stage and ruleset_id == "shadowdark" and not dry_run
                and root.parent.name.startswith("sd-joint-") and record_writer is release_cleanup.finish):
            raise IntegrationError("Shadowdark cleanup requires the isolated joint release runner")
        mode = (
            "dec_0123" if dec_0123
            else "dec_0122" if dec_0122
            else "dec_0121" if dec_0121
            else "dec_0120" if dec_0120
            else "dec_0119" if dec_0119
            else "focus_0118" if focus_0118
            else "focus_0116" if focus_0116
            else "luck" if luck
            else "focus" if focus
            else "joint"
        )
        release_cleanup.verify(root, verifications, mode)
    bounded = any(b.bundle_id == "APPROVED-GUP-MIG-DEC-2026-0111-r01-r01" for b in bundles)
    if bounded or (shadowdark_stage and not joint and not focus and not luck and not focus_0116 and not focus_0118 and not dec_0119 and not dec_0120 and not dec_0121 and not dec_0122 and not dec_0123):
        if not (bounded and shadowdark_stage and ruleset_id == "shadowdark"
                and len(bundles) == 1 and record_writer and not dry_run):
            raise IntegrationError("Use the isolated Shadowdark release_0111 runner")
        from .release_0111 import verify_authority
        verify_authority(root, bundles[0], graph)

    # -- baseline invariant state, measured before the batch -----------------
    baseline_result = check(graph.edges, graph.nodes, prefixes, general_rules, EDGE_COLUMNS,
                            vocabulary=vocabulary)
    check_derived_state(graph.edges, graph.nodes, thresholds, baseline_result,
                        tier2_enabled=tier2_enabled)
    batch.baseline = {
        "findings": len(baseline_result.findings),
        "by_invariant": baseline_result.by_invariant(),
        "affected_rows": len({f.row for f in baseline_result.findings if f.row}),
    }

    if blocking:
        batch.rejected = [{"bundle_id": bid, **c.as_dict()} for bid, c in blocking]
        raise IntegrationError(
            f"{len(blocking)} blocking precondition failure(s); nothing was written")

    snapshot_dir = root / "build" / "snapshots" / integration_id
    registry = Registry.load(paths.registry)

    # Registry drift that already existed, measured against the pre-batch node
    # table so it is not confused with the resync this batch legitimately causes.
    pre_nodes = {n["id"]: n for n in graph.nodes}
    batch.registry_preexisting_drift = [
        {"id": row.values["id"],
         "degree": {"registry": row.values["degree"], "canonical": node["degree"]},
         "roles": {"registry": row.values["roles"], "canonical": node["roles"]}}
        for row in registry.rows
        if (node := pre_nodes.get(row.values["id"])) is not None
        and (row.values["degree"] != node["degree"] or row.values["roles"] != node["roles"])
    ]

    # The genesis directory is named to the transaction so a rollback can remove
    # it. Everything above this line -- bundle verification, checksum and
    # approval checks, the blocking-failure raise -- has already run, which is
    # what DEC-2026-0092 means by creating canonical state only after a current
    # Approved bundle has passed its preconditions and only inside the
    # transaction boundary.
    writes = paths.writable()
    if bounded:
        from .release_0111 import SIDECARS
        writes.extend(root / p for p in SIDECARS)
    if joint or focus or luck or focus_0116 or focus_0118 or dec_0119 or dec_0120 or dec_0121 or dec_0122 or dec_0123:
        writes.extend(root / p for p in release_cleanup.SIDECARS)
    with Transaction(writes, snapshot_dir,
                     genesis_dirs=(paths.canonical_dir,) if genesis else (),
                     discard_snapshot_on_rollback=genesis) as transaction:
        # -- step 4: node changes first --------------------------------------
        # Every registration is applied before any edge may reference the new ID,
        # which is what the manifests' `node_operations.sequencing` requires.
        registered: dict[str, NodeRegistration] = {}
        for verification in verifications:
            for registration in verification.operations.registrations:
                # Two packets working in parallel may each need the same new
                # identity, and each Review approves it independently. That is
                # not an overwrite: the registry is the list of approved IDs
                # (constitution 3.2), so the identity is registered once and the
                # later declaration is already satisfied. Writing it again would
                # be the actual defect -- a duplicate registry row.
                #
                # Only an *agreeing* redeclaration is absorbed. Two bundles
                # claiming one ID with different labels or kinds is a real
                # identity conflict, and resolving that is not the Integrator's
                # to make, so it aborts the batch.
                existing = registered.get(registration.node_id)
                if existing is not None:
                    if (existing.label, existing.kind) != (registration.label, registration.kind):
                        raise IntegrationError(
                            f"{verification.bundle.bundle_id}: node {registration.node_id} is "
                            f"declared as ({registration.label!r}, {registration.kind!r}) but "
                            f"another bundle in this batch declares it as "
                            f"({existing.label!r}, {existing.kind!r}); one identity cannot "
                            "carry two definitions (invariant 4)")
                    batch.registrations_redeclared.append({
                        "id": registration.node_id,
                        "label": registration.label,
                        "kind": registration.kind,
                        "bundle_id": verification.bundle.bundle_id,
                        "review_id": verification.bundle.review_id,
                        "first_declared_by": next(
                            r["bundle_id"] for r in batch.registrations
                            if r["id"] == registration.node_id),
                    })
                    continue
                if registration.node_id in registry.ids:
                    # Same rule as the within-batch case, against the registry a
                    # previous integration already wrote: a packet may declare an
                    # identity another packet registered first. Declaring exactly
                    # what is already approved overwrites nothing, so it is
                    # satisfied. Declaring it differently is the overwrite
                    # invariant 4 exists to stop.
                    current = next(r for r in registry.rows
                                   if r.values["id"] == registration.node_id)
                    if (current.values["label"], current.values["kind"]) != (
                            registration.label, registration.kind):
                        raise IntegrationError(
                            f"{verification.bundle.bundle_id}: node {registration.node_id} is "
                            f"already registered as ({current.values['label']!r}, "
                            f"{current.values['kind']!r}) and this bundle declares it as "
                            f"({registration.label!r}, {registration.kind!r}); a registry "
                            "addition must not overwrite an approved identity (invariant 4)")
                    batch.registrations_redeclared.append({
                        "id": registration.node_id,
                        "label": registration.label,
                        "kind": registration.kind,
                        "bundle_id": verification.bundle.bundle_id,
                        "review_id": verification.bundle.review_id,
                        "first_declared_by": "already in the registry",
                    })
                    # Deliberately not added to `registered`: that set drives the
                    # new-label/kind overrides and the registrations-without-edges
                    # report, and this identity is neither new nor this batch's.
                    continue
                if registration.node_id[: registration.node_id.find("_") + 1] not in prefixes:
                    raise IntegrationError(
                        f"{verification.bundle.bundle_id}: node {registration.node_id} does "
                        "not use an approved prefix (invariant 3)")
                registry.add({
                    "id": registration.node_id,
                    "label": registration.label,
                    "kind": registration.kind,
                    "degree": "0",
                    "roles": "",
                })
                registered[registration.node_id] = registration
                batch.registrations.append({
                    **registration.as_dict(),
                    "bundle_id": verification.bundle.bundle_id,
                    "review_id": verification.bundle.review_id,
                    "integration_id": integration_id,
                })

        # -- decision_migration_v1, in the order DEC-2026-0035 fixes ----------
        for verification in verifications:
            if verification.plan is not None:
                if joint:
                    release_cleanup.apply_nodes(graph, registry, verification, batch)
                else:
                    _apply_migration(graph, registry, verification, batch, integration_id, prefixes)

        # -- steps 5, 6: updates, then additions, with duplicate prevention ---
        existing_keys = {assertion_key(e, ruleset_id): i + 2 for i, e in enumerate(graph.edges)}
        # Constitution 3.2: the registry is the list of approved node IDs. An
        # approved ID that currently carries no edge (race_demihuman, race_human)
        # is still a legal endpoint, so eligibility is read from the registry
        # rather than from the nodes present in the graph.
        node_ids = registry.ids
        if dec_0123:
            # DEC-2026-0123 uses the existing canonical Weapon endpoint and preserves its registry gap.
            node_ids = node_ids | (graph.node_ids & {"item_weapon"})

        # Updates are applied first: they mutate rows that already exist, so
        # doing them before the appends keeps every declared line number valid.
        for verification in verifications:
            for update in verification.operations.updates:
                _apply_update(graph, verification, update, existing_keys, batch, integration_id, ruleset_id)

        for verification in verifications:
            for csv_row in verification.operations.added_rows:
                row = verification.rows[csv_row - 1]
                edge = {c: row.get(c, "") for c in EDGE_COLUMNS}
                key = assertion_key(edge, ruleset_id)
                if key in existing_keys:
                    raise IntegrationError(
                        f"{verification.bundle.bundle_id}: "
                        f"{edge['source_id']} {edge['edge_type']} {edge['target_id']} "
                        f"duplicates canonical row {existing_keys[key]} (invariant 12)")
                for side in ("source_id", "target_id"):
                    if edge[side] not in node_ids:
                        raise IntegrationError(
                            f"{verification.bundle.bundle_id}: {side}={edge[side]} "
                            "is not a canonical node and is not registered by this "
                            "batch (invariant 1)")
                existing_keys[key] = len(graph.edges) + 2
                graph.edges.append(edge)
                # -- step 7: row-level provenance ---------------------------
                batch.added.append({
                    "assertion": f"{edge['source_id']} {edge['edge_type']} {edge['target_id']}",
                    "aspect": edge["aspect"],
                    "condition": edge["condition"],
                    "citation": f"{edge['book']} p{edge['page'] or '-'} / {edge['section']}",
                    "row": len(graph.edges) + 1,
                    "pending_on_registration": csv_row in verification.operations.pending_additions,
                    "bundle_id": verification.bundle.bundle_id,
                    "packet_id": verification.bundle.packet_id,
                    "gur_id": verification.bundle.gur_id,
                    "gup_id": verification.bundle.gup_id,
                    "review_id": verification.bundle.review_id,
                    "integration_id": integration_id,
                })

        # A registration that carries no edge is legal, not an error. The
        # registry is the list of *approved IDs* (constitution 3.2), not a
        # projection of the graph: it is already a strict superset, and an
        # approved identity may sit at degree 0 until a later packet asserts a
        # relationship for it. Refusing these would reject a Review that
        # approved a complete named list — the cleric spell list — while only
        # part of it has mechanical relationships drawn so far.
        #
        # It is still never silent: each one is recorded so the registry count
        # moving further ahead of the node count always has a stated reason.
        endpoints = ({e["source_id"] for e in graph.edges}
                     | {e["target_id"] for e in graph.edges})
        batch.registrations_without_edges = [
            {"id": node_id,
             "label": registration.label,
             "kind": registration.kind,
             "edges_depending_on_it": registration.depends}
            for node_id, registration in sorted(registered.items())
            if node_id not in endpoints]

        retired_table_ids: set[str] = set()
        if dec_0121:
            retirements = bundles[0].review["node_retirements_verified"]
            for entry in retirements:
                rid = entry["retired_id"]
                current = next((r.values for r in registry.rows if r.values["id"] == rid), None)
                if (
                    current is None
                    or current["label"] != entry["label"]
                    or current["kind"] != entry["kind"]
                    or entry.get("registry_action") != "remove_retired_row_per_q2_a"
                ):
                    raise IntegrationError(f"Unapproved or drifted table retirement: {rid}")
                surviving = [
                    i + 2 for i, edge in enumerate(graph.edges)
                    if rid in (edge.get("source_id"), edge.get("target_id"))
                ]
                if surviving:
                    raise IntegrationError(
                        f"Retired table ID {rid} still appears on canonical row(s) {surviving}"
                    )
                retired_table_ids.add(rid)
                batch.node_retirements.append({
                    "id": rid,
                    "label": entry["label"],
                    "kind": entry["kind"],
                    "split_into": list(entry["split_into"]),
                    "incident_canonical_rows": list(entry["incident_canonical_rows"]),
                    "registry_action": entry["registry_action"],
                    "authority": bundles[0].manifest["authority"][0],
                    "bundle_id": bundles[0].bundle_id,
                    "integration_id": integration_id,
                })
            registry.rows = [r for r in registry.rows if r.values["id"] not in retired_table_ids]

        # -- step 8: recompute deterministic polarity ------------------------
        batch.polarity_corrections = apply_derived_polarity(
            graph.edges, vocabulary.derived_polarity)

        # -- step 9: recompute degrees and roles -----------------------------
        before_nodes = {n["id"]: dict(n) for n in graph.nodes}
        labels = {n["id"]: n["label"] for n in graph.nodes}
        kinds = {n["id"]: n["kind"] for n in graph.nodes}
        # A newly registered node takes the label and kind the Review approved,
        # not whatever an edge row happened to carry; identity still comes from
        # the ID (invariant 4).
        for node_id, registration in registered.items():
            labels[node_id] = registration.label
            kinds[node_id] = registration.kind
        for merge in batch.node_merges:
            labels[merge["canonical_id"]] = merge["canonical_label"]
            kinds[merge["canonical_id"]] = merge["kind"]
        subtypes = {n["id"]: n["subtype"] for n in graph.nodes if "subtype" in n}
        if luck or focus_0118 or dec_0119 or dec_0120:
            activations = bundles[0].review["registered_activations_verified"]
            for entry in activations:
                nid = entry["id"]
                current = next(r.values for r in registry.rows if r.values["id"] == nid)
                if (nid in labels or current["label"] != entry["label"] or current["kind"] != entry["kind"]
                        or current["degree"] != "0" or entry["baseline_registry_degree"] != 0):
                    raise IntegrationError(f"Unapproved activation: {nid}")
                labels[nid], kinds[nid], subtypes[nid] = current["label"], current["kind"], current["subtype"]
        graph.nodes = rebuild_nodes(graph.edges, labels, kinds, thresholds,
                                    tier2_enabled=tier2_enabled)

        if subtypes:
            for node in graph.nodes:
                node["subtype"] = subtypes.get(node["id"], "")
        if luck or focus_0118 or dec_0119 or dec_0120:
            expected_nodes = set(before_nodes) | set(registered) | {r["id"] for r in activations}
            order = {nid:i for i,nid in enumerate([*before_nodes, *sorted(expected_nodes-before_nodes.keys())])}
            graph.nodes.sort(key=lambda n: order[n["id"]])
        elif dec_0121:
            expected_nodes = (set(before_nodes) - retired_table_ids) | set(registered)
            retained_order = [nid for nid in before_nodes if nid not in retired_table_ids]
            order = {nid: i for i, nid in enumerate([*retained_order, *sorted(registered)])}
            graph.nodes.sort(key=lambda n: order[n["id"]])
        elif bounded or joint or focus or focus_0116 or dec_0122 or dec_0123:
            # This migration changes no identities. Preserve the published order.
            order = {key: i for i, key in enumerate(before_nodes)}
            graph.nodes.sort(key=lambda n: order[n["id"]])
        for node in graph.nodes:
            was = before_nodes.get(node["id"])
            if was is None:
                batch.node_deltas.append({"id": node["id"], "change": "created", "to": dict(node)})
            elif any(was[c] != node[c] for c in ("degree", "core_degree", "in_degree", "out_degree", "roles")):
                batch.node_deltas.append({
                    "id": node["id"],
                    "change": "recomputed",
                    "from": {c: was[c] for c in ("degree", "core_degree", "in_degree", "out_degree", "roles")},
                    "to": {c: node[c] for c in ("degree", "core_degree", "in_degree", "out_degree", "roles")},
                })
        if dec_0121:
            for rid in sorted(retired_table_ids):
                was = before_nodes[rid]
                batch.node_deltas.append({
                    "id": rid,
                    "change": "retired",
                    "from": {c: was[c] for c in ("degree", "core_degree", "in_degree", "out_degree", "roles")},
                })

        # -- step 11: invariant suite over the whole post-batch graph --------
        after_result = check(graph.edges, graph.nodes, prefixes, general_rules, EDGE_COLUMNS,
                             vocabulary=vocabulary)
        check_derived_state(graph.edges, graph.nodes, thresholds, after_result,
                            tier2_enabled=tier2_enabled)
        batch.after = {
            "findings": len(after_result.findings),
            "by_invariant": after_result.by_invariant(),
            "checked": after_result.checked,
            "not_machine_checkable": after_result.not_machine_checkable,
        }

        # A batch may never add a finding. Pre-existing baseline defects are
        # carried, but the delta introduced by this batch must be zero. Rows the
        # batch rewrote count as touched just as much as rows it appended.
        # Rule 36: a repoint changes an assertion's identity, so it can collide
        # with a row it never touched. This is checked after every operation has
        # landed, and before any derived output is rebuilt.
        seen: dict = {}
        for index, edge in enumerate(graph.edges):
            key = assertion_key(edge, ruleset_id)
            if key in seen:
                raise IntegrationError(
                    f"post-migration duplicate assertion key: canonical rows {seen[key]} "
                    f"and {index + 2} both assert {edge['source_id']} "
                    f"{edge['edge_type']} {edge['target_id']} (invariant 12)")
            seen[key] = index + 2

        # Removing a row renumbers every row below it, so a touched row's
        # baseline line number is not its post-batch line number. Without this
        # map, a defect the batch merely *carried* -- the legacy unset polarity
        # DEC-2026-0026 explicitly preserves through an identity-only repoint --
        # gets compared against a different row and looks newly introduced.
        removed_rows = sorted(r["canonical_row"] for r in batch.removals)

        def shifted(baseline_row: int) -> int:
            return baseline_row - sum(1 for r in removed_rows if r < baseline_row)

        carried = {}
        for finding in baseline_result.findings:
            if finding.row:
                carried.setdefault(shifted(finding.row), set()).add(
                    (finding.invariant, finding.rule))

        new_rows = ({a["row"] for a in batch.added}
                    | {u["canonical_row"] for u in batch.updated}
                    | {shifted(r["canonical_row"]) for r in batch.repoints})
        # A repoint changes identity fields on a row that already existed, so a
        # finding of the same kind that row already carried is not this batch's
        # doing. An appended row has no baseline entry, so nothing is excused
        # there and ordinary batches behave exactly as before.
        introduced = [
            f for f in after_result.findings
            if f.row in new_rows and (f.invariant, f.rule) not in carried.get(f.row, set())
        ]
        regressions = {
            inv: count - batch.baseline["by_invariant"].get(inv, 0)
            for inv, count in after_result.by_invariant().items()
            if count > batch.baseline["by_invariant"].get(inv, 0)
        }
        if introduced or regressions:
            batch.rejected = [f.as_dict() for f in introduced]
            raise IntegrationError(
                f"batch introduces {len(introduced)} invariant finding(s) "
                f"and regresses {regressions}; rolling back")

        # -- registry: the derived columns are a snapshot of canonical state --
        # `degree` and `roles` in the registry are generated, so they are
        # rebuilt here for every row. INT-20260730-001 recomputed ten nodes
        # without resyncing them, and that drift is corrected by this batch.
        derived = {n["id"]: n for n in graph.nodes}
        if luck or focus_0116 or focus_0118 or dec_0119 or dec_0120 or dec_0121 or dec_0122 or dec_0123:
            affected = {e[k] for e in verifications[0].rows for k in ("source_id", "target_id")}
        for row in ([] if bounded or joint else registry.rows):
            if (luck or focus_0116 or focus_0118 or dec_0119 or dec_0120 or dec_0121 or dec_0122 or dec_0123) and row.values["id"] not in affected:
                continue
            if focus and row.values["id"] not in {"spell_sending", "spell_shapechange"}:
                continue
            node = derived.get(row.values["id"])
            fresh = {"degree": node["degree"] if node else "0",
                     "roles": node["roles"] if node else ""}
            if dec_0123:
                # Preserve the historical registry offset, including Armor.
                delta = int(node["degree"]) - int(before_nodes[node["id"]]["degree"])
                fresh = {"degree": str(int(row.values["degree"]) + delta), "roles": row.values["roles"]}
            changed = {f: {"from": row.values[f], "to": fresh[f]}
                       for f in ("degree", "roles") if row.values[f] != fresh[f]}
            if changed and row.values["id"] not in registered:
                batch.registry_resync.append({"id": row.values["id"], **changed})
            row.values.update(fresh)

        # -- steps 10, 12: write canonical, then recount from disk -----------
        if not dry_run:
            graph.save(paths)
            if not bounded:
                registry.save(paths.registry)
            reloaded = CanonicalGraph.load(paths)
            if len(reloaded.edges) != len(graph.edges) or len(reloaded.nodes) != len(graph.nodes):
                raise IntegrationError("post-write reread does not match in-memory counts")
            declared = (sum(len(v.operations.added_rows) for v in verifications)
                        - len(batch.removals))
            actual = len(reloaded.edges) - pre_counts["edges"]
            if declared != actual:
                raise IntegrationError(
                    f"count drift: bundles declare a net {declared} row(s), "
                    f"canonical changed by {actual}")
            reloaded_registry = Registry.load(paths.registry)
            # A replacement retires one ID and registers one, so it is net zero.
            # A v2 merge retires N and registers one, so it is net (1 - N).
            merge_delta = sum(1 - len(m["retired"]) for m in batch.node_merges)
            expected_registry = (pre_counts["registry"] + len(batch.registrations)
                                 + merge_delta - len(batch.node_retirements))
            if len(reloaded_registry.rows) != expected_registry:
                raise IntegrationError(
                    f"registry drift: expected {expected_registry} row(s), "
                    f"found {len(reloaded_registry.rows)}")
            missing = reloaded.node_ids - reloaded_registry.ids
            if bounded or joint or focus or luck or focus_0116 or focus_0118 or dec_0119 or dec_0120 or dec_0121 or dec_0122 or dec_0123:
                if (missing != {"item_weapon", "spell_control_water"}
                        or reloaded.node_ids != (expected_nodes if (luck or focus_0118 or dec_0119 or dec_0120 or dec_0121) else set(pre_nodes))
                        or (bounded and pre_checksum(paths.registry) != pre_counts["registry_checksum"])):
                    raise IntegrationError("Shadowdark registry or node identity drift")
            elif missing:
                raise IntegrationError(
                    f"{len(missing)} graph node(s) are absent from the registry: "
                    f"{sorted(missing)[:5]}")

        batch.post_counts = {
            "edges": len(graph.edges),
            "nodes": len(graph.nodes),
            "registry": len(registry.rows),
            "edges_checksum": pre_checksum(paths.edges) if not dry_run else None,
            "nodes_checksum": pre_checksum(paths.nodes) if not dry_run else None,
            "graph_json_checksum": pre_checksum(paths.graph_json) if not dry_run else None,
            "registry_checksum": pre_checksum(paths.registry) if not dry_run else None,
        }
        batch.snapshot = transaction.snapshot.as_dict(root)
        if not dry_run and record_writer is not None:
            # Terminal records are part of successful completion. A failed
            # publisher must raise while canonical rollback is still possible.
            record_writer(batch)

    return batch
