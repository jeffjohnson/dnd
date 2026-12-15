# ADR-0001: JSONL-First Rulebook Passage Ingestion & Standardization

- **Status:** Accepted
- **Date:** 2026-12-12
- **Scope:** All rulesets (`shadowdark`, `basicdnd`, `adnd1e`, `dnd5e`, and future additions)
- **Related Work Log:** [WORK_LOG.md](../WORK_LOG.md)
- **Implementing Standard:** [contracts/PASSAGE_JSONL.md](../contracts/PASSAGE_JSONL.md), [schemas/common/passage.schema.json](../schemas/common/passage.schema.json), [tooling/common/validate_passages.py](../tooling/common/validate_passages.py)

---

## Context

The repository maintains canonical mechanical relationship graphs (`registries/nodes.csv`, `canonical/edges_master.csv`, `canonical/graph.json`) separately from rulebook Markdown sources. To support natural-language AI rules queries that both traverse graph dependencies and cite verbatim rules text (e.g., *"How does weapon specialization work in Shadowdark?"* → `abil_weapon_mastery` + `SD p. 18`), we need a standardized, lossless text-passage layer.

Previously, graph extraction ran directly on multi-page Markdown packets. Converting source Markdown into structured, logically complete JSONL passages **first** provides:
1. A clean text/passage store for Hybrid GraphRAG alongside the graph database.
2. Cleaner, pre-cited atomic inputs for future graph extraction (`RC`, `5e`, Shadowdark supplements), reducing Reviewer rework and attaching `passage_id` links up front.

---

## Decision (Accepted)

### 1. Hybrid 3-Step Extraction Pipeline
1. **Deterministic pre-split (Python):** Parse primary Markdown (stripping `## Supporting Source Context` and YAML frontmatter) into numbered atomic blocks (`B0001`, …)—headings, paragraphs, lists, intact tables—tracking active `{#pNN}` page markers across sequential files.
2. **AI boundary grouping only when needed:** For ambiguous or weakly structured sections, pass numbered blocks to an AI and accept **only** block-ID ranges and metadata (`title`, `unit_type`, `parent`, `blocks`). The AI never rewrites or copies source text.
3. **Deterministic assembly + fail-closed validation:** Python slices verbatim text from block IDs and fails if any block is missing, duplicated, non-contiguous, or splits a table.

### 2. Logical Grouping & Overlap Policy
- **Cohesive grouping:** Combine a section with its child subsections/tables when the combined unit stays under the soft ceiling (**800 tokens**, chosen with headroom for larger future context windows; e.g., Shadowdark `FIGHTER CLASS` + `FIGHTER TALENTS TABLE` = 328 tokens). Split into parent + child passages for multi-page/multi-feature sections (e.g., RC Fighter p. 16–19, 5e Barbarian).
- **Bold lead-in features:** Keep bold lead-in rules (e.g., `**Weapon Mastery.**`, `**Grit.**`) inside their parent passage and index them via `bold_terms` rather than fragmenting into tiny chunks.
- **No cross-section token overlap:** Because every passage carries `parent_passage_id`, `prev_passage_id`, and `next_passage_id`, neighbor text is **not** duplicated into adjacent passages. Retrieval tools expand to `prev`/`next`/`parent` on demand, avoiding embedding pollution and cross-rule bleed. Small overlap is permitted **only** if a single continuous narrative block exceeds the max token limit and must be split mid-prose (never across headings, spells, monsters, or tables).

### 3. Standardized Passage JSONL Schema
Every passage record across all rulesets conforms to one shared JSON Schema:

```json
{
  "schema_version": "1.0",
  "passage_id": "shadowdark:SD:classes:fighter",
  "ruleset_id": "shadowdark",
  "book_id": "sd",
  "citation_code": "SD",
  "source_id": "sd-steward-intake",
  "book_title": "Shadowdark RPG",
  "is_optional": false,
  "packet_id": null,
  "source_file": "006-fighter-class.md",
  "source_sha256": "<sha256>",
  "page_start": 18,
  "page_end": 18,
  "section": "FIGHTER CLASS",
  "heading_path": ["Classes", "Fighter"],
  "context_header": "Shadowdark RPG > Classes > Fighter",
  "unit_type": "class",
  "bold_terms": ["Hauler", "Weapon Mastery", "Grit"],
  "has_table": true,
  "parent_passage_id": null,
  "prev_passage_id": "shadowdark:SD:ancestries:human",
  "next_passage_id": "shadowdark:SD:classes:priest",
  "block_ids": ["B0001", "B0002", "..."],
  "approx_tokens": 328,
  "text": "## FIGHTER CLASS\n\n..."
}
```

