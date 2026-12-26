"""Build and replay the Core residual migration under DEC-2026-0168 and DEC-2026-0169."""
import argparse
import csv
import io
import itertools
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jsonschema
import yaml

from artifact_io import Output, artifact_schemas, digest, json_bytes, publish, validate_outputs, verify_inputs
import mechanical_audit as ma
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.bundles import Bundle
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import rebuild_nodes
from adnd1e_integrator.integrate import verify_bundle as run_verify_bundle
from adnd1e_integrator.operations import read_operations
from shadowdark import retrieval
from shadowdark.jsonl import link_edges
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only
from .shadowdark_0122 import ROOT, SD, BOOKS, IDENTITY_REDIRECTS, IDENTITY_REDIRECTS_PIN, aid, require, validate_exports


from .shadowdark_0145 import plan as csv_plan
from .shadowdark_0142 import _registration_review_stub
from .shadowdark_0143 import (
    validate_book_sources, verify_historical_releases_1_12, verify_constitution_1_12,
)

KEY = "DEC-2026-0168"
SUPPLEMENT = "DEC-2026-0169"
ORIGINAL = SD / f"escalations/decisions/{KEY}.yaml"
DEC = SD / f"escalations/decisions/{SUPPLEMENT}.yaml"
PIN = "sha256:dca89799407af6c14fa1aa68e150c8a7c600d6951cda740a1af5ab46ea5be0f6"
OLD_PIN = "sha256:1dc4c721596eeac2d6804dd19dfec1f45d182e341b8fce644bedb1db7d9fc73d"
BASE = SD / "manifests/INT-20261226-014.json"
ART = BOOKS / "sd/artifacts"
LINEAGE = f"MIG-{KEY}"
PREVIOUS = f"GUP-{LINEAGE}-r01"
REVIEW = f"REV-{PREVIOUS}-r01"
REVIEW_PATH = ART / f"reviews/{REVIEW}.yaml"
GID = f"GUP-{LINEAGE}-r02"
GUP = ART / f"gup/{GID}.yaml"
CSV = ART / f"gup/{GID}.edges.csv"
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJ = ART / f"evidence/{KEY}/r02/projection.json"
REFINEMENT_NOTE = "Section 2.5 retains descriptive stat values in source. Represent abilities and attack riders separately."
EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")


