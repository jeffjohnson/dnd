"""Build the bounded additive Shadowdark M01-M06 & M08-M15 migration (DEC-2026-0119).

Never writes canonical data, registries, live sidecars, or evidence directories.
"""
from __future__ import annotations

import argparse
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
KEY = "DEC-2026-0119"
ESC_ID = "ESC-2026-12-21T14.16.43.575Z"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:00f5b675c0426a23f00e5cdab892cfd63720c5b3be7d79cb34d94845a78a56ae"
BASE = SD / "manifests/INT-20261220-005.json"
SCOPE_FILE = BOOKS / f"sd/artifacts/evidence/{ESC_ID}/scope.txt"
ORIG_ANALYST = BOOKS / f"sd/artifacts/evidence/{ESC_ID}/analyst.json"
SUCC_ANALYST = BOOKS / f"sd/artifacts/evidence/{KEY}/r01/analyst.json"
SUCC_LINEAGE = BOOKS / f"sd/artifacts/evidence/{KEY}/r01/lineage.json"
SUCC_ANALYST_PIN = "sha256:e8c83314806c243330413732a5c2b63f016a4697ff429d99a6c063e42690cac5"
SUCC_LINEAGE_PIN = "sha256:1bff91be09412f57599fac414c854afc1990cb3eec7584bd42df7d8061dd6d8f"

GID = f"GUP-MIG-{KEY}-r01"
GUP = BOOKS / f"sd/artifacts/gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")

NUMERIC_WORD_RE = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"first|second|third|fourth|fifth|double|triple|quadruple|half|twice)\b",
    re.I,
)

# Four new ordinary node registrations approved by DEC-2026-0119 (0 existing degree-0 activations).
NEW_NODES = {
    "tbl_knight_of_st_ydris_spells_known": {
        "label": "Knight of St. Ydris Spells Known by Spell Tier Table",
        "kind": "tbl",
        "book": "CS1",
        "page": "11",
        "passage_id": "shadowdark:CS1:characters:knight-of-st-ydris-class",
        "why_needed": (
            "Distinct Knight of St. Ydris known-spell progression table (CS1 p. 11) "
            "approved by DEC-2026-0119 Q1."
        ),
    },
    "tbl_witch_spells_known": {
        "label": "Witch Spells Known by Spell Tier Table",
        "kind": "tbl",
        "book": "CS1",
        "page": "15",
        "passage_id": "shadowdark:CS1:characters:witch",
        "why_needed": (
            "Distinct Witch known-spell progression table (CS1 p. 15) "
            "approved by DEC-2026-0119 Q1."
        ),
    },
    "rule_sinking": {
        "label": "Sinking",
        "kind": "rule",
        "book": "CS3",
        "page": "21",
        "passage_id": "shadowdark:CS3:gameplay:boats:sinking",
        "why_needed": (
            "Source-headed Sinking procedure (CS3 p. 21) with independent triggers, "
            "countdown, and vessel loss approved by DEC-2026-0119 Q2."
        ),
    },
    "rule_tinkering": {
        "label": "Tinkering",
        "kind": "rule",
        "book": "SD",
        "page": "114",
        "passage_id": "shadowdark:SD:the-game-master:traps",
        "why_needed": (
            "Source-named tinkering training competence for trap disabling (SD p. 114 TRAPS) "
            "approved by DEC-2026-0119 Q3 without inferring Background or Learning routes."
        ),
    },
}

