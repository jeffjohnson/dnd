"""Regression tests for DEC-2026-0133 & DEC-2026-0134 (D05, 46 CS1 headings, 269 paired spell-list evidence)."""
import csv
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

from adnd1e_builder import shadowdark_0133 as m
from artifact_io import digest
from shadowdark import retrieval


class Shadowdark0133Tests(unittest.TestCase):
    def _build_pinned_1_10_root(self, target: Path, *, force_archive: bool = False):
        """Materialize pinned pre-DEC-2026-0135 (1.10) governance in an isolated temp root."""
        dec_135_path = ROOT / "rulesets/shadowdark/escalations/decisions/DEC-2026-0135.yaml"
        dec_135 = m.yaml.safe_load(dec_135_path.read_bytes())
        prior = dec_135["prior_governance"]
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
                # First reverse 1.12 -> 1.11 if live root is 1.12, then 1.11 -> 1.10
                if rel.endswith("ruleset.yaml"):
                    cur = cur.replace(
                        b"constitution_version: '1.12'", b"constitution_version: '1.11'", 1
                    ).replace(b"  - '1.11'\n", b"", 1)
                    raw = cur.replace(
                        b"constitution_version: '1.11'", b"constitution_version: '1.10'", 1
                    ).replace(b"  - '1.10'\n", b"", 1)
                elif rel.endswith(("gur.schema.json", "gup.schema.json")):
                    kind = "GURs" if rel.endswith("gur.schema.json") else "GUPs"
                    cur = (
                        cur.replace(b'        "1.11",\n        "1.12"\n', b'        "1.11"\n', 1)
                        .replace(
                            f'DEC-2026-0143 preserves historical versions through 1.11. New {kind} require 1.12.'.encode(),
                            f'DEC-2026-0135 preserves historical versions through 1.10. New {kind} require 1.11.'.encode(),
                            1,
                        )
                        .replace(b'          "1.11",\n          "1.12"\n', b'          "1.11"\n', 1)
                    )
                    raw = (
                        cur.replace(b'        "1.10",\n        "1.11"\n', b'        "1.10"\n', 1)
                        .replace(
                            f'DEC-2026-0135 preserves historical versions through 1.10. New {kind} require 1.11.'.encode(),
                            f'DEC-2026-0133 preserves historical versions through 1.9. New {kind} require 1.10.'.encode(),
                            1,
                        )
                        .replace(b'          "1.10",\n          "1.11"\n', b'          "1.10"\n', 1)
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
                    cur = (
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
                    # constitution.md 1.11 -> 1.10 exact reverse transform
                    add_block = (
                        b"| `weapon_` | `item_weapon` | equipment category | at most one |\n"
                        b"| `item_` | `item_weapon`, `item_armor`, `item_gear`, or `item_magic_item` | equipment category | at most one per supported target |\n"
                        b"\n"
                        b"For equipment, require an individual source entry that establishes the category\n"
                        b"and a named rule that uses it, such as a weapon permission, armor class,\n"
                        b"gear capacity or magic item procedure. A sale price, a table location or an\n"
                        b"ID prefix alone never establishes membership. Category nodes cannot classify\n"
                        b"themselves or one another. Record each supported category once. An explicitly\n"
                        b"magical weapon or suit of armor can have both its physical category and\n"
                        b"`item_magic_item`. Never infer gear membership from portability or apply every\n"
                        b"property of a category to its members. Require a Decision for other combinations\n"
                        b"of multiple equipment categories or any new category target.\n"
                        b"\n"
                        b"Use the exact aspect `equipment category`, an empty condition, source-explicit\n"
                        b"evidence and derived neutral polarity. Retain the source book and optionality.\n"
                        b"Represent operative properties, restrictions, costs and exceptions separately.\n"
                        b"The equipment boundary leaves the independent light source rule unchanged.\n"
                        b"\n\n"
                    )
                    raw = (
                        cur.replace(
                            b"**Version 1.11.** Authorities: DEC-2026-0135, DEC-2026-0132,",
                            b"**Version 1.10.** Authorities: DEC-2026-0132,",
                            1,
                        )
                        .replace(
                            b"DEC-2026-0103, DEC-2026-0104, DEC-2026-0132 and DEC-2026-0135 authorize only these source-backed",
                            b"DEC-2026-0103 and DEC-2026-0132 authorize only these source-backed",
                            1,
                        )
                        .replace(add_block, b"\n", 1)
                        .replace(
                            b"That list is 1.0 through 1.10 at\nthis amendment. New GURs and GUPs declare the current version (1.11 at this",
                            b"That list is 1.0 through 1.9 at\nthis amendment. New GURs and GUPs declare the current version (1.10 at this",
                            1,
                        )
                        .replace(
                            b"- **1.11 - 2026-12-24:** DEC-2026-0135 defines four equipment categories, their source requirements and permitted overlap.\n\n",
                            b"",
                            1,
                        )
                    )
            self.assertEqual(digest(raw), expected_sha, f"Pinned 1.10 governance mismatch for {rel}")
            dest.write_bytes(raw)

        shutil.copytree(ROOT / "rulesets/shadowdark/registries", target / "rulesets/shadowdark/registries")
        for book in ("sd", "cs1", "cs2", "cs3"):
            shutil.copytree(
                ROOT / "books/shadowdark" / book,
                target / "books/shadowdark" / book,
                ignore=shutil.ignore_patterns("artifacts", "work"),
                symlinks=True,
            )

    def test_constitution_1_10_and_historical_releases(self):
        # Per DEC-2026-0135 exact_diff, run the original 1.10 governance and signed release check
        # in an isolated historical root using pinned pre-amendment governance when live root > 1.10.
        rs = m.yaml.safe_load((ROOT / m.SD / "ruleset.yaml").read_bytes())
        if rs["constitution_version"] == "1.10":
            m.verify_constitution_1_10()
            records = m.verify_historical_releases(ROOT)
        else:
            with TemporaryDirectory(prefix="sd0133-hist110-") as td:
                hist_root = Path(td)
                self._build_pinned_1_10_root(hist_root)
                with patch.object(m, "ROOT", hist_root):
                    m.verify_constitution_1_10()
                    records = m.verify_historical_releases(hist_root)
            with TemporaryDirectory(prefix="sd0133-arch110-") as td_arch:
                arch_root = Path(td_arch)
                self._build_pinned_1_10_root(arch_root, force_archive=True)
                with patch.object(m, "ROOT", arch_root):
                    m.verify_constitution_1_10()
        self.assertEqual(set(records), {"sd", "cs1", "cs2", "cs3"})
        self.assertEqual(sum(r["counts"]["passages"] for r in records.values()), 1162)

    def test_live_baseline_gate_remains_inactive_until_integrated(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Pre-integration gate check requires INT-20261224-002 baseline")
        self.assertFalse(retrieval.has_integrated_supplement_spell_lists())
        edges, ev = retrieval.verified_snapshot()
        self.assertEqual(len(edges), 1991)
        self.assertEqual(len(ev), 45)

    def test_tier_lookup_ignores_casting_class_and_rejects_bad_tier(self):
        # Verify lookup_tier restricts to rule_spell_tier_* and never collides with casting-class CLASSIFIED_AS rows.
        sample = [
            {
                "assertion_id": "aid-class",
                "source_node_id": "spell_cauldron",
                "edge_type": "CLASSIFIED_AS",
                "target_node_id": "class_witch",
                "book": "CS1",
                "passage_id": "shadowdark:CS1:magic:witch-spell-list:tier-1",
                "primary": False,
                "role": "support",
                "list_class_id": "class_witch",
                "observed_tier": None,
            },
            {
                "assertion_id": "aid-tier",
                "source_node_id": "spell_cauldron",
                "edge_type": "CLASSIFIED_AS",
                "target_node_id": "rule_spell_tier_1",
                "book": "CS1",
                "passage_id": "shadowdark:CS1:magic:spells:cauldron",
                "primary": True,
                "role": "support",
                "list_class_id": None,
                "observed_tier": 1,
            },
            {
                "assertion_id": "aid-tier",
                "source_node_id": "spell_cauldron",
                "edge_type": "CLASSIFIED_AS",
                "target_node_id": "rule_spell_tier_1",
                "book": "CS1",
                "passage_id": "shadowdark:CS1:magic:witch-spell-list:tier-1",
                "primary": False,
                "role": "support",
                "list_class_id": "class_witch",
                "observed_tier": 1,
            },
        ]
        hit = retrieval.lookup_tier(sample, "spell_cauldron", ["CS1"])
        self.assertEqual(hit["tier"], 1)
        self.assertEqual(hit["assertion_id"], "aid-tier")
        self.assertEqual(len(hit["support"]), 2)
        self.assertIsNone(retrieval.lookup_tier(sample, "spell_cauldron", ["SD"]))
        self.assertIsNone(retrieval.lookup_tier(sample, "spell_cauldron", ["CS3"]))

        bad = [dict(sample[1], observed_tier=6)]
        with self.assertRaisesRegex(ValueError, "Conflicting supporting tiers"):
            retrieval.lookup_tier(bad, "spell_cauldron", ["CS1"])
        bad_target = [dict(sample[1], target_node_id="rule_spell_tier_9")]
        with self.assertRaisesRegex(ValueError, "Invalid tier target"):
            retrieval.lookup_tier(bad_target, "spell_cauldron", ["CS1"])

    def test_supplement_evidence_rejects_mismatch_missing_or_extra(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Requires INT-20261224-002 baseline")
        with (ROOT / m.EDGE).open(encoding="utf-8") as fh:
            edges = list(csv.DictReader(fh))
        with (ROOT / m.SD / "canonical/nodes_master.csv").open(encoding="utf-8") as fh:
            nodes = list(csv.DictReader(fh))
        labels = {n["id"]: n["label"] for n in nodes}
        passages = []
        for book in ("sd", "cs1", "cs3"):
            for line in (ROOT / m.BOOKS / book / "jsonl/passages.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    passages.append(json.loads(line))
        # On unmodified baseline, CS1 WITCH SPELLS headings disagree with individual spell headings -> fail closed!
        with self.assertRaisesRegex(ValueError, "Primary canonical citation disagrees"):
            retrieval.build_evidence(edges, labels, passages, include_shared_duration=True, include_supplement_spell_lists=True)

        # Apply the 46 DEC-2026-0133 section updates in memory and verify exact 269 records.
        doc = m.yaml.safe_load((ROOT / m.DEC).read_bytes())
        patched = list(edges)
        for u in doc["canonical_migration"]["updates"]:
            patched[u["csv_line"] - 2] = dict(u["after"])
        ev = retrieval.build_evidence(
            patched, labels, passages, include_shared_duration=True, include_supplement_spell_lists=True,
        )
        self.assertEqual(len(ev), 269)

        # Missing a CS3 spell-list bullet must fail closed.
        tampered_passages = [
            dict(p, text=p["text"].replace("- Chant\n", "")) if p["passage_id"] == "shadowdark:CS3:magic:seer-spell-list:tier-1" else p
            for p in passages
        ]
        with self.assertRaisesRegex(ValueError, "disagree across graph, lists and descriptions"):
            retrieval.build_evidence(
                patched, labels, tampered_passages, include_shared_duration=True, include_supplement_spell_lists=True,
            )

        # Mismatched description tier must fail closed.
        tampered_desc = [
            dict(p, text=p["text"].replace("*Tier 1, seer*", "*Tier 2, seer*")) if p["passage_id"] == "shadowdark:CS3:magic:seer-spells:chant" else p
            for p in passages
        ]
        with self.assertRaisesRegex(ValueError, "Description header tier/class mismatch"):
            retrieval.build_evidence(
                patched, labels, tampered_desc, include_shared_duration=True, include_supplement_spell_lists=True,
            )

    def test_r01_replay_preserved(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-002 baseline")
        proj_r01 = m.project(revision=1)
        self.assertEqual(proj_r01["projected_assertions"], 1991)
        self.assertEqual(proj_r01["section_updates"], 46)
        self.assertEqual(proj_r01["edge_csv_checksum"], m.R01_PINS[str(m.CSV_R01)])
        self.assertEqual(proj_r01["links"]["CS1"]["by_match_status"], {"exact_page_embedded": 33, "exact_page_section": 151})

    def test_r02_projection_132_paths_15_scopes_and_published_bundle(self):
        if digest((ROOT / m.EDGE).read_bytes()) != json.loads((ROOT / m.BASE).read_bytes())["release"]["data"][m.EDGE]:
            self.skipTest("Bounded projection requires INT-20261224-002 baseline")
        proj = m.project(revision=2)
        self.assertEqual(proj["projected_assertions"], 1991)
        self.assertEqual(proj["preserved_assertions"], 1945)
        self.assertEqual(proj["section_updates"], 46)
        self.assertEqual(proj["cs3_seer_rows_unchanged"], 20)
        self.assertEqual(proj["projected_nodes"], 764)
        self.assertEqual(proj["projected_registry"], 1059)
        self.assertEqual(proj["projected_evidence_records"], 269)
        self.assertEqual(proj["edge_csv_checksum"], m.R01_PINS[str(m.CSV_R01)])
        self.assertEqual(proj["supplement_spell_list_verification"]["verified_missing_support_pairs"], 112)
        self.assertEqual(proj["supplement_spell_list_verification"]["book_combinations_verified"], 15)
        self.assertEqual(proj["mechanical_audit_reconciliation"]["accounted_passages"], 10)
        self.assertEqual(proj["mechanical_audit_reconciliation"]["reconciled_findings"], 208)
        self.assertEqual(proj["mechanical_audit_reconciliation"]["removal_tests"], 132)
        self.assertEqual(proj["staged_importer_counts"]["EVIDENCE"], 269)
        self.assertEqual(proj["links"]["CS1"]["by_match_status"], {"exact_page_embedded": 33, "exact_page_section": 151})
        self.assertEqual(len(proj["mechanical_coverage"]), 142)
        self.assertEqual(len(proj["expected_removal_tests"]), 132)
        if (ROOT / m.REPORT).exists():
            tests = json.loads((ROOT / m.REPORT).read_bytes())["test_result"]
            files = m.outputs(proj, tests, revision=2)
            m.verify_bundle(files, proj, tests, revision=2)
            for out in files:
                self.assertEqual((ROOT / out.path.relative_to(ROOT)).read_bytes(), out.content)

    def test_r02_hash_seed_invariance(self):
        if not (ROOT / m.REPORT).exists():
            self.skipTest("Published r02 bundle required for multi-seed invariance check")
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
                [sys.executable, "-B", "-m", "adnd1e_builder.shadowdark_0133", "--revision", "2"],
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
