"""Bounded DEC-2026-0130 release. Run as a module, defaulting to isolated verification."""
import argparse
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile

from artifact_io import (Output, artifact_schemas, json_bytes, load_mapping, publish,
                         validate_content, verify_inputs)
from adnd1e_builder import shadowdark_0130 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .canonical import CanonicalGraph, CanonicalPaths, Registry, read_csv_rows
from .checksums import checksum_file, checksum_bytes
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

from .integrate import verify_bundle

ROOT = plan.ROOT
BASE = "b07e013db31a123e77025095de763a1cb7012d7a"
HEAD = "2233248c226a0200f53762faa17a87beb4c5f680"
BRANCH = "rotation/shadowdark-c05-g11"
IDS = [f"APPROVED-{gid}-r02" for gid in plan.IDS]
PINS = dict(zip(IDS, [
    "sha256:db1c6b3749096c108a42e33d4c52440239dc535dc4029b73ab1b7c1a256d4b13",
    "sha256:d404568dd1fcac0ccd7bc41cfbd0a4d6dbbfee71d84ac209987bacf98b24ea30",
]))
ART = plan.ART
AUDIT = ART/"evidence/REV-DEC-2026-0130-r01/r02"
SELF = Path(__file__).relative_to(ROOT)
def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def guard():
    require(git("branch", "--show-current") == BRANCH and git("rev-parse", "HEAD") == HEAD
            and git("rev-parse", "main") == git("merge-base", "main", "HEAD") == BASE
            and git("status", "--porcelain") == f"?? {SELF}", "Branch or working tree drift")
    require(max((ROOT/SD/"manifests").glob("INT-*.json")) == ROOT/plan.BASE, "Unexpected release")


