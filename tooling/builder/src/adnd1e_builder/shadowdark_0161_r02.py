"""Build and replay the CS1 migration under DEC-2026-0161 and DEC-2026-0162."""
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

KEY = "DEC-2026-0161"
SUPPLEMENT = "DEC-2026-0162"
ORIGINAL = SD / f"escalations/decisions/{KEY}.yaml"
DEC = SD / f"escalations/decisions/{SUPPLEMENT}.yaml"
PIN = "sha256:cb38525ec2298e71d2b738ae6fcf4368f6461479885c0ab9bd4777e7addfc015"
OLD_PIN = "sha256:b6a60e59e661ba746d9668306904e96a87f115bbf24fefdd2807e88ccf30826e"
BASE = SD / "manifests/INT-20261226-009.json"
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
    verify_constitution_1_12()
    for book, record in verify_historical_releases_1_12().items():
        pins[str(BOOKS / book / "jsonl/passages.jsonl")] = record["passages"]["checksum"]
    require(pins[str(ORIGINAL)] == OLD_PIN and doc["authority"] == [KEY, SUPPLEMENT], "Authority")
    review = yaml.safe_load((ROOT / REVIEW_PATH).read_bytes())
    require(review["id"] == REVIEW and review["overall_disposition"] == "revision_required"
            and review["required_builder_revision"]["id"] == GID, "Predecessor review")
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
    require(not spec["updates"] and len(spec["additions"]) == 171, "Patch shape")
    props = []
    for reg, (nid, label, kind, count, why) in zip(spec["registrations"], [
        ('rule_compass_rose_hall', 'Compass Rose Hall', 'rule', 5, 'Trace the local CS1 procedure for Compass Rose Hall.'),
        ('item_wrath_bolt', 'Wrath Bolt', 'item', 5, 'Trace the local CS1 procedure for Wrath Bolt.'),
        ('rule_ancient_fountains', 'Ancient Fountains', 'rule', 3, 'Trace the local CS1 procedure for Ancient Fountains.'),
        ('item_cloven_heart', 'Cloven Heart', 'item', 1, 'Trace the local CS1 procedure for Cloven Heart.'),
    ], strict=True):
        require(reg["id"] == nid and reg["kind"] == kind and reg["label"] == label, reg)
        refs = [aid(r) for r in ops["rows"] if nid in (r["source_id"],r["target_id"])]
        require(len(refs) == count and refs == reg["edges_depending_on_it"], reg)
        props.append(dict(proposed_id=nid, proposed_label=label, kind=kind, subtype="",
                          already_canonical=False, why_needed=why, edges_depending_on_it=refs))
    idx = ops["index"]
    ops["pending_additions"] = idx["pending_additions"] = ops["additions"][159:]
    ops["additions"] = idx["additions"] = ops["additions"][:159]
    require({r["ref"] for r in ops["pending_additions"]} ==
            {ref for x in props for ref in x["edges_depending_on_it"]}, "Dependent row partition")
    ops["node_proposals"] = props
    return ops


def replay(baseline, ops):
    parsed = read_operations({"operation_index": ops["index"], "node_operations": {"count": 4}},
        _registration_review_stub(ops["node_proposals"]), len(ops["rows"]))
    require(parsed.additions == list(range(1,160)) and parsed.pending_additions == list(range(160,172))
            and len(parsed.registrations) == 4, "Table partition")
    result = list(baseline)
    for change in parsed.updates:
        row = result[change.canonical_index]
        require(all(row[k] == d["canonical"] for k,d in change.changes.items()), change.ref)
        patch = dict(row, **{k:d["patch"] for k,d in change.changes.items()})
        require(patch == ops["rows"][change.csv_row-1], change.ref)
        result[change.canonical_index] = patch
    result.extend(ops["rows"][i-1] for i in parsed.added_rows)
    require(len(result) == len(set(map(aid,result))) == 3408, "Duplicate or missing row")
    return result


