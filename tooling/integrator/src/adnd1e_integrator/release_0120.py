"""Admission and postconditions for the bounded DEC-2026-0120 G04-G09 & S1-S4 migration."""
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
    "APPROVED-GUP-MIG-DEC-2026-0120-r01-r01": "sha256:7037168fcbb6b4b61adb293adcc1e630daffdc539213568dc74da3bbd2acc65d",
}
REPORT = Path("build/reports/GUP-MIG-DEC-2026-0120-r01.validation.json")
REPAIRS = Path("build/reports/GUP-MIG-DEC-2026-0120-r01.repairs.json")
SCOPE = Path("books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T03.21.49.106Z/scope.txt")
EVIDENCE_DIR = Path("books/shadowdark/sd/artifacts/evidence/DEC-2026-0120/r01")
EXPECTED_AUDIT_SNAPSHOT = "9c5f50508471b0b2319d454a227177e5c5ebb2524d635ad7abfd67b8af6f90a5"
FOCUS = "rule_focus"
LUCK = "rule_luck_token"


def aid(row):
    return compute_assertion_id("shadowdark", row)


def verify(root, verification):
    from adnd1e_builder import shadowdark_0120 as planner

    bundle = verification.bundle
    m, rev = bundle.manifest, bundle.review
    report = json.loads((root / REPORT).read_bytes())
    repairs_doc = json.loads((root / REPAIRS).read_bytes())
    repair_records, add_rows, csv_rows, index, coverage, summary = projection = planner.project()
    outputs = planner.outputs(projection, report["test_result"])
    require(not validate_outputs(root, outputs), "Invalid Builder component")
    for item in outputs:
        require((root / item.path.relative_to(planner.ROOT)).read_bytes() == item.content, item.path)
    verify_inputs(root, summary["inputs"])
    require(
        len(verification.checks) == 21
        and rev["approval_ready"]
        and m["constitution_version"] == rev["constitution_version"] == "1.9"
        and rev["decision_inputs"] == [dict(id=planner.KEY, path=str(planner.DEC), checksum=planner.PIN)]
        and len(repair_records) == 6
        and len(add_rows) == 22
        and len(csv_rows) == 28
        and csv_rows == verification.rows
        and index == m["operation_index"]
        and len(index["updates"]) == 6
        and len(index["additions"]) == 19
        and len(index["pending_additions"]) == 3
        and [u.csv_row for u in verification.operations.updates] == [1, 2, 3, 4, 5, 6]
        and [u.canonical_line for u in verification.operations.updates] == [733, 790, 55, 71, 70, 964]
        and verification.operations.added_rows == list(range(7, 29))
        and m["operation_index_checksum"] == rev["reviewed_gup"]["operation_index_checksum"]
        and repairs_doc["before_after_id_map"] == summary["before_after_id_map"]
        and m["packaging_evidence"]["before_after_id_map"] == summary["before_after_id_map"]
        and m["packaging_evidence"]["repair_comparison_manifest"]
        == dict(path=str(REPAIRS), checksum=checksum_file(root / REPAIRS))
        and not verification.plan,
        "Unexpected DEC-2026-0120 approval scope",
    )
    for i, (row, vote) in enumerate(zip(csv_rows, rev["edge_decisions"], strict=True), 1):
        if i <= 6:
            rec = repair_records[i - 1]
            require(
                vote["csv_row"] == i
                and vote["operation"] == "update"
                and vote["canonical_row"] == rec["canonical_row"]
                and vote["item"] == rec["item"]
                and vote["ref"] == rec["old_assertion_id"]
                and vote["successor_ref"] == rec["new_assertion_id"] == aid(row)
                and set(vote["fields_changed"]) == set(rec["fields_changed"])
                and vote["disposition"] == "approved",
                f"Repair vote mismatch on csv_row {i}",
            )
        else:
            require(
                vote["csv_row"] == i
                and vote["ref"] == aid(row)
                and vote["disposition"] == "approved"
                and vote["operation"] == ("addition" if i <= 25 else "pending_addition"),
                f"Addition vote mismatch on csv_row {i}",
            )
        require(
            all(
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
            f"Field vote mismatch on csv_row {i}",
        )
    for rec, verified_rep in zip(repair_records, rev["assertion_replacements_verified"], strict=True):
        require(
            verified_rep["item"] == rec["item"]
            and verified_rep["csv_row"] == rec["csv_row"]
            and verified_rep["canonical_row"] == rec["canonical_row"]
            and verified_rep["retired_assertion_id"] == rec["old_assertion_id"]
            and verified_rep["successor_assertion_id"] == rec["new_assertion_id"]
            and set(verified_rep["fields_changed"]) == set(rec["fields_changed"])
            and verified_rep["source_passage_id"] == rec["source_passage_id"]
            and verified_rep["disposition"] == "approved",
            f"Replacement verification mismatch for {rec['item']}",
        )
    ops = m["node_operations"]
    require(
        ops["count"] == len(verification.operations.registrations) == 2
        and set(ops["registrations"]) == set(planner.NEW_NODES)
        and set(ops["registered_activations"]) == set(planner.ACTIVATE)
        and {a["id"] for a in rev["registered_activations_verified"]} == set(planner.ACTIVATE),
        "Node registration / activation approval mismatch",
    )
    for reg in verification.operations.registrations:
        spec = planner.NEW_NODES[reg.node_id]
        require(
            reg.kind == spec["kind"]
            and reg.label == spec["label"]
            and reg.depends == [aid(r) for r in add_rows if reg.node_id in (r["source_id"], r["target_id"])],
            reg.node_id,
        )
    for act in rev["registered_activations_verified"]:
        spec = planner.ACTIVATE[act["id"]]
        require(
            act["kind"] == spec["kind"]
            and act["label"] == spec["label"]
            and act["baseline_registry_degree"] == 0
            and act["edges_depending_on_it"]
            == [aid(r) for r in add_rows if act["id"] in (r["source_id"], r["target_id"])],
            act["id"],
        )
    recon = rev["mechanical_coverage_reconciliation"]
    require(
        recon["status"] == "structural_checks_passed"
        and recon["accounted_passages"] == 13
        and recon["reconciled_findings"] == 355
        and recon["removal_tests"] == 90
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
    require(len(coverage) == 101, "Incomplete mechanical_coverage")


def check_projection(root, backup, graph, batch, data):
    from adnd1e_builder import shadowdark_0120 as planner

    report = json.loads((root / REPORT).read_bytes())
    repairs_doc = json.loads((root / REPAIRS).read_bytes())
    touched = report["touched_nodes"]
    before_edges = read_csv_rows(backup / "edges_master.csv")
    before_nodes = read_csv_rows(backup / "nodes_master.csv")
    expected_nodes = {r["id"]: r for r in before_nodes}
    changed_touched = {
        nid
        for nid, delta in touched.items()
        if delta["before"] is None
        or any(delta["before"][c] != delta["after"][c] for c in ("degree", "core_degree", "in_degree", "out_degree", "roles"))
    }
    require(
        len(before_edges) == 1923
        and len(before_nodes) == 754
        and len(batch.registrations) == 2
        and {r["id"] for r in batch.registrations} == set(planner.NEW_NODES)
        and len(batch.updated) == 6
        and len(batch.added) == 22
        and {d["id"] for d in batch.node_deltas} == changed_touched
        and len(touched) == 28,
        "Unexpected DEC-2026-0120 node/edge delta",
    )

    repaired_indices = set()
    assertion_replacements = []
    for rec, upd in zip(repairs_doc["repairs"], batch.updated, strict=True):
        idx = rec["canonical_row"] - 2
        repaired_indices.add(idx)
        require(
            upd["canonical_row"] == rec["canonical_row"]
            and before_edges[idx] == rec["before"]
            and aid(before_edges[idx]) == rec["old_assertion_id"]
            and graph.edges[idx] == rec["after"]
            and aid(graph.edges[idx]) == rec["new_assertion_id"],
            f"Compare-and-swap mismatch on L{rec['canonical_row']}",
        )
        upd.update(
            item=rec["item"],
            retired_assertion_id=rec["old_assertion_id"],
            successor_assertion_id=rec["new_assertion_id"],
            source_passage_id=rec["source_passage_id"],
        )
        assertion_replacements.append(
            dict(
                item=rec["item"],
                csv_row=rec["csv_row"],
                canonical_row=rec["canonical_row"],
                retired_assertion_id=rec["old_assertion_id"],
                successor_assertion_id=rec["new_assertion_id"],
                source_passage_id=rec["source_passage_id"],
                fields_changed=rec["fields_changed"],
                before=rec["before"],
                after=rec["after"],
            )
        )

    untouched_before = [e for i, e in enumerate(before_edges) if i not in repaired_indices]
    untouched_after = [e for i, e in enumerate(graph.edges[:1923]) if i not in repaired_indices]
    require(len(untouched_before) == 1917 and untouched_before == untouched_after, "Untouched row drift")

    repaired_ids = dict(repairs_doc["before_after_id_map"])
    retired_ids = set(repaired_ids)
    corrected_ids = set(repaired_ids.values())
    post_ids = {aid(e) for e in graph.edges}
    require(
        len(graph.edges) == 1945
        and len(post_ids) == 1945
        and retired_ids.isdisjoint(post_ids)
        and corrected_ids <= post_ids,
        "Post-repair assertion ID invariant failure",
    )
    graph_json = json.loads((root / data[2]).read_bytes())
    graph_json_ids = {aid(e) for e in graph_json["edges"]}
    require(
        graph_json_ids == post_ids and retired_ids.isdisjoint(graph_json_ids),
        "graph.json assertion ID mismatch or retired ID leakage",
    )

    for nid, delta in sorted(touched.items()):
        prior = expected_nodes.get(nid)
        require((dict(prior, roles="") if prior else None) == delta["before"], nid)
        expected_nodes[nid] = {k: v for k, v in delta["after"].items() if k != "roles"}
    require(len(expected_nodes) == 757 and list(expected_nodes.values()) == read_csv_rows(root / data[1]), "Node projection")
    for nid, deg in planner.EXPECTED_DEGREES.items():
        require(int(expected_nodes[nid]["degree"]) == deg, f"Degree mismatch {nid}: {expected_nodes[nid]['degree']} != {deg}")

    reg = {r["id"]: r for r in read_csv_rows(backup / "nodes.csv")}
    for r in batch.registrations:
        require(r["id"] not in reg, r)
        reg[r["id"]] = dict(id=r["id"], label=r["label"], kind=r["kind"], roles="", subtype="", degree="0")
    for nid in touched:
        reg[nid]["degree"] = expected_nodes[nid]["degree"]
    require(len(reg) == 1051 and [reg[i] for i in sorted(reg)] == read_csv_rows(root / data[3]), "Registry drift")

    for new, row in zip(batch.added, graph.edges[1923:], strict=True):
        new["assertion_id"] = aid(row)
    require(sum(e["edge_type"] == "OVERRIDES" for e in graph.edges) == 7, "Expected 7 OVERRIDES assertions")

    expected_hashes = report["projected_snapshots"]["files"]
    for key, rel in (
        ("edges_master.csv", data[0]),
        ("nodes_master.csv", data[1]),
        ("graph.json", data[2]),
        ("registries/nodes.csv", data[3]),
    ):
        require(checksum_file(root / rel) == expected_hashes[key], f"Projected hash mismatch on {key}")

    coverage_map = {}
    for entry in report["coverage"]:
        for ref in entry.get("references") or ():
            refs = coverage_map.setdefault(ref, [])
            if entry["source_ref"] not in refs:
                refs.append(entry["source_ref"])
    return {k: sorted(v) for k, v in sorted(coverage_map.items())}, repaired_ids, assertion_replacements


def check_coverage(root, graph, evidence):
    repairs_doc = json.loads((root / REPAIRS).read_bytes())
    retired_ids = set(repairs_doc["before_after_id_map"])
    corrected_ids = set(repairs_doc["before_after_id_map"].values())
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
        book_links = [json.loads(line) for line in (folder / "edge_passage_links.jsonl").read_bytes().splitlines()]
        book_aids = {r["assertion_id"] for r in book_links}
        require(retired_ids.isdisjoint(book_aids), f"Retired assertion ID leaked into {code} links")
        links.extend(book_links)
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

    all_link_ids = {r["assertion_id"] for r in links}
    added_ids = {aid(e) for e in graph.edges[1923:]}
    require(
        retired_ids.isdisjoint(all_link_ids)
        and (corrected_ids | added_ids) <= all_link_ids
        and not any(r.get("citation_defect") or r.get("semantic_warning") for r in links),
        "Link coverage or defect invariant failed",
    )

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
        ("SD", "monster_kraken", {aid(e) for e in graph.edges if e["book"] == "SD" and "monster_kraken" in (e["source_id"], e["target_id"])}),
        ("CS1", "tbl_witch_spells_known", {aid(e) for e in graph.edges if e["book"] == "CS1" and "tbl_witch_spells_known" in (e["source_id"], e["target_id"])}),
        ("CS2", "abil_relentless", {aid(e) for e in graph.edges if e["book"] == "CS2" and "abil_relentless" in (e["source_id"], e["target_id"])}),
        ("CS3", "rule_whirlpool", {aid(e) for e in graph.edges if e["book"] == "CS3" and "rule_whirlpool" in (e["source_id"], e["target_id"])}),
        ("CS3", "rule_skorgalds_grave", {aid(e) for e in graph.edges if e["book"] == "CS3" and "rule_skorgalds_grave" in (e["source_id"], e["target_id"])}),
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
        and audit["review"]["accounted_passages"] == 13
        and audit["review"]["reconciled_findings"] == 355
        and audit["review"]["removal_tests"] == 90,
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