def admit():
    guard()
    q = ready_queue(ROOT, "shadowdark", list(BOOKS))
    bundles = sorted(q["ready"], key=lambda b: b.bundle_id)
    require(not q["queue_integrity"] and [b.bundle_id for b in bundles] == IDS, "Expected exact active pair")
    projection = plan.project()
    plan.finish(projection, json.loads((ROOT/plan.REPORTS[0]).read_bytes())["test_result"])
    for i, b in enumerate(bundles):
        require(checksum_file(b.manifest_path) == PINS[b.bundle_id], "Approval drift")
        v = verify_bundle(b, ROOT)
        require(not v.blocking_failures, v.blocking_failures)
        a, r = b.manifest, b.review
        for file, kind in ((b.manifest_path, "approved-bundle"), (b.review_path, "review"),
                           (ROOT/plan.DEC, "architect-decision")):
            errors = validate_content(file.read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
            require(not errors, errors)
        audit = r["mechanical_coverage_reconciliation"]
        joint = r["joint_release"]
        verify_inputs(ROOT, {x["path"]: x["checksum"] for x in
                      [*a["components"], *audit["evidence"], joint["csv"], joint["projection"],
                       a["integration_rejection"], *r["decision_inputs"], *joint["authorized_pair"]]})
        verify_inputs(ROOT, {x["validation_report_path"]: x["validation_report_checksum"]
                             for x in joint["authorized_pair"]})
        require(a["companion_bundle_id"] == IDS[1-i] and not a["standalone_release"]
                and r["decision_inputs"] == [projection["decision_input"]]
                and a["joint_projection"] == joint["projection"] and not joint["standalone_release"]
                and [x["id"] for x in joint["authorized_pair"]] == plan.IDS
                and joint["authorized_pair"][i] == r["reviewed_gup"]
                and audit["blind_reader"] == json.loads((ROOT/AUDIT/"seal.json").read_bytes())
                and audit["blind_reader"]["inventory_sha256"] == checksum_file(ROOT/AUDIT/"reviewer.json")[7:]
                and audit["blind_reader"]["actor"] != json.loads((ROOT/AUDIT/"analyst.json").read_bytes())["actor"],
                "Joint evidence drift")
    require(bundles[0].review["joint_release"] == bundles[1].review["joint_release"]
            and bundles[0].edges_path.read_bytes() == (ROOT/plan.CSV).read_bytes(), "Companion drift")
    return bundles, audit, projection


def hashes(report):
    return report["projected_files"]


def rebuild():
    require(ROOT.parent.name.startswith("sd130-"), "Expected isolated rehearsal")
    report = json.loads((ROOT/plan.JOINT).read_bytes())
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    _, old = retrieval.verified_snapshot()
    csv, direct = [load_mapping(ROOT/ART/f"approved/{bid}.yaml") for bid in IDS]
    rows = read_csv_rows(ROOT/csv["components"][0]["path"])
    deletions = load_mapping(ROOT/direct["components"][0]["path"])
    doc = load_mapping(ROOT/plan.DEC)
    expected = plan.plan(doc, graph.edges)
    require(expected == report["operations"], "Operation drift")
    # Both readers operate on the original line space before any row shifts.
    graph.edges = plan.replay(graph.edges, expected, csv["operation_index"], rows, deletions)
    require(plan.rebuild(graph, registry, doc) == report["affected_endpoints"], "Degree drift")
    registry.save(paths.registry)
    graph.save(paths)
    for book in BOOKS:
        folder = ROOT/"books/shadowdark"/book
        dest = folder/"jsonl"
        link_book_edges(book, paths.edges, dest/"passages.jsonl", dest/"edge_passage_links.jsonl",
                        dest/"edge_link_report.json", source_dir=folder/"packets/incoming")
    edges, shared = retrieval._snapshot()
    require(edges == graph.edges and [dict(x, snapshot_sha256=report["projected_publication"]) for x in old]
            == shared, "Prior evidence changed")
    retrieval.EVIDENCE.write_bytes(retrieval._serialize(shared).encode())
    verify_inputs(ROOT, hashes(report))


def verify_state(root, iid, report):
    verify_inputs(root, hashes(report))
    audit = subprocess.check_output([sys.executable, "-B", "tooling/common/mechanical_audit.py", "shadowdark",
                                    "--scope", AUDIT.parent/"scope.txt", "--check", AUDIT, "--summary"], cwd=root)
    require(json.loads(audit) == json.loads((root/AUDIT/"check.json").read_bytes()), "Audit drift")
    result = json.loads(subprocess.check_output([sys.executable, "-B", "-m", "adnd1e_integrator.cli",
                         "--ruleset-id", "shadowdark", "validate"], cwd=root))
    require(not result["findings"] and result["edges"] == 1991 and result["nodes"] == 764, result)
    preflight = json.loads(subprocess.check_output([ROOT/"local-rag/.venv/bin/python", "-B",
                           "local-rag/build_database.py", "preflight"], cwd=root))
    require(preflight["integration"] == iid and preflight["counts"]["Assertion"] == 1991
            and not preflight["citation_defects"] and not preflight["semantic_warnings"], preflight)
    subprocess.run([sys.executable, "-B", "-m", "unittest", "tooling.tests.test_shadowdark_0126",
                    "tooling.reviewer.tests.test_november6_audit_regressions"], cwd=root, check=True)


def records(batch, iid, stamp, snapshot):
    pair, audit, report = batch
    prior = json.loads((ROOT/plan.BASE).read_bytes())
    manifest = SD/f"manifests/{iid}.json"
    validation = SD/f"reports/{iid}.validation.json"
    diff = SD/f"reports/{iid}.diff.md"
    scope = dict(schema_version="1.0", status="integrated", ruleset_id="shadowdark", constitution_version="1.9",
                 revision=1, supersedes=None, integration_id=iid,
                 handoff=dict(next_role="none", readiness="terminal", reason="Joint C05/G11 migration integrated", blocking_ids=[]))
    bundles, terminals = [], {}
    for i, b in enumerate(pair):
        operations = dict(additions=1, updates=4) if not i else dict(removals=2)
        item = dict(book_id="sd", bundle_id=b.bundle_id, packet_id="cross-packet", review_id=b.review["id"],
                    review_checksum=checksum_file(b.review_path), gup_id=plan.IDS[i], gur_id=None,
                    rows_applied=5 if not i else 2, operations=operations,
                    components=b.component_records(ROOT)[:1]+b.manifest["components"])
        bundles.append(item)
        path = ART/f"integrated/{iid}-{b.bundle_id}.json"
        terminals[path] = json_bytes(dict(**scope, **item, id=path.stem, integration_manifest=str(manifest)))
    counts = dict(before=prior["counts"]["after"], after=dict(edges=1991, nodes=764, registry=1059),
                  edges_added=1, edges_updated=4, edges_removed=2, nodes_added=0, registry_added=0)
    checks = ["signed sources and reproduction of both plans", "original-line before-images and IDs",
              "181 findings, 49 removal tests, 87 nonblank lines", "graph parity, schemas and invariants",
              "strict evidence replay, four link sets and importer preflight", "migration and Reviewer regressions"]
    release = dict(authority=[plan.KEY], approval_checksums=PINS, decision_inputs=[report["decision_input"]],
                   joint_projection=pair[0].manifest["joint_projection"],
                   validator_release=prior["release"]["validator_release"], graph_version=prior["release"]["graph_version"],
                   data=hashes(report), checks=checks, snapshot_before=prior["release"]["snapshot_after"],
                   snapshot_after=report["projected_publication"], mechanical_coverage_check=audit,
                   deferred_to_analyst=report["deferred_to_analyst"], coverage=report["mechanical_coverage"],
                   affected_endpoints=report["affected_endpoints"])
    files = {("registries/nodes.csv" if p == DATA[3] else p.name):
             dict(before=snapshot["files"][str(p)], after=release["data"][str(p)]) for p in DATA[:4]}
    main = dict(**scope, id=iid, integrated_at_utc=stamp, tool=dict(name="adnd1e-integrator.release_0130",
                version="1.0.0", checksum=checksum_file(ROOT/SELF)), schema_versions=prior["schema_versions"],
                approved_bundles=bundles, release=release, architect_decisions=[plan.KEY], counts=counts,
                canonical_files=files, registry_changes=dict(degrees=report["affected_endpoints"]),
                derived_rebuild=dict(nodes_changed=len(report["affected_endpoints"]), graph_json_rebuilt=True),
                edges_added=report["operations"]["rows"][4:], edges_updated=report["operations"]["updates"],
                edges_removed=report["operations"]["removals"], rollback_snapshot=snapshot,
                branch=BRANCH, base_commit=BASE, predecessor_commit=HEAD, commit_hash=None,
                validation=dict(baseline_findings=0, post_batch_findings=0, introduced_by_this_batch=0, report=str(validation)))
    result = dict(integration_id=iid, checks=checks, counts=counts, inputs=report["inputs"], outputs=hashes(report),
                  findings=[], rehearsals=2, rollback="failure after rebuild and record publication restored all inputs",
                  mechanical_audit=json.loads((ROOT/AUDIT/"check.json").read_bytes()),
                  removal_tests=report["expected_removal_tests"])
    summary = f"""# {iid} — DEC-2026-0130

Corrected Witch citations at original lines 211 and 1481 to CS1 p. 14 and Seer citations at
194 and 1411 to CS3 p. 12. All four assertion IDs stayed unchanged. Added Campfire as a light
source, then removed the Mithral and Campfire gear classifications at original lines 478 and 353.

The graph retains 1,986 original rows byte for byte and now contains 1,991 assertions,
764 active identities and 1,059 registrations. The Gear degree fell from 24 to 22, Mithral
from 3 to 2 and Light Source rose from 10 to 11. Campfire remains at 2.
"""
    return {validation: json_bytes(result), diff: summary.encode(), **terminals, manifest: json_bytes(main)}


class Injected(Exception):
    pass


def execute(root, batch, iid, stamp, pins, expected=None, fail=False, staged=None):
    report = batch[2]
    verify_inputs(root, pins)
    directory = root/"build/snapshots"/iid
    directory.mkdir(parents=True, exist_ok=False)
    with Transaction([root/p for p in DATA], directory, discard_snapshot_on_rollback=True) as txn:
        snap = txn.snapshot.as_dict(root)
        require(snap["files"] == json.loads((root/plan.BASE).read_bytes())["release"]["data"], "Snapshot drift")
        out = records(batch, iid, stamp, snap)
        require(expected is None or expected == out, "Record drift")
        require(not any((root/p).exists() for p in out), "Record conflict")
        if staged is None:
            subprocess.run([sys.executable, "-B", "-c",
                            "from adnd1e_integrator.release_0130 import rebuild; rebuild()"], cwd=root, check=True)
        else:
            verify_inputs(staged, hashes(report))
            for p in DATA:
                if checksum_file(root/p) == hashes(report)[str(p)]:
                    continue
                with NamedTemporaryFile(dir=(root/p).parent, delete=False) as stream:
                    stream.write((staged/p).read_bytes())
                try:
                    shutil.copymode(root/p, stream.name)
                    os.replace(stream.name, root/p)
                finally:
                    Path(stream.name).unlink(missing_ok=True)
        post = {**pins, **hashes(report)}
        publish(root, [Output(root/p, content) for p, content in out.items()], expected_inputs=post)
        try:
            if fail:
                raise Injected()
            for p in out:
                if p.suffix == ".json" and not p.name.endswith(".validation.json"):
                    subprocess.run([sys.executable, "-B", "tooling/common/validate_artifact.py", p,
                                    "--schema", "schemas/common/integration-record.schema.json"], cwd=root, check=True)
            verify_state(root, iid, report)
            verify_inputs(root, post)
            verify_inputs(root, {str(p): checksum_bytes(content) for p, content in out.items()})
        except BaseException:
            for p, content in reversed(list(out.items())):
                if (root/p).is_file() and (root/p).read_bytes() == content:
                    (root/p).unlink()
            raise
        return out


def inventory():
    sources = set(inputs(ROOT, "dec_0123")) | set(plan.REPORTS)
    sources.add(Path("build/reports/GUP-MIG-DEC-2026-0126-r01.validation.json"))
    sources.update(map(Path, json.loads((ROOT/plan.JOINT).read_bytes())["inputs"]))
    return {str(p): checksum_file(ROOT/p) for p in sources}


def release(apply):
    pins = inventory()
    batch = admit()
    print("Admission passed", flush=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    iid = next_integration_id(ROOT/SD/"manifests", date.today().strftime("%Y%m%d"), ROOT/SD/"reports")
    expected = None
    with TemporaryDirectory(prefix="sd130-") as temp:
        for test in ("rollback", "first", "second"):
            stage = Path(temp)/test
            for p in pins:
                (stage/p).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT/p, stage/p)
            try:
                expected = execute(stage, batch, iid, stamp, pins, expected, test == "rollback")
                require(test != "rollback", "Missing failure")
            except Injected:
                verify_inputs(stage, pins)
                require(test == "rollback" and {str(p.relative_to(stage)) for p in stage.rglob("*")
                                               if p.is_file()} == set(pins), "Incomplete rollback")
            print(test, "passed", flush=True)
        guard()
        require(inventory() == pins, "Drift")
        if apply:
            for path in execute(ROOT, batch, iid, stamp, pins, expected, staged=stage):
                print(path, checksum_file(ROOT/path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    release(parser.parse_args().apply)
