"""Build and replay the supplement residual migration under DEC-2026-0171, DEC-2026-0172 and DEC-2026-0173."""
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

KEY = "DEC-2026-0171"
SUPPLEMENT = "DEC-2026-0172"
ORIGINAL = SD / f"escalations/decisions/{KEY}.yaml"
FINAL = "DEC-2026-0173"
DEC = SD / f"escalations/decisions/{FINAL}.yaml"
AMENDMENT = SD / f"escalations/decisions/{SUPPLEMENT}.yaml"
PIN = "sha256:8b12ca1ccdae4613cd6350318ac93d9087bfed252d13306e70f4fb9ec4ab41e5"
AMENDMENT_PIN = "sha256:697959418af90c6c34cce1086a5d5c95aac47d6177b22957710484a6a745e405"
OLD_PIN = "sha256:3db498d3806c5ca2676f516aeceadf55baf799318e053615fbcc51df1866a580"
BASE = SD / "manifests/INT-20261226-015.json"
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
REFINEMENT_NOTE = "DEC-2026-0172 corrects the preserved Analyst inventory. Use the revised rows and local witnesses at the same lines."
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
        if path.endswith(("integrate.py", "test_november6_audit_regressions.py")):
            continue
        pins[path] = digest((ROOT / path).read_bytes())
    verify_constitution_1_12()
    for book, record in verify_historical_releases_1_12().items():
        pins[str(BOOKS / book / "jsonl/passages.jsonl")] = record["passages"]["checksum"]
    require(pins[str(ORIGINAL)] == OLD_PIN and pins[str(AMENDMENT)] == AMENDMENT_PIN and doc["authority"] == [KEY, SUPPLEMENT, FINAL], "Authority")
    review = yaml.safe_load((ROOT / REVIEW_PATH).read_bytes())
    require(review["id"] == REVIEW and review["overall_disposition"] == "revision_required"
            and not review["approval_ready"] and len(review["coverage_blockers"]) == 19, "Predecessor review")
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
    require(not spec["updates"] and len(spec["additions"]) == 624, "Patch shape")
    props = []
    for reg, (nid, label, kind, count, why) in zip(spec["registrations"], [
        ('rule_mossy_menhirs', 'Mossy Menhirs', 'rule', 1, 'Trace the local procedure for Mossy Menhirs.'),
        ('rule_troll_cave', 'Troll Cave', 'rule', 2, 'Trace the local procedure for Troll Cave.'),
        ('item_rot_ruin', 'Rot-Ruin', 'item', 2, 'Trace the local procedure for Rot-Ruin.'),
        ('rule_stone_circle', 'Stone Circle', 'rule', 3, 'Trace the local procedure for Stone Circle.'),
        ('rule_mushroom_grove', 'Mushroom Grove', 'rule', 2, 'Trace the local procedure for Mushroom Grove.'),
        ('item_emerald_blade', 'Emerald Blade', 'item', 2, 'Trace the local procedure for Emerald Blade.'),
        ('item_ynnith', 'Ynnith', 'item', 3, 'Trace the local procedure for Ynnith.'),
        ('rule_the_mud_pit', 'The Mud Pit', 'rule', 2, 'Trace the local procedure for The Mud Pit.'),
        ('item_wand_of_moonbeam', 'Wand of Moonbeam', 'item', 5, 'Trace the local procedure for Wand of Moonbeam.'),
        ('rule_greywall_priory', 'Greywall Priory', 'rule', 1, 'Trace the local procedure for Greywall Priory.'),
        ('rule_wolf_cave', 'Wolf Cave', 'rule', 5, 'Trace the local procedure for Wolf Cave.'),
        ('rule_corrupted_henge', 'Corrupted Henge', 'rule', 4, 'Trace the local procedure for Corrupted Henge.'),
        ('rule_bittermold_keep', 'Bittermold Keep', 'rule', 2, 'Trace the local procedure for Bittermold Keep.'),
        ('rule_order_of_battle', 'Order Of Battle', 'rule', 14, 'Trace the local procedure for Order Of Battle.'),
        ('rule_entry_hall', 'Entry Hall', 'rule', 4, 'Trace the local procedure for Entry Hall.'),
        ('rule_memorial_chamber', 'Memorial Chamber', 'rule', 9, 'Trace the local procedure for Memorial Chamber.'),
        ('rule_howler_camp', 'Howler Camp', 'rule', 7, 'Trace the local procedure for Howler Camp.'),
        ('rule_ashes_chamber', 'Ashes Chamber', 'rule', 1, 'Trace the local procedure for Ashes Chamber.'),
        ('rule_burrow_holes', 'Burrow Holes', 'rule', 3, 'Trace the local procedure for Burrow Holes.'),
        ('rule_north_skeleton_guards', 'North Skeleton Guards', 'rule', 4, 'Trace the local procedure for North Skeleton Guards.'),
        ('rule_south_skeleton_guards', 'South Skeleton Guards', 'rule', 1, 'Trace the local procedure for South Skeleton Guards.'),
        ('rule_meteorite_room', 'Meteorite Room', 'rule', 15, 'Trace the local procedure for Meteorite Room.'),
        ('rule_the_gold_catfish', 'The Gold Catfish', 'rule', 8, 'Trace the local procedure for The Gold Catfish.'),
        ('rule_steaming_stalagmites', 'Steaming Stalagmites', 'rule', 10, 'Trace the local procedure for Steaming Stalagmites.'),
        ('rule_time_flux_chamber', 'Time Flux Chamber', 'rule', 19, 'Trace the local procedure for Time Flux Chamber.'),
        ('rule_jellified_remains', 'Jellified Remains', 'rule', 14, 'Trace the local procedure for Jellified Remains.'),
        ('rule_howler_prisoners', 'Howler Prisoners', 'rule', 13, 'Trace the local procedure for Howler Prisoners.'),
        ('rule_gelatinous_cube_chamber', 'Gelatinous Cube Chamber', 'rule', 2, 'Trace the local procedure for Gelatinous Cube Chamber.'),
        ('item_gold_hummingbird_charm_necklace', 'Gold Hummingbird Charm Necklace', 'item', 4, 'Trace the local procedure for Gold Hummingbird Charm Necklace.'),
        ('rule_empty_prison_cell', 'Empty Prison Cell', 'rule', 1, 'Trace the local procedure for Empty Prison Cell.'),
        ('rule_mugdulblubs_hall', 'Mugdulblub’s Hall', 'rule', 3, 'Trace the local procedure for Mugdulblub’s Hall.'),
        ('rule_river_outflow', 'River Outflow', 'rule', 8, 'Trace the local procedure for River Outflow.'),
        ('rule_illusory_wall', 'Illusory Wall', 'rule', 6, 'Trace the local procedure for Illusory Wall.'),
        ('rule_contested_cave', 'Contested Cave', 'rule', 8, 'Trace the local procedure for Contested Cave.'),
        ('rule_bittermold_hovels', 'Bittermold Hovels', 'rule', 2, 'Trace the local procedure for Bittermold Hovels.'),
        ('rule_plogrina_bittermolds_cave', 'Plogrina Bittermold’s Cave', 'rule', 8, 'Trace the local procedure for Plogrina Bittermold’s Cave.'),
        ('rule_central_cavern', 'Central Cavern', 'rule', 6, 'Trace the local procedure for Central Cavern.'),
        ('rule_magical_rock', 'Magical Rock', 'rule', 1, 'Trace the local procedure for Magical Rock.'),
        ('rule_acid_quicksand', 'Acid Quicksand', 'rule', 6, 'Trace the local procedure for Acid Quicksand.'),
        ('rule_siruul_camp', 'Siruul Camp', 'rule', 1, 'Trace the local procedure for Siruul Camp.'),
        ('rule_worm_trench', 'Worm Trench', 'rule', 3, 'Trace the local procedure for Worm Trench.'),
        ('item_skinlasher', 'Skinlasher', 'item', 2, 'Trace the local procedure for Skinlasher.'),
        ('rule_hawk_bandits', 'Hawk Bandits', 'rule', 3, 'Trace the local procedure for Hawk Bandits.'),
        ('rule_manticore_nest', 'Manticore Nest', 'rule', 4, 'Trace the local procedure for Manticore Nest.'),
        ('rule_wadims_thieves', 'Wadim’s Thieves', 'rule', 3, 'Trace the local procedure for Wadim’s Thieves.'),
        ('rule_phoenix_nest', 'Phoenix Nest', 'rule', 1, 'Trace the local procedure for Phoenix Nest.'),
        ('rule_canyon_maze', 'Canyon Maze', 'rule', 8, 'Trace the local procedure for Canyon Maze.'),
        ('rule_ring_of_glass_men', 'Ring Of Glass Men', 'rule', 1, 'Trace the local procedure for Ring Of Glass Men.'),
        ('rule_magani_oasis', 'Magani Oasis', 'rule', 3, 'Trace the local procedure for Magani Oasis.'),
        ('item_sunscorch', 'Sunscorch', 'item', 5, 'Trace the local procedure for Sunscorch.'),
        ('rule_ras_godai_monastery', 'Ras-Godai Monastery', 'rule', 3, 'Trace the local procedure for Ras-Godai Monastery.'),
        ('item_omids_silver_ring', 'Omid’s Silver Ring', 'item', 3, 'Trace the local procedure for Omid’s Silver Ring.'),
        ('rule_vale_of_the_moon', 'Vale Of The Moon', 'rule', 5, 'Trace the local procedure for Vale Of The Moon.'),
        ('rule_west_gate_tower', 'West Gate Tower', 'rule', 1, 'Trace the local procedure for West Gate Tower.'),
        ('rule_east_gate_tower', 'East Gate Tower', 'rule', 5, 'Trace the local procedure for East Gate Tower.'),
        ('rule_west_tower', 'West Tower', 'rule', 1, 'Trace the local procedure for West Tower.'),
        ('rule_courtyard', 'Courtyard', 'rule', 6, 'Trace the local procedure for Courtyard.'),
        ('rule_mine_junction', 'Mine Junction', 'rule', 14, 'Trace the local procedure for Mine Junction.'),
        ('item_potion_of_fire_protection', 'Potion of Fire Protection', 'item', 2, 'Trace the local procedure for Potion of Fire Protection.'),
        ('rule_mess_hall', 'Mess Hall', 'rule', 11, 'Trace the local procedure for Mess Hall.'),
        ('rule_captains_quarters', 'Captain’s Quarters', 'rule', 11, 'Trace the local procedure for Captain’s Quarters.'),
        ('item_screamer', 'Screamer', 'item', 2, 'Trace the local procedure for Screamer.'),
        ('rule_maliks_quarters', 'Malik’s Quarters', 'rule', 10, 'Trace the local procedure for Malik’s Quarters.'),
        ('rule_hell_hound_kennels', 'Hell Hound Kennels', 'rule', 10, 'Trace the local procedure for Hell Hound Kennels.'),
        ('rule_silent_gallery', 'Silent Gallery', 'rule', 8, 'Trace the local procedure for Silent Gallery.'),
        ('rule_gaspars_quarters', 'Gaspar’s Quarters', 'rule', 4, 'Trace the local procedure for Gaspar’s Quarters.'),
        ('rule_prison', 'Prison', 'rule', 4, 'Trace the local procedure for Prison.'),
        ('rule_vault', 'Vault', 'rule', 5, 'Trace the local procedure for Vault.'),
        ('rule_naga_cave', 'Naga Cave', 'rule', 1, 'Trace the local procedure for Naga Cave.'),
        ('rule_northeast_tower', 'Northeast Tower', 'rule', 1, 'Trace the local procedure for Northeast Tower.'),
        ('rule_rear_gatehouse', 'Rear Gatehouse', 'rule', 8, 'Trace the local procedure for Rear Gatehouse.'),
        ('rule_empty_cell', 'Empty Cell', 'rule', 5, 'Trace the local procedure for Empty Cell.'),
        ('rule_southwest_tower', 'Southwest Tower', 'rule', 2, 'Trace the local procedure for Southwest Tower.'),
        ('rule_stables', 'Stables', 'rule', 2, 'Trace the local procedure for Stables.'),
        ('monster_malik', 'Malik', 'monster', 19, 'Trace the local procedure for Malik.'),
        ('rule_secret_summoning_lair', 'Secret Summoning Lair', 'rule', 3, 'Trace the local procedure for Secret Summoning Lair.'),
        ('rule_defaced_statues', 'Defaced Statues', 'rule', 1, 'Trace the local procedure for Defaced Statues.'),
        ('rule_iron_trees', 'Iron Trees', 'rule', 11, 'Trace the local procedure for Iron Trees.'),
        ('rule_duergar_camp', 'Duergar Camp', 'rule', 3, 'Trace the local procedure for Duergar Camp.'),
        ('rule_hidden_cave', 'Hidden Cave', 'rule', 1, 'Trace the local procedure for Hidden Cave.'),
        ('item_thorgol_the_anvil', 'Thorgol the Anvil', 'item', 3, 'Trace the local procedure for Thorgol the Anvil.'),
        ('rule_wortwick_monastery', 'Wortwick Monastery', 'rule', 1, 'Trace the local procedure for Wortwick Monastery.'),
        ('rule_grove_of_the_gods', 'Grove Of The Gods', 'rule', 2, 'Trace the local procedure for Grove Of The Gods.'),
        ('item_jelly_orb', 'Jelly Orb', 'item', 6, 'Trace the local procedure for Jelly Orb.'),
        ('item_jotunblad', 'Jotunblad', 'item', 6, 'Trace the local procedure for Jotunblad.'),
        ('rule_runestones', 'Runestones', 'rule', 3, 'Trace the local procedure for Runestones.'),
        ('rule_door_to_alfheim', 'Door To Alfheim', 'rule', 1, 'Trace the local procedure for Door To Alfheim.'),
        ('rule_hoard_of_the_sea_wolf_king', 'Hoard of the Sea Wolf King', 'rule', 11, 'Trace the local procedure for Hoard of the Sea Wolf King.'),
        ('rule_bandit_store_room', 'Bandit Store Room', 'rule', 3, 'Trace the local procedure for Bandit Store Room.'),
        ('rule_hall_of_deeds', 'Hall Of Deeds', 'rule', 3, 'Trace the local procedure for Hall Of Deeds.'),
        ('rule_hall_of_the_honored', 'Hall Of The Honored', 'rule', 7, 'Trace the local procedure for Hall Of The Honored.'),
        ('rule_stingbat_cave', 'Stingbat Cave', 'rule', 8, 'Trace the local procedure for Stingbat Cave.'),
        ('rule_troll_nest', 'Troll Nest', 'rule', 5, 'Trace the local procedure for Troll Nest.'),
        ('rule_crystal_mine', 'Crystal Mine', 'rule', 8, 'Trace the local procedure for Crystal Mine.'),
        ('rule_fungi_garden', 'Fungi Garden', 'rule', 17, 'Trace the local procedure for Fungi Garden.'),
        ('rule_nord_guards', 'Nord Guards', 'rule', 2, 'Trace the local procedure for Nord Guards.'),
        ('rule_sea_nymph_den', 'Sea Nymph Den', 'rule', 4, 'Trace the local procedure for Sea Nymph Den.'),
        ('rule_shrine_of_thor', 'Shrine Of Thor', 'rule', 4, 'Trace the local procedure for Shrine Of Thor.'),
        ('rule_flotsam_cave', 'Flotsam Cave', 'rule', 8, 'Trace the local procedure for Flotsam Cave.'),
        ('rule_decayed_docks', 'Decayed Docks', 'rule', 4, 'Trace the local procedure for Decayed Docks.'),
        ('rule_hall_of_feasting', 'Hall Of Feasting', 'rule', 6, 'Trace the local procedure for Hall Of Feasting.'),
        ('rule_longboat_hold', 'Longboat Hold', 'rule', 4, 'Trace the local procedure for Longboat Hold.'),
        ('rule_narrow_beach', 'Narrow Beach', 'rule', 6, 'Trace the local procedure for Narrow Beach.'),
        ('item_wand_of_wisdom', 'Wand of Wisdom', 'item', 4, 'Trace the local procedure for Wand of Wisdom.'),
        ('rule_hidden_hoard', 'Hidden Hoard', 'rule', 4, 'Trace the local procedure for Hidden Hoard.'),
        ('rule_sea_wolf_tomb', 'Sea Wolf Tomb', 'rule', 6, 'Trace the local procedure for Sea Wolf Tomb.'),
        ('rule_sacrifice_chamber', 'Sacrifice Chamber', 'rule', 2, 'Trace the local procedure for Sacrifice Chamber.'),
        ('rule_murals_of_the_gods', 'Murals Of The Gods', 'rule', 8, 'Trace the local procedure for Murals Of The Gods.'),
        ('rule_the_vile_well', 'The Vile Well', 'rule', 1, 'Trace the local procedure for The Vile Well.'),
        ('rule_spellcasting', 'Spellcasting', 'rule', 1, 'Trace the local procedure for Spellcasting.'),
        ('rule_resonant_cave', 'Resonant Cave', 'rule', 2, 'Trace the local procedure for Resonant Cave.'),
    ], strict=True):
        require(reg["id"] == nid and reg["kind"] == kind and reg["label"] == label, reg)
        refs = [aid(r) for r in ops["rows"] if nid in (r["source_id"],r["target_id"])]
        require(len(refs) == count and refs == reg["edges_depending_on_it"], reg)
        props.append(dict(proposed_id=nid, proposed_label=label, kind=kind, subtype="",
                          already_canonical=False, why_needed=why, edges_depending_on_it=refs))
    idx = ops["index"]
    ops["pending_additions"] = idx["pending_additions"] = ops["additions"][72:]
    ops["additions"] = idx["additions"] = ops["additions"][:72]
    require({r["ref"] for r in ops["pending_additions"]} ==
            {ref for x in props for ref in x["edges_depending_on_it"]}, "Dependent row partition")
    ops["node_proposals"] = props
    return ops


