"""DEC-2026-0126 projection, authority and negative controls."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
for path in ("common", "builder/src", "integrator/src"):
    sys.path.insert(0, str(ROOT / "tooling" / path))

from adnd1e_builder import shadowdark_0126 as m
from artifact_io import PublicationError, validate_outputs


class EncounterMigration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paths = m.CanonicalPaths(ROOT, "shadowdark")
        cls.doc = yaml.safe_load((ROOT / m.DEC).read_bytes())
        cls.migration = cls.doc["canonical_migration"]
        cls.graph = m.CanonicalGraph.load(cls.paths)
        cls.registry = m.Registry.load(cls.paths.registry)
        cls.scope = cls.doc["mechanical_coverage"]["primary"]
        cls.lookup = {p["passage_id"]: p for b in ("cs2", "cs3")
                      for p in map(json.loads, (ROOT / m.BOOKS / b / "jsonl/passages.jsonl").read_bytes().splitlines())
                      if p["passage_id"] in cls.scope}
        inv = json.loads((ROOT / cls.doc["mechanical_coverage"]["analyst_inventory"]["path"]).read_bytes())
        cls.findings = {f["id"]: (pid, f) for pid, fs in inv["units"].items() for f in fs}
        cls.baseline = len(cls.graph.edges) == 1967

    def test_exact_delta_or_baseline(self):
        if self.baseline:
            pr = m.project()
            records, rows, _, coverage, report = pr
            self.assertEqual(len(report["projected_snapshots"]["files"]), 13)
            self.assertEqual(len(coverage), 55)
            self.assertEqual(report["candidate_review"]["nonblank_lines"], 48)
            self.assertEqual(len(report["expected_removal_tests"]), 25)
            self.assertEqual(len(set(e["remove_assertion"] for e in report["expected_removal_tests"])), 25)
            self.assertEqual(report["projected_registry"], 1059)
            self.assertEqual(report["projected_nodes"], 764)
            self.assertEqual(report["enabled_book_sets"], 15)
            self.assertEqual([r["row"] for r in records], rows)
            if (ROOT / m.GUP).exists():
                tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
                files = m.outputs(pr, tests)
                self.assertEqual(validate_outputs(ROOT, files), [])
                for output in files:
                    self.assertEqual(output.path.read_bytes(), output.content)
        else:
            report = json.loads((ROOT / m.REPORT).read_bytes())
            # Later exact removals shift offsets. Preserve every row and its relative order.
            expected = [e["row"] for e in report["additions"]]
            ids = set(map(m.aid, expected))
            self.assertEqual([r for r in self.graph.edges if m.aid(r) in ids], expected)
            self.assertTrue(self.migration["nodes"].keys() <= self.registry.ids)

    def test_no_partial_or_fabricated_changes(self):
        if not self.baseline:
            self.skipTest("Mutation controls require INT-20261223-001")
        for key, value in (("condition", "always"), ("target_id", "rule_death"), ("line", 1)):
            bad = deepcopy(self.migration)
            bad["dependencies"][-1][key] = value
            with self.assertRaisesRegex(ValueError, "Unapproved"):
                m.compile_rows(bad, self.registry, self.lookup, self.findings)
        rows = [e["row"] for e in m.compile_rows(self.migration, self.registry, self.lookup, self.findings)]
        for index in range(25):
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                m.append(self.graph, self.registry, rows[:index]+rows[index+1:], self.migration["nodes"])

    def test_duplicate_identity(self):
        if not self.baseline:
            self.skipTest("Identity controls require INT-20261223-001")
        registry = deepcopy(self.registry)
        registry.add(dict(id="rule_other", label="Setting Up A Bout"))
        with self.assertRaisesRegex(ValueError, "rule_setting_up_a_bout"):
            m.compile_rows(self.migration, registry, self.lookup, self.findings)

    def test_stale_authority(self):
        with self.assertRaises(PublicationError):
            m.verify_inputs(ROOT, {str(m.DEC): "sha256:" + "0"*64})
