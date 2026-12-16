#!/usr/bin/env python3
"""End-to-end and adversarial regression tests for tooling/common/shadowdark/jsonl/converter.py."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tooling" / "common"))


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


converter = _load_module("shadowdark_jsonl_converter", REPO_ROOT / "tooling" / "common" / "shadowdark" / "jsonl" / "converter.py")
import validate_passages  # noqa: E402

SD_INPUT_DIR = REPO_ROOT / "books" / "shadowdark" / "sd" / "packets" / "incoming"
SD_OUTPUT_FILE = REPO_ROOT / "books" / "shadowdark" / "sd" / "jsonl" / "passages.jsonl"
VALIDATOR_CLI = REPO_ROOT / "tooling" / "common" / "validate_passages.py"


class TestShadowdarkCoreJsonl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert SD_OUTPUT_FILE.exists(), f"Run converter first to create {SD_OUTPUT_FILE}"
        cls.passages = [json.loads(line) for line in SD_OUTPUT_FILE.read_text(encoding="utf-8").splitlines()]
        cls.by_id = {p["passage_id"]: p for p in cls.passages}

    def test_passes_shared_validator_with_full_source_replay(self):
        errs = validate_passages.validate_jsonl(
            SD_OUTPUT_FILE,
            source_dir=SD_INPUT_DIR,
            block_extractor=converter.extract_replay_blocks,
        )
        self.assertEqual(errs, [])

    def test_fighter_class_combines_talents_table_and_indexes_bold_terms(self):
        fighter = self.by_id["shadowdark:SD:characters:fighter-class"]
        self.assertEqual(fighter["unit_type"], "class")
        self.assertEqual(fighter["page_start"], 18)
        self.assertEqual(fighter["page_end"], 18)
        self.assertFalse(fighter["is_optional"])
        self.assertTrue(fighter["has_table"])
        self.assertIn("Weapon Mastery", fighter["bold_terms"])
        self.assertIn("FIGHTER TALENTS TABLE", fighter["text"])
        self.assertEqual(fighter["context_header"], "Shadowdark RPG > CHARACTERS > FIGHTER CLASS")

    def test_ancestry_does_not_inherit_prior_packet_l2_table_heading(self):
        human = self.by_id["shadowdark:SD:characters:human"]
        self.assertEqual(human["unit_type"], "ancestry")
        self.assertEqual(human["heading_path"], ["CHARACTERS", "HUMAN"])
        self.assertEqual(human["next_passage_id"], "shadowdark:SD:characters:fighter-class")

    def test_spells_carry_container_heading_across_packets(self):
        acid = self.by_id["shadowdark:SD:magic:spells:acid-arrow"]
        self.assertEqual(acid["unit_type"], "spell")
        self.assertEqual(acid["heading_path"], ["MAGIC", "SPELLS", "ACID ARROW"])
        shape = self.by_id["shadowdark:SD:magic:spells:shapechange"]
        self.assertEqual(shape["unit_type"], "spell")
        self.assertEqual(shape["heading_path"], ["MAGIC", "SPELLS", "SHAPECHANGE"])

    def test_optional_modes_marked_optional_while_core_is_false(self):
        pulp = self.by_id["shadowdark:SD:the-game-master:modes-of-play:pulp-mode"]
        self.assertTrue(pulp["is_optional"])
        self.assertEqual(pulp["unit_type"], "optional_rule")
        combat = self.by_id["shadowdark:SD:gameplay:combat"]
        self.assertFalse(combat["is_optional"])

    def test_same_level_consecutive_heading_is_preserved_in_block_ids(self):
        castle = self.by_id["shadowdark:SD:the-game-master:castle-district-encounters-table"]
        self.assertIn("B0001", castle["block_ids"])
        self.assertIn("### CASTLE DISTRICT", castle["text"])
        self.assertNotIn("{#p146}", castle["text"])
        self.assertEqual(castle["page_start"], 146)

    def test_no_page_markers_remain_in_passage_text(self):
        for p in self.passages:
            self.assertNotRegex(p["text"], r"\{#p\d+", f"Page marker leaked in {p['passage_id']}")

    # --- Codex 2026-12-14 Finding 1: Structural-unit page attribution ---

    def test_wrapped_paragraph_ending_in_page_marker_belongs_entirely_to_marker_page(self):
        md = (
            "## Primary Source Material\n\n"
            "## RULE {#p4}\n\n"
            "First line of wrapped paragraph\n"
            "second line ends on page six. {#p6}\n"
        )
        blocks, cur_page = converter.parse_blocks(converter.extract_primary_body(md), initial_page=None)
        self.assertEqual(cur_page, 6)
        para = next(b for b in blocks if b.kind == "paragraph")
        self.assertEqual((para.page_start, para.page_end), (6, 6))

    def test_inline_mid_paragraph_marker_spans_previous_to_new_page(self):
        md = (
            "## Primary Source Material\n\n"
            "## RULE {#p4}\n\n"
            "A good GM makes each game a surpassing {#p6} challenge.\n"
        )
        blocks, cur_page = converter.parse_blocks(converter.extract_primary_body(md), initial_page=None)
        self.assertEqual(cur_page, 6)
        para = next(b for b in blocks if b.kind == "paragraph")
        self.assertEqual((para.page_start, para.page_end), (4, 6))

    def test_opening_paragraph_without_page_locator_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            in_dir = Path(td) / "in"
            in_dir.mkdir()
            (in_dir / "001-test.md").write_text(
                "## Primary Source Material\n\n"
                "## OPENING\n\n"
                "Opening paragraph with no page locator.\n\n"
                "Later paragraph with a marker. {#p6}\n",
                encoding="utf-8",
            )
            out_path = Path(td) / "out" / "passages.jsonl"
            with self.assertRaisesRegex(ValueError, "unresolvable page attribution"):
                converter.convert_sd_core(in_dir, out_path)
            self.assertFalse(out_path.exists())

    # --- Codex 2026-12-14 Finding 3: Preserve prior valid export on failure ---

    def test_failed_conversion_preserves_preexisting_output_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            in_dir = Path(td) / "in"
            in_dir.mkdir()
            (in_dir / "001-test.md").write_text(
                "## Primary Source Material\n\n## RULE {#p1}\n\nValid rule text.\n",
                encoding="utf-8",
            )
            out_path = Path(td) / "passages.jsonl"
            sentinel = b'{"previous": "valid export"}\n'
            out_path.write_bytes(sentinel)

            with self.assertRaises(RuntimeError):
                converter.convert_sd_core(in_dir, out_path, ruleset_id="INVALID_RULESET")

            self.assertEqual(out_path.read_bytes(), sentinel)
            # No leftover temp files in destination directory
            self.assertEqual([p.name for p in Path(td).iterdir() if p.is_file()], ["passages.jsonl"])

    # --- Codex 2026-12-14 Finding 2: Complete replay tamper checks on fresh temp copy of SD export ---

    def test_cli_replay_rejects_tampered_fighter_text_with_valid_sha(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_jsonl = Path(td) / "passages.jsonl"
            tampered = []
            for p in self.passages:
                rec = dict(p)
                if rec["passage_id"] == "shadowdark:SD:characters:fighter-class":
                    rec["text"] = rec["text"].replace("Weapon Mastery", "Tampered Mastery")
                tampered.append(json.dumps(rec, ensure_ascii=False))
            tmp_jsonl.write_text("\n".join(tampered) + "\n", encoding="utf-8")

            proc = subprocess.run(
                [sys.executable, str(VALIDATOR_CLI), str(tmp_jsonl), "--source-dir", str(SD_INPUT_DIR)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertIn("verbatim source block replay", proc.stdout)

    def test_replay_rejects_removed_source_file_with_reconnected_neighbors(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_jsonl = Path(td) / "passages.jsonl"
            filtered = [dict(p) for p in self.passages if p["source_file"] != "006-fighter-class.md"]
            for idx, rec in enumerate(filtered):
                rec["prev_passage_id"] = filtered[idx - 1]["passage_id"] if idx > 0 else None
                rec["next_passage_id"] = filtered[idx + 1]["passage_id"] if idx + 1 < len(filtered) else None
            tmp_jsonl.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in filtered) + "\n", encoding="utf-8")

            errs = validate_passages.validate_jsonl(tmp_jsonl, source_dir=SD_INPUT_DIR)
            self.assertTrue(any("006-fighter-class.md" in e and "zero passages in export" in e for e in errs), errs)

    def test_replay_rejects_tampered_fighter_page_bounds(self):
        with tempfile.TemporaryDirectory() as td:
            tmp_jsonl = Path(td) / "passages.jsonl"
            tampered = []
            for p in self.passages:
                rec = dict(p)
                if rec["passage_id"] == "shadowdark:SD:characters:fighter-class":
                    rec["page_start"] = 999
                    rec["page_end"] = 999
                tampered.append(json.dumps(rec, ensure_ascii=False))
            tmp_jsonl.write_text("\n".join(tampered) + "\n", encoding="utf-8")

            errs = validate_passages.validate_jsonl(tmp_jsonl, source_dir=SD_INPUT_DIR)
            self.assertTrue(any("page bounds (999–999) != source-derived (18–18)" in e for e in errs), errs)

    # --- Codex 2026-12-14 (Entry 010 validation): Classification, grouping, order, metadata, trailing spaces & lists ---

    def test_all_monster_stat_blocks_are_separate_monster_passages(self):
        # Independent source scan (does not reuse converter regex constants)
        ac_re = re.compile(r"\*\*AC:?\*\*\s+\S")
        hp_re = re.compile(r"\*\*HP:?\*\*\s+\S")

        source_stat_block_count = 0
        for src in sorted(SD_INPUT_DIR.glob("*.md")):
            body = converter.extract_primary_body(src.read_text(encoding="utf-8"))
            source_stat_block_count += min(len(ac_re.findall(body)), len(hp_re.findall(body)))
        self.assertEqual(source_stat_block_count, 243)

        non_monster = [
            p["passage_id"]
            for p in self.passages
            if p["unit_type"] != "monster" and ac_re.search(p["text"]) and hp_re.search(p["text"])
        ]
        self.assertEqual(non_monster, [])

        monster_passages_with_sb = []
        multi_creature = []
        for p in self.passages:
            n_ac = len(ac_re.findall(p["text"]))
            n_hp = len(hp_re.findall(p["text"]))
            paired = min(n_ac, n_hp)
            if paired > 1:
                multi_creature.append((p["passage_id"], paired))
            if p["unit_type"] == "monster" and paired == 1:
                monster_passages_with_sb.append(p["passage_id"])

        self.assertEqual(multi_creature, [])
        self.assertEqual(len(monster_passages_with_sb), 243)

        # Explicit Drow overview vs Drow creature and Hydra (nonnumeric HP) assertions
        self.assertEqual(self.by_id["shadowdark:SD:monsters:monster-statistics:drow"]["unit_type"], "rule")
        drow_creature = self.by_id["shadowdark:SD:monsters:monster-statistics:drow:drow"]
        self.assertEqual(drow_creature["unit_type"], "monster")
        self.assertEqual(drow_creature["page_start"], 212)
        hydra = self.by_id["shadowdark:SD:monsters:monster-statistics:hydra"]
        self.assertEqual(hydra["unit_type"], "monster")
        self.assertIn("**HP:** *", hydra["text"])

        for pid in [
            "shadowdark:SD:monsters:monster-statistics:kraken",
            "shadowdark:SD:monsters:monster-statistics:zombie",
            "shadowdark:SD:monsters:monster-statistics:hags:hag-night",
            "shadowdark:SD:monsters:monster-statistics:hags:hag-sea",
            "shadowdark:SD:monsters:monster-statistics:hags:hag-weald",
            "shadowdark:SD:monsters:monster-statistics:outsiders:primordial-slime",
            "shadowdark:SD:monsters:monster-statistics:outsiders:rime-walker",
            "shadowdark:SD:monsters:monster-statistics:outsiders:void-spawn",
            "shadowdark:SD:monsters:monster-statistics:outsiders:void-spider",
            "shadowdark:SD:monsters:monster-statistics:viperians:viperian",
            "shadowdark:SD:monsters:monster-statistics:viperians:viperian-ophid",
            "shadowdark:SD:monsters:monster-statistics:viperians:viperian-wizard",
        ]:
            self.assertIn(pid, self.by_id)
            self.assertEqual(self.by_id[pid]["unit_type"], "monster")

    def test_class_rule_item_disambiguation(self):
        classes = [p["passage_id"] for p in self.passages if p["unit_type"] == "class"]
        self.assertEqual(
            classes,
            [
                "shadowdark:SD:characters:fighter-class",
                "shadowdark:SD:characters:priest-class",
                "shadowdark:SD:characters:thief-class",
                "shadowdark:SD:characters:wizard-class",
            ],
        )
        self.assertEqual(self.by_id["shadowdark:SD:characters:starting-gear-ac:armor-class"]["unit_type"], "rule")
        self.assertEqual(self.by_id["shadowdark:SD:monsters:monster-attributes:armor-class"]["unit_type"], "rule")
        self.assertEqual(self.by_id["shadowdark:SD:gameplay:making-checks:difficulty-class"]["unit_type"], "rule")
        self.assertEqual(self.by_id["shadowdark:SD:treasure:magic-items:portable-hole"]["unit_type"], "item")

    def _run_cli_replay(self, records: list[dict]) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as td:
            tmp_jsonl = Path(td) / "passages.jsonl"
            tmp_jsonl.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n",
                encoding="utf-8",
            )
            return subprocess.run(
                [sys.executable, str(VALIDATOR_CLI), str(tmp_jsonl), "--source-dir", str(SD_INPUT_DIR)],
                capture_output=True,
                text=True,
            )

    def _reconnect(self, records: list[dict]) -> list[dict]:
        out = [dict(r) for r in records]
        for idx, rec in enumerate(out):
            rec["prev_passage_id"] = out[idx - 1]["passage_id"] if idx > 0 else None
            rec["next_passage_id"] = out[idx + 1]["passage_id"] if idx + 1 < len(out) else None
        return out

    def test_cli_replay_rejects_swapped_passages_within_file_and_across_files(self):
        # Swap two adjacent spells within the same file (020-spells-...)
        idx_same = next(
            i for i in range(len(self.passages) - 1)
            if self.passages[i]["passage_id"] == "shadowdark:SD:magic:spells:acid-arrow"
        )
        swapped_within = list(self.passages)
        swapped_within[idx_same], swapped_within[idx_same + 1] = swapped_within[idx_same + 1], swapped_within[idx_same]
        proc_within = self._run_cli_replay(self._reconnect(swapped_within))
        self.assertNotEqual(proc_within.returncode, 0, proc_within.stdout)
        self.assertIn("out of source block order", proc_within.stdout)

        # Swap two adjacent passages across files (human -> fighter-class)
        idx_cross = next(
            i for i in range(len(self.passages) - 1)
            if self.passages[i]["passage_id"] == "shadowdark:SD:characters:human"
        )
        swapped_cross = list(self.passages)
        swapped_cross[idx_cross], swapped_cross[idx_cross + 1] = swapped_cross[idx_cross + 1], swapped_cross[idx_cross]
        proc_cross = self._run_cli_replay(self._reconnect(swapped_cross))
        self.assertNotEqual(proc_cross.returncode, 0, proc_cross.stdout)
        self.assertIn("out of source order", proc_cross.stdout)

    def test_cli_replay_rejects_relabeled_fighter_heading_and_unregistered_source_id(self):
        relabeled = []
        for p in self.passages:
            rec = dict(p)
            if rec["passage_id"] == "shadowdark:SD:characters:fighter-class":
                rec["section"] = "PRIEST CLASS"
                rec["heading_path"] = ["CHARACTERS", "PRIEST CLASS"]
                rec["context_header"] = "Shadowdark RPG > CHARACTERS > PRIEST CLASS"
            relabeled.append(rec)
        proc_relabel = self._run_cli_replay(relabeled)
        self.assertNotEqual(proc_relabel.returncode, 0, proc_relabel.stdout)
        self.assertIn("!= source heading 'FIGHTER CLASS'", proc_relabel.stdout)

        bad_src = [dict(p, source_id="unknown-printing") for p in self.passages]
        proc_src = self._run_cli_replay(bad_src)
        self.assertNotEqual(proc_src.returncode, 0, proc_src.stdout)
        self.assertIn("unregistered source_id 'unknown-printing'", proc_src.stdout)

    def test_cli_replay_rejects_wrong_ancestor_missing_ancestor_and_mismatched_book_title(self):
        # 1. Unrelated ancestor ["HUMAN", "FIGHTER CLASS"]
        wrong_anc = []
        for p in self.passages:
            rec = dict(p)
            if rec["passage_id"] == "shadowdark:SD:characters:fighter-class":
                rec["heading_path"] = ["HUMAN", "FIGHTER CLASS"]
                rec["context_header"] = "Shadowdark RPG > HUMAN > FIGHTER CLASS"
            wrong_anc.append(rec)
        proc1 = self._run_cli_replay(wrong_anc)
        self.assertNotEqual(proc1.returncode, 0, proc1.stdout)
        self.assertIn("heading_path ['HUMAN', 'FIGHTER CLASS'] != source-derived ['CHARACTERS', 'FIGHTER CLASS']", proc1.stdout)

        # 2. Missing ancestor ["FIGHTER CLASS"]
        missing_anc = []
        for p in self.passages:
            rec = dict(p)
            if rec["passage_id"] == "shadowdark:SD:characters:fighter-class":
                rec["heading_path"] = ["FIGHTER CLASS"]
                rec["context_header"] = "Shadowdark RPG > FIGHTER CLASS"
            missing_anc.append(rec)
        proc2 = self._run_cli_replay(missing_anc)
        self.assertNotEqual(proc2.returncode, 0, proc2.stdout)
        self.assertIn("heading_path ['FIGHTER CLASS'] != source-derived ['CHARACTERS', 'FIGHTER CLASS']", proc2.stdout)

        # 3. Single-record altered book_title
        bad_title = []
        for p in self.passages:
            rec = dict(p)
            if rec["passage_id"] == "shadowdark:SD:characters:fighter-class":
                rec["book_title"] = "Unrelated Book"
                rec["context_header"] = "Unrelated Book > CHARACTERS > FIGHTER CLASS"
            bad_title.append(rec)
        proc3 = self._run_cli_replay(bad_title)
        self.assertNotEqual(proc3.returncode, 0, proc3.stdout)
        self.assertIn("mixed book/source scope", proc3.stdout)

    def test_trailing_spaces_after_eol_marker_and_per_list_item_pages(self):
        md_spaces = (
            "## Primary Source Material\n\n"
            "## RULE {#p4}\n\n"
            "Wrapped line one\n"
            "wrapped line two ends on six. {#p6}  \n"
        )
        blocks_sp, cur_p = converter.parse_blocks(converter.extract_primary_body(md_spaces), initial_page=None)
        self.assertEqual(cur_p, 6)
        para = next(b for b in blocks_sp if b.kind == "paragraph")
        self.assertEqual((para.page_start, para.page_end), (6, 6))

        md_list = (
            "## Primary Source Material\n\n"
            "## LIST RULE {#p4}\n\n"
            "- First list item stays on four.\n"
            "- Second list item moves to six. {#p6}\n"
        )
        blocks_li, cur_p2 = converter.parse_blocks(converter.extract_primary_body(md_list), initial_page=None)
        self.assertEqual(cur_p2, 6)
        items = [b for b in blocks_li if b.kind == "list"]
        self.assertEqual(len(items), 2)
        self.assertEqual((items[0].page_start, items[0].page_end), (4, 4))
        self.assertEqual((items[1].page_start, items[1].page_end), (6, 6))
        self.assertEqual(
            validate_passages.join_replay_blocks(items),
            "- First list item stays on four.\n- Second list item moves to six. {#p6}",
        )


class TestShadowdarkCursedScrollsJsonl(unittest.TestCase):
    EXPECTED_BOOKS = {
        "cs1": {"citation": "CS1", "monsters": 14, "spells": 46, "classes": 3},
        "cs2": {"citation": "CS2", "monsters": 14, "spells": 0, "classes": 3},
        "cs3": {"citation": "CS3", "monsters": 12, "spells": 20, "classes": 2},
    }

    def test_cs1_cs2_cs3_pass_full_replay_and_invariants(self):
        ac_re = re.compile(r"\*\*AC:?\*\*\s+\S")
        hp_re = re.compile(r"\*\*HP:?\*\*\s+\S")

        for bkey, exp in self.EXPECTED_BOOKS.items():
            in_dir = REPO_ROOT / "books" / "shadowdark" / bkey / "packets" / "incoming"
            out_file = REPO_ROOT / "books" / "shadowdark" / bkey / "jsonl" / "passages.jsonl"
            self.assertTrue(out_file.exists(), f"Missing {out_file}")

            errs = validate_passages.validate_jsonl(out_file, source_dir=in_dir)
            self.assertEqual(errs, [], f"{bkey} replay errors: {errs}")

            ps = [json.loads(l) for l in out_file.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertTrue(all(p["is_optional"] is True for p in ps), f"{bkey}: all passages must be optional")
            self.assertTrue(all(p["citation_code"] == exp["citation"] for p in ps))
            self.assertTrue(all("data:image/" not in p["text"].lower() for p in ps))
            self.assertTrue(all(not re.search(r"\{#p\d+", p["text"]) for p in ps))

            # Independent stat-block count matches 1-to-1 with monster passages
            src_sb = 0
            for src in sorted(in_dir.glob("*.md")):
                body = converter.extract_primary_body(src.read_text(encoding="utf-8"))
                src_sb += min(len(ac_re.findall(body)), len(hp_re.findall(body)))
            self.assertEqual(src_sb, exp["monsters"], bkey)

            mon_with_sb = [
                p["passage_id"]
                for p in ps
                if p["unit_type"] == "monster" and min(len(ac_re.findall(p["text"])), len(hp_re.findall(p["text"]))) == 1
            ]
            self.assertEqual(len(mon_with_sb), exp["monsters"], bkey)
            self.assertEqual(sum(1 for p in ps if p["unit_type"] == "spell"), exp["spells"], bkey)
            self.assertEqual(sum(1 for p in ps if p["unit_type"] == "class"), exp["classes"], bkey)

    def test_cs3_empty_map_heading_stays_on_p25_and_arctic_sea_encounters_spans_26_to_27(self):
        cs3_file = REPO_ROOT / "books" / "shadowdark" / "cs3" / "jsonl" / "passages.jsonl"
        by_id = {
            p["passage_id"]: p
            for p in (json.loads(l) for l in cs3_file.read_text(encoding="utf-8").splitlines() if l.strip())
        }
        abbot = by_id["shadowdark:CS3:gameplay:wortwick-monastery:7-abbots-quarters"]
        arctic = by_id["shadowdark:CS3:gameplay:arctic-sea-encounters"]
        self.assertEqual((abbot["page_start"], abbot["page_end"]), (25, 25))
        self.assertIn("### MAP DESCRIPTION", abbot["text"])
        self.assertEqual((arctic["page_start"], arctic["page_end"]), (26, 27))
        self.assertNotIn("MAP DESCRIPTION", arctic["text"])

    def test_empty_subheading_before_page_boundary_stays_with_preceding_passage(self):
        with tempfile.TemporaryDirectory() as td:
            in_dir = Path(td) / "in"
            in_dir.mkdir()
            (in_dir / "001-test.md").write_text(
                "::: {#p25}\n:::\n\n"
                "## MAP SECTION\n\n"
                "### 7. ROOM\n\n"
                "Room text and map.\n\n"
                "### MAP DESCRIPTION\n\n"
                "::: {#p26}\n:::\n\n"
                "## NEXT TABLE\n\n"
                "Table prose on p26.\n",
                encoding="utf-8",
            )
            out_path = Path(td) / "passages.jsonl"
            ps = converter.convert_shadowdark_book(
                input_dir=in_dir,
                output_path=out_path,
                book_id="cs3",
                citation_code="CS3",
                source_id="cs3-steward-intake",
                book_title="Cursed Scroll 3: Midnight Sun",
                default_is_optional=True,
            )
            by_sec = {p["section"]: p for p in ps}
            self.assertEqual((by_sec["7. ROOM"]["page_start"], by_sec["7. ROOM"]["page_end"]), (25, 25))
            self.assertIn("### MAP DESCRIPTION", by_sec["7. ROOM"]["text"])
            self.assertEqual((by_sec["NEXT TABLE"]["page_start"], by_sec["NEXT TABLE"]["page_end"]), (26, 26))
            self.assertNotIn("MAP DESCRIPTION", by_sec["NEXT TABLE"]["text"])


if __name__ == "__main__":
    unittest.main()
