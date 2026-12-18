#!/usr/bin/env python3
"""Deterministic Shadowdark Core (SD) Markdown -> Passage JSONL converter (ADR-0001).

Conforms to:
  - adr/ADR-0001-jsonl-first-passage-ingestion.md
  - contracts/PASSAGE_JSONL.md
  - contracts/SOURCE_MARKDOWN.md
  - schemas/common/passage.schema.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "tooling" / "common"))
import validate_passages  # noqa: E402
from validate_passages import ReplayBlock, join_replay_blocks, strip_page_markers_from_text  # noqa: E402

PAGE_MARKER_RE = re.compile(r"(?:\[\])?\{#p(\d+)(?:-cont)?(?:\s+[^}]*)?\}")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
DIV_START_RE = re.compile(r"^:::\s*\{#p(\d+)(?:-cont)?([^}]*)\}\s*$")
DIV_END_RE = re.compile(r"^:::\s*$")
BASE64_IMAGE_LINE_RE = re.compile(r"^\s*(?:\[[^\]]+\]:\s*|!\[[^\]]*\]\()data:image/[a-z0-9.+-]+;base64,", re.IGNORECASE)
LIST_ITEM_RE = re.compile(r"^\s*(?:[-*]|\d+\.)\s+")
BOLD_LEADIN_RE = re.compile(r"^\*\*([^*]+?)(?:\.|\:)\*\*", re.M)
STAT_BLOCK_AC_RE = re.compile(r"\*\*AC:?\*\*\s+\S")
STAT_BLOCK_HP_RE = re.compile(r"\*\*HP:?\*\*\s+\S")
WHOLE_WORD_TABLE_RE = re.compile(r"\bTABLES?\b")

NON_CONTENT_PAGE_CLASSES = {
    ".full-page-artwork",
    ".page-intentionally-ignored",
    ".blank-page",
    ".front-cover",
    ".back-cover",
}

# Real L1 chapters in Shadowdark Core (004-stats has a stray L1 `# STATS` that belongs under CHARACTERS)
SD_TRUE_CHAPTERS = {
    "SHADOWDARK",
    "INTRODUCTION",
    "CHARACTERS",
    "MAGIC",
    "GAMEPLAY",
    "THE GAME MASTER",
    "MONSTERS",
    "TREASURE",
}

# Exact character class headings across Shadowdark Core + Cursed Scrolls 1-3
SHADOWDARK_CLASS_HEADINGS = {
    "FIGHTER CLASS",
    "PRIEST CLASS",
    "THIEF CLASS",
    "WIZARD CLASS",
    "KNIGHT OF ST. YDRIS CLASS",
    "WARLOCK CLASS",
    "WITCH",
    "DESERT RIDER CLASS",
    "PIT FIGHTER CLASS",
    "RAS-GODAI CLASS",
    "SEA WOLF CLASS",
    "SEER CLASS",
}

# Catalog containers whose child entries remain individual passages rather than merging together
CATALOG_CONTAINERS = {
    "ANCESTRY",
    "DEITIES",
    "SPELLS",
    "SEER SPELLS",
    "MONSTER STATISTICS",
    "MAGIC ITEMS",
    "DIABOLICAL TREASURE",
    "SEA WOLF PLUNDER FROM DISTANT LANDS",
    "MODES OF PLAY",
    "MONSTER FAMILIES",
    "ANGELS",
    "DEMONS",
    "DEVILS",
    "DINOSAURS",
    "DRAGONS",
    "DROW",
    "ELEMENTALS",
    "GIANTS",
    "GOBLINS",
    "GOLEMS",
    "HAGS",
    "LYCANTHROPES",
    "OOZES",
    "OUTSIDERS",
    "VIPERIANS",
}

MULTI_PACKET_CONTAINERS = {"SPELLS", "SEER SPELLS", "MONSTER STATISTICS", "MAGIC ITEMS"}

# Shadowdark book metadata defaults (verified against rulesets/shadowdark/registries/books.yaml & sources.yaml)
SHADOWDARK_BOOKS: dict[str, dict[str, Any]] = {
    "sd": {
        "book_id": "sd",
        "citation_code": "SD",
        "source_id": "sd-steward-intake",
        "book_title": "Shadowdark RPG",
        "default_is_optional": False,
    },
    "cs1": {
        "book_id": "cs1",
        "citation_code": "CS1",
        "source_id": "cs1-steward-intake",
        "book_title": "Cursed Scroll 1: Diablerie",
        "default_is_optional": True,
    },
    "cs2": {
        "book_id": "cs2",
        "citation_code": "CS2",
        "source_id": "cs2-steward-intake",
        "book_title": "Cursed Scroll 2: Red Sands",
        "default_is_optional": True,
    },
    "cs3": {
        "book_id": "cs3",
        "citation_code": "CS3",
        "source_id": "cs3-steward-intake",
        "book_title": "Cursed Scroll 3: Midnight Sun",
        "default_is_optional": True,
    },
}

# Files in SD Core that are explicitly optional rules sections
SD_OPTIONAL_FILES = {
    "017-random-characters.md",
    "041-optional-modes-of-play.md",
    "045-the-gauntlet.md",
}

SOFT_COMBINE_TOKEN_CEILING = 800


def slugify(text: str) -> str:
    s = text.replace("\u02bc", "").replace("\u2019", "").replace("'", "")
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:64] or "untitled"


def strip_page_anchors(text: str) -> tuple[str, list[int]]:
    pages = [int(m.group(1)) for m in PAGE_MARKER_RE.finditer(text)]
    clean = PAGE_MARKER_RE.sub("", text).strip()
    return clean, pages


def has_monster_stat_block(text: str) -> bool:
    """Detect paired Shadowdark monster stat block fields (**AC** and **HP**)."""
    return bool(STAT_BLOCK_AC_RE.search(text) and STAT_BLOCK_HP_RE.search(text))


def extract_primary_body(md: str) -> str:
    """Strip steward YAML frontmatter, packet header, and ## Supporting Source Context."""
    text = md.lstrip("\ufeff")
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            text = text[end + 5 :]
    if "## Primary Source Material" in text:
        text = text.split("## Primary Source Material", 1)[1]
    if "## Supporting Source Context" in text:
        text = text.split("## Supporting Source Context", 1)[0]
    text = re.sub(r"\n+---\s*$", "\n", text.rstrip())
    return text.strip("\n")