def inputs():
    require(digest((ROOT / DEC).read_bytes()) == PIN, "Decision drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    pins = {x["path"]: x["checksum"] for x in doc["evidence"]}
    pins.update({str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    linker = "tooling/common/shadowdark/jsonl/link_edges.py"
    pins[linker] = digest((ROOT / linker).read_bytes())
    for path in doc["exact_diff"]:
        if path.startswith(("tooling/common/", "tooling/tests/")):
            pins[path] = digest((ROOT / path).read_bytes())
    verify_constitution_1_12()
    for book, record in verify_historical_releases_1_12().items():
        pins[str(BOOKS / book / "jsonl/passages.jsonl")] = record["passages"]["checksum"]
    require(pins[str(ORIGINAL)] == OLD_PIN and doc["authority"] == [KEY, SUPPLEMENT], "Authority")
    review = yaml.safe_load((ROOT / REVIEW_PATH).read_bytes())
    require(review["id"] == REVIEW and review["overall_disposition"] == "revision_required"
            and review["required_builder_revision"]["successor"] == GID, "Predecessor review")
    verify_inputs(ROOT, pins)
    release = json.loads((ROOT / BASE).read_bytes())["release"]["data"]
    require(len(release) == 13 and release.items() <= pins.items(), "Incomplete release")
    scope, inventory = [ROOT / e["path"] for e in doc["evidence"][1:3]]
    inv = json.loads(inventory.read_bytes())
    pids = scope.read_text().splitlines()
    require(pids == list(inv["units"]) == doc["mechanical_coverage"]["primary_passages"], "Scope")
    audit, ok = ma.scan(ROOT, "shadowdark", set(pids))
    require(ok and audit["snapshot"] == doc["mechanical_coverage"]["snapshot"], "Baseline")
    audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
    retrieval.verified_snapshot()
    return doc, pins, release, inv, audit




def plan(doc, baseline, lookup):
    spec = doc["canonical_migration"]
    ops = csv_plan(doc, baseline, lookup)
    require(not spec["updates"] and len(spec["additions"]) == 82, "Patch shape")
    props = []
    for reg, (nid, label, kind, count, why) in zip(spec["registrations"], [
        ('tbl_character_names', 'Character Names Table', 'tbl', 2, 'Trace the local procedure for Character Names Table.'),
        ('monster_giants', 'Giants', 'monster', 1, 'Trace the local procedure for Giants.'),
        ('monster_angels', 'Angels', 'monster', 1, 'Trace the local procedure for Angels.'),
        ('monster_devils', 'Devils', 'monster', 1, 'Trace the local procedure for Devils.'),
        ('monster_demons', 'Demons', 'monster', 1, 'Trace the local procedure for Demons.'),
        ('monster_elder_things', 'Elder Things', 'monster', 1, 'Trace the local procedure for Elder Things.'),
        ('rule_training', 'Training', 'rule', 2, 'Trace the local procedure for Training.'),
        ('rule_gm_turn', 'GM Turn', 'rule', 5, 'Trace the local procedure for GM Turn.'),
        ('rule_player_turn', 'Player Turn', 'rule', 3, 'Trace the local procedure for Player Turn.'),
        ('rule_timers', 'Timers', 'rule', 3, 'Trace the local procedure for Timers.'),
        ('rule_magic_item_values', 'Magic Item Values', 'rule', 2, 'Trace the local procedure for Magic Item Values.'),
        ('rule_magic_item_qualities', 'Magic Item Qualities', 'rule', 4, 'Trace the local procedure for Magic Item Qualities.'),
        ('rule_social_encounters', 'Social Encounters', 'rule', 2, 'Trace the local procedure for Social Encounters.'),
        ('rule_making_golems', 'Making Golems', 'rule', 2, 'Trace the local procedure for Making Golems.'),
        ('item_golem_materials', 'Golem Materials', 'item', 1, 'Trace the local procedure for Golem Materials.'),
        ('rule_golem_rituals', 'Golem Rituals', 'rule', 1, 'Trace the local procedure for Golem Rituals.'),
    ], strict=True):
        require(reg["id"] == nid and reg["kind"] == kind and reg["label"] == label, reg)
        refs = [aid(r) for r in ops["rows"] if nid in (r["source_id"],r["target_id"])]
        require(len(refs) == count and refs == reg["edges_depending_on_it"], reg)
        props.append(dict(proposed_id=nid, proposed_label=label, kind=kind, subtype="",
                          already_canonical=False, why_needed=why, edges_depending_on_it=refs))
    idx = ops["index"]
    ops["pending_additions"] = idx["pending_additions"] = ops["additions"][54:]
    ops["additions"] = idx["additions"] = ops["additions"][:54]
    require({r["ref"] for r in ops["pending_additions"]} ==
            {ref for x in props for ref in x["edges_depending_on_it"]}, "Dependent row partition")
    ops["node_proposals"] = props
    return ops


def replay(baseline, ops):
    parsed = read_operations({"operation_index": ops["index"], "node_operations": {"count": 16}},
        _registration_review_stub(ops["node_proposals"]), len(ops["rows"]))
    require(parsed.additions == list(range(1,55)) and parsed.pending_additions == list(range(55,83))
            and len(parsed.registrations) == 16, "Table partition")
    result = list(baseline)
    for change in parsed.updates:
        row = result[change.canonical_index]
        require(all(row[k] == d["canonical"] for k,d in change.changes.items()), change.ref)
        patch = dict(row, **{k:d["patch"] for k,d in change.changes.items()})
        require(patch == ops["rows"][change.csv_row-1], change.ref)
        result[change.canonical_index] = patch
    result.extend(ops["rows"][i-1] for i in parsed.added_rows)
    require(len(result) == len(set(map(aid,result))) == 5168, "Duplicate or missing row")
    return result


def rebuild(graph, registry, doc):
    """Register all new rule nodes, recompute degrees, and verify all expected degree deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    require(len(old) == 1038 and len(registry.rows) == 1095, (len(old), len(registry.rows)))
    for reg in doc["canonical_migration"]["registrations"]:
        require(reg["id"] not in registry.ids, ("Node already registered", reg["id"]))
        registry.add(dict(id=reg["id"], label=reg["label"], kind=reg["kind"], degree="0", roles="", subtype=""))

    meta = {entry.values["id"]: entry.values for entry in registry.rows}
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in (meta | old).items()},
        {i: r["kind"] for i, r in (meta | old).items()},
        {},
        tier2_enabled=False,
    )
    after_nodes = {n["id"]: dict(n, subtype=old.get(n["id"], meta[n["id"]])["subtype"]) for n in rebuilt}
    require(
        set(after_nodes) == set(old) | {x["id"] for k in ("registrations", "registered_activations") for x in doc["canonical_migration"][k]}
        and len(after_nodes) == 1075
        and "item_house_ale" not in after_nodes,
        ("Canonical node set drift", len(after_nodes)),
    )
    graph.nodes = [after_nodes[n["id"]] for n in rebuilt]

    deltas = {}
    for nid, node in after_nodes.items():
        d0 = int(old[nid]["degree"]) if nid in old else 0
        d1 = int(node["degree"])
        if d0 != d1 or (nid in old and old[nid]["roles"] != node["roles"]):
            deltas[nid] = {
                "degree_before": d0,
                "degree_after": d1,
                "delta": d1 - d0,
                "core_degree_before": int(old[nid]["core_degree"]) if nid in old else 0,
                "core_degree_after": int(node["core_degree"]),
                "roles_before": old[nid]["roles"] if nid in old else "",
                "roles_after": node["roles"],
            }

    expected_deltas = doc["canonical_migration"]["expected_registry_degree_changes"]
    require({k: v["delta"] for k, v in deltas.items()} == expected_deltas, (deltas, expected_deltas))
    require(int(after_nodes["monster_dragons"]["degree"]) == 6, deltas)

    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        if nid in after_nodes:
            r["degree"] = str(after_nodes[nid]["degree"])
            r["roles"] = after_nodes[nid]["roles"]
        require(int(r["degree"]) == int(after_nodes.get(nid, {}).get("degree", 0)), (nid, r["degree"]))
    reg_by_id = {e.values["id"]: e.values for e in registry.rows}
    require(len(registry.rows) == 1111 and reg_by_id["item_house_ale"]["degree"] == "0", len(registry.rows))
    return dict(sorted(deltas.items()))


SUPPORT = (18, 286, 655, 700, 701, 704, 712, 724, 757, 789, 805, 839, 977, 1092, 1099, 1100, 1101, 1102, 1105, 1106, 1107, 1175, 1176, 1182, 1184, 1189, 1190, 1212, 1213, 1217, 1218, 1240, 1241, 1263, 1264, 1272, 1273, 1286, 1287, 1297, 1299, 1339, 1340, 1343, 1345, 1364, 1365, 1369, 1371, 1385, 1386, 1408, 1409, 1447, 1448, 1480, 1481, 2475, 4513)
LOCATORS = {
    172: (1,), 184: (2,), 185: (3,), 186: (4,), 187: (55,), 188: (5,),
    189: (6,), 190: (7,), 191: (8,), 192: (9,), 193: (10,), 194: (11,),
    195: (12,), 196: (13,), 197: (14,), 198: (15,), 199: (16,), 200: (17,),
    201: (18,), 202: (19,), 203: (20,), 204: (21,), 205: (-4513,), 209: (56,),
    210: (57,), 211: (58,), 212: (22,), 213: (59,), 214: (-2475,), 218: (60,),
    219: (61,), 245: (-1092,), 246: (-724,), 247: (-712,), 253: (-1189,), 254: (-1190,),
    255: (-1272,), 256: (-1273,), 257: (-1297,), 258: (-1299,), 259: (-1369,), 260: (-1371,),
    261: (-1408,), 262: (-1409,), 263: (-1447,), 264: (-1448,), 266: (-1175,), 267: (-1176,),
    268: (-1182,), 269: (-1184,), 270: (-1240,), 271: (-1241,), 272: (-1339,), 273: (-1340,),
    274: (-1385,), 275: (-1386,), 276: (-1480,), 277: (-1481,), 279: (-1212,), 280: (-1213,),
    281: (-1217,), 282: (-1218,), 283: (-1263,), 284: (-1264,), 285: (-1286,), 286: (-1287,),
    287: (-1343,), 288: (-1345,), 289: (-1364,), 290: (-1365,), 321: (35,), 322: (-655,),
    324: (62,), 325: (36,), 326: (-757,), 327: (-757,), 328: (38,), 329: (63,),
    330: (64,), 331: (-704,), 336: (-789,), 344: (-1105,), 346: (66,), 347: (67,),
    348: (70,), 349: (-1106,), 350: (-1107,), 351: (-701,), 352: (71,), 355: (68,),
    356: (69,), 357: (72,), 358: (73,), 359: (74,), 366: (39,), 368: (40,),
    441: (-789,), 442: (65,), 443: (-789,), 453: (-789,), 458: (-839,), 461: (-1092,),
    465: (-18,), 483: (-977,), 485: (-805,), 490: (-286,), 491: (41,), 492: (42,),
    494: (43,), 495: (44,), 497: (23,), 532: (45,), 550: (24,), 606: (25,),
    629: (26,), 654: (27,), 663: (28,), 670: (29,), 693: (30,), 703: (31,),
    704: (32,), 727: (33,), 750: (34,), 774: (46,), 775: (47,), 776: (48,),
    778: (-1106,), 785: (49,), 786: (50,), 787: (51,), 788: (52,), 799: (53,),
    911: (54,), 949: (75,), 950: (76,), 1178: (-1099,), 1179: (-1100,), 1180: (-1101,),
    1181: (-1102,), 1182: (37,), 1184: (77,), 1185: (78,), 1188: (79,), 1194: (80,),
    1195: (81,), 1197: (82,),
}
CHECKS = {
    1: ('rule_real_time', 'FEEDS_INTO', 'item_torch', ''),
    2: ('ancestry_dwarf', 'FEEDS_INTO', 'lang_dwarvish', 'typical speaker'),
    3: ('ancestry_elf', 'FEEDS_INTO', 'lang_elvish', 'typical speaker'),
    4: ('monster_elf', 'FEEDS_INTO', 'lang_elvish', 'typical speaker'),
    5: ('monster_ogre', 'FEEDS_INTO', 'lang_giant', 'typical speaker'),
    6: ('monster_troll', 'FEEDS_INTO', 'lang_giant', 'typical speaker'),
    7: ('monster_bugbear', 'FEEDS_INTO', 'lang_goblin', 'typical speaker'),
    8: ('monster_goblin', 'FEEDS_INTO', 'lang_goblin', 'typical speaker'),
    9: ('monster_hobgoblin', 'FEEDS_INTO', 'lang_goblin', 'typical speaker'),
    10: ('ancestry_goblin', 'FEEDS_INTO', 'lang_goblin', 'typical speaker'),
    11: ('monster_merfolk', 'FEEDS_INTO', 'lang_merran', 'typical speaker'),
    12: ('monster_sahuagin', 'FEEDS_INTO', 'lang_merran', 'typical speaker'),
    13: ('monster_siren', 'FEEDS_INTO', 'lang_merran', 'typical speaker'),
    14: ('monster_orc', 'FEEDS_INTO', 'lang_orcish', 'typical speaker'),
    15: ('monster_lizardfolk', 'FEEDS_INTO', 'lang_reptilian', 'typical speaker'),
    16: ('monster_viperian', 'FEEDS_INTO', 'lang_reptilian', 'typical speaker'),
    17: ('monster_centaur', 'FEEDS_INTO', 'lang_sylvan', 'typical speaker'),
    18: ('monster_dryad', 'FEEDS_INTO', 'lang_sylvan', 'typical speaker'),
    19: ('monster_fairy', 'FEEDS_INTO', 'lang_sylvan', 'typical speaker'),
    20: ('monster_minotaur', 'FEEDS_INTO', 'lang_thanian', 'typical speaker'),
    21: ('monster_beastman', 'FEEDS_INTO', 'lang_thanian', 'typical speaker'),
    22: ('monster_dragons', 'FEEDS_INTO', 'lang_draconic', 'typical speaker'),
    23: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_something_happens', ''),
    24: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_rumors', ''),
    25: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_adventure_generator', ''),
    26: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_adventuring_site_name', ''),
    27: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_npc_age', ''),
    28: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_npc_wealth', ''),
    29: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_npc_qualities', ''),
    30: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_npc_occupation', ''),
    31: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_npc_names_by_ancestry', ''),
    32: ('sys_ancestry', 'FEEDS_INTO', 'tbl_npc_names_by_ancestry', ''),
    33: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_npc_names_by_syllable', ''),
    34: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_npc_name_identifier', ''),
    35: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_d6_decider', ''),
    36: ('class_wizard', 'EXCLUDES', 'rule_check', 'when reading magical runes'),
    37: ('mstat_monster_level', 'FEEDS_INTO', 'rule_treasure', 'when rolling monster loot'),
    38: ('rule_detecting', 'EXCLUDES', 'rule_check', 'when taking time to inspect'),
    39: ('rule_combat_round', 'ALTERNATIVE_TO', 'rule_crawling_round', ''),
    40: ('rule_crawling_round', 'CONSTRAINS', 'rule_action', ''),
    41: ('rule_the_gauntlet', 'CONSTRAINS', 'exp_level_zero', 'one at a time'),
    42: ('rule_death', 'TRIGGERS', 'rule_the_gauntlet', 'when the active character dies'),
    43: ('rule_the_gauntlet', 'MODIFIES', 'exp_level_zero', 'after losing the entire pool'),
    44: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_the_gauntlet', 'after total loss'),
    45: ('tbl_something_happens', 'EXCLUDES', 'rule_light_source', 'on mass extinction result'),
    46: ('rule_turn', 'FEEDS_INTO', 'mstat_monster_attacks', ''),
    47: ('mstat_monster_attacks', 'FEEDS_INTO', 'cbt_attack_roll', 'per monster attack'),
    48: ('mstat_monster_attacks', 'FEEDS_INTO', 'cbt_damage_roll', 'per damaging monster attack'),
    49: ('rule_damage', 'FEEDS_INTO', 'rule_designing_monsters', 'when selecting a role'),
    50: ('rule_hit_points', 'FEEDS_INTO', 'rule_designing_monsters', 'when selecting a role'),
    51: ('cbt_armor_class', 'FEEDS_INTO', 'rule_designing_monsters', 'when selecting a role'),
    52: ('cbt_attack_roll', 'FEEDS_INTO', 'rule_designing_monsters', 'when selecting a role'),
    53: ('ex_movement', 'FEEDS_INTO', 'rule_designing_monsters', 'when selecting modes and speed'),
    54: ('monster_drow', 'MODIFIES', 'rule_vision', 'in darkness'),
    55: ('monster_giants', 'FEEDS_INTO', 'lang_giant', 'typical speaker'),
    56: ('monster_angels', 'FEEDS_INTO', 'lang_celestial', 'typical speaker'),
    57: ('monster_demons', 'FEEDS_INTO', 'lang_diabolic', 'typical speaker'),
    58: ('monster_devils', 'FEEDS_INTO', 'lang_diabolic', 'typical speaker'),
    59: ('monster_elder_things', 'FEEDS_INTO', 'lang_primordial', 'typical speaker'),
    60: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_character_names', ''),
    61: ('sys_ancestry', 'FEEDS_INTO', 'tbl_character_names', ''),
    62: ('rule_training', 'EXCLUDES', 'rule_check', 'usually for trained tasks'),
    63: ('rule_social_encounters', 'EXCLUDES', 'rule_check', 'when speech or information suffices'),
    64: ('abil_charisma', 'FEEDS_INTO', 'rule_social_encounters', 'when a check is used'),
    65: ('rule_training', 'MODIFIES', 'rule_difficulty_class', 'when relevant creature skills affect difficulty'),
    66: ('rule_player_turn', 'TRIGGERS', 'rule_timers', 'personal effects'),
    67: ('rule_turn', 'FEEDS_INTO', 'rule_player_turn', ''),
    68: ('rule_gm_turn', 'TRIGGERS', 'rule_timers', 'remaining effects'),
    69: ('rule_turn', 'FEEDS_INTO', 'rule_gm_turn', ''),
    70: ('rule_timers', 'FEEDS_INTO', 'rule_spell_duration', ''),
    71: ('rule_player_turn', 'MODIFIES', 'ex_movement', 'around the action'),
    72: ('rule_gm_turn', 'TRIGGERS', 'rule_encounter', 'when needed'),
    73: ('rule_gm_turn', 'GATES', 'ex_movement', 'when relevant'),
    74: ('rule_gm_turn', 'GATES', 'rule_action', 'when relevant'),
    75: ('item_golem_materials', 'GATES', 'rule_making_golems', ''),
    76: ('rule_golem_rituals', 'GATES', 'rule_making_golems', ''),
    77: ('item_magic_item', 'FEEDS_INTO', 'rule_magic_item_values', 'weak or powerful and not priceless'),
    78: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_magic_item_values', 'on a priced sale'),
    79: ('rule_talents', 'CONSTRAINS', 'rule_magic_item_qualities', 'class talent equivalent'),
    80: ('rule_light_source', 'CONSTRAINS', 'rule_magic_item_qualities', 'avoid unbounded illumination'),
    81: ('rule_vision', 'CONSTRAINS', 'rule_magic_item_qualities', 'avoid unlimited dark sight'),
    82: ('rule_gear_capacity', 'CONSTRAINS', 'rule_magic_item_qualities', 'limit slot increases'),
}


def coverage(edges, links, inventory):
    findings, tests = [], []
    seen = set()
    context = {322, 458, 461, 465, 483}
    local = retrieval._CORE_SUPPORT_KEYS
    for pid, units in inventory["units"].items():
        for unit in units:
            n = int(unit["id"][2:])
            refs = []
            bases = []
            for k in (() if n in context else LOCATORS.get(n, ())):
                row = edges[5085+k if k>0 else -k-2]
                ref = aid(row)
                path = [ref]
                if n == 246:
                    path.insert(0, aid(edges[1092-2]))
                require(links[path[0]]["passage_id"] == pid or (path[0], pid) in local, (pid, k))
                refs.extend(path)
                bases.append(row["aspect"]+" "+row["condition"])
                key = (pid, tuple(path))
                if key not in seen:
                    tests.append(dict(id=unit["id"]+"-"+str(k), passage_id=pid,
                                      remove="rule_awarding_xp" if n==246 else row["source_id"],
                                      affected="rule_boons" if n==246 else row["target_id"], references=path))
                    seen.add(key)
            effect = {326:"Automatic discovery in a specific search applies to every character",
                      1182:"Monster level selects the treasure band"}.get(n, unit["effect"])
            entry = dict(source_ref=pid, effect=effect, analyst_finding_ids=[unit["id"]],
                         source_lines=unit["lines"])
            findings.append(entry)
            if n in context:
                entry.update(disposition="excluded", exclusion_reason="mention_only",
                             basis="Illustration or purpose only. External support tested separately: "+effect)
            elif refs:
                entry.update(disposition="represented", references=refs, basis=" and ".join(bases))
            else:
                reason, basis = "out_of_scope", "Local stat or narrative detail under sections 1 and 2.5."
                if unit["effect"] in ("Heading","Quotation","Reference or publication information","Narrative or local description","Table layout"):
                    reason, basis = "nonmechanical", "Layout, heading or descriptive text."
                elif not unit["effect"].startswith("printed"):
                    basis = "Local detail, no separate shared procedure under Q1–3: "+unit["effect"]
                entry.update(disposition="excluded", exclusion_reason=reason, basis=basis)
    scoped = {k for k,r in links.items() if r["passage_id"] in inventory["units"]}
    require({(t["references"][0], t["passage_id"]) for t in tests}
            == local | {(r,links[r]["passage_id"]) for r in scoped}, "Missing local support")
    return findings, tests


def validate_rows(changes):
    rows = [x["row"] for x in changes]
    require(len(rows)==82 and len(set(map(aid,rows)))==82, "Missing dependencies")
    require(all(aid(x["row"]) == x["assertion_id"] and x["row"]["book"] == x["target_passage_id"].split(":")[1]
                and x["row"]["status"] == ("optional" if x["row"]["page"]=="116" else "core") for x in changes), "Core identity drift")
    require(rows[44]["page"] == "119" and rows[44]["aspect"] == "light extinction", "Outcome page")
    require([i for i,r in enumerate(rows,1) if r["status"] == "optional"] == [41,42,43,44], "Gauntlet")
    for i, expected in CHECKS.items():
        row = rows[i-1]
        require((row["source_id"], row["edge_type"], row["target_id"], row["condition"]) == expected,
                f"Core dependency changed at row {i}")


def activation(doc, registry):
    spec = doc["canonical_migration"]
    acts = spec["registered_activations"]
    meta = {r.values["id"]:r.values for r in registry.rows}
    names = ['lang_elvish', 'lang_giant', 'lang_merran', 'lang_orcish', 'lang_reptilian', 'monster_centaur', 'monster_lizardfolk', 'monster_merfolk', 'monster_ogre', 'monster_viperian', 'tbl_adventure_generator', 'tbl_adventuring_site_name', 'tbl_npc_age', 'tbl_npc_name_identifier', 'tbl_npc_names_by_ancestry', 'tbl_npc_names_by_syllable', 'tbl_npc_occupation', 'tbl_npc_qualities', 'tbl_npc_wealth', 'tbl_rumors', 'tbl_something_happens']
    require([x["id"] for x in acts]==names, "Activation order")
    result = []
    for act in acts:
        nid = act["id"]
        cur = meta[nid]
        refs = [x["assertion_id"] for x in spec["additions"]
                if nid in (x["row"]["source_id"],x["row"]["target_id"])]
        require(dict(cur)=={k:act[k] for k in cur} and cur["degree"]=="0" and not cur["roles"]
                and cur["kind"] in ("lang","monster","tbl") and act["baseline_registry_degree"]==0
                and refs and act["edges_depending_on_it"]==refs, "Activation drift")
        result.append(dict({k:act[k] for k in ("id","label","kind","subtype","baseline_registry_degree","edges_depending_on_it")},
                           why_needed="Trace the direct dependencies of "+act["label"]+"."))
    return result


def verify_semantics_and_unrestricted_retrieval(supp, edges, links_list, evidence_records, all_passages):
    by_aid = {aid(row):row for row in edges}
    spec = supp["canonical_migration"]
    changes = spec["updates"]+spec["additions"]
    require(all(by_aid.get(r["assertion_id"]) == r["row"] for r in changes), "Patch drift")
    require(not any(r["previous_assertion_id"] in by_aid for r in spec["updates"]), "Retired assertion")
    validate_rows(changes)
    scope_refs = {r["assertion_id"] for r in links_list
                  if r.get("passage_id") in supp["mechanical_coverage"]["primary_passages"]}
    require(len(scope_refs)==82, "Missing abilities")
    scope_refs.update(aid(edges[line-2]) for line in SUPPORT)
    endpoints = sorted({by_aid[ref][k] for ref in scope_refs for k in ("source_id","target_id")})
    book_codes = ("SD", "CS1", "CS2", "CS3")
    combos = [combo for r in range(1, 5) for combo in itertools.combinations(book_codes, r)]
    require(len(set(combos)) == 15 and set(book_codes) == set(retrieval.BOOKS), len(combos))

    scoped_cache = {}
    queries = 0
    for nid in endpoints:
        incident_sd = {aid(e) for e in edges if e["book"] == "SD" and nid in (e["source_id"], e["target_id"])}
        for combo in combos:
            res = retrieval.scoped_node_evidence(edges, links_list, evidence_records, all_passages, nid, combo)
            queries += 1
            got = set(res["assertions"])
            scoped_cache[(nid, combo)] = got
            expected_pairs = {(ref,pid) for ref,pid in retrieval._CORE_SUPPORT_KEYS
                              if "SD" in combo and nid in (by_aid[ref]["source_id"],by_aid[ref]["target_id"])}
            require(expected_pairs <= {(item["assertion_id"],item["passage_id"]) for item in res["items"]},
                    "Missing secondary citation")
            for item in res["items"]:
                require(item["book"] in combo, (nid, combo, item))
            if "SD" in combo:
                require(incident_sd.issubset(got), (nid, combo, incident_sd - got))

    endpoint_checks = 0
    for combo in combos:
        for ref in scope_refs:
            e = by_aid[ref]
            for ep in (e["source_id"], e["target_id"]):
                got = scoped_cache[(ep, combo)]
                if e["book"] in combo:
                    require(ref in got, (combo, ref, ep))
                else:
                    require(ref not in got, (combo, ref, ep))
                endpoint_checks += 1

    require(endpoint_checks == 4230, endpoint_checks)
    return dict(affected_endpoints_verified=len(endpoints), book_combinations_verified=15,
                unrestricted_scoped_queries_passed=queries, endpoint_checks_verified=endpoint_checks)


def _verify_staged_importer(temp, graph, shared):
    import types
    rag_dir = str(ROOT / "local-rag")
    if rag_dir not in sys.path:
        sys.path.insert(0, rag_dir)
    injected = "ladybug" not in sys.modules
    try:
        import build_database as bd
    except ModuleNotFoundError as exc:
        if exc.name != "ladybug":
            raise
        sys.modules["ladybug"] = types.ModuleType("ladybug")
        import build_database as bd
    finally:
        if injected and "ladybug" in sys.modules and getattr(sys.modules["ladybug"], "__file__", None) is None:
            sys.modules.pop("ladybug", None)
    all_passages, links_list = [], []
    for code in retrieval.BOOKS:
        folder = temp / BOOKS / code.lower() / "jsonl"
        all_passages.extend(json.loads(l) for l in (folder / "passages.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
        links_list.extend(json.loads(l) for l in (folder / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
    reg = yaml.safe_load((ROOT / SD / "registries/books.yaml").read_bytes())
    books = [b for b in reg["books"] if b["citation_code"] in retrieval.BOOKS]
    plan_obj = bd.project(graph.to_graph_json()["nodes"], graph.edges, books, all_passages, links_list, shared, {})
    counts = {k: len(v) for k, v in plan_obj.rows.items()}
    citation_defects = sum(bool(row["citation_defect"]) for row in plan_obj.rows["Assertion"])
    semantic_warnings = sum(bool(row["semantic_warning"]) for row in plan_obj.rows["Assertion"])
    require(
        counts["Assertion"] == 5168
        and counts["CITATION"] == 5168
        and counts["Entity"] == 1075
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 325
        and citation_defects == 0
        and semantic_warnings == 0,
        (counts, citation_defects, semantic_warnings),
    )
    return dict(sorted(counts.items()), citation_defects=citation_defects, semantic_warnings=semantic_warnings)


def stage(graph, registry, release, ops, supp, norm_inv):
    """Project all 13 release files in an isolated temporary directory and verify every invariant."""
    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec

    with TemporaryDirectory(prefix="sd0168-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        for book in ("sd", "cs1", "cs2", "cs3"):
            shutil.copytree(ROOT / BOOKS / book, temp / BOOKS / book, symlinks=True)
        paths = CanonicalPaths(temp, "shadowdark")
        registry.save(paths.registry)
        graph.save(paths)
        require(digest(paths.edges.read_bytes()) == supp["canonical_migration"]["expected_edges_checksum"], "Projection drift")

        export = graph.to_graph_json()
        for key, name in (("nodes", "node-1.3"), ("edges", "edge")):
            schema = jsonschema.Draft202012Validator(
                json.loads((ROOT / f"schemas/shadowdark/graph/{name}.schema.json").read_bytes())
            )
            for rec in export[key]:
                schema.validate(rec)

        vocab = vocabulary.load_vocabulary(temp, "shadowdark")
        profile = yaml.safe_load((temp / SD / "profiles/roles.yaml").read_bytes())
        general = set(json.loads((temp / SD / "registries/general_rules.json").read_bytes()))
        res = invariants.check(
            graph.edges, graph.nodes, vocab.prefixes, general,
            list(graph.edges[0]), vocabulary=vocab,
        )
        invariants.check_derived_state(
            graph.edges, graph.nodes, profile.get("thresholds") or {}, res,
            tier2_enabled=bool(profile.get("tier2")),
        )
        require(res.ok, [f.as_dict() for f in res.findings[:5]])

        stats, links_by_aid, links_list, all_passages = {}, {}, [], []
        for code in retrieval.BOOKS:
            book = code.lower()
            folder = temp / BOOKS / book
            dest = folder / "jsonl"
            link_edges.link_book_edges(
                book, paths.edges, dest / "passages.jsonl",
                dest / "edge_passage_links.jsonl", dest / "edge_link_report.json",
                source_dir=folder / "packets/incoming",
            )
            rep = json.loads((dest / "edge_link_report.json").read_bytes())["summary"]
            stats[code] = rep
            require(
                rep["citation_defects"] == 0
                and rep["source_conflicts"] == 0
                and rep["semantic_warnings"] == 0
                and rep["unresolved_edges"] == 0
                and rep["multi_passage_shared_edges"] == 0
                and "exact_page_entity_match" not in rep["by_match_status"],
                (code, rep),
            )
            for line in (dest / "passages.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    all_passages.append(json.loads(line))
            for line in (dest / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    links_list.append(rec)
                    links_by_aid[rec["assertion_id"]] = rec

        require(stats["SD"]["total_edges"] == 3906 and stats["CS1"]["total_edges"] == 422 and stats["CS2"]["total_edges"] == 563 and stats["CS3"]["total_edges"] == 277 and len(links_list) == 5168, (stats["SD"], len(links_list)))
        retired = {u["ref"] for u in ops["updates"]}
        for old_aid, old_rec in prior_links.items():
            if old_aid in retired:
                continue
            require(links_by_aid.get(old_aid) == old_rec, ("Prior link drifted", old_aid))

        ev_path = temp / SD / "cross-book/assertion_evidence.jsonl"
        old_ev = [json.loads(l) for l in (ROOT / SD / "cross-book/assertion_evidence.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        with patch.object(retrieval, "ROOT", temp), patch.object(retrieval, "RULESET", temp / SD), patch.object(retrieval, "EVIDENCE", ev_path):
            ev_edges, shared = retrieval._snapshot(
                include_shared_duration=True,
                require_post_split=True,
                include_supplement_spell_lists=True,
            )
            require(ev_edges == graph.edges and len(shared) == 325, (len(ev_edges), len(shared)))
            pub_sha = shared[0]["snapshot_sha256"]
            require([dict(r, snapshot_sha256=pub_sha) for r in old_ev] == shared[:269], "Evidence changed beyond snapshot_sha256")
            ev_path.write_bytes(retrieval._serialize(shared).encode("utf-8"))
            verified_edges, verified_ev = retrieval.verified_snapshot()
            require(verified_edges == graph.edges and verified_ev == shared, "Staged retrieval snapshot check failed")

        sem_summary = verify_semantics_and_unrestricted_retrieval(supp, graph.edges, links_list, shared, all_passages)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        findings, removal_tests = coverage(graph.edges, links_by_aid, norm_inv)

        audit, ok = ma.scan(temp, "shadowdark", set(norm_inv["units"]))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(ok and not audit["citation_failures"] and audit["assertions"] == 5168, "Staged mechanical_audit failed")

        projected_hashes = {rel: digest((temp / rel).read_bytes()) for rel in sorted(release)}
        return projected_hashes, stats, audit, pub_sha, len(shared), sem_summary, importer_summary, findings, removal_tests


def csv_fields(ops):
    oi = ops["index"]
    oi_bytes = json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    csv_bytes = _rows_csv(ops["rows"]).encode("utf-8")
    return dict(
        edge_csv_checksum=digest(csv_bytes),
        operation_index=oi,
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        operation_index_checksum=digest(oi_bytes),
    )



def project():
    doc, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    validate_book_sources(sources, pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    ops = plan(doc, graph.edges, lookup)
    acts = activation(doc, registry)
    graph.edges = replay(graph.edges, ops)
    degrees = rebuild(graph, registry, doc)
    hashes, stats, audit, publication, ev_count, sem_summary, importer_summary, findings, removal_tests = stage(
        graph, registry, release, ops, doc, inv)
    for pid, units in inv["units"].items():
        for unit in units:
            for k in LOCATORS.get(int(unit["id"][2:]), ()):
                if k < 0:
                    continue
                change = doc["canonical_migration"]["additions"][k-1]
                require(change["source_line"] in unit["lines"] and change["target_passage_id"]==pid, unit)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    return dict(gup_id=GID,lineage_id=LINEAGE,revision=2,supersedes=PREVIOUS,authority=[KEY,SUPPLEMENT],
        decision_inputs=[dict(id=KEY,path=str(ORIGINAL),checksum=OLD_PIN),dict(id=SUPPLEMENT,path=str(DEC),checksum=PIN)], inputs=pins,baseline=str(BASE),
        registered_activations=acts, baseline_files=release,baseline_audit=snapshot,book_sources=sources,operations=ops,
        edge_csv_checksum=csv_fields(ops)["edge_csv_checksum"],affected_endpoints=degrees,
        projected_assertions=5168,preserved_assertions=5086, updates_count=0,ordinary_additions_count=54,
        pending_additions_count=28,removals_count=0,projected_nodes=1075,
        projected_registry_rows=1111,
        projected_evidence_records=ev_count,
        projected_files=hashes,
        projected_publication=publication,
        links=stats,
        semantics_and_unrestricted_retrieval=sem_summary,
        staged_importer_counts=importer_summary,
        candidate_review=audit,
        analyst_evidence=doc["mechanical_coverage"],
        scope_adjustment_note=REFINEMENT_NOTE,
        mechanical_coverage=findings,
        expected_removal_tests=removal_tests,
    )


def outputs(projection, tests):
    require(
        tests["ran"] and tests["passed"] and tests["tests"] > tests["skipped"]
        and not tests["errors"] and not tests["failures"],
        "Builder suite failed",
    )
    ops, pins = projection["operations"], projection["inputs"]
    validate_book_sources(projection["book_sources"], pins)
    evidence = json_bytes(projection)
    proj_ref = dict(path=str(PROJ), checksum=digest(evidence))
    env = dict(
        schema_version="1.0",
        ruleset_id="shadowdark",
        book_id="sd",
        source_id="sd-steward-intake",
        packet_id="cross-packet",
        constitution_version="1.12",
        revision=2,
        supersedes=PREVIOUS,
    )
    prov = dict(
        builder_tool=TOOL_NAME, review_id=REVIEW, review_path=str(REVIEW_PATH), review_checksum=pins[str(REVIEW_PATH)],
        builder_version=TOOL_VERSION,
        test_result=tests,
        decision_inputs=projection["decision_inputs"],
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=pins[str(BASE)],
        canonical_source=EDGE,
        canonical_checksum=pins[EDGE],
        canonical_rows_read=5086,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1095,
        book_sources=projection["book_sources"],
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=IDENTITY_REDIRECTS_PIN,
    )
    fields = csv_fields(ops)
    report = json_bytes(dict(
        **env,
        gup_id=GID,
        authority=[KEY,SUPPLEMENT],
        test_result=tests,
        findings=[],
        inputs=pins,
        input_provenance=prov,
        projection_evidence=proj_ref,
        projected_files=projection["projected_files"],
        projected_evidence_records=325,
        affected_endpoints=projection["affected_endpoints"],
        semantics_and_unrestricted_retrieval=projection["semantics_and_unrestricted_retrieval"],
        staged_importer_counts=projection["staged_importer_counts"],
        candidate_snapshot=projection["candidate_review"]["snapshot"],
        scope_adjustment_note=REFINEMENT_NOTE,
        validation_summary=dict(errors=0, warnings=0),
        **fields,
    ))
    gup = dict(
        **env,
        id=GID,
        artifact_kind="decision_migration",
        status="proposed",
        lineage_id=LINEAGE,
        authority=[KEY,SUPPLEMENT],
        provenance=prov,
        approval_ready=True,
        validation_report=str(REPORT),
        validation_report_checksum=digest(report),
        validation_summary=dict(errors=0, warnings=0),
        findings=[],
        unresolved_escalations=[],
        node_changes=dict(
            additions_proposed=ops["node_proposals"],
            activate_registered=projection["registered_activations"],
            relabels=[],
            replacements=[],
        ),
        scope_adjustment_note=REFINEMENT_NOTE,
        mechanical_coverage=projection["mechanical_coverage"],
        mechanical_coverage_evidence=proj_ref,
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason="Verify all 82 operations against DEC-2026-0168 and DEC-2026-0169 and reconcile independent blind findings.",
        ),
    )
    gup.update(fields)
    return [
        Output(ROOT / PROJ, evidence),
        Output(ROOT / CSV, _rows_csv(ops["rows"]).encode("utf-8")),
        Output(ROOT / REPORT, report),
        Output(ROOT / GUP, _dump(gup).encode("utf-8"), artifact_schemas(ROOT, "gup", "shadowdark")),
    ]


def verify_integrator_e2e(gup_bytes, csv_bytes, report_bytes, projection, *, override_csv_bytes=None, run_apply=True):
    """Run real adnd1e_integrator verify_bundle + bounded isolated activation replay on the 82 additions."""
    ops = projection["operations"]
    oi = ops["index"]
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    used_csv = csv_bytes if override_csv_bytes is None else override_csv_bytes

    with TemporaryDirectory(prefix="sd0168-e2e-") as td:
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        shutil.copytree(ROOT / "schemas", temp / "schemas")
        (temp / "build/snapshots").mkdir(parents=True)
        (temp / "build/reports").mkdir(parents=True)
        (temp / REPORT).write_bytes(report_bytes)

        gup_dir, rev_dir, app_dir = temp / ART / "gup", temp / ART / "reviews", temp / ART / "approved"
        for d in (gup_dir, rev_dir, app_dir):
            d.mkdir(parents=True)

        gpath = gup_dir / f"{GID}.yaml"
        gpath.write_bytes(gup_bytes)
        cpath = app_dir / f"APPROVED-{GID}-r01.edges.csv"
        cpath.write_bytes(used_csv)

        row_decisions = [dict(a,disposition="approved",basis="isolated migration test")
                         for a in oi["updates"] + oi["additions"] + oi["pending_additions"]]
        rev_id = f"REV-{GID}-r01"
        rdict = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.12", revision=1, supersedes=None,
            id=rev_id, status="approved", approval_ready=True,
            overall_disposition="approved", review_contract_version="1.3",
            reviewed_gup=dict(
                id=GID, path=str(gpath.relative_to(temp)), checksum=digest(gup_bytes),
                operation_index_checksum=yaml.safe_load(gup_bytes)["operation_index_checksum"],
            ),
            authority=[KEY,SUPPLEMENT],
            row_decisions=row_decisions,
            **_registration_review_stub(ops["node_proposals"]), registered_activations_verified=projection["registered_activations"],
            rejected_edges=[], architectural_escalations=[],
            handoff=dict(next_role="integrator", readiness="ready", blocking_ids=[], reason="temporary e2e test"),
        )
        rpath = rev_dir / f"{rev_id}.yaml"
        rpath.write_text(yaml.safe_dump(rdict, sort_keys=False), encoding="utf-8")
        rbytes = rpath.read_bytes()

        bid = f"APPROVED-{GID}-r01"
        manifest = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.12", revision=1, supersedes=None,
            id=bid, status="approved", lineage_id=LINEAGE, authority=[KEY,SUPPLEMENT],
            approves=dict(review_id=rev_id, review_checksum=digest(rbytes), gup_id=GID, gup_checksum=digest(gup_bytes)),
            components=[
                dict(kind="edges", path=str(cpath.relative_to(temp)), checksum=digest(used_csv)),
                dict(kind="validation", path=str(REPORT), checksum=digest(report_bytes)),
            ],
            edge_csv_checksum=digest(used_csv),
            operation_index=oi, operation_index_checksum=oi_sha,
            node_operations=dict(count=16), **_registration_review_stub(ops["node_proposals"]), registered_activations_verified=projection["registered_activations"],
            reviewer_checklist=dict(canonical_files_modified=False, registry_files_modified=False, source_files_modified=False),
        )
        mpath = app_dir / f"{bid}.yaml"
        mpath.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        bundle = Bundle(
            bundle_id=bid, book_id="sd", manifest_path=mpath, edges_path=cpath,
            review_id=rev_id, review_path=rpath, gup_id=GID, gur_id=None,
            packet_id="cross-packet", constitution_version="1.12", manifest=manifest, review=rdict,
        )
        verification = run_verify_bundle(bundle, temp)
        if not run_apply:
            return verification, None, {}
        require(not verification.blocking_failures and all(c.passed for c in verification.checks), "Verification failed")
        p = CanonicalPaths(temp, "shadowdark")
        doc = yaml.safe_load((ROOT / DEC).read_bytes())
        reg = Registry.load(p.registry)
        acts = activation(doc, reg)
        require(acts == rdict["registered_activations_verified"] == manifest["registered_activations_verified"]
                == yaml.safe_load(gup_bytes)["node_changes"]["activate_registered"], "Core activation drift")
        rows = list(csv.DictReader(io.StringIO(used_csv.decode())))
        require(rows == [r["row"] for r in doc["canonical_migration"]["additions"]], "Approved CSV drift")
        graph = CanonicalGraph.load(p)
        graph.edges = replay(graph.edges, dict(ops, rows=rows))
        rebuild(graph, reg, doc)
        reg.save(p.registry)
        graph.save(p)
        actual_hashes = {
            EDGE: digest(p.edges.read_bytes()),
            NODES: digest(p.nodes.read_bytes()),
            GRAPH_JSON: digest(p.graph_json.read_bytes()),
            REG: digest(p.registry.read_bytes()),
        }
        return verification, rows, actual_hashes



def verify_bundle_outputs(files, projection, tests):
    data = {f.path.relative_to(ROOT):f.content for f in files}
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    verdict, rows, actual_hashes = verify_integrator_e2e(data[GUP], data[CSV], data[REPORT], projection)
    require(
        all(c.passed for c in verdict.checks) and not verdict.blocking_failures,
        [(c.name, c.detail) for c in verdict.checks if not c.passed],
    )
    require(len(rows) == 82 and len(actual_hashes) == 4, "Incomplete activation replay")
    for rel, sha in actual_hashes.items():
        require(sha == projection["projected_files"][rel], ("Isolated activation replay hash mismatch", rel, sha, projection["projected_files"][rel]))
    for f in outputs(projection, tests):
        require(f.content == data[f.path.relative_to(ROOT)], f"Nondeterministic component {f.path}")


def finish(projection, tests, create=False):
    files = outputs(projection, tests)
    verify_bundle_outputs(files, projection, tests)
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    forbidden = [ROOT / GUP.with_suffix(s) for s in (".pending.csv", ".nodes.csv", ".blocked.csv")]
    if create:
        preflight_create_only([f.path for f in files] + forbidden, KEY)
        publish(ROOT, files, companions=forbidden, expected_inputs=projection["inputs"])
    require(not any(p.exists() for p in forbidden), "Unexpected companion component")
    for f in files:
        if create or f.path.exists():
            require(f.path.read_bytes() == f.content, f.path)
        print(f.path.relative_to(ROOT), digest(f.content))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    projection = project()
    if args.publish:
        from .cli import run_tests
        tests = run_tests(ROOT / "tooling/builder/tests")
    else:
        tests = json.loads((ROOT / REPORT).read_bytes())["test_result"]
    finish(projection, tests, args.publish)
