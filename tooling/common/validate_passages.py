#!/usr/bin/env python3
"""Shared cross-ruleset validator for Passage JSONL files (ADR-0001 / contracts/PASSAGE_JSONL.md).

Uses a single deterministic stdlib Draft 2020-12 schema engine reading
schemas/common/passage.schema.json so validation is identical across environments
(e.g., strictly rejecting float values like 18.0 for integer fields).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "schemas" / "common" / "passage.schema.json"

PAGE_IN_HEADER_RE = re.compile(r"\(\s*p\.?\s*\d+", re.IGNORECASE)
FILE_EXT_RE = re.compile(r"\.(md|jsonl|yaml|csv)\b", re.IGNORECASE)
PAGE_SEGMENT_IN_ID_RE = re.compile(r":p\d{2,}(?:$|:)")
PAGE_MARKER_IN_TEXT_RE = re.compile(r"(?:\[\])?\{#p\d+(?:-cont)?(?:\s+[^}]*)?\}")
PAGE_MARKER_STRIP_RE = re.compile(r"[ \t]*(?:\[\])?\{#p\d+(?:-cont)?(?:\s+[^}]*)?\}[ \t]*")
BASE64_IMAGE_IN_TEXT_RE = re.compile(r"data:image/[a-z0-9.+-]+;base64,", re.IGNORECASE)


def strip_page_markers_from_text(text: str) -> str:
    """Remove Pandoc {#pN} page-marker metadata tokens from passage text (SOURCE_MARKDOWN.md)."""
    out_lines: list[str] = []
    for line in text.splitlines():
        if "{#p" not in line:
            out_lines.append(line)
            continue

        def _repl(m: re.Match[str], _line: str = line) -> str:
            before = _line[: m.start()]
            after = _line[m.end() :]
            if before and not before[-1].isspace() and after and not after[0].isspace():
                return " "
            if before and not before[-1].isspace() and after.startswith("|"):
                return " "
            return ""

        out_lines.append(PAGE_MARKER_STRIP_RE.sub(_repl, line))
    return "\n".join(out_lines)


@dataclass(frozen=True)
class ReplayBlock:
    block_id: str
    kind: str  # heading, table, blockquote, list, paragraph, artwork, ignored
    text: str
    page_start: int | None
    page_end: int | None
    heading_level: int | None = None
    heading_title: str | None = None
    sep_before: str = "\n\n"


BlockExtractor = Callable[[Path, int | None], tuple[list[ReplayBlock], int | None]]


def preserve_grid_tables(blocks: list[ReplayBlock], source: str) -> list[ReplayBlock]:
    """Keep legacy block IDs while restoring the exact separators inside grid tables."""
    result = list(blocks)
    cursor = 0
    for grid in re.split(r"\n[ \t]*\n", source.strip("\n")):
        if not re.match(r"^\+[-:]+\+", grid) or "\n|" not in grid:
            continue
        while cursor < len(blocks) and not grid.startswith(blocks[cursor].text + "\n"):
            cursor += 1
        # Ignore grids outside the primary body (e.g. supporting packet context).
        if cursor == len(blocks):
            break
        start = cursor
        size = -1
        while cursor < len(blocks) and size < len(grid):
            size += len(blocks[cursor].text) + 1
            cursor += 1
        if "\n".join(b.text for b in blocks[start:cursor]) != grid:
            raise ValueError(f"Grid table at {blocks[start].block_id} does not map to intact source blocks")
        for index in range(start, cursor):
            sep = "\n" if index > start else blocks[start].sep_before
            result[index] = replace(blocks[index], kind="table", sep_before=sep)
    return result


def join_replay_blocks(blocks: list[ReplayBlock]) -> str:
    """Reconstruct verbatim passage text from ordered ReplayBlocks."""
    if not blocks:
        return ""
    parts = [blocks[0].text]
    for b in blocks[1:]:
        parts.append(b.sep_before)
        parts.append(b.text)
    return "".join(parts)


def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _matches_type(val: Any, expected: str) -> bool:
    if expected == "null":
        return val is None
    if expected == "boolean":
        return isinstance(val, bool)
    if expected == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if expected == "string":
        return isinstance(val, str)
    if expected == "array":
        return isinstance(val, list)
    if expected == "object":
        return isinstance(val, dict)
    return False


def validate_record_schema(rec: Any, schema: dict[str, Any], lineno: int) -> list[str]:
    """Validate one parsed JSON value strictly against passage.schema.json."""
    errs: list[str] = []
    if not isinstance(rec, dict):
        return [f"Line {lineno}: record must be a JSON object, got {type(rec).__name__}"]

    props = schema["properties"]
    required = set(schema["required"])
    missing = sorted(required - rec.keys())
    if missing:
        errs.append(f"Line {lineno}: missing required fields {missing}")

    if schema.get("additionalProperties") is False:
        extra = sorted(rec.keys() - props.keys())
        if extra:
            errs.append(f"Line {lineno}: unexpected fields {extra}")

    for key, val in rec.items():
        if key not in props:
            continue
        spec = props[key]
        allowed_types = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
        if not any(_matches_type(val, t) for t in allowed_types):
            errs.append(f"Line {lineno} ({key}): expected {allowed_types}, got {type(val).__name__}")
            continue

        if val is None:
            continue

        if "const" in spec and val != spec["const"]:
            errs.append(f"Line {lineno} ({key}): expected '{spec['const']}', got '{val}'")
        if "enum" in spec and val not in spec["enum"]:
            errs.append(f"Line {lineno} ({key}): '{val}' not in {spec['enum']}")
        if "pattern" in spec and isinstance(val, str) and not re.fullmatch(spec["pattern"], val):
            errs.append(f"Line {lineno} ({key}): '{val}' does not match /{spec['pattern']}/")
        if "minLength" in spec and isinstance(val, str) and len(val) < spec["minLength"]:
            errs.append(f"Line {lineno} ({key}): string shorter than {spec['minLength']}")
        if "minimum" in spec and isinstance(val, int) and val < spec["minimum"]:
            errs.append(f"Line {lineno} ({key}): {val} < minimum {spec['minimum']}")
        if "minItems" in spec and isinstance(val, list) and len(val) < spec["minItems"]:
            errs.append(f"Line {lineno} ({key}): list shorter than {spec['minItems']}")

        # Validate array items BEFORE checking uniqueItems (avoids TypeError on unhashable items like [[]])
        item_type_ok = True
        if "items" in spec and isinstance(val, list):
            item_spec = spec["items"]
            item_types = item_spec["type"] if isinstance(item_spec["type"], list) else [item_spec["type"]]
            for idx, item in enumerate(val):
                if not any(_matches_type(item, t) for t in item_types):
                    errs.append(f"Line {lineno} ({key}[{idx}]): expected {item_types}, got {type(item).__name__}")
                    item_type_ok = False
                    continue
                if "minLength" in item_spec and isinstance(item, str) and len(item) < item_spec["minLength"]:
                    errs.append(f"Line {lineno} ({key}[{idx}]): string shorter than {item_spec['minLength']}")
                if "pattern" in item_spec and isinstance(item, str) and not re.fullmatch(item_spec["pattern"], item):
                    errs.append(f"Line {lineno} ({key}[{idx}]): '{item}' does not match /{item_spec['pattern']}/")

        if spec.get("uniqueItems") and isinstance(val, list) and item_type_ok:
            if len(val) != len(set(val)):
                errs.append(f"Line {lineno} ({key}): duplicate items not allowed")

    return errs


def _validate_record_semantics(rec: dict[str, Any], lineno: int) -> list[str]:
    """Cross-field checks on a schema-valid passage record."""
    errs: list[str] = []
    pid = rec["passage_id"]
    ruleset_id = rec["ruleset_id"]
    citation_code = rec["citation_code"]

    expected_prefix = f"{ruleset_id}:{citation_code}:"
    if not pid.startswith(expected_prefix):
        errs.append(f"Line {lineno} ({pid}): passage_id must start with '{expected_prefix}'")
    if PAGE_SEGMENT_IN_ID_RE.search(pid):
        errs.append(f"Line {lineno} ({pid}): passage_id must be page-independent")

    if rec["page_end"] < rec["page_start"]:
        errs.append(f"Line {lineno} ({pid}): page_end ({rec['page_end']}) < page_start ({rec['page_start']})")

    if rec["heading_path"][-1] != rec["section"]:
        errs.append(
            f"Line {lineno} ({pid}): section '{rec['section']}' != heading_path[-1] '{rec['heading_path'][-1]}'"
        )

    header = rec["context_header"]
    expected_header = " > ".join([rec["book_title"], *rec["heading_path"]])
    if header != expected_header:
        errs.append(f"Line {lineno} ({pid}): context_header '{header}' != expected '{expected_header}'")
    if PAGE_IN_HEADER_RE.search(header):
        errs.append(f"Line {lineno} ({pid}): context_header must not contain page numbers: '{header}'")
    if FILE_EXT_RE.search(header):
        errs.append(f"Line {lineno} ({pid}): context_header must not contain filenames: '{header}'")
    if re.search(rf"\b{re.escape(citation_code)}\b", header) and citation_code not in rec["book_title"]:
        errs.append(f"Line {lineno} ({pid}): context_header leaks internal citation_code '{citation_code}': '{header}'")

    if "## Supporting Source Context" in rec["text"]:
        errs.append(f"Line {lineno} ({pid}): text leaked '## Supporting Source Context'")
    if PAGE_MARKER_IN_TEXT_RE.search(rec["text"]):
        errs.append(f"Line {lineno} ({pid}): text must strip Pandoc page markers ({{#pN}})")
    if BASE64_IMAGE_IN_TEXT_RE.search(rec["text"]):
        errs.append(f"Line {lineno} ({pid}): text must not contain embedded base64 data:image payloads")

    if rec["parent_passage_id"] == pid:
        errs.append(f"Line {lineno} ({pid}): parent_passage_id cannot reference itself")

    return errs


def _load_yaml_file(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    if yaml is not None:
        return yaml.safe_load(raw) or {}
    # Minimal stdlib fallback for simple registries/books.yaml & sources.yaml
    data: dict[str, Any] = {}
    cur_list_key: str | None = None
    cur_item: dict[str, str] | None = None
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" ") and ":" in line:
            k, v = line.split(":", 1)
            k, v = k.strip(), v.strip().strip("\"'")
            if v == "":
                cur_list_key = k
                data[k] = []
                cur_item = None
            else:
                data[k] = v
                cur_list_key = None
        elif cur_list_key is not None and line.lstrip().startswith("- "):
            cur_item = {}
            data[cur_list_key].append(cur_item)
            rest = line.lstrip()[2:]
            if ":" in rest:
                k, v = rest.split(":", 1)
                cur_item[k.strip()] = v.strip().strip("\"'")
        elif cur_item is not None and ":" in line:
            k, v = line.split(":", 1)
            cur_item[k.strip()] = v.strip().strip("\"'")
    return data


def _verify_registries(
    ruleset_id: str,
    book_id: str,
    citation_code: str,
    source_id: str,
    book_title: str,
    registries_dir: Path | None = None,
) -> list[str]:
    """Check book_id, citation_code, book_title, and source_id against ruleset registries."""
    errs: list[str] = []
    reg_dir = registries_dir or (REPO_ROOT / "rulesets" / ruleset_id / "registries")
    books_path = reg_dir / "books.yaml"
    sources_path = reg_dir / "sources.yaml"

    if books_path.exists():
        books_doc = _load_yaml_file(books_path)
        books = books_doc.get("books", [])
        match_book = next(
            (b for b in books if b.get("book_id") == book_id and b.get("citation_code") == citation_code),
            None,
        )
        if match_book is None:
            errs.append(
                f"Registry check: unregistered book (book_id='{book_id}', citation_code='{citation_code}') "
                f"in '{books_path}'"
            )
        elif match_book.get("title") and match_book.get("title") != book_title:
            errs.append(
                f"Registry check: book_title '{book_title}' != registered title '{match_book.get('title')}'"
            )

    if sources_path.exists():
        sources_doc = _load_yaml_file(sources_path)
        sources = sources_doc.get("sources", [])
        match_src = next(
            (
                s
                for s in sources
                if s.get("source_id") == source_id
                and s.get("book_id") == book_id
                and s.get("citation_code") == citation_code
            ),
            None,
        )
        if match_src is None:
            errs.append(
                f"Registry check: unregistered source_id '{source_id}' for "
                f"(book_id='{book_id}', citation_code='{citation_code}') in '{sources_path}'"
            )

    return errs


def _load_ruleset_converter_module(ruleset_id: str) -> Any | None:
    conv_path = REPO_ROOT / "tooling" / "common" / ruleset_id / "jsonl" / "converter.py"
    if not conv_path.exists():
        return None
    mod_name = f"_passage_replay_{ruleset_id.replace('-', '_')}"
    mod = sys.modules.get(mod_name)
    if mod is None:
        spec = importlib.util.spec_from_file_location(mod_name, conv_path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    return mod


def resolve_block_extractor(ruleset_id: str) -> BlockExtractor | None:
    """Resolve the registered replay block extractor for a ruleset under tooling/common/<ruleset>/jsonl/."""
    mod = _load_ruleset_converter_module(ruleset_id)
    if mod is None:
        return None
    extractor = getattr(mod, "extract_replay_blocks", None)
    return extractor if callable(extractor) else None


def resolve_heading_hooks(
    ruleset_id: str,
) -> tuple[Callable[..., int], Callable[[list[tuple[int, str]]], list[tuple[int, str]]], Callable[..., str] | None]:
    """Resolve optional ruleset heading-stack and unit_type classifier hooks for exact replay."""
    mod = _load_ruleset_converter_module(ruleset_id)
    norm_fn = getattr(mod, "normalize_heading_level", None) if mod is not None else None
    carry_fn = getattr(mod, "carry_heading_stack", None) if mod is not None else None
    classify_fn = getattr(mod, "classify_unit_type", None) if mod is not None else None

    if not callable(norm_fn):
        norm_fn = lambda lvl, _title, _chap, _stack: lvl
    if not callable(carry_fn):
        carry_fn = lambda stack: [(l, t) for l, t in stack if l == 1]
    if not callable(classify_fn):
        classify_fn = None
    return norm_fn, carry_fn, classify_fn


def verify_source_replay(
    valid_entries: list[tuple[int, dict[str, Any]]],
    source_dir: Path,
    block_extractor: BlockExtractor | None = None,
    registries_dir: Path | None = None,
    structured: bool = False,
) -> list[str]:
    """Full source replay verification:
    - Requires a block extractor (auto-resolved by ruleset_id or passed explicitly; fails closed if missing).
    - Validates book_id, citation_code, book_title, and source_id against ruleset registries.
    - Compares export against complete source inventory in source_dir (detects missing source files).
    - Verifies monotonic source-file order across the export AND monotonic block order within each file.
    - Verifies source_sha256, verbatim block reconstruction, contiguity, intact tables,
      authoritative page_start/page_end bounds, source-grounded section/heading_path, and explicit heading coverage.
    """
    errs: list[str] = []
    if not source_dir.exists() or not source_dir.is_dir():
        return [f"Source replay: source_dir not found or not a directory: '{source_dir}'"]

    first = valid_entries[0][1]
    ruleset_id = first["ruleset_id"]
    if block_extractor is None:
        block_extractor = resolve_block_extractor(ruleset_id)
    if block_extractor is None:
        return [f"Source replay: no block extractor available for ruleset '{ruleset_id}'"]

    errs.extend(
        _verify_registries(
            ruleset_id=ruleset_id,
            book_id=first["book_id"],
            citation_code=first["citation_code"],
            source_id=first["source_id"],
            book_title=first["book_title"],
            registries_dir=registries_dir,
        )
    )

    by_source: dict[str, list[tuple[int, dict[str, Any]]]] = {}
    for lineno, rec in valid_entries:
        by_source.setdefault(rec["source_file"], []).append((lineno, rec))

    flat_md = sorted(source_dir.glob("*.md"))
    inventory_paths = flat_md if flat_md else sorted(source_dir.glob("PKT-*/source.md"))
    inventory_names = {str(p.relative_to(source_dir)) for p in inventory_paths}
    inventory_order = {str(p.relative_to(source_dir)): idx for idx, p in enumerate(inventory_paths)}

    # Detect referenced source files absent from source_dir
    for src_name in sorted(by_source.keys() - inventory_names):
        errs.append(f"Source replay: missing source file '{source_dir / src_name}'")

    # Verify export records follow monotonic source-file order (rejects cross-file passage swaps)
    prev_file_idx = -1
    prev_file_name: str | None = None
    for lineno, rec in valid_entries:
        fname = rec["source_file"]
        fidx = inventory_order.get(fname)
        if fidx is None:
            continue
        if fidx < prev_file_idx:
            errs.append(
                f"Line {lineno} ({rec['passage_id']}): source_file '{fname}' appears out of source order "
                f"after '{prev_file_name}'"
            )
        else:
            prev_file_idx = fidx
            prev_file_name = fname

    cur_page: int | None = None
    norm_heading_fn, carry_stack_fn, classify_unit_fn = resolve_heading_hooks(ruleset_id)
    heading_stack: list[tuple[int, str]] = []
    active_chapter: str | None = None

    for src_path in inventory_paths:
        src_name = str(src_path.relative_to(source_dir))
        heading_stack = carry_stack_fn(heading_stack)
        blocks, cur_page = block_extractor(src_path, cur_page)
        if structured:
            try:
                blocks = preserve_grid_tables(blocks, src_path.read_text(encoding="utf-8-sig"))
            except ValueError as exc:
                return [f"Source replay: {src_name}: {exc}"]
        entries = by_source.get(src_name, [])

        # Compute exact expected active heading_path at every block in this source file
        block_heading_paths: dict[str, list[str]] = {}
        for b in blocks:
            if b.kind == "heading" and b.heading_level is not None and b.heading_title is not None:
                lvl = norm_heading_fn(b.heading_level, b.heading_title, active_chapter, heading_stack)
                if lvl == 1:
                    active_chapter = b.heading_title
                while heading_stack and heading_stack[-1][0] >= lvl:
                    heading_stack.pop()
                heading_stack.append((lvl, b.heading_title))
            block_heading_paths[b.block_id] = [t for _, t in heading_stack]

        content_blocks = [b for b in blocks if b.kind not in ("artwork", "ignored")]
        if not entries:
            if content_blocks:
                errs.append(
                    f"Source replay: source file '{src_name}' has {len(content_blocks)} content block(s) "
                    f"but zero passages in export"
                )
            continue

        actual_sha = hashlib.sha256(src_path.read_bytes()).hexdigest()
        blocks_by_id = {b.block_id: b for b in blocks}
        order_index = {b.block_id: idx for idx, b in enumerate(blocks)}
        bid_to_entry: dict[str, tuple[int, dict[str, Any]]] = {}
        prev_passage_last_block_idx = -1

        for lineno, rec in entries:
            pid = rec["passage_id"]
            if rec["source_sha256"] != actual_sha:
                errs.append(
                    f"Line {lineno} ({pid}): source_sha256 mismatch for '{src_name}' "
                    f"(expected {actual_sha}, got {rec['source_sha256']})"
                )

            bids = rec["block_ids"]
            unknown = [b for b in bids if b not in blocks_by_id]
            if unknown:
                errs.append(f"Line {lineno} ({pid}): unknown block_ids for '{src_name}': {unknown}")
                continue

            rec_blocks = [blocks_by_id[b] for b in bids]
            if rec_blocks[0].kind == "table" and rec_blocks[0].sep_before == "\n":
                errs.append(f"Line {lineno} ({pid}): split inside a grid table")
            for b in rec_blocks:
                bid_to_entry[b.block_id] = (lineno, rec)

            # Contiguity AND monotonic within-file passage order (rejects swapped passages inside a file)
            indices = [order_index[b] for b in bids]
            if indices != sorted(indices):
                errs.append(f"Line {lineno} ({pid}): block_ids not in source order: {bids}")
            else:
                if indices[0] <= prev_passage_last_block_idx:
                    errs.append(
                        f"Line {lineno} ({pid}): passage appears out of source block order in '{src_name}'"
                    )
                prev_passage_last_block_idx = max(prev_passage_last_block_idx, indices[-1])
                for a, b_idx in zip(indices, indices[1:]):
                    skipped = [
                        blocks[k].block_id
                        for k in range(a + 1, b_idx)
                        if blocks[k].kind not in ("artwork", "ignored")
                    ]
                    if skipped:
                        errs.append(f"Line {lineno} ({pid}): non-contiguous block_ids skip {skipped}")

            # Verbatim text replay (with deterministic page-marker stripping per SOURCE_MARKDOWN.md)
            reconstructed = strip_page_markers_from_text(join_replay_blocks(rec_blocks))
            if rec["text"] != reconstructed:
                errs.append(f"Line {lineno} ({pid}): text does not match verbatim source block replay")

            # Verify exact active heading hierarchy & section against source heading stack
            leading_headings: list[ReplayBlock] = []
            for b in rec_blocks:
                if b.kind == "heading":
                    leading_headings.append(b)
                else:
                    break
            if leading_headings:
                primary_block = leading_headings[-1]
                primary_heading = primary_block.heading_title
                if primary_heading and rec["section"] != primary_heading:
                    errs.append(
                        f"Line {lineno} ({pid}): section '{rec['section']}' != source heading '{primary_heading}'"
                    )
                expected_path = block_heading_paths.get(primary_block.block_id, [])
                if expected_path and rec["heading_path"] != expected_path:
                    errs.append(
                        f"Line {lineno} ({pid}): heading_path {rec['heading_path']} != "
                        f"source-derived {expected_path}"
                    )
            else:
                expected_path = block_heading_paths.get(rec_blocks[0].block_id, [])
                if expected_path and rec["heading_path"] != expected_path:
                    errs.append(
                        f"Line {lineno} ({pid}): heading_path {rec['heading_path']} != "
                        f"source-derived {expected_path}"
                    )

            # Table flag check
            has_table_block = any(b.kind == "table" for b in rec_blocks)
            if rec["has_table"] != has_table_block:
                errs.append(
                    f"Line {lineno} ({pid}): has_table={rec['has_table']} disagrees with source blocks ({has_table_block})"
                )

            # Unit-type replay check (when ruleset provides classify_unit_type hook)
            if classify_unit_fn is not None:
                expected_type = classify_unit_fn(
                    src_name,
                    rec["heading_path"],
                    rec["section"],
                    has_table_block,
                    rec["is_optional"],
                    text=reconstructed,
                    book_id=rec["book_id"],
                )
                if rec["unit_type"] != expected_type:
                    errs.append(
                        f"Line {lineno} ({pid}): unit_type '{rec['unit_type']}' != source-derived '{expected_type}'"
                    )

            # Authoritative page_start / page_end verification from source markers
            if any(b.page_start is None or b.page_end is None for b in rec_blocks):
                errs.append(f"Line {lineno} ({pid}): contains block(s) with unresolvable source page attribution")
            else:
                exp_start = min(b.page_start for b in rec_blocks if b.page_start is not None)
                exp_end = max(b.page_end for b in rec_blocks if b.page_end is not None)
                if rec["page_start"] != exp_start or rec["page_end"] != exp_end:
                    errs.append(
                        f"Line {lineno} ({pid}): page bounds ({rec['page_start']}–{rec['page_end']}) "
                        f"!= source-derived ({exp_start}–{exp_end})"
                    )

        # Complete non-heading block coverage check
        required_body = [b.block_id for b in blocks if b.kind not in ("artwork", "ignored", "heading")]
        missing_body = [bid for bid in required_body if bid not in bid_to_entry]
        if missing_body:
            errs.append(f"Source replay ({src_name}): uncovered source blocks: {missing_body[:10]}")

        # Explicit heading coverage check
        for idx, b in enumerate(blocks):
            if b.kind != "heading" or b.block_id in bid_to_entry:
                continue
            nxt_non_ign = next((x for x in blocks[idx + 1 :] if x.kind not in ("artwork", "ignored")), None)
            if nxt_non_ign is None or nxt_non_ign.kind != "heading":
                errs.append(
                    f"Source replay ({src_name}): omitted non-container heading {b.block_id} ('{b.heading_title}')"
                )
                continue
            if (
                b.heading_level is not None
                and nxt_non_ign.heading_level is not None
                and nxt_non_ign.heading_level <= b.heading_level
            ):
                errs.append(
                    f"Source replay ({src_name}): omitted heading {b.block_id} ('{b.heading_title}') "
                    f"is not strictly shallower than following heading {nxt_non_ign.block_id} ('{nxt_non_ign.heading_title}')"
                )
                continue
            nxt_emitted = next((x for x in blocks[idx + 1 :] if x.block_id in bid_to_entry), None)
            if nxt_emitted is None:
                errs.append(
                    f"Source replay ({src_name}): omitted container heading {b.block_id} ('{b.heading_title}') "
                    f"has no following emitted passage"
                )
                continue
            nxt_rec = bid_to_entry[nxt_emitted.block_id][1]
            if b.heading_title not in nxt_rec["heading_path"]:
                errs.append(
                    f"Source replay ({src_name}): omitted container heading {b.block_id} ('{b.heading_title}') "
                    f"not present in following passage heading_path {nxt_rec['heading_path']}"
                )

    return errs


def validate_jsonl(
    path: Path,
    source_dir: Path | None = None,
    block_extractor: BlockExtractor | None = None,
    registries_dir: Path | None = None,
    structured: bool = False,
) -> list[str]:
    """Validate a Passage JSONL file against schema, cross-record invariants, and optional source replay."""
    errors: list[str] = []
    if not path.exists():
        return [f"File not found: {path}"]

    schema = load_schema()
    valid_entries: list[tuple[int, dict[str, Any]]] = []
    has_invalid_records = False

    lines = path.read_text(encoding="utf-8").splitlines()
    for lineno, raw in enumerate(lines, start=1):
        if not raw.strip():
            errors.append(f"Line {lineno}: blank line in JSONL")
            has_invalid_records = True
            continue
        try:
            rec = json.loads(raw)
        except json.JSONDecodeError as exc:
            errors.append(f"Line {lineno}: invalid JSON: {exc}")
            has_invalid_records = True
            continue

        schema_errs = validate_record_schema(rec, schema, lineno)
        if schema_errs:
            errors.extend(schema_errs)
            has_invalid_records = True
            continue

        sem_errs = _validate_record_semantics(rec, lineno)
        if sem_errs:
            errors.extend(sem_errs)
        valid_entries.append((lineno, rec))

    if not valid_entries:
        if not errors:
            errors.append("JSONL file contains zero records")
        return errors

    id_to_entry: dict[str, tuple[int, dict[str, Any]]] = {}
    seen_source_blocks: set[tuple[str, str]] = set()
    first_scope = (
        valid_entries[0][1]["ruleset_id"],
        valid_entries[0][1]["book_id"],
        valid_entries[0][1]["citation_code"],
        valid_entries[0][1]["source_id"],
        valid_entries[0][1]["book_title"],
    )

    for lineno, rec in valid_entries:
        pid = rec["passage_id"]
        if pid in id_to_entry:
            errors.append(f"Line {lineno}: duplicate passage_id '{pid}'")
        else:
            id_to_entry[pid] = (lineno, rec)

        scope = (rec["ruleset_id"], rec["book_id"], rec["citation_code"], rec["source_id"], rec["book_title"])
        if scope != first_scope:
            errors.append(
                f"Line {lineno} ({pid}): mixed book/source scope {scope} != file scope {first_scope}"
            )

        for bid in rec["block_ids"]:
            key = (rec["source_file"], bid)
            if key in seen_source_blocks:
                errors.append(f"Line {lineno} ({pid}): duplicate block_id '{bid}' in '{rec['source_file']}'")
            seen_source_blocks.add(key)

    if not has_invalid_records:
        for idx, (lineno, rec) in enumerate(valid_entries):
            pid = rec["passage_id"]
            expected_prev = valid_entries[idx - 1][1]["passage_id"] if idx > 0 else None
            expected_next = valid_entries[idx + 1][1]["passage_id"] if idx + 1 < len(valid_entries) else None
            if rec["prev_passage_id"] != expected_prev:
                errors.append(
                    f"Line {lineno} ({pid}): prev_passage_id='{rec['prev_passage_id']}' != expected '{expected_prev}'"
                )
            if rec["next_passage_id"] != expected_next:
                errors.append(
                    f"Line {lineno} ({pid}): next_passage_id='{rec['next_passage_id']}' != expected '{expected_next}'"
                )

    for lineno, rec in valid_entries:
        pid = rec["passage_id"]
        parent = rec["parent_passage_id"]
        if parent is None:
            continue
        if parent not in id_to_entry:
            errors.append(f"Line {lineno} ({pid}): unresolved parent_passage_id '{parent}'")
            continue
        visited = {pid}
        cur = parent
        while cur is not None:
            if cur in visited:
                errors.append(f"Line {lineno} ({pid}): parent_passage_id cycle detected via '{cur}'")
                break
            visited.add(cur)
            entry = id_to_entry.get(cur)
            cur = entry[1]["parent_passage_id"] if entry else None

    if source_dir is not None:
        # Unversioned exports keep their historical block separators.
        structured = structured or path.with_name("structure.json").is_file()
        errors.extend(verify_source_replay(valid_entries, source_dir, block_extractor, registries_dir, structured))

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate Passage JSONL files against ADR-0001.")
    parser.add_argument("files", nargs="+", type=Path, help="JSONL file(s) to validate")
    parser.add_argument("--source-dir", type=Path, default=None, help="Directory of source Markdown files for full replay verification")
    args = parser.parse_args(argv)

    failed = 0
    for fpath in args.files:
        errs = validate_jsonl(fpath, source_dir=args.source_dir)
        if errs:
            failed += 1
            print(f"FAIL {fpath} ({len(errs)} error(s)):")
            for e in errs[:25]:
                print(f"  - {e}")
            if len(errs) > 25:
                print(f"  ... and {len(errs) - 25} more")
        else:
            count = sum(1 for line in fpath.read_text(encoding="utf-8").splitlines() if line.strip())
            print(f"OK   {fpath} ({count} passages validated)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