def _resolve_structural_unit_pages(lines: list[str], cur_page: int | None) -> tuple[int | None, int | None, int | None]:
    """Resolve (page_start, page_end, new_cur_page) for a non-table structural unit
    (paragraph, list item, or blockquote) per contracts/SOURCE_MARKDOWN.md Placement Semantics:
      - #1 End of a non-table source line (ignoring trailing whitespace): the entire containing
           structural unit starts on that page.
      - #3 Between words in a paragraph (non-whitespace text follows marker on same line): text
           before stays on prior cur_page (unresolved -> None), text after moves to marker page.
    """
    inline_before_eol = False
    first_marker_is_eol = False
    pages_in_unit: list[int] = []
    seen_any = False

    for line in lines:
        trimmed = line.rstrip()
        matches = list(PAGE_MARKER_RE.finditer(trimmed))
        if not matches:
            continue
        for m in matches:
            p = int(m.group(1))
            is_eol = m.end() == len(trimmed)
            if not seen_any:
                seen_any = True
                if is_eol:
                    first_marker_is_eol = True
                else:
                    inline_before_eol = True
            pages_in_unit.append(p)

    if not pages_in_unit:
        return cur_page, cur_page, cur_page

    new_cur = pages_in_unit[-1]

    if first_marker_is_eol:
        return min(pages_in_unit), max(pages_in_unit), new_cur

    if inline_before_eol:
        unit_text = "\n".join(lines)
        first_m = PAGE_MARKER_RE.search(unit_text)
        prefix = unit_text[: first_m.start()].strip() if first_m else ""
        if prefix:
            if cur_page is None:
                return None, max(pages_in_unit), new_cur
            all_pages = [cur_page, *pages_in_unit]
            return min(all_pages), max(all_pages), new_cur
        return min(pages_in_unit), max(pages_in_unit), new_cur

    return min(pages_in_unit), max(pages_in_unit), new_cur


