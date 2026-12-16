#!/usr/bin/env python3
"""End-to-end and adversarial regression tests for tooling/common/basicdnd/jsonl/converter.py."""
from __future__ import annotations

import hashlib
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


converter = _load_module("basicdnd_jsonl_converter", REPO_ROOT / "tooling" / "common" / "basicdnd" / "jsonl" / "converter.py")
import validate_passages  # noqa: E402

RC_INPUT_DIR = REPO_ROOT / "books" / "basicdnd" / "rc" / "packets" / "completed"
RC_OUTPUT_FILE = REPO_ROOT / "books" / "basicdnd" / "rc" / "jsonl" / "passages.jsonl"
VALIDATOR_CLI = REPO_ROOT / "tooling" / "common" / "validate_passages.py"


class TestBasicDndRcJsonl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert RC_OUTPUT_FILE.exists(), f"Run basicdnd converter first to create {RC_OUTPUT_FILE}"
        cls.passages = [json.loads(l) for l in RC_OUTPUT_FILE.read_text(encoding="utf-8").splitlines() if l.strip()]
        cls.by_id = {p["passage_id"]: p for p in cls.passages}

    def test_passes_shared_validator_and_cli_with_full_source_replay(self):
        errs = validate_passages.validate_jsonl(RC_OUTPUT_FILE, source_dir=RC_INPUT_DIR)
        self.assertEqual(errs, [])

        proc = subprocess.run(
            [sys.executable, str(VALIDATOR_CLI), str(RC_OUTPUT_FILE), "--source-dir", str(RC_INPUT_DIR)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_every_passage_has_packet_id_clean_text_and_expected_scope(self):
        for p in self.passages:
            self.assertEqual(p["ruleset_id"], "basicdnd")
            self.assertEqual(p["book_id"], "rc")
            self.assertEqual(p["citation_code"], "RC")
            self.assertEqual(p["source_id"], "rc-steward-intake")
            self.assertEqual(p["book_title"], "Rules Cyclopedia")
            self.assertTrue(p["packet_id"] and p["packet_id"].startswith("PKT-RC-"), p["passage_id"])
            self.assertEqual(p["source_file"], f"{p['packet_id']}/source.md")
            self.assertNotRegex(p["text"], r"\{#p\d+", f"Page marker leaked in {p['passage_id']}")
            self.assertNotIn("data:image/", p["text"].lower())

    def test_classes_subclasses_and_optional_flags(self):
        classes = [p for p in self.passages if p["unit_type"] == "class"]
        self.assertEqual(len(classes), 9)
        opt_classes = sorted(p["section"] for p in classes if p["is_optional"])
        core_classes = sorted(p["section"] for p in classes if not p["is_optional"])
        self.assertEqual(opt_classes, ["Druid (Optional)", "Mystic (Optional)"])
        self.assertEqual(core_classes, ["Cleric", "Dwarf", "Elf", "Fighter", "Halfling", "Magic-User", "Thief"])

        subclasses = sorted(p["section"] for p in self.passages if p["unit_type"] == "subclass")
        self.assertEqual(subclasses, ["Avengers", "Knights", "Paladins"])

    def test_all_202_rc_spells_are_individual_spell_passages(self):
        range_re = re.compile(r"\*\*Range:\*\*")
        dur_re = re.compile(r"\*\*Duration:\*\*")

        spells = [p for p in self.passages if p["unit_type"] == "spell"]
        self.assertEqual(len(spells), 202)
        for p in spells:
            self.assertLessEqual(len(range_re.findall(p["text"])), 1, p["passage_id"])

        non_spell_with_header = [
            p["passage_id"]
            for p in self.passages
            if p["unit_type"] != "spell" and range_re.search(p["text"]) and dur_re.search(p["text"])
        ]
        self.assertEqual(
            non_spell_with_header,
            ["basicdnd:RC:chapter-3-spells-and-spellcasting:introduction-to-spellcasting:reading-spell-descriptions"],
        )

        # Shared spell names across clerical and magical lists retain distinct passage_ids
        self.assertIn("basicdnd:RC:chapter-3-spells-and-spellcasting:first-level-clerical-spells:light", self.by_id)
        self.assertIn("basicdnd:RC:chapter-3-spells-and-spellcasting:first-level-magical-spells:light", self.by_id)

    def test_inline_page_marker_spans_traveling_fighters_and_places_paladins_on_p18(self):
        tf = self.by_id["basicdnd:RC:chapter-2-the-character-classes:fighter:higher-experience-levels:traveling-fighters"]
        self.assertEqual((tf["page_start"], tf["page_end"]), (17, 18))
        pal = self.by_id["basicdnd:RC:chapter-2-the-character-classes:fighter:higher-experience-levels:paladins"]
        self.assertEqual((pal["page_start"], pal["page_end"]), (18, 18))
        avg = self.by_id["basicdnd:RC:chapter-2-the-character-classes:fighter:higher-experience-levels:avengers"]
        self.assertEqual((avg["page_start"], avg["page_end"]), (18, 19))

    def test_deterministic_regeneration_and_atomic_preservation_on_failure(self):
        with tempfile.TemporaryDirectory() as td:
            out_path = Path(td) / "passages.jsonl"
            converter.convert_rc(RC_INPUT_DIR, out_path)
            self.assertEqual(
                hashlib.sha256(out_path.read_bytes()).hexdigest(),
                hashlib.sha256(RC_OUTPUT_FILE.read_bytes()).hexdigest(),
            )

            sentinel = out_path.read_bytes()
            with self.assertRaises(RuntimeError):
                converter.convert_rc(RC_INPUT_DIR, out_path, ruleset_id="INVALID_RULESET")
            self.assertEqual(out_path.read_bytes(), sentinel)

    def test_cli_replay_rejects_tampered_rc_text_and_pages(self):
        with tempfile.TemporaryDirectory() as td:
            # Tampered text
            tmp1 = Path(td) / "tampered_text.jsonl"
            recs1 = []
            for p in self.passages:
                rec = dict(p)
                if rec["section"] == "Paladins":
                    rec["text"] = rec["text"].replace("detect evil", "detect treasure")
                recs1.append(json.dumps(rec, ensure_ascii=False))
            tmp1.write_text("\n".join(recs1) + "\n", encoding="utf-8")
            proc1 = subprocess.run(
                [sys.executable, str(VALIDATOR_CLI), str(tmp1), "--source-dir", str(RC_INPUT_DIR)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc1.returncode, 0, proc1.stdout)
            self.assertIn("verbatim source block replay", proc1.stdout)

            # Tampered page bounds
            tmp2 = Path(td) / "tampered_page.jsonl"
            recs2 = []
            for p in self.passages:
                rec = dict(p)
                if rec["section"] == "Paladins":
                    rec["page_start"] = 17
                    rec["page_end"] = 17
                recs2.append(json.dumps(rec, ensure_ascii=False))
            tmp2.write_text("\n".join(recs2) + "\n", encoding="utf-8")
            proc2 = subprocess.run(
                [sys.executable, str(VALIDATOR_CLI), str(tmp2), "--source-dir", str(RC_INPUT_DIR)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc2.returncode, 0, proc2.stdout)
            self.assertIn("page bounds (17–17) != source-derived (18–18)", proc2.stdout)


if __name__ == "__main__":
    unittest.main()
