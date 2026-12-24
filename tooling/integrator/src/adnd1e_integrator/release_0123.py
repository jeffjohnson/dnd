"""Bounded Pit Fighting bout migration under DEC-2026-0123."""
import json
from pathlib import Path
import subprocess
import sys

from artifact_io import validate_outputs, verify_inputs
from .checksums import checksum_file
from .release_0111 import require
from .release_0122 import aid, check_audit, check_pit_paths

APPROVALS = {
    "APPROVED-GUP-MIG-DEC-2026-0123-r02-r01": "sha256:342c9a002d92d07b741e1677037dc9b1c61f89d9fc873ad85c2b09d5af2d1a2c",
}
REPORT = Path("build/reports/GUP-MIG-DEC-2026-0123-r02.validation.json")
DIRECTORY = Path("books/shadowdark/cs2/artifacts/evidence/REV-GUP-MIG-DEC-2026-0123-r01-r01")
SNAPSHOT = "5fac6e636ba98b447198b560bacd70764d02a07eaf87e679b0b583f23f1000a4"


def verify(root, verification):
    from adnd1e_builder import shadowdark_0123 as planner

    bundle = verification.bundle
    review = bundle.review
    report = json.loads((root / REPORT).read_bytes())
    projection = planner.project()
    records, rows, index, coverage, summary = projection
    outputs = planner.outputs(projection, report["test_result"])
    require(not validate_outputs(root, outputs), "Invalid Builder component")
    for out in outputs:
        require(out.path.read_bytes() == out.content, out.path)
    verify_inputs(root, summary["inputs"])
    audit = review["mechanical_coverage_reconciliation"]
    verify_inputs(root, audit["files"])
    require(audit["blind_reviewer_actor"] != audit["analyst_actor"]
            and audit["projected_snapshot"] == SNAPSHOT and len(coverage) == 42, "Audit drift")
    ops = verification.operations
    require(review["approval_ready"] and len(verification.checks) == 20
            and review["decision_inputs"] == [dict(id=planner.KEY, path=str(planner.DEC), checksum=planner.PIN)]
            and rows == verification.rows and index == bundle.manifest["operation_index"]
            and ops.added_rows == list(range(1, 18)) and not ops.updates and not ops.registrations
            and not verification.plan and not bundle.manifest["node_operations"]["count"],
            "Unexpected approval scope")
    for row, rec, vote in zip(rows, records, review["edge_decisions"], strict=True):
        require(vote["operation"] == "addition" and vote["disposition"] == "approved"
                and vote["ref"] == aid(row) == rec["assertion_id"]
                and vote["csv_row"] == rec["csv_row"] and vote["finding_id"] == rec["finding_id"]
                and row.items() <= vote.items(), vote)


def check_projection(root, backup, graph, batch, data):
    report = json.loads((root / REPORT).read_bytes())
    require((root / data[0]).read_bytes().startswith((backup / "edges_master.csv").read_bytes())
            and len(graph.edges) == len(set(map(aid, graph.edges))) == 1967
            and len(graph.nodes) == 762 and not batch.updated and not batch.registrations
            and not batch.node_retirements and len(batch.added) == 17
            and {d["id"] for d in batch.node_deltas} == set(report["affected_endpoints"]),
            "Unexpected graph delta")
    hashes = report["projected_snapshots"]["files"]
    for rel, name in zip(data[:4], ("edges_master.csv", "nodes_master.csv", "graph.json", "registries/nodes.csv")):
        require(checksum_file(root / rel) == hashes[name], rel)
    for item, row, rec in zip(batch.added, graph.edges[1950:], report["additions"], strict=True):
        require(row == rec["row"] and aid(row) == rec["assertion_id"], rec)
        item.update({key: rec[key] for key in ("assertion_id", "source_passage_id", "finding_id")})
    return {ref: [entry["source_ref"]] for entry in report["coverage"] for ref in entry.get("references", [])}


def check_coverage(root, graph, evidence):
    from adnd1e_builder import shadowdark_0123 as planner

    report = json.loads((root / REPORT).read_bytes())
    links, passages = check_pit_paths(root, graph, evidence, report, 1967)
    tests = planner.check_alternatives(graph.edges, links, evidence, passages, report["additions"])
    require(tests == report["expected_removal_tests"], "Alternative removal drift")
    return check_audit(root, DIRECTORY, SNAPSHOT, 1, 117, 33, 43)


def preflight(root, stage, iid):
    python = root / "local-rag/.venv/bin/python"
    result = subprocess.check_output([python if python.exists() else sys.executable, "-B",
                                      "local-rag/build_database.py", "preflight"], cwd=stage)
    report = json.loads(result)
    require(report["integration"] == iid and report["counts"]["Assertion"] == 1967
            and not report["citation_defects"] and not report["semantic_warnings"], report)
