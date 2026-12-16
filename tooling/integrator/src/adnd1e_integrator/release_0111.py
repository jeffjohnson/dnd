"""One-shot Shadowdark DEC-2026-0111 release. Run as a module from the repo root."""
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from collections import Counter

import yaml
from jsonschema import Draft202012Validator
from .bundles import ready_queue
from .canonical import CanonicalGraph, CanonicalPaths, read_csv_rows
from .checksums import checksum_bytes, checksum_file
from .integrate import integrate, next_integration_id, IntegrationError
from .records import write_records
from .snapshot import Transaction
from artifact_io import Output, artifact_schemas, publish, validate_content, verify_inputs
from shadowdark import preview_remediation, retrieval
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_sd_edges

ID = "APPROVED-GUP-MIG-DEC-2026-0111-r01-r01"
APPROVED = "sha256:bccc3fde8dac5f5821a7f2ca6f697446015736563d5cf4a8fae88c726fbe75ae"
SD = Path("rulesets/shadowdark")
BOOK = Path("books/shadowdark/sd")
SIDECARS = [SD/"cross-book/assertion_evidence.jsonl", BOOK/"jsonl/edge_passage_links.jsonl",
            BOOK/"jsonl/edge_link_report.json"]
DATA = [SD/"canonical"/f for f in ("edges_master.csv", "nodes_master.csv", "graph.json")] + SIDECARS
DEC = SD/"escalations/decisions/DEC-2026-0111.yaml"
PREVIEW = Path("reports/SHADOWDARK_REMEDIATION_PREVIEW.json")


def require(ok, reason):
    if not ok:
        raise IntegrationError(str(reason))


def select(root):
    queue = ready_queue(root, "shadowdark", ["sd", "cs1", "cs3"])
    require(not queue["queue_integrity"], queue["queue_integrity"])
    matches = [b for b in queue["ready"] if b.bundle_id == ID]
    require(len(matches) == 1, "Expected one active approved leaf")
    require(not any(ID in str(d) for d in queue["diagnostics"]), "Bundle diagnostic")
    return matches[0]


def verify_authority(root, b, graph):
    require(checksum_file(b.manifest_path) == APPROVED, "Approval changed")
    manifest, review = b.manifest, b.review
    verify_inputs(root, manifest["packaging_evidence"]["inputs"])
    d = yaml.safe_load((root/DEC).read_bytes())
    verify_inputs(root, {e["path"]: e["checksum"] for e in d["evidence"]})
    ref = review["reviewed_gup"]
    path = root/ref["path"]
    gup = yaml.safe_load(path.read_bytes())
    for kind, artifact in [("approved-bundle", b.manifest_path), ("review", b.review_path),
                           ("architect-decision", root/DEC), ("gup", path)]:
        issues = validate_content(artifact.read_bytes(), artifact_schemas(root, kind, "shadowdark"))
        require(not issues, issues[:2])
    report = json.loads((root/gup["validation_report"]).read_bytes())
    index = manifest["operation_index"]
    digest = checksum_bytes(json.dumps(index, sort_keys=True, separators=(",", ":"),
                                      ensure_ascii=False).encode())
    require(all(r["operation_index_checksum"] == digest for r in (manifest, ref, gup, report))
            and index == gup["operation_index"] and report["test_result"]["passed"]
            and manifest["approves"]["gup_checksum"] == checksum_file(path)
            and d["status"] == review["status"] == manifest["status"] == "approved"
            and gup["authority"] == review["authority"] == manifest["authority"] == [d["id"]]
            and gup["provenance"]["decision_inputs"] == review["decision_inputs"]
            and checksum_file(b.edges_path) == gup["edge_csv_checksum"], "Approval lineage mismatch")
    baseline = d["baseline"]
    verify_inputs(root, {x["path"]: x["checksum"] for x in baseline.values()})
    nodes = {n["id"] for n in read_csv_rows(root/SD/"registries/nodes.csv")}
    require(graph.node_ids - nodes == {"item_weapon", "spell_control_water"}, "Registry drift")
    expected = json.loads((root/PREVIEW).read_bytes())["changes"]
    require(preview_remediation.preview()["changes"] == expected, "Replay disagreement")
    require(len(index["updates"]) == 11 and sum(len(u["changes"]) for u in index["updates"]) == 24,
            "Patch scope")
    for i, (u, decision, vote, change, row, e) in enumerate(zip(
            index["updates"], d["canonical_migration"]["edge_field_updates"], review["edge_decisions"],
            gup["canonical_changes"], read_csv_rows(b.edges_path), expected, strict=True), 1):
        line = u["canonical_row"]
        before = graph.edges[line - 2]
        delta = {k: {"from": before[k], "to": v} for k, v in row.items() if v != before[k]}
        require(i == u["csv_row"] == vote["csv_row"] and vote["disposition"] == "approved"
                and line == decision["canonical_row"] == vote["canonical_row"] == change["canonical_row"] == e["line"]
                and delta == decision["changes"] == change["changes"]
                and set(delta) == set(vote["fields_changed"])
                and u["ref"] == vote["ref"] == decision["assertion_id"] == compute_assertion_id("shadowdark", row)
                and before == e["before"] == change["before"] and row == e["after"]
                and {row["source_id"], row["target_id"]} <= nodes, f"Update mismatch at {line}")


