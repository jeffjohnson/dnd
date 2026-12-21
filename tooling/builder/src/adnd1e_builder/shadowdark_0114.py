"""Bounded Builder for DEC-2026-0114 assertion replacement (SD CSV line 876).

Read-only by default and under --check. Only --publish runs the Builder suite,
stages/schema-validates outputs, runs create-only preflight, and writes:
  - books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0114-r01.edges.csv
  - build/reports/GUP-MIG-DEC-2026-0114-r01.validation.json
  - books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0114-r01.yaml
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import jsonschema
import yaml

from artifact_io import (
    Output,
    artifact_schemas,
    digest,
    json_bytes,
    publish,
    validate_outputs,
    verify_inputs,
)
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import Degrees, rebuild_nodes
from shadowdark import retrieval, taxonomy
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_book_edges
from .cli import run_tests
from .compiler import TOOL_NAME, TOOL_VERSION
from .decision_migration import DecisionMigration, RowChange, to_gup, validation_report
from .emit import _dump, _rows_csv, preflight_create_only

ROOT = taxonomy.ROOT
BASE = ROOT / "rulesets/shadowdark"
BOOKS = ROOT / "books/shadowdark"
DECISION_ID = "DEC-2026-0114"
DECISION_PIN = "f0cab6369908477fe9697b804b3ff01814facf874b50111662908a3d167e233b"
LINEAGE_ID = "MIG-DEC-2026-0114"
GUP_ID = f"GUP-{LINEAGE_ID}-r01"
ALLOWED_DELTA_FIELDS = frozenset({"target_id", "target_label", "section"})
FOCUS_DURATION_RE = re.compile(r"\*\*Duration:\*\*\s*\n?\s*Focus\b", re.I)
INSTANT_DURATION_RE = re.compile(r"\*\*Duration:\*\*\s*\n?\s*Instant\b", re.I)


def require(ok: bool, message: object) -> None:
    if not ok:
        raise ValueError(str(message))


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def load_inputs(root: Path = ROOT) -> tuple[dict, dict[str, str]]:
    """Verify DEC-2026-0114, INT-20261220-001 baseline, Validator release, and all pinned inputs."""
    base = root / "rulesets/shadowdark"
    dec_path = base / f"escalations/decisions/{DECISION_ID}.yaml"
    raw = dec_path.read_bytes()
    require(digest(raw) == "sha256:" + DECISION_PIN, f"{DECISION_ID} checksum mismatch")
    doc = yaml.safe_load(raw)
    require(doc.get("id") == DECISION_ID and doc.get("status") == "approved", f"{DECISION_ID} not approved")

    pins: dict[str, str] = {dec_path.relative_to(root).as_posix(): digest(raw)}
    for item in [*doc["evidence"], *doc["baseline"].values()]:
        existing = pins.setdefault(item["path"], item["checksum"])
        require(existing == item["checksum"], f"Conflicting pin for {item['path']}")

    # Also verify CS1-CS3 passages match the live integrated manifest (INT-20261220-001)
    verify_inputs(root, pins)

    # Confirm Validator approval record explicitly approves SD r01 and matches passages.jsonl
    val_entry = next(
        (e for e in doc["evidence"] if e.get("role") == "validator_approval"),
        None,
    )
    require(val_entry is not None, "Missing validator_approval evidence in Decision")
    val_doc = json.loads((root / val_entry["path"]).read_bytes())
    require(
        (val_doc.get("review") or {}).get("disposition") == "approved",
        f"Validator release not approved: {val_entry['path']}",
    )
    require(
        val_doc.get("passages", {}).get("checksum") == pins["books/shadowdark/sd/jsonl/passages.jsonl"],
        "Validator release passage checksum disagrees with Decision pin",
    )
    require(
        val_doc.get("replay_errors") == [],
        f"Validator release has replay_errors: {val_doc.get('replay_errors')}",
    )
    return doc, pins


def _check_focus_sources(passages: dict[str, dict], projected_edges: list[dict]) -> dict:
    """Verify SD p. 50 Focus/Duration, p. 70 Sending/Shapechange, and all 24 Core Focus spells."""
    p_sending = passages.get("shadowdark:SD:magic:spells:sending")
    p_shapechange = passages.get("shadowdark:SD:magic:spells:shapechange")
    require(p_sending is not None and p_sending["page_start"] == 70, "Missing SD p. 70 Sending passage")
    require(p_shapechange is not None and p_shapechange["page_start"] == 70, "Missing SD p. 70 Shapechange passage")
    require(bool(INSTANT_DURATION_RE.search(p_sending["text"])), "Sending passage is not Instant")
    require(bool(FOCUS_DURATION_RE.search(p_shapechange["text"])), "Shapechange passage is not Focus")

    # Verify SD p. 50 defines Duration / Focus
    p50_text = "\n".join(
        p["text"]
        for p in passages.values()
        if p["citation_code"] == "SD" and p["page_start"] <= 50 <= p["page_end"]
    )
    require("Duration" in p50_text and "Focus" in p50_text, "SD p. 50 does not establish Focus duration")

    focus_spell_sections = sorted(
        p["section"].strip().upper()
        for p in passages.values()
        if p["citation_code"] == "SD"
        and p["unit_type"] == "spell"
        and FOCUS_DURATION_RE.search(p["text"])
    )
    focus_edge_sections = sorted(
        e["section"].strip().upper()
        for e in projected_edges
        if e["book"] == "SD"
        and e["source_id"] == "rule_focus"
        and e["edge_type"] == "FEEDS_INTO"
        and e["aspect"] == "sustained duration"
    )
    require(
        len(focus_spell_sections) == 24 and focus_spell_sections == focus_edge_sections,
        f"Core Focus spell mismatch: passages={len(focus_spell_sections)}, edges={len(focus_edge_sections)}",
    )
    return {
        "core_focus_spells": len(focus_spell_sections),
        "core_focus_edges": len(focus_edge_sections),
        "sending_duration": "Instant",
        "shapechange_duration": "Focus",
    }


def validate_replacement_plan(
    doc: dict,
    graph: CanonicalGraph,
    registry: Registry,
    passages: dict[str, dict],
    root: Path = ROOT,
) -> tuple[RowChange, dict, dict]:
    """Validate the bounded assertion_replacements entry against baseline & schemas (fail-closed)."""
    cm = doc.get("canonical_migration") or {}
    replacements = cm.get("assertion_replacements") or []
    require(len(replacements) == 1, f"Expected exactly 1 assertion replacement, found {len(replacements)}")
    entry = replacements[0]

    canonical_row = int(entry["canonical_row"])
    idx = canonical_row - 2
    require(0 <= idx < len(graph.edges), f"Canonical row {canonical_row} out of range")

    before = dict(entry["before"])
    after = dict(entry["after"])
    current = dict(graph.edges[idx])

    # 1. Exact full 18-column before-image match (reject drift)
    differing_before = [k for k in current if current.get(k, "") != before.get(k, "")]
    require(not differing_before, f"Row {canonical_row} drifted from before-image on {differing_before}")
    require(set(before) == set(current) == set(after), "Row column set mismatch")

    # 2. Schema-validate replacement row
    edge_schema = json.loads((root / "schemas/shadowdark/graph/edge.schema.json").read_bytes())
    jsonschema.Draft202012Validator(edge_schema).validate(after)

    # 3. Exact 3-field delta bound: target_id, target_label, section only
    delta = {k: (before[k], after[k]) for k in before if before[k] != after[k]}
    require(
        set(delta) == ALLOWED_DELTA_FIELDS,
        f"Expected exact field delta {sorted(ALLOWED_DELTA_FIELDS)}, got {sorted(delta)}",
    )
    require(
        after["target_id"] in registry.ids and before["target_id"] in registry.ids,
        "Both spell nodes must already exist in registry",
    )

    # 4. Bind both retired and successor assertion IDs; reject existing successor key
    retired_id = compute_assertion_id("shadowdark", before)
    successor_id = compute_assertion_id("shadowdark", after)
    require(retired_id == entry["retired_assertion_id"], f"Retired assertion ID mismatch: {retired_id}")
    require(successor_id == entry["successor_assertion_id"], f"Successor assertion ID mismatch: {successor_id}")
    require(retired_id != successor_id, "Replacement must change assertion identity")

    existing_ids = {compute_assertion_id("shadowdark", r): i + 2 for i, r in enumerate(graph.edges)}
    require(len(existing_ids) == len(graph.edges), "Baseline assertion IDs not unique")
    require(
        successor_id not in existing_ids,
        f"Successor assertion ID {successor_id} already exists at row {existing_ids.get(successor_id)}",
    )

    # 5. Verify target passage exists
    passage_id = entry["source_passage_id"]
    require(passage_id in passages, f"Target passage {passage_id} missing from SD passages")

    row_change = RowChange(
        canonical_row=canonical_row,
        canonical_index=idx,
        kind="assertion_replacement",
        changes=delta,
        authority=DECISION_ID,
        before=before,
        note=(
            f"Retire {retired_id} ({before['target_id']}/{before['section']}) and replace with "
            f"{successor_id} ({after['target_id']}/{after['section']}) per {DECISION_ID}"
        ),
    )
    mapping = {
        "canonical_row": canonical_row,
        "retired_assertion_id": retired_id,
        "successor_assertion_id": successor_id,
        "source_passage_id": passage_id,
        "fields_changed": sorted(delta),
        "changes": {k: {"from": v[0], "to": v[1]} for k, v in sorted(delta.items())},
        "before": before,
        "after": after,
    }
    return row_change, mapping, entry


def project(doc: dict, root: Path = ROOT) -> tuple[RowChange, dict, dict]:
    """Run complete in-memory projection and verify all DEC-2026-0114 acceptance tests."""
    base = root / "rulesets/shadowdark"
    books = root / "books/shadowdark"
    graph = CanonicalGraph.load(CanonicalPaths(root, "shadowdark"))
    registry = Registry.load(base / "registries/nodes.csv")
    passages: dict[str, dict] = {}
    for code in retrieval.BOOKS:
        path = books / code.lower() / "jsonl/passages.jsonl"
        for p in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
            passages[p["passage_id"]] = p

    row_change, mapping, _entry = validate_replacement_plan(doc, graph, registry, passages, root=root)

    # Snapshot pre-state for exact delta & preservation checks
    before_ids = [compute_assertion_id("shadowdark", r) for r in graph.edges]
    before_nodes_order = [n["id"] for n in graph.nodes]
    before_nodes_map = {n["id"]: dict(n) for n in graph.nodes}
    before_reg_rows = {r.values["id"]: dict(r.values) for r in registry.rows}
    labels = {n["id"]: n["label"] for n in graph.nodes}
    kinds = {n["id"]: n["kind"] for n in graph.nodes}
    subtypes = {n["id"]: n["subtype"] for n in graph.nodes}

    # Apply the single bounded replacement in memory
    graph.edges[row_change.canonical_index] = dict(mapping["after"])
    after_ids = [compute_assertion_id("shadowdark", r) for r in graph.edges]
    unchanged_ids = set(before_ids) & set(after_ids)
    require(len(unchanged_ids) == 1808, f"Expected 1808 unchanged IDs, got {len(unchanged_ids)}")
    require(set(before_ids) - set(after_ids) == {mapping["retired_assertion_id"]}, "Retired ID delta mismatch")
    require(set(after_ids) - set(before_ids) == {mapping["successor_assertion_id"]}, "Successor ID delta mismatch")
    require(len(set(after_ids)) == len(after_ids) == 1809, "Projected assertion IDs not unique")

    # Focus source & 24-spell parity check
    focus_audit = _check_focus_sources(passages, graph.edges)

    # Rebuild canonical nodes preserving Graph 1.3 schema, subtype values, and exact node order
    rebuilt = rebuild_nodes(graph.edges, labels, kinds, {}, tier2_enabled=False)
    rebuilt_by_id = {n["id"]: n for n in rebuilt}
    require(set(rebuilt_by_id) == set(before_nodes_order), "Canonical node ID set changed")
    graph.nodes = []
    for nid in before_nodes_order:
        node = dict(rebuilt_by_id[nid])
        node["subtype"] = subtypes[nid]
        graph.nodes.append(node)

    # Refresh ONLY the two affected registry degree values from recomputed canonical degrees
    degrees = Degrees(graph.edges, tier2_enabled=False)
    affected_nodes = {"spell_sending", "spell_shapechange"}
    for r in registry.rows:
        if r.values["id"] in affected_nodes:
            r.values["degree"] = str(degrees.degree(r.values["id"]))

    # Verify exact derived_effects declared in DEC-2026-0114 and zero drift on all other nodes
    derived = doc["derived_effects"]
    after_nodes_map = {n["id"]: n for n in graph.nodes}
    after_reg_rows = {r.values["id"]: dict(r.values) for r in registry.rows}
    for nid in before_nodes_order:
        if nid not in affected_nodes:
            require(after_nodes_map[nid] == before_nodes_map[nid], f"Unaffected canonical node changed: {nid}")
    for nid, before_r in before_reg_rows.items():
        if nid not in affected_nodes:
            require(after_reg_rows[nid] == before_r, f"Unaffected registry row changed: {nid}")
    for nid, expected in derived.items():
        bn, an = before_nodes_map[nid], after_nodes_map[nid]
        br, ar = before_reg_rows[nid], after_reg_rows[nid]
        require([int(bn["degree"]), int(an["degree"])] == expected["degree"], f"{nid} degree mismatch")
        require([int(bn["core_degree"]), int(an["core_degree"])] == expected["core_degree"], f"{nid} core_degree")
        require([int(bn["in_degree"]), int(an["in_degree"])] == expected["in_degree"], f"{nid} in_degree")
        require([int(br["degree"]), int(ar["degree"])] == expected["registry_degree"], f"{nid} registry_degree")
        require(an["subtype"] == bn["subtype"] and an["kind"] == bn["kind"], f"{nid} kind/subtype drifted")

    # Graph invariants + Graph 1.3 node schema + export roundtrip + SD-013 + 4-book links + cross-book evidence
    vocab = vocabulary.load_vocabulary(root, "shadowdark")
    general = json.loads((base / "registries/general_rules.json").read_bytes())
    inv_result = invariants.check(
        graph.edges, graph.nodes, vocab.prefixes, set(general), list(graph.edges[0]), vocab
    )
    require(not inv_result.findings, f"Graph invariant findings: {inv_result.findings[:3]}")

    node_schema = jsonschema.Draft202012Validator(
        json.loads((root / "schemas/shadowdark/graph/node-1.3.schema.json").read_bytes())
    )
    link_stats: dict[str, dict] = {}
    all_linked_ids: list[str] = []
    with TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        paths = CanonicalPaths(tmp_path, "shadowdark")
        graph.save(paths)
        reg_tmp = tmp_path / "nodes.csv"
        registry.save(reg_tmp)
        require(Registry.load(reg_tmp).rows == registry.rows, "Registry roundtrip mismatch")
        export = json.loads(paths.graph_json.read_bytes())
        require(export["meta"]["schema_version"] == "1.3", "Expected Graph schema_version 1.3")
        for node in export["nodes"]:
            node_schema.validate(node)
        require(
            export == graph.to_graph_json()
            and CanonicalGraph.load(paths).nodes == graph.nodes
            and CanonicalGraph.load(paths).edges == graph.edges,
            "Canonical export parity mismatch",
        )
        for code in retrieval.BOOKS:
            links, report = link_book_edges(
                code.lower(),
                paths.edges,
                books / code.lower() / "jsonl/passages.jsonl",
                tmp_path / f"{code.lower()}_links.jsonl",
                tmp_path / f"{code.lower()}_report.json",
            )
            summary = report["summary"]
            require(
                not any(
                    summary[k]
                    for k in ("citation_defects", "source_conflicts", "unresolved_edges", "semantic_warnings")
                ),
                f"{code} projected link defects: {summary}",
            )
            if code == "SD":
                by_aid = {r["assertion_id"]: r for r in links}
                require(mapping["retired_assertion_id"] not in by_aid, "Retired assertion ID still linked")
                new_link = by_aid.get(mapping["successor_assertion_id"])
                require(
                    new_link is not None
                    and new_link["passage_id"] == mapping["source_passage_id"]
                    and new_link["match_status"] == "exact_page_section"
                    and "semantic_warning" not in new_link,
                    f"Successor assertion link unexpected: {new_link}",
                )
            link_stats[code] = summary
            all_linked_ids.extend(r["assertion_id"] for r in links)

    require(len(set(all_linked_ids)) == len(all_linked_ids) == 1809, "All 1,809 assertions must link")

    evidence = retrieval.build_evidence(
        graph.edges,
        graph.node_labels(),
        [p for p in passages.values() if p["citation_code"] in retrieval.SHARED_BOOKS],
    )
    require(len(evidence) == 41, f"Expected 41 cross-book evidence records, got {len(evidence)}")
    tier_queries = 0
    for nid in sorted({e["source_node_id"] for e in evidence}):
        for books_filter in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_tier(evidence, nid, books_filter)
            require(bool(ans["tier"]) and not ans["conflicts"], f"Shared tier lookup failed for {nid}")
            tier_queries += 1
    require(tier_queries == 30, f"Expected 30 shared tier queries, ran {tier_queries}")

    # Verify SD-013 override edges remain clean (empty general_rule_id)
    sd_overrides = [e for e in graph.edges if e["edge_type"] == "OVERRIDES"]
    require(all(not e["general_rule_id"] for e in sd_overrides), "SD-013 OVERRIDES general_rule_id check failed")

    projected_summary = {
        "graph_schema_version": "1.3",
        "assertion_ids_total": 1809,
        "assertion_ids_unchanged": 1808,
        "assertion_ids_retired": 1,
        "assertion_ids_created": 1,
        "nodes_total": len(graph.nodes),
        "registry_total": len(registry.rows),
        "derived_effects_verified": derived,
        "focus_audit": focus_audit,
        "links": link_stats,
        "cross_book_evidence": len(evidence),
        "shared_tier_queries": tier_queries,
        "sd_013_overrides_verified": len(sd_overrides),
        "invariant_findings": 0,
    }
    return row_change, mapping, projected_summary


def build_outputs(
    doc: dict,
    pins: dict[str, str],
    projection: tuple[RowChange, dict, dict],
    tests: dict,
    root: Path = ROOT,
) -> tuple[list[Output], list[Path]]:
    """Build deterministic GUP YAML, replacement edges CSV, and validation report bytes."""
    row_change, mapping, projected_summary = projection
    base = root / "rulesets/shadowdark"
    books = root / "books/shadowdark"
    gup_path = books / f"sd/artifacts/gup/{GUP_ID}.yaml"
    csv_path = gup_path.with_suffix(".edges.csv")
    report_rel = f"build/reports/{GUP_ID}.validation.json"

    env = {
        k: doc[k]
        for k in (
            "ruleset_id",
            "book_id",
            "source_id",
            "packet_id",
            "constitution_version",
            "revision",
            "supersedes",
        )
    }
    env.update(lineage_id=LINEAGE_ID, validation_report=report_rel)
    for prefix, name in (("canonical", "canonical_edges"), ("registry", "nodes_registry")):
        b = doc["baseline"][name]
        env[f"{prefix}_source"] = b["path"]
        env[f"{prefix}_checksum"] = b["checksum"]
        env[f"{prefix}_rows_read"] = b["rows"]

    dec_rel = (base / f"escalations/decisions/{DECISION_ID}.yaml").relative_to(root).as_posix()
    plan = DecisionMigration(
        decisions=[DECISION_ID],
        decision_inputs=[{"id": DECISION_ID, "path": dec_rel, "checksum": pins[dec_rel]}],
        row_changes=[row_change],
        field_migration=False,
    )
    plan.counts = {
        "decisions": 1,
        "nodes_added": 0,
        "nodes_relabelled": 0,
        "nodes_replaced": 0,
        "nodes_merged": 0,
        "retired_by_merge": 0,
        "endpoint_repoints": 0,
        "label_normalizations": 0,
        "endpoint_labels_normalized": 0,
        "citation_corrections": 0,
        "rows_removed": 0,
        "canonical_row_net_change": 0,
        "edge_field_updates": 0,
        "assertion_replacements": 1,
        "identity_changes": 1,
        "fields_changed": len(row_change.changes),
    }

    for code in retrieval.BOOKS:
        p_path = books / code.lower() / "jsonl/passages.jsonl"
        lines = p_path.read_text(encoding="utf-8").splitlines()
        first = json.loads(lines[0])
        plan.book_sources.append(
            {
                "path": p_path.relative_to(root).as_posix(),
                "checksum": digest(p_path.read_bytes()),
                "role": "source_replay_input",
                "book_id": first["book_id"],
                "source_id": first["source_id"],
                "passages": len(lines),
            }
        )

    csv_text = _rows_csv([mapping["after"]])
    require(list(csv.DictReader(io.StringIO(csv_text))) == [mapping["after"]], "Replacement CSV roundtrip failed")
    csv_bytes = csv_text.encode("utf-8")

    op_index = {
        "additions": [],
        "pending_additions": [],
        "updates": [
            {
                "csv_row": 1,
                "canonical_row": row_change.canonical_row,
                "ref": mapping["retired_assertion_id"],
                "successor_ref": mapping["successor_assertion_id"],
                "changes": {
                    k: {"canonical": v[0], "patch": v[1]}
                    for k, v in sorted(row_change.changes.items())
                },
            }
        ],
    }
    op_index_sha = digest(
        json.dumps(op_index, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )

    components = {
        "edge_csv": csv_path.relative_to(root).as_posix(),
        "edge_csv_checksum": digest(csv_bytes),
        "edge_csv_rows": 1,
        "operation_index_checksum": op_index_sha,
        "operation_index_encoding": (
            "UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline"
        ),
    }
    provenance_extra = {
        "registry_source": env["registry_source"],
        "registry_checksum": env["registry_checksum"],
        "registry_rows_read": env["registry_rows_read"],
        "integrated_baseline": "rulesets/shadowdark/manifests/INT-20261220-001.json",
        "integrated_baseline_checksum": pins["rulesets/shadowdark/manifests/INT-20261220-001.json"],
        "nodes_baseline": "rulesets/shadowdark/canonical/nodes_master.csv",
        "nodes_baseline_checksum": pins["rulesets/shadowdark/canonical/nodes_master.csv"],
        "graph_baseline": "rulesets/shadowdark/canonical/graph.json",
        "graph_baseline_checksum": pins["rulesets/shadowdark/canonical/graph.json"],
        "validator_approval": "books/shadowdark/sd/jsonl/validations/sd-steward-intake/r01.json",
        "validator_approval_checksum": pins["books/shadowdark/sd/jsonl/validations/sd-steward-intake/r01.json"],
        "book_sources": plan.book_sources,
    }
    replacement_record = {
        "canonical_row": mapping["canonical_row"],
        "retired_assertion_id": mapping["retired_assertion_id"],
        "successor_assertion_id": mapping["successor_assertion_id"],
        "source_passage_id": mapping["source_passage_id"],
        "fields_changed": mapping["fields_changed"],
        "derived_effects": doc["derived_effects"],
    }

    args = (plan, GUP_ID, env, {"name": TOOL_NAME, "version": TOOL_VERSION}, tests)
    report = validation_report(*args)
    report.update(
        components,
        **provenance_extra,
        assertion_replacements=[replacement_record],
        derived_effects=doc["derived_effects"],
        projected_summary=projected_summary,
    )
    report_bytes = json_bytes(report)
    env["validation_report_checksum"] = digest(report_bytes)

    gup = to_gup(*args)
    gup.update(components)
    gup["provenance"].update(provenance_extra)
    gup["canonical_changes"][0].update(
        retired_assertion_id=mapping["retired_assertion_id"],
        successor_assertion_id=mapping["successor_assertion_id"],
        source_passage_id=mapping["source_passage_id"],
        after=mapping["after"],
    )
    gup["assertion_replacements"] = [replacement_record]
    gup["derived_effects"] = doc["derived_effects"]
    gup["operation_index"] = op_index
    gup["handoff"]["reason"] = (
        "1 bounded assertion replacement on SD CSV line 876 (rule_focus FEEDS_INTO spell_sending -> "
        "spell_shapechange; target_id, target_label, section) retiring 618f8238… and creating 2d6a3289… "
        "under DEC-2026-0114. Independent Graph Reviewer approval required before Integrator rehearsal."
    )

    files = [
        Output(csv_path, csv_bytes),
        Output(root / report_rel, report_bytes),
        Output(gup_path, _dump(gup).encode("utf-8"), artifact_schemas(root, "gup", "shadowdark")),
    ]
    companions = [gup_path.with_suffix(ext) for ext in (".pending.csv", ".blocked.csv", ".nodes.csv")]
    return files, companions


def check_published(
    doc: dict, pins: dict[str, str], projection: tuple[RowChange, dict, dict], root: Path = ROOT
) -> None:
    """Reproduce published GUP/CSV/report bytes without writing any files."""
    report_path = root / f"build/reports/{GUP_ID}.validation.json"
    tests = json.loads(report_path.read_bytes())["test_result"]
    require(
        tests.get("ran")
        and tests.get("passed")
        and tests.get("tests", 0) > tests.get("skipped", 0)
        and not (tests.get("failures") or tests.get("errors")),
        "Invalid Builder test record in validation report",
    )
    files, companions = build_outputs(doc, pins, projection, tests, root=root)
    require(not any(p.exists() for p in companions), f"Unexpected sidecar: {[p for p in companions if p.exists()]}")
    for item in files:
        require(item.path.read_bytes() == item.content, f"Proposal drift at {item.path}")
    errors = validate_outputs(root, files)
    require(not errors, errors[:3])
    verify_inputs(root, pins)
    print(f"{GUP_ID} reproduces exactly")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    doc, pins = load_inputs(ROOT)
    projection = project(doc, ROOT)
    print(json.dumps(projection[2], indent=2))
    if args.check:
        check_published(doc, pins, projection, ROOT)
    if args.publish:
        tests = run_tests(ROOT / "tooling/builder/tests")
        require(tests.get("passed") and tests.get("tests"), tests)
        files, companions = build_outputs(doc, pins, projection, tests, root=ROOT)
        preflight_create_only([f.path for f in files] + companions, GUP_ID)
        print(publish(ROOT, files, companions=companions, expected_inputs=pins))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
