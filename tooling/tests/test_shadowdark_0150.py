"""Decision-level regression checks for the Core armor table."""
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0150 as m


class ArmorTable(unittest.TestCase):
    def setUp(self):
        self.changes = yaml.safe_load((ROOT / m.DEC).read_bytes())["canonical_migration"]["additions"]

    def test_approved(self):
        m.validate_armor(self.changes)
        self.assertEqual([m.aid(x["row"]) for x in self.changes],
                         [x["assertion_id"] for x in self.changes])

    def test_missing(self):
        for i in range(len(self.changes)):
            with self.subTest(i=i), self.assertRaises(ValueError):
                m.validate_armor(self.changes[:i] + self.changes[i+1:])

    def test_wrong_procedure(self):
        for i, field, wrong in [
            (0, "target_id", "item_gear"), (4, "target_id", "item_plate_mail"),
            (7, "condition", "on swim checks"), (9, "target_id", "rule_check"),
            (11, "edge_type", "EXCLUDES"), (12, "edge_type", "MODIFIES"),
            (13, "polarity", "worsens"), (14, "condition", ""),
        ]:
            with self.subTest(i=i), self.assertRaises(ValueError):
                changes = list(self.changes)
                changes[i] = dict(changes[i], row={**changes[i]["row"], field: wrong})
                m.validate_armor(changes)

    def test_occupancy_is_tracked(self):
        reason, note = m.exclusion(dict(id="ar031"))
        self.assertEqual(reason, "out_of_scope")
        self.assertIn("SD-HAND-USE", note)