def parse_blocks(body: str, initial_page: int | None = None) -> tuple[list[ReplayBlock], int | None]:
    """Deterministically parse primary Markdown into atomic blocks per SOURCE_MARKDOWN.md."""
    lines = body.splitlines()
    blocks: list[ReplayBlock] = []
    cur_page = initial_page
    i = 0
    n = len(lines)
    bnum = 0

    def next_id() -> str:
        nonlocal bnum
        bnum += 1
        return f"B{bnum:04d}"

    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        # Embedded base64 image definition or inline data-URI image (treat as non-text artwork)
        if BASE64_IMAGE_LINE_RE.match(line):
            blocks.append(ReplayBlock(next_id(), "artwork", line, cur_page, cur_page))
            i += 1
            continue

        # Fenced page-marker Div (e.g. ::: {#p19 .full-page-artwork} or ::: {#p16-cont .continued})
        m_div = DIV_START_RE.match(line)
        if m_div:
            p = int(m_div.group(1))
            attrs = m_div.group(2)
            cur_page = p
            buf = [line]
            i += 1
            while i < n and not DIV_END_RE.match(lines[i]):
                buf.append(lines[i])
                i += 1
            if i < n:
                buf.append(lines[i])
                i += 1
            inner = "\n".join(buf[1:-1]).strip()
            classes = set(re.findall(r"\.[a-z0-9-]+", attrs))
            if not inner and (classes & NON_CONTENT_PAGE_CLASSES or ".continued" in classes or not classes):
                kind = "artwork" if ".full-page-artwork" in classes else "ignored"
                blocks.append(ReplayBlock(next_id(), kind, "\n".join(buf), p, p))
            else:
                blocks.append(ReplayBlock(next_id(), "paragraph", "\n".join(buf), p, p))
            continue

        # Heading (end-of-line marker applies to entire heading)
        m_h = HEADING_RE.match(line)
        if m_h:
            lvl = len(m_h.group(1))
            title, pages = strip_page_anchors(m_h.group(2))
            if pages:
                cur_page = pages[-1]
            p_start = pages[0] if pages else cur_page
            p_end = pages[-1] if pages else cur_page
            blocks.append(
                ReplayBlock(next_id(), "heading", line, p_start, p_end, heading_level=lvl, heading_title=title)
            )
            i += 1
            continue

        # Table block (intact; last-cell marker applies to entire row per SOURCE_MARKDOWN.md #2)
        if line.lstrip().startswith("|"):
            buf = []
            row_pages: list[int] = []
            unresolved_row = False
            while i < n and lines[i].lstrip().startswith("|"):
                row_line = lines[i]
                _, ps = strip_page_anchors(row_line)
                if ps:
                    cur_page = ps[-1]
                    row_pages.extend(ps)
                elif cur_page is not None:
                    row_pages.append(cur_page)
                else:
                    if not re.match(r"^\s*\|[\s:|-]+\|\s*$", row_line):
                        unresolved_row = True
                buf.append(row_line)
                i += 1
            if unresolved_row or not row_pages:
                p_start, p_end = None, (max(row_pages) if row_pages else None)
            else:
                p_start, p_end = min(row_pages), max(row_pages)
            blocks.append(ReplayBlock(next_id(), "table", "\n".join(buf), p_start, p_end))
            continue

        # Blockquote (structural unit)
        if line.lstrip().startswith(">"):
            buf = []
            while i < n and lines[i].lstrip().startswith(">"):
                buf.append(lines[i])
                i += 1
            p_start, p_end, cur_page = _resolve_structural_unit_pages(buf, cur_page)
            blocks.append(ReplayBlock(next_id(), "blockquote", "\n".join(buf), p_start, p_end))
            continue

        # List item (each list item is an independent structural unit per SOURCE_MARKDOWN.md #1)
        if LIST_ITEM_RE.match(line):
            first_item = True
            while i < n and LIST_ITEM_RE.match(lines[i]):
                buf = [lines[i]]
                i += 1
                while (
                    i < n
                    and lines[i].strip()
                    and not LIST_ITEM_RE.match(lines[i])
                    and not HEADING_RE.match(lines[i])
                    and not DIV_START_RE.match(lines[i])
                    and not lines[i].lstrip().startswith("|")
                    and not lines[i].lstrip().startswith(">")
                ):
                    buf.append(lines[i])
                    i += 1
                p_start, p_end, cur_page = _resolve_structural_unit_pages(buf, cur_page)
                sep = "\n\n" if first_item else "\n"
                blocks.append(ReplayBlock(next_id(), "list", "\n".join(buf), p_start, p_end, sep_before=sep))
                first_item = False
            continue

        # Paragraph (structural unit)
        buf = []
        while (
            i < n
            and lines[i].strip()
            and not HEADING_RE.match(lines[i])
            and not DIV_START_RE.match(lines[i])
            and not BASE64_IMAGE_LINE_RE.match(lines[i])
            and not LIST_ITEM_RE.match(lines[i])
            and not lines[i].lstrip().startswith("|")
            and not lines[i].lstrip().startswith(">")
        ):
            buf.append(lines[i])
            i += 1
        p_start, p_end, cur_page = _resolve_structural_unit_pages(buf, cur_page)
        blocks.append(ReplayBlock(next_id(), "paragraph", "\n".join(buf), p_start, p_end))

    return blocks, cur_page


