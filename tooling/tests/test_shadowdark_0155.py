"""Decision-level regression checks for the higher treasure tables."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0155 as m


class HigherTreasure(unittest.TestCase):
    def setUp(self):
        self.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        self.rows = self.doc["canonical_migration"]["additions"]
        import json
        with (ROOT / "books/shadowdark/sd/jsonl/passages.jsonl").open() as f:
            self.lookup = {r["passage_id"]:r for r in map(json.loads,f) if r["passage_id"] in self.doc["mechanical_coverage"]["primary_passages"]}

    def test_ordinary_additions(self):
        ops = m.plan(self.doc, [], self.lookup)
        self.assertEqual(ops["rows"], [a["row"] for a in self.rows])
        self.assertEqual(len(set(map(m.aid, ops["rows"]))), 83)
        m.validate_treasure(self.rows)

    def test_potions(self):
        for a in self.rows:
            r = a["row"]
            if r["target_id"] == "rule_hit_points":
                text = self.lookup[a["target_passage_id"]]["text"].splitlines()[a["source_line"]-1]
                self.assertIn({"275":"3d8", "277":"4d10"}[r["page"]], text)
                self.assertEqual(r["edge_type"], "MODIFIES")

    def test_reject_substitutions(self):
        for target, wrong in [("tbl_blessings","spell_arcane_eye"),("rule_hit_points","rule_damage"),
                              ("tbl_item_flaw","tbl_weapon_curse"),("spell_wish","rule_magic")]:
            row = next(a["row"] for a in self.rows if a["row"]["target_id"]==target)
            row["target_id"] = wrong
            with self.assertRaises(ValueError):
                m.validate_treasure(self.rows)
            row["target_id"] = target

    def test_match_printed_qualities(self):
        for a in self.rows:
            text = self.lookup[a["target_passage_id"]]["text"].splitlines()[a["source_line"]-1]
            key = a["row"]["target_id"]
            if key in ("tbl_item_flaw", "tbl_item_virtue", "tbl_armor_benefit", "tbl_weapon_benefit"):
                self.assertIn(key.split("_")[-1], text)
            if key == "tbl_blessings":
                self.assertIn(a["row"]["condition"][8:-7], text)
