"""November 6 Audit Regression Test Suite (Reviewer).

Asserts all 16 regression requirements defined in:
- audit.11.06.2026/VALIDATION_AND_AGENT_REMEDIATION.md (Section 4)
- audit.11.06.2026/remediation_register.json
- DEC-2026-0110

Cases tested:
1.  SD-01:   Core spell list inventory set equality (85 identities, 90 offerings)
2.  SD-02:   Absence of false Priest edges (spell_hold_person, spell_dispel_magic)
3.  SD-03:   Master list precedence for SD p.70 class/tier assignments
4.  CS1-01:  Witch offering set equality (exactly 46 Witch offerings in CS1)
5.  CS1-02:  Ten shared Witch spells present with class_witch links and CS1 provenance
6.  CS3-01:  Seer offering set equality (exactly 20 Seer offerings in CS3)
7.  EVID-01: Retrieval engine fails closed with unavailable_evidence on empty graph
8.  EVID-02: Authentic citations (Wizard armor/weapon p.24, Focus p.50, Fatality p.111)
9.  GATE-01: Bidirectional manifest gate (rejection of missing, extra, and empty manifest)
10. REPLAY-01: Migration replay idempotency with zero semantic diff
11. EXP-01:  Canonical meta block retention (schema_version 1.3, baseline plus approved additions)
12. CSV-01:  Parity between graph.json, nodes_master.csv, and edges_master.csv
13. ID-01:   Redirect resolution for spell_judgment and spell_control_weather
14. DND-01:  Cross-edition isolation fails closed on empty graph
15. DND-02:  Weapon proficiency vs wielding permission fails closed on empty graph
16. REF-01:  Reference-only node handling distinguishes undefined from core-defined entities
"""

import collections
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tooling" / "builder" / "src"))
sys.path.insert(0, str(ROOT / "tooling" / "integrator" / "src"))

from adnd1e_builder.manifest_gate import SourceEntityManifestGate, ManifestGateError, verify_packet_manifest_completeness
from adnd1e_builder.redirects import IdentityRedirectResolver
from adnd1e_builder.rules_retrieval import RulesRetrievalEngine
from adnd1e_integrator.remediation_november6_migration import TEN_CS1_WITCH_SPells, FALSE_PRIEST_EDGES

DEC_0122_LOW_STAKES_MARKER = (
    "tbl_pit_fight_low_stakes",
    "RESOLVED_BY",
    "tbl_treasure_0_3",
    "treasure reward",
)

DEC_0122_REWARD_KEYS = frozenset({
    ("tbl_pit_fight_low_stakes", "RESOLVED_BY", "tbl_treasure_0_3", "treasure reward", "when won"),
    ("tbl_pit_fight_mid_stakes", "RESOLVED_BY", "tbl_treasure_4_6", "treasure reward", "when won"),
    ("tbl_pit_fight_high_stakes", "RESOLVED_BY", "tbl_treasure_7_9", "treasure reward", "when won"),
    ("tbl_pit_fight_epic_stakes", "RESOLVED_BY", "tbl_treasure_10_plus", "treasure reward", "when won"),
    ("tbl_pit_fight_epic_stakes", "TRIGGERS", "spell_wish", "wish reward", "when won"),
})


DEC_0123_BOUT_KEYS = frozenset({
    ('rule_pit_fighting', 'RESOLVED_BY', 'tbl_enduring_wounds', 'vicious injury', 'when the GM chooses the wound table'),
    ('rule_hit_points', 'CONSTRAINS', 'rule_pit_fighting', 'bout termination', 'low danger with a health threshold'),
    ('rule_knockout', 'CONSTRAINS', 'rule_pit_fighting', 'bout termination', 'low danger with knockout allowed'),
    ('rule_knockout', 'CONSTRAINS', 'rule_pit_fighting', 'bout termination', 'ordinary mid danger bout'),
    ('rule_death', 'CONSTRAINS', 'rule_pit_fighting', 'bout termination', 'exceptional lethal mid danger bout'),
    ('rule_death', 'CONSTRAINS', 'rule_pit_fighting', 'bout termination', 'lethal high danger bout'),
    ('rule_pit_fighting', 'FEEDS_INTO', 'rule_awarding_xp', 'winning stakes', 'when the prize carries XP'),
    ('tbl_pit_fight_twist', 'TRIGGERS', 'rule_traps', 'trap introduction', 'when selected as additional danger'),
    ('tbl_pit_fight_twist', 'TRIGGERS', 'rule_hazards', 'hazard introduction', 'when selected as additional danger'),
    ('tbl_pit_fight_twist', 'TRIGGERS', 'rule_encounter', 'unexpected foe', 'when selected as additional danger'),
    ('tbl_pit_fight_twist', 'CONSTRAINS', 'item_armor', 'armor use', 'when banned during the bout'),
    ('tbl_pit_fight_twist', 'CONSTRAINS', 'item_weapon', 'weapon use', 'when banned during the bout'),
    ('tbl_pit_fight_twist', 'CONSTRAINS', 'rule_pit_fighting', 'spell use', 'when banned during the bout'),
    ('tbl_pit_fight_twist', 'MODIFIES', 'tbl_pit_fight_stakes', 'stakes tier', 'when a donor raises the stakes'),
    ('tbl_pit_fight_twist', 'FEEDS_INTO', 'rule_pit_fighting', 'attendee boon', 'when supplied by the attendee twist during the bout'),
    ('tbl_pit_fight_twist', 'FEEDS_INTO', 'rule_pit_fighting', 'attendee item', 'when supplied by the attendee twist during the bout'),
    ('tbl_pit_fight_twist', 'FEEDS_INTO', 'rule_pit_fighting', 'attendee spell', 'when supplied by the attendee twist during the bout'),
})


DEC_0126_FIELDS = ('source_id', 'edge_type', 'target_id', 'aspect', 'condition', 'book', 'status')
DEC_0126_NODES = {"rule_setting_up_a_bout", "rule_stuck_raft"}
DEC_0126_KEYS = frozenset({
    ('tbl_pit_fight_venue', 'FEEDS_INTO', 'rule_pit_fighting', 'bout lethality', '', 'CS2', 'optional'),
    ('tbl_pit_fight_venue', 'FEEDS_INTO', 'rule_pit_fighting', 'danger selection', '', 'CS2', 'optional'),
    ('tbl_pit_fight_venue', 'FEEDS_INTO', 'rule_pit_fighting', 'foe selection', '', 'CS2', 'optional'),
    ('tbl_pit_fight_stakes', 'FEEDS_INTO', 'rule_pit_fighting', 'bout lethality', '', 'CS2', 'optional'),
    ('tbl_pit_fight_stakes', 'FEEDS_INTO', 'rule_pit_fighting', 'danger selection', '', 'CS2', 'optional'),
    ('tbl_pit_fight_stakes', 'FEEDS_INTO', 'rule_pit_fighting', 'foe selection', '', 'CS2', 'optional'),
    ('tbl_pit_fight_venue', 'CONSTRAINS', 'rule_pit_fighting', 'humanoid killing', 'in most public venues', 'CS2', 'optional'),
    ('rule_pit_fighting', 'FEEDS_INTO', 'rule_setting_up_a_bout', 'danger disclosure', 'before fighters choose', 'CS2', 'optional'),
    ('rule_pit_fighting', 'FEEDS_INTO', 'rule_setting_up_a_bout', 'foe disclosure', 'before fighters choose', 'CS2', 'optional'),
    ('rule_setting_up_a_bout', 'GATES', 'rule_pit_fighting', 'bout entry', 'when accepted', 'CS2', 'optional'),
    ('rule_setting_up_a_bout', 'EXCLUDES', 'rule_pit_fighting', 'bout entry', 'when declined', 'CS2', 'optional'),
    ('rule_setting_up_a_bout', 'CONSTRAINS', 'rule_pit_fighting', 'future bout offers', 'if offers are lost for breaking a commitment', 'CS2', 'optional'),
    ('rule_pit_fighting', 'RESOLVED_BY', 'tbl_low_stakes_pit_fight_solo', 'solo encounter selection', 'when a safe venue leads to low danger', 'CS2', 'optional'),
    ('rule_pit_fighting', 'RESOLVED_BY', 'tbl_low_stakes_pit_fight_group', 'group encounter selection', 'when a safe venue leads to low danger', 'CS2', 'optional'),
    ('rule_pit_fighting', 'RESOLVED_BY', 'tbl_mid_stakes_pit_fight_solo', 'solo encounter selection', 'when a moderately risky venue leads to mid danger', 'CS2', 'optional'),
    ('rule_pit_fighting', 'RESOLVED_BY', 'tbl_mid_stakes_pit_fight_group', 'group encounter selection', 'when a moderately risky venue leads to mid danger', 'CS2', 'optional'),
    ('rule_pit_fighting', 'RESOLVED_BY', 'tbl_high_epic_stakes_pit_fight_solo', 'solo encounter selection', 'when an extreme or rare venue leads to high danger', 'CS2', 'optional'),
    ('rule_pit_fighting', 'RESOLVED_BY', 'tbl_high_epic_stakes_pit_fight_group', 'group encounter selection', 'when an extreme or rare venue leads to high danger', 'CS2', 'optional'),
    ('tbl_pit_fight_twist', 'FEEDS_INTO', 'rule_pit_fighting', 'surprise revelation', 'when a twist occurs during the bout', 'CS2', 'optional'),
    ('tbl_pit_fight_low_stakes', 'FEEDS_INTO', 'item_coin', 'coin prize', 'when won', 'CS2', 'optional'),
    ('tbl_pit_fight_low_stakes', 'FEEDS_INTO', 'rule_pit_fighting', 'NPC favor prize', 'when won', 'CS2', 'optional'),
    ('rule_stuck_raft', 'TRIGGERS', 'rule_check', 'raft extraction', 'when pulling the raft free', 'CS3', 'optional'),
    ('abil_strength', 'FEEDS_INTO', 'rule_stuck_raft', 'raft extraction', 'when pulling the raft free', 'CS3', 'optional'),
    ('rule_stuck_raft', 'CONSTRAINS', 'rule_boats', 'passenger limit', 'for this raft', 'CS3', 'optional'),
    ('rule_stuck_raft', 'CONSTRAINS', 'rule_boats', 'eastward drift', 'when this raft is unmoored', 'CS3', 'optional'),
})


DEC_0136_OLD_CONDITION = "when stepped on in ground"
DEC_0136_NEW_CONDITION = "when a living creature steps on it in the ground"
DEC_0136_OLD_AID = "f4a1688c23505712c25a2a36685ccc38a0d83b9fdb287a5992065c121683f5f4"
DEC_0136_NEW_AID = "d01c7d07ffdffe0bdda5d2b6829328610d6754b7d8c9df224db68c2ed6a19ac1"
DEC_0136_CONTACT_AID = "52259be4dca4412e77891495804707f9b113d2b34b9b9255fdda67dec3bb2c2d"