# 56 authorized additive assertions: SD 3 core, CS1 22 optional, CS2 7 optional, CS3 24 optional.
# Tuple fields:
# (m_item, passage_id, book, page, section, source_id, edge_type, target_id,
#  aspect, condition, polarity, polarity_basis, status, analyst_finding_id,
#  remove_node, affected_node, removal_impact)
EFFECTS = [
    # --- M01 (SD +1 core) ---
    (
        "M01",
        "shadowdark:SD:magic:spells:power-word-kill",
        "SD",
        "67",
        "POWER WORD KILL",
        "spell_power_word_kill",
        "TRIGGERS",
        "rule_death",
        "instant death",
        "for eligible target that hears you",
        "inflicts",
        "read",
        "core",
        "a_pwk_instant_death_on_hearing",
        "rule_death",
        "spell_power_word_kill",
        "Re-evaluate Power Word Kill lethal outcome for an eligible target that hears the caster.",
    ),
    # --- M02-M03 (CS1 +10 optional) ---
    (
        "M02",
        "shadowdark:CS1:characters:knight-of-st-ydris-class",
        "CS1",
        "10",
        "KNIGHT OF ST. YDRIS CLASS",
        "class_knight_of_st_ydris",
        "GATES",
        "spell_witch_spells",
        "casting access",
        "",
        "enables",
        "derived",
        "optional",
        "a_kosy_witch_spell_access",
        "spell_witch_spells",
        "class_knight_of_st_ydris",
        "Re-evaluate Knight of St. Ydris class access to cast Witch spells.",
    ),
    (
        "M03",
        "shadowdark:CS1:characters:knight-of-st-ydris-class",
        "CS1",
        "10",
        "KNIGHT OF ST. YDRIS CLASS",
        "class_knight_of_st_ydris",
        "GATES",
        "tbl_knight_of_st_ydris_spells_known",
        "table applicability",
        "",
        "enables",
        "derived",
        "optional",
        "a_kosy_spells_known_table_gate",
        "tbl_knight_of_st_ydris_spells_known",
        "class_knight_of_st_ydris",
        "Re-evaluate Knight of St. Ydris class applicability of its Spells Known table.",
    ),
    (
        "M03",
        "shadowdark:CS1:characters:knight-of-st-ydris-class",
        "CS1",
        "11",
        "KNIGHT OF ST. YDRIS SPELLCASTING TABLE (WITCH SPELLS KNOWN BY SPELL TIER)",
        "exp_level",
        "FEEDS_INTO",
        "tbl_knight_of_st_ydris_spells_known",
        "character level row",
        "",
        "neutral",
        "derived",
        "optional",
        "a_kosy_spells_known_level_input",
        "exp_level",
        "tbl_knight_of_st_ydris_spells_known",
        "Re-evaluate character level row lookup in the Knight of St. Ydris Spells Known table.",
    ),
    (
        "M03",
        "shadowdark:CS1:characters:knight-of-st-ydris-class",
        "CS1",
        "11",
        "KNIGHT OF ST. YDRIS SPELLCASTING TABLE (WITCH SPELLS KNOWN BY SPELL TIER)",
        "rule_spell_tier",
        "FEEDS_INTO",
        "tbl_knight_of_st_ydris_spells_known",
        "spell tier column",
        "",
        "neutral",
        "derived",
        "optional",
        "a_kosy_spells_known_tier_input",
        "rule_spell_tier",
        "tbl_knight_of_st_ydris_spells_known",
        "Re-evaluate spell tier column lookup in the Knight of St. Ydris Spells Known table.",
    ),
    (
        "M03",
        "shadowdark:CS1:characters:knight-of-st-ydris-class",
        "CS1",
        "11",
        "KNIGHT OF ST. YDRIS SPELLCASTING TABLE (WITCH SPELLS KNOWN BY SPELL TIER)",
        "tbl_knight_of_st_ydris_spells_known",
        "CONSTRAINS",
        "spell_witch_spells",
        "known count",
        "for a Knight of St. Ydris",
        "governs",
        "read",
        "optional",
        "a_kosy_spells_known_constrains_witch_spells",
        "tbl_knight_of_st_ydris_spells_known",
        "spell_witch_spells",
        "Re-evaluate Knight of St. Ydris known Witch spells count limit.",
    ),
    (
        "M03",
        "shadowdark:CS1:characters:witch",
        "CS1",
        "14",
        "WITCH",
        "class_witch",
        "GATES",
        "tbl_witch_spells_known",
        "table applicability",
        "",
        "enables",
        "derived",
        "optional",
        "a_witch_spells_known_table_gate",
        "tbl_witch_spells_known",
        "class_witch",
        "Re-evaluate Witch class applicability of the Witch Spells Known table.",
    ),
    (
        "M03",
        "shadowdark:CS1:characters:witch",
        "CS1",
        "15",
        "WITCH SPELLCASTING TABLE (WITCH SPELLS KNOWN BY SPELL TIER)",
        "exp_level",
        "FEEDS_INTO",
        "tbl_witch_spells_known",
        "character level row",
        "",
        "neutral",
        "derived",
        "optional",
        "a_witch_spells_known_level_input",
        "exp_level",
        "tbl_witch_spells_known",
        "Re-evaluate character level row lookup in the Witch Spells Known table.",
    ),
    (
        "M03",
        "shadowdark:CS1:characters:witch",
        "CS1",
        "15",
        "WITCH SPELLCASTING TABLE (WITCH SPELLS KNOWN BY SPELL TIER)",
        "rule_spell_tier",
        "FEEDS_INTO",
        "tbl_witch_spells_known",
        "spell tier column",
        "",
        "neutral",
        "derived",
        "optional",
        "a_witch_spells_known_tier_input",
        "rule_spell_tier",
        "tbl_witch_spells_known",
        "Re-evaluate spell tier column lookup in the Witch Spells Known table.",
    ),
    (
        "M03",
        "shadowdark:CS1:characters:witch",
        "CS1",
        "15",
        "WITCH SPELLCASTING TABLE (WITCH SPELLS KNOWN BY SPELL TIER)",
        "tbl_witch_spells_known",
        "CONSTRAINS",
        "spell_witch_spells",
        "known count",
        "for a Witch",
        "governs",
        "read",
        "optional",
        "a_witch_spells_known_constrains_witch_spells",
        "tbl_witch_spells_known",
        "spell_witch_spells",
        "Re-evaluate Witch known Witch spells count limit.",
    ),
    (
        "M03",
        "shadowdark:CS1:characters:witch",
        "CS1",
        "15",
        "WITCH TALENTS TABLE",
        "tbl_witch_talents",
        "MODIFIES",
        "tbl_witch_spells_known",
        "known count",
        "when rolled",
        "improves",
        "read",
        "optional",
        "a_witch_talents_additional_spell_known",
        "tbl_witch_spells_known",
        "tbl_witch_talents",
        "Re-evaluate Witch Talents Table additional witch spell known increase.",
    ),
    # --- M04 (CS3 +3 optional) ---
    (
        "M04",
        "shadowdark:CS3:characters:seer-class",
        "CS3",
        "12",
        "SEER CLASS",
        "class_seer",
        "GATES",
        "tbl_seer_spells_known",
        "table applicability",
        "",
        "enables",
        "derived",
        "optional",
        "a_seer_spells_known_table_gate",
        "tbl_seer_spells_known",
        "class_seer",
        "Re-evaluate Seer class applicability of the Seer Spells Known table.",
    ),
    (
        "M04",
        "shadowdark:CS3:characters:seer-class",
        "CS3",
        "13",
        "SEER SPELLS KNOWN BY SPELL TIER TABLE",
        "tbl_seer_spells_known",
        "CONSTRAINS",
        "spell_seer_spells",
        "known count",
        "",
        "governs",
        "read",
        "optional",
        "a_seer_spells_known_constrains_seer_spells",
        "tbl_seer_spells_known",
        "spell_seer_spells",
        "Re-evaluate Seer known Seer spells count limit.",
    ),
    (
        "M04",
        "shadowdark:CS3:characters:seer-class",
        "CS3",
        "12",
        "SEER TALENTS TABLE",
        "tbl_seer_talents",
        "MODIFIES",
        "tbl_seer_spells_known",
        "known count",
        "when rolled",
        "improves",
        "read",
        "optional",
        "a_seer_talents_additional_spell_known",
        "tbl_seer_spells_known",
        "tbl_seer_talents",
        "Re-evaluate Seer Talents Table additional seer spell known increase.",
    ),
    # --- M05 (CS1 +7 optional) ---
    (
        "M05",
        "shadowdark:CS1:characters:warlock-class",
        "CS1",
        "12",
        "WARLOCK CLASS",
        "abil_patron",
        "FEEDS_INTO",
        "abil_patron_boon",
        "boon table selection",
        "",
        "neutral",
        "derived",
        "optional",
        "a_warlock_patron_determines_boon_table",
        "abil_patron",
        "abil_patron_boon",
        "Re-evaluate chosen Patron supplying which Patron Boon table is rolled.",
    ),
    (
        "M05",
        "shadowdark:CS1:characters:warlock-class",
        "CS1",
        "12",
        "WARLOCK CLASS",
        "abil_patron",
        "CONSTRAINS",
        "abil_patron_boon",
        "boon withholding",
        "when displeased patron withholds gifts",
        "negates",
        "read",
        "optional",
        "a_warlock_patron_withholding",
        "abil_patron",
        "abil_patron_boon",
        "Re-evaluate discretionary loss of Patron Boon talents when patron is displeased.",
    ),
    (
        "M05",
        "shadowdark:CS1:characters:warlock-class",
        "CS1",
        "12",
        "WARLOCK CLASS",
        "exp_level_one",
        "GATES",
        "abil_patron_boon",
        "starting patron boon",
        "for a Warlock",
        "enables",
        "derived",
        "optional",
        "a_warlock_level_one_patron_boon",
        "exp_level_one",
        "abil_patron_boon",
        "Re-evaluate starting Patron Boon grant at first level for a Warlock.",
    ),
    (
        "M05",
        "shadowdark:CS1:characters:warlock-class",
        "CS1",
        "12",
        "WARLOCK CLASS",
        "abil_patron_boon",
        "ALTERNATIVE_TO",
        "tbl_warlock_talents",
        "talent roll table",
        "when gaining a talent roll",
        "neutral",
        "derived",
        "optional",
        "a_warlock_patron_boon_alternative_to_talents_table",
        "tbl_warlock_talents",
        "abil_patron_boon",
        "Re-evaluate substituting Patron Boon table for Warlock Talents table on talent rolls.",
    ),
    (
        "M05",
        "shadowdark:CS1:characters:warlock-class",
        "CS1",
        "12",
        "WARLOCK CLASS",
        "rule_talent_roll",
        "GATES",
        "abil_patron_boon",
        "alternative boon roll",
        "when Warlock chooses Patron Boon table",
        "enables",
        "derived",
        "optional",
        "a_warlock_talent_roll_gates_patron_boon",
        "rule_talent_roll",
        "abil_patron_boon",
        "Re-evaluate talent roll gating optional roll on the Patron Boon table.",
    ),
    (
        "M05",
        "shadowdark:CS1:characters:warlock-class",
        "CS1",
        "12",
        "WARLOCK TALENTS TABLE",
        "tbl_warlock_talents",
        "TRIGGERS",
        "abil_patron_boon",
        "any patron boon",
        "when rolled",
        "enables",
        "read",
        "optional",
        "a_warlock_talents_table_any_patron_boon",
        "tbl_warlock_talents",
        "abil_patron_boon",
        "Re-evaluate Warlock Talents Table roll granting a Patron Boon from any patron.",
    ),
    (
        "M05",
        "shadowdark:CS1:characters:warlock-class",
        "CS1",
        "12",
        "WARLOCK TALENTS TABLE",
        "tbl_warlock_talents",
        "TRIGGERS",
        "abil_patron_boon",
        "boon choice",
        "when rolled",
        "enables",
        "read",
        "optional",
        "a_warlock_talents_table_choice_of_two_boons",
        "tbl_warlock_talents",
        "abil_patron_boon",
        "Re-evaluate Warlock Talents Table roll offering a choice among rolled Patron Boons.",
    ),
    # --- M06 (CS2 +2 optional) ---
    (
        "M06",
        "shadowdark:CS2:characters:pit-fighter-class",
        "CS2",
        "12",
        "PIT FIGHTER CLASS",
        "abil_flourish",
        "MODIFIES",
        "rule_hit_points",
        "hit point recovery",
        "when hitting an enemy with a melee attack",
        "improves",
        "read",
        "optional",
        "a_pitfighter_flourish_hp_recovery",
        "rule_hit_points",
        "abil_flourish",
        "Re-evaluate Flourish hit point recovery when hitting an enemy in melee.",
    ),
    (
        "M06",
        "shadowdark:CS2:characters:pit-fighter-class",
        "CS2",
        "12",
        "PIT FIGHTER CLASS",
        "cbt_melee_attack",
        "GATES",
        "abil_flourish",
        "healing activation",
        "when hitting an enemy",
        "enables",
        "derived",
        "optional",
        "a_pitfighter_flourish_melee_hit_gate",
        "cbt_melee_attack",
        "abil_flourish",
        "Re-evaluate melee attack hit on an enemy gating Flourish activation.",
    ),
    # --- M08 (CS3 +4 optional) ---
    (
        "M08",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "abil_seafarer",
        "MODIFIES",
        "rule_navigation",
        "navigation check advantage",
        "when navigating boats",
        "improves",
        "read",
        "optional",
        "a_seawolf_seafarer_navigation_advantage",
        "rule_navigation",
        "abil_seafarer",
        "Re-evaluate Seafarer advantage on boat navigation checks.",
    ),
    (
        "M08",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "abil_seafarer",
        "MODIFIES",
        "rule_check",
        "crewing check advantage",
        "when crewing boats",
        "improves",
        "read",
        "optional",
        "a_seawolf_seafarer_crewing_check_advantage",
        "rule_check",
        "abil_seafarer",
        "Re-evaluate Seafarer advantage on boat crewing checks.",
    ),
    (
        "M08",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "rule_boats",
        "GATES",
        "abil_seafarer",
        "boat applicability",
        "when navigating or crewing boats",
        "enables",
        "derived",
        "optional",
        "a_seawolf_seafarer_boats_gate",
        "rule_boats",
        "abil_seafarer",
        "Re-evaluate boat activity gating Seafarer check advantage.",
    ),
    (
        "M08",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "rule_advantage",
        "FEEDS_INTO",
        "abil_seafarer",
        "boat check advantage",
        "when navigating or crewing boats",
        "neutral",
        "derived",
        "optional",
        "a_seawolf_seafarer_advantage_input",
        "rule_advantage",
        "abil_seafarer",
        "Re-evaluate shared Advantage mechanic feeding into Seafarer boat navigation or crewing checks.",
    ),
    # --- M09 (CS3 +7 optional) ---
    (
        "M09",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "rule_resting",
        "GATES",
        "abil_old_gods",
        "alignment selection",
        "after completing a rest",
        "enables",
        "derived",
        "optional",
        "a_seawolf_old_gods_rest_selection_gate",
        "rule_resting",
        "abil_old_gods",
        "Re-evaluate completing a rest gating Old Gods daily alignment selection.",
    ),
    (
        "M09",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "rule_resting",
        "CONSTRAINS",
        "abil_old_gods",
        "benefit duration",
        "until completing next rest",
        "governs",
        "read",
        "optional",
        "a_seawolf_old_gods_rest_duration_boundary",
        "rule_resting",
        "abil_old_gods",
        "Re-evaluate expiry of Old Gods benefits upon completing the next rest.",
    ),
    (
        "M09",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "abil_old_gods",
        "MODIFIES",
        "rule_hit_points",
        "hit point recovery",
        "when aligned with Odin and killing an enemy",
        "improves",
        "read",
        "optional",
        "a_seawolf_old_gods_odin_hp_recovery",
        "rule_hit_points",
        "abil_old_gods",
        "Re-evaluate Odin hit point recovery on killing an enemy.",
    ),
    (
        "M09",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "rule_death",
        "TRIGGERS",
        "abil_old_gods",
        "Odin healing trigger",
        "when killing an enemy while aligned with Odin",
        "enables",
        "read",
        "optional",
        "a_seawolf_old_gods_odin_kill_trigger",
        "rule_death",
        "abil_old_gods",
        "Re-evaluate enemy death triggering Odin hit point recovery.",
    ),
    (
        "M09",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "abil_old_gods",
        "MODIFIES",
        "rule_hiding_and_sneaking",
        "stealth check advantage",
        "while aligned with Loki",
        "improves",
        "read",
        "optional",
        "a_seawolf_old_gods_loki_stealth_advantage",
        "rule_hiding_and_sneaking",
        "abil_old_gods",
        "Re-evaluate Loki advantage on sneaking and hiding checks.",
    ),
    (
        "M09",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "abil_old_gods",
        "MODIFIES",
        "rule_check",
        "deception check advantage",
        "to lie while aligned with Loki",
        "improves",
        "read",
        "optional",
        "a_seawolf_old_gods_loki_lying_advantage",
        "rule_check",
        "abil_old_gods",
        "Re-evaluate Loki advantage on checks to lie.",
    ),
    (
        "M09",
        "shadowdark:CS3:characters:sea-wolf-class",
        "CS3",
        "10",
        "SEA WOLF CLASS",
        "rule_advantage",
        "FEEDS_INTO",
        "abil_old_gods",
        "Loki check advantage",
        "to lie, sneak, or hide while aligned with Loki",
        "neutral",
        "derived",
        "optional",
        "a_seawolf_old_gods_loki_advantage_input",
        "rule_advantage",
        "abil_old_gods",
        "Re-evaluate shared Advantage mechanic feeding into Old Gods only for Loki lying, sneaking, or hiding checks.",
    ),
    # --- M10 (SD +2 core) ---
    (
        "M10",
        "shadowdark:SD:the-game-master:traps",
        "SD",
        "114",
        "TRAPS",
        "rule_tinkering",
        "GATES",
        "rule_traps",
        "disabling access",
        "when trained in tinkering",
        "enables",
        "derived",
        "core",
        "a_traps_tinkering_disabling_access",
        "rule_tinkering",
        "rule_traps",
        "Re-evaluate trained tinkering competence granting trap disabling or circumventing access independently of Thief.",
    ),
    (
        "M10",
        "shadowdark:SD:the-game-master:traps",
        "SD",
        "114",
        "TRAPS",
        "rule_check",
        "EXCLUDED_FROM",
        "rule_traps",
        "unpressured disabling",
        "with enough time and reasonable method",
        "negates",
        "derived",
        "core",
        "a_traps_unpressured_automatic_disabling",
        "rule_check",
        "rule_traps",
        "Re-evaluate automatic routine trap disabling without a check given enough time and a reasonable method.",
    ),
    # --- M11 (CS2 +5 optional) ---
    (
        "M11",
        "shadowdark:CS2:gameplay:mounts",
        "CS2",
        "28",
        "MOVEMENT",
        "abil_constitution",
        "FEEDS_INTO",
        "rule_mounts",
        "push travel distance",
        "when pushing mount",
        "neutral",
        "derived",
        "optional",
        "a_mounts_push_con_distance_input",
        "abil_constitution",
        "rule_mounts",
        "Re-evaluate mount Constitution bonus feeding extra daily hex distance when pushing a mount.",
    ),
    (
        "M11",
        "shadowdark:CS2:gameplay:mounts",
        "CS2",
        "28",
        "MOVEMENT",
        "abil_constitution",
        "FEEDS_INTO",
        "rule_mounts",
        "push endurance check",
        "when pushing mount",
        "neutral",
        "derived",
        "optional",
        "a_mounts_push_con_check_input",
        "abil_constitution",
        "rule_mounts",
        "Re-evaluate mount Constitution stat feeding the endurance check when pushing a mount.",
    ),
    (
        "M11",
        "shadowdark:CS2:gameplay:mounts",
        "CS2",
        "28",
        "MOVEMENT",
        "rule_mounts",
        "TRIGGERS",
        "rule_check",
        "push endurance check",
        "when pushing mount",
        "neutral",
        "read",
        "optional",
        "a_mounts_push_triggers_check",
        "rule_check",
        "rule_mounts",
        "Re-evaluate endurance check triggered when pushing a mount.",
    ),
    (
        "M11",
        "shadowdark:CS2:gameplay:mounts",
        "CS2",
        "28",
        "MOVEMENT",
        "rule_mounts",
        "MODIFIES",
        "rule_difficulty_class",
        "push check difficulty",
        "for consecutive days of pushing mount",
        "worsens",
        "read",
        "optional",
        "a_mounts_push_consecutive_dc_escalation",
        "rule_difficulty_class",
        "rule_mounts",
        "Re-evaluate escalating push check difficulty across consecutive days of pushing a mount.",
    ),
    (
        "M11",
        "shadowdark:CS2:gameplay:mounts",
        "CS2",
        "28",
        "MOVEMENT",
        "rule_mounts",
        "CONSTRAINS",
        "rule_overland_travel",
        "next day travel loss",
        "on failed mount push check",
        "negates",
        "read",
        "optional",
        "a_mounts_push_failed_next_day_travel_loss",
        "rule_overland_travel",
        "rule_mounts",
        "Re-evaluate inability of a pushed mount to travel the next day after failing the push check.",
    ),
    # --- M12 (CS3 +7 optional) ---
    (
        "M12",
        "shadowdark:CS3:gameplay:boats:sinking",
        "CS3",
        "21",
        "SINKING",
        "rule_hit_points",
        "TRIGGERS",
        "rule_sinking",
        "boat sinking",
        "when boat hit points are depleted",
        "inflicts",
        "read",
        "optional",
        "a_sinking_zero_hp_trigger",
        "rule_hit_points",
        "rule_sinking",
        "Re-evaluate boat hit point depletion independently triggering Sinking.",
    ),
    (
        "M12",
        "shadowdark:CS3:gameplay:boats:sinking",
        "CS3",
        "21",
        "SINKING",
        "rule_boats",
        "TRIGGERS",
        "rule_sinking",
        "capsized sinking",
        "when boat is capsized",
        "inflicts",
        "read",
        "optional",
        "a_sinking_capsized_trigger",
        "rule_boats",
        "rule_sinking",
        "Re-evaluate boat capsizing independently triggering Sinking.",
    ),
    (
        "M12",
        "shadowdark:CS3:gameplay:boats:sinking",
        "CS3",
        "21",
        "SINKING",
        "rule_round",
        "FEEDS_INTO",
        "rule_sinking",
        "sinking countdown",
        "",
        "neutral",
        "derived",
        "optional",
        "a_sinking_round_countdown",
        "rule_round",
        "rule_sinking",
        "Re-evaluate round countdown measuring how long a boat takes to sink.",
    ),
    (
        "M12",
        "shadowdark:CS3:gameplay:boats:sinking",
        "CS3",
        "21",
        "SINKING",
        "rule_sinking",
        "CONSTRAINS",
        "rule_boats",
        "vessel loss",
        "when sinking countdown expires",
        "negates",
        "read",
        "optional",
        "a_sinking_vessel_loss",
        "rule_sinking",
        "rule_boats",
        "Re-evaluate loss of the vessel once the Sinking countdown expires.",
    ),
    (
        "M12",
        "shadowdark:CS3:the-isles-of-andrik:seasons-and-sea-travel:wind",
        "CS3",
        "38",
        "WIND",
        "tbl_wind",
        "TRIGGERS",
        "rule_sinking",
        "tempest sinking hazard",
        "when tempest sinking hazard occurs",
        "inflicts",
        "read",
        "optional",
        "a_wind_tempest_triggers_sinking",
        "tbl_wind",
        "rule_sinking",
        "Re-evaluate conditional Tempest daily sinking chance triggering Sinking when the hazard occurs.",
    ),
    (
        "M12",
        "shadowdark:CS3:gameplay:boats:boat-features",
        "CS3",
        "21",
        "BOAT FEATURES",
        "rule_boats",
        "TRIGGERS",
        "rule_check",
        "righting check",
        "when attempting to right a capsized boat",
        "neutral",
        "read",
        "optional",
        "a_boat_features_righting_capsized_check",
        "rule_check",
        "rule_boats",
        "Re-evaluate check required when attempting to right an overturned capsized boat.",
    ),
    (
        "M12",
        "shadowdark:CS3:gameplay:boats:boat-features",
        "CS3",
        "21",
        "BOAT FEATURES",
        "abil_strength",
        "FEEDS_INTO",
        "rule_boats",
        "righting check",
        "when attempting to right a capsized boat",
        "neutral",
        "derived",
        "optional",
        "a_boat_features_righting_strength_input",
        "abil_strength",
        "rule_boats",
        "Re-evaluate Strength feeding the check when attempting to right a capsized boat.",
    ),
    # --- M13 (CS1 +4 optional) ---
    (
        "M13",
        "shadowdark:CS1:magic:spells:finger-of-death",
        "CS1",
        "31",
        "FINGER OF DEATH",
        "exp_level",
        "CONSTRAINS",
        "spell_finger_of_death",
        "target level",
        "",
        "governs",
        "read",
        "optional",
        "a_fod_target_level_eligibility",
        "exp_level",
        "spell_finger_of_death",
        "Re-evaluate target creature level eligibility constraint on Finger of Death.",
    ),
    (
        "M13",
        "shadowdark:CS1:magic:spells:finger-of-death",
        "CS1",
        "31",
        "FINGER OF DEATH",
        "spell_finger_of_death",
        "TRIGGERS",
        "rule_death",
        "instant death",
        "for eligible touched target",
        "inflicts",
        "read",
        "optional",
        "a_fod_instant_death_effect",
        "rule_death",
        "spell_finger_of_death",
        "Re-evaluate touch-dependent instant death triggered by Finger of Death.",
    ),
    (
        "M13",
        "shadowdark:CS1:magic:spells:finger-of-death",
        "CS1",
        "31",
        "FINGER OF DEATH",
        "spell_finger_of_death",
        "TRIGGERS",
        "rule_critical_failure",
        "failed casting",
        "when the casting check fails",
        "inflicts",
        "read",
        "optional",
        "a_fod_failed_casting_critical_failure",
        "rule_critical_failure",
        "spell_finger_of_death",
        "Re-evaluate treating a failed Finger of Death spellcasting check as a critical failure.",
    ),
    (
        "M13",
        "shadowdark:CS1:magic:spells:finger-of-death",
        "CS1",
        "31",
        "FINGER OF DEATH",
        "rule_disadvantage",
        "FEEDS_INTO",
        "spell_finger_of_death",
        "mishap roll",
        "",
        "neutral",
        "derived",
        "optional",
        "a_fod_mishap_disadvantage",
        "rule_disadvantage",
        "spell_finger_of_death",
        "Re-evaluate rolling Finger of Death mishap with disadvantage.",
    ),
    # --- M14 (CS1 +1, CS3 +1 optional) ---
    (
        "M14",
        "shadowdark:CS1:magic:spells:moonbeam",
        "CS1",
        "32",
        "MOONBEAM",
        "spell_moonbeam",
        "TRIGGERS",
        "rule_damage",
        "moonlight ray",
        "",
        "inflicts",
        "read",
        "optional",
        "a_moonbeam_direct_damage",
        "rule_damage",
        "spell_moonbeam",
        "Re-evaluate Moonbeam direct damage effect.",
    ),
    (
        "M14",
        "shadowdark:CS3:magic:seer-spells:thors-thunder",
        "CS3",
        "34",
        "THORʼS THUNDER",
        "spell_thors_thunder",
        "TRIGGERS",
        "rule_damage",
        "lightning bolt",
        "",
        "inflicts",
        "read",
        "optional",
        "a_thors_thunder_direct_damage",
        "rule_damage",
        "spell_thors_thunder",
        "Re-evaluate Thor's Thunder direct lightning damage effect.",
    ),
    # --- M15 (CS3 +2 optional) ---
    (
        "M15",
        "shadowdark:CS3:magic:seer-spells:world-serpent",
        "CS3",
        "35",
        "WORLD SERPENT",
        "spell_world_serpent",
        "MODIFIES",
        "cbt_damage_roll",
        "ordinary attack damage",
        "on target ordinary attacks while active",
        "improves",
        "read",
        "optional",
        "a_world_serpent_ordinary_damage_multiplier",
        "cbt_damage_roll",
        "spell_world_serpent",
        "Re-evaluate World Serpent damage amplification on target ordinary attacks while active.",
    ),
    (
        "M15",
        "shadowdark:CS3:magic:seer-spells:world-serpent",
        "CS3",
        "35",
        "WORLD SERPENT",
        "spell_world_serpent",
        "MODIFIES",
        "rule_critical_success",
        "critical hit damage",
        "on target critical hits while active",
        "improves",
        "read",
        "optional",
        "a_world_serpent_critical_hit_damage_multiplier",
        "rule_critical_success",
        "spell_world_serpent",
        "Re-evaluate World Serpent critical-hit damage amplification on target attacks while active.",
    ),
]