def extract_replay_blocks(src_path: Path, initial_page: int | None = None) -> tuple[list[ReplayBlock], int | None]:
    """Replay block extractor callback compatible with validate_passages.verify_source_replay."""
    body = extract_primary_body(src_path.read_text(encoding="utf-8"))
    return parse_blocks(body, initial_page=initial_page)


def classify_unit_type(
    source_file: str,
    heading_path: list[str],
    section: str,
    has_table: bool,
    is_optional: bool,
    text: str = "",
    book_id: str = "sd",
) -> str:
    upper_path = [h.upper() for h in heading_path]
    sec_u = section.upper()

    if source_file.startswith(("001-", "144-")) or "SHADOWDARK" in upper_path:
        return "front_matter"
    if book_id != "sd" and (
        sec_u in {"CONTENTS", "CREDITS", "LEGAL", "OPEN GAME LICENSE", "INTRODUCTION"}
        or any(h == "CURSED SCROLL" or h.startswith("CURSED SCROLL SHADOWDARK ZINE") for h in upper_path)
    ):
        if "HEX MAP" not in sec_u and "HEXCRAWL" not in sec_u:
            return "front_matter"
    if "EXAMPLE OF PLAY" in sec_u or "example-of-play" in source_file:
        return "example"
    if book_id == "sd" and is_optional and ("MODE" in sec_u or "MODES OF PLAY" in upper_path or "GAUNTLET" in sec_u):
        return "optional_rule"
    # Any monster stat block (**AC** + **HP**) is always a monster regardless of heading hierarchy
    if has_monster_stat_block(text):
        return "monster"
    if (
        ("SPELLS" in upper_path or "SEER SPELLS" in upper_path)
        and sec_u not in {"SPELLS", "SEER SPELLS"}
        and not WHOLE_WORD_TABLE_RE.search(sec_u)
        and "LIST" not in sec_u
    ):
        return "spell"
    if (
        any(h in {"MAGIC ITEMS", "DIABOLICAL TREASURE", "SEA WOLF PLUNDER FROM DISTANT LANDS"} for h in upper_path)
        and sec_u not in {"MAGIC ITEMS", "DIABOLICAL TREASURE", "SEA WOLF PLUNDER FROM DISTANT LANDS"}
        and not WHOLE_WORD_TABLE_RE.search(sec_u)
    ):
        return "item"
    if "MONSTER STATISTICS" in upper_path and sec_u != "MONSTER STATISTICS" and not WHOLE_WORD_TABLE_RE.search(sec_u):
        if sec_u not in CATALOG_CONTAINERS:
            return "monster"
    if "CHARACTERS" in upper_path and sec_u in SHADOWDARK_CLASS_HEADINGS:
        return "class"
    if ("ANCESTRY" in upper_path and sec_u != "ANCESTRY") or source_file.startswith("005-ancestries"):
        return "ancestry"
    if WHOLE_WORD_TABLE_RE.search(sec_u) or (has_table and "ENCOUNTERS" in sec_u):
        return "table"
    return "rule"


def extract_bold_terms(text: str, unit_type: str) -> list[str]:
    """Extract inline bold lead-in terms (e.g., Weapon Mastery, Grit), skipping stat labels."""
    skip = {
        "AC", "HP", "ATK", "MV", "S", "D", "C", "I", "W", "Ch", "AL", "LV",
        "Duration", "Range", "Weapons", "Armor", "Hit Points", "Bonus", "Benefit", "Curse",
    }
    terms: list[str] = []
    seen: set[str] = set()
    for m in BOLD_LEADIN_RE.finditer(text):
        term = m.group(1).strip()
        if not term or term in skip or len(term) > 60 or unit_type == "front_matter":
            continue
        if term not in seen:
            seen.add(term)
            terms.append(term)
    return terms


