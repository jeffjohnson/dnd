"""Check the hand use CAS and the exact registration partition."""
import json
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    sys.path.insert(0, str(ROOT / rel))

from adnd1e_builder import shadowdark_0151 as m


class TestHandUse(unittest.TestCase):
    def setUp(self):
        self.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        self.spec = self.doc["canonical_migration"]
        self.rows = [None] * 2186
        self.rows[1107] = self.spec["updates"][0]["canonical"].copy()
        self.lookup = {r["passage_id"]: r for path in (ROOT / m.BOOKS).glob("*/jsonl/passages.jsonl")
                       for r in map(json.loads, path.read_text().splitlines())}

    def plan(self):
        return m.plan(self.doc, self.rows, self.lookup)

    def test_partition(self):
        ops = self.plan()
        self.assertEqual([x["csv_row"] for x in ops["index"]["additions"]], [2])
        self.assertEqual([x["csv_row"] for x in ops["index"]["pending_additions"]], [3, 4, 5, 6, 7])
        self.assertEqual(len(ops["node_proposals"]), 1)
        self.assertEqual([r["book"] for r in ops["rows"]], ["SD","CS2","SD","CS3","SD","SD","CS2"])

    def test_circular_trigger(self):
        self.assertIn("both hands", self.plan()["rows"][0]["condition"])
        self.rows[1107]["condition"] = "stale"
        with self.assertRaises(ValueError):
            self.plan()

    def test_missing_registration_reference(self):
        self.spec["registrations"][0]["edges_depending_on_it"].pop()
        with self.assertRaises(ValueError):
            self.plan()

    def test_wrong_kind(self):
        self.spec["registrations"][0]["kind"] = "item"
        with self.assertRaises(ValueError):
            self.plan()

    def test_wrong_source(self):
        self.spec["additions"][0]["source_line"] = 2
        with self.assertRaises(ValueError):
            self.plan()

    def test_finesse_input_ownership(self):
        import csv
        with (ROOT / m.EDGE).open() as src:
            rows = list(csv.DictReader(src))
        for finding, correct, wrong in [("hu129", 80, 31), ("hu130", 31, 80)]:
            unit = {"id": finding, "lines": [21]}
            self.assertEqual(m.LOCATORS[2][int(finding[2:]) - 47], correct)
            m.check_finesse(unit, rows[correct - 2])
            with self.assertRaisesRegex(ValueError, "Finesse input mismatch"):
                m.check_finesse(unit, rows[wrong - 2])
