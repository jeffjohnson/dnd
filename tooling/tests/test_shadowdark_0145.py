"""Release-independent negative controls for Core item operations."""
import json
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0145 as m


class ItemMigration(unittest.TestCase):
    def setUp(self):
        self.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        self.spec = self.doc["canonical_migration"]
        self.rows = [None] * 2071
        for entry in self.spec["updates"]:
            self.rows[entry["canonical_line"] - 2] = dict(entry["canonical"])
        self.lookup = {row["passage_id"]:row for row in map(json.loads,
            (ROOT / m.BOOKS / "sd/jsonl/passages.jsonl").read_text().splitlines())}

    def test_stale_endpoint(self):
        self.rows[398]["target_id"] = "rule_check"
        with self.assertRaises(ValueError):
            m.plan(self.doc, self.rows, self.lookup)

    def test_patch_fields(self):
        ops = m.plan(self.doc, self.rows, self.lookup)
        ops["rows"][4]["condition"] = "always"
        with self.assertRaises(ValueError):
            m.replay(self.rows, ops)

    def test_pair_cannot_activate_set(self):
        patch = self.spec["additions"][15]
        patch["row"]["condition"] = "when worn"
        patch["assertion_id"] = m.aid(patch["row"])
        edges = [a["row"] for a in self.spec["updates"] + self.spec["additions"]]
        with self.assertRaisesRegex(ValueError, "memnons"):
            m.verify_semantics_and_unrestricted_retrieval(self.doc, edges, [], [], [])

    def test_all_approved_targets(self):
        plan = m.plan(self.doc, self.rows, self.lookup)
        self.assertEqual(len(plan["updates"]), 5)
        self.assertEqual(len(plan["additions"]), 34)
        self.assertEqual(plan["rows"][3]["target_id"], "cbt_attack_roll")
        self.assertEqual(plan["rows"][2]["target_id"], "rule_check")
        self.assertEqual(plan["rows"][4]["target_id"], "item_weapon")

    def test_javelin_categories_must_not_be_swapped(self):
        inventory = json.loads((ROOT / self.doc["evidence"][2]["path"]).read_bytes())
        units = inventory["units"]["shadowdark:SD:treasure:magic-items:memnons-blazing-javelin"]
        for unit, correct, wrong in [(units[0],"item_magic_item","item_weapon"),
                                    (units[2],"item_weapon","item_magic_item")]:
            row = dict(edge_type="CLASSIFIED_AS", target_id=correct)
            m.check_category(unit, row)
            with self.assertRaisesRegex(ValueError, "Wrong category"):
                m.check_category(unit, dict(row, target_id=wrong))