DEC_0137_NODE = "tbl_new_gear_weapons"
DEC_0137_FIELDS = (
    "source_id", "edge_type", "target_id", "aspect", "condition",
    "book", "page", "section", "polarity", "polarity_basis", "status",
)
DEC_0137_KEYS = frozenset({
    ("weapon_bastard_sword", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_club", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_crossbow", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_dagger", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_dagger", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_greataxe", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_greatsword", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_javelin", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_javelin", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_longbow", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_longsword", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_mace", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_shortbow", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_shortsword", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_spear", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_spear", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_staff", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_warhammer", "GATES", "cbt_melee_attack", "melee attack mode", "", "SD", "37", "WEAPONS TABLE", "enables", "derived", "core"),
    ("weapon_blowgun", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_bolas", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_morningstar", "GATES", "cbt_melee_attack", "melee attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_pike", "GATES", "cbt_melee_attack", "melee attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_razor_chain", "GATES", "cbt_melee_attack", "melee attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_razor_chain", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_scimitar", "GATES", "cbt_melee_attack", "melee attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_shuriken", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_sling", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_whip", "GATES", "cbt_melee_attack", "melee attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_whip", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "CS2", "17", "NEW WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_handaxe", "GATES", "cbt_melee_attack", "melee attack mode", "", "CS3", "20", "WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_handaxe", "GATES", "cbt_ranged_attack", "ranged attack mode", "", "CS3", "20", "WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_stave", "GATES", "cbt_melee_attack", "melee attack mode", "", "CS3", "20", "WEAPONS TABLE", "enables", "derived", "optional"),
    ("weapon_pike", "MODIFIES", "cbt_melee_attack", "extended melee reach", "", "CS2", "17", "NEW WEAPONS TABLE", "improves", "read", "optional"),
    ("rule_distance", "FEEDS_INTO", "tbl_weapons", "range distance bands", "", "SD", "37", "WEAPONS TABLE", "neutral", "derived", "core"),
    ("weapon_bastard_sword", "FEEDS_INTO", "rule_gear_capacity", "gear slot cost", "", "SD", "37", "WEAPONS TABLE", "neutral", "derived", "core"),
    ("weapon_greataxe", "FEEDS_INTO", "rule_gear_capacity", "gear slot cost", "", "SD", "37", "WEAPONS TABLE", "neutral", "derived", "core"),
    ("weapon_greatsword", "FEEDS_INTO", "rule_gear_capacity", "gear slot cost", "", "SD", "37", "WEAPONS TABLE", "neutral", "derived", "core"),
    ("tbl_new_gear_weapons", "CONSTRAINS", "cbt_attack_roll", "weapon range", "", "CS3", "20", "WEAPONS TABLE", "governs", "read", "optional"),
})

DEC_0139_REMOVED_DRINKS = frozenset({
    "item_aged_royal_wine",
    "item_barnacle_grog",
    "item_dwarvish_gold_ale",
    "item_elvish_brandy",
    "item_halfling_summer_wine",
    "item_stale_ale",
    "item_van_dinkle_whiskey",
    "item_vinegary_wine",
    "item_watered_down_swill",
})
DEC_0139_ACTIVATED_NODES = frozenset({"item_clear_spirits", "item_autumn_mead"})
DEC_0139_FIELDS = (
    "source_id", "edge_type", "target_id", "aspect", "condition",
    "book", "page", "section", "polarity", "polarity_basis", "status",
)
DEC_0139_ADDITION_KEYS = frozenset({
    ("abil_constitution", "FEEDS_INTO", "item_barnacle_grog", "resist blindness check", "", "SD", "137", "TAVERN DRINKS TABLE", "neutral", "derived", "core"),
    ("item_barnacle_grog", "MODIFIES", "rule_check", "lost sense", "on failed Constitution check", "SD", "137", "TAVERN DRINKS TABLE", "worsens", "read", "core"),
    ("item_clear_spirits", "MODIFIES", "tbl_tavern_drinks", "negative drink effect", "when ending another drink effect", "SD", "137", "TAVERN DRINKS TABLE", "negates", "read", "core"),
    ("item_autumn_mead", "MODIFIES", "tbl_tavern_drinks", "next drink effect", "on next drink", "SD", "137", "TAVERN DRINKS TABLE", "neutral", "read", "core"),
})
DEC_0139_PRESERVED_CORE_GEAR_SOURCES = frozenset({
    "item_backpack", "item_caltrops", "item_crowbar", "item_oil_flask", "item_rations",
})


def _is_dec_0139_addition_scope_edge(e):
    src, etype, tgt = e["source_id"], e["edge_type"], e["target_id"]
    if src == "abil_constitution" and etype == "FEEDS_INTO" and tgt == "item_barnacle_grog":
        return True
    if src == "item_barnacle_grog" and etype == "MODIFIES" and tgt == "rule_check":
        return True
    if src in ("item_clear_spirits", "item_autumn_mead", "item_house_ale") and tgt == "tbl_tavern_drinks":
        return True
    if src == "item_house_ale" or tgt == "item_house_ale":
        return True
    return False


def _validate_dec_0139_tavern_drinks_state(nodes_map, edges, authority=None):
    """Guard complete INT-20261225-002 baseline vs complete DEC-2026-0139 joint release."""
    old_gear = [
        e for e in edges
        if e["source_id"] in DEC_0139_REMOVED_DRINKS
        and e["edge_type"] == "CLASSIFIED_AS"
        and e["target_id"] == "item_gear"
    ]
    scoped_add = [e for e in edges if _is_dec_0139_addition_scope_edge(e)]
    present_add_keys = [
        tuple(str(e.get(k, "") or "") for k in DEC_0139_FIELDS)
        for e in scoped_add
    ]
    activated = DEC_0139_ACTIVATED_NODES & set(nodes_map)
    has_house_ale = "item_house_ale" in nodes_map

    if has_house_ale:
        raise ValueError("Partial DEC-2026-0139 release: item_house_ale must remain degree-0 (not activated)")

    # Complete pre-0139 baseline (INT-20261225-002)
    if len(old_gear) == 9 and not scoped_add and not activated:
        if authority is not None and "DEC-2026-0139" in authority:
            raise ValueError("Partial DEC-2026-0139 release: missing tavern drinks migration under integrated authority")
        return False

    # Reject any partial removal, missing/altered addition, partial activation, or missing authority
    if old_gear:
        raise ValueError(
            f"Partial DEC-2026-0139 release: {len(old_gear)} unsupported tavern drink item_gear classification(s) still present"
        )
    if len(present_add_keys) != len(DEC_0139_ADDITION_KEYS) or set(present_add_keys) != DEC_0139_ADDITION_KEYS:
        raise ValueError(
            f"Partial DEC-2026-0139 release: expected exact 4 tavern drink additions, got {len(present_add_keys)}"
        )
    if activated != DEC_0139_ACTIVATED_NODES:
        raise ValueError(
            f"Partial DEC-2026-0139 release: expected both registered activations {sorted(DEC_0139_ACTIVATED_NODES)}, got {sorted(activated)}"
        )
    if authority is not None and "DEC-2026-0139" not in authority:
        raise ValueError(
            "Partial DEC-2026-0139 release: tavern drinks migration present without DEC-2026-0139 authority"
        )
    return True


DEC_0140_FIELDS = (
    "source_id", "edge_type", "target_id", "aspect", "condition",
    "book", "page", "section", "polarity", "polarity_basis", "status",
    "supersession_basis", "general_rule_id",
)
DEC_0140_OLD_L20 = (
    "abil_constitution", "FEEDS_INTO", "rule_hit_points", "hit point value", "",
    "SD", "14", "STARTING LEVEL", "neutral", "derived", "core", "", "",
)
DEC_0140_OLD_L284 = (
    "exp_level_zero", "ALTERNATIVE_TO", "exp_level_one", "starting level", "",
    "SD", "14", "STARTING LEVEL", "neutral", "derived", "core", "", "",
)
DEC_0140_NEW_L284 = (
    "exp_level_zero", "ALTERNATIVE_TO", "exp_level_one", "starting level", "",
    "SD", "12", "OVERVIEW", "neutral", "derived", "core", "", "",
)
DEC_0140_NEW_ADDITIONS = frozenset({
    ("abil_constitution", "FEEDS_INTO", "rule_hit_points", "hit point value", "at zero level",
     "SD", "14", "0-LEVEL CHARACTERS", "neutral", "derived", "core", "", ""),
    ("abil_constitution", "FEEDS_INTO", "rule_hit_points", "hit point value", "at first level",
     "SD", "14", "1ST-LEVEL CHARACTERS", "neutral", "derived", "core", "", ""),
    ("exp_level_one", "OVERRIDES", "rule_hit_points", "zero-level hit points", "upon reaching first level",
     "SD", "14", "1ST-LEVEL CHARACTERS", "neutral", "derived", "core", "explicit_replacement", ""),
    ("sys_class", "CONSTRAINS", "item_weapon", "wieldable types", "",
     "SD", "13", "OVERVIEW", "governs", "read", "core", "", ""),
})


def _dec_0140_tuple(e):
    return tuple(str(e.get(k, "") or "") for k in DEC_0140_FIELDS)


def _is_dec_0140_scope_edge(e):
    src, etype, tgt = e["source_id"], e["edge_type"], e["target_id"]
    if src == "abil_constitution" and etype == "FEEDS_INTO" and tgt == "rule_hit_points":
        return True
    if src == "exp_level_zero" and etype == "ALTERNATIVE_TO" and tgt == "exp_level_one":
        return True
    if src == "exp_level_one" and etype == "OVERRIDES" and tgt == "rule_hit_points":
        return True
    if src == "sys_class" and etype == "CONSTRAINS" and tgt == "item_weapon":
        return True
    return False


def _validate_dec_0140_packet_003_state(nodes_map, edges, authority=None):
    """Guard complete INT-20261225-003 baseline vs exact DEC-2026-0140 packet 003 joint release."""
    scoped = [_dec_0140_tuple(e) for e in edges if _is_dec_0140_scope_edge(e)]
    base_expected = {DEC_0140_OLD_L20, DEC_0140_OLD_L284}
    post_expected = {DEC_0140_NEW_L284} | DEC_0140_NEW_ADDITIONS

    # Complete pre-0140 baseline (INT-20261225-003)
    if len(scoped) == 2 and set(scoped) == base_expected:
        if authority is not None and "DEC-2026-0140" in authority:
            raise ValueError("Partial DEC-2026-0140 release: missing packet 003 migration under integrated authority")
        return False

    # Complete post-0140 release
    if len(scoped) == 5 and set(scoped) == post_expected:
        if authority is not None and "DEC-2026-0140" not in authority:
            raise ValueError("Partial DEC-2026-0140 release: packet 003 migration present without DEC-2026-0140 authority")
        return True

    raise ValueError(
        f"Partial DEC-2026-0140 release: invalid packet 003 state (scoped_count={len(scoped)})"
    )


DEC_0141_ACTIVATED_NODES = frozenset({
    "item_mirror_of_mischief",
    "item_potion_of_forgetfulness",
})
DEC_0141_FIELDS = (
    "source_id", "edge_type", "target_id", "aspect", "condition",
    "book", "page", "section", "polarity", "polarity_basis", "status",
)
DEC_0141_MIRROR_CLS_ID = "5d95d9712773eca1abc4d32307995528b25549d65076e20b297f350a6c9deda3"
DEC_0141_POTION_CLS_ID = "5ae24f275f7f69a33b9dc1a43c07fbdde0ab94ea0083dd0fd3ee3c8b997fd819"
DEC_0141_MIRROR_EXC_ID = "31164106f56734fea297edec19894771852d3396b9b70f6aab0029eea531d565"
DEC_0141_EXPECTED_IDS = frozenset({
    DEC_0141_MIRROR_CLS_ID,
    DEC_0141_POTION_CLS_ID,
    DEC_0141_MIRROR_EXC_ID,
})
DEC_0141_NEW_ADDITIONS = frozenset({
    ("item_mirror_of_mischief", "CLASSIFIED_AS", "item_magic_item", "equipment category", "",
     "SD", "307", "MIRROR OF MISCHIEF", "neutral", "derived", "core"),
    ("item_potion_of_forgetfulness", "CLASSIFIED_AS", "item_magic_item", "equipment category", "",
     "SD", "310", "POTION OF FORGETFULNESS", "neutral", "derived", "core"),
    ("item_mirror_of_mischief", "EXCLUDES", "item_magic_item", "copied gear magic",
     "when the duplicate copies magical gear", "SD", "307", "MIRROR OF MISCHIEF", "negates", "derived", "core"),
})


def _dec_0141_tuple(e):
    return tuple(str(e.get(k, "") or "") for k in DEC_0141_FIELDS)


def _dec_0141_assertion_id(e):
    from shadowdark.assertions import compute_assertion_id
    return compute_assertion_id("shadowdark", e)


def _is_dec_0141_scope_edge(e):
    return (
        e.get("source_id") in DEC_0141_ACTIVATED_NODES
        or e.get("target_id") in DEC_0141_ACTIVATED_NODES
    )


def _validate_dec_0141_magic_items_state(nodes_map, edges, authority=None):
    """Guard complete INT-20261225-004 baseline vs exact DEC-2026-0141 magic items release."""
    present_nodes = DEC_0141_ACTIVATED_NODES.intersection(nodes_map)
    scoped_edges = [e for e in edges if _is_dec_0141_scope_edge(e)]

    # Complete pre-0141 baseline (INT-20261225-004)
    if not present_nodes and not scoped_edges:
        if authority is not None and "DEC-2026-0141" in authority:
            raise ValueError("Partial DEC-2026-0141 release: missing magic items migration under integrated authority")
        return False

    if present_nodes != DEC_0141_ACTIVATED_NODES:
        raise ValueError(
            f"Partial DEC-2026-0141 release: missing activation ({sorted(DEC_0141_ACTIVATED_NODES - present_nodes)})"
        )
    if "item_house_ale" in nodes_map:
        raise ValueError("Partial DEC-2026-0141 release: item_house_ale must remain at degree 0")

    scoped_tuples = [_dec_0141_tuple(e) for e in scoped_edges]
    scoped_ids = [_dec_0141_assertion_id(e) for e in scoped_edges]
    if (
        len(scoped_edges) != 3
        or set(scoped_tuples) != DEC_0141_NEW_ADDITIONS
        or set(scoped_ids) != DEC_0141_EXPECTED_IDS
    ):
        raise ValueError(
            f"Partial DEC-2026-0141 release: expected exact 3 magic item assertions (2 CLASSIFIED_AS + 1 conditional EXCLUDES), got {len(scoped_edges)}"
        )

    # Check explicit node degrees when present on canonical node records
    mirror_deg = nodes_map["item_mirror_of_mischief"].get("degree")
    potion_deg = nodes_map["item_potion_of_forgetfulness"].get("degree")
    magic_deg = (nodes_map.get("item_magic_item") or {}).get("degree")
    if mirror_deg is not None and int(mirror_deg) != 2:
        raise ValueError(f"Partial DEC-2026-0141 release: wrong item_mirror_of_mischief degree {mirror_deg!r}")
    if potion_deg is not None and int(potion_deg) != 1:
        raise ValueError(f"Partial DEC-2026-0141 release: wrong item_potion_of_forgetfulness degree {potion_deg!r}")
    if magic_deg is not None and int(magic_deg) != 140 + _table_delta(edges, "item_magic_item") + int(edges[2192:2282] == MISHAP_ROWS):
        raise ValueError(f"Partial DEC-2026-0141 release: wrong item_magic_item degree {magic_deg!r}")

    if authority is not None and "DEC-2026-0141" not in authority:
        raise ValueError("Partial DEC-2026-0141 release: magic items migration present without DEC-2026-0141 authority")
    return True


DEC_0142_NEW_NODE_DEGREES = {
    "item_arrows": 3,
    "item_crossbow_bolts": 2,
    "item_flint_and_steel": 2,
    "item_flask_or_bottle": 1,
    "item_gem": 1,
    "item_grappling_hook": 1,
    "item_iron_spikes": 2,
    "item_mirror": 1,
    "item_pole": 1,
    "item_rope": 1,
    "item_typical_clothing": 1,
}
DEC_0142_NEW_NODES = frozenset(DEC_0142_NEW_NODE_DEGREES)
DEC_0142_NEW_LABELS = {
    "item_arrows": "Arrows",
    "item_crossbow_bolts": "Crossbow Bolts",
    "item_flint_and_steel": "Flint and Steel",
    "item_flask_or_bottle": "Flask or Bottle",
    "item_gem": "Gem",
    "item_grappling_hook": "Grappling Hook",
    "item_iron_spikes": "Iron Spikes",
    "item_mirror": "Mirror",
    "item_pole": "Pole",
    "item_rope": "Rope",
    "item_typical_clothing": "Typical Clothing",
}
DEC_0142_FIELDS = (
    "source_id", "edge_type", "target_id", "aspect", "condition",
    "book", "page", "section", "polarity", "polarity_basis", "status",
)
DEC_0142_OLD_UPDATES = frozenset({
    ("item_backpack", "EXCLUDED_FROM", "rule_gear_capacity", "slot occupancy", "",
     "SD", "35", "BASIC GEAR TABLE", "negates", "derived", "core"),
    ("item_caltrops", "MODIFIES", "ex_movement", "reduced speed", "for a creature that steps on them",
     "SD", "34", "GEAR", "worsens", "read", "core"),
    ("item_caltrops", "TRIGGERS", "rule_damage", "contact damage", "for a creature that steps on them",
     "SD", "34", "GEAR", "inflicts", "read", "core"),
})
DEC_0142_NEW_UPDATES = frozenset({
    ("item_backpack", "EXCLUDED_FROM", "rule_gear_capacity", "slot occupancy", "for the first backpack carried",
     "SD", "35", "BASIC GEAR TABLE", "negates", "derived", "core"),
    ("item_caltrops", "MODIFIES", "ex_movement", "reduced speed", "for a living creature that steps on them",
     "SD", "34", "GEAR", "worsens", "read", "core"),
    ("item_caltrops", "TRIGGERS", "rule_damage", "contact damage", "for a living creature that steps on them",
     "SD", "34", "GEAR", "inflicts", "read", "core"),
})
DEC_0142_RETIRED_IDS = frozenset({
    "8f29e4d5993a012558a9594e168046ee0cc89f8b9ad1de3b947d6b82b7ed928f",
    "2b1fbab27848572ca32ceeb200056aacddc4428b1a0bdcc8758d0eb5aa3e6139",
    "29eca3bf228ab081b387bb30f644ccfe3865133436bc945e15b2502cd76b4aa7",
})
DEC_0142_NEW_ADDITIONS = frozenset({
    ("item_coin", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_lantern", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_torch", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_coin", "EXCLUDED_FROM", "rule_gear_capacity", "slot occupancy", "within the initial free coin allowance", "SD", "35", "BASIC GEAR TABLE", "negates", "derived", "core"),
    ("rule_advantage", "FEEDS_INTO", "item_crowbar", "prying advantage", "when prying open stuck objects", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_lantern", "EXCLUDES", "rule_light_source", "visible light", "when the shutter hides the light", "SD", "34", "GEAR", "negates", "derived", "core"),
    ("item_arrows", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_crossbow_bolts", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_flint_and_steel", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_flask_or_bottle", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_gem", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_grappling_hook", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_iron_spikes", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_mirror", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_pole", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_rope", "CLASSIFIED_AS", "item_gear", "equipment category", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("weapon_shortbow", "CONSUMES", "item_arrows", "ammunition", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("weapon_longbow", "CONSUMES", "item_arrows", "ammunition", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("weapon_crossbow", "CONSUMES", "item_crossbow_bolts", "ammunition", "", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_flint_and_steel", "MODIFIES", "rule_check", "automatic check success", "for routine attempts to light a fire", "SD", "34", "GEAR", "improves", "read", "core"),
    ("item_iron_spikes", "ALTERNATIVE_TO", "item_weapon", "hammering tool", "when driving another iron spike", "SD", "34", "GEAR", "neutral", "derived", "core"),
    ("item_typical_clothing", "EXCLUDED_FROM", "rule_gear_capacity", "slot occupancy", "", "SD", "35", "GEAR SLOTS", "negates", "derived", "core"),
})
DEC_0142_EXPECTED_IDS = frozenset({
    "0b83cebf9c6a4b67ee5852dd6086ce975456dfee1054ea1c7ded8f0829b304ed",
    "c69ea2877d991d732c834649e58546d2c44a73e01ceef23a37d9a23a7494d27d",
    "ff8608b18c2bbaa489ccf1068013e4aa8dbabb02adfe76d188dd1ba165ea3410",
    "b51d58ace4bc1f8704bf660ffc216fe8a8a22df83d6e863dfe291b4074fc5d27",
    "dbf4af403651939482cb1c40b7fe2200bd8113b903cf39d345c4f4674c669d57",
    "921701081ada4d0d3426030cf2809280f436d871883db67c7906c78a85f20bcf",
    "68977648bcf020fe06d4613bcedd25cc8b5476f14a15c571888454d27758b475",
    "64ae0cf82530fb81dfe0ad509236a96c42792d4edd9086c2223c74259e9f9d79",
    "0d69fc0dc7a1553bca40ca1c70998bfac31b8342f1aecf1fa14a600bcd3a2cac",
    "9a6029797eecc1b8cde8b3ac769c409917809ede528b7b1cec6a26510ec2d326",
    "5c0af0942212098bdaabe0b04b6af9b4015366fb6f581411d5f285aceea0fc92",
    "8bc4138c3d1dcbd6df4bb1d32dc1eccc768600a0b3e2e00b93eb4b18532a3074",
    "5a842cb49e7bbb98c4d76ca902cb3c70e88cd3ac3752b5988d5eda001a0c6c7f",
    "a8f82bb3f665527d2284ae1634e9296cf6273698b87687f67ca025aed42ac2a7",
    "55aba2e28d3b135cfe6b0553a4d94e4925196d53b97f52cb20eb42a904885177",
    "2319b3fedaea58a89b75ed292410480e03e32f117eac1cc892c816278f2ba855",
    "83a57fe3cf3ca767a0853c421a54a81c167d72eaedd737fbc0aaf664866e14ff",
    "adebfbb8a11d1255e3471da92d912c49d81bdd1fa6d567ff7bba8c4bf9c59f0d",
    "40eff05f3356c25f6e107e00c611205793b0254ee0602b376bc2f8f77c85ae11",
    "687c3d7ba113924e277bb0a136eec537a49727c9cc34a1a1598d4551e026b1bf",
    "a7d6133cb26adc040cbfac05c69bd24d830963f1996b2aeac8ed2a6306175f7b",
    "c175012a2ef5d6d740a743c70e0c41f18e06f8520b90b875cf09fa173f07b378",
    "5a78860551f3862d91550816c6e82e7e385d7d4308a6d8b59ed3c2ac51396957",
    "368118201c2334e00636a3a7bf1bb8cce0cf22127207419196bd3fa065b80a10",
    "8d98f6dea9d51118296401231b343b8de46c49c857edd141ce9b1bf392759323",
})


def _dec_0142_tuple(e):
    return tuple(str(e.get(k, "") or "") for k in DEC_0142_FIELDS)


def _is_dec_0142_scope_edge(e):
    if e.get("source_id") == "item_crossbow_bolts" and e in CREATURES_ROWS:
        return False
    # Only the exact later fortress hazards belong to the CS2 release guard.
    if e.get("target_id") == "item_rope" and e in SUPP2_ROWS:
        return False
    src, etype, tgt = e.get("source_id"), e.get("edge_type"), e.get("target_id")
    if src in DEC_0142_NEW_NODES or tgt in DEC_0142_NEW_NODES:
        return True
    if (src, etype, tgt) in (
        ("item_backpack", "EXCLUDED_FROM", "rule_gear_capacity"),
        ("item_caltrops", "MODIFIES", "ex_movement"),
        ("item_caltrops", "TRIGGERS", "rule_damage"),
        ("item_coin", "CLASSIFIED_AS", "item_gear"),
        ("item_lantern", "CLASSIFIED_AS", "item_gear"),
        ("item_torch", "CLASSIFIED_AS", "item_gear"),
        ("item_coin", "EXCLUDED_FROM", "rule_gear_capacity"),
        ("rule_advantage", "FEEDS_INTO", "item_crowbar"),
        ("item_lantern", "EXCLUDES", "rule_light_source"),
    ):
        return True
    return False


def _validate_dec_0142_basic_gear_state(nodes_map, edges, authority=None):
    """Guard complete INT-20261225-005 baseline vs exact DEC-2026-0142 Basic Gear & caltrops release."""
    present_nodes = DEC_0142_NEW_NODES.intersection(nodes_map)
    scoped_edges = [e for e in edges if _is_dec_0142_scope_edge(e)]
    scoped_tuples = [_dec_0142_tuple(e) for e in scoped_edges]
    scoped_ids = [_dec_0141_assertion_id(e) for e in scoped_edges]

    # Complete pre-0142 baseline (INT-20261225-005)
    if (
        not present_nodes
        and len(scoped_edges) == 3
        and set(scoped_tuples) == DEC_0142_OLD_UPDATES
        and set(scoped_ids) == DEC_0142_RETIRED_IDS
    ):
        if authority is not None and "DEC-2026-0142" in authority:
            raise ValueError("Partial DEC-2026-0142 release: missing Basic Gear migration under integrated authority")
        return False

    if present_nodes != DEC_0142_NEW_NODES:
        raise ValueError(
            f"Partial DEC-2026-0142 release: missing registrations ({sorted(DEC_0142_NEW_NODES - present_nodes)})"
        )
    if "item_house_ale" in nodes_map:
        raise ValueError("Partial DEC-2026-0142 release: item_house_ale must remain at degree 0")

    expected_tuples = DEC_0142_NEW_UPDATES | DEC_0142_NEW_ADDITIONS
    if (
        DEC_0142_RETIRED_IDS.intersection(scoped_ids)
        or len(scoped_edges) != 25
        or set(scoped_tuples) != expected_tuples
        or set(scoped_ids) != DEC_0142_EXPECTED_IDS
    ):
        raise ValueError(
            f"Partial DEC-2026-0142 release: expected exact 3 CAS updates + 22 additions (25 scoped assertions), got {len(scoped_edges)}"
        )

    for nid, exp_deg in DEC_0142_NEW_NODE_DEGREES.items():
        got_deg = nodes_map[nid].get("degree")
        exp_deg += _table_delta(edges, nid)
        if got_deg is not None and int(got_deg) != exp_deg:
            raise ValueError(f"Partial DEC-2026-0142 release: wrong {nid} degree {got_deg!r} (expected {exp_deg})")
    gear_deg = (nodes_map.get("item_gear") or {}).get("degree")
    if gear_deg is not None and int(gear_deg) != 26 + _table_delta(edges, "item_gear") - int(_magic_02_complete(edges, authority)) + 2 * int(edges[2192:2282] == MISHAP_ROWS):
        raise ValueError(f"Partial DEC-2026-0142 release: wrong item_gear degree {gear_deg!r}")
    weapon_deg = (nodes_map.get("item_weapon") or {}).get("degree")
    if weapon_deg is not None and int(weapon_deg) != (
        44
        + int(any(e == MAGIC_01_ROWS[7] for e in edges))
        + 2 * int(_magic_02_complete(edges, authority))
        + 2 * int(_magic_02_complete(edges, authority) and _priest_effects_complete(edges, authority))
        + 5 * int(_core_class_effects_complete(nodes_map, edges, authority))
        + _table_delta(edges, "item_weapon")
        + int(len(edges) >= 2192 and edges[2186] == HAND_ROWS[0])
    ):
        raise ValueError(f"Partial DEC-2026-0142 release: wrong item_weapon degree {weapon_deg!r}")

    if authority is not None and "DEC-2026-0142" not in authority:
        raise ValueError("Partial DEC-2026-0142 release: Basic Gear migration present without DEC-2026-0142 authority")
    return True


def _is_dec_0137_scope_edge(e):
    """Identify any edge belonging to the DEC-2026-0137 mode/reach/distance/CS3-table/Core-slot domains."""
    src, etype, tgt = e["source_id"], e["edge_type"], e["target_id"]
    if src.startswith("weapon_") and etype == "GATES" and tgt in ("cbt_melee_attack", "cbt_ranged_attack"):
        return True
    if src == "weapon_pike" and etype == "MODIFIES" and tgt == "cbt_melee_attack":
        return True
    if src == "rule_distance" and etype == "FEEDS_INTO" and tgt == "tbl_weapons":
        return True
    if src == DEC_0137_NODE or tgt == DEC_0137_NODE:
        return True
    if src in ("weapon_bastard_sword", "weapon_greataxe", "weapon_greatsword") and etype == "FEEDS_INTO" and tgt == "rule_gear_capacity":
        return True
    return False


def _validate_dec_0137_weapon_state(nodes_map, edges, authority=None):
    """Guard complete INT-20261225-001 baseline vs complete DEC-2026-0137/0138 successor."""
    has_node = DEC_0137_NODE in nodes_map
    scoped = [e for e in edges if _is_dec_0137_scope_edge(e)]
    present_keys = [
        tuple(str(e.get(k, "") or "") for k in DEC_0137_FIELDS)
        for e in scoped
    ]
    if not has_node and not scoped:
        if authority is not None and ("DEC-2026-0137" in authority or "DEC-2026-0138" in authority):
            raise ValueError("Partial DEC-2026-0137 release: missing weapon migration under integrated authority")
        return False

    if not has_node:
        raise ValueError("Partial DEC-2026-0137 release: missing tbl_new_gear_weapons node")
    if len(present_keys) != len(DEC_0137_KEYS) or set(present_keys) != DEC_0137_KEYS:
        raise ValueError(
            f"Partial DEC-2026-0137 release: expected exact 38 mode/reach/distance/table/slot edges, got {len(present_keys)}"
        )
    if authority is not None:
        has_both = {"DEC-2026-0137", "DEC-2026-0138"}.issubset(authority)
        if not has_both:
            raise ValueError(
                "Partial DEC-2026-0137 release: weapon migration present without joint DEC-2026-0137 + DEC-2026-0138 authority"
            )
    return True


def _integrated_shadowdark_authority(root=ROOT):
    """Collect integrated Shadowdark Decision IDs and return (authority_set, latest_manifest_dict)."""
    manifests_dir = root / "rulesets" / "shadowdark" / "manifests"
    manifests = sorted(manifests_dir.glob("INT-????????-???.json"))
    if not manifests:
        return set(), None
    authority = set()
    latest = None
    for path in manifests:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("status") != "integrated":
            continue
        authority.update(doc.get("architect_decisions") or [])
        authority.update((doc.get("release") or {}).get("authority") or [])
        latest = doc
    return authority, latest


def _validate_dec_0136_shuriken_state(edges, authority=None):
    """Guard complete INT-20261224-005 baseline vs complete DEC-2026-0136 successor."""
    speed_rows = [
        e for e in edges
        if e["source_id"] == "weapon_shuriken"
        and e["edge_type"] == "MODIFIES"
        and e["target_id"] == "ex_movement"
        and e.get("aspect", "") == "caltrop speed reduction"
        and e.get("book", "") == "CS2"
        and str(e.get("page", "")) == "17"
    ]
    if len(speed_rows) == 0:
        raise ValueError("Partial DEC-2026-0136 release: neither shuriken speed assertion present")
    if len(speed_rows) > 1:
        raise ValueError(
            f"Partial DEC-2026-0136 release: duplicate or mixed shuriken speed assertions ({len(speed_rows)})"
        )
    speed = speed_rows[0]
    cond = speed.get("condition", "")
    if cond not in (DEC_0136_OLD_CONDITION, DEC_0136_NEW_CONDITION):
        raise ValueError(f"Partial DEC-2026-0136 release: mismatched shuriken speed condition {cond!r}")
    if speed.get("section", "") != "NEW WEAPONS" or (speed.get("polarity", ""), speed.get("polarity_basis", "")) != ("worsens", "read"):
        raise ValueError("Partial DEC-2026-0136 release: altered shuriken speed metadata")

    damage_rows = [
        e for e in edges
        if e["source_id"] == "weapon_shuriken"
        and e["edge_type"] == "TRIGGERS"
        and e["target_id"] == "rule_damage"
        and e.get("aspect", "") == "contact damage"
        and e.get("book", "") == "CS2"
        and str(e.get("page", "")) == "17"
    ]
    if len(damage_rows) != 1:
        raise ValueError("Partial DEC-2026-0136 release: missing or duplicate shuriken contact damage sibling")
    dmg = damage_rows[0]
    if (
        dmg.get("condition", "") != DEC_0136_NEW_CONDITION
        or dmg.get("section", "") != "NEW WEAPONS TABLE"
        or (dmg.get("polarity", ""), dmg.get("polarity_basis", "")) != ("inflicts", "read")
    ):
        raise ValueError("Partial DEC-2026-0136 release: altered shuriken contact damage sibling")

    if authority is not None:
        has_0136 = "DEC-2026-0136" in authority
        if has_0136 and cond != DEC_0136_NEW_CONDITION:
            raise ValueError("Partial DEC-2026-0136 release: retired shuriken speed ID under DEC-2026-0136 authority")
        if not has_0136 and cond != DEC_0136_OLD_CONDITION:
            raise ValueError("Partial DEC-2026-0136 release: successor shuriken speed ID under prior authority")


def _magic_01_rows():
    path = ROOT / "books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0143-r02.edges.csv"
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != "2113494cbc4ecbd98ee18700668ca36b0d880d63f37762316b87aa3a263063da":
        raise ValueError("Changed SD-MAGIC-ITEMS-01 rows")
    return list(csv.DictReader(data.decode().splitlines()))


MAGIC_01_ROWS = _magic_01_rows()
MAGIC_01_AUTH = {"DEC-2026-0143", "DEC-2026-0144"}
MAGIC_01_IDS = {_dec_0141_assertion_id(row) for row in MAGIC_01_ROWS}


def _magic_01_complete(edges, authority):
    rows = [e for e in edges if _dec_0141_assertion_id(e) in MAGIC_01_IDS]
    active = MAGIC_01_AUTH.intersection(authority or ())
    if not rows and not active:
        return False
    if (authority is not None and active != MAGIC_01_AUTH) or rows != MAGIC_01_ROWS:
        raise ValueError("Partial DEC-2026-0143/0144 release or incorrect wand polarity")
    return True


def _magic_02_rows():
    import yaml
    data = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0145.yaml").read_bytes()
    if hashlib.sha256(data).hexdigest() != "a2e88e357e3b5c2eff29db8bf2ecff4ed930efba80315bf65c43e4c521f9632c":
        raise ValueError("Changed DEC-2026-0145")
    spec = yaml.safe_load(data)["canonical_migration"]
    return spec["updates"], [x["row"] for x in spec["additions"]]


MAGIC_02_UPDATES, MAGIC_02_ROWS = _magic_02_rows()
MAGIC_02_IDS = {_dec_0141_assertion_id(r) for r in MAGIC_02_ROWS}
MAGIC_02_IDS.update(x["assertion_id"] for x in MAGIC_02_UPDATES)


def _magic_02_complete(edges, authority):
    active = "DEC-2026-0145" in (authority or ())
    ids = [_dec_0141_assertion_id(e) for e in edges]
    if not active and not MAGIC_02_IDS.intersection(ids):
        return False
    if authority is not None and (not active or not MAGIC_01_AUTH <= set(authority)):
        raise ValueError("Missing DEC-2026-0145 authority or predecessor")
    if edges[2071:2105] != MAGIC_02_ROWS or len(MAGIC_02_IDS.intersection(ids)) != 39:
        raise ValueError("Incomplete DEC-2026-0145 additions or updates")
    if sum(i in MAGIC_02_IDS for i in ids) != 39:
        raise ValueError("Duplicate DEC-2026-0145 row")
    for change in MAGIC_02_UPDATES:
        if edges[change["canonical_line"] - 2] != change["row"] or change["previous_assertion_id"] in ids:
            raise ValueError("Stale DEC-2026-0145 replacement")
    return True


def _magic_03_rows():
    import yaml
    data = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0146.yaml").read_bytes()
    if hashlib.sha256(data).hexdigest() != "e38168ef615bdaa75d485c8b599f32338516f82f63d3c53baa767d5d112110ac":
        raise ValueError("Changed DEC-2026-0146")
    spec = yaml.safe_load(data)["canonical_migration"]
    return spec["updates"], [x["row"] for x in spec["additions"]]


MAGIC_03_UPDATES, MAGIC_03_ROWS = _magic_03_rows()
MAGIC_03_IDS = {_dec_0141_assertion_id(r) for r in MAGIC_03_ROWS}
MAGIC_03_IDS.update(x["assertion_id"] for x in MAGIC_03_UPDATES)


def _magic_03_complete(edges, authority):
    active = "DEC-2026-0146" in (authority or ())
    ids = [_dec_0141_assertion_id(e) for e in edges]
    if not active and not MAGIC_03_IDS.intersection(ids):
        return False
    if authority is not None and (not active or not (MAGIC_01_AUTH | {"DEC-2026-0145"}) <= set(authority)):
        raise ValueError("Missing DEC-2026-0146 authority or predecessor")
    if edges[2105:2121] != MAGIC_03_ROWS or len(MAGIC_03_IDS.intersection(ids)) != 31:
        raise ValueError("Incomplete DEC-2026-0146 additions or updates")
    if sum(i in MAGIC_03_IDS for i in ids) != 31:
        raise ValueError("Duplicate DEC-2026-0146 row")
    for change in MAGIC_03_UPDATES:
        if edges[change["canonical_line"] - 2] != change["row"] or change["previous_assertion_id"] in ids:
            raise ValueError("Stale DEC-2026-0146 replacement")
    return True


def _priest_effects_rows():
    import yaml
    data = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0147.yaml").read_bytes()
    if hashlib.sha256(data).hexdigest() != "d243cded0c38b240c25e4d134ff4072b24f7637b0b95fe076cce3636e333f19e":
        raise ValueError("Changed DEC-2026-0147")
    spec = yaml.safe_load(data)["canonical_migration"]
    return spec["updates"], [x["row"] for x in spec["additions"]]


PRIEST_EFFECTS_UPDATES, PRIEST_EFFECTS_ROWS = _priest_effects_rows()
PRIEST_EFFECTS_IDS = {_dec_0141_assertion_id(r) for r in PRIEST_EFFECTS_ROWS}
PRIEST_EFFECTS_IDS.update(x["assertion_id"] for x in PRIEST_EFFECTS_UPDATES)


def _priest_effects_complete(edges, authority):
    active = "DEC-2026-0147" in (authority or ())
    ids = [_dec_0141_assertion_id(e) for e in edges]
    if not active and not PRIEST_EFFECTS_IDS.intersection(ids):
        return False
    if authority is not None and (not active or not (MAGIC_01_AUTH | {"DEC-2026-0145","DEC-2026-0146"}) <= set(authority)):
        raise ValueError("Missing DEC-2026-0147 authority or predecessor")
    if edges[2121:2135] != PRIEST_EFFECTS_ROWS or len(PRIEST_EFFECTS_IDS.intersection(ids)) != 18:
        raise ValueError("Incomplete DEC-2026-0147 additions or updates")
    if sum(i in PRIEST_EFFECTS_IDS for i in ids) != 18:
        raise ValueError("Duplicate DEC-2026-0147 row")
    for change in PRIEST_EFFECTS_UPDATES:
        if edges[change["canonical_line"] - 2] != change["row"] or change["previous_assertion_id"] in ids:
            raise ValueError("Stale DEC-2026-0147 replacement")
    return True


def _core_class_effects_spec():
    import yaml
    data = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0148.yaml").read_bytes()
    if hashlib.sha256(data).hexdigest() != "1bbbb25344dbdc5d5fe9c6e03c19179955b579668e1fa7266060f999849d5610":
        raise ValueError("Changed DEC-2026-0148")
    spec = yaml.safe_load(data)["canonical_migration"]
    return [x["row"] for x in spec["additions"]]


CORE_CLASS_EFFECTS_ROWS = _core_class_effects_spec()
CORE_CLASS_EFFECTS_IDS = {_dec_0141_assertion_id(r) for r in CORE_CLASS_EFFECTS_ROWS}
DEC_0148_NEW_CANONICAL_NODES = frozenset({"item_holy_symbol", "item_thieves_tools", "lang_celestial"})
DEC_0148_NEW_NODE_LABELS = {
    "item_holy_symbol": "Holy Symbol",
    "item_thieves_tools": "Thieves\u2019 Tools",
    "lang_celestial": "Celestial",
}
DEC_0148_NEW_NODE_DEGREES = {
    "item_holy_symbol": 2,
    "item_thieves_tools": 2,
    "lang_celestial": 1,
}


def _core_class_effects_complete(nodes_map, edges, authority):
    active = "DEC-2026-0148" in (authority or ())
    ids = [_dec_0141_assertion_id(e) for e in edges]
    present_nodes = DEC_0148_NEW_CANONICAL_NODES.intersection(nodes_map)
    if not active and not present_nodes and not CORE_CLASS_EFFECTS_IDS.intersection(ids):
        return False
    pred_auth = MAGIC_01_AUTH | {"DEC-2026-0145", "DEC-2026-0146", "DEC-2026-0147"}
    if authority is not None and (not active or not pred_auth <= set(authority)):
        raise ValueError("Partial DEC-2026-0148 release: missing authority or predecessor")
    if present_nodes != DEC_0148_NEW_CANONICAL_NODES:
        raise ValueError(
            f"Partial DEC-2026-0148 release: missing canonical nodes {sorted(DEC_0148_NEW_CANONICAL_NODES - present_nodes)}"
        )
    if "item_house_ale" in nodes_map:
        raise ValueError("Partial DEC-2026-0148 release: item_house_ale must remain at degree 0")
    has_0149_complete = (
        (authority is None or "DEC-2026-0149" in authority)
        and len(edges) >= 2171
        and edges[2161:2171] == HOLY_SYMBOL_PRESENTATION_ROWS
        and len(HOLY_SYMBOL_PRESENTATION_IDS.intersection(ids)) == 10
        and sum(i in HOLY_SYMBOL_PRESENTATION_IDS for i in ids) == 10
    )
    for nid, exp_label in DEC_0148_NEW_NODE_LABELS.items():
        node = nodes_map[nid]
        if node.get("label") is not None and node.get("label") != exp_label:
            raise ValueError(f"Partial DEC-2026-0148 release: wrong {nid} label {node.get('label')!r}")
        got_deg = node.get("degree")
        exp_deg = DEC_0148_NEW_NODE_DEGREES[nid] + _table_delta(edges, nid) + (2 if nid == "item_holy_symbol" and has_0149_complete else 0)
        if got_deg is not None and int(got_deg) != exp_deg:
            raise ValueError(f"Partial DEC-2026-0148 release: wrong {nid} degree {got_deg!r}")
    if edges[2135:2161] != CORE_CLASS_EFFECTS_ROWS or len(CORE_CLASS_EFFECTS_IDS.intersection(ids)) != 26:
        raise ValueError("Partial DEC-2026-0148 release: incomplete additions or wrong append order")
    if sum(i in CORE_CLASS_EFFECTS_IDS for i in ids) != 26:
        raise ValueError("Partial DEC-2026-0148 release: duplicate row")
    return True


def _holy_symbol_presentation_spec():
    import yaml
    data = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0149.yaml").read_bytes()
    if hashlib.sha256(data).hexdigest() != "e2311e3fe935c8563d9e06d868ce0c6ddfc6cfab0f7974a25aa0e7aeaa52af19":
        raise ValueError("Changed DEC-2026-0149")
    spec = yaml.safe_load(data)["canonical_migration"]
    return [x["row"] for x in spec["additions"]]


HOLY_SYMBOL_PRESENTATION_ROWS = _holy_symbol_presentation_spec()
HOLY_SYMBOL_PRESENTATION_IDS = {_dec_0141_assertion_id(r) for r in HOLY_SYMBOL_PRESENTATION_ROWS}


def _holy_symbol_presentation_complete(nodes_map, edges, authority):
    active = "DEC-2026-0149" in (authority or ())
    ids = [_dec_0141_assertion_id(e) for e in edges]
    present_ids = HOLY_SYMBOL_PRESENTATION_IDS.intersection(ids)
    if not active and not present_ids:
        return False
    pred_auth = MAGIC_01_AUTH | {"DEC-2026-0145", "DEC-2026-0146", "DEC-2026-0147", "DEC-2026-0148"}
    if authority is not None and (not active or not pred_auth <= set(authority)):
        raise ValueError("Partial DEC-2026-0149 release: missing authority or predecessor")
    if "item_house_ale" in nodes_map:
        raise ValueError("Partial DEC-2026-0149 release: item_house_ale must remain at degree 0")
    if "item_holy_symbol" not in nodes_map:
        raise ValueError("Partial DEC-2026-0149 release: missing item_holy_symbol")
    holy_deg = nodes_map["item_holy_symbol"].get("degree")
    if holy_deg is not None and int(holy_deg) != 4 + _table_delta(edges, "item_holy_symbol"):
        raise ValueError(f"Partial DEC-2026-0149 release: wrong item_holy_symbol degree {holy_deg!r}")
    if edges[2161:2171] != HOLY_SYMBOL_PRESENTATION_ROWS or len(present_ids) != 10:
        raise ValueError("Partial DEC-2026-0149 release: incomplete additions or wrong append order")
    if sum(i in HOLY_SYMBOL_PRESENTATION_IDS for i in ids) != 10:
        raise ValueError("Partial DEC-2026-0149 release: duplicate row")
    return True


def _armor_table_complete(edges, authority):
    import yaml
    key = "DEC-2026-0150"
    data = (ROOT / f"rulesets/shadowdark/escalations/decisions/{key}.yaml").read_bytes()
    if hashlib.sha256(data).hexdigest() != "a7c042bbb7f2ea9df1488e30bba45652771ce641623d8a923216220658e8f4f5":
        raise ValueError("Changed DEC-2026-0150")
    spec = yaml.safe_load(data)["canonical_migration"]["additions"]
    rows = [x["row"] for x in spec]
    refs = {x["assertion_id"] for x in spec}
    hits = [r for r in edges if _dec_0141_assertion_id(r) in refs]
    if not hits and key not in (authority or ()):
        return False
    if authority is not None and not {key, "DEC-2026-0149"} <= set(authority):
        raise ValueError("Partial DEC-2026-0150 authority")
    if len(rows) != 15 or hits != rows or edges[2171:2186] != rows:
        raise ValueError("Partial DEC-2026-0150 armor table release")
    return True


def _hand_use_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0151.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "bca96cbfa19d1d3605ec1381f3095e5ae4410409df776a857ef56a0c2242cd25":
        raise ValueError("Changed DEC-2026-0151")
    return yaml.safe_load(raw)["canonical_migration"]


HAND_SPEC = _hand_use_spec()
HAND_UPDATE, = HAND_SPEC["updates"]
HAND_ROWS = [x["row"] for x in HAND_SPEC["additions"]]
HAND_REFS = {x["assertion_id"] for x in HAND_SPEC["additions"]}


def _hand_use_complete(nodes, edges, authority):
    node = nodes.get("cbt_hand_use")
    hits = [r for r in edges if _dec_0141_assertion_id(r) in HAND_REFS]
    revised = len(edges) > 1107 and edges[1107] == HAND_UPDATE["row"]
    if not hits and not revised and node is None and "DEC-2026-0151" not in (authority or ()):
        return False
    if authority is not None and not {"DEC-2026-0150", "DEC-2026-0151"} <= set(authority):
        raise ValueError("Partial DEC-2026-0151 authority")
    if not revised or HAND_UPDATE["before"] in edges or hits != HAND_ROWS or edges[2186:2192] != HAND_ROWS:
        raise ValueError("Partial DEC-2026-0151 grip or hand rows")
    if not node or node["label"] != "Hand Use" or node["kind"] != "cbt" or int(node["degree"]) != 5 + _remaining_supplements_delta(edges, "cbt_hand_use"):
        raise ValueError("Partial DEC-2026-0151 registration")
    return True


def _mishap_rows():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0152.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "2931bfbf8ef1019d5e003beca688e8bed8db06e2197cdd250b766648cc04fc09":
        raise ValueError("Changed DEC-2026-0152")
    return [x["row"] for x in yaml.safe_load(raw)["canonical_migration"]["additions"]]


MISHAP_ROWS = _mishap_rows()


def _mishaps_complete(nodes, edges, authority):
    node = nodes.get("monster_grimlow")
    if (node is None and "DEC-2026-0152" not in (authority or ())
            and not any(r in MISHAP_ROWS for r in edges[2192:])):
        return False
    if authority is not None and not {"DEC-2026-0151", "DEC-2026-0152"} <= set(authority):
        raise ValueError("Partial DEC-2026-0152 authority")
    if edges[2192:2282] != MISHAP_ROWS or any(r in MISHAP_ROWS for r in edges[2282:]):
        raise ValueError("Partial DEC-2026-0152 outcomes")
    if not node or node["label"] != "Grimlow" or node["kind"] != "monster" or int(node["degree"]) != 1 + _creature_delta(edges, "monster_grimlow"):
        raise ValueError("Partial DEC-2026-0152 activation")
    return True


def _gameplay_rows():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0153.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "b4787acaa2aa43b0220a1d1581a7a5fa849804a8833661df4e5720fcb310e05d":
        raise ValueError("Changed DEC-2026-0153")
    return [x["row"] for x in yaml.safe_load(raw)["canonical_migration"]["additions"]]


GAMEPLAY_ROWS = _gameplay_rows()
GAMEPLAY_NODES = {"rule_conditions": ("Conditions", 6), "rule_stat_damage": ("Stat Damage", 2)}


def _gameplay_complete(nodes, edges, authority):
    if (not GAMEPLAY_NODES.keys() & nodes.keys() and "DEC-2026-0153" not in (authority or ())
            and not any(r in GAMEPLAY_ROWS for r in edges)):
        return False
    if authority is not None and not {"DEC-2026-0152", "DEC-2026-0153"} <= set(authority):
        raise ValueError("Partial DEC-2026-0153 authority")
    if edges[2282:2296] != GAMEPLAY_ROWS or [e for e in edges if e in GAMEPLAY_ROWS] != GAMEPLAY_ROWS:
        raise ValueError("Partial DEC-2026-0153 outcomes")
    for key, (label, degree) in GAMEPLAY_NODES.items():
        node = nodes.get(key)
        if not node or node["label"] != label or node["kind"] != "rule" or int(node["degree"]) != degree + _table_delta(edges, key):
            raise ValueError("Partial DEC-2026-0153 registration")
    return True


def _table_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0154.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "c66e10c6e9a4986e8e7ecc1dc6c2bf0a685b7fdb5421f1eff7154e333ee72e3e":
        raise ValueError("Changed DEC-2026-0154")
    return yaml.safe_load(raw)["canonical_migration"]


TABLE_SPEC = _table_spec()
TABLE_ROWS = [x["row"] for x in TABLE_SPEC["additions"]]
TABLE_NODES = {x["id"]: x for x in TABLE_SPEC["registrations"]}


def _higher_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0155.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "4a7a27e6b644dca7bbe67e7b3c8ba150cc7b13d00bf8831d338e68de44831b13":
        raise ValueError("Changed DEC-2026-0155")
    return yaml.safe_load(raw)["canonical_migration"]


HIGHER_SPEC = _higher_spec()
HIGHER_ROWS = [x["row"] for x in HIGHER_SPEC["additions"]]


def _higher_complete(edges, authority):
    if "DEC-2026-0155" not in (authority or ()) and not any(r in HIGHER_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0154", "DEC-2026-0155"} <= set(authority or ())
            or edges[2479:2562] != HIGHER_ROWS
            or any(r in HIGHER_ROWS for r in edges[:2479] + edges[2562:])):
        raise ValueError("Partial DEC-2026-0155 higher treasure")
    return True


def _mon01_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0156.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "1cd1b37f904e1dd1f9550c02af857ab6b41d170c0a9ab70bc105c7bedf70fa2b":
        raise ValueError("Changed DEC-2026-0156")
    return yaml.safe_load(raw)["canonical_migration"]


MON01_SPEC = _mon01_spec()
MON01_ROWS = [x["row"] for x in MON01_SPEC["additions"]]


def _mon01_complete(nodes, edges, authority):
    acts = MON01_SPEC["registered_activations"]
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and "DEC-2026-0156" not in (authority or ()) and not any(r in MON01_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0155", "DEC-2026-0156"} <= set(authority or ())
            or edges[2562:2612] != MON01_ROWS
            or any(r in MON01_ROWS for r in edges[:2562] + edges[2612:])):
        raise ValueError("Partial DEC-2026-0156 monster effects")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != MON01_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _creature_delta(edges, act["id"])
                    + (MON02_SPEC["expected_registry_degree_changes"].get(act["id"], 0) if edges[2612:2778]==MON02_ROWS else 0)):
            raise ValueError("Partial DEC-2026-0156 activation")
    return True


def _mon02_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0157.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "7ef49bf8aaa1956386e3d4aca0ecc8c793b12b844fc6fc20aad646b3a6398487":
        raise ValueError("Changed DEC-2026-0157")
    return yaml.safe_load(raw)["canonical_migration"]


MON02_SPEC = _mon02_spec()
MON02_ROWS = [x["row"] for x in MON02_SPEC["additions"]]


def _mon02_complete(nodes, edges, authority):
    acts = MON02_SPEC["registered_activations"]
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and "DEC-2026-0157" not in (authority or ()) and not any(r in MON02_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0156", "DEC-2026-0157"} <= set(authority or ())
            or edges[2612:2778] != MON02_ROWS
            or any(r in MON02_ROWS for r in edges[:2612] + edges[2778:])):
        raise ValueError("Partial DEC-2026-0157 monster effects")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != MON02_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _creature_delta(edges, act["id"])):
            raise ValueError("Partial DEC-2026-0157 activation")
    return True


def _mon03_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0158.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "ee7f925d786eba9933d2c2602f1a10bd8a4f4e70ea74e111d0400994b126bd0e":
        raise ValueError("Changed DEC-2026-0158")
    return yaml.safe_load(raw)["canonical_migration"]


MON03_SPEC = _mon03_spec()
MON03_ROWS = [x["row"] for x in MON03_SPEC["additions"]]


def _mon03_complete(nodes, edges, authority):
    acts = MON03_SPEC["registered_activations"]
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and "DEC-2026-0158" not in (authority or ()) and not any(r in MON03_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0157", "DEC-2026-0158"} <= set(authority or ())
            or edges[2778:3041] != MON03_ROWS
            or any(r in MON03_ROWS for r in edges[:2778] + edges[3041:])):
        raise ValueError("Partial DEC-2026-0158 monster effects")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != MON03_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _creature_delta(edges, act["id"])
                    + (SUPP2_SPEC["expected_registry_degree_changes"].get(act["id"], 0) if edges[3408:3639]==SUPP2_ROWS else 0)
                    + (MON04_SPEC["expected_registry_degree_changes"].get(act["id"], 0) if edges[3041:3232]==MON04_ROWS else 0)):
            raise ValueError("Partial DEC-2026-0158 activation")
    return True


def _mon04_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0159.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "c59b2fead9bc40d607bfadfa6ea82bf6cc982c7e9d7bb4fff55eb4b7a44d3a7b":
        raise ValueError("Changed DEC-2026-0159")
    return yaml.safe_load(raw)["canonical_migration"]


MON04_SPEC = _mon04_spec()
MON04_ROWS = [x["row"] for x in MON04_SPEC["additions"]]


def _mon04_complete(nodes, edges, authority):
    acts = MON04_SPEC["registered_activations"]
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and "DEC-2026-0159" not in (authority or ()) and not any(r in MON04_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0158", "DEC-2026-0159"} <= set(authority or ())
            or edges[3041:3232] != MON04_ROWS
            or any(r in MON04_ROWS for r in edges[:3041] + edges[3232:])):
        raise ValueError("Partial DEC-2026-0159 monster effects")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != MON04_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _creature_delta(edges, act["id"])
                    + (SUPP2_SPEC["expected_registry_degree_changes"].get(act["id"], 0) if edges[3408:3639]==SUPP2_ROWS else 0)):
            raise ValueError("Partial DEC-2026-0159 activation")
    return True


