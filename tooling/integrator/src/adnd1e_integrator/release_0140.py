"""Bounded DEC-2026-0140 joint companion release (DEL + CSV). Run as a module, defaulting to isolated verification."""
import argparse
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile

from artifact_io import (
    Output, artifact_schemas, json_bytes, load_mapping, publish,
    validate_content, validate_outputs, verify_inputs,
)
from adnd1e_builder import shadowdark_0140 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .canonical import CanonicalGraph, CanonicalPaths, Registry, read_csv_rows
from .checksums import checksum_file, checksum_bytes
from .integrate import IntegrationError, integrate as run_integrate, verify_bundle
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

ROOT = plan.ROOT
BASE = "ee56dfc1e701a2780b361044051b9178b67541f7"
BUILDER_HEAD = "b24bb66176d752ca530629c29a9f4d79b3e016b3"
HEAD = "d64938462c73c13980dcfc063c5a49c537ffa0bb"
BRANCH = "rotation/shadowdark-sd-p14-starting-level"
IDS = [f"APPROVED-{gid}-r01" for gid in plan.IDS]
PINS = dict(zip(IDS, [
    "sha256:be40f92d37016bc20661ce0c73bde37fdd305de52bf735231fb6d5048e03541e",
    "sha256:1f53b37b8c7af76b743d9b979f6b2ce6b85cac29171373cae23816552722ead7",
]))
REV_IDS = [f"REV-{gid}-r01" for gid in plan.IDS]
REV_PINS = dict(zip(REV_IDS, [
    "sha256:d845abc0036c9c81153eb970d21248bc535a0c8bd7a82a99a7c30da0f3caf7dc",
    "sha256:d81fa68d7bedceb2b1f8a7ecba23e2fd309f0ca556510b7967b78fa44f7971f6",
]))
ART = plan.ART
AUDIT = ART / "evidence/REV-DEC-2026-0140-r01/r01"
SCOPE = AUDIT / "scope.txt"
SELF = Path(__file__).relative_to(ROOT)
INTEGRATE_MOD = Path("tooling/integrator/src/adnd1e_integrator/integrate.py")
GUARD_TEST = Path("tooling/reviewer/tests/test_november6_audit_regressions.py")
LINKS_TEST = Path("tooling/tests/test_shadowdark_edge_links.py")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def guard():
    status_lines = {l.strip() for l in git("status", "--porcelain").splitlines() if l.strip()}
    allowed = {f"?? {SELF}", f"M {INTEGRATE_MOD}", f"M {GUARD_TEST}", f"M {LINKS_TEST}"}
    require(
        git("branch", "--show-current") == BRANCH
        and git("rev-parse", "HEAD") == HEAD
        and git("rev-parse", "HEAD^") == BUILDER_HEAD
        and git("rev-parse", "main") == git("merge-base", "main", "HEAD") == BASE
        and status_lines.issubset(allowed)
        and f"?? {SELF}" in status_lines,
        ("Branch or working tree drift", sorted(status_lines)),
    )
    require(max((ROOT / SD / "manifests").glob("INT-*.json")) == ROOT / plan.BASE, "Unexpected release")


