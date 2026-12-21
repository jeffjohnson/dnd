"""DEC-2026-0113. Compare both complete before-images before mutating in memory."""
from collections import Counter
from hashlib import sha256
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
DECISION = "DEC-2026-0113"
PIN = "ded6e9bc0921e7a5f3fd5eaca785f68c1f21a471f034f0fb850d6c4bdf4990a0"
EXPECTED = {("stat", "primary_attribute"): 6, ("derived_stat", "modifier"): 1,
            ("feature", "ancestry_trait"): 6, ("feature", "class_feature"): 24,
            ("feature", "monster_trait"): 1}


def decision():
    data = (ROOT / f"rulesets/shadowdark/escalations/decisions/{DECISION}.yaml").read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("Unexpected taxonomy Decision bytes")
    return yaml.safe_load(data)


def validate_plan(gup):
    doc = decision()
    ops = doc["canonical_migration"]["node_reclassifications"]
    if (gup.get("ruleset_id") != "shadowdark" or gup.get("book_id") != "sd"
            or gup.get("authority") != [DECISION]
            or gup.get("artifact_kind") != "decision_migration"
            or gup.get("node_changes") != {"reclassifications": ops}
            or gup.get("canonical_changes") != [] or gup.get("canonical_removals") != []
            or set(gup) & {"edge_csv", "edge_csv_checksum", "edge_csv_rows", "operation_index"}):
        raise ValueError("Outside DEC-2026-0113 scope")
    prov = gup.get("provenance", {})
    expected_input = dict(id=DECISION, path=f"rulesets/shadowdark/escalations/decisions/{DECISION}.yaml",
                          checksum="sha256:" + PIN)
    if prov.get("decision_inputs") != [expected_input]:
        raise ValueError("Unexpected taxonomy authority")
    for prefix, key in (("canonical", "canonical_edges"), ("registry", "nodes_registry")):
        base = doc["baseline"][key]
        for suffix, field in (("source", "path"), ("checksum", "checksum"), ("rows_read", "rows")):
            if prov.get(prefix + "_" + suffix) != base[field]:
                raise ValueError("Unexpected taxonomy baseline")
    return ops


def apply(nodes, registry, operations):
    if operations != decision()["canonical_migration"]["node_reclassifications"]:
        raise ValueError("Unauthorized taxonomy edits")
    mapping = {op["id"]: op for op in operations}
    if len(mapping) != 38 or Counter((o["kind"], o["subtype"]) for o in operations) != EXPECTED:
        raise ValueError("Taxonomy coverage mismatch")
    records = [row.values for row in registry.rows]
    if registry.header != "id,label,kind,degree,roles":
        raise ValueError("Unexpected registry format")
    for rows, key in ((nodes, "before"), (records, "registry_before")):
        index = {r["id"]: r for r in rows}
        if (len(index) != len(rows) or any("subtype" in r for r in rows)
                or {r["id"] for r in rows if r["kind"] == "abil"} != set(mapping)):
            raise ValueError("Unexpected node population")
        for nid, op in mapping.items():
            before = dict(index[nid])
            if key == "before" and before.get("roles") == "":
                del before["roles"]
            if before != op[key]:
                raise ValueError(f"Stale {key} for {nid}")
    for row in nodes + records:
        op = mapping.get(row["id"])
        row["subtype"] = op["subtype"] if op else ""
        if op:
            row["kind"] = op["kind"]
    registry.header += ",subtype"


def validate_nodes(rows):
    """Check the registered legacy IDs whenever a Shadowdark 1.3 export is read or written."""
    expected = {op["id"]: (op["kind"], op["subtype"]) for op in
                decision()["canonical_migration"]["node_reclassifications"]}
    for row in rows:
        nid = row["id"]
        if nid in expected and (row["kind"], row.get("subtype")) != expected[nid]:
            raise ValueError(f"Invalid Shadowdark 1.3 classification for {nid}")
        if (row["kind"] == "abil" or ((row.get("subtype") or row["kind"] in
                {"stat", "derived_stat", "feature"}) and (row["kind"], row["subtype"]) not in EXPECTED)):
            raise ValueError(f"Unsupported Shadowdark 1.3 node {nid}")