@dataclass
class SectionUnit:
    level: int
    section: str
    heading_path: list[str]
    blocks: list[ReplayBlock]

    @property
    def text(self) -> str:
        return strip_page_markers_from_text(join_replay_blocks(self.blocks))

    @property
    def approx_tokens(self) -> int:
        return max(1, len(self.text) // 4)


def _should_combine_child(parent: SectionUnit, child: SectionUnit) -> bool:
    """Combine a child subsection/table into its parent when cohesive and <= 800 tokens (ADR-0001)."""
    if parent.level <= 1:
        return False
    if child.level <= parent.level:
        return False
    # Never combine creature stat blocks together or fold a creature into a family intro
    if has_monster_stat_block(parent.text) or has_monster_stat_block(child.text):
        return False
    if parent.section.upper() in CATALOG_CONTAINERS:
        return False
    if any(h.upper() in CATALOG_CONTAINERS for h in parent.heading_path):
        return False
    if len(child.heading_path) <= len(parent.heading_path):
        return False
    if child.heading_path[: len(parent.heading_path)] != parent.heading_path:
        return False
    combined_len = len(parent.text) + 2 + len(child.text)
    return max(1, combined_len // 4) <= SOFT_COMBINE_TOKEN_CEILING


def normalize_heading_level(
    lvl: int,
    title: str,
    active_chapter: str | None,
    heading_stack: list[tuple[int, str]],
) -> int:
    title_u = title.upper()
    # Fix known SD Core stray L1 `# STATS` in packet 004 under CHARACTERS
    if lvl == 1 and title_u == "STATS" and active_chapter is not None and active_chapter.upper() == "CHARACTERS":
        return 2
    # Fix known SD Core stray L2 `## HAGS` in packet 104 inside MONSTER STATISTICS (belongs at L3)
    if (
        lvl == 2
        and title_u not in MULTI_PACKET_CONTAINERS
        and any(l == 2 and t.upper() == "MONSTER STATISTICS" for l, t in heading_stack)
    ):
        return 3
    return lvl


def carry_heading_stack(stack: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Keep L1 chapter and known multi-packet L2 catalog containers across packet files."""
    return [
        (lvl, title)
        for lvl, title in stack
        if lvl == 1 or (lvl == 2 and title.upper() in MULTI_PACKET_CONTAINERS)
    ]


def plan_passages(
    input_dir: Path,
    ruleset_id: str = "shadowdark",
    book_id: str = "sd",
    citation_code: str = "SD",
    source_id: str = "sd-steward-intake",
    book_title: str = "Shadowdark RPG",
    default_is_optional: bool = False,
) -> list[dict[str, Any]]:
    """Propose passage boundaries in memory without publishing any file."""
    files = sorted(input_dir.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"No Markdown files found in {input_dir}")

    passages: list[dict[str, Any]] = []
    seen_ids: dict[str, int] = {}
    cur_page: int | None = None
    heading_stack: list[tuple[int, str]] = []
    active_chapter: str | None = None

    for src_path in files:
        src_name = src_path.name
        heading_stack = carry_heading_stack(heading_stack)
        raw_bytes = src_path.read_bytes()
        src_sha = hashlib.sha256(raw_bytes).hexdigest()
        body = extract_primary_body(raw_bytes.decode("utf-8"))
        blocks, cur_page = parse_blocks(body, initial_page=cur_page)

        units: list[SectionUnit] = []
        cur_blocks: list[ReplayBlock] = []
        cur_level = 2
        cur_path: list[str] = [t for _, t in heading_stack]

        def flush_unit() -> None:
            nonlocal cur_blocks
            content = [b for b in cur_blocks if b.kind not in ("artwork", "ignored")]
            if any(b.kind != "heading" for b in content):
                sec = cur_path[-1] if cur_path else src_path.stem
                units.append(SectionUnit(cur_level, sec, list(cur_path), content))
            cur_blocks = []

        for b in blocks:
            if b.kind in ("artwork", "ignored"):
                continue
            if b.kind == "heading":
                assert b.heading_level is not None and b.heading_title is not None
                lvl = normalize_heading_level(b.heading_level, b.heading_title, active_chapter, heading_stack)
                if lvl == 1:
                    active_chapter = b.heading_title

                if any(cb.kind != "heading" for cb in cur_blocks):
                    flush_unit()
                elif cur_blocks:
                    prev_h = cur_blocks[-1]
                    if prev_h.heading_level is not None and b.heading_level > prev_h.heading_level:
                        # Strictly deeper subheading: previous heading is a pure container in heading_path
                        cur_blocks = []
                    elif (
                        units
                        and prev_h.heading_level is not None
                        and (
                            b.heading_level < prev_h.heading_level
                            or (
                                prev_h.page_start is not None
                                and b.page_start is not None
                                and prev_h.page_start < b.page_start
                            )
                        )
                    ):
                        # Empty trailing subheading before a shallower section or page boundary
                        # (e.g., `### MAP DESCRIPTION` on p. 25 before `## ARCTIC SEA ENCOUNTERS` on p. 26):
                        # keep it attached to the preceding unit on its own page rather than pulling it across!
                        units[-1].blocks.extend(cur_blocks)
                        cur_blocks = []

                while heading_stack and heading_stack[-1][0] >= lvl:
                    heading_stack.pop()
                heading_stack.append((lvl, b.heading_title))
                cur_level = lvl
                cur_path = [t for _, t in heading_stack]
                cur_blocks.append(b)
            else:
                cur_blocks.append(b)
        flush_unit()

        # Cohesive combining pass: fold child subsections/tables into parent when <= 800 tokens
        # and contiguous in source block order.
        block_order = {b.block_id: idx for idx, b in enumerate(blocks)}
        combined: list[SectionUnit] = []
        for u in units:
            if combined and _should_combine_child(combined[-1], u):
                prev_last_idx = block_order[combined[-1].blocks[-1].block_id]
                next_first_idx = block_order[u.blocks[0].block_id]
                between = blocks[prev_last_idx + 1 : next_first_idx]
                if all(b.kind in ("artwork", "ignored") for b in between):
                    combined[-1].blocks.extend(u.blocks)
                else:
                    combined.append(u)
            else:
                combined.append(u)

        file_level_pids: list[tuple[int, list[str], str]] = []
        file_is_optional = default_is_optional or (book_id == "sd" and src_name in SD_OPTIONAL_FILES)

        for u in combined:
            unresolved = [b.block_id for b in u.blocks if b.page_start is None or b.page_end is None]
            if unresolved:
                raise ValueError(
                    f"{src_name} ({u.section}): unresolvable page attribution for block(s) {unresolved} (fail closed)"
                )
            p_start = min(b.page_start for b in u.blocks if b.page_start is not None)
            p_end = max(b.page_end for b in u.blocks if b.page_end is not None)

            slug_parts = [slugify(h) for h in u.heading_path]
            base_pid = f"{ruleset_id}:{citation_code}:" + ":".join(slug_parts)
            count = seen_ids.get(base_pid, 0) + 1
            seen_ids[base_pid] = count
            pid = base_pid if count == 1 else f"{base_pid}-{count}"

            parent_pid: str | None = None
            while file_level_pids and file_level_pids[-1][0] >= u.level:
                file_level_pids.pop()
            if file_level_pids:
                _p_lvl, p_path, p_id = file_level_pids[-1]
                if len(u.heading_path) > len(p_path) and u.heading_path[: len(p_path)] == p_path:
                    parent_pid = p_id
            file_level_pids.append((u.level, u.heading_path, pid))

            has_table = any(b.kind == "table" for b in u.blocks)
            sec_is_opt = file_is_optional or "OPTIONAL" in u.section.upper()
            text = u.text
            unit_type = classify_unit_type(
                src_name, u.heading_path, u.section, has_table, sec_is_opt, text=text, book_id=book_id
            )
            bold_terms = extract_bold_terms(text, unit_type)

            passages.append(
                {
                    "schema_version": "1.0",
                    "passage_id": pid,
                    "ruleset_id": ruleset_id,
                    "book_id": book_id,
                    "citation_code": citation_code,
                    "source_id": source_id,
                    "book_title": book_title,
                    "is_optional": sec_is_opt,
                    "packet_id": None,
                    "source_file": src_name,
                    "source_sha256": src_sha,
                    "page_start": p_start,
                    "page_end": p_end,
                    "section": u.section,
                    "heading_path": u.heading_path,
                    "context_header": " > ".join([book_title, *u.heading_path]),
                    "unit_type": unit_type,
                    "bold_terms": bold_terms,
                    "has_table": has_table,
                    "parent_passage_id": parent_pid,
                    "prev_passage_id": None,
                    "next_passage_id": None,
                    "block_ids": [b.block_id for b in u.blocks],
                    "approx_tokens": max(1, len(text) // 4),
                    "text": text,
                }
            )

    for idx, p in enumerate(passages):
        p["prev_passage_id"] = passages[idx - 1]["passage_id"] if idx > 0 else None
        p["next_passage_id"] = passages[idx + 1]["passage_id"] if idx + 1 < len(passages) else None

    return passages


def convert_shadowdark_book(
    input_dir: Path,
    output_path: Path,
    ruleset_id: str = "shadowdark",
    book_id: str = "sd",
    citation_code: str = "SD",
    source_id: str = "sd-steward-intake",
    book_title: str = "Shadowdark RPG",
    default_is_optional: bool = False,
    registries_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Convert a Shadowdark book's incoming Markdown packets into a validated Passage JSONL file.

    Writes and validates a temporary file in output_path.parent, then atomically replaces
    output_path only on success (preserving any prior valid export on failure).
    """
    passages = plan_passages(
        input_dir, ruleset_id, book_id, citation_code, source_id, book_title, default_is_optional
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output_path.parent,
            prefix=f".{output_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_path = Path(tf.name)
            for p in passages:
                tf.write(json.dumps(p, ensure_ascii=False) + "\n")

        errs = validate_passages.validate_jsonl(
            tmp_path,
            source_dir=input_dir,
            block_extractor=extract_replay_blocks,
            registries_dir=registries_dir,
        )
        if errs:
            raise RuntimeError(f"Generated JSONL failed validation ({len(errs)} error(s)):\n" + "\n".join(errs[:20]))

        os.replace(tmp_path, output_path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    return passages


def convert_sd_core(
    input_dir: Path,
    output_path: Path,
    ruleset_id: str = "shadowdark",
    book_id: str = "sd",
    citation_code: str = "SD",
    source_id: str = "sd-steward-intake",
    book_title: str = "Shadowdark RPG",
    registries_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """Backward-compatible entry point for Shadowdark Core (SD)."""
    return convert_shadowdark_book(
        input_dir=input_dir,
        output_path=output_path,
        ruleset_id=ruleset_id,
        book_id=book_id,
        citation_code=citation_code,
        source_id=source_id,
        book_title=book_title,
        default_is_optional=False,
        registries_dir=registries_dir,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert Shadowdark Markdown packets to Passage JSONL.")
    parser.add_argument(
        "--book",
        choices=["sd", "cs1", "cs2", "cs3", "all"],
        default="sd",
        help="Shadowdark book to convert (default: sd)",
    )
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    books_to_run = ["sd", "cs1", "cs2", "cs3"] if args.book == "all" else [args.book]
    if len(books_to_run) > 1 and (args.input_dir is not None or args.output is not None):
        parser.error("--input-dir and --output cannot be used with --book all")

    for bkey in books_to_run:
        meta = SHADOWDARK_BOOKS[bkey]
        in_dir = args.input_dir or (REPO_ROOT / "books" / "shadowdark" / bkey / "packets" / "incoming")
        out_path = args.output or (REPO_ROOT / "books" / "shadowdark" / bkey / "jsonl" / "passages.jsonl")
        passages = convert_shadowdark_book(
            input_dir=in_dir,
            output_path=out_path,
            book_id=meta["book_id"],
            citation_code=meta["citation_code"],
            source_id=meta["source_id"],
            book_title=meta["book_title"],
            default_is_optional=meta["default_is_optional"],
        )
        tokens = sorted(p["approx_tokens"] for p in passages)
        opt_count = sum(1 for p in passages if p["is_optional"])
        print(f"OK   [{meta['citation_code']}] Wrote {len(passages)} validated passages -> {out_path}")
        print(
            f"     Tokens: min={tokens[0]}, median={tokens[len(tokens)//2]}, "
            f"p95={tokens[int(len(tokens)*0.95)]}, max={tokens[-1]} | Optional: {opt_count}/{len(passages)}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
