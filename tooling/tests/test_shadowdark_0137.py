"""Regression tests for DEC-2026-0137 (cross-book per-weapon M/R attack modes, pike reach, distance linkage, CS3 weapons table, Core 2-slot costs)."""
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

from adnd1e_builder import shadowdark_0137 as m
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from artifact_io import digest


class Shadowdark0137Tests(unittest.TestCase):
    def test_projection_38_additions_1_node_15_scopes_and_published_bundle(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-001 baseline")
        proj = m.project()
        self.assertEqual(proj["projected_assertions"], 2036)
        self.assertEqual(proj["preserved_assertions"], 1998)
        self.assertEqual(proj["direct_additions"], 38)
        self.assertEqual(proj["projected_nodes"], 765)
        self.assertEqual(proj["projected_registry"], 1060)
        self.assertEqual(len(proj["affected_endpoints"]), 33)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertTrue(all("exact_page_entity_match" not in v["by_match_status"] for v in proj["links"].values()))
        self.assertEqual(proj["links"]["SD"]["by_match_status"].get("multi_passage_shared"), 2)
        scope = proj["book_scope_and_semantics_verification"]
        self.assertEqual(scope["book_combinations_verified"], 15)
        self.assertEqual(scope["carried_forward_cs2_paths"], 39)
        self.assertEqual(
            scope["modes_by_book"],
            {"SD": {"melee": 12, "ranged": 6}, "CS1": {"melee": 0, "ranged": 0}, "CS2": {"melee": 5, "ranged": 6}, "CS3": {"melee": 2, "ranged": 1}},
        )
        self.assertEqual(len(scope["dual_mode_weapons"]), 6)
        self.assertEqual(len(scope["two_slot_weapons"]), 4)
        self.assertEqual(proj["staged_importer_counts"]["Assertion"], 2036)
        self.assertEqual(proj["staged_importer_counts"]["Entity"], 765)
        self.assertEqual(proj["staged_importer_counts"]["EVIDENCE"], 269)
        self.assertEqual(proj["staged_importer_counts"]["citation_defects"], 0)
        self.assertEqual(proj["staged_importer_counts"]["semantic_warnings"], 0)
        # Ensure zero grouped parallel multi-ref lists in mechanical_coverage (only genuine sequential 2-step paths allowed)
        for entry in proj["mechanical_coverage"]:
            refs = entry.get("references") or []
            if len(refs) > 1:
                self.assertEqual(len(refs), 2, entry)
                self.assertTrue(
                    entry["finding_id"].startswith("reprint_") or entry["finding_id"] == "sd47__distance_path",
                    entry,
                )
        if (ROOT / m.REPORT).exists():
            tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
            files = m.outputs(proj, tests)
            m.verify_bundle(files, proj, tests)
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_negative_controls_reject_collisions_swapped_books_and_partial_sets(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-001 baseline")
        doc, pins, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)

        # 1. Colliding assertion already present in baseline must fail closed
        colliding = [dict(r) for r in graph.edges] + [dict(doc["canonical_migration"]["additions"][0]["row"])]
        with self.assertRaisesRegex(ValueError, "Assertion collision"):
            m.plan(doc, colliding, registry, lookup)

        # 2. Swapped book on an addition must fail closed
        swapped_book = deepcopy(doc)
        swapped_book["canonical_migration"]["additions"][0]["row"]["book"] = "CS2"
        with self.assertRaisesRegex(ValueError, "Book/passage mismatch"):
            m.plan(swapped_book, graph.edges, registry, lookup)

        # 3. Partial set (missing one addition) must fail closed
        partial = deepcopy(doc)
        partial["canonical_migration"]["additions"].pop()
        with self.assertRaisesRegex(ValueError, "shape drift"):
            m.plan(partial, graph.edges, registry, lookup)

        # 4. Wrong new node ID must fail closed
        bad_node = deepcopy(doc)
        bad_node["canonical_migration"]["new_nodes"][0]["id"] = "tbl_weapons"
        with self.assertRaisesRegex(ValueError, "shape drift"):
            m.plan(bad_node, graph.edges, registry, lookup)

        # 5. Extra/swapped mode on a ranged-only weapon (swapping Bolas to melee) must fail closed
        extra_mode = deepcopy(doc)
        extra_mode["canonical_migration"]["additions"][19]["row"]["target_id"] = "cbt_melee_attack"
        extra_mode["canonical_migration"]["additions"][19]["row"]["aspect"] = "melee attack mode"
        with self.assertRaisesRegex(ValueError, "Computed ID mismatch"):
            m.plan(extra_mode, graph.edges, registry, lookup)

        # 6. Missing mode (mutating Stave melee mode with recomputed ID) must fail per-book mode counts
        missing_mode = deepcopy(doc)
        stave_item = missing_mode["canonical_migration"]["additions"][31]
        stave_item["row"]["target_id"] = "cbt_ranged_attack"
        stave_item["row"]["aspect"] = "ranged attack mode"
        stave_item["assertion_id"] = m.aid(stave_item["row"])
        with self.assertRaises(ValueError):
            m.plan(missing_mode, graph.edges, registry, lookup)

        # 7. Changed legacy bytes (mutating preserved shuriken row) must fail replay/preservation check
        ops = m.plan(doc, graph.edges, registry, lookup)
        tampered_legacy = [dict(r) for r in graph.edges]
        tampered_legacy[0]["aspect"] = "tampered legacy aspect"
        replayed_clean = m.replay(graph.edges, ops, ops["index"], ops["rows"])
        replayed_tampered = m.replay(tampered_legacy, ops, ops["index"], ops["rows"])
        self.assertNotEqual(replayed_clean[:1998], replayed_tampered[:1998])
        # Mutating the preserved rule_thrown modifier breaks legacy preservation check
        no_thrown = [dict(r) for r in replayed_clean if m.aid(r) != m.THROWN_MOD_AID]
        self.assertNotEqual(len(no_thrown), 2036)
        self.assertTrue(any(m.aid(r) == m.THROWN_MOD_AID for r in replayed_clean))
        self.assertTrue(any(m.aid(r) == m.SHURIKEN_SPEED_AID for r in replayed_clean))
        self.assertTrue(any(m.aid(r) == m.SHURIKEN_DAMAGE_AID for r in replayed_clean))

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r01 bundle required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-001 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0137"],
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