def _lair_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0160.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "a109f5adf4eee3ab7f28ca3e7037b8e8894507a8fabb838d71bbb9414f78aac5":
        raise ValueError("Changed DEC-2026-0160")
    return yaml.safe_load(raw)["canonical_migration"]


LAIR_SPEC = _lair_spec()
LAIR_ROWS = [x["row"] for x in LAIR_SPEC["additions"]]


def _lair_complete(nodes, edges, authority):
    acts = LAIR_SPEC["registrations"]
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and "DEC-2026-0160" not in (authority or ()) and not any(r in LAIR_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0159", "DEC-2026-0160"} <= set(authority or ())
            or edges[3232:3237] != LAIR_ROWS
            or any(r in LAIR_ROWS for r in edges[:3232] + edges[3237:])):
        raise ValueError("Partial DEC-2026-0160 dragon lair")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != LAIR_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _creature_delta(edges, act["id"])):
            raise ValueError("Partial DEC-2026-0160 registration")
    return True


def _supp1_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0162.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "cb38525ec2298e71d2b738ae6fcf4368f6461479885c0ab9bd4777e7addfc015":
        raise ValueError("Changed DEC-2026-0161")
    return yaml.safe_load(raw)["canonical_migration"]


SUPP1_SPEC = _supp1_spec()
SUPP1_ROWS = [x["row"] for x in SUPP1_SPEC["additions"]]


