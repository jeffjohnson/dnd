"""Regression tests for DEC-2026-0133 (Constitution 1.10 D05 & 46 CS1 Witch headings)."""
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

from adnd1e_builder import shadowdark_0133 as m
from artifact_io import digest


class Shadowdark0133Tests(unittest.TestCase):
    def test_constitution_1_10_and_historical_releases(self):
        m.verify_constitution_1_10()
        records = m.verify_historical_releases(ROOT)
        self.assertEqual(set(records), {"sd", "cs1", "cs2", "cs3"})
        self.assertEqual(sum(r["counts"]["passages"] for r in records.values()), 1162)

    def test_projection_and_published_bundle_determinism(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-002 baseline")
        proj = m.project()
        self.assertEqual(proj["projected_assertions"], 1991)
        self.assertEqual(proj["preserved_assertions"], 1945)
        self.assertEqual(proj["section_updates"], 46)
        self.assertEqual(proj["cs3_seer_rows_unchanged"], 20)
        self.assertEqual(proj["projected_nodes"], 764)
        self.assertEqual(proj["projected_registry"], 1059)
        self.assertEqual(proj["links"]["CS1"]["by_match_status"], {"exact_page_embedded": 33, "exact_page_section": 151})
        self.assertEqual(len(proj["mechanical_coverage"]), 142)
        self.assertEqual(len(proj["expected_removal_tests"]), 132)
        if (ROOT / m.REPORT).exists():
            tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
            files = m.outputs(proj, tests)
            m.verify_bundle(files, proj, tests)
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published bundle required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-002 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0133"],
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
