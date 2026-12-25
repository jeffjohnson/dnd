"""Bounded DEC-2026-0142 Core Basic Gear, ammunition & caltrops release. Run as a module, defaulting to isolated verification."""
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
from adnd1e_builder import shadowdark_0142 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .bundles import Bundle
from .canonical import CanonicalPaths
from .checksums import checksum_file, checksum_bytes
from .integrate import integrate as run_integrate, verify_bundle
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

ROOT = plan.ROOT
BASE = "30630004684033273fcfa081514f736b84c6f53d"
BUILDER_HEAD = "ebb3f61f8632bc8dfe91dc573d05c94e289cc4ae"
HEAD = "ff8f380faf2d0012e3b6c9c033cbe44e40b7940d"
BRANCH = "rotation/shadowdark-sd-basic-gear-caltrops"
BID = f"APPROVED-{plan.GID}-r01"
PIN = "sha256:9c3c7823fd692e03aa5df221bbc9923d0f3f242d9fd41172f9c726100a41db86"
REV_ID = f"REV-{plan.GID}-r01"
REV_PIN = "sha256:b7aa5cf7e4064d3283059a8e8b3f21f49d885ca09a34fb124ed9c78ba7d05782"
ART = plan.ART
AUDIT = ART / f"reviews/{REV_ID}.evidence"
SCOPE = AUDIT / "scope.txt"
SELF = Path(__file__).relative_to(ROOT)
GUARD_TEST = Path("tooling/reviewer/tests/test_november6_audit_regressions.py")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def guard():
    status_lines = {l.strip() for l in git("status", "--porcelain").splitlines() if l.strip()}
    allowed = {f"?? {SELF}", f"M {GUARD_TEST}"}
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
    bundles = list(q["ready"])
    require(
        not q["queue_integrity"]
        and [b.bundle_id for b in bundles] == [BID]
        and "0142" not in str(q["diagnostics"]),
        ("Expected exact single DEC-2026-0142 bundle", [b.bundle_id for b in bundles], q["queue_integrity"]),
    )
    b = bundles[0]

    doc = load_mapping(ROOT / plan.DEC)
    verify_inputs(ROOT, {ev["path"]: ev["checksum"] for ev in doc["evidence"]})

    projection = json.loads((ROOT / plan.PROJ).read_bytes())
    report = json.loads((ROOT / plan.REPORT).read_bytes())
    files = plan.outputs(projection, report["test_result"])
    require(
        not validate_outputs(ROOT, files) and all(f.path.read_bytes() == f.content for f in files),
        "Builder 4-file reproduction drift",
    )

    plan.verify_constitution_1_11(ROOT)
    plan.verify_historical_releases(ROOT)

    seal = json.loads((ROOT / AUDIT / "seal.json").read_bytes())
    analyst_inv = json.loads((ROOT / AUDIT / "analyst.json").read_bytes())
    require(
        seal["actor"] == "blind_fresh_142"
        and seal["actor"] != analyst_inv["actor"]
        and seal["inventory_sha256"] == checksum_file(ROOT / AUDIT / "reviewer.json")[7:],
        "Fresh blind seal independence drift",
    )

    require(checksum_file(b.manifest_path) == PIN, ("Approval drift", b.bundle_id))
    require(checksum_file(b.review_path) == REV_PIN, ("Review drift", REV_ID))
    v = verify_bundle(b, ROOT)
    require(
        not v.blocking_failures
        and all(c.passed for c in v.checks)
        and len(v.checks) == 18
        and len(v.operations.registrations) == 11
        and [reg.node_id for reg in v.operations.registrations] == list(plan.NEW_NODE_IDS)
        and len(v.operations.updates) == 3
        and v.operations.additions == list(range(4, 10))
        and v.operations.pending_additions == list(range(10, 26))
        and v.operations.added_rows == list(range(4, 26)),
        (b.bundle_id, len(v.checks), v.operations.summary(), [(c.name, c.detail) for c in v.checks if not c.passed]),
    )

    a, r = b.manifest, load_mapping(b.review_path)
    for file, kind in (
        (b.manifest_path, "approved-bundle"),
        (b.review_path, "review"),
        (ROOT / plan.DEC, "architect-decision"),
    ):
        errors = validate_content(file.read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
        require(not errors, (file, errors))

    iv = r["independent_validation"]
    verify_inputs(ROOT, {
        **iv["pins"],
        **{x["path"]: x["checksum"] for x in [*a["components"], *a["authority_decisions"], *r["decision_inputs"], *iv["evidence"]]},
    })
    require(
        a["authority"] == [plan.KEY]
        and r["authority"] == [plan.KEY]
        and a["constitution_version"] == "1.11"
        and r["constitution_version"] == "1.11"
        and a["lineage_id"] == plan.LINEAGE
        and r["lineage_id"] == plan.LINEAGE
        and r["overall_disposition"] == "approved"
        and r["approval_ready"] is True
        and iv["branch"] == BRANCH
        and iv["builder"] == BUILDER_HEAD
        and iv["main"] == BASE
        and iv["blind_seal"] == seal
        and b.edges_path.read_bytes() == (ROOT / plan.CSV).read_bytes()
        and a["operation_index"] == projection["operations"]["index"]
        and a["node_operations"]["count"] == 11
        and len(r["row_decisions"]) == 25
        and all(d["disposition"] == "approved" for d in r["row_decisions"])
        and len(r["node_registry_decisions"]) == 11
        and all(d["disposition"] == "approved" for d in r["node_registry_decisions"])
        and [d["proposed_id"] for d in r["node_registry_decisions"]] == list(plan.NEW_NODE_IDS),
        "DEC-2026-0142 approved bundle metadata drift",
    )
    return b, r, projection


def hashes(report):
    return report["projected_files"]


def rebuild():
    """Apply 11 real registrations, 3 CAS updates, and 22 additions via unchanged standard integrate(), then rebuild links & evidence."""
    require(ROOT.parent.name.startswith("sd142-"), "Expected isolated rehearsal checkout")
    report = json.loads((ROOT / plan.PROJ).read_bytes())
    manifest_path = ROOT / ART / f"approved/{BID}.yaml"
    edges_path = ROOT / ART / f"approved/{BID}.edges.csv"
    review_path = ROOT / ART / f"reviews/{REV_ID}.yaml"
    manifest = load_mapping(manifest_path)
    review = load_mapping(review_path)

    paths = CanonicalPaths(ROOT, "shadowdark")
    _, old_ev = retrieval.verified_snapshot()

    # Run unchanged adnd1e_integrator.integrate.integrate() in a clean sub-sandbox to apply all 11 real registrations + 3 updates + 22 additions
    with TemporaryDirectory(prefix="sd142-apply-") as td:
        sub = Path(td)
        shutil.copytree(ROOT / SD, sub / SD)
        shutil.copytree(ROOT / "schemas", sub / "schemas")
        shutil.copytree(ROOT / ART, sub / ART)
        (sub / "build/reports").mkdir(parents=True)
        shutil.copy2(ROOT / plan.REPORT, sub / plan.REPORT)
        (sub / "build/snapshots").mkdir(parents=True)
        sub_bundle = Bundle(
            bundle_id=BID,
            book_id="sd",
            manifest_path=sub / ART / f"approved/{BID}.yaml",
            edges_path=sub / ART / f"approved/{BID}.edges.csv",
            review_id=REV_ID,
            review_path=sub / ART / f"reviews/{REV_ID}.yaml",
            gup_id=plan.GID,
            gur_id=None,
            packet_id="cross-packet",
            constitution_version="1.11",
            manifest=manifest,
            review=review,
        )
        batch = run_integrate(sub, "shadowdark", [sub_bundle], integration_id="INT-APPLY-0142", dry_run=False)
        require(
            len(batch.registrations) == 11
            and [r["id"] for r in batch.registrations] == list(plan.NEW_NODE_IDS)
            and len(batch.updated) == 3
            and len(batch.added) == 22
            and all(not x["pending_on_registration"] for x in batch.added[:6])
            and all(x["pending_on_registration"] is True for x in batch.added[6:])
            and batch.after["findings"] == 0,
            (len(batch.registrations), len(batch.updated), len(batch.added), batch.after),
        )
        sub_paths = CanonicalPaths(sub, "shadowdark")
        for src_p, dst_p in (
            (sub_paths.edges, paths.edges),
            (sub_paths.nodes, paths.nodes),
            (sub_paths.graph_json, paths.graph_json),
            (sub_paths.registry, paths.registry),
        ):
            dst_p.write_bytes(src_p.read_bytes())

    for rel in (plan.EDGE, plan.NODES, plan.GRAPH_JSON, plan.REG):
        require(checksum_file(ROOT / rel) == hashes(report)[rel], ("Standard apply hash mismatch", rel))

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
        len(ev_edges) == 2059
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

    # Mechanical coverage check: 196 reconciled findings (52 Analyst + 144 blind_fresh_142), 58 removal tests, 43 nonblank lines
    audit_out = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/mechanical_audit.py", "shadowdark",
         "--scope", str(SCOPE), "--check", str(AUDIT), "--summary"],
        cwd=root, env=stage_env,
    )
    audit_summary = json.loads(audit_out)
    require(
        audit_summary == json.loads((root / AUDIT / "check.json").read_bytes())
        and audit_summary["status"] == "structural_checks_passed"
        and audit_summary["assertions"] == 2059
        and audit_summary["nonblank_lines"] == 43
        and audit_summary["review"]["reconciled_findings"] == 196
        and audit_summary["review"]["removal_tests"] == 58
        and not audit_summary["citation_failures"]
        and audit_summary["zero_hit_passages"] == 0,
        audit_summary,
    )

    # Integrator CLI invariant & schema validation
    val = json.loads(subprocess.check_output(
        [sys.executable, "-B", "-m", "adnd1e_integrator.cli", "--ruleset-id", "shadowdark", "validate"],
        cwd=root, env=stage_env,
    ))
    require(not val["findings"] and val["edges"] == 2059 and val["nodes"] == 780, val)

    # Retrieval evidence snapshot check (269 records)
    ret = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/shadowdark/retrieval.py", "check"],
        cwd=root, env=stage_env, text=True,
    )
    require("269 evidence records" in ret, ret)

    # Full live 18/18 Basic Gear + 420 unrestricted queries across 15 scopes + 750 endpoint checks
    subprocess.run(
        [sys.executable, "-B", "-c",
         "import json; from pathlib import Path; from artifact_io import load_mapping; "
         "from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths; "
         "from adnd1e_builder import shadowdark_0142 as m; from shadowdark import retrieval; "
         "r = Path('.'); g = CanonicalGraph.load(CanonicalPaths(r, 'shadowdark')); "
         "doc = load_mapping(r / m.DEC); "
         "links, passages = [], []; "
         "[links.extend(json.loads(l) for l in (r / f'books/shadowdark/{b.lower()}/jsonl/edge_passage_links.jsonl').read_text().splitlines() if l.strip()) for b in retrieval.BOOKS]; "
         "[passages.extend(json.loads(l) for l in (r / f'books/shadowdark/{b.lower()}/jsonl/passages.jsonl').read_text().splitlines() if l.strip()) for b in retrieval.BOOKS]; "
         "_, ev = retrieval.verified_snapshot(); "
         "s = m.verify_semantics_and_unrestricted_retrieval(doc, g.edges, links, ev, passages); "
         "assert s['basic_gear_classified_count'] == 18 and s['typical_clothing_unclassified'] "
         "and s['unrestricted_scoped_queries_passed'] == 420 and s['endpoint_checks_verified'] == 750 "
         "and s['house_ale_degree_zero_preserved'] and s['mundane_vs_magical_mirror_distinct'], s"],
        cwd=root, env=stage_env, check=True,
    )

    # Importer preflight on staged/live release: selected_citations == 2059, CITATION == 2059, 0 defects/warnings
    preflight = json.loads(subprocess.check_output(
        [str(ROOT / "local-rag/.venv/bin/python"), "-B", "local-rag/build_database.py", "preflight"],
        cwd=root,
    ))
    require(
        preflight["integration"] == iid
        and preflight["counts"]["Assertion"] == 2059
        and preflight["counts"]["Entity"] == 780
        and preflight["counts"]["EVIDENCE"] == 269
        and preflight["counts"]["CITATION"] == 2059
        and preflight["selected_citations"] == 2059
        and preflight["citation_defects"] == 0
        and preflight["semantic_warnings"] == 0,
        preflight,
    )

    # Run Integrator-owned regression suites (November 6 + 0142 partial-state guards AND edge links)
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest",
         "tooling.reviewer.tests.test_november6_audit_regressions",
         "tooling.tests.test_shadowdark_edge_links"],
        cwd=root, env=stage_env, check=True,
    )


