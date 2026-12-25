"""Regression tests for DEC-2026-0136 (CS2 p. 17 shuriken speed living-creature condition identity replacement)."""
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

from adnd1e_builder import shadowdark_0136 as m
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from artifact_io import digest


class Shadowdark0136Tests(unittest.TestCase):
    def test_projection_39_paths_15_scopes_shuriken_applicability_and_bundle(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-005 baseline")
        proj = m.project()
        self.assertEqual(proj["projected_assertions"], 1998)
        self.assertEqual(proj["preserved_assertions"], 1997)
        self.assertEqual(proj["replaced_assertions"], 1)
        self.assertEqual(proj["retired_assertions"], 1)
        self.assertEqual(proj["direct_additions"], 0)
        self.assertEqual(proj["projected_nodes"], 764)
        self.assertEqual(proj["projected_registry"], 1059)
        self.assertEqual(proj["affected_endpoints"], {})
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["projected_files"][m.EDGE], m.EXPECTED_EDGES_SHA)
        self.assertEqual(proj["projected_files"][m.NODES], proj["baseline_files"][m.NODES])
        self.assertEqual(proj["projected_files"][m.REG], proj["baseline_files"][m.REG])
        self.assertEqual(proj["before_after_id_map"], {m.OLD_AID: m.NEW_AID})
        self.assertEqual(proj["preserve_contact_damage_id"], m.CONTACT_AID)
        self.assertEqual(proj["links"]["CS2"]["total_edges"], 219)
        self.assertEqual(
            proj["links"]["CS2"]["by_match_status"],
            {"exact_page_embedded": 83, "exact_page_section": 136},
        )
        self.assertTrue(all("exact_page_entity_match" not in v["by_match_status"] for v in proj["links"].values()))
        scope = proj["book_scope_and_reprint_verification"]
        self.assertEqual(scope["book_combinations_verified"], 15)
        self.assertEqual(scope["mapped_paths_verified"], 39)
        self.assertEqual(scope["scoped_path_checks"], 585)
        self.assertEqual(scope["reprint_paths_verified"], 5)
        self.assertEqual(scope["reprint_scope_checks"], 75)
        app = scope["shuriken_applicability_verified"]
        self.assertTrue(app["living_stepper_triggers_both"])
        self.assertTrue(app["nonliving_stepper_excluded"])
        self.assertTrue(app["no_step_excluded"])
        self.assertTrue(app["ordinary_thrown_attack_independent"])
        self.assertTrue(app["cs2_disabled_exposes_neither"])
        self.assertEqual(proj["staged_importer_counts"]["Assertion"], 1998)
        self.assertEqual(proj["staged_importer_counts"]["Entity"], 764)
        self.assertEqual(proj["staged_importer_counts"]["EVIDENCE"], 269)
        self.assertEqual(proj["staged_importer_counts"]["citation_defects"], 0)
        self.assertEqual(proj["staged_importer_counts"]["semantic_warnings"], 0)
        self.assertEqual(len(proj["mechanical_coverage"]), 42)
        self.assertEqual(len(proj["expected_removal_tests"]), 39)
        if (ROOT / m.REPORT).exists():
            tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
            files = m.outputs(proj, tests)
            m.verify_bundle(files, proj, tests)
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_negative_controls_reject_tampering_and_collisions(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261224-005 baseline")
        doc, pins, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)

        # 1. Stale before-image must fail closed
        bad_before = deepcopy(doc)
        bad_before["canonical_migration"]["updates"][0]["before"]["condition"] = "stale condition"
        with self.assertRaisesRegex(ValueError, "Before-image drift"):
            m.plan(bad_before, graph.edges, registry, lookup)

        # 2. Unrelated field change (e.g., section) must fail closed
        bad_sec = deepcopy(doc)
        bad_sec["canonical_migration"]["updates"][0]["after"]["section"] = "NEW WEAPONS TABLE"
        with self.assertRaisesRegex(ValueError, "Unexpected field delta"):
            m.plan(bad_sec, graph.edges, registry, lookup)

        # 3. Colliding successor key already present in canonical edges must fail closed
        colliding_edges = [dict(r) for r in graph.edges]
        colliding_edges.append(dict(doc["canonical_migration"]["updates"][0]["after"]))
        with self.assertRaisesRegex(ValueError, "collides"):
            m.plan(doc, colliding_edges, registry, lookup)

        # 4. Altered or missing contact damage sibling at L1999 must fail closed
        broken_sibling = [dict(r) for r in graph.edges]
        broken_sibling[1999 - 2]["condition"] = "when stepped on in ground"
        with self.assertRaisesRegex(ValueError, "Contact damage sibling missing"):
            m.plan(doc, broken_sibling, registry, lookup)

        # 5. Reordered row at L1789 must fail closed
        swapped = [dict(r) for r in graph.edges]
        swapped[1789 - 2], swapped[1788 - 2] = swapped[1788 - 2], swapped[1789 - 2]
        with self.assertRaisesRegex(ValueError, "Before-image drift"):
            m.plan(doc, swapped, registry, lookup)

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r01 bundle required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-005 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0136"],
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
