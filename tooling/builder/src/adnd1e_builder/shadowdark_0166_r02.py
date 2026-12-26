"""Build and replay the monster migration under DEC-2026-0166 and DEC-2026-0167."""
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

KEY = "DEC-2026-0166"
SUPPLEMENT = "DEC-2026-0167"
ORIGINAL = SD / f"escalations/decisions/{KEY}.yaml"
DEC = SD / f"escalations/decisions/{SUPPLEMENT}.yaml"
PIN = "sha256:cbc1bd135bf82a9bf070d1c8906891f0b84822ac6d43fb9273c8bc3c5b86a87f"
OLD_PIN = "sha256:259769261451fbac685368dda099185c93f84281d03d306f6183e0eeda90b3e1"
BASE = SD / "manifests/INT-20261226-013.json"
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
    require(not spec["updates"] and len(spec["additions"]) == 1266, "Patch shape")
    props = []
    for reg, (nid, label, kind, count, why) in zip(spec["registrations"], [
        ('item_amulet_of_rahm_hotep', 'Amulet of Rahm-Hotep', 'item', 3, 'Trace the local procedure for Amulet of Rahm-Hotep.'),
        ('item_bottomless_bag', 'Bottomless Bag', 'item', 4, 'Trace the local procedure for Bottomless Bag.'),
        ('item_dice_of_truth', 'Dice of Truth', 'item', 2, 'Trace the local procedure for Dice of Truth.'),
    ], strict=True):
        require(reg["id"] == nid and reg["kind"] == kind and reg["label"] == label, reg)
        refs = [aid(r) for r in ops["rows"] if nid in (r["source_id"],r["target_id"])]
        require(len(refs) == count and refs == reg["edges_depending_on_it"], reg)
        props.append(dict(proposed_id=nid, proposed_label=label, kind=kind, subtype="",
                          already_canonical=False, why_needed=why, edges_depending_on_it=refs))
    idx = ops["index"]
    ops["pending_additions"] = idx["pending_additions"] = ops["additions"][1257:]
    ops["additions"] = idx["additions"] = ops["additions"][:1257]
    require({r["ref"] for r in ops["pending_additions"]} ==
            {ref for x in props for ref in x["edges_depending_on_it"]}, "Dependent row partition")
    ops["node_proposals"] = props
    return ops


def replay(baseline, ops):
    parsed = read_operations({"operation_index": ops["index"], "node_operations": {"count": 3}},
        _registration_review_stub(ops["node_proposals"]), len(ops["rows"]))
    require(parsed.additions == list(range(1,1258)) and parsed.pending_additions == list(range(1258,1267))
            and len(parsed.registrations) == 3, "Table partition")
    result = list(baseline)
    for change in parsed.updates:
        row = result[change.canonical_index]
        require(all(row[k] == d["canonical"] for k,d in change.changes.items()), change.ref)
        patch = dict(row, **{k:d["patch"] for k,d in change.changes.items()})
        require(patch == ops["rows"][change.csv_row-1], change.ref)
        result[change.canonical_index] = patch
    result.extend(ops["rows"][i-1] for i in parsed.added_rows)
    require(len(result) == len(set(map(aid,result))) == 5086, "Duplicate or missing row")
    return result


