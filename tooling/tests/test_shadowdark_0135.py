"""Regression tests for DEC-2026-0135 (Constitution 1.11, D06 equipment categories, CS2 p. 17 NEW WEAPONS TABLE)."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    p = str(ROOT / rel)
    if p not in sys.path:
        sys.path.insert(0, p)

from adnd1e_builder import shadowdark_0135 as m
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from artifact_io import digest


class Shadowdark0135Tests(unittest.TestCase):
    def test_constitution_1_11_schemas_and_historical_releases(self):
        m.verify_constitution_1_11(ROOT)
        records = m.verify_historical_releases(ROOT)
        self.assertEqual(set(records), {"sd", "cs1", "cs2", "cs3"})
        self.assertEqual(sum(r["counts"]["passages"] for r in records.values()), 1162)

    def test_projection_reprint_paths_15_scopes_and_published_bundle(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-004 baseline")
        proj = m.project()
        self.assertEqual(proj["projected_assertions"], 1998)
        self.assertEqual(proj["preserved_assertions"], 1982)
        self.assertEqual(proj["section_updates"], 9)
        self.assertEqual(proj["direct_additions"], 7)
        self.assertEqual(proj["projected_nodes"], 764)
        self.assertEqual(proj["projected_registry"], 1059)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["links"]["CS2"]["total_edges"], 219)
        self.assertEqual(
            proj["links"]["CS2"]["by_match_status"],
            {"exact_page_embedded": 83, "exact_page_section": 136},
        )
        self.assertTrue(all("exact_page_entity_match" not in v["by_match_status"] for v in proj["links"].values()))
        self.assertEqual(proj["book_scope_and_reprint_verification"]["book_combinations_verified"], 15)
        self.assertEqual(proj["book_scope_and_reprint_verification"]["reprint_paths_verified"], 5)
        self.assertEqual(proj["book_scope_and_reprint_verification"]["reprint_scope_checks"], 75)
        self.assertEqual(proj["staged_importer_counts"]["Assertion"], 1998)
        self.assertEqual(proj["staged_importer_counts"]["Entity"], 764)
        self.assertEqual(proj["staged_importer_counts"]["EVIDENCE"], 269)
        self.assertEqual(len(proj["mechanical_coverage"]), 43)
        self.assertEqual(len(proj["expected_removal_tests"]), 39)
        if (ROOT / m.REPORT).exists():
            tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
            files = m.outputs(proj, tests)
            m.verify_bundle(files, proj, tests)
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_negative_controls_reject_tampering(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261224-004 baseline")
        doc, pins, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)

        # Bad before-image must fail closed
        bad_before = deepcopy(doc)
        bad_before["canonical_migration"]["updates"][0]["before"]["section"] = "WRONG"
        with self.assertRaisesRegex(ValueError, "Before-image drift"):
            m.plan(bad_before, graph.edges, registry, lookup)

        # Tampered condition without matching ID must fail closed
        bad_cond = deepcopy(doc)
        bad_cond["canonical_migration"]["additions"][-1]["row"]["condition"] = "when stepped on in ground"
        with self.assertRaises(ValueError):
            m.plan(bad_cond, graph.edges, registry, lookup)

        # Missing addition must fail closed
        missing_add = deepcopy(doc)
        missing_add["canonical_migration"]["additions"].pop()
        with self.assertRaisesRegex(ValueError, "Expected 9 updates and 7 additions"):
            m.plan(missing_add, graph.edges, registry, lookup)

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r01 bundle required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-004 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0135"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            outputs.append(res.stdout)
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[1], outputs[2])


if __name__ == "__main__":
    unittest.main()
