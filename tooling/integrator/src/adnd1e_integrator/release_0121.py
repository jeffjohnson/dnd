"""Admission and postconditions for the bounded DEC-2026-0121 table-identity split migration."""
from collections import Counter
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
    "APPROVED-GUP-MIG-DEC-2026-0121-r02-r01": "sha256:321ac5989bd39dd0339bd1c96f1c1bb7c9253c8321c11f286e99693067a05f58",
}
REPORT = Path("build/reports/GUP-MIG-DEC-2026-0121-r02.validation.json")
REPAIRS = Path("build/reports/GUP-MIG-DEC-2026-0121-r02.repairs.json")
SCOPE = Path("books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T04.35.14.420Z/scope.txt")
EVIDENCE_DIR = Path("books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T04.35.14.420Z")
IDENTITY_REDIRECTS = Path("rulesets/shadowdark/registries/identity_redirects.yaml")
IDENTITY_REDIRECTS_PIN = "sha256:364db81ae2b91e1dff4abdf50da9d91a14a213fd5abdafc84095f64b66f237ff"
EXPECTED_AUDIT_SNAPSHOT = "fc16c5c5a12b9884a7ec8e2be82c5b03bfbf249e6bb8bcebb719ed0ba59b8472"
L1924_NEW_ID = "762e48255b2696644a0f7ec98c6369f3d5269d7fe8727c03a8108c67564d4f11"
FOCUS = "rule_focus"
LUCK = "rule_luck_token"


def aid(row):
    return compute_assertion_id("shadowdark", row)


def _plain_two_hop_table_paths(edges, start, books):
    enabled = set(books)
    outgoing = {}
    for row in edges:
        if row["book"] in enabled:
            outgoing.setdefault(row["source_id"], []).append(row)
    for first in outgoing.get(start, ()):
        via = first["target_id"]
        if not via.startswith("tbl_"):
            continue
        for second in outgoing.get(via, ()):
            yield first, second


