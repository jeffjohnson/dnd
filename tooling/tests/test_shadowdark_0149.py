"""Regression tests for DEC-2026-0149 (SD-HOLY-SYMBOL-PRESENTATION: 10 ordinary additions)."""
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

from adnd1e_builder import shadowdark_0149 as m
from artifact_io import digest


class Shadowdark0149Tests(unittest.TestCase):
    def test_constitution_1_12_and_historical_releases(self):
        m.verify_constitution_1_12(ROOT)
        records = m.verify_historical_releases_1_12(ROOT)
        self.assertEqual(set(records), {"sd", "cs1", "cs2", "cs3"})
        self.assertEqual(sum(r["counts"]["passages"] for r in records.values()), 1162)

    def test_projection_750_endpoints_e2e_and_published(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261225-011 baseline")
        proj = m.project()
        self.assertEqual(proj["authority"], ["DEC-2026-0149"])
        self.assertEqual(proj["projected_assertions"], 2171)
        self.assertEqual(proj["preserved_assertions"], 2161)
        self.assertEqual(proj["updates_count"], 0)
        self.assertEqual(proj["ordinary_additions_count"], 10)
        self.assertEqual(proj["pending_additions_count"], 0)
        self.assertEqual(proj["removals_count"], 0)
        self.assertEqual(proj["projected_nodes"], 783)
        self.assertEqual(proj["projected_registry_rows"], 1073)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["projected_files"][m.EDGE], m.EXPECTED_EDGES_SHA)
        self.assertEqual(proj["book_sources"], m.EXPECTED_BOOK_SOURCES)
        self.assertEqual(proj["links"]["SD"]["total_edges"], 1581)
        self.assertTrue(
            all(v["multi_passage_shared_edges"] == 0 and v["citation_defects"] == 0 for v in proj["links"].values())
        )
        self.assertEqual(proj["affected_endpoints"]["item_holy_symbol"]["degree_before"], 2)
        self.assertEqual(proj["affected_endpoints"]["item_holy_symbol"]["degree_after"], 4)

        sem = proj["semantics_and_unrestricted_retrieval"]
        self.assertEqual(sem["scoped_dependencies_verified"], 25)
        self.assertEqual(sem["existing_dependencies_verified"], 15)
        self.assertEqual(sem["new_additions_verified"], 10)
        self.assertEqual(sem["changed_nodes_verified"], 7)
        self.assertEqual(sem["changed_node_unrestricted_queries"], 105)
        self.assertEqual(sem["bidirectional_endpoint_checks_verified"], 750)
        self.assertEqual(sem["added_endpoint_checks_verified"], 300)
        self.assertEqual(sem["behavioral_cases_verified"], 9)
        self.assertTrue(sem["priest_starting_kit_and_spell_count_preserved"])
        self.assertTrue(sem["magic_items_no_bypass_verified"])
        self.assertTrue(sem["no_numeric_values_in_added_edges"])

        imp = proj["staged_importer_counts"]
        self.assertEqual(imp["Assertion"], 2171)
        self.assertEqual(imp["CITATION"], 2171)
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

    def test_negative_controls_partial_csv_and_book_sources(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261225-011 baseline")
        proj = m.project()
        fake_tests = dict(ran=True, passed=True, tests=972, failures=0, errors=0, skipped=39)
        files = m.outputs(proj, fake_tests)
        data = {f.path.relative_to(ROOT): f.content for f in files}

        # 1. Partial CSV (9 rows instead of 10) fails real verify_bundle
        partial_csv = b"".join(data[m.CSV].splitlines(keepends=True)[:-1])
        verdict, _, _ = m.verify_integrator_e2e(
            data[m.GUP], data[m.CSV], data[m.REPORT], proj, override_csv_bytes=partial_csv, run_apply=False
        )
        self.assertTrue(bool(verdict.blocking_failures))

        # 2. Tampered book_sources in any of the three artifacts rejected
        _, all_passages, _, _, _ = m.validate_exports(proj["inputs"])
        for target_rel, mutator in (
            (
                m.PROJ,
                lambda raw: json.dumps(dict(json.loads(raw), book_sources=m.EXPECTED_BOOK_SOURCES[:-1])).encode("utf-8"),
            ),
            (
                m.REPORT,
                lambda raw: json.dumps(
                    {
                        **json.loads(raw),
                        "input_provenance": {**json.loads(raw)["input_provenance"], "book_sources": all_passages[:4]},
                    }
                ).encode("utf-8"),
            ),
            (
                m.GUP,
                lambda raw: yaml.safe_dump(
                    {
                        **yaml.safe_load(raw),
                        "provenance": {
                            **yaml.safe_load(raw)["provenance"],
                            "book_sources": m.EXPECTED_BOOK_SOURCES + [m.EXPECTED_BOOK_SOURCES[0]],
                        },
                    },
                    sort_keys=False,
                ).encode("utf-8"),
            ),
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
            self.skipTest("Bounded projection requires INT-20261225-011 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0149"],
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
