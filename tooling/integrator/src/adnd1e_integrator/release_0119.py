"""Admission and postconditions for the bounded DEC-2026-0119 M01-M06 & M08-M15 migration."""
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
    "APPROVED-GUP-MIG-DEC-2026-0119-r01-r01": "sha256:afca554c1bcb8e00ecc1f8e72552f644fa824f9c38eeef6ba51d1f85878fc55b",
}
REPORT = Path("build/reports/GUP-MIG-DEC-2026-0119-r01.validation.json")
SCOPE = Path("books/shadowdark/sd/artifacts/evidence/ESC-2026-12-21T14.16.43.575Z/scope.txt")
EVIDENCE_DIR = Path("books/shadowdark/sd/artifacts/evidence/DEC-2026-0119/r01")
EXPECTED_AUDIT_SNAPSHOT = "5a2b1dd44fa98db0b7eff647f6dbf4d41feef1ccc8bf6c77e5da6b80873e7591"
FOCUS = "rule_focus"
LUCK = "rule_luck_token"


def aid(row):
    return compute_assertion_id("shadowdark", row)


def verify(root, verification):
    from adnd1e_builder import shadowdark_0119 as planner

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
        and len(rows) == 56
        and rows == verification.rows
        and index == m["operation_index"]
        and verification.operations.added_rows == list(range(1, 57))
        and len(index["additions"]) == 41
        and len(index["pending_additions"]) == 15
        and m["operation_index_checksum"] == rev["reviewed_gup"]["operation_index_checksum"]
        and not verification.operations.updates
        and not verification.plan,
        "Unexpected DEC-2026-0119 approval scope",
    )
    for i, (row, vote) in enumerate(zip(rows, rev["edge_decisions"], strict=True), 1):
        require(
            vote["csv_row"] == i
            and vote["ref"] == aid(row)
            and vote["disposition"] == "approved"
            and vote["operation"] == ("addition" if i <= 41 else "pending_addition")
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
        ops["count"] == len(verification.operations.registrations) == 4
        and set(ops["registrations"]) == set(planner.NEW_NODES)
        and not ops["registered_activations"]
        and not rev["registered_activations_verified"],
        "Node registration approval mismatch",
    )
    for reg in verification.operations.registrations:
        spec = planner.NEW_NODES[reg.node_id]
        require(
            reg.kind == spec["kind"]
            and reg.label == spec["label"]
            and reg.depends == [aid(r) for r in rows if reg.node_id in (r["source_id"], r["target_id"])],
            reg.node_id,
        )
    require(
        {r.node_id for r in verification.operations.registrations} == set(planner.NEW_NODES),
        "Missing registration",
    )
    recon = rev["mechanical_coverage_reconciliation"]
    require(
        recon["status"] == "structural_checks_passed"
        and recon["accounted_passages"] == 17
        and recon["reconciled_findings"] == 496
        and recon["removal_tests"] == 92
        and recon["projected_snapshot"] == EXPECTED_AUDIT_SNAPSHOT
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
    require(len(coverage) == 135, "Incomplete mechanical_coverage")


def check_projection(root, backup, graph, batch, data):
    from adnd1e_builder import shadowdark_0119 as planner

    report = json.loads((root / REPORT).read_bytes())
    touched = report["touched_nodes"]
    before = read_csv_rows(backup / "nodes_master.csv")
    expected = {r["id"]: r for r in before}
    require(
        len(before) == 750
        and len(batch.registrations) == 4
        and {r["id"] for r in batch.registrations} == set(planner.NEW_NODES)
        and len(batch.added) == 56
        and not batch.updated
        and {d["id"] for d in batch.node_deltas} == set(touched)
        and len(touched) == 49,
        "Unexpected DEC-2026-0119 node/edge delta",
    )
    for nid, delta in sorted(touched.items()):
        prior = expected.get(nid)
        require((dict(prior, roles="") if prior else None) == delta["before"], nid)
        expected[nid] = {k: v for k, v in delta["after"].items() if k != "roles"}
    require(len(expected) == 754 and list(expected.values()) == read_csv_rows(root / data[1]), "Node projection")
    for nid, deg in planner.EXPECTED_DEGREES.items():
        require(int(expected[nid]["degree"]) == deg, f"Degree mismatch {nid}: {expected[nid]['degree']} != {deg}")

    reg = {r["id"]: r for r in read_csv_rows(backup / "nodes.csv")}
    for r in batch.registrations:
        require(r["id"] not in reg, r)
        reg[r["id"]] = dict(id=r["id"], label=r["label"], kind=r["kind"], roles="", subtype="", degree="0")
    for nid in touched:
        reg[nid]["degree"] = expected[nid]["degree"]
    require(len(reg) == 1049 and [reg[i] for i in sorted(reg)] == read_csv_rows(root / data[3]), "Registry drift")

    for new, row in zip(batch.added, graph.edges[1867:], strict=True):
        new["assertion_id"] = aid(row)
    require(len(graph.edges) == 1923, "Expected 1923 edges")
    require(sum(e["edge_type"] == "OVERRIDES" for e in graph.edges) == 7, "Expected 7 OVERRIDES assertions")

    coverage_map = {}
    for entry in report["coverage"]:
        for ref in entry.get("references") or ():
            refs = coverage_map.setdefault(ref, [])
            if entry["source_ref"] not in refs:
                refs.append(entry["source_ref"])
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
    luck_by_book = {}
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
        luck_by_book[code] = {
            p["passage_id"]
            for p in book_passages
            if p["unit_type"] != "front_matter" and "luck token" in p["text"].lower()
        }
    operative_sd_focus = focus_by_book["SD"] - {"shadowdark:SD:magic:spell-attributes:duration"}
    expected_focus = {
        "SD": operative_sd_focus,
        "CS1": focus_by_book["CS1"],
        "CS2": focus_by_book["CS2"],
        "CS3": focus_by_book["CS3"],
    }
    require(
        len(operative_sd_focus) == 33
        and len(focus_by_book["CS1"]) == 17
        and len(focus_by_book["CS2"]) == 0
        and len(focus_by_book["CS3"]) == 8,
        "Focus passage totals drifted",
    )
    require(
        len(luck_by_book["SD"]) == 12
        and len(luck_by_book["CS1"]) == 3
        and len(luck_by_book["CS2"]) == 0
        and len(luck_by_book["CS3"]) == 5,
        "Luck Token passage totals drifted",
    )
    probes = [
        ("SD", "rule_tinkering", {aid(e) for e in graph.edges if e["book"] == "SD" and "rule_tinkering" in (e["source_id"], e["target_id"])}),
        ("CS1", "tbl_witch_spells_known", {aid(e) for e in graph.edges if e["book"] == "CS1" and "tbl_witch_spells_known" in (e["source_id"], e["target_id"])}),
        ("CS2", "abil_flourish", {aid(e) for e in graph.edges if e["book"] == "CS2" and "abil_flourish" in (e["source_id"], e["target_id"])}),
        ("CS3", "rule_sinking", {aid(e) for e in graph.edges if e["book"] == "CS3" and "rule_sinking" in (e["source_id"], e["target_id"])}),
    ]
    require(all(bool(aids) for _, _, aids in probes), "Missing probe assertions")

    for size in range(1, len(retrieval.BOOKS) + 1):
        for combo in itertools.combinations(retrieval.BOOKS, size):
            enabled = set(combo)
            fres = retrieval.scoped_node_evidence(
                graph.edges, links, evidence, passages, FOCUS, combo, require_shared_duration_evidence=True
            )
            require(
                set(fres["passages"]) == set().union(*(expected_focus[b] for b in combo)),
                f"Scoped Focus mismatch for {combo}",
            )
            lres = retrieval.scoped_node_evidence(
                graph.edges, links, evidence, passages, LUCK, combo, require_shared_duration_evidence=True
            )
            require(
                set(lres["passages"]) == set().union(*(luck_by_book[b] for b in combo)),
                f"Scoped Luck mismatch for {combo}",
            )
            for owner_book, node_id, expected_aids in probes:
                pres = retrieval.scoped_node_evidence(
                    graph.edges, links, evidence, passages, node_id, combo, require_shared_duration_evidence=True
                )
                if owner_book in enabled:
                    require(expected_aids <= set(pres["by_assertion"]), f"{node_id} missing in {combo}")
                else:
                    require(expected_aids.isdisjoint(pres["by_assertion"]), f"Disabled book {owner_book} leaked in {combo}")
                    require(all(item["book"] in enabled for item in pres["items"]), f"Disabled item leaked in {combo}")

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
        and audit["snapshot"] == EXPECTED_AUDIT_SNAPSHOT
        and not audit["citation_failures"]
        and audit["review"]["accounted_passages"] == 17
        and audit["review"]["reconciled_findings"] == 496
        and audit["review"]["removal_tests"] == 92,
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