# 36 retained baseline represented findings inside the 17-passage scope.
# Each entry maps an Analyst finding ID to its passage_id and baseline (source_id, edge_type, target_id, aspect) key(s).
RETAINED_SCOPED_FINDINGS = [
    ("shadowdark:CS1:characters:warlock-class", "a_warlock_patron_access", [("class_warlock", "GATES", "abil_patron", "benefit access")]),
    ("shadowdark:CS1:characters:warlock-class", "a_warlock_patron_boon_access", [("class_warlock", "GATES", "abil_patron_boon", "benefit access")]),
    ("shadowdark:CS1:characters:witch", "a_witch_spell_access_represented", [
        ("class_witch", "GATES", "spell_witch_spells", "casting access"),
        ("spell_witch_spells", "RESOLVED_BY", "rule_spellcasting_check", "casting resolution"),
    ]),
    ("shadowdark:CS1:magic:spells:finger-of-death", "a_fod_class_classification", [("spell_finger_of_death", "CLASSIFIED_AS", "class_witch", "casting class")]),
    ("shadowdark:CS1:magic:spells:finger-of-death", "a_fod_tier_classification", [("spell_finger_of_death", "CLASSIFIED_AS", "rule_spell_tier_5", "spell tier")]),
    ("shadowdark:CS1:magic:spells:moonbeam", "a_moonbeam_class_classification", [("spell_moonbeam", "CLASSIFIED_AS", "class_witch", "casting class")]),
    ("shadowdark:CS1:magic:spells:moonbeam", "a_moonbeam_tier_classification", [("spell_moonbeam", "CLASSIFIED_AS", "rule_spell_tier_4", "spell tier")]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pitfighter_flourish_access", [("class_pit_fighter", "GATES", "abil_flourish", "benefit access")]),
    ("shadowdark:CS2:characters:pit-fighter-class", "a_pitfighter_talents_flourish_scaling", [("tbl_pit_fighter_talents", "MODIFIES", "abil_flourish", "healing amount")]),
    ("shadowdark:CS2:gameplay:mounts", "a_mounts_push_extra_hexes", [("rule_mounts", "MODIFIES", "rule_overland_travel", "overland hex travel")]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_seawolf_seafarer_access", [("class_sea_wolf", "GATES", "abil_seafarer", "benefit access")]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_seawolf_old_gods_access_and_deity_pointers", [("class_sea_wolf", "GATES", "abil_old_gods", "benefit access")]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_seawolf_old_gods_freya_token_grant_represented", [("abil_old_gods", "MODIFIES", "rule_luck_token", "token grant")]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_seawolf_old_gods_freya_token_bonus_represented", [("abil_old_gods", "MODIFIES", "rule_luck_token", "token roll bonus")]),
    ("shadowdark:CS3:characters:sea-wolf-class", "a_seawolf_talents_old_gods_duality", [("tbl_sea_wolf_talents", "MODIFIES", "abil_old_gods", "duality bonus")]),
    ("shadowdark:CS3:characters:seer-class", "a_seer_destined_luck_token_represented", [
        ("abil_destined", "MODIFIES", "rule_luck_token", "token roll bonus"),
        ("class_seer", "GATES", "abil_destined", "benefit access"),
    ]),
    ("shadowdark:CS3:characters:seer-class", "a_seer_omen_luck_token_represented", [
        ("abil_omen", "MODIFIES", "rule_luck_token", "token grant"),
        ("class_seer", "GATES", "abil_omen", "benefit access"),
    ]),
    ("shadowdark:CS3:characters:seer-class", "a_seer_spell_access_represented", [
        ("class_seer", "GATES", "spell_seer_spells", "casting access"),
        ("spell_seer_spells", "RESOLVED_BY", "rule_spellcasting_check", "casting resolution"),
    ]),
    ("shadowdark:CS3:characters:seer-class", "a_seer_spells_known_level_input_represented", [("exp_level", "FEEDS_INTO", "tbl_seer_spells_known", "character level row")]),
    ("shadowdark:CS3:characters:seer-class", "a_seer_spells_known_tier_input_represented", [("rule_spell_tier", "FEEDS_INTO", "tbl_seer_spells_known", "spell tier column")]),
    ("shadowdark:CS3:gameplay:boats:boat-features", "a_boat_features_unseaworthy_capsizing_hazard", [("rule_boats", "CONSTRAINS", "rule_overland_travel", "capsizing hazard")]),
    ("shadowdark:CS3:magic:seer-spells:thors-thunder", "a_thors_thunder_class_classification", [("spell_thors_thunder", "CLASSIFIED_AS", "class_seer", "casting class")]),
    ("shadowdark:CS3:magic:seer-spells:thors-thunder", "a_thors_thunder_tier_classification", [("spell_thors_thunder", "CLASSIFIED_AS", "rule_spell_tier_4", "spell tier")]),
    ("shadowdark:CS3:magic:seer-spells:world-serpent", "a_world_serpent_class_classification", [("spell_world_serpent", "CLASSIFIED_AS", "class_seer", "casting class")]),
    ("shadowdark:CS3:magic:seer-spells:world-serpent", "a_world_serpent_tier_classification", [("spell_world_serpent", "CLASSIFIED_AS", "rule_spell_tier_5", "spell tier")]),
    ("shadowdark:CS3:magic:seer-spells:world-serpent", "a_world_serpent_focus_duration_represented", [("rule_focus", "FEEDS_INTO", "spell_world_serpent", "sustained duration")]),
    ("shadowdark:CS3:the-isles-of-andrik:seasons-and-sea-travel:wind", "a_wind_tempest_boat_sinking_hazard_represented", [("tbl_wind", "MODIFIES", "rule_boats", "boat sinking hazard")]),
    ("shadowdark:SD:magic:spells:power-word-kill", "a_pwk_class_classification", [("spell_power_word_kill", "CLASSIFIED_AS", "class_wizard", "casting class")]),
    ("shadowdark:SD:magic:spells:power-word-kill", "a_pwk_tier_classification", [("spell_power_word_kill", "CLASSIFIED_AS", "rule_spell_tier_5", "spell tier")]),
    ("shadowdark:SD:magic:spells:power-word-kill", "a_pwk_target_level_eligibility_represented", [("exp_level", "CONSTRAINS", "spell_power_word_kill", "target level")]),
    ("shadowdark:SD:magic:spells:power-word-kill", "a_pwk_failed_casting_critical_failure_represented", [("spell_power_word_kill", "TRIGGERS", "rule_critical_failure", "failed casting")]),
    ("shadowdark:SD:magic:spells:power-word-kill", "a_pwk_mishap_disadvantage_represented", [("rule_disadvantage", "FEEDS_INTO", "spell_power_word_kill", "mishap roll")]),
    ("shadowdark:SD:the-game-master:traps", "a_traps_effect_avoidance_check_represented", [("rule_check", "CONSTRAINS", "rule_traps", "effect avoidance")]),
    ("shadowdark:SD:the-game-master:traps", "a_traps_automatic_finding_represented", [("rule_check", "EXCLUDED_FROM", "rule_traps", "trap discovery")]),
    ("shadowdark:SD:the-game-master:traps", "a_traps_thief_disabling_access_represented", [("class_thief", "GATES", "rule_traps", "disabling access")]),
    ("shadowdark:SD:the-game-master:traps", "a_traps_pressured_disabling_check_represented", [("rule_check", "CONSTRAINS", "rule_traps", "disabling attempt")]),
]

EXPECTED_DEGREES = {
    "abil_constitution": 25,
    "abil_flourish": 4,
    "abil_old_gods": 14,
    "abil_patron": 3,
    "abil_patron_boon": 14,
    "abil_seafarer": 5,
    "abil_strength": 21,
    "cbt_damage_roll": 66,
    "cbt_melee_attack": 4,
    "class_knight_of_st_ydris": 6,
    "class_seer": 26,
    "class_witch": 54,
    "exp_level": 53,
    "exp_level_one": 8,
    "rule_advantage": 9,
    "rule_boats": 15,
    "rule_check": 60,
    "rule_critical_failure": 16,
    "rule_critical_success": 6,
    "rule_damage": 33,
    "rule_death": 18,
    "rule_difficulty_class": 8,
    "rule_disadvantage": 7,
    "rule_hiding_and_sneaking": 8,
    "rule_hit_points": 52,
    "rule_mounts": 14,
    "rule_navigation": 7,
    "rule_overland_travel": 20,
    "rule_resting": 14,
    "rule_round": 6,
    "rule_sinking": 5,
    "rule_spell_tier": 17,
    "rule_talent_roll": 17,
    "rule_tinkering": 1,
    "rule_traps": 16,
    "spell_finger_of_death": 6,
    "spell_moonbeam": 3,
    "spell_power_word_kill": 7,
    "spell_seer_spells": 3,
    "spell_thors_thunder": 3,
    "spell_witch_spells": 5,
    "spell_world_serpent": 5,
    "tbl_knight_of_st_ydris_spells_known": 4,
    "tbl_seer_spells_known": 5,
    "tbl_seer_talents": 7,
    "tbl_warlock_talents": 5,
    "tbl_wind": 13,
    "tbl_witch_spells_known": 5,
    "tbl_witch_talents": 5,
}


def require(ok, message):
    if not ok:
        raise ValueError(str(message))


def aid(row):
    return compute_assertion_id("shadowdark", row)


def _check_grain(aspect, condition):
    words = aspect.split()
    require(1 <= len(words) <= 4, f"Aspect must be 1-4 words: {aspect!r}")
    for field_name, val in (("aspect", aspect), ("condition", condition)):
        require(not re.search(r"\d", val), f"Digit forbidden in {field_name}: {val!r}")
        require(not NUMERIC_WORD_RE.search(val), f"Numeric quantity forbidden in {field_name}: {val!r}")


def _verify_effect_source(spec, passage):
    (
        m_item,
        pid,
        book,
        page,
        section,
        source_id,
        edge_type,
        target_id,
        aspect,
        condition,
        _pol,
        _pol_basis,
        status,
        finding_id,
        _rem,
        _aff,
        _imp,
    ) = spec
    text = passage["text"].lower()
    raw = passage["text"]
    require(passage["citation_code"] == book, f"Book mismatch on {pid}")
    require(passage["page_start"] <= int(page) <= passage["page_end"], f"Page {page} outside {pid}")
    expected_status = "optional" if (passage["is_optional"] or book != "SD") else "core"
    require(status == expected_status, f"Status mismatch on {pid}: {status} != {expected_status}")

    # Verify literal source heading appears either as passage section or embedded Markdown heading.
    headings = {passage["section"]} | {
        m.group(1).strip() for m in re.finditer(r"^#{1,6}\s+(.+?)\s*$", raw, re.M)
    }
    require(section in headings, f"Literal section heading {section!r} not found in {pid}: {sorted(headings)}")

    # Verbatim source text checks for every single effect.
    checks = {
        "a_pwk_instant_death_on_hearing": ("lv 9 or less dies if it hears you",),
        "a_kosy_witch_spell_access": ("you can cast witch spells you know",),
        "a_kosy_spells_known_table_gate": (
            "choose new witch spells to learn according to the witch spells known table",
            "knight of st. ydris spellcasting table (witch spells known by spell tier)",
        ),
        "a_kosy_spells_known_level_input": ("| level |", "|   3   |  1  |"),
        "a_kosy_spells_known_tier_input": ("(witch spells known by spell tier)", "| level |  1  |  2  |  3  |"),
        "a_kosy_spells_known_constrains_witch_spells": (
            "choose new witch spells to learn according to the witch spells known table",
            "|  10   |  3  |  3  |  2  |",
        ),
        "a_witch_spells_known_table_gate": (
            "choose new witch spells to learn according to the witch spells known table",
            "witch spellcasting table (witch spells known by spell tier)",
        ),
        "a_witch_spells_known_level_input": ("| level |  1  |  2  |  3  |  4  |  5  |", "|   1   |  3  |"),
        "a_witch_spells_known_tier_input": ("(witch spells known by spell tier)", "|  10   |  4  |  4  |  4  |  2  |  2  |"),
        "a_witch_spells_known_constrains_witch_spells": (
            "you know three tier 1 spells of your choice from the witch spell list",
            "choose new witch spells to learn according to the witch spells known table",
        ),
        "a_witch_talents_additional_spell_known": ("learn an additional witch spell of any tier you can cast",),
        "a_seer_spells_known_table_gate": (
            "choose a new seer spell to learn according to the seer spells known table",
            "seer spells known by spell tier table",
        ),
        "a_seer_spells_known_constrains_seer_spells": (
            "you know one tier 1 spell of your choice from the seer spell list",
            "seer spells known by spell tier table",
        ),
        "a_seer_talents_additional_spell_known": ("learn an additional seer spell from any tier you can cast",),
        "a_warlock_patron_determines_boon_table": ("based on your chosen patron",),
        "a_warlock_patron_withholding": ("if your patron is displeased with you, it can withhold its gifts", "lose any talents granted by your patron boons"),
        "a_warlock_level_one_patron_boon": ("at 1st level, you gain a random patron boon talent",),
        "a_warlock_patron_boon_alternative_to_talents_table": ("roll on your patron boon table rather than the warlock talents table",),
        "a_warlock_talent_roll_gates_patron_boon": ("whenever you gain a new talent roll, you may choose to roll on your patron boon table",),
        "a_warlock_talents_table_any_patron_boon": ("roll a patron boon from any patron",),
        "a_warlock_talents_table_choice_of_two_boons": ("roll two patron boons and choose one to keep",),
        "a_pitfighter_flourish_hp_recovery": ("regain 1d6 hit points when you hit an enemy with a melee attack",),
        "a_pitfighter_flourish_melee_hit_gate": ("when you hit an enemy with a melee attack",),
        "a_seawolf_seafarer_navigation_advantage": ("advantage on checks related to navigating and crewing boats",),
        "a_seawolf_seafarer_crewing_check_advantage": ("navigating and crewing boats",),
        "a_seawolf_seafarer_boats_gate": ("navigating and crewing boats",),
        "a_seawolf_seafarer_advantage_input": ("you have advantage on checks related to navigating and crewing boats",),
        "a_seawolf_old_gods_rest_selection_gate": ("choose one of the below options after you complete a rest",),
        "a_seawolf_old_gods_rest_duration_boundary": ("gain its benefits until you complete your next rest",),
        "a_seawolf_old_gods_odin_hp_recovery": ("regain 1d4 hp every time you kill an enemy",),
        "a_seawolf_old_gods_odin_kill_trigger": ("every time you kill an enemy",),
        "a_seawolf_old_gods_loki_stealth_advantage": ("advantage on checks to lie, sneak, and hide",),
        "a_seawolf_old_gods_loki_lying_advantage": ("advantage on checks to lie, sneak, and hide",),
        "a_seawolf_old_gods_loki_advantage_input": ("you have advantage on checks to lie, sneak, and hide",),
        "a_traps_tinkering_disabling_access": ("thieves and characters who are trained in tinkering can describe how they disable or circumvent a trap",),
        "a_traps_unpressured_automatic_disabling": ("if the character has enough time and uses a reasonable method, the character succeeds",),
        "a_mounts_push_con_distance_input": ("push a mount to move a number of additional 6-mile hexes each day equal to its con bonus",),
        "a_mounts_push_con_check_input": ("a pushed mount must pass a dc 12 con check",),
        "a_mounts_push_triggers_check": ("a pushed mount must pass a dc 12 con check",),
        "a_mounts_push_consecutive_dc_escalation": ("the dc increases by one step for each consecutive day of pushing",),
        "a_mounts_push_failed_next_day_travel_loss": ("or be unable to travel the next day",),
        "a_sinking_zero_hp_trigger": ("ships begin sinking when they reach 0 hp or are capsized",),
        "a_sinking_capsized_trigger": ("ships begin sinking when they reach 0 hp or are capsized",),
        "a_sinking_round_countdown": ("they sink in 1d4 rounds",),
        "a_sinking_vessel_loss": ("they sink in 1d4 rounds",),
        "a_wind_tempest_triggers_sinking": ("**tempest.**", "each day, boats have a 1:6 chance of sinking"),
        "a_boat_features_righting_capsized_check": ("dc 20 str to right it if **capsized**",),
        "a_boat_features_righting_strength_input": ("dc 20 str to right it if **capsized**",),
        "a_fod_target_level_eligibility": ("one creature you touch of lv 9 or less dies",),
        "a_fod_instant_death_effect": ("one creature you touch of lv 9 or less dies",),
        "a_fod_failed_casting_critical_failure": ("treat a failed spellcasting check for this spell as a critical failure",),
        "a_fod_mishap_disadvantage": ("roll the mishap with disadvantage",),
        "a_moonbeam_direct_damage": ("ray of silvery moonlight", "it takes 3d6 damage"),
        "a_thors_thunder_direct_damage": ("bolt of lightning", "the target takes 3d6 damage"),
        "a_world_serpent_ordinary_damage_multiplier": ("the target deals ×2 damage with each attack",),
        "a_world_serpent_critical_hit_damage_multiplier": ("(×4 on a critical hit) for the spellʼs duration",),
    }
    require(finding_id in checks, f"No verbatim check for {finding_id}")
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
    require(len(doc["evidence"]) == 34, f"Expected 34 Decision evidence pins, found {len(doc['evidence'])}")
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

    # Verify live INT-20261220-005 sidecar holds 45 shared evidence records.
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
    require(len(scope_ids) == 17 and len(set(scope_ids)) == 17, "Scope file drift")

    blind_report, _ = ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)
    base_audit, _ = ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=False)
    mc_orig = doc["mechanical_coverage"]["original"]
    require(base_audit["passages"] == mc_orig["scoped_passages"] == 17, "Baseline scoped passages drift")
    require(base_audit["nonblank_lines"] == mc_orig["nonblank_lines"] == 273, "Baseline nonblank lines drift")
    require(base_audit["candidate_lines"] == mc_orig["candidate_lines"] == 183, "Baseline candidate lines drift")
    require(base_audit["source_snapshot"] == blind_report["source_snapshot"] == mc_orig["source_snapshot"], "Source snapshot drift")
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
    require(len(orig_ids) == 134, f"Expected 134 original Analyst findings, found {len(orig_ids)}")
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
    require(len(analyst_findings) == 135, f"Expected 135 successor Analyst findings, found {len(analyst_findings)}")
    mapped_new = {nid for m in lineage["old_to_new_mapping"].values() for nid in m["new_ids"]}
    require(mapped_new == set(analyst_findings), "Lineage successor ID coverage mismatch")

    return (
        pins,
        sources,
        all_passages,
        passages_by_id,
        focus_by_book,
        luck_by_book,
        scope_ids,
        analyst_findings,
    )


