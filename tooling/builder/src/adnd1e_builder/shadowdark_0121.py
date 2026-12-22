"""Build the bounded cross-book Shadowdark table-identity split migration (DEC-2026-0121).

Closes Section 1 G02/G03 (5 ambiguous table IDs -> 10 activity-specific table IDs via 25 exact
18-column compare-and-swap endpoint ID/label redirects, including post-preview L1924, with 0
additions per Option A / Q3-a and removal of all 5 retired IDs from active nodes and registry
per Q2-a). Never writes canonical data, registries, live sidecars, or evidence directories.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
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
KEY = "DEC-2026-0121"
ESC_ID = "ESC-2026-12-22T04.35.14.420Z"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
DEC_PIN = "sha256:8ddc2e61b6cec9dc8ed66d37ed6d333e3cc77385a06cdc9026684e579618796f"
ESC = SD / f"escalations/decided/{ESC_ID}.yaml"
ESC_PIN = "sha256:6e7a9928ae9effeaa462e320fdeb57c8e8fb04bfc9087af7708153ac22614ddd"
BASE = SD / "manifests/INT-20261221-002.json"
BASE_PIN = "sha256:33b25f18ed3ef5851796ab899071dac0d54cf6e2e523984a370c8fc3378704fb"
SCOPE_FILE = BOOKS / f"sd/artifacts/evidence/{ESC_ID}/scope.txt"
SCOPE_PIN = "sha256:1b0a0288cf4ce2298bdd87712b7111c2c7c8190bfff4baeaf87fd5a349ae33a0"
ANALYST_FILE = BOOKS / f"sd/artifacts/evidence/{ESC_ID}/analyst.json"
ANALYST_PIN = "sha256:4068f1cacb1f5c88d855bb026f89c8644c9991d44c71a3ffcdfa034f2e5d2f68"
IDENTITY_REDIRECTS = SD / "registries/identity_redirects.yaml"
IDENTITY_REDIRECTS_PIN = "sha256:364db81ae2b91e1dff4abdf50da9d91a14a213fd5abdafc84095f64b66f237ff"

GID = f"GUP-MIG-{KEY}-r02"
SUPERSEDES = f"GUP-MIG-{KEY}-r01"
SUPERSEDES_REASON = (
    "Remove non-deterministic temporary-staging edge_link_report.json hashes from "
    "projected_snapshots.files so dry-run reproduction matches all four published GUP files byte-for-byte."
)
GUP = BOOKS / f"sd/artifacts/gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
REPAIRS_MANIFEST = Path(f"build/reports/{GID}.repairs.json")

RETIRED_TABLES = {
    "tbl_epic_stakes": dict(
        label="Epic Stakes Table",
        kind="tbl",
        registry_csv_row=823,
        baseline_degree=3,
        baseline_core_degree=1,
        baseline_in_degree=2,
        baseline_out_degree=1,
        split_into=["tbl_gambling_epic_stakes", "tbl_pit_fight_epic_stakes"],
        incident_canonical_rows=[1125, 1571, 1631],
    ),
    "tbl_high_stakes": dict(
        label="High Stakes Table",
        kind="tbl",
        registry_csv_row=843,
        baseline_degree=3,
        baseline_core_degree=1,
        baseline_in_degree=2,
        baseline_out_degree=1,
        split_into=["tbl_gambling_high_stakes", "tbl_pit_fight_high_stakes"],
        incident_canonical_rows=[1126, 1587, 1632],
    ),
    "tbl_low_stakes": dict(
        label="Low Stakes Table",
        kind="tbl",
        registry_csv_row=855,
        baseline_degree=3,
        baseline_core_degree=1,
        baseline_in_degree=2,
        baseline_out_degree=1,
        split_into=["tbl_gambling_low_stakes", "tbl_pit_fight_low_stakes"],
        incident_canonical_rows=[1127, 1603, 1633],
    ),
    "tbl_mid_stakes": dict(
        label="Mid Stakes Table",
        kind="tbl",
        registry_csv_row=873,
        baseline_degree=3,
        baseline_core_degree=1,
        baseline_in_degree=2,
        baseline_out_degree=1,
        split_into=["tbl_gambling_mid_stakes", "tbl_pit_fight_mid_stakes"],
        incident_canonical_rows=[1128, 1614, 1634],
    ),
    "tbl_wind": dict(
        label="Wind Table",
        kind="tbl",
        registry_csv_row=1016,
        baseline_degree=13,
        baseline_core_degree=0,
        baseline_in_degree=2,
        baseline_out_degree=11,
        split_into=["tbl_desert_wind", "tbl_sea_wind"],
        incident_canonical_rows=[994, 1102, 1712, 1713, 1714, 1715, 1716, 1717, 1718, 1719, 1720, 1721, 1924],
    ),
}

NEW_TABLES = {
    "tbl_desert_wind": dict(
        label="Desert Wind Table",
        kind="tbl",
        book="CS2",
        page="32",
        section="WIND TABLE",
        passage_id="shadowdark:CS2:the-djurum:travel-in-the-sands",
        split_from="tbl_wind",
        degree=5,
        core_degree=0,
        in_degree=1,
        out_degree=4,
        why_needed=(
            "Disambiguates CS2 p. 32 Desert Wind table (Sandstorm/Driving/Gusty/Breeze/None) from CS3 "
            "Sea Wind table (G02), retiring homonymous tbl_wind per DEC-2026-0121."
        ),
    ),
    "tbl_gambling_epic_stakes": dict(
        label="Gambling Epic Stakes Table",
        kind="tbl",
        book="SD",
        page="95",
        section="EPIC STAKES TABLE",
        passage_id="shadowdark:SD:gameplay:wizards-and-thieves",
        split_from="tbl_epic_stakes",
        degree=1,
        core_degree=1,
        in_degree=1,
        out_degree=0,
        why_needed=(
            "Disambiguates SD p. 95 Wizards and Thieves Epic Stakes wager table from CS2 Pit Fighting "
            "Epic Stakes reward table (G03), retiring homonymous tbl_epic_stakes per DEC-2026-0121."
        ),
    ),
    "tbl_gambling_high_stakes": dict(
        label="Gambling High Stakes Table",
        kind="tbl",
        book="SD",
        page="95",
        section="HIGH STAKES TABLE",
        passage_id="shadowdark:SD:gameplay:wizards-and-thieves",
        split_from="tbl_high_stakes",
        degree=1,
        core_degree=1,
        in_degree=1,
        out_degree=0,
        why_needed=(
            "Disambiguates SD p. 95 Wizards and Thieves High Stakes wager table from CS2 Pit Fighting "
            "High Stakes reward table (G03), retiring homonymous tbl_high_stakes per DEC-2026-0121."
        ),
    ),
    "tbl_gambling_low_stakes": dict(
        label="Gambling Low Stakes Table",
        kind="tbl",
        book="SD",
        page="95",
        section="LOW STAKES TABLE",
        passage_id="shadowdark:SD:gameplay:wizards-and-thieves",
        split_from="tbl_low_stakes",
        degree=1,
        core_degree=1,
        in_degree=1,
        out_degree=0,
        why_needed=(
            "Disambiguates SD p. 95 Wizards and Thieves Low Stakes wager table from CS2 Pit Fighting "
            "Low Stakes reward table (G03), retiring homonymous tbl_low_stakes per DEC-2026-0121."
        ),
    ),
    "tbl_gambling_mid_stakes": dict(
        label="Gambling Mid Stakes Table",
        kind="tbl",
        book="SD",
        page="95",
        section="MID STAKES TABLE",
        passage_id="shadowdark:SD:gameplay:wizards-and-thieves",
        split_from="tbl_mid_stakes",
        degree=1,
        core_degree=1,
        in_degree=1,
        out_degree=0,
        why_needed=(
            "Disambiguates SD p. 95 Wizards and Thieves Mid Stakes wager table from CS2 Pit Fighting "
            "Mid Stakes reward table (G03), retiring homonymous tbl_mid_stakes per DEC-2026-0121."
        ),
    ),
    "tbl_pit_fight_epic_stakes": dict(
        label="Pit Fight Epic Stakes Table",
        kind="tbl",
        book="CS2",
        page="21",
        section="EPIC STAKES TABLE",
        passage_id="shadowdark:CS2:gameplay:pit-fighting:epic-stakes-table",
        split_from="tbl_epic_stakes",
        degree=2,
        core_degree=0,
        in_degree=1,
        out_degree=1,
        why_needed=(
            "Disambiguates CS2 p. 21 Pit Fighting Epic Stakes reward table from SD Wizards and Thieves "
            "Epic Stakes wager table (G03), retiring homonymous tbl_epic_stakes per DEC-2026-0121."
        ),
    ),
    "tbl_pit_fight_high_stakes": dict(
        label="Pit Fight High Stakes Table",
        kind="tbl",
        book="CS2",
        page="21",
        section="HIGH STAKES TABLE",
        passage_id="shadowdark:CS2:gameplay:pit-fighting:high-stakes-table",
        split_from="tbl_high_stakes",
        degree=2,
        core_degree=0,
        in_degree=1,
        out_degree=1,
        why_needed=(
            "Disambiguates CS2 p. 21 Pit Fighting High Stakes reward table from SD Wizards and Thieves "
            "High Stakes wager table (G03), retiring homonymous tbl_high_stakes per DEC-2026-0121."
        ),
    ),
    "tbl_pit_fight_low_stakes": dict(
        label="Pit Fight Low Stakes Table",
        kind="tbl",
        book="CS2",
        page="21",
        section="LOW STAKES TABLE",
        passage_id="shadowdark:CS2:gameplay:pit-fighting",
        split_from="tbl_low_stakes",
        degree=2,
        core_degree=0,
        in_degree=1,
        out_degree=1,
        why_needed=(
            "Disambiguates CS2 p. 21 Pit Fighting Low Stakes reward table from SD Wizards and Thieves "
            "Low Stakes wager table (G03), retiring homonymous tbl_low_stakes per DEC-2026-0121."
        ),
    ),
    "tbl_pit_fight_mid_stakes": dict(
        label="Pit Fight Mid Stakes Table",
        kind="tbl",
        book="CS2",
        page="21",
        section="MID STAKES TABLE",
        passage_id="shadowdark:CS2:gameplay:pit-fighting:mid-stakes-table",
        split_from="tbl_mid_stakes",
        degree=2,
        core_degree=0,
        in_degree=1,
        out_degree=1,
        why_needed=(
            "Disambiguates CS2 p. 21 Pit Fighting Mid Stakes reward table from SD Wizards and Thieves "
            "Mid Stakes wager table (G03), retiring homonymous tbl_mid_stakes per DEC-2026-0121."
        ),
    ),
    "tbl_sea_wind": dict(
        label="Sea Wind Table",
        kind="tbl",
        book="CS3",
        page="38",
        section="WIND TABLE",
        passage_id="shadowdark:CS3:the-isles-of-andrik:seasons-and-sea-travel:wind-table",
        split_from="tbl_wind",
        degree=8,
        core_degree=0,
        in_degree=1,
        out_degree=7,
        why_needed=(
            "Disambiguates CS3 p. 38 Sea Wind table (Tempest/Driving/Gusty/Breeze/None) from CS2 "
            "Desert Wind table (G02), retiring homonymous tbl_wind per DEC-2026-0121."
        ),
    ),
}

# Bind each of the 25 exact compare-and-swap redirects to its Analyst finding, verbatim text anchor,
# and isolated removal/revert impact check. Exact before/after 18-column rows and IDs are verified
# verbatim against both DEC-2026-0121.yaml and ESC-2026-12-22T04.35.14.420Z.yaml.
REDIRECT_BINDINGS = {
    994: dict(
        item="G02",
        finding_id="a_swt_sea_travel_wind_resolution",
        remove_node="tbl_sea_wind",
        affected_node="rule_sea_travel",
        impact="Re-evaluate daily sea-travel wind resolution using CS3 Sea Wind Table (isolated from CS2 Desert Wind).",
        verbatim=("### wind table", "tempest"),
    ),
    1102: dict(
        item="G02",
        finding_id="a_ts_daily_wind_roll_redirect",
        remove_node="tbl_desert_wind",
        affected_node="rule_travel_in_the_sands",
        impact="Re-evaluate daily desert wind resolution in The Djurum using CS2 Desert Wind Table (isolated from CS3 Sea Wind).",
        verbatim=("roll once each day for wind and temperature conditions", "sandstorm"),
    ),
    1125: dict(
        item="G03",
        finding_id="a_wt_epic_stakes_table_redirect",
        remove_node="tbl_gambling_epic_stakes",
        affected_node="rule_wizards_and_thieves",
        impact="Re-evaluate Wizards and Thieves Epic Stakes selection using SD Gambling Epic Stakes Table (isolated from CS2 Pit Fight Carousing bonuses).",
        verbatim=("### epic stakes table", "played for..."),
    ),
    1126: dict(
        item="G03",
        finding_id="a_wt_high_stakes_table_redirect",
        remove_node="tbl_gambling_high_stakes",
        affected_node="rule_wizards_and_thieves",
        impact="Re-evaluate Wizards and Thieves High Stakes selection using SD Gambling High Stakes Table (isolated from CS2 Pit Fight Carousing bonuses).",
        verbatim=("### high stakes table", "played for..."),
    ),
    1127: dict(
        item="G03",
        finding_id="a_wt_low_stakes_table_redirect",
        remove_node="tbl_gambling_low_stakes",
        affected_node="rule_wizards_and_thieves",
        impact="Re-evaluate Wizards and Thieves Low Stakes selection using SD Gambling Low Stakes Table (isolated from CS2 Pit Fight Carousing bonuses).",
        verbatim=("### low stakes table", "played for..."),
    ),
    1128: dict(
        item="G03",
        finding_id="a_wt_mid_stakes_table_redirect",
        remove_node="tbl_gambling_mid_stakes",
        affected_node="rule_wizards_and_thieves",
        impact="Re-evaluate Wizards and Thieves Mid Stakes selection using SD Gambling Mid Stakes Table (isolated from CS2 Pit Fight Carousing bonuses).",
        verbatim=("### mid stakes table", "played for..."),
    ),
    1571: dict(
        item="G03",
        finding_id="a_pfe_carouse_bonus",
        remove_node="tbl_pit_fight_epic_stakes",
        affected_node="rule_carousing",
        impact="Re-evaluate Pit Fight Epic Stakes +5 carouse bonus when won (isolated from SD Gambling Epic Stakes).",
        verbatim=("+5 on next carouse roll",),
    ),
    1587: dict(
        item="G03",
        finding_id="a_pfh_carouse_bonus",
        remove_node="tbl_pit_fight_high_stakes",
        affected_node="rule_carousing",
        impact="Re-evaluate Pit Fight High Stakes +4 carouse bonus when won (isolated from SD Gambling High Stakes).",
        verbatim=("+4 on next carouse roll",),
    ),
    1603: dict(
        item="G03",
        finding_id="a_pf_low_stakes_carouse_bonus",
        remove_node="tbl_pit_fight_low_stakes",
        affected_node="rule_carousing",
        impact="Re-evaluate Pit Fight Low Stakes +2 carouse bonus when won (isolated from SD Gambling Low Stakes).",
        verbatim=("+2 on next carouse roll",),
    ),
    1614: dict(
        item="G03",
        finding_id="a_pfm_carouse_bonus",
        remove_node="tbl_pit_fight_mid_stakes",
        affected_node="rule_carousing",
        impact="Re-evaluate Pit Fight Mid Stakes +3 carouse bonus when won (isolated from SD Gambling Mid Stakes).",
        verbatim=("+3 on next carouse roll",),
    ),
    1631: dict(
        item="G03",
        finding_id="a_pfe_stakes_routing_redirect",
        remove_node="tbl_pit_fight_epic_stakes",
        affected_node="tbl_pit_fight_stakes",
        impact="Re-evaluate Pit Fight Stakes routing into CS2 Pit Fight Epic Stakes Table for epic-stakes bout rewards.",
        verbatim=("### epic stakes table", "bout is for..."),
    ),
    1632: dict(
        item="G03",
        finding_id="a_pfh_stakes_routing_redirect",
        remove_node="tbl_pit_fight_high_stakes",
        affected_node="tbl_pit_fight_stakes",
        impact="Re-evaluate Pit Fight Stakes routing into CS2 Pit Fight High Stakes Table for high-stakes bout rewards.",
        verbatim=("### high stakes table", "bout is for..."),
    ),
    1633: dict(
        item="G03",
        finding_id="a_pf_stakes_table_low_tier_route",
        remove_node="tbl_pit_fight_low_stakes",
        affected_node="tbl_pit_fight_stakes",
        impact="Re-evaluate Pit Fight Stakes routing into CS2 Pit Fight Low Stakes Table for low-stakes bout rewards.",
        verbatim=("### low stakes table", "bout is for..."),
    ),
    1634: dict(
        item="G03",
        finding_id="a_pfm_stakes_routing_redirect",
        remove_node="tbl_pit_fight_mid_stakes",
        affected_node="tbl_pit_fight_stakes",
        impact="Re-evaluate Pit Fight Stakes routing into CS2 Pit Fight Mid Stakes Table for mid-stakes bout rewards.",
        verbatim=("### mid stakes table", "bout is for..."),
    ),
    1712: dict(
        item="G02",
        finding_id="a_ts_wind_sandstorm_no_visibility",
        remove_node="tbl_desert_wind",
        affected_node="rule_distance",
        impact="Re-evaluate Desert Wind Sandstorm zero-visibility constraint on Distance (isolated from CS3 Sea Travel).",
        verbatim=("**sandstorm.**", "no visibility"),
    ),
    1713: dict(
        item="G02",
        finding_id="a_ts_wind_driving_speed_halved",
        remove_node="tbl_desert_wind",
        affected_node="ex_movement",
        impact="Re-evaluate Desert Wind Driving travel speed halving on Movement (isolated from CS3 Sea Travel).",
        verbatim=("**driving.**", "travel speed is halved"),
    ),
    1714: dict(
        item="G02",
        finding_id="a_sw_tempest_boat_sinking_hazard",
        remove_node="tbl_sea_wind",
        affected_node="rule_boats",
        impact="Re-evaluate Sea Wind Tempest daily 1:6 boat sinking hazard on Boats (isolated from CS2 Desert Travel).",
        verbatim=("**tempest.**", "1:6 chance of sinking"),
    ),
    1715: dict(
        item="G02",
        finding_id="a_sw_gusty_boat_speed_bonus",
        remove_node="tbl_sea_wind",
        affected_node="rule_boats",
        impact="Re-evaluate Sea Wind Gusty +1 hex boat travel speed bonus on Boats (isolated from CS2 Desert Travel).",
        verbatim=("**gusty.**", "+1 hex of travel"),
    ),
    1716: dict(
        item="G02",
        finding_id="a_sw_driving_boat_speed_reduction",
        remove_node="tbl_sea_wind",
        affected_node="rule_boats",
        impact="Re-evaluate Sea Wind Driving difficult-terrain boat speed halving on Boats (isolated from CS2 Desert Travel).",
        verbatim=("**driving.**", "difficult terrain for boats"),
    ),
    1717: dict(
        item="G02",
        finding_id="a_sw_none_boats_without_oars_restriction",
        remove_node="tbl_sea_wind",
        affected_node="rule_boats",
        impact="Re-evaluate Sea Wind None calm-wind oarless boat movement restriction on Boats (isolated from CS2 Desert Travel).",
        verbatim=("**none.**", "boats without oars"),
    ),
    1718: dict(
        item="G02",
        finding_id="a_sw_tempest_boat_drift",
        remove_node="tbl_sea_wind",
        affected_node="rule_boats",
        impact="Re-evaluate Sea Wind Tempest uncontrolled daily 1d4-hex random boat drift on Boats (isolated from CS2 Desert Travel).",
        verbatim=("**tempest.**", "blown 1d4 hexes in a random direction"),
    ),
    1719: dict(
        item="G02",
        finding_id="a_ts_wind_driving_navigation_harder",
        remove_node="tbl_desert_wind",
        affected_node="rule_navigation",
        impact="Re-evaluate Desert Wind Driving navigation difficulty increase on Navigation (isolated from CS3 Sea Travel).",
        verbatim=("**driving.**", "navigation checks are one step harder than normal"),
    ),
    1720: dict(
        item="G02",
        finding_id="a_sw_driving_navigation_harder",
        remove_node="tbl_sea_wind",
        affected_node="rule_navigation",
        impact="Re-evaluate Sea Wind Driving navigation difficulty increase on Navigation (isolated from CS2 Desert Travel).",
        verbatim=("**driving.**", "navigation checks are one step harder than normal"),
    ),
    1721: dict(
        item="G02",
        finding_id="a_ts_wind_sandstorm_travel_impossible",
        remove_node="tbl_desert_wind",
        affected_node="rule_overland_travel",
        impact="Re-evaluate Desert Wind Sandstorm travel prohibition on Overland Travel (isolated from CS3 Sea Travel).",
        verbatim=("**sandstorm.**", "travel is impossible"),
    ),
    1924: dict(
        item="G02",
        finding_id="a_sw_tempest_triggers_sinking",
        remove_node="tbl_sea_wind",
        affected_node="rule_sinking",
        impact=(
            "Carry forward DEC-2026-0119 M12 Tempest sinking dependency under new ID "
            "762e48255b2696644a0f7ec98c6369f3d5269d7fe8727c03a8108c67564d4f11: re-evaluate "
            "Sea Wind Tempest sinking hazard triggering the Sinking procedure."
        ),
        verbatim=("**tempest.**", "1:6 chance of sinking"),
    ),
}

# 16 untouched baseline represented findings inside the 8-passage scope.
RETAINED_SCOPED_FINDINGS = [
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_downtime_gate", 814),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_venue_table_resolution", 962),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_stakes_table_resolution", 960),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_apl_stakes_modifier", 265),
    ("shadowdark:CS2:gameplay:pit-fighting", "a_pf_twist_table_resolution", 961),
    ("shadowdark:CS2:the-djurum:travel-in-the-sands", "a_ts_desert_overland_travel_context", 1100),
    ("shadowdark:CS2:the-djurum:travel-in-the-sands", "a_ts_daily_temperature_roll", 1101),
    ("shadowdark:CS2:the-djurum:travel-in-the-sands", "a_ts_day_encounter_interval", 1099),
    ("shadowdark:CS2:the-djurum:travel-in-the-sands", "a_ts_night_encounter_interval", 1098),
    ("shadowdark:CS2:the-djurum:travel-in-the-sands", "a_ts_night_visibility_reduction", 1097),
    ("shadowdark:CS2:the-djurum:travel-in-the-sands", "a_ts_hot_pc_extra_ration", 1690),
    ("shadowdark:CS2:the-djurum:travel-in-the-sands", "a_ts_hot_pushed_mount_extra_ration", 1692),
    ("shadowdark:CS2:the-djurum:travel-in-the-sands", "a_ts_inferno_hourly_damage", 1691),
    ("shadowdark:SD:gameplay:wizards-and-thieves", "a_wt_alternative_to_stat_checks", 1123),
    ("shadowdark:SD:gameplay:wizards-and-thieves", "a_wt_pot_coin_consumption", 1124),
    ("shadowdark:SD:gameplay:wizards-and-thieves", "a_wt_coin_elimination_constraint", 364),
]

DEFERRED_REWARD_IDS = frozenset({
    "a_pf_low_stakes_treasure_0_3_gap",
    "a_pfm_treasure_4_6_gap",
    "a_pfh_treasure_7_9_gap",
    "a_pfe_treasure_10_plus_gap",
    "a_pfe_djinni_wish_gap",
})

CROSS_PASSAGE_MENTION_IDS = frozenset({
    "a_pf_stakes_table_mid_tier_route",
    "a_pf_stakes_table_high_tier_route",
    "a_pf_stakes_table_epic_tier_route",
})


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
    """Unweighted plain two-hop join via any tbl_* node within enabled books (no homonym filter)."""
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
    if fid in DEFERRED_REWARD_IDS:
        return "out_of_scope"
    if fid in CROSS_PASSAGE_MENTION_IDS:
        return "mention_only"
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
    require(len(doc["evidence"]) == 30, f"Expected 30 Decision evidence pins, found {len(doc['evidence'])}")
    require(len(esc["evidence"]) == 29, f"Expected 29 Escalation evidence pins, found {len(esc['evidence'])}")
    pins.update({e["path"]: e["checksum"] for e in doc["evidence"]})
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
        Path("tooling/tests/test_shadowdark_remediation.py"),
    ):
        pins[str(p)] = digest((ROOT / p).read_bytes())
    verify_inputs(ROOT, pins)
    require(yaml.safe_load((ROOT / SD / "ruleset.yaml").read_bytes())["constitution_version"] == "1.9", "Wrong version")

    # Live baseline INT-20261221-002 retrieval must remain 100% passing before cutover.
    _, live_evidence = retrieval.verified_snapshot()
    require(len(live_evidence) == 45, f"Expected 45 live evidence records, found {len(live_evidence)}")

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

    # Verify scope.txt (8 passages, 156 nonblank lines, 66 baseline candidates) and sealed analyst.json (88 findings).
    scope_ids = [line.strip() for line in (ROOT / SCOPE_FILE).read_text(encoding="utf-8").splitlines() if line.strip()]
    require(len(scope_ids) == 8 and len(set(scope_ids)) == 8, "Scope file drift")

    blind_report, _ = ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)
    base_audit, _ = ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=False)
    mc_orig = doc["mechanical_coverage"]["original"]
    require(base_audit["passages"] == mc_orig["scoped_passages"] == 8, "Baseline scoped passages drift")
    require(base_audit["nonblank_lines"] == mc_orig["nonblank_lines"] == 156, "Baseline nonblank lines drift")
    require(base_audit["candidate_lines"] == mc_orig["candidate_lines"] == 66, "Baseline candidate lines drift")
    require(
        base_audit["source_snapshot"] == blind_report["source_snapshot"] == mc_orig["source_snapshot"],
        "Source snapshot drift",
    )
    require(base_audit["snapshot"] == mc_orig["audit_snapshot"], "Baseline audit_snapshot drift")
    require(not base_audit["citation_failures"], f"Baseline citation failures: {base_audit['citation_failures']}")

    analyst_inv = json.loads((ROOT / ANALYST_FILE).read_bytes())
    require(analyst_inv["role"] == "analyst" and ma.nonblank(analyst_inv["actor"]), "Invalid Analyst inventory")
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
    require(len(analyst_findings) == mc_orig["findings_count"] == 88, f"Expected 88 Analyst findings, found {len(analyst_findings)}")

    # Verify the 5 deferred reward findings declared in DEC-2026-0121 match analyst.json.
    dec_deferred = doc["deferred_reward_findings"]
    require({d["analyst_finding_id"] for d in dec_deferred} == DEFERRED_REWARD_IDS, "Deferred reward findings mismatch")
    for d in dec_deferred:
        fid = d["analyst_finding_id"]
        pid, entry = analyst_findings[fid]
        require(pid == d["passage_id"] and d["line"] in entry["lines"], f"Deferred finding locator mismatch: {fid}")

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


def plan(doc, esc, graph, registry, passages_by_id, analyst_findings, live_evidence):
    labels = graph.node_labels()
    original = set(labels)
    registered = {r.values["id"]: r.values for r in registry.rows}
    reg_row_num = {r.values["id"]: idx for idx, r in enumerate(registry.rows, 2)}

    require(len(graph.edges) == 1945, f"Expected 1945 baseline edges, found {len(graph.edges)}")
    require(len(graph.nodes) == 757, f"Expected 757 baseline nodes, found {len(graph.nodes)}")
    require(len(registry.rows) == 1051, f"Expected 1051 baseline registry rows, found {len(registry.rows)}")
    require(sum(n["id"].startswith("tbl_") for n in graph.nodes) == 229, "Expected 229 baseline active tables")
    require(sum(r.values["id"].startswith("tbl_") for r in registry.rows) == 247, "Expected 247 baseline registered tables")

    # Verify the 5 retired ambiguous table IDs exist in baseline canonical nodes and registry.
    require(
        sorted(doc["canonical_migration"]["retired_ids"]) == sorted(RETIRED_TABLES),
        "Decision retired_ids mismatch",
    )
    require(set(RETIRED_TABLES) == set(retrieval.RETIRED_TABLE_IDS), "Retired table set mismatch with retrieval")
    nodes_by_id = {n["id"]: n for n in graph.nodes}
    for rid, spec in RETIRED_TABLES.items():
        require(rid in nodes_by_id and rid in registered, f"Retired table missing from baseline: {rid}")
        cur_node = nodes_by_id[rid]
        cur_reg = registered[rid]
        require(
            cur_node["label"] == cur_reg["label"] == spec["label"]
            and cur_node["kind"] == cur_reg["kind"] == spec["kind"] == "tbl"
            and int(cur_node["degree"]) == int(cur_reg["degree"]) == spec["baseline_degree"]
            and int(cur_node["core_degree"]) == spec["baseline_core_degree"]
            and int(cur_node["in_degree"]) == spec["baseline_in_degree"]
            and int(cur_node["out_degree"]) == spec["baseline_out_degree"]
            and reg_row_num[rid] == spec["registry_csv_row"],
            f"Baseline state drifted for retired table {rid}: node={cur_node} reg={cur_reg} row={reg_row_num[rid]}",
        )
        observed_incident = [
            i + 2 for i, e in enumerate(graph.edges) if rid in (e["source_id"], e["target_id"])
        ]
        require(
            observed_incident == spec["incident_canonical_rows"],
            f"Incident canonical rows drifted for {rid}: {observed_incident} != {spec['incident_canonical_rows']}",
        )

    # Verify the 10 new ordinary table registrations are absent from baseline nodes and registry.
    require(
        sorted(n["id"] for n in doc["canonical_migration"]["new_registrations"]) == sorted(NEW_TABLES),
        "Decision new_registrations mismatch",
    )
    require(set(NEW_TABLES) == set(retrieval.SPLIT_TABLE_IDS), "Split table set mismatch with retrieval")
    require(not (set(NEW_TABLES) & (original | set(registered))), "New table registration collision")
    for entry in doc["canonical_migration"]["new_registrations"]:
        nid = entry["id"]
        spec = NEW_TABLES[nid]
        require(
            entry["label"] == spec["label"]
            and entry["kind"] == spec["kind"] == "tbl"
            and entry["book"] == spec["book"]
            and entry["split_from"] == spec["split_from"]
            and int(entry["degree"]) == spec["degree"]
            and retrieval.SPLIT_TABLE_BOOKS[nid] == {spec["book"]},
            f"Decision new_registration metadata mismatch for {nid}",
        )

    # Verify Option A / Q3-a (0 additions, 25 redirects, 50 fields).
    mig_scope = doc["migration_scope"]
    require(
        mig_scope["row_count"] == 25
        and mig_scope["field_count"] == 50
        and mig_scope["identity_changes"] == 25
        and mig_scope["additions"] == 0,
        f"Unexpected migration_scope: {mig_scope}",
    )

    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    baseline_aids = {aid(e): i + 2 for i, e in enumerate(graph.edges)}
    require(len(baseline_aids) == len(graph.edges) == 1945, "Baseline assertion IDs not unique")
    shared_evidence_aids = {r["assertion_id"] for r in live_evidence}

    # Cross-check Decision repairs against Escalation redirects and live canonical edges.
    dec_repairs = doc["canonical_migration"]["repairs"]
    esc_redirects = {r["canonical_row"]: r for r in esc["local_graph_neighborhood"]["in_place_table_id_redirects"]}
    require(len(dec_repairs) == 25 and len(esc_redirects) == 25, f"Expected 25 redirects, found {len(dec_repairs)}")
    require(
        sum(len(s["incident_canonical_rows"]) for s in RETIRED_TABLES.values()) == 25,
        "Retired incident row total mismatch",
    )

    redirect_records = []
    csv_rows = []
    seen_lines = set()
    by_book = {"SD": 0, "CS1": 0, "CS2": 0, "CS3": 0}
    for csv_row_num, rep in enumerate(dec_repairs, 1):
        line_no = int(rep["canonical_row"])
        require(line_no in REDIRECT_BINDINGS and line_no not in seen_lines, f"Unexpected redirect row L{line_no}")
        seen_lines.add(line_no)
        bind = REDIRECT_BINDINGS[line_no]
        esc_r = esc_redirects[line_no]
        require(esc_r["item"] == bind["item"], f"Item mismatch on L{line_no}")
        require(esc_r["analyst_finding_id"] == bind["finding_id"], f"Finding mismatch on L{line_no}")
        require(esc_r["passage_id"] == rep["passage_id"], f"Passage mismatch on L{line_no}")

        idx = line_no - 2
        current = dict(graph.edges[idx])
        before = dict(rep["before"])
        after = dict(rep["after"])
        require(current == before == esc_r["before"], f"Baseline L{line_no} drifted from Decision before-image")
        require(after == esc_r["after"], f"Decision/Escalation after-image mismatch on L{line_no}")
        require(set(before) == set(after) == set(current), f"Column mismatch on L{line_no}")

        # Exactly 2 fields changed: one paired endpoint ID + label, retiring a retired table for its book's split table.
        delta = {k: (before[k], after[k]) for k in before if before[k] != after[k]}
        require(
            set(delta) in ({"source_id", "source_label"}, {"target_id", "target_label"}),
            f"L{line_no} must change exactly one paired endpoint ID and label: {sorted(delta)}",
        )
        id_col = "source_id" if "source_id" in delta else "target_id"
        lbl_col = "source_label" if id_col == "source_id" else "target_label"
        old_ep, new_ep = delta[id_col]
        old_lbl, new_lbl = delta[lbl_col]
        require(old_ep in RETIRED_TABLES and old_lbl == RETIRED_TABLES[old_ep]["label"], f"Bad retired endpoint on L{line_no}")
        require(new_ep in NEW_TABLES and new_lbl == NEW_TABLES[new_ep]["label"], f"Bad split endpoint on L{line_no}")
        require(
            NEW_TABLES[new_ep]["split_from"] == old_ep
            and NEW_TABLES[new_ep]["book"] == after["book"] == before["book"]
            and new_ep in RETIRED_TABLES[old_ep]["split_into"],
            f"Cross-activity or wrong-book split on L{line_no}: {old_ep} -> {new_ep} in {after['book']}",
        )
        require(
            {bind["remove_node"], bind["affected_node"]} == {after["source_id"], after["target_id"]},
            f"Removal endpoints mismatch on L{line_no}",
        )

        old_id = aid(before)
        new_id = aid(after)
        require(old_id == rep["old_assertion_id"] == esc_r["old_assertion_id"], f"old_assertion_id mismatch on L{line_no}")
        require(new_id == rep["new_assertion_id"] == esc_r["new_assertion_id"], f"new_assertion_id mismatch on L{line_no}")
        require(old_id != new_id, f"L{line_no} did not change assertion identity")
        require(old_id not in shared_evidence_aids, f"Retired assertion {old_id} appears in shared evidence")
        require(new_id not in baseline_aids, f"Disambiguated assertion {new_id} already exists in baseline")

        # Verify L1924 post-preview Tempest sinking row explicitly.
        if line_no == 1924:
            require(
                before["source_id"] == "tbl_wind"
                and after["source_id"] == "tbl_sea_wind"
                and after["edge_type"] == "TRIGGERS"
                and after["target_id"] == "rule_sinking"
                and new_id == "762e48255b2696644a0f7ec98c6369f3d5269d7fe8727c03a8108c67564d4f11",
                "Post-preview L1924 Tempest sinking redirect drift",
            )

        if after["edge_type"] in vocab.derived_polarity:
            require(
                after["polarity"] == vocab.derived_polarity[after["edge_type"]] and after["polarity_basis"] == "derived",
                f"L{line_no} derived polarity mismatch",
            )
        else:
            require(
                after["edge_type"] in vocab.authored_types and after["polarity_basis"] == "read",
                f"L{line_no} authored polarity mismatch",
            )

        pid = rep["passage_id"]
        require(
            bind["finding_id"] in analyst_findings and analyst_findings[bind["finding_id"]][0] == pid,
            f"Analyst finding mismatch on L{line_no}",
        )
        passage = passages_by_id[pid]
        _verify_heading_and_loc(passage, after["book"], after["page"], after["section"], after["status"])
        low = passage["text"].lower()
        for needle in bind["verbatim"]:
            require(needle in low, f"Verbatim text {needle!r} missing in {pid} for L{line_no}")

        by_book[after["book"]] += 1
        csv_rows.append(after)
        redirect_records.append(
            dict(
                item=bind["item"],
                csv_row=csv_row_num,
                canonical_row=line_no,
                canonical_index=idx,
                source_passage_id=pid,
                analyst_finding=bind["finding_id"],
                in_dec15_preview=bool(esc_r["in_dec15_preview"]),
                retired_table_id=old_ep,
                new_table_id=new_ep,
                old_assertion_id=old_id,
                new_assertion_id=new_id,
                fields_changed=sorted(delta),
                changes={k: {"from": v[0], "to": v[1]} for k, v in sorted(delta.items())},
                op_changes={k: {"canonical": v[0], "patch": v[1]} for k, v in sorted(delta.items())},
                before=before,
                after=after,
                remove_node=bind["remove_node"],
                affected_node=bind["affected_node"],
                impact=bind["impact"],
            )
        )

    require(len(redirect_records) == 25 and len(csv_rows) == 25, "Expected 25 validated redirects")
    require(by_book == {"SD": 4, "CS1": 0, "CS2": 13, "CS3": 8}, f"Redirect book counts drifted: {by_book}")

    # Verify projected edges have 1,945 unique assertions and zero retired IDs.
    projected_edges = [dict(e) for e in graph.edges]
    for rec in redirect_records:
        projected_edges[rec["canonical_index"]] = dict(rec["after"])
    projected_aids = [aid(e) for e in projected_edges]
    require(len(projected_aids) == len(set(projected_aids)) == 1945, "Projected assertion ID collision")
    proj_endpoints = {e[k] for e in projected_edges for k in ("source_id", "target_id")}
    require(proj_endpoints.isdisjoint(RETIRED_TABLES), "Retired table ID still present in projected edges")
    require(set(NEW_TABLES) <= proj_endpoints, "Missing new split table ID in projected edges")

    # Verify operation_index classifies all 25 CSV rows cleanly as updates (0 additions, 0 pending_additions).
    index = dict(additions=[], pending_additions=[], updates=[])
    for rec in redirect_records:
        index["updates"].append(
            dict(
                csv_row=rec["csv_row"],
                canonical_row=rec["canonical_row"],
                ref=rec["old_assertion_id"],
                successor_ref=rec["new_assertion_id"],
                changes=rec["op_changes"],
            )
        )
    require(
        len(index["updates"]) == 25 and not index["additions"] and not index["pending_additions"],
        "Unexpected operation_index counts",
    )
    ops = read_operations({"operation_index": index}, {}, len(csv_rows))
    require(
        ops.added_rows == [] and [u.csv_row for u in ops.updates] == list(range(1, 26)),
        "Operation index classification mismatch",
    )
    return redirect_records, csv_rows, index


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
    redirect_records, csv_rows, index = plan(
        doc, esc, graph, registry, passages_by_id, analyst_findings, live_evidence
    )

    baseline_edges = [dict(e) for e in graph.edges]
    baseline_ids = [aid(e) for e in baseline_edges]
    old_nodes = {n["id"]: dict(n) for n in graph.nodes}
    old_reg = {r.values["id"]: dict(r.values) for r in registry.rows}

    # Remove the 5 retired ambiguous table rows from registry per Q2-a and register the 10 new split tables.
    registry.rows = [r for r in registry.rows if r.values["id"] not in RETIRED_TABLES]
    for nid in sorted(NEW_TABLES):
        spec = NEW_TABLES[nid]
        registry.add(dict(id=nid, label=spec["label"], kind=spec["kind"], degree="0", roles="", subtype=""))
    require(len(registry.rows) == 1056, f"Expected 1056 projected registry rows, found {len(registry.rows)}")
    require(registry.ids.isdisjoint(RETIRED_TABLES), "Retired table ID still in projected registry")
    require(set(NEW_TABLES) <= registry.ids, "Missing new split table in projected registry")

    meta = {r.values["id"]: r.values for r in registry.rows}
    for nid, node in old_nodes.items():
        if nid not in RETIRED_TABLES:
            meta[nid] = node

    # Apply all 25 compare-and-swap table-ID redirects in place.
    repaired_indices = {rec["canonical_index"] for rec in redirect_records}
    for rec in redirect_records:
        graph.edges[rec["canonical_index"]] = dict(rec["after"])
    # Verify all 1,920 untouched rows remain byte-equivalent in exact relative order.
    untouched_before = [e for i, e in enumerate(baseline_edges) if i not in repaired_indices]
    untouched_after = [e for i, e in enumerate(graph.edges) if i not in repaired_indices]
    require(len(untouched_before) == 1920 and untouched_before == untouched_after, "Untouched canonical rows drifted")

    projected_ids = [aid(e) for e in graph.edges]
    retired_aids = {rec["old_assertion_id"] for rec in redirect_records}
    new_aids = {rec["new_assertion_id"] for rec in redirect_records}
    before_after_id_map = {rec["old_assertion_id"]: rec["new_assertion_id"] for rec in redirect_records}
    require(len(projected_ids) == len(set(projected_ids)) == 1945, "Projected assertion count mismatch")
    require(retired_aids.isdisjoint(projected_ids), "Retired assertion ID still active")
    require(new_aids <= set(projected_ids), "Missing new disambiguated assertion ID")
    require(len(set(baseline_ids) & set(projected_ids)) == 1920, "Preserved assertion count mismatch")

    # Rebuild canonical nodes (757 - 5 + 10 = 762; 234 active tables; 252 registered tables).
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in meta.items()},
        {i: r["kind"] for i, r in meta.items()},
        {},
        tier2_enabled=False,
    )
    nodes = {n["id"]: dict(n, subtype=meta[n["id"]]["subtype"]) for n in rebuilt}
    expected_node_ids = (old_nodes.keys() - RETIRED_TABLES.keys()) | NEW_TABLES.keys()
    require(nodes.keys() == expected_node_ids and len(nodes) == 762, f"Unexpected projected node count: {len(nodes)}")
    require(nodes.keys().isdisjoint(RETIRED_TABLES), "Retired table ID still in canonical nodes")
    retained_order = [i for i in old_nodes if i not in RETIRED_TABLES]
    graph.nodes = [nodes[i] for i in retained_order + sorted(NEW_TABLES)]

    # Verify all 752 retained canonical nodes are 100% unchanged and all 10 new tables have exact degrees.
    for nid in retained_order:
        require(nodes[nid] == old_nodes[nid], f"Retained canonical node unexpectedly changed: {nid}")
    for nid, spec in NEW_TABLES.items():
        cur = nodes[nid]
        require(
            cur["label"] == spec["label"]
            and cur["kind"] == spec["kind"] == "tbl"
            and cur["subtype"] == ""
            and int(cur["degree"]) == spec["degree"]
            and int(cur["core_degree"]) == spec["core_degree"]
            and int(cur["in_degree"]) == spec["in_degree"]
            and int(cur["out_degree"]) == spec["out_degree"],
            f"Projected degree/metadata mismatch on {nid}: {cur}",
        )
    active_tables = sum(n["id"].startswith("tbl_") for n in graph.nodes)
    registered_tables = sum(r.values["id"].startswith("tbl_") for r in registry.rows)
    require(active_tables == 234 and registered_tables == 252, f"Table counts drifted: active={active_tables}, reg={registered_tables}")

    # Sync degrees on the 10 new registry rows; confirm all 1,046 retained registry rows are untouched.
    for r in registry.rows:
        nid = r.values["id"]
        if nid in NEW_TABLES:
            r.values["degree"] = nodes[nid]["degree"]
        else:
            require(r.values == old_reg[nid], f"Retained registry row changed: {nid}")
    # Preserve the 2 pre-existing registry gaps unchanged.
    require(set(nodes) - registry.ids == {"item_weapon", "spell_control_water"}, "Pre-existing registry gaps drifted")

    # Validate post-split state via retrieval.validate_table_split_state.
    require(
        retrieval.validate_table_split_state(graph.edges, nodes.keys(), require_post_split=True) == "post_split",
        "Projected graph failed post-split state validation",
    )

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

    # Isolated projection stage: save projected graph/registry, rebuild 4 link sets & 45-record evidence
    # with exact retrieval._snapshot(include_shared_duration=True) parity, verify retrieval.verified_snapshot
    # & RulesRetrievalEngine against the staged post-split repo, and run mechanical_audit.scan.
    links_list = []
    links_by_aid = {}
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
            # Symlink incoming packets so retrieval._snapshot replays sources against the staged repo.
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
            links_by_aid.update({lnk["assertion_id"]: lnk["passage_id"] for lnk in linked})

        # Compute projected assertion_evidence.jsonl directly via retrieval._snapshot(include_shared_duration=True)
        # so projected mechanical_audit snapshot matches Reviewer and Integrator byte-for-byte.
        ev_path = stage_root / SD / "cross-book/assertion_evidence.jsonl"
        ev_path.parent.mkdir(parents=True, exist_ok=True)
        with (
            patch.object(retrieval, "ROOT", stage_root),
            patch.object(retrieval, "RULESET", stage_root / SD),
            patch.object(retrieval, "EVIDENCE", ev_path),
        ):
            snap_edges, evidence = retrieval._snapshot(include_shared_duration=True, require_post_split=True)
            require(snap_edges == graph.edges, "Staged snapshot edge drift")
            ev_text = retrieval._serialize(evidence)
            ev_path.write_text(ev_text, encoding="utf-8")
            # Confirm retrieval.verified_snapshot passes end-to-end on the staged post-split projection.
            ver_edges, ver_evidence = retrieval.verified_snapshot(
                ev_path, include_shared_duration=True, require_post_split=True
            )
            require(ver_edges == graph.edges and ver_evidence == evidence, "Staged verified_snapshot mismatch")

            # Verify full 15-combination path multiset equivalence across plain 2-hop joins,
            # retrieval.table_paths(), RulesRetrievalEngine.query_shadowdark_table_paths(),
            # and translated pre-split guarded retrieval.table_paths()!
            engine = RulesRetrievalEngine(str(stage_paths.graph_json))
            starts = ("rule_sea_travel", "rule_travel_in_the_sands", "rule_wizards_and_thieves", "tbl_pit_fight_stakes")
            combo_count = 0
            for size in range(1, len(retrieval.BOOKS) + 1):
                for combo in itertools.combinations(retrieval.BOOKS, size):
                    combo_count += 1
                    for start in starts:
                        pre_translated = Counter(
                            (before_after_id_map.get(aid(a), aid(a)), before_after_id_map.get(aid(b), aid(b)))
                            for a, b in retrieval.table_paths(baseline_edges, start, combo, historical_pre_split=True)
                        )
                        plain_post = Counter(
                            (aid(a), aid(b)) for a, b in plain_two_hop_table_paths(graph.edges, start, combo)
                        )
                        api_post = Counter(
                            (aid(a), aid(b))
                            for a, b in retrieval.table_paths(graph.edges, start, combo, historical_pre_split=False)
                        )
                        with patch.object(retrieval, "has_integrated_shared_duration", return_value=True):
                            eng_res = engine.query_shadowdark_table_paths(start, list(combo))
                        require(not eng_res["unavailable_evidence"], f"Engine failed on {start}/{combo}: {eng_res}")
                        eng_post = Counter((aid(a), aid(b)) for a, b in eng_res["paths"])
                        require(
                            pre_translated == plain_post == api_post == eng_post,
                            f"Path multiset mismatch for {start} in {combo}",
                        )
            require(combo_count == 15, f"Expected 15 nonempty book combinations, checked {combo_count}")

            # Verify unqualified retired table lookups fail closed on the staged post-split engine.
            for rid in sorted(RETIRED_TABLES):
                with patch.object(retrieval, "has_integrated_shared_duration", return_value=True):
                    rej = engine.query_shadowdark_table_paths(rid, list(retrieval.BOOKS))
                require(rej["unavailable_evidence"], f"Retired lookup unexpectedly succeeded for {rid}")

        strip_snap = lambda recs: [{k: v for k, v in rec.items() if k != "snapshot_sha256"} for rec in recs]
        require(
            strip_snap(evidence) == strip_snap(live_evidence),
            "Projected shared evidence records diverged from the 45 live records",
        )
        projected_hashes["assertion_evidence.jsonl"] = digest(ev_path.read_bytes())

        proj_audit, _ = ma.scan(stage_root, "shadowdark", only=set(scope_ids), blind=False)
        require(not proj_audit["citation_failures"], f"Projected citation failures: {proj_audit['citation_failures']}")
        require(
            proj_audit["source_snapshot"] == ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)[0]["source_snapshot"],
            "Projected source_snapshot drift",
        )

    require(len(links_by_aid) == len(graph.edges) == 1945, "Missing projected links")
    require(retired_aids.isdisjoint(links_by_aid), "Retired assertion ID still present in projected link sidecars")
    require(all(lnk["source_node_id"] not in RETIRED_TABLES and lnk["target_node_id"] not in RETIRED_TABLES for lnk in links_list),
            "Retired table node ID still present in projected link sidecars")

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

    # Verify retained Focus (58 operative passages) and Luck Tokens (20 passages) across all 15 book combinations.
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

    # Build complete mechanical_coverage (all 88 Analyst findings across all 8 scoped passages:
    # 25 proposed redirects + 16 retained represented + 47 excluded including the 5 deferred CS2 p. 21
    # reward findings explicitly tracked as out_of_scope) and expected_removal_tests (all 25 redirects).
    coverage = []
    expected_removal_tests = []
    accounted_findings = set()

    for rec in redirect_records:
        pid = rec["source_passage_id"]
        row = rec["after"]
        new_id = rec["new_assertion_id"]
        require(links_by_aid[new_id] == pid, f"Projected link mismatch for redirect {new_id}: {links_by_aid[new_id]} != {pid}")
        require(new_id in proj_audit["units"][pid]["selected"], f"Unselected redirected assertion {new_id} on {pid}")
        p = passages_by_id[pid]
        accounted_findings.add(rec["analyst_finding"])
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=row["page"],
                effect=analyst_findings[rec["analyst_finding"]][1]["effect"],
                disposition="proposed",
                references=[new_id],
                basis=(
                    f"{rec['item']} table-split redirect L{rec['canonical_row']} "
                    f"({rec['retired_table_id']} -> {rec['new_table_id']}; "
                    f"{rec['old_assertion_id'][:12]} -> {new_id[:12]}): "
                    f"{row['source_label']} {row['edge_type']} {row['target_label']} "
                    f"({row['condition'] or row['aspect']})"
                ),
            )
        )
        expected_removal_tests.append(
            dict(
                kind="table_split_redirect",
                item=rec["item"],
                canonical_row=rec["canonical_row"],
                retired_table_id=rec["retired_table_id"],
                new_table_id=rec["new_table_id"],
                retired_assertion_id=rec["old_assertion_id"],
                source_ref=pid,
                analyst_finding=f"analyst/{rec['analyst_finding']}",
                effect=row["aspect"],
                remove=rec["remove_node"],
                affected=rec["affected_node"],
                references=[new_id],
                impact=rec["impact"],
            )
        )

    for pid, finding_id, line_no in RETAINED_SCOPED_FINDINGS:
        require(
            finding_id in analyst_findings and analyst_findings[finding_id][0] == pid,
            f"Retained finding mismatch: {finding_id}",
        )
        idx = line_no - 2
        require(idx not in repaired_indices, f"Retained line L{line_no} overlaps redirect")
        m_edge = graph.edges[idx]
        m_aid = aid(m_edge)
        require(links_by_aid[m_aid] == pid, f"Retained link mismatch on L{line_no}: {links_by_aid[m_aid]} != {pid}")
        require(m_aid in proj_audit["units"][pid]["selected"], f"Unselected retained assertion {m_aid} on {pid}")
        p = passages_by_id[pid]
        accounted_findings.add(finding_id)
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
        if fid in DEFERRED_REWARD_IDS:
            basis = (
                f"out_of_scope (DEC-2026-0121 Option A / Q3-a tracked follow-up backlog): {eff_text}"
            )
        elif fid in CROSS_PASSAGE_MENTION_IDS:
            basis = (
                f"mention_only (cross-passage stakes summary row; operative routing redirect represented on defining child passage): {eff_text}"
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
    require(len(coverage) == 88, f"Expected 88 mechanical_coverage entries, found {len(coverage)}")
    require({c["source_ref"] for c in coverage} == set(scope_ids), "mechanical_coverage must cover all 8 scoped passages")
    require(sum(c["disposition"] == "proposed" for c in coverage) == 25, "Expected 25 proposed coverage entries")
    require(sum(c["disposition"] == "represented" for c in coverage) == 16, "Expected 16 represented coverage entries")
    require(sum(c["disposition"] == "excluded" for c in coverage) == 47, "Expected 47 excluded coverage entries")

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
    node_registrations = [
        dict(
            id=nid,
            label=spec["label"],
            kind=spec["kind"],
            book=spec["book"],
            page=spec["page"],
            passage_id=spec["passage_id"],
            split_from=spec["split_from"],
            projected_degree=int(nodes[nid]["degree"]),
            projected_core_degree=int(nodes[nid]["core_degree"]),
            projected_in_degree=int(nodes[nid]["in_degree"]),
            projected_out_degree=int(nodes[nid]["out_degree"]),
            edges_depending_on_it=[
                rec["new_assertion_id"]
                for rec in redirect_records
                if nid in (rec["after"]["source_id"], rec["after"]["target_id"])
            ],
        )
        for nid, spec in sorted(NEW_TABLES.items())
    ]
    node_retirements = [
        dict(
            retired_id=rid,
            label=spec["label"],
            kind=spec["kind"],
            registry_csv_row=spec["registry_csv_row"],
            baseline_degree=spec["baseline_degree"],
            projected_degree=0,
            split_into=list(spec["split_into"]),
            incident_canonical_rows=list(spec["incident_canonical_rows"]),
            registry_action="remove_retired_row_per_q2_a",
            require_no_remaining_endpoints=True,
            authority=KEY,
        )
        for rid, spec in sorted(RETIRED_TABLES.items())
    ]
    tooling_changes = [
        dict(path="tooling/common/shadowdark/retrieval.py", owner="builder", checksum=pins["tooling/common/shadowdark/retrieval.py"]),
        dict(path="tooling/tests/test_shadowdark_remediation.py", owner="builder", checksum=pins["tooling/tests/test_shadowdark_remediation.py"]),
        dict(path="tooling/reviewer/tests/test_november6_audit_regressions.py", owner="reviewer", status="deferred_to_reviewer_step_2"),
    ]
    return (
        redirect_records,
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
            node_registrations=node_registrations,
            node_retirements=node_retirements,
            before_after_id_map=before_after_id_map,
            deferred_reward_findings=list(doc["deferred_reward_findings"]),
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
            preserved_assertions=1920,
            repaired_assertions=len(redirect_records),
            added_assertions=0,
            projected_assertions=len(graph.edges),
            projected_nodes=len(nodes),
            projected_registry=len(registry.rows),
            projected_active_tables=active_tables,
            projected_registered_tables=registered_tables,
            retired_tables_count=len(RETIRED_TABLES),
            registered_tables_added=len(NEW_TABLES),
            retired_nodes={rid: old_nodes[rid] for rid in sorted(RETIRED_TABLES)},
            new_nodes={nid: nodes[nid] for nid in sorted(NEW_TABLES)},
        ),
    )


def outputs(projection, tests):
    redirect_records, csv_rows, index, coverage, summary = projection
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

    base = yaml.safe_load((ROOT / DEC).read_bytes())
    env = {
        k: base[k]
        for k in (
            "schema_version",
            "ruleset_id",
            "book_id",
            "source_id",
            "packet_id",
            "constitution_version",
        )
    }
    env["revision"] = 2
    env["supersedes"] = SUPERSEDES
    env["supersedes_reason"] = SUPERSEDES_REASON
    reg = base["baseline"]["nodes_registry"]
    canon = base["baseline"]["canonical_edges"]

    # Complete 25-row before/after comparison manifest + old->new ID map + 5 retired / 10 registered node plan.
    repairs_doc = dict(
        schema_version="1.0",
        gup_id=GID,
        decision_id=KEY,
        decision_checksum=DEC_PIN,
        baseline_integration_id="INT-20261221-002",
        baseline_edges_path=canon["path"],
        baseline_edges_checksum=canon["checksum"],
        baseline_edges_rows=canon["rows"],
        baseline_registry_path=reg["path"],
        baseline_registry_checksum=reg["checksum"],
        baseline_registry_rows=reg["rows"],
        preserved_untouched_rows=1920,
        repair_count=len(redirect_records),
        additions_count=0,
        retired_tables_count=len(RETIRED_TABLES),
        registered_tables_count=len(NEW_TABLES),
        before_after_id_map=summary["before_after_id_map"],
        node_retirements=summary["node_retirements"],
        node_registrations=summary["node_registrations"],
        repairs=[
            dict(
                item=r["item"],
                csv_row=r["csv_row"],
                canonical_row=r["canonical_row"],
                source_passage_id=r["source_passage_id"],
                analyst_finding=f"analyst/{r['analyst_finding']}",
                in_dec15_preview=r["in_dec15_preview"],
                retired_table_id=r["retired_table_id"],
                new_table_id=r["new_table_id"],
                old_assertion_id=r["old_assertion_id"],
                new_assertion_id=r["new_assertion_id"],
                fields_changed=r["fields_changed"],
                changes=r["changes"],
                before=r["before"],
                after=r["after"],
            )
            for r in redirect_records
        ],
    )
    repairs_bytes = json_bytes(repairs_doc)

    parts = dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(edges_bytes),
        edge_csv_rows=len(csv_rows),
        repair_comparison_manifest=str(REPAIRS_MANIFEST),
        repair_comparison_manifest_checksum=digest(repairs_bytes),
        operation_index_checksum=digest(
            json.dumps(index, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
    )
    prov = dict(
        builder_tool=TOOL_NAME,
        builder_version=TOOL_VERSION,
        test_result=tests,
        decision_inputs=[dict(id=KEY, path=str(DEC), checksum=DEC_PIN)],
        canonical_source=canon["path"],
        canonical_checksum=canon["checksum"],
        canonical_rows_read=canon["rows"],
        registry_source=reg["path"],
        registry_checksum=reg["checksum"],
        registry_rows_read=reg["rows"],
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=pins[str(BASE)],
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=pins[str(IDENTITY_REDIRECTS)],
        book_sources=summary["book_sources"],
        analyst_evidence=summary["analyst_evidence"],
    )

    canonical_changes = [
        dict(
            canonical_row=r["canonical_row"],
            kind="endpoint_repoint",
            authority=KEY,
            item=r["item"],
            changes=r["changes"],
            touches_assertion_identity=True,
            retired_table_id=r["retired_table_id"],
            new_table_id=r["new_table_id"],
            retired_assertion_id=r["old_assertion_id"],
            successor_assertion_id=r["new_assertion_id"],
            source_passage_id=r["source_passage_id"],
            before=r["before"],
            after=r["after"],
            note=(
                f"{r['item']}: compare-and-swap L{r['canonical_row']} ({r['retired_table_id']} -> "
                f"{r['new_table_id']}; {r['old_assertion_id'][:12]} -> {r['new_assertion_id'][:12]}) per {KEY}"
            ),
        )
        for r in redirect_records
    ]
    assertion_replacements = [
        dict(
            item=r["item"],
            csv_row=r["csv_row"],
            canonical_row=r["canonical_row"],
            retired_table_id=r["retired_table_id"],
            new_table_id=r["new_table_id"],
            retired_assertion_id=r["old_assertion_id"],
            successor_assertion_id=r["new_assertion_id"],
            source_passage_id=r["source_passage_id"],
            fields_changed=r["fields_changed"],
        )
        for r in redirect_records
    ]

    report = json_bytes(
        dict(
            **env,
            **parts,
            **summary,
            gup_id=GID,
            test_result=tests,
            findings=[],
            assertion_replacements=assertion_replacements,
            coverage=coverage,
            input_provenance=prov,
        )
    )
    proposals = [
        dict(
            proposed_id=nid,
            proposed_label=spec["label"],
            kind=spec["kind"],
            already_canonical=False,
            split_from=spec["split_from"],
            book=spec["book"],
            why_needed=spec["why_needed"],
            edges_depending_on_it=[
                rec["new_assertion_id"]
                for rec in redirect_records
                if nid in (rec["after"]["source_id"], rec["after"]["target_id"])
            ],
        )
        for nid, spec in sorted(NEW_TABLES.items())
    ]
    edge_changes = dict(
        updates=[
            dict(
                csv_row=e["csv_row"],
                canonical_row=e["canonical_row"],
                ref=e["ref"],
                successor_ref=e["successor_ref"],
                changes=e["changes"],
                after=csv_rows[e["csv_row"] - 1],
            )
            for e in index["updates"]
        ],
        additions=[],
        pending_additions=[],
        removals=[],
    )
    gup = dict(
        **env,
        **parts,
        id=GID,
        status="proposed",
        artifact_kind="decision_migration",
        lineage_id="MIG-" + KEY,
        authority=[KEY],
        provenance=prov,
        validation_report=str(REPORT),
        validation_report_checksum=digest(report),
        validation_summary=dict(errors=0, warnings=0),
        findings=[],
        unresolved_escalations=[],
        approval_ready=True,
        mechanical_coverage=coverage,
        mechanical_coverage_evidence=dict(
            analyst_evidence=summary["analyst_evidence"],
            projected_snapshots=summary["projected_snapshots"],
            candidate_review=summary["candidate_review"],
            expected_removal_tests=summary["expected_removal_tests"],
            deferred_reward_findings=summary["deferred_reward_findings"],
        ),
        before_after_id_map=summary["before_after_id_map"],
        assertion_replacements=assertion_replacements,
        node_registrations=summary["node_registrations"],
        node_retirements=summary["node_retirements"],
        deferred_reward_findings=summary["deferred_reward_findings"],
        tooling_changes=summary["tooling_changes"],
        node_changes=dict(
            additions_proposed=proposals,
            retirements_proposed=summary["node_retirements"],
            activate_registered=[],
            relabels=[],
            replacements=[],
        ),
        edge_changes=edge_changes,
        canonical_changes=canonical_changes,
        canonical_removals=[],
        operation_index=index,
        counts=dict(
            decisions=1,
            nodes_added=len(NEW_TABLES),
            nodes_retired=len(RETIRED_TABLES),
            nodes_net_change=len(NEW_TABLES) - len(RETIRED_TABLES),
            registered_activations=0,
            canonical_row_net_change=0,
            rows_removed=0,
            edge_field_updates=0,
            assertion_replacements=len(redirect_records),
            identity_changes=len(redirect_records),
            additions=0,
            fields_changed=sum(len(r["fields_changed"]) for r in redirect_records),
        ),
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=(
                "Independently seal blind reviewer.json on the 8 scoped passages before inspecting this GUP, "
                "then reconcile all 88 Analyst findings (25 table-split compare-and-swap redirects including "
                "post-preview L1924, 16 untouched scoped assertions, 47 exclusions including the 5 deferred "
                "CS2 p. 21 reward findings), verify 10 new table registrations and 5 Q2-a retirements, review "
                "Builder retrieval/remediation updates, and update test_november6_audit_regressions.py."
            ),
        ),
    )
    return [
        Output(ROOT / CSV, edges_bytes),
        Output(ROOT / REPAIRS_MANIFEST, repairs_bytes),
        Output(ROOT / REPORT, report),
        Output(ROOT / GUP, _dump(gup).encode("utf-8"), artifact_schemas(ROOT, "gup", "shadowdark")),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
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
