"""Regression & projection tests for DEC-2026-0142 (SD pp. 34-35 Basic Gear, ammunition, exceptions & caltrops)."""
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

from artifact_io import digest, validate_outputs
from adnd1e_builder import shadowdark_0142 as m
from adnd1e_integrator.integrate import IntegrationError


class Shadowdark0142Tests(unittest.TestCase):
    def test_projection_420_queries_750_endpoints_real_11_reg_apply_and_published(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-005 baseline")

        proj = m.project()
        self.assertEqual(proj["projected_assertions"], 2059)
        self.assertEqual(proj["projected_nodes"], 780)
        self.assertEqual(proj["projected_registry_rows"], 1071)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["projected_files"][m.EDGE], m.EXPECTED_EDGES_SHA)
        self.assertEqual(proj["affected_endpoints"]["item_gear"]["degree_after"], 26)
        self.assertEqual(proj["affected_endpoints"]["item_typical_clothing"]["degree_after"], 1)

        for code in ("SD", "CS1", "CS2", "CS3"):
            self.assertEqual(proj["links"][code]["multi_passage_shared_edges"], 0)
            self.assertNotIn("exact_page_entity_match", proj["links"][code]["by_match_status"])

        sem = proj["semantics_and_unrestricted_retrieval"]
        self.assertEqual(sem["basic_gear_classified_count"], 18)
        self.assertTrue(sem["typical_clothing_unclassified"])
        self.assertEqual(sem["unrestricted_scoped_queries_passed"], 420)
        self.assertEqual(sem["endpoint_checks_verified"], 750)
        self.assertTrue(sem["house_ale_degree_zero_preserved"])
        self.assertTrue(sem["mundane_vs_magical_mirror_distinct"])

        self.assertEqual(proj["staged_importer_counts"]["Assertion"], 2059)
        self.assertEqual(proj["staged_importer_counts"]["CITATION"], 2059)
        self.assertEqual(proj["staged_importer_counts"]["Entity"], 780)
        self.assertEqual(proj["staged_importer_counts"]["EVIDENCE"], 269)
        self.assertEqual(len(proj["expected_removal_tests"]), 34)

        if (ROOT / m.REPORT).exists():
            tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
        else:
            tests = {"ran": True, "tests": 972, "failures": 0, "errors": 0, "skipped": 39, "passed": True}
        files = m.outputs(proj, tests)
        m.verify_bundle_outputs(files, proj, tests)
        self.assertEqual(validate_outputs(ROOT, files), [])
        if (ROOT / m.GUP).exists():
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_negative_controls_reject_stale_before_missing_reg_wrong_partition_and_lost_refs(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-005 baseline")

        proj = m.project()
        dummy_tests = {"ran": True, "tests": 972, "failures": 0, "errors": 0, "skipped": 39, "passed": True}
        data = {f.path.relative_to(ROOT): f.content for f in m.outputs(proj, dummy_tests)}

        # 1. Stale before-image on CAS update rejected by real integrate()
        with self.assertRaises(IntegrationError):
            m.verify_integrator_e2e(data[m.GUP], data[m.CSV], data[m.REPORT], proj, corrupt_live_before=True)

        # 2. Missing registration (only 10 of 11): rejected by verify_bundle count mismatch AND by real integrate()
        full_reg = m._registration_review_stub(proj["node_proposals"])["node_registry_decisions"]
        verdict, _, _ = m.verify_integrator_e2e(
            data[m.GUP], data[m.CSV], data[m.REPORT], proj,
            override_node_decisions=full_reg[:-1],
            override_node_count=11,
            run_apply=False,
        )
        self.assertTrue(verdict.blocking_failures)
        with self.assertRaises(IntegrationError):
            m.verify_integrator_e2e(
                data[m.GUP], data[m.CSV], data[m.REPORT], proj,
                override_node_decisions=full_reg[:-1],
                override_node_count=10,
                run_apply=True,
            )

        # 3. Wrong partition (moving row 10 [item_arrows] into ordinary additions) rejected by partition check & integrate()
        bad_idx = deepcopy(proj["operations"]["index"])
        moved = bad_idx["pending_additions"].pop(0)
        bad_idx["additions"].append(moved)
        with self.assertRaises(ValueError):
            m._validate_partition(proj["operations"]["rows"], bad_idx, set(m.NEW_NODE_IDS))
        with self.assertRaises(IntegrationError):
            m.verify_integrator_e2e(
                data[m.GUP], data[m.CSV], data[m.REPORT], proj,
                override_index=bad_idx,
                run_apply=True,
            )

        # 4. Stale / lost ref rejected by replay(), and wrong canonical_row rejected by both replay() and standard integrate()
        bad_idx2 = deepcopy(proj["operations"]["index"])
        bad_idx2["updates"][1]["ref"] = "0" * 64
        with self.assertRaises(ValueError):
            m.replay(
                m.CanonicalGraph.load(m.CanonicalPaths(ROOT, "shadowdark")).edges,
                proj["operations"],
                bad_idx2,
                proj["operations"]["rows"],
            )
        bad_idx3 = deepcopy(proj["operations"]["index"])
        bad_idx3["updates"][1]["canonical_row"] = 347
        with self.assertRaises(ValueError):
            m.replay(
                m.CanonicalGraph.load(m.CanonicalPaths(ROOT, "shadowdark")).edges,
                proj["operations"],
                bad_idx3,
                proj["operations"]["rows"],
            )
        with self.assertRaises(IntegrationError):
            m.verify_integrator_e2e(
                data[m.GUP], data[m.CSV], data[m.REPORT], proj,
                override_index=bad_idx3,
                run_apply=True,
            )

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r01 bundle required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-005 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0142"],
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
