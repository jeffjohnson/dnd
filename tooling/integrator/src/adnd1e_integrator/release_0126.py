"""Bounded DEC-2026-0126 release. Run as a module, defaulting to isolated verification."""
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
                         validate_content, validate_outputs, verify_inputs)
from adnd1e_builder import shadowdark_0126 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .canonical import CanonicalGraph, CanonicalPaths, Registry, read_csv_rows
from .checksums import checksum_file, checksum_bytes
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

ROOT = plan.ROOT
BASE = "c2c7f36fabaa6884d4f09b2172000e0f5a7ed503"
HEAD = "26ad2b034eb0b00b0d99765d1800658c4cbba33c"
BRANCH = "rotation/shadowdark-in-flight"
BID = f"APPROVED-{plan.GID}-r01"
PIN = "sha256:a3134434d46b738d796eadf0555b8645b714acef22a8733466281054333ebf3d"
ART = plan.GUP.parent.parent
AUDIT = ART/f"evidence/REV-{plan.GID}-r01"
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
    require(not q["queue_integrity"] and BID not in str(q["diagnostics"]), "Queue integrity")
    b, = q["ready"]
    require(b.bundle_id == BID and checksum_file(b.manifest_path) == PIN, "Approval drift")
    a = b.manifest
    r = load_mapping(b.review_path)
    approvals = a["approves"]
    pins = {x["path"]: x["checksum"] for x in a["components"] + a["packaging_evidence"]["review_evidence"]}
    pins.update({str(b.review_path.relative_to(ROOT)): approvals["review_checksum"],
                 str(plan.GUP): approvals["gup_checksum"], str(plan.DEC): plan.PIN})
    verify_inputs(ROOT, pins)
    for file, kind in ((b.manifest_path, "approved-bundle"), (b.review_path, "review"),
                       (ROOT/plan.DEC, "architect-decision")):
        errors = validate_content(file.read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
        require(not errors, errors)
    report = json.loads((ROOT/plan.REPORT).read_bytes())
    audit = r["mechanical_coverage_reconciliation"]
    require(r["overall_disposition"] == "approved" and r["approval_ready"]
            and r["id"] == approvals["review_id"] and r["reviewed_gup"]["checksum"] == approvals["gup_checksum"]
            and r["decision_inputs"] == [dict(id=plan.KEY, path=str(plan.DEC), checksum=plan.PIN)]
            and r["baseline_verified"]["predecessor"] == git("rev-parse", "HEAD^")
            and audit["actor"] != audit["analyst_actor"] and audit["evidence"] == a["packaging_evidence"]["review_evidence"]
            and audit["projected_snapshot"] == report["projected_snapshots"]["audit_snapshot"]
            and audit["projected_publication"] == report["projected_publication"], "Approval scope")
    projection = plan.project()
    records, rows, index, coverage, summary = projection
    files = plan.outputs(projection, report["test_result"])
    require(not validate_outputs(ROOT, files) and all(f.path.read_bytes() == f.content for f in files),
            "Builder reproduction")
    require(b.edges_path.read_bytes() == files[0].content and index == a["operation_index"]
            and a["node_registrations"] == [x["proposed_id"] for x in report["node_registrations"]]
            and a["node_registrations"] == [x["proposed_id"] for x in r["node_registry_decisions"]
                                            if x["disposition"] == "approved"], "Operation drift")
    for rec, vote in zip(records, r["edge_decisions"], strict=True):
        require(vote["disposition"] == "approved" and vote["operation"] == "addition"
                and rec["row"].items() <= vote.items() and vote["ref"] == rec["assertion_id"]
                and vote["csv_row"] == rec["csv_row"], vote)
    return b, r, report


def hashes(report):
    files = report["projected_snapshots"]["files"]
    return {str(p): files[str(p) if p in DATA[5:] else "registries/nodes.csv" if p == DATA[3] else p.name]
            for p in DATA}


def rebuild():
    """Apply the reviewed CSV only in a disposable checkout."""
    require(ROOT.parent.name.startswith("sd126-"), "Expected rehearsal")
    report = json.loads((ROOT/plan.REPORT).read_bytes())
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    original = paths.edges.read_bytes()
    _, old = retrieval.verified_snapshot()
    rows = read_csv_rows(ROOT/ART/f"approved/{BID}.edges.csv")
    identities = load_mapping(ROOT/plan.DEC)["canonical_migration"]["nodes"]
    # append registers every identity first, then adds rows in CSV order.
    changes = plan.append(graph, registry, rows, identities)
    require(changes == report["affected_endpoints"] and len(registry.ids) == 1059, "Endpoint drift")
    registry.save(paths.registry)
    graph.save(paths)
    require(paths.edges.read_bytes().startswith(original), "Baseline mutation")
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
                                    "--scope", AUDIT/"scope.txt", "--check", AUDIT, "--summary"], cwd=root)
    require(json.loads(audit) == json.loads((root/AUDIT/"check.json").read_bytes()), "Audit drift")
    result = json.loads(subprocess.check_output([sys.executable, "-B", "-m", "adnd1e_integrator.cli",
                         "--ruleset-id", "shadowdark", "validate"], cwd=root))
    require(not result["findings"] and result["edges"] == 1992 and result["nodes"] == 764, result)
    preflight = json.loads(subprocess.check_output([ROOT/"local-rag/.venv/bin/python", "-B",
                           "local-rag/build_database.py", "preflight"], cwd=root))
    require(preflight["integration"] == iid and preflight["counts"]["Assertion"] == 1992
            and not preflight["citation_defects"] and not preflight["semantic_warnings"], preflight)
    subprocess.run([sys.executable, "-B", "-m", "unittest", "tooling.tests.test_shadowdark_0126",
                    "tooling.reviewer.tests.test_november6_audit_regressions"], cwd=root, check=True)


