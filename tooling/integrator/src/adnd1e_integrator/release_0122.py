"""Admission and postconditions for the bounded DEC-2026-0122 CS2 Pit Fighting rewards migration."""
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
    "APPROVED-GUP-MIG-DEC-2026-0122-r01-r01": "sha256:036453574d05276ee90d755c32dec3c116b33a0be3fcd2973be0e9e1d0a40b59",
}
REPORT = Path("build/reports/GUP-MIG-DEC-2026-0122-r01.validation.json")
SCOPE = Path("books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T15.23.37.003Z/scope.txt")
EVIDENCE_DIR = Path("books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T15.23.37.003Z")
IDENTITY_REDIRECTS = Path("rulesets/shadowdark/registries/identity_redirects.yaml")
IDENTITY_REDIRECTS_PIN = "sha256:364db81ae2b91e1dff4abdf50da9d91a14a213fd5abdafc84095f64b66f237ff"
EXPECTED_AUDIT_SNAPSHOT = "d41f05a7fafe99abb0a61252ecbc0834e84193f9145ebf5d65f0886e60302052"
L1924_NEW_ID = "762e48255b2696644a0f7ec98c6369f3d5269d7fe8727c03a8108c67564d4f11"
FOCUS = "rule_focus"
LUCK = "rule_luck_token"

