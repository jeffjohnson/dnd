"""Regression tests for DEC-2026-0139 (SD p. 137 TAVERN DRINKS TABLE companion DEL + CSV plans)."""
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

from adnd1e_builder import shadowdark_0139 as m
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from artifact_io import digest


class Shadowdark0139Tests(unittest.TestCase):
    def test_projection_companions_14_deps_15_scopes_e2e_and_published_bundles(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-002 baseline")
        proj = m.project()
        self.assertEqual(proj["gup_ids"], ["GUP-MIG-DEC-2026-0139-CSV-r01", "GUP-MIG-DEC-2026-0139-DEL-r01"])
        self.assertEqual(proj["projected_assertions"], 2031)
        self.assertEqual(proj["preserved_assertions"], 2027)
        self.assertEqual(proj["removals_count"], 9)
        self.assertEqual(proj["additions_count"], 4)
        self.assertEqual(proj["projected_nodes"], 767)
        self.assertEqual(proj["projected_registry"], 1060)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["projected_files"][m.EDGE], m.EXPECTED_EDGES_SHA)
        self.assertEqual(proj["affected_endpoints"]["item_gear"]["degree_after"], 13)
        self.assertEqual(proj["affected_endpoints"]["item_clear_spirits"]["degree_after"], 1)
        self.assertEqual(proj["affected_endpoints"]["item_autumn_mead"]["degree_after"], 1)
        self.assertEqual(len(proj["affected_endpoints"]), 15)
        self.assertTrue(all("exact_page_entity_match" not in v["by_match_status"] for v in proj["links"].values()))
        self.assertEqual(proj["links"]["SD"]["by_match_status"].get("multi_passage_shared"), 2)

        scope = proj["book_scope_and_semantics_verification"]
        self.assertEqual(scope["book_combinations_verified"], 15)
        self.assertEqual(scope["direct_dependencies_verified"], 14)
        self.assertEqual(scope["endpoint_checks_verified"], 420)
        self.assertEqual(scope["removed_item_gear_absent"], 9)
        self.assertEqual(scope["sd_p34_item_gear_preserved"], 5)
        self.assertTrue(scope["house_ale_degree_zero_preserved"])

        self.assertEqual(proj["staged_importer_counts"]["Assertion"], 2031)
        self.assertEqual(proj["staged_importer_counts"]["Entity"], 767)
        self.assertEqual(proj["staged_importer_counts"]["EVIDENCE"], 269)
        self.assertEqual(proj["staged_importer_counts"]["citation_defects"], 0)
        self.assertEqual(proj["staged_importer_counts"]["semantic_warnings"], 0)
        self.assertEqual(len(proj["mechanical_coverage"]), 38)
        self.assertEqual(len(proj["expected_removal_tests"]), 14)
        self.assertEqual(len(proj["rejected_classification_checks"]), 9)

        dummy_tests = {"ran": True, "tests": 972, "failures": 0, "errors": 0, "skipped": 39, "passed": True}
        tests = json.loads((ROOT / m.REPORTS[0]).read_bytes())["test_result"] if (ROOT / m.REPORTS[0]).exists() else dummy_tests
        files = m.outputs(proj, tests)
        m.verify_pair(files, proj, tests)
        if (ROOT / m.REPORTS[0]).exists():
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_negative_controls_reject_missing_companion_wrong_before_dup_reg_and_partial_activation(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-002 baseline")
        proj = m.project()
        dummy_tests = {"ran": True, "tests": 972, "failures": 0, "errors": 0, "skipped": 39, "passed": True}
        data = {f.path.relative_to(ROOT): f.content for f in m.outputs(proj, dummy_tests)}

        # 1. Missing companion rejected
        with self.assertRaisesRegex(ValueError, "Missing required companion"):
            m.verify_joint_e2e(data, proj, drop_companion="DEL")
        with self.assertRaisesRegex(ValueError, "Missing required companion"):
            m.verify_joint_e2e(data, proj, drop_companion="CSV")

        # 2. Corrupted before-image rejected by direct v1 precondition check
        with self.assertRaisesRegex(ValueError, "Corrupted before-image"):
            m.verify_joint_e2e(data, proj, corrupt_before_row=291)

        # 3. Duplicate registration of already-registered degree-0 node rejected
        with self.assertRaisesRegex(ValueError, "Duplicate registration"):
            m.verify_joint_e2e(data, proj, duplicate_registration=True)

        # 4. Partial activation (missing one of the two registered activations) rejected
        with self.assertRaisesRegex(ValueError, "Partial registered activation"):
            m.verify_joint_e2e(data, proj, drop_activation=True)

        # 5. Tampered removal before-image or colliding addition rejected by plan()
        doc, pins, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)

        bad_removal = deepcopy(doc)
        bad_removal["canonical_migration"]["removals"][0]["before"]["aspect"] = "wrong aspect"
        with self.assertRaisesRegex(ValueError, "Removal before-image drift"):
            m.plan(bad_removal, graph.edges, registry, lookup)

        colliding = [dict(r) for r in graph.edges] + [dict(doc["canonical_migration"]["additions"][0]["row"])]
        with self.assertRaises(ValueError):
            m.plan(doc, colliding, registry, lookup)

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORTS[0]).exists():
            self.skipTest("Published r01 companion bundles required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-002 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0139"],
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