def admit():
    guard()
    q = ready_queue(ROOT, "shadowdark", list(BOOKS))
    bundles = sorted(q["ready"], key=lambda b: b.bundle_id)
    require(
        not q["queue_integrity"]
        and [b.bundle_id for b in bundles] == IDS
        and "0140" not in str(q["diagnostics"]),
        ("Expected exact active DEC-2026-0140 pair", [b.bundle_id for b in bundles], q["queue_integrity"]),
    )

    # Guard standalone generic dispatch on CSV alone, DEL alone, and unguarded pair before any write
    for bad_batch in ([bundles[0]], [bundles[1]], list(bundles)):
        try:
            run_integrate(ROOT, "shadowdark", bad_batch, dry_run=True)
        except IntegrationError as exc:
            require("DEC-2026-0140 requires the bounded joint runner" in str(exc), str(exc))
        else:
            raise ValueError(f"Generic integrate() failed to reject {[b.bundle_id for b in bad_batch]}")

    # Verify DEC-2026-0140 evidence: prior_implementation files match git HEAD (pre-Integrator);
    # all other evidence entries match live ROOT byte-for-byte.
    doc = load_mapping(ROOT / plan.DEC)
    live_ev_pins = {}
    for ev in doc["evidence"]:
        if ev.get("role") == "prior_implementation":
            head_bytes = subprocess.check_output(["git", "show", f"HEAD:{ev['path']}"], cwd=ROOT)
            require(checksum_bytes(head_bytes) == ev["checksum"], ("prior_implementation HEAD drift", ev["path"]))
        else:
            live_ev_pins[ev["path"]] = ev["checksum"]
    verify_inputs(ROOT, live_ev_pins)

    projection = json.loads((ROOT / plan.JOINT).read_bytes())
    report = json.loads((ROOT / plan.REPORTS[0]).read_bytes())
    files = plan.outputs(projection, report["test_result"])
    require(
        not validate_outputs(ROOT, files) and all(f.path.read_bytes() == f.content for f in files),
        "Builder companion reproduction drift",
    )

    plan.verify_constitution_1_11(ROOT)
    plan.verify_historical_releases(ROOT)

    seal = json.loads((ROOT / AUDIT / "seal.json").read_bytes())
    analyst_inv = json.loads((ROOT / AUDIT / "analyst.json").read_bytes())
    require(
        seal["actor"] == "blind_fresh_140"
        and seal["actor"] != analyst_inv["actor"]
        and seal["inventory_sha256"] == checksum_file(ROOT / AUDIT / "reviewer.json")[7:],
        "Fresh blind seal independence drift",
    )

    for i, b in enumerate(bundles):
        require(checksum_file(b.manifest_path) == PINS[b.bundle_id], ("Approval drift", b.bundle_id))
        require(checksum_file(b.review_path) == REV_PINS[REV_IDS[i]], ("Review drift", REV_IDS[i]))
        v = verify_bundle(b, ROOT)
        expected_checks = 18 if i == 0 else 26
        require(
            not v.blocking_failures
            and all(c.passed for c in v.checks)
            and len(v.checks) == expected_checks,
            (b.bundle_id, len(v.checks), expected_checks, [(c.name, c.detail) for c in v.checks if not c.passed]),
        )
        a, r = b.manifest, load_mapping(b.review_path)
        for file, kind in (
            (b.manifest_path, "approved-bundle"),
            (b.review_path, "review"),
            (ROOT / plan.DEC, "architect-decision"),
        ):
            errors = validate_content(file.read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
            require(not errors, (file, errors))

        audit = r["mechanical_coverage_reconciliation"]
        iv = r["independent_validation"]
        verify_inputs(ROOT, {
            x["path"]: x["checksum"]
            for x in [*a["components"], *a["authority_decisions"], *r["decision_inputs"], *iv["inputs"], *audit["evidence"]]
        })
        require(
            a["companion_bundle_id"] == IDS[1 - i]
            and a["companion_review_id"] == REV_IDS[1 - i]
            and a["standalone_release"] is False
            and r["companion_bundle_id"] == IDS[1 - i]
            and r["companion_review_id"] == REV_IDS[1 - i]
            and r["standalone_release"] is False
            and a["authority"] == [plan.KEY]
            and r["authority"] == [plan.KEY]
            and a["constitution_version"] == "1.11"
            and r["constitution_version"] == "1.11"
            and a["joint_projection"] == r["joint_projection"]
            and a["joint_projection"]["path"] == str(plan.JOINT)
            and a["joint_projection"]["checksum"] == checksum_file(ROOT / plan.JOINT)
            and r["overall_disposition"] == "approved"
            and r["approval_ready"] is True
            and iv["branch"] == BRANCH
            and iv["predecessor"] == BUILDER_HEAD
            and iv["main"] == BASE
            and iv["blind_seal"] == seal
            and audit["analyst_findings"] == 64
            and audit["blind_findings"] == 120
            and audit["removal_tests"] == 24
            and audit["lines"] == 58,
            ("Joint companion metadata drift", b.bundle_id),
        )
        if i == 0:
            require(
                b.edges_path.read_bytes() == (ROOT / plan.CSV).read_bytes()
                and a["operation_index"] == projection["operations"]["index"]
                and a["node_operations"]["count"] == 0
                and len(r["row_decisions"]) == 5
                and all(d["disposition"] == "approved" for d in r["row_decisions"]),
                "CSV companion review drift",
            )
        else:
            require(
                a["artifact_kind"] == "decision_migration"
                and a["operation_model"] == "decision_migration_v1"
                and len(r["row_decisions"]) == 1
                and r["row_decisions"][0]["disposition"] == "approved"
                and r["row_decisions"][0]["before_verified"] is True
                and r["row_decisions"][0]["successor_refs"] == list(plan.RETIRED_SUCCESSORS),
                "DEL companion review drift",
            )

    require(
        bundles[0].review["mechanical_coverage_reconciliation"]
        == bundles[1].review["mechanical_coverage_reconciliation"],
        "Companion coverage reconciliation mismatch",
    )
    return bundles, bundles[0].review["mechanical_coverage_reconciliation"], projection


def hashes(report):
    return report["projected_files"]


def rebuild():
    """Apply L284 update -> L20 removal -> CSV rows 2-5 append atomically in isolated rehearsal."""
    require(ROOT.parent.name.startswith("sd140-"), "Expected isolated rehearsal checkout")
    report = json.loads((ROOT / plan.JOINT).read_bytes())
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    _, old_ev = retrieval.verified_snapshot()
    csv_app, del_app = [load_mapping(ROOT / ART / f"approved/{bid}.yaml") for bid in IDS]
    rows = read_csv_rows(ROOT / csv_app["components"][0]["path"])
    deletions = load_mapping(ROOT / del_app["components"][0]["path"])
    doc = load_mapping(ROOT / plan.DEC)
    _, _, lookup, _, _ = plan.validate_exports(report["inputs"])
    expected = plan.plan(doc, graph.edges, registry, lookup)
    require(
        expected["removals"] == report["operations"]["removals"]
        and [dict(u, projected_link_status="exact_page_section") for u in expected["updates"]] == report["operations"]["updates"]
        and [dict(a, projected_link_status="exact_page_section") for a in expected["additions"]] == report["operations"]["additions"]
        and expected["index"] == report["operations"]["index"],
        "Operation drift against original baseline",
    )
    # Apply L284 update BEFORE L20 deletion shifts line numbers, then append CSV rows 2-5
    graph.edges = plan.replay(graph.edges, expected, csv_app["operation_index"], rows, deletions)
    affected = plan.rebuild(graph, registry, doc)
    require(affected == report["affected_endpoints"], "Endpoint degree delta drift")
    require(len(graph.edges) == 2034 and len(graph.nodes) == 767 and len(registry.rows) == 1060,
            (len(graph.edges), len(graph.nodes), len(registry.rows)))
    registry.save(paths.registry)
    graph.save(paths)
    for book in BOOKS:
        folder = ROOT / "books/shadowdark" / book
        dest = folder / "jsonl"
        link_book_edges(
            book, paths.edges, dest / "passages.jsonl", dest / "edge_passage_links.jsonl",
            dest / "edge_link_report.json", source_dir=folder / "packets/incoming",
        )
    ev_edges, shared = retrieval._snapshot(
        include_shared_duration=True,
        require_post_split=True,
        include_supplement_spell_lists=True,
    )
    require(
        ev_edges == graph.edges
        and len(shared) == 269
        and [dict(x, snapshot_sha256=report["projected_publication"]) for x in old_ev] == shared,
        "Prior 269 evidence records changed beyond snapshot rebinding",
    )
    retrieval.EVIDENCE.write_bytes(retrieval._serialize(shared).encode("utf-8"))
    verify_inputs(ROOT, hashes(report))


def verify_state(root, iid, report):
    verify_inputs(root, hashes(report))

    stage_env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(
            str(root / p) for p in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        ),
    )

    # Mechanical coverage check: 184 reconciled findings, 24 removal tests, 58 nonblank lines, 0 citation failures
    audit_out = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/mechanical_audit.py", "shadowdark",
         "--scope", str(SCOPE), "--check", str(AUDIT), "--summary"],
        cwd=root, env=stage_env,
    )
    audit_summary = json.loads(audit_out)
    require(
        audit_summary == json.loads((root / AUDIT / "check.json").read_bytes())
        and audit_summary["status"] == "structural_checks_passed"
        and audit_summary["assertions"] == 2034
        and audit_summary["nonblank_lines"] == 58
        and audit_summary["review"]["reconciled_findings"] == 184
        and audit_summary["review"]["removal_tests"] == 24
        and not audit_summary["citation_failures"]
        and audit_summary["zero_hit_passages"] == 0,
        audit_summary,
    )

    # Integrator CLI invariant & schema validation
    val = json.loads(subprocess.check_output(
        [sys.executable, "-B", "-m", "adnd1e_integrator.cli", "--ruleset-id", "shadowdark", "validate"],
        cwd=root, env=stage_env,
    ))
    require(not val["findings"] and val["edges"] == 2034 and val["nodes"] == 767, val)

    # Retrieval evidence snapshot check (269 records)
    ret = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/shadowdark/retrieval.py", "check"],
        cwd=root, env=stage_env, text=True,
    )
    require("269 evidence records" in ret, ret)

    # Importer preflight on staged/live release: selected_citations == 2034, CITATION == 2034, 0 defects/warnings
    preflight = json.loads(subprocess.check_output(
        [str(ROOT / "local-rag/.venv/bin/python"), "-B", "local-rag/build_database.py", "preflight"],
        cwd=root,
    ))
    require(
        preflight["integration"] == iid
        and preflight["counts"]["Assertion"] == 2034
        and preflight["counts"]["Entity"] == 767
        and preflight["counts"]["EVIDENCE"] == 269
        and preflight["counts"]["CITATION"] == 2034
        and preflight["selected_citations"] == 2034
        and preflight["citation_defects"] == 0
        and preflight["semantic_warnings"] == 0,
        preflight,
    )

    # Run BOTH Integrator-owned regression suites (November 6 + 0140 guards AND edge links + 90 unrestricted queries)
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest",
         "tooling.reviewer.tests.test_november6_audit_regressions",
         "tooling.tests.test_shadowdark_edge_links"],
        cwd=root, env=stage_env, check=True,
    )