def plan(graph, registry, passages_by_id, analyst_findings):
    labels = graph.node_labels()
    original = set(labels)
    registered = {r.values["id"]: r.values for r in registry.rows}
    require(len(graph.edges) == 1867, f"Expected 1867 baseline edges, found {len(graph.edges)}")
    require(len(graph.nodes) == 750, f"Expected 750 baseline nodes, found {len(graph.nodes)}")
    require(len(registry.rows) == 1045, f"Expected 1045 baseline registry rows, found {len(registry.rows)}")
    require(not (set(NEW_NODES) & (original | set(registered))), "Registration collision")
    labels.update({nid: spec["label"] for nid, spec in NEW_NODES.items()})

    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    rows_with_specs = []
    seen_specs = set()
    by_book = {"SD": 0, "CS1": 0, "CS2": 0, "CS3": 0}
    for spec in EFFECTS:
        (
            _m_item,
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
        # Zero existing inactive (degree-0) node activations permitted by DEC-2026-0119.
        for ep in (source_id, target_id):
            require(ep in original or ep in NEW_NODES, f"Forbidden inactive node activation: {ep}")
        # Reject speculative M10 Background / Learning trap routes explicitly.
        require(
            not (target_id == "rule_traps" and source_id in {"rule_background", "rule_learning"}),
            f"Rejected speculative M10 route: {source_id} -> rule_traps",
        )
        require(finding_id in analyst_findings and analyst_findings[finding_id][0] == pid, f"Analyst finding mismatch: {finding_id}")
        require({remove_node, affected_node} == {source_id, target_id}, f"Removal endpoints mismatch on {finding_id}")
        _check_grain(aspect, condition)

        # Verify polarity against Constitution 1.9 derivation table.
        if edge_type in vocab.derived_polarity:
            require(
                polarity == vocab.derived_polarity[edge_type] and polarity_basis == "derived",
                f"Derived polarity mismatch on {finding_id}: {edge_type} -> {polarity}/{polarity_basis}",
            )
        else:
            require(edge_type in vocab.authored_types and polarity_basis == "read", f"Authored polarity mismatch on {finding_id}")

        passage = passages_by_id[pid]
        _verify_effect_source(spec, passage)
        key = (pid, source_id, edge_type, target_id, aspect, condition)
        require(key not in seen_specs, f"Duplicate effect spec: {key}")
        seen_specs.add(key)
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
        rows_with_specs.append((spec, row))

    require(len(rows_with_specs) == 56, f"Expected 56 additions, built {len(rows_with_specs)}")
    require(by_book == {"SD": 3, "CS1": 22, "CS2": 7, "CS3": 24}, f"Book count mismatch: {by_book}")

    # Deterministic application order: existing-endpoint additions first, then pending_additions touching NEW_NODES.
    rows_with_specs.sort(key=lambda item: bool({item[1]["source_id"], item[1]["target_id"]} & NEW_NODES.keys()))
    ordered_specs = [item[0] for item in rows_with_specs]
    rows = [item[1] for item in rows_with_specs]

    require(len(set(map(aid, graph.edges + rows))) == 1867 + len(rows), "Duplicate assertion")

    index = dict(additions=[], pending_additions=[], updates=[])
    for i, r in enumerate(rows, 1):
        pending = bool({r["source_id"], r["target_id"]} & NEW_NODES.keys())
        index["pending_additions" if pending else "additions"].append(dict(csv_row=i, ref=aid(r)))
    require(len(index["additions"]) == 41 and len(index["pending_additions"]) == 15, "Unexpected pending split")
    require(
        read_operations({"operation_index": index}, {}, len(rows)).added_rows == list(range(1, len(rows) + 1)),
        "Application order mismatch",
    )
    return ordered_specs, rows, index


def project():
    (
        pins,
        sources,
        all_passages,
        passages_by_id,
        focus_by_book,
        luck_by_book,
        scope_ids,
        analyst_findings,
    ) = inputs()
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    ordered_specs, rows, index = plan(graph, registry, passages_by_id, analyst_findings)

    old_nodes = {n["id"]: dict(n) for n in graph.nodes}
    old_reg = {r.values["id"]: dict(r.values) for r in registry.rows}
    for nid, spec in NEW_NODES.items():
        registry.add(dict(id=nid, label=spec["label"], kind=spec["kind"], degree="0", roles="", subtype=""))
    meta = {r.values["id"]: r.values for r in registry.rows}
    meta.update(old_nodes)

    graph.edges.extend(rows)
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in meta.items()},
        {i: r["kind"] for i, r in meta.items()},
        {},
        tier2_enabled=False,
    )
    nodes = {n["id"]: dict(n, subtype=meta[n["id"]]["subtype"]) for n in rebuilt}
    require(nodes.keys() == old_nodes.keys() | NEW_NODES.keys(), "Unexpected projected node set")
    graph.nodes = [nodes[i] for i in list(old_nodes) + sorted(NEW_NODES)]

    touched = {e[k] for e in rows for k in ("source_id", "target_id")}
    require(touched == set(EXPECTED_DEGREES) and len(touched) == 49, f"Expected 49 affected endpoints, found {len(touched)}")
    require(touched - old_nodes.keys() == set(NEW_NODES), "Unexpected new endpoints")
    for nid, expected_deg in EXPECTED_DEGREES.items():
        require(int(nodes[nid]["degree"]) == expected_deg, f"Degree mismatch on {nid}: {nodes[nid]['degree']} != {expected_deg}")
    for r in registry.rows:
        nid = r.values["id"]
        if nid in touched:
            r.values["degree"] = nodes[nid]["degree"]
        else:
            require(r.values == old_reg[nid], f"Unrelated registry row changed: {nid}")
    require(all(old_nodes[i] == nodes[i] for i in old_nodes.keys() - touched), "Unrelated canonical node changed")

    # Graph invariants and Graph 1.3 schema checks.
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    rules = json.loads((ROOT / SD / "registries/general_rules.json").read_bytes())
    checks = invariants.check(graph.edges, graph.nodes, vocab.prefixes, set(rules), list(graph.edges[0]), vocab)
    invariants.check_derived_state(graph.edges, graph.nodes, {}, checks, tier2_enabled=False)
    require(not checks.findings, checks.findings[:4])
    export = graph.to_graph_json()
    for key, name in [("nodes", "node-1.3"), ("edges", "edge")]:
        schema = jsonschema.Draft202012Validator(
            json.loads((ROOT / f"schemas/shadowdark/graph/{name}.schema.json").read_bytes())
        )
        for record in export[key]:
            schema.validate(record)

    # Isolated projection stage: write projected graph/registry, rebuild 4 link sets & 45-record evidence,
    # and run mechanical_audit.scan on the exact projected repository.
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

    require(len(links_by_aid) == len(graph.edges) == 1923, "Missing projected links")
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

    # Build complete mechanical_coverage (all 135 Analyst findings: 56 proposed + 36 represented + 43 excluded)
    # and expected_removal_tests (all 56 proposed additions).
    coverage = []
    expected_removal_tests = []
    accounted_findings = set()

    for spec, row in zip(ordered_specs, rows, strict=True):
        (
            m_item,
            pid,
            _book,
            page,
            _section,
            source_id,
            edge_type,
            target_id,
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
                basis=f"{m_item}: {row['source_label']} {edge_type} {row['target_label']} ({condition or aspect})",
            )
        )
        expected_removal_tests.append(
            dict(
                source_ref=pid,
                analyst_finding=f"analyst/{finding_id}",
                effect=aspect,
                remove=remove_node,
                affected=affected_node,
                references=[row_aid],
                impact=impact,
            )
        )

    baseline_edges = graph.edges[:1867]
    for pid, finding_id, match_keys in RETAINED_SCOPED_FINDINGS:
        require(finding_id in analyst_findings and analyst_findings[finding_id][0] == pid, f"Retained finding mismatch: {finding_id}")
        refs = []
        bases = []
        pages = []
        for src, rel, dst, asp in match_keys:
            matches = [
                e for e in baseline_edges
                if e["source_id"] == src and e["edge_type"] == rel and e["target_id"] == dst and e["aspect"] == asp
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
        if "(mention_only" in eff_text:
            reason = "mention_only"
        elif "(nonmechanical)" in eff_text:
            reason = "nonmechanical"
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
    require(len(coverage) == 135, f"Expected 135 mechanical_coverage entries, found {len(coverage)}")
    require({c["source_ref"] for c in coverage} == set(scope_ids), "mechanical_coverage must cover all 17 scoped passages")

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
            edges_depending_on_it=[aid(r) for r in rows if nid in (r["source_id"], r["target_id"])],
        )
        for nid, spec in NEW_NODES.items()
    ]
    return (
        rows,
        index,
        coverage,
        dict(
            inputs=pins,
            book_sources=sources,
            links=stats,
            shared_evidence=len(evidence),
            tier_checks=30,
            duration_checks=6,
            scoped_focus_passages={"SD": 33, "CS1": 17, "CS2": 0, "CS3": 8},
            scoped_luck_passages={k: len(v) for k, v in luck_by_book.items()},
            node_registrations=node_registrations,
            registered_activations=[],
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
            preserved_assertions=1867,
            projected_assertions=len(graph.edges),
            projected_nodes=len(nodes),
            projected_registry=len(registry.rows),
            affected_endpoints=len(touched),
            touched_nodes={i: {"before": old_nodes.get(i), "after": nodes[i]} for i in sorted(touched)},
        ),
    )


