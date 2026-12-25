"""Regression tests for DEC-2026-0133 & DEC-2026-0134 (D05, 46 CS1 headings, 269 paired spell-list evidence)."""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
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
    def test_constitution_1_10_and_historical_releases(self):
        m.verify_constitution_1_10()
        records = m.verify_historical_releases(ROOT)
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
