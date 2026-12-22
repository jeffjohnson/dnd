"""Admission and postconditions for the bounded DEC-2026-0118 Core Focus migration."""
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys

from artifact_io import validate_outputs, verify_inputs
from shadowdark import retrieval
from shadowdark.assertions import compute_assertion_id
from .canonical import read_csv_rows
from .checksums import checksum_file
from .release_0111 import BOOK, require

APPROVALS = {
    "APPROVED-GUP-MIG-DEC-2026-0118-r01-r01": "sha256:0df32333d4ba8bca4a253c7f234fd3647e64bac49aa2a25bf588b0261b689d41",
}
REPORT = Path("build/reports/GUP-MIG-DEC-2026-0118-r01.validation.json")
SCOPE = Path("books/shadowdark/sd/artifacts/evidence/ESC-2026-12-21T03.12.06.379Z/scope.txt")
EVIDENCE_DIR = Path("books/shadowdark/sd/artifacts/evidence/DEC-2026-0118/r01")
FOCUS = "rule_focus"


def aid(row):
    return compute_assertion_id("shadowdark", row)


def verify(root, verification):
    from adnd1e_builder import shadowdark_0118 as planner

    bundle = verification.bundle
    m, rev = bundle.manifest, bundle.review
    report = json.loads((root / REPORT).read_bytes())
    rows, index, coverage, summary = projection = planner.project()
    outputs = planner.outputs(projection, report["test_result"])
    require(not validate_outputs(root, outputs), "Invalid Builder component")
    for item in outputs:
        require((root / item.path.relative_to(planner.ROOT)).read_bytes() == item.content, item.path)
    verify_inputs(root, summary["inputs"])
    require(
        len(verification.checks) == 20
        and rev["approval_ready"]
        and m["constitution_version"] == rev["constitution_version"] == "1.9"
        and rev["decision_inputs"] == [dict(id=planner.KEY, path=str(planner.DEC), checksum=planner.PIN)]
        and len(rows) == 17
        and rows == verification.rows
        and index == m["operation_index"]
        and verification.operations.added_rows == list(range(1, 18))
        and not index["pending_additions"]
        and m["operation_index_checksum"] == rev["reviewed_gup"]["operation_index_checksum"]
        and not verification.operations.updates
        and not verification.plan,
        "Unexpected DEC-2026-0118 approval scope",
    )
    for i, (row, vote) in enumerate(zip(rows, rev["edge_decisions"], strict=True), 1):
        require(
            vote["csv_row"] == i
            and vote["ref"] == aid(row)
            and vote["disposition"] == "approved"
            and vote["operation"] == "addition"
            and all(
                row[k] == vote[k]
                for k in (
                    "source_id",
                    "target_id",
                    "edge_type",
                    "aspect",
                    "condition",
                    "polarity",
                    "polarity_basis",
                    "status",
                    "supersession_basis",
                )
            ),
            f"Vote mismatch on csv_row {i}",
        )
    ops = m["node_operations"]
    require(
        ops["count"] == 0
        and not ops["registrations"]
        and set(ops["registered_activations"]) == planner.ACTIVATE
        and {a["id"] for a in rev["registered_activations_verified"]} == planner.ACTIVATE,
        "Registered activation approval mismatch",
    )
    recon = rev["mechanical_coverage_reconciliation"]
    require(
        recon["status"] == "structural_checks_passed"
        and recon["accounted_passages"] == 11
        and recon["reconciled_findings"] == 132
        and recon["removal_tests"] == 23
        and recon["blind_reviewer_actor"].strip().casefold() != recon["analyst_actor"].strip().casefold(),
        "Incomplete Mechanical Coverage 1.0 reconciliation in Review",
    )
    for key in (
        "scope_file",
        "original_analyst_inventory",
        "analyst_successor_inventory",
        "analyst_lineage",
        "blind_reviewer_inventory",
        "resolution",
        "projected_audit_report",
    ):
        verify_inputs(root, {recon[key]["path"]: recon[key]["checksum"]})
    require(len(coverage) == 24, "Incomplete mechanical_coverage")