def outputs(projection, tests):
    rows, index, coverage, summary = projection
    require(
        tests["ran"]
        and tests["passed"]
        and tests["tests"] > tests["skipped"]
        and not tests["errors"]
        and not tests["failures"],
        tests,
    )
    pins = summary["inputs"]
    edges = _rows_csv(rows).encode()
    parts = dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(edges),
        edge_csv_rows=len(rows),
        operation_index_checksum=digest(
            json.dumps(index, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
    )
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
    report = json_bytes(
        dict(
            **env,
            **parts,
            **summary,
            gup_id=GID,
            test_result=tests,
            findings=[],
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
            edges_depending_on_it=[aid(r) for r in rows if nid in (r["source_id"], r["target_id"])],
        )
        for nid, spec in NEW_NODES.items()
    ]
    changes = {
        k: [dict(rows[e["csv_row"] - 1], ref=e["ref"]) for e in index[k]]
        for k in ("additions", "pending_additions")
    }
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
        node_registrations=summary["node_registrations"],
        node_changes=dict(
            additions_proposed=proposals,
            activate_registered=[],
            relabels=[],
            replacements=[],
        ),
        edge_changes=dict(**changes, updates=[], removals=[]),
        canonical_changes=[],
        canonical_removals=[],
        operation_index=index,
        counts=dict(
            decisions=1,
            nodes_added=len(NEW_NODES),
            registered_activations=0,
            canonical_row_net_change=len(rows),
            rows_removed=0,
            edge_field_updates=0,
        ),
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=(
                "Independently audit all 56 additive assertions (SD 3 core, CS1 22, CS2 7, CS3 24 optional), "
                "4 new ordinary node registrations, 0 degree-0 activations, and all 17 scoped passages under "
                "Mechanical Coverage 1.0 using an independently sealed blind reviewer.json before approving any rows."
            ),
        ),
    )
    return [
        Output(ROOT / CSV, edges),
        Output(ROOT / REPORT, report),
        Output(ROOT / GUP, _dump(gup).encode(), artifact_schemas(ROOT, "gup", "shadowdark")),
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
