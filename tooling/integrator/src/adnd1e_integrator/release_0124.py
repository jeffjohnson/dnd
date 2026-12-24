"""One-shot DEC-2026-0124 transaction. Default to isolated rollback and rehearsals."""
import argparse
from collections import Counter
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile

from artifact_io import Output, artifact_schemas, digest, json_bytes, load_mapping, publish, validate_content, verify_inputs
from adnd1e_builder import shadowdark_0124 as plan
from .release_cleanup import BOOKS, SD, DATA, inputs, next_integration_id, ready_queue, require
from .release_0123 import preflight
from .canonical import CanonicalGraph, CanonicalPaths, Registry, RegistryRow, read_csv_rows
from .snapshot import Transaction
from .checksums import checksum_file

ROOT = plan.ROOT
BID = "APPROVED-GUP-MIG-DEC-2026-0124-r01-r01"
BUNDLE = "sha256:54c38f038d2c3a0634a767a1ef307031f20d18800f1a7cdb4aa6b4b178cb3ce3"
REVIEW = "sha256:2b98cffe437f063d0030dc7a2fd169caaad83ae62e1e80eae681f9fb35f4b825"
ART = Path("books/shadowdark/sd/artifacts")
OLD = "INT-20261222-003"


DEC = SD/"escalations/decisions/DEC-2026-0125.yaml"
PIN = "sha256:8f8df187280b69c570df4eb10874c353d80abf95816a226bb8779ea7dc0003d6"
EVIDENCE = str(DATA[4])
IMP = SD/"decision-implementations/IMP-DEC-2026-0125-r01.yaml"
REV = SD/f"decision-implementation-reviews/REV-{IMP.stem}-r01.yaml"


