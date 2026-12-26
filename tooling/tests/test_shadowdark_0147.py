"""Release-independent negative controls for Core spell operations."""
import json
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0147 as m


class PriestSpellEffects(unittest.TestCase):
    def setUp(self):
        self.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        self.spec = self.doc["canonical_migration"]
        self.rows = [None] * 2121
        for change in self.spec["updates"]:
            self.rows[change["canonical_line"] - 2] = dict(change["canonical"])
        self.lookup = {r["passage_id"]: r for r in map(json.loads,
            (ROOT / m.BOOKS / "sd/jsonl/passages.jsonl").read_text().splitlines())}

    def test_stale_condition(self):
        self.rows[1141]["condition"] = "all tasks"
        with self.assertRaises(ValueError):
            m.plan(self.doc, self.rows, self.lookup)

    def test_undead_variant(self):
        ops = m.plan(self.doc, self.rows, self.lookup)
        self.assertIn("non-undead",ops["rows"][1]["condition"])
        self.assertIn("undead instead",ops["rows"][8]["condition"])

    def test_tier_category(self):
        with self.assertRaisesRegex(ValueError,"Wrong classification"):
            m.check_category({"id":"sp021","effect":"Tier four"},
                             {"edge_type":"CLASSIFIED_AS","target_id":"rule_spell_tier_2"})

    def test_twin_damage(self):
        ops = m.plan(self.doc, self.rows, self.lookup)
        self.assertEqual([r["aspect"] for r in ops["rows"] if r["target_id"]=="cbt_damage_roll"
                          and r["source_id"]=="spell_wrath"],["magical damage bonus","additional damage die"])

    def test_vision(self):
        ops = m.plan(self.doc, self.rows, self.lookup)
        gate, loss = ops["rows"][4:6]
        self.assertEqual((gate["source_id"],gate["edge_type"]),("rule_vision","GATES"))
        self.assertEqual((loss["target_id"],loss["edge_type"]),("rule_vision","EXCLUDES"))
        self.assertIn("blindness",loss["condition"])