def _supp1_complete(nodes, edges, authority):
    acts = (SUPP1_SPEC["registrations"] + SUPP1_SPEC["registered_activations"])
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and not {"DEC-2026-0161","DEC-2026-0162"}.intersection(authority or ()) and not any(r in SUPP1_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0160", "DEC-2026-0161", "DEC-2026-0162"} <= set(authority or ())
            or edges[3237:3408] != SUPP1_ROWS
            or any(r in SUPP1_ROWS for r in edges[:3237] + edges[3408:])):
        raise ValueError("Partial DEC-2026-0161 CS1")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != SUPP1_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _creature_delta(edges, act["id"])
                    + (FOLLOWUPS_SPEC["expected_registry_degree_changes"].get(act["id"], 0) if edges[3712:3820]==FOLLOWUPS_ROWS else 0)):
            raise ValueError("Partial DEC-2026-0161 registration")
    return True


def _supp2_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0163.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "8a0373c9a7e39edfbe77074c3be1df0d9dae600a7db8246329876f31a4cd0f84":
        raise ValueError("Changed DEC-2026-0163")
    return yaml.safe_load(raw)["canonical_migration"]


SUPP2_SPEC = _supp2_spec()
SUPP2_ROWS = [x["row"] for x in SUPP2_SPEC["additions"]]


def _supp2_complete(nodes, edges, authority):
    acts = (SUPP2_SPEC["registrations"] + SUPP2_SPEC["registered_activations"])
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and not {"DEC-2026-0163"}.intersection(authority or ()) and not any(r in SUPP2_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0161", "DEC-2026-0163", "DEC-2026-0162"} <= set(authority or ())
            or edges[3408:3639] != SUPP2_ROWS
            or any(r in SUPP2_ROWS for r in edges[:3408] + edges[3639:])):
        raise ValueError("Partial DEC-2026-0163 CS2")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != SUPP2_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _creature_delta(edges, act["id"])
                    + (FOLLOWUPS_SPEC["expected_registry_degree_changes"].get(act["id"], 0) if edges[3712:3820]==FOLLOWUPS_ROWS else 0)):
            raise ValueError("Partial DEC-2026-0163 registration")
    return True


def _supp3_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0164.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "dff4b33e6eb0eb7b5e664e68f0a3647b1ebfd07eaabedabc4c73bafb5f7ab538":
        raise ValueError("Changed DEC-2026-0164")
    return yaml.safe_load(raw)["canonical_migration"]


SUPP3_SPEC = _supp3_spec()
SUPP3_ROWS = [x["row"] for x in SUPP3_SPEC["additions"]]


def _supp3_complete(nodes, edges, authority):
    acts = (SUPP3_SPEC["registrations"] + SUPP3_SPEC["registered_activations"])
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and not {"DEC-2026-0164"}.intersection(authority or ()) and not any(r in SUPP3_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0161", "DEC-2026-0164", "DEC-2026-0163"} <= set(authority or ())
            or edges[3639:3712] != SUPP3_ROWS
            or any(r in SUPP3_ROWS for r in edges[:3639] + edges[3712:])):
        raise ValueError("Partial DEC-2026-0164 CS3")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != SUPP3_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _creature_delta(edges, act["id"])):
            raise ValueError("Partial DEC-2026-0164 registration")
    return True


def _followups_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0165.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "243852641021559369e38e50b3f15b1757d79ce7bd5d48e6052d7ebfedcc2179":
        raise ValueError("Changed DEC-2026-0165")
    return yaml.safe_load(raw)["canonical_migration"]


FOLLOWUPS_SPEC = _followups_spec()
FOLLOWUPS_ROWS = [x["row"] for x in FOLLOWUPS_SPEC["additions"]]


def _followups_complete(nodes, edges, authority):
    acts = (FOLLOWUPS_SPEC["registrations"] + FOLLOWUPS_SPEC["registered_activations"])
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and not {"DEC-2026-0165"}.intersection(authority or ()) and not any(r in FOLLOWUPS_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0161", "DEC-2026-0165", "DEC-2026-0164"} <= set(authority or ())
            or edges[3712:3820] != FOLLOWUPS_ROWS
            or any(r in FOLLOWUPS_ROWS for r in edges[:3712] + edges[3820:])):
        raise ValueError("Partial DEC-2026-0165 cumulative follow-ups")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != FOLLOWUPS_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _creature_delta(edges, act["id"])):
            raise ValueError("Partial DEC-2026-0165 registration")
    return True


def _creatures_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0167.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "cbc1bd135bf82a9bf070d1c8906891f0b84822ac6d43fb9273c8bc3c5b86a87f":
        raise ValueError("Changed DEC-2026-0166")
    return yaml.load(raw, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))["canonical_migration"]


CREATURES_SPEC = _creatures_spec()
CREATURES_ROWS = [x["row"] for x in CREATURES_SPEC["additions"]]


def _creatures_complete(nodes, edges, authority):
    acts = (CREATURES_SPEC["registrations"] + CREATURES_SPEC["registered_activations"])
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and not {"DEC-2026-0166","DEC-2026-0167"}.intersection(authority or ()) and not any(r in CREATURES_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0161", "DEC-2026-0166", "DEC-2026-0167", "DEC-2026-0165"} <= set(authority or ())
            or edges[3820:5086] != CREATURES_ROWS
            or any(r in CREATURES_ROWS for r in edges[:3820] + edges[5086:])):
        raise ValueError("Partial DEC-2026-0166 residual monsters")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != CREATURES_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _residual_core_delta(edges, act["id"])):
            raise ValueError("Partial DEC-2026-0166 registration")
    return True



def _remaining_supplements_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0173.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "8b12ca1ccdae4613cd6350318ac93d9087bfed252d13306e70f4fb9ec4ab41e5":
        raise ValueError("Changed DEC-2026-0171")
    return yaml.load(raw, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))["canonical_migration"]


REMAINING_SUPPLEMENTS_SPEC = _remaining_supplements_spec()
REMAINING_SUPPLEMENTS_ROWS = [x["row"] for x in REMAINING_SUPPLEMENTS_SPEC["additions"]]


def _remaining_supplements_complete(nodes, edges, authority):
    acts = (REMAINING_SUPPLEMENTS_SPEC["registrations"] + REMAINING_SUPPLEMENTS_SPEC["registered_activations"])
    refs = {tuple(sorted(row.items())) for row in REMAINING_SUPPLEMENTS_ROWS}
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and not {"DEC-2026-0171","DEC-2026-0172","DEC-2026-0173"}.intersection(authority or ()) and not any(tuple(sorted(r.items())) in refs for r in edges):
        return False
    if (not {"DEC-2026-0168", "DEC-2026-0169", "DEC-2026-0171", "DEC-2026-0172", "DEC-2026-0173"} <= set(authority or ())
            or edges[5168:5792] != REMAINING_SUPPLEMENTS_ROWS
            or any(tuple(sorted(r.items())) in refs for r in edges[:5168] + edges[5792:])):
        raise ValueError("Partial DEC-2026-0171 remaining supplement")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != REMAINING_SUPPLEMENTS_SPEC["expected_registry_degree_changes"][act["id"]]):
            raise ValueError("Partial DEC-2026-0171 registration")
    return True




def _remaining_supplements_delta(edges, key):
    if edges[5168:5792] != REMAINING_SUPPLEMENTS_ROWS:
        return 0
    return REMAINING_SUPPLEMENTS_SPEC["expected_registry_degree_changes"].get(key, 0)


def _residual_core_spec():
    import yaml
    raw = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0169.yaml").read_bytes()
    if hashlib.sha256(raw).hexdigest() != "dca89799407af6c14fa1aa68e150c8a7c600d6951cda740a1af5ab46ea5be0f6":
        raise ValueError("Changed DEC-2026-0168")
    return yaml.load(raw, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))["canonical_migration"]


RESIDUAL_CORE_SPEC = _residual_core_spec()
RESIDUAL_CORE_ROWS = [x["row"] for x in RESIDUAL_CORE_SPEC["additions"]]


def _residual_core_complete(nodes, edges, authority):
    acts = (RESIDUAL_CORE_SPEC["registrations"] + RESIDUAL_CORE_SPEC["registered_activations"])
    present = {a["id"] for a in acts} & nodes.keys()
    if not present and not {"DEC-2026-0168","DEC-2026-0169"}.intersection(authority or ()) and not any(r in RESIDUAL_CORE_ROWS for r in edges):
        return False
    if (not {"DEC-2026-0166", "DEC-2026-0167", "DEC-2026-0168", "DEC-2026-0169"} <= set(authority or ())
            or edges[5086:5168] != RESIDUAL_CORE_ROWS
            or any(r in RESIDUAL_CORE_ROWS for r in edges[:5086] + edges[5168:])):
        raise ValueError("Partial DEC-2026-0168 residual Core")
    for act in acts:
        node = nodes.get(act["id"])
        if (not node or any(node[k] != act[k] for k in ("label", "kind", "subtype"))
                or int(node["degree"]) != RESIDUAL_CORE_SPEC["expected_registry_degree_changes"][act["id"]]
                    + _remaining_supplements_delta(edges, act["id"])):
            raise ValueError("Partial DEC-2026-0168 registration")
    return True




def _residual_core_delta(edges, key):
    if edges[5086:5168] != RESIDUAL_CORE_ROWS:
        return 0
    return RESIDUAL_CORE_SPEC["expected_registry_degree_changes"].get(key, 0) + _remaining_supplements_delta(edges, key)


def _creature_delta(edges, key):
    if edges[3820:5086] != CREATURES_ROWS:
        return 0
    return CREATURES_SPEC["expected_registry_degree_changes"].get(key, 0) + _residual_core_delta(edges, key)


def _table_delta(edges, key):
    """Only count complete, ordered table releases in historical degree checks."""
    if edges[2296:2479] != TABLE_ROWS:
        return 0
    delta = TABLE_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[2479:2562] == HIGHER_ROWS:
        delta += HIGHER_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[2562:2612] == MON01_ROWS:
        delta += MON01_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[2612:2778] == MON02_ROWS:
        delta += MON02_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[2778:3041] == MON03_ROWS:
        delta += MON03_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[3041:3232] == MON04_ROWS:
        delta += MON04_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[3232:3237] == LAIR_ROWS:
        delta += LAIR_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[3237:3408] == SUPP1_ROWS:
        delta += SUPP1_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[3408:3639] == SUPP2_ROWS:
        delta += SUPP2_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[3639:3712] == SUPP3_ROWS:
        delta += SUPP3_SPEC["expected_registry_degree_changes"].get(key, 0)
    if edges[3712:3820] == FOLLOWUPS_ROWS:
        delta += FOLLOWUPS_SPEC["expected_registry_degree_changes"].get(key, 0)
    return delta + _creature_delta(edges, key)


def _tables_complete(nodes, edges, authority):
    if (not TABLE_NODES.keys() & nodes.keys() and "DEC-2026-0154" not in (authority or ())
            and not any(r in TABLE_ROWS for r in edges)):
        return False
    if authority is not None and not {"DEC-2026-0153", "DEC-2026-0154"} <= set(authority):
        raise ValueError("Partial DEC-2026-0154 authority")
    if edges[2296:2479] != TABLE_ROWS or any(e in TABLE_ROWS for e in edges[:2296] + edges[2479:]):
        raise ValueError("Partial DEC-2026-0154 outcomes")
    for key, spec in TABLE_NODES.items():
        node = nodes.get(key)
        if (not node or node["label"] != spec["label"] or node["kind"] != spec["kind"]
                or int(node["degree"]) != _table_delta(edges, key)):
            raise ValueError("Partial DEC-2026-0154 registration")
    return True


def _expected_counts_for_graph(nodes_map, edges, *, authority=None):
    """Derive exact expected (nodes, edges) counts and reject partial DEC-2026-0122 through DEC-2026-0136 states."""
    expected_counts = (737, 1809)
    if "rule_luck_token_transfer" in nodes_map:
        expected_counts = (744, 1825)
    if any(e["source_id"] == "rule_focus" and e["book"] == "CS1" for e in edges):
        expected_counts = (744, 1850)
    if "monster_apprentice" in nodes_map:
        expected_counts = (750, 1867)
    if "rule_sinking" in nodes_map:
        expected_counts = (754, 1923)
    if "rule_whirlpool" in nodes_map:
        expected_counts = (757, 1945)

    present_0122 = {
        (e["source_id"], e["edge_type"], e["target_id"], e.get("aspect", ""), e.get("condition", ""))
        for e in edges
    } & DEC_0122_REWARD_KEYS
    has_low_stakes_treasure = any(
        (e["source_id"], e["edge_type"], e["target_id"], e.get("aspect", "")) == DEC_0122_LOW_STAKES_MARKER
        for e in edges
    )

    if "tbl_sea_wind" in nodes_map:
        expected_counts = (762, 1945)
        if has_low_stakes_treasure or present_0122:
            if not (has_low_stakes_treasure and len(present_0122) == len(DEC_0122_REWARD_KEYS)):
                raise ValueError(
                    f"Partial DEC-2026-0122 state detected: {len(present_0122)}/5 reward additions present"
                )
            expected_counts = (762, 1950)
    elif has_low_stakes_treasure or present_0122:
        raise ValueError(
            "Partial DEC-2026-0122 state detected: Pit Fighting reward additions require tbl_sea_wind split marker"
        )
    present_0123 = {
        (e["source_id"], e["edge_type"], e["target_id"], e.get("aspect", ""), e.get("condition", ""))
        for e in edges
    } & DEC_0123_BOUT_KEYS
    if present_0123:
        if expected_counts != (762, 1950) or len(present_0123) != 17:
            raise ValueError("Partial DEC-2026-0123 state or missing reward baseline")
        expected_counts = (762, 1967)
    present_nodes = DEC_0126_NODES.intersection(nodes_map)
    present_edges = [tuple(e.get(k, "") or "" for k in DEC_0126_FIELDS) for e in edges]
    delta = [key for key in present_edges if key in DEC_0126_KEYS]
    if present_nodes or delta:
        if (expected_counts != (762, 1967) or present_nodes != DEC_0126_NODES
                or len(delta) != 25 or set(delta) != DEC_0126_KEYS):
            raise ValueError("Partial DEC-2026-0126 state or missing bout baseline")
        expected_counts = (764, 1992)
    if expected_counts == (764, 1992):
        joint_citations = {
            ("class_witch", "spell_witch_spells", "CS1", "14", "WITCH"),
            ("spell_witch_spells", "rule_spellcasting_check", "CS1", "14", "WITCH"),
            ("class_seer", "spell_seer_spells", "CS3", "12", "SEER CLASS"),
            ("spell_seer_spells", "rule_spellcasting_check", "CS3", "12", "SEER CLASS"),
            ("item_campfire", "rule_light_source", "SD", "86", "CAMPFIRE"),
        }
        present = {(e["source_id"], e["target_id"], e.get("book"), str(e.get("page")), e.get("section"))
                   for e in edges} & joint_citations
        gear = [e for e in edges if e["source_id"] in {"item_campfire", "item_mithral"}
                and e["target_id"] == "item_gear" and e["edge_type"] == "CLASSIFIED_AS"]
        if present:
            if present != joint_citations or gear:
                raise ValueError("Partial DEC-2026-0130 joint release")
            expected_counts = (764, 1991)
        elif len(edges) >= 1990 and len(gear) != 2:
            raise ValueError("Partial DEC-2026-0130 deletions")
    if expected_counts == (764, 1991):
        dec_0135_additions = {
            ("weapon_pike", "FEEDS_INTO", "rule_gear_capacity", "gear slot cost", "", "CS2", "17", "NEW WEAPONS TABLE"),
            ("rule_lash", "MODIFIES", "cbt_ranged_attack", "weapon retention", "", "CS2", "17", "NEW WEAPONS TABLE"),
            ("weapon_blowgun", "MODIFIES", "rule_hiding_and_sneaking", "position concealment", "when firing from hiding", "CS2", "17", "NEW WEAPONS TABLE"),
            ("weapon_bolas", "TRIGGERS", "rule_check", "escape check", "when the hit target attempts to free itself from the speed reduction", "CS2", "17", "NEW WEAPONS TABLE"),
            ("abil_strength", "FEEDS_INTO", "weapon_bolas", "escape check", "when the affected target chooses this ability to free itself", "CS2", "17", "NEW WEAPONS TABLE"),
            ("abil_dexterity", "FEEDS_INTO", "weapon_bolas", "escape check", "when the affected target chooses this ability to free itself", "CS2", "17", "NEW WEAPONS TABLE"),
            ("weapon_shuriken", "TRIGGERS", "rule_damage", "contact damage", "when a living creature steps on it in the ground", "CS2", "17", "NEW WEAPONS TABLE"),
        }
        present_0135 = {
            (
                e["source_id"], e["edge_type"], e["target_id"], e.get("aspect", ""),
                e.get("condition", ""), e.get("book", ""), str(e.get("page", "")), e.get("section", ""),
            )
            for e in edges
        } & dec_0135_additions
        repaired_0135 = [
            e for e in edges
            if e.get("book") == "CS2" and str(e.get("page", "")) == "17"
            and e.get("edge_type") == "CLASSIFIED_AS" and e.get("target_id") == "item_weapon"
            and e.get("section") == "NEW WEAPONS TABLE"
        ]
        stale_0135 = [
            e for e in edges
            if e.get("book") == "CS2" and str(e.get("page", "")) == "17"
            and e.get("section") == "WEAPONS"
        ]
        if present_0135 or repaired_0135:
            if present_0135 != dec_0135_additions or len(repaired_0135) != 9 or stale_0135:
                raise ValueError("Partial DEC-2026-0135 release")
            _validate_dec_0136_shuriken_state(edges, authority=authority)
            expected_counts = (764, 1998)
            if _validate_dec_0137_weapon_state(nodes_map, edges, authority=authority):
                expected_counts = (765, 2036)
                if _validate_dec_0139_tavern_drinks_state(nodes_map, edges, authority=authority):
                    expected_counts = (767, 2031)
                    if _validate_dec_0140_packet_003_state(nodes_map, edges, authority=authority):
                        expected_counts = (767, 2034)
                        if _validate_dec_0141_magic_items_state(nodes_map, edges, authority=authority):
                            expected_counts = (769, 2037)
                            if _validate_dec_0142_basic_gear_state(nodes_map, edges, authority=authority):
                                expected_counts = (780, 2071 if _magic_01_complete(edges, authority) else 2059)
    if expected_counts == (780, 2071) and _magic_02_complete(edges, authority):
        expected_counts = (780, 2105)
    if expected_counts == (780, 2105) and _magic_03_complete(edges, authority):
        expected_counts = (780, 2121)
    if expected_counts == (780, 2121) and _priest_effects_complete(edges, authority):
        expected_counts = (780, 2135)
    if expected_counts == (780, 2135) and _core_class_effects_complete(nodes_map, edges, authority):
        expected_counts = (783, 2161)
    if expected_counts == (783, 2161) and _holy_symbol_presentation_complete(nodes_map, edges, authority):
        expected_counts = (783, 2171)
    if _armor_table_complete(edges, authority):
        if expected_counts != (783, 2171):
            raise ValueError("Partial DEC-2026-0150 predecessor")
        expected_counts = (783, 2186)
    if expected_counts == (783, 2186) and _hand_use_complete(nodes_map, edges, authority):
        expected_counts = (784, 2192)
    if expected_counts == (784, 2192) and _mishaps_complete(nodes_map, edges, authority):
        expected_counts = (785, 2282)
    if expected_counts == (785, 2282) and _gameplay_complete(nodes_map, edges, authority):
        expected_counts = (787, 2296)
    if expected_counts == (787, 2296) and _tables_complete(nodes_map, edges, authority):
        expected_counts = (789, 2479)
    if expected_counts == (789, 2479) and _higher_complete(edges, authority):
        expected_counts = (789, 2562)
    if expected_counts == (789, 2562) and _mon01_complete(nodes_map, edges, authority):
        expected_counts = (799, 2612)
    if expected_counts == (799, 2612) and _mon02_complete(nodes_map, edges, authority):
        expected_counts = (813, 2778)
    if expected_counts == (813, 2778) and _mon03_complete(nodes_map, edges, authority):
        expected_counts = (830, 3041)
    if expected_counts == (830, 3041) and _mon04_complete(nodes_map, edges, authority):
        expected_counts = (842, 3232)
    if expected_counts == (842, 3232) and _lair_complete(nodes_map, edges, authority):
        expected_counts = (843, 3237)
    if expected_counts == (843, 3237) and _supp1_complete(nodes_map, edges, authority):
        expected_counts = (855, 3408)
    if expected_counts == (855, 3408) and _supp2_complete(nodes_map, edges, authority):
        expected_counts = (872, 3639)
    if expected_counts == (872, 3639) and _supp3_complete(nodes_map, edges, authority):
        expected_counts = (878, 3712)
    if expected_counts == (878, 3712) and _followups_complete(nodes_map, edges, authority):
        expected_counts = (885, 3820)
    if expected_counts == (885, 3820) and _creatures_complete(nodes_map, edges, authority):
        expected_counts = (1038, 5086)
    if expected_counts == (1038, 5086) and _residual_core_complete(nodes_map, edges, authority):
        expected_counts = (1075, 5168)
    if expected_counts == (1075, 5168) and _remaining_supplements_complete(nodes_map, edges, authority):
        expected_counts = (1191, 5792)
    return expected_counts


