"""Decision-level regression checks for the Core gameplay."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0153 as m


class Gameplay(unittest.TestCase):
    def setUp(self):
        self.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        self.rows = self.doc["canonical_migration"]["additions"]
        self.lookup = {p: {"text":"line\n"*20} for p in self.doc["mechanical_coverage"]["primary_passages"]}

    def test_registrations(self):
        ops=m.plan(self.doc,[],self.lookup)
        self.assertEqual([r["csv_row"] for r in ops["pending_additions"]],list(range(7,15)))
        self.assertEqual([len(r["edges_depending_on_it"]) for r in ops["node_proposals"]],[6,2])
        self.assertEqual([r["csv_row"] for r in self.rows if r["row"]["status"]=="optional"],[5,6,14])

    def test_missing_dependency(self):
        for r in self.doc["canonical_migration"]["registrations"]:
            prior=r["edges_depending_on_it"].pop()
            with self.assertRaises(ValueError):
                m.plan(self.doc,[],self.lookup)
            r["edges_depending_on_it"].append(prior)

    def test_swapped_identity(self):
        self.doc["canonical_migration"]["registrations"].reverse()
        with self.assertRaises(ValueError):
            m.plan(self.doc,[],self.lookup)

    def test_grinder_boundaries(self):
        self.assertEqual(self.rows[12]["row"]["target_id"],"rule_stat_damage")
        self.assertIn("nonpermanent",self.rows[12]["row"]["condition"])
        self.assertEqual(self.rows[13]["row"]["source_id"], "rule_grinder_mode")
        self.assertNotEqual(self.rows[4]["row"]["target_id"],self.rows[13]["row"]["target_id"])
        self.assertTrue(all(r["row"]["section"]!="EXAMPLE OF PLAY" for r in self.rows))
