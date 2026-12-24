"""Build the bounded additive CS2 Pit Fighting rewards migration (DEC-2026-0122).

Appends 5 approved optional CS2 assertions in exact listed order against live baseline
INT-20261222-001 (4 RESOLVED_BY links from post-split Pit Fight stakes tables to Core SD
Treasure tables + 1 TRIGGERS link from Pit Fight Epic Stakes Table to spell_wish, Option A /
Q1, Q2-a, Q3-Q5). Zero replacements, deletions, node registrations, retirements, or
activations. Never writes canonical data, registries, live sidecars, or evidence directories.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import io
import itertools
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jsonschema
import yaml
from artifact_io import (
    Output,
    artifact_schemas,
    digest,
    json_bytes,
    publish,
    validate_outputs,
    verify_inputs,
)
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import rebuild_nodes
from adnd1e_integrator.operations import read_operations
import mechanical_audit as ma
from shadowdark import retrieval
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_book_edges
import validate_passages
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only
from .rules_retrieval import RulesRetrievalEngine

ROOT = Path(__file__).resolve().parents[4]
SD = Path("rulesets/shadowdark")
BOOKS = Path("books/shadowdark")
KEY = "DEC-2026-0122"
ESC_ID = "ESC-2026-12-22T15.23.37.003Z"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
DEC_PIN = "sha256:4bb95e5e8a60ed3daadbabcaff05cadf984d3a82ccbc30ed68337308796687c3"
ESC = SD / f"escalations/decided/{ESC_ID}.yaml"
ESC_PIN = "sha256:78b00fea5fe0a67a2f4be16c7bf517ad347f39784c3e16113f87c35e878259b2"
BASE = SD / "manifests/INT-20261222-001.json"
BASE_PIN = "sha256:69924718d9daf0ecfa97b63ba4160cc521cbce8689b4a663c4390b0aae229ace"
SCOPE_FILE = BOOKS / f"sd/artifacts/evidence/{ESC_ID}/scope.txt"
SCOPE_PIN = "sha256:715bc9e89c8695fe734fc8af3f7be035e3313f31f53a2e57bf81c796ace326a8"
ANALYST_FILE = BOOKS / f"sd/artifacts/evidence/{ESC_ID}/analyst.json"
ANALYST_PIN = "sha256:356e8b64e09aa594a2cd50af8b08aac311ec12ed43686c9e8e0cac2ceebe47c1"
IDENTITY_REDIRECTS = SD / "registries/identity_redirects.yaml"
IDENTITY_REDIRECTS_PIN = "sha256:364db81ae2b91e1dff4abdf50da9d91a14a213fd5abdafc84095f64b66f237ff"

GID = f"GUP-MIG-{KEY}-r01"
GUP = BOOKS / f"sd/artifacts/gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")

# Exact 5 inherited DEC-2026-0121 Q3-a deferred reward findings in listed Decision order.
ADDITION_SPECS = [
    dict(
        finding_id="a_pf_low_stakes_treasure_0_3_gap",
        passage_id="shadowdark:CS2:gameplay:pit-fighting",
        line=68,
        source_text="| 4 | 20-100 on Treasure 0-3 |",
        projected_link_status="exact_page_embedded",
        assertion_id="68575e684f792d6c0cd0d453cee061a5048926532d0764bb39668b60cb25b2b4",
        remove_node="tbl_treasure_0_3",
        affected_node="tbl_pit_fight_low_stakes",
        impact=(
            "Re-evaluate Pit Fight Low Stakes roll 4 treasure reward (20-100 on Treasure 0-3) "
            "resolved by Core SD Treasure 0-3 Table when CS2 is enabled."
        ),
        verbatim=("20-100 on treasure 0-3",),
    ),
    dict(
        finding_id="a_pfm_treasure_4_6_gap",
        passage_id="shadowdark:CS2:gameplay:pit-fighting:mid-stakes-table",
        line=8,
        source_text="| 4 | 50-100 on Treasure 4-6 |",
        projected_link_status="exact_page_section",
        assertion_id="3d822d71ff110ac8112a5e422f5782318ec80b8dc2cc02255cccbe98edcba15f",
        remove_node="tbl_treasure_4_6",
        affected_node="tbl_pit_fight_mid_stakes",
        impact=(
            "Re-evaluate Pit Fight Mid Stakes roll 4 treasure reward (50-100 on Treasure 4-6) "
            "resolved by Core SD Treasure 4-6 Table when CS2 is enabled."
        ),
        verbatim=("50-100 on treasure 4-6",),
    ),
    dict(
        finding_id="a_pfh_treasure_7_9_gap",
        passage_id="shadowdark:CS2:gameplay:pit-fighting:high-stakes-table",
        line=8,
        source_text="| 4 | 70-100 on Treasure 7-9 |",
        projected_link_status="exact_page_section",
        assertion_id="1a58a99eaf7255e39b559365de3d92429a0ce40f4d405b2df589697dd510f012",
        remove_node="tbl_treasure_7_9",
        affected_node="tbl_pit_fight_high_stakes",
        impact=(
            "Re-evaluate Pit Fight High Stakes roll 4 treasure reward (70-100 on Treasure 7-9) "
            "resolved by Core SD Treasure 7-9 Table when CS2 is enabled."
        ),
        verbatim=("70-100 on treasure 7-9",),
    ),
    dict(
        finding_id="a_pfe_treasure_10_plus_gap",
        passage_id="shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table",
        line=8,
        source_text="| 4 | 80-100 on Treasure 10+ |",
        projected_link_status="exact_page_section",
        assertion_id="4f50694d585f5a9588534d9742317ac2da4f31193946f28826098fc9c5ac0829",
        remove_node="tbl_treasure_10_plus",
        affected_node="tbl_pit_fight_epic_stakes",
        impact=(
            "Re-evaluate Pit Fight Epic Stakes roll 4 treasure reward (80-100 on Treasure 10+) "
            "resolved by Core SD Treasure 10+ Table when CS2 is enabled."
        ),
        verbatim=("80-100 on treasure 10+",),
    ),
    dict(
        finding_id="a_pfe_djinni_wish_gap",
        passage_id="shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table",
        line=6,
        source_text="| 2 | The *wish* of a djinni |",
        projected_link_status="exact_page_section",
        assertion_id="4b7791e28d2e3bb525e0a5a892035c519111d5f9d45a8a69ede9ccc7d751a406",
        remove_node="spell_wish",
        affected_node="tbl_pit_fight_epic_stakes",
        impact=(
            "Re-evaluate Pit Fight Epic Stakes roll 2 Wish reward (The *wish* of a djinni) "
            "triggering Core SD Wish procedure when CS2 is enabled."
        ),
        verbatim=("the *wish* of a djinni",),
    ),
]

INHERITED_FINDING_IDS = tuple(spec["finding_id"] for spec in ADDITION_SPECS)

# Exact baseline -> projected degrees on the 9 affected endpoints (Core degrees unchanged everywhere).
EXPECTED_ENDPOINT_DEGREES = {
    "tbl_pit_fight_low_stakes": dict(before=(2, 0, 1, 1), after=(3, 0, 1, 2), delta=1),
    "tbl_pit_fight_mid_stakes": dict(before=(2, 0, 1, 1), after=(3, 0, 1, 2), delta=1),
    "tbl_pit_fight_high_stakes": dict(before=(2, 0, 1, 1), after=(3, 0, 1, 2), delta=1),
    "tbl_pit_fight_epic_stakes": dict(before=(2, 0, 1, 1), after=(4, 0, 1, 3), delta=2),
    "tbl_treasure_0_3": dict(before=(1, 1, 1, 0), after=(2, 1, 2, 0), delta=1),
    "tbl_treasure_4_6": dict(before=(1, 1, 1, 0), after=(2, 1, 2, 0), delta=1),
    "tbl_treasure_7_9": dict(before=(1, 1, 1, 0), after=(2, 1, 2, 0), delta=1),
    "tbl_treasure_10_plus": dict(before=(1, 1, 1, 0), after=(2, 1, 2, 0), delta=1),
    "spell_wish": dict(before=(6, 6, 2, 4), after=(7, 6, 3, 4), delta=1),
}

# 13 untouched retained baseline assertions selected on the 4 scoped CS2 Pit Fighting passages.
RETAINED_SCOPED_FINDINGS = [
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_downtime_gate", 814),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_venue_table_resolution", 962),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_stakes_table_resolution", 960),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_apl_stakes_modifier", 265),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_twist_table_resolution", 961),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_stakes_table_low_tier_route", 1633),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_low_stakes_carouse_bonus", 1603),
    ("shadowdark:CS2:gameplay:pit-fighting:mid-stakes-table", "a_pfm_stakes_routing", 1634),
    ("shadowdark:CS2:gameplay:pit-fighting:mid-stakes-table", "a_pfm_carouse_bonus", 1614),
    ("shadowdark:CS2:gameplay:pit-fighting:high-stakes-table", "a_pfh_stakes_routing", 1632),
    ("shadowdark:CS2:gameplay:pit-fighting:high-stakes-table", "a_pfh_carouse_bonus", 1587),
    ("shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table", "a_pfe_stakes_routing", 1631),
    ("shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table", "a_pfe_carouse_bonus", 1571),
]

DJINNI_MENTION_ONLY_ID = "a_pfe_djinni_granter_context"

DEFERRED_TO_ANALYST_IDS = frozenset({
    "a_pf_enduring_wounds_out_of_scope",
    "a_pf_danger_low_out_of_scope",
    "a_pf_danger_mid_out_of_scope",
    "a_pf_danger_high_out_of_scope",
    "a_pf_results_xp_and_relationships_out_of_scope",
    "a_pf_twist_additional_danger_out_of_scope",
    "a_pf_twist_donor_stakes_increase_out_of_scope",
    "a_pf_twist_attendee_boon_out_of_scope",
})

CROSS_PASSAGE_MENTION_IDS = frozenset({
    "a_pf_stakes_table_mid_tier_route",
    "a_pf_stakes_table_high_tier_route",
    "a_pf_stakes_table_epic_tier_route",
    "a_pf_results_treasure_tables_anchor",
})

L1924_TEMPEST_SINKING_AID = "762e48255b2696644a0f7ec98c6369f3d5269d7fe8727c03a8108c67564d4f11"


def require(ok, message):
    if not ok:
        raise ValueError(str(message))


def aid(row):
    return compute_assertion_id("shadowdark", row)


def _verify_heading_and_loc(passage, book, page, section, status):
    require(passage["citation_code"] == book, f"Book mismatch on {passage['passage_id']}")
    require(passage["page_start"] <= int(page) <= passage["page_end"], f"Page {page} outside {passage['passage_id']}")
    expected_status = "optional" if (passage["is_optional"] or book != "SD") else "core"
    require(status == expected_status, f"Status mismatch on {passage['passage_id']}: {status} != {expected_status}")
    headings = {passage["section"]} | {
        m.group(1).strip() for m in re.finditer(r"^#{1,6}\s+(.+?)\s*$", passage["text"], re.M)
    }
    require(
        section in headings,
        f"Literal section heading {section!r} not found in {passage['passage_id']}: {sorted(headings)}",
    )


def plain_two_hop_table_paths(edges, start, books):
    """Unweighted plain two-hop join via any tbl_* node within enabled books."""
    enabled = set(books)
    scoped = [e for e in edges if e["book"] in enabled]
    return [
        (a, b)
        for a in scoped
        if a["source_id"] == start and a["target_id"].startswith("tbl_")
        for b in scoped
        if b["source_id"] == a["target_id"]
    ]


def _classify_exclusion_reason(fid, eff_text):
    if fid == DJINNI_MENTION_ONLY_ID or fid in CROSS_PASSAGE_MENTION_IDS:
        return "mention_only"
    if fid in DEFERRED_TO_ANALYST_IDS:
        return "out_of_scope"
    low = eff_text.lower()
    if "mention_only" in low:
        return "mention_only"
    if "out_of_scope" in low:
        return "out_of_scope"
    if "nonmechanical" in low:
        return "nonmechanical"
    if "numeric" in low:
        return "numeric"
    return "out_of_scope"


def validate_exports(pins):
    # Replay and validate all 4 books' passage JSONL exports against incoming packets.
    sources = []
    all_passages = []
    passages_by_id = {}
    focus_by_book = {code: set() for code in retrieval.BOOKS}
    luck_by_book = {code: set() for code in retrieval.BOOKS}
    for code in retrieval.BOOKS:
        folder = BOOKS / code.lower()
        path = folder / "jsonl/passages.jsonl"
        errors = validate_passages.validate_jsonl(ROOT / path, source_dir=ROOT / folder / "packets/incoming")
        require(not errors, errors[:2])
        rows = [json.loads(line) for line in (ROOT / path).read_bytes().splitlines()]
        sources.append(
            dict(
                path=str(path),
                checksum=pins[str(path)],
                book_id=code.lower(),
                source_id=rows[0]["source_id"],
                passages=len(rows),
            )
        )
        for p in rows:
            require(p["citation_code"] == code and p["ruleset_id"] == "shadowdark", p["passage_id"])
            all_passages.append(p)
            passages_by_id[p["passage_id"]] = p
            if p["unit_type"] != "front_matter":
                low = p["text"].lower()
                if "focus" in low:
                    focus_by_book[code].add(p["passage_id"])
                if "luck token" in low:
                    luck_by_book[code].add(p["passage_id"])

    require(len(focus_by_book["SD"]) == 34, f"SD Focus mentions drift: {len(focus_by_book['SD'])}")
    require(
        len(focus_by_book["CS1"]) == 17 and len(focus_by_book["CS2"]) == 0 and len(focus_by_book["CS3"]) == 8,
        "Supplement Focus passage counts drifted",
    )
    require(sum(len(v) for v in luck_by_book.values()) == 20, "Luck Token passage count drifted")

    return (sources, all_passages, passages_by_id, focus_by_book, luck_by_book)


def validate_projection(graph, registry, scope_ids, live_evidence, all_passages, focus_by_book, luck_by_book, *, cs2_links=174, total=1950):
    # Graph invariants, Graph 1.3 schema, and SD-013 checks.
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    rules = json.loads((ROOT / SD / "registries/general_rules.json").read_bytes())
    checks = invariants.check(graph.edges, graph.nodes, vocab.prefixes, set(rules), list(graph.edges[0]), vocab)
    invariants.check_derived_state(graph.edges, graph.nodes, {}, checks, tier2_enabled=False)
    require(not checks.findings, checks.findings[:4])
    overrides = [e for e in graph.edges if e["edge_type"] == "OVERRIDES"]
    require(len(overrides) == 7 and all(not e["general_rule_id"] and e["supersession_basis"] for e in overrides), "SD-013 drift")

    export = graph.to_graph_json()
    for key, name in [("nodes", "node-1.3"), ("edges", "edge")]:
        schema = jsonschema.Draft202012Validator(
            json.loads((ROOT / f"schemas/shadowdark/graph/{name}.schema.json").read_bytes())
        )
        for record in export[key]:
            schema.validate(record)

    # Isolated projection stage: save graph/registry, rebuild 4 link sets & 45-record evidence,
    # record ONLY the 9 deterministic file hashes (NO edge_link_report.json temp-path hashes!),
    # verify retrieval.verified_snapshot & RulesRetrievalEngine across all 15 nonempty book sets,
    # verify scoped_node_evidence isolation, and run mechanical_audit.scan.
    links_list = []
    links_by_aid = {}
    link_records_by_aid = {}
    stats = {}
    projected_hashes = {}
    with TemporaryDirectory() as tmp:
        stage_root = Path(tmp)
        stage_paths = CanonicalPaths(stage_root, "shadowdark")
        graph.save(stage_paths)
        stage_paths.registry.parent.mkdir(parents=True, exist_ok=True)
        registry.save(stage_paths.registry)
        require(Registry.load(stage_paths.registry).rows == registry.rows, "Registry parity")
        require(
            CanonicalGraph.load(stage_paths).to_graph_json()
            == export
            == json.loads(stage_paths.graph_json.read_bytes()),
            "Graph parity",
        )
        require(stage_paths.edges.read_bytes().startswith((ROOT / SD / "canonical/edges_master.csv").read_bytes()), "Baseline bytes changed")
        projected_hashes["edges_master.csv"] = digest(stage_paths.edges.read_bytes())
        projected_hashes["nodes_master.csv"] = digest(stage_paths.nodes.read_bytes())
        projected_hashes["graph.json"] = digest(stage_paths.graph_json.read_bytes())
        projected_hashes["registries/nodes.csv"] = digest(stage_paths.registry.read_bytes())

        alias_dest = stage_root / SD / "profiles/mechanical_aliases.json"
        alias_dest.parent.mkdir(parents=True, exist_ok=True)
        alias_dest.write_bytes((ROOT / SD / "profiles/mechanical_aliases.json").read_bytes())
        for code in retrieval.BOOKS:
            src_folder = ROOT / BOOKS / code.lower() / "jsonl"
            dst_folder = stage_root / BOOKS / code.lower() / "jsonl"
            dst_folder.mkdir(parents=True, exist_ok=True)
            (dst_folder / "passages.jsonl").write_bytes((src_folder / "passages.jsonl").read_bytes())
            incoming_link = stage_root / BOOKS / code.lower() / "packets/incoming"
            incoming_link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(ROOT / BOOKS / code.lower() / "packets/incoming", incoming_link)

            linked, report = link_book_edges(
                code.lower(),
                stage_paths.edges,
                dst_folder / "passages.jsonl",
                dst_folder / "edge_passage_links.jsonl",
                dst_folder / "edge_link_report.json",
                source_dir=ROOT / BOOKS / code.lower() / "packets/incoming",
            )
            summary = stats[code] = report["summary"]
            require(
                not any(
                    summary[k]
                    for k in ("citation_defects", "source_conflicts", "unresolved_edges", "semantic_warnings")
                ),
                summary,
            )
            projected_hashes[f"books/shadowdark/{code.lower()}/jsonl/edge_passage_links.jsonl"] = digest(
                (dst_folder / "edge_passage_links.jsonl").read_bytes()
            )
            links_list.extend(linked)
            for lnk in linked:
                links_by_aid[lnk["assertion_id"]] = lnk["passage_id"]
                link_records_by_aid[lnk["assertion_id"]] = lnk

        require(stats["CS2"]["total_edges"] == cs2_links, f"Expected {cs2_links} CS2 links, found {stats['CS2']}")
        require(len(links_by_aid) == total, f"Expected {total} total links, found {len(links_by_aid)}")

        # Compute projected assertion_evidence.jsonl directly via retrieval._snapshot(include_shared_duration=True).
        ev_path = stage_root / SD / "cross-book/assertion_evidence.jsonl"
        ev_path.parent.mkdir(parents=True, exist_ok=True)
        with (
            patch.object(retrieval, "ROOT", stage_root),
            patch.object(retrieval, "RULESET", stage_root / SD),
            patch.object(retrieval, "EVIDENCE", ev_path),
            patch.object(retrieval, "has_integrated_shared_duration", return_value=True),
            patch.object(retrieval, "has_integrated_table_split", return_value=True),
        ):
            snap_edges, evidence = retrieval._snapshot(include_shared_duration=True, require_post_split=True)
            require(snap_edges == graph.edges, "Staged snapshot edge drift")
            ev_path.write_text(retrieval._serialize(evidence), encoding="utf-8")
            ver_edges, ver_evidence = retrieval.verified_snapshot(
                ev_path, include_shared_duration=True, require_post_split=True
            )
            require(ver_edges == graph.edges and ver_evidence == evidence, "Staged verified_snapshot mismatch")

            engine = RulesRetrievalEngine(str(stage_paths.graph_json))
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

            starts = ("rule_wizards_and_thieves", "tbl_pit_fight_stakes", "rule_sea_travel", "rule_travel_in_the_sands")
            combo_count = 0
            for size in range(1, len(retrieval.BOOKS) + 1):
                for combo in itertools.combinations(retrieval.BOOKS, size):
                    combo_count += 1
                    enabled = set(combo)
                    for start in starts:
                        plain_paths = plain_two_hop_table_paths(graph.edges, start, combo)
                        plain_c = Counter((aid(a), aid(b)) for a, b in plain_paths)
                        api_c = Counter(
                            (aid(a), aid(b))
                            for a, b in retrieval.table_paths(graph.edges, start, combo, historical_pre_split=False)
                        )
                        eng_res = engine.query_shadowdark_table_paths(start, list(combo))
                        require(not eng_res["unavailable_evidence"], f"Engine failed on {start}/{combo}: {eng_res}")
                        eng_c = Counter((aid(a), aid(b)) for a, b in eng_res["paths"])
                        require(plain_c == api_c == eng_c, f"Path multiset mismatch for {start} in {combo}")

                    # Negative isolation: rule_wizards_and_thieves has 0 two-hop table paths in all 15 sets.
                    require(
                        plain_two_hop_table_paths(graph.edges, "rule_wizards_and_thieves", combo) == [],
                        f"Gambling leakage in {combo}",
                    )
                    # Positive + disabled-book check: tbl_pit_fight_stakes has 9 paths in 8 CS2 sets, 0 in 7 non-CS2 sets.
                    pit_paths = plain_two_hop_table_paths(graph.edges, "tbl_pit_fight_stakes", combo)
                    if "CS2" in enabled:
                        observed = {(a["target_id"], b["edge_type"], b["target_id"]) for a, b in pit_paths}
                        require(len(pit_paths) == 9 and observed == expected_pit_triples, f"Pit-fight paths drift in {combo}")
                    else:
                        require(pit_paths == [], f"Disabled CS2 leaked pit-fight paths in {combo}")
            require(combo_count == 15, f"Expected 15 nonempty combinations, checked {combo_count}")

        strip_snap = lambda recs: [{k: v for k, v in rec.items() if k != "snapshot_sha256"} for rec in recs]
        require(
            strip_snap(evidence) == strip_snap(live_evidence),
            "Projected shared evidence records diverged from the 45 live records",
        )
        projected_hashes["assertion_evidence.jsonl"] = digest(ev_path.read_bytes())
        require(len(projected_hashes) == 9, f"Expected exactly 9 deterministic projected hashes, got {len(projected_hashes)}")

        proj_audit, _ = ma.scan(stage_root, "shadowdark", only=set(scope_ids), blind=False)
        require(not proj_audit["citation_failures"], f"Projected citation failures: {proj_audit['citation_failures']}")
        require(
            proj_audit["source_snapshot"] == ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)[0]["source_snapshot"],
            "Projected source_snapshot drift",
        )

    # Verify scoped_node_evidence excludes disabled prose while retaining enabled consumer passages.
    for target_id, expected_cs2_pid in (
        ("tbl_treasure_0_3", "shadowdark:CS2:gameplay:pit-fighting"),
        ("tbl_treasure_4_6", "shadowdark:CS2:gameplay:pit-fighting:mid-stakes-table"),
        ("tbl_treasure_7_9", "shadowdark:CS2:gameplay:pit-fighting:high-stakes-table"),
        ("tbl_treasure_10_plus", "shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table"),
        ("spell_wish", "shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table"),
    ):
        sd_only = retrieval.scoped_node_evidence(
            graph.edges, links_list, evidence, all_passages, target_id, ["SD"], require_shared_duration_evidence=True
        )
        cs2_only = retrieval.scoped_node_evidence(
            graph.edges, links_list, evidence, all_passages, target_id, ["CS2"], require_shared_duration_evidence=True
        )
        both = retrieval.scoped_node_evidence(
            graph.edges, links_list, evidence, all_passages, target_id, ["SD", "CS2"], require_shared_duration_evidence=True
        )
        require(sd_only["passages"] and all(p.startswith("shadowdark:SD:") for p in sd_only["passages"]), f"SD leak on {target_id}")
        require(cs2_only["passages"] == [expected_cs2_pid], f"CS2 consumer mismatch on {target_id}: {cs2_only['passages']}")
        require(set(both["passages"]) == set(sd_only["passages"]) | {expected_cs2_pid}, f"SD+CS2 union mismatch on {target_id}")

    # Verify shared tier (30) & duration (6) lookups and Focus (58) & Luck (20) across all 15 combos.
    tier_ev = [r for r in evidence if r["edge_type"] == "CLASSIFIED_AS"]
    dur_ev = [r for r in evidence if r["edge_type"] == "FEEDS_INTO"]
    require(len(evidence) == 45 and len(tier_ev) == 41 and len(dur_ev) == 4, "Evidence count drift")
    for spell in sorted({r["source_node_id"] for r in tier_ev}):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_tier(evidence, spell, scope)
            require(not ans["conflicts"] and {s["book"] for s in ans["support"]} == scope, spell)
    for spell in ("spell_scrying", "spell_shapechange"):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_duration(evidence, spell, scope)
            require(ans is not None and {s["book"] for s in ans["support"]} == scope, spell)

    operative_sd_focus = focus_by_book["SD"] - {"shadowdark:SD:magic:spell-attributes:duration"}
    require(len(operative_sd_focus) == 33, "SD Focus passage count drift")
    expected_focus = {
        "SD": operative_sd_focus,
        "CS1": focus_by_book["CS1"],
        "CS2": focus_by_book["CS2"],
        "CS3": focus_by_book["CS3"],
    }
    for size in range(1, len(retrieval.BOOKS) + 1):
        for combo in itertools.combinations(retrieval.BOOKS, size):
            fres = retrieval.scoped_node_evidence(
                graph.edges, links_list, evidence, all_passages, "rule_focus", combo, require_shared_duration_evidence=True
            )
            require(set(fres["passages"]) == set().union(*(expected_focus[b] for b in combo)), f"Focus mismatch for {combo}")
            lres = retrieval.scoped_node_evidence(
                graph.edges, links_list, evidence, all_passages, "rule_luck_token", combo, require_shared_duration_evidence=True
            )
            require(set(lres["passages"]) == set().union(*(luck_by_book[b] for b in combo)), f"Luck mismatch for {combo}")

    return (stats, links_by_aid, link_records_by_aid, projected_hashes, evidence, overrides, proj_audit, links_list)


def inputs():
    pins = {
        str(DEC): DEC_PIN,
        str(ESC): ESC_PIN,
        str(BASE): BASE_PIN,
        str(SCOPE_FILE): SCOPE_PIN,
        str(ANALYST_FILE): ANALYST_PIN,
        str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN,
    }
    verify_inputs(ROOT, pins)
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    esc = yaml.safe_load((ROOT / ESC).read_bytes())
    require(doc["id"] == KEY and doc["status"] == "approved", "Decision not approved")
    require(doc["escalation_id"] == ESC_ID and esc["id"] == ESC_ID, "Escalation ID mismatch")
    require(len(esc["evidence"]) == 33, f"Expected 33 Escalation evidence pins, found {len(esc['evidence'])}")
    require(len(doc["evidence"]) == 34, f"Expected 34 Decision evidence pins (1 esc + 33), found {len(doc['evidence'])}")
    esc_ev_map = {e["path"]: e["checksum"] for e in esc["evidence"]}
    dec_ev_map = {e["path"]: e["checksum"] for e in doc["evidence"]}
    require(dec_ev_map == {str(ESC): ESC_PIN, **esc_ev_map}, "Decision evidence pin set diverges from Escalation")
    pins.update(dec_ev_map)
    verify_inputs(ROOT, pins)

    release = json.loads((ROOT / BASE).read_bytes())["release"]
    require(len(release["data"]) == 13, f"Expected 13 live baseline release files, found {len(release['data'])}")
    pins.update(release["data"])
    pins[release["validator_release"]["path"]] = release["validator_release"]["checksum"]
    for p in (
        SD / "governance/constitution.md",
        SD / "ruleset.yaml",
        SD / "registries/sources.yaml",
        SD / "registries/books.yaml",
        SD / "profiles/mechanical_aliases.json",
        Path("contracts/MECHANICAL_COVERAGE.md"),
        Path("schemas/common/gup.schema.json"),
        Path("schemas/shadowdark/graph/gup.schema.json"),
        Path("tooling/common/shadowdark/retrieval.py"),
        Path("tooling/builder/src/adnd1e_builder/rules_retrieval.py"),
        Path("tooling/tests/test_shadowdark_remediation.py"),
    ):
        pins[str(p)] = digest((ROOT / p).read_bytes())
    verify_inputs(ROOT, pins)
    require(yaml.safe_load((ROOT / SD / "ruleset.yaml").read_bytes())["constitution_version"] == "1.9", "Wrong version")

    # Live baseline INT-20261222-001 retrieval must remain 100% passing before cutover.
    _, live_evidence = retrieval.verified_snapshot()
    require(len(live_evidence) == 45, f"Expected 45 live evidence records, found {len(live_evidence)}")

    (sources, all_passages, passages_by_id, focus_by_book, luck_by_book) = validate_exports(pins)

    # Verify scope.txt (4 passages, 66 nonblank lines, 22 baseline candidates) and sealed analyst.json (48 findings).
    scope_ids = [line.strip() for line in (ROOT / SCOPE_FILE).read_text(encoding="utf-8").splitlines() if line.strip()]
    require(len(scope_ids) == 4 and len(set(scope_ids)) == 4, f"Scope file drift: {scope_ids}")

    blind_report, _ = ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)
    base_audit, _ = ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=False)
    mc_orig = doc["mechanical_coverage"]["original"]
    require(base_audit["passages"] == mc_orig["scoped_passages"] == 4, "Baseline scoped passages drift")
    require(base_audit["nonblank_lines"] == mc_orig["nonblank_lines"] == 66, "Baseline nonblank lines drift")
    require(base_audit["candidate_lines"] == mc_orig["candidate_lines"] == 22, "Baseline candidate lines drift")
    require(
        base_audit["source_snapshot"] == blind_report["source_snapshot"] == mc_orig["source_snapshot"]
        == "56652a0e79e86432afe3008a28536cd767e4e5ee16c155c9a47d4960ec941f29",
        "Source snapshot drift",
    )
    require(base_audit["snapshot"] == mc_orig["audit_snapshot"], "Baseline audit_snapshot drift")
    require(not base_audit["citation_failures"], f"Baseline citation failures: {base_audit['citation_failures']}")

    analyst_inv = json.loads((ROOT / ANALYST_FILE).read_bytes())
    require(analyst_inv["role"] == "analyst" and ma.nonblank(analyst_inv["actor"]), "Invalid Analyst inventory")
    require(analyst_inv["actor"] == mc_orig["actor"], "Analyst actor mismatch")
    require(analyst_inv["source_snapshot"] == blind_report["source_snapshot"], "Analyst source_snapshot drift")
    require(set(analyst_inv["units"]) == set(scope_ids), "Analyst scope mismatch")

    analyst_findings = {}
    for pid, unit in blind_report["units"].items():
        covered = set()
        for entry in analyst_inv["units"][pid]:
            fid = entry["id"]
            require(fid not in analyst_findings, f"Duplicate Analyst finding {fid}")
            analyst_findings[fid] = (pid, entry)
            covered.update(entry["lines"])
        require(covered == set(unit["source_lines"]), f"Incomplete Analyst line coverage on {pid}")
    require(len(analyst_findings) == mc_orig["findings_count"] == 48, f"Expected 48 Analyst findings, found {len(analyst_findings)}")

    # Verify all 5 inherited finding IDs are preserved verbatim in analyst.json and ESC lineage.
    require(
        tuple(esc["originating_artifacts"]["prior_escalation_lineage"]["preserved_deferred_finding_ids"])
        == INHERITED_FINDING_IDS,
        "Inherited finding IDs drifted in Escalation",
    )
    for spec in ADDITION_SPECS:
        fid = spec["finding_id"]
        require(fid in analyst_findings, f"Missing inherited finding {fid} in analyst.json")
        pid, entry = analyst_findings[fid]
        require(pid == spec["passage_id"] and spec["line"] in entry["lines"], f"Locator mismatch on {fid}")

    # Verify all 8 deferred_to_analyst findings match DEC-2026-0122.yaml and analyst.json.
    dec_deferred_ids = set()
    for item in doc["deferred_to_analyst"]:
        if "analyst_finding_id" in item:
            dec_deferred_ids.add(item["analyst_finding_id"])
            pid, entry = analyst_findings[item["analyst_finding_id"]]
            require(pid == item["passage_id"] and item["line"] in entry["lines"], item["analyst_finding_id"])
        else:
            for fid, line_no in zip(item["analyst_finding_ids"], item["lines"], strict=True):
                dec_deferred_ids.add(fid)
                pid, entry = analyst_findings[fid]
                require(pid == item["passage_id"] and line_no in entry["lines"], fid)
    require(dec_deferred_ids == DEFERRED_TO_ANALYST_IDS, f"deferred_to_analyst IDs mismatch: {sorted(dec_deferred_ids)}")
    require(DJINNI_MENTION_ONLY_ID in analyst_findings, "Missing a_pfe_djinni_granter_context in analyst.json")

    return (
        doc,
        esc,
        pins,
        sources,
        all_passages,
        passages_by_id,
        focus_by_book,
        luck_by_book,
        scope_ids,
        analyst_findings,
        live_evidence,
    )


def plan(doc, esc, graph, registry, passages_by_id, analyst_findings):
    labels = graph.node_labels()
    nodes_by_id = {n["id"]: n for n in graph.nodes}
    registered = {r.values["id"]: r.values for r in registry.rows}

    require(len(graph.edges) == 1945, f"Expected 1945 baseline edges, found {len(graph.edges)}")
    require(len(graph.nodes) == 762, f"Expected 762 baseline nodes, found {len(graph.nodes)}")
    require(len(registry.rows) == 1056, f"Expected 1056 baseline registry rows, found {len(registry.rows)}")
    require(doc["migration_scope"]["additions"] == 5, f"Unexpected migration_scope: {doc['migration_scope']}")

    # Verify exact baseline degrees on all 9 affected endpoints and untouched monster_djinni.
    for nid, deg_spec in EXPECTED_ENDPOINT_DEGREES.items():
        require(nid in nodes_by_id and nid in registered, f"Missing baseline endpoint {nid}")
        cur = nodes_by_id[nid]
        obs = (int(cur["degree"]), int(cur["core_degree"]), int(cur["in_degree"]), int(cur["out_degree"]))
        require(obs == deg_spec["before"], f"Baseline degree drift on {nid}: {obs} != {deg_spec['before']}")
        require(int(registered[nid]["degree"]) == deg_spec["before"][0], f"Registry degree drift on {nid}")
    djinni = nodes_by_id["monster_djinni"]
    require(
        (int(djinni["degree"]), int(djinni["core_degree"]), int(djinni["in_degree"]), int(djinni["out_degree"]))
        == (1, 1, 1, 0),
        f"Baseline monster_djinni drifted: {djinni}",
    )

    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    baseline_aids = {aid(e): i + 2 for i, e in enumerate(graph.edges)}
    require(len(baseline_aids) == 1945, "Baseline assertion IDs not unique")

    dec_additions = doc["canonical_migration"]["additions"]
    esc_additions = esc["local_graph_neighborhood"]["proposed_additions_option_a"]
    require(len(dec_additions) == 5 and len(esc_additions) == 5, "Expected exactly 5 Option A additions")

    addition_records = []
    csv_rows = []
    seen_aids = set()
    for csv_row_num, (spec, dec_add, esc_add) in enumerate(zip(ADDITION_SPECS, dec_additions, esc_additions, strict=True), 1):
        require(dec_add["finding_id"] == esc_add["finding_id"] == spec["finding_id"], f"Order/finding drift at row {csv_row_num}")
        require(dec_add["passage_id"] == esc_add["passage_id"] == spec["passage_id"], f"Passage drift on {spec['finding_id']}")
        require(int(dec_add["line"]) == int(esc_add["line"]) == spec["line"], f"Line drift on {spec['finding_id']}")
        require(dec_add["source_text"] == esc_add["source_text"] == spec["source_text"], f"Source text drift on {spec['finding_id']}")
        require(
            dec_add["projected_link_status"] == esc_add["projected_link_status"] == spec["projected_link_status"],
            f"Projected link status drift on {spec['finding_id']}",
        )

        row = dict(dec_add["row"])
        require(row == dict(esc_add["row"]), f"Decision/Escalation row mismatch on {spec['finding_id']}")
        require(list(row) == list(graph.edges[0]), f"Column order mismatch on {spec['finding_id']}")
        require(row["source_id"] != row["target_id"], f"Self-loop forbidden on {spec['finding_id']}")
        require(row["source_id"] in labels and row["target_id"] in labels, f"Unknown endpoint on {spec['finding_id']}")
        require(row["source_label"] == labels[row["source_id"]], f"source_label mismatch on {spec['finding_id']}")
        require(row["target_label"] == labels[row["target_id"]], f"target_label mismatch on {spec['finding_id']}")
        require(row["book"] == "CS2" and row["page"] == "21" and row["status"] == "optional", f"Scope mismatch on {spec['finding_id']}")
        require(row["condition"] == "when won" and row["evidence"] == "explicit_rule" and row["pass"] == "1", f"Field drift on {spec['finding_id']}")
        require(not row["supersession_basis"] and not row["general_rule_id"] and not row["review_flag"], f"Unexpected optional column on {spec['finding_id']}")
        require(row["target_id"] != "monster_djinni", "Option A forbids monster_djinni trigger")
        require({spec["remove_node"], spec["affected_node"]} == {row["source_id"], row["target_id"]}, f"Removal endpoints mismatch on {spec['finding_id']}")

        if row["edge_type"] in vocab.derived_polarity:
            require(
                row["polarity"] == vocab.derived_polarity[row["edge_type"]] and row["polarity_basis"] == "derived",
                f"Derived polarity mismatch on {spec['finding_id']}",
            )
        else:
            require(
                row["edge_type"] in vocab.authored_types and row["polarity_basis"] == "read",
                f"Authored polarity mismatch on {spec['finding_id']}",
            )

        row_aid = aid(row)
        require(row_aid == dec_add["assertion_id"] == esc_add["assertion_id"] == spec["assertion_id"], f"Assertion ID mismatch on {spec['finding_id']}")
        require(row_aid not in baseline_aids and row_aid not in seen_aids, f"Assertion collision on {spec['finding_id']}")
        seen_aids.add(row_aid)

        pid = spec["passage_id"]
        passage = passages_by_id[pid]
        _verify_heading_and_loc(passage, row["book"], row["page"], row["section"], row["status"])
        lines = passage["text"].splitlines()
        require(1 <= spec["line"] <= len(lines), f"Line out of range on {pid}")
        actual_line = " ".join(lines[spec["line"] - 1].split())
        expected_line = " ".join(spec["source_text"].split())
        require(actual_line == expected_line, f"Line {spec['line']} mismatch on {pid}: {actual_line!r} != {expected_line!r}")
        low = passage["text"].lower()
        for needle in spec["verbatim"]:
            require(needle in low, f"Verbatim text {needle!r} missing in {pid}")

        csv_rows.append(row)
        addition_records.append(
            dict(
                csv_row=csv_row_num,
                finding_id=spec["finding_id"],
                origin_finding_lineage=dec_add["origin_finding_lineage"],
                source_passage_id=pid,
                line=spec["line"],
                source_text=spec["source_text"],
                projected_link_status=spec["projected_link_status"],
                assertion_id=row_aid,
                remove_node=spec["remove_node"],
                affected_node=spec["affected_node"],
                impact=spec["impact"],
                row=row,
            )
        )

    require(len(addition_records) == 5 and len(csv_rows) == 5, "Expected 5 validated additions")
    require(len(set(map(aid, graph.edges + csv_rows))) == 1950, "Projected assertion count mismatch")

    index = dict(
        additions=[dict(csv_row=r["csv_row"], ref=r["assertion_id"]) for r in addition_records],
        pending_additions=[],
        updates=[],
    )
    ops = read_operations({"operation_index": index}, {}, len(csv_rows))
    require(ops.added_rows == [1, 2, 3, 4, 5] and ops.updates == [], "Operation index classification mismatch")
    return addition_records, csv_rows, index


def project():
    (
        doc,
        esc,
        pins,
        sources,
        all_passages,
        passages_by_id,
        focus_by_book,
        luck_by_book,
        scope_ids,
        analyst_findings,
        live_evidence,
    ) = inputs()
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    addition_records, csv_rows, index = plan(doc, esc, graph, registry, passages_by_id, analyst_findings)

    baseline_edges = [dict(e) for e in graph.edges]
    old_nodes = {n["id"]: dict(n) for n in graph.nodes}
    old_reg = {r.values["id"]: dict(r.values) for r in registry.rows}
    meta = {r.values["id"]: r.values for r in registry.rows}
    meta.update(old_nodes)

    # Pure additive projection: first 1,945 rows byte-for-byte in exact order + 5 appended rows.
    graph.edges.extend(dict(r) for r in csv_rows)
    require(len(graph.edges) == 1950, f"Expected 1950 projected edges, found {len(graph.edges)}")
    require(graph.edges[:1945] == baseline_edges, "Original 1,945 baseline rows drifted")
    require(len({aid(e) for e in graph.edges}) == 1950, "Projected assertion ID collision")

    # Verify post-split state and carry-forward L1924 Tempest sinking row.
    require(
        any(
            aid(e) == L1924_TEMPEST_SINKING_AID
            and e["source_id"] == "tbl_sea_wind"
            and e["target_id"] == "rule_sinking"
            for e in graph.edges
        ),
        "Carried-forward L1924 Tempest sinking assertion missing",
    )

    # Rebuild canonical nodes: exact same 762 nodes; only 9 endpoints change degrees, Core degrees preserved.
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in meta.items()},
        {i: r["kind"] for i, r in meta.items()},
        {},
        tier2_enabled=False,
    )
    nodes = {n["id"]: dict(n, subtype=meta[n["id"]]["subtype"]) for n in rebuilt}
    require(nodes.keys() == old_nodes.keys() and len(nodes) == 762, f"Unexpected projected node count: {len(nodes)}")
    graph.nodes = [nodes[i] for i in old_nodes]

    touched = {e[k] for e in csv_rows for k in ("source_id", "target_id")}
    require(touched == set(EXPECTED_ENDPOINT_DEGREES) and len(touched) == 9, f"Touched endpoint mismatch: {sorted(touched)}")
    for nid, deg_spec in EXPECTED_ENDPOINT_DEGREES.items():
        cur = nodes[nid]
        obs = (int(cur["degree"]), int(cur["core_degree"]), int(cur["in_degree"]), int(cur["out_degree"]))
        require(obs == deg_spec["after"], f"Projected degree mismatch on {nid}: {obs} != {deg_spec['after']}")
        require(cur["core_degree"] == old_nodes[nid]["core_degree"], f"Core degree changed on {nid}")
    for nid in old_nodes.keys() - touched:
        require(nodes[nid] == old_nodes[nid], f"Unrelated canonical node changed: {nid}")
    require(nodes["monster_djinni"] == old_nodes["monster_djinni"], "monster_djinni must remain untouched")

    # Sync registry degrees on the 9 touched endpoints only; preserve 1,056 rows and 2 pre-existing gaps.
    require(len(registry.rows) == 1056, f"Expected 1056 registry rows, found {len(registry.rows)}")
    for r in registry.rows:
        nid = r.values["id"]
        if nid in touched:
            r.values["degree"] = nodes[nid]["degree"]
        else:
            require(r.values == old_reg[nid], f"Unrelated registry row changed: {nid}")
    require(set(nodes) - registry.ids == {"item_weapon", "spell_control_water"}, "Pre-existing registry gaps drifted")

    require(
        retrieval.validate_table_split_state(graph.edges, nodes.keys(), require_post_split=True) == "post_split",
        "Projected graph failed post-split validation",
    )

    (stats, links_by_aid, link_records_by_aid, projected_hashes, evidence, overrides, proj_audit, links_list) = validate_projection(graph, registry, scope_ids, live_evidence, all_passages, focus_by_book, luck_by_book)

    # Build mechanical_coverage (all 48 Analyst findings across the 4 scoped passages:
    # 5 proposed + 13 represented + 30 excluded) and expected_removal_tests (all 5 new rewards).
    coverage = []
    expected_removal_tests = []
    retained_scoped_assertions = []
    accounted_findings = set()

    for rec in addition_records:
        pid = rec["source_passage_id"]
        row = rec["row"]
        row_aid = rec["assertion_id"]
        lnk = link_records_by_aid[row_aid]
        require(lnk["passage_id"] == pid, f"Projected link mismatch for {row_aid}: {lnk['passage_id']} != {pid}")
        require(
            lnk["match_status"] == rec["projected_link_status"],
            f"Projected match_status mismatch for {row_aid}: {lnk['match_status']} != {rec['projected_link_status']}",
        )
        require(row_aid in proj_audit["units"][pid]["selected"], f"Unselected proposed assertion {row_aid} on {pid}")
        p = passages_by_id[pid]
        accounted_findings.add(rec["finding_id"])
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=row["page"],
                effect=analyst_findings[rec["finding_id"]][1]["effect"],
                disposition="proposed",
                references=[row_aid],
                basis=(
                    f"{KEY} Option A addition (row {rec['csv_row']}; line {rec['line']}): "
                    f"{row['source_label']} {row['edge_type']} {row['target_label']} "
                    f"({row['aspect']}, {row['condition']}; {row['polarity']}/{row['polarity_basis']})"
                ),
            )
        )
        expected_removal_tests.append(
            dict(
                kind="reward_addition",
                csv_row=rec["csv_row"],
                source_ref=pid,
                line=rec["line"],
                analyst_finding=f"analyst/{rec['finding_id']}",
                effect=row["aspect"],
                via_table=row["source_id"],
                edge_type=row["edge_type"],
                target_id=row["target_id"],
                remove=rec["remove_node"],
                affected=rec["affected_node"],
                references=[row_aid],
                expected_remaining_pit_fight_paths=8,
                impact=rec["impact"],
            )
        )

    for pid, finding_id, line_no in RETAINED_SCOPED_FINDINGS:
        require(
            finding_id in analyst_findings and analyst_findings[finding_id][0] == pid,
            f"Retained finding mismatch: {finding_id}",
        )
        m_edge = graph.edges[line_no - 2]
        m_aid = aid(m_edge)
        require(links_by_aid[m_aid] == pid, f"Retained link mismatch on L{line_no}: {links_by_aid[m_aid]} != {pid}")
        require(m_aid in proj_audit["units"][pid]["selected"], f"Unselected retained assertion {m_aid} on {pid}")
        p = passages_by_id[pid]
        accounted_findings.add(finding_id)
        retained_scoped_assertions.append(
            dict(canonical_row=line_no, assertion_id=m_aid, passage_id=pid, analyst_finding=f"analyst/{finding_id}")
        )
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=m_edge["page"],
                effect=analyst_findings[finding_id][1]["effect"],
                disposition="represented",
                references=[m_aid],
                basis=(
                    f"Retained untouched baseline L{line_no}: "
                    f"{m_edge['source_label']} {m_edge['edge_type']} {m_edge['target_label']} "
                    f"({m_edge['condition'] or m_edge['aspect']})"
                ),
            )
        )

    for fid in sorted(analyst_findings):
        if fid in accounted_findings:
            continue
        pid, entry = analyst_findings[fid]
        p = passages_by_id[pid]
        eff_text = entry["effect"]
        reason = _classify_exclusion_reason(fid, eff_text)
        accounted_findings.add(fid)
        if fid == DJINNI_MENTION_ONLY_ID:
            basis = (
                "mention_only (DEC-2026-0122 Q2 Option A): djinni identifies the wish provider "
                "without calling for a separate creature appearance, encounter, or stat check; "
                "keep granter context in source evidence with no assertion references."
            )
        elif fid in DEFERRED_TO_ANALYST_IDS:
            basis = (
                f"out_of_scope (DEC-2026-0122 Q3 deferred_to_analyst tracked follow-up): {eff_text}"
            )
        elif fid in CROSS_PASSAGE_MENTION_IDS:
            basis = (
                f"mention_only (cross-passage reference/anchor; operative assertion represented on defining stakes passage): {eff_text}"
            )
        else:
            basis = f"{reason}: {eff_text}"
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=str(p["page_start"]),
                effect=eff_text,
                disposition="excluded",
                basis=basis,
            )
        )

    require(accounted_findings == set(analyst_findings), "Unaccounted Analyst findings")
    require(len(coverage) == 48, f"Expected 48 mechanical_coverage entries, found {len(coverage)}")
    require({c["source_ref"] for c in coverage} == set(scope_ids), "mechanical_coverage must cover all 4 scoped passages")
    require(sum(c["disposition"] == "proposed" for c in coverage) == 5, "Expected 5 proposed coverage entries")
    require(sum(c["disposition"] == "represented" for c in coverage) == 13, "Expected 13 represented coverage entries")
    require(sum(c["disposition"] == "excluded" for c in coverage) == 30, "Expected 30 excluded coverage entries")

    # Confirm zero live input drift.
    verify_inputs(ROOT, pins)
    candidate_review = {
        "projected_snapshot": proj_audit["snapshot"],
        "source_snapshot": proj_audit["source_snapshot"],
        "passages": proj_audit["passages"],
        "nonblank_lines": proj_audit["nonblank_lines"],
        "candidate_lines": proj_audit["candidate_lines"],
        "citation_failures": proj_audit["citation_failures"],
        "assertions": proj_audit["assertions"],
    }
    tooling_changes = [
        dict(
            path="tooling/tests/test_shadowdark_remediation.py",
            owner="builder",
            checksum=pins["tooling/tests/test_shadowdark_remediation.py"],
        ),
        dict(
            path="tooling/reviewer/tests/test_november6_audit_regressions.py",
            owner="reviewer",
            status="deferred_to_reviewer_step_2",
        ),
    ]
    return (
        addition_records,
        csv_rows,
        index,
        coverage,
        dict(
            inputs=pins,
            book_sources=sources,
            links=stats,
            shared_evidence=len(evidence),
            tier_checks=30,
            duration_checks=6,
            sd_013_overrides=len(overrides),
            scoped_focus_passages={"SD": 33, "CS1": 17, "CS2": 0, "CS3": 8},
            scoped_luck_passages={k: len(v) for k, v in luck_by_book.items()},
            affected_endpoints={
                nid: dict(before=old_nodes[nid], after=nodes[nid], degree_delta=EXPECTED_ENDPOINT_DEGREES[nid]["delta"])
                for nid in sorted(touched)
            },
            deferred_to_analyst=list(doc["deferred_to_analyst"]),
            tooling_changes=tooling_changes,
            analyst_evidence=dict(
                scope_file=str(SCOPE_FILE),
                scope_checksum=pins[str(SCOPE_FILE)],
                analyst_inventory=str(ANALYST_FILE),
                analyst_inventory_checksum=pins[str(ANALYST_FILE)],
                source_snapshot=proj_audit["source_snapshot"],
                successor_inventory_required=False,
            ),
            projected_snapshots=dict(
                audit_snapshot=proj_audit["snapshot"],
                source_snapshot=proj_audit["source_snapshot"],
                files=projected_hashes,
            ),
            candidate_review=candidate_review,
            expected_removal_tests=expected_removal_tests,
            retained_scoped_assertions=retained_scoped_assertions,
            preserved_assertions=1945,
            repaired_assertions=0,
            added_assertions=len(csv_rows),
            projected_assertions=len(graph.edges),
            projected_nodes=len(nodes),
            projected_registry=len(registry.rows),
            cs2_links_projected=stats["CS2"]["total_edges"],
        ),
    )


def outputs(projection, tests):
    return additive_outputs(
        projection, tests, key=KEY, dec_path=DEC, dec_pin=DEC_PIN, base_path=BASE,
        csv_path=CSV, gid=GID, report_path=REPORT, gup_path=GUP,
            reason=(
                "Independently seal blind reviewer.json on the 4 scoped CS2 Pit Fighting passages before "
                "inspecting this GUP, then reconcile all 48 Analyst findings (5 Option A optional CS2 reward "
                "additions, 13 untouched retained scoped assertions, 30 exclusions preserving "
                "a_pfe_djinni_granter_context as mention_only and the 8 deferred_to_analyst non-stakes "
                "findings as out_of_scope), verify 1,950 assertions / 762 nodes / 1,056 registry rows / "
                "174 CS2 links / 45 shared evidence records, review Builder test_shadowdark_remediation.py "
                "updates, and update test_november6_audit_regressions.py."
            ),
    )


def additive_outputs(projection, tests, *, key, dec_path, dec_pin, base_path, csv_path, gid, report_path, gup_path, reason,
                     review_id=None, revision=1, supersedes=None):
    addition_records, csv_rows, index, coverage, summary = projection
    require(
        tests["ran"]
        and tests["passed"]
        and tests["tests"] > tests["skipped"]
        and not tests["errors"]
        and not tests["failures"],
        tests,
    )
    pins = summary["inputs"]
    csv_text = _rows_csv(csv_rows)
    require(list(csv.DictReader(io.StringIO(csv_text))) == csv_rows, "Edges CSV roundtrip mismatch")
    edges_bytes = csv_text.encode("utf-8")

    base = yaml.safe_load((ROOT / dec_path).read_bytes())
    env = {
        k: base[k]
        for k in (
            "schema_version",
            "ruleset_id",
            "book_id",
            "source_id",
            "packet_id",
            "constitution_version",
            "revision",
            "supersedes",
        )
    }
    env.update(revision=revision, supersedes=supersedes)
    reg = base["baseline"]["nodes_registry"]
    canon = base["baseline"]["canonical_edges"]

    parts = dict(
        edge_csv=str(csv_path),
        edge_csv_checksum=digest(edges_bytes),
        edge_csv_rows=len(csv_rows),
        operation_index_checksum=digest(
            json.dumps(index, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
    )
    prov = dict(
        builder_tool=TOOL_NAME,
        builder_version=TOOL_VERSION,
        test_result=dict(tests),
        decision_inputs=[dict(id=key, path=str(dec_path), checksum=dec_pin)],
        canonical_source=canon["path"],
        canonical_checksum=canon["checksum"],
        canonical_rows_read=canon["rows"],
        registry_source=reg["path"],
        registry_checksum=reg["checksum"],
        registry_rows_read=reg["rows"],
        integrated_baseline=str(base_path),
        integrated_baseline_checksum=pins[str(base_path)],
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=pins[str(IDENTITY_REDIRECTS)],
        book_sources=[dict(s) for s in summary["book_sources"]],
        analyst_evidence=dict(summary["analyst_evidence"]),
    )

    if review_id:
        prov["review_id"] = review_id
    report = json_bytes(
        dict(
            **env,
            **parts,
            **summary,
            gup_id=gid,
            test_result=tests,
            findings=[],
            additions=[
                dict(
                    csv_row=r["csv_row"],
                    finding_id=r["finding_id"],
                    source_passage_id=r["source_passage_id"],
                    line=r["line"],
                    projected_link_status=r["projected_link_status"],
                    assertion_id=r["assertion_id"],
                    row=r["row"],
                )
                for r in addition_records
            ],
            coverage=coverage,
            input_provenance=prov,
        )
    )
    edge_changes = dict(
        additions=[dict(csv_rows[e["csv_row"] - 1], ref=e["ref"]) for e in index["additions"]],
        pending_additions=[],
        updates=[],
        removals=[],
    )
    gup = dict(
        **env,
        **parts,
        id=gid,
        status="proposed",
        artifact_kind="decision_migration",
        lineage_id="MIG-" + key,
        authority=[key],
        provenance=prov,
        validation_report=str(report_path),
        validation_report_checksum=digest(report),
        validation_summary=dict(errors=0, warnings=0),
        findings=[],
        unresolved_escalations=[],
        approval_ready=True,
        mechanical_coverage=coverage,
        mechanical_coverage_evidence=dict(
            analyst_evidence=dict(summary["analyst_evidence"]),
            projected_snapshots=dict(
                audit_snapshot=summary["projected_snapshots"]["audit_snapshot"],
                source_snapshot=summary["projected_snapshots"]["source_snapshot"],
                files=dict(summary["projected_snapshots"]["files"]),
            ),
            candidate_review=dict(summary["candidate_review"]),
            expected_removal_tests=list(summary["expected_removal_tests"]),
            retained_scoped_assertions=list(summary["retained_scoped_assertions"]),
            deferred_to_analyst=list(summary["deferred_to_analyst"]),
        ),
        deferred_to_analyst=list(summary["deferred_to_analyst"]),
        tooling_changes=[dict(tc) for tc in summary["tooling_changes"]],
        node_changes=dict(
            additions_proposed=[],
            activate_registered=[],
            relabels=[],
            replacements=[],
        ),
        edge_changes=edge_changes,
        canonical_changes=[],
        canonical_removals=[],
        operation_index=index,
        counts=dict(
            decisions=1,
            nodes_added=0,
            nodes_retired=0,
            registered_activations=0,
            canonical_row_net_change=len(csv_rows),
            rows_removed=0,
            edge_field_updates=0,
            additions=len(csv_rows),
            affected_endpoints=len(summary["affected_endpoints"]),
        ),
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=reason,
        ),
    )
    return [
        Output(ROOT / csv_path, edges_bytes),
        Output(ROOT / report_path, report),
        Output(ROOT / gup_path, _dump(gup).encode("utf-8"), artifact_schemas(ROOT, "gup", "shadowdark")),
    ]


def main():
    run_additive(project, outputs, GUP, REPORT, GID, __doc__)


def run_additive(project, outputs, GUP, REPORT, GID, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--publish", action="store_true", help="Run Builder tests and publish once")
    args = parser.parse_args()
    projection = project()
    if args.publish:
        from .cli import run_tests

        tests = run_tests(ROOT / "tooling/builder/tests")
    else:
        tests = json.loads((ROOT / REPORT).read_bytes())["test_result"]
    files = outputs(projection, tests)
    companions = [(ROOT / GUP).with_suffix(s) for s in (".pending.csv", ".blocked.csv", ".nodes.csv")]
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    if args.publish:
        preflight_create_only([f.path for f in files] + companions, GID)
        publish(ROOT, files, companions=companions, expected_inputs=projection[-1]["inputs"])
    for f in files:
        require(f.path.read_bytes() == f.content, f.path)
    require(not any(p.exists() for p in companions), "Unexpected companion")
    print(GID, digest(files[-1].content))


if __name__ == "__main__":
    main()
