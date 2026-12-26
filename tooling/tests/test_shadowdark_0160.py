"""Decision-level regression checks for the dragon lair."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0160 as m


class DragonLair(unittest.TestCase):
    def setUp(self):
        self.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        self.rows = self.doc["canonical_migration"]["additions"]
        import json
        with (ROOT / "books/shadowdark/sd/jsonl/passages.jsonl").open() as f:
            self.lookup = {r["passage_id"]:r for r in map(json.loads,f) if r["passage_id"] in self.doc["mechanical_coverage"]["primary_passages"]}

    def test_partition(self):
        ops = m.plan(self.doc, [], self.lookup)
        self.assertEqual([], ops["additions"])
        self.assertEqual([x["ref"] for x in ops["pending_additions"]],
                         [x["assertion_id"] for x in self.rows])
        self.assertEqual(len(ops["node_proposals"]), 1)

    def test_incomplete_registration(self):
        self.doc["canonical_migration"]["registrations"][0]["edges_depending_on_it"].pop()
        with self.assertRaises(ValueError):
            m.plan(self.doc, [], self.lookup)

    def test_reject_species(self):
        self.doc["canonical_migration"]["registrations"][0]["id"] = "monster_dragon_desert"
        with self.assertRaises(ValueError):
            m.plan(self.doc, [], self.lookup)

    def test_gold_and_lookup(self):
        rows = [x["row"] for x in self.rows]
        self.assertEqual([r["source_id"] for r in rows[:3]],
                         ["mstat_monster_level", "item_coin", "rule_rolling_the_dice"])
        self.assertEqual([r["edge_type"] for r in rows[3:]], ["RESOLVED_BY", "CONSTRAINS"])
        self.assertTrue(all(r["section"]=="DRAGONS" and r["page"]=="210" for r in rows))
