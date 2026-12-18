# Passage JSONL Contract

**Authority:** [ADR-0001](../adr/ADR-0001-jsonl-first-passage-ingestion.md)  
**Source Authority:** [contracts/SOURCE_MARKDOWN.md](SOURCE_MARKDOWN.md) · [contracts/SCOPE_AND_IDENTITY.md](SCOPE_AND_IDENTITY.md)  
**JSON Schema:** [schemas/common/passage.schema.json](../schemas/common/passage.schema.json)  
**Shared Validator:** [tooling/common/validate_passages.py](../tooling/common/validate_passages.py)  
**Schema Version:** `1.0`

---

[Passage ingestion](PASSAGE_INGESTION.md) assigns conversion to Ingestor and independent release approval to Validator. The shared validation script performs automated checks.

## 1. Purpose

Every rulebook converted for this repository emits standardized **Passage JSONL** files (`books/<ruleset>/<book>/jsonl/*.jsonl`) where each line is one logically complete, verbatim rulebook unit. These passages serve both:
1. **Hybrid GraphRAG retrieval** (linking canonical mechanical edges to verbatim source text).
2. **Graph extraction input** (giving Analysts/Builders pre-cited, self-contained source units).

---

## 2. Responsibility Split: Converter vs. Shared Validator

| Component | Location | Responsibilities |
|---|---|---|
| **Ruleset Converter** | `tooling/common/<ruleset>/jsonl/` | Parse authoritative Pandoc Markdown (per `SOURCE_MARKDOWN.md`), strip YAML steward frontmatter & `## Supporting Source Context`, pre-split deterministic blocks (`B0001`, …), resolve page markers & grouping (800-token ceiling), set `is_optional` and `unit_type`, emit `books/<ruleset>/<book>/jsonl/*.jsonl`, and run self-validation + source replay before writing. |
| **Shared Validator** | `tooling/common/validate_passages.py` | Enforce `passage.schema.json` using one deterministic validation engine across all environments; verify cross-record sequence, scope (`ruleset_id`, `book_id`, `citation_code`, `source_id`), exact `context_header`, `passage_id` namespace, unique `block_ids`, and acyclic `parent_passage_id`; optionally run `--source-dir` **source replay** to verify `source_sha256`, verbatim block reconstruction, lossless coverage, contiguity, and intact tables. |

---

## 3. Page Attribution Rules (Aligned with `SOURCE_MARKDOWN.md`)

1. **End-of-line marker (`# HEADING {#p18}`, `Paragraph. {#p6}`):** Entire block starts on page `N`.
2. **Last-cell table-row marker (`| Row | 101 {#p4} |`):** Entire row starts on page `N`; later rows inherit `N`.
3. **Inline mid-paragraph marker (`... word {#p8} next ...` or `[]{#p18}`):** Text before the marker remains on the active page; text after moves to page `N` (passage spans `page_start` → `page_end = N`).
4. **Continuation divs (`::: {#p16-cont .continued}`):** Set active page to `16`.
5. **Covers & classified non-content pages:** Unnumbered covers/front matter marked `{#p0 ...}` use `page_start = 0`. Empty classified divs (`.full-page-artwork`, `.blank-page`, `.page-intentionally-ignored`, contentless `.front-cover`/`.back-cover`) advance the active page tracker without emitting prose passages.
6. **Packet boundaries & unresolvable starting page:** Across sequential files of one book, an unmarked passage inherits `page_start` from `prev_passage_id.page_end`. If the first passage of a book/file has **no** resolved page (no leading marker and no authoritative `packet.yaml` locator), **fail closed and flag the source for correction—never guess**.

---

## 4. Hard Extraction & Replay Invariants

1. **Verbatim & lossless:** Source text is never summarized or rewritten by an AI. Any AI grouping returns block IDs only; Python slices verbatim text from deterministic pre-split blocks.
2. **Source replay check:** Given `--source-dir` and the JSONL, deterministic re-splitting (auto-resolved by `ruleset_id`, failing closed if no extractor exists) must confirm:
   - Complete source inventory coverage: every `.md` file in `source_dir` with non-ignored content is represented in the export (no silently dropped files).
   - Exact `source_sha256` match for every referenced `source_file`.
   - Every non-ignored, non-heading source block is assigned **exactly once** (no missing or duplicated blocks).
   - **Explicit heading coverage rule:** Every heading block must either appear in `block_ids` OR be a pure container heading (immediately followed by a strictly deeper heading with zero body blocks between them) whose cleaned title appears in the immediately following emitted passage's `heading_path`. Same-level consecutive headings (e.g., `### CASTLE DISTRICT` before `### CASTLE DISTRICT ENCOUNTERS TABLE`) must be retained in `block_ids`.
   - `block_ids` within each passage are unique and **contiguous** in source order (only `artwork`/`ignored` blocks may sit between them), with no table split across passages.
   - Reassembled block text (with `{#pN}` page-marker metadata deterministically stripped per `SOURCE_MARKDOWN.md`) reproduces `record.text` verbatim; `record.text` must contain zero `{#pN}` markers.
   - `page_start` and `page_end` exactly match the source-derived bounds from `SOURCE_MARKDOWN.md` placement semantics.
   - Converters write and validate a temporary file in the destination directory and atomically replace the target only on success, preserving any prior valid export on failure.