def validate_projection(root, batch):
    graph = CanonicalGraph.load(CanonicalPaths(root, "shadowdark"))
    edges = graph.edges
    expected = json.loads((root/SD/"canonical/graph.json").read_bytes())
    require(graph.to_graph_json() == expected and len(graph.nodes) == 737, "Graph parity")
    require(len(batch.updated) == 11 and not batch.after["findings"] and not batch.polarity_corrections,
            "Unexpected operations or invariant findings")
    require(Counter(e["status"] for e in edges) == {"core":1358,"optional":451}, "Status drift")
    schema = Draft202012Validator(json.loads((root/"schemas/shadowdark/graph/edge.schema.json").read_bytes()))
    for row in edges:
        schema.validate(row)
    old = read_csv_rows(root/batch.snapshot["path"]/"edges_master.csv")
    changes = {c["line"]: c["after"] for c in json.loads((root/PREVIEW).read_bytes())["changes"]}
    require(edges == [changes.get(i,e) for i,e in enumerate(old,2)], "Unapproved graph change")
    sys.path.insert(0, str(root/"tooling/reviewer/tests"))
    from test_remediation_regressions import TestRulesGraphRemediation
    regression = TestRulesGraphRemediation()
    regression.graph = expected
    regression.test_sd_013_overrides_resolve_targets_and_basis()
    _, records = retrieval.verified_snapshot()
    require(len(records) == 41 and [r["book"] for r in records if r["primary"]] == ["SD"]*10,
            "Wrong evidence set")
    for spell in {r["source_node_id"] for r in records}:
        for books in [{"SD"}, {"CS1"}, {"SD","CS1"}]:
            result = retrieval.lookup_tier(records, spell, books)
            require({r["book"] for r in result["support"]} == books
                    and ("class_witch" in {r["list_class_id"] for r in result["support"]}) == ("CS1" in books)
                    and bool(result["conflicts"]) == (spell == "spell_shapechange" and "SD" in books),
                    spell)


def stage(root, iid, fail=False):
    bundle = select(root)
    def finish(batch):
        retrieval.main(["build"])
        links, report = link_sd_edges(root/DATA[0], root/BOOK/"jsonl/passages.jsonl",
                                      root/SIDECARS[1], root/SIDECARS[2])
        if fail:
            raise RuntimeError("injected rebuild failure")
        require(len(links) == 1397 and report["summary"]["citation_defects"] == 222
                and not any(r["citation_defect"] for r in links
                            if r["edge_csv_line"] in preview_remediation.SHARED_TIERS), "Link drift")
        validate_projection(root, batch)
        batch.release = dict(authority=["DEC-2026-0111"], approval_checksum=APPROVED,
                             registry_gaps_preserved=["item_weapon","spell_control_water"],
                             decision_checksum=checksum_file(root/DEC),
                             checks=["source replay", "edge schemas", "graph parity", "SD-013",
                                     "30 tier lookups", "41 evidence records", "1397 links, 222 flags"],
                             data={str(p): checksum_file(root/p) for p in DATA})
        written = write_records(batch, root, "shadowdark", "1.8", schema_root=root)
        for name, p in written.items():
            if name == "manifest" or name.startswith("integrated:"):
                subprocess.run([sys.executable, "-B", root/"tooling/common/validate_artifact.py", p,
                                "--schema",root/"schemas/common/integration-record.schema.json"], check=True)
        (root/"outputs.json").write_text(json.dumps([str(p.relative_to(root)) for p in written.values()]))
    before = [checksum_file(root/p) for p in DATA]
    try:
        integrate(root, "shadowdark", [bundle], iid, record_writer=finish, shadowdark_stage=True)
    except RuntimeError as exc:
        if not fail or str(exc) != "injected rebuild failure":
            raise
        require(before == [checksum_file(root/p) for p in DATA] and not (root/"outputs.json").exists(),
                "Rollback failed")
        print("Injected failure rolled back")
    else:
        require(not fail, "Failure injection did not fire")