def rebuild(graph, registry, doc):
    """Register all new rule nodes, recompute degrees, and verify all expected degree deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    require(len(old) == 885 and len(registry.rows) == 1092, (len(old), len(registry.rows)))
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
        and len(after_nodes) == 1038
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
    require(len(registry.rows) == 1095 and reg_by_id["item_house_ale"]["degree"] == "0", len(registry.rows))
    return dict(sorted(deltas.items()))


SUPPORT = (144, 999, 1028, 3807)
LOCATORS = {
    6: (1,), 16: (2,), 17: (3,), 18: (4,), 19: (5,), 20: (6,),
    21: (7,), 22: (8,), 23: (9,), 24: (10,), 25: (11,), 26: (12,),
    27: (13,), 28: (14,), 29: (15,), 45: (16,), 46: (17,), 47: (18,),
    48: (19,), 49: (20,), 50: (21,), 65: (22,), 66: (23,), 67: (24,),
    68: (25,), 69: (26,), 70: (27,), 85: (28,), 86: (29,), 87: (30,),
    88: (31,), 103: (32,), 104: (33,), 147: (34,), 153: (35, 36), 163: (37,),
    178: (38,), 179: (39,), 180: (40,), 181: (41,), 187: (42,), 198: (43,),
    199: (44,), 200: (45,), 201: (46,), 202: (47,), 245: (48,), 246: (49,),
    247: (50,), 262: (51,), 263: (52,), 264: (53,), 265: (54,), 280: (55,),
    281: (56,), 282: (57,), 288: (58,), 298: (59,), 300: (60,), 301: (61,),
    302: (62,), 303: (63,), 304: (64,), 305: (65,), 307: (66,), 308: (67,),
    309: (68,), 310: (69,), 311: (70,), 312: (71,), 313: (72,), 314: (73,),
    315: (74,), 316: (75,), 317: (76,), 318: (77,), 319: (78,), 320: (79,),
    321: (80,), 336: (81,), 337: (82,), 338: (83,), 367: (84,), 368: (85,),
    369: (86,), 370: (87,), 371: (88,), 372: (89,), 373: (90,), 374: (91,),
    380: (92,), 390: (93,), 391: (94,), 392: (95,), 393: (96,), 394: (97,),
    414: (98,), 424: (99,), 425: (100,), 426: (101,), 427: (102,), 428: (103,),
    429: (104,), 435: (105,), 445: (106,), 446: (107,), 447: (108,), 448: (109,),
    449: (110,), 450: (111,), 465: (112,), 466: (113,), 467: (114,), 468: (115,),
    469: (116,), 475: (117,), 485: (118,), 486: (119,), 487: (120,), 488: (121,),
    489: (122,), 490: (123,), 491: (124,), 492: (125,), 499: (126,), 509: (127,),
    510: (128,), 511: (129,), 512: (130,), 541: (131,), 542: (132,), 543: (133,),
    544: (134,), 545: (135,), 546: (136,), 547: (137,), 576: (138,), 577: (139,),
    592: (140,), 593: (141,), 599: (142,), 600: (143,), 610: (144,), 611: (145,),
    612: (146,), 613: (147,), 614: (148,), 615: (149,), 616: (150,), 617: (151,),
    618: (152,), 619: (153,), 620: (154,), 621: (155,), 623: (156,), 624: (157,),
    625: (158,), 626: (159,), 627: (160,), 628: (161,), 629: (162,), 630: (163,),
    646: (164,), 647: (165,), 648: (166,), 649: (167,), 650: (168,), 651: (169,),
    666: (170,), 667: (171,), 668: (172,), 669: (173,), 684: (174,), 685: (175,),
    686: (176,), 687: (177,), 688: (178,), 689: (179,), 690: (180,), 691: (181,),
    692: (182,), 693: (183,), 694: (184,), 695: (185,), 696: (186,), 703: (187,),
    713: (188,), 714: (189,), 715: (190,), 716: (191,), 717: (192,), 718: (193,),
    719: (194,), 720: (195,), 721: (196,), 722: (197,), 738: (198,), 739: (199,),
    773: (200,), 783: (201,), 784: (202,), 785: (203,), 786: (204,), 787: (205,),
    788: (206,), 789: (207,), 790: (208,), 806: (209,), 807: (210,), 808: (211,),
    809: (212,), 810: (213,), 839: (214,), 840: (215,), 855: (216,), 856: (217,),
    857: (218,), 858: (219,), 859: (220,), 860: (221,), 861: (222,), 863: (223,),
    864: (224,), 865: (225,), 880: (226,), 881: (227,), 882: (228,), 898: (229,),
    899: (230,), 900: (231,), 901: (232,), 902: (233,), 903: (234,), 918: (235,),
    919: (236,), 920: (237,), 921: (238,), 922: (239,), 923: (240,), 924: (241,),
    925: (242,), 926: (243,), 927: (244,), 928: (245,), 929: (246,), 930: (247,),
    931: (248,), 946: (249,), 947: (250,), 948: (251,), 949: (252,), 950: (253,),
    951: (254,), 952: (255,), 953: (256,), 968: (257,), 969: (258,), 970: (259,),
    971: (260,), 972: (261,), 973: (262,), 974: (263,), 975: (264,), 976: (265,),
    977: (266,), 978: (267,), 994: (268,), 995: (269,), 996: (270,), 997: (271,),
    998: (272,), 999: (273,), 1000: (274,), 1006: (275,), 1016: (276,), 1017: (277,),
    1018: (278,), 1019: (279,), 1020: (280,), 1021: (281,), 1022: (282,), 1028: (283,),
    1038: (284,), 1039: (285,), 1040: (286,), 1041: (287,), 1042: (288,), 1043: (289,),
    1044: (290,), 1045: (291,), 1051: (292,), 1061: (293,), 1062: (294,), 1063: (295,),
    1064: (296,), 1065: (297,), 1066: (298,), 1067: (299,), 1068: (300,), 1069: (301,),
    1070: (302,), 1071: (303,), 1072: (304,), 1073: (305,), 1074: (306,), 1075: (307,),
    1076: (308,), 1077: (309,), 1078: (310,), 1079: (311,), 1080: (312,), 1081: (313,),
    1082: (314,), 1083: (315,), 1084: (316,), 1085: (317,), 1086: (318,), 1087: (319,),
    1088: (320,), 1089: (321,), 1090: (322,), 1091: (323,), 1092: (324,), 1093: (325,),
    1109: (326,), 1110: (327,), 1111: (328,), 1112: (329,), 1113: (330,), 1114: (331,),
    1115: (332,), 1121: (333,), 1131: (334,), 1132: (335,), 1133: (336,), 1134: (337,),
    1135: (338,), 1136: (339,), 1151: (340,), 1152: (341,), 1153: (342,), 1154: (343,),
    1155: (344,), 1156: (345,), 1172: (346,), 1173: (347,), 1174: (348,), 1175: (349,),
    1176: (350,), 1177: (351,), 1193: (352,), 1194: (353,), 1195: (354,), 1196: (355,),
    1197: (356,), 1198: (357,), 1199: (358,), 1214: (359,), 1215: (360,), 1216: (361,),
    1217: (362,), 1218: (363,), 1219: (364,), 1220: (365,), 1235: (366,), 1236: (367,),
    1237: (368,), 1238: (369,), 1239: (370,), 1240: (371,), 1241: (372,), 1256: (373,),
    1257: (374,), 1258: (375,), 1259: (376,), 1260: (377,), 1261: (378,), 1262: (379,),
    1277: (380,), 1278: (381,), 1279: (382,), 1280: (383,), 1281: (384,), 1282: (385,),
    1283: (386,), 1284: (387,), 1285: (388,), 1286: (389,), 1287: (390,), 1303: (391,),
    1304: (392,), 1305: (393,), 1306: (394,), 1307: (395,), 1308: (396,), 1309: (397,),
    1310: (398,), 1311: (399,), 1312: (400,), 1313: (401,), 1329: (402,), 1330: (403,),
    1331: (404,), 1332: (405,), 1333: (406,), 1348: (407,), 1349: (408,), 1350: (409,),
    1351: (410,), 1352: (411,), 1353: (412,), 1354: (413,), 1355: (414,), 1362: (415,),
    1372: (416,), 1373: (417,), 1374: (418,), 1375: (419,), 1376: (420,), 1377: (421,),
    1392: (422,), 1393: (423,), 1394: (424,), 1395: (425,), 1396: (426,), 1397: (427,),
    1412: (428,), 1418: (429,), 1419: (430,), 1429: (431,), 1430: (432,), 1431: (433,),
    1432: (434,), 1433: (435,), 1434: (436,), 1435: (437,), 1436: (438,), 1437: (439,),
    1438: (440,), 1440: (441, 442), 1441: (443,), 1442: (444,), 1443: (445,), 1444: (446,),
    1445: (447,), 1446: (448,), 1447: (449,), 1453: (450,), 1463: (451,), 1464: (452,),
    1465: (453,), 1466: (454,), 1467: (455,), 1468: (456,), 1469: (457,), 1470: (458,),
    1471: (459,), 1472: (460,), 1473: (461,), 1479: (462,), 1489: (463,), 1490: (464,),
    1491: (465,), 1492: (466,), 1493: (467,), 1494: (468,), 1509: (469,), 1524: (470,),
    1567: (471,), 1568: (472,), 1574: (473,), 1584: (474,), 1585: (475,), 1586: (476,),
    1587: (477,), 1588: (478,), 1589: (479,), 1590: (480,), 1591: (481,), 1592: (482,),
    1593: (483,), 1594: (484,), 1595: (485,), 1596: (486,), 1597: (487,), 1598: (488,),
    1599: (489,), 1600: (490,), 1630: (491,), 1631: (492,), 1632: (493,), 1633: (494,),
    1648: (495,), 1649: (496,), 1650: (497,), 1665: (498,), 1680: (499,), 1695: (500,),
    1696: (501,), 1697: (502,), 1698: (503,), 1699: (504,), 1700: (505,), 1701: (506,),
    1702: (507,), 1717: (508,), 1718: (509,), 1719: (510,), 1720: (511,), 1721: (512,),
    1722: (513,), 1723: (514,), 1724: (515,), 1725: (516,), 1740: (517,), 1741: (518,),
    1742: (519,), 1743: (520,), 1744: (521,), 1745: (522,), 1746: (523,), 1747: (524,),
    1748: (525,), 1749: (526,), 1764: (527,), 1765: (528,), 1766: (529,), 1767: (530,),
    1768: (531,), 1769: (532,), 1770: (533,), 1771: (534,), 1772: (535,), 1773: (536,),
    1774: (537,), 1803: (538,), 1804: (539,), 1805: (540,), 1806: (541,), 1807: (542,),
    1813: (543,), 1823: (544,), 1824: (545,), 1825: (546,), 1826: (547,), 1827: (548,),
    1828: (549,), 1829: (550,), 1859: (551,), 1860: (552,), 1861: (553,), 1862: (554,),
    1863: (555,), 1864: (556,), 1865: (557,), 1867: (558,), 1868: (559,), 1869: (560,),
    1870: (561,), 1900: (562,), 1901: (563,), 1902: (564,), 1903: (565,), 1904: (566,),
    1905: (567,), 1906: (568,), 1922: (569,), 1923: (570,), 1924: (571,), 1925: (572,),
    1926: (573,), 1927: (574,), 1928: (575,), 1929: (576,), 1930: (577,), 1945: (578,),
    1946: (579,), 1947: (580,), 1948: (581,), 1949: (582,), 1950: (583,), 1951: (584,),
    1980: (585,), 1981: (586,), 1982: (587,), 2011: (588,), 2014: (589,), 2015: (590,),
    2016: (591,), 2017: (592,), 2019: (593,), 2034: (1257,), 2035: (594,), 2036: (595,),
    2042: (596,), 2052: (597,), 2053: (598,), 2054: (599,), 2055: (600,), 2056: (601,),
    2071: (602,), 2072: (603,), 2078: (604,), 2088: (605,), 2089: (606,), 2090: (607,),
    2091: (608,), 2092: (609,), 2093: (610,), 2094: (611,), 2110: (612,), 2111: (613,),
    2112: (614,), 2113: (615,), 2114: (616,), 2115: (617,), 2116: (618,), 2117: (619,),
    2118: (620,), 2119: (621,), 2120: (622,), 2121: (623,), 2122: (624,), 2123: (625,),
    2124: (626,), 2127: (627,), 2128: (628,), 2129: (629,), 2130: (630,), 2131: (631,),
    2132: (632,), 2138: (633,), 2148: (634,), 2149: (635,), 2150: (636,), 2151: (637,),
    2152: (638,), 2153: (639,), 2154: (640,), 2155: (641,), 2156: (642,), 2157: (643,),
    2158: (644,), 2159: (645,), 2160: (646,), 2161: (647,), 2162: (648,), 2163: (649,),
    2164: (650,), 2165: (651,), 2166: (652,), 2167: (653,), 2168: (654,), 2169: (655,),
    2170: (656,), 2171: (657,), 2172: (658,), 2173: (659,), 2174: (660,), 2175: (661,),
    2176: (662,), 2177: (663,), 2178: (664,), 2179: (665,), 2180: (666,), 2181: (667,),
    2182: (668,), 2183: (669,), 2184: (670,), 2185: (671,), 2186: (672,), 2187: (673,),
    2188: (674,), 2189: (675,), 2190: (676,), 2191: (677,), 2192: (678,), 2235: (679,),
    2236: (680,), 2237: (681,), 2238: (682,), 2239: (683,), 2240: (684,), 2246: (685,),
    2256: (686,), 2257: (687,), 2258: (688,), 2259: (689,), 2260: (690,), 2261: (691,),
    2264: (692,), 2277: (693,), 2278: (694,), 2298: (695,), 2308: (696,), 2309: (697,),
    2310: (698,), 2311: (699,), 2312: (700,), 2313: (701,), 2314: (702,), 2315: (703,),
    2316: (704,), 2317: (705,), 2318: (706,), 2319: (707,), 2339: (708,), 2349: (709,),
    2350: (710,), 2351: (711,), 2352: (712,), 2353: (713,), 2354: (714,), 2355: (715,),
    2356: (716,), 2357: (717,), 2373: (718,), 2374: (719,), 2375: (720,), 2376: (721,),
    2377: (722,), 2378: (723,), 2407: (724,), 2408: (725,), 2409: (726,), 2425: (727,),
    2426: (728,), 2441: (729,), 2442: (730,), 2457: (731,), 2458: (732,), 2459: (733,),
    2466: (734,), 2476: (735,), 2477: (736,), 2478: (737,), 2479: (738,), 2480: (739,),
    2481: (740,), 2482: (741,), 2483: (742,), 2484: (743,), 2485: (744,), 2487: (745,),
    2488: (746,), 2489: (747,), 2490: (748,), 2519: (749,), 2520: (750,), 2522: (751,),
    2523: (752,), 2524: (753,), 2525: (754,), 2526: (755,), 2527: (756,), 2528: (757,),
    2529: (758,), 2530: (759,), 2531: (760,), 2532: (761,), 2533: (762,), 2534: (763,),
    2535: (764,), 2536: (765,), 2537: (766,), 2538: (767,), 2539: (768,), 2540: (769,),
    2541: (770,), 2556: (771,), 2557: (772,), 2558: (773,), 2559: (774,), 2574: (775,),
    2575: (776,), 2576: (777,), 2577: (778,), 2583: (779,), 2593: (780,), 2594: (781,),
    2595: (782,), 2596: (783,), 2597: (784,), 2598: (785,), 2599: (786,), 2600: (787,),
    2601: (788,), 2602: (789,), 2609: (790,), 2619: (791,), 2621: (792,), 2636: (793,),
    2637: (794,), 2638: (795,), 2639: (796,), 2640: (797,), 2641: (798,), 2642: (799,),
    2648: (800,), 2658: (801,), 2659: (802,), 2660: (803,), 2661: (804,), 2662: (805,),
    2663: (806,), 2669: (807,), 2679: (808,), 2680: (809,), 2681: (810,), 2682: (811,),
    2683: (812,), 2684: (813,), 2685: (814,), 2686: (815,), 2687: (816,), 2744: (817,),
    2745: (818,), 2746: (819,), 2747: (820,), 2748: (821,), 2749: (822,), 2750: (823,),
    2751: (824,), 2752: (825,), 2753: (826,), 2754: (827,), 2755: (828,), 2756: (829,),
    2757: (830,), 2758: (831,), 2759: (832,), 2760: (833,), 2789: (834,), 2790: (835,),
    2791: (836,), 2792: (837,), 2795: (838,), 2796: (839,), 2797: (840,), 2803: (841,),
    2813: (842,), 2814: (843,), 2815: (844,), 2816: (845,), 2817: (846,), 2818: (847,),
    2819: (848,), 2820: (849,), 2821: (850,), 2822: (851,), 2823: (852,), 2825: (853,),
    2831: (854,), 2841: (855,), 2842: (856,), 2843: (857,), 2844: (858,), 2845: (859,),
    2846: (860,), 2847: (861,), 2848: (862,), 2849: (863,), 2850: (864,), 2851: (865,),
    2853: (866,), 2859: (867,), 2869: (868,), 2870: (869,), 2871: (870,), 2872: (871,),
    2873: (872,), 2874: (873,), 2875: (874,), 2876: (875,), 2877: (876,), 2878: (877,),
    2879: (878,), 2881: (879,), 2887: (880,), 2897: (881,), 2898: (882,), 2899: (883,),
    2900: (884,), 2901: (885,), 2902: (886,), 2903: (887,), 2904: (888,), 2905: (889,),
    2906: (890,), 2907: (891,), 2909: (892,), 2924: (893,), 2925: (894,), 2926: (895,),
    2941: (896,), 2942: (897,), 2943: (898,), 2944: (899,), 2945: (900,), 2951: (901,),
    2961: (902,), 2962: (903,), 2963: (904,), 2964: (905,), 2965: (906,), 2966: (907,),
    2967: (908,), 2968: (909,), 2975: (910,), 2985: (911,), 2986: (912,), 2987: (913,),
    2988: (914,), 2989: (915,), 2990: (916,), 2991: (917,), 2992: (918,), 2993: (919,),
    2994: (920,), 2995: (921,), 2997: (922,), 2998: (923,), 2999: (924,), 3002: (925,),
    3003: (926,), 3009: (927,), 3019: (928,), 3020: (929,), 3021: (930,), 3022: (931,),
    3023: (932,), 3038: (933,), 3039: (934,), 3054: (935,), 3055: (936,), 3056: (937,),
    3062: (938, 939), 3072: (940,), 3073: (941,), 3074: (942,), 3075: (943,), 3076: (944,),
    3077: (945,), 3078: (946,), 3108: (947,), 3109: (948,), 3110: (949,), 3111: (950,),
    3112: (951,), 3113: (952,), 3119: (953,), 3129: (954,), 3130: (955,), 3131: (956,),
    3132: (957,), 3133: (958,), 3139: (959,), 3140: (960,), 3150: (961,), 3151: (962,),
    3152: (963,), 3153: (964,), 3154: (965,), 3155: (966,), 3156: (967,), 3157: (968,),
    3159: (969,), 3160: (970,), 3161: (971,), 3162: (972,), 3163: (973,), 3169: (974,),
    3179: (975,), 3180: (976,), 3181: (977,), 3182: (978,), 3183: (979,), 3184: (980,),
    3190: (981,), 3200: (982,), 3201: (983,), 3202: (984,), 3203: (985,), 3204: (986,),
    3205: (987,), 3206: (988,), 3207: (989,), 3208: (990,), 3209: (991,), 3210: (992,),
    3240: (993,), 3256: (994,), 3257: (995,), 3258: (996,), 3259: (997,), 3260: (998,),
    3261: (999,), 3262: (1000,), 3263: (1001,), 3278: (1002,), 3298: (1003,), 3308: (1004,),
    3309: (1005,), 3310: (1006,), 3311: (1007,), 3312: (1008,), 3313: (1009,), 3328: (1010,),
    3329: (1011,), 3330: (1012,), 3331: (1013,), 3337: (1014,), 3347: (1015,), 3348: (1016,),
    3349: (1017,), 3350: (1018,), 3351: (1019,), 3352: (1020,), 3372: (1021,), 3382: (1022,),
    3383: (1023,), 3384: (1024,), 3385: (1025,), 3386: (1026,), 3387: (1027,), 3393: (1028,),
    3403: (1029,), 3404: (1030,), 3405: (1031,), 3406: (1032,), 3407: (1033,), 3408: (1034,),
    3414: (1035,), 3424: (1036,), 3425: (1037,), 3426: (1038,), 3427: (1039,), 3428: (1040,),
    3429: (1041,), 3430: (1042,), 3446: (1043,), 3447: (1044,), 3448: (1045,), 3449: (1046,),
    3450: (1047,), 3452: (1048,), 3453: (1049,), 3454: (1050,), 3455: (1051,), 3456: (1052,),
    3457: (1053,), 3458: (1054,), 3459: (1055,), 3460: (1056,), 3461: (1057,), 3462: (1058,),
    3463: (1059,), 3464: (1060,), 3465: (1061,), 3466: (1062,), 3467: (1063,), 3468: (1064,),
    3469: (1065,), 3470: (1066,), 3471: (1067,), 3472: (1068,), 3473: (1069,), 3474: (1070,),
    3475: (1071,), 3476: (1072,), 3477: (1073,), 3478: (1074,), 3479: (1075,), 3481: (1076,),
    3482: (1077,), 3483: (1078,), 3484: (1079,), 3485: (1080,), 3486: (1081,), 3487: (1082,),
    3488: (1083,), 3489: (1084,), 3490: (1085,), 3492: (1086,), 3493: (1087,), 3494: (1088,),
    3495: (1089,), 3496: (1090,), 3497: (1091,), 3498: (1092,), 3499: (1093,), 3500: (1094,),
    3508: (1095,), 3509: (1096,), 3519: (1097,), 3520: (1098,), 3521: (1099,), 3522: (1258,),
    3523: (1259,), 3524: (1260,), 3526: (1261,), 3527: (1262,), 3528: (1263,), 3529: (1264,),
    3530: (1265,), 3531: (1266,), 3533: (1100,), 3535: (1101,), 3536: (1102,), 3537: (1103,),
    3538: (1104,), 3540: (1105,), 3571: (1106,), 3572: (1107,), 3573: (1108,), 3574: (1109,),
    3577: (1110,), 3620: (1111,), 3635: (1112,), 3636: (1113,), 3642: (1114,), 3652: (1115,),
    3653: (1116,), 3654: (1117,), 3655: (1118,), 3656: (1119,), 3662: (1120,), 3672: (1121,),
    3673: (1122,), 3674: (1123,), 3675: (1124,), 3676: (1125,), 3682: (1126,), 3692: (1127,),
    3693: (1128,), 3694: (1129,), 3709: (1130,), 3710: (1131,), 3711: (1132,), 3712: (1133,),
    3713: (1134,), 3714: (1135,), 3715: (1136,), 3718: (1137,), 3719: (1138,), 3737: (1139,),
    3747: (1140,), 3748: (1141,), 3749: (1142,), 3750: (1143,), 3751: (1144,), 3752: (1145,),
    3753: (1146,), 3768: (1147,), 3769: (1148,), 3770: (1149,), 3771: (1150,), 3772: (1151,),
    3773: (1152,), 3774: (1153,), 3789: (1154,), 3790: (1155,), 3796: (1156,), 3806: (1157,),
    3807: (1158,), 3808: (1159,), 3809: (1160,), 3810: (1161,), 3811: (1162,), 3817: (1163,),
    3827: (1164,), 3828: (1165,), 3829: (1166,), 3844: (1167,), 3845: (1168,), 3846: (1169,),
    3847: (1170,), 3853: (1171,), 3863: (1172,), 3864: (1173,), 3865: (1174,), 3866: (1175,),
    3867: (1176,), 3868: (1177,), 3869: (1178,), 3870: (1179,), 3871: (1180,), 3872: (1181,),
    3873: (1182,), 3874: (1183,), 3875: (1184,), 3881: (1185,), 3891: (1186,), 3892: (1187,),
    3893: (1188,), 3894: (1189,), 3895: (1190,), 3896: (1191,), 3911: (1192,), 3912: (1193,),
    3913: (1194,), 3914: (1195,), 3915: (1196,), 3916: (1197,), 3959: (1198,), 3961: (1199,),
    3962: (1200,), 3963: (1201,), 3964: (1202,), 3965: (1203,), 3966: (1204,), 3967: (1205,),
    3982: (1206,), 3983: (1207,), 3984: (1208,), 3985: (1209,), 3986: (1210,), 3987: (1211,),
    3988: (1212,), 4033: (1213,), 4034: (1214,), 4035: (1215,), 4036: (1216,), 4037: (1217,),
    4038: (1218,), 4039: (1219,), 4040: (1220,), 4041: (1221,), 4099: (1222,), 4100: (1223,),
    4101: (1224,), 4102: (1225,), 4103: (1226,), 4104: (1227,), 4119: (1228,), 4120: (1229,),
    4121: (1230,), 4122: (1231,), 4123: (1232,), 4124: (1233,), 4139: (1234,), 4140: (1235,),
    4141: (1236,), 4142: (1237,), 4143: (1238,), 4144: (1239,), 4145: (1240,), 4146: (1241,),
    4161: (1242,), 4162: (1243,), 4178: (1244,), 4179: (1245,), 4194: (1246,), 4196: (1247,),
    4197: (1248,), 4198: (1249,), 4199: (1250,), 4200: (1251,), 4217: (1252,), 4230: (1253,),
    4231: (1254,), 4232: (1255,), 4233: (1256,),
}



def coverage(edges, links, inventory):
    findings, tests = [], []
    for pid, units in inventory["units"].items():
        for unit in units:
            n = int(unit["id"][2:])
            refs = []
            bases = []
            for k in LOCATORS.get(n, ()):
                row = edges[3819+k if k>0 else -k-2]
                ref = aid(row)
                require(links[ref]["passage_id"] == pid, (pid,k))
                refs.append(ref)
                bases.append(row["aspect"]+" "+row["condition"])
                tests.append(dict(id=unit["id"]+"-"+str(k),passage_id=pid,remove=row["source_id"],
                                  affected=row["target_id"], references=[ref]))
            # Preserve original Analyst IDs and resolve shorthand using the reviewed source conditions.
            correction = [CORRECTIONS[k] for k in LOCATORS.get(n, ()) if k in CORRECTIONS]
            effect = " and ".join(bases) if correction else unit["effect"]
            entry = dict(source_ref=pid, effect=effect, analyst_finding_ids=[unit["id"]],
                         source_lines=unit["lines"])
            findings.append(entry)
            if refs:
                entry.update(disposition="represented", references=refs, basis=" and ".join(bases))
            else:
                reason, basis = "out_of_scope", "Local stat or narrative detail under sections 1 and 2.5."
                if unit["effect"] in ("description","heading","format","flavor","quotation"):
                    reason, basis = "nonmechanical", "Layout, heading or descriptive text."
                elif not unit["effect"].startswith("printed"):
                    basis = "Local detail, no separate shared procedure under Q1–3: "+unit["effect"]
                entry.update(disposition="excluded", exclusion_reason=reason, basis=basis)
    scoped = {k for k,r in links.items() if r["passage_id"] in inventory["units"]}
    require({t["references"][0] for t in tests} == scoped, "Missing scoped dependency")
    return findings, tests


CORRECTIONS = {
    157: ('monster_demon_balor', 'MODIFIES', 'ex_movement', 'fling', 'Grab on held target', 'governs', 'read'),
    162: ('monster_demon_balor', 'TRIGGERS', 'rule_damage', 'damage', 'Hellfire until extinguished', 'inflicts', 'read'),
    730: ('monster_nightmare', 'EXCLUDES', 'rule_damage', 'damage immunity', 'fire against rider', 'negates', 'derived'),
    836: ('monster_rakshasa', 'EXCLUDES', 'rule_spell_tier', 'hostile spell effect', 'hostile spells at or below tier limit', 'negates', 'derived'),
    981: ('mstat_monster_attacks', 'FEEDS_INTO', 'monster_shambling_mound', 'attack sequence', 'paired slams for Engulf', 'neutral', 'derived'),
    1095: ('cbt_attack_roll', 'FEEDS_INTO', 'monster_the_wandering_merchant', 'attack rider', 'Lop on qualifying natural roll', 'neutral', 'derived'),
    1120: ('cbt_attack_roll', 'FEEDS_INTO', 'monster_wight', 'special attack', 'Life Drain hits', 'neutral', 'derived'),
    1126: ('cbt_attack_roll', 'FEEDS_INTO', 'monster_will_o_wisp', 'special attack', 'Life Drain hits', 'neutral', 'derived'),
    1171: ('mstat_monster_attacks', 'FEEDS_INTO', 'monster_mugdulblub', 'special attack', 'Dissolve alongside tendrils', 'neutral', 'derived'),
    1257: ('monster_invisible_stalker', 'MODIFIES', 'rule_conditions', 'servitude termination', 'Bound contingency met', 'negates', 'read'),
}


def validate_rows(changes):
    rows = [x["row"] for x in changes]
    require(len(rows)==1266 and len(set(map(aid,rows)))==1266, "Missing dependencies")
    require(all(aid(x["row"]) == x["assertion_id"] and x["row"]["book"] == x["target_passage_id"].split(":")[1]
                and x["row"]["status"] == ("core" if x["row"]["book"]=="SD" else "optional") for x in changes), "monster identity drift")
    for i, expected in CORRECTIONS.items():
        require(tuple(rows[i-1][k] for k in ('source_id', 'edge_type', 'target_id', 'aspect', 'condition', 'polarity', 'polarity_basis')) == expected,
                f"Incorrect monster trigger or outcome at row {i}")
    drow = [r for r in rows if "monster_drow" in (r["source_id"],r["target_id"])]
    require(len(drow)==8 and all(r["section"]=="DROW > DROW" and r["page"]=="212" for r in drow),
            "Drow family collision")
    require({r["target_id"] for r in rows if r["aspect"]=="spoken language"}
            == {"lang_thanian","lang_goblin"}, "Spoken languages")
    require(any(r["target_id"]=="mstat_monster_level" and r["source_id"]=="monster_hydra"
                and r["aspect"]=="aggregate level" for r in rows), "Hydra head level")


def activation(doc, registry):
    spec = doc["canonical_migration"]
    acts = spec["registered_activations"]
    meta = {r.values["id"]:r.values for r in registry.rows}
    names = ['monster_aboleth', 'monster_angel_domini', 'monster_angel_principi', 'monster_animated_armor', 'monster_ape_snow', 'monster_azer', 'monster_basilisk', 'monster_beastman', 'monster_berserker', 'monster_black_pudding', 'monster_brain_eater', 'monster_bulette', 'monster_cave_brute', 'monster_cave_creeper', 'monster_centipede_giant', 'monster_centipede_swarm', 'monster_chimera', 'monster_chuul', 'monster_cultist', 'monster_darkmantle', 'monster_deep_one', 'monster_demon_balor', 'monster_demon_dretch', 'monster_demon_marilith', 'monster_archdevil', 'monster_devil_erinyes', 'monster_devil_horned', 'monster_pterodactyl', 'monster_triceratops', 'monster_velociraptor', 'monster_doppelganger', 'monster_dragon_fire', 'monster_dragon_forest', 'monster_dragon_frost', 'monster_dragon_sea', 'monster_dragon_swamp', 'monster_drow', 'monster_drow_drider', 'monster_drow_priestess', 'monster_dryad', 'monster_dung_beetle_giant', 'monster_elemental_air_lesser', 'monster_elemental_air_greater', 'monster_elemental_earth_lesser', 'monster_elemental_earth_greater', 'monster_elemental_fire_lesser', 'monster_elemental_fire_greater', 'monster_elemental_water_lesser', 'monster_elemental_water_greater', 'monster_ettercap', 'monster_fairy', 'monster_frog_giant', 'monster_gargoyle', 'monster_gelatinous_cube', 'monster_ghost', 'monster_ghoul', 'monster_giant_fire', 'monster_giant_frost', 'monster_giant_stone', 'monster_gibbering_mouther', 'monster_gnoll', 'monster_gnome_deep', 'monster_goblin', 'monster_goblin_boss', 'monster_golem_clay', 'monster_golem_iron', 'monster_golem_stone', 'monster_gorgon', 'monster_gray_ooze', 'monster_grick', 'monster_hag_night', 'monster_harpy', 'monster_hell_hound', 'monster_hobgoblin', 'monster_hydra', 'monster_invisible_stalker', 'monster_jellyfish', 'monster_kobold', 'monster_leech_giant', 'monster_leprechaun', 'monster_lich', 'monster_mammoth', 'monster_manta_ray_giant', 'monster_manticore', 'monster_medusa', 'monster_mimic', 'monster_minotaur', 'monster_mushroomfolk', 'monster_naga_bone', 'monster_ochre_jelly', 'monster_octopus_giant', 'monster_oni', 'monster_orc', 'monster_orc_chieftain', 'monster_otyugh', 'monster_primordial_slime', 'monster_rime_walker', 'monster_void_spawn', 'monster_void_spider', 'monster_phoenix', 'monster_rakshasa', 'monster_rat', 'monster_rat_dire', 'monster_rat_swarm', 'monster_reaver', 'monster_rhinoceros', 'monster_roc', 'monster_roper', 'monster_rot_flower', 'monster_rust_monster', 'monster_sahuagin', 'monster_salamander', 'monster_scarecrow', 'monster_scorpion_giant', 'monster_shadow', 'monster_shambling_mound', 'monster_shark_megalodon', 'monster_siren', 'monster_skeleton', 'monster_snake_swarm', 'monster_spider_giant', 'monster_stingbat', 'monster_the_ten_eyed_oracle', 'monster_the_wandering_merchant', 'monster_treant', 'monster_viperian_ophid', 'monster_vulture', 'monster_wasp_giant', 'monster_will_o_wisp', 'monster_wolf_winter', 'monster_worg', 'monster_wraith', 'monster_bittermold', 'monster_bogthorn', 'monster_hexling', 'monster_ichor_ooze', 'monster_mugdulblub', 'monster_mutant_catfish', 'monster_plogrina_b', 'monster_dunefiend', 'monster_dust_devil', 'monster_mirage', 'monster_drake_greater', 'monster_drake_lesser', 'monster_draugr', 'monster_dverg', 'monster_nord', 'monster_sea_nymph', 'monster_valkyrie', 'lang_thanian']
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
    require(len(scope_refs)==1266, "Missing abilities")
    require(edges[142]["source_id"]=="cbt_damage_roll" and edges[142]["target_id"]=="rule_damage",
            "Damage path")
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

    require(endpoint_checks == 38100, endpoint_checks)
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
        counts["Assertion"] == 5086
        and counts["CITATION"] == 5086
        and counts["Entity"] == 1038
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

    with TemporaryDirectory(prefix="sd0166-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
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

        require(stats["SD"]["total_edges"] == 3824 and stats["CS1"]["total_edges"] == 422 and stats["CS2"]["total_edges"] == 563 and stats["CS3"]["total_edges"] == 277 and len(links_list) == 5086, (stats["SD"], len(links_list)))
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
        require(ok and not audit["citation_failures"] and audit["assertions"] == 5086, "Staged mechanical_audit failed")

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
        projected_assertions=5086,preserved_assertions=3820, updates_count=0,ordinary_additions_count=1257,
        pending_additions_count=9,removals_count=0,projected_nodes=1038,
        projected_registry_rows=1095,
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
        canonical_rows_read=3820,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1092,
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
            reason="Verify all 1266 operations against DEC-2026-0166 and DEC-2026-0167 and reconcile independent blind findings.",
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
    """Run real adnd1e_integrator verify_bundle + bounded isolated activation replay on the 1266 additions."""
    ops = projection["operations"]
    oi = ops["index"]
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    used_csv = csv_bytes if override_csv_bytes is None else override_csv_bytes

    with TemporaryDirectory(prefix="sd0166-e2e-") as td:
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
            node_operations=dict(count=3), **_registration_review_stub(ops["node_proposals"]), registered_activations_verified=projection["registered_activations"],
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
                == yaml.safe_load(gup_bytes)["node_changes"]["activate_registered"], "monster activation drift")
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
    require(len(rows) == 1266 and len(actual_hashes) == 4, "Incomplete activation replay")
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
