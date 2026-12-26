"""Regression tests for DEC-2026-0148 (SD-CORE-CLASS-EFFECTS: 22 ordinary + 4 pending, 2 registrations, 1 activation)."""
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

from adnd1e_builder import shadowdark_0148 as m
from artifact_io import digest


class Shadowdark0148Tests(unittest.TestCase):
    def test_constitution_1_12_and_historical_releases(self):
        m.verify_constitution_1_12(ROOT)
        records = m.verify_historical_releases_1_12(ROOT)
        self.assertEqual(set(records), {"sd", "cs1", "cs2", "cs3"})
        self.assertEqual(sum(r["counts"]["passages"] for r in records.values()), 1162)

    def test_projection_450_queries_780_endpoints_e2e_and_published(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-010 baseline")
        proj = m.project()
        self.assertEqual(proj["authority"], ["DEC-2026-0148"])
        self.assertEqual(proj["projected_assertions"], 2161)
        self.assertEqual(proj["preserved_assertions"], 2135)
        self.assertEqual(proj["updates_count"], 0)
        self.assertEqual(proj["ordinary_additions_count"], 22)
        self.assertEqual(proj["pending_additions_count"], 4)
        self.assertEqual(proj["removals_count"], 0)
        self.assertEqual(proj["projected_nodes"], 783)
        self.assertEqual(proj["projected_registry_rows"], 1073)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["new_nodes"], ["item_holy_symbol", "item_thieves_tools"])
        self.assertEqual([a["id"] for a in proj["registered_activations"]], ["lang_celestial"])
        self.assertEqual(proj["projected_files"][m.EDGE], m.EXPECTED_EDGES_SHA)
        self.assertEqual(proj["book_sources"], m.EXPECTED_BOOK_SOURCES)
        self.assertEqual(proj["links"]["SD"]["total_edges"], 1571)
        self.assertTrue(all(v["multi_passage_shared_edges"] == 0 and v["citation_defects"] == 0 for v in proj["links"].values()))

        sem = proj["semantics_and_unrestricted_retrieval"]
        self.assertEqual(sem["new_additions_verified"], 26)
        self.assertEqual(sem["ordinary_additions_verified"], 22)
        self.assertEqual(sem["pending_additions_verified"], 4)
        self.assertEqual(sem["affected_endpoints_verified"], 30)
        self.assertEqual(sem["unrestricted_scoped_queries_passed"], 450)
        self.assertEqual(sem["endpoint_checks_verified"], 780)
        self.assertEqual(sem["damage_two_step_paths_verified"], 2)
        self.assertTrue(sem["house_ale_degree_zero_preserved"])

        imp = proj["staged_importer_counts"]
        self.assertEqual(imp["Assertion"], 2161)
        self.assertEqual(imp["CITATION"], 2161)
        self.assertEqual(imp["Entity"], 783)
        self.assertEqual(imp["EVIDENCE"], 269)
        self.assertEqual(imp["citation_defects"], 0)
        self.assertEqual(imp["semantic_warnings"], 0)

        fake_tests = dict(ran=True, passed=True, tests=972, failures=0, errors=0, skipped=39)
        files = m.outputs(proj, fake_tests)
        m.verify_bundle_outputs(files, proj, fake_tests)
        self.assertEqual(m.validate_outputs(ROOT, files), [])

        by_rel = {f.path.relative_to(ROOT): f.content for f in files}
        self.assertEqual(json.loads(by_rel[m.PROJ])["book_sources"], m.EXPECTED_BOOK_SOURCES)
        self.assertEqual(json.loads(by_rel[m.REPORT])["input_provenance"]["book_sources"], m.EXPECTED_BOOK_SOURCES)
        self.assertEqual(yaml.safe_load(by_rel[m.GUP])["provenance"]["book_sources"], m.EXPECTED_BOOK_SOURCES)

        if (ROOT / m.REPORT).exists():
            real_tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
            pub_files = m.outputs(proj, real_tests)
            m.verify_bundle_outputs(pub_files, proj, real_tests)
            for out in pub_files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_negative_controls_bounded_activation_registrations_labels_and_provenance(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-010 baseline")
        proj = m.project()
        fake_tests = dict(ran=True, passed=True, tests=972, failures=0, errors=0, skipped=39)
        files = m.outputs(proj, fake_tests)
        data = {f.path.relative_to(ROOT): f.content for f in files}
        ops = proj["operations"]
        base_decs = m._registration_review_stub(ops["node_proposals"])["node_registry_decisions"]
        base_acts = [dict(a) for a in ops["activations"]]

        # 1. Misclassified pending row (row 23 moved into ordinary additions) fails real verify_bundle
        bad_idx = deepcopy(ops["index"])
        bad_idx["additions"].append(bad_idx["pending_additions"].pop(0))
        verdict, _ = m.verify_e2e(data, proj, override_index=bad_idx, run_replay=False)
        self.assertTrue(bool(verdict.blocking_failures))

        # 2. Partial registration rejected
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, override_node_decisions=base_decs[:1], override_node_count=1)

        # 3. Wrong label (ASCII apostrophe instead of U+2019 Thieves’ Tools) rejected
        bad_lbl_decs = deepcopy(base_decs)
        bad_lbl_decs[1]["proposed_label"] = "Thieves' Tools"
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, override_node_decisions=bad_lbl_decs)

        # 4. Wrong dependent refs rejected on both registration and activation
        bad_reg_refs = deepcopy(base_decs)
        bad_reg_refs[0]["edges_depending_on_it"] = [bad_reg_refs[0]["edges_depending_on_it"][0]]
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, override_node_decisions=bad_reg_refs)

        bad_act_refs = deepcopy(base_acts)
        bad_act_refs[0]["edges_depending_on_it"] = ["0" * 64]
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, override_activations=bad_act_refs)

        # 5. Missing activation, duplicate Celestial activation, and extra activation (item_house_ale) rejected
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, override_activations=[])
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, override_activations=[deepcopy(base_acts[0]), deepcopy(base_acts[0])])
        extra_act = deepcopy(base_acts) + [dict(
            id="item_house_ale", label="House Ale", kind="item", subtype="",
            baseline_registry_degree=0, edges_depending_on_it=[],
        )]
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, override_activations=extra_act)

        # 6. Duplicate registration of already-registered lang_celestial rejected
        dup_cel_reg = deepcopy(base_decs) + [dict(
            proposed_id="lang_celestial", proposed_label="Celestial", kind="lang", subtype="",
            disposition="approved", edges_depending_on_it=list(base_acts[0]["edges_depending_on_it"]),
            basis="duplicate registration negative control",
        )]
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, override_node_decisions=dup_cel_reg, override_node_count=3)

        # 7. Stale nonzero baseline degree on lang_celestial or item_house_ale rejected
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, stale_registry_degree=("lang_celestial", 1))
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, stale_registry_degree=("item_house_ale", 1))

        # 8. Partial CSV (missing row 26) rejected
        partial_csv = b"".join(data[m.CSV].splitlines(keepends=True)[:-1])
        with self.assertRaises(ValueError):
            m.verify_e2e(data, proj, override_csv_bytes=partial_csv)

        # 9. Tampered book_sources in any of the three artifacts rejected
        _, all_passages, _, _, _ = m.validate_exports(proj["inputs"])
        for target_rel, mutator in (
            (m.PROJ, lambda raw: json.dumps(dict(json.loads(raw), book_sources=m.EXPECTED_BOOK_SOURCES[:-1])).encode("utf-8")),
            (m.REPORT, lambda raw: json.dumps({**json.loads(raw), "input_provenance": {**json.loads(raw)["input_provenance"], "book_sources": all_passages[:4]}}).encode("utf-8")),
            (m.GUP, lambda raw: yaml.safe_dump({**yaml.safe_load(raw), "provenance": {**yaml.safe_load(raw)["provenance"], "book_sources": m.EXPECTED_BOOK_SOURCES + [m.EXPECTED_BOOK_SOURCES[0]]}}, sort_keys=False).encode("utf-8")),
        ):
            tampered = [
                m.Output(f.path, mutator(f.content), f.schemas) if f.path.relative_to(ROOT) == target_rel else f
                for f in files
            ]
            with self.assertRaises(ValueError):
                m.verify_bundle_outputs(tampered, proj, fake_tests)

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r01 bundle required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-010 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0148"],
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