def verify(root, verification):
    from adnd1e_builder import shadowdark_0121 as planner

    bundle = verification.bundle
    m, rev = bundle.manifest, bundle.review
    report = json.loads((root / REPORT).read_bytes())
    repairs_doc = json.loads((root / REPAIRS).read_bytes())
    redirect_records, csv_rows, index, coverage, summary = projection = planner.project()
    outputs = planner.outputs(projection, report["test_result"])
    require(not validate_outputs(root, outputs), "Invalid Builder component")
    for item in outputs:
        require((root / item.path.relative_to(planner.ROOT)).read_bytes() == item.content, item.path)
    verify_inputs(root, summary["inputs"])
    verify_inputs(root, {str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})

    expected_lines = [r["canonical_row"] for r in redirect_records]
    require(
        len(verification.checks) == 21
        and rev["approval_ready"]
        and m["constitution_version"] == rev["constitution_version"] == "1.9"
        and rev["decision_inputs"] == [dict(id=planner.KEY, path=str(planner.DEC), checksum=planner.DEC_PIN)]
        and len(redirect_records) == 25
        and len(csv_rows) == 25
        and csv_rows == verification.rows
        and index == m["operation_index"]
        and len(index["updates"]) == 25
        and len(index["additions"]) == 0
        and len(index["pending_additions"]) == 0
        and [u.csv_row for u in verification.operations.updates] == list(range(1, 26))
        and [u.canonical_line for u in verification.operations.updates] == expected_lines
        and verification.operations.added_rows == []
        and m["operation_index_checksum"] == rev["reviewed_gup"]["operation_index_checksum"]
        and repairs_doc["before_after_id_map"] == summary["before_after_id_map"]
        and m["packaging_evidence"]["before_after_id_map"] == summary["before_after_id_map"]
        and m["packaging_evidence"]["repair_comparison_manifest"]
        == dict(path=str(REPAIRS), checksum=checksum_file(root / REPAIRS))
        and not verification.plan,
        "Unexpected DEC-2026-0121 approval scope",
    )

    for i, (row, rec, vote) in enumerate(zip(csv_rows, redirect_records, rev["edge_decisions"], strict=True), 1):
        require(
            vote["csv_row"] == i
            and vote["operation"] == "update"
            and vote["canonical_row"] == rec["canonical_row"]
            and vote["item"] == rec["item"]
            and vote["ref"] == rec["old_assertion_id"]
            and vote["successor_ref"] == rec["new_assertion_id"] == aid(row)
            and set(vote["fields_changed"]) == set(rec["fields_changed"])
            and vote["disposition"] == "approved",
            f"Redirect vote mismatch on csv_row {i}",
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

    for rec, verified_rep in zip(redirect_records, rev["assertion_replacements_verified"], strict=True):
        require(
            verified_rep["item"] == rec["item"]
            and verified_rep["csv_row"] == rec["csv_row"]
            and verified_rep["canonical_row"] == rec["canonical_row"]
            and verified_rep["retired_table_id"] == rec["retired_table_id"]
            and verified_rep["new_table_id"] == rec["new_table_id"]
            and verified_rep["retired_assertion_id"] == rec["old_assertion_id"]
            and verified_rep["successor_assertion_id"] == rec["new_assertion_id"]
            and set(verified_rep["fields_changed"]) == set(rec["fields_changed"])
            and verified_rep["source_passage_id"] == rec["source_passage_id"]
            and verified_rep["disposition"] == "approved",
            f"Replacement verification mismatch for L{rec['canonical_row']}",
        )

    ops = m["node_operations"]
    require(
        ops["count"] == len(verification.operations.registrations) == 10
        and sorted(ops["registrations"]) == sorted(planner.NEW_TABLES)
        and sorted(ops["retirements"]) == sorted(planner.RETIRED_TABLES)
        and len(rev["node_retirements_verified"]) == 5
        and {r["retired_id"] for r in rev["node_retirements_verified"]} == set(planner.RETIRED_TABLES)
        and {r["retired_id"] for r in m["node_retirements"]} == set(planner.RETIRED_TABLES),
        "Node registration / retirement approval mismatch",
    )
    for reg in verification.operations.registrations:
        spec = planner.NEW_TABLES[reg.node_id]
        require(
            reg.kind == spec["kind"] == "tbl"
            and reg.label == spec["label"]
            and reg.depends == [aid(r) for r in csv_rows if reg.node_id in (r["source_id"], r["target_id"])],
            reg.node_id,
        )
    for ret_rev, ret_man in zip(
        sorted(rev["node_retirements_verified"], key=lambda x: x["retired_id"]),
        sorted(m["node_retirements"], key=lambda x: x["retired_id"]),
        strict=True,
    ):
        rid = ret_rev["retired_id"]
        spec = planner.RETIRED_TABLES[rid]
        require(
            ret_man["retired_id"] == rid
            and ret_rev["disposition"] == "approved"
            and ret_rev["label"] == ret_man["label"] == spec["label"]
            and ret_rev["kind"] == ret_man["kind"] == spec["kind"] == "tbl"
            and ret_rev["baseline_degree"] == ret_man["baseline_degree"] == spec["baseline_degree"]
            and ret_rev["projected_degree"] == ret_man["projected_degree"] == 0
            and ret_rev["split_into"] == ret_man["split_into"] == spec["split_into"]
            and ret_rev["incident_canonical_rows"] == ret_man["incident_canonical_rows"] == spec["incident_canonical_rows"]
            and ret_rev["registry_action"] == ret_man["registry_action"] == "remove_retired_row_per_q2_a"
            and ret_rev["require_no_remaining_endpoints"] is True
            and ret_man["require_no_remaining_endpoints"] is True,
            f"Retirement mismatch for {rid}",
        )

    for tool_entry in rev["tooling_changes_verified"]:
        require(tool_entry["disposition"] == "approved", tool_entry)
        verify_inputs(root, {tool_entry["path"]: tool_entry["checksum"]})

    recon = rev["mechanical_coverage_reconciliation"]
    require(
        recon["status"] == "structural_checks_passed"
        and recon["accounted_passages"] == 8
        and recon["reconciled_findings"] == 281
        and recon["removal_tests"] == 41
        and recon["projected_snapshot"] == EXPECTED_AUDIT_SNAPSHOT
        and recon["blind_reviewer_actor"].strip().casefold() != recon["analyst_actor"].strip().casefold(),
        "Incomplete Mechanical Coverage 1.0 reconciliation in Review",
    )
    for key in (
        "scope_file",
        "analyst_inventory",
        "blind_reviewer_inventory",
        "resolution",
        "projected_audit_report",
    ):
        verify_inputs(root, {recon[key]["path"]: recon[key]["checksum"]})
    require(len(coverage) == 88, f"Expected 88 mechanical_coverage entries, found {len(coverage)}")


def check_projection(root, backup, graph, batch, data):
    from adnd1e_builder import shadowdark_0121 as planner

    report = json.loads((root / REPORT).read_bytes())
    repairs_doc = json.loads((root / REPAIRS).read_bytes())
    before_edges = read_csv_rows(backup / "edges_master.csv")
    before_nodes = read_csv_rows(backup / "nodes_master.csv")
    before_reg = read_csv_rows(backup / "nodes.csv")
    retired_table_ids = set(planner.RETIRED_TABLES)
    new_table_ids = set(planner.NEW_TABLES)

    require(
        len(before_edges) == 1945
        and len(before_nodes) == 757
        and len(before_reg) == 1051
        and len(batch.registrations) == 10
        and {r["id"] for r in batch.registrations} == new_table_ids
        and len(batch.node_retirements) == 5
        and {r["id"] for r in batch.node_retirements} == retired_table_ids
        and len(batch.updated) == 25
        and len(batch.added) == 0,
        "Unexpected DEC-2026-0121 node/edge delta",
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
        if rec["canonical_row"] == 1924:
            require(
                rec["new_assertion_id"] == L1924_NEW_ID
                and graph.edges[idx]["source_id"] == "tbl_sea_wind"
                and graph.edges[idx]["edge_type"] == "TRIGGERS"
                and graph.edges[idx]["target_id"] == "rule_sinking",
                "L1924 Tempest sinking redirect mismatch",
            )
        upd.update(
            item=rec["item"],
            retired_table_id=rec["retired_table_id"],
            new_table_id=rec["new_table_id"],
            retired_assertion_id=rec["old_assertion_id"],
            successor_assertion_id=rec["new_assertion_id"],
            source_passage_id=rec["source_passage_id"],
        )
        assertion_replacements.append(
            dict(
                item=rec["item"],
                csv_row=rec["csv_row"],
                canonical_row=rec["canonical_row"],
                retired_table_id=rec["retired_table_id"],
                new_table_id=rec["new_table_id"],
                retired_assertion_id=rec["old_assertion_id"],
                successor_assertion_id=rec["new_assertion_id"],
                source_passage_id=rec["source_passage_id"],
                fields_changed=rec["fields_changed"],
                before=rec["before"],
                after=rec["after"],
            )
        )

    untouched_before = [e for i, e in enumerate(before_edges) if i not in repaired_indices]
    untouched_after = [e for i, e in enumerate(graph.edges) if i not in repaired_indices]
    require(len(untouched_before) == 1920 and untouched_before == untouched_after, "Untouched row drift")

    repaired_ids = dict(repairs_doc["before_after_id_map"])
    retired_aids = set(repaired_ids)
    corrected_aids = set(repaired_ids.values())
    post_ids = {aid(e) for e in graph.edges}
    post_endpoints = {e[k] for e in graph.edges for k in ("source_id", "target_id")}
    require(
        len(graph.edges) == 1945
        and len(post_ids) == 1945
        and retired_aids.isdisjoint(post_ids)
        and corrected_aids <= post_ids
        and retired_table_ids.isdisjoint(post_endpoints)
        and new_table_ids <= post_endpoints,
        "Post-split assertion/endpoint invariant failure",
    )

    graph_json = json.loads((root / data[2]).read_bytes())
    graph_json_ids = {aid(e) for e in graph_json["edges"]}
    graph_json_node_ids = {n["id"] for n in graph_json["nodes"]}
    require(
        graph_json_ids == post_ids
        and retired_aids.isdisjoint(graph_json_ids)
        and len(graph_json["nodes"]) == 762
        and retired_table_ids.isdisjoint(graph_json_node_ids)
        and new_table_ids <= graph_json_node_ids,
        "graph.json assertion/node mismatch or retired ID leakage",
    )

    actual_nodes = read_csv_rows(root / data[1])
    retained_before_nodes = [r for r in before_nodes if r["id"] not in retired_table_ids]
    expected_nodes = retained_before_nodes + [
        dict(
            id=nid,
            label=spec["label"],
            kind=spec["kind"],
            degree=str(spec["degree"]),
            core_degree=str(spec["core_degree"]),
            in_degree=str(spec["in_degree"]),
            out_degree=str(spec["out_degree"]),
            subtype="",
        )
        for nid, spec in sorted(planner.NEW_TABLES.items())
    ]
    require(
        len(actual_nodes) == 762
        and actual_nodes == expected_nodes
        and sum(r["id"].startswith("tbl_") for r in actual_nodes) == 234,
        "Canonical nodes_master.csv projection mismatch",
    )

    reg = {r["id"]: r for r in before_reg if r["id"] not in retired_table_ids}
    for nid, spec in sorted(planner.NEW_TABLES.items()):
        require(nid not in reg, nid)
        reg[nid] = dict(
            id=nid,
            label=spec["label"],
            kind=spec["kind"],
            degree=str(spec["degree"]),
            roles="",
            subtype="",
        )
    actual_reg = read_csv_rows(root / data[3])
    require(
        len(reg) == 1056
        and [reg[i] for i in sorted(reg)] == actual_reg
        and retired_table_ids.isdisjoint({r["id"] for r in actual_reg})
        and sum(r["id"].startswith("tbl_") for r in actual_reg) == 252,
        "Registry projection drift",
    )

    verify_inputs(root, {str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    require(sum(e["edge_type"] == "OVERRIDES" for e in graph.edges) == 7, "Expected 7 OVERRIDES assertions")
    require(
        retrieval.validate_table_split_state(graph.edges, {n["id"] for n in actual_nodes}, require_post_split=True)
        == "post_split",
        "Post-split table state validation failed",
    )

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


def check_coverage(root, graph, evidence, *, backup_edges=None):
    from adnd1e_builder.rules_retrieval import RulesRetrievalEngine

    report = json.loads((root / REPORT).read_bytes())
    repairs_doc = json.loads((root / REPAIRS).read_bytes())
    repaired_ids = dict(repairs_doc["before_after_id_map"])
    retired_aids = set(repaired_ids)
    corrected_aids = set(repaired_ids.values())
    retired_table_ids = set(retrieval.RETIRED_TABLE_IDS)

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

    expected_hashes = report["projected_snapshots"]["files"]
    require(
        checksum_file(root / "rulesets/shadowdark/cross-book/assertion_evidence.jsonl")
        == expected_hashes["assertion_evidence.jsonl"],
        "Projected assertion_evidence.jsonl hash mismatch",
    )

    links = []
    passages = []
    focus_by_book = {}
    luck_by_book = {}
    for code in retrieval.BOOKS:
        rel_link = f"books/shadowdark/{code.lower()}/jsonl/edge_passage_links.jsonl"
        require(checksum_file(root / rel_link) == expected_hashes[rel_link], f"Projected link hash mismatch: {rel_link}")
        folder = root / BOOK.parent / code.lower() / "jsonl"
        book_links = [json.loads(line) for line in (folder / "edge_passage_links.jsonl").read_bytes().splitlines()]
        book_aids = {r["assertion_id"] for r in book_links}
        require(retired_aids.isdisjoint(book_aids), f"Retired assertion ID leaked into {code} links")
        require(
            all(
                r["source_node_id"] not in retired_table_ids and r["target_node_id"] not in retired_table_ids
                for r in book_links
            ),
            f"Retired table ID leaked into {code} links",
        )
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
    require(
        len(all_link_ids) == 1945
        and retired_aids.isdisjoint(all_link_ids)
        and corrected_aids <= all_link_ids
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

    # Full 4-book split-table path checks: 7 sea wind (including L1924 Tempest sinking), 4 desert wind,
    # 3 desert temperature, 0 desert Tempest, 0 sea Sandstorm, 0 gambling carousing, 4 pit-fight carousing.
    sea_paths = list(_plain_two_hop_table_paths(graph.edges, "rule_sea_travel", retrieval.BOOKS))
    desert_paths = list(_plain_two_hop_table_paths(graph.edges, "rule_travel_in_the_sands", retrieval.BOOKS))
    gamble_paths = list(_plain_two_hop_table_paths(graph.edges, "rule_wizards_and_thieves", retrieval.BOOKS))
    pit_paths = list(_plain_two_hop_table_paths(graph.edges, "tbl_pit_fight_stakes", retrieval.BOOKS))

    sea_wind_paths = [(a, b) for a, b in sea_paths if a["target_id"] == "tbl_sea_wind"]
    desert_wind_paths = [(a, b) for a, b in desert_paths if a["target_id"] == "tbl_desert_wind"]
    desert_temp_paths = [(a, b) for a, b in desert_paths if a["target_id"] == "tbl_temperature"]
    require(len(sea_wind_paths) == 7 and len(sea_paths) == 7, f"Sea wind paths drift: {len(sea_wind_paths)}")
    require(len(desert_wind_paths) == 4 and len(desert_temp_paths) == 3 and len(desert_paths) == 7, "Desert paths drift")
    require(not any("sandstorm" in b["condition"].lower() for _, b in sea_paths), "Sea Sandstorm leak")
    require(not any("tempest" in b["condition"].lower() for _, b in desert_paths), "Desert Tempest leak")
    require(
        any(b["source_id"] == "tbl_sea_wind" and b["target_id"] == "rule_sinking" and aid(b) == L1924_NEW_ID
            for _, b in sea_wind_paths),
        "L1924 Tempest sinking dependency missing under new ID",
    )
    require(len(gamble_paths) == 0, f"Unexpected gambling carousing leak: {len(gamble_paths)}")
    require(
        len(pit_paths) == 4 and all(b["target_id"] == "rule_carousing" for _, b in pit_paths),
        f"Pit-fight carousing paths drift: {len(pit_paths)}",
    )

    # Full 15-combination equivalence across plain 2-hop joins, retrieval.table_paths,
    # RulesRetrievalEngine.query_shadowdark_table_paths, and (when available) translated pre-split baseline.
    engine = RulesRetrievalEngine(str(root / "rulesets/shadowdark/canonical/graph.json"))
    starts = ("rule_sea_travel", "rule_travel_in_the_sands", "rule_wizards_and_thieves", "tbl_pit_fight_stakes")
    probes = [
        ("SD", "tbl_gambling_low_stakes", {aid(e) for e in graph.edges if e["book"] == "SD" and "tbl_gambling_low_stakes" in (e["source_id"], e["target_id"])}),
        ("CS1", "tbl_witch_spells_known", {aid(e) for e in graph.edges if e["book"] == "CS1" and "tbl_witch_spells_known" in (e["source_id"], e["target_id"])}),
        ("CS2", "tbl_desert_wind", {aid(e) for e in graph.edges if e["book"] == "CS2" and "tbl_desert_wind" in (e["source_id"], e["target_id"])}),
        ("CS2", "tbl_pit_fight_low_stakes", {aid(e) for e in graph.edges if e["book"] == "CS2" and "tbl_pit_fight_low_stakes" in (e["source_id"], e["target_id"])}),
        ("CS3", "tbl_sea_wind", {aid(e) for e in graph.edges if e["book"] == "CS3" and "tbl_sea_wind" in (e["source_id"], e["target_id"])}),
    ]
    require(all(bool(aids) for _, _, aids in probes), "Missing split-table probe assertions")

    for size in range(1, len(retrieval.BOOKS) + 1):
        for combo in itertools.combinations(retrieval.BOOKS, size):
            enabled = set(combo)
            for start in starts:
                plain_post = Counter((aid(a), aid(b)) for a, b in _plain_two_hop_table_paths(graph.edges, start, combo))
                api_post = Counter(
                    (aid(a), aid(b)) for a, b in retrieval.table_paths(graph.edges, start, combo, historical_pre_split=False)
                )
                eng_res = engine.query_shadowdark_table_paths(start, list(combo))
                require(not eng_res["unavailable_evidence"], f"Engine failed on {start}/{combo}: {eng_res}")
                eng_post = Counter((aid(a), aid(b)) for a, b in eng_res["paths"])
                require(plain_post == api_post == eng_post, f"Post-split path mismatch for {start} in {combo}")
                if backup_edges is not None:
                    pre_translated = Counter(
                        (repaired_ids.get(aid(a), aid(a)), repaired_ids.get(aid(b), aid(b)))
                        for a, b in retrieval.table_paths(backup_edges, start, combo, historical_pre_split=True)
                    )
                    require(pre_translated == plain_post, f"Pre/post split path parity failed for {start} in {combo}")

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

    # Verify unqualified retired lookups fail closed across all public entry points.
    for rid in sorted(retired_table_ids):
        try:
            list(retrieval.table_paths(graph.edges, rid, retrieval.BOOKS, historical_pre_split=False))
            raise AssertionError(f"Unqualified retired table lookup unexpectedly succeeded: {rid}")
        except ValueError:
            pass
        try:
            retrieval.scoped_node_evidence(
                graph.edges, links, evidence, passages, rid, retrieval.BOOKS, require_shared_duration_evidence=True
            )
            raise AssertionError(f"Retired scoped_node_evidence unexpectedly succeeded: {rid}")
        except ValueError:
            pass
        rej = engine.query_shadowdark_table_paths(rid, list(retrieval.BOOKS))
        require(rej["unavailable_evidence"], f"Engine unexpectedly accepted retired ID {rid}")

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
        and audit["review"]["accounted_passages"] == 8
        and audit["review"]["reconciled_findings"] == 281
        and audit["review"]["removal_tests"] == 41,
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
            str(EVIDENCE_DIR / "projected_audit_report.json"): checksum_file(root / EVIDENCE_DIR / "projected_audit_report.json"),
        },
    )
