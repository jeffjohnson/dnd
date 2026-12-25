"""Regression & projection tests for DEC-2026-0140 (Packet 003 / SD p.14 shared citations)."""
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
from adnd1e_builder import shadowdark_0140 as m
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry


class Shadowdark0140Tests(unittest.TestCase):
    def test_projection_companions_24_deps_6_nodes_15_scopes_e2e_and_published(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-003 baseline")

        proj = m.project()
        self.assertEqual(proj["projected_assertions"], 2034)
        self.assertEqual(proj["projected_nodes"], 767)
        self.assertEqual(proj["projected_registry_rows"], 1060)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(
            proj["projected_files"][m.EDGE],
            "sha256:7e08633963182d4e0aeba955a6fe9e4f559dd472ad00251aabe4d0a12a4c2365",
        )
        self.assertEqual(proj["affected_endpoints"]["abil_constitution"]["degree_after"], 28)
        self.assertEqual(proj["affected_endpoints"]["rule_hit_points"]["degree_after"], 58)
        self.assertEqual(proj["affected_endpoints"]["exp_level_one"]["degree_after"], 9)
        self.assertEqual(proj["affected_endpoints"]["sys_class"]["degree_after"], 9)
        self.assertEqual(proj["affected_endpoints"]["item_weapon"]["degree_after"], 43)

        for code in ("SD", "CS1", "CS2", "CS3"):
            self.assertEqual(proj["links"][code]["multi_passage_shared_edges"], 0)
            self.assertNotIn("exact_page_entity_match", proj["links"][code]["by_match_status"])

        sem = proj["semantics_and_unrestricted_retrieval"]
        self.assertEqual(sem["direct_dependencies_verified"], 24)
        self.assertEqual(sem["unrestricted_scoped_queries_passed"], 90)
        self.assertEqual(set(sem["unrestricted_six_node_retrieval"]), set(m.UNRESTRICTED_SIX_NODES))
        self.assertEqual(proj["staged_importer_counts"]["Assertion"], 2034)
        self.assertEqual(proj["staged_importer_counts"]["CITATION"], 2034)
        self.assertEqual(len(proj["mechanical_coverage"]), 64)

        if (ROOT / m.REPORTS[0]).exists():
            tests = json.loads((ROOT / m.REPORTS[0]).read_bytes())["test_result"]
        else:
            tests = {"ran": True, "tests": 972, "failures": 0, "errors": 0, "skipped": 39, "passed": True}
        files = m.outputs(proj, tests)
        m.verify_pair(files, proj, tests)
        self.assertEqual(validate_outputs(ROOT, files), [])
        if (ROOT / m.GUPS[0]).exists():
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_negative_controls_reject_missing_companion_bad_locator_stale_before_collision_and_basis(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-003 baseline")

        proj = m.project()
        dummy_tests = {"ran": True, "tests": 972, "failures": 0, "errors": 0, "skipped": 39, "passed": True}
        data = {f.path.relative_to(ROOT): f.content for f in m.outputs(proj, dummy_tests)}

        with self.assertRaisesRegex(ValueError, "Missing required companion"):
            m.verify_joint_e2e(data, proj, drop_companion="DEL")
        with self.assertRaisesRegex(ValueError, "Missing required companion"):
            m.verify_joint_e2e(data, proj, drop_companion="CSV")
        with self.assertRaisesRegex(ValueError, "Stale before-image"):
            m.verify_joint_e2e(data, proj, corrupt_before=True)
        with self.assertRaisesRegex(ValueError, "Wrong original locator"):
            m.verify_joint_e2e(data, proj, bad_locator=True)
        with self.assertRaisesRegex(ValueError, "Wrong OVERRIDES supersession_basis"):
            m.verify_joint_e2e(data, proj, bad_supersession=True)
        with self.assertRaisesRegex(ValueError, "Partial plan"):
            m.verify_joint_e2e(data, proj, partial_plan=True)

        doc, pins, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)

        # Colliding addition rejected
        colliding = [dict(e) for e in graph.edges] + [dict(doc["canonical_migration"]["additions"][0]["row"])]
        with self.assertRaises(ValueError):
            m.plan(doc, colliding, registry, lookup)

        # Altered OVERRIDES supersession_basis rejected in plan()
        bad_doc = deepcopy(doc)
        bad_doc["canonical_migration"]["additions"][2]["row"]["supersession_basis"] = ""
        with self.assertRaisesRegex(ValueError, "OVERRIDES supersession_basis"):
            m.plan(bad_doc, graph.edges, registry, lookup)

        # Changed legacy row (preserved neighbor) rejected in plan()
        mutated_legacy = [dict(e) for e in graph.edges]
        mutated_legacy[82 - 2]["aspect"] = "altered carry limit"
        with self.assertRaisesRegex(ValueError, "Preserved neighbor drift"):
            m.plan(doc, mutated_legacy, registry, lookup)

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORTS[0]).exists():
            self.skipTest("Published r01 companion bundles required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-003 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0140"],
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