def records(batch, iid, stamp, snapshot):
    pair, audit, report = batch
    prior = json.loads((ROOT / plan.BASE).read_bytes())
    manifest = SD / f"manifests/{iid}.json"
    validation = SD / f"reports/{iid}.validation.json"
    diff = SD / f"reports/{iid}.diff.md"
    scope = dict(
        schema_version="1.0",
        status="integrated",
        ruleset_id="shadowdark",
        constitution_version="1.11",
        revision=1,
        supersedes=None,
        integration_id=iid,
        handoff=dict(
            next_role="none",
            readiness="terminal",
            reason="Joint DEC-2026-0140 Packet 003 / SD p. 14 migration integrated atomically",
            blocking_ids=[],
        ),
    )
    bundles, terminals = [], {}
    for i, b in enumerate(pair):
        operations = (
            dict(updates=1, additions=4, pending_additions=0)
            if i == 0
            else dict(removals=1)
        )
        item = dict(
            book_id="sd",
            bundle_id=b.bundle_id,
            packet_id="cross-packet",
            review_id=b.review["id"],
            review_checksum=checksum_file(b.review_path),
            gup_id=plan.IDS[i],
            gur_id=None,
            rows_applied=5 if i == 0 else 1,
            operations=operations,
            components=b.component_records(ROOT)[:1] + b.manifest["components"],
        )
        bundles.append(item)
        path = ART / f"integrated/{iid}-{b.bundle_id}.json"
        terminals[path] = json_bytes(dict(**scope, **item, id=path.stem, integration_manifest=str(manifest)))

    counts = dict(
        before=prior["counts"]["after"],
        after=dict(edges=2034, nodes=767, registry=1060),
        edges_added=4,
        edges_updated=1,
        edges_removed=1,
        nodes_added=0,
        registered_activations=0,
        registry_added=0,
    )
    checks = [
        "signed sources, DEC-2026-0140, INT-20261225-003 and both approved companion pins",
        "standalone generic integrate() dispatch rejected for CSV, DEL, and unguarded pair",
        "verify_bundle passed 18 (CSV) + 26 (DEL) checks and Builder 6-file byte reproduction",
        "184 reconciled findings (64 Analyst + 120 blind_fresh_140), 58 nonblank lines, 24 direct paths, 90 unrestricted 6-node x 15-scope retrieval checks",
        "2034 assertions (2029 preserved byte-for-byte), 767 canonical nodes, 1060 registry rows (5 exact degree deltas)",
        "4 book link sets (2034 links, 0 multi_passage_shared, 0 exact_page_entity_match, 0 defects, 0 warnings, selected_citations == 2034), 269 rebound evidence records, importer preflight, and all three Integrator guards",
    ]
    release = dict(
        authority=[plan.KEY],
        approval_checksums=PINS,
        review_checksums=REV_PINS,
        decision_inputs=[report["decision_input"]],
        joint_projection=pair[0].manifest["joint_projection"],
        retired_identity_successors=report["operations"]["retired_identity_successors"],
        validator_release=prior["release"]["validator_release"],
        graph_version=prior["release"]["graph_version"],
        data=hashes(report),
        checks=checks,
        snapshot_before=prior["release"]["snapshot_after"],
        snapshot_after=report["projected_publication"],
        mechanical_coverage_check=audit,
        coverage=report["mechanical_coverage"],
        affected_endpoints=report["affected_endpoints"],
    )
    files = {
        ("registries/nodes.csv" if p == DATA[3] else p.name): dict(
            before=snapshot["files"][str(p)],
            after=release["data"][str(p)],
        )
        for p in DATA[:4]
    }
    main = dict(
        **scope,
        id=iid,
        integrated_at_utc=stamp,
        tool=dict(
            name="adnd1e-integrator.release_0140",
            version="1.0.0",
            checksum=checksum_file(ROOT / SELF),
        ),
        schema_versions=prior["schema_versions"],
        approved_bundles=bundles,
        release=release,
        architect_decisions=[plan.KEY],
        counts=counts,
        canonical_files=files,
        registry_changes=dict(added=0, degrees=report["affected_endpoints"]),
        derived_rebuild=dict(nodes_changed=len(report["affected_endpoints"]), graph_json_rebuilt=True),
        edges_added=report["operations"]["additions"],
        edges_updated=report["operations"]["updates"],
        edges_removed=report["operations"]["removals"],
        rollback_snapshot=snapshot,
        branch=BRANCH,
        base_commit=BASE,
        predecessor_commit=HEAD,
        commit_hash=None,
        validation=dict(
            baseline_findings=0,
            post_batch_findings=0,
            introduced_by_this_batch=0,
            report=str(validation),
        ),
    )
    result = dict(
        integration_id=iid,
        checks=checks,
        counts=counts,
        inputs=report["inputs"],
        outputs=hashes(report),
        findings=[],
        rehearsals=2,
        rollback="injected failure after joint rebuild and record publication restored all inputs byte-for-byte",
        mechanical_audit=json.loads((ROOT / AUDIT / "check.json").read_bytes()),
        unrestricted_scoped_queries=90,
    )
    summary = f"""# {iid} — DEC-2026-0140 (Packet 003 / SD p. 14 Joint Companion Release)

Applied both mandatory companion bundles atomically under sole authority `DEC-2026-0140`
(`Options 1A + 2A + 3A`, `standalone_release: false`):

- **CSV update (`L284`, applied before deletion):** Re-cited `exp_level_zero ALTERNATIVE_TO exp_level_one`
  (`48f7eb05…`) from `SD p. 14 STARTING LEVEL` to `SD p. 12 OVERVIEW` preserving exact assertion ID.
- **DEL removal (`L20`):** Retired overbroad unconditioned `abil_constitution FEEDS_INTO rule_hit_points`
  (`e08df1b8…`) with explicit successors recorded (`fefbb63d…`, `aff5eef6…`).
- **CSV additions (rows 2–5):** Added level-conditioned Constitution-to-HP rows (`at zero level` on
  `0-LEVEL CHARACTERS` + `at first level` on `1ST-LEVEL CHARACTERS`), `exp_level_one OVERRIDES rule_hit_points`
  (`zero-level hit points`, `upon reaching first level`, `supersession_basis: explicit_replacement`),
  and `sys_class CONSTRAINS item_weapon` (`wieldable types`, `SD p. 13 OVERVIEW`).

The canonical graph preserves all 2,029 untouched assertions byte-for-byte in relative order and now
contains **2,034** assertions, **767** canonical nodes, **1,060** registry rows, **2,034** passage
links (**`0` `multi_passage_shared`**, **`0` `exact_page_entity_match`**, `0` defects, `0` warnings,
`selected_citations == 2,034`), and **269** rebound evidence records. Unrestricted retrieval across
all 6 endpoints (`abil_constitution`, `rule_hit_points`, `exp_level_zero`, `exp_level_one`, `sys_class`,
`item_weapon`) passed all `90` scoped queries across all `15` book combinations.
"""
    return {
        validation: json_bytes(result),
        diff: summary.encode("utf-8"),
        **terminals,
        manifest: json_bytes(main),
    }