EXPECTED_ADDITION_IDS = (
    "68575e684f792d6c0cd0d453cee061a5048926532d0764bb39668b60cb25b2b4",
    "3d822d71ff110ac8112a5e422f5782318ec80b8dc2cc02255cccbe98edcba15f",
    "1a58a99eaf7255e39b559365de3d92429a0ce40f4d405b2df589697dd510f012",
    "4f50694d585f5a9588534d9742317ac2da4f31193946f28826098fc9c5ac0829",
    "4b7791e28d2e3bb525e0a5a892035c519111d5f9d45a8a69ede9ccc7d751a406",
)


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
    from adnd1e_builder import shadowdark_0122 as planner

    bundle = verification.bundle
    m, rev = bundle.manifest, bundle.review
    report = json.loads((root / REPORT).read_bytes())
    addition_records, csv_rows, index, coverage, summary = projection = planner.project()
    outputs = planner.outputs(projection, report["test_result"])
    require(not validate_outputs(root, outputs), "Invalid Builder component")
    for item in outputs:
        require((root / item.path.relative_to(planner.ROOT)).read_bytes() == item.content, item.path)
    verify_inputs(root, summary["inputs"])
    verify_inputs(root, {str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})

    require(
        len(verification.checks) == 20
        and rev["approval_ready"]
        and m["constitution_version"] == rev["constitution_version"] == "1.9"
        and rev["decision_inputs"] == [dict(id=planner.KEY, path=str(planner.DEC), checksum=planner.DEC_PIN)]
        and len(addition_records) == 5
        and len(csv_rows) == 5
        and csv_rows == verification.rows
        and tuple(r["assertion_id"] for r in addition_records) == EXPECTED_ADDITION_IDS
        and tuple(aid(r) for r in csv_rows) == EXPECTED_ADDITION_IDS
        and index == m["operation_index"]
        and len(index["additions"]) == 5
        and len(index["pending_additions"]) == 0
        and len(index["updates"]) == 0
        and verification.operations.added_rows == [1, 2, 3, 4, 5]
        and verification.operations.updates == []
        and verification.operations.registrations == []
        and m["operation_index_checksum"] == rev["reviewed_gup"]["operation_index_checksum"]
        and not verification.plan,
        "Unexpected DEC-2026-0122 approval scope",
    )

    for i, (row, rec, vote) in enumerate(zip(csv_rows, addition_records, rev["edge_decisions"], strict=True), 1):
        require(
            vote["csv_row"] == i
            and vote["operation"] == "addition"
            and vote["finding_id"] == rec["finding_id"]
            and vote["ref"] == rec["assertion_id"] == aid(row) == EXPECTED_ADDITION_IDS[i - 1]
            and vote["disposition"] == "approved",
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

    ops = m["node_operations"]
    require(
        ops["count"] == 0
        and not ops["registrations"]
        and not ops["retirements"]
        and not m["node_registrations"]
        and not m["node_retirements"]
        and not rev["node_registry_decisions"]
        and not rev["node_retirements_verified"],
        "Unexpected node registrations or retirements in DEC-2026-0122",
    )

    verified_endpoints = {e["id"]: e for e in rev["affected_endpoints_verified"]}
    require(
        len(rev["affected_endpoints_verified"]) == 9
        and set(verified_endpoints) == set(planner.EXPECTED_ENDPOINT_DEGREES),
        "Affected endpoint verification set mismatch",
    )
    for nid, spec in planner.EXPECTED_ENDPOINT_DEGREES.items():
        ve = verified_endpoints[nid]
        require(
            ve["baseline_degree"] == spec["before"][0]
            and ve["projected_degree"] == spec["after"][0]
            and ve["core_degree_preserved"] == spec["before"][1] == spec["after"][1]
            and ve["degree_delta"] == spec["delta"],
            f"Affected endpoint degree spec mismatch on {nid}",
        )

    for tool_entry in rev["tooling_changes_verified"]:
        require(tool_entry["disposition"] == "approved", tool_entry)
        verify_inputs(root, {tool_entry["path"]: tool_entry["checksum"]})

    recon = rev["mechanical_coverage_reconciliation"]
    djinni_excl = recon["djinni_granter_exclusion_verified"]
    require(
        recon["status"] == "structural_checks_passed"
        and recon["accounted_passages"] == 4
        and recon["reconciled_findings"] == 139
        and recon["removal_tests"] == 18
        and recon["dispositions"] == {"excluded": 34, "represented": 18}
        and recon["projected_snapshot"] == EXPECTED_AUDIT_SNAPSHOT
        and recon["blind_reviewer_actor"].strip().casefold() != recon["analyst_actor"].strip().casefold()
        and djinni_excl["disposition"] == "excluded"
        and djinni_excl["reason"] == "mention_only"
        and djinni_excl["references"] == []
        and set(recon["deferred_to_analyst_verified"]) == set(planner.DEFERRED_TO_ANALYST_IDS),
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
    require(len(coverage) == 48, f"Expected 48 mechanical_coverage entries, found {len(coverage)}")


def check_projection(root, backup, graph, batch, data):
    from adnd1e_builder import shadowdark_0122 as planner

    report = json.loads((root / REPORT).read_bytes())
    before_edges = read_csv_rows(backup / "edges_master.csv")
    before_nodes = read_csv_rows(backup / "nodes_master.csv")
    before_reg = read_csv_rows(backup / "nodes.csv")
    affected = report["affected_endpoints"]

    require(
        len(before_edges) == 1945
        and len(before_nodes) == 762
        and len(before_reg) == 1056
        and not batch.registrations
        and not batch.node_retirements
        and not batch.updated
        and len(batch.added) == 5
        and len(graph.edges) == 1950
        and {d["id"] for d in batch.node_deltas} == set(planner.EXPECTED_ENDPOINT_DEGREES) == set(affected)
        and len(affected) == 9,
        "Unexpected DEC-2026-0122 node/edge delta",
    )

    # All 1,945 original rows preserved byte-for-byte in exact order.
    before_bytes = (backup / "edges_master.csv").read_bytes()
    after_bytes = (root / data[0]).read_bytes()
    require(
        after_bytes.startswith(before_bytes) and graph.edges[:1945] == before_edges,
        "Original 1,945 canonical rows were not preserved byte-for-byte in exact order",
    )

    # Exact 5 optional CS2 additions appended in exact listed order.
    appended = graph.edges[1945:]
    require(len(appended) == 5, "Expected 5 appended rows")
    for i, (new_rec, row, rep_add) in enumerate(zip(batch.added, appended, report["additions"], strict=True), 1):
        row_aid = aid(row)
        require(
            row == rep_add["row"]
            and row_aid == rep_add["assertion_id"] == EXPECTED_ADDITION_IDS[i - 1]
            and row["book"] == "CS2"
            and row["page"] == "21"
            and row["status"] == "optional"
            and row["source_id"] != row["target_id"],
            f"Appended addition mismatch at index {i}",
        )
        new_rec["assertion_id"] = row_aid
        new_rec["finding_id"] = rep_add["finding_id"]
        new_rec["source_passage_id"] = rep_add["source_passage_id"]

    post_ids = {aid(e) for e in graph.edges}
    require(
        len(post_ids) == 1950
        and set(EXPECTED_ADDITION_IDS) <= post_ids
        and not any(e["source_id"] == e["target_id"] for e in graph.edges),
        "Post-addition assertion ID collision or self-loop",
    )

    graph_json = json.loads((root / data[2]).read_bytes())
    require(
        {aid(e) for e in graph_json["edges"]} == post_ids
        and len(graph_json["nodes"]) == 762,
        "graph.json assertion/node mismatch",
    )

    # Refresh ONLY the 9 affected endpoint degrees (+2 epic, +1 each other); preserve Core degrees & monster_djinni.
    expected_nodes = []
    for row in before_nodes:
        nid = row["id"]
        if nid in affected:
            spec = planner.EXPECTED_ENDPOINT_DEGREES[nid]
            exp = {k: v for k, v in affected[nid]["after"].items() if k != "roles"}
            require(
                (int(exp["degree"]), int(exp["core_degree"]), int(exp["in_degree"]), int(exp["out_degree"]))
                == spec["after"]
                and exp["core_degree"] == row["core_degree"],
                f"Expected degree mismatch on {nid}",
            )
            expected_nodes.append(exp)
        else:
            expected_nodes.append(row)
    actual_nodes = read_csv_rows(root / data[1])
    require(len(actual_nodes) == 762 and actual_nodes == expected_nodes, "Canonical nodes_master.csv projection mismatch")
    djinni = next(r for r in actual_nodes if r["id"] == "monster_djinni")
    require(
        (int(djinni["degree"]), int(djinni["core_degree"]), int(djinni["in_degree"]), int(djinni["out_degree"]))
        == (1, 1, 1, 0),
        f"monster_djinni drifted: {djinni}",
    )

    reg = {r["id"]: dict(r) for r in before_reg}
    for nid in affected:
        reg[nid]["degree"] = affected[nid]["after"]["degree"]
    actual_reg = read_csv_rows(root / data[3])
    require(
        len(actual_reg) == 1056 and [reg[i] for i in sorted(reg)] == actual_reg,
        "Registry projection drift",
    )
    require(
        {n["id"] for n in actual_nodes} - {r["id"] for r in actual_reg} == {"item_weapon", "spell_control_water"},
        "Pre-existing registry gaps drifted",
    )

    verify_inputs(root, {str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    require(sum(e["edge_type"] == "OVERRIDES" for e in graph.edges) == 7, "Expected 7 OVERRIDES assertions")
    require(
        any(
            aid(e) == L1924_NEW_ID and e["source_id"] == "tbl_sea_wind" and e["target_id"] == "rule_sinking"
            for e in graph.edges
        ),
        "L1924 Tempest sinking dependency missing",
    )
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
    return {k: sorted(v) for k, v in sorted(coverage_map.items())}


def check_coverage(root, graph, evidence):
    report = json.loads((root / REPORT).read_bytes())
    check_pit_paths(root, graph, evidence, report, 1950)
    return check_audit(root, EVIDENCE_DIR, EXPECTED_AUDIT_SNAPSHOT, 4, 139, 18, 34)


def check_pit_paths(root, graph, evidence, report, total):
    from adnd1e_builder.rules_retrieval import RulesRetrievalEngine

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
    links_by_aid = {}
    passages = []
    focus_by_book = {}
    luck_by_book = {}
    for code in retrieval.BOOKS:
        rel_link = f"books/shadowdark/{code.lower()}/jsonl/edge_passage_links.jsonl"
        require(checksum_file(root / rel_link) == expected_hashes[rel_link], f"Projected link hash mismatch: {rel_link}")
        folder = root / BOOK.parent / code.lower() / "jsonl"
        book_links = [json.loads(line) for line in (folder / "edge_passage_links.jsonl").read_bytes().splitlines()]
        require(
            all(
                r["source_node_id"] not in retired_table_ids and r["target_node_id"] not in retired_table_ids
                for r in book_links
            ),
            f"Retired table ID leaked into {code} links",
        )
        links.extend(book_links)
        for lnk in book_links:
            links_by_aid[lnk["assertion_id"]] = lnk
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

    require(
        len(links_by_aid) == total
        and set(EXPECTED_ADDITION_IDS) <= set(links_by_aid)
        and not any(r.get("citation_defect") or r.get("semantic_warning") for r in links),
        "Link coverage or defect invariant failed",
    )
    for rep_add in report["additions"]:
        lnk = links_by_aid[rep_add["assertion_id"]]
        require(
            lnk["passage_id"] == rep_add["source_passage_id"]
            and lnk["match_status"] == rep_add["projected_link_status"],
            f"Selected link mismatch for {rep_add['assertion_id']}",
        )
    for ret in report["retained_scoped_assertions"]:
        lnk = links_by_aid[ret["assertion_id"]]
        require(lnk["passage_id"] == ret["passage_id"], f"Retained scoped link drifted: {ret['assertion_id']}")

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

    expected_pit_triples = {
        (f"tbl_pit_fight_{lvl}_stakes", "MODIFIES", "rule_carousing")
        for lvl in ("low", "mid", "high", "epic")
    } | {
        ("tbl_pit_fight_low_stakes", "RESOLVED_BY", "tbl_treasure_0_3"),
        ("tbl_pit_fight_mid_stakes", "RESOLVED_BY", "tbl_treasure_4_6"),
        ("tbl_pit_fight_high_stakes", "RESOLVED_BY", "tbl_treasure_7_9"),
        ("tbl_pit_fight_epic_stakes", "RESOLVED_BY", "tbl_treasure_10_plus"),
        ("tbl_pit_fight_epic_stakes", "TRIGGERS", "spell_wish"),
    }

    # Full 15-combination equivalence across plain 2-hop joins, retrieval.table_paths,
    # and RulesRetrievalEngine.query_shadowdark_table_paths.
    engine = RulesRetrievalEngine(str(root / "rulesets/shadowdark/canonical/graph.json"))
    starts = ("rule_wizards_and_thieves", "tbl_pit_fight_stakes", "rule_sea_travel", "rule_travel_in_the_sands")
    cs2_sets = 0
    non_cs2_sets = 0
    for size in range(1, len(retrieval.BOOKS) + 1):
        for combo in itertools.combinations(retrieval.BOOKS, size):
            enabled = set(combo)
            for start in starts:
                plain_paths = list(_plain_two_hop_table_paths(graph.edges, start, combo))
                plain_c = Counter((aid(a), aid(b)) for a, b in plain_paths)
                api_c = Counter(
                    (aid(a), aid(b)) for a, b in retrieval.table_paths(graph.edges, start, combo, historical_pre_split=False)
                )
                eng_res = engine.query_shadowdark_table_paths(start, list(combo))
                require(not eng_res["unavailable_evidence"], f"Engine failed on {start}/{combo}: {eng_res}")
                eng_c = Counter((aid(a), aid(b)) for a, b in eng_res["paths"])
                require(plain_c == api_c == eng_c, f"Post-0122 path mismatch for {start} in {combo}")

            # 0 paths from rule_wizards_and_thieves across all 15 combinations.
            require(
                list(_plain_two_hop_table_paths(graph.edges, "rule_wizards_and_thieves", combo)) == [],
                f"Gambling leak in {combo}",
            )
            # 9 exact paths from tbl_pit_fight_stakes in 8 CS2 sets, 0 in 7 non-CS2 sets, 0 monster_djinni.
            pit_paths = list(_plain_two_hop_table_paths(graph.edges, "tbl_pit_fight_stakes", combo))
            if "CS2" in enabled:
                cs2_sets += 1
                observed = {(a["target_id"], b["edge_type"], b["target_id"]) for a, b in pit_paths}
                require(
                    len(pit_paths) == 9
                    and observed == expected_pit_triples
                    and not any(b["target_id"] == "monster_djinni" for _, b in pit_paths),
                    f"Pit-fight reward paths drift in {combo}: {observed}",
                )
            else:
                non_cs2_sets += 1
                require(pit_paths == [], f"Disabled CS2 leaked pit-fight paths in {combo}")

            # Carried-forward sea wind (7 incl. L1924) & desert wind/temperature (4 + 3) isolation.
            sea_paths = list(_plain_two_hop_table_paths(graph.edges, "rule_sea_travel", combo))
            if "CS3" in enabled:
                require(
                    len(sea_paths) == 7
                    and any(b["source_id"] == "tbl_sea_wind" and b["target_id"] == "rule_sinking" and aid(b) == L1924_NEW_ID
                            for _, b in sea_paths)
                    and not any("sandstorm" in b["condition"].lower() for _, b in sea_paths),
                    f"Sea wind paths drift in {combo}",
                )
            else:
                require(sea_paths == [], f"Disabled CS3 leaked sea paths in {combo}")

            desert_paths = list(_plain_two_hop_table_paths(graph.edges, "rule_travel_in_the_sands", combo))
            if "CS2" in enabled:
                require(
                    len([p for p in desert_paths if p[0]["target_id"] == "tbl_desert_wind"]) == 4
                    and len([p for p in desert_paths if p[0]["target_id"] == "tbl_temperature"]) == 3
                    and len(desert_paths) == 7
                    and not any("tempest" in b["condition"].lower() for _, b in desert_paths),
                    f"Desert paths drift in {combo}",
                )
            else:
                require(desert_paths == [], f"Disabled CS2 leaked desert paths in {combo}")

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
    require((cs2_sets, non_cs2_sets) == (8, 7), f"Unexpected CS2 combination split: {(cs2_sets, non_cs2_sets)}")

    # Verify scoped_node_evidence excludes disabled prose while retaining enabled CS2 consumer passages.
    for target_id, expected_cs2_pid in (
        ("tbl_treasure_0_3", "shadowdark:CS2:gameplay:pit-fighting"),
        ("tbl_treasure_4_6", "shadowdark:CS2:gameplay:pit-fighting:mid-stakes-table"),
        ("tbl_treasure_7_9", "shadowdark:CS2:gameplay:pit-fighting:high-stakes-table"),
        ("tbl_treasure_10_plus", "shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table"),
        ("spell_wish", "shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table"),
    ):
        sd_only = retrieval.scoped_node_evidence(
            graph.edges, links, evidence, passages, target_id, ["SD"], require_shared_duration_evidence=True
        )
        cs2_only = retrieval.scoped_node_evidence(
            graph.edges, links, evidence, passages, target_id, ["CS2"], require_shared_duration_evidence=True
        )
        both = retrieval.scoped_node_evidence(
            graph.edges, links, evidence, passages, target_id, ["SD", "CS2"], require_shared_duration_evidence=True
        )
        require(
            sd_only["passages"]
            and all(p.startswith("shadowdark:SD:") for p in sd_only["passages"])
            and expected_cs2_pid not in sd_only["passages"],
            f"SD scoped_node_evidence leaked CS2 prose on {target_id}",
        )
        require(cs2_only["passages"] == [expected_cs2_pid], f"CS2 scoped_node_evidence mismatch on {target_id}")
        require(
            set(both["passages"]) == set(sd_only["passages"]) | {expected_cs2_pid},
            f"SD+CS2 scoped_node_evidence union mismatch on {target_id}",
        )

    # Verify unqualified retired table lookups remain rejected.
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

    return links, passages


def check_audit(root, directory, snapshot, passages, findings, represented, excluded):
    scope = directory / "scope.txt"
    # Run mandatory Mechanical Coverage 1.0 check against exact staged/committed root.
    env = dict(os.environ, PYTHONPATH=str(root / "tooling/common"))
    proc = subprocess.run(
        [
            sys.executable,
            "-B",
            str(root / "tooling/common/mechanical_audit.py"),
            "shadowdark",
            "--scope",
            str(root / scope),
            "--check",
            str(root / directory),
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
        and audit["snapshot"] == snapshot
        and not audit["citation_failures"]
        and audit["review"]["accounted_passages"] == passages
        and audit["review"]["reconciled_findings"] == findings
        and audit["review"]["removal_tests"] == represented
        and audit["review"]["dispositions"] == {"excluded": excluded, "represented": represented},
        audit,
    )
    return dict(
        status=audit["status"],
        snapshot=audit["snapshot"],
        source_snapshot=audit["source_snapshot"],
        review=audit["review"],
        files={
            str(scope): checksum_file(root / scope),
            str(directory / "analyst.json"): checksum_file(root / directory / "analyst.json"),
            str(directory / "reviewer.json"): checksum_file(root / directory / "reviewer.json"),
            str(directory / "resolution.json"): checksum_file(root / directory / "resolution.json"),
            str(directory / "projected_audit_report.json"): checksum_file(root / directory / "projected_audit_report.json"),
        },
    )