class TestNovember6AuditRegressions(unittest.TestCase):
    def test_remaining_supplements_partial_states(self):
        prior = [{}] * 5168
        after = prior + REMAINING_SUPPLEMENTS_ROWS
        keys = {"DEC-2026-0168", "DEC-2026-0169", "DEC-2026-0171", "DEC-2026-0172", "DEC-2026-0173"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in (REMAINING_SUPPLEMENTS_SPEC["registrations"] + REMAINING_SUPPLEMENTS_SPEC["registered_activations"])}
        self.assertFalse(_remaining_supplements_complete({}, prior, keys - {"DEC-2026-0171","DEC-2026-0172","DEC-2026-0173"}))
        self.assertTrue(_remaining_supplements_complete(nodes, after, keys))
        for i in range(5168, 5792):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0171"):
                _remaining_supplements_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0171"):
                _remaining_supplements_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0171"}), (after, keys - {"DEC-2026-0172"}), (after, keys - {"DEC-2026-0173"}), (after, keys - {"DEC-2026-0168"}), (after, keys - {"DEC-2026-0169"}), (after + REMAINING_SUPPLEMENTS_ROWS[:1], keys),
                            (prior + REMAINING_SUPPLEMENTS_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0171"):
                _remaining_supplements_complete(nodes, graph, auth)

    def test_residual_core_partial_states(self):
        prior = [{}] * 5086
        after = prior + RESIDUAL_CORE_ROWS
        keys = {"DEC-2026-0166", "DEC-2026-0167", "DEC-2026-0168", "DEC-2026-0169"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in (RESIDUAL_CORE_SPEC["registrations"] + RESIDUAL_CORE_SPEC["registered_activations"])}
        self.assertFalse(_residual_core_complete({}, prior, keys - {"DEC-2026-0168","DEC-2026-0169"}))
        self.assertTrue(_residual_core_complete(nodes, after, keys))
        for i in range(5086, 5168):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0168"):
                _residual_core_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0168"):
                _residual_core_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0166"}), (after, keys - {"DEC-2026-0167"}), (after, keys - {"DEC-2026-0168"}), (after, keys - {"DEC-2026-0169"}), (after + RESIDUAL_CORE_ROWS[:1], keys),
                            (prior + RESIDUAL_CORE_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0168"):
                _residual_core_complete(nodes, graph, auth)

    def test_creatures_partial_states(self):
        prior = [{}] * 3820
        after = prior + CREATURES_ROWS
        keys = {"DEC-2026-0161", "DEC-2026-0166", "DEC-2026-0167", "DEC-2026-0165"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in (CREATURES_SPEC["registrations"] + CREATURES_SPEC["registered_activations"])}
        self.assertFalse(_creatures_complete({}, prior, keys - {"DEC-2026-0166","DEC-2026-0167"}))
        self.assertTrue(_creatures_complete(nodes, after, keys))
        for i in range(3820, 5086):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0166"):
                _creatures_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0166"):
                _creatures_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0166"}), (after, keys - {"DEC-2026-0167"}), (after, keys - {"DEC-2026-0165"}), (after + CREATURES_ROWS[:1], keys),
                            (prior + CREATURES_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0166"):
                _creatures_complete(nodes, graph, auth)

    def test_followups_partial_states(self):
        prior = [{}] * 3712
        after = prior + FOLLOWUPS_ROWS
        keys = {"DEC-2026-0161", "DEC-2026-0165", "DEC-2026-0164"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in (FOLLOWUPS_SPEC["registrations"] + FOLLOWUPS_SPEC["registered_activations"])}
        self.assertFalse(_followups_complete({}, prior, keys - {"DEC-2026-0165"}))
        self.assertTrue(_followups_complete(nodes, after, keys))
        for i in range(3712, 3820):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0165"):
                _followups_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0165"):
                _followups_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0165"}), (after, keys - {"DEC-2026-0164"}), (after + FOLLOWUPS_ROWS[:1], keys),
                            (prior + FOLLOWUPS_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0165"):
                _followups_complete(nodes, graph, auth)

    def test_supp3_partial_states(self):
        prior = [{}] * 3639
        after = prior + SUPP3_ROWS
        keys = {"DEC-2026-0161", "DEC-2026-0164", "DEC-2026-0163"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in (SUPP3_SPEC["registrations"] + SUPP3_SPEC["registered_activations"])}
        self.assertFalse(_supp3_complete({}, prior, keys - {"DEC-2026-0164"}))
        self.assertTrue(_supp3_complete(nodes, after, keys))
        for i in range(3639, 3712):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0164"):
                _supp3_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0164"):
                _supp3_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0164"}), (after, keys - {"DEC-2026-0163"}), (after + SUPP3_ROWS[:1], keys),
                            (prior + SUPP3_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0164"):
                _supp3_complete(nodes, graph, auth)

    def test_supp2_partial_states(self):
        prior = [{}] * 3408
        after = prior + SUPP2_ROWS
        keys = {"DEC-2026-0161", "DEC-2026-0163", "DEC-2026-0162"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in (SUPP2_SPEC["registrations"] + SUPP2_SPEC["registered_activations"])}
        self.assertFalse(_supp2_complete({}, prior, keys - {"DEC-2026-0163"}))
        self.assertTrue(_supp2_complete(nodes, after, keys))
        for i in range(3408, 3639):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0163"):
                _supp2_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0163"):
                _supp2_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0163"}), (after, keys - {"DEC-2026-0162"}), (after + SUPP2_ROWS[:1], keys),
                            (prior + SUPP2_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0163"):
                _supp2_complete(nodes, graph, auth)

    def test_supp1_partial_states(self):
        prior = [{}] * 3237
        after = prior + SUPP1_ROWS
        keys = {"DEC-2026-0160", "DEC-2026-0161", "DEC-2026-0162"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in (SUPP1_SPEC["registrations"] + SUPP1_SPEC["registered_activations"])}
        self.assertFalse(_supp1_complete({}, prior, keys - {"DEC-2026-0161","DEC-2026-0162"}))
        self.assertTrue(_supp1_complete(nodes, after, keys))
        for i in range(3237, 3408):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0161"):
                _supp1_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0161"):
                _supp1_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0161"}), (after, keys - {"DEC-2026-0162"}), (after + SUPP1_ROWS[:1], keys),
                            (prior + SUPP1_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0161"):
                _supp1_complete(nodes, graph, auth)

    def test_lair_partial_states(self):
        prior = [{}] * 3232
        after = prior + LAIR_ROWS
        keys = {"DEC-2026-0159", "DEC-2026-0160"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in LAIR_SPEC["registrations"]}
        self.assertFalse(_lair_complete({}, prior, keys - {"DEC-2026-0160"}))
        self.assertTrue(_lair_complete(nodes, after, keys))
        for i in range(3232, 3237):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0160"):
                _lair_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0160"):
                _lair_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0160"}), (after + LAIR_ROWS[:1], keys),
                            (prior + LAIR_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0160"):
                _lair_complete(nodes, graph, auth)

    def test_mon04_partial_states(self):
        prior = [{}] * 3041
        after = prior + MON04_ROWS
        keys = {"DEC-2026-0158", "DEC-2026-0159"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in MON04_SPEC["registered_activations"]}
        self.assertFalse(_mon04_complete({}, prior, keys - {"DEC-2026-0159"}))
        self.assertTrue(_mon04_complete(nodes, after, keys))
        for i in range(3041, 3232):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0159"):
                _mon04_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0159"):
                _mon04_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0159"}), (after + MON04_ROWS[:1], keys),
                            (prior + MON04_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0159"):
                _mon04_complete(nodes, graph, auth)

    def test_mon03_partial_states(self):
        prior = [{}] * 2778
        after = prior + MON03_ROWS
        keys = {"DEC-2026-0157", "DEC-2026-0158"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in MON03_SPEC["registered_activations"]}
        self.assertFalse(_mon03_complete({}, prior, keys - {"DEC-2026-0158"}))
        self.assertTrue(_mon03_complete(nodes, after, keys))
        for i in range(2778, 3041):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0158"):
                _mon03_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0158"):
                _mon03_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0158"}), (after + MON03_ROWS[:1], keys),
                            (prior + MON03_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0158"):
                _mon03_complete(nodes, graph, auth)

    def test_mon02_partial_states(self):
        prior = [{}] * 2612
        after = prior + MON02_ROWS
        keys = {"DEC-2026-0156", "DEC-2026-0157"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in MON02_SPEC["registered_activations"]}
        self.assertFalse(_mon02_complete({}, prior, keys - {"DEC-2026-0157"}))
        self.assertTrue(_mon02_complete(nodes, after, keys))
        for i in range(2612, 2778):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0157"):
                _mon02_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0157"):
                _mon02_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0157"}), (after + MON02_ROWS[:1], keys),
                            (prior + MON02_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0157"):
                _mon02_complete(nodes, graph, auth)

    def test_mon01_partial_states(self):
        prior = [{}] * 2562
        after = prior + MON01_ROWS
        keys = {"DEC-2026-0155", "DEC-2026-0156"}
        nodes = {x["id"]:dict(x, degree=len(x["edges_depending_on_it"])) for x in MON01_SPEC["registered_activations"]}
        self.assertFalse(_mon01_complete({}, prior, keys - {"DEC-2026-0156"}))
        self.assertTrue(_mon01_complete(nodes, after, keys))
        for i in range(2562, 2612):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0156"):
                _mon01_complete(nodes, after[:i] + after[i+1:], keys)
        for k in nodes:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0156"):
                _mon01_complete({i:v for i,v in nodes.items() if i!=k}, after, keys)
        for graph, auth in [(after, keys - {"DEC-2026-0156"}), (after + MON01_ROWS[:1], keys),
                            (prior + MON01_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0156"):
                _mon01_complete(nodes, graph, auth)

    def test_higher_partial_states(self):
        prior = [{}] * 2479
        after = prior + HIGHER_ROWS
        keys = {"DEC-2026-0154", "DEC-2026-0155"}
        self.assertFalse(_higher_complete(prior, keys - {"DEC-2026-0155"}))
        self.assertTrue(_higher_complete(after, keys))
        for i in range(2479, 2562):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0155"):
                _higher_complete(after[:i] + after[i+1:], keys)
        for graph, auth in [(after, keys - {"DEC-2026-0155"}), (after + HIGHER_ROWS[:1], keys),
                            (prior + HIGHER_ROWS[::-1], keys), (prior, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0155"):
                _higher_complete(graph, auth)

    def test_table_partial_states(self):
        nodes = {k: dict(v, degree=3) for k,v in TABLE_NODES.items()}
        prior = [{}] * 2296
        after = prior + TABLE_ROWS
        keys = {"DEC-2026-0153", "DEC-2026-0154"}
        self.assertFalse(_tables_complete({}, prior, {"DEC-2026-0153"}))
        self.assertTrue(_tables_complete(nodes, after, keys))
        for i in range(2296, 2479):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0154"):
                _tables_complete(nodes, after[:i] + after[i+1:], keys)
        for graph, mapping, auth in [
            (after, {k:v}, keys) for k,v in nodes.items()
        ] + [(after, nodes, keys - {"DEC-2026-0154"}), (after + TABLE_ROWS[:1], nodes, keys),
             (prior + TABLE_ROWS[::-1], nodes, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0154"):
                _tables_complete(mapping, graph, auth)

    def test_gameplay_partial_states(self):
        nodes = {k: dict(kind="rule", label=v[0], degree=v[1]) for k,v in GAMEPLAY_NODES.items()}
        prior = [{}] * 2282
        after = prior + GAMEPLAY_ROWS
        keys = {"DEC-2026-0152", "DEC-2026-0153"}
        self.assertFalse(_gameplay_complete({}, prior, {"DEC-2026-0152"}))
        self.assertTrue(_gameplay_complete(nodes, after, keys))
        for i in range(2282, 2296):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0153"):
                _gameplay_complete(nodes, after[:i] + after[i+1:], keys)
        for graph, mapping, auth in [
            (after, {k:v}, keys) for k,v in nodes.items()
        ] + [(after, nodes, keys - {"DEC-2026-0153"}), (after + GAMEPLAY_ROWS[:1], nodes, keys),
             (prior + GAMEPLAY_ROWS[::-1], nodes, keys)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0153"):
                _gameplay_complete(mapping, graph, auth)

    def test_mishap_partial_states(self):
        nodes = {"monster_grimlow": dict(kind="monster", label="Grimlow", degree=1)}
        prior = [{}] * 2192
        after = prior + MISHAP_ROWS
        keys = {"DEC-2026-0151", "DEC-2026-0152"}
        self.assertFalse(_mishaps_complete({}, prior, {"DEC-2026-0151"}))
        self.assertTrue(_mishaps_complete(nodes, after, keys))
        for i in range(2192, 2282):
            with self.subTest(index=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0152"):
                _mishaps_complete(nodes, after[:i] + after[i+1:], keys)
        for graph, mapping, auth in [
            (after, {}, keys), (after, nodes, keys - {"DEC-2026-0152"}),
            (after + MISHAP_ROWS[:1], nodes, keys), (prior + MISHAP_ROWS[::-1], nodes, keys),
            (after, {"monster_grimlow": dict(nodes["monster_grimlow"], degree=0)}, keys),
        ]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0152"):
                _mishaps_complete(mapping, graph, auth)

    def test_hand_use_partial_states(self):
        if len(self.edges) < 2186:
            self.skipTest("Requires DEC-2026-0150")
        nodes = {"cbt_hand_use": dict(kind="cbt", label="Hand Use", degree=5)}
        base = list(self.edges[:2186])
        base[1107] = HAND_UPDATE["before"]
        after = base + HAND_ROWS
        after[1107] = HAND_UPDATE["row"]
        auth = {"DEC-2026-0150", "DEC-2026-0151"}
        self.assertFalse(_hand_use_complete({}, base, auth - {"DEC-2026-0151"}))
        self.assertTrue(_hand_use_complete(nodes, after, auth))
        for i in range(6):
            with self.subTest(drop=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0151"):
                _hand_use_complete(nodes, after[:2186+i] + after[2187+i:], auth)
        for graph, mapping, keys in [
            (after, {}, auth), (after, nodes, auth - {"DEC-2026-0150"}),
            (after, nodes, auth - {"DEC-2026-0151"}), (base + HAND_ROWS, nodes, auth),
            (after + HAND_ROWS[:1], nodes, auth), (after[:2186] + HAND_ROWS[::-1], nodes, auth),
            (after, {"cbt_hand_use": dict(nodes["cbt_hand_use"], degree=4)}, auth),
        ]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0151"):
                _hand_use_complete(mapping, graph, keys)

    def test_armor_table_partial_states(self):
        import yaml
        if len(self.edges) < 2171:
            self.skipTest("Requires the holy symbol release")
        data = (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0150.yaml").read_bytes()
        spec = yaml.safe_load(data)["canonical_migration"]
        base = self.edges[:2171]
        rows = [x["row"] for x in spec["additions"]]
        after = base + rows
        auth = {"DEC-2026-0149", "DEC-2026-0150"}
        self.assertFalse(_armor_table_complete(base, auth - {"DEC-2026-0150"}))
        self.assertTrue(_armor_table_complete(after, auth))
        for i in range(len(rows)):
            with self.subTest(dropped=i), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0150"):
                _armor_table_complete(base + rows[:i] + rows[i+1:], auth)
        for graph, keys in [(base, auth), (after, {"DEC-2026-0149"}), (after, {"DEC-2026-0150"}),
                            (after + rows[:1], auth), (base + rows[::-1], auth),
                            (after[:-1] + [dict(rows[-1], polarity="neutral")], auth)]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0150"):
                _armor_table_complete(graph, keys)
        if self.armor_table:
            for node, delta in spec["expected_registry_degree_changes"].items():
                degree = sum(int(e["source_id"] == node) + int(e["target_id"] == node) for e in base)
                degree += sum(int(e["source_id"] == node) + int(e["target_id"] == node) for e in self.edges[2186:])
                self.assertEqual(self.nodes_map[node]["degree"], degree + delta, node)

    def test_dec_0149_holy_symbol_presentation_and_partial_guard(self):
        auth = MAGIC_01_AUTH | {"DEC-2026-0145", "DEC-2026-0146", "DEC-2026-0147", "DEC-2026-0148", "DEC-2026-0149"}
        if len(self.edges) < 2161:
            self.skipTest("Requires DEC-2026-0148 baseline")
        base_nodes = {k: dict(v) for k, v in self.nodes_map.items()}
        base_nodes["item_holy_symbol"] = {**base_nodes["item_holy_symbol"], "degree": 2}
        base_edges = list(self.edges[:2161])
        # Reconstruct historical degrees from the same edge prefix as the fixture.
        for key in DEC_0148_NEW_CANONICAL_NODES:
            base_nodes[key]["degree"] = sum(key in (row["source_id"], row["target_id"]) for row in base_edges)
        post_nodes = {k: dict(v) for k, v in base_nodes.items()}
        post_nodes["item_holy_symbol"] = {**post_nodes["item_holy_symbol"], "degree": 4}
        post_edges = base_edges + list(HOLY_SYMBOL_PRESENTATION_ROWS)

        self.assertFalse(_holy_symbol_presentation_complete(base_nodes, base_edges, auth - {"DEC-2026-0149"}))
        self.assertTrue(_core_class_effects_complete(base_nodes, base_edges, auth - {"DEC-2026-0149"}))
        self.assertTrue(_core_class_effects_complete(post_nodes, post_edges, auth))
        self.assertTrue(_holy_symbol_presentation_complete(post_nodes, post_edges, auth))

        # Reject partial additions (every single dropped row), duplicate row, authority mismatch, wrong holy symbol degree, House Ale
        for idx in range(len(HOLY_SYMBOL_PRESENTATION_ROWS)):
            dropped = base_edges + HOLY_SYMBOL_PRESENTATION_ROWS[:idx] + HOLY_SYMBOL_PRESENTATION_ROWS[idx + 1:]
            with self.subTest(dropped_row=idx + 1), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0149"):
                _holy_symbol_presentation_complete(post_nodes, dropped, auth)
        for bad_nodes, bad_edges, bad_auth in (
            (post_nodes, post_edges + HOLY_SYMBOL_PRESENTATION_ROWS[:1], auth),
            (post_nodes, post_edges, auth - {"DEC-2026-0149"}),
            (post_nodes, post_edges, auth - {"DEC-2026-0148"}),
            (base_nodes, base_edges, auth),
            (base_nodes, post_edges, auth),
            ({**post_nodes, "item_holy_symbol": {**post_nodes["item_holy_symbol"], "degree": 3}}, post_edges, auth),
            ({**post_nodes, "item_house_ale": {"id": "item_house_ale", "label": "House Ale", "kind": "item", "subtype": "", "degree": 1}}, post_edges, auth),
        ):
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0149"):
                _holy_symbol_presentation_complete(bad_nodes, bad_edges, bad_auth)
        # Under DEC-2026-0148 without DEC-2026-0149, item_holy_symbol degree 4 must fail the 0148 guard
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0148"):
            _core_class_effects_complete(post_nodes, base_edges, auth - {"DEC-2026-0149"})

        if "DEC-2026-0149" in self.release_authority:
            self.assertEqual(self.expected_counts, (1191, 5792) if self.remaining_supplements else (1075, 5168) if self.residual_core else (1038, 5086) if self.creatures else (885, 3820) if self.followups else (878, 3712) if self.supp3 else (872, 3639) if self.supp2 else (855, 3408) if self.supp1 else (843, 3237) if self.lair else (842, 3232) if self.mon04 else (830, 3041) if self.mon03 else (813, 2778) if self.mon02 else (799, 2612) if self.mon01 else (789, 2562) if self.higher else (789, 2479) if self.tables else (787, 2296) if self.gameplay else (785, 2282) if self.mishaps else (784, 2192) if self.hand_use else (783, 2186) if self.armor_table else (783, 2171))
            self.assertEqual(self.nodes_map["item_holy_symbol"]["degree"] - _table_delta(self.edges, "item_holy_symbol"), 4)
            self.assertEqual(self.nodes_map["spell_rebuke_unholy"]["degree"], 15)
            self.assertEqual(self.nodes_map["spell_turn_undead"]["degree"], 14)
            self.assertEqual(self.nodes_map["abil_charisma"]["degree"] - _table_delta(self.edges, "abil_charisma"), 19)
            self.assertEqual(self.nodes_map["mstat_monster_level"]["degree"] - _table_delta(self.edges, "mstat_monster_level"), 12)
            self.assertEqual(self.nodes_map["rule_spell_range"]["degree"] - _table_delta(self.edges, "rule_spell_range"), 8)
            self.assertEqual(self.nodes_map["rule_round"]["degree"] - _table_delta(self.edges, "rule_round"), 14 + 10 * int(self.mishaps))
            self.assertNotIn("item_house_ale", self.nodes_map)

    def test_dec_0148_core_class_effects_and_partial_guard(self):
        auth = MAGIC_01_AUTH | {"DEC-2026-0145", "DEC-2026-0146", "DEC-2026-0147", "DEC-2026-0148"}
        if len(self.edges) < 2135:
            self.skipTest("Requires DEC-2026-0147 baseline")
        base_nodes = {k: dict(v) for k, v in self.nodes_map.items() if k not in DEC_0148_NEW_CANONICAL_NODES}
        base_edges = list(self.edges[:2135])
        post_nodes = {k: dict(v) for k, v in base_nodes.items()}
        post_nodes["item_holy_symbol"] = {"id": "item_holy_symbol", "label": "Holy Symbol", "kind": "item", "subtype": "", "degree": 2}
        post_nodes["item_thieves_tools"] = {"id": "item_thieves_tools", "label": "Thieves\u2019 Tools", "kind": "item", "subtype": "", "degree": 2}
        post_nodes["lang_celestial"] = {"id": "lang_celestial", "label": "Celestial", "kind": "lang", "subtype": "", "degree": 1}
        post_edges = base_edges + list(CORE_CLASS_EFFECTS_ROWS)

        self.assertFalse(_core_class_effects_complete(base_nodes, base_edges, auth - {"DEC-2026-0148"}))
        self.assertTrue(_core_class_effects_complete(post_nodes, post_edges, auth))

        # Authority, partial addition, duplicate addition, missing node, wrong label, wrong degree, and House Ale guards
        for bad_nodes, bad_edges, bad_auth in (
            (post_nodes, post_edges[:-1], auth),
            (post_nodes, post_edges + CORE_CLASS_EFFECTS_ROWS[:1], auth),
            (post_nodes, post_edges, auth - {"DEC-2026-0148"}),
            (post_nodes, post_edges, {"DEC-2026-0148"}),
            (base_nodes, base_edges, auth),
            ({k: v for k, v in post_nodes.items() if k != "lang_celestial"}, post_edges, auth),
            ({k: v for k, v in post_nodes.items() if k != "item_holy_symbol"}, post_edges, auth),
            ({k: v for k, v in post_nodes.items() if k != "item_thieves_tools"}, post_edges, auth),
            ({**post_nodes, "item_thieves_tools": {**post_nodes["item_thieves_tools"], "label": "Thieves' Tools"}}, post_edges, auth),
            ({**post_nodes, "lang_celestial": {**post_nodes["lang_celestial"], "degree": 2}}, post_edges, auth),
            ({**post_nodes, "item_house_ale": {"id": "item_house_ale", "label": "House Ale", "kind": "item", "subtype": "", "degree": 1}}, post_edges, auth),
        ):
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0148"):
                _core_class_effects_complete(bad_nodes, bad_edges, bad_auth)

        if "DEC-2026-0148" in self.release_authority:
            self.assertEqual(self.expected_counts, (1191, 5792) if self.remaining_supplements else (1075, 5168) if self.residual_core else (1038, 5086) if self.creatures else (885, 3820) if self.followups else (878, 3712) if self.supp3 else (872, 3639) if self.supp2 else (855, 3408) if self.supp1 else (843, 3237) if self.lair else (842, 3232) if self.mon04 else (830, 3041) if self.mon03 else (813, 2778) if self.mon02 else (799, 2612) if self.mon01 else (789, 2562) if self.higher else (789, 2479) if self.tables else (787, 2296) if self.gameplay else (785, 2282) if self.mishaps else (784, 2192) if self.hand_use else (783, 2186) if self.armor_table else (783, 2171) if self.holy_symbol_presentation else (783, 2161))
            self.assertEqual(self.nodes_map["item_holy_symbol"]["degree"] - _table_delta(self.edges, "item_holy_symbol"), 4 if self.holy_symbol_presentation else 2)
            self.assertEqual(self.nodes_map["item_thieves_tools"]["label"], "Thieves\u2019 Tools")
            self.assertEqual(self.nodes_map["item_thieves_tools"]["degree"], 2)
            self.assertEqual(self.nodes_map["lang_celestial"]["degree"] - _table_delta(self.edges, "lang_celestial"), 1)
            self.assertEqual(self.nodes_map["item_weapon"]["degree"] - _table_delta(self.edges, "item_weapon"), 54 + int(self.hand_use))
            self.assertNotIn("item_house_ale", self.nodes_map)
            self.assertTrue(any(
                e["source_id"] == "tbl_thief_talents" and e["edge_type"] == "MODIFIES" and e["target_id"] == "cbt_initiative" and e["condition"] == ""
                for e in self.edges
            ))
            self.assertTrue(any(
                e["source_id"] == "tbl_thief_talents" and e["edge_type"] == "OVERRIDES" and e["target_id"] == "rule_talent_roll"
                and e["supersession_basis"] == "explicit_replacement"
                for e in self.edges
            ))
    def test_priest_effects_atomic_replacements(self):
        auth = MAGIC_01_AUTH | {"DEC-2026-0145", "DEC-2026-0146", "DEC-2026-0147"}
        projection = list(self.edges[:2121])
        if len(projection) < 2121:
            self.skipTest("Requires third Core magic item release")
        for change in PRIEST_EFFECTS_UPDATES:
            projection[change["canonical_line"] - 2] = change["row"]
        projection.extend(PRIEST_EFFECTS_ROWS)
        self.assertTrue(_priest_effects_complete(projection, auth))
        for partial, authority in [(projection[:-1], auth), (projection, MAGIC_01_AUTH),
                                   (projection + PRIEST_EFFECTS_ROWS[:1], auth)]:
            with self.assertRaises(ValueError):
                _priest_effects_complete(partial, authority)
        for change in PRIEST_EFFECTS_UPDATES:
            stale = list(projection)
            stale[change["canonical_line"] - 2] = change["canonical"]
            with self.assertRaises(ValueError):
                _priest_effects_complete(stale, auth)

    def test_magic_03_atomic_replacements(self):
        auth = MAGIC_01_AUTH | {"DEC-2026-0145", "DEC-2026-0146"}
        projection = list(self.edges[:2105])
        if len(projection) < 2105:
            self.skipTest("Requires second Core magic item release")
        for change in MAGIC_03_UPDATES:
            projection[change["canonical_line"] - 2] = change["row"]
        projection.extend(MAGIC_03_ROWS)
        self.assertTrue(_magic_03_complete(projection, auth))
        for partial, authority in [(projection[:-1], auth), (projection, MAGIC_01_AUTH),
                                   (projection + MAGIC_03_ROWS[:1], auth)]:
            with self.assertRaises(ValueError):
                _magic_03_complete(partial, authority)
        for change in MAGIC_03_UPDATES:
            stale = list(projection)
            stale[change["canonical_line"] - 2] = change["canonical"]
            with self.assertRaises(ValueError):
                _magic_03_complete(stale, auth)

    def test_magic_02_atomic_replacements(self):
        auth = MAGIC_01_AUTH | {"DEC-2026-0145"}
        projection = list(self.edges[:2071])
        if len(projection) < 2071:
            self.skipTest("Requires first Core magic item release")
        for change in MAGIC_02_UPDATES:
            projection[change["canonical_line"] - 2] = change["row"]
        projection.extend(MAGIC_02_ROWS)
        self.assertTrue(_magic_02_complete(projection, auth))
        for partial, authority in [(projection[:-1], auth), (projection, MAGIC_01_AUTH),
                                   (projection + MAGIC_02_ROWS[:1], auth)]:
            with self.assertRaises(ValueError):
                _magic_02_complete(partial, authority)
        for change in MAGIC_02_UPDATES:
            stale = list(projection)
            stale[change["canonical_line"] - 2] = change["canonical"]
            with self.assertRaises(ValueError):
                _magic_02_complete(stale, auth)

    def test_magic_01_joint_release(self):
        self.assertFalse(_magic_01_complete([], set()))
        self.assertTrue(_magic_01_complete(MAGIC_01_ROWS, MAGIC_01_AUTH))
        for decision in MAGIC_01_AUTH:
            with self.assertRaises(ValueError):
                _magic_01_complete(MAGIC_01_ROWS, {decision})
        for i in range(len(MAGIC_01_ROWS)):
            with self.subTest(missing=i), self.assertRaises(ValueError):
                _magic_01_complete(MAGIC_01_ROWS[:i] + MAGIC_01_ROWS[i+1:], MAGIC_01_AUTH)
        for i in (0, 1):
            wrong = MAGIC_01_ROWS.copy()
            wrong[i] = dict(wrong[i], polarity="neutral")
            with self.assertRaises(ValueError):
                _magic_01_complete(wrong, MAGIC_01_AUTH)
        with self.assertRaises(ValueError):
            _magic_01_complete(MAGIC_01_ROWS + MAGIC_01_ROWS[:1], MAGIC_01_AUTH)

    @classmethod
    def setUpClass(cls):
        cls.canonical_dir = ROOT / "rulesets" / "shadowdark" / "canonical"
        cls.graph_path = cls.canonical_dir / "graph.json"
        cls.nodes_csv_path = cls.canonical_dir / "nodes_master.csv"
        cls.edges_csv_path = cls.canonical_dir / "edges_master.csv"
        cls.redirects_path = ROOT / "rulesets" / "shadowdark" / "registries" / "identity_redirects.yaml"

        with open(cls.graph_path, "r", encoding="utf-8") as f:
            cls.graph = json.load(f)

        cls.nodes_map = {n["id"]: n for n in cls.graph["nodes"]}
        cls.edges = cls.graph["edges"]
        cls.release_authority, cls.latest_manifest = _integrated_shadowdark_authority(ROOT)
        cls.tables = _tables_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.remaining_supplements = _remaining_supplements_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.residual_core = _residual_core_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.creatures = _creatures_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.followups = _followups_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.supp3 = _supp3_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.supp2 = _supp2_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.supp1 = _supp1_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.lair = _lair_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.mon04 = _mon04_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.mon03 = _mon03_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.mon02 = _mon02_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.mon01 = _mon01_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.higher = _higher_complete(cls.edges, cls.release_authority)
        cls.gameplay = _gameplay_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.mishaps = _mishaps_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.hand_use = _hand_use_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.armor_table = _armor_table_complete(cls.edges, cls.release_authority)
        cls.holy_symbol_presentation = _holy_symbol_presentation_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.core_class_effects = _core_class_effects_complete(cls.nodes_map, cls.edges, cls.release_authority)
        cls.priest_effects = _priest_effects_complete(cls.edges, cls.release_authority)
        cls.magic_03 = _magic_03_complete(cls.edges, cls.release_authority)
        cls.magic_02 = _magic_02_complete(cls.edges, cls.release_authority)
        cls.expected_counts = _expected_counts_for_graph(
            cls.nodes_map, cls.edges, authority=cls.release_authority
        )
        cls.resolver = IdentityRedirectResolver(str(cls.redirects_path))
        cls.live_engine = RulesRetrievalEngine(str(cls.graph_path))
        cls.empty_engine = RulesRetrievalEngine()

    # 1. SD-01: Core spell list offering set equality
    def test_sd_01_core_spell_list_offering_set_equality(self):
        """Assert exactly 85 distinct core spell identities and 90 offerings from SD packet 019."""
        sd_spell_edges = [
            e for e in self.edges
            if e.get("book") == "SD"
            and e.get("edge_type") == "CLASSIFIED_AS"
            and e.get("target_id", "").startswith("class_")
            and e.get("source_id", "").startswith("spell_")
        ]
        sd_spell_offerings = {(e["source_id"], e["target_id"]) for e in sd_spell_edges}
        sd_spell_nodes = {e["source_id"] for e in sd_spell_edges}

        self.assertEqual(len(sd_spell_nodes), 85, f"Expected 85 core spell identities, got {len(sd_spell_nodes)}")
        self.assertEqual(len(sd_spell_offerings), 90, f"Expected 90 core spell offerings, got {len(sd_spell_offerings)}")

    # 2. SD-02: Absence of false Priest edges
    def test_sd_02_absence_of_false_priest_edges(self):
        """Assert hold_person and dispel_magic do NOT link to class_priest."""
        edge_keys = {(e["source_id"], e["edge_type"], e["target_id"]) for e in self.edges}
        for false_edge in FALSE_PRIEST_EDGES:
            self.assertNotIn(
                false_edge, edge_keys,
                f"False edge {false_edge} must not exist in canonical graph"
            )

    # 3. SD-03: Master list precedence for SD p.70 class/tier assignments
    def test_sd_03_p70_master_list_precedence(self):
        """Assert Sending (W3), Shapechange (W5), Shield of Faith (P1), Scrying (W5)."""
        edges_by_src = collections.defaultdict(set)
        for e in self.edges:
            if e.get("edge_type") == "CLASSIFIED_AS":
                edges_by_src[e["source_id"]].add(e["target_id"])

        self.assertIn("class_wizard", edges_by_src["spell_sending"])
        self.assertIn("rule_spell_tier_3", edges_by_src["spell_sending"])

        self.assertIn("class_wizard", edges_by_src["spell_shapechange"])
        self.assertIn("rule_spell_tier_5", edges_by_src["spell_shapechange"])

        self.assertIn("class_priest", edges_by_src["spell_shield_of_faith"])
        self.assertIn("rule_spell_tier_1", edges_by_src["spell_shield_of_faith"])

        self.assertIn("class_wizard", edges_by_src["spell_scrying"])
        self.assertIn("rule_spell_tier_5", edges_by_src["spell_scrying"])

    # 4. CS1-01: Witch offering set equality
    def test_cs1_01_witch_offering_set_equality(self):
        """Assert exactly 46 Witch spell offerings in CS1 and all 46 link to class_witch."""
        witch_edges = [
            e for e in self.edges
            if e.get("target_id") == "class_witch"
            and e.get("edge_type") == "CLASSIFIED_AS"
            and e.get("book") == "CS1"
        ]
        witch_spells = {e["source_id"] for e in witch_edges}
        self.assertEqual(len(witch_spells), 46, f"Expected 46 Witch spells in CS1, got {len(witch_spells)}")

    # 5. CS1-02: Ten shared Witch spells present with CS1 provenance
    def test_cs1_02_ten_shared_witch_spells_present(self):
        """Assert all 10 shared Witch spells have class_witch edge with CS1 provenance."""
        witch_cs1_edges = {
            (e["source_id"], e["book"], str(e["page"]))
            for e in self.edges
            if e.get("target_id") == "class_witch" and e.get("edge_type") == "CLASSIFIED_AS"
        }
        for sid, page in TEN_CS1_WITCH_SPells:
            match = (sid, "CS1", page)
            self.assertIn(match, witch_cs1_edges, f"Missing CS1 Witch edge for {sid} (p.{page})")

    # 6. CS3-01: Seer offering set equality
    def test_cs3_01_seer_offering_set_equality(self):
        """Assert exactly 20 Seer spell offerings in CS3 and all 20 link to class_seer."""
        seer_edges = [
            e for e in self.edges
            if e.get("target_id") == "class_seer"
            and e.get("edge_type") == "CLASSIFIED_AS"
            and e.get("book") == "CS3"
        ]
        seer_spells = {e["source_id"] for e in seer_edges}
        self.assertEqual(len(seer_spells), 20, f"Expected 20 Seer spells in CS3, got {len(seer_spells)}")

    # 7. EVID-01: Retrieval engine fails closed with unavailable_evidence on empty graph
    def test_evid_01_retrieval_engine_fails_closed_on_empty_graph(self):
        """Assert all query methods on an empty engine return unavailable_evidence: True."""
        empty_results = [
            self.empty_engine.query_wizard_sleep_in_plate(),
            self.empty_engine.query_wizard_greatsword(),
            self.empty_engine.query_focus_damage(),
            self.empty_engine.query_dying_rules(fatality_mode_enabled=False),
            self.empty_engine.query_dying_rules(fatality_mode_enabled=True),
            self.empty_engine.query_priest_burning_hands(),
            self.empty_engine.query_dnd5e_edition_isolation(),
            self.empty_engine.query_unproficient_weapon_use(),
            self.empty_engine.query_reference_only_node(),
        ]
        for res in empty_results:
            self.assertTrue(
                res.get("unavailable_evidence"),
                f"Empty engine must return unavailable_evidence: True, got: {res}"
            )

    # 8. EVID-02: Authentic citations
    def test_evid_02_authentic_citations(self):
        """Assert authentic source page citations across all queried topics."""
        # Wizard armor on p. 24
        w_armor = self.live_engine.query_wizard_sleep_in_plate()
        self.assertFalse(w_armor["unavailable_evidence"])
        self.assertEqual(w_armor["source_page"], 24)

        # Wizard weapons on p. 24
        w_weap = self.live_engine.query_wizard_greatsword()
        self.assertFalse(w_weap["unavailable_evidence"])
        self.assertEqual(w_weap["source_page"], 24)

        # Focus check on p. 50
        focus = self.live_engine.query_focus_damage()
        self.assertFalse(focus["unavailable_evidence"])
        self.assertEqual(focus["source_page"], 50)
        self.assertEqual(focus["effect"], "spellcasting_check_required")

        # Fatality Mode on p. 111, general dying on p. 89
        dying = self.live_engine.query_dying_rules(fatality_mode_enabled=True)
        self.assertFalse(dying["unavailable_evidence"])
        self.assertEqual(dying["override_page"], 111)
        self.assertEqual(dying["general_page"], 89)

    # 9. GATE-01: Bidirectional manifest gate
    def test_gate_01_bidirectional_manifest_gate(self):
        """Assert manifest gate rejects missing entities, extra entities, and empty manifests."""
        gate = SourceEntityManifestGate()

        # Empty manifest must be rejected
        self.assertFalse(gate.validate_packet_entities(set()))

        # Missing entity must raise ManifestGateError
        manifest = {
            "required_entities": ["spell_alarm", "spell_bless", "spell_fabricate"],
            "source_span": "test_span",
        }
        with self.assertRaises(ManifestGateError) as cm:
            gate.validate_packet_entities({"spell_alarm", "spell_fabricate"}, manifest=manifest)
        self.assertIn("spell_bless", cm.exception.missing_entities)

        # Extra unauthorized entity must raise ManifestGateError when disallow_extra=True
        with self.assertRaises(ManifestGateError) as cm:
            gate.validate_packet_entities(
                {"spell_alarm", "spell_bless", "spell_fabricate", "spell_unauthorized"},
                manifest=manifest,
                disallow_extra=True,
            )
        self.assertIn("spell_unauthorized", cm.exception.extra_entities)

    # 10. REPLAY-01: Migration replay idempotency and CLAIM-01 assertion addressability
    def test_replay_01_migration_replay_idempotency(self):
        """Assert running migration twice produces identical state with zero diff and zero duplicate claims."""
        self.assertEqual((len(self.graph["nodes"]), len(self.graph["edges"])), self.expected_counts)
        if self.expected_counts == (744, 1825):
            approved = ROOT / "books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0115-r01-r01.edges.csv"
            with approved.open(encoding="utf-8", newline="") as stream:
                self.assertEqual(self.edges[1809:], list(csv.DictReader(stream)))

        # Verify no duplicate claims exist under full assertion identity (source, type, target, aspect, condition, book, page)
        edge_tuples = [
            (
                e["source_id"],
                e["edge_type"],
                e["target_id"],
                e.get("aspect", ""),
                e.get("condition", ""),
                e.get("book", ""),
                str(e.get("page", "")),
            )
            for e in self.edges
        ]
        self.assertEqual(len(edge_tuples), len(set(edge_tuples)), "Duplicate claims detected in canonical graph")

    # 11. EXP-01: Canonical meta block retention
    def test_exp_01_canonical_meta_block_retention(self):
        """Assert meta block has schema_version 1.3, the expected counts, and polarity_basis breakdown."""
        self.assertIn("meta", self.graph, "Canonical graph.json missing 'meta' block")
        meta = self.graph["meta"]
        self.assertEqual(meta.get("schema_version"), "1.3")
        self.assertEqual(sum(bool(n["subtype"]) for n in self.graph["nodes"]), 38)
        self.assertEqual((meta.get("nodes"), meta.get("edges")), self.expected_counts)
        self.assertIn("polarity_basis", meta)
        basis = meta["polarity_basis"]
        self.assertIn("derived", basis)
        self.assertIn("read", basis)
        self.assertEqual(basis["derived"] + basis["read"], self.expected_counts[1])

    # 12. CSV-01: Parity between graph.json, nodes_master.csv, and edges_master.csv
    def test_csv_01_json_csv_parity(self):
        """Assert complete count, field, and ID parity between graph.json and master CSVs."""
        with open(self.nodes_csv_path, "r", encoding="utf-8-sig") as f:
            csv_nodes = list(csv.DictReader(f))
        with open(self.edges_csv_path, "r", encoding="utf-8-sig") as f:
            csv_edges = list(csv.DictReader(f))

        self.assertEqual(len(csv_nodes), len(self.graph["nodes"]))
        self.assertEqual(len(csv_edges), len(self.graph["edges"]))

        csv_node_ids = {n["id"] for n in csv_nodes}
        json_node_ids = {n["id"] for n in self.graph["nodes"]}
        self.assertEqual(csv_node_ids, json_node_ids)

        # Verify zero dangling edge endpoints
        for e in self.edges:
            self.assertIn(e["source_id"], json_node_ids, f"Dangling source_id: {e['source_id']}")
            self.assertIn(e["target_id"], json_node_ids, f"Dangling target_id: {e['target_id']}")

    # 13. ID-01: Redirect resolution
    def test_id_01_redirect_resolution(self):
        """Assert spell_judgment and spell_control_weather resolve to canonical counterparts."""
        # Judgment -> Judgement (DEC-2026-0110)
        self.assertEqual(self.resolver.resolve("spell_judgment"), "spell_judgement")
        # Control Weather -> Control Water (DEC-2026-0109)
        self.assertEqual(self.resolver.resolve("spell_control_weather"), "spell_control_water")
        # Unmapped ID resolves to itself
        self.assertEqual(self.resolver.resolve("spell_bless"), "spell_bless")

    # 14. DND-01: Cross-edition isolation fails closed on empty graph
    def test_dnd_01_edition_isolation(self):
        """Assert edition isolation requires loaded graph/fixtures."""
        empty_res = self.empty_engine.query_dnd5e_edition_isolation()
        self.assertTrue(empty_res["unavailable_evidence"])
        self.assertFalse(empty_res["editions_isolated"])

        live_res = self.live_engine.query_dnd5e_edition_isolation()
        self.assertFalse(live_res["unavailable_evidence"])
        self.assertTrue(live_res["editions_isolated"])

    # 15. DND-02: Weapon proficiency distinction
    def test_dnd_02_weapon_proficiency_distinction(self):
        """Assert unproficient weapon use is permitted but lacks proficiency bonus."""
        empty_res = self.empty_engine.query_unproficient_weapon_use()
        self.assertTrue(empty_res["unavailable_evidence"])

        live_res = self.live_engine.query_unproficient_weapon_use()
        self.assertFalse(live_res["unavailable_evidence"])
        self.assertTrue(live_res["allowed_to_wield"])
        self.assertFalse(live_res["adds_proficiency_bonus"])

    # 16. REF-01: Reference-only node handling
    def test_ref_01_reference_only_node_handling(self):
        """Assert out-of-corpus reference entities are recognized, core-defined entities are not."""
        # Undefined out-of-corpus reference
        out_res = self.live_engine.query_reference_only_node("spell_astral_projection")
        self.assertTrue(out_res["is_reference_only"])
        self.assertIsNone(out_res["tier"])

        # Core-defined entity
        wish_res = self.live_engine.query_reference_only_node("spell_wish")
        self.assertFalse(wish_res["is_reference_only"])

    def test_dec_0130_rejects_one_sided_publication(self):
        if self.expected_counts == (764, 1992):
            partial = [e for e in self.edges if (e["source_id"], e["target_id"]) != ("item_mithral", "item_gear")]
        elif self.expected_counts in ((764, 1991), (764, 1998)):
            partial = [e for e in self.edges if (e["source_id"], e["target_id"]) != ("item_campfire", "rule_light_source")]
        else:
            self.skipTest("Requires the DEC-2026-0130 baseline or release")
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0130"):
            _expected_counts_for_graph(self.nodes_map, partial)

    def test_dec_0135_requires_complete_migration(self):
        if self.expected_counts != (764, 1998):
            self.skipTest("Requires the DEC-2026-0135 release")
        missing_addition = [
            e for e in self.edges
            if not (e["source_id"] == "weapon_shuriken" and e["target_id"] == "rule_damage")
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0135"):
            _expected_counts_for_graph(self.nodes_map, missing_addition)
        stale_heading = [
            (dict(e, section="WEAPONS") if e["source_id"] == "weapon_blowgun" and e["target_id"] == "item_weapon" else e)
            for e in self.edges
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0135"):
            _expected_counts_for_graph(self.nodes_map, stale_heading)

    def test_dec_0136_release_aware_shuriken_identity_guard(self):
        """Guard complete INT-20261224-005 baseline vs complete DEC-2026-0136 successor and reject all mixed/partial states."""
        if self.expected_counts != (764, 1998):
            self.skipTest("Requires the DEC-2026-0135 baseline or DEC-2026-0136 release")

        has_0136 = "DEC-2026-0136" in self.release_authority
        expected_cond = DEC_0136_NEW_CONDITION if has_0136 else DEC_0136_OLD_CONDITION
        expected_aid = DEC_0136_NEW_AID if has_0136 else DEC_0136_OLD_AID
        other_aid = DEC_0136_OLD_AID if has_0136 else DEC_0136_NEW_AID

        # Live/staged release authority matches exact expected state
        self.assertEqual(
            _expected_counts_for_graph(self.nodes_map, self.edges, authority=self.release_authority),
            (764, 1998),
        )

        # Link and evidence consistency for active release state
        cs2_links_path = ROOT / "books" / "shadowdark" / "cs2" / "jsonl" / "edge_passage_links.jsonl"
        cs2_links = [
            json.loads(line) for line in cs2_links_path.read_text(encoding="utf-8").splitlines() if line.strip()
        ]
        cs2_ids = {rec["assertion_id"]: rec for rec in cs2_links}
        self.assertIn(expected_aid, cs2_ids)
        self.assertNotIn(other_aid, cs2_ids)
        self.assertIn(DEC_0136_CONTACT_AID, cs2_ids)
        self.assertEqual(cs2_ids[expected_aid]["condition"], expected_cond)
        self.assertEqual(
            cs2_ids[expected_aid]["passage_id"],
            "shadowdark:CS2:characters:new-weapons:new-weapons-table",
        )
        self.assertEqual(cs2_ids[expected_aid]["match_status"], "exact_page_section")

        ev_path = ROOT / "rulesets" / "shadowdark" / "cross-book" / "assertion_evidence.jsonl"
        ev_rows = [json.loads(line) for line in ev_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(ev_rows), 325 if self.residual_core else 269)
        if self.residual_core:
            expected = {(x["assertion_id"], x["passage_id"]) for x in yaml.safe_load(
                (ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0169.yaml").read_bytes()
            )["secondary_support"]}
            self.assertEqual({(x["assertion_id"], x["passage_id"]) for x in ev_rows[269:]}, expected)
        self.assertFalse(any(r["assertion_id"] in (DEC_0136_OLD_AID, DEC_0136_NEW_AID) for r in ev_rows))
        if self.latest_manifest is not None:
            snap = self.latest_manifest["release"]["snapshot_after"]
            self.assertTrue(all(r["snapshot_sha256"] == snap for r in ev_rows))

        # Construct canonical baseline (0135) and successor (0136) edge lists for exhaustive negative tests
        speed_idx = next(
            i for i, e in enumerate(self.edges)
            if e["source_id"] == "weapon_shuriken" and e["edge_type"] == "MODIFIES" and e["target_id"] == "ex_movement"
        )
        old_speed = dict(self.edges[speed_idx], condition=DEC_0136_OLD_CONDITION)
        new_speed = dict(self.edges[speed_idx], condition=DEC_0136_NEW_CONDITION)
        baseline_edges = [dict(e) for e in self.edges]
        baseline_edges[speed_idx] = old_speed
        successor_edges = [dict(e) for e in self.edges]
        successor_edges[speed_idx] = new_speed

        prior_auth = {"DEC-2026-0135"}
        new_auth = {"DEC-2026-0135", "DEC-2026-0136"}

        # Complete baseline passes under prior authority; complete successor passes under new authority
        self.assertEqual(_expected_counts_for_graph(self.nodes_map, baseline_edges, authority=prior_auth), (764, 1998))
        self.assertEqual(_expected_counts_for_graph(self.nodes_map, successor_edges, authority=new_auth), (764, 1998))

        # 1. Reject both IDs present
        both_present = list(successor_edges) + [old_speed]
        with self.assertRaisesRegex(ValueError, "duplicate or mixed"):
            _expected_counts_for_graph(self.nodes_map, both_present, authority=new_auth)

        # 2. Reject neither present
        neither_present = [e for i, e in enumerate(successor_edges) if i != speed_idx]
        with self.assertRaisesRegex(ValueError, "neither shuriken speed"):
            _expected_counts_for_graph(self.nodes_map, neither_present, authority=new_auth)

        # 3. Reject duplicate successor and mismatched condition / altered metadata
        dup_new = list(successor_edges) + [dict(new_speed)]
        with self.assertRaisesRegex(ValueError, "duplicate or mixed"):
            _expected_counts_for_graph(self.nodes_map, dup_new, authority=new_auth)

        bad_cond = [dict(e) for e in successor_edges]
        bad_cond[speed_idx]["condition"] = "when stepped on"
        with self.assertRaisesRegex(ValueError, "mismatched shuriken speed condition"):
            _expected_counts_for_graph(self.nodes_map, bad_cond, authority=new_auth)

        bad_sec = [dict(e) for e in successor_edges]
        bad_sec[speed_idx]["section"] = "NEW WEAPONS TABLE"
        with self.assertRaisesRegex(ValueError, "altered shuriken speed metadata"):
            _expected_counts_for_graph(self.nodes_map, bad_sec, authority=new_auth)

        # 4. Reject missing or altered damage sibling
        missing_dmg = [
            e for e in successor_edges
            if not (e["source_id"] == "weapon_shuriken" and e["edge_type"] == "TRIGGERS" and e["target_id"] == "rule_damage")
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0135"):
            _expected_counts_for_graph(self.nodes_map, missing_dmg, authority=new_auth)

        altered_dmg = [
            (dict(e, polarity="worsens") if e["source_id"] == "weapon_shuriken" and e["edge_type"] == "TRIGGERS" and e["target_id"] == "rule_damage" else e)
            for e in successor_edges
        ]
        with self.assertRaisesRegex(ValueError, "altered shuriken contact damage sibling"):
            _expected_counts_for_graph(self.nodes_map, altered_dmg, authority=new_auth)

        # 5. Reject retired ID under DEC-2026-0136 authority
        with self.assertRaisesRegex(ValueError, "retired shuriken speed ID"):
            _expected_counts_for_graph(self.nodes_map, baseline_edges, authority=new_auth)

        # 6. Reject successor ID under prior authority
        with self.assertRaisesRegex(ValueError, "successor shuriken speed ID"):
            _expected_counts_for_graph(self.nodes_map, successor_edges, authority=prior_auth)

    def test_dec_0137_0138_weapon_modes_reach_table_and_slot_partial_guard(self):
        """Reject partial DEC-2026-0137/0138 mode, reach, distance, CS3 table, slot, or authority states."""
        prior_auth = set(self.release_authority) - {"DEC-2026-0150"} - {"DEC-2026-0137", "DEC-2026-0138", "DEC-2026-0139", "DEC-2026-0140", "DEC-2026-0141", "DEC-2026-0142"}
        joint_auth = prior_auth | {"DEC-2026-0137", "DEC-2026-0138"}
        only_0137_auth = prior_auth | {"DEC-2026-0137"}
        pre_0139_nodes = {
            k: v for k, v in self.nodes_map.items()
            if k not in DEC_0139_ACTIVATED_NODES and k not in DEC_0141_ACTIVATED_NODES and k not in DEC_0142_NEW_NODES
        }
        pre_0139_edges = [
            dict(e) for e in self.edges[:2171]
            if not _is_dec_0139_addition_scope_edge(e)
            and not _is_dec_0140_scope_edge(e)
            and not _is_dec_0141_scope_edge(e)
            and not _is_dec_0142_scope_edge(e)
        ]
        pre_0139_edges.extend(dict(zip(DEC_0142_FIELDS, k)) for k in sorted(DEC_0142_OLD_UPDATES))
        pre_0139_edges.append(dict(zip(DEC_0140_FIELDS, DEC_0140_OLD_L20)))
        pre_0139_edges.append(dict(zip(DEC_0140_FIELDS, DEC_0140_OLD_L284)))
        existing_drink_gear = {
            e["source_id"] for e in pre_0139_edges
            if e["source_id"] in DEC_0139_REMOVED_DRINKS and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_gear"
        }
        for drink_id in sorted(DEC_0139_REMOVED_DRINKS - existing_drink_gear):
            pre_0139_edges.append(dict(
                source_id=drink_id, edge_type="CLASSIFIED_AS", target_id="item_gear",
                aspect="equipment category", condition="", book="SD", page="137",
                section="TAVERN DRINKS TABLE", polarity="governs", polarity_basis="derived", status="core",
            ))
        base_nodes = {k: v for k, v in pre_0139_nodes.items() if k != DEC_0137_NODE}
        base_edges = [dict(e) for e in pre_0139_edges if not _is_dec_0137_scope_edge(e)]
        added_edges = [dict(zip(DEC_0137_FIELDS, key)) for key in sorted(DEC_0137_KEYS)]
        full_nodes = dict(base_nodes, **{DEC_0137_NODE: {"id": DEC_0137_NODE, "label": "New Gear Weapons Table", "kind": "tbl"}})
        full_edges = base_edges + added_edges

        # Complete pre-0137 baseline and complete post-0137/0138 successor both pass with matching authority
        self.assertEqual(_expected_counts_for_graph(base_nodes, base_edges, authority=prior_auth), (764, 1998))
        self.assertEqual(_expected_counts_for_graph(full_nodes, full_edges, authority=joint_auth), (765, 2036))

        # 1. Authority mismatches: missing release under 0137/0138 authority, or release under prior/incomplete authority
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0137"):
            _expected_counts_for_graph(base_nodes, base_edges, authority=joint_auth)
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0137"):
            _expected_counts_for_graph(full_nodes, full_edges, authority=prior_auth)
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0137"):
            _expected_counts_for_graph(full_nodes, full_edges, authority=only_0137_auth)

        # 2. Missing tbl_new_gear_weapons node or node-only without edges
        with self.assertRaisesRegex(ValueError, "missing tbl_new_gear_weapons"):
            _expected_counts_for_graph(base_nodes, full_edges, authority=joint_auth)
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0137"):
            _expected_counts_for_graph(full_nodes, base_edges, authority=joint_auth)

        # 3. Missing any single category (mode, pike reach, distance, CS3 table, Core 2-slot cost)
        for sample_drop in (
            ("weapon_bastard_sword", "GATES", "cbt_melee_attack"),
            ("weapon_bolas", "GATES", "cbt_ranged_attack"),
            ("weapon_stave", "GATES", "cbt_melee_attack"),
            ("weapon_pike", "MODIFIES", "cbt_melee_attack"),
            ("rule_distance", "FEEDS_INTO", "tbl_weapons"),
            ("tbl_new_gear_weapons", "CONSTRAINS", "cbt_attack_roll"),
            ("weapon_bastard_sword", "FEEDS_INTO", "rule_gear_capacity"),
            ("weapon_greataxe", "FEEDS_INTO", "rule_gear_capacity"),
            ("weapon_greatsword", "FEEDS_INTO", "rule_gear_capacity"),
        ):
            dropped = [
                e for e in full_edges
                if (e["source_id"], e["edge_type"], e["target_id"]) != sample_drop
            ]
            with self.subTest(dropped=sample_drop), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0137"):
                _expected_counts_for_graph(full_nodes, dropped, authority=joint_auth)

        # 4. Extra unauthorized mode (e.g. Bolas melee or Stave ranged) rejected
        extra_bolas_melee = full_edges + [dict(
            source_id="weapon_bolas", edge_type="GATES", target_id="cbt_melee_attack",
            aspect="melee attack mode", condition="", book="CS2", page="17",
            section="NEW WEAPONS TABLE", polarity="enables", polarity_basis="derived", status="optional",
        )]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0137"):
            _expected_counts_for_graph(full_nodes, extra_bolas_melee, authority=joint_auth)

    def test_dec_0139_tavern_drinks_joint_release_and_partial_guard(self):
        """Recognize complete DEC-2026-0139 state, preserve prior identities, and reject partial removals/additions/activations."""
        if self.expected_counts not in ((765, 2036), (767, 2031), (767, 2034), (769, 2037), (780, 2059), (780, 2071), (780, 2105), (780, 2121), (780, 2135), (783, 2161), (783, 2171), (783, 2186), (784, 2192), (785, 2282), (787, 2296), (789, 2479), (789, 2562), (799, 2612), (813, 2778), (830, 3041), (842, 3232), (843, 3237), (855, 3408), (872, 3639), (878, 3712), (885, 3820), (1038, 5086), (1075, 5168), (1191, 5792)):
            self.skipTest("Requires DEC-2026-0137/0138 baseline or DEC-2026-0139+ release")

        prior_auth = set(self.release_authority) - {"DEC-2026-0150"} - {"DEC-2026-0139", "DEC-2026-0140", "DEC-2026-0141", "DEC-2026-0142", "DEC-2026-0148", "DEC-2026-0149"}
        new_auth = prior_auth | {"DEC-2026-0139"}

        # Construct pure pre-0139 baseline (765, 2036) and complete post-0139 successor (767, 2031)
        base_nodes = {
            k: v for k, v in self.nodes_map.items()
            if k not in DEC_0139_ACTIVATED_NODES
            and k not in DEC_0141_ACTIVATED_NODES
            and k not in DEC_0142_NEW_NODES
            and k not in DEC_0148_NEW_CANONICAL_NODES
        }
        base_edges = [
            dict(e) for e in self.edges[:2171]
            if not _is_dec_0139_addition_scope_edge(e)
            and not _is_dec_0140_scope_edge(e)
            and not _is_dec_0141_scope_edge(e)
            and not _is_dec_0142_scope_edge(e)
            and _dec_0141_assertion_id(e) not in CORE_CLASS_EFFECTS_IDS
            and _dec_0141_assertion_id(e) not in HOLY_SYMBOL_PRESENTATION_IDS
        ]
        base_edges.extend(dict(zip(DEC_0142_FIELDS, k)) for k in sorted(DEC_0142_OLD_UPDATES))
        base_edges.append(dict(zip(DEC_0140_FIELDS, DEC_0140_OLD_L20)))
        base_edges.append(dict(zip(DEC_0140_FIELDS, DEC_0140_OLD_L284)))
        existing_drink_gear = {
            e["source_id"] for e in base_edges
            if e["source_id"] in DEC_0139_REMOVED_DRINKS and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_gear"
        }
        for drink_id in sorted(DEC_0139_REMOVED_DRINKS - existing_drink_gear):
            base_edges.append(dict(
                source_id=drink_id, edge_type="CLASSIFIED_AS", target_id="item_gear",
                aspect="equipment category", condition="", book="SD", page="137",
                section="TAVERN DRINKS TABLE", polarity="governs", polarity_basis="derived", status="core",
            ))

        post_nodes = dict(
            base_nodes,
            item_clear_spirits={"id": "item_clear_spirits", "label": "Clear Spirits", "kind": "item", "subtype": ""},
            item_autumn_mead={"id": "item_autumn_mead", "label": "Autumn Mead", "kind": "item", "subtype": ""},
        )
        post_edges = [
            dict(e) for e in base_edges
            if not (e["source_id"] in DEC_0139_REMOVED_DRINKS and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_gear")
        ] + [dict(zip(DEC_0139_FIELDS, key)) for key in sorted(DEC_0139_ADDITION_KEYS)]

        # Complete pre-0139 baseline and complete post-0139 successor both pass with matching authority
        self.assertEqual(_expected_counts_for_graph(base_nodes, base_edges, authority=prior_auth), (765, 2036))
        self.assertEqual(_expected_counts_for_graph(post_nodes, post_edges, authority=new_auth), (767, 2031))

        # Verify live preserved SD p.34 core gear classifications and tavern encounter link by stable identity
        core_gear_sources = {
            e["source_id"] for e in self.edges
            if e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_gear" and e.get("book") == "SD" and str(e.get("page")) == "34"
        }
        self.assertTrue(DEC_0139_PRESERVED_CORE_GEAR_SOURCES.issubset(core_gear_sources))
        self.assertTrue(any(
            e["source_id"] == "tbl_tavern_encounters"
            and e["edge_type"] == "CROSS_REFERENCES"
            and e["target_id"] == "item_van_dinkle_whiskey"
            for e in self.edges
        ))

        if "DEC-2026-0139" in self.release_authority:
            self.assertIn(self.expected_counts, ((767, 2031), (767, 2034), (769, 2037), (780, 2059), (780, 2071), (780, 2105), (780, 2121), (780, 2135), (783, 2161), (783, 2171), (783, 2186), (784, 2192), (785, 2282), (787, 2296), (789, 2479), (789, 2562), (799, 2612), (813, 2778), (830, 3041), (842, 3232), (843, 3237), (855, 3408), (872, 3639), (878, 3712), (885, 3820), (1038, 5086), (1075, 5168), (1191, 5792)))
            expected_gear_deg = 26 - int(self.magic_02) + 2 * int(self.mishaps) if "DEC-2026-0142" in self.release_authority else 13
            self.assertEqual(self.nodes_map["item_gear"]["degree"] - _table_delta(self.edges, "item_gear"), expected_gear_deg)
            self.assertEqual(self.nodes_map["item_clear_spirits"]["degree"], 1)
            self.assertEqual(self.nodes_map["item_autumn_mead"]["degree"], 1)
            self.assertNotIn("item_house_ale", self.nodes_map)
            # All 9 drink nodes remain active via their surviving operative drink-effect siblings
            for drink_id in DEC_0139_REMOVED_DRINKS:
                self.assertIn(drink_id, self.nodes_map)
                self.assertGreaterEqual(self.nodes_map[drink_id]["degree"], 1)

        # 1. Authority mismatches rejected
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0139"):
            _expected_counts_for_graph(base_nodes, base_edges, authority=new_auth)
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0139"):
            _expected_counts_for_graph(post_nodes, post_edges, authority=prior_auth)

        # 2. Partial removals (1 of 9 left behind, or 1 of 9 removed without additions) rejected
        one_left = post_edges + [dict(
            source_id="item_aged_royal_wine", edge_type="CLASSIFIED_AS", target_id="item_gear",
            aspect="equipment category", condition="", book="SD", page="137",
            section="TAVERN DRINKS TABLE", polarity="governs", polarity_basis="derived", status="core",
        )]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0139"):
            _expected_counts_for_graph(post_nodes, one_left, authority=new_auth)

        one_removed_only = [
            e for e in base_edges
            if not (e["source_id"] == "item_barnacle_grog" and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_gear")
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0139"):
            _expected_counts_for_graph(base_nodes, one_removed_only, authority=prior_auth)

        # 3. Missing any of the 4 added effects rejected
        for key in sorted(DEC_0139_ADDITION_KEYS):
            dropped = [
                e for e in post_edges
                if tuple(str(e.get(k, "") or "") for k in DEC_0139_FIELDS) != key
            ]
            with self.subTest(dropped=key[:4]), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0139"):
                _expected_counts_for_graph(post_nodes, dropped, authority=new_auth)

        # 4. Partial activations (missing either Clear Spirits or Autumn Mead) or unauthorized House Ale activation rejected
        for missing_node in sorted(DEC_0139_ACTIVATED_NODES):
            partial_nodes = {k: v for k, v in post_nodes.items() if k != missing_node}
            with self.subTest(missing_node=missing_node), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0139"):
                _expected_counts_for_graph(partial_nodes, post_edges, authority=new_auth)

        with_house_ale = dict(post_nodes, item_house_ale={"id": "item_house_ale", "label": "House Ale", "kind": "item", "subtype": ""})
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0139"):
            _expected_counts_for_graph(with_house_ale, post_edges, authority=new_auth)

    def test_dec_0140_packet_003_joint_release_and_partial_guard(self):
        """Recognize complete INT-20261225-003 baseline vs exact DEC-2026-0140 release and reject all partial states."""
        if self.expected_counts not in ((767, 2031), (767, 2034), (769, 2037), (780, 2059), (780, 2071), (780, 2105), (780, 2121), (780, 2135), (783, 2161), (783, 2171), (783, 2186), (784, 2192), (785, 2282), (787, 2296), (789, 2479), (789, 2562), (799, 2612), (813, 2778), (830, 3041), (842, 3232), (843, 3237), (855, 3408), (872, 3639), (878, 3712), (885, 3820), (1038, 5086), (1075, 5168), (1191, 5792)):
            self.skipTest("Requires DEC-2026-0139 baseline or DEC-2026-0140+ release")

        prior_auth = set(self.release_authority) - {"DEC-2026-0150"} - {"DEC-2026-0140", "DEC-2026-0141", "DEC-2026-0142", "DEC-2026-0148", "DEC-2026-0149"}
        new_auth = prior_auth | {"DEC-2026-0140"}

        nodes_0140 = {
            k: v for k, v in self.nodes_map.items()
            if k not in DEC_0141_ACTIVATED_NODES
            and k not in DEC_0142_NEW_NODES
            and k not in DEC_0148_NEW_CANONICAL_NODES
        }
        stripped = [
            dict(e) for e in self.edges[:2171]
            if not _is_dec_0140_scope_edge(e)
            and not _is_dec_0141_scope_edge(e)
            and not _is_dec_0142_scope_edge(e)
            and _dec_0141_assertion_id(e) not in CORE_CLASS_EFFECTS_IDS
            and _dec_0141_assertion_id(e) not in HOLY_SYMBOL_PRESENTATION_IDS
        ] + [dict(zip(DEC_0142_FIELDS, k)) for k in sorted(DEC_0142_OLD_UPDATES)]
        base_edges = stripped + [
            dict(zip(DEC_0140_FIELDS, DEC_0140_OLD_L20)),
            dict(zip(DEC_0140_FIELDS, DEC_0140_OLD_L284)),
        ]
        post_edges = stripped + [dict(zip(DEC_0140_FIELDS, DEC_0140_NEW_L284))] + [
            dict(zip(DEC_0140_FIELDS, k)) for k in sorted(DEC_0140_NEW_ADDITIONS)
        ]

        self.assertEqual(_expected_counts_for_graph(nodes_0140, base_edges, authority=prior_auth), (767, 2031))
        self.assertEqual(_expected_counts_for_graph(nodes_0140, post_edges, authority=new_auth), (767, 2034))

        if "DEC-2026-0140" in self.release_authority:
            if "DEC-2026-0141" not in self.release_authority:
                self.assertEqual(self.expected_counts, (767, 2034))
            self.assertEqual(self.nodes_map["abil_constitution"]["degree"] - _table_delta(self.edges, "abil_constitution"), 28 + int(self.magic_02) + 2 * int(self.mishaps))
            has_cobra = MAGIC_01_AUTH <= self.release_authority
            self.assertEqual(self.nodes_map["rule_hit_points"]["degree"] - _table_delta(self.edges, "rule_hit_points"), 59 + 2 * int(self.magic_02) + int(self.magic_03) + int(self.gameplay) if has_cobra else 58)
            self.assertEqual(self.nodes_map["exp_level_one"]["degree"], 9 + _remaining_supplements_delta(self.edges, "exp_level_one"))
            self.assertEqual(self.nodes_map["sys_class"]["degree"], 9)
            expected_weapon_deg = 43 + int("DEC-2026-0142" in self.release_authority) + int(has_cobra) + 2 * int(self.magic_02) + 2 * int(self.priest_effects) + 5 * int(self.core_class_effects) + int(self.hand_use)
            self.assertEqual(self.nodes_map["item_weapon"]["degree"] - _table_delta(self.edges, "item_weapon"), expected_weapon_deg)

        # 1. Authority mismatches rejected
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0140"):
            _expected_counts_for_graph(nodes_0140, base_edges, authority=new_auth)
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0140"):
            _expected_counts_for_graph(nodes_0140, post_edges, authority=prior_auth)

        # 2. Citation-only drift (L284 updated without L20 split, or L284 left on p.14)
        l284_only = stripped + [
            dict(zip(DEC_0140_FIELDS, DEC_0140_OLD_L20)),
            dict(zip(DEC_0140_FIELDS, DEC_0140_NEW_L284)),
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0140"):
            _expected_counts_for_graph(nodes_0140, l284_only, authority=new_auth)

        stale_l284 = stripped + [dict(zip(DEC_0140_FIELDS, DEC_0140_OLD_L284))] + [
            dict(zip(DEC_0140_FIELDS, k)) for k in sorted(DEC_0140_NEW_ADDITIONS)
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0140"):
            _expected_counts_for_graph(nodes_0140, stale_l284, authority=new_auth)

        # 3. Retained broad L20 input alongside new rows
        retained_broad = post_edges + [dict(zip(DEC_0140_FIELDS, DEC_0140_OLD_L20))]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0140"):
            _expected_counts_for_graph(nodes_0140, retained_broad, authority=new_auth)

        # 4. Missing any single addition
        for drop_key in sorted(DEC_0140_NEW_ADDITIONS):
            dropped = [e for e in post_edges if _dec_0140_tuple(e) != drop_key]
            with self.subTest(dropped=drop_key[:5]), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0140"):
                _expected_counts_for_graph(nodes_0140, dropped, authority=new_auth)

        # 5. Misconditioned row and wrong OVERRIDES supersession_basis
        bad_cond = [
            (dict(e, condition="at level 0") if _dec_0140_tuple(e)[:5] == ("abil_constitution", "FEEDS_INTO", "rule_hit_points", "hit point value", "at zero level") else e)
            for e in post_edges
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0140"):
            _expected_counts_for_graph(nodes_0140, bad_cond, authority=new_auth)

        bad_basis = [
            (dict(e, supersession_basis="") if e["source_id"] == "exp_level_one" and e["edge_type"] == "OVERRIDES" else e)
            for e in post_edges
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0140"):
            _expected_counts_for_graph(nodes_0140, bad_basis, authority=new_auth)

    def test_dec_0141_magic_items_activation_and_partial_guard(self):
        """Accept only complete INT-20261225-004 baseline or complete DEC-2026-0141 release; reject partial/overbroad states."""
        if self.expected_counts not in ((767, 2034), (769, 2037), (780, 2059), (780, 2071), (780, 2105), (780, 2121), (780, 2135), (783, 2161), (783, 2171), (783, 2186), (784, 2192), (785, 2282), (787, 2296), (789, 2479), (789, 2562), (799, 2612), (813, 2778), (830, 3041), (842, 3232), (843, 3237), (855, 3408), (872, 3639), (878, 3712), (885, 3820), (1038, 5086), (1075, 5168), (1191, 5792)):
            self.skipTest("Requires DEC-2026-0140 baseline or DEC-2026-0141+ release")

        prior_auth = set(self.release_authority) - {"DEC-2026-0150"} - {"DEC-2026-0141", "DEC-2026-0142", "DEC-2026-0148", "DEC-2026-0149"}
        new_auth = prior_auth | {"DEC-2026-0141"}

        base_nodes = {
            k: dict(v) for k, v in self.nodes_map.items()
            if k not in DEC_0141_ACTIVATED_NODES
            and k not in DEC_0142_NEW_NODES
            and k not in DEC_0148_NEW_CANONICAL_NODES
        }
        if "item_magic_item" in base_nodes:
            base_nodes["item_magic_item"]["degree"] = 137
        base_edges = [
            dict(e) for e in self.edges[:2171]
            if not _is_dec_0141_scope_edge(e)
            and not _is_dec_0142_scope_edge(e)
            and _dec_0141_assertion_id(e) not in CORE_CLASS_EFFECTS_IDS
            and _dec_0141_assertion_id(e) not in HOLY_SYMBOL_PRESENTATION_IDS
        ] + [dict(zip(DEC_0142_FIELDS, k)) for k in sorted(DEC_0142_OLD_UPDATES)]

        post_nodes = {k: dict(v) for k, v in base_nodes.items()}
        post_nodes["item_mirror_of_mischief"] = {"id": "item_mirror_of_mischief", "label": "Mirror of Mischief", "kind": "item", "subtype": "", "degree": 2}
        post_nodes["item_potion_of_forgetfulness"] = {"id": "item_potion_of_forgetfulness", "label": "Potion of Forgetfulness", "kind": "item", "subtype": "", "degree": 1}
        post_nodes["item_magic_item"]["degree"] = 140
        post_edges = base_edges + [dict(zip(DEC_0141_FIELDS, k)) for k in sorted(DEC_0141_NEW_ADDITIONS)]

        self.assertEqual(_expected_counts_for_graph(base_nodes, base_edges, authority=prior_auth), (767, 2034))
        self.assertEqual(_expected_counts_for_graph(post_nodes, post_edges, authority=new_auth), (769, 2037))

        if "DEC-2026-0141" in self.release_authority:
            if "DEC-2026-0142" not in self.release_authority:
                self.assertEqual(self.expected_counts, (769, 2037))
            self.assertEqual(self.nodes_map["item_mirror_of_mischief"]["degree"], 2)
            self.assertEqual(self.nodes_map["item_potion_of_forgetfulness"]["degree"], 1)
            self.assertEqual(self.nodes_map["item_magic_item"]["degree"] - _table_delta(self.edges, "item_magic_item"), 140 + int(self.mishaps))
            self.assertNotIn("item_house_ale", self.nodes_map)
            live_scoped_ids = {_dec_0141_assertion_id(e) for e in self.edges if _is_dec_0141_scope_edge(e)}
            self.assertEqual(live_scoped_ids, DEC_0141_EXPECTED_IDS)

        # 1. Authority mismatches rejected
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0141"):
            _expected_counts_for_graph(base_nodes, base_edges, authority=new_auth)
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0141"):
            _expected_counts_for_graph(post_nodes, post_edges, authority=prior_auth)

        # 2. Missing either activation or unauthorized House Ale activation rejected
        for missing_node in sorted(DEC_0141_ACTIVATED_NODES):
            partial_nodes = {k: v for k, v in post_nodes.items() if k != missing_node}
            with self.subTest(missing_node=missing_node), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0141"):
                _expected_counts_for_graph(partial_nodes, post_edges, authority=new_auth)
        with_house_ale = dict(post_nodes, item_house_ale={"id": "item_house_ale", "label": "House Ale", "kind": "item", "subtype": "", "degree": 1})
        with self.assertRaisesRegex(ValueError, "item_house_ale"):
            _expected_counts_for_graph(with_house_ale, post_edges, authority=new_auth)
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0141"):
            _validate_dec_0141_magic_items_state(with_house_ale, post_edges, authority=new_auth)

        # 3. Wrong degree on Mirror, Potion, or Magic Item rejected
        for nid, bad_deg in (("item_mirror_of_mischief", 1), ("item_potion_of_forgetfulness", 2), ("item_magic_item", 139)):
            bad_nodes = {k: dict(v) for k, v in post_nodes.items()}
            bad_nodes[nid]["degree"] = bad_deg
            with self.subTest(wrong_degree=(nid, bad_deg)), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0141"):
                _expected_counts_for_graph(bad_nodes, post_edges, authority=new_auth)

        # 4. Missing any single assertion (either classification or mirror exclusion) rejected
        for drop_key in sorted(DEC_0141_NEW_ADDITIONS):
            dropped = [e for e in post_edges if _dec_0141_tuple(e) != drop_key]
            with self.subTest(dropped=drop_key[:4]), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0141"):
                _expected_counts_for_graph(post_nodes, dropped, authority=new_auth)

        # 5. Overbroad/unconditioned mirror exclusion rejected
        overbroad = [
            (dict(e, condition="") if e["source_id"] == "item_mirror_of_mischief" and e["edge_type"] == "EXCLUDES" else e)
            for e in post_edges
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0141"):
            _expected_counts_for_graph(post_nodes, overbroad, authority=new_auth)

    def test_dec_0142_basic_gear_caltrops_and_partial_guard(self):
        """Accept only complete INT-20261225-005 baseline or complete DEC-2026-0142 release; reject all partial states."""
        if self.expected_counts not in ((769, 2037), (780, 2059), (780, 2071), (780, 2105), (780, 2121), (780, 2135), (783, 2161), (783, 2171), (783, 2186), (784, 2192), (785, 2282), (787, 2296), (789, 2479), (789, 2562), (799, 2612), (813, 2778), (830, 3041), (842, 3232), (843, 3237), (855, 3408), (872, 3639), (878, 3712), (885, 3820), (1038, 5086), (1075, 5168), (1191, 5792)):
            self.skipTest("Requires DEC-2026-0141 baseline or DEC-2026-0142 release")

        prior_auth = set(self.release_authority) - {"DEC-2026-0150"} - {"DEC-2026-0142"} - MAGIC_01_AUTH - {"DEC-2026-0145", "DEC-2026-0146", "DEC-2026-0147", "DEC-2026-0148", "DEC-2026-0149"}
        new_auth = prior_auth | {"DEC-2026-0142"}

        base_nodes = {
            k: dict(v) for k, v in self.nodes_map.items()
            if k not in DEC_0142_NEW_NODES and k not in DEC_0148_NEW_CANONICAL_NODES
        }
        if "item_gear" in base_nodes:
            base_nodes["item_gear"]["degree"] = 13
        base_nodes["item_magic_item"]["degree"] = 140
        if "item_weapon" in base_nodes:
            base_nodes["item_weapon"]["degree"] = 43
        prior_edges = list(self.edges[:2171])
        if self.magic_02:
            prior_edges = prior_edges[:2071]
            for change in MAGIC_02_UPDATES:
                prior_edges[change["canonical_line"] - 2] = change["canonical"]
        stripped_edges = [dict(e) for e in prior_edges if not _is_dec_0142_scope_edge(e) and _dec_0141_assertion_id(e) not in MAGIC_01_IDS]
        base_edges = stripped_edges + [dict(zip(DEC_0142_FIELDS, k)) for k in sorted(DEC_0142_OLD_UPDATES)]

        post_nodes = {k: dict(v) for k, v in base_nodes.items()}
        for nid, deg in DEC_0142_NEW_NODE_DEGREES.items():
            post_nodes[nid] = {
                "id": nid, "label": DEC_0142_NEW_LABELS[nid],
                "kind": "item", "subtype": "", "degree": deg,
            }
        post_nodes["item_gear"]["degree"] = 26
        post_nodes["item_weapon"]["degree"] = 44
        post_edges = stripped_edges + [
            dict(zip(DEC_0142_FIELDS, k)) for k in sorted(DEC_0142_NEW_UPDATES | DEC_0142_NEW_ADDITIONS)
        ]

        self.assertEqual(_expected_counts_for_graph(base_nodes, base_edges, authority=prior_auth), (769, 2037))
        self.assertEqual(_expected_counts_for_graph(post_nodes, post_edges, authority=new_auth), (780, 2059))

        if "DEC-2026-0142" in self.release_authority:
            self.assertEqual(
                self.expected_counts,
                (1191, 5792) if self.remaining_supplements else (1075, 5168) if self.residual_core else (1038, 5086) if self.creatures else (885, 3820) if self.followups else (878, 3712) if self.supp3 else (872, 3639) if self.supp2 else (855, 3408) if self.supp1 else (843, 3237) if self.lair else (842, 3232) if self.mon04 else (830, 3041) if self.mon03 else (813, 2778) if self.mon02 else (799, 2612) if self.mon01 else (789, 2562) if self.higher else (789, 2479) if self.tables else (787, 2296) if self.gameplay else (785, 2282) if self.mishaps else (784, 2192) if self.hand_use else (783, 2186) if self.armor_table else (783, 2171) if self.holy_symbol_presentation else (783, 2161) if self.core_class_effects else (780, 2135 if self.priest_effects else 2121 if self.magic_03 else 2105 if self.magic_02 else 2071 if MAGIC_01_AUTH <= self.release_authority else 2059),
            )
            self.assertEqual(self.nodes_map["item_gear"]["degree"] - _table_delta(self.edges, "item_gear"), 26 - int(self.magic_02) + 2 * int(self.mishaps))
            self.assertEqual(self.nodes_map["item_weapon"]["degree"] - _table_delta(self.edges, "item_weapon"), 55 if self.hand_use else 54 if self.core_class_effects else 49 if self.priest_effects else 47 if self.magic_02 else 45 if MAGIC_01_AUTH <= self.release_authority else 44)
            self.assertEqual(self.nodes_map["item_magic_item"]["degree"] - _table_delta(self.edges, "item_magic_item"), 140 + int(self.mishaps))
            self.assertNotIn("item_house_ale", self.nodes_map)
            for nid, deg in DEC_0142_NEW_NODE_DEGREES.items():
                self.assertIn(nid, self.nodes_map)
                self.assertEqual(self.nodes_map[nid]["degree"] - _table_delta(self.edges, nid), deg)
            live_scoped_ids = {_dec_0141_assertion_id(e) for e in self.edges if _is_dec_0142_scope_edge(e)}
            self.assertEqual(live_scoped_ids, DEC_0142_EXPECTED_IDS)
            self.assertFalse(DEC_0142_RETIRED_IDS.intersection(live_scoped_ids))

        # 1. Authority mismatches rejected
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0142"):
            _expected_counts_for_graph(base_nodes, base_edges, authority=new_auth)
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0142"):
            _expected_counts_for_graph(post_nodes, post_edges, authority=prior_auth)

        # 2. Missing any of the 11 new registrations rejected
        for missing_node in sorted(DEC_0142_NEW_NODES):
            partial_nodes = {k: v for k, v in post_nodes.items() if k != missing_node}
            with self.subTest(missing_node=missing_node), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0142"):
                _expected_counts_for_graph(partial_nodes, post_edges, authority=new_auth)

        # 3. Any stale pre-CAS update (backpack or either caltrop row) rejected
        for old_tup, new_tup in (
            (
                ("item_backpack", "EXCLUDED_FROM", "rule_gear_capacity", "slot occupancy", "", "SD", "35", "BASIC GEAR TABLE", "negates", "derived", "core"),
                ("item_backpack", "EXCLUDED_FROM", "rule_gear_capacity", "slot occupancy", "for the first backpack carried", "SD", "35", "BASIC GEAR TABLE", "negates", "derived", "core"),
            ),
            (
                ("item_caltrops", "MODIFIES", "ex_movement", "reduced speed", "for a creature that steps on them", "SD", "34", "GEAR", "worsens", "read", "core"),
                ("item_caltrops", "MODIFIES", "ex_movement", "reduced speed", "for a living creature that steps on them", "SD", "34", "GEAR", "worsens", "read", "core"),
            ),
            (
                ("item_caltrops", "TRIGGERS", "rule_damage", "contact damage", "for a creature that steps on them", "SD", "34", "GEAR", "inflicts", "read", "core"),
                ("item_caltrops", "TRIGGERS", "rule_damage", "contact damage", "for a living creature that steps on them", "SD", "34", "GEAR", "inflicts", "read", "core"),
            ),
        ):
            stale = [
                (dict(zip(DEC_0142_FIELDS, old_tup)) if _dec_0142_tuple(e) == new_tup else e)
                for e in post_edges
            ]
            with self.subTest(stale=old_tup[:3]), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0142"):
                _expected_counts_for_graph(post_nodes, stale, authority=new_auth)

        # 4. Missing any single new addition rejected
        for drop_key in sorted(DEC_0142_NEW_ADDITIONS):
            dropped = [e for e in post_edges if _dec_0142_tuple(e) != drop_key]
            with self.subTest(dropped=drop_key[:4]), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0142"):
                _expected_counts_for_graph(post_nodes, dropped, authority=new_auth)

        # 5. Numeric coin threshold regression & Typical Clothing misclassification rejected
        numeric_coin = [
            (dict(e, condition="for the first 100 coins carried") if e["source_id"] == "item_coin" and e["edge_type"] == "EXCLUDED_FROM" else e)
            for e in post_edges
        ]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0142"):
            _expected_counts_for_graph(post_nodes, numeric_coin, authority=new_auth)

        misclassified_clothing = post_edges + [dict(
            source_id="item_typical_clothing", edge_type="CLASSIFIED_AS", target_id="item_gear",
            aspect="equipment category", condition="", book="SD", page="35", section="GEAR SLOTS",
            polarity="neutral", polarity_basis="derived", status="core",
        )]
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0142"):
            _expected_counts_for_graph(post_nodes, misclassified_clothing, authority=new_auth)

        # 6. Wrong degrees on item_gear, item_weapon, or item_arrows rejected
        for nid, bad_deg in (("item_gear", 25), ("item_weapon", 43), ("item_arrows", 2)):
            bad_nodes = {k: dict(v) for k, v in post_nodes.items()}
            bad_nodes[nid]["degree"] = bad_deg
            with self.subTest(wrong_degree=(nid, bad_deg)), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0142"):
                _expected_counts_for_graph(bad_nodes, post_edges, authority=new_auth)

    def test_dec_0126_requires_complete_migration(self):
        baseline = [dict(zip(DEC_0126_FIELDS, key), book="CS2")
                    for key in DEC_0122_REWARD_KEYS | DEC_0123_BOUT_KEYS]
        rows = [dict(zip(DEC_0126_FIELDS, key)) for key in DEC_0126_KEYS]
        nodes = dict.fromkeys(DEC_0126_NODES | {"tbl_sea_wind"})
        self.assertEqual(_expected_counts_for_graph(nodes, baseline + rows), (764, 1992))
        for missing in DEC_0126_NODES:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0126"):
                _expected_counts_for_graph(dict.fromkeys(nodes.keys() - {missing}), baseline + rows)
        for i in range(len(rows)):
            with self.subTest(row=rows[i]), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0126"):
                _expected_counts_for_graph(nodes, baseline + rows[:i] + rows[i+1:])
        for broken in [baseline, rows, baseline + rows + rows[:1]]:
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0126"):
                _expected_counts_for_graph(nodes, broken)

    def test_dec_0123_requires_all_bout_alternatives_and_reward_baseline(self):
        fields = ("source_id", "edge_type", "target_id", "aspect", "condition")
        rewards = [dict(zip(fields, key), book="CS2") for key in DEC_0122_REWARD_KEYS]
        bouts = [dict(zip(fields, key), book="CS2") for key in DEC_0123_BOUT_KEYS]
        nodes = {"tbl_sea_wind": {}}
        self.assertEqual(_expected_counts_for_graph(nodes, rewards + bouts), (762, 1967))
        with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0123"):
            _expected_counts_for_graph(nodes, bouts)
        for i in range(17):
            with self.subTest(missing=bouts[i]), self.assertRaisesRegex(ValueError, "Partial DEC-2026-0123"):
                _expected_counts_for_graph(nodes, rewards + bouts[:i] + bouts[i+1:])

    # 17. DEC-2026-0122: Pit Fighting rewards completeness and partial-state rejection
    def test_dec_0122_pit_fighting_rewards_completeness_and_partial_rejection(self):
        """Assert DEC-2026-0122 rewards are either absent (762, 1945) or complete (762, 1950); reject partials."""
        present = {
            (e["source_id"], e["edge_type"], e["target_id"], e.get("aspect", ""), e.get("condition", ""))
            for e in self.edges
        } & DEC_0122_REWARD_KEYS
        self.assertIn(len(present), (0, 5), f"Unexpected partial DEC-2026-0122 state: {len(present)}/5")
        if len(present) == 5:
            self.assertIn(self.expected_counts, ((762, 1950), (762, 1967), (764, 1992), (764, 1991), (764, 1998), (765, 2036), (767, 2031), (767, 2034), (769, 2037), (780, 2059), (780, 2071), (780, 2105), (780, 2121), (780, 2135), (783, 2161), (783, 2171), (783, 2186), (784, 2192), (785, 2282), (787, 2296), (789, 2479), (789, 2562), (799, 2612), (813, 2778), (830, 3041), (842, 3232), (843, 3237), (855, 3408), (872, 3639), (878, 3712), (885, 3820), (1038, 5086), (1075, 5168), (1191, 5792)))
            self.assertIn("tbl_sea_wind", self.nodes_map)
            for e in self.edges:
                key = (e["source_id"], e["edge_type"], e["target_id"], e.get("aspect", ""), e.get("condition", ""))
                if key in DEC_0122_REWARD_KEYS:
                    self.assertEqual((e["book"], str(e["page"]), e["status"]), ("CS2", "21", "optional"))
                    if e["edge_type"] == "RESOLVED_BY":
                        self.assertEqual((e["polarity"], e["polarity_basis"]), ("governs", "derived"))
                    else:
                        self.assertEqual((e["polarity"], e["polarity_basis"]), ("enables", "read"))
            self.assertFalse(
                any(
                    e["source_id"] == "tbl_pit_fight_epic_stakes" and e["target_id"] == "monster_djinni"
                    for e in self.edges
                )
            )
        elif "tbl_sea_wind" in self.nodes_map:
            self.assertEqual(self.expected_counts, (762, 1945))

        # Historical snapshot branches remain intact.
        self.assertEqual(_expected_counts_for_graph({}, []), (737, 1809))
        self.assertEqual(_expected_counts_for_graph({"rule_luck_token_transfer": {}}, []), (744, 1825))
        self.assertEqual(
            _expected_counts_for_graph(
                {"rule_luck_token_transfer": {}},
                [{"source_id": "rule_focus", "edge_type": "GATES", "target_id": "rule_spellcasting", "book": "CS1"}],
            ),
            (744, 1850),
        )
        self.assertEqual(_expected_counts_for_graph({"monster_apprentice": {}}, []), (750, 1867))
        self.assertEqual(_expected_counts_for_graph({"rule_sinking": {}}, []), (754, 1923))
        self.assertEqual(_expected_counts_for_graph({"rule_whirlpool": {}}, []), (757, 1945))
        self.assertEqual(_expected_counts_for_graph({"tbl_sea_wind": {}}, []), (762, 1945))

        synthetic_0122 = [
            {"source_id": s, "edge_type": t, "target_id": d, "aspect": a, "condition": c, "book": "CS2"}
            for s, t, d, a, c in sorted(DEC_0122_REWARD_KEYS)
        ]
        # Complete post-split + all 5 DEC-2026-0122 additions -> (762, 1950).
        self.assertEqual(_expected_counts_for_graph({"tbl_sea_wind": {}}, synthetic_0122), (762, 1950))

        # Reject partial states: 1/5 (only low-stakes), 4/5 (missing wish), 4/5 (missing low-stakes), and pre-split.
        low_only = [e for e in synthetic_0122 if e["source_id"] == "tbl_pit_fight_low_stakes"]
        without_low = [e for e in synthetic_0122 if e["source_id"] != "tbl_pit_fight_low_stakes"]
        without_wish = [e for e in synthetic_0122 if e["target_id"] != "spell_wish"]
        for partial in (low_only, without_low, without_wish):
            with self.assertRaisesRegex(ValueError, "Partial DEC-2026-0122 state"):
                _expected_counts_for_graph({"tbl_sea_wind": {}}, partial)
        with self.assertRaisesRegex(ValueError, "require tbl_sea_wind split marker"):
            _expected_counts_for_graph({"rule_whirlpool": {}}, synthetic_0122)


if __name__ == "__main__":
    unittest.main()
