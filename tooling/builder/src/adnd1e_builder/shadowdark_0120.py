"""Build the bounded cross-book Shadowdark G04-G09 & S1-S4 migration (DEC-2026-0120).

Never writes canonical data, registries, live sidecars, or evidence directories.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import itertools
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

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

ROOT = Path(__file__).resolve().parents[4]
SD = Path("rulesets/shadowdark")
BOOKS = Path("books/shadowdark")
KEY = "DEC-2026-0120"
ESC_ID = "ESC-2026-12-22T03.21.49.106Z"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:d23277d68bb5aa23add47a06eab4985399016cce5a1c4be545c408a6b5973c32"
BASE = SD / "manifests/INT-20261221-001.json"
SCOPE_FILE = BOOKS / f"sd/artifacts/evidence/{ESC_ID}/scope.txt"
ORIG_ANALYST = BOOKS / f"sd/artifacts/evidence/{ESC_ID}/analyst.json"
SUCC_ANALYST = BOOKS / f"sd/artifacts/evidence/{KEY}/r01/analyst.json"
SUCC_LINEAGE = BOOKS / f"sd/artifacts/evidence/{KEY}/r01/lineage.json"
SUCC_ANALYST_PIN = "sha256:8205fc11196199af0d3c350e43e04e544c8252824695700b5e57cc06d8c650ac"
SUCC_LINEAGE_PIN = "sha256:c836fe9b6e283ce9a46d4a58c6f3c8ca944249ba829f7eb6eeb3fc3f68bcb82e"

GID = f"GUP-MIG-{KEY}-r01"
GUP = BOOKS / f"sd/artifacts/gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
REPAIRS_MANIFEST = Path(f"build/reports/{GID}.repairs.json")

# Constitution 1.9 prohibits numeric quantities/magnitudes in aspects and conditions.
# Note: DEC-2026-0120 Q1 explicitly mandates ordinal 'first' on L790 ('on first combat wound to
# susceptible mount or its rider') as a trigger-once constraint while banning numeric 'zero' in G08.
NUMERIC_MAGNITUDE_RE = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"second|third|fourth|fifth|double|triple|quadruple|half|twice)\b",
    re.I,
)

# One existing degree-0 monster activation approved by DEC-2026-0120 Q5.
ACTIVATE = {
    "monster_kraken": {
        "label": "Kraken",
        "kind": "monster",
        "book": "SD",
        "page": "229",
        "section": "KRAKEN",
        "passage_id": "shadowdark:SD:monsters:monster-statistics:kraken",
        "why_needed": (
            "Already registered in rulesets/shadowdark/registries/nodes.csv at degree 0. "
            "Activated for Core Storm capsizing hazard and round duration per DEC-2026-0120 Q5."
        ),
    }
}

# Two new ordinary rule node registrations approved by DEC-2026-0120 Q5.
NEW_NODES = {
    "rule_whirlpool": {
        "label": "Whirlpool",
        "kind": "rule",
        "book": "CS3",
        "page": "40",
        "section": "HEX 1003. WHIRLPOOL",
        "passage_id": "shadowdark:CS3:the-isles-of-andrik:isles-of-andrik-hex-key:hex-1003-whirlpool",
        "why_needed": (
            "Hex 1003 Whirlpool sea hazard (CS3 p. 40) with ship capsizing hazard and conditional "
            "safe planar ejection chance approved by DEC-2026-0120 Q5."
        ),
    },
    "rule_skorgalds_grave": {
        "label": "Skorgald's Grave",
        "kind": "rule",
        "book": "CS3",
        "page": "59",
        "section": "17. SKORGALD\u02bcS GRAVE",
        "passage_id": "shadowdark:CS3:hoard-of-the-sea-wolf-king:areas-1-29:17-skorgalds-grave",
        "why_needed": (
            "Area 17 sabotaged holed rowboat hazard (CS3 p. 59) directly triggering Sinking "
            "when placed on open water, approved by DEC-2026-0120 Q5."
        ),
    },
}

# Metadata binding the 6 authorized compare-and-swap row repairs to their scoped passages,
# Analyst findings, and isolated revert-effect checks. Exact before/after 18-column rows and IDs
# are read and verified verbatim from DEC-2026-0120.yaml.
REPAIR_BINDINGS = {
    733: dict(
        item="G04",
        passage_id="shadowdark:CS3:gameplay:boats:boat-features",
        finding_id="a_bf_hp_passenger_capacity_repair",
        remove_node="rule_hit_points",
        affected_node="rule_boats",
        impact="Re-evaluate boat passenger capacity determined by the boat's Hit Points (HP -> Boats direction).",
        verbatim=("boats can carry a number of passengers equal to the boat\u02bcs hp",),
    ),
    790: dict(
        item="G05",
        passage_id="shadowdark:CS2:gameplay:mounts",
        finding_id="a_mounts_wound_morale_trigger_repair",
        remove_node="rule_damage",
        affected_node="rule_morale",
        impact="Re-evaluate first-combat-wound morale trigger restricted to susceptible mounts or their riders.",
        verbatim=("might **spook** during combat", "the first time it or its rider is wounded, it must make a **morale** check"),
    ),
    55: dict(
        item="G06",
        passage_id="shadowdark:CS2:characters:pit-fighter-class",
        finding_id="a_pf_last_stand_dying_threshold_repair",
        remove_node="rule_dying",
        affected_node="abil_last_stand",
        impact="Re-evaluate Last Stand dying recovery threshold on dying recovery rolls (not limited to critical natural rolls).",
        verbatim=("**last stand.** you get up from dying with 1 hit point on a natural d20 roll of 18-20",),
    ),
    71: dict(
        item="G07",
        passage_id="shadowdark:CS3:characters:sea-wolf-class",
        finding_id="a_sw_shield_wall_ac_modifier_repair",
        remove_node="cbt_armor_class",
        affected_node="abil_shield_wall",
        impact="Re-evaluate Shield Wall AC 20 applying only when using an action to adopt the defensive stance with a shield.",
        verbatim=("**shield wall.** if you wield a shield, you can use your action to take a defensive stance. your ac becomes 20 during this time",),
    ),
    70: dict(
        item="G08",
        passage_id="shadowdark:CS2:characters:pit-fighter-class",
        finding_id="a_pf_relentless_prevents_dying_repair",
        remove_node="rule_dying",
        affected_node="abil_relentless",
        impact="Re-evaluate Relentless preventing dying only on a successful Constitution check upon hit point depletion.",
        verbatim=("**relentless.** 3/day, when you are reduced to 0 hp, make a dc 18 constitution check", "on a success, you instead go to 1 hp"),
    ),
    964: dict(
        item="G09",
        passage_id="shadowdark:CS2:gameplay:poisons",
        finding_id="a_poisons_monster_level_eligibility_repair",
        remove_node="mstat_monster_level",
        affected_node="rule_poison",
        impact="Re-evaluate living monster target level eligibility constraining Poison (alternative level source to exp_level).",
        verbatim=("only living creatures of lv 10 or less are affected by poisons",),
    ),
}

# 22 authorized additive assertions: SD 3 core, CS2 13 optional, CS3 6 optional.
# Tuple fields:
# (item, passage_id, book, page, section, source_id, edge_type, target_id,
#  aspect, condition, polarity, polarity_basis, status, analyst_finding_id,
#  remove_node, affected_node, removal_impact)
ADDITIONS = [
    # --- G05 (CS2 +5 optional) ---
    (
        "G05",
        "shadowdark:CS2:gameplay:mounts",
        "CS2",
        "28",
        "COMBAT",
        "rule_mounts",
        "GATES",
        "rule_morale",
        "spooking morale check",
        "for mounts unaccustomed to fighting",
        "enables",
        "derived",
        "optional",
        "a_mounts_spooking_morale_gate",
        "rule_mounts",
        "rule_morale",
        "Re-evaluate mount susceptibility gating combat spooking morale checks for mounts unaccustomed to fighting.",
    ),
    (
        "G05",
        "shadowdark:CS2:gameplay:mounts",
        "CS2",
        "29",
        "MOUNTS TABLE",
        "tbl_mounts",
        "CONSTRAINS",
        "rule_morale",
        "spooking susceptibility",
        "by mount spooks entry",
        "governs",
        "read",
        "optional",
        "a_mounts_table_spooks_constraint",
        "tbl_mounts",
        "rule_morale",
        "Re-evaluate Mounts Table Spooks? Yes/No entries governing which mounts must test combat morale.",
    ),
    (
        "G05",
        "shadowdark:CS2:gameplay:mounts",
        "CS2",
        "29",
        "MOUNTS TABLE",
        "tbl_mounts",
        "MODIFIES",
        "rule_morale",
        "morale check advantage",
        "for a horse",
        "improves",
        "read",
        "optional",
        "a_mounts_table_horse_morale_adv_application",
        "rule_morale",
        "tbl_mounts",
        "Re-evaluate Common Horse advantage on morale checks from the Mounts Table.",
    ),
    (
        "G05",
        "shadowdark:CS2:gameplay:mounts",
        "CS2",
        "29",
        "MOUNTS TABLE",
        "rule_advantage",
        "FEEDS_INTO",
        "tbl_mounts",
        "horse morale advantage",
        "for a horse",
        "neutral",
        "derived",
        "optional",
        "a_mounts_table_horse_morale_adv_input",
        "rule_advantage",
        "tbl_mounts",
        "Re-evaluate shared Advantage mechanic feeding into Mounts Table horse morale advantage.",
    ),
    (
        "G05",
        "shadowdark:CS2:characters:desert-rider-class",
        "CS2",
        "10",
        "DESERT RIDER CLASS",
        "abil_mount",
        "EXCLUDES",
        "rule_morale",
        "spooking immunity",
        "for a desert rider mount",
        "negates",
        "derived",
        "optional",
        "a_dr_mount_never_spooks",
        "rule_morale",
        "abil_mount",
        "Re-evaluate Desert Rider class mount spooking immunity excluding combat spooking morale checks.",
    ),
    # --- G06 (CS2 +2 optional, SD +1 core) ---
    (
        "G06",
        "shadowdark:CS2:characters:pit-fighter-class",
        "CS2",
        "12",
        "PIT FIGHTER CLASS",
        "abil_last_stand",
        "MODIFIES",
        "rule_natural_twenty",
        "dying recovery threshold",
        "on dying recovery roll",
        "improves",
        "read",
        "optional",
        "a_pf_last_stand_modifies_nat20",
        "rule_natural_twenty",
        "abil_last_stand",
        "Re-evaluate Last Stand expanding the dying recovery roll threshold below natural 20 without displacing natural-20 success.",
    ),
    (
        "G06",
        "shadowdark:CS2:characters:pit-fighter-class",
        "CS2",
        "12",
        "PIT FIGHTER CLASS",
        "abil_last_stand",
        "MODIFIES",
        "rule_hit_points",
        "dying recovery",
        "on qualifying dying recovery roll",
        "improves",
        "read",
        "optional",
        "a_pf_last_stand_hp_recovery",
        "rule_hit_points",
        "abil_last_stand",
        "Re-evaluate Last Stand restoring 1 hit point when rising from dying on a qualifying recovery roll.",
    ),
    (
        "G06",
        "shadowdark:SD:gameplay:combat:death",
        "SD",
        "89",
        "DEATH",
        "rule_dying",
        "GATES",
        "rule_natural_twenty",
        "dying recovery roll",
        "on subsequent dying turns",
        "enables",
        "derived",
        "core",
        "a_death_dying_gates_recovery_roll",
        "rule_dying",
        "rule_natural_twenty",
        "Re-evaluate Core dying state gating subsequent-turn natural-20 dying recovery rolls.",
    ),
    # --- G07 (CS3 +2 optional) ---
    (
        "G07",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "abil_shield_wall",
        "CONSUMES",
        "rule_action",
        "stance activation",
        "when adopting defensive stance",
        "neutral",
        "derived",
        "optional",
        "a_sw_shield_wall_action_cost",
        "rule_action",
        "abil_shield_wall",
        "Re-evaluate Shield Wall consuming the Sea Wolf's action to adopt its defensive stance.",
    ),
    (
        "G07",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "item_shield",
        "GATES",
        "abil_shield_wall",
        "shield requirement",
        "while wielding a shield",
        "enables",
        "derived",
        "optional",
        "a_sw_shield_wall_shield_gate",
        "item_shield",
        "abil_shield_wall",
        "Re-evaluate wielding a shield gating activation of Shield Wall.",
    ),
    # --- G08 (CS2 +5 optional) ---
    (
        "G08",
        "shadowdark:CS2:characters:pit-fighter-class",
        "CS2",
        "12",
        "PIT FIGHTER CLASS",
        "rule_hit_points",
        "GATES",
        "abil_relentless",
        "hit point depletion",
        "upon hit point depletion",
        "enables",
        "derived",
        "optional",
        "a_pf_relentless_hp_depletion_gate",
        "rule_hit_points",
        "abil_relentless",
        "Re-evaluate hit point depletion gating Relentless activation.",
    ),
    (
        "G08",
        "shadowdark:CS2:characters:pit-fighter-class",
        "CS2",
        "12",
        "PIT FIGHTER CLASS",
        "rule_check",
        "CONSTRAINS",
        "abil_relentless",
        "survival check",
        "upon hit point depletion",
        "governs",
        "read",
        "optional",
        "a_pf_relentless_check_constraint",
        "rule_check",
        "abil_relentless",
        "Re-evaluate Constitution check constraint governing whether Relentless succeeds upon hit point depletion.",
    ),
    (
        "G08",
        "shadowdark:CS2:characters:pit-fighter-class",
        "CS2",
        "12",
        "PIT FIGHTER CLASS",
        "abil_constitution",
        "FEEDS_INTO",
        "abil_relentless",
        "survival check",
        "upon hit point depletion",
        "neutral",
        "derived",
        "optional",
        "a_pf_relentless_con_input",
        "abil_constitution",
        "abil_relentless",
        "Re-evaluate Constitution stat feeding the Relentless survival check upon hit point depletion.",
    ),
    (
        "G08",
        "shadowdark:CS2:characters:pit-fighter-class",
        "CS2",
        "12",
        "PIT FIGHTER CLASS",
        "abil_relentless",
        "MODIFIES",
        "rule_hit_points",
        "surviving hit points",
        "on successful Constitution check upon hit point depletion",
        "improves",
        "read",
        "optional",
        "a_pf_relentless_sets_one_hp",
        "rule_hit_points",
        "abil_relentless",
        "Re-evaluate Relentless setting surviving HP to 1 on a successful Constitution check upon hit point depletion.",
    ),
    (
        "G08",
        "shadowdark:CS2:characters:pit-fighter-class",
        "CS2",
        "12",
        "PIT FIGHTER CLASS",
        "rule_advantage",
        "FEEDS_INTO",
        "abil_implacable",
        "Constitution check advantage",
        "on qualifying Constitution checks including Relentless",
        "neutral",
        "derived",
        "optional",
        "a_pf_implacable_advantage_input",
        "rule_advantage",
        "abil_implacable",
        "Re-evaluate shared Advantage mechanic feeding into Implacable Constitution checks including Relentless.",
    ),
    # --- G09 (CS2 +1 optional) ---
    (
        "G09",
        "shadowdark:CS2:gameplay:poisons",
        "CS2",
        "27",
        "POISONS",
        "exp_level",
        "CONSTRAINS",
        "rule_poison",
        "target level eligibility",
        "for living creatures only",
        "governs",
        "read",
        "optional",
        "a_poisons_exp_level_eligibility",
        "exp_level",
        "rule_poison",
        "Re-evaluate living character target level eligibility (including accidental self-poisoning) constraining Poison.",
    ),
    # --- S1 (SD +2 core, activating monster_kraken) ---
    (
        "S1",
        "shadowdark:SD:monsters:monster-statistics:kraken",
        "SD",
        "229",
        "KRAKEN",
        "monster_kraken",
        "MODIFIES",
        "rule_boats",
        "capsizing hazard",
        "each round during kraken storm",
        "worsens",
        "read",
        "core",
        "a_kraken_storm_capsizing_hazard",
        "rule_boats",
        "monster_kraken",
        "Re-evaluate Core Kraken Storm capsizing risk on seaborne vessels each round without CS3 sinking leakage.",
    ),
    (
        "S1",
        "shadowdark:SD:monsters:monster-statistics:kraken",
        "SD",
        "229",
        "KRAKEN",
        "rule_round",
        "FEEDS_INTO",
        "monster_kraken",
        "storm duration",
        "during kraken storm",
        "neutral",
        "derived",
        "core",
        "a_kraken_storm_round_duration",
        "rule_round",
        "monster_kraken",
        "Re-evaluate round timing governing Kraken Storm duration and per-round capsizing cadence.",
    ),
    # --- S2 (CS3 +1 optional) ---
    (
        "S2",
        "shadowdark:CS3:gameplay:arctic-sea-encounters",
        "CS3",
        "26",
        "ARCTIC SEA ENCOUNTERS",
        "tbl_arctic_sea_encounters",
        "MODIFIES",
        "rule_boats",
        "capsizing hazard",
        "when passing megalodon wake occurs",
        "worsens",
        "read",
        "optional",
        "a_ase_megalodon_wake_capsizing",
        "rule_boats",
        "tbl_arctic_sea_encounters",
        "Re-evaluate Arctic Sea Encounters roll 36-37 passing megalodon wake capsizing hazard.",
    ),
    # --- S3 (CS3 +2 optional, registering rule_whirlpool) ---
    (
        "S3",
        "shadowdark:CS3:the-isles-of-andrik:isles-of-andrik-hex-key:hex-1003-whirlpool",
        "CS3",
        "40",
        "HEX 1003. WHIRLPOOL",
        "rule_whirlpool",
        "MODIFIES",
        "rule_boats",
        "capsizing hazard",
        "when a ship passes through the whirlpool",
        "worsens",
        "read",
        "optional",
        "a_whirlpool_capsizing_hazard",
        "rule_boats",
        "rule_whirlpool",
        "Re-evaluate Hex 1003 Whirlpool capsizing hazard when a ship passes through it.",
    ),
    (
        "S3",
        "shadowdark:CS3:the-isles-of-andrik:isles-of-andrik-hex-key:hex-1003-whirlpool",
        "CS3",
        "40",
        "HEX 1003. WHIRLPOOL",
        "rule_boats",
        "GATES",
        "rule_whirlpool",
        "safe planar ejection",
        "when a ship capsizes in the whirlpool",
        "enables",
        "derived",
        "optional",
        "a_whirlpool_safe_ejection",
        "rule_boats",
        "rule_whirlpool",
        "Re-evaluate capsizing in Hex 1003 Whirlpool gating the conditional chance of safe planar ejection without cancelling sinking.",
    ),
    # --- S4 (CS3 +1 optional, registering rule_skorgalds_grave) ---
    (
        "S4",
        "shadowdark:CS3:hoard-of-the-sea-wolf-king:areas-1-29:17-skorgalds-grave",
        "CS3",
        "59",
        "17. SKORGALD\u02bcS GRAVE",
        "rule_skorgalds_grave",
        "TRIGGERS",
        "rule_sinking",
        "sabotaged rowboat sinking",
        "when the holed rowboat is placed on open water",
        "inflicts",
        "read",
        "optional",
        "a_sg_holed_rowboat_sinking",
        "rule_sinking",
        "rule_skorgalds_grave",
        "Re-evaluate Skorgald's Grave holed rowboat directly triggering Sinking when placed on open water.",
    ),
]

# 31 retained baseline represented findings inside the 13-passage scope.
RETAINED_SCOPED_FINDINGS = [
    ("shadowdark:CS2:characters:desert-rider-class", "a_dr_armor_represented", [("class_desert_rider", "CONSTRAINS", "item_armor", "permitted armor")]),
    ("shadowdark:CS2:characters:desert-rider-class", "a_dr_hit_dice_represented", [("class_desert_rider", "FEEDS_INTO", "rule_hit_points", "hit dice")]),
    ("shadowdark:CS2:characters:desert-rider-class", "a_dr_mount_class_gate", [("class_desert_rider", "GATES", "abil_mount", "benefit access")]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pf_armor_represented", [("class_pit_fighter", "CONSTRAINS", "item_armor", "permitted armor")]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pf_hit_dice_represented", [("class_pit_fighter", "FEEDS_INTO", "rule_hit_points", "hit dice")]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pf_flourish_represented", [
        ("class_pit_fighter", "GATES", "abil_flourish", "benefit access"),
        ("abil_flourish", "MODIFIES", "rule_hit_points", "hit point recovery"),
        ("cbt_melee_attack", "GATES", "abil_flourish", "healing activation"),
    ]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pf_implacable_class_gate", [("class_pit_fighter", "GATES", "abil_implacable", "benefit access")]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pf_implacable_con_application", [("abil_implacable", "MODIFIES", "abil_constitution", "check advantage")]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pf_last_stand_class_gate", [("class_pit_fighter", "GATES", "abil_last_stand", "benefit access")]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pf_relentless_class_gate", [("class_pit_fighter", "GATES", "abil_relentless", "benefit access")]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pf_relentless_implacable_application", [("abil_implacable", "MODIFIES", "abil_relentless", "check advantage")]),
    ("shadowdark:CS2:gameplay:mounts", "a_mounts_movement_speed_represented", [("rule_mounts", "MODIFIES", "ex_movement", "rider movement speed")]),
    ("shadowdark:CS2:gameplay:mounts", "a_mounts_push_represented", [
        ("rule_mounts", "MODIFIES", "rule_overland_travel", "overland hex travel"),
        ("abil_constitution", "FEEDS_INTO", "rule_mounts", "push travel distance"),
        ("abil_constitution", "FEEDS_INTO", "rule_mounts", "push endurance check"),
        ("rule_mounts", "TRIGGERS", "rule_check", "push endurance check"),
        ("rule_mounts", "MODIFIES", "rule_difficulty_class", "push check difficulty"),
        ("rule_mounts", "CONSTRAINS", "rule_overland_travel", "next day travel loss"),
    ]),
    ("shadowdark:CS2:gameplay:mounts", "a_mounts_table_resolution_represented", [("rule_mounts", "RESOLVED_BY", "tbl_mounts", "mount types")]),
    ("shadowdark:CS2:gameplay:mounts", "a_mounts_personality_table_represented", [
        ("abil_charisma", "FEEDS_INTO", "tbl_mount_personality", "demeanor modifier"),
        ("rule_mounts", "RESOLVED_BY", "tbl_mount_personality", "personality determination"),
    ]),
    ("shadowdark:CS2:gameplay:poisons", "a_poisons_dex_application_represented", [("abil_dexterity", "FEEDS_INTO", "rule_poison", "application check")]),
    ("shadowdark:CS2:gameplay:poisons", "a_poisons_table_resolution_represented", [("rule_poison", "RESOLVED_BY", "tbl_poisons", "poison effect lookup")]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_sw_armor_represented", [("class_sea_wolf", "CONSTRAINS", "item_armor", "permitted armor")]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_sw_hit_dice_represented", [("class_sea_wolf", "FEEDS_INTO", "rule_hit_points", "hit dice")]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_sw_seafarer_represented", [
        ("class_sea_wolf", "GATES", "abil_seafarer", "benefit access"),
        ("abil_seafarer", "MODIFIES", "rule_navigation", "navigation check advantage"),
        ("abil_seafarer", "MODIFIES", "rule_check", "crewing check advantage"),
        ("rule_boats", "GATES", "abil_seafarer", "boat applicability"),
        ("rule_advantage", "FEEDS_INTO", "abil_seafarer", "boat check advantage"),
    ]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_sw_old_gods_represented", [
        ("class_sea_wolf", "GATES", "abil_old_gods", "benefit access"),
        ("abil_old_gods", "MODIFIES", "rule_luck_token", "token grant"),
        ("abil_old_gods", "MODIFIES", "rule_luck_token", "token roll bonus"),
        ("rule_resting", "GATES", "abil_old_gods", "alignment selection"),
        ("rule_resting", "CONSTRAINS", "abil_old_gods", "benefit duration"),
        ("abil_old_gods", "MODIFIES", "rule_hit_points", "hit point recovery"),
        ("rule_death", "TRIGGERS", "abil_old_gods", "Odin healing trigger"),
        ("abil_old_gods", "MODIFIES", "rule_hiding_and_sneaking", "stealth check advantage"),
        ("abil_old_gods", "MODIFIES", "rule_check", "deception check advantage"),
        ("rule_advantage", "FEEDS_INTO", "abil_old_gods", "Loki check advantage"),
    ]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_sw_shield_wall_class_gate", [("class_sea_wolf", "GATES", "abil_shield_wall", "benefit access")]),
    ("shadowdark:CS3:gameplay:arctic-sea-encounters", "a_ase_table_resolution_and_narrative_rows", [("rule_encounter", "RESOLVED_BY", "tbl_arctic_sea_encounters", "arctic sea encounters")]),
    ("shadowdark:CS3:gameplay:boats:boat-features", "a_bf_gear_slots_represented", [("rule_boats", "FEEDS_INTO", "rule_gear_capacity", "hold storage calculation")]),
    ("shadowdark:CS3:gameplay:boats:boat-features", "a_bf_seaworthy_and_righting_represented", [
        ("rule_boats", "CONSTRAINS", "rule_overland_travel", "capsizing hazard"),
        ("rule_boats", "TRIGGERS", "rule_check", "righting check"),
        ("abil_strength", "FEEDS_INTO", "rule_boats", "righting check"),
    ]),
    ("shadowdark:CS3:gameplay:boats:boat-features", "a_bf_speed_overland_and_combat", [("rule_boats", "MODIFIES", "rule_overland_travel", "waterborne hex travel")]),
    ("shadowdark:SD:gameplay:combat:death", "a_death_zero_hp_dying_and_waking_represented", [
        ("rule_hit_points", "TRIGGERS", "rule_dying", "unconsciousness"),
        ("rule_hit_points", "EXCLUDES", "rule_dying", "regained consciousness"),
    ]),
    ("shadowdark:SD:gameplay:combat:death", "a_death_timer_represented", [
        ("abil_constitution", "FEEDS_INTO", "rule_dying", "death timer"),
        ("rule_round", "FEEDS_INTO", "rule_dying", "countdown unit"),
        ("rule_dying", "TRIGGERS", "rule_death", "expired timer"),
    ]),
    ("shadowdark:SD:gameplay:combat:death", "a_death_nat20_hp_recovery_represented", [("rule_natural_twenty", "MODIFIES", "rule_hit_points", "dying recovery")]),
    ("shadowdark:SD:gameplay:combat:death", "a_death_stabilize_represented", [
        ("abil_intelligence", "FEEDS_INTO", "rule_stabilize", "first aid check"),
        ("rule_check", "CONSTRAINS", "rule_stabilize", "first aid"),
        ("rule_stabilize", "EXCLUDES", "rule_dying", "stabilized target"),
    ]),
    ("shadowdark:SD:gameplay:rolling-the-dice:natural-20", "a_nat20_attack_auto_hit_represented", [("rule_natural_twenty", "MODIFIES", "cbt_attack_roll", "automatic hit")]),
]

EXPECTED_DEGREES = {
    "abil_constitution": 26,
    "abil_implacable": 4,
    "abil_last_stand": 4,
    "abil_mount": 5,
    "abil_relentless": 7,
    "abil_shield_wall": 4,
    "cbt_armor_class": 35,
    "exp_level": 54,
    "item_shield": 3,
    "monster_kraken": 2,
    "mstat_monster_level": 8,
    "rule_action": 11,
    "rule_advantage": 11,
    "rule_boats": 19,
    "rule_check": 61,
    "rule_damage": 33,
    "rule_dying": 13,
    "rule_hit_points": 55,
    "rule_morale": 9,
    "rule_mounts": 15,
    "rule_natural_twenty": 4,
    "rule_poison": 4,
    "rule_round": 7,
    "rule_sinking": 6,
    "rule_skorgalds_grave": 1,
    "rule_whirlpool": 2,
    "tbl_arctic_sea_encounters": 2,
    "tbl_mounts": 4,
}


def require(ok, message):
    if not ok:
        raise ValueError(str(message))


def aid(row):
    return compute_assertion_id("shadowdark", row)


def _check_grain(aspect, condition, *, allow_first=False):
    words = aspect.split()
    require(1 <= len(words) <= 4, f"Aspect must be 1-4 words: {aspect!r}")
    for field_name, val in (("aspect", aspect), ("condition", condition)):
        require(not re.search(r"\d", val), f"Digit forbidden in {field_name}: {val!r}")
        require(not NUMERIC_MAGNITUDE_RE.search(val), f"Numeric magnitude forbidden in {field_name}: {val!r}")
        if not allow_first:
            require(not re.search(r"\bfirst\b", val, re.I), f"Unexpected ordinal 'first' in {field_name}: {val!r}")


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


def _verify_addition_source(spec, passage):
    (
        _item,
        pid,
        book,
        page,
        section,
        _source_id,
        _edge_type,
        _target_id,
        _aspect,
        _condition,
        _pol,
        _pol_basis,
        status,
        finding_id,
        _rem,
        _aff,
        _imp,
    ) = spec
    _verify_heading_and_loc(passage, book, page, section, status)
    text = passage["text"].lower()
    checks = {
        "a_mounts_spooking_morale_gate": ("a mount unaccustomed to fighting might **spook** during combat",),
        "a_mounts_table_spooks_constraint": ("| spooks? |", "|   yes   |", "|   no    |"),
        "a_mounts_table_horse_morale_adv_application": ("| horse", "adv on morale"),
        "a_mounts_table_horse_morale_adv_input": ("| horse", "adv on morale"),
        "a_dr_mount_never_spooks": ("**mount.**", "never spooks"),
        "a_pf_last_stand_modifies_nat20": ("**last stand.** you get up from dying with 1 hit point on a natural d20 roll of 18-20",),
        "a_pf_last_stand_hp_recovery": ("**last stand.** you get up from dying with 1 hit point on a natural d20 roll of 18-20",),
        "a_death_dying_gates_recovery_roll": ("on each of the character\u02bcs subsequent turns, that player rolls a d20. on a natural 20, the character rises with 1 hit point",),
        "a_sw_shield_wall_action_cost": ("you can use your action to take a defensive stance",),
        "a_sw_shield_wall_shield_gate": ("if you wield a shield, you can use your action to take a defensive stance",),
        "a_pf_relentless_hp_depletion_gate": ("**relentless.** 3/day, when you are reduced to 0 hp",),
        "a_pf_relentless_check_constraint": ("make a dc 18 constitution check",),
        "a_pf_relentless_con_input": ("make a dc 18 constitution check",),
        "a_pf_relentless_sets_one_hp": ("on a success, you instead go to 1 hp",),
        "a_pf_implacable_advantage_input": ("**implacable.** you have advantage on constitution checks", "the implacable talent applies to this roll"),
        "a_poisons_exp_level_eligibility": ("poison themselves by mistake", "only living creatures of lv 10 or less are affected by poisons"),
        "a_kraken_storm_capsizing_hazard": ("**storm.**", "seaborne vessels have a 1:6 chance of capsizing each round"),
        "a_kraken_storm_round_duration": ("**storm.**", "lasts 2d4 rounds"),
        "a_ase_megalodon_wake_capsizing": ("3:6 chance a passing megalodon\u02bcs wake capsizes the boat",),
        "a_whirlpool_capsizing_hazard": ("any ship passing through it has a 2:6 chance of capsizing",),
        "a_whirlpool_safe_ejection": ("a capsized ship has a 1:6 chance of being safely ejected into the seas of alfheim",),
        "a_sg_holed_rowboat_sinking": ("dozens of minuscule **holes** are bored into the rowboat beneath the coins (it sinks in 1d4 rounds if placed on open water)",),
    }
    require(finding_id in checks, f"No verbatim source check for {finding_id}")
    for needle in checks[finding_id]:
        require(needle in text, f"Verbatim text {needle!r} missing in {pid} for {finding_id}")


def inputs():
    pins = {
        str(DEC): PIN,
        str(SUCC_ANALYST): SUCC_ANALYST_PIN,
        str(SUCC_LINEAGE): SUCC_LINEAGE_PIN,
    }
    verify_inputs(ROOT, pins)
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(doc["id"] == KEY and doc["status"] == "approved", "Decision not approved")
    require(len(doc["evidence"]) == 33, f"Expected 33 Decision evidence pins, found {len(doc['evidence'])}")
    pins.update({e["path"]: e["checksum"] for e in doc["evidence"]})
    verify_inputs(ROOT, pins)

    release = json.loads((ROOT / BASE).read_bytes())["release"]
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
    ):
        pins[str(p)] = digest((ROOT / p).read_bytes())
    verify_inputs(ROOT, pins)
    require(yaml.safe_load((ROOT / SD / "ruleset.yaml").read_bytes())["constitution_version"] == "1.9", "Wrong version")

    # Verify live INT-20261221-001 sidecar holds 45 shared evidence records.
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

    # Verify scope, baseline mechanical_audit metrics, Analyst successor inventory, and lineage map.
    scope_ids = [line.strip() for line in (ROOT / SCOPE_FILE).read_text(encoding="utf-8").splitlines() if line.strip()]
    require(len(scope_ids) == 13 and len(set(scope_ids)) == 13, "Scope file drift")

    blind_report, _ = ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)
    base_audit, _ = ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=False)
    mc_orig = doc["mechanical_coverage"]["original"]
    require(base_audit["passages"] == mc_orig["scoped_passages"] == 13, "Baseline scoped passages drift")
    require(base_audit["nonblank_lines"] == mc_orig["nonblank_lines"] == 196, "Baseline nonblank lines drift")
    require(base_audit["candidate_lines"] == mc_orig["candidate_lines"] == 119, "Baseline candidate lines drift")
    require(
        base_audit["source_snapshot"] == blind_report["source_snapshot"] == mc_orig["source_snapshot"],
        "Source snapshot drift",
    )
    require(base_audit["snapshot"] == mc_orig["audit_snapshot"], "Baseline audit_snapshot drift")
    require(not base_audit["citation_failures"], f"Baseline citation failures: {base_audit['citation_failures']}")

    orig_inv = json.loads((ROOT / ORIG_ANALYST).read_bytes())
    succ_inv = json.loads((ROOT / SUCC_ANALYST).read_bytes())
    lineage = json.loads((ROOT / SUCC_LINEAGE).read_bytes())
    require(succ_inv["role"] == "analyst" and ma.nonblank(succ_inv["actor"]), "Invalid Analyst successor")
    require(succ_inv["source_snapshot"] == blind_report["source_snapshot"], "Successor source_snapshot drift")
    require(set(succ_inv["units"]) == set(scope_ids), "Successor scope mismatch")
    require(
        lineage["original_inventory"]["checksum"] == mc_orig["analyst_inventory_checksum"]
        and lineage["successor_inventory"]["checksum"] == SUCC_ANALYST_PIN
        and lineage["decision_checksum"] == PIN
        and lineage["baseline_manifest_checksum"] == pins[str(BASE)]
        and lineage["scope_file"]["checksum"] == pins[str(SCOPE_FILE)],
        "Lineage pin mismatch",
    )

    orig_ids = {entry["id"] for entries in orig_inv["units"].values() for entry in entries}
    require(len(orig_ids) == 98, f"Expected 98 original Analyst findings, found {len(orig_ids)}")
    require(set(lineage["old_to_new_mapping"]) == orig_ids, "Lineage old_to_new_mapping incomplete")

    analyst_findings = {}
    for pid, unit in blind_report["units"].items():
        covered = set()
        for entry in succ_inv["units"][pid]:
            fid = entry["id"]
            require(fid not in analyst_findings, f"Duplicate Analyst finding {fid}")
            analyst_findings[fid] = (pid, entry)
            covered.update(entry["lines"])
        require(covered == set(unit["source_lines"]), f"Incomplete Analyst line coverage on {pid}")
    require(len(analyst_findings) == 101, f"Expected 101 successor Analyst findings, found {len(analyst_findings)}")
    mapped_new = {nid for m in lineage["old_to_new_mapping"].values() for nid in m["new_ids"]}
    require(mapped_new == set(analyst_findings), "Lineage successor ID coverage mismatch")

    return (
        doc,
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


def plan(doc, graph, registry, passages_by_id, analyst_findings, live_evidence):
    labels = graph.node_labels()
    original = set(labels)
    registered = {r.values["id"]: r.values for r in registry.rows}
    require(len(graph.edges) == 1923, f"Expected 1923 baseline edges, found {len(graph.edges)}")
    require(len(graph.nodes) == 754, f"Expected 754 baseline nodes, found {len(graph.nodes)}")
    require(len(registry.rows) == 1049, f"Expected 1049 baseline registry rows, found {len(registry.rows)}")

    # Verify the 1 existing degree-0 activation (monster_kraken).
    require(set(ACTIVATE) <= registered.keys() - original, "Activation node drift")
    for nid, spec in ACTIVATE.items():
        cur = registered[nid]
        require(
            cur["degree"] == "0" and cur["kind"] == spec["kind"] and cur["label"] == spec["label"],
            f"Unexpected activation registry state on {nid}: {cur}",
        )
        labels[nid] = cur["label"]

    # Verify the 2 new ordinary registrations (rule_whirlpool, rule_skorgalds_grave).
    require(not (set(NEW_NODES) & (original | set(registered))), "Registration collision")
    require(
        [n["id"] for n in doc["canonical_migration"]["new_registrations"]] == list(NEW_NODES),
        "Decision new_registrations mismatch",
    )
    for nid, spec in NEW_NODES.items():
        labels[nid] = spec["label"]

    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    baseline_aids = {aid(e): i + 2 for i, e in enumerate(graph.edges)}
    require(len(baseline_aids) == len(graph.edges) == 1923, "Baseline assertion IDs not unique")
    shared_evidence_aids = {r["assertion_id"] for r in live_evidence}

    # --- 1. Validate all 6 exact compare-and-swap canonical row repairs ---
    dec_repairs = doc["canonical_migration"]["repairs"]
    require(len(dec_repairs) == 6, f"Expected 6 repairs in Decision, found {len(dec_repairs)}")
    repair_records = []
    repair_rows = []
    seen_repair_lines = set()
    for csv_row_num, rep in enumerate(dec_repairs, 1):
        line_no = int(rep["canonical_row"])
        require(line_no in REPAIR_BINDINGS and line_no not in seen_repair_lines, f"Unexpected repair line {line_no}")
        seen_repair_lines.add(line_no)
        bind = REPAIR_BINDINGS[line_no]
        require(rep["item"] == bind["item"], f"Repair item mismatch on L{line_no}")
        idx = line_no - 2
        current = dict(graph.edges[idx])
        before = dict(rep["before"])
        after = dict(rep["after"])
        require(current == before, f"Baseline L{line_no} drifted from Decision before-image")
        require(set(before) == set(after) == set(current), f"Column mismatch on L{line_no}")

        old_id = aid(before)
        new_id = aid(after)
        require(old_id == rep["old_assertion_id"], f"old_assertion_id mismatch on L{line_no}: {old_id}")
        require(new_id == rep["new_assertion_id"], f"new_assertion_id mismatch on L{line_no}: {new_id}")
        require(old_id != new_id, f"Repair L{line_no} did not change assertion identity")
        require(old_id not in shared_evidence_aids, f"Retired assertion {old_id} appears in shared evidence")
        require(new_id not in baseline_aids, f"Corrected assertion {new_id} already exists in baseline")

        # Enforce critical DEC-2026-0120 Q1 amendments verbatim.
        if line_no == 790:
            require(
                after["condition"] == "on first combat wound to susceptible mount or its rider"
                and new_id == "21877cfe53a090a7860e828897efa3a8feaa7c75ef5e34ce37dca0a1a48d4548",
                "L790 amendment drift",
            )
        if line_no == 70:
            require(
                after["condition"] == "on successful Constitution check upon hit point depletion"
                and new_id == "f8eefa8a5726e953e30406959c3a96278738ee70b5cabd336d5bb0b16e6b78e4",
                "L70 amendment drift",
            )

        _check_grain(after["aspect"], after["condition"], allow_first=(line_no == 790))
        if after["edge_type"] in vocab.derived_polarity:
            require(
                after["polarity"] == vocab.derived_polarity[after["edge_type"]] and after["polarity_basis"] == "derived",
                f"Repair L{line_no} derived polarity mismatch",
            )
        else:
            require(
                after["edge_type"] in vocab.authored_types and after["polarity_basis"] == "read",
                f"Repair L{line_no} authored polarity mismatch",
            )

        pid = bind["passage_id"]
        require(
            bind["finding_id"] in analyst_findings and analyst_findings[bind["finding_id"]][0] == pid,
            f"Repair finding mismatch on L{line_no}",
        )
        passage = passages_by_id[pid]
        _verify_heading_and_loc(passage, after["book"], after["page"], after["section"], after["status"])
        low = passage["text"].lower()
        for needle in bind["verbatim"]:
            require(needle in low, f"Repair verbatim {needle!r} missing in {pid}")

        delta = {k: (before[k], after[k]) for k in before if before[k] != after[k]}
        require(delta, f"No fields changed on L{line_no}")
        repair_rows.append(after)
        repair_records.append(
            dict(
                item=bind["item"],
                csv_row=csv_row_num,
                canonical_row=line_no,
                canonical_index=idx,
                source_passage_id=pid,
                analyst_finding=bind["finding_id"],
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

    require(len(repair_records) == 6, "Expected 6 validated repairs")

    # --- 2. Validate all 22 additive assertions ---
    add_with_specs = []
    seen_add_specs = set()
    by_book = {"SD": 0, "CS1": 0, "CS2": 0, "CS3": 0}
    for spec in ADDITIONS:
        (
            item,
            pid,
            book,
            page,
            section,
            source_id,
            edge_type,
            target_id,
            aspect,
            condition,
            polarity,
            polarity_basis,
            status,
            finding_id,
            remove_node,
            affected_node,
            _impact,
        ) = spec
        require(source_id != target_id, f"Self-edge forbidden: {source_id}")
        require(source_id in labels and target_id in labels, f"Unknown endpoint: {(source_id, target_id)}")
        for ep in (source_id, target_id):
            require(ep in original or ep in ACTIVATE or ep in NEW_NODES, f"Unapproved inactive endpoint: {ep}")
        # Enforce DEC-2026-0120 Q2, Q3, Q5, Q6 exclusions explicitly.
        require(
            pid != "shadowdark:CS3:hoard-of-the-sea-wolf-king:areas-1-29:22-stuck-raft"
            and "rule_stuck_raft" not in (source_id, target_id),
            "Q6 forbids S5 Stuck Raft edges or rule_stuck_raft node",
        )
        require(
            not (source_id == "abil_last_stand" and target_id == "rule_natural_twenty" and edge_type == "OVERRIDES"),
            "Q3 rejects abil_last_stand OVERRIDES rule_natural_twenty",
        )
        require(
            not (source_id == "rule_whirlpool" and target_id == "rule_sinking"),
            "Q5 rejects rule_whirlpool directly modifying rule_sinking",
        )
        require(edge_type != "OVERRIDES", f"DEC-2026-0120 authorizes zero new OVERRIDES: {finding_id}")
        require(
            finding_id in analyst_findings and analyst_findings[finding_id][0] == pid,
            f"Analyst finding mismatch: {finding_id}",
        )
        require({remove_node, affected_node} == {source_id, target_id}, f"Removal endpoints mismatch on {finding_id}")
        _check_grain(aspect, condition, allow_first=False)

        if edge_type in vocab.derived_polarity:
            require(
                polarity == vocab.derived_polarity[edge_type] and polarity_basis == "derived",
                f"Derived polarity mismatch on {finding_id}: {edge_type} -> {polarity}/{polarity_basis}",
            )
        else:
            require(edge_type in vocab.authored_types and polarity_basis == "read", f"Authored polarity mismatch on {finding_id}")

        passage = passages_by_id[pid]
        _verify_addition_source(spec, passage)
        skey = (pid, source_id, edge_type, target_id, aspect, condition)
        require(skey not in seen_add_specs, f"Duplicate addition spec: {skey}")
        seen_add_specs.add(skey)
        by_book[book] += 1

        row = dict(
            source_id=source_id,
            source_label=labels[source_id],
            edge_type=edge_type,
            target_id=target_id,
            target_label=labels[target_id],
            aspect=aspect,
            condition=condition,
            polarity=polarity,
            polarity_basis=polarity_basis,
            book=book,
            page=page,
            section=section,
            evidence="explicit_rule",
            **{"pass": "1"},
            status=status,
            supersession_basis="",
            general_rule_id="",
            review_flag="",
        )
        add_with_specs.append((spec, row))

    require(len(add_with_specs) == 22, f"Expected 22 additions, built {len(add_with_specs)}")
    require(by_book == {"SD": 3, "CS1": 0, "CS2": 13, "CS3": 6}, f"Book count mismatch: {by_book}")

    # Deterministic application order: existing/activated-endpoint additions first, then pending_additions touching NEW_NODES.
    add_with_specs.sort(key=lambda item: bool({item[1]["source_id"], item[1]["target_id"]} & NEW_NODES.keys()))
    ordered_add_specs = [item[0] for item in add_with_specs]
    add_rows = [item[1] for item in add_with_specs]

    # Combined 28-row CSV: rows 1..6 = compare-and-swap after-images, rows 7..25 = additions, rows 26..28 = pending_additions.
    csv_rows = repair_rows + add_rows
    require(len(csv_rows) == 28, f"Expected 28 CSV rows, built {len(csv_rows)}")

    # Verify projected graph assertion uniqueness (1,917 preserved + 6 repaired + 22 added = 1,945).
    projected_edges = [dict(e) for e in graph.edges]
    for rec in repair_records:
        projected_edges[rec["canonical_index"]] = dict(rec["after"])
    projected_edges.extend(add_rows)
    projected_aids = [aid(e) for e in projected_edges]
    require(len(projected_aids) == len(set(projected_aids)) == 1945, "Projected assertion ID collision")

    index = dict(additions=[], pending_additions=[], updates=[])
    for rec in repair_records:
        index["updates"].append(
            dict(
                csv_row=rec["csv_row"],
                canonical_row=rec["canonical_row"],
                ref=rec["old_assertion_id"],
                successor_ref=rec["new_assertion_id"],
                changes=rec["op_changes"],
            )
        )
    for offset, row in enumerate(add_rows, len(repair_rows) + 1):
        pending = bool({row["source_id"], row["target_id"]} & NEW_NODES.keys())
        index["pending_additions" if pending else "additions"].append(dict(csv_row=offset, ref=aid(row)))

    require(
        len(index["updates"]) == 6
        and len(index["additions"]) == 19
        and len(index["pending_additions"]) == 3,
        f"Unexpected operation_index counts: { {k: len(v) for k, v in index.items()} }",
    )
    ops = read_operations({"operation_index": index}, {}, len(csv_rows))
    require(
        ops.added_rows == list(range(7, 29)) and [u.csv_row for u in ops.updates] == list(range(1, 7)),
        "Operation index classification mismatch",
    )
    return repair_records, ordered_add_specs, add_rows, csv_rows, index


def project():
    (
        doc,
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
    repair_records, ordered_add_specs, add_rows, csv_rows, index = plan(
        doc, graph, registry, passages_by_id, analyst_findings, live_evidence
    )

    baseline_edges = [dict(e) for e in graph.edges]
    baseline_ids = [aid(e) for e in baseline_edges]
    old_nodes = {n["id"]: dict(n) for n in graph.nodes}
    old_reg = {r.values["id"]: dict(r.values) for r in registry.rows}

    # Apply the 2 new ordinary registrations to the in-memory registry.
    for nid, spec in NEW_NODES.items():
        registry.add(dict(id=nid, label=spec["label"], kind=spec["kind"], degree="0", roles="", subtype=""))
    meta = {r.values["id"]: r.values for r in registry.rows}
    meta.update(old_nodes)

    # Apply the 6 compare-and-swap repairs in place, then append the 22 additions.
    repaired_indices = {rec["canonical_index"] for rec in repair_records}
    for rec in repair_records:
        graph.edges[rec["canonical_index"]] = dict(rec["after"])
    # Verify all 1,917 untouched rows remain byte-equivalent in exact relative order.
    untouched_before = [e for i, e in enumerate(baseline_edges) if i not in repaired_indices]
    untouched_after = [e for i, e in enumerate(graph.edges) if i not in repaired_indices]
    require(len(untouched_before) == 1917 and untouched_before == untouched_after, "Untouched canonical rows drifted")

    graph.edges.extend(add_rows)
    projected_ids = [aid(e) for e in graph.edges]
    retired_ids = {rec["old_assertion_id"] for rec in repair_records}
    corrected_ids = {rec["new_assertion_id"] for rec in repair_records}
    added_ids = {aid(r) for r in add_rows}
    require(len(projected_ids) == len(set(projected_ids)) == 1945, "Projected assertion count mismatch")
    require(retired_ids.isdisjoint(projected_ids), "Retired assertion ID still active")
    require(corrected_ids <= set(projected_ids) and added_ids <= set(projected_ids), "Missing new assertion ID")
    require(len(set(baseline_ids) & set(projected_ids)) == 1917, "Preserved assertion count mismatch")

    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in meta.items()},
        {i: r["kind"] for i, r in meta.items()},
        {},
        tier2_enabled=False,
    )
    nodes = {n["id"]: dict(n, subtype=meta[n["id"]]["subtype"]) for n in rebuilt}
    added_node_ids = set(ACTIVATE) | set(NEW_NODES)
    require(nodes.keys() == old_nodes.keys() | added_node_ids, "Unexpected projected node set")
    graph.nodes = [nodes[i] for i in list(old_nodes) + sorted(added_node_ids)]

    touched = {
        ep
        for rec in repair_records
        for ep in (rec["before"]["source_id"], rec["before"]["target_id"], rec["after"]["source_id"], rec["after"]["target_id"])
    } | {e[k] for e in add_rows for k in ("source_id", "target_id")}
    require(touched == set(EXPECTED_DEGREES) and len(touched) == 28, f"Expected 28 affected endpoints, found {len(touched)}")
    require(touched - old_nodes.keys() == added_node_ids, "Unexpected newly active endpoints")
    for nid, expected_deg in EXPECTED_DEGREES.items():
        require(int(nodes[nid]["degree"]) == expected_deg, f"Degree mismatch on {nid}: {nodes[nid]['degree']} != {expected_deg}")
    for r in registry.rows:
        nid = r.values["id"]
        if nid in touched:
            r.values["degree"] = nodes[nid]["degree"]
        else:
            require(r.values == old_reg[nid], f"Unrelated registry row changed: {nid}")
    require(all(old_nodes[i] == nodes[i] for i in old_nodes.keys() - touched), "Unrelated canonical node changed")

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

    # Isolated projection stage: save projected graph/registry, rebuild 4 link sets & 45-record evidence,
    # verify parity with live shared evidence, and run mechanical_audit.scan.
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

        shared_passages = [p for p in all_passages if p["citation_code"] in retrieval.SHARED_BOOKS]
        evidence = retrieval.build_evidence(
            graph.edges, graph.node_labels(), shared_passages, include_shared_duration=True
        )
        # Match retrieval.py build --include-shared-duration verbatim (schema_version=1 + snapshot_sha256).
        ev_inputs = {
            "rulesets/shadowdark/canonical/edges_master.csv": hashlib.sha256(stage_paths.edges.read_bytes()).hexdigest(),
            "rulesets/shadowdark/canonical/nodes_master.csv": hashlib.sha256(stage_paths.nodes.read_bytes()).hexdigest(),
            "rulesets/shadowdark/canonical/graph.json": hashlib.sha256(stage_paths.graph_json.read_bytes()).hexdigest(),
            "books/shadowdark/sd/jsonl/passages.jsonl": hashlib.sha256(
                (stage_root / BOOKS / "sd/jsonl/passages.jsonl").read_bytes()
            ).hexdigest(),
            "books/shadowdark/cs1/jsonl/passages.jsonl": hashlib.sha256(
                (stage_root / BOOKS / "cs1/jsonl/passages.jsonl").read_bytes()
            ).hexdigest(),
        }
        ev_snapshot = hashlib.sha256(json.dumps(ev_inputs, sort_keys=True).encode()).hexdigest()
        for r in evidence:
            r.update(schema_version=1, snapshot_sha256=ev_snapshot)
        # Verify all 45 shared evidence records are preserved verbatim (except refreshed snapshot_sha256).
        strip_snap = lambda recs: [{k: v for k, v in rec.items() if k != "snapshot_sha256"} for rec in recs]
        require(
            strip_snap(evidence) == strip_snap(live_evidence),
            "Projected shared evidence records diverged from the 45 live records",
        )
        ev_text = retrieval._serialize(evidence)
        ev_path = stage_root / SD / "cross-book/assertion_evidence.jsonl"
        ev_path.parent.mkdir(parents=True, exist_ok=True)
        ev_path.write_text(ev_text, encoding="utf-8")
        projected_hashes["assertion_evidence.jsonl"] = digest(ev_path.read_bytes())

        proj_audit, _proj_graph_map = ma.scan(stage_root, "shadowdark", only=set(scope_ids), blind=False)
        require(not proj_audit["citation_failures"], f"Projected citation failures: {proj_audit['citation_failures']}")
        require(
            proj_audit["source_snapshot"] == ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)[0]["source_snapshot"],
            "Projected source_snapshot drift",
        )

    require(len(links_by_aid) == len(graph.edges) == 1945, "Missing projected links")
    require(retired_ids.isdisjoint(links_by_aid), "Retired assertion ID still present in projected link sidecars")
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

    # Build complete mechanical_coverage (all 101 Analyst findings: 28 proposed [6 repairs + 22 additions]
    # + 31 retained represented + 42 excluded) and expected_removal_tests (all 28 repair/addition cases).
    coverage = []
    expected_removal_tests = []
    accounted_findings = set()

    for rec in repair_records:
        pid = rec["source_passage_id"]
        row = rec["after"]
        new_id = rec["new_assertion_id"]
        require(links_by_aid[new_id] == pid, f"Projected link mismatch for repair {new_id}: {links_by_aid[new_id]} != {pid}")
        require(new_id in proj_audit["units"][pid]["selected"], f"Unselected repaired assertion {new_id} on {pid}")
        p = passages_by_id[pid]
        accounted_findings.add(rec["analyst_finding"])
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=row["page"],
                effect=row["aspect"],
                disposition="proposed",
                references=[new_id],
                basis=(
                    f"{rec['item']} repair L{rec['canonical_row']} ({rec['old_assertion_id'][:12]} -> {new_id[:12]}): "
                    f"{row['source_label']} {row['edge_type']} {row['target_label']} ({row['condition'] or row['aspect']})"
                ),
            )
        )
        expected_removal_tests.append(
            dict(
                kind="repair_revert",
                canonical_row=rec["canonical_row"],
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

    for spec, row in zip(ordered_add_specs, add_rows, strict=True):
        (
            item,
            pid,
            _book,
            page,
            _section,
            _source_id,
            edge_type,
            _target_id,
            aspect,
            condition,
            _pol,
            _pol_basis,
            _status,
            finding_id,
            remove_node,
            affected_node,
            impact,
        ) = spec
        row_aid = aid(row)
        require(links_by_aid[row_aid] == pid, f"Projected link mismatch for {row_aid}: {links_by_aid[row_aid]} != {pid}")
        require(row_aid in proj_audit["units"][pid]["selected"], f"Unselected proposed assertion {row_aid} on {pid}")
        p = passages_by_id[pid]
        accounted_findings.add(finding_id)
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=page,
                effect=aspect,
                disposition="proposed",
                references=[row_aid],
                basis=f"{item}: {row['source_label']} {edge_type} {row['target_label']} ({condition or aspect})",
            )
        )
        expected_removal_tests.append(
            dict(
                kind="addition_removal",
                source_ref=pid,
                analyst_finding=f"analyst/{finding_id}",
                effect=aspect,
                remove=remove_node,
                affected=affected_node,
                references=[row_aid],
                impact=impact,
            )
        )

    for pid, finding_id, match_keys in RETAINED_SCOPED_FINDINGS:
        require(
            finding_id in analyst_findings and analyst_findings[finding_id][0] == pid,
            f"Retained finding mismatch: {finding_id}",
        )
        refs = []
        bases = []
        pages = []
        for src, rel, dst, asp in match_keys:
            matches = [
                e
                for i, e in enumerate(baseline_edges)
                if i not in repaired_indices
                and e["source_id"] == src
                and e["edge_type"] == rel
                and e["target_id"] == dst
                and e["aspect"] == asp
            ]
            require(len(matches) == 1, f"Expected 1 retained baseline edge for {(src, rel, dst, asp)}, found {len(matches)}")
            m_edge = matches[0]
            refs.append(aid(m_edge))
            pages.append(m_edge["page"])
            bases.append(f"{m_edge['source_label']} {rel} {m_edge['target_label']} ({m_edge['condition'] or asp})")
        p = passages_by_id[pid]
        accounted_findings.add(finding_id)
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=pages[0],
                effect=analyst_findings[finding_id][1]["effect"],
                disposition="represented",
                references=refs,
                basis="Retained baseline: " + "; ".join(bases),
            )
        )

    for fid in sorted(analyst_findings):
        if fid in accounted_findings:
            continue
        pid, entry = analyst_findings[fid]
        p = passages_by_id[pid]
        eff_text = entry["effect"]
        low_eff = eff_text.lower()
        if "(numeric)" in low_eff:
            reason = "numeric"
        elif "(nonmechanical" in low_eff or "excluded nonmechanical" in low_eff:
            reason = "nonmechanical"
        elif "mention_only" in low_eff and "out_of_scope" not in low_eff:
            reason = "mention_only"
        else:
            reason = "out_of_scope"
        accounted_findings.add(fid)
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=str(p["page_start"]),
                effect=eff_text,
                disposition="excluded",
                basis=f"{reason}: {eff_text}",
            )
        )

    require(accounted_findings == set(analyst_findings), "Unaccounted Analyst findings")
    require(len(coverage) == 101, f"Expected 101 mechanical_coverage entries, found {len(coverage)}")
    require({c["source_ref"] for c in coverage} == set(scope_ids), "mechanical_coverage must cover all 13 scoped passages")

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
            projected_degree=int(nodes[nid]["degree"]),
            edges_depending_on_it=[aid(r) for r in add_rows if nid in (r["source_id"], r["target_id"])],
        )
        for nid, spec in NEW_NODES.items()
    ]
    registered_activations = [
        dict(
            id=nid,
            label=spec["label"],
            kind=spec["kind"],
            book=spec["book"],
            page=spec["page"],
            passage_id=spec["passage_id"],
            baseline_registry_degree=0,
            projected_degree=int(nodes[nid]["degree"]),
            edges_depending_on_it=[aid(r) for r in add_rows if nid in (r["source_id"], r["target_id"])],
        )
        for nid, spec in ACTIVATE.items()
    ]
    before_after_id_map = {rec["old_assertion_id"]: rec["new_assertion_id"] for rec in repair_records}
    return (
        repair_records,
        add_rows,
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
            registered_activations=registered_activations,
            before_after_id_map=before_after_id_map,
            analyst_evidence=dict(
                scope_file=str(SCOPE_FILE),
                scope_checksum=pins[str(SCOPE_FILE)],
                original_inventory=str(ORIG_ANALYST),
                original_inventory_checksum=pins[str(ORIG_ANALYST)],
                successor_inventory=str(SUCC_ANALYST),
                successor_inventory_checksum=SUCC_ANALYST_PIN,
                lineage=str(SUCC_LINEAGE),
                lineage_checksum=SUCC_LINEAGE_PIN,
                source_snapshot=proj_audit["source_snapshot"],
            ),
            projected_snapshots=dict(
                audit_snapshot=proj_audit["snapshot"],
                source_snapshot=proj_audit["source_snapshot"],
                files=projected_hashes,
            ),
            candidate_review=candidate_review,
            expected_removal_tests=expected_removal_tests,
            preserved_assertions=1917,
            repaired_assertions=len(repair_records),
            added_assertions=len(add_rows),
            projected_assertions=len(graph.edges),
            projected_nodes=len(nodes),
            projected_registry=len(registry.rows),
            affected_endpoints=len(touched),
            touched_nodes={i: {"before": old_nodes.get(i), "after": nodes[i]} for i in sorted(touched)},
        ),
    )


def outputs(projection, tests):
    repair_records, add_rows, csv_rows, index, coverage, summary = projection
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
            "revision",
            "supersedes",
        )
    }
    reg = base["baseline"]["nodes_registry"]
    canon = base["baseline"]["canonical_edges"]

    # Separate six-row comparison manifest pinned by SHA-256 in the GUP and validation report.
    repairs_doc = dict(
        schema_version="1.0",
        gup_id=GID,
        decision_id=KEY,
        decision_checksum=PIN,
        baseline_integration_id="INT-20261221-001",
        baseline_edges_path=canon["path"],
        baseline_edges_checksum=canon["checksum"],
        baseline_edges_rows=canon["rows"],
        preserved_untouched_rows=1917,
        repair_count=len(repair_records),
        before_after_id_map=summary["before_after_id_map"],
        repairs=[
            dict(
                item=r["item"],
                csv_row=r["csv_row"],
                canonical_row=r["canonical_row"],
                source_passage_id=r["source_passage_id"],
                analyst_finding=f"analyst/{r['analyst_finding']}",
                old_assertion_id=r["old_assertion_id"],
                new_assertion_id=r["new_assertion_id"],
                fields_changed=r["fields_changed"],
                changes=r["changes"],
                before=r["before"],
                after=r["after"],
            )
            for r in repair_records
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
        decision_inputs=[dict(id=KEY, path=str(DEC), checksum=PIN)],
        canonical_source=canon["path"],
        canonical_checksum=canon["checksum"],
        canonical_rows_read=canon["rows"],
        registry_source=reg["path"],
        registry_checksum=reg["checksum"],
        registry_rows_read=reg["rows"],
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=pins[str(BASE)],
        book_sources=summary["book_sources"],
        analyst_evidence=summary["analyst_evidence"],
    )

    canonical_changes = [
        dict(
            canonical_row=r["canonical_row"],
            kind="assertion_replacement",
            authority=KEY,
            item=r["item"],
            changes=r["changes"],
            touches_assertion_identity=True,
            retired_assertion_id=r["old_assertion_id"],
            successor_assertion_id=r["new_assertion_id"],
            source_passage_id=r["source_passage_id"],
            before=r["before"],
            after=r["after"],
            note=(
                f"{r['item']}: compare-and-swap L{r['canonical_row']} retiring "
                f"{r['old_assertion_id'][:12]} and establishing {r['new_assertion_id'][:12]} per {KEY}"
            ),
        )
        for r in repair_records
    ]
    assertion_replacements = [
        dict(
            item=r["item"],
            csv_row=r["csv_row"],
            canonical_row=r["canonical_row"],
            retired_assertion_id=r["old_assertion_id"],
            successor_assertion_id=r["new_assertion_id"],
            source_passage_id=r["source_passage_id"],
            fields_changed=r["fields_changed"],
        )
        for r in repair_records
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
            why_needed=spec["why_needed"],
            edges_depending_on_it=[aid(r) for r in add_rows if nid in (r["source_id"], r["target_id"])],
        )
        for nid, spec in NEW_NODES.items()
    ]
    activations = [
        dict(
            id=nid,
            label=spec["label"],
            kind=spec["kind"],
            baseline_registry_degree=0,
            why_needed=spec["why_needed"],
            edges_depending_on_it=[aid(r) for r in add_rows if nid in (r["source_id"], r["target_id"])],
        )
        for nid, spec in ACTIVATE.items()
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
        additions=[dict(csv_rows[e["csv_row"] - 1], ref=e["ref"]) for e in index["additions"]],
        pending_additions=[dict(csv_rows[e["csv_row"] - 1], ref=e["ref"]) for e in index["pending_additions"]],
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
        ),
        before_after_id_map=summary["before_after_id_map"],
        assertion_replacements=assertion_replacements,
        node_registrations=summary["node_registrations"],
        registered_activations=summary["registered_activations"],
        node_changes=dict(
            additions_proposed=proposals,
            activate_registered=activations,
            relabels=[],
            replacements=[],
        ),
        edge_changes=edge_changes,
        canonical_changes=canonical_changes,
        canonical_removals=[],
        operation_index=index,
        counts=dict(
            decisions=1,
            nodes_added=len(NEW_NODES),
            registered_activations=len(ACTIVATE),
            canonical_row_net_change=len(add_rows),
            rows_removed=0,
            edge_field_updates=0,
            assertion_replacements=len(repair_records),
            identity_changes=len(repair_records),
            additions=len(add_rows),
            fields_changed=sum(len(r["fields_changed"]) for r in repair_records),
        ),
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=(
                "Independently audit 6 identity-changing compare-and-swap row repairs (L733, L790, L55, "
                "L71, L70, L964), 22 additive assertions (3 Core SD, 13 CS2, 6 CS3 optional), 1 degree-0 "
                "activation (monster_kraken), 2 ordinary registrations (rule_whirlpool, rule_skorgalds_grave), "
                "and all 13 scoped passages under Mechanical Coverage 1.0 using an independently sealed blind "
                "reviewer.json before approving any rows."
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
