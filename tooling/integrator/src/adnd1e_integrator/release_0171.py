"""Bounded DEC-2026-0171 SUPPLEMENT-RESIDUAL-RULES release. Run as a module, defaulting to isolated verification."""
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
from adnd1e_builder import shadowdark_0171_r02 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .integrate import validate_dec_0171_activation, IntegrationError
from .canonical import CanonicalPaths, CanonicalGraph, Registry, read_csv_rows
from .checksums import checksum_file, checksum_bytes
from .integrate import integrate as run_integrate, verify_bundle
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

ROOT = plan.ROOT
BASE = "7d0bbf729e1b48c32990ea6ce4edeff6c33b341b"
BUILDER_HEAD = "6652a915747617bb23ec7994a35ff4eede4f5049"
HEAD = "268bdc3e3b5e06c6b97537b3a5865af94ea02053"
BRANCH = "rotation/shadowdark-supplement-residual-rules"
BID = "APPROVED-GUP-MIG-DEC-2026-0171-r02-r01"
PIN = "sha256:3c5731ee7e1bb5ee3173c474ee944018af7ba2b4b8be0c55c93a154199f9fd60"
REV_ID = "REV-GUP-MIG-DEC-2026-0171-r02-r01"
REV_PIN = "sha256:a34f11b174e4180c30a11f1d2d448bf910a43c0cf37cd6e238b4f5dd59cf3d17"
ART = plan.ART
AUDIT = ART / f"reviews/{REV_ID}.evidence"
SCOPE = AUDIT / "scope.txt"
SELF = Path(__file__).relative_to(ROOT)
GUARD_TEST = Path("tooling/reviewer/tests/test_november6_audit_regressions.py")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def guard():
    status_lines = {l.strip() for l in git("status", "--porcelain").splitlines() if l.strip()}
    allowed = {f"?? {SELF}", f"M {GUARD_TEST}", "M tooling/integrator/src/adnd1e_integrator/integrate.py"}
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
        and plan.KEY not in str(q["diagnostics"]),
        ("Expected exact single DEC-2026-0171 bundle", [b.bundle_id for b in bundles], q["queue_integrity"]),
    )
    b = bundles[0]

    doc = load_mapping(ROOT / plan.DEC)
    for group in (doc["evidence"],):
        verify_inputs(ROOT, {x["path"]: x["checksum"] for x in group})
    projection = json.loads((ROOT / plan.PROJ).read_bytes())
    report = json.loads((ROOT / plan.REPORT).read_bytes())
    replay = plan.project()
    files = plan.outputs(replay, report["test_result"])
    require(not validate_outputs(ROOT, files) and len(files) == 4 and
            all(f.path.read_bytes() == f.content for f in files), "Builder replay drift")
    plan.validate_book_sources(projection["book_sources"],projection["inputs"])
    require(projection["operations"]["rows"] == [
        x["row"] for x in doc["canonical_migration"]["updates"] + doc["canonical_migration"]["additions"]
    ], "Decision drift")
    plan.verify_constitution_1_12(ROOT)
    plan.verify_historical_releases_1_12(ROOT)

    a, r = b.manifest, load_mapping(b.review_path)
    iv = r["independent_validation"]
    seal = iv["blind_seal"]
    blind = json.loads((ROOT / AUDIT / "reviewer.json").read_bytes())
    analyst = json.loads((ROOT / AUDIT / "analyst.json").read_bytes())
    require(blind["actor"] == seal["actor"] != analyst["actor"], "Reader identity drift")
    require(blind["source_snapshot"] == analyst["source_snapshot"], "Source drift")
    require(checksum_file(ROOT / AUDIT / "reviewer.json") == "sha256:ef9f6e1d2062053e388ef4b844bc4237752550eeb5c3a64c59361c39e0f3778f", "Inventory drift")
    require(checksum_file(ROOT / AUDIT / "analyst.json") == doc["evidence"][2]["checksum"], "Analyst drift")
    require(checksum_file(b.manifest_path) == PIN, ("Approval drift", b.bundle_id))
    require(checksum_file(b.review_path) == REV_PIN, ("Review drift", REV_ID))
    v = verify_bundle(b, ROOT)
    require(
        not v.blocking_failures
        and all(c.passed for c in v.checks)
        and len(v.checks) == 18
        and len(v.operations.registrations) == 111 and not v.operations.updates
        and v.operations.pending_additions == list(range(73,625)) and v.operations.additions == list(range(1,73)),
        (b.bundle_id, len(v.checks), v.operations.summary(), [(c.name, c.detail) for c in v.checks if not c.passed]),
    )

    for file, kind in (
        (b.manifest_path, "approved-bundle"),
        (b.review_path, "review"),
        (ROOT / plan.ORIGINAL, "architect-decision"),
        (ROOT / plan.AMENDMENT, "architect-decision"),
        (ROOT / plan.DEC, "architect-decision"),
    ):
        errors = validate_content(file.read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
        require(not errors, (file, errors))

    verify_inputs(ROOT, {
        **iv["pins"],
        **{x["path"]: x["checksum"] for x in [*a["components"], *a["authority_decisions"], *r["decision_inputs"], *iv["evidence"]]},
    })
    require(
        a["authority"] == [plan.KEY, plan.SUPPLEMENT, plan.FINAL]
        and r["authority"] == [plan.KEY, plan.SUPPLEMENT, plan.FINAL]
        and a["constitution_version"] == "1.12"
        and r["constitution_version"] == "1.12"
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
        and a["node_operations"]["count"] == 111 and len(r["node_registry_decisions"]) == 111
        and len(r["row_decisions"]) == 624
        and all(d["disposition"] == "approved" for d in r["row_decisions"])
        and [(d["csv_row"], d["ref"]) for d in r["row_decisions"]]
        == [(d["csv_row"], d["ref"]) for d in a["operation_index"]["updates"] + a["operation_index"]["additions"] + a["operation_index"]["pending_additions"]],
        "DEC-2026-0171 approved bundle metadata drift",
    )
    registry = Registry.load(CanonicalPaths(ROOT, "shadowdark").registry)
    validate_dec_0171_activation(registry, a, r)
    try:
        run_integrate(ROOT, "shadowdark", [b], dry_run=True)
    except IntegrationError as exc:
        require("DEC-2026-0171 requires the bounded" in str(exc), str(exc))
    else:
        raise ValueError("Generic dispatch must reject this activation")
    decisions = a["node_registry_decisions"]
    for bad in ([], decisions * 2, decisions[::-1], [dict(decisions[0], edges_depending_on_it=[])] + decisions[1:]):
        try:
            validate_dec_0171_activation(registry, dict(a, node_registry_decisions=bad),
                                         dict(r, node_registry_decisions=bad))
        except IntegrationError:
            continue
        raise ValueError("Accepted malformed registration")
    acts = a["registered_activations_verified"]
    for bad in ([], acts * 2, acts[::-1], [dict(acts[0], edges_depending_on_it=[])] + acts[1:]):
        try:
            validate_dec_0171_activation(registry, dict(a, registered_activations_verified=bad),
                                         dict(r, registered_activations_verified=bad))
        except IntegrationError:
            continue
        raise ValueError("Accepted malformed activation")
    return b, r, projection


def hashes(report):
    return report["projected_files"]


def rebuild():
    """Replay approved CSV and hydrate 5 existing identities and register 111 new identities before rebuilding."""
    require(ROOT.parent.name.startswith("sd171-"), "Expected isolated rehearsal checkout")
    report = json.loads((ROOT / plan.PROJ).read_bytes())
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    _, old_ev = retrieval.verified_snapshot()
    app = load_mapping(ROOT / ART / f"approved/{BID}.yaml")
    rev = load_mapping(ROOT / ART / f"reviews/{REV_ID}.yaml")
    validate_dec_0171_activation(registry, app, rev)
    rows = read_csv_rows(ROOT / app["components"][0]["path"])
    doc = load_mapping(ROOT / plan.DEC)
    _, _, lookup, _, _ = plan.validate_exports(report["inputs"])
    expected = plan.plan(doc, graph.edges, lookup)
    require(expected == report["operations"] and expected["rows"] == rows
            and app["operation_index"] == expected["index"], "Operation drift")
    graph.edges = plan.replay(graph.edges, dict(expected, rows=rows))
    affected = plan.rebuild(graph, registry, doc)
    require(affected == report["affected_endpoints"], "Endpoint degree delta drift")
    registry.save(paths.registry)
    graph.save(paths)
    for rel in (plan.EDGE, plan.NODES, plan.GRAPH_JSON, plan.REG):
        require(checksum_file(ROOT / rel) == hashes(report)[rel], ("Bounded apply hash mismatch", rel))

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
        len(ev_edges) == 5792
        and len(shared) == 339
        and [dict(x, snapshot_sha256=report["projected_publication"]) for x in old_ev] == shared[:325],
        "Prior 325 evidence records changed beyond snapshot rebinding",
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

    audit_out = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/mechanical_audit.py", "shadowdark",
         "--scope", str(SCOPE), "--check", str(AUDIT), "--summary"],
        cwd=root, env=stage_env,
    )
    audit_summary = json.loads(audit_out)
    require(
        audit_summary == json.loads((root / AUDIT / "check.json").read_bytes())
        and audit_summary["status"] == "structural_checks_passed"
        and audit_summary["assertions"] == 5792
        and audit_summary["nonblank_lines"] == 1155
        and audit_summary["review"]["reconciled_findings"] == 3393
        and audit_summary["review"]["removal_tests"] == 634
        and not audit_summary["citation_failures"]
        and audit_summary["zero_hit_passages"] == 12,
        audit_summary,
    )

    # Integrator CLI invariant & schema validation
    val = json.loads(subprocess.check_output(
        [sys.executable, "-B", "-m", "adnd1e_integrator.cli", "--ruleset-id", "shadowdark", "validate"],
        cwd=root, env=stage_env,
    ))
    require(not val["findings"] and val["edges"] == 5792 and val["nodes"] == 1191, val)

    # Retrieval evidence snapshot check (339 records)
    ret = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/shadowdark/retrieval.py", "check"],
        cwd=root, env=stage_env, text=True,
    )
    require("339 evidence records" in ret, ret)

    subprocess.run(
        [sys.executable, "-B", "-c",
         "import json; from pathlib import Path; from artifact_io import load_mapping; "
         "from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths; "
         "from adnd1e_builder import shadowdark_0171_r02 as m; from shadowdark import retrieval; "
         "r = Path('.'); g = CanonicalGraph.load(CanonicalPaths(r, 'shadowdark')); "
         "doc = load_mapping(r / m.DEC); "
         "links, passages = [], []; "
         "[links.extend(json.loads(l) for l in (r / f'books/shadowdark/{b.lower()}/jsonl/edge_passage_links.jsonl').read_text().splitlines() if l.strip()) for b in retrieval.BOOKS]; "
         "[passages.extend(json.loads(l) for l in (r / f'books/shadowdark/{b.lower()}/jsonl/passages.jsonl').read_text().splitlines() if l.strip()) for b in retrieval.BOOKS]; "
         "_, ev = retrieval.verified_snapshot(); "
         "s = m.verify_semantics_and_unrestricted_retrieval(doc, g.edges, links, ev, passages); "
         "assert s['unrestricted_scoped_queries_passed'] == 3675 and s['endpoint_checks_verified'] == 18720 "
         "and s['book_combinations_verified'] == 15, s"],
        cwd=root, env=stage_env, check=True,
    )

    # Importer preflight on staged/live release: selected_citations == 5792, CITATION == 5792, 0 defects/warnings
    preflight = json.loads(subprocess.check_output(
        [str(ROOT / "local-rag/.venv/bin/python"), "-B", "local-rag/build_database.py", "preflight"],
        cwd=root,
    ))
    require(
        preflight["integration"] == iid
        and preflight["counts"]["Assertion"] == 5792
        and preflight["counts"]["Entity"] == 1191
        and preflight["counts"]["EVIDENCE"] == 339
        and preflight["counts"]["CITATION"] == 5792
        and preflight["selected_citations"] == 5792
        and preflight["citation_defects"] == 0
        and preflight["semantic_warnings"] == 0,
        preflight,
    )

    # Run Integrator-owned regression suites (November 6 + 0171 partial-state guards AND edge links)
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
        constitution_version="1.12",
        revision=1,
        supersedes=None,
        integration_id=iid,
        handoff=dict(
            next_role="none",
            readiness="terminal",
            reason="DEC-2026-0171 remaining supplement rules migration integrated atomically",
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
        rows_applied=624,
        operations=dict(updates=0, additions=72, pending_additions=552),
        components=b.component_records(ROOT)[:1] + b.manifest["components"],
    )
    term_path = ART / f"integrated/{iid}-{b.bundle_id}.json"
    terminals = {
        term_path: json_bytes(dict(**scope, **item, id=term_path.stem, integration_manifest=str(manifest)))
    }

    counts = dict(
        before=prior["counts"]["after"],
        after=dict(edges=5792, nodes=1191, registry=1222),
        edges_added=624,
        edges_updated=0,
        edges_removed=0,
        nodes_added=116,
        registered_activations=5,
        registry_added=111,
    )
    checks = [
        "Pinned DEC-2026-0171 through DEC-2026-0173, four signed sources, INT-20261226-015 and approved bundle",
        "All 18 bundle checks and four Builder output reproductions passed",
        "5 activations, 111 registrations and 624 additions reproduced all four canonical and registry hashes",
        "3393 findings reconciled across 1155 lines, 634 removal tests verified",
        "5792 unique citations including 428 CS3, 325 evidence rows rebound and 14 new supports",
        "3675 scoped queries, 18720 endpoint checks, importer preflight and regression guards passed",
    ]
    release = dict(
        authority=[plan.KEY, plan.SUPPLEMENT, plan.FINAL],
        approval_checksums={BID: PIN},
        review_checksums={REV_ID: REV_PIN},
        decision_inputs=report["decision_inputs"],
        projection=dict(path=str(plan.PROJ), checksum=checksum_file(ROOT / plan.PROJ)),
        new_nodes=[n["proposed_id"] for n in report["operations"]["node_proposals"]], registered_activations=report["registered_activations"],
        before_after_id_map={u["ref"]:u["successor_ref"] for u in report["operations"]["updates"]},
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
            name="adnd1e-integrator.release_0171",
            version="1.0.0",
            checksum=checksum_file(ROOT / SELF),
        ),
        schema_versions=prior["schema_versions"],
        approved_bundles=[item],
        release=release,
        architect_decisions=[plan.KEY, plan.SUPPLEMENT, plan.FINAL],
        counts=counts,
        canonical_files=files,
        registry_changes=dict(added=111, new_nodes=[n["proposed_id"] for n in report["operations"]["node_proposals"]], registered_activations=report["registered_activations"], degrees=report["affected_endpoints"]),
        derived_rebuild=dict(nodes_changed=len(report["affected_endpoints"]), graph_json_rebuilt=True),
        edges_added=[dict(entry,row=report["operations"]["rows"][entry["csv_row"]-1]) for entry in report["operations"]["additions"] + report["operations"]["pending_additions"]],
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
        unrestricted_scoped_queries=3675,
        endpoint_checks=18720,
    )
    summary = f"""# {iid} — remaining supplement rules

Applied `{BID}` under DEC-2026-0171, DEC-2026-0172 and DEC-2026-0173. Preserved all 5,168 assertions.
Added 624 dependencies and activated 5 existing identities and registered 111 new identities.
The release contains 5,792 assertions, 1191 nodes, 1,222 registry rows and 339 evidence records.
All citations resolve uniquely.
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
                [sys.executable, "-B", "-c", "from adnd1e_integrator.release_0171 import rebuild; rebuild()"],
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
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0171_r02.py"),
        Path("tooling/tests/test_shadowdark_0171_r02.py"),
        Path("tooling/tests/test_shadowdark_edge_links.py"),
        Path("rulesets/shadowdark/profiles/mechanical_aliases.json"),
        Path("rulesets/shadowdark/escalations/decisions/DEC-2026-0112.yaml"),
    }
    for p in (ROOT / AUDIT).iterdir():
        if p.is_file():
            sources.add(p.relative_to(ROOT))
    for p in (ROOT / SD / "manifests").glob("INT-*.json"):
        sources.add(p.relative_to(ROOT))
    sources.update(Path(x["path"]) for x in load_mapping(ROOT / plan.DEC)["evidence"])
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
    with TemporaryDirectory(prefix="sd171-") as temp:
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