def inputs(root):
    # Copy only the namespaces involved in this cross-book release.
    sources = [SD, "schemas", "contracts", "tooling", BOOK, "books/shadowdark/cs1",
               "books/shadowdark/cs3", PREVIEW, "reports/SHADOWDARK_REMEDIATION_VALIDATION_FOR_CODEX.md",
               "build/reports/GUP-MIG-DEC-2026-0111-r01.validation.json"]
    return {p.relative_to(root): checksum_file(p)
            for name in sources for p in ((root/name).rglob("*") if (root/name).is_dir() else [root/name])
            if p.is_file() and "__pycache__" not in p.parts}


def rehearse(root, tmp, iid, pins, fail=False):
    for rel in pins:
        (tmp/rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root/rel, tmp/rel)
    verify_inputs(tmp, pins)
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(tmp/"tooling"/p) for p in
        ("integrator/src", "common", "builder/src")] + [env.get("PYTHONPATH","")])
    cmd = [sys.executable, "-B", "-m", "adnd1e_integrator.release_0111", "_stage", iid]
    subprocess.run(cmd + (["--fail"] if fail else []), cwd=tmp, env=env, check=True)
    if fail:
        verify_inputs(tmp, pins)
    return {str(p):checksum_file(tmp/p) for p in DATA}


def commit(root, stage_dir, iid, pins, hashes):
    records = [Path(s) for s in json.loads((stage_dir/"outputs.json").read_bytes())]
    require(len(records) == 4 and records[0] == SD/f"manifests/{iid}.json", "Terminal record set")
    require(not any((root/p).exists() for p in records), "Terminal record already exists")
    manifest = json.loads((stage_dir/records[0]).read_bytes())
    require(manifest["release"]["data"] == hashes, "Staged manifest changed")
    verify_inputs(stage_dir, hashes)
    backup = root/"build/snapshots"/iid
    backup.mkdir(parents=True, exist_ok=False)
    require(inputs(root) == pins, "Release inputs changed during rehearsal")
    with Transaction([root/p for p in DATA]+[root/SD/"registries/nodes.csv"], backup) as txn:
        require(txn.snapshot.as_dict(root) == manifest["rollback_snapshot"], "Snapshot mismatch")
        for p in DATA:
            target = root/p
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
                f.write((stage_dir/p).read_bytes())
            temp = Path(f.name)
            try:
                shutil.copymode(target, temp)
                os.replace(temp, target)
            finally:
                temp.unlink(missing_ok=True)
        require(inputs(root) == {**pins, **{Path(k):v for k,v in hashes.items()}}, "Publication drift")
        retrieval.verified_snapshot()
        # Exclusive terminal writes, manifest last. The shared publisher
        # removes its own partial outputs on failure before graph rollback.
        publish(root, [Output(root/p, (stage_dir/p).read_bytes()) for p in records[1:]+records[:1]],
                expected_inputs=hashes)


def release(root, apply):
    select(root)
    require(yaml.safe_load((root/SD/"ruleset.yaml").read_bytes())["constitution_version"] == "1.8",
            "Constitution changed")
    iid = next_integration_id(root/SD/"manifests",datetime.date.today().strftime("%Y%m%d"),root/SD/"reports")
    pins = inputs(root)
    with tempfile.TemporaryDirectory(prefix="sd-release-") as directory:
        tmp = Path(directory)
        first = rehearse(root, tmp/"first", iid, pins)
        second = rehearse(root, tmp/"second", iid, pins)
        require(first == second, "Non-deterministic graph or sidecars")
        print("Identical rehearsals", first, flush=True)
        rehearse(root, tmp/"rollback", iid, pins, fail=True)
        if apply:
            select(root)
            commit(root, tmp/"second", iid, pins, second)
            print("Integrated", iid)


if __name__ == "__main__":
    if sys.argv[1:2] == ["_stage"]:
        require(Path.cwd().parent.name.startswith("sd-release-"), "Expected isolated stage")
        stage(Path.cwd(), sys.argv[2], "--fail" in sys.argv)
    else:
        release(Path.cwd(), sys.argv[1:] == ["--apply"])