Key invariants:
- **Clean prose `text`:** `{#pN}` page-marker metadata tokens are deterministically stripped from `text` per [contracts/SOURCE_MARKDOWN.md](../contracts/SOURCE_MARKDOWN.md), while preserving exact `page_start`/`page_end` and lossless source-replay verification.
- **`book_id` and `source_id`** are required alongside `ruleset_id` and `citation_code` so every passage resolves unambiguously to both the registered work (`books.yaml`) and exact source instance (`sources.yaml`) per [contracts/SCOPE_AND_IDENTITY.md](../contracts/SCOPE_AND_IDENTITY.md).
- **`context_header`** is user-facing only: exact `" > ".join([book_title, *heading_path])` — **never** includes filenames, internal citation codes, or page numbers.
- **`passage_id`** is page-independent: `"{ruleset_id}:{citation_code}:{heading_path_slug}"` with non-empty slug segments (append `-2`, `-3` on deterministic collision), remaining stable across page-number fixes.
- **`page_start` and `page_end`** are **always required integers** (`>= 0`, with `page_end >= page_start`), derived strictly under [contracts/SOURCE_MARKDOWN.md](../contracts/SOURCE_MARKDOWN.md) placement semantics:
  - End-of-line `{#pN}` applies to the whole block; last-cell table-row `{#pN}` applies to the whole row; inline mid-paragraph `{#pN}` / `[]{#pN}` splits page attribution mid-block (`page_start` stays on prior page, `page_end` advances to `N`); continuation divs (`::: {#p16-cont .continued}`) set the active page.
  - Unnumbered covers/front matter marked `{#p0 ...}` use `0`; empty classified divs (`.full-page-artwork`, `.blank-page`, `.page-intentionally-ignored`, contentless `.front-cover`/`.back-cover`) advance the page tracker without emitting prose passages.
  - Across sequential files of one book, an unmarked passage inherits `page_start` from `prev_passage_id.page_end`. If leading content has no resolved page (no marker and no authoritative `packet.yaml` locator), the converter **fails closed** and flags the source—never guesses.
- **Source replay verification:** Every converter and the shared validator support deterministic source-replay verification against the exact `source_file` + `source_sha256` to prove verbatim text reconstruction, 100% non-ignored block coverage, contiguity, and intact tables.
- **`is_optional`** (`boolean`, required): Marks whether a passage is optional by default. Books set a default (e.g., Shadowdark `SD` defaults to `false`; supplements `CS1`, `CS2`, `CS3`, `SHADOWDOME`, `WRPG` default to `true`), with per-section overrides where a core book contains explicitly optional rules (e.g., *Optional Modes of Play* in `SD` → `true`). Because every passage has a stable `passage_id` (e.g., `shadowdark:CS2:classes:pit-fighter`), future DM/GM campaign profiles can enable or disable individual sections or whole books at query time without mutating the JSONL.
- **`heading_path`** supports arbitrary depth (up to L6 `######` for 5e) and carries active container headings across sequential packet files.

### 4. Repository Layout & Ownership Boundaries
- **Cross-ruleset standard:**
  - Human/agent contract: `contracts/PASSAGE_JSONL.md`
  - Machine schema: `schemas/common/passage.schema.json`
  - Shared validator: `tooling/common/validate_passages.py`
- **Ruleset-specific converters:** `tooling/common/<ruleset>/jsonl/` (each ruleset owns its parser nuances, e.g., Shadowdark packet markers, RC frontmatter/`::: {#pN}` divs, 5e L6 headings, and validates output against the common schema).
- **Generated JSONL output path:** `books/<ruleset>/<book>/jsonl/` (e.g., `books/shadowdark/sd/jsonl/passages.jsonl`).
- **Canonical boundary preserved:** JSONL generation never mutates `rulesets/<ruleset>/canonical/`. Existing Shadowdark canonical edges (`SD`, `CS1`–`CS3`) are linked to passages without re-extracting the graph.

---

## Consequences

- **Positive:** Consistent cross-ruleset passage format; lossless verbatim text; zero neighbor-bleed in embeddings; faster, cleaner graph extraction for upcoming books (`RC`, `5e`, supplements); automatic citation-mismatch detection when linking existing edges.
- **Tradeoffs / Prerequisites:** Uncalibrated books without `{#pNN}` markers (e.g., `dnd5e-2024/xdmg`, `dnd5e-2014/dmg`) cannot be ingested into final JSONL until page anchors are added. Existing `SD` citation mismatches (157 flagged in prototype) will require a targeted reconciliation pass or normalized linker.

---

## Resolved Decisions (2026-12-12)

1. **Generated JSONL output directory:** `books/<ruleset>/<book>/jsonl/` (keeps passages colocated with each book's `source/` and `packets/`).
2. **`unit_type` controlled enum (v1.0, extensible):** `rule`, `class`, `subclass`, `feature`, `ancestry`, `spell`, `monster`, `item`, `table`, `optional_rule`, `glossary`, `front_matter` (cover, credits, copyright/licensing, table of contents, preface), `example`.
3. **Soft combine token ceiling:** **800 tokens** (with expectation that future hardware/context windows favor slightly larger, more complete logical units).
4. **Embeddings generated at ingestion time (not stored in Passage JSONL):** Keep `passages.jsonl` model-agnostic and immutable; compute embeddings at RAG ingestion time from `context_header + "\n\n" + text` so embedding models or vector backends can change without regenerating source passages.