def records(batch, iid, stamp, snapshot):
    b, review, report = batch
    prior = json.loads((ROOT/plan.BASE).read_bytes())
    manifest = SD/f"manifests/{iid}.json"
    terminal = ART/f"integrated/{iid}-{BID}.json"
    validation = SD/f"reports/{iid}.validation.json"
    diff = SD/f"reports/{iid}.diff.md"
    scope = dict(schema_version="1.0", status="integrated", ruleset_id="shadowdark", constitution_version="1.9",
                 revision=1, supersedes=None, integration_id=iid,
                 handoff=dict(next_role="none", readiness="terminal", reason="Encounter migration integrated", blocking_ids=[]))
    bundle = dict(book_id="sd", bundle_id=BID, packet_id="cross-packet", review_id=review["id"],
                  review_checksum=checksum_file(b.review_path), gup_id=plan.GID, gur_id=None,
                  rows_applied=25, operations=dict(additions=25, updates=0, pending_additions=0, node_registrations=2),
                  components=b.component_records(ROOT)+[b.manifest["components"][1]])
    counts = dict(before=prior["counts"]["after"], after=dict(edges=1992, nodes=764, registry=1059),
                  edges_added=25, edges_updated=0, nodes_added=2, registry_added=2)
    checks = ["signed sources and exact component reproduction", "15 book subsets and individual removals",
              "134 findings, 60 removal tests, 48 nonblank lines", "graph parity, schemas and invariants",
              "strict evidence replay, four link sets and importer preflight", "migration and Reviewer regressions"]
    audit = review["mechanical_coverage_reconciliation"]
    release = dict(authority=[plan.KEY], approval_checksums={BID: PIN}, decision_inputs=review["decision_inputs"],
                   validator_release=prior["release"]["validator_release"], graph_version=prior["release"]["graph_version"],
                   data=hashes(report), checks=checks, snapshot_before=report["baseline_publication"],
                   snapshot_after=report["projected_publication"], mechanical_coverage_check=audit,
                   deferred_to_analyst=[], coverage=report["coverage"], affected_endpoints=report["affected_endpoints"])
    files = {("registries/nodes.csv" if p == DATA[3] else p.name):
             dict(before=snapshot["files"][str(p)], after=release["data"][str(p)]) for p in DATA[:4]}
    main = dict(**scope, id=iid, integrated_at_utc=stamp, tool=dict(name="adnd1e-integrator.release_0126",
                version="1.0.0", checksum=checksum_file(ROOT/SELF)), schema_versions=prior["schema_versions"],
                approved_bundles=[bundle], release=release, architect_decisions=[plan.KEY], counts=counts,
                canonical_files=files, registry_changes=dict(nodes_added=report["node_registrations"]),
                derived_rebuild=dict(nodes_changed=len(report["affected_endpoints"]), graph_json_rebuilt=True),
                edges_added=report["additions"], edges_updated=[], rollback_snapshot=snapshot,
                branch=BRANCH, base_commit=BASE, predecessor_commit=HEAD, commit_hash=None,
                validation=dict(baseline_findings=0, post_batch_findings=0, introduced_by_this_batch=0, report=str(validation)))
    result = dict(integration_id=iid, checks=checks, counts=counts, inputs=report["inputs"], outputs=hashes(report),
                  findings=[], rehearsals=2, rollback="failure after rebuild and record publication restored all inputs",
                  mechanical_audit=json.loads((ROOT/AUDIT/"check.json").read_bytes()),
                  removal_tests=report["expected_removal_tests"], provenance_exception=report["provenance_exception"])
    summary = f"""# {iid} — DEC-2026-0126

Registered Setting Up a Bout and Stuck Raft before appending 21 CS2 and 4 CS3 assertions.
Preserved all 1,967 original assertions in order, Core degrees, display repairs and redirects.
The graph now has 1,992 assertions, 764 active identities and 1,059 registrations.

## Appended assertions in order

"""
    for n, rec in enumerate(report["additions"], 1969):
        row = rec["row"]
        summary += f"- CSV {n} — {row['source_id']} {row['edge_type']} {row['target_id']} ({row['aspect']})\n"
    return {validation: json_bytes(result), diff: summary.encode(),
            terminal: json_bytes(dict(**scope, **bundle, id=terminal.stem, integration_manifest=str(manifest))),
            manifest: json_bytes(main)}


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
                            "from adnd1e_integrator.release_0126 import rebuild; rebuild()"], cwd=root, check=True)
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
    return {str(p): checksum_file(ROOT/p) for p in [*inputs(ROOT, "dec_0123"), plan.REPORT]}


def release(apply):
    pins = inventory()
    batch = admit()
    print("Admission passed", flush=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    iid = next_integration_id(ROOT/SD/"manifests", date.today().strftime("%Y%m%d"), ROOT/SD/"reports")
    expected = None
    with TemporaryDirectory(prefix="sd126-") as temp:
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
