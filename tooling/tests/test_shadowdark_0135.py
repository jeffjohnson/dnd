"""Regression tests for DEC-2026-0135 (Constitution 1.11, D06 equipment categories, CS2 p. 17 NEW WEAPONS TABLE)."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src"):
    p = str(ROOT / rel)
    if p not in sys.path:
        sys.path.insert(0, p)

from adnd1e_builder import shadowdark_0135 as m
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from artifact_io import digest


class Shadowdark0135Tests(unittest.TestCase):
    def _build_pinned_1_11_root(self, target: Path, *, force_archive: bool = False):
        """Materialize pinned pre-DEC-2026-0143 (1.11) governance in an isolated temp root with git and archive fallback."""
        dec_143_path = ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0143.yaml"
        dec_143 = m.yaml.safe_load(dec_143_path.read_bytes())
        prior = dec_143["prior_governance"]
        commit = prior["commit"]
        pins = prior["pins"]
        has_git = (ROOT / ".git").exists() and not force_archive

        for rel, expected_sha in pins.items():
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if has_git:
                raw = subprocess.check_output(["git", "show", f"{commit}:{rel}"], cwd=ROOT)
            else:
                cur = (ROOT / rel).read_bytes()
                if rel.endswith("ruleset.yaml"):
                    raw = cur.replace(
                        b"constitution_version: '1.12'", b"constitution_version: '1.11'", 1
                    ).replace(b"  - '1.11'\n", b"", 1)
                elif rel.endswith(("gur.schema.json", "gup.schema.json")):
                    kind = "GURs" if rel.endswith("gur.schema.json") else "GUPs"
                    raw = (
                        cur.replace(b'        "1.11",\n        "1.12"\n', b'        "1.11"\n', 1)
                        .replace(
                            f'DEC-2026-0143 preserves historical versions through 1.11. New {kind} require 1.12.'.encode(),
                            f'DEC-2026-0135 preserves historical versions through 1.10. New {kind} require 1.11.'.encode(),
                            1,
                        )
                        .replace(b'          "1.11",\n          "1.12"\n', b'          "1.11"\n', 1)
                    )
                else:
                    wand_block = (
                        b"An individual expressly identified as a wand may carry both `item_wand`\n"
                        b"and `item_magic_item`. The wand rules on SD p. 49 govern casting failure,\n"
                        b"restoration and destruction. Keep each curse and its recovery separate.\n"
                        b"An item that only functions as a wand retains its functional relationship.\n"
                        b"A reference to a wand or access to the same spells cannot establish membership.\n"
                        b"This exception does not authorize category-to-category links.\n"
                        b"\n"
                    )
                    raw = (
                        cur.replace(
                            b"**Version 1.12.** Authorities: DEC-2026-0143, DEC-2026-0135,",
                            b"**Version 1.11.** Authorities: DEC-2026-0135,",
                            1,
                        )
                        .replace(
                            b"DEC-2026-0103, DEC-2026-0104, DEC-2026-0132, DEC-2026-0135 and DEC-2026-0143 authorize only these source-backed",
                            b"DEC-2026-0103, DEC-2026-0104, DEC-2026-0132 and DEC-2026-0135 authorize only these source-backed",
                            1,
                        )
                        .replace(
                            b"| `item_` | `item_weapon`, `item_armor`, `item_gear`, `item_magic_item`, or `item_wand` | equipment category | at most one per supported target |",
                            b"| `item_` | `item_weapon`, `item_armor`, `item_gear`, or `item_magic_item` | equipment category | at most one per supported target |",
                            1,
                        )
                        .replace(wand_block, b"", 1)
                        .replace(
                            b"That list is 1.0 through 1.11 at\nthis amendment. New GURs and GUPs declare the current version (1.12 at this",
                            b"That list is 1.0 through 1.10 at\nthis amendment. New GURs and GUPs declare the current version (1.11 at this",
                            1,
                        )
                        .replace(
                            b"- **1.12 - 2026-12-25:** DEC-2026-0143 permits individual wand membership alongside magic item membership under section 2.4.\n\n",
                            b"",
                            1,
                        )
                    )
            self.assertEqual(digest(raw), expected_sha, f"Pinned 1.11 governance mismatch for {rel}")
            dest.write_bytes(raw)

        shutil.copytree(ROOT / "rulesets/shadowdark/registries", target / "rulesets/shadowdark/registries")
        for book in ("sd", "cs1", "cs2", "cs3"):
            shutil.copytree(
                ROOT / "books/shadowdark" / book,
                target / "books/shadowdark" / book,
                ignore=shutil.ignore_patterns("artifacts", "work"),
                symlinks=True,
            )

    def test_constitution_1_11_schemas_and_historical_releases(self):
        # Per DEC-2026-0143 exact_diff, run the original 1.11 governance and signed release check
        # in an isolated historical root using pinned pre-amendment governance when live root > 1.11.
        rs = m.yaml.safe_load((ROOT / m.SD / "ruleset.yaml").read_bytes())
        if rs["constitution_version"] == "1.11":
            m.verify_constitution_1_11(ROOT)
            records = m.verify_historical_releases(ROOT)
        else:
            with TemporaryDirectory(prefix="sd0135-hist111-") as td:
                hist_root = Path(td)
                self._build_pinned_1_11_root(hist_root)
                with patch.object(m, "ROOT", hist_root):
                    m.verify_constitution_1_11(hist_root)
                    records = m.verify_historical_releases(hist_root)
            # Also exercise archive fallback path explicitly so non-git exports remain verified
            with TemporaryDirectory(prefix="sd0135-arch111-") as td_arch:
                arch_root = Path(td_arch)
                self._build_pinned_1_11_root(arch_root, force_archive=True)
                with patch.object(m, "ROOT", arch_root):
                    m.verify_constitution_1_11(arch_root)
        self.assertEqual(set(records), {"sd", "cs1", "cs2", "cs3"})
        self.assertEqual(sum(r["counts"]["passages"] for r in records.values()), 1162)

    def test_projection_reprint_paths_15_scopes_and_published_bundle(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-004 baseline")
        proj = m.project()
        self.assertEqual(proj["projected_assertions"], 1998)
        self.assertEqual(proj["preserved_assertions"], 1982)
        self.assertEqual(proj["section_updates"], 9)
        self.assertEqual(proj["direct_additions"], 7)
        self.assertEqual(proj["projected_nodes"], 764)
        self.assertEqual(proj["projected_registry"], 1059)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["links"]["CS2"]["total_edges"], 219)
        self.assertEqual(
            proj["links"]["CS2"]["by_match_status"],
            {"exact_page_embedded": 83, "exact_page_section": 136},
        )
        self.assertTrue(all("exact_page_entity_match" not in v["by_match_status"] for v in proj["links"].values()))
        self.assertEqual(proj["book_scope_and_reprint_verification"]["book_combinations_verified"], 15)
        self.assertEqual(proj["book_scope_and_reprint_verification"]["reprint_paths_verified"], 5)
        self.assertEqual(proj["book_scope_and_reprint_verification"]["reprint_scope_checks"], 75)
        self.assertEqual(proj["staged_importer_counts"]["Assertion"], 1998)
        self.assertEqual(proj["staged_importer_counts"]["Entity"], 764)
        self.assertEqual(proj["staged_importer_counts"]["EVIDENCE"], 269)
        self.assertEqual(len(proj["mechanical_coverage"]), 43)
        self.assertEqual(len(proj["expected_removal_tests"]), 39)
        if (ROOT / m.REPORT).exists():
            tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
            files = m.outputs(proj, tests)
            m.verify_bundle(files, proj, tests)
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_negative_controls_reject_tampering(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Negative controls require INT-20261224-004 baseline")
        doc, pins, _, _, _ = m.inputs()
        _, _, lookup, _, _ = m.validate_exports(pins)
        paths = CanonicalPaths(ROOT, "shadowdark")
        graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)

        # Bad before-image must fail closed
        bad_before = deepcopy(doc)
        bad_before["canonical_migration"]["updates"][0]["before"]["section"] = "WRONG"
        with self.assertRaisesRegex(ValueError, "Before-image drift"):
            m.plan(bad_before, graph.edges, registry, lookup)

        # Tampered condition without matching ID must fail closed
        bad_cond = deepcopy(doc)
        bad_cond["canonical_migration"]["additions"][-1]["row"]["condition"] = "when stepped on in ground"
        with self.assertRaises(ValueError):
            m.plan(bad_cond, graph.edges, registry, lookup)

        # Missing addition must fail closed
        missing_add = deepcopy(doc)
        missing_add["canonical_migration"]["additions"].pop()
        with self.assertRaisesRegex(ValueError, "Expected 9 updates and 7 additions"):
            m.plan(missing_add, graph.edges, registry, lookup)

    def test_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r01 bundle required for multi-seed invariance check")
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-004 baseline")
        env_base = dict(os.environ)
        env_base["PYTHONPATH"] = os.pathsep.join(
            str(ROOT / rel) for rel in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        )
        outputs = []
        for seed in ("1", "31415", "2026"):
            env = dict(env_base, PYTHONHASHSEED=seed)
            res = subprocess.run(
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0135"],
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