3. **No cross-section token overlap:** Never duplicate text from neighboring sections, spells, monsters, or tables into adjacent passages. Use `parent_passage_id`, `prev_passage_id`, and `next_passage_id` for context expansion. Intra-section overlap is allowed **only** if a single continuous narrative block exceeds the max split cap.
4. **Cohesive grouping (800-token soft ceiling):** Combine a heading with its child subsections/tables when combined size ≤ 800 approx. tokens. Split multi-page/multi-feature sections into parent + child passages.
5. **Bold lead-ins:** Keep inline bold features (e.g., `**Weapon Mastery.**`, `**Grit.**`) inside their parent passage and index them in `bold_terms`.
6. **Exact user-facing `context_header`:** Must equal `" > ".join([book_title, *heading_path])`. Never include filenames, internal citation codes, or page numbers.
7. **Page-independent `passage_id`:** Must start with `"{ruleset_id}:{citation_code}:"` followed by non-empty lowercase slug segments joined by `:` (append `-2`, `-3` on collision).
8. **Single-book sequence scope:** All records in one book JSONL file must share identical `ruleset_id`, `book_id`, `citation_code`, and `source_id`, form one unbroken `prev_passage_id` / `next_passage_id` chain, and have acyclic `parent_passage_id` references.
9. **Section-level optionality:** Required boolean `is_optional` (book default + per-section override). Future DM/GM campaign layers toggle by `passage_id` or `citation_code` without mutating JSONL.
10. **Canonical isolation:** Converters never modify `rulesets/<ruleset>/canonical/`.

---

## 5. Field Reference (v1.0)

| Field | Type | Required | Description |
|---|---|---|---|
| `schema_version` | `string` (`"1.0"`) | Yes | Passage schema version. |
| `passage_id` | `string` | Yes | Unique, page-independent ID (`<ruleset>:<citation_code>:<slug[:slug...]>`). |
| `ruleset_id` | `string` | Yes | Ruleset identifier (e.g., `shadowdark`, `basicdnd`, `adnd1e`, `dnd5e-2024`). |
| `book_id` | `string` | Yes | Registered work identifier from `registries/books.yaml` (e.g., `sd`, `cs1`, `rc`). |
| `citation_code` | `string` | Yes | Controlled citation code from `registries/books.yaml` (e.g., `SD`, `CS1`, `RC`). |
| `source_id` | `string` | Yes | Exact source instance identifier from `registries/sources.yaml` (e.g., `sd-steward-intake`). |
| `book_title` | `string` | Yes | Human-readable publication title (e.g., `Shadowdark RPG`). |
| `is_optional` | `boolean` | Yes | Default optionality (`false` = core/required, `true` = optional book or optional section). |
| `packet_id` | `string \| null` | Yes | Source packet identifier if sourced from a packet directory, else `null`. |
| `source_file` | `string` | Yes | Internal source filename for audit provenance (never shown in `context_header`). |
| `source_sha256` | `string` (64 hex) | Yes | SHA-256 of the exact source Markdown file. |
| `page_start` | `integer >= 0` | Yes | Starting printed page (`0` only for unnumbered cover/front matter `{#p0}`). |
| `page_end` | `integer >= 0` | Yes | Ending printed page (`>= page_start`). |
| `section` | `string` | Yes | Heading/title of this passage (cleaned of `{#pNN}` anchors). |
| `heading_path` | `string[]` (len >= 1) | Yes | Full heading hierarchy from chapter/section down to this passage (supports up to L6). |
| `context_header` | `string` | Yes | Exact `" > ".join([book_title, *heading_path])` (no filenames, codes, or page numbers). |
| `unit_type` | `enum` | Yes | `rule`, `class`, `subclass`, `feature`, `ancestry`, `spell`, `monster`, `item`, `table`, `optional_rule`, `glossary`, `front_matter`, `example`. |
| `bold_terms` | `string[]` | Yes | Lead-in bold terms indexed inside `text`. |
| `has_table` | `boolean` | Yes | Whether `text` contains a Markdown table. |
| `parent_passage_id` | `string \| null` | Yes | Enclosing parent passage ID when split into parent/child, else `null`. |
| `prev_passage_id` | `string \| null` | Yes | Immediately preceding passage ID in book order (`null` for first). |
| `next_passage_id` | `string \| null` | Yes | Immediately following passage ID in book order (`null` for last). |
| `block_ids` | `string[]` (unique, len >= 1) | Yes | Ordered, unique deterministic pre-split block IDs assembled into `text`. |
| `approx_tokens` | `integer >= 1` | Yes | Approximate token count (`max(1, len(text) // 4)`). |
| `text` | `string` (non-empty) | Yes | Verbatim Markdown text of the passage with `{#pN}` page-marker metadata stripped. |
