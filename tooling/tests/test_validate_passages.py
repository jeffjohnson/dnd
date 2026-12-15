#!/usr/bin/env python3
"""Unit tests for tooling/common/validate_passages.py (ADR-0001 and Codex review findings)."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import validate_passages
from validate_passages import ReplayBlock


def make_record(**overrides):
    rec = {
        "schema_version": "1.0",
        "passage_id": "shadowdark:SD:classes:fighter",
        "ruleset_id": "shadowdark",
        "book_id": "sd",
        "citation_code": "SD",
        "source_id": "sd-steward-intake",
        "book_title": "Shadowdark RPG",
        "is_optional": False,
        "packet_id": None,
        "source_file": "006-fighter-class.md",
        "source_sha256": "a" * 64,
        "page_start": 18,
        "page_end": 18,
        "section": "Fighter",
        "heading_path": ["Classes", "Fighter"],
        "context_header": "Shadowdark RPG > Classes > Fighter",
        "unit_type": "class",
        "bold_terms": ["Weapon Mastery"],
        "has_table": True,
        "parent_passage_id": None,
        "prev_passage_id": None,
        "next_passage_id": None,
        "block_ids": ["B0001"],
        "approx_tokens": 328,
        "text": "## FIGHTER CLASS\n\n...",
    }
    rec.update(overrides)
    return rec


def run_on_lines(lines: list[str], source_dir: Path | None = None, block_extractor=None) -> list[str]:
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
        p = Path(f.name)
    try:
        return validate_passages.validate_jsonl(p, source_dir=source_dir, block_extractor=block_extractor)
    finally:
        p.unlink(missing_ok=True)


class TestValidatePassages(unittest.TestCase):
    def test_valid_record_passes(self):
        self.assertEqual(run_on_lines([json.dumps(make_record())]), [])

    def test_rejects_unstripped_page_marker_in_text(self):
        errs = run_on_lines([json.dumps(make_record(text="## FIGHTER CLASS {#p18}\n\nBody"))])
        self.assertTrue(any("must strip Pandoc page markers" in e for e in errs), errs)

    def test_rejects_embedded_base64_image_in_text(self):
        errs = run_on_lines([json.dumps(make_record(text="[map]: data:image/png;base64,iVBORw0KGgo="))])
        self.assertTrue(any("base64 data:image" in e for e in errs), errs)

    def test_rejects_float_page_number_consistently(self):
        errs = run_on_lines([json.dumps(make_record(page_start=18.0))])
        self.assertTrue(any("page_start" in e and "float" in e for e in errs), errs)

    def test_malformed_types_and_unhashable_block_ids_report_line_numbers_without_crashing(self):
        lines = [
            "42",
            json.dumps(make_record(citation_code=123)),
            json.dumps(make_record(parent_passage_id=["bad"])),
            json.dumps(make_record(block_ids=[[]])),
        ]
        errs = run_on_lines(lines)
        self.assertTrue(any(e.startswith("Line 1:") for e in errs), errs)
        self.assertTrue(any(e.startswith("Line 2 (citation_code):") for e in errs), errs)
        self.assertTrue(any(e.startswith("Line 3 (parent_passage_id):") for e in errs), errs)
        self.assertTrue(any(e.startswith("Line 4 (block_ids[0]):") for e in errs), errs)

    def test_rejects_empty_slug_segment_and_bad_namespace(self):
        errs1 = run_on_lines([json.dumps(make_record(passage_id="shadowdark:SD::fighter"))])
        self.assertTrue(any("passage_id" in e for e in errs1), errs1)

        errs2 = run_on_lines([json.dumps(make_record(passage_id="adnd1e:PHB:classes:fighter"))])
        self.assertTrue(any("must start with 'shadowdark:SD:'" in e for e in errs2), errs2)

    def test_rejects_mismatched_breadcrumb(self):
        errs = run_on_lines([json.dumps(make_record(context_header="Shadowdark RPG > Wrong > Path"))])
        self.assertTrue(any("context_header" in e for e in errs), errs)

    def test_rejects_self_parent_and_parent_cycle(self):
        errs_self = run_on_lines([json.dumps(make_record(parent_passage_id="shadowdark:SD:classes:fighter"))])
        self.assertTrue(any("cannot reference itself" in e for e in errs_self), errs_self)

        r1 = make_record(
            passage_id="shadowdark:SD:a",
            heading_path=["A"],
            context_header="Shadowdark RPG > A",
            parent_passage_id="shadowdark:SD:b",
            prev_passage_id=None,
            next_passage_id="shadowdark:SD:b",
            block_ids=["B0001"],
        )
        r2 = make_record(
            passage_id="shadowdark:SD:b",
            heading_path=["B"],
            context_header="Shadowdark RPG > B",
            parent_passage_id="shadowdark:SD:a",
            prev_passage_id="shadowdark:SD:a",
            next_passage_id=None,
            block_ids=["B0002"],
        )
        errs_cycle = run_on_lines([json.dumps(r1), json.dumps(r2)])
        self.assertTrue(any("cycle detected" in e for e in errs_cycle), errs_cycle)

    def test_rejects_duplicate_block_ids_within_and_across_records(self):
        errs_in = run_on_lines([json.dumps(make_record(block_ids=["B0001", "B0001"]))])
        self.assertTrue(any("duplicate items" in e for e in errs_in), errs_in)

        r1 = make_record(
            passage_id="shadowdark:SD:a",
            heading_path=["A"],
            context_header="Shadowdark RPG > A",
            next_passage_id="shadowdark:SD:b",
            block_ids=["B0001"],
        )
        r2 = make_record(
            passage_id="shadowdark:SD:b",
            heading_path=["B"],
            context_header="Shadowdark RPG > B",
            prev_passage_id="shadowdark:SD:a",
            block_ids=["B0001"],
        )
        errs_across = run_on_lines([json.dumps(r1), json.dumps(r2)])
        self.assertTrue(any("duplicate block_id" in e for e in errs_across), errs_across)

    def test_rejects_mixed_ruleset_or_book_scope(self):
        r1 = make_record(
            passage_id="shadowdark:SD:a",
            heading_path=["A"],
            context_header="Shadowdark RPG > A",
            next_passage_id="basicdnd:RC:b",
            block_ids=["B0001"],
        )
        r2 = make_record(
            passage_id="basicdnd:RC:b",
            ruleset_id="basicdnd",
            book_id="rc",
            citation_code="RC",
            source_id="rc-steward-intake",
            book_title="Rules Cyclopedia",
            heading_path=["B"],
            context_header="Rules Cyclopedia > B",
            prev_passage_id="shadowdark:SD:a",
            block_ids=["B0001"],
        )
        errs = run_on_lines([json.dumps(r1), json.dumps(r2)])
        self.assertTrue(any("mixed book/source scope" in e for e in errs), errs)

    def test_source_replay_fails_closed_without_extractor(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "001.md"
            src.write_bytes(b"hello")
            rec = make_record(
                ruleset_id="unknown-ruleset",
                passage_id="unknown-ruleset:SD:a",
                heading_path=["A"],
                context_header="Shadowdark RPG > A",
                source_file="001.md",
                source_sha256=hashlib.sha256(b"hello").hexdigest(),
            )
            errs = run_on_lines([json.dumps(rec)], source_dir=Path(td))
            self.assertTrue(any("no block extractor available" in e for e in errs), errs)

    def test_source_replay_verification_checks_text_pages_inventory_and_headings(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "006-fighter-class.md"
            src.write_bytes(b"raw markdown bytes")
            sha = hashlib.sha256(b"raw markdown bytes").hexdigest()
            rec = make_record(
                passage_id="shadowdark:SD:fighter",
                source_sha256=sha,
                page_start=18,
                page_end=18,
                section="Fighter",
                heading_path=["Fighter"],
                context_header="Shadowdark RPG > Fighter",
                unit_type="rule",
                block_ids=["B0001", "B0002"],
                has_table=False,
                text="## Fighter\n\nBody text",
            )
            blocks = [
                ReplayBlock("B0001", "heading", "## Fighter", 18, 18, heading_level=2, heading_title="Fighter"),
                ReplayBlock("B0002", "paragraph", "Body text", 18, 18),
            ]
            extractor = lambda _p, _cp: (blocks, 18)

            self.assertEqual(run_on_lines([json.dumps(rec)], source_dir=Path(td), block_extractor=extractor), [])

            # Tampered text fails replay
            errs_txt = run_on_lines([json.dumps(dict(rec, text="Altered text"))], source_dir=Path(td), block_extractor=extractor)
            self.assertTrue(any("verbatim source block replay" in e for e in errs_txt), errs_txt)

            # Tampered page bounds fail replay
            errs_pg = run_on_lines(
                [json.dumps(dict(rec, page_start=999, page_end=999))],
                source_dir=Path(td),
                block_extractor=extractor,
            )
            self.assertTrue(any("page bounds (999–999) != source-derived (18–18)" in e for e in errs_pg), errs_pg)

            # Omitted non-container heading fails replay
            rec_no_h = dict(rec, block_ids=["B0002"], text="Body text")
            errs_h = run_on_lines([json.dumps(rec_no_h)], source_dir=Path(td), block_extractor=extractor)
            self.assertTrue(any("omitted non-container heading B0001" in e for e in errs_h), errs_h)

            # Missing extra file in source_dir fails inventory coverage check
            (Path(td) / "007-missing.md").write_bytes(b"extra")
            errs_inv = run_on_lines([json.dumps(rec)], source_dir=Path(td), block_extractor=extractor)
            self.assertTrue(any("007-missing.md" in e and "zero passages in export" in e for e in errs_inv), errs_inv)


if __name__ == "__main__":
    unittest.main()
