"""Regression & projection tests for DEC-2026-0141 (2 unclassified SD magic items + conditional mirror exclusion)."""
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
from adnd1e_builder import shadowdark_0141 as m
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry


class Shadowdark0141Tests(unittest.TestCase):
    def test_projection_97_items_45_queries_90_endpoints_e2e_and_published(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-004 baseline")

        proj = m.project()
        self.assertEqual(proj["projected_assertions"], 2037)
        self.assertEqual(proj["projected_nodes"], 769)
        self.assertEqual(proj["projected_registry_rows"], 1060)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["projected_files"][m.EDGE], m.EXPECTED_EDGES_SHA)
        self.assertEqual(proj["affected_endpoints"]["item_magic_item"]["degree_after"], 140)
        self.assertEqual(proj["affected_endpoints"]["item_mirror_of_mischief"]["degree_after"], 2)
        self.assertEqual(proj["affected_endpoints"]["item_potion_of_forgetfulness"]["degree_after"], 1)

        for code in ("SD", "CS1", "CS2", "CS3"):
            self.assertEqual(proj["links"][code]["multi_passage_shared_edges"], 0)
            self.assertNotIn("exact_page_entity_match", proj["links"][code]["by_match_status"])
        self.assertEqual(proj["links"]["SD"]["total_edges"], 1447)

        sem = proj["semantics_and_unrestricted_retrieval"]
        self.assertEqual(sem["sd_item_passages_verified"], 97)
        self.assertEqual(sem["classified_as_magic_item_total"], 99)
        self.assertEqual(sem["direct_dependencies_verified"], 3)
        self.assertEqual(sem["unrestricted_scoped_queries_passed"], 45)
        self.assertEqual(sem["endpoint_checks_verified"], 90)
        self.assertTrue(sem["house_ale_degree_zero_preserved"])

        self.assertEqual(proj["staged_importer_counts"]["Assertion"], 2037)
        self.assertEqual(proj["staged_importer_counts"]["CITATION"], 2037)
        self.assertEqual(proj["staged_importer_counts"]["Entity"], 769)
        self.assertEqual(proj["staged_importer_counts"]["EVIDENCE"], 269)
        self.assertEqual(len(proj["mechanical_coverage"]), 14)

        mm07_entry = next(e for e in proj["mechanical_coverage"] if e["finding_id"] == "mm07")
        self.assertEqual(mm07_entry["disposition"], "proposed")
        self.assertEqual(mm07_entry["references"], [m.ADD_MIRROR_EXC])
        self.assertTrue(mm07_entry.get("analyst_disposition_corrected"))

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

    def test_negative_controls_reject_bad_activations_missing_rows_wrong_condition_and_altered_legacy(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-004 baseline")

        proj = m.project()
        dummy_tests = {"ran": True, "tests": 972, "failures": 0, "errors": 0, "skipped": 39, "passed": True}
        data = {f.path.relative_to(ROOT): f.content for f in m.outputs(proj, dummy_tests)}

        with self.assertRaisesRegex(ValueError, "Partial registered activation rejected"):
            m.verify_e2e(data, proj, drop_activation=True)
        with self.assertRaisesRegex(ValueError, "Stale activation degree rejected"):
            m.verify_e2e(data, proj, stale_activation_degree=True)
        with self.assertRaisesRegex(ValueError, "Duplicate registration rejected"):
            m.verify_e2e(data, proj, duplicate_registration=True)
        with self.assertRaisesRegex(ValueError, "Incomplete 3-row CSV rejected"):
            m.verify_e2e(data, proj, drop_classification=True)
        with self.assertRaisesRegex(ValueError, "Incomplete 3-row CSV rejected"):
            m.verify_e2e(data, proj, drop_exclusion=True)
        with self.assertRaisesRegex(ValueError, "Missing or overbroad mirror exclusion rejected"):
            m.verify_e2e(data, proj, bad_exclusion_condition=True)
        with self.assertRaisesRegex(ValueError, "E2E projected hash mismatch"):
            m.verify_e2e(data, proj, alter_legacy_row=True)

        doc, pins, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)

        # Colliding addition rejected
        colliding = [dict(e) for e in graph.edges] + [dict(doc["canonical_migration"]["additions"][0]["row"])]
        with self.assertRaises(ValueError):
            m.plan(doc, colliding, registry, lookup)

        # Wrong exclusion condition rejected in plan()
        bad_doc = deepcopy(doc)
        bad_doc["canonical_migration"]["additions"][2]["row"]["condition"] = "always"
        with self.assertRaises(ValueError):
            m.plan(bad_doc, graph.edges, registry, lookup)

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r01 bundle required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-004 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0141"],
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