def records(batch, iid, stamp, snapshot):
    b, rev, report = batch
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
            reason="DEC-2026-0142 Core Basic Gear, ammunition, Typical Clothing, and caltrops migration integrated atomically",
            blocking_ids=[],
        ),
    )
    item = dict(
        book_id="sd",
        bundle_id=b.bundle_id,
        packet_id="cross-packet",
        review_id=REV_ID,
        review_checksum=REV_PIN,
        gup_id=plan.GID,
        gur_id=None,
        rows_applied=25,
        operations=dict(updates=3, additions=6, pending_additions=16),
        components=b.component_records(ROOT)[:1] + b.manifest["components"],
    )
    term_path = ART / f"integrated/{iid}-{b.bundle_id}.json"
    terminals = {
        term_path: json_bytes(dict(**scope, **item, id=term_path.stem, integration_manifest=str(manifest)))
    }

    counts = dict(
        before=prior["counts"]["after"],
        after=dict(edges=2059, nodes=780, registry=1071),
        edges_added=22,
        edges_updated=3,
        edges_removed=0,
        nodes_added=11,
        registered_activations=0,
        registry_added=11,
    )
    checks = [
        "signed sources, DEC-2026-0142, INT-20261225-005, and approved bundle pins verified",
        "verify_bundle passed 18/18 checks and Builder 4-file byte reproduction",
        "unchanged standard adnd1e_integrator.integrate() exercised all 11 real registrations, 3 CAS updates, 6 ordinary and 16 pending additions matching all 4 canonical/registry hashes",
        "196 reconciled findings (52 Analyst + 144 blind_fresh_142), 43 nonblank lines, 58 removal tests, 18/18 Basic Gear classified, Typical Clothing unclassified",
        "2059 assertions (2034 preserved + 3 CAS updates retiring 3 IDs + 22 additions), 780 canonical nodes (+11), 1071 registry rows (+11), Gear degree 26, Weapon degree 44, Magic Item degree 140, House Ale 0",
        "4 book link sets (2059 uniquely selected citations, 1469 SD links, 0 shared/entity fallbacks, 0 defects/warnings), 269 rebound evidence records, 420 unrestricted queries across 15 scopes, 750 endpoint checks, importer preflight, and DEC-2026-0142 partial-state guards",
    ]
    release = dict(
        authority=[plan.KEY],
        approval_checksums={BID: PIN},
        review_checksums={REV_ID: REV_PIN},
        decision_inputs=[report["decision_input"]],
        projection=dict(path=str(plan.PROJ), checksum=checksum_file(ROOT / plan.PROJ)),
        new_nodes=report["new_nodes"],
        before_after_id_map=report["before_after_id_map"],
        validator_release=prior["release"]["validator_release"],
        graph_version=prior["release"]["graph_version"],
        data=hashes(report),
        checks=checks,
        snapshot_before=prior["release"]["snapshot_after"],
        snapshot_after=report["projected_publication"],
        mechanical_coverage_check=json.loads((ROOT / AUDIT / "check.json").read_bytes()),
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
            name="adnd1e-integrator.release_0142",
            version="1.0.0",
            checksum=checksum_file(ROOT / SELF),
        ),
        schema_versions=prior["schema_versions"],
        approved_bundles=[item],
        release=release,
        architect_decisions=[plan.KEY],
        counts=counts,
        canonical_files=files,
        registry_changes=dict(added=11, new_nodes=list(plan.NEW_NODE_IDS), degrees=report["affected_endpoints"]),
        derived_rebuild=dict(nodes_changed=len(report["affected_endpoints"]), graph_json_rebuilt=True),
        edges_added=report["operations"]["additions"],
        edges_updated=report["operations"]["updates"],
        edges_removed=[],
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
        rollback="injected failure after rebuild and record publication restored all inputs byte-for-byte",
        mechanical_audit=json.loads((ROOT / AUDIT / "check.json").read_bytes()),
        unrestricted_scoped_queries=420,
        endpoint_checks=750,
    )
    summary = f"""# {iid} — DEC-2026-0142 (Core Basic Gear pp. 34–35, Ammunition, Typical Clothing & Caltrops)

Applied `{BID}` atomically under sole authority `DEC-2026-0142` (`Options 1A + 2A + 3A` with Architect amendments):

- **3 Condition-Only CAS Updates (`L310`, `L348`, `L349`):**
  - `L310` (`8f29e4d5… → 0b83cebf…`): `item_backpack EXCLUDED_FROM rule_gear_capacity` → `for the first backpack carried`.
  - `L348` (`2b1fbab2… → c69ea287…`): `item_caltrops MODIFIES ex_movement` → `for a living creature that steps on them`.
  - `L349` (`29eca3bf… → ff8608b1…`): `item_caltrops TRIGGERS rule_damage` → `for a living creature that steps on them`.
- **6 Ordinary Additions (CSV rows 4–9):** `item_coin`/`item_lantern`/`item_torch` `CLASSIFIED_AS item_gear`; numeric-free `item_coin EXCLUDED_FROM rule_gear_capacity` (`within the initial free coin allowance`); `rule_advantage FEEDS_INTO item_crowbar` (`prying advantage`); `item_lantern EXCLUDES rule_light_source` (`visible light`, `when the shutter hides the light`).
- **16 Pending Additions (CSV rows 10–25) & 11 Real Node Registrations:** Registered `item_arrows`, `item_crossbow_bolts`, `item_flint_and_steel`, `item_flask_or_bottle`, `item_gem`, `item_grappling_hook`, `item_iron_spikes`, `item_mirror`, `item_pole`, `item_rope` (completing `18/18` Core Basic Gear parity, `item_gear` degree `13 → 26`) plus `item_typical_clothing` (`EXCLUDED_FROM rule_gear_capacity`, unclassified outside `item_gear`), `3` bow/crossbow ammunition `CONSUMES` assertions, conditional `item_flint_and_steel MODIFIES rule_check`, and `item_iron_spikes ALTERNATIVE_TO item_weapon` (`item_weapon` degree `43 → 44`).

Live graph now holds **2,059** assertions (`2,034` unchanged rows preserved), **780** canonical nodes, **1,071** registry rows, **2,059/2,059** uniquely selected citations (`1,469` SD links, `0` shared or entity fallbacks, `0` defects, `0` warnings), and **269** rebound evidence records. Passed `196` reconciled findings (`58` removal paths), `420` unrestricted 28-node × 15-scope queries, `750` endpoint checks, `local-rag` preflight, and `DEC-2026-0142` partial-state regression guards.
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
                [sys.executable, "-B", "-c", "from adnd1e_integrator.release_0142 import rebuild; rebuild()"],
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
    sources = set(inputs(ROOT, "dec_0123")) | {
        plan.REPORT, plan.GUP, plan.CSV, plan.PROJ, plan.DEC, plan.BASE,
        ART / f"approved/{BID}.yaml",
        ART / f"approved/{BID}.edges.csv",
        ART / f"reviews/{REV_ID}.yaml",
        SELF,
        GUARD_TEST,
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0142.py"),
        Path("tooling/tests/test_shadowdark_0142.py"),
        Path("tooling/tests/test_shadowdark_edge_links.py"),
        Path("rulesets/shadowdark/profiles/mechanical_aliases.json"),
        Path("rulesets/shadowdark/escalations/decisions/DEC-2026-0112.yaml"),
    }
    for p in (ROOT / AUDIT).iterdir():
        if p.is_file():
            sources.add(p.relative_to(ROOT))
    for p in (ROOT / SD / "manifests").glob("INT-*.json"):
        sources.add(p.relative_to(ROOT))
    for rel in json.loads((ROOT / plan.PROJ).read_bytes())["inputs"]:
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
    with TemporaryDirectory(prefix="sd142-") as temp:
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