def authorize(apply, review_pin):
    verify_inputs(ROOT, {str(DEC): PIN})
    decision = load_mapping(ROOT/DEC)
    verify_inputs(ROOT, {r["path"]: r["checksum"] for r in decision["evidence"]})
    authority = {str(DEC): PIN}
    if apply:
        require(review_pin and checksum_file(ROOT/REV) == review_pin, "Missing independent approval pin")
        for path, kind in [(IMP, "decision-implementation"), (REV, "decision-implementation-review")]:
            errors = validate_content((ROOT/path).read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
            require(not errors and list((ROOT/path.parent).glob("*DEC-2026-0125-*.yaml")) == [ROOT/path],
                    f"Invalid or superseded {path}")
            authority[str(path)] = checksum_file(ROOT/path)
        imp, rev = load_mapping(ROOT/IMP), load_mapping(ROOT/REV)
        require(rev["reviewed_implementation"] == dict(id=IMP.stem, path=str(IMP), checksum=authority[str(IMP)])
                and rev["decision_input"] == imp["decision_input"] == dict(id=DEC.stem, path=str(DEC), checksum=PIN)
                and rev["overall_disposition"] == "approved" and rev["reviewed_by"] == "reviewer"
                and sorted(x["acceptance_test_index"] for x in rev["acceptance_dispositions"]
                           if x["disposition"] == "verified") == [1, 2, 3, 4]
                and imp["approval_ready"] and imp["implemented_by"] == "integrator"
                and imp["implementation_files"] == [dict(path=str(Path(__file__).relative_to(ROOT)),
                                                          checksum=checksum_file(Path(__file__)))], "Review drift")
    return decision, authority


def snapshot_digest(root):
    names = [str(p) for p in DATA[:3]] + [f"books/shadowdark/{book}/jsonl/passages.jsonl" for book in ("sd", "cs1")]
    hashes = {name: checksum_file(root/name).split(":")[1] for name in names}
    return digest(json.dumps(hashes, sort_keys=True).encode()).split(":")[1]


def replay(root, project=False):
    # Import retrieval in a fresh process so its module-level root points at this rehearsal.
    method = "_snapshot" if project else "verified_snapshot"
    script = f"""from shadowdark import retrieval as r
import sys
edges, rows = r.{method}()
if len(edges) != 1967 or len(rows) != 45:
    raise ValueError('Evidence cardinality')
sys.stdout.buffer.write(r._serialize(rows).encode())
"""
    return subprocess.run([sys.executable, "-B", "-c", script], cwd=root, capture_output=True,
                          env=dict(os.environ, PYTHONPATH=str(root/"tooling/common")))


def bind(root, ruling, original, manifest, projection):
    path = root/EVIDENCE
    require(snapshot_digest(root) == ruling["snapshot_after"] and path.read_bytes() == original, "Binding inputs")
    result = replay(root, project=True)
    require(not result.returncode and digest(result.stdout) == ruling["projected_evidence_checksum"], result.stderr)
    rows = list(map(json.loads, result.stdout.splitlines()))
    require(len(rows) == 45 and all(row["snapshot_sha256"] == ruling["snapshot_after"] for row in rows),
            "Unexpected evidence binding")
    reversed_rows = [dict(row, snapshot_sha256=ruling["snapshot_before"]) for row in rows]
    from shadowdark.retrieval import _serialize
    require(_serialize(reversed_rows).encode() == original, "Evidence changed beyond snapshot")
    if root != ROOT:
        # Pin the intentionally stale sidecar in an isolated test manifest so
        # the importer reaches strict replay instead of failing its file inventory.
        test_manifest = root/SD/f"manifests/{manifest['id']}.json"
        manifest["release"]["data"] = projection
        with test_manifest.open("xb") as stream:
            stream.write(json_bytes(manifest))
        try:
            stale = subprocess.run([ROOT/"local-rag/.venv/bin/python", "-B",
                                    "local-rag/build_database.py", "preflight"], cwd=root, capture_output=True)
        finally:
            test_manifest.unlink()
        require(stale.returncode and b"Stale or invalid assertion evidence" in stale.stderr, stale.stderr)
        altered = [dict(rows[0], page_start=-1), *rows[1:]]
        path.write_bytes(_serialize(altered).encode())
        bad = replay(root)
        require(bad.returncode and b"Stale or invalid assertion evidence" in bad.stderr, bad.stderr)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(result.stdout)
    try:
        shutil.copymode(path, stream.name)
        os.replace(stream.name, path)
    finally:
        Path(stream.name).unlink(missing_ok=True)
    strict = replay(root)
    require(not strict.returncode and strict.stdout == result.stdout, strict.stderr)


def admit():
    queue = ready_queue(ROOT, "shadowdark", list(BOOKS))
    require(not queue["queue_integrity"] and BID not in str(queue["diagnostics"]), "Queue integrity")
    b, = [b for b in queue["ready"] if b.bundle_id == BID]
    b.review = load_mapping(b.review_path)
    require(b.is_direct_migration and not b.edges_path and checksum_file(b.manifest_path) == BUNDLE
            and checksum_file(b.review_path) == REVIEW and b.review["approval_ready"], "Approval drift")
    for path, kind in [(b.manifest_path, "approved-bundle"), (b.review_path, "review"),
                       (ROOT/plan.DEC, "architect-decision")]:
        errors = validate_content(path.read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
        require(not errors, errors)
    for folder, path in [("approved", b.manifest_path), ("reviews", b.review_path), ("gup", plan.GUP)]:
        require(list((ROOT/ART/folder).glob("*MIG-DEC-2026-0124-*.yaml")) == [path], "Forked lineage")
    verify_inputs(ROOT, {r["path"]: r["checksum"] for r in b.manifest["components"]})
    projection = plan.project()
    doc, pins, details = projection
    report = json.loads(plan.REPORT.read_bytes())
    plan.finish(projection, report["test_result"])
    gup = load_mapping(plan.GUP)
    base = json.loads((ROOT/plan.BASE).read_bytes())
    require(base["release"]["data"] == doc["baseline"] and len(doc["baseline"]) == 13
            and b.review["decision_inputs"] == gup["provenance"]["decision_inputs"]
            and all(gup[k] == v for k, v in doc["approved_plan"].items())
            and b.review["degree_decision"]["checksum"] == digest(json_bytes(details["degree_projection"])),
            "Scope drift")
    subprocess.run([sys.executable, "-B", "-m", "unittest", "tooling.tests.test_shadowdark_0124"], check=True)
    return b, doc, gup, report, base


def rebuild(root, doc, gup, report):
    paths = CanonicalPaths(root, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    degree = Counter(e[k] for e in graph.edges for k in ("source_id", "target_id"))
    before = [r.values.copy() for r in registry.rows]
    require(before == report["registry_before"] and len(before) == 1056 and len(degree) == 762
            and plan.OLD not in degree and not registry.ids & {plan.WATER, plan.WEAPON}, "Registry baseline")
    addition, = gup["node_changes"]["additions_proposed"]
    swap, = gup["node_changes"]["replacements"]
    retired, = [r for r in registry.rows if r.values["id"] == swap["retired_id"]]
    retired.values.update(id=swap["canonical_id"], label=swap["canonical_label"])
    registry.rows.append(RegistryRow(dict(id=addition["proposed_id"], label=addition["proposed_label"],
                                          kind=addition["kind"], degree="0", roles="", subtype="")))
    corrected = {}
    for row in registry.rows:
        v = row.values
        key = v["id"]
        if key not in (plan.WATER, plan.WEAPON) and int(v["degree"]) != degree[key]:
            corrected[key] = (int(v["degree"]), degree[key])
        v["degree"] = str(degree[key])
    audit = read_csv_rows(root/f"reports/SHADOWDARK_REGISTRY_DEGREES_{OLD}.csv")
    require(corrected == {x["node_id"]: (int(x["registry_degree"]), int(x["canonical_degree"])) for x in audit}
            and len(corrected) == 222 and corrected["item_armor"] == (15, 30)
            and [r.values for r in registry.rows] == report["registry_after"], "Degree drift")
    for n in graph.nodes:
        if n["id"] in doc["display_rebuild"]:
            display = doc["display_rebuild"][n["id"]]
            require(n["label"] == display["canonical"], n)
            n["label"] = display["registry"]
    with TemporaryDirectory() as directory:
        tmp = CanonicalPaths(Path(directory), "shadowdark")
        tmp.registry.parent.mkdir(parents=True)
        registry.save(tmp.registry)
        graph.save(tmp)
        verify_inputs(Path(directory), gup["projected_checksums"])
        require(tmp.edges.read_bytes() == paths.edges.read_bytes(), "Edge drift")
        for name in gup["projected_checksums"]:
            target = root/name
            with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                stream.write((Path(directory)/name).read_bytes())
            try:
                shutil.copymode(target, stream.name)
                os.replace(stream.name, target)
            finally:
                Path(stream.name).unlink(missing_ok=True)


def check(root, hashes, iid):
    verify_inputs(root, hashes)
    paths = CanonicalPaths(root, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    nodes = {n["id"]: n for n in graph.nodes}
    degree = Counter(e[k] for e in graph.edges for k in ("source_id", "target_id"))
    require(graph.to_graph_json() == json.loads(paths.graph_json.read_bytes())
            and len(graph.edges) == 1967 and nodes.keys() == degree.keys() and len(nodes) == 762
            and len(registry.rows) == len(registry.ids) == 1057 and degree.keys() <= registry.ids
            and len(registry.ids - degree.keys()) == 295 and plan.OLD not in registry.ids, "Parity")
    for row in registry.rows:
        v = row.values
        k = v["id"]
        require(int(v["degree"]) == degree[k] and (not degree[k] or v["label"] == nodes[k]["label"]), k)
    result = json.loads(subprocess.check_output([sys.executable, "-B", "-m", "adnd1e_integrator.cli",
                        "--repo-root", root, "--ruleset-id", "shadowdark", "validate"], cwd=ROOT))
    require(not result["findings"], result)
    preflight(ROOT, root, iid)


def records(iid, batch, hashes, snapshot, stamp):
    b, doc, gup, report, base, ruling, authority = batch
    manifest = SD/f"manifests/{iid}.json"
    validation = SD/f"reports/{iid}.validation.json"
    diff = SD/f"reports/{iid}.diff.md"
    terminal = ART/f"integrated/{iid}-{BID}.json"
    scope = dict(schema_version="1.0", ruleset_id="shadowdark", status="integrated",
                 constitution_version="1.9", revision=1, supersedes=None, integration_id=iid,
                 handoff=dict(next_role="none", readiness="terminal", reason="Registry reconciled", blocking_ids=[]))
    item = dict(bundle_id=BID, book_id="sd", packet_id="cross-packet", review_id=b.review_id,
                review_checksum=REVIEW, gup_id=b.gup_id, gur_id=None, rows_applied=0,
                components=b.component_records(ROOT) + b.manifest["components"])
    checks = ["signed SD r01, redirect and headings", "scoped approval and component checksums",
              "v1 and v3 negative controls", "independent incident recount", "graph parity and invariants",
              "unchanged edges and links, verified reversible evidence binding", "importer preflight"]
    counts = dict(before=base["counts"]["after"], after=dict(edges=1967, nodes=762, registry=1057),
                  edges_added=0, edges_updated=0, nodes_added=0, registry_added=1)
    release = dict(authority=gup["authority"], approval_checksums={BID: BUNDLE},
                   validator_release=base["release"]["validator_release"], graph_version=base["release"]["graph_version"],
                   checks=checks, data=hashes, release_authority=authority,
                   snapshot_before=ruling["snapshot_before"], snapshot_after=ruling["snapshot_after"], decision_inputs=b.review["decision_inputs"],
                   registry_gaps_preserved=[], mechanical_coverage=gup["mechanical_coverage"])
    files = {("registries/nodes.csv" if p.name == "nodes.csv" else p.name):
             dict(before=doc["baseline"][str(p)], after=hashes[str(p)]) for p in DATA[:5]}
    main = dict(**scope, id=iid, integrated_at_utc=stamp, tool=dict(name="adnd1e-integrator.release_0124",
                version="1.0.0", checksum=checksum_file(Path(__file__))), schema_versions=base["schema_versions"],
                approved_bundles=[item], release=release, architect_decisions=gup["authority"], counts=counts,
                canonical_files=files, registry_changes=gup["registry_changes_audit"],
                derived_rebuild=dict(degrees=gup["degree_projection"], displays=gup["display_projection"]),
                edges_added=[], edges_updated=[], rollback_snapshot=snapshot, commit_hash=None,
                validation=dict(baseline_findings=0, post_batch_findings=0, introduced_by_this_batch=0,
                                report=str(validation)))
    result = dict(integration_id=iid, checks=checks, counts=counts, inputs=report["inputs"], outputs=hashes,
                  findings=[], rehearsals=2, rollback="injected failure after rebuild restored all inputs",
                  lineage_scope="Shadowdark direct migration only")
    summary = f"""# {iid} — DEC-2026-0124

Replaced Control Weather with Control Water (5 incidents) and appended Weapons (42).
Recounted 222 existing degrees including Armor from 15 to 30. Preserved 295 inactive registrations.
The three node displays now read Rat, Giant / Snake, Giant / The D6 Decider.

All 1,967 assertions, 762 identities, redirects and four link sets are unchanged.
Only snapshot_sha256 changed in 45 evidence records under DEC-2026-0125.
The four changed files are covered by the rollback snapshot.
The manifest lists each row change and the complete before and after hashes.
"""
    return {validation: json_bytes(result), diff: summary.encode(),
            terminal: json_bytes(dict(**scope, **item, id=terminal.stem, integration_manifest=str(manifest))),
            manifest: json_bytes(main)}


class InjectedFailure(Exception):
    pass


def execute(root, batch, iid, stamp, pins, expected=None, fail=False):
    _, doc, gup, report, _, ruling, authority = batch
    changes = gup["projected_checksums"]
    require(set(changes) == {str(p) for p in DATA[1:4]}, "Write scope")
    require(changes == ruling["projected_checksums"], "Projection mismatch")
    projection = {**doc["baseline"], **changes}
    changes = {**changes, EVIDENCE: ruling["projected_evidence_checksum"]}
    hashes = {**doc["baseline"], **changes}
    original = (root/EVIDENCE).read_bytes()
    before = replay(root)
    require(not before.returncode and before.stdout == original and snapshot_digest(root) == ruling["snapshot_before"],
            before.stderr)
    directory = root/"build/snapshots"/iid
    verify_inputs(root, pins)
    directory.mkdir(parents=True, exist_ok=False)
    with Transaction([root/p for p in changes], directory, discard_snapshot_on_rollback=True) as txn:
        snapshot = txn.snapshot.as_dict(root)
        require(snapshot["files"] == {k: doc["baseline"][k] for k in changes}, "Snapshot drift")
        outputs = records(iid, batch, hashes, snapshot, stamp)
        require(expected is None or outputs == expected, "Terminal drift")
        require(not any((root/p).exists() for p in outputs), "Terminal conflict")
        rebuild(root, doc, gup, report)
        verify_inputs(root, projection)
        bind(root, ruling, original, json.loads(outputs[SD/f"manifests/{iid}.json"]), projection)
        verify_inputs(root, hashes)
        updated = {**pins, **hashes}
        publish(root, [Output(root/p, content) for p, content in outputs.items()], expected_inputs=updated)
        try:
            if fail:
                raise InjectedFailure()
            check(root, hashes, iid)
            verify_inputs(root, updated)
            verify_inputs(root, {str(k): digest(v) for k, v in outputs.items()})
            for path in outputs:
                if path.suffix == ".json" and not path.name.endswith(".validation.json"):
                    subprocess.run([sys.executable, "-B", ROOT/"tooling/common/validate_artifact.py", root/path,
                                    "--schema", ROOT/"schemas/common/integration-record.schema.json"], check=True)
        except BaseException:
            for path, content in outputs.items():
                if (root/path).read_bytes() == content:
                    (root/path).unlink()
            raise
        return outputs


def inventory():
    pins = {str(k): v for k, v in inputs(ROOT, "dec_0123").items()}
    doc = load_mapping(ROOT/plan.DEC)
    for path in [plan.REPORT, *(ROOT/x["path"] for x in doc["evidence"])]:
        pins[str(path.relative_to(ROOT))] = checksum_file(path)
    require(max((ROOT/SD/"manifests").glob("INT-*.json")).stem == OLD, "Wrong baseline")
    return pins


def release(apply, review_pin=None):
    pins = inventory()
    batch = (*admit(), *authorize(apply, review_pin))
    print("Admission passed", flush=True)
    iid = next_integration_id(ROOT/SD/"manifests", date.today().strftime("%Y%m%d"), ROOT/SD/"reports")
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    expected = None
    for test in ("rollback", "first", "second"):
        with TemporaryDirectory(prefix="registry-") as directory:
            stage = Path(directory)
            for rel in pins:
                (stage/rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT/rel, stage/rel)
            try:
                expected = execute(stage, batch, iid, stamp, pins, expected, test == "rollback")
            except InjectedFailure:
                verify_inputs(stage, pins)
                require(test == "rollback" and {str(p.relative_to(stage)) for p in stage.rglob("*")
                                               if p.is_file()} == set(pins), "Rollback incomplete")
            print(test, "passed", flush=True)
    require(inventory() == pins, "Input drift")
    print("Identical release pins", json.loads(expected[SD/f"manifests/{iid}.json"])["release"]["data"], flush=True)
    if apply:
        require(authorize(apply, review_pin) == batch[-2:], "Authority drift")
        outputs = execute(ROOT, batch, iid, stamp, pins, expected)
        for path in outputs:
            print(path, checksum_file(ROOT/path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--review-checksum")
    args = parser.parse_args()
    release(args.apply, args.review_checksum)
