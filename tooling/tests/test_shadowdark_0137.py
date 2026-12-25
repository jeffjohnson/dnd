"""Regression tests for DEC-2026-0137 / DEC-2026-0138 r02 (Option A1 row permutation, real registration verify_bundle & isolated apply, 15 scopes, negative controls)."""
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
from adnd1e_integrator.integrate import IntegrationError
from artifact_io import digest


class Shadowdark0137Tests(unittest.TestCase):
    def test_projection_r02_a1_order_real_registration_e2e_and_published_bundle(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-001 baseline")
        proj = m.project()
        self.assertEqual(proj["gup_id"], "GUP-MIG-DEC-2026-0137-r02")
        self.assertEqual(proj["revision"], 2)
        self.assertEqual(proj["supersedes"], "GUP-MIG-DEC-2026-0137-r01")
        self.assertEqual(proj["projected_assertions"], 2036)
        self.assertEqual(proj["preserved_assertions"], 1998)
        self.assertEqual(proj["direct_additions"], 37)
        self.assertEqual(proj["pending_additions"], 1)
        self.assertEqual(proj["total_additions"], 38)
        self.assertEqual(proj["projected_nodes"], 765)
        self.assertEqual(proj["projected_registry"], 1060)
        self.assertEqual(len(proj["affected_endpoints"]), 33)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(
            proj["edge_csv_checksum"],
            "sha256:ec736ff5bcc6542f30a0c190dfbf116db70a07c32500b7510463108b1b6047d2",
        )
        self.assertEqual(
            proj["projected_files"][m.EDGE],
            "sha256:85133f7f1b4dbb0c15806834b268bb2a7d6e56ea09cbfd3fbadd2c64a0cbd77c",
        )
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
        # Ensure zero grouped parallel multi-ref lists in mechanical_coverage
        for entry in proj["mechanical_coverage"]:
            refs = entry.get("references") or []
            if len(refs) > 1:
                self.assertEqual(len(refs), 2, entry)
                self.assertTrue(
                    entry["finding_id"].startswith("reprint_") or entry["finding_id"] == "sd47__distance_path",
                    entry,
                )

        # Always run real staged verify_bundle + isolated integrate() with real tbl_new_gear_weapons registration
        dummy_tests = {"ran": True, "tests": 972, "failures": 0, "errors": 0, "skipped": 39, "passed": True}
        tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"] if (ROOT / m.REPORT).exists() else dummy_tests
        files = m.outputs(proj, tests)
        m.verify_bundle(files, proj, tests)
        if (ROOT / m.REPORT).exists():
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_real_registration_negative_controls_reject_ordinary_missing_false_dep_and_bad_order(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-001 baseline")
        proj = m.project()
        dummy_tests = {"ran": True, "tests": 972, "failures": 0, "errors": 0, "skipped": 39, "passed": True}
        files = {f.path.relative_to(ROOT): f.content for f in m.outputs(proj, dummy_tests)}
        gup_bytes, csv_bytes = files[m.GUP], files[m.CSV]
        ops = proj["operations"]

        # 1. Ordinary classification of row 38 (tbl_new_gear_weapons in additions) must fail verify_bundle
        all_ordinary_oi = {
            "additions": [{"csv_row": a["csv_row"], "ref": a["ref"]} for a in ops["additions"]],
            "pending_additions": [],
            "updates": [],
        }
        v_ord, _, _ = m.verify_integrator_e2e(gup_bytes, csv_bytes, proj, override_index=all_ordinary_oi, run_apply=False)
        self.assertTrue(v_ord.blocking_failures)
        self.assertTrue(any("pending_additions" in c.detail for c in v_ord.blocking_failures))
        with self.assertRaisesRegex(ValueError, "Ordinary row depends on registered node"):
            m.validate_row_classification(ops["rows"], all_ordinary_oi, {m.NEW_NODE_ID})

        # 2. Missing registration (0 registrations, node_operations.count 0) must fail isolated integrate() (invariant 1)
        with self.assertRaises(IntegrationError):
            m.verify_integrator_e2e(
                gup_bytes, csv_bytes, proj,
                override_node_decisions=[],
                override_node_count=0,
                run_apply=True,
            )

        # 3. False dependency (placing independent Core 2-slot row 35 into pending_additions) must fail classification gate
        false_dep_oi = {
            "additions": [e for e in ops["index"]["additions"] if e["csv_row"] != 35],
            "pending_additions": [
                {"csv_row": 35, "ref": ops["additions"][34]["ref"]},
                {"csv_row": 38, "ref": m.PENDING_AID},
            ],
            "updates": [],
        }
        with self.assertRaisesRegex(ValueError, "False pending dependency"):
            m.validate_row_classification(ops["rows"], false_dep_oi, {m.NEW_NODE_ID})

        # 4. Wrong ordering (r01 order [1..38] instead of A1 [1..34, 36, 37, 38, 35]) must fail plan()
        doc, doc_supp, pins, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
        bad_order = deepcopy(doc_supp)
        bad_order["successor"]["r01_csv_rows_in_r02_order"] = list(range(1, 39))
        with self.assertRaisesRegex(ValueError, "shape drift"):
            m.plan(doc, bad_order, graph.edges, registry, lookup)

    def test_negative_controls_reject_collisions_swapped_books_partial_sets_and_legacy_drift(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-001 baseline")
        doc, doc_supp, pins, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)

        # 1. Colliding assertion already present in baseline must fail closed
        colliding = [dict(r) for r in graph.edges] + [dict(doc["canonical_migration"]["additions"][0]["row"])]
        with self.assertRaisesRegex(ValueError, "Assertion collision"):
            m.plan(doc, doc_supp, colliding, registry, lookup)

        # 2. Swapped book on an addition must fail closed
        swapped_book = deepcopy(doc)
        swapped_book["canonical_migration"]["additions"][0]["row"]["book"] = "CS2"
        with self.assertRaisesRegex(ValueError, "Book/passage mismatch"):
            m.plan(swapped_book, doc_supp, graph.edges, registry, lookup)

        # 3. Partial set (missing one addition) must fail closed
        partial = deepcopy(doc)
        partial["canonical_migration"]["additions"].pop()
        with self.assertRaisesRegex(ValueError, "shape drift"):
            m.plan(partial, doc_supp, graph.edges, registry, lookup)

        # 4. Wrong new node ID must fail closed
        bad_node = deepcopy(doc)
        bad_node["canonical_migration"]["new_nodes"][0]["id"] = "tbl_weapons"
        with self.assertRaisesRegex(ValueError, "shape drift"):
            m.plan(bad_node, doc_supp, graph.edges, registry, lookup)

        # 5. Extra/swapped mode on a ranged-only weapon (swapping Bolas to melee) must fail closed
        extra_mode = deepcopy(doc)
        extra_mode["canonical_migration"]["additions"][19]["row"]["target_id"] = "cbt_melee_attack"
        extra_mode["canonical_migration"]["additions"][19]["row"]["aspect"] = "melee attack mode"
        with self.assertRaisesRegex(ValueError, "Computed ID mismatch"):
            m.plan(extra_mode, doc_supp, graph.edges, registry, lookup)

        # 6. Missing mode (mutating Stave melee mode with recomputed ID) must fail per-book mode counts
        missing_mode = deepcopy(doc)
        stave_item = missing_mode["canonical_migration"]["additions"][31]
        stave_item["row"]["target_id"] = "cbt_ranged_attack"
        stave_item["row"]["aspect"] = "ranged attack mode"
        stave_item["assertion_id"] = m.aid(stave_item["row"])
        with self.assertRaises(ValueError):
            m.plan(missing_mode, doc_supp, graph.edges, registry, lookup)

        # 7. Changed legacy bytes and preserved legacy assertion IDs
        ops = m.plan(doc, doc_supp, graph.edges, registry, lookup)
        tampered_legacy = [dict(r) for r in graph.edges]
        tampered_legacy[0]["aspect"] = "tampered legacy aspect"
        replayed_clean = m.replay(graph.edges, ops, ops["index"], ops["rows"])
        replayed_tampered = m.replay(tampered_legacy, ops, ops["index"], ops["rows"])
        self.assertNotEqual(replayed_clean[:1998], replayed_tampered[:1998])
        self.assertTrue(any(m.aid(r) == m.THROWN_MOD_AID for r in replayed_clean))
        self.assertTrue(any(m.aid(r) == m.SHURIKEN_SPEED_AID for r in replayed_clean))
        self.assertTrue(any(m.aid(r) == m.SHURIKEN_DAMAGE_AID for r in replayed_clean))

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r02 bundle required for multi-seed invariance check")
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