def rebuild(graph, registry, doc):
    """Register all new rule nodes, recompute degrees, and verify all expected degree deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    require(len(old) == 843 and len(registry.rows) == 1079, (len(old), len(registry.rows)))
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
        and len(after_nodes) == 855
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
    require(int(after_nodes["monster_dragons"]["degree"]) == 5, deltas)

    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        if nid in after_nodes:
            r["degree"] = str(after_nodes[nid]["degree"])
            r["roles"] = after_nodes[nid]["roles"]
        require(int(r["degree"]) == int(after_nodes.get(nid, {}).get("degree", 0)), (nid, r["degree"]))
    reg_by_id = {e.values["id"]: e.values for e in registry.rows}
    require(len(registry.rows) == 1083 and reg_by_id["item_house_ale"]["degree"] == "0", len(registry.rows))
    return dict(sorted(deltas.items()))


SUPPORT = (144,424,425,791,963,1000,1028,1029)
LOCATORS = {
    3: (1,), 4: (1,), 5: (-158,), 6: (-158,), 7: (-159,), 8: (-161,),
    9: (-160,), 10: (-25,), 11: (2,), 12: (-248,), 13: (-1858,), 14: (-1899,),
    15: (-1898, -1900, -1901), 16: (-10,), 17: (-10,), 18: (-10,), 19: (-10,), 20: (-10,),
    21: (-10,), 22: (-10,), 23: (-1044,), 24: (3,), 26: (-1581,), 27: (-1584,),
    28: (-1584,), 29: (-1583,), 30: (-1582,), 31: (-1580,), 32: (-1579,), 33: (-1585,),
    39: (-1901,), 40: (-1901,), 41: (-1901,), 42: (-1901,), 43: (-1901,), 44: (-1901,),
    45: (-1901,), 46: (-1901,), 47: (-1901,), 48: (-1901,), 51: (4,), 52: (4,),
    53: (-204,), 54: (-205,), 55: (-207,), 56: (-208,), 57: (-209,), 58: (-206,),
    59: (5,), 60: (-37,), 61: (-37,), 62: (6,), 63: (-36,), 64: (-210, -1469),
    65: (-1905,), 66: (-1904,), 67: (-1903,), 68: (-1902, -1904, -1905), 69: (-11,), 70: (-11,),
    71: (-11,), 72: (-11,), 73: (-11,), 74: (-11,), 75: (-11,), 79: (-1905,),
    80: (-1905,), 81: (-1905,), 82: (-1905,), 83: (-1905,), 84: (-1905,), 85: (-1905,),
    86: (-1905,), 87: (-1905,), 88: (-1905,), 89: (-1052,), 90: (7,), 91: (9,),
    93: (-1711,), 94: (8,), 95: (-1711,), 96: (-1711,), 97: (-1710,), 98: (-1712,),
    99: (10,), 100: (11,), 101: (-1906,), 102: (12,), 105: (-63,), 106: (13,),
    107: (14,), 109: (16,), 110: (15,), 111: (16,), 112: (17,), 113: (18,),
    114: (19,), 115: (20,), 116: (21,), 117: (22,), 118: (23, 24), 119: (25,),
    122: (-769, -1001), 123: (26,), 125: (27,), 126: (27,), 127: (27,), 128: (28,),
    129: (29,), 130: (34,), 131: (34,), 132: (35,), 133: (36,), 134: (37,),
    135: (37,), 136: (39,), 137: (30,), 138: (38,), 139: (40,), 140: (42,),
    141: (41,), 142: (43,), 143: (44,), 144: (45,), 145: (46,), 146: (47,),
    147: (49,), 148: (48,), 149: (50,), 150: (51,), 151: (51,), 152: (52,),
    153: (51,), 154: (53,), 155: (53,), 156: (53,), 157: (31,), 158: (32,),
    159: (54,), 160: (33,), 161: (-770, -1002), 162: (55,), 164: (56,), 165: (56,),
    166: (56,), 167: (57,), 168: (58,), 169: (63,), 170: (64,), 171: (64,),
    172: (65,), 173: (66,), 174: (66,), 175: (59,), 176: (67,), 177: (67, 68),
    178: (69,), 179: (70,), 180: (71,), 181: (72,), 182: (72,), 183: (73,),
    184: (74,), 185: (75,), 186: (76,), 187: (77,), 188: (60,), 189: (61,),
    190: (62,), 193: (-1168,), 194: (-1167,), 195: (79, 80), 196: (78,), 197: (81,),
    198: (82,), 199: (83, 84), 200: (85,), 201: (86,), 203: (-1186,), 204: (-1185,),
    205: (88,), 206: (87,), 208: (90,), 209: (89,), 210: (91,), 211: (91,),
    213: (-1226,), 214: (-1225,), 215: (93,), 216: (92,), 217: (94,), 218: (95,),
    219: (96,), 221: (-1254,), 222: (-1253,), 223: (98,), 224: (97,), 225: (157,),
    226: (99,), 227: (100,), 230: (-1260,), 231: (-1259,), 232: (102, -1820), 233: (101,),
    234: (103,), 235: (103,), 237: (-1323,), 238: (-1322,), 239: (105,), 240: (104,),
    241: (158, 104), 242: (106,), 243: (105,), 244: (107,), 245: (110,), 246: (109,),
    247: (108,), 248: (111,), 250: (-1342,), 251: (-1341,), 252: (113, -1824), 253: (112,),
    254: (115,), 256: (114,), 257: (-1831,), 258: (115,), 259: (115,), 262: (-1348,),
    263: (-1347,), 264: (117, 118), 265: (116,), 266: (120,), 267: (120,), 268: (119,),
    269: (120,), 271: (-1435,), 272: (-1434,), 273: (122, -1827), 274: (121,), 275: (159,),
    276: (123,), 277: (125,), 278: (124,), 279: (126,), 281: (-1444,), 282: (-1443,),
    283: (128,), 284: (127,), 286: (129,), 287: (130,), 288: (130,), 298: (131,),
    299: (132,), 300: (132,), 310: (133,), 311: (134,), 312: (135,), 313: (136,),
    323: (137,), 324: (138, 139), 334: (140,), 335: (141,), 336: (141,), 337: (142,),
    338: (143,), 339: (145,), 340: (144,), 341: (146,), 351: (147,), 352: (148,),
    353: (148,), 354: (149,), 365: (150,), 366: (150,), 367: (151,), 373: (161, 163),
    374: (162,), 375: (160,), 376: (164,), 378: (165,), 379: (168,), 380: (166,),
    381: (167,), 386: (169,), 387: (169,), 388: (170,), 389: (171,), 390: (171,),
    391: (171,), 392: (171,), 393: (171,), 394: (171,), 399: (154,), 400: (152,),
    401: (153,), 402: (155,), 403: (-1814,), 404: (156,),
}
CONTEXT = {
    17: [[-10, -791]],
    18: [[-10, -791, -1000]],
    19: [[-10, -963]],
    20: [[-10, -963]],
    21: [[-10, -1028]],
    22: [[-10, -1028, -769]],
    70: [[-11, -791]],
    71: [[-11, -791, -1000]],
    72: [[-11, -963]],
    73: [[-11, -963]],
    74: [[-11, -1028]],
    75: [[-11, -1028, -769], [-11, -1028, -770]],
    374: [[162, -424], [162, -425]],
}


def coverage(edges, links, inventory):
    findings, tests = [], []
    for pid, units in inventory["units"].items():
        for unit in units:
            n = int(unit["id"][2:])
            refs = []
            bases = []
            for k in LOCATORS.get(n, ()):
                row = edges[3236+k if k>0 else -k-2]
                ref = aid(row)
                require(links[ref]["passage_id"] == pid, (pid,k))
                refs.append(ref)
                bases.append(row["aspect"]+" "+row["condition"])
                tests.append(dict(id=unit["id"]+"-"+str(k),passage_id=pid,remove=row["source_id"],
                                  affected=row["target_id"], references=[ref]))
            for ix, path in enumerate(CONTEXT.get(n, ())):
                steps = [edges[3236+k if k>0 else -k-2] for k in path]
                require(links[aid(steps[0])]["passage_id"] == pid, "Context cannot lead")
                current = steps[0]["target_id"]
                for step in steps[1:]:
                    ends = {step["source_id"], step["target_id"]}
                    require(current in ends, "Broken supporting path")
                    current = (ends - {current}).pop()
                    refs.append(aid(step))
                    bases.append(step["aspect"])
                tests.append(dict(id=unit["id"]+"-context-"+str(ix), passage_id=pid,
                                  remove=steps[0]["source_id"], affected=current, references=list(map(aid, steps))))
            entry = dict(source_ref=pid, effect=unit["effect"], analyst_finding_ids=[unit["id"]],
                         source_lines=unit["lines"])
            findings.append(entry)
            if refs:
                entry.update(disposition="represented", references=list(dict.fromkeys(refs)), basis=" and ".join(bases))
            else:
                reason, basis = "out_of_scope", "Local stat or narrative detail under sections 1 and 2.5."
                if unit["effect"] in ("description","heading","format","flavor"):
                    reason, basis = "nonmechanical", "Layout, heading or descriptive text."
                elif not unit["effect"].startswith("printed"):
                    basis = "Local detail, no separate shared procedure under Q1–3: "+unit["effect"]
                entry.update(disposition="excluded", exclusion_reason=reason, basis=basis)
    scoped = {k for k,r in links.items() if r["passage_id"] in inventory["units"]}
    require({t["references"][0] for t in tests} >= scoped, "Missing scoped dependency")
    return findings, tests


def validate_rows(changes):
    rows = [x["row"] for x in changes]
    require(len(rows)==171 and len(set(map(aid,rows)))==171, "Missing dependencies")
    require(all(aid(x["row"]) == x["assertion_id"] and x["row"]["book"] == "CS1"
                and x["row"]["status"] == "optional" for x in changes), "CS1 identity drift")
    for unit, spell in [(225,"spell_frog_rain"), (241,"spell_mistletoe"), (275,"spell_swarm")]:
        row = rows[LOCATORS[unit][0]-1]
        require((row["source_id"], row["edge_type"], row["target_id"]) ==
                ("rule_vision", "GATES", spell), "Vision gate")
    for unit, endpoint in [(240,"rule_spell_range"), (243,"rule_spell_duration"), (277,"rule_turn"),
                           (278,"rule_damage"), (388,"rule_hit_points"),
                           *[(i,"rule_rolling_the_dice") for i in range(391,395)]]:
        row = rows[LOCATORS[unit][0]-1]
        require(len(LOCATORS[unit]) == 1 and endpoint in (row["source_id"], row["target_id"]), unit)
    require({r["target_id"] for r in rows if r["edge_type"]=="CLASSIFIED_AS"}
            == {"item_magic_item","item_weapon"}, "Weapon categories")
    require(any(r["source_id"]=="rule_resting" and r["target_id"]=="spell_coven"
                and "successfully" in r["condition"] for r in rows), "Coven recovery")


def activation(doc, registry):
    spec = doc["canonical_migration"]
    acts = spec["registered_activations"]
    meta = {r.values["id"]:r.values for r in registry.rows}
    names = ['monster_dralech', 'monster_gordock_breeg', 'monster_howler', 'monster_marrow_fiend', 'monster_skrell', 'monster_tar_bat', 'monster_the_willowman', 'lang_common']
    require([x["id"] for x in acts]==names, "Activation order")
    result = []
    for act in acts:
        nid = act["id"]
        cur = meta[nid]
        refs = [x["assertion_id"] for x in spec["additions"]
                if nid in (x["row"]["source_id"],x["row"]["target_id"])]
        require(dict(cur)=={k:act[k] for k in cur} and cur["degree"]=="0" and not cur["roles"]
                and cur["kind"] in ("lang","monster") and act["baseline_registry_degree"]==0
                and refs and act["edges_depending_on_it"]==refs, "Activation drift")
        result.append(dict({k:act[k] for k in ("id","label","kind","subtype","baseline_registry_degree","edges_depending_on_it")},
                           why_needed="Trace the operative abilities of "+act["label"]+"."))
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
    require(len(scope_refs)==241, "Missing abilities")
    require(edges[142]["source_id"]=="cbt_damage_roll" and edges[142]["target_id"]=="rule_damage",
            "Damage path")
    scope_refs.update(aid(edges[line-2]) for line in SUPPORT)
    endpoints = sorted({by_aid[ref][k] for ref in scope_refs for k in ("source_id","target_id")})
    book_codes = ("SD", "CS1", "CS2", "CS3")
    combos = [combo for r in range(1, 5) for combo in itertools.combinations(book_codes, r)]
    require(len(combos) == 15, len(combos))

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

    for paths in CONTEXT.values():
        for path in paths:
            steps = [edges[3236+k if k>0 else -k-2] for k in path]
            for combo in combos:
                enabled = all(step["book"] in combo for step in steps)
                require(enabled == all(aid(step) in scoped_cache[(step["source_id"],combo)]
                                       for step in steps), "Context scope leakage")
    require(endpoint_checks == 7470, endpoint_checks)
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
        counts["Assertion"] == 3408
        and counts["CITATION"] == 3408
        and counts["Entity"] == 855
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 269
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

    with TemporaryDirectory(prefix="sd0161-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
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

        require(stats["SD"]["total_edges"] == 2644 and stats["CS1"]["total_edges"] == 355 and len(links_list) == 3408, (stats["SD"], len(links_list)))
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
            require(ev_edges == graph.edges and len(shared) == 269, (len(ev_edges), len(shared)))
            pub_sha = shared[0]["snapshot_sha256"]
            require([dict(r, snapshot_sha256=pub_sha) for r in old_ev] == shared, "Evidence changed beyond snapshot_sha256")
            ev_path.write_bytes(retrieval._serialize(shared).encode("utf-8"))
            verified_edges, verified_ev = retrieval.verified_snapshot()
            require(verified_edges == graph.edges and verified_ev == shared, "Staged retrieval snapshot check failed")

        sem_summary = verify_semantics_and_unrestricted_retrieval(supp, graph.edges, links_list, shared, all_passages)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        findings, removal_tests = coverage(graph.edges, links_by_aid, norm_inv)

        audit, ok = ma.scan(temp, "shadowdark", set(norm_inv["units"]))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(ok and not audit["citation_failures"] and audit["assertions"] == 3408, "Staged mechanical_audit failed")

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
                require(((int(unit["id"][2:]), k) in {(153,51),(174,66),(241,104),(243,105),(254,115)} or change["source_line"] in unit["lines"]) and change["target_passage_id"]==pid, unit)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    return dict(gup_id=GID,lineage_id=LINEAGE,revision=2,supersedes=PREVIOUS,authority=[KEY,SUPPLEMENT],
        decision_inputs=[dict(id=KEY,path=str(ORIGINAL),checksum=OLD_PIN),dict(id=SUPPLEMENT,path=str(DEC),checksum=PIN)], inputs=pins,baseline=str(BASE),
        registered_activations=acts, baseline_files=release,baseline_audit=snapshot,book_sources=sources,operations=ops,
        edge_csv_checksum=csv_fields(ops)["edge_csv_checksum"],affected_endpoints=degrees,
        projected_assertions=3408,preserved_assertions=3237, updates_count=0,ordinary_additions_count=159,
        pending_additions_count=12,removals_count=0,projected_nodes=855,
        projected_registry_rows=1083,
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
        canonical_rows_read=3237,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1079,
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
        projected_evidence_records=269,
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
            reason="Verify all 171 operations against DEC-2026-0161 and DEC-2026-0162 and reconcile independent blind findings.",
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
    """Run real adnd1e_integrator verify_bundle + bounded isolated activation replay on the 171 additions."""
    ops = projection["operations"]
    oi = ops["index"]
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    used_csv = csv_bytes if override_csv_bytes is None else override_csv_bytes

    with TemporaryDirectory(prefix="sd0161-e2e-") as td:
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
            node_operations=dict(count=4), **_registration_review_stub(ops["node_proposals"]), registered_activations_verified=projection["registered_activations"],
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
                == yaml.safe_load(gup_bytes)["node_changes"]["activate_registered"], "CS1 activation drift")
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
    require(len(rows) == 171 and len(actual_hashes) == 4, "Incomplete activation replay")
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