class Injected(Exception):
    pass


def execute(root, batch, iid, stamp, pins, expected=None, fail=False, staged=None):
    report = batch[2]
    verify_inputs(root, pins)
    directory = root / "build/snapshots" / iid
    directory.mkdir(parents=True, exist_ok=False)
    with Transaction([root / p for p in DATA], directory, discard_snapshot_on_rollback=True) as txn:
        snap = txn.snapshot.as_dict(root)
        require(snap["files"] == json.loads((root / plan.BASE).read_bytes())["release"]["data"], "Snapshot drift")
        out = records(batch, iid, stamp, snap)
        require(expected is None or expected == out, "Record drift between rehearsals")
        require(not any((root / p).exists() for p in out), "Record conflict")
        if staged is None:
            env = dict(
                os.environ,
                PYTHONPATH=os.pathsep.join(
                    str(root / p) for p in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
                ),
            )
            subprocess.run(
                [sys.executable, "-B", "-c", "from adnd1e_integrator.release_0140 import rebuild; rebuild()"],
                cwd=root, env=env, check=True,
            )
        else:
            verify_inputs(staged, hashes(report))
            for p in DATA:
                if checksum_file(root / p) == hashes(report)[str(p)]:
                    continue
                with NamedTemporaryFile(dir=(root / p).parent, delete=False) as stream:
                    stream.write((staged / p).read_bytes())
                try:
                    shutil.copymode(root / p, stream.name)
                    os.replace(stream.name, root / p)
                finally:
                    Path(stream.name).unlink(missing_ok=True)
        post = {**pins, **hashes(report)}
        publish(root, [Output(root / p, content) for p, content in out.items()], expected_inputs=post)
        try:
            if fail:
                raise Injected()
            for p in out:
                if p.suffix == ".json" and not p.name.endswith(".validation.json"):
                    subprocess.run(
                        [sys.executable, "-B", "tooling/common/validate_artifact.py", str(p),
                         "--schema", "schemas/common/integration-record.schema.json"],
                        cwd=root, check=True,
                    )
            verify_state(root, iid, report)
            verify_inputs(root, post)
            verify_inputs(root, {str(p): checksum_bytes(content) for p, content in out.items()})
        except BaseException:
            for p, content in reversed(list(out.items())):
                if (root / p).is_file() and (root / p).read_bytes() == content:
                    (root / p).unlink()
            raise
        return out