def check_projection(root, backup, graph, batch, data):
    from adnd1e_builder import shadowdark_0118 as planner

    report = json.loads((root / REPORT).read_bytes())
    touched = report["touched_nodes"]
    before = read_csv_rows(backup / "nodes_master.csv")
    expected = {r["id"]: r for r in before}
    require(
        len(before) == 744
        and not batch.registrations
        and len(batch.added) == 17
        and not batch.updated
        and {d["id"] for d in batch.node_deltas} == set(touched)
        and len(touched) == 12,
        "Unexpected DEC-2026-0118 node/edge delta",
    )
    for nid, delta in sorted(touched.items()):
        prior = expected.get(nid)
        require((dict(prior, roles="") if prior else None) == delta["before"], nid)
        expected[nid] = {k: v for k, v in delta["after"].items() if k != "roles"}
    require(len(expected) == 750 and list(expected.values()) == read_csv_rows(root / data[1]), "Node projection")
    for nid, deg in planner.EXPECTED_DEGREES.items():
        require(int(expected[nid]["degree"]) == deg, f"Degree mismatch {nid}: {expected[nid]['degree']} != {deg}")

    reg = {r["id"]: r for r in read_csv_rows(backup / "nodes.csv")}
    for nid in touched:
        reg[nid]["degree"] = expected[nid]["degree"]
    require(len(reg) == 1045 and [reg[i] for i in sorted(reg)] == read_csv_rows(root / data[3]), "Registry drift")

    for new, row in zip(batch.added, graph.edges[1850:], strict=True):
        new["assertion_id"] = aid(row)
    require(len(graph.edges) == 1867, "Expected 1867 edges")
    coverage_map = {}
    for entry in report["coverage"]:
        if entry.get("references"):
            coverage_map.setdefault(entry["references"][0], []).append(entry["source_ref"])
    return {k: sorted(v) for k, v in sorted(coverage_map.items())}


def check_coverage(root, graph, evidence):
    require(len(evidence) == 45 and all(r["role"] == "support" for r in evidence), "Evidence count drift")
    tier_ev = [r for r in evidence if r["edge_type"] == "CLASSIFIED_AS"]
    dur_ev = [r for r in evidence if r["edge_type"] == "FEEDS_INTO"]
    require(len(tier_ev) == 41 and len(dur_ev) == 4, "Evidence edge_type breakdown drift")
    for spell in sorted({r["source_node_id"] for r in tier_ev}):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_tier(evidence, spell, scope)
            require(not ans["conflicts"] and {r["book"] for r in ans["support"]} == scope, spell)
    for spell in ("spell_scrying", "spell_shapechange"):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_duration(evidence, spell, scope)
            require(ans is not None and {r["book"] for r in ans["support"]} == scope, spell)

    links = []
    passages = []
    focus_by_book = {}
    for code in retrieval.BOOKS:
        folder = root / BOOK.parent / code.lower() / "jsonl"
        links.extend(json.loads(line) for line in (folder / "edge_passage_links.jsonl").read_bytes().splitlines())
        book_passages = [json.loads(line) for line in (folder / "passages.jsonl").read_bytes().splitlines()]
        passages.extend(book_passages)
        focus_by_book[code] = {
            p["passage_id"]
            for p in book_passages
            if p["unit_type"] != "front_matter" and "focus" in p["text"].lower()
        }
    operative_sd = focus_by_book["SD"] - {"shadowdark:SD:magic:spell-attributes:duration"}
    expected_by_book = {
        "SD": operative_sd,
        "CS1": focus_by_book["CS1"],
        "CS2": focus_by_book["CS2"],
        "CS3": focus_by_book["CS3"],
    }
    require(
        len(operative_sd) == 33
        and len(focus_by_book["CS1"]) == 17
        and len(focus_by_book["CS2"]) == 0
        and len(focus_by_book["CS3"]) == 8,
        "Focus passage totals drifted",
    )
    for size in range(1, len(retrieval.BOOKS) + 1):
        for combo in itertools.combinations(retrieval.BOOKS, size):
            res = retrieval.scoped_node_evidence(
                graph.edges, links, evidence, passages, FOCUS, combo, require_shared_duration_evidence=True
            )
            expected_set = set().union(*(expected_by_book[b] for b in combo))
            require(set(res["passages"]) == expected_set, f"Scoped Focus mismatch for {combo}")

    # Run mandatory Mechanical Coverage 1.0 check against exact staged/committed root.
    env = dict(os.environ, PYTHONPATH=str(root / "tooling/common"))
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(root / "tooling/common/mechanical_audit.py"),
            "shadowdark",
            "--scope",
            str(root / SCOPE),
            "--check",
            str(root / EVIDENCE_DIR),
            "--summary",
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    require(proc.returncode == 0, proc.stderr or proc.stdout)
    audit = json.loads(proc.stdout)
    require(
        audit["status"] == "structural_checks_passed"
        and not audit["citation_failures"]
        and audit["review"]["accounted_passages"] == 11
        and audit["review"]["reconciled_findings"] == 132
        and audit["review"]["removal_tests"] == 23,
        audit,
    )
    return dict(
        status=audit["status"],
        snapshot=audit["snapshot"],
        source_snapshot=audit["source_snapshot"],
        review=audit["review"],
        files={
            str(SCOPE): checksum_file(root / SCOPE),
            str(EVIDENCE_DIR / "analyst.json"): checksum_file(root / EVIDENCE_DIR / "analyst.json"),
            str(EVIDENCE_DIR / "reviewer.json"): checksum_file(root / EVIDENCE_DIR / "reviewer.json"),
            str(EVIDENCE_DIR / "resolution.json"): checksum_file(root / EVIDENCE_DIR / "resolution.json"),
            str(EVIDENCE_DIR / "lineage.json"): checksum_file(root / EVIDENCE_DIR / "lineage.json"),
        },
    )