def replay(baseline, ops):
    parsed = read_operations({"operation_index": ops["index"], "node_operations": {"count": 111}},
        _registration_review_stub(ops["node_proposals"]), len(ops["rows"]))
    require(parsed.additions == list(range(1,73)) and parsed.pending_additions == list(range(73,625))
            and len(parsed.registrations) == 111, "Table partition")
    result = list(baseline)
    for change in parsed.updates:
        row = result[change.canonical_index]
        require(all(row[k] == d["canonical"] for k,d in change.changes.items()), change.ref)
        patch = dict(row, **{k:d["patch"] for k,d in change.changes.items()})
        require(patch == ops["rows"][change.csv_row-1], change.ref)
        result[change.canonical_index] = patch
    result.extend(ops["rows"][i-1] for i in parsed.added_rows)
    require(len(result) == len(set(map(aid,result))) == 5792, "Duplicate or missing row")
    return result


def rebuild(graph, registry, doc):
    """Register all new rule nodes, recompute degrees, and verify all expected degree deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    require(len(old) == 1075 and len(registry.rows) == 1111, (len(old), len(registry.rows)))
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
        and len(after_nodes) == 1191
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
    require(len(registry.rows) == 1222 and reg_by_id["item_house_ale"]["degree"] == "0", len(registry.rows))
    return dict(sorted(deltas.items()))


SUPPORT = ()
LOCATORS = {
    71: (1,), 98: (73,), 102: (74,), 103: (75,), 104: (76,), 105: (77,),
    116: (78,), 117: (79,), 118: (80,), 124: (81,), 125: (82,), 135: (83,),
    136: (84,), 138: (85,), 139: (86,), 140: (87,), 142: (88, 611), 143: (89,),
    144: (90,), 145: (91,), 146: (92,), 147: (93,), 149: (94,), 151: (95,),
    152: (96,), 153: (97,), 154: (98,), 155: (99,), 159: (100,), 160: (101,),
    161: (102,), 162: (103,), 164: (609,), 182: (2,), 194: (104,), 195: (105,),
    197: (106,), 198: (107,), 199: (108,), 200: (109,), 201: (110,), 202: (111,),
    203: (112,), 204: (113,), 205: (114,), 206: (115,), 207: (116,), 208: (117,),
    209: (118,), 210: (119,), 218: (120,), 219: (121,), 220: (122,), 221: (123,),
    227: (124,), 228: (125,), 229: (126,), 230: (127,), 231: (128,), 232: (129,),
    233: (130,), 234: (131,), 235: (132,), 243: (133,), 244: (134,), 245: (135,),
    246: (136,), 247: (137,), 248: (138,), 249: (139,), 254: (140,), 260: (141,),
    261: (142,), 262: (143,), 271: (144,), 272: (145,), 273: (146,), 276: (147,),
    279: (148,), 280: (149,), 281: (150,), 282: (151,), 283: (152,), 284: (153,),
    285: (154,), 286: (155,), 287: (156,), 288: (157,), 289: (158,), 290: (159,),
    291: (160,), 292: (161,), 294: (162,), 298: (163,), 299: (164,), 300: (165,),
    301: (166,), 302: (167,), 303: (168,), 304: (169,), 305: (170,), 309: (171,),
    310: (172,), 311: (173,), 312: (174,), 313: (175,), 314: (176,), 315: (177,),
    316: (178,), 317: (179,), 318: (180,), 325: (612, 613), 332: (181,), 333: (182,),
    334: (183,), 335: (184,), 336: (185,), 337: (186,), 339: (187,), 340: (188,),
    341: (189,), 342: (190,), 344: (191,), 345: (192,), 346: (193,), 347: (194,),
    348: (195,), 349: (196,), 350: (197,), 351: (198,), 356: (217,), 357: (218,),
    358: (219,), 359: (220,), 360: (221,), 361: (222,), 365: (223,), 368: (225,),
    369: (226,), 370: (227,), 371: (228,), 372: (229,), 373: (230,), 374: (199,),
    375: (200,), 376: (201,), 377: (202,), 378: (203,), 379: (204,), 380: (231,),
    381: (224,), 387: (205,), 388: (206,), 389: (207,), 390: (208,), 391: (209,),
    392: (210,), 393: (211,), 394: (212,), 395: (213,), 396: (214,), 397: (215,),
    398: (216,), 399: (232,), 407: (233,), 408: (234,), 409: (235,), 412: (236,),
    413: (237,), 414: (238,), 415: (239,), 416: (240,), 417: (241,), 418: (242,),
    419: (243,), 424: (244,), 425: (245,), 426: (246,), 427: (247,), 428: (248,),
    430: (254,), 439: (255,), 440: (256,), 448: (257,), 449: (258,), 450: (259,),
    451: (260,), 452: (261,), 453: (262,), 454: (263,), 455: (264,), 461: (265,),
    462: (266,), 463: (267,), 464: (271,), 465: (272,), 466: (273,), 471: (249,),
    472: (250,), 473: (251,), 474: (252,), 475: (253,), 476: (268,), 477: (269,),
    478: (270,), 488: (274,), 501: (275,), 502: (276,), 503: (277,), 504: (278,),
    505: (279,), 506: (280,), 586: (281,), 590: (282,), 591: (283,), 592: (284,),
    593: (285,), 594: (286,), 604: (287,), 605: (288,), 606: (289,), 610: (296,),
    617: (297,), 618: (298,), 619: (299,), 620: (300,), 621: (301,), 622: (302,),
    623: (303,), 624: (304,), 626: (305,), 628: (306,), 629: (307,), 630: (308,),
    631: (309,), 632: (310,), 633: (311,), 634: (312,), 635: (313,), 637: (314,),
    639: (315, 614), 641: (290, 615), 642: (291,), 643: (292,), 644: (316,), 645: (317,),
    646: (318,), 648: (293,), 649: (294,), 650: (295,), 654: (319,), 655: (320,),
    656: (321,), 657: (322,), 658: (323,), 745: (3,), 754: (4,), 755: (5,),
    756: (6,), 757: (7,), 758: (12,), 759: (13,), 760: (14,), 761: (15,),
    762: (16,), 763: (17,), 764: (18,), 765: (19,), 766: (20,), 767: (21,),
    768: (22,), 769: (23,), 770: (24,), 771: (25,), 772: (26,), 774: (27,),
    775: (28,), 776: (29,), 777: (30,), 778: (31,), 787: (324,), 792: (325,),
    793: (326,), 794: (327,), 795: (328,), 796: (329,), 799: (331,), 800: (332,),
    801: (333,), 802: (334,), 803: (339,), 804: (340,), 805: (341,), 806: (342,),
    809: (343,), 810: (344,), 811: (345,), 812: (346,), 813: (347,), 814: (348,),
    815: (349,), 816: (350,), 817: (351,), 818: (352,), 819: (353,), 822: (354,),
    823: (355,), 824: (356,), 825: (357,), 826: (358,), 827: (359,), 828: (360,),
    829: (361,), 830: (362,), 831: (363,), 832: (364,), 833: (365,), 834: (366,),
    840: (385,), 841: (386,), 842: (387,), 844: (388,), 849: (389,), 850: (390,),
    851: (391,), 852: (392,), 855: (395,), 861: (396, 616), 862: (397,), 863: (398,),
    864: (399,), 865: (400,), 866: (401,), 867: (402,), 871: (443,), 872: (461, 462),
    876: (403,), 877: (404,), 878: (405,), 879: (406,), 881: (393,), 887: (330,),
    892: (411,), 893: (412,), 896: (413,), 897: (414,), 904: (8,), 905: (9,),
    906: (10,), 907: (11,), 908: (32,), 909: (33,), 910: (34,), 911: (35,),
    912: (36,), 913: (37,), 914: (38,), 915: (39,), 916: (40,), 919: (367,),
    920: (368,), 921: (369,), 922: (370,), 923: (371,), 924: (372,), 926: (415,),
    927: (416,), 928: (417,), 930: (421,), 932: (422,), 933: (423,), 934: (424,),
    935: (425,), 936: (426,), 937: (427,), 938: (428,), 939: (429,), 940: (430,),
    941: (431,), 942: (432,), 943: (433,), 944: (434,), 945: (435,), 946: (436,),
    947: (437,), 948: (438,), 949: (439,), 950: (440,), 953: (441,), 954: (442,),
    955: (443,), 958: (41,), 963: (444,), 971: (394,), 974: (445,), 975: (446,),
    976: (447,), 977: (448,), 978: (449,), 979: (450,), 980: (451,), 981: (452,),
    982: (453,), 983: (454,), 984: (455,), 988: (456,), 989: (457,), 990: (458,),
    993: (459,), 994: (418,), 995: (419,), 996: (420,), 998: (373,), 999: (374,),
    1000: (375,), 1001: (376,), 1002: (377,), 1003: (378,), 1006: (407,), 1007: (408,),
    1008: (409,), 1009: (410,), 1010: (460,), 1014: (461, 443), 1015: (462,), 1016: (379,),
    1017: (380,), 1018: (381,), 1019: (382,), 1020: (383,), 1021: (384,), 1024: (335,),
    1025: (336,), 1026: (337,), 1027: (338,), 1028: (463,), 1029: (464,), 1030: (465,),
    1032: (617, 618, 619, 620, 621, 622, 623), 1039: (42,), 1043: (466,), 1044: (467,), 1045: (468,), 1046: (469,),
    1051: (43,), 1052: (44,), 1054: (49,), 1055: (53,), 1056: (54,), 1057: (55,),
    1058: (56,), 1059: (45,), 1060: (46,), 1061: (57,), 1062: (58,), 1066: (59,),
    1067: (60,), 1070: (50,), 1071: (61,), 1072: (51,), 1073: (62,), 1075: (47,),
    1076: (48,), 1077: (52,), 1176: (63,), 1202: (64,), 1203: (65,), 1204: (66,),
    1205: (67,), 1206: (68,), 1207: (69,), 1209: (70,), 1210: (71,), 1219: (470,),
    1243: (471,), 1244: (472,), 1248: (473,), 1249: (474,), 1250: (475,), 1262: (479,),
    1263: (480,), 1264: (481,), 1265: (482,), 1266: (483,), 1267: (484,), 1275: (485,),
    1276: (486,), 1277: (487,), 1279: (488,), 1293: (489,), 1294: (490,), 1303: (491,),
    1304: (492,), 1306: (493,), 1307: (494,), 1308: (495,), 1310: (496,), 1311: (497,),
    1312: (498,), 1315: (499,), 1323: (72,), 1333: (500,), 1334: (501,), 1335: (502,),
    1339: (503,), 1340: (504,), 1341: (505,), 1349: (509,), 1350: (510,), 1351: (511,),
    1352: (512,), 1353: (513,), 1354: (514,), 1355: (515,), 1356: (516,), 1359: (517,),
    1360: (518,), 1361: (519,), 1363: (520,), 1364: (521,), 1368: (522,), 1369: (523,),
    1370: (524,), 1371: (525,), 1372: (526,), 1373: (527,), 1374: (528,), 1375: (529,),
    1383: (530,), 1384: (531,), 1385: (532,), 1386: (533,), 1387: (534,), 1388: (535,),
    1389: (536,), 1390: (537,), 1391: (538,), 1392: (539,), 1393: (540,), 1394: (541,),
    1395: (542,), 1396: (543,), 1397: (544,), 1398: (545,), 1399: (546,), 1402: (547,),
    1403: (548,), 1418: (549,), 1419: (550,), 1420: (551,), 1421: (552,), 1423: (476,),
    1424: (477,), 1425: (478,), 1430: (553,), 1431: (554,), 1432: (555,), 1433: (556,),
    1436: (557,), 1437: (558,), 1438: (559,), 1439: (560,), 1440: (561, 624), 1441: (562,),
    1442: (563,), 1445: (566,), 1446: (567,), 1447: (568,), 1448: (569,), 1453: (570,),
    1454: (571,), 1455: (572,), 1456: (573,), 1457: (574,), 1458: (575,), 1464: (576,),
    1465: (577,), 1466: (578,), 1467: (579,), 1470: (580,), 1471: (581,), 1472: (582,),
    1473: (583,), 1474: (584,), 1475: (585,), 1478: (587, 610), 1479: (588,), 1480: (589,),
    1485: (564,), 1486: (565,), 1487: (590,), 1488: (591,), 1489: (506,), 1490: (507,),
    1491: (508,), 1495: (592,), 1496: (593,), 1497: (594,), 1498: (595,), 1499: (596,),
    1500: (597,), 1505: (586,), 1506: (598,), 1507: (599,), 1508: (610,), 1523: (600,),
    1526: (601,), 1527: (602,), 1528: (603,), 1529: (604,), 1530: (605,), 1531: (606,),
    1532: (607,), 1533: (608,), 1554: (499,), 1555: (503, 504, 505, 506, 507, 508), 1556: (587, 610), 1558: (503, 504, 505, 506, 507, 508),
}
CHECKS = {
    1: ('abil_patron', 'FEEDS_INTO', 'abil_patron_boon', 'when granting favor'),
    2: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_bittermold_keep_rumors', ''),
    3: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_burning_brothers_rumors', ''),
    4: ('rule_danger_level', 'FEEDS_INTO', 'rule_iron_fortress', 'risky patrol area'),
    5: ('rule_crawling_round', 'FEEDS_INTO', 'rule_iron_fortress', 'risky patrol area'),
    6: ('rule_iron_fortress', 'TRIGGERS', 'rule_encounter', 'risky patrol area'),
    7: ('rule_iron_fortress', 'TRIGGERS', 'tbl_iron_fortress_random_encounters', 'risky patrol area'),
    8: ('rule_danger_level', 'FEEDS_INTO', 'rule_mines', 'risky patrol area'),
    9: ('rule_crawling_round', 'FEEDS_INTO', 'rule_mines', 'risky patrol area'),
    10: ('rule_mines', 'TRIGGERS', 'rule_encounter', 'risky patrol area'),
    11: ('rule_mines', 'TRIGGERS', 'tbl_mines_random_encounters', 'risky patrol area'),
    12: ('abil_dexterity', 'FEEDS_INTO', 'rule_iron_fortress', 'avoid sentries outside walls'),
    13: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_iron_fortress', 'avoid sentries outside walls'),
    14: ('rule_iron_fortress', 'TRIGGERS', 'rule_check', 'avoid sentries outside walls'),
    15: ('abil_dexterity', 'FEEDS_INTO', 'rule_iron_fortress', 'avoid sentries inside walls'),
    16: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_iron_fortress', 'avoid sentries inside walls'),
    17: ('rule_iron_fortress', 'TRIGGERS', 'rule_check', 'avoid sentries inside walls'),
    18: ('rule_time_passes', 'FEEDS_INTO', 'rule_iron_fortress', 'avoid detection at guard change'),
    19: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_iron_fortress', 'avoid detection at guard change'),
    20: ('rule_round', 'FEEDS_INTO', 'rule_iron_fortress', 'avoid detection at guard change'),
    21: ('abil_dexterity', 'FEEDS_INTO', 'rule_iron_fortress', 'avoid detection at guard change'),
    22: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_iron_fortress', 'avoid detection at guard change'),
    23: ('rule_iron_fortress', 'TRIGGERS', 'rule_check', 'avoid detection at guard change'),
    24: ('rule_round', 'FEEDS_INTO', 'rule_iron_fortress', 'tower alarm'),
    25: ('rule_iron_fortress', 'TRIGGERS', 'cbt_ranged_attack', 'tower alarm'),
    26: ('rule_iron_fortress', 'TRIGGERS', 'rule_encounter', 'tower alarm'),
    27: ('rule_time_passes', 'FEEDS_INTO', 'rule_iron_fortress', 'alarm patrol'),
    28: ('rule_time_passes', 'FEEDS_INTO', 'rule_iron_fortress', 'after alarm'),
    29: ('rule_iron_fortress', 'MODIFIES', 'rule_encounter', 'after alarm'),
    30: ('rule_iron_fortress', 'MODIFIES', 'rule_check', 'after alarm'),
    31: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_iron_fortress', 'after alarm'),
    32: ('rule_round', 'FEEDS_INTO', 'rule_mines', 'duergar call'),
    33: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_mines', 'duergar call'),
    34: ('rule_mines', 'TRIGGERS', 'rule_encounter', 'duergar call'),
    35: ('rule_morale', 'FEEDS_INTO', 'rule_mines', 'broken morale'),
    36: ('rule_time_passes', 'FEEDS_INTO', 'rule_mines', 'no threat following alert'),
    37: ('abil_dexterity', 'FEEDS_INTO', 'rule_mines', 'avoid detection after incident'),
    38: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_mines', 'avoid detection after incident'),
    39: ('rule_mines', 'TRIGGERS', 'rule_check', 'avoid detection after incident'),
    40: ('rule_time_passes', 'FEEDS_INTO', 'rule_mines', 'avoid detection after incident'),
    41: ('rule_mining_tunnels', 'CONSTRAINS', 'rule_detecting', 'duergar noise in western tunnel'),
    42: ('rule_mining_tunnels', 'CONSTRAINS', 'rule_detecting', 'duergar noise in southern tunnel'),
    43: ('rule_difficulty_class', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Boaba'),
    44: ('tbl_salamander_npcs', 'TRIGGERS', 'rule_check', 'Boaba'),
    45: ('rule_difficulty_class', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Girassk'),
    46: ('tbl_salamander_npcs', 'TRIGGERS', 'rule_check', 'Girassk'),
    47: ('rule_difficulty_class', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Sinzik'),
    48: ('tbl_salamander_npcs', 'TRIGGERS', 'rule_check', 'Sinzik'),
    49: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Chazzik shove'),
    50: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Mordiz seeing blood'),
    51: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Nurgaz alone'),
    52: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Valkis first alarm'),
    53: ('rule_poison', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Dagask oil arrows'),
    54: ('rule_advantage', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Daoud'),
    55: ('weapon_spear', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Daoud'),
    56: ('tbl_salamander_npcs', 'MODIFIES', 'cbt_attack_roll', 'Daoud'),
    57: ('tbl_salamander_npcs', 'EXCLUDES', 'rule_damage', 'Gorgiz'),
    58: ('tbl_salamander_npcs', 'MODIFIES', 'rule_damage', 'Gorgiz'),
    59: ('rule_disadvantage', 'FEEDS_INTO', 'tbl_salamander_npcs', 'Kazim'),
    60: ('tbl_salamander_npcs', 'MODIFIES', 'cbt_ranged_attack', 'Kazim'),
    61: ('tbl_salamander_npcs', 'TRIGGERS', 'rule_conditions', 'Mordiz seeing blood'),
    62: ('tbl_salamander_npcs', 'TRIGGERS', 'rule_conditions', 'Nurgaz alone'),
    63: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_nord_names', ''),
    64: ('tbl_sea_wind', 'FEEDS_INTO', 'rule_boats', 'oars in any weather'),
    65: ('rule_boats', 'MODIFIES', 'ex_movement', 'oars in any weather'),
    66: ('rule_boats', 'CONSTRAINS', 'rule_overland_travel', 'during portage'),
    67: ('rule_boats', 'MODIFIES', 'ex_movement', 'during portage'),
    68: ('weapon_crossbow', 'FEEDS_INTO', 'rule_boats', 'armed boat'),
    69: ('rule_boats', 'MODIFIES', 'rule_damage', 'armed boat'),
    70: ('class_seer', 'FEEDS_INTO', 'rule_oaths', 'aloud before seer or peer'),
    71: ('sys_deity', 'FEEDS_INTO', 'rule_oaths', 'aloud before seer or peer'),
    72: ('rule_rolling_the_dice', 'FEEDS_INTO', 'tbl_sea_caves_rumors', ''),
    73: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_mossy_menhirs', 'new moon'),
    74: ('rule_troll_cave', 'EXCLUDES', 'rule_damage', 'Barbarog under the root oil effect'),
    75: ('monster_troll', 'FEEDS_INTO', 'rule_troll_cave', 'Barbarog under the root oil effect'),
    76: ('item_rot_ruin', 'CLASSIFIED_AS', 'item_weapon', ''),
    77: ('rule_time_passes', 'FEEDS_INTO', 'item_rot_ruin', 'metal contact'),
    78: ('rule_stone_circle', 'MODIFIES', 'rule_time_passes', ''),
    79: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_stone_circle', 'sacrificed favored wolf'),
    80: ('rule_stone_circle', 'TRIGGERS', 'tbl_kytheros_boons', 'sacrificed favored wolf'),
    81: ('rule_mushroom_grove', 'TRIGGERS', 'tbl_titania_boons', 'watching entire performance unseen for first reward'),
    82: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_mushroom_grove', 'watching entire performance unseen for first reward'),
    83: ('item_emerald_blade', 'CLASSIFIED_AS', 'item_weapon', ''),
    84: ('item_emerald_blade', 'MODIFIES', 'sys_language', 'wild animals'),
    85: ('item_ynnith', 'CLASSIFIED_AS', 'item_weapon', ''),
    86: ('rule_time_passes', 'FEEDS_INTO', 'item_ynnith', 'summoned owl'),
    87: ('rule_round', 'FEEDS_INTO', 'item_ynnith', 'summoned owl'),
    88: ('rule_time_passes', 'FEEDS_INTO', 'rule_the_mud_pit', 'unfed dragon'),
    89: ('rule_the_mud_pit', 'TRIGGERS', 'rule_encounter', 'unfed dragon'),
    90: ('item_wand_of_moonbeam', 'CLASSIFIED_AS', 'item_wand', ''),
    91: ('item_wand_of_moonbeam', 'FEEDS_INTO', 'spell_moonbeam', ''),
    92: ('rule_lycanthropy', 'FEEDS_INTO', 'item_wand_of_moonbeam', ''),
    93: ('rule_distance', 'FEEDS_INTO', 'item_wand_of_moonbeam', ''),
    94: ('rule_greywall_priory', 'GATES', 'class_knight_of_st_ydris', 'surviving the blood rite'),
    95: ('rule_wolf_cave', 'MODIFIES', 'mstat_monster_level', 'favored wolf'),
    96: ('rule_wolf_cave', 'MODIFIES', 'rule_damage', 'favored wolf'),
    97: ('monster_wolf', 'FEEDS_INTO', 'rule_wolf_cave', 'favored wolf'),
    98: ('rule_wolf_cave', 'TRIGGERS', 'tbl_almazzat_boons', 'first worthy flesh offering per donor'),
    99: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_wolf_cave', 'first worthy flesh offering per donor'),
    100: ('rule_corrupted_henge', 'MODIFIES', 'rule_spellcasting_check', ''),
    101: ('rule_distance', 'FEEDS_INTO', 'rule_corrupted_henge', ''),
    102: ('monster_dralech', 'FEEDS_INTO', 'rule_corrupted_henge', 'Taigolar scents prey'),
    103: ('rule_corrupted_henge', 'TRIGGERS', 'rule_encounter', 'Taigolar scents prey'),
    104: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_bittermold_keep', 'river entrance'),
    105: ('rule_bittermold_keep', 'TRIGGERS', 'monster_mutant_catfish', 'river entrance'),
    106: ('rule_round', 'FEEDS_INTO', 'rule_order_of_battle', 'audible Bittermold battle'),
    107: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_order_of_battle', 'audible Bittermold battle'),
    108: ('rule_order_of_battle', 'TRIGGERS', 'rule_encounter', 'audible Bittermold battle'),
    109: ('rule_round', 'FEEDS_INTO', 'rule_order_of_battle', 'Howler cry'),
    110: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_order_of_battle', 'Howler cry'),
    111: ('rule_order_of_battle', 'TRIGGERS', 'rule_encounter', 'Howler cry'),
    112: ('rule_danger_level', 'FEEDS_INTO', 'rule_order_of_battle', 'scheduled or loud disturbance'),
    113: ('rule_crawling_round', 'FEEDS_INTO', 'rule_order_of_battle', 'scheduled or loud disturbance'),
    114: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_order_of_battle', 'scheduled or loud disturbance'),
    115: ('rule_order_of_battle', 'TRIGGERS', 'rule_encounter', 'scheduled or loud disturbance'),
    116: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_order_of_battle', ''),
    117: ('item_torch', 'FEEDS_INTO', 'rule_order_of_battle', ''),
    118: ('rule_total_darkness', 'FEEDS_INTO', 'rule_order_of_battle', ''),
    119: ('rule_order_of_battle', 'CONSTRAINS', 'rule_encounter', 'shared keyed and roaming populations'),
    120: ('abil_constitution', 'FEEDS_INTO', 'rule_entry_hall', 'skin contact with seepage'),
    121: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_entry_hall', 'skin contact with seepage'),
    122: ('rule_entry_hall', 'TRIGGERS', 'rule_check', 'skin contact with seepage'),
    123: ('rule_entry_hall', 'TRIGGERS', 'rule_damage', 'skin contact with seepage'),
    124: ('rule_round', 'FEEDS_INTO', 'rule_memorial_chamber', 'stone removed'),
    125: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_memorial_chamber', 'stone removed'),
    126: ('rule_memorial_chamber', 'TRIGGERS', 'rule_encounter', 'stone removed'),
    127: ('abil_dexterity', 'FEEDS_INTO', 'rule_memorial_chamber', 'caught in quicksand'),
    128: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_memorial_chamber', 'caught in quicksand'),
    129: ('rule_memorial_chamber', 'TRIGGERS', 'rule_check', 'caught in quicksand'),
    130: ('rule_round', 'FEEDS_INTO', 'rule_memorial_chamber', 'caught in quicksand'),
    131: ('rule_memorial_chamber', 'TRIGGERS', 'rule_damage', 'caught in quicksand'),
    132: ('rule_traps', 'FEEDS_INTO', 'rule_memorial_chamber', 'caught in quicksand'),
    133: ('lang_diabolic', 'FEEDS_INTO', 'rule_howler_camp', 'complete reading'),
    134: ('rule_howler_camp', 'MODIFIES', 'abil_charisma', 'complete reading'),
    135: ('rule_howler_camp', 'TRIGGERS', 'monster_hexling', 'complete reading'),
    136: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_howler_camp', 'complete reading'),
    137: ('abil_strength', 'FEEDS_INTO', 'rule_howler_camp', 'force west door'),
    138: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_howler_camp', 'force west door'),
    139: ('rule_howler_camp', 'TRIGGERS', 'rule_check', 'force west door'),
    140: ('rule_ashes_chamber', 'TRIGGERS', 'monster_skeleton', 'pearl removed'),
    141: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_burrow_holes', 'reaching before ooze depletion'),
    142: ('rule_burrow_holes', 'TRIGGERS', 'monster_ichor_ooze', 'reaching before ooze depletion'),
    143: ('rule_burrow_holes', 'TRIGGERS', 'tbl_diabolical_treasure', 'reaching before ooze depletion'),
    144: ('rule_north_skeleton_guards', 'CONSTRAINS', 'rule_detecting', 'specific search or firing'),
    145: ('rule_north_skeleton_guards', 'TRIGGERS', 'rule_surprise', 'undetected slits'),
    146: ('rule_north_skeleton_guards', 'TRIGGERS', 'cbt_ranged_attack', 'non Bittermolds'),
    147: ('rule_north_skeleton_guards', 'FEEDS_INTO', 'rule_south_skeleton_guards', ''),
    148: ('abil_dexterity', 'FEEDS_INTO', 'rule_meteorite_room', 'pick lock'),
    149: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_meteorite_room', 'pick lock'),
    150: ('rule_meteorite_room', 'TRIGGERS', 'rule_check', 'pick lock'),
    151: ('abil_strength', 'FEEDS_INTO', 'rule_meteorite_room', 'force door'),
    152: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_meteorite_room', 'force door'),
    153: ('rule_meteorite_room', 'TRIGGERS', 'rule_check', 'force door'),
    154: ('lang_diabolic', 'FEEDS_INTO', 'rule_meteorite_room', ''),
    155: ('rule_meteorite_room', 'TRIGGERS', 'rule_traps', 'opening without the key'),
    156: ('abil_charisma', 'FEEDS_INTO', 'rule_meteorite_room', 'nearest victim until unconscious or exorcised'),
    157: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_meteorite_room', 'nearest victim until unconscious or exorcised'),
    158: ('rule_meteorite_room', 'TRIGGERS', 'rule_check', 'nearest victim until unconscious or exorcised'),
    159: ('rule_meteorite_room', 'TRIGGERS', 'rule_conditions', 'nearest victim until unconscious or exorcised'),
    160: ('rule_meteorite_room', 'TRIGGERS', 'cbt_attack_roll', 'nearest victim until unconscious or exorcised'),
    161: ('rule_knockout', 'FEEDS_INTO', 'rule_meteorite_room', 'nearest victim until unconscious or exorcised'),
    162: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_meteorite_room', 'each removed fragment'),
    163: ('rule_round', 'FEEDS_INTO', 'rule_the_gold_catfish', 'nonmetal objects in pool'),
    164: ('rule_the_gold_catfish', 'TRIGGERS', 'rule_damage', 'nonmetal objects in pool'),
    165: ('monster_mutant_catfish', 'FEEDS_INTO', 'rule_the_gold_catfish', 'gold variant'),
    166: ('rule_the_gold_catfish', 'MODIFIES', 'mstat_monster_level', 'gold variant'),
    167: ('rule_the_gold_catfish', 'MODIFIES', 'cbt_attack_roll', 'gold variant'),
    168: ('rule_the_gold_catfish', 'MODIFIES', 'rule_damage', 'gold variant'),
    169: ('lang_common', 'FEEDS_INTO', 'rule_the_gold_catfish', 'gold variant'),
    170: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_the_gold_catfish', 'gold variant'),
    171: ('rule_steaming_stalagmites', 'CONSTRAINS', 'rule_vision', ''),
    172: ('rule_distance', 'FEEDS_INTO', 'rule_steaming_stalagmites', ''),
    173: ('rule_steaming_stalagmites', 'MODIFIES', 'rule_check', ''),
    174: ('rule_steaming_stalagmites', 'MODIFIES', 'rule_hiding_and_sneaking', ''),
    175: ('rule_round', 'FEEDS_INTO', 'rule_steaming_stalagmites', 'steam gout'),
    176: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_steaming_stalagmites', 'steam gout'),
    177: ('abil_dexterity', 'FEEDS_INTO', 'rule_steaming_stalagmites', 'steam gout'),
    178: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_steaming_stalagmites', 'steam gout'),
    179: ('rule_steaming_stalagmites', 'TRIGGERS', 'rule_check', 'steam gout'),
    180: ('rule_steaming_stalagmites', 'TRIGGERS', 'rule_damage', 'steam gout'),
    181: ('abil_constitution', 'FEEDS_INTO', 'rule_time_flux_chamber', 'eating mushrooms'),
    182: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_time_flux_chamber', 'eating mushrooms'),
    183: ('rule_time_flux_chamber', 'TRIGGERS', 'rule_check', 'eating mushrooms'),
    184: ('rule_time_flux_chamber', 'TRIGGERS', 'rule_conditions', 'eating mushrooms'),
    185: ('rule_round', 'FEEDS_INTO', 'rule_time_flux_chamber', 'eating mushrooms'),
    186: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_time_flux_chamber', 'eating mushrooms'),
    187: ('rule_round', 'FEEDS_INTO', 'rule_time_flux_chamber', 'in mud'),
    188: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_time_flux_chamber', 'in mud'),
    189: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_time_flux_chamber', 'in mud'),
    190: ('rule_time_flux_chamber', 'MODIFIES', 'rule_time_passes', 'in mud'),
    191: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_time_flux_chamber', 'opening south door'),
    192: ('rule_round', 'FEEDS_INTO', 'rule_time_flux_chamber', 'opening south door'),
    193: ('abil_dexterity', 'FEEDS_INTO', 'rule_time_flux_chamber', 'pick south door'),
    194: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_time_flux_chamber', 'pick south door'),
    195: ('rule_time_flux_chamber', 'TRIGGERS', 'rule_check', 'pick south door'),
    196: ('abil_strength', 'FEEDS_INTO', 'rule_time_flux_chamber', 'force south door'),
    197: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_time_flux_chamber', 'force south door'),
    198: ('rule_time_flux_chamber', 'TRIGGERS', 'rule_check', 'force south door'),
    199: ('abil_dexterity', 'FEEDS_INTO', 'rule_jellified_remains', 'pick bars'),
    200: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_jellified_remains', 'pick bars'),
    201: ('rule_jellified_remains', 'TRIGGERS', 'rule_check', 'pick bars'),
    202: ('abil_strength', 'FEEDS_INTO', 'rule_jellified_remains', 'force bars'),
    203: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_jellified_remains', 'force bars'),
    204: ('rule_jellified_remains', 'TRIGGERS', 'rule_check', 'force bars'),
    205: ('abil_dexterity', 'FEEDS_INTO', 'rule_howler_prisoners', 'pick bars'),
    206: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_howler_prisoners', 'pick bars'),
    207: ('rule_howler_prisoners', 'TRIGGERS', 'rule_check', 'pick bars'),
    208: ('abil_strength', 'FEEDS_INTO', 'rule_howler_prisoners', 'force bars'),
    209: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_howler_prisoners', 'force bars'),
    210: ('rule_howler_prisoners', 'TRIGGERS', 'rule_check', 'force bars'),
    211: ('abil_dexterity', 'FEEDS_INTO', 'rule_howler_prisoners', 'pick manacles'),
    212: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_howler_prisoners', 'pick manacles'),
    213: ('rule_howler_prisoners', 'TRIGGERS', 'rule_check', 'pick manacles'),
    214: ('abil_strength', 'FEEDS_INTO', 'rule_howler_prisoners', 'force manacles'),
    215: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_howler_prisoners', 'force manacles'),
    216: ('rule_howler_prisoners', 'TRIGGERS', 'rule_check', 'force manacles'),
    217: ('rule_gelatinous_cube_chamber', 'CONSTRAINS', 'ex_movement', 'oversized cube'),
    218: ('rule_gelatinous_cube_chamber', 'EXCLUDES', 'rule_damage', 'statue'),
    219: ('rule_advantage', 'FEEDS_INTO', 'item_gold_hummingbird_charm_necklace', 'charm use'),
    220: ('rule_time_passes', 'FEEDS_INTO', 'item_gold_hummingbird_charm_necklace', 'charm use'),
    221: ('abil_dexterity', 'FEEDS_INTO', 'item_gold_hummingbird_charm_necklace', 'charm use'),
    222: ('item_gold_hummingbird_charm_necklace', 'MODIFIES', 'rule_check', 'charm use'),
    223: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_empty_prison_cell', 'nearby noise'),
    224: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_jellified_remains', 'nearby noise'),
    225: ('abil_dexterity', 'FEEDS_INTO', 'rule_jellified_remains', 'caught in quicksand'),
    226: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_jellified_remains', 'caught in quicksand'),
    227: ('rule_jellified_remains', 'TRIGGERS', 'rule_check', 'caught in quicksand'),
    228: ('rule_round', 'FEEDS_INTO', 'rule_jellified_remains', 'caught in quicksand'),
    229: ('rule_jellified_remains', 'TRIGGERS', 'rule_damage', 'caught in quicksand'),
    230: ('rule_traps', 'FEEDS_INTO', 'rule_jellified_remains', 'caught in quicksand'),
    231: ('sys_language', 'FEEDS_INTO', 'rule_jellified_remains', 'Jakku manifests'),
    232: ('rule_howler_prisoners', 'MODIFIES', 'rule_reaction_check', 'prisoners returned safely'),
    233: ('rule_mugdulblubs_hall', 'TRIGGERS', 'tbl_mugdulblub_boons', 'favored recipients'),
    234: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_mugdulblubs_hall', 'favored recipients'),
    235: ('rule_mugdulblubs_hall', 'EXCLUDES', 'abil_patron_boon', 'displeasure'),
    236: ('abil_dexterity', 'FEEDS_INTO', 'rule_river_outflow', 'grabbing objects'),
    237: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_river_outflow', 'grabbing objects'),
    238: ('rule_river_outflow', 'TRIGGERS', 'rule_check', 'grabbing objects'),
    239: ('rule_round', 'FEEDS_INTO', 'rule_river_outflow', 'grabbing objects'),
    240: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_river_outflow', 'grabbing objects'),
    241: ('rule_river_outflow', 'TRIGGERS', 'monster_mutant_catfish', 'grabbing objects'),
    242: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_river_outflow', 'outflow tunnel'),
    243: ('rule_river_outflow', 'TRIGGERS', 'monster_mutant_catfish', 'outflow tunnel'),
    244: ('abil_dexterity', 'FEEDS_INTO', 'rule_illusory_wall', 'moving quickly in river'),
    245: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_illusory_wall', 'moving quickly in river'),
    246: ('rule_illusory_wall', 'TRIGGERS', 'rule_check', 'moving quickly in river'),
    247: ('rule_distance', 'FEEDS_INTO', 'rule_illusory_wall', 'moving quickly in river'),
    248: ('rule_illusory_wall', 'MODIFIES', 'ex_movement', 'moving quickly in river'),
    249: ('abil_dexterity', 'FEEDS_INTO', 'rule_contested_cave', 'moving quickly in river'),
    250: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_contested_cave', 'moving quickly in river'),
    251: ('rule_contested_cave', 'TRIGGERS', 'rule_check', 'moving quickly in river'),
    252: ('rule_distance', 'FEEDS_INTO', 'rule_contested_cave', 'moving quickly in river'),
    253: ('rule_contested_cave', 'MODIFIES', 'ex_movement', 'moving quickly in river'),
    254: ('rule_illusory_wall', 'MODIFIES', 'rule_detecting', 'touch or reflection'),
    255: ('rule_time_flux_chamber', 'FEEDS_INTO', 'rule_bittermold_hovels', 'Bittermolds eating mushrooms'),
    256: ('rule_bittermold_hovels', 'EXCLUDES', 'rule_conditions', 'Bittermolds eating mushrooms'),
    257: ('abil_strength', 'FEEDS_INTO', 'rule_plogrina_bittermolds_cave', 'resist lodestone'),
    258: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_plogrina_bittermolds_cave', 'resist lodestone'),
    259: ('rule_plogrina_bittermolds_cave', 'TRIGGERS', 'rule_check', 'resist lodestone'),
    260: ('rule_distance', 'FEEDS_INTO', 'rule_plogrina_bittermolds_cave', 'resist lodestone'),
    261: ('rule_plogrina_bittermolds_cave', 'TRIGGERS', 'rule_conditions', 'resist lodestone'),
    262: ('abil_strength', 'FEEDS_INTO', 'rule_plogrina_bittermolds_cave', 'pull metal free'),
    263: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_plogrina_bittermolds_cave', 'pull metal free'),
    264: ('rule_plogrina_bittermolds_cave', 'TRIGGERS', 'rule_check', 'pull metal free'),
    265: ('rule_round', 'FEEDS_INTO', 'rule_central_cavern', 'in water'),
    266: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_central_cavern', 'in water'),
    267: ('rule_central_cavern', 'TRIGGERS', 'monster_mutant_catfish', 'in water'),
    268: ('rule_round', 'FEEDS_INTO', 'rule_contested_cave', 'noise'),
    269: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_contested_cave', 'noise'),
    270: ('rule_contested_cave', 'TRIGGERS', 'monster_mutant_catfish', 'noise'),
    271: ('abil_strength', 'FEEDS_INTO', 'rule_central_cavern', 'force north door'),
    272: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_central_cavern', 'force north door'),
    273: ('rule_central_cavern', 'TRIGGERS', 'rule_check', 'force north door'),
    274: ('rule_magical_rock', 'MODIFIES', 'abil_strength', 'standing on rock'),
    275: ('abil_dexterity', 'FEEDS_INTO', 'rule_acid_quicksand', 'marked trap squares'),
    276: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_acid_quicksand', 'marked trap squares'),
    277: ('rule_acid_quicksand', 'TRIGGERS', 'rule_check', 'marked trap squares'),
    278: ('rule_round', 'FEEDS_INTO', 'rule_acid_quicksand', 'marked trap squares'),
    279: ('rule_acid_quicksand', 'TRIGGERS', 'rule_damage', 'marked trap squares'),
    280: ('rule_traps', 'FEEDS_INTO', 'rule_acid_quicksand', 'marked trap squares'),
    281: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_siruul_camp', ''),
    282: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_worm_trench', ''),
    283: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_worm_trench', ''),
    284: ('rule_time_passes', 'FEEDS_INTO', 'rule_worm_trench', ''),
    285: ('item_skinlasher', 'CLASSIFIED_AS', 'item_weapon', ''),
    286: ('item_skinlasher', 'EXCLUDES', 'rule_poison', 'wielded'),
    287: ('rule_hex', 'FEEDS_INTO', 'rule_hawk_bandits', 'adjacent sand hex'),
    288: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_hawk_bandits', 'adjacent sand hex'),
    289: ('rule_hawk_bandits', 'TRIGGERS', 'monster_bandit', 'adjacent sand hex'),
    290: ('rule_hex', 'FEEDS_INTO', 'rule_manticore_nest', 'adjacent hex by day'),
    291: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_manticore_nest', 'adjacent hex by day'),
    292: ('rule_manticore_nest', 'TRIGGERS', 'monster_manticore', 'adjacent hex by day with suitable prey'),
    293: ('rule_hex', 'FEEDS_INTO', 'rule_wadims_thieves', 'adjacent hex'),
    294: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_wadims_thieves', 'adjacent hex'),
    295: ('rule_wadims_thieves', 'TRIGGERS', 'monster_thug', 'adjacent hex'),
    296: ('rule_time_passes', 'FEEDS_INTO', 'rule_phoenix_nest', 'solstice flight'),
    297: ('abil_intelligence', 'FEEDS_INTO', 'rule_canyon_maze', 'maze exit'),
    298: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_canyon_maze', 'maze exit'),
    299: ('rule_canyon_maze', 'TRIGGERS', 'rule_check', 'maze exit'),
    300: ('rule_navigation', 'FEEDS_INTO', 'rule_canyon_maze', 'maze exit'),
    301: ('rule_canyon_maze', 'CONSTRAINS', 'rule_hex', 'maze exit'),
    302: ('rule_time_passes', 'FEEDS_INTO', 'rule_canyon_maze', 'lost travelers'),
    303: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_canyon_maze', 'lost travelers'),
    304: ('rule_canyon_maze', 'TRIGGERS', 'monster_canyon_ape', 'lost travelers'),
    305: ('spell_restoration', 'GATES', 'rule_ring_of_glass_men', 'glass party'),
    306: ('rule_magani_oasis', 'TRIGGERS', 'monster_hippopotamus', 'water entry'),
    307: ('item_sunscorch', 'CLASSIFIED_AS', 'item_weapon', ''),
    308: ('rule_time_passes', 'FEEDS_INTO', 'item_sunscorch', 'viewing flash'),
    309: ('rule_round', 'FEEDS_INTO', 'item_sunscorch', 'viewing flash'),
    310: ('item_sunscorch', 'TRIGGERS', 'rule_conditions', 'viewing flash'),
    311: ('item_sunscorch', 'EXCLUDES', 'rule_vision', 'viewing flash'),
    312: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_magani_oasis', ''),
    313: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_magani_oasis', ''),
    314: ('rule_poison', 'FEEDS_INTO', 'rule_ras_godai_monastery', 'nuzule oil darts'),
    315: ('rule_time_passes', 'FEEDS_INTO', 'rule_ras_godai_monastery', 'lotus opens during planar transit'),
    316: ('item_omids_silver_ring', 'MODIFIES', 'abil_wisdom', 'worn'),
    317: ('rule_rolling_the_dice', 'FEEDS_INTO', 'item_omids_silver_ring', 'worn'),
    318: ('spell_restoration', 'GATES', 'item_omids_silver_ring', 'worn'),
    319: ('rule_vale_of_the_moon', 'MODIFIES', 'rule_time_passes', ''),
    320: ('rule_overland_travel', 'FEEDS_INTO', 'rule_vale_of_the_moon', ''),
    321: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_vale_of_the_moon', ''),
    322: ('rule_encounter', 'FEEDS_INTO', 'rule_vale_of_the_moon', ''),
    323: ('rule_vale_of_the_moon', 'TRIGGERS', 'monster_dunefiend', ''),
    324: ('rule_round', 'FEEDS_INTO', 'rule_west_gate_tower', ''),
    325: ('abil_dexterity', 'FEEDS_INTO', 'rule_east_gate_tower', 'lifting rock'),
    326: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_east_gate_tower', 'lifting rock'),
    327: ('rule_east_gate_tower', 'TRIGGERS', 'rule_check', 'lifting rock'),
    328: ('rule_east_gate_tower', 'TRIGGERS', 'rule_damage', 'lifting rock'),
    329: ('lang_dwarvish', 'GATES', 'rule_east_gate_tower', 'touch and speak'),
    330: ('lang_dwarvish', 'GATES', 'rule_west_tower', 'touch and speak'),
    331: ('rule_danger_level', 'FEEDS_INTO', 'rule_courtyard', 'deadly traffic'),
    332: ('rule_round', 'FEEDS_INTO', 'rule_courtyard', 'deadly traffic'),
    333: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_courtyard', 'deadly traffic'),
    334: ('rule_courtyard', 'TRIGGERS', 'rule_encounter', 'deadly traffic'),
    335: ('rule_danger_level', 'FEEDS_INTO', 'rule_mine_junction', 'deadly traffic'),
    336: ('rule_round', 'FEEDS_INTO', 'rule_mine_junction', 'deadly traffic'),
    337: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_mine_junction', 'deadly traffic'),
    338: ('rule_mine_junction', 'TRIGGERS', 'rule_encounter', 'deadly traffic'),
    339: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_courtyard', 'crossing bridge'),
    340: ('rule_courtyard', 'TRIGGERS', 'rule_invisibility', 'Rotid discovered'),
    341: ('item_potion_of_fire_protection', 'EXCLUDES', 'rule_damage', ''),
    342: ('rule_round', 'FEEDS_INTO', 'item_potion_of_fire_protection', ''),
    343: ('lang_common', 'FEEDS_INTO', 'rule_mess_hall', ''),
    344: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_mess_hall', 'pass during brawl'),
    345: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_mess_hall', 'pass during brawl'),
    346: ('rule_round', 'FEEDS_INTO', 'rule_mess_hall', 'pass during brawl'),
    347: ('abil_dexterity', 'FEEDS_INTO', 'rule_mess_hall', 'pass during brawl'),
    348: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_mess_hall', 'pass during brawl'),
    349: ('rule_mess_hall', 'TRIGGERS', 'rule_check', 'pass during brawl'),
    350: ('rule_mess_hall', 'MODIFIES', 'rule_hiding_and_sneaking', 'pass during brawl'),
    351: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_mess_hall', 'fire slugs'),
    352: ('rule_distance', 'FEEDS_INTO', 'rule_mess_hall', 'fire slugs'),
    353: ('rule_mess_hall', 'TRIGGERS', 'rule_damage', 'fire slugs'),
    354: ('rule_traps', 'FEEDS_INTO', 'rule_captains_quarters', 'break ring'),
    355: ('rule_captains_quarters', 'TRIGGERS', 'monster_elemental_fire_lesser', 'break ring'),
    356: ('rule_round', 'FEEDS_INTO', 'rule_captains_quarters', 'break ring'),
    357: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_captains_quarters', 'break ring'),
    358: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_captains_quarters', ''),
    359: ('item_screamer', 'CLASSIFIED_AS', 'item_weapon', ''),
    360: ('rule_thrown', 'FEEDS_INTO', 'item_screamer', 'when thrown'),
    361: ('abil_dexterity', 'FEEDS_INTO', 'rule_captains_quarters', 'pick chest'),
    362: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_captains_quarters', 'pick chest'),
    363: ('rule_captains_quarters', 'TRIGGERS', 'rule_check', 'pick chest'),
    364: ('abil_strength', 'FEEDS_INTO', 'rule_captains_quarters', 'force chest'),
    365: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_captains_quarters', 'force chest'),
    366: ('rule_captains_quarters', 'TRIGGERS', 'rule_check', 'force chest'),
    367: ('abil_dexterity', 'FEEDS_INTO', 'rule_maliks_quarters', 'pick lock'),
    368: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_maliks_quarters', 'pick lock'),
    369: ('rule_maliks_quarters', 'TRIGGERS', 'rule_check', 'pick lock'),
    370: ('abil_strength', 'FEEDS_INTO', 'rule_maliks_quarters', 'force lock'),
    371: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_maliks_quarters', 'force lock'),
    372: ('rule_maliks_quarters', 'TRIGGERS', 'rule_check', 'force lock'),
    373: ('abil_dexterity', 'FEEDS_INTO', 'rule_hell_hound_kennels', 'pick north door'),
    374: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_hell_hound_kennels', 'pick north door'),
    375: ('rule_hell_hound_kennels', 'TRIGGERS', 'rule_check', 'pick north door'),
    376: ('abil_strength', 'FEEDS_INTO', 'rule_hell_hound_kennels', 'force north door'),
    377: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_hell_hound_kennels', 'force north door'),
    378: ('rule_hell_hound_kennels', 'TRIGGERS', 'rule_check', 'force north door'),
    379: ('abil_dexterity', 'FEEDS_INTO', 'rule_silent_gallery', 'pick south door'),
    380: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_silent_gallery', 'pick south door'),
    381: ('rule_silent_gallery', 'TRIGGERS', 'rule_check', 'pick south door'),
    382: ('abil_strength', 'FEEDS_INTO', 'rule_silent_gallery', 'force south door'),
    383: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_silent_gallery', 'force south door'),
    384: ('rule_silent_gallery', 'TRIGGERS', 'rule_check', 'force south door'),
    385: ('abil_dexterity', 'FEEDS_INTO', 'rule_gaspars_quarters', 'evade honor guards'),
    386: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_gaspars_quarters', 'evade honor guards'),
    387: ('rule_gaspars_quarters', 'TRIGGERS', 'rule_check', 'evade honor guards'),
    388: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_gaspars_quarters', ''),
    389: ('abil_dexterity', 'FEEDS_INTO', 'rule_prison', 'pick cell lock'),
    390: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_prison', 'pick cell lock'),
    391: ('rule_prison', 'TRIGGERS', 'rule_check', 'pick cell lock'),
    392: ('rule_prison', 'TRIGGERS', 'tbl_duergar_npcs', ''),
    393: ('rule_vault', 'TRIGGERS', 'tbl_duergar_npcs', ''),
    394: ('rule_naga_cave', 'TRIGGERS', 'tbl_salamander_npcs', ''),
    395: ('rule_northeast_tower', 'EXCLUDES', 'rule_iron_fortress', 'cracked gong'),
    396: ('abil_strength', 'FEEDS_INTO', 'rule_rear_gatehouse', 'operate crank'),
    397: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_rear_gatehouse', 'operate crank'),
    398: ('rule_rear_gatehouse', 'TRIGGERS', 'rule_check', 'operate crank'),
    399: ('rule_round', 'FEEDS_INTO', 'rule_rear_gatehouse', 'operate crank'),
    400: ('abil_strength', 'FEEDS_INTO', 'rule_rear_gatehouse', 'bend bars'),
    401: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_rear_gatehouse', 'bend bars'),
    402: ('rule_rear_gatehouse', 'TRIGGERS', 'rule_check', 'bend bars'),
    403: ('abil_dexterity', 'FEEDS_INTO', 'rule_vault', 'pick lock'),
    404: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_vault', 'pick lock'),
    405: ('rule_vault', 'TRIGGERS', 'rule_check', 'pick lock'),
    406: ('rule_vault', 'EXCLUDES', 'rule_check', 'break door'),
    407: ('abil_dexterity', 'FEEDS_INTO', 'rule_empty_cell', 'pick lock'),
    408: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_empty_cell', 'pick lock'),
    409: ('rule_empty_cell', 'TRIGGERS', 'rule_check', 'pick lock'),
    410: ('rule_empty_cell', 'EXCLUDES', 'rule_check', 'break door'),
    411: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_southwest_tower', ''),
    412: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_southwest_tower', ''),
    413: ('alignment_chaotic', 'GATES', 'rule_stables', 'chaotic riders only'),
    414: ('rule_stables', 'CONSTRAINS', 'monster_nightmare', 'chaotic riders only'),
    415: ('abil_wisdom', 'FEEDS_INTO', 'rule_maliks_quarters', 'hounds hearing noises'),
    416: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_maliks_quarters', 'hounds hearing noises'),
    417: ('rule_maliks_quarters', 'TRIGGERS', 'rule_check', 'hounds hearing noises'),
    418: ('abil_wisdom', 'FEEDS_INTO', 'rule_hell_hound_kennels', 'hounds hearing noises'),
    419: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_hell_hound_kennels', 'hounds hearing noises'),
    420: ('rule_hell_hound_kennels', 'TRIGGERS', 'rule_check', 'hounds hearing noises'),
    421: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_maliks_quarters', ''),
    422: ('monster_efreeti', 'FEEDS_INTO', 'monster_malik', 'casting instead of attacks'),
    423: ('rule_monster_spellcasting', 'FEEDS_INTO', 'monster_malik', 'casting instead of attacks'),
    424: ('monster_malik', 'CONSTRAINS', 'mstat_monster_attacks', 'casting instead of attacks'),
    425: ('monster_malik', 'TRIGGERS', 'rule_spellcasting_check', 'casting instead of attacks'),
    426: ('rule_difficulty_class', 'FEEDS_INTO', 'monster_malik', 'cloak of flame'),
    427: ('monster_malik', 'MODIFIES', 'cbt_armor_class', 'cloak of flame'),
    428: ('rule_round', 'FEEDS_INTO', 'monster_malik', 'cloak of flame'),
    429: ('rule_difficulty_class', 'FEEDS_INTO', 'monster_malik', 'enslave'),
    430: ('rule_distance', 'FEEDS_INTO', 'monster_malik', 'enslave'),
    431: ('monster_malik', 'TRIGGERS', 'rule_conditions', 'enslave'),
    432: ('rule_time_passes', 'FEEDS_INTO', 'monster_malik', 'enslave'),
    433: ('rule_rolling_the_dice', 'FEEDS_INTO', 'monster_malik', 'enslave'),
    434: ('rule_difficulty_class', 'FEEDS_INTO', 'monster_malik', 'whitefire'),
    435: ('spell_fireball', 'FEEDS_INTO', 'monster_malik', 'whitefire'),
    436: ('monster_malik', 'MODIFIES', 'rule_damage', 'whitefire'),
    437: ('rule_difficulty_class', 'FEEDS_INTO', 'monster_malik', 'greater elemental'),
    438: ('spell_summon_extraplanar', 'FEEDS_INTO', 'monster_malik', 'greater elemental'),
    439: ('mstat_monster_level', 'FEEDS_INTO', 'monster_malik', 'greater elemental'),
    440: ('monster_malik', 'CONSTRAINS', 'monster_elementals', 'greater elemental'),
    441: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_secret_summoning_lair', ''),
    442: ('rule_secret_summoning_lair', 'MODIFIES', 'rule_spellcasting_check', 'summoning beings'),
    443: ('rule_secret_summoning_lair', 'GATES', 'monster_golem_iron', 'twin rubies'),
    444: ('lang_dwarvish', 'FEEDS_INTO', 'rule_defaced_statues', 'insert emerald'),
    445: ('rule_time_passes', 'FEEDS_INTO', 'rule_iron_trees', ''),
    446: ('rule_iron_trees', 'MODIFIES', 'rule_food_and_water', 'iron plums'),
    447: ('abil_constitution', 'FEEDS_INTO', 'rule_iron_trees', 'iron plums'),
    448: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_iron_trees', 'iron plums'),
    449: ('rule_iron_trees', 'TRIGGERS', 'rule_check', 'iron plums'),
    450: ('rule_iron_trees', 'TRIGGERS', 'rule_conditions', 'iron plums'),
    451: ('rule_time_passes', 'FEEDS_INTO', 'rule_iron_trees', 'iron plums'),
    452: ('rule_iron_trees', 'MODIFIES', 'rule_food_and_water', 'iron pears without hunger relief'),
    453: ('rule_iron_trees', 'MODIFIES', 'rule_hit_points', 'iron oranges'),
    454: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_iron_trees', 'iron oranges'),
    455: ('rule_time_passes', 'FEEDS_INTO', 'rule_iron_trees', 'iron oranges'),
    456: ('abil_dexterity', 'FEEDS_INTO', 'rule_duergar_camp', 'remove gear silently'),
    457: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_duergar_camp', 'remove gear silently'),
    458: ('rule_duergar_camp', 'TRIGGERS', 'rule_check', 'remove gear silently'),
    459: ('weapon_razor_chain', 'FEEDS_INTO', 'rule_hell_hound_kennels', 'Morgid'),
    460: ('lang_dwarvish', 'FEEDS_INTO', 'rule_empty_cell', ''),
    461: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_silent_gallery', 'Rashik finds ruby clue'),
    462: ('rule_time_passes', 'FEEDS_INTO', 'rule_silent_gallery', 'Rashik finds ruby clue'),
    463: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_mine_junction', 'forge noise'),
    464: ('rule_mine_junction', 'MODIFIES', 'rule_check', 'forge noise'),
    465: ('rule_mine_junction', 'MODIFIES', 'rule_hiding_and_sneaking', 'forge noise'),
    466: ('rule_hidden_cave', 'CONSTRAINS', 'ex_movement', 'iron rowboat'),
    467: ('item_thorgol_the_anvil', 'CLASSIFIED_AS', 'item_weapon', ''),
    468: ('cbt_attack_roll', 'FEEDS_INTO', 'item_thorgol_the_anvil', 'simultaneous strike on metal objects'),
    469: ('item_thorgol_the_anvil', 'TRIGGERS', 'monster_duergar', 'wielded'),
    470: ('rule_wortwick_monastery', 'EXCLUDES', 'rule_morale', 'knights and abbot defending monastery'),
    471: ('rule_time_passes', 'FEEDS_INTO', 'rule_grove_of_the_gods', 'quiet meditation'),
    472: ('rule_grove_of_the_gods', 'TRIGGERS', 'spell_augury', 'quiet meditation'),
    473: ('rule_time_passes', 'FEEDS_INTO', 'item_jelly_orb', 'bay performance'),
    474: ('item_jelly_orb', 'MODIFIES', 'rule_swimming', 'bay performance'),
    475: ('monster_sea_nymph', 'FEEDS_INTO', 'item_jelly_orb', 'bay performance'),
    476: ('rule_time_passes', 'FEEDS_INTO', 'item_jelly_orb', 'cave performance'),
    477: ('item_jelly_orb', 'MODIFIES', 'rule_swimming', 'cave performance'),
    478: ('monster_sea_nymph', 'FEEDS_INTO', 'item_jelly_orb', 'cave performance'),
    479: ('item_jotunblad', 'CLASSIFIED_AS', 'item_weapon', ''),
    480: ('ancestry_human', 'FEEDS_INTO', 'item_jotunblad', 'human victim killed'),
    481: ('rule_death', 'FEEDS_INTO', 'item_jotunblad', 'human victim killed'),
    482: ('rule_time_passes', 'FEEDS_INTO', 'item_jotunblad', 'human victim killed'),
    483: ('rule_rolling_the_dice', 'FEEDS_INTO', 'item_jotunblad', 'human victim killed'),
    484: ('item_jotunblad', 'TRIGGERS', 'monster_draugr', 'human victim killed'),
    485: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_runestones', 'each stone'),
    486: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_runestones', 'taking burial treasure'),
    487: ('rule_runestones', 'TRIGGERS', 'monster_valkyrie', 'taking burial treasure'),
    488: ('lang_elvish', 'FEEDS_INTO', 'rule_door_to_alfheim', ''),
    489: ('rule_the_gauntlet', 'FEEDS_INTO', 'rule_hoard_of_the_sea_wolf_king', ''),
    490: ('exp_level_zero', 'FEEDS_INTO', 'rule_hoard_of_the_sea_wolf_king', ''),
    491: ('rule_hoard_of_the_sea_wolf_king', 'CONSTRAINS', 'exp_level_zero', 'sea cave pool'),
    492: ('rule_death', 'FEEDS_INTO', 'rule_hoard_of_the_sea_wolf_king', 'sea cave pool'),
    493: ('rule_beginners_luck', 'FEEDS_INTO', 'rule_hoard_of_the_sea_wolf_king', 'zero level characters'),
    494: ('rule_hit_points', 'FEEDS_INTO', 'rule_hoard_of_the_sea_wolf_king', 'pool member out of hit points'),
    495: ('rule_hoard_of_the_sea_wolf_king', 'TRIGGERS', 'rule_death', 'pool member out of hit points'),
    496: ('rule_hoard_of_the_sea_wolf_king', 'EXCLUDES', 'exp_xp', 'gauntlet'),
    497: ('rule_treasure', 'FEEDS_INTO', 'rule_hoard_of_the_sea_wolf_king', 'surviving with respectable treasure'),
    498: ('rule_hoard_of_the_sea_wolf_king', 'GATES', 'exp_level_one', 'surviving with respectable treasure'),
    499: ('rule_boats', 'FEEDS_INTO', 'rule_hoard_of_the_sea_wolf_king', 'narrow boats'),
    500: ('rule_round', 'FEEDS_INTO', 'rule_bandit_store_room', 'per character'),
    501: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_bandit_store_room', ''),
    502: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_bandit_store_room', 'normal noise'),
    503: ('abil_strength', 'FEEDS_INTO', 'rule_hall_of_deeds', 'open barricaded door'),
    504: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_hall_of_deeds', 'open barricaded door'),
    505: ('rule_hall_of_deeds', 'TRIGGERS', 'rule_check', 'open barricaded door'),
    506: ('abil_strength', 'FEEDS_INTO', 'rule_hall_of_the_honored', 'open barricaded door'),
    507: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_hall_of_the_honored', 'open barricaded door'),
    508: ('rule_hall_of_the_honored', 'TRIGGERS', 'rule_check', 'open barricaded door'),
    509: ('rule_light_source', 'FEEDS_INTO', 'rule_stingbat_cave', ''),
    510: ('rule_total_darkness', 'FEEDS_INTO', 'rule_stingbat_cave', ''),
    511: ('rule_stingbat_cave', 'TRIGGERS', 'monster_stingbat', ''),
    512: ('abil_dexterity', 'FEEDS_INTO', 'rule_stingbat_cave', 'rapid movement on guano'),
    513: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_stingbat_cave', 'rapid movement on guano'),
    514: ('rule_stingbat_cave', 'TRIGGERS', 'rule_check', 'rapid movement on guano'),
    515: ('ex_movement', 'FEEDS_INTO', 'rule_stingbat_cave', 'rapid movement on guano'),
    516: ('rule_stingbat_cave', 'TRIGGERS', 'rule_conditions', 'rapid movement on guano'),
    517: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_troll_nest', 'visitors in area'),
    518: ('rule_round', 'FEEDS_INTO', 'rule_troll_nest', 'visitors in area'),
    519: ('rule_troll_nest', 'TRIGGERS', 'monster_troll', 'visitors in area'),
    520: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_troll_nest', 'until trash exhausted'),
    521: ('rule_round', 'FEEDS_INTO', 'rule_troll_nest', 'until trash exhausted'),
    522: ('abil_strength', 'FEEDS_INTO', 'rule_crystal_mine', 'extract crystal'),
    523: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_crystal_mine', 'extract crystal'),
    524: ('rule_crystal_mine', 'TRIGGERS', 'rule_check', 'extract crystal'),
    525: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_crystal_mine', 'collapse after extraction'),
    526: ('abil_dexterity', 'FEEDS_INTO', 'rule_crystal_mine', 'collapse after extraction'),
    527: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_crystal_mine', 'collapse after extraction'),
    528: ('rule_crystal_mine', 'TRIGGERS', 'rule_check', 'collapse after extraction'),
    529: ('rule_crystal_mine', 'TRIGGERS', 'rule_damage', 'collapse after extraction'),
    530: ('abil_constitution', 'FEEDS_INTO', 'rule_fungi_garden', 'human consuming Bindlesnap'),
    531: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_fungi_garden', 'human consuming Bindlesnap'),
    532: ('rule_fungi_garden', 'TRIGGERS', 'rule_check', 'human consuming Bindlesnap'),
    533: ('ancestry_human', 'FEEDS_INTO', 'rule_fungi_garden', 'human consuming Bindlesnap'),
    534: ('rule_fungi_garden', 'TRIGGERS', 'rule_poison', 'human consuming Bindlesnap'),
    535: ('rule_fungi_garden', 'TRIGGERS', 'rule_damage', 'human consuming Bindlesnap'),
    536: ('monster_dverg', 'FEEDS_INTO', 'rule_fungi_garden', 'Bindlesnap'),
    537: ('ancestry_dwarf', 'FEEDS_INTO', 'rule_fungi_garden', 'Bindlesnap'),
    538: ('rule_fungi_garden', 'MODIFIES', 'rule_detecting', 'Morgamotta in ears'),
    539: ('abil_wisdom', 'FEEDS_INTO', 'rule_fungi_garden', 'raw Gamstrung contact'),
    540: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_fungi_garden', 'raw Gamstrung contact'),
    541: ('rule_fungi_garden', 'TRIGGERS', 'rule_check', 'raw Gamstrung contact'),
    542: ('rule_fungi_garden', 'TRIGGERS', 'rule_conditions', 'raw Gamstrung contact'),
    543: ('rule_round', 'FEEDS_INTO', 'rule_fungi_garden', 'raw Gamstrung contact'),
    544: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_fungi_garden', 'raw Gamstrung contact'),
    545: ('rule_fungi_garden', 'CONSTRAINS', 'cbt_hand_use', 'raw Gamstrung contact'),
    546: ('rule_time_passes', 'FEEDS_INTO', 'rule_fungi_garden', 'Ungolar'),
    547: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_nord_guards', ''),
    548: ('rule_nord_guards', 'TRIGGERS', 'rule_check', ''),
    549: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_sea_nymph_den', ''),
    550: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_sea_nymph_den', ''),
    551: ('rule_round', 'FEEDS_INTO', 'rule_sea_nymph_den', ''),
    552: ('rule_sea_nymph_den', 'TRIGGERS', 'monster_sea_nymph', ''),
    553: ('abil_dexterity', 'FEEDS_INTO', 'rule_shrine_of_thor', 'removing cloak'),
    554: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_shrine_of_thor', 'removing cloak'),
    555: ('rule_shrine_of_thor', 'TRIGGERS', 'rule_check', 'removing cloak'),
    556: ('rule_shrine_of_thor', 'TRIGGERS', 'rule_damage', 'removing cloak'),
    557: ('abil_dexterity', 'FEEDS_INTO', 'rule_flotsam_cave', 'each touch'),
    558: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_flotsam_cave', 'each touch'),
    559: ('rule_flotsam_cave', 'TRIGGERS', 'rule_check', 'each touch'),
    560: ('rule_flotsam_cave', 'TRIGGERS', 'rule_damage', 'each touch'),
    561: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_flotsam_cave', 'each dig'),
    562: ('rule_flotsam_cave', 'MODIFIES', 'item_torch', 'damp torch'),
    563: ('rule_real_time', 'FEEDS_INTO', 'rule_flotsam_cave', 'damp torch'),
    564: ('rule_hall_of_the_honored', 'MODIFIES', 'item_torch', 'damp torch'),
    565: ('rule_real_time', 'FEEDS_INTO', 'rule_hall_of_the_honored', 'damp torch'),
    566: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_decayed_docks', 'non aquatic creatures in water'),
    567: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_decayed_docks', 'non aquatic creatures in water'),
    568: ('rule_round', 'FEEDS_INTO', 'rule_decayed_docks', 'non aquatic creatures in water'),
    569: ('rule_decayed_docks', 'TRIGGERS', 'monster_jellyfish', 'non aquatic creatures in water'),
    570: ('abil_wisdom', 'FEEDS_INTO', 'rule_hall_of_feasting', 'recognize illusion'),
    571: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_hall_of_feasting', 'recognize illusion'),
    572: ('rule_hall_of_feasting', 'TRIGGERS', 'rule_check', 'recognize illusion'),
    573: ('rule_hall_of_feasting', 'TRIGGERS', 'rule_conditions', 'eat illusion'),
    574: ('rule_time_passes', 'FEEDS_INTO', 'rule_hall_of_feasting', 'eat illusion'),
    575: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_hall_of_feasting', 'eat illusion'),
    576: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_longboat_hold', 'each theft'),
    577: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_longboat_hold', 'each theft'),
    578: ('rule_round', 'FEEDS_INTO', 'rule_longboat_hold', 'each theft'),
    579: ('rule_longboat_hold', 'TRIGGERS', 'monster_ghost', 'each theft'),
    580: ('monster_sea_nymph', 'FEEDS_INTO', 'rule_narrow_beach', 'Mireen at close approach'),
    581: ('monster_zombie', 'FEEDS_INTO', 'rule_narrow_beach', 'Mireen at close approach'),
    582: ('monster_zombie', 'FEEDS_INTO', 'rule_narrow_beach', 'Mireen at close approach'),
    583: ('rule_distance', 'FEEDS_INTO', 'rule_narrow_beach', 'Mireen at close approach'),
    584: ('rule_narrow_beach', 'TRIGGERS', 'cbt_attack_roll', 'Mireen at close approach'),
    585: ('rule_narrow_beach', 'EXCLUDES', 'cbt_attack_roll', 'seeing Ryleen'),
    586: ('item_wand_of_wisdom', 'CLASSIFIED_AS', 'item_wand', ''),
    587: ('rule_detecting', 'FEEDS_INTO', 'rule_hidden_hoard', 'hidden entrance'),
    588: ('lang_dwarvish', 'FEEDS_INTO', 'rule_hidden_hoard', 'close examination'),
    589: ('rule_detecting', 'FEEDS_INTO', 'rule_hidden_hoard', 'close examination'),
    590: ('rule_hall_of_the_honored', 'TRIGGERS', 'rule_damage', 'undead contact'),
    591: ('rule_time_passes', 'FEEDS_INTO', 'rule_hall_of_the_honored', 'after water is taken'),
    592: ('rule_sea_wolf_tomb', 'TRIGGERS', 'monster_skeleton', 'coins dislodged'),
    593: ('rule_sea_wolf_tomb', 'MODIFIES', 'cbt_armor_class', 'coins dislodged'),
    594: ('rule_sea_wolf_tomb', 'MODIFIES', 'rule_damage', 'coins dislodged'),
    595: ('weapon_greataxe', 'FEEDS_INTO', 'rule_sea_wolf_tomb', 'coins dislodged'),
    596: ('rule_sea_wolf_tomb', 'EXCLUDES', 'weapon_shortbow', 'coins dislodged'),
    597: ('rule_sea_wolf_tomb', 'EXCLUDES', 'monster_skeleton', 'coins returned'),
    598: ('class_seer', 'GATES', 'item_wand_of_wisdom', ''),
    599: ('item_wand_of_wisdom', 'FEEDS_INTO', 'spell_trance', ''),
    600: ('rule_sacrifice_chamber', 'GATES', 'rule_boons', 'living blood offering'),
    601: ('rule_sacrifice_chamber', 'FEEDS_INTO', 'rule_murals_of_the_gods', 'prayer once per character'),
    602: ('rule_murals_of_the_gods', 'TRIGGERS', 'rule_boons', 'prayer once per character'),
    603: ('rule_murals_of_the_gods', 'MODIFIES', 'abil_wisdom', 'Freya alternative'),
    604: ('rule_murals_of_the_gods', 'MODIFIES', 'abil_intelligence', 'Freya alternative'),
    605: ('rule_murals_of_the_gods', 'MODIFIES', 'abil_strength', 'Odin alternative'),
    606: ('rule_murals_of_the_gods', 'MODIFIES', 'abil_constitution', 'Odin alternative'),
    607: ('rule_murals_of_the_gods', 'MODIFIES', 'abil_dexterity', 'Loki alternative'),
    608: ('rule_murals_of_the_gods', 'MODIFIES', 'abil_charisma', 'Loki alternative'),
    609: ('rule_the_vile_well', 'TRIGGERS', 'rule_conditions', 'risk on entry'),
    610: ('item_wand_of_wisdom', 'GATES', 'rule_hidden_hoard', 'touch'),
    611: ('rule_spellcasting', 'GATES', 'item_wand_of_moonbeam', 'any spellcaster'),
    612: ('rule_light_source', 'FEEDS_INTO', 'rule_resonant_cave', 'bright light directly below'),
    613: ('rule_resonant_cave', 'TRIGGERS', 'monster_tar_bat', 'bright light directly below'),
    614: ('rule_ras_godai_monastery', 'TRIGGERS', 'spell_wish', 'petals open during planar transit'),
    615: ('rule_rolling_the_dice', 'FEEDS_INTO', 'rule_manticore_nest', 'suitable prey'),
    616: ('rule_round', 'FEEDS_INTO', 'rule_rear_gatehouse', 'operating crank'),
    617: ('ex_movement', 'FEEDS_INTO', 'rule_mine_junction', 'running down steep slope toward gallery'),
    618: ('abil_dexterity', 'FEEDS_INTO', 'rule_mine_junction', 'running down steep slope toward gallery'),
    619: ('rule_difficulty_class', 'FEEDS_INTO', 'rule_mine_junction', 'running down steep slope toward gallery'),
    620: ('rule_mine_junction', 'TRIGGERS', 'rule_check', 'running down steep slope toward gallery'),
    621: ('rule_mine_junction', 'TRIGGERS', 'rule_falling', 'failed downhill check'),
    622: ('rule_mine_junction', 'MODIFIES', 'ex_movement', 'severe downhill failure'),
    623: ('rule_mine_junction', 'TRIGGERS', 'rule_mines', 'severe downhill failure'),
    624: ('rule_flotsam_cave', 'TRIGGERS', 'monster_leech_giant', 'leech result while digging'),
}

def coverage(edges, links, inventory):
    findings, tests = [], []
    for pid, units in inventory["units"].items():
        for unit in units:
            n = int(unit["id"][2:])
            refs = []
            bases = []
            for k in LOCATORS.get(n, ()):
                row = edges[5167+k if k>0 else -k-2]
                ref = aid(row)
                require((ref,pid) in retrieval._SUPPLEMENT_KEYS or links[ref]["passage_id"] == pid, (pid,k))
                refs.append(ref)
                bases.append(row["aspect"]+" "+row["condition"])
                tests.append(dict(id=unit["id"]+"-"+str(k),passage_id=pid,remove=row["source_id"],
                                  affected=row["target_id"], references=[ref]))
            entry = dict(source_ref=pid, effect=unit["effect"], analyst_finding_ids=[unit["id"]],
                         source_lines=unit["lines"])
            findings.append(entry)
            if refs:
                entry.update(disposition="represented", references=refs, basis=" and ".join(bases))
            else:
                reason, basis = "out_of_scope", "Local stat or narrative detail under sections 1 and 2.5."
                if unit["effect"] in ("Heading","Quotation","Reference or publication information","Narrative or local description","Table layout"):
                    reason, basis = "nonmechanical", "Layout, heading or descriptive text."
                elif not unit["effect"].startswith("printed"):
                    basis = "Local detail, no separate shared procedure under Q1–3: "+unit["effect"]
                entry.update(disposition="excluded", exclusion_reason=reason, basis=basis)
    scoped = {k for k,r in links.items() if r["passage_id"] in inventory["units"]}
    require({t["references"][0] for t in tests} == scoped | {aid(edges[j-2]) for j in SUPPORT}, "Missing scoped dependency")
    require({(t["references"][0],t["passage_id"]) for t in tests} ==
            {(k,links[k]["passage_id"]) for k in scoped} | retrieval._SUPPLEMENT_KEYS, "Local witnesses missing")
    return findings, tests


def validate_rows(changes):
    rows = [x["row"] for x in changes]
    require(len(rows)==624 and len(set(map(aid,rows)))==624, "Missing dependencies")
    require(all(aid(x["row"]) == x["assertion_id"] and x["row"]["book"] == x["target_passage_id"].split(":")[1]
                and x["row"]["status"] == ("core" if x["row"]["book"]=="SD" else "optional") for x in changes), "supplement identity drift")
    for i, expected in CHECKS.items():
        row = rows[i-1]
        require((row["source_id"], row["edge_type"], row["target_id"], row["condition"]) == expected,
                f"supplement dependency changed at row {i}")


def activation(doc, registry):
    spec = doc["canonical_migration"]
    acts = spec["registered_activations"]
    meta = {r.values["id"]:r.values for r in registry.rows}
    names = ['monster_thug', 'tbl_bittermold_keep_rumors', 'tbl_burning_brothers_rumors', 'tbl_nord_names', 'tbl_sea_caves_rumors']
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
    require(len(scope_refs)==624, "Missing abilities")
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

    require(endpoint_checks == 18720, endpoint_checks)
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
        counts["Assertion"] == 5792
        and counts["CITATION"] == 5792
        and counts["Entity"] == 1191
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 339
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

    with TemporaryDirectory(prefix="sd0171-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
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

        require(stats["SD"]["total_edges"] == 3906 and stats["CS1"]["total_edges"] == 636 and stats["CS2"]["total_edges"] == 822 and stats["CS3"]["total_edges"] == 428 and len(links_list) == 5792, (stats["SD"], len(links_list)))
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
            require(ev_edges == graph.edges and len(shared) == 339, (len(ev_edges), len(shared)))
            pub_sha = shared[0]["snapshot_sha256"]
            require([dict(r, snapshot_sha256=pub_sha) for r in old_ev] == shared[:325], "Evidence changed beyond snapshot_sha256")
            ev_path.write_bytes(retrieval._serialize(shared).encode("utf-8"))
            verified_edges, verified_ev = retrieval.verified_snapshot()
            require(verified_edges == graph.edges and verified_ev == shared, "Staged retrieval snapshot check failed")

        sem_summary = verify_semantics_and_unrestricted_retrieval(supp, graph.edges, links_list, shared, all_passages)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        findings, removal_tests = coverage(graph.edges, links_by_aid, norm_inv)

        audit, ok = ma.scan(temp, "shadowdark", set(norm_inv["units"]))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(ok and not audit["citation_failures"] and audit["assertions"] == 5792, "Staged mechanical_audit failed")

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
                if (change["assertion_id"],pid) in retrieval._SUPPLEMENT_KEYS:
                    require(any(aid == change["assertion_id"] and source == pid and set(lines) & set(unit["lines"])
                                for _,aid,source,_,lines in retrieval._SUPPLEMENT_SUPPORT), unit)
                    continue
                require(change["source_line"] in unit["lines"] and change["target_passage_id"]==pid, unit)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    return dict(gup_id=GID,lineage_id=LINEAGE,revision=2,supersedes=PREVIOUS,authority=[KEY,SUPPLEMENT,FINAL],
        decision_inputs=[dict(id=KEY,path=str(ORIGINAL),checksum=OLD_PIN),dict(id=SUPPLEMENT,path=str(AMENDMENT),checksum=AMENDMENT_PIN),dict(id=FINAL,path=str(DEC),checksum=PIN)], inputs=pins,baseline=str(BASE),
        registered_activations=acts, baseline_files=release,baseline_audit=snapshot,book_sources=sources,operations=ops,
        edge_csv_checksum=csv_fields(ops)["edge_csv_checksum"],affected_endpoints=degrees,
        projected_assertions=5792,preserved_assertions=5168, updates_count=0,ordinary_additions_count=72,
        pending_additions_count=552,removals_count=0,projected_nodes=1191,
        projected_registry_rows=1222,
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
        canonical_rows_read=5168,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1111,
        book_sources=projection["book_sources"],
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=IDENTITY_REDIRECTS_PIN,
    )
    fields = csv_fields(ops)
    report = json_bytes(dict(
        **env,
        gup_id=GID,
        authority=[KEY,SUPPLEMENT,FINAL],
        test_result=tests,
        findings=[],
        inputs=pins,
        input_provenance=prov,
        projection_evidence=proj_ref,
        projected_files=projection["projected_files"],
        projected_evidence_records=339,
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
        authority=[KEY,SUPPLEMENT,FINAL],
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
            reason="Verify all 624 operations against DEC-2026-0171 and reconcile independent blind findings.",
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
    """Run real adnd1e_integrator verify_bundle + bounded isolated activation replay on the 624 additions."""
    ops = projection["operations"]
    oi = ops["index"]
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    used_csv = csv_bytes if override_csv_bytes is None else override_csv_bytes

    with TemporaryDirectory(prefix="sd0171-e2e-") as td:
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
            authority=[KEY,SUPPLEMENT,FINAL],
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
            id=bid, status="approved", lineage_id=LINEAGE, authority=[KEY,SUPPLEMENT,FINAL],
            approves=dict(review_id=rev_id, review_checksum=digest(rbytes), gup_id=GID, gup_checksum=digest(gup_bytes)),
            components=[
                dict(kind="edges", path=str(cpath.relative_to(temp)), checksum=digest(used_csv)),
                dict(kind="validation", path=str(REPORT), checksum=digest(report_bytes)),
            ],
            edge_csv_checksum=digest(used_csv),
            operation_index=oi, operation_index_checksum=oi_sha,
            node_operations=dict(count=111), **_registration_review_stub(ops["node_proposals"]), registered_activations_verified=projection["registered_activations"],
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
                == yaml.safe_load(gup_bytes)["node_changes"]["activate_registered"], "supplement activation drift")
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
    require(len(rows) == 624 and len(actual_hashes) == 4, "Incomplete activation replay")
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
