"""Regression tests for DEC-2026-0143 + DEC-2026-0144 r02 (Constitution 1.12, SD-MAGIC-ITEMS-01, 12 ordinary additions, exact 4-book provenance)."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    p = str(ROOT / rel)
    if p not in sys.path:
        sys.path.insert(0, p)

from adnd1e_builder import shadowdark_0143 as m
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths
from adnd1e_integrator.integrate import IntegrationError
from artifact_io import digest, verify_inputs


class Shadowdark0143Tests(unittest.TestCase):
    def test_constitution_1_12_and_historical_releases(self):
        m.verify_constitution_1_12(ROOT)
        records = m.verify_historical_releases_1_12(ROOT)
        self.assertEqual(set(records), {"sd", "cs1", "cs2", "cs3"})
        self.assertEqual(sum(r["counts"]["passages"] for r in records.values()), 1162)

    def test_projection_240_queries_360_endpoints_standard_apply_and_published(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-006 baseline")
        proj = m.project()
        self.assertEqual(proj["gup_id"], "GUP-MIG-DEC-2026-0143-r02")
        self.assertEqual(proj["revision"], 2)
        self.assertEqual(proj["supersedes"], "GUP-MIG-DEC-2026-0143-r01")
        self.assertEqual(proj["authority"], ["DEC-2026-0143", "DEC-2026-0144"])
        self.assertEqual(proj["review_input"]["id"], m.REV_ID)
        self.assertEqual(proj["review_input"]["checksum"], m.REV_PIN)
        self.assertEqual(proj["edge_csv_checksum"], m.R01_CSV_SHA)
        self.assertEqual(proj["book_sources"], m.EXPECTED_BOOK_SOURCES)
        self.assertEqual(proj["projected_assertions"], 2071)
        self.assertEqual(proj["preserved_assertions"], 2059)
        self.assertEqual(proj["updates_count"], 0)
        self.assertEqual(proj["ordinary_additions_count"], 12)
        self.assertEqual(proj["pending_additions_count"], 0)
        self.assertEqual(proj["removals_count"], 0)
        self.assertEqual(proj["projected_nodes"], 780)
        self.assertEqual(proj["projected_registry_rows"], 1071)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["projected_files"][m.EDGE], m.EXPECTED_EDGES_SHA)
        self.assertEqual(proj["links"]["SD"]["total_edges"], 1481)
        self.assertEqual(proj["links"]["SD"]["by_match_status"], {"exact_page_embedded": 201, "exact_page_section": 1280})
        self.assertTrue(all(v["multi_passage_shared_edges"] == 0 and v["citation_defects"] == 0 for v in proj["links"].values()))

        sem = proj["semantics_and_unrestricted_retrieval"]
        self.assertEqual(sem["new_additions_verified"], 12)
        self.assertEqual(sem["affected_endpoints_verified"], 16)
        self.assertEqual(sem["unrestricted_scoped_queries_passed"], 240)
        self.assertEqual(sem["endpoint_checks_verified"], 360)
        self.assertEqual(sem["damage_two_step_paths_verified"], 2)
        self.assertEqual(sem["individual_wands_classified"], 2)
        self.assertTrue(sem["staff_of_ord_functional_preserved"])
        self.assertTrue(sem["house_ale_degree_zero_preserved"])

        imp = proj["staged_importer_counts"]
        self.assertEqual(imp["Assertion"], 2071)
        self.assertEqual(imp["CITATION"], 2071)
        self.assertEqual(imp["Entity"], 780)
        self.assertEqual(imp["EVIDENCE"], 269)
        self.assertEqual(imp["citation_defects"], 0)
        self.assertEqual(imp["semantic_warnings"], 0)

        # Verify lossless flat -> normalized Analyst inventory bijection
        flat_inv = json.loads((ROOT / proj["analyst_evidence"]["analyst_inventory"]).read_bytes())
        norm_inv = proj["normalized_analyst_inventory_doc"]
        self.assertEqual(norm_inv["role"], "analyst")
        self.assertEqual(list(norm_inv["units"]), list(m.SCOPED_PIDS))
        self.assertEqual(sum(len(v) for v in norm_inv["units"].values()), 39)
        self.assertEqual(len(flat_inv["findings"]), 39)

        # Verify real verify_bundle + isolated standard integrate() byte-match on all 4 canonical/registry files AND GUP schema validation
        fake_tests = dict(ran=True, passed=True, tests=972, failures=0, errors=0, skipped=39)
        files = m.outputs(proj, fake_tests)
        m.verify_bundle_outputs(files, proj, fake_tests)
        self.assertEqual(m.validate_outputs(ROOT, files), [])

        # Confirm exact four book export descriptors across ALL THREE artifacts and preserved r01 CSV bytes
        by_rel = {f.path.relative_to(ROOT): f.content for f in files}
        proj_doc = json.loads(by_rel[m.PROJ])
        rep_doc = json.loads(by_rel[m.REPORT])
        gup_doc = yaml.safe_load(by_rel[m.GUP])
        self.assertEqual(proj_doc["book_sources"], m.EXPECTED_BOOK_SOURCES)
        self.assertEqual(rep_doc["input_provenance"]["book_sources"], m.EXPECTED_BOOK_SOURCES)
        self.assertEqual(gup_doc["provenance"]["book_sources"], m.EXPECTED_BOOK_SOURCES)
        self.assertEqual(by_rel[m.CSV], (ROOT / m.ART / f"gup/{m.GID_R01}.edges.csv").read_bytes())
        self.assertEqual(gup_doc["operation_index_checksum"], m.R01_OI_SHA)
        verify_inputs(ROOT, m.R01_PINS)

        if (ROOT / m.REPORT).exists():
            real_tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
            pub_files = m.outputs(proj, real_tests)
            m.verify_bundle_outputs(pub_files, proj, real_tests)
            for out in pub_files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_book_sources_exact_pins_and_negative_controls(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Book source provenance checks require INT-20261225-006 baseline")
        _, _, pins, _, _, _, _ = m.inputs()
        sources, all_passages, _, _, _ = m.validate_exports(pins)
        self.assertEqual(sources, m.EXPECTED_BOOK_SOURCES)
        self.assertEqual(len(all_passages), 1162)
        m.validate_book_sources(sources, pins)

        # 1. Reject missing book descriptor
        with self.assertRaises(ValueError):
            m.validate_book_sources(sources[:-1], pins)

        # 2. Reject duplicate book descriptors (both fixed-length 4 and length 5)
        with self.assertRaises(ValueError):
            m.validate_book_sources([sources[0], deepcopy(sources[0]), sources[1], sources[2]], pins)
        with self.assertRaises(ValueError):
            m.validate_book_sources(sources + [deepcopy(sources[0])], pins)

        # 3. Reject stale checksum in descriptor and stale pin mismatch
        stale = deepcopy(sources)
        stale[0]["checksum"] = "sha256:" + "0" * 64
        with self.assertRaises(ValueError):
            m.validate_book_sources(stale, pins)
        stale_pins = dict(pins)
        stale_pins[sources[0]["path"]] = "sha256:" + "f" * 64
        with self.assertRaises(ValueError):
            m.validate_book_sources(sources, stale_pins)

        # 4. Reject full-passage entries (all 1162 passages, 4 passages, or descriptor polluted with passage text)
        with self.assertRaises(ValueError):
            m.validate_book_sources(all_passages, pins)
        with self.assertRaises(ValueError):
            m.validate_book_sources(all_passages[:4], pins)
        polluted = deepcopy(sources)
        polluted[0]["text"] = all_passages[0]["text"]
        with self.assertRaises(ValueError):
            m.validate_book_sources(polluted, pins)

        # 5. outputs() refuses bad book_sources before emitting any of the 3 artifacts
        proj = m.project()
        fake_tests = dict(ran=True, passed=True, tests=972, failures=0, errors=0, skipped=39)
        bad_proj = dict(proj, book_sources=all_passages)
        with self.assertRaises(ValueError):
            m.outputs(bad_proj, fake_tests)

        # 6. verify_bundle_outputs() independently checks all three artifacts' book_sources lists
        good_files = m.outputs(proj, fake_tests)
        for target_rel, mutator in (
            (m.PROJ, lambda raw: json.dumps(dict(json.loads(raw), book_sources=sources[:-1])).encode("utf-8")),
            (m.REPORT, lambda raw: json.dumps({**json.loads(raw), "input_provenance": {**json.loads(raw)["input_provenance"], "book_sources": stale}}).encode("utf-8")),
            (m.GUP, lambda raw: yaml.safe_dump({**yaml.safe_load(raw), "provenance": {**yaml.safe_load(raw)["provenance"], "book_sources": all_passages[:4]}}, sort_keys=False).encode("utf-8")),
        ):
            tampered = [
                m.Output(f.path, mutator(f.content), f.schemas) if f.path.relative_to(ROOT) == target_rel else f
                for f in good_files
            ]
            with self.assertRaises(ValueError):
                m.verify_bundle_outputs(tampered, proj, fake_tests)

    def test_negative_controls_reject_original_neutral_gates_and_tampered_csv(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-006 baseline")
        doc, supp, pins, _, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph = CanonicalGraph.load(paths)
        vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
        general = set(json.loads((ROOT / m.SD / "registries/general_rules.json").read_bytes()))

        # 1. Original DEC-2026-0143 neutral/derived GATES rows fail Invariant 17 with exactly 2 findings
        bad_edges = list(graph.edges) + [dict(a["row"]) for a in doc["canonical_migration"]["additions"]]
        res = invariants.check(bad_edges, graph.nodes, vocab.prefixes, general, list(bad_edges[0]), vocabulary=vocab)
        self.assertFalse(res.ok)
        self.assertEqual(len(res.findings), 2)
        self.assertTrue(all(f.invariant == 17 for f in res.findings))

        # 2. Tampering DEC-2026-0144 row 1 back to neutral rejected by plan()
        bad_supp = deepcopy(supp)
        bad_supp["canonical_migration"]["additions"][0]["row"]["polarity"] = "neutral"
        with self.assertRaises(ValueError):
            m.plan(doc, bad_supp, graph.edges, m.Registry.load(paths.registry), lookup)

        # 3. Valid bundle produces 0 polarity_corrections; tampered neutral CSV triggers polarity_corrections; duplicate edge raises IntegrationError
        proj = m.project()
        fake_tests = dict(ran=True, passed=True, tests=972, failures=0, errors=0, skipped=39)
        data = {f.path.relative_to(ROOT): f.content for f in m.outputs(proj, fake_tests)}
        _, ok_batch, _ = m.verify_integrator_e2e(data[m.GUP], data[m.CSV], data[m.REPORT], proj, run_apply=True)
        self.assertEqual(ok_batch.polarity_corrections, [])

        bad_csv = data[m.CSV].replace(b",enables,derived,", b",neutral,derived,", 1)
        _, corr_batch, _ = m.verify_integrator_e2e(
            data[m.GUP], data[m.CSV], data[m.REPORT], proj,
            override_csv_bytes=bad_csv, run_apply=True,
        )
        self.assertEqual(len(corr_batch.polarity_corrections), 1)

        dup_csv = data[m.CSV].replace(
            data[m.CSV].splitlines(True)[2],
            data[m.CSV].splitlines(True)[1],
            1,
        )
        with self.assertRaises(IntegrationError):
            m.verify_integrator_e2e(
                data[m.GUP], data[m.CSV], data[m.REPORT], proj,
                override_csv_bytes=dup_csv, run_apply=True,
            )

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r02 bundle required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-006 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0143"],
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
