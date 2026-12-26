#!/usr/bin/env python3
"""Tests for Shadowdark Core (SD) canonical edge -> Passage JSONL linker."""
from __future__ import annotations

import csv
import hashlib
import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tooling" / "common"))
sys.path.insert(0, str(REPO_ROOT / "tooling" / "common" / "shadowdark" / "jsonl"))

import link_edges  # noqa: E402
from shadowdark import retrieval  # noqa: E402
from shadowdark.assertions import compute_assertion_id  # noqa: E402


def _has_integrated_decision(decision_id: str) -> bool:
    manifests = sorted((REPO_ROOT / "rulesets/shadowdark/manifests").glob("INT-????????-???.json"))
    for path in manifests:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("status") != "integrated":
            continue
        if decision_id in (doc.get("architect_decisions") or []) or decision_id in ((doc.get("release") or {}).get("authority") or []):
            return True
    return False


def _has_integrated_dec_0140() -> bool:
    return _has_integrated_decision("DEC-2026-0140")

EDGES_CSV = REPO_ROOT / "rulesets" / "shadowdark" / "canonical" / "edges_master.csv"
PASSAGES_JSONL = REPO_ROOT / "books" / "shadowdark" / "sd" / "jsonl" / "passages.jsonl"
CS1_PASSAGES_JSONL = REPO_ROOT / "books" / "shadowdark" / "cs1" / "jsonl" / "passages.jsonl"
LINKS_JSONL = REPO_ROOT / "books" / "shadowdark" / "sd" / "jsonl" / "edge_passage_links.jsonl"
REPORT_JSON = REPO_ROOT / "books" / "shadowdark" / "sd" / "jsonl" / "edge_link_report.json"
LINKER_CLI = REPO_ROOT / "tooling" / "common" / "shadowdark" / "jsonl" / "link_edges.py"


class TestShadowdarkEdgeLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert LINKS_JSONL.exists(), f"Run link_edges.py first to create {LINKS_JSONL}"
        assert REPORT_JSON.exists(), f"Run link_edges.py first to create {REPORT_JSON}"
        cls.passages = [json.loads(l) for l in PASSAGES_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
        cls.passage_ids = {p["passage_id"] for p in cls.passages}
        cls.links = [json.loads(l) for l in LINKS_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
        cls.report = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
        # Retain the old locator cases after the production citations are repaired.
        import yaml
        decision = yaml.safe_load((REPO_ROOT/"rulesets/shadowdark/escalations/decisions/DEC-2026-0112.yaml").read_bytes())
        rows = [op["before"] for op in decision["canonical_migration"]["citation_updates"]]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with (folder/"old.csv").open("w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            cls.old_links, _ = link_edges.link_sd_edges(folder/"old.csv", PASSAGES_JSONL,
                                                        folder/"links", folder/"report")

    def test_total_links_match_sd_canonical_edges_and_pinned_digests(self):
        with EDGES_CSV.open(encoding="utf-8") as f:
            sd_edge_count = sum(1 for r in csv.DictReader(f) if r["book"].strip() == "SD")
        self.assertEqual(len(self.links), sd_edge_count)
        self.assertEqual(self.report["summary"]["total_sd_edges"], sd_edge_count)
        self.assertEqual(
            self.report["inputs"]["edges_csv_sha256"],
            hashlib.sha256(EDGES_CSV.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            self.report["inputs"]["passages_jsonl_sha256"],
            hashlib.sha256(PASSAGES_JSONL.read_bytes()).hexdigest(),
        )

    def test_every_linked_passage_id_exists_in_passages_jsonl(self):
        for rec in self.links:
            if rec["passage_id"] is not None:
                self.assertIn(rec["passage_id"], self.passage_ids)
            for cid in rec["candidate_passage_ids"]:
                self.assertIn(cid, self.passage_ids)

    def test_weapon_mastery_edges_link_cleanly_to_fighter_class(self):
        wm = [r for r in self.links if r["source_node_id"] == "abil_weapon_mastery" or r["target_node_id"] == "abil_weapon_mastery"]
        self.assertEqual(len(wm), 6 if _has_integrated_decision("DEC-2026-0148") else 5)
        for rec in wm:
            self.assertEqual(rec["passage_id"], "shadowdark:SD:characters:fighter-class")
            self.assertFalse(rec["citation_defect"])
            self.assertIn(rec["match_status"], ("exact_page_section", "exact_page_embedded"))

    def test_p70_corrected_headers_match_class_and_tier(self):
        self.assertFalse([r for r in self.links if r["match_status"] == "citation_source_conflict"])
        for spell, tier, cls in (("sending", 3, "wizard"), ("shapechange", 5, "wizard"),
                                 ("shield_of_faith", 1, "priest")):
            for target in (f"rule_spell_tier_{tier}", "class_" + cls):
                rec, = [r for r in self.links if r["source_node_id"] == "spell_" + spell
                        and r["target_node_id"] == target]
                self.assertTrue(rec["passage_id"].endswith(":" + spell.replace("_", "-")))

    def test_placeholder_p54_spells_do_not_mislink_to_acid_arrow(self):
        for rec in self.old_links:
            if rec["passage_id"] == "shadowdark:SD:magic:spells:acid-arrow":
                self.assertTrue(
                    rec["source_node_id"] == "spell_acid_arrow" or rec["target_node_id"] == "spell_acid_arrow",
                    f"Unrelated edge mislinked to acid-arrow: {rec}",
                )
        fb = [
            r for r in self.old_links
            if r["source_node_id"] == "spell_fireball" and r["edge_type"] == "CLASSIFIED_AS" and r["cited_page"] == 54
        ]
        self.assertTrue(fb)
        for rec in fb:
            self.assertEqual(rec["passage_id"], "shadowdark:SD:magic:spells:fireball")
            self.assertEqual(rec["match_status"], "citation_placeholder_resolved")
            self.assertTrue(rec["citation_defect"])
            self.assertEqual(rec["defect_reason"], "placeholder_spells_p54")

    def test_placeholder_p38_armor_scroll_gear_resolve(self):
        terragnis = [r for r in self.old_links if r["source_node_id"] == "item_armor_of_saint_terragnis" and r["cited_page"] == 38]
        self.assertEqual(len(terragnis), 2)
        for rec in terragnis:
            self.assertEqual(rec["passage_id"], "shadowdark:SD:treasure:magic-items:armor-of-saint-terragnis")
            self.assertTrue(rec["citation_defect"])

        scroll = [r for r in self.old_links if r["source_node_id"] == "item_spell_scroll" and r["cited_page"] == 38]
        self.assertEqual(len(scroll), 1)
        self.assertEqual(scroll[0]["passage_id"], "shadowdark:SD:magic:scrolls-and-wands:scrolls")

        wand = [r for r in self.old_links if r["source_node_id"] == "item_wand" and r["cited_page"] == 38]
        self.assertEqual(len(wand), 1)
        self.assertEqual(wand[0]["passage_id"], "shadowdark:SD:magic:scrolls-and-wands:wands")

        backpack = [r for r in self.old_links if r["source_node_id"] == "item_backpack" and r["cited_page"] == 38]
        self.assertEqual(len(backpack), 1)
        self.assertEqual(backpack[0]["passage_id"], "shadowdark:SD:characters:gear")

    def test_round_shield_is_optional_cs3_only(self):
        self.assertFalse(any(r["source_node_id"] == "item_round_shield" for r in self.links))
        with EDGES_CSV.open(encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["source_id"] == "item_round_shield"]
        self.assertCountEqual(
            [r["target_id"] for r in rows],
            ["item_armor", "rule_gear_capacity", "rule_sundering", "cbt_armor_class", "cbt_hand_use"],
        )
        grip, = [r for r in rows if r["target_id"] == "cbt_hand_use"]
        self.assertEqual((grip["edge_type"], grip["page"], grip["section"]),
                         ("CONSTRAINS", "20", "ARMOR TABLE"))
        self.assertTrue(all((r["book"], r["status"]) == ("CS3", "optional") for r in rows))
        category, = [r for r in rows if r["target_id"] == "item_armor"]
        self.assertEqual((category["page"], category["section"]), ("20", "ARMOR TABLE"))

        # Recreate the former Core placeholder in isolation to retain negative coverage.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with (folder/"old.csv").open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(category))
                writer.writeheader()
                writer.writerow(dict(category, book="SD", status="core", page="38", section="EQUIPMENT"))
            rs, _ = link_edges.link_sd_edges(folder/"old.csv", PASSAGES_JSONL,
                                             folder/"links.jsonl", folder/"report.json")
        self.assertEqual(len(rs), 1)
        self.assertIsNone(rs[0]["passage_id"])
        self.assertEqual(rs[0]["match_status"], "unresolved")
        self.assertTrue(rs[0]["citation_defect"])

    def test_off_by_one_spell_citations_are_linked_and_flagged(self):
        off1 = [r for r in self.old_links if r["match_status"] == "citation_page_off_by_one"]
        self.assertEqual(len(off1), 6)
        for rec in off1:
            self.assertTrue(rec["citation_defect"])
            self.assertEqual(rec["defect_reason"], "off_by_one_page")
            self.assertEqual(abs(rec["cited_page"] - rec["passage_page_start"]), 1)

    def test_shared_multi_passage_links_are_order_independent_and_treasure_is_unique(self):
        shared = [r for r in self.links if r["match_status"] == "multi_passage_shared"]
        if _has_integrated_dec_0140():
            self.assertEqual(len(shared), 0, f"DEC-2026-0140 requires zero shared live citations, found {len(shared)}")
            self.assertEqual(self.report["summary"]["multi_passage_shared_edges"], 0)
        else:
            self.assertEqual(len(shared), 2)
            for rec in shared:
                self.assertIsNone(rec["passage_id"])
                self.assertEqual(
                    rec["candidate_passage_ids"],
                    [
                        "shadowdark:SD:characters:starting-level:0-level-characters",
                        "shadowdark:SD:characters:starting-level:1st-level-characters",
                    ],
                )

        # Reversing candidate order must produce the identical match decision
        p_0 = next(p for p in self.passages if p["passage_id"] == "shadowdark:SD:characters:starting-level:0-level-characters")
        p_1 = next(p for p in self.passages if p["passage_id"] == "shadowdark:SD:characters:starting-level:1st-level-characters")
        rank = {p["passage_id"]: i for i, p in enumerate(self.passages)}
        r_fwd = link_edges._match_on_candidates([p_0, p_1], "STARTING LEVEL", ["constitution"], ["hit points"], rank)
        r_rev = link_edges._match_on_candidates([p_1, p_0], "STARTING LEVEL", ["constitution"], ["hit points"], rank)
        self.assertEqual((r_fwd[0], r_fwd[1], r_fwd[2]), (r_rev[0], r_rev[1], r_rev[2]))
        self.assertIsNone(r_fwd[0])

        # Treasure p. 269 uniquely resolves to exact section TREASURE (not TREASURE TABLES)
        # Pin the wandering-monster treasure assertion across unrelated row removals.
        ref = "8b8420890715c0bb5c5c6cb98df2d45363258f97a0ae8966babda9e400cba846"
        tr = [r for r in self.links if r["assertion_id"] == ref]
        self.assertEqual(len(tr), 1)
        self.assertEqual(tr[0]["passage_id"], "shadowdark:SD:treasure:treasure-overview:treasure")
        self.assertEqual(tr[0]["match_status"], "exact_page_section")

    def test_dec_0140_unrestricted_scoped_node_evidence_across_15_book_sets(self):
        if not _has_integrated_dec_0140():
            self.skipTest("Unrestricted retrieval regression requires integrated DEC-2026-0140")
        edges, evidence = retrieval.verified_snapshot()
        all_links, all_passages = [], []
        for code in retrieval.BOOKS:
            book_dir = REPO_ROOT / "books/shadowdark" / code.lower() / "jsonl"
            all_links.extend(
                json.loads(l) for l in (book_dir / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()
            )
            all_passages.extend(
                json.loads(l) for l in (book_dir / "passages.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()
            )
        self.assertFalse(any(r["match_status"] == "multi_passage_shared" for r in all_links))
        retired_l20 = "e08df1b804f18d663ee22c6bd9d27d8f9eac72da679bf468f53257aea3e845f7"
        queries = 0
        for nid in ("abil_constitution", "rule_hit_points", "exp_level_zero", "exp_level_one", "sys_class", "item_weapon"):
            sd_ids = {
                compute_assertion_id("shadowdark", e)
                for e in edges
                if e["book"] == "SD" and nid in (e["source_id"], e["target_id"])
            }
            self.assertNotIn(retired_l20, sd_ids)
            for r in range(1, 5):
                for combo in itertools.combinations(retrieval.BOOKS, r):
                    res = retrieval.scoped_node_evidence(edges, all_links, evidence, all_passages, nid, combo)
                    queries += 1
                    got = set(res["assertions"])
                    self.assertNotIn(retired_l20, got)
                    for item in res["items"]:
                        self.assertIn(item["book"], combo)
                    if "SD" in combo:
                        self.assertTrue(sd_ids.issubset(got))
        self.assertEqual(queries, 90)

    def test_assertion_id_preserves_parenthetical_condition_qualifiers(self):
        base = {"source_id": "rule_a", "edge_type": "TRIGGERS", "target_id": "rule_b", "aspect": "effect"}
        id_day = link_edges.compute_assertion_id("shadowdark", {**base, "condition": "at start (day)"})
        id_night = link_edges.compute_assertion_id("shadowdark", {**base, "condition": "at start (night)"})
        self.assertNotEqual(id_day, id_night)

    def test_rejects_wrong_book_mixed_namespace_duplicates_zero_edges_and_preserves_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out_links = td_path / "links.jsonl"
            out_report = td_path / "report.json"
            sentinel_l = b'{"keep": "links"}\n'
            sentinel_r = b'{"keep": "report"}\n'
            out_links.write_bytes(sentinel_l)
            out_report.write_bytes(sentinel_r)

            # 1. Wrong book (CS1 instead of SD)
            with self.assertRaises(ValueError):
                link_edges.link_sd_edges(EDGES_CSV, CS1_PASSAGES_JSONL, out_links, out_report)
            self.assertEqual(out_links.read_bytes(), sentinel_l)
            self.assertEqual(out_report.read_bytes(), sentinel_r)

            # 2. Mixed namespace on Fighter record
            mixed_p = td_path / "mixed.jsonl"
            mixed_recs = []
            for p in self.passages:
                rec = dict(p)
                if rec["passage_id"] == "shadowdark:SD:characters:fighter-class":
                    rec["ruleset_id"] = "basicdnd"
                    rec["book_id"] = "rc"
                    rec["citation_code"] = "RC"
                    rec["passage_id"] = "basicdnd:RC:characters:fighter-class"
                mixed_recs.append(json.dumps(rec))
            mixed_p.write_text("\n".join(mixed_recs) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                link_edges.link_sd_edges(EDGES_CSV, mixed_p, out_links, out_report)
            self.assertEqual(out_links.read_bytes(), sentinel_l)

            # 3. Duplicate passage_ids
            dup_p = td_path / "dup.jsonl"
            dup_p.write_text("\n".join(json.dumps(p) for p in [self.passages[0], self.passages[0]]) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                link_edges.link_sd_edges(EDGES_CSV, dup_p, out_links, out_report)
            self.assertEqual(out_links.read_bytes(), sentinel_l)

            # 4. Edges CSV with zero SD rows
            empty_edges = td_path / "empty_edges.csv"
            with EDGES_CSV.open(encoding="utf-8") as f:
                header = f.readline()
            empty_edges.write_text(header, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "No matching 'SD' edges"):
                link_edges.link_sd_edges(empty_edges, PASSAGES_JSONL, out_links, out_report)
            self.assertEqual(out_links.read_bytes(), sentinel_l)
            self.assertEqual(out_report.read_bytes(), sentinel_r)

    def test_cli_accepts_repo_relative_and_external_paths(self):
        with tempfile.TemporaryDirectory() as td:
            out_links = Path(td) / "links.jsonl"
            out_report = Path(td) / "report.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(LINKER_CLI),
                    "--edges",
                    "rulesets/shadowdark/canonical/edges_master.csv",
                    "--passages",
                    "books/shadowdark/sd/jsonl/passages.jsonl",
                    "--output",
                    str(out_links),
                    "--report",
                    str(out_report),
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            rep = json.loads(out_report.read_text(encoding="utf-8"))
            self.assertEqual(rep["inputs"]["edges_csv"], "rulesets/shadowdark/canonical/edges_master.csv")
            self.assertEqual(rep["inputs"]["passages_jsonl"], "books/shadowdark/sd/jsonl/passages.jsonl")

    def test_rejects_corrupted_or_incomplete_temp_passages_via_source_replay_and_preserves_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out_links = td_path / "links.jsonl"
            out_report = td_path / "report.json"
            sentinel_l = b'{"keep": "links"}\n'
            sentinel_r = b'{"keep": "report"}\n'
            out_links.write_bytes(sentinel_l)
            out_report.write_bytes(sentinel_r)

            # Case 1: Delete italic tier line from Sending and recalculate approx_tokens
            no_tier_path = td_path / "no_sending_tier.jsonl"
            recs1 = []
            for p in self.passages:
                rec = dict(p)
                if rec["passage_id"] == "shadowdark:SD:magic:spells:sending":
                    rec["text"] = "\n".join(
                        ln for ln in rec["text"].splitlines() if not ln.strip().startswith("*Tier ")
                    )
                    rec["approx_tokens"] = max(1, len(rec["text"]) // 4)
                recs1.append(json.dumps(rec, ensure_ascii=False))
            no_tier_path.write_text("\n".join(recs1) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "verbatim source block replay"):
                link_edges.link_sd_edges(EDGES_CSV, no_tier_path, out_links, out_report)
            self.assertEqual(out_links.read_bytes(), sentinel_l)
            self.assertEqual(out_report.read_bytes(), sentinel_r)

            # Case 2: Replace Fighter's text with unrelated prose and recalculate approx_tokens
            alt_fighter_path = td_path / "alt_fighter.jsonl"
            recs2 = []
            for p in self.passages:
                rec = dict(p)
                if rec["passage_id"] == "shadowdark:SD:characters:fighter-class":
                    rec["text"] = "## FIGHTER CLASS\n\nCompletely unrelated tavern rumor prose."
                    rec["approx_tokens"] = max(1, len(rec["text"]) // 4)
                recs2.append(json.dumps(rec, ensure_ascii=False))
            alt_fighter_path.write_text("\n".join(recs2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "verbatim source block replay"):
                link_edges.link_sd_edges(EDGES_CSV, alt_fighter_path, out_links, out_report)
            self.assertEqual(out_links.read_bytes(), sentinel_l)
            self.assertEqual(out_report.read_bytes(), sentinel_r)

            # Case 3: Remove Fighter passage and reconnect neighbors
            drop_fighter_path = td_path / "drop_fighter.jsonl"
            filtered = [dict(p) for p in self.passages if p["passage_id"] != "shadowdark:SD:characters:fighter-class"]
            for idx, rec in enumerate(filtered):
                rec["prev_passage_id"] = filtered[idx - 1]["passage_id"] if idx > 0 else None
                rec["next_passage_id"] = filtered[idx + 1]["passage_id"] if idx + 1 < len(filtered) else None
            drop_fighter_path.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in filtered) + "\n", encoding="utf-8"
            )
            with self.assertRaisesRegex(ValueError, "006-fighter-class.md"):
                link_edges.link_sd_edges(EDGES_CSV, drop_fighter_path, out_links, out_report)
            self.assertEqual(out_links.read_bytes(), sentinel_l)
            self.assertEqual(out_report.read_bytes(), sentinel_r)

    def test_unreadable_spell_header_flags_for_review(self):
        spell_lists = [
            p
            for p in self.passages
            if any(h.upper() in ("PRIEST SPELLS LIST", "WIZARD SPELL LIST") for h in p["heading_path"])
        ]
        bad_spell = {
            "passage_id": "shadowdark:SD:magic:spells:sending",
            "unit_type": "spell",
            "text": "### SENDING\n\nNo tier or class line here.",
        }
        row = {"source_id": "spell_sending", "edge_type": "CLASSIFIED_AS", "target_id": "rule_spell_tier_3"}
        defect, corr = link_edges._check_spell_classification_contradiction(row, bad_spell, spell_lists, ["sending"])
        self.assertEqual(defect, "unreadable_spell_header")
        self.assertIn("shadowdark:SD:magic:wizard-spell-list:tier-3", corr)

        # Defense-in-depth: non-spell unit_type on a spell classification also flags for review
        mislabeled = {
            "passage_id": "shadowdark:SD:magic:spells:sending",
            "unit_type": "rule",
            "text": "### SENDING\n\n*Tier 5, wizard*\n\n...",
        }
        defect2, corr2 = link_edges._check_spell_classification_contradiction(row, mislabeled, spell_lists, ["sending"])
        self.assertEqual(defect2, "non_spell_passage_type")
        self.assertIn("shadowdark:SD:magic:wizard-spell-list:tier-3", corr2)

    def test_rejects_mislabeled_sending_unit_type_and_preserves_outputs(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            out_links = td_path / "links.jsonl"
            out_report = td_path / "report.json"
            sentinel_l = b'{"keep": "links"}\n'
            sentinel_r = b'{"keep": "report"}\n'
            out_links.write_bytes(sentinel_l)
            out_report.write_bytes(sentinel_r)

            bad_type_path = td_path / "mislabeled_sending.jsonl"
            recs = []
            for p in self.passages:
                rec = dict(p)
                if rec["passage_id"] == "shadowdark:SD:magic:spells:sending":
                    rec["unit_type"] = "rule"
                recs.append(json.dumps(rec, ensure_ascii=False))
            bad_type_path.write_text("\n".join(recs) + "\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "unit_type 'rule' != source-derived 'spell'"):
                link_edges.link_sd_edges(EDGES_CSV, bad_type_path, out_links, out_report)
            self.assertEqual(out_links.read_bytes(), sentinel_l)
            self.assertEqual(out_report.read_bytes(), sentinel_r)


if __name__ == "__main__":
    unittest.main()