def inventory():
    sources = set(inputs(ROOT, "dec_0123")) | set(plan.REPORTS) | set(plan.GUPS) | {plan.CSV, plan.JOINT, plan.DEC, plan.BASE}
    sources.update({
        ART / f"approved/{IDS[0]}.yaml",
        ART / f"approved/{IDS[0]}.edges.csv",
        ART / f"approved/{IDS[1]}.yaml",
        ART / f"reviews/{REV_IDS[0]}.yaml",
        ART / f"reviews/{REV_IDS[1]}.yaml",
        SELF,
        INTEGRATE_MOD,
        GUARD_TEST,
        LINKS_TEST,
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0140.py"),
        Path("tooling/tests/test_shadowdark_0140.py"),
        Path("rulesets/shadowdark/profiles/mechanical_aliases.json"),
        Path("rulesets/shadowdark/escalations/decisions/DEC-2026-0112.yaml"),
    })
    for p in (ROOT / AUDIT).iterdir():
        if p.is_file():
            sources.add(p.relative_to(ROOT))
    for p in (ROOT / SD / "manifests").glob("INT-*.json"):
        sources.add(p.relative_to(ROOT))
    for rel in json.loads((ROOT / plan.JOINT).read_bytes())["inputs"]:
        sources.add(Path(rel))
    for folder in (
        "tooling/common",
        "tooling/builder/src",
        "tooling/integrator/src",
        "tooling/reviewer/tests",
        "schemas",
        "contracts",
        "local-rag",
        "rulesets/shadowdark/registries",
        "rulesets/shadowdark/profiles",
        "rulesets/shadowdark/constitution",
    ):
        base = ROOT / folder
        if base.is_dir():
            for p in base.rglob("*"):
                if p.is_file() and "__pycache__" not in p.parts and ".venv" not in p.parts and "databases" not in p.parts:
                    sources.add(p.relative_to(ROOT))
    return {str(p): checksum_file(ROOT / p) for p in sorted(sources)}


def release(apply):
    pins = inventory()
    batch = admit()
    print("Admission passed", flush=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    iid = next_integration_id(ROOT / SD / "manifests", date.today().strftime("%Y%m%d"), ROOT / SD / "reports")
    expected = None
    with TemporaryDirectory(prefix="sd140-") as temp:
        for test in ("rollback", "first", "second"):
            stage = Path(temp) / test
            for p in pins:
                (stage / p).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / p, stage / p)
            try:
                expected = execute(stage, batch, iid, stamp, pins, expected, test == "rollback")
                require(test != "rollback", "Missing injected failure")
            except Injected:
                verify_inputs(stage, pins)
                require(
                    test == "rollback"
                    and {str(p.relative_to(stage)) for p in stage.rglob("*") if p.is_file()} == set(pins),
                    "Incomplete rollback",
                )
            print(test, "passed", flush=True)
        guard()
        require(inventory() == pins, "Workspace drift after rehearsals")
        if apply:
            for path in execute(ROOT, batch, iid, stamp, pins, expected, staged=stage):
                print(path, checksum_file(ROOT / path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    release(parser.parse_args().apply)
