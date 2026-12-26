"""Release-independent negative controls for Core item operations."""
import json
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0146 as m


class CoreItemEffects(unittest.TestCase):
    def setUp(self):
        self.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        self.spec = self.doc["canonical_migration"]
        self.rows = [None] * 2105
        for change in self.spec["updates"]:
            self.rows[change["canonical_line"] - 2] = dict(change["canonical"])
        self.lookup = {r["passage_id"]: r for r in map(json.loads,
            (ROOT / m.BOOKS / "sd/jsonl/passages.jsonl").read_text().splitlines())}

    def test_old_target(self):
        self.rows[584]["target_id"] = "rule_damage"
        with self.assertRaises(ValueError):
            m.plan(self.doc, self.rows, self.lookup)

    def test_attack_and_healing(self):
        changes = {c["canonical_line"]:c["row"] for c in self.spec["updates"]}
        self.assertIn("melee", changes[546]["condition"])
        self.assertNotIn("melee", changes[547]["aspect"])
        self.assertIn("healing magic", changes[584]["condition"])
        self.assertEqual(changes[586]["target_id"], "rule_damage")

    def test_category_targets(self):
        for item in ("Shield", "Mace"):
            with self.assertRaisesRegex(ValueError, "Wrong category"):
                m.check_category({"id":item,"effect":item+" membership"},
                                 {"edge_type":"CLASSIFIED_AS","target_id":"item_magic_item"})

    def test_two_control_procedures(self):
        controls = {x["row"]["target_id"]:x["row"]["condition"] for x in self.spec["additions"]
                    if x["row"]["edge_type"] == "RESOLVED_BY"}
        self.assertIn("without opposition", controls["rule_check"])
        self.assertIn("multiple creatures", controls["rule_contested_check"])
        self.assertEqual(self.spec["additions"][-1]["row"]["edge_type"], "GATES")

    def test_patch_drift(self):
        ops = m.plan(self.doc, self.rows, self.lookup)
        ops["rows"][1]["condition"] = "always"
        with self.assertRaises(ValueError):
            m.replay(self.rows, ops)
