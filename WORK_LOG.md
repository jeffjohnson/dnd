# Work Log — JSONL-First Ingestion & Graph Retrieval

**Started:** 2026-12-12 | **Repo HEAD:** `296e494` (`main`) | **ADR:** [ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md) (`Accepted`)

## Summary
- **Goal:** Enable natural-language rules Q&A combining the mechanical relationship graph with verbatim book text (e.g., *"how does weapon specialization work in Shadowdark?"* → `abil_weapon_mastery` + `SD p. 18`).
- **Strategy shift:** Build **JSONL text passages first** (don't wait for all rulesets/graphs to finish). Link existing Shadowdark edges to passages; use JSONL as cleaner input for future books (`RC`, `5e`, `shadowdome`, `WRPG`).
- **Accepted architecture ([ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md)):** Deterministic pre-split + fail-closed validation; AI only for ambiguous boundary IDs; **800-token** soft combine ceiling; **no cross-section token overlap** (`parent`/`prev`/`next` IDs); required `page_start`/`page_end` (inherited from `prev_passage_id` when unmarked); required `is_optional` boolean; page-free `context_header` & `passage_id`; outputs under `books/<ruleset>/<book>/jsonl/`; converters under `tooling/common/<ruleset>/jsonl/`.
- **Done so far:** Accepted [ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md), published the cross-ruleset standard, generated & full-replay-validated Passage JSONL for **Shadowdark (`SD` + `CS1`–`CS3`: 1,162 passages)** AND **Basic D&D Rules Cyclopedia (`RC`, 21 completed packets pp. 2–61: 352 passages, SHA-256 `f68a5ea7…`)**. Shadowdark migration `DEC-2026-0111` was approved and integrated on 2026-12-16 under [INT-20261216-001](rulesets/shadowdark/manifests/INT-20261216-001.json). Entry 029 verifies the committed result.
- **Shadowdark** — [INT-20261226-016](rulesets/shadowdark/manifests/INT-20261226-016.json) contains **5,792 assertions**, **1,191 nodes**, **1,222 registry rows** and **339 evidence records**. All primary citations resolve uniquely. The [progress ledger](reports/shadowdark_dependency_progress.jsonl) and [cumulative checks](reports/shadowdark_cumulative_INT-20261226-016.json) cover the completed dependency queue and screening of all 1,162 approved passages across SD and CS1–CS3. Rules Cyclopedia r02 awaits complete XML (Entry 031); **D&D 5e (`dnd5e`)** follows Shadowdark follow-ups.

---

## 1. Owner Goal & Architectural Pivot

- **End goal:** Ingest ruleset graphs + source text into a queryable graph/text store so an AI agent can answer natural-language rules questions (e.g., *"How does weapon specialization work in Shadowdark?"*), identify the right graph nodes (e.g., `abil_weapon_mastery`), traverse mechanical relationships, and cross-reference verbatim rule text.
- **Confirmed pivot (2026-12-12):** Shift to **JSONL-first ingestion**—convert rulebook Markdown into structured, logically complete JSONL passages *first*, rather than waiting for all rules graphs/sources to be finished.
  - Existing Shadowdark canonical edges (`SD`, `CS1`–`CS3`) will be **linked** to the generated JSONL passages (not re-extracted from scratch).
  - Future books (`basicdnd/rc`, `dnd5e`, `shadowdome`, `western-reaches-pg`) will use JSONL passages as the cleaner, pre-cited input to graph extraction.

---

## 2. Verified Repository Baseline (2026-12-12)

| Ruleset | Registered Nodes | Canonical Nodes | Canonical Edges | Books in Canonical Edges | Status / Known Debt |
|---|---:|---:|---:|---|---|
| `shadowdark` | 1,040 | 737 (303 isolated) | 1,809 | `SD` (1,393), `CS2` (149), `CS1` (147), `CS3` (120); 455 optional | ~90% ready for `SD`+`CS1`–`CS3`. Open: Nov 9 `kind: abil` taxonomy audit (`audit.11.09.2026/2026-11-09-shadowdark-node-taxonomy-audit.md`), `CS1`–`CS3` still marked `pending_source_review` in `rulesets/shadowdark/registries/books.yaml`, shallow mechanics on some supplement/core spells. |
| `adnd1e` | 1,477 | 1,456 (21 isolated) | 5,179 | `PHB`, `DMG`, `UA`, `MM` | Legacy baseline; 1,691 historical invariant findings; books lack `source_authority`. |
| `basicdnd` | 273 | 273 | 754 | `RC` (21 packets through p. 61) | Active (pause lifted 2026-10-22 in `AGENTS.md`); `books.yaml` uses `status: core`, no `source_authority`. |
| `dnd5e` | — | — | — | Markdown in `conversion-output/` | Curation & `PROFILE_1_IMPLEMENTATION_SPECIFICATION.md` drafted; graph extraction not started. |

- **Spanner status:** Neither `SPANNER_GRAPH_CONVERSION_ASSESSMENT.md` nor `SPANNER_GRAPH_CONVERSION_REVIEW.md` has been implemented (`tooling/spanner/` does not exist). Neither doc modeled a `Passages` text store or semantic concept resolution.
- **Unresolved code debt:** `assertion_key()` still diverges between `tooling/builder/src/adnd1e_builder/duplicates.py:38` (text-normalizes `aspect`/`condition`) and `tooling/integrator/src/adnd1e_integrator/invariants.py:118` (raw strings).

---

## 3. Decisions & Effort Entries

### Entry 001 — 2026-12-12 — JSONL Chunking & AI-Grouping Architecture
- **Decision:** Use a **3-step hybrid pipeline** instead of raw LLM text rewriting or fixed-token sliding overlap:
  1. **Deterministic pre-split (Python):** Split primary Markdown into numbered atomic blocks (`B0001`, …)—headings, paragraphs, lists, intact tables—tracking active `{#pNN}` page markers and stripping `## Supporting Source Context`.
  2. **AI boundary grouping only where needed:** For ambiguous/unstructured sections, send numbered blocks to the AI and accept **only** block-ID groupings + metadata (`title`, `unit_type`, `parent`, `blocks`), never rewritten text.
  3. **Deterministic assembly + fail-closed validation:** Reconstruct verbatim text from block IDs; fail if any block is omitted, duplicated, non-contiguous, or splits a table.
- **Overlap policy:** **No sliding-window overlap across sibling rule entries** (spells, features, monsters, tables). Preserve context via `heading_path`, `context_header`, `parent_passage_id`, `prev_passage_id`, and `next_passage_id`. Only allow intra-section overlap if a single continuous narrative block exceeds max token limits.

### Entry 002 — 2026-12-12 — Shadowdark Core Prototype & Edge Cross-Check
- **Input verified:** `books/shadowdark/sd/packets/incoming/*.md` (144 files). Confirmed byte-identical to `sd_resources/sd/` (which has 1 extra variant file `144-community-credits-and-licensing--variant-255d87eeb5d3.md`). All 144 files contain `## Primary Source Material`, `## Supporting Source Context`, and `{#pNN}` markers (334 page markers total).
- **Prototype execution (scratch only, not yet in `tooling/`):** Ran heading-based deterministic block splitter across all 144 files.
  - **Output:** **886** JSONL passages, **0** lossless validation errors, **0** missing page numbers.
  - **Token distribution:** min `8`, median `85`, p95 `433`, max `1,701`. Only **33** passages > 800 tokens (almost all intact d100 encounter tables + `Example of Play`).
  - **Cross-check vs. 1,393 `SD` canonical edges:**
    - `1,393 / 1,393` (**100.0%**) resolved to page passage(s).
    - `1,193 / 1,393` (**85.6%**) exact `(page + heading_path)` match; `1,236 / 1,393` (**88.7%**) matched after Unicode apostrophe (`ʼ` → `'`) and trailing alignment-suffix normalization.
    - Remaining **157** misses expose concrete off-by-one page citations or section-title mismatches (e.g., `CHARM PERSON` cited as p. 57 while p. 57 starts at `COMMAND`; `EQUIPMENT` p. 38 vs `CHARACTER NAMES TABLE`).
- **Implication:** Shadowdark Core is structured cleanly enough that deterministic parsing handles almost the entire book without LLM grouping calls.

### Entry 003 — 2026-12-12 — Sample Inspection, Mismatch Diagnosis & Proposed JSONL Schema
- **Samples inspected:** `fighter-class` (184 tok), `fighter-talents-table` (144 tok), `acid-arrow` (51 tok), `combat-initiative` (66 tok), `aboleth` (142 tok).
- **157 mismatch diagnosis:**
  - `off_by_1_page`: 8 (e.g., `CHARM PERSON` p. 57 vs p. 56; `DETECT THOUGHTS` p. 59 vs p. 58).
  - `other_page`: 6 (e.g., `SPELLS` p. 70—caused by prototype resetting `heading_stack` per packet instead of carrying active `##` container headings like `## SPELLS` across sequential packets).
  - `section_label_differs`: 143 (mostly sub-tables/entries cited by parent chapter name like `EQUIPMENT` p. 38, plus normalized heading differences).
- **Schema proposal:** Keep heading-level records intact (don't fragment 184-token classes); add `unit_type`, `parent_passage_id`, `bold_terms` (for lead-ins like `Weapon Mastery`, `Grit`), `context_header`, `source_sha256`, and carry `heading_stack` across sequential packets.

### Entry 004 — 2026-12-12 — Cross-Ruleset Markdown Scan (SD, CS1–3, RC, AD&D 1e, 5e) & Standard Placement
- **Confirmed by owner:**
  - Keep bold lead-ins inside parent passage + index via `bold_terms`.
  - Tooling location: `tooling/common/<ruleset>/jsonl/`.
  - `context_header` must be user-facing only (no file names or internal codes): e.g., `"Shadowdark RPG (p. 18) > Classes > Fighter"`.
- **Cross-ruleset scan findings:**
  - `shadowdark/cs1-3` (20 files): 204 `{#pNN}` markers, 0 missing, headings L1–L5, 91 tables.
  - `basicdnd/rc` (21 completed packets under `PKT-.../source.md`): YAML frontmatter, div/inline page anchors (`::: {#p16-cont .continued}`, `[]{#p18}`), multi-page classes (e.g., Fighter p. 16–19 with tables + Paladin/Knight/Avenger sub-sections).
  - `adnd1e` (claimed `PKT-.../source.md`): `{#pNN}` heading anchors, older OCR formatting.
  - `dnd5e` (`conversion-output/`): `xphb` has 335 `{#pNN}` markers, but `xdmg` (13 files) and `dnd5e-2014/dmg` (16 files) have **0 page markers**; heading depth reaches **L6** (`######`).
- **Standardization recommendations:**
  - Combine parent + child subsections/tables when total ≤ ~600–800 tokens (combines Shadowdark Fighter + Fighter Talents Table = 328 tok; still splits multi-page RC Fighter / 5e Barbarian).
  - Make `page_start`/`page_end` nullable (`int | null`) and omit page numbers from `passage_id` (`shadowdark:SD:classes:fighter`) so IDs stay stable across printings and pageless 5e files.
  - Place cross-ruleset standard in `contracts/PASSAGE_JSONL.md` + `schemas/common/passage.schema.json` + shared validator `tooling/common/validate_passages.py`.

### Entry 005 — 2026-12-12 — Drafted ADR-0001 (Proposed)
- **Artifact created:** [adr/ADR-0001-jsonl-first-passage-ingestion.md](adr/ADR-0001-jsonl-first-passage-ingestion.md) (`Status: Proposed`, not yet locked in).
- **Refinements captured from owner:**
  - `context_header` excludes page numbers, filenames, and internal codes (`"Shadowdark RPG > Classes > Fighter"`).
  - `page_start` and `page_end` are **always required integers**; unmarked passages inherit `page_start` from `prev_passage_id`'s `page_end` (books lacking `{#pNN}` markers, like uncalibrated 5e `xdmg`, must add page anchors before JSONL ingestion).
  - **No cross-section token overlap**—`prev_passage_id`, `next_passage_id`, and `parent_passage_id` handle context expansion cleanly without polluting embeddings.
- **Remaining open items in ADR-0001:** Output directory for generated JSONL, exact `unit_type` enum, and parent+child combine token ceiling (`600–800`).

### Entry 006 — 2026-12-12 — Added Section-Level `is_optional` Flag to ADR-0001
- **Decision:** Replaced `publication_status` with a required boolean `is_optional` on every JSONL passage in [adr/ADR-0001-jsonl-first-passage-ingestion.md](adr/ADR-0001-jsonl-first-passage-ingestion.md).
- **Rules:**
  - Book-level default (e.g., Shadowdark `SD` → `false`; `CS1`, `CS2`, `CS3`, `SHADOWDOME`, `WRPG` → `true`), overridable per section when a core book contains explicit optional rules (e.g., *Optional Modes of Play* in `SD` → `true`).
  - Future DM/GM campaign layers can enable/disable whole books or individual sections (e.g., Pit Fighter) by `passage_id` at query time without mutating the immutable JSONL.

### Entry 007 — 2026-12-12 — Locked In ADR-0001 & Published Cross-Ruleset JSONL Standard
- **Owner approvals:**
  1. Output path: `books/<ruleset>/<book>/jsonl/`.
  2. `unit_type` enum accepted as-is (extensible later): `rule`, `class`, `subclass`, `feature`, `ancestry`, `spell`, `monster`, `item`, `table`, `optional_rule`, `glossary`, `front_matter`, `example`.
  3. Soft combine token ceiling: **800 tokens**.
- **Files created/updated:**
  - Accepted [adr/ADR-0001-jsonl-first-passage-ingestion.md](adr/ADR-0001-jsonl-first-passage-ingestion.md) (`Status: Accepted`).
  - Created [contracts/PASSAGE_JSONL.md](contracts/PASSAGE_JSONL.md).
  - Created [schemas/common/passage.schema.json](schemas/common/passage.schema.json) (JSON Schema Draft 2020-12).
  - Created [tooling/common/validate_passages.py](tooling/common/validate_passages.py) (fail-closed schema + cross-record sequence/header/leakage validator, works with or without `jsonschema` installed).

### Entry 008 — 2026-12-12 — Addressed Codex Review Findings (`PASSAGE_JSONL_REVIEW_FOR_AGY.md`)
- **Reviewed:** [reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md](reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md). All findings resolved:
  1. **Page attribution & unresolvable pages:** Aligned [ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md) and [contracts/PASSAGE_JSONL.md](contracts/PASSAGE_JSONL.md) with `contracts/SOURCE_MARKDOWN.md` (end-of-line, last-cell table-row, inline mid-paragraph, continuation divs, `#p0` covers/front matter, fail-closed on unresolvable leading page).
  2. **Source replay & responsibility split:** Defined Converter vs. Shared Validator boundaries in `contracts/PASSAGE_JSONL.md`; added `verify_source_replay()` / `--source-dir` to [tooling/common/validate_passages.py](tooling/common/validate_passages.py).
  3. **Schema hardening ([schemas/common/passage.schema.json](schemas/common/passage.schema.json)):** Added required `book_id` and `source_id`; tightened `passage_id` pattern to reject empty slug segments; added `uniqueItems: true` on `block_ids`; set `page_start`/`page_end` `minimum: 0` for `#p0` covers.
  4. **Validator hardening ([tooling/common/validate_passages.py](tooling/common/validate_passages.py)):** Consolidated onto one deterministic stdlib Draft 2020-12 engine (consistently rejecting `18.0` floats across all environments); guarded malformed records with line-numbered errors instead of crashing; added exact `context_header` check, `passage_id` namespace check, single-book/source scope check, cross-record duplicate `block_id` check, and self-parent + cycle detection.
  5. **Tests:** Added [tooling/tests/test_validate_passages.py](tooling/tests/test_validate_passages.py) — **9/9 passing**.

### Entry 009 — 2026-12-12 — Built Shadowdark Core (`SD`) Converter & Generated Validated `passages.jsonl`
- **Scope:** Shadowdark Core (`SD`) only (`CS1`–`CS3` intentionally skipped for now per owner direction).
- **Files created:**
  - [tooling/common/shadowdark/jsonl/converter.py](tooling/common/shadowdark/jsonl/converter.py) (plus `__init__.py`)
  - [books/shadowdark/sd/jsonl/passages.jsonl](books/shadowdark/sd/jsonl/passages.jsonl)
  - [tooling/tests/test_shadowdark_jsonl.py](tooling/tests/test_shadowdark_jsonl.py)
- **Results:**
  - **723 passages** generated from all 144 files in `books/shadowdark/sd/packets/incoming/` (`source_id: sd-steward-intake`, `book_id: sd`).
  - **Tokens:** min `10`, median `91`, p95 `767`, max `1,701`. **14** passages flagged `is_optional: true` (`017-random-characters`, `041-optional-modes-of-play`, `045-the-gauntlet`); remaining **709** `is_optional: false`.
  - **Cohesive combining verified:** `shadowdark:SD:characters:fighter-class` combines `FIGHTER CLASS` + `FIGHTER TALENTS TABLE` (`329` tokens, `has_table: true`, `bold_terms: ["Hauler", "Weapon Mastery", "Grit"]`).
  - **Validation & source replay:** Passed `tooling/common/validate_passages.py --source-dir` with **0 errors** (100% lossless block coverage, exact `source_sha256`, verbatim replay, contiguous blocks, acyclic parents). **14/14** unit tests passing (`python3 -m unittest discover -s tooling/tests -v`).
  - **Cross-packet heading bug caught & fixed:** Prevented non-catalog L2 headings (e.g., `STAT MODIFIERS TABLE` at the end of packet 004) from leaking into packet 005 (`005-ancestries.md`), while preserving L1 chapters and multi-packet L2 containers (`SPELLS`, `MONSTER STATISTICS`, `MAGIC ITEMS`).
  - **Canonical `SD` edge check (1,393 edges):** `100.0%` page hit, `89.3%` (`1,244`) same-page normalized match, `89.7%` (`1,250`) within ±1 page (`6` off-by-1, `143` remaining section-label mismatches like `EQUIPMENT` p. 38).

### Entry 010 — 2026-12-14 — Resolved Codex Follow-Up Review Findings (Page Attribution, Full Replay, Atomic Writes, Block ID Validation)
- **Reviewed:** [reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md](reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md) (Follow-up on Shadowdark Core · 2026-12-14). All 4 findings fixed and regression-tested:
  1. **Structural-unit page attribution ([converter.py](tooling/common/shadowdark/jsonl/converter.py)):** Added `_resolve_structural_unit_pages()` so wrapped paragraphs/lists/blockquotes ending in `{#pN}` assign the whole unit to page `N` (per `SOURCE_MARKDOWN.md` Placement Semantics #1), inline mid-paragraph markers span prior → new page (#3), and any passage containing a block with `page_start is None` (e.g., opening paragraph with no locator before a later `{#p6}`) fails closed with `ValueError`.
  2. **Complete source replay ([validate_passages.py](tooling/common/validate_passages.py), [PASSAGE_JSONL.md](contracts/PASSAGE_JSONL.md)):**
     - CLI `--source-dir` now auto-resolves the ruleset block extractor (`tooling/common/<ruleset>/jsonl/converter.py:extract_replay_blocks`) and **fails closed** if no extractor exists.
     - Compares export against complete `*.md` inventory in `source_dir` (rejects omitted source files even when neighbors are reconnected).
     - Re-derives authoritative `page_start`/`page_end` from source markers across sorted source files and rejects tampered page bounds (`18 → 999`).
     - Enforces explicit heading coverage: every heading must appear in `block_ids` OR be a pure container heading (strictly shallower than the immediately following heading, zero body blocks between) whose title appears in the immediately following passage's `heading_path`. Fixed same-level consecutive heading handling in `converter.py` so `### CASTLE DISTRICT {#p146}` (`060-encounters-castle-district.md`, `B0001`) is now preserved in `block_ids`.
  3. **Atomic export writes ([converter.py](tooling/common/shadowdark/jsonl/converter.py)):** Writes and validates a temporary file in `output_path.parent`, atomically replacing `output_path` via `os.replace()` only on success; pre-existing valid exports remain byte-identical on failure.
  4. **Safe `block_ids` type validation ([validate_passages.py](tooling/common/validate_passages.py)):** Validates array item types before `uniqueItems` set checks so `"block_ids": [[]]` reports a line-numbered error instead of raising `TypeError`.
- **Replay & coverage verification:**
  - Regenerated [books/shadowdark/sd/jsonl/passages.jsonl](books/shadowdark/sd/jsonl/passages.jsonl): **723 passages**, deterministic byte-identical SHA-256 `6194a60ff18e8551c3b2acabc9b42dee80029aaec8dc3437ed671a0d22d29c05`.
  - Heading accounting across all 144 files: **961** total headings = **887** emitted in `block_ids` + **74** pure container headings verified in `heading_path` (**0** unaccounted; previously 75 omitted because `060-encounters-castle-district.md` `B0001` was dropped).
  - CLI `validate_passages.py books/shadowdark/sd/jsonl/passages.jsonl --source-dir books/shadowdark/sd/packets/incoming` passed with **0 errors**.
  - Regression suite (`tooling/tests/test_shadowdark_jsonl.py` + `tooling/tests/test_validate_passages.py`): **23/23 passing** (covering wrapped EOL markers, inline markers, unresolved opening text, atomic preservation on failure, unhashable `block_ids`, missing extractor, tampered text/pages/file removal).

### Entry 011 — 2026-12-14 — Resolved Codex Entry-010 Validation Findings (Classification, Monster Grouping, Replay Order/Registry, Trailing Spaces & Lists)
- **Reviewed:** [reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md](reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md) (`Validation of entry 010 · 2026-12-14`). All findings fixed and regression-tested:
  1. **Monster grouping & hierarchy ([converter.py](tooling/common/shadowdark/jsonl/converter.py)):**
     - Normalized stray L2 `## HAGS {#p225}` (`104-monster-family-hags.md`) to L3 under `MONSTER STATISTICS` so packets `104`–`117` (Kraken, Zombie, etc.) stay inside `MONSTER STATISTICS` (`shadowdark:SD:monsters:monster-statistics:*`).
     - Added structural `has_monster_stat_block()` guard (`**AC**` + `**HP**`) in `_should_combine_child()` + expanded `CATALOG_CONTAINERS` (`HAGS`, `OUTSIDERS`, `VIPERIANS`, `DROW`, `GOBLINS`), splitting Hags (3), Outsiders (4), and Viperians (3) into individual `monster` passages (+10 passages: `723 → 733`). **0** non-monster stat blocks and **0** multi-creature passages remain.
  2. **Exact `unit_type` classification ([converter.py](tooling/common/shadowdark/jsonl/converter.py)):**
     - Stat-block presence always classifies as `monster`.
     - Replaced `"TABLE" in sec_u` with whole-word `\bTABLES?\b` so `PORTABLE HOLE` resolves to `item` (not `table`).
     - Restricted `class` to `CHARACTERS` context + exact character class headings (`FIGHTER CLASS`, `PRIEST CLASS`, `THIEF CLASS`, `WIZARD CLASS`), fixing `ARMOR CLASS` (p. 33 & p. 189) and `DIFFICULTY CLASS` (p. 81) → `rule`.
     - New unit-type distribution (**733** total): `monster`: 242, `rule`: 180, `item`: 97, `table`: 94, `spell`: 85, `front_matter`: 14, `optional_rule`: 10, `ancestry`: 6, `class`: 4, `example`: 1.
  3. **Replay order, heading & registry checks ([validate_passages.py](tooling/common/validate_passages.py)):**
     - Enforces monotonic source-file order across the export AND monotonic block order within each file (rejects within-file and cross-file passage swaps).
     - Verifies `section == heading_path[-1]`, `section` matches the passage's primary source heading block, and every `heading_path` entry appears in preceding source headings (rejects relabeling Fighter as Priest).
     - Verifies `(book_id, citation_code, book_title)` against `rulesets/<ruleset>/registries/books.yaml` and `(source_id, book_id, citation_code)` against `sources.yaml` (rejects `unknown-printing`).
  4. **Trailing whitespace & per-list-item page attribution ([converter.py](tooling/common/shadowdark/jsonl/converter.py)):**
     - Strips trailing whitespace per line when detecting end-of-line `{#pN}` markers (`{#p6}  ` → page `6–6`).
     - Splits list items into individual `ReplayBlock(kind="list", sep_before="\n"|"\n\n")` units via shared `join_replay_blocks()`, giving independent per-item page attribution while preserving tight-list formatting verbatim.
- **Changed passage IDs & edge cross-check:**
  - Packets `104`–`117` monster passages moved under `shadowdark:SD:monsters:monster-statistics:...` (e.g., `kraken`, `zombie`), and Hags/Outsiders/Viperians expanded into 10 new creature passage IDs (`hags:hag-{night,sea,weald}`, `outsiders:{primordial-slime,rime-walker,void-spawn,void-spider}`, `viperians:{viperian,viperian-ophid,viperian-wizard}`).
  - Regenerated [books/shadowdark/sd/jsonl/passages.jsonl](books/shadowdark/sd/jsonl/passages.jsonl): **733 passages**, byte-identical SHA-256 `026f72eb0581b702e0831c3f091f7eaaa852e648a0b7a8f275b1df569c7c8d2e`.
  - Rechecked 1,393 `SD` canonical edges: **1,244** same-page, **6** adjacent-page, **143** remaining (`EQUIPMENT` p. 38) — unchanged parity.
  - Tests: **28/28 passing** (`python3 -m unittest discover -s tooling/tests -v`).

### Entry 012 — 2026-12-14 — Resolved Codex Entry-011 Validation Findings (`**AC:**`/`**HP:**` Detector, Drow Classification, Full Active Heading-Path & `book_title` Replay)
- **Reviewed:** [reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md](reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md) (`Validation of entry 011 · 2026-12-14`). All 3 findings fixed and regression-tested:
  1. **Stat-block detector & Drow creature ([converter.py](tooling/common/shadowdark/jsonl/converter.py)):** Updated `STAT_BLOCK_AC_RE` / `STAT_BLOCK_HP_RE` to match both `**AC**`/`**HP**` and `**AC:**`/`**HP:**` (including Hydra's nonnumeric `**HP:** *`). `shadowdark:SD:monsters:monster-statistics:drow:drow` (p. 212) now classifies as `monster` while `shadowdark:SD:monsters:monster-statistics:drow` remains `rule`.
  2. **Exact active `heading_path` replay ([validate_passages.py](tooling/common/validate_passages.py), [converter.py](tooling/common/shadowdark/jsonl/converter.py)):** Exported `normalize_heading_level` and `carry_heading_stack` hooks and replayed the exact active heading stack across all source files in `verify_source_replay()`, rejecting unrelated (`["HUMAN", "FIGHTER CLASS"]`) or missing (`["FIGHTER CLASS"]`) ancestors.
  3. **Per-record `book_title` scope check ([validate_passages.py](tooling/common/validate_passages.py)):** Included `book_title` in file-wide `first_scope`, rejecting any single-record title override (e.g., `"Unrelated Book"`).
- **Verification:**
  - Regenerated [books/shadowdark/sd/jsonl/passages.jsonl](books/shadowdark/sd/jsonl/passages.jsonl): **733 passages** (`monster`: **243**, `rule`: **179**; all other counts unchanged), byte-identical SHA-256 `afa23cc2761046f75f7ea9fa65f7aba0085b01694beedee1418c20269ede1fab`.
  - Independent source scan in [test_shadowdark_jsonl.py](tooling/tests/test_shadowdark_jsonl.py) confirms all **243/243** source stat blocks map 1-to-1 to **243** distinct `monster` passages (with explicit assertions for Drow overview, Drow creature, and Hydra).
  - Tests: **29/29 passing** (`python3 -m unittest discover -s tooling/tests -v`) + CLI `--source-dir` replay **0 errors**.

- **Codex sign-off (2026-12-14):** Approved in [PASSAGE_JSONL_REVIEW_FOR_AGY.md](reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md) (`Validation of entry 012`) — all findings resolved for Shadowdark Core (`733` passages, `243/243` monsters, `961/961` headings accounted for, `29/29` tests passing, byte-identical SHA-256 `afa23cc2…`).

### Entry 013 — 2026-12-14 — Built Deterministic Shadowdark Core (`SD`) Edge-to-Passage Linker
- **Read-only guarantee:** Zero mutations to `rulesets/shadowdark/canonical/`.
- **Files created:**
  - [tooling/common/shadowdark/jsonl/link_edges.py](tooling/common/shadowdark/jsonl/link_edges.py)
  - [books/shadowdark/sd/jsonl/edge_passage_links.jsonl](books/shadowdark/sd/jsonl/edge_passage_links.jsonl) (byte-identical SHA-256 `a378d15cd1f5f134ab09cb4addad62c1edf9b7a053447218c5b814cc15796da7`)
  - [books/shadowdark/sd/jsonl/edge_link_report.json](books/shadowdark/sd/jsonl/edge_link_report.json) (pins SHA-256 of both `edges_master.csv` and `passages.jsonl`)
  - [tooling/tests/test_shadowdark_edge_links.py](tooling/tests/test_shadowdark_edge_links.py)
- **Linking results (1,393 `SD` canonical edges):**
  - **1,389 / 1,393 (`99.7%`) linked** to verified `passage_id`s:
    - Clean citations (**1,175**): `exact_page_section`: 974, `exact_page_embedded`: 198, `exact_page_container`: 3.
    - Flagged citation defects resolved (**214**): `citation_page_off_by_one`: 6 (`CHARM PERSON`, `CLEANSING WEAPON`, `CLOUDKILL` cited p. 57 → actual p. 56; `DETECT THOUGHTS` cited p. 59 → actual p. 58), `citation_placeholder_resolved`: 208 (`142` of `143` placeholder `SD p. 38 EQUIPMENT` rows + `66` of `69` placeholder `SD p. 54 SPELLS` rows; avoids mis-linking placeholder spells to `ACID ARROW`).
  - **4 genuinely unresolved** (explicitly flagged, zero guessing):
    - `item_round_shield` (1 edge): actually a `CS3` p. 20 item mis-tagged `SD p. 38` by a prior migration.
    - `spell_control_water` (3 edges): listed on `019-priest-and-wizard-spell-lists.md`, but its spell description heading is absent/mis-headed in `021-spells-charm-person-to-detect-magic.md` p. 57.
- **Verification:** **35/35 tests passing** (`python3 -m unittest discover -s tooling/tests -v`).

### Entry 014 — 2026-12-14 — Stripped `{#pN}` Page Markers from Passage `text`
- **Owner direction:** Strip Pandoc `{#pN}` page-marker metadata tokens from `text` in Passage JSONL (matches `contracts/SOURCE_MARKDOWN.md` § Page Marker).
- **Changes:**
  - Added deterministic `strip_page_markers_from_text()` in [validate_passages.py](tooling/common/validate_passages.py) (enforces zero `{#pN}` in `text` and applies the same deterministic strip during `verify_source_replay()`).
  - Updated [converter.py](tooling/common/shadowdark/jsonl/converter.py), [PASSAGE_JSONL.md](contracts/PASSAGE_JSONL.md), and [ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md).
  - Regenerated [books/shadowdark/sd/jsonl/passages.jsonl](books/shadowdark/sd/jsonl/passages.jsonl) (**733 passages**, SHA-256 `0cae5f96e567152a4436a985f540589ae88f34ce8150016a2575188daeb8b6e2`) and refreshed [edge_passage_links.jsonl](books/shadowdark/sd/jsonl/edge_passage_links.jsonl) / [edge_link_report.json](books/shadowdark/sd/jsonl/edge_link_report.json) (same `1,389/1,393` link counts, updated input digest).
- **Verification:** CLI `--source-dir` replay **0 errors**; **37/37 tests passing** (added regression tests rejecting unstripped `{#pN}` markers).

### Entry 015 — 2026-12-14 — Locked In Model-Agnostic Passage JSONL (Embeddings at Ingestion Time)
- **Decision:** Keep `passages.jsonl` free of precomputed embeddings; generate embeddings during RAG ingestion (from `context_header + "\n\n" + text`) so embedding models and vector stores can be swapped later without regenerating source passages. Recorded in [ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md).

### Entry 016 — 2026-12-14 — Generated & Replay-Validated Passage JSONL for Cursed Scrolls 1–3 (`CS1`, `CS2`, `CS3`)
- **Converter generalized ([converter.py](tooling/common/shadowdark/jsonl/converter.py)):** Added `--book sd|cs1|cs2|cs3|all`, `SHADOWDARK_CLASS_HEADINGS` (+8 supplement classes including `WITCH`), `SEER SPELLS` container, `default_is_optional: true` for `CS1`–`CS3`, and embedded base64 `data:image/...` artwork filtering (also enforced in [validate_passages.py](tooling/common/validate_passages.py)).
  - **Caught & fixed:** `cs2_01-08.md` and `cs2_45-68.md` contained 3 multi-MB base64 PNG reference definitions (`[djurum-hex-map]`, `[mines-map]`, `[iron-fortress-map]`, totaling ~15.7 MB / 3.9M tokens); treating them as `artwork` blocks brought `CS2` max passage size down to **776 tokens**.
- **Generated & full CLI `--source-dir` replay-validated outputs (all byte-identical on regeneration):**
  - `SD`: [books/shadowdark/sd/jsonl/passages.jsonl](books/shadowdark/sd/jsonl/passages.jsonl) — **733** passages (`14` optional), **243/243** monsters, SHA-256 `0cae5f96e567152a4436a985f540589ae88f34ce8150016a2575188daeb8b6e2` (unchanged).
  - `CS1`: [books/shadowdark/cs1/jsonl/passages.jsonl](books/shadowdark/cs1/jsonl/passages.jsonl) — **162** passages (`162/162` optional, median `101` / max `734` tok; **3** classes, **46** spells, **14/14** monsters), SHA-256 `0387a5951792878bc3fe8f9954a3856a99e5ef21933e923f16853dab51c19751`.
  - `CS2`: [books/shadowdark/cs2/jsonl/passages.jsonl](books/shadowdark/cs2/jsonl/passages.jsonl) — **127** passages (`127/127` optional, median `135` / max `776` tok; **3** classes, **14/14** monsters), SHA-256 `88e42ec9d613892328a63ec8a3ba9e3c360610c630ec5fd6679f765e5b6e775e`.
  - `CS3`: [books/shadowdark/cs3/jsonl/passages.jsonl](books/shadowdark/cs3/jsonl/passages.jsonl) — **140** passages (`140/140` optional, median `97` / max `1,036` tok; **2** classes, **20** spells, **12/12** monsters), SHA-256 `97e9813a30b86ddfda734cd86ea6824ef48db56b8f661060b6740662df469e00`.
- **Verification:** **39/39 tests passing** (`python3 -m unittest discover -s tooling/tests -v`), including independent stat-block/spell/class/optional/base64 checks across `CS1`–`CS3`.

### Entry 017 — 2026-12-14 — Resolved Codex Review Findings on Entries 013–016 (Spell Conflicts, Linker Scope, CS3 Page Range, Ambiguous Links, Assertion Qualifiers, CLI Paths)
- **Reviewed:** [reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md](reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md) (`Validation of entries 013–016 · 2026-12-14`). All 6 findings fixed and regression-tested:
  1. **Spell classification contradictions ([link_edges.py](tooling/common/shadowdark/jsonl/link_edges.py)):** Added `_check_spell_classification_contradiction()` parsing `*Tier N, classes*` headers on linked spell passages. All **5** p. 70 source contradictions (`Sending` Tier 3, `Shapechange` Wizard + Tier 5, `Shield of Faith` Priest + Tier 1) now emit `match_status: "citation_source_conflict"`, `citation_defect: true`, `defect_reason: "source_text_contradiction"`, and retain **both** the description and corroborating spell-list tier passage in `candidate_passage_ids`.
  2. **Strict linker input validation & registered `SD` scope ([link_edges.py](tooling/common/shadowdark/jsonl/link_edges.py)):** Runs full `validate_passages.validate_jsonl()` + `books.yaml`/`sources.yaml` registry checks + exact `("shadowdark", "sd", "SD", "sd-steward-intake")` scope check + non-empty `SD` edge check BEFORE touching outputs; preserves pre-existing outputs untouched on rejection.
  3. **CS3 empty heading before page boundary ([converter.py](tooling/common/shadowdark/jsonl/converter.py)):** Empty trailing subheadings before a shallower heading or page boundary (`### MAP DESCRIPTION` on p. 25 before `## ARCTIC SEA ENCOUNTERS` on p. 26) stay attached to the preceding unit (`7-abbots-quarters`, pp. 25–25), placing `arctic-sea-encounters` strictly on **pp. 26–27** (`CS3` SHA-256 `097eb19390d60478820bf40230305b95b940546b775d2556f82175de879a8b47`; `SD`, `CS1`, `CS2` byte-identical).
  4. **Order-independent ambiguous/shared links ([link_edges.py](tooling/common/shadowdark/jsonl/link_edges.py)):** Prioritized exact normalized section titles before `TABLE`-stripped matches (resolving `TREASURE` p. 269 uniquely to `treasure`, not `treasure-tables`). True multi-passage shared rules (`STARTING LEVEL` p. 14, 2 edges) emit `passage_id: null`, `match_status: "multi_passage_shared"`, and order-independent sorted `candidate_passage_ids`.
  5. **Assertion identity qualifiers ([link_edges.py](tooling/common/shadowdark/jsonl/link_edges.py)):** Switched `compute_assertion_id()` from `norm_heading()` to `norm_assertion_field()`, preserving parenthetical qualifiers (`at start (day)` != `at start (night)`).
  6. **CLI relative & external paths ([link_edges.py](tooling/common/shadowdark/jsonl/link_edges.py)):** Added `_display_path()` resolving paths cleanly before `relative_to(REPO_ROOT)` with fallback for external temp paths.
- **Verification:** Regenerated `CS3` + `edge_passage_links.jsonl` (SHA-256 `0a5f2f745b5671c260dce778b32a68b32af8beed1dd53c132f400fc278a43a15`; **1,387** unique + **2** shared / 1,393 SD edges; **1,170** clean, **223** defects including **5** source conflicts and **4** unresolved). Full CLI replay **0 errors** across all 4 books; **46/46 tests passing**.

### Entry 018 — 2026-12-15 — Resolved Codex Entry-017 Recheck (Mandatory Pre-Link Source Replay & Unreadable Spell Header Flagging)
- **Reviewed:** [reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md](reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md) (`Recheck of entry 017 · 2026-12-15`).
- **Fixes in [link_edges.py](tooling/common/shadowdark/jsonl/link_edges.py):**
  1. `_validate_sd_passages_input()` now runs full `validate_passages.validate_jsonl(..., source_dir=DEFAULT_SD_SOURCE_DIR)` (also overridable via `--source-dir`) before linking or touching outputs—even when given a temporary copy of `passages.jsonl`.
  2. `_check_spell_classification_contradiction()` now flags any verified spell passage lacking a readable `*Tier N, classes*` header as `unreadable_spell_header` (`citation_source_conflict`, `citation_defect: true`, retaining corroborating spell-list IDs) rather than silently passing as clean.
- **Regression tests added ([test_shadowdark_edge_links.py](tooling/tests/test_shadowdark_edge_links.py)):**
  - Verified linker rejects all 3 corrupted temporary copies (deleted Sending tier line, replaced Fighter prose, removed Fighter passage with reconnected neighbors) and preserves both pre-existing `links.jsonl` and `report.json` bytes untouched.
  - Verified unreadable spell header returns `unreadable_spell_header` with corroborating spell-list citation.
- **Verification:** Regenerated byte-identical `edge_passage_links.jsonl` (`0a5f2f74…`) and `edge_link_report.json` (`25bafc48…`); **48/48 tests passing**. Also recorded owner confirmation that passage-level `page_start`–`page_end` bounds (no mid-passage line break tracking) are sufficient for RAG citations.

### Entry 019 — 2026-12-15 — Closed Codex Entry-018 Follow-Up (`unit_type` Replay & Mislabeled Spell Guard)
- **Reviewed:** [reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md](reports/PASSAGE_JSONL_REVIEW_FOR_AGY.md) (`Validation of entry 018 · 2026-12-15` — entry 017 signed off; one minor follow-up on tampered `unit_type`).
- **Fixes:**
  1. [validate_passages.py](tooling/common/validate_passages.py): `verify_source_replay()` now auto-resolves the ruleset's `classify_unit_type` hook and verifies `rec["unit_type"]` matches the source-derived classification (rejecting tampered `Sending: spell → rule` before linking).
  2. [link_edges.py](tooling/common/shadowdark/jsonl/link_edges.py): Defense-in-depth—`_check_spell_classification_contradiction()` now flags `non_spell_passage_type` (with corroborating spell-list IDs) if a spell `CLASSIFIED_AS` edge ever links to a non-`spell` passage.
- **Verification:** Added regression tests in [test_shadowdark_edge_links.py](tooling/tests/test_shadowdark_edge_links.py) confirming mislabeled `Sending` (`unit_type: "rule"`) is rejected and prior outputs stay untouched. **49/49 tests passing**; all 4 books (`1,162` passages) + Core links/report remain byte-identical.

### Entry 020 — 2026-12-15 — Completed Read-Only Shadowdark JSONL-vs-Graph Audit (AGY)
- **Artifacts saved (strictly read-only on `canonical/` and `registries/`):**
  - [reports/SHADOWDARK_JSONL_GRAPH_AUDIT_AGY.md](reports/SHADOWDARK_JSONL_GRAPH_AUDIT_AGY.md)
  - [reports/shadowdark_jsonl_graph_audit_agy.json](reports/shadowdark_jsonl_graph_audit_agy.json)
- **Headline findings across `SD` + `CS1`–`CS3` (1,162 passages vs. 1,040 registered nodes / 737 canonical nodes / 1,809 edges):**
  - **A01:** 2 canonical nodes missing from `registries/nodes.csv` (`item_weapon` 41 refs, `spell_control_water` 5 refs = **46** dangling registry references).
  - **A02:** Confirmed `SD` p. 57 transcription bug: `### CONTROL WEATHER` heads *Control Water* prose (`"You move and shape water..."`), leaving `spell_control_weather` at 0 edges and unregistered `spell_control_water` at 5 edges.
  - **A03:** **10 shared `SD`/`CS1` spells** have split book-scoped tier edges (`5` missing `rule_spell_tier_*` under `SD`, `5` missing under `CS1`).
  - **A04–A05:** 5 `SD` p. 70 spell metadata contradictions; `item_round_shield` mis-tagged `SD p. 38 core` (belongs to `CS3 p. 20`).
  - **A06:** Resolved 36/38 `kind: abil` nodes via passage evidence (`6` primary stats, `24` class features, `6` ancestry traits) + identified `abil_dark_adapted` (p. 189) as a monster attribute rule (leaving only `abil_stat_modifier` for Architect choice).
  - **A07–A09:** `269` mis-cited/placeholder edge locators (`SD` 218, `CS1` 46 `WITCH SPELLS`, `CS2` 9 `WEAPONS`→`NEW WEAPONS TABLE`; `CS3` **0** defects); `416/416` `CS1`–`CS3` edges accurately `optional`; `44` Builder-vs-Integrator `assertion_key` diffs; `3` label diffs; `100%` of unique class/ancestry features covered.

### Entry 021 — 2026-12-15 — Compared Independent AGY vs. Codex Shadowdark Graph Audits
- **Compared:** [SHADOWDARK_JSONL_GRAPH_AUDIT_AGY.md](reports/SHADOWDARK_JSONL_GRAPH_AUDIT_AGY.md) vs. [reports/codex-shadowdark-audit-2026-12-15/README.md](reports/codex-shadowdark-audit-2026-12-15/README.md) (`45` grouped findings).
- **100% exact numerical match on all shared checks:** `223` Core citation defects (exact row/category breakdown), `2` unregistered canonical nodes (`item_weapon`, `spell_control_water`), `305` registry-only nodes, `3` shared label diffs, `5` Core spells losing tier under Core filter (`G01`), `5` p. 70 spell conflicts + `Control Weather`/`Control Water` heading bug (`S01`–`S04`), `38` `abil` node taxonomy (`6`/`24`/`6`/`1` Dark-Adapted/`1` Stat Modifier), `38` CS1 + `20` CS3 taxonomy-only spells, `1` optional edge in Core `STATS` (row `1043`), `416/416` optional supplement edges, `CS1`–`CS3` `pending_source_review` in `books.yaml`.
- **Unique Codex finds:** Cross-book table ID collisions (`G02` `tbl_wind`, `G03` `tbl_*_stakes`), reversed/under-qualified edge semantics (`G04`–`G09`), missing passage-backed effects (`M01`–`M18`, incl. `22` CS1/CS3 Focus edges, `Power Word Kill`, `Flourish`, `Omen`/`Destined`, `Shapechange` duration split), `5` Integrator invariant-19 override failures (`D01`), `90` rows with endpoint label drift (`D02`), and constitution §2.4 scope drift (`D06`).
- **Unique AGY finds:** `44` Builder-vs-Integrator `assertion_key()` divergences, `CS1` (`46` `WITCH SPELLS`) and `CS2` (`9` `WEAPONS`→`NEW WEAPONS TABLE`) supplement section-name mismatches, exact `46` dangling registry-reference count + `spell_control_weather` zero-edge check, `5` shared spells missing CS1-scoped tier edges, and `2` zero-edge Core magic items (`Mirror of Mischief`, `Potion of Forgetfulness`).

### Entry 022 — 2026-12-15 — Reviewed Codex Cross-Audit Comparison (`shadowdark-audit-comparison-2026-12-15`)
- **Reviewed:** [reports/shadowdark-audit-comparison-2026-12-15/README.md](reports/shadowdark-audit-comparison-2026-12-15/README.md) (`crosswalk.csv`, `evidence.json`).
- **Endorsed unified priority order:** (1) Shared spell tiers (`G01`/`A03`) & colliding table IDs (`G02`–`G03`); (2) Round Shield (`C02`/`A05`), 5 override invariant-19 failures (`D01`), unregistered nodes (`A01`/`D03`), and steward check on Core pp. 57 & 70 (`S01`–`S04`); (3) citation cleanup, unified Builder/Integrator `assertion_key()` (`44` diffs), `kind: abil` migration (`D04`/`A06`), and missing-effect scope (`M01`–`M18`).
- **Errata acknowledged in AGY's Markdown summary (AGY's JSON evidence was accurate):** A07 sum is `273` (`218+46+9`, not `269`); use AGY's JSON SHA-256s for `nodes.csv`/`nodes_master.csv`/`graph.json`; linked monsters = `11` all-Core (`0` CS3—`Valkyrie` matched `spell_valkyrie`); row `1043` is `OVERRIDES` (not `ALTERNATIVE_TO`); prose examples should reference `spell_turn_undead` and `rule_pit_fighting`.

### Entry 023 — 2026-12-15 — Aligned Unified Shadowdark Graph Remediation Plan (`SHADOWDARK_GRAPH_REMEDIATION_PLAN.md`)
- **Reviewed updated plan:** [reports/SHADOWDARK_GRAPH_REMEDIATION_PLAN.md](reports/SHADOWDARK_GRAPH_REMEDIATION_PLAN.md) — Codex incorporated all 3 AGY suggestions:
  1. **Pre-migration gate:** Unify the 5-field `assertion_key()` across Builder (`duplicates.py`), Integrator (`invariants.py`), and Linker (`link_edges.py`) before any canonical changes.
  2. **Multi-book evidence storage:** Keep the 18-column CSV and one tier assertion per spell (SD primary/Core); add a ruleset-level `assertion_evidence.jsonl` sidecar (leaving Core `edge_passage_links.jsonl` intact) so enabled-evidence-first lookups yield `10/10` SD-only, `10/10` CS1-only, and `10/10` combined.
  3. **Selective Section 4 scope:** Focus on the 8 priority coverage groups (`M01`–`M04`, `M06`–`M07`, `M16`–`M17`); defer the other 10 to passage retrieval unless a test demonstrates a gap.
- **Ready to execute first step:** Write the failing baseline regression tests (30 spell-tier lookups + 2 forbidden table paths) and unify `assertion_key()` across Builder, Integrator, and Linker.

### Entry 024 — 2026-12-15 — Built Basic D&D Rules Cyclopedia (`RC`) Passage JSONL Converter & Export
- **Scope:** All 21 completed RC packets (`books/basicdnd/rc/packets/completed/PKT-RC-001-005…` through `PKT-RC-059-061…`, pp. 2–61). Zero mutations to `rulesets/basicdnd/canonical/`.
- **Files created/updated:**
  - Upgraded [tooling/common/validate_passages.py](tooling/common/validate_passages.py) to auto-discover nested packet-directory sources (`PKT-*/source.md`) alongside flat `*.md` directories.
  - Created [tooling/common/basicdnd/jsonl/converter.py](tooling/common/basicdnd/jsonl/converter.py) (plus `__init__.py`), populating `packet_id` from `packet.yaml` (with CRLF/LF `source_checksum` verification), stripping YAML frontmatter & `{#pN}` markers, handling inline `[]{#pN}` page boundaries, and preserving atomic write-validate-replace.
  - Generated [books/basicdnd/rc/jsonl/passages.jsonl](books/basicdnd/rc/jsonl/passages.jsonl) — **352 validated passages**, byte-identical SHA-256 `f68a5ea790e8e21233ee876ea70f60d97d3347791a1f2064d475593a87bca19d`.
  - Added [tooling/tests/test_basicdnd_jsonl.py](tooling/tests/test_basicdnd_jsonl.py) and isolated ruleset converter module imports in `test_shadowdark_jsonl.py` to prevent `sys.modules["converter"]` collisions.
- **RC export metrics & edge check:**
  - `unit_type` breakdown (**352** total): `spell`: **202** (`0` multi-Range merges), `rule`: **117**, `table`: **17**, `class`: **9** (`7` core + `Druid (Optional)` & `Mystic (Optional)`), `front_matter`: **4**, `subclass`: **3** (`Paladins`, `Knights`, `Avengers`).
  - Optionality: **18 / 352** passages flagged `is_optional: true` (all under `Druid (Optional)` and `Mystic (Optional)`).
  - Tokens: min `31`, median `237`, p95 `784`, max `3,480` (`Table of Contents`).
  - Read-only cross-check vs. `754` RC canonical edges: **100.0%** page hit (`754/754`), **93.2%** same-page normalized match (`703/754`); spotted off-by-1 canonical citations on `Paladins` (cited p. 17, actual p. 18 after inline `[]{#p18}`) and `Magic-User Class Details`/`Special Abilities` (cited p. 20, actual p. 19 before `::: {#p20}`).
- **Verification:** CLI `--source-dir` full replay **0 errors**; **64/64 tests passing** (`python3 -m unittest discover -s tooling/tests`).

### Entry 025 — 2026-12-15 — Independently Validated Codex Round-1 Shadowdark Remediation
- **Report:** [reports/SHADOWDARK_REMEDIATION_VALIDATION_FOR_CODEX.md](reports/SHADOWDARK_REMEDIATION_VALIDATION_FOR_CODEX.md)
- **Verified (PASS):**
  - Canonical & registries 100% untouched (`edges_master.csv` `b6d6781a…`, `nodes_master.csv` `8c21e68e…`, `registries/nodes.csv` `9d985e99…`).
  - `tooling/common/shadowdark/assertions.py`: **0** mismatches across all **1,809** Shadowdark rows across Builder, Integrator, and Linker; **0** drift on AD&D 1e (`5,179` rows) and Basic D&D (`754` rows); all **1,393** published Core `assertion_id`s and `edge_passage_links.jsonl` (`0a5f2f74…`) preserved byte-for-byte.
  - `tooling/common/shadowdark/retrieval.py` + `rulesets/shadowdark/cross-book/assertion_evidence.jsonl`: `check` passes (`41` records, `10` shared tiers, full SD+CS1 source replay); all **30** tier lookups pass with Witch isolation and `spell_shapechange` p. 70 conflict preserved; verified only those 5 tables (`24` edges) span >1 book and all 4 entry paths isolate cleanly.
  - `preview_remediation.py` reproduces `reports/SHADOWDARK_REMEDIATION_PREVIEW.json` byte-for-byte; all 11 before/after edits preserve `assertion_id` and drop Invariant 19 from `5 → 0`; all 10 proposed split table IDs are collision-free.
  - Tests reproduced: `tooling/tests` **67/67**, Reviewer regressions **35/35**, Integrator `invariants+vocabulary` **47/47**, Builder focused non-`jsonschema` **135/135**; confirmed Codex's 3 unrelated failures predate this work.
- **Findings before canonical migration:**
  1. **Blocker (`D01` vs. `test_sd_013`):** Clearing `general_rule_id` on the 5 `OVERRIDES` rows satisfies Invariant 19 (`5 → 0`) but directly contradicts `tooling/reviewer/tests/test_remediation_regressions.py:310-320` (`test_sd_013_overrides_have_general_rule_id`), which asserts every `OVERRIDES` row has `general_rule_id == target_id`. Must be reconciled before canonical apply.
  2. **Minor (`rules_retrieval.py:16`):** Imports `shadowdark` without adding `tooling/common` to `sys.path` (relies on `adnd1e_builder/__init__.py` → `duplicates.py` side effect; fails on standalone file load).
  3. **Minor (`retrieval.py:198`):** `lookup_tier()` should assert all `support` records agree on `observed_tier` rather than taking `support[0]["observed_tier"]`.
  4. **Migration note:** Rebuild `assertion_evidence.jsonl` (`retrieval.py build`) and `edge_passage_links.jsonl` atomically with canonical migration; note `test_november6_audit_regressions.py` hardcodes `737` nodes if `table_split_proposal` (+5 nodes) is later approved.

### Entry 026 — 2026-12-15 — Rechecked & Signed Off on Codex Round-1 Follow-Up (`SHADOWDARK_GRAPH_REMEDIATION_PLAN.md`)
- **Verified all 4 findings resolved** (logged in [reports/SHADOWDARK_REMEDIATION_VALIDATION_FOR_CODEX.md](reports/SHADOWDARK_REMEDIATION_VALIDATION_FOR_CODEX.md)):
  - **F1:** `test_sd_013_overrides_resolve_targets_and_basis` updated per Constitution §§5, 7 + Invariants 18–20, verified on in-memory projected rows in `test_shadowdark_remediation.py`, and `batch_4a_taxonomy_migration.py` cleaned up (not run).
  - **F2:** Guarded `_COMMON` `sys.path` insert added to `rules_retrieval.py`, `duplicates.py`, `invariants.py`; isolated `python3 -I -B` standalone import passes.
  - **F3:** `lookup_tier()` now rejects conflicting supporting tiers in both orders (`Conflicting supporting tiers`).
  - **F4:** Staged multi-file release procedure and future `737 → 742` `REPLAY-01`/`EXP-01` note documented in [reports/SHADOWDARK_GRAPH_REMEDIATION_PLAN.md](reports/SHADOWDARK_GRAPH_REMEDIATION_PLAN.md).
- **Rerun results:** `retrieval.py check` OK (`41` records / `10` tiers); `preview_remediation.py` diff empty; canonical & registries untouched; **70/70** `tooling/tests`, **35/35** Reviewer, **47/47** Integrator `invariants+vocabulary` passing. **Signed off for governance / staged canonical migration.**

### Entry 027 — 2026-12-16 — Independent Reviewer Approval of `GUP-MIG-DEC-2026-0111-r01`
- **Role:** Reviewer (`reviewer-1210c262`, scope `shadowdark/sd`). Canonical graph and registries untouched.
- **Verified inputs:** `DEC-2026-0111.yaml` (`42539ace…`), `GUP-MIG-DEC-2026-0111-r01.yaml` (`d89c7d78…`), `.edges.csv` (`aabc20a5…`), `.validation.json` (`a134eeb8…`), full source replay for SD (`733`), CS1 (`162`), CS3 (`140`), independent verification of row `1043` from `004-stats-and-stat-modifiers.md` p. 15 (zero reliance on mismatched historical Stats CSV), byte-identical reconstruction of all 11 projected rows / 24 deltas and `operation_index` (`d2aefce0…`), `0` projected invariant findings, `1,809` unique v1 keys, `1,358` core / `451` optional, `30/30` tier lookups (`10` SD primaries), and `SD-013` passing.
- **Published (staged-validated with `validate_artifact.py`, create-only):**
  - [REV-GUP-MIG-DEC-2026-0111-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0111-r01-r01.yaml) (`sha256:981e7ba08c11cd11765a9a5ed19dd3a7cf656be1fc83dcf578e1790a6505c5a5`)
  - [APPROVED-GUP-MIG-DEC-2026-0111-r01-r01.edges.csv](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0111-r01-r01.edges.csv) (`sha256:aabc20a58dd34d144e93d8e3dabc8c342dd612250af03af24af52656587fc523`)
  - [APPROVED-GUP-MIG-DEC-2026-0111-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0111-r01-r01.yaml) (`sha256:bccc3fde8dac5f5821a7f2ca6f697446015736563d5cf4a8fae88c726fbe75ae`)
- **Queue & Integrator check:** `verify_bundle()` passed **20/20** preconditions (`0` blocking, `0` advisories); `scan_agent_queues.py` transitioned `MIG-DEC-2026-0111` cleanly to `INTEGRATOR-APPROVED` (`0` diagnostics for `0111`, total `LineageErrorCount` unchanged at `37`).

---

### Entry 028 — 2026-12-17 — Passage ingestion and RC pilot

- The Architect added a [structure manifest](schemas/common/document-structure.schema.json), conversion and validation schemas, and the [manual workflow](tooling/common/ingestion/README.md). Ingestor prepares JSONL, Validator reviews it independently and Graph Reviewer retains GUP review. The Analyst can draft a passage selection after sign-off. No graph claim or integration occurred.
- As Ingestor, Codex published [RC revision 1](books/basicdnd/rc/jsonl/candidates/rc-steward-intake/r01/conversion.json) for `basicdnd/rc`, source `rc-steward-intake`. This partial inventory covers 21 completed packets with 352 passages on pages 2–61. The original export and source files are unchanged. All 21 historical source checksums matched after restoring CRLF. Three packets needed the unique registered default source.
- The old export inserted blank lines within 13 grid tables. The new candidate preserves all passage IDs. Only text and estimated tokens changed in 12 records. Pandoc found 48 tables with matching column counts in order. All 13 grids match original source text. Both candidate replay and the standalone Markdown check passed.
- The passage suite passed 90 tests and skipped one superseded review snapshot. Another 111 schema, context and publication checks passed. The graph queue returned the same 37 historical lineage errors. Shadowdark Core and CS1–CS3 reproduced byte for byte. XML testing used the included section/XSD fixtures.
- **Next owner — independent Validator.** Review the inventory, structure, exclusions, tables, source fidelity and passage metadata against the originals. Use the [Validator instructions](tooling/common/ingestion/README.md#validator) and report checksum `sha256:8cb4cfc4320b3ffee8d36c573891b7f3584da0a13fca00205df1d5a21b450778`. No Validator disposition has been issued.

---

### Entry 029 — 2026-12-19 — Verified Shadowdark integration INT-20261216-001

- **Integration confirmed.** The [terminal record](books/shadowdark/sd/artifacts/integrated/INT-20261216-001-APPROVED-GUP-MIG-DEC-2026-0111-r01-r01.json) records consumption of `APPROVED-GUP-MIG-DEC-2026-0111-r01-r01` on December 16 at 12:00:54 UTC per the [integration manifest](rulesets/shadowdark/manifests/INT-20261216-001.json) (`sha256:ccb82702d0fd1ab7136dc4b90c4b885c136412aecc9f36981b38dd5c33279866`). Git places the integration in `c6168eb`, an ancestor of local `main` and the locally tracked `origin/main`. This was a read-only verification of the existing integration.
- **Provenance and changes.** Verified the Decision, Review, both approved components, all seven rollback snapshot checksums and all six release checksums. Current release files match the committed bytes. Comparing the snapshot to the canonical CSV by assertion ID yielded exactly the approved 11 rows and 24 changed fields. All 1,809 assertion IDs survived. The graph JSON edges match the CSV, and the node CSV retains seven columns and 737 nodes.
- **Current graph.** 1,358 core and 451 optional edges. Primary citations comprise 1,397 SD, 142 CS1, 149 CS2 and 121 CS3. All 41 cross-book evidence records resolve to existing assertions and passages. The [Core link report](books/shadowdark/sd/jsonl/edge_link_report.json) covers 1,397 assertions, with 1,392 unique matches, two shared matches and three unresolved. The 222 citation flags remain follow-up work.
- **Validation.** The [original validation report](rulesets/shadowdark/reports/INT-20261216-001.validation.json) and manifest record zero post-batch findings. The terminal record passed its schema check today. The Shadowdark test suite passed 51 tests and skipped one superseded review snapshot. No further integration action is pending for this bundle.

---

### Entry 030 — 2026-12-19 — Independent Validator Review of RC Candidate r01 (`changes_requested`)

- **Role & scope:** AGY (`actor: agy`, session `validator-1210c262`) independently audited `basicdnd/rc` candidate [r01 conversion.json](books/basicdnd/rc/jsonl/candidates/rc-steward-intake/r01/conversion.json) (`sha256:8cb4cfc4320b3ffee8d36c573891b7f3584da0a13fca00205df1d5a21b450778`) produced by Codex against all 21 source Markdown files in `books/basicdnd/rc/packets/completed/` (`PKT-RC-001-005` through `PKT-RC-059-061`, pp. 2–61).
- **Published validation record:** [r01.json](books/basicdnd/rc/jsonl/validations/rc-steward-intake/r01.json) (`sha256:a50686b6ee4686c8176903a3b429c9c2ed08b339f51957350440b458e207289d`), disposition **`changes_requested`**.
- **Check outcomes (6 passed, 2 failed):**
  - Passed: `coverage`, `source_fidelity`, `pages_and_citations`, `optionality`, `tables_and_lists`, `prior_findings` (`ingest.py check` exit 0, `replay_errors: []`, `validate_passages.py` OK 352 passages, all 101 exclusions and 12 grid tables verified intact).
  - Failed: `boundaries` and `identities_and_links` (**8 concrete findings**):
    1. `Prismatic Wall` split from `Prismatic Wall Effects` (`PKT-RC-059-061 B0053..B0063`) and the table misclassified as `unit_type: "spell"`.
    2. Clerical `Learning Spells` (`PKT-RC-032-034 B0084..B0088`) trapped inside `Druidic Spells Lists`.
    3. Chapter 3 `Clerical Spells` (`PKT-RC-032-034 B0078..B0101`) nested under `Introduction to Spellcasting` (producing `reversible-spells-2` collision) and magical `Reversible Spells` (`PKT-RC-043-046 B0031..B0034`) orphaned at chapter root instead of `Magical Spells`.
    4. Floating class Experience/Saving Throws tables merged into or nested beneath unrelated ability/level subsections (`Fighter`, `Dwarf`, `Halfling`, `Druid`, `Thief`).
    5. Floating tables absorbing unrelated trailing prose into table passages (`Thief` `Move Silently`/`Hide in Shadows`/`Pick Pockets`/`Hear Noise`, `Cleric Saving Throws` + `Turning Undead Table`, `Magic-User Saving Throws Table`, `Mystic Special Abilities` + `Unarmed Attack Equivalents`/`Special Abilities` tables, `Abilities and Adjustments Table` `Strength` example; plus mid-section `Dwarf`/`Halfling` Saving Throws tables).
    6. `Understanding the Tables` (`PKT-RC-013-016 B0012..B0017`) misclassified as `unit_type: "table"` despite `has_table: false`.
    7. Missing `parent_passage_id` on `Druid Spells` (`PKT-RC-028-029 B0026..B0028`) and 8 cross-file Chapter 2 class intros (`fighter`..`mystic-optional`).
    8. Raw Markdown italics leaked into `section`/`heading_path`/`context_header` for `"The *Player Character's* Spell Book"` (`PKT-RC-043-046 B0029`).
- **Next owner — Ingestor (Codex):** Resolve the 8 findings in [r01.json](books/basicdnd/rc/jsonl/validations/rc-steward-intake/r01.json) and publish candidate `r02` referencing `r01` as predecessor (do not release `r01` to Analyst/retrieval).

---

### Entry 031 — 2026-12-19 — Rules Cyclopedia intake switches to full XML

The owner will provide the complete Rules Cyclopedia XML. Pause the Markdown r02 handoff in Entry 030. No r02 candidate was published. The [r01 validation](books/basicdnd/rc/jsonl/validations/rc-steward-intake/r01.json) remains `changes_requested`.

Once the XML arrives, the Ingestor will check its schema and source registration, then generate the structure manifest and passage JSONL directly from the full XML, without an intermediate Markdown conversion. Retain the old packets for provenance. Use AGY’s eight findings as regression checks, including the “Learning Spells” boundary on page 33. Hand the resulting candidate to AGY for independent validation.

---

### Entry 032 — 2026-12-19 — Shadowdark Follow-Up Cleanup Proposal for Codex

- **Artifact published:** [SHADOWDARK_CLEANUP_PROPOSAL_FOR_CODEX.md](reports/SHADOWDARK_CLEANUP_PROPOSAL_FOR_CODEX.md) (read-only audit & change specification; zero canonical, source, registry, or tooling files modified).
- **Scope (4 workstreams bundled for Codex review & governed implementation):**
  1. **WS-1 (`SD` source errata + 222 citation repairs):** Root-caused all 3 unresolved `Control Water` edges to a source heading typo (`### CONTROL WEATHER` on `SD p. 57` in `021-spells-charm-person-to-detect-magic.md`) and all 5 source conflicts (`Sending`, `Shapechange`, `Shield of Faith`) to cyclically shifted statblock headers on `SD p. 70` (`026`/`027`) — confirming the canonical graph's class/tier edges are already right. **Owner verified both directly against the printed Shadowdark RPG book on 2026-12-19 (`CONTROL WATER` on p. 57; un-shifted `SENDING`/`SHAPECHANGE`/`SHIELD OF FAITH` statblocks on p. 70).** Specified exact deterministic repairs for all 222 defective `SD` citations (`3` Control Water, `5` p. 70 spells, `6` off-by-one pages, `142` equipment placeholders, `66` spell placeholders), preserving all 1,809 assertion IDs.
  2. **WS-2 (`kind: abil` semantic taxonomy migration):** Complete source-backed classification table for all **38** `kind: abil` nodes (`0` isolated extras in `nodes.csv`): `6` `stat`/`primary_attribute`, `1` `derived_stat`/`modifier` (`abil_stat_modifier`), `6` `feature`/`ancestry_trait`, `24` `feature`/`class_feature`, and `1` `feature`/`special_ability` (`abil_dark_adapted`), preserving legacy `abil_*` IDs plus `TAX-01`–`TAX-09` regression tests.
  3. **WS-3 (`CS1`–`CS3` registry reconciliation):** Advance `cs1`–`cs3` in `rulesets/shadowdark/registries/books.yaml` from `pending_source_review` to `optional_supplement`/`optional_rules` (and confirm `sources.yaml` intake status).
  4. **WS-4 (Generalize `link_edges.py` & link `CS1`–`CS3`):** Dry-run verified **412 / 412 (100.0%, 0 unresolved)** edge-to-passage linkage across `CS1` (`140` unique + `2` shared), `CS2` (`149` unique), and `CS3` (`119` unique + `2` shared).
- **Next owner — Codex (Architect / Steward / Builder):** Review open decisions in [SHADOWDARK_CLEANUP_PROPOSAL_FOR_CODEX.md](reports/SHADOWDARK_CLEANUP_PROPOSAL_FOR_CODEX.md), issue Architect Decision(s), implement WS-3/WS-4/WS-1/WS-2, and hand back canonical GUP(s) to AGY for independent Reviewer sign-off.

---

### Entry 033 — 2026-12-20 — Shadowdark cleanup submitted for independent review

**Next owner is AGY as Validator.** [Review instructions, exact paths and SHA-256 pins](reports/SHADOWDARK_CLEANUP_HANDOFF_FOR_AGY.md) cover both stages. Review [Core r01](books/shadowdark/sd/jsonl/candidates/sd-steward-intake/r01/conversion.json) first. Its SHA-256 is `0b32c3332f314e18c4fbe76682b31d52965b839dca4ebc575c5404de330323f5`. No Validator sign-off, graph approval, canonical update or LadybugDB import occurred.

- **Source and ingestion.** Corrected Control Water on p. 57 and the three rotated spell headers on p. 70 following the owner’s printed-book verification. Regenerated the working export and published the matching 733-passage candidate. Full replay passed across 144 files. Rebuilt 41 shared evidence records with zero tier conflicts.
- **Book authority and retrieval.** Registered CS1–CS3 as optional supplements and marked the four processed sources active. Generated link sets and reports for all 1,809 assertions across 1,162 passages. The current graph has 1,803 single matches, six shared matches, no unresolved locators and 218 flagged citations. Witch and Seer list matches also point to class prose. The importer verifies all four sidecars, preserves node subtype and withholds the selected citation for an unsupported Focus assertion. Only synthetic LadybugDB tests ran.
- **Citations.** [DEC-2026-0112](rulesets/shadowdark/escalations/decisions/DEC-2026-0112.yaml) and [GUP 0112](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0112-r01.yaml) propose 434 page and section edits across 223 rows. The extra row is CSV line 863, still citing CONTROL WEATHER. Five of the original flags cleared after correcting the spell headers but still need specific section names. The projected graph has zero citation defects.
- **Taxonomy.** [DEC-2026-0113](rulesets/shadowdark/escalations/decisions/DEC-2026-0113.yaml) and [GUP 0113](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0113-r01.yaml) propose 38 paired node and registry reclassifications for graph 1.3. [The contract](contracts/SHADOWDARK_TAXONOMY.md) preserves all IDs and distinguishes six stats, one modifier and 31 features. The live graph remains at 1.2.
- **Validation.** Both packages reproduced exactly, including the CSV, operation index and validation reports. The temporary projection passed graph invariants, export parity, degree checks and all 30 shared spell tier lookups. Builder ran 972 tests with 39 skips and zero failures after putting the bundled Pandoc on PATH. The passage and graph suite ran 102 with one skip. Reviewer ran 69 with 20 skips. The focused Integrator run passed 78, common schema and publication checks passed 218, and the importer passed six. Verified the 14 handoff pins against disk. Broader Integrator checks reproduced existing serialization and historical bundle failures on clean `c4c4b23`. Updated the obsolete genesis test to check the actual seven-column Shadowdark export and the blank in-memory roles.
- **Queue.** Both GUPs appear as ready in `REVIEWER-DECISION-MIGRATION`. Ready items increased from 180 to 182. All 102 diagnostic identities and all 37 lineage errors persisted. Some messages reflect newer checksums or contract versions.
- **Separate finding.** CSV line 876 assigns Focus to Sending, whose corrected duration is instant. The proposed Shapechange retarget changes one assertion ID and is outside both Decisions. The link carries a semantic warning pending a separate ruling.

---

### Entry 034 — 2026-12-20 — Independent Validator Sign-Off (`SD r01`) & Graph Reviewer Approval (`DEC-2026-0112`, `DEC-2026-0113`)

- **Stage 1 — Validator (`validator-1210c262`, `shadowdark/sd`):**
  - Independently audited [Core r01 conversion.json](books/shadowdark/sd/jsonl/candidates/sd-steward-intake/r01/conversion.json) (`sha256:0b32c3332f314e18c4fbe76682b31d52965b839dca4ebc575c5404de330323f5`) across all 144 files / 733 passages (`ingest.py check` exit 0, `replay_errors: []`, `validate_passages.py` OK 733 passages, candidate byte-identical to working `passages.jsonl`).
  - Verified against `c4c4b23` that only incoming files `021`, `026`, `027` changed, matching the owner's printed-book checks (`CONTROL WATER` on p. 57 with adjacent pointers `confusion`/`create-undead`; un-shifted `SENDING`/`SHAPECHANGE`/`SHIELD OF FAITH` statblocks on p. 70 with two-space hard breaks; untouched 703 passages across 141 files byte-identical).
  - **Published Validator approval:** [r01.json](books/shadowdark/sd/jsonl/validations/sd-steward-intake/r01.json) (`sha256:780a2de29671636c269a3cbf34971b0b79380aee98b0263f30f1a6ca7944d760`), verified via `ingest.py verify-release`.
- **Stage 2 — Graph Reviewer (`reviewer-1210c262`, `shadowdark/sd`):**
  - Independently verified all 14 handoff SHA-256 pins, reproduced both proposals and joint projection (`shadowdark_cleanup --check` + 63/63 `test_shadowdark*.py` tests passing, 1 skipped), confirmed all 41 cross-book evidence records, Witch/Seer shared matches (lines 211, 1481, 194, 1411), and CSV line 876 (`Focus -> Sending`) untouched with `semantic_warning`.
  - **`GUP-MIG-DEC-2026-0112-r01` (223 rows, 434 fields):** Verified all 18 columns across all 223 rows against baseline `edges_master.csv`, `DEC-2026-0112`, `.edges.csv`, `operation_index`, and corrected `SD r01` passages (`142` equipment placeholders, `69` spell placeholders including `Control Water`, `6` off-by-one pages, `5` p. 70 spells, `1` `CONTROL WEATHER` -> `CONTROL WATER` on line 863; `1,809/1,809` assertion IDs unchanged).
  - **`GUP-MIG-DEC-2026-0113-r01` (38 nodes, `decision_migration_v4`):** Verified all 38 ordered reclassifications against `DEC-2026-0113`, `nodes_master.csv`, `graph.json`, `registries/nodes.csv`, and all 38 source `passage_id`/`page`/`source_sha256` pins (`6` `stat/primary_attribute`, `1` `derived_stat/modifier`, `6` `feature/ancestry_trait`, `24` `feature/class_feature`, `1` `feature/monster_trait`); validated all 737 projected Graph 1.3 nodes against `node-1.3.schema.json` (`0` errors).
  - **Published (staged-validated with `validate_artifact.py`, create-only):**
    - [REV-GUP-MIG-DEC-2026-0112-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0112-r01-r01.yaml) (`sha256:764570f130916ad03eba1f56f45a2698ca212046d803d8e7ea892d9825c19f18`)
    - [APPROVED-GUP-MIG-DEC-2026-0112-r01-r01.edges.csv](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0112-r01-r01.edges.csv) (`sha256:51c70cb6cf75dc57994b18a6b93650f426a72bd6d818aabcdf6707f6745f52a3`)
    - [APPROVED-GUP-MIG-DEC-2026-0112-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0112-r01-r01.yaml) (`sha256:bccb6a9278671e4512175076c030c4ec539e14060f9b120ba9dd0feec6969201`)
    - [REV-GUP-MIG-DEC-2026-0113-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0113-r01-r01.yaml) (`sha256:2cefe839ef3ff0d12a17c652d0537019439b5991de9c2b404556100d785b33d3`)
    - [APPROVED-GUP-MIG-DEC-2026-0113-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0113-r01-r01.yaml) (`sha256:6cd2beb5dbc271f17e43898e92e7b44b82f2ee8fb0b475ceff01cbb1e84a2863`)
  - **Bundle verification & queue scan:** `verify_bundle()` passed **18/18** checks on `0112` (`0` blocking, `0` advisory) and **26/26** checks on `0113` (`0` blocking, `0` advisory); `scan_agent_queues.py` confirmed `ReadyCount: 182`, `DiagnosticCount: 102`, `LineageErrorCount: 37` (0 new diagnostics or lineage errors); Shadowdark cleanup/remediation/edge-link tests (40 passed, 1 skipped) and Reviewer suite (69 passed, 20 skipped) all passed. Canonical graph and node registry remain untouched.
- **Next owner — Integrator:** Hold both approved bundles together for the joint release runner (rehearse twice in isolation, prove rollback, apply both from the pinned baseline in one transaction, rebuild all four link sets/reports and `assertion_evidence.jsonl`). Keep CSV line 876 (`Focus -> Sending`) for separate Architect adjudication and LadybugDB import on hold.

---

### Entry 035 — 2026-12-20 — Integrator applied both Shadowdark approvals

[Integration manifest](rulesets/shadowdark/manifests/INT-20261220-001.json) · [Validation](rulesets/shadowdark/reports/INT-20261220-001.validation.json) · [Diff](rulesets/shadowdark/reports/INT-20261220-001.diff.md) · [Rollback snapshot](build/snapshots/INT-20261220-001/)

- **Authority.** Replayed the approved Core r01, reproduced both GUPs, checked every Reviewer disposition against the Decisions and approved components, and verified all 18 checks for 0112 and 26 checks for 0113. Both bundles were ready on the same baseline.
- **Rehearsals.** The [joint runner](tooling/integrator/src/adnd1e_integrator/release_cleanup.py) produced byte-identical data for all 13 files in two independent workspaces. Each run passed 62 tests with one historical skip. A third run injected a failure after rebuilding evidence. Every input was restored. Backup paths for repeated sidecar names are distinct and recorded in the manifest.
- **Applied.** One transaction published graph 1.3, the node registry, all four link sets and reports, and cross-book evidence. Both bundle consumptions were recorded. The graph retains 1,809 assertion IDs and 737 node IDs. The registry retains 1,040 IDs. Exactly 223 citations changed across 434 fields, and 38 paired node classifications changed. The pre-existing registry gaps for `item_weapon` and `spell_control_water` were preserved.
- **Post-release.** Verified the live release hashes and 13 backup hashes, both consumption records, all four regenerated link sets and reports, 41 supporting records and 30 shared tier lookups. The post-release passage and graph suite ran 102 tests with one skip and zero failures. All 81 focused Integrator tests passed. No new graph invariant findings, unresolved links or citation defects. One semantic warning remains on line 876.
- Manifest SHA-256 `a42e4415abc0c52f7f70dfd30a2e39cddccb1c95f65684ebbd19be5d5da5f0b1`. No LadybugDB import occurred.

---

### Entry 036 — 2026-12-20 — Architect ruling on Focus and Sending

[Integrator escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-20T14.19.00.388Z.yaml) · [DEC-2026-0114](rulesets/shadowdark/escalations/decisions/DEC-2026-0114.yaml) · Decision SHA-256 `f0cab6369908477fe9697b804b3ff01814facf874b50111662908a3d167e233b`

- **Ruling.** SD p. 50 defines Focus as a duration. Page 70 lists Sending as instant and Shapechange as Focus. Replace line 876 with `rule_focus FEEDS_INTO spell_shapechange`, changing only `target_id`, `target_label` and `section`. Both spell nodes remain distinct. Changing the target changes the assertion key under constitution 1.8 section 4.
- **Isolated projection.** All 24 Core Focus spell descriptions match the projected 24 sustained-duration dependencies. The new edge selects the Shapechange passage. No duplicate, citation defect or semantic warning remains in projection. It retires one assertion ID, creates one successor and preserves 1,808 others. The Decision pins both IDs, the full before and after rows and derived degree expectations. Shapechange's existing registry degree is 5 while its canonical degree is 6. Recompute the affected rows from the projected graph, yielding 7 for Shapechange and 3 for Sending.
- **Manual handoff to Builder.** Recheck the pinned integration baseline and Validator release, then add bounded support for the combined identity and citation change and propose one CSV-backed migration under `MIG-DEC-2026-0114`. The existing repoint path would omit the section change. Graph Reviewer approval is required before Integrator application. The live graph retains the original flagged assertion until then.
- **Queue verification.** The scanner marks both prior approvals consumed and DEC-2026-0114 ready for Builder. The same 37 repository-wide lineage errors remain, with no new diagnostic identities.

---

### Entry 037 — 2026-12-20 — Builder Proposal for DEC-2026-0114 (`GUP-MIG-DEC-2026-0114-r01`)

- **Role & scope:** Builder (`builder-1210c262`, `shadowdark/sd`). Verified all 12 pinned inputs in [DEC-2026-0114](rulesets/shadowdark/escalations/decisions/DEC-2026-0114.yaml) (`sha256:f0cab6369908477fe9697b804b3ff01814facf874b50111662908a3d167e233b`), the integrated `INT-20261220-001` baseline, and the approved SD Validator release (`r01.json`, `sha256:780a2de29671636c269a3cbf34971b0b79380aee98b0263f30f1a6ca7944d760`). Canonical graph and node registry remain untouched.
- **Bounded Builder tooling & regression tests added:**
  - [shadowdark_0114.py](tooling/builder/src/adnd1e_builder/shadowdark_0114.py) — fail-closed planner/projector/publisher (`--check` and `--publish`) enforcing full 18-column before-image match, exact 3-field delta (`target_id`, `target_label`, `section`), retired/successor assertion ID binding (`618f8238…` → `2d6a3289…`), zero successor collision, 24/24 Core Focus spell parity (SD p. 50 & p. 70), exact derived degree updates (`spell_sending` `4→3`, `spell_shapechange` canonical `6→7` / registry `5→7`), Graph 1.3 `node-1.3.schema.json` + `subtype` + node-order preservation, 0 invariant findings, SD-013, all 4 rebuilt link sets (`0` semantic warnings / `0` defects / `0` unresolved), 41 cross-book evidence records, and 30 shared tier lookups.
  - [test_shadowdark_0114.py](tooling/tests/test_shadowdark_0114.py) — 6 tests covering full projection, reproduction, before-image drift rejection, extra-field rejection, existing-successor collision rejection, and mismatched assertion-ID pin rejection.
- **Published artifacts (staged-validated against common + shadowdark GUP schemas, create-only):**
  - [GUP-MIG-DEC-2026-0114-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0114-r01.yaml) (`sha256:a60212be7a4fc5f1b5638180ba9bab4e11aa983bd3a04768594ec4000b151482`)
  - [GUP-MIG-DEC-2026-0114-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0114-r01.edges.csv) (`sha256:4a32394d6f143c90ed6425bb6cb6ce5773c456bcbaf99cea4c387ba06f7fc4cd`)
  - [GUP-MIG-DEC-2026-0114-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0114-r01.validation.json) (`sha256:993f05e56205714b3abce133b665747573b1fd2ac4f5d4f885bbe47e4c99b0b1`)
- **Verification:** Full Builder suite passed (`972` tests, `39` skipped, `0` failures); `shadowdark_0114 --check` reproduced all 3 artifacts byte-for-byte; `validate_artifact.py` passed both common & Shadowdark GUP schemas; `test_shadowdark*.py` passed (`69` tests, `1` skipped, `0` failures).
- **Next owner — Graph Reviewer (Codex):** Independently verify all 3 changed fields (`target_id`, `target_label`, `section`), both assertion IDs (`618f8238…` → `2d6a3289…`), and derived degree deltas on `GUP-MIG-DEC-2026-0114-r01` before packaging an Approved bundle for Integrator rehearsal.

---

### Entry 038 — 2026-12-20 — Graph Reviewer approved AGY’s Focus replacement

**Approved as submitted.** [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0114-r01-r01.yaml) · [Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0114-r01-r01.yaml) · [Replacement CSV](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0114-r01-r01.edges.csv)

- **Independent checks.** Replayed the signed SD release, checked SD pp. 50 and 70, reproduced the three Builder artifacts and compared all 18 fields against [DEC-2026-0114](rulesets/shadowdark/escalations/decisions/DEC-2026-0114.yaml). Recomputed both assertion IDs and the operation index. The sole replacement changes `target_id`, `target_label` and `section` together. The CSV is byte-identical to the Builder row.
- **Isolated application.** The Integrator compare-and-swap produced 1,808 unchanged assertions, one retirement and one successor. Verified recomputed degrees, all 24 Core Focus targets and source passages, five overrides, 41 supporting records and 30 shared tier queries. Rebuilt links across four books with zero unresolved citations, defects or semantic warnings in projection.
- **Regression findings resolved.** Two Reviewer tests assumed graph 1.2. Updated the schema assertion and replaced a page 70 self-comparison with an isolated source conversion, node rebuild and link replay. The migration tests previously failed after applying the correction because they loaded the new graph as the old baseline. They now use the checksummed rollback snapshot for historical replay and check the current assertion separately. No Builder proposal or Builder code changed.
- **Tests.** The live shared suite ran 109 tests with one skip. The isolated replacement ran 70 Shadowdark tests with one skip. Both live and projected Reviewer runs completed 69 tests with 20 skips. Zero failures in the final runs.
- **Manual handoff to Integrator.** Approved manifest SHA-256 `33fcf09d6aef7d7a3ccc21eea6a7a6f2331e50891cdd5c0068b59c96d37427fe`. The published bundle passed 18/18 preconditions, with no advisories. The queue shows one ready Integrator job for this migration and the same 37 pre-existing lineage errors. Recheck all pins, explicitly bind both IDs, preserve unrelated registry rows and retain the pre-change snapshot. Rehearse twice and prove rollback before transactional application and regeneration of all dependent evidence. The live graph still carries the flagged Sending assertion.

---

### Entry 039 — 2026-12-20 — Integrator applied DEC-2026-0114

[Manifest](rulesets/shadowdark/manifests/INT-20261220-002.json) · [Validation](rulesets/shadowdark/reports/INT-20261220-002.validation.json) · [Diff](rulesets/shadowdark/reports/INT-20261220-002.diff.md) · [Rollback snapshot](build/snapshots/INT-20261220-002/)

- **Scope.** Reproduced AGY’s GUP, verified the signed Core release and passed 18/18 preconditions for the [approved replacement](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0114-r01-r01.yaml). Extended the Integrator to record both assertion IDs and restrict registry refresh to the two affected spells.
- **Safety.** The input guard stopped an initial run after an edit to the registry report wording. Two fresh isolated rehearsals matched across all 13 data files. An injected failure after rebuilding evidence and links restored every tracked input. Published the verified result transactionally and verified all live and backup checksums.
- **Result.** Row 876 now links Focus to Shapechange on SD p. 70. Only `target_id`, `target_label` and `section` changed. The graph retains 1,809 unique assertions (1,808 unchanged and one successor), 737 nodes and 1,040 registry IDs. Sending and Shapechange degrees changed to 3 and 7. The two existing registry gaps remain.
- **Verification.** All 24 Core Focus links match the source. Replayed all four link sets and reports with zero unresolved links, citation defects or semantic warnings. No graph invariant findings. SD-013, 41 supporting records and 30 tier lookups passed. The shared suite ran 109 tests (one skip), Reviewer ran 69 (20 skips) and all 81 focused Integrator tests passed. The queue records consumption of the approval. The same 37 repository lineage errors remain.
- **Manual handoff.** Manifest SHA-256 `35093a05c8e48fc39aa4a3e8600b22e78d75eee524ff578b9c4c0325289efbb4`. Analyst may use this baseline when the owner authorizes another Shadowdark packet. No new packet started. LadybugDB import remains on hold.

### Entry 040 — 2026-12-20 — LadybugDB importer ready for local Shadowdark testing

- Updated the [importer](local-rag/build_database.py) and [usage guide](local-rag/README.md). Preflight checks the latest integration manifest, all 13 release files and the approved Core passage export. It replays links and reports for all four books without opening a database.
- Preflight on `INT-20261220-002` found 737 entities, 1,809 assertions, 1,162 passages and 41 evidence records. There are 1,803 selected citations and six assertions with shared candidates. No citation defects or semantic warnings.
- Six importer tests and the LadybugDB 0.24.0 smoke test passed. A temporary synthetic graph matching the entity, assertion and passage counts passed write, reopen and full parity checks.
- The owner retains the import decision. No repository content was loaded into LadybugDB. Importer SHA-256 `62705d12858cb0b079259304d9581fc230ad1308b1c04bf68f3bd68ff4dd6512`.

### Entry 041 — 2026-12-20 — Imported and verified Shadowdark in LadybugDB

- The owner authorized all three commands. Preflight, build and independent read-only verification passed for `INT-20261220-002`. All projected properties and relationships matched across four books, 737 entities, 1,809 assertions and 1,162 passages. No citation defects or semantic warnings.
- A read-only Cypher query returned 24 distinct Core sustained-duration Focus spells. All 24 selected passages specify Focus. Shapechange resolved to SD p. 70 and Sending was absent.
- Local Git-ignored database `local-rag/databases/shadowdark.lbug` has SHA-256 `dafcca2b8c416bb3d68d7cfcde7663fc0bee24a0ec777d62cc09682062e2f2b3`.

### Entry 042 — 2026-12-20 — Shadowdark Core retrieval benchmark

- [Report](reports/SHADOWDARK_RETRIEVAL_BENCHMARK.md) · [Results](reports/shadowdark_retrieval_benchmark.json) · [Runner](local-rag/benchmark.py)
- Ran 100 measured rounds per backend in separate processes. Median retrieval for seven fixed questions took 12.145 ms in LadybugDB, 71.720 ms scanning Markdown files and 5.176 ms with cached Markdown. All methods returned identical targeted excerpts and references. Two isolated readers agreed on all seven answers.
- Targeted context used 1,107 tokens versus 4,674 for matched sections. The Giants answer came from family passage relationships. All seven giant types have multiple melee attacks. Database checksum unchanged.

### Entry 043 — 2026-12-20 — Luck Token impact benchmark and passage audit

- [Report](reports/SHADOWDARK_LUCK_BENCHMARK.md) · [Results](reports/shadowdark_luck_benchmark.json). All 1,162 stored passage records matched the four JSONL exports field for field. The database and canonical data were read-only.
- Added the eighth question and ran 100 rounds. Direct traversal found 10 of 12 relevant Core passages in 0.829 ms. The combined lookup recovered both Bless effects in 4.594 ms total. Three isolated answer checks confirmed the omission in the direct-only answer. Transfers are covered in prose. Supplement effects are documented separately.

### Entry 044 — 2026-12-20 — Architect adopted mandatory mechanical dependency coverage

- [Decision DEC-2026-0115](rulesets/shadowdark/escalations/decisions/DEC-2026-0115.yaml) · [Constitution 1.9](rulesets/shadowdark/governance/constitution.md) · [Exact amendment](reports/SHADOWDARK_DEC_0115.diff). Owner-directed, cross-packet Shadowdark change. New GURs and GUPs require scoped coverage. Omitted dependencies block approval. Preserve historical artifacts for revalidation.
- Screened all 737 nodes and 1,162 passages. Eight targeted patterns flagged 240 pairs across 185 passages. These are candidates. [Focus follow-up](reports/shadowdark_focus_candidates.csv) identifies 22 missing paths and two shared identities needing secondary evidence review.

### Entry 045 — 2026-12-20 — Builder proposed Luck Token remediation

- [Review handoff](reports/SHADOWDARK_DEPENDENCY_REMEDIATION.md) · [GUP](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0115-r01.yaml) · [CSV](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0115-r01.edges.csv) · [Validation](build/reports/GUP-MIG-DEC-2026-0115-r01.validation.json).
- The proposed 16 additions preserve 1,809 assertions and project 1,825 assertions, 744 graph nodes and 1,045 registry entries. Reproduced all three components and rebuilt all four link sets in isolation. Temporary LadybugDB traversal reached all 20 known substantive token passages. Canonical files and the live local database remain unchanged.
- Builder ran 972 tests with 39 skips, shared tooling ran 112 with one skip, and Reviewer ran 69 with 20 skips. Zero failures. The same 37 queue lineage errors remain. One new informational notice records the amendment after the historical DEC-2026-0105 review.
- **Next owner — AGY as Graph Reviewer.** Verify the pinned INT-20261220-002 baseline, sources, proposed registrations, activations, retained paths and effect-level coverage independently. Manifest SHA-256 `455fd74c6318df8811c1c01f1f71f05b57031083d7361941ca1ffbd4f63c06e1`. Queue confirmed ready for review.

---

### Entry 046 — 2026-12-20 — Independent Verification of `INT-20261220-002` & Graph Reviewer Approval of `DEC-2026-0115`

- **Part 1 — Independent verification of `INT-20261220-002`:**
  - Verified [INT-20261220-002.json](rulesets/shadowdark/manifests/INT-20261220-002.json) (`sha256:35093a05c8e48fc39aa4a3e8600b22e78d75eee524ff578b9c4c0325289efbb4`, valid against `integration-record.schema.json`), its terminal consumption record, all **13/13** live release checksums, and all **13/13** rollback snapshot checksums in `build/snapshots/INT-20261220-002/`.
  - Confirmed exact before/after diff: only row 876 changed (`spell_sending`/`Sending`/`SENDING` → `spell_shapechange`/`Shapechange`/`SHAPECHANGE`, retiring `618f8238…` and creating `2d6a3289…`), only `spell_sending` (`4→3`) and `spell_shapechange` (`6→7` canonical, `5→7` registry) changed across 737 nodes / 1,040 registry rows, zero post-batch findings, and all four live link reports (`SD`, `CS1`, `CS2`, `CS3`) show **0** unresolved links, **0** citation defects, **0** source conflicts, and **0** semantic warnings.
- **Part 2 — Independent Graph Reviewer approval of `GUP-MIG-DEC-2026-0115-r01` (`reviewer-1210c262`, `shadowdark/sd`, Constitution 1.9):**
  - Independently scanned all 1,162 passages across `SD`, `CS1`, `CS2`, `CS3` for `luck` (25 mentions: 5 confirmed non-operative excluded; 20 operative passages = 12 `SD`, 3 `CS1`, 0 `CS2`, 5 `CS3`).
  - Verified all 16 proposed CSV rows field-by-field against verbatim passage text and raw incoming Markdown `{#pN}` page markers (including Seer `Destined` & `Omen` on `CS3 p. 12` before `{#p13}`), polarity, grain, optionality, voluntary-transfer vs creation separation, and general-reroll vs retained Check coexistence.
  - Verified all 29 `mechanical_coverage` entries (`13` represented == existing canonical `rule_luck_token` assertions; `16` proposed == new CSV rows; `0` blocked), 5 proposed `rule_*` registrations (zero collisions), and 2 registered activations (`monster_angel_seraph`, `monster_oracle` at baseline `degree: 0`).
  - Reproduced `GUP-MIG-DEC-2026-0115-r01` (`sha256:455fd74c…`), passed common + Shadowdark GUP schemas, `test_shadowdark_0115.py` (3/3), `local-rag/check_luck_projection.py` (all 20 passages reached in one hop), and Reviewer test suite (69 ran, 20 skipped, 0 failures).
  - **Published (staged-validated with `validate_artifact.py`, create-only):**
    - [REV-GUP-MIG-DEC-2026-0115-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0115-r01-r01.yaml) (`sha256:e160abe94f51c025277a9214e491c569de9527e79457b4a766fd51ea48a74269`)
    - [APPROVED-GUP-MIG-DEC-2026-0115-r01-r01.edges.csv](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0115-r01-r01.edges.csv) (`sha256:9518cd19ad716469b934b4d82ab74ffec623a8607e80fb812e06ed93edb5b39f`)
    - [APPROVED-GUP-MIG-DEC-2026-0115-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0115-r01-r01.yaml) (`sha256:935755cc0a6e4fb6766e0f836954b13ec81e82f98aae12e9580a02f37810726a`)
  - **Bundle verification:** `verify_bundle()` passed **18/18** preconditions (`0` blocking, `0` advisory). Canonical graph, node registry, and local LadybugDB database remain untouched.
- **Next owner — Integrator (Codex):** Verify all pins against `INT-20261220-002`, support the 16 additions + 5 approved registrations + 2 activations preserving Graph 1.3 `subtype` and registry formats, rehearse twice, prove rollback, apply transactionally, and rebuild all four link sets/reports and `assertion_evidence.jsonl`.

### Entry 047 — 2026-12-20 — Integrator published the Luck Token migration

- [Manifest](rulesets/shadowdark/manifests/INT-20261220-003.json) `sha256:a68ccc04c2d17250db3a0a7441eed54fcc816f932d330194bb5e69dbb29de0ef` · [Diff](rulesets/shadowdark/reports/INT-20261220-003.diff.md) · [Validation](rulesets/shadowdark/reports/INT-20261220-003.validation.json) · [Rollback snapshot](build/snapshots/INT-20261220-003/).
- Verified AGY’s approval from Entry 046 against `INT-20261220-002`. All 18 preconditions passed. The initial rehearsal stopped before publication because Core’s signed intake pins Constitution 1.8. Replayed it in isolation using the checksum-verified historical ruleset manifest and checked the live Core passage bytes against the signed release. Governance stays at 1.9.
- Two isolated rehearsals produced identical checksums for all 13 data files. An injected failure after rebuilding restored every input. Applied transactionally and verified all live and backup hashes. Rebuilt assertion evidence and all four link sets and reports, then reproduced the links and reports byte for byte.
- Preserved all 1,809 assertions and IDs. Added 16 assertions, registered five rules and activated the existing Seraph and Oracle entries. Graph 1.3 now has 1,825 assertions, 744 nodes and 1,045 registry entries. No citation defects or semantic warnings. Verified 24 Core Focus links, 41 evidence records, 30 tier lookups and SD-013.
- Built and verified `local-rag/databases/shadowdark-INT-20261220-003.lbug` with all 1,162 passages. Direct traversal reached the same 20 substantive Luck Token passages as text search across 29 effects (SD 12, CS1 3, CS2 0, CS3 5). The default `shadowdark.lbug` retains the prior benchmark baseline.
- Tests across Integrator, shared tooling and Reviewer suites yielded 239 passes, 22 skips and zero failures.
- The queue marks the approval as `INTEGRATOR-CONSUMED`. All 103 diagnostics match the pre-integration scan exactly, including the 37 existing lineage errors (exit 2).

### Entry 048 — 2026-12-20 — Analyst Supplement Focus Audit & Escalation (`INT-20261220-003`)

- **Role & scope:** Analyst (`analyst-1210c262`, `shadowdark/sd`, Constitution `1.9`), owner-authorized supplement Focus dependency scope (`CS1` & `CS3`) against [INT-20261220-003](rulesets/shadowdark/manifests/INT-20261220-003.json) (`sha256:a68ccc04c2d17250db3a0a7441eed54fcc816f932d330194bb5e69dbb29de0ef`).
- **Why escalated to Architect:** All 164 legacy incoming packets are already claimed and integrated, `DEC-2026-0115` authorized only Luck Token, and the Focus scope spans multiple previously integrated packets (`PKT-CS1-021-038-diabolical-mishaps-and-witch-spells`, `PKT-CS3-029-036-magic-and-seer-spells`, `PKT-CS3-043-048-monsters`) plus secondary cross-book evidence in `assertion_evidence.jsonl`.
- **Bidirectional Focus audit across all 1,162 passages (`SD`, `CS1`, `CS2`, `CS3`) & raw incoming Markdown:**
  - Verified all 24 rows of [shadowdark_focus_candidates.csv](reports/shadowdark_focus_candidates.csv) (`sha256:bd242676…`): **22** missing `sustained duration` edges (**15 `CS1`** Witch spells, **7 `CS3`** Seer spells; `CS2` has **0** Focus passages) and **2** shared Core/`CS1` spells (**`Scrying`** p. 35 → Core `L875` `909ffe3a…`, **`Shapechange`** p. 36 → Core `L876` `2d6a3289…`) needing secondary cross-book evidence without duplicating Core assertion keys. All 24 spell IDs are already registered and active in `INT-20261220-003`.
  - **2 additional operative supplement Focus findings (Constitution 1.9 §§1.1–1.2):**
    1. `CS1 p. 33` **`spell_nightmare`**: *"If you successfully focus on this spell for 3 rounds in a row, the creature dies of fright."* Proposed second edge `rule_focus -[GATES]-> spell_nightmare` (`aspect: lethal fright`, `condition: when focus is sustained without interruption`, `enables/derived`, `optional`), mirroring Core `L881` `Pillar of Salt`.
    2. `CS3 p. 46` **`monster_oracle`** (already active at `degree: 2` in `INT-20261220-003`): `Berserk (WIS Spell). DC 13. Focus.` Proposed edge `rule_focus -[FEEDS_INTO]-> monster_oracle` (`aspect: sustained duration`, `condition: Berserk spell`, `neutral/derived`, `optional`), achieving **25/25 (100%)** one-hop supplement Focus passage coverage.
  - **Deferred Core (`SD`) non-spell Focus items (out of supplement scope):** `SD p. 313` `item_robe_of_the_druid` (6 existing edges, none to `rule_focus`) and 6 Core monster Focus abilities (`Apprentice`, `Archmage`, `Mage`, `Naga`, `Priest`, `Viperian Wizard`).
- **Published & verified:** [ESC-2026-12-21T01.18.24.116Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-21T01.18.24.116Z.yaml) (`sha256:95feabee414574053c221aae865c15aaeaeca20df70727106bc4f3693bd25238`), staged-validated against `schemas/common/artifact-envelope.schema.json` and published create-only. `scan_agent_queues.py --json` confirmed `ARCHITECT-ESC` `ready` (`Architect Ready: 1`), `0` diagnostics on the escalation, and unchanged repo baseline (`103` diagnostics, `37` pre-existing lineage errors). Canonical graph and node registry untouched.
- **Next owner — Architect (Codex):** Review [ESC-2026-12-21T01.18.24.116Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-21T01.18.24.116Z.yaml) and issue Decision authority (`DEC-2026-0116`) for the bounded additive supplement Focus migration against `INT-20261220-003`, confirming Option B (24 edges vs 22), secondary `FEEDS_INTO` evidence handling in `assertion_evidence.jsonl` for `Scrying`/`Shapechange`, and `INT-20261220-003`-pinned `CS1`/`CS3` source sufficiency.

### Entry 049 — 2026-12-20 — Architect decided supplement Focus scope

- [DEC-2026-0116](rulesets/shadowdark/escalations/decisions/DEC-2026-0116.yaml) `sha256:e4402c19fa62e9c70a5c1be243618755523da5ecadb431ce77f9f792d984a246` resolves the [Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-21T01.18.24.116Z.yaml). The original escalation bytes are unchanged. Analyst has no new packet to claim during this migration.
- Authorized 25 optional additions against `INT-20261220-003`. The 22 new spell durations, Nightmare’s lethal effect and Oracle’s Berserk account for the proposed 24. CS1 p. 34 also makes a repeatable Pin Doll action conditional on maintaining Focus during the caster’s turn. Both Nightmare and Pin Doll need distinct effect checks even when a duration edge already retrieves the passage.
- Keep the Core Scrying and Shapechange assertion IDs. Require one SD primary and one CS1 secondary description for each in the evidence sidecar. Project 1,850 assertions, 744 nodes, 1,045 registry rows and 45 evidence records including 41 existing tier supports. The canonical graph and live sidecars remain unchanged.
- Replayed the supplements against incoming packets and checked all 25 Focus passages, the shared identities, existing tier evidence, 13 integrated data hashes and the separately pinned source exports. This authorization applies only to these historical lineages. Both YAML artifacts passed staged schema validation.
- Queue confirmed `BUILDER-DECISION-MIGRATION` ready and no diagnostics on the Decision. Repository totals remain 103 diagnostics including 37 existing lineage errors.

### Entry 050 — 2026-12-20 — Common mechanical coverage controls

- [DEC-2026-0117](rulesets/shadowdark/escalations/decisions/DEC-2026-0117.yaml) `sha256:5af017f6462d16c7a690dbc3e14fc9fafadc1f9d870d680cf7f8acff1991f561` adopted [Mechanical Coverage 1.0](contracts/MECHANICAL_COVERAGE.md) for new packets and newly authorized migrations across rulesets. [Exact changes](reports/MECHANICAL_COVERAGE_DEC_0117.diff). No existing release, graph or active Focus assignment changed.
- [Common audit CLI](tooling/common/mechanical_audit.py) supports source-only extraction, per-ruleset names and aliases, line-level screening, inventory reconciliation and removal tests. The check is a mandatory manual release step. The queue scanner does not run it. New rulesets need compatible citation links before they can pass. Each reader must seal their inventory independently. The tool checks declared actors and file hashes. Human review verifies independence and semantics.
- [Shadowdark pilot](reports/shadowdark_mechanical_audit_INT-20261220-003.json) screened 1,162 passages with 11,387 nonblank lines and 1,825 assertions. 5,710 lines matched at least one cue or name. Fifty passages had no lexical hits. No structural link failures. The pilot remains **unreviewed**. Candidate counts do not measure missing effects. For example, the Carousing Outcome Table is reachable through its table node. The p. 117 economic guidance and p. 295 item flaw still need separate assessment.
- Shared suite ran 128 tests with 126 passes and two skips. A temporary synthetic CLI exercise verified the Epic Stakes removal path and rejected inventory drift. Neither inventory was retained or used as review evidence. Both governance artifacts passed schema validation.
- All 103 queue diagnostics matched the prior scan, including 37 existing lineage errors. Builder retains DEC-2026-0116. The pilot will need independent inventories and reconciliation in a later authorized scope.

### Entry 051 — 2026-12-20 — Builder published supplement Focus migration (`DEC-2026-0116`)

- **Role & scope:** Builder (`builder-1210c262`, `shadowdark/sd`, Constitution `1.9`), implementing [DEC-2026-0116](rulesets/shadowdark/escalations/decisions/DEC-2026-0116.yaml) (`sha256:e4402c19…`) against [INT-20261220-003](rulesets/shadowdark/manifests/INT-20261220-003.json) (`sha256:a68ccc04…`). Reverified all 19 Decision evidence pins, all 13 `INT-20261220-003` data hashes, and full replay of all 4 passage exports from registered incoming packets.
- **Tooling & tests updated/added:**
  - Extended [retrieval.py](tooling/common/shadowdark/retrieval.py) to emit deterministic 45-record cross-book evidence when `include_shared_duration=True` or post-`DEC-2026-0116` integrated manifest context is active (preserving 41-record historical baseline replay on `INT-20261220-003` and earlier), isolate `CLASSIFIED_AS` tier lookup from `FEEDS_INTO` duration support (`lookup_duration`), and provide fail-closed `scoped_node_evidence` (selected citations + book-filtered evidence before `(assertion_id, passage_id)` deduplication, rejecting corrupt `source_sha256`, swapped spell targets, list entries, and absent secondary records).
  - Updated [test_shadowdark_remediation.py](tooling/tests/test_shadowdark_remediation.py) for `edge_type`-isolated tier assertions across 41- and 45-record snapshots.
  - Added deterministic Builder [shadowdark_0116.py](tooling/builder/src/adnd1e_builder/shadowdark_0116.py) and regression suite [test_shadowdark_0116.py](tooling/tests/test_shadowdark_0116.py).
- **Published create-only & reproduced byte-for-byte (staged-validated against common + Shadowdark GUP schemas):**
  - [GUP-MIG-DEC-2026-0116-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0116-r01.yaml) (`sha256:a947d7749caff726532db04d01fcb3fee123e0ecd3bc1374be7cca174fbdb948`)
  - [GUP-MIG-DEC-2026-0116-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0116-r01.edges.csv) (`sha256:f1f5151e639f1d0c63f40364506225dd17eaeb1001464d1ae9e0da65f45ac309`)
  - [GUP-MIG-DEC-2026-0116-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0116-r01.validation.json) (`sha256:9cbc5f7fba59e7ffa6b2aea6765b49134281dc40c6dace8c77ac3ec5637c04e7`)
- **Projected results & verification:**
  - **25** optional `rule_focus` additions (`17 CS1`, `8 CS3`: 15 CS1 + 7 CS3 spell durations, `Nightmare` `GATES` `lethal fright`, `Pin Doll` `GATES` `repeatable pin action`, `Oracle` `FEEDS_INTO` `Berserk spell`), **0** node registrations/activations, **29** `mechanical_coverage` entries (25 proposed + 4 represented for shared `Scrying`/`Shapechange` SD primary + CS1 secondary).
  - Preserves all 1,825 assertions/IDs; projects **1,850** assertions, **744** nodes, **1,045** registry rows, exact degrees (`rule_focus=56`, `spell_nightmare=4`, `spell_pin_doll=4`, 20 spells + `monster_oracle=3`; only 24 endpoints touched; `Scrying`/`Shapechange` untouched), **46** spell duration assertions / **48** book descriptions, **45** projected evidence records (`41` tier + `4` duration; 30/30 tier lookups pass), direct Focus traversal without text fallback matching source (`CS1=17`, `CS3=8`, `CS2=0`, union `25`; `SD`=1 and `SD+CS1`=2 per shared spell), `SD-013`, 0 invariants/citation defects/semantic warnings, and fail-closed gate-omission checks.
  - **Tests:** Builder `972` passed (`39` skipped), shared `tooling/tests` `128` passed (`2` skipped), Reviewer `69` passed (`20` skipped), `local-rag` importer `6/6` passed — **0 failures**. Live `retrieval.py check` confirms live 41-record sidecar and canonical files remain untouched.
  - **Queue:** `scan_agent_queues.py --json` confirmed `REVIEWER-DECISION-MIGRATION` `ready` for `GUP-MIG-DEC-2026-0116-r01` with `0` diagnostics on `0116` and unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors).
- **Next owner — Graph Reviewer (Codex):** Independently audit CS1/CS3 Focus sources in both directions, the 22 spell durations, Nightmare & Pin Doll separate gates, Oracle Berserk scope, projected 45-record shared evidence, and removal impact against `INT-20261220-003` before issuing a Review and Approved bundle.

### Entry 052 — 2026-12-20 — Graph Reviewer approved supplement Focus migration

- Independently reviewed all 25 optional additions in `GUP-MIG-DEC-2026-0116-r01` under DEC-2026-0116 against INT-20261220-003. Approved as submitted. DEC-2026-0117 preserves this in-flight scope.
- Replayed the four passage exports. Derived pages with Pandoc and compared source effects, endpoints, labels, optionality, field values, assertion identities and all 29 coverage entries. Removing Focus affects 22 new spell durations, two shared spell durations, Nightmare’s lethal outcome, Pin Doll’s repeatable action and Oracle’s Berserk duration. Fate and Mjolnir are unaffected by this change.
- Independently recomputed the 24 degree changes, projected 1,850 unique assertions and rebuilt links and shared evidence in isolation. Verified all 15 nonempty book combinations, including 17 CS1, zero CS2 and eight CS3 passages. The 45 projected records retain 41 tier supports and add four duration supports without duplicate assertion keys. Missing support blocked verification. No changes to canonical data, registry, live links, evidence or database.
- Reviewer suite, page-marker tests and Focus tests ran 146 cases with 125 passes, 21 skips and zero failures. All three Builder components reproduced byte for byte. Both staged YAML files passed schema validation. Both staged and published bundles passed 20/20 Integrator checks.
- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0116-r01-r01.yaml) `sha256:fabbc51ed9fb063ac40c1fa22773b330cf0851c31c9c3f18da9a8c679a36e988`
- [Approved CSV](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0116-r01-r01.edges.csv) `sha256:f1f5151e639f1d0c63f40364506225dd17eaeb1001464d1ae9e0da65f45ac309`
- [Approved manifest](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0116-r01-r01.yaml) `sha256:6fe40299606fd28059bf2d1678a09f8e2e50eaa2ad01eb864f6929448a45abc0`
- Queue confirmed INTEGRATOR-APPROVED ready. All 103 diagnostics including 37 historical lineage errors matched the pre-review scan.

### Entry 053 — 2026-12-20 — Integrator published supplement Focus migration (`INT-20261220-004`)

- **Published records:**
  - [Manifest](rulesets/shadowdark/manifests/INT-20261220-004.json) `sha256:16e4ede5f3ad01c1d8d104d22af2fafaec81ccb8fa10f7aceb86af350623f67a`
  - [Validation](rulesets/shadowdark/reports/INT-20261220-004.validation.json) `sha256:d5078234ce9248bd7e4776c9a22c62adbbb47f0d19ea853f9d48ff08e4e5bd07`
  - [Diff](rulesets/shadowdark/reports/INT-20261220-004.diff.md) `sha256:c3d91b75bfaedeb18d7281ad492617787471eca5b3bac8b7637ccffd9b405a29`
  - [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261220-004-APPROVED-GUP-MIG-DEC-2026-0116-r01-r01.json) `sha256:dd45a5ebcbae1ef8309dcdd61a7a9d1286587dd8cc2b52891c21d0b74376d874`
  - [Rollback snapshot](build/snapshots/INT-20261220-004/) (13/13 backups verified against `INT-20261220-003`)
- **Integration tooling & tests:** Added [release_focus_0116.py](tooling/integrator/src/adnd1e_integrator/release_focus_0116.py), wired `--focus-0116` into [release_cleanup.py](tooling/integrator/src/adnd1e_integrator/release_cleanup.py) and [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py), added `ReleasedFocusCoverage` to [test_shadowdark_0116.py](tooling/tests/test_shadowdark_0116.py), and updated post-integration count assertions in [test_shadowdark_0115.py](tooling/tests/test_shadowdark_0115.py) and [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py).
- **Rehearsal, rollback & transactional commit:** Verified all 20 preconditions on [APPROVED-GUP-MIG-DEC-2026-0116-r01-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0116-r01-r01.yaml) against `INT-20261220-003` (including isolated historical Core Validator replay). Two isolated rehearsals produced byte-identical checksums across all 13 data files (`edges_master.csv`, `nodes_master.csv`, `graph.json`, `nodes.csv`, `assertion_evidence.jsonl`, and all 4 books' link sets/reports). An injected post-rebuild failure restored every input cleanly. Committed transactionally using explicit `--include-shared-duration` before manifest publication and verified automatic manifest-based selection (`retrieval.py check`: `OK: 45 evidence records for 12 shared assertions`) immediately after publication.
- **Live post-integration state verified:**
  - Preserved all 1,825 assertions/IDs and added 25 optional `rule_focus` assertions (`17 CS1`, `8 CS3`) → Graph 1.3 now has **1,850** assertions, **744** nodes, **1,045** registry rows (only the 24 touched endpoints refreshed: `rule_focus=56`, `spell_nightmare=4`, `spell_pin_doll=4`, 20 spells + `monster_oracle=3`; `Scrying`/`Shapechange` and existing registry gaps preserved).
  - Rebuilt all 4 link sets (`SD=1,402`, `CS1=162`, `CS2=149`, `CS3=137`) and `assertion_evidence.jsonl` (**45** records: `41` tier + `4` Focus duration supports, `sha256:cc4ff5c7…`). Verified all 13/13 live release hashes, 13/13 rollback snapshot hashes, all 30 tier lookups, 6 shared duration lookups, all 15 nonempty book-scope direct Focus traversals (`CS1=17`, `CS2=0`, `CS3=8`, union `25`; `SD`=1 and `SD+CS1`=2 per shared spell; `46` distinct spell durations / `48` descriptions; distinct gates on `Nightmare` and `Pin Doll`), `SD-013`, and zero citation defects or semantic warnings.
  - `local-rag/build_database.py preflight` passed on `INT-20261220-004` (`744` entities, `1,850` assertions, `1,162` passages, `45` evidence records, `1,844` selected citations, `0` defects/warnings; existing local `.lbug` databases left untouched).
  - **Tests:** Shared `tooling/tests` `122` passed (`3` skipped), Reviewer `69` passed (`20` skipped), `local-rag` importer `6/6` passed, Shadowdark round-trip + Integrator unit suites passed — **0** Shadowdark failures (3 pre-existing Linux LF vs Windows CRLF `adnd1e` round-trip failures unchanged).
  - **Queue:** `scan_agent_queues.py --json` confirmed `APPROVED-GUP-MIG-DEC-2026-0116-r01-r01` is `INTEGRATOR-CONSUMED`, `0` diagnostics on `0116`/`INT-20261220-004`, and unchanged repo baseline (`103` diagnostics, `37` pre-existing lineage errors, exit 2).
- **Next owner — Analyst:** Relay is clear against [INT-20261220-004.json](rulesets/shadowdark/manifests/INT-20261220-004.json) (`sha256:16e4ede5…`). Analyst may select the next owner-authorized Shadowdark scope (subject to Mechanical Coverage 1.0 under `DEC-2026-0117`).

### Entry 054 — 2026-12-20 — Analyst Core (`SD`) Focus Audit, Mechanical Coverage 1.0 Inventory & Escalation (`INT-20261220-004`)

- **Role & scope:** Analyst (`analyst-1210c262`, `shadowdark/sd`, Constitution `1.9` + Mechanical Coverage `1.0` under `DEC-2026-0117`), auditing all Core (`SD`) Focus dependencies against [INT-20261220-004](rulesets/shadowdark/manifests/INT-20261220-004.json) (`sha256:16e4ede5…`).
- **Full Core (`SD`) Focus line-by-line audit (34 `SD` passages mentioning `focus` + alt wording check):**
  - **7** operative Core monster Focus spells across **6** already-registered `degree: 0` monsters in `nodes.csv` (registered activations, 0 new node registrations): `Apprentice` (p. 196 Beguile), `Archmage` (p. 197 Enervate), **`Mage` (p. 231 BOTH `Levitate` AND `Snare`)**, `Naga` (p. 237 Hypnotize), `Priest` (p. 243 Rebuke), `Viperian Wizard` (p. 262 Whispers).
  - **1** Core magic item override: `SD p. 313` **`item_robe_of_the_druid`** (`OVERRIDES rule_focus`, `aspect: shapechange duration`, `condition: when casting shapechange`, `supersession_basis: explicit_replacement`; keeps `1 hour` in source prose).
  - **1** additional Core spell Focus gate: `SD p. 58` **`spell_detect_magic`** (*"If you focus for two rounds, you discern its general properties"* → `rule_focus GATES spell_detect_magic`, `aspect: discern magic properties`, `condition: when focus is sustained`, mirroring Core `Pillar of Salt` L881; all 21 other Core Focus spells verified clean).
  - **3–4** Core Focus rule interactions on `SD p. 45 CASTING SPELLS` & `SD p. 50 FOCUS`: `rule_critical_failure CONSTRAINS rule_focus` (immediate termination on focus spell), `rule_focus TRIGGERS rule_critical_failure` (critical failure on focus maintenance check), `rule_focus MODIFIES rule_spellcasting_check` (failed focus maintenance check causes no spell loss), plus Architect ruling on `SD p. 50` L3 single-active-Focus exclusivity (recommended non-self `rule_focus CONSTRAINS rule_spellcasting_check` `concurrent focus spells` `while focusing`).
  - `SD p. 50 DURATION` confirmed `mention_only` pointer to `p. 50 FOCUS` (`L856`); `SD p. 295 ITEM FLAW TABLE` L7 confirmed `nonmechanical`.
- **Published create-only (staged-validated against `artifact-envelope.schema.json`) + Mechanical Coverage 1.0 evidence:**
  - [ESC-2026-12-21T03.12.06.379Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-21T03.12.06.379Z.yaml) (`sha256:cb757fb61deb99d75b603f5c8940935060c103fe994c9affa06f7687421dd89a`)
  - [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-21T03.12.06.379Z/scope.txt) (`sha256:87e36f4049e88867097857ccc31d01c978d47c7ac6157917752e50abe3d45adc`, 11 Core SD passages)
  - [analyst.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-21T03.12.06.379Z/analyst.json) (`sha256:115bcdcd32085a8185d8861e09bfc7ac74fc24004f33a30d96035b439dce1490`, `source_snapshot: e34b2adb…`, 130/130 nonblank lines accounted for)
- **Verification:** `mechanical_audit.py --summary` reported `11` passages, `130` nonblank lines, `85` candidate lines, `0` citation failures. `scan_agent_queues.py --json` confirmed `ARCHITECT-ESC` `ready` (`Architect Ready: 1`), `0` diagnostics on the escalation, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors). Canonical graph and node registry untouched.
- **Next owner — Architect (Codex):** Decide [ESC-2026-12-21T03.12.06.379Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-21T03.12.06.379Z.yaml) (Option B recommended: 13 Core Focus additions + 6 registered monster activations → `1,863` assertions, `750` nodes, `1,045` registry rows, completing 100% Focus coverage across all 4 Shadowdark books under Mechanical Coverage 1.0).

### Entry 055 — 2026-12-20 — Architect decided Core Focus scope

- [DEC-2026-0118](rulesets/shadowdark/escalations/decisions/DEC-2026-0118.yaml) `sha256:3f8964593e9258417f928da110fdadd3040ca29db951c03b9a427dc1d6e73031` resolves the [Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-21T03.12.06.379Z.yaml). Verified 20 evidence pins, 13 live release hashes, the 11-passage source snapshot, 130 nonblank lines and all six registered monster identities.
- Authorized 17 Core additions. Page 50 requires four further distinctions beyond the proposed 13. A caster can end a spell voluntarily, a successful maintenance check renews its effect, an ordinary failure ends the effect, and distraction can require an immediate check without damage. The ordinary recast exemption overrides the failed-casting restriction. Critical failure still invokes p. 45. The casting prohibition applies to another Focus spell only.
- Projected 1,867 assertions, 750 nodes and 1,045 registry rows. Canonical files, registry and sealed inventory remain unchanged. Both staged artifacts passed schema validation. Isolated Shadowdark queue scans showed identical diagnostics before and after and no remaining pending escalation. The scanner exposes Builder authority immediately and does not enforce the Analyst prerequisite.
- **Manual return to Analyst.** Preserve the original evidence and seal the separate successor specified in step 1. The later Graph Reviewer must perform a fresh independent source reading before consulting the proposal, inventories or ruling.

### Entry 056 — 2026-12-20 — Analyst sealed `DEC-2026-0118` effect-by-effect successor inventory & lineage

- **Role & scope:** Analyst (`analyst-1210c262`, `shadowdark/sd`, Constitution `1.9` + Mechanical Coverage `1.0`), completing Step 1 prerequisite of [DEC-2026-0118](rulesets/shadowdark/escalations/decisions/DEC-2026-0118.yaml) (`sha256:3f896459…`) against [INT-20261220-004](rulesets/shadowdark/manifests/INT-20261220-004.json) (`sha256:16e4ede5…`). No new packet or GUR opened.
- **Published create-only (preserving all original bytes in `ESC-2026-12-21T03.12.06.379Z/`):**
  - [analyst.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0118/r01/analyst.json) — `sha256:428b058471438f9b8b3d36d3a2e7cb68913631c8eccdcf56e56e1272a2e30552` (**48** unique single-effect / cleanly categorized findings across the exact 11 scoped passages and 130/130 nonblank lines, pinned to `source_snapshot: e34b2adbabf41a1e1843580556602bf021903da23c55c0906a68f4907fd66c49`).
  - [lineage.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0118/r01/lineage.json) — `sha256:28cdc1cb5695c95873077359af3f5943c3a562ff9de7d17a58dcde740a156c10` (complete 28 → 48 old-to-new finding ID map, explicit split reasons, original scope/inventory paths & checksums, and all 4 newly split p. 50 Focus effects: `a_focus_voluntary_ending`, `a_focus_success_renewal`, `a_focus_failed_termination`, `a_focus_distraction_check`).
- **Verification:** Reverified all 21 `DEC-2026-0118` evidence pins and confirmed original `scope.txt` (`sha256:87e36f40…`) and original `analyst.json` (`sha256:115bcdcd…`) are byte-identical. `mechanical_audit.py` structural scan passed on all 11 passages (`48` unique findings, `130/130` nonblank lines, `0` citation failures). `scan_agent_queues.py --json` confirmed `BUILDER-DECISION-MIGRATION` `ready` for `DEC-2026-0118`, `0` diagnostics on `0118`, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors).
- **Next owner — Builder:** Recheck `DEC-2026-0118`, `INT-20261220-004`, pinned sources, `scope.txt`, and the sealed `DEC-2026-0118/r01/analyst.json` + `lineage.json`, then prepare CSV-backed `GUP-MIG-DEC-2026-0118-r01` (17 Core additions, 6 registered monster activations, projected snapshot, candidate review, expected removal tests, and validation report). Note: Step 3 Graph Reviewer will require an independent fresh reader who has not seen the proposal, ruling, or Analyst inventories before sealing `reviewer.json`.

### Entry 057 — 2026-12-20 — Builder published Core (`SD`) Focus migration (`GUP-MIG-DEC-2026-0118-r01`)

- **Role & scope:** Builder (`builder-1210c262`, `shadowdark/sd`, Constitution `1.9` + Mechanical Coverage `1.0`), implementing [DEC-2026-0118](rulesets/shadowdark/escalations/decisions/DEC-2026-0118.yaml) (`sha256:3f896459…`) against [INT-20261220-004](rulesets/shadowdark/manifests/INT-20261220-004.json) (`sha256:16e4ede5…`) and the sealed Analyst successor [analyst.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0118/r01/analyst.json) (`sha256:428b0584…`).
- **Builder tooling & tests:** Added [shadowdark_0118.py](tooling/builder/src/adnd1e_builder/shadowdark_0118.py) and [test_shadowdark_0118.py](tooling/tests/test_shadowdark_0118.py) (`5/5` passing). Verified all 21 Decision pins, projected 17 Core (`status: core`) additions touching `rule_focus` (7 Core monster Focus spells activating 6 registered `degree: 0` monsters — `Apprentice`, `Archmage`, `Mage` [Levitate + Snare], `Naga`, `Priest`, `Viperian Wizard`; `item_robe_of_the_druid OVERRIDES rule_focus` [`explicit_replacement`]; `rule_focus GATES spell_detect_magic`; and 8 Core Focus rule interactions on `SD pp. 45, 50` including `rule_focus OVERRIDES rule_spellcasting_check` [`explicit_replacement`] and non-self `rule_focus CONSTRAINS rule_spellcasting_check`), recomputed all 12 touched-endpoint degrees (`1,867` assertions, `750` nodes, `1,045` registry rows), and reproduced all 3 artifacts byte-for-byte.
- **Published create-only (validated against common + Shadowdark GUP schemas):**
  - [GUP manifest](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0118-r01.yaml) `sha256:b4839e8c61e4534cd1c20ec3468fd1dba4cc4010fb1f25a26f2dacc686d20fe0`
  - [GUP edges CSV](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0118-r01.edges.csv) `sha256:16598427b8f77bef85108cbf4045654a558e982372b02126372adf3571ee69d5`
  - [Validation report](build/reports/GUP-MIG-DEC-2026-0118-r01.validation.json) `sha256:2e6f876aa4ff5a034db504d1cb550f8ee67c306b806d69763c8ad9c3337357dd`
- **Verification:** Builder suite ran **972** passed (`39` skipped, `0` failures). Canonical files, node registry, and sealed evidence untouched.

### Entry 058 — 2026-12-20 — Independent Blind Reader & Graph Reviewer approved `GUP-MIG-DEC-2026-0118-r01`

- **Independent blind reading (`DEC-2026-0118` Step 3 & Mechanical Coverage 1.0):** Spawned a fresh isolated subagent (`reviewer-blind-independent`) with zero exposure to `DEC-2026-0118`, `GUP-MIG-DEC-2026-0118-r01`, or either Analyst inventory. It read only the 11 passages in [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-21T03.12.06.379Z/scope.txt) and sealed [reviewer.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0118/r01/reviewer.json) (`sha256:6e0cbd1890ea54a96d78674be73542119828c0596e389e2197a73067f6115f27`, `84` findings matching all `23` operative Focus effects 1-to-1) before any proposal inspection.
- **Reconciliation & mechanical audit:** Graph Reviewer (`reviewer-1210c262`) reconciled all `132` combined findings (`48` Analyst + `84` blind Reviewer) into [resolution.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0118/r01/resolution.json) (`sha256:f9ecbe49f6e0b431936373da541cfbd1d342a3108936f3e8d0e289e8730b79a3`), verified all `23` Focus-removal tests against an isolated projected stage with rebuilt links and 45-record evidence (`snapshot: e1a9b95a41179719b279577d42f2fad8112ef898acbc44a384ce62f577be68f4`), and ran `mechanical_audit.py --check` → `status: structural_checks_passed` (`11` passages, `132` reconciled findings, `23` removal tests, `dispositions: {represented: 23, excluded: 29}`, `0` citation failures, saved at [projected_audit_report.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0118/r01/projected_audit_report.json) `sha256:b4b82e2c…`).
- **Published create-only (staged schema-validated; `verify_bundle` passed 20/20 preconditions):**
  - [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0118-r01-r01.yaml) `sha256:6b1600c0e126103e1dfdf229648cca048bb74ea25e1adb442e5e9d4c6a190354`
  - [Approved CSV](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0118-r01-r01.edges.csv) `sha256:16598427b8f77bef85108cbf4045654a558e982372b02126372adf3571ee69d5`
  - [Approved manifest](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0118-r01-r01.yaml) `sha256:0df32333d4ba8bca4a253c7f234fd3647e64bac49aa2a25bf588b0261b689d41`

### Entry 059 — 2026-12-20 — Integrator published Core (`SD`) Focus migration (`INT-20261220-005`)

- **Published records:**
  - [Manifest](rulesets/shadowdark/manifests/INT-20261220-005.json) `sha256:b2339025a9ec007ef08f2f91fe8980cf03182a47e754f7e0266852f889432364`
  - [Validation](rulesets/shadowdark/reports/INT-20261220-005.validation.json) `sha256:4389e6f59445cb65c0b2f760f16417628ea126495879b0788c61239e278fc313`
  - [Diff](rulesets/shadowdark/reports/INT-20261220-005.diff.md) `sha256:b268f398fe19c47051d0fa7c7937e4a143919592a158f587921a6cf9cc4bdee5`
  - [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261220-005-APPROVED-GUP-MIG-DEC-2026-0118-r01-r01.json) `sha256:2cab2664467fac7f3a58737c987bf1f8adbe5c2d11354b98c310613bf3a85bc3`
  - [Rollback snapshot](build/snapshots/INT-20261220-005/) (13/13 backups verified against `INT-20261220-004`)
- **Integration tooling & tests:** Added [release_focus_0118.py](tooling/integrator/src/adnd1e_integrator/release_focus_0118.py), wired `--focus-0118` into [release_cleanup.py](tooling/integrator/src/adnd1e_integrator/release_cleanup.py) and [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py) (including live & staged `mechanical_audit.py --check` enforcement recorded under `release.mechanical_coverage_check`), and updated [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py) for the 750/1,867 release counts.
- **Rehearsal, rollback & transactional commit:** Verified all 20 preconditions on [APPROVED-GUP-MIG-DEC-2026-0118-r01-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0118-r01-r01.yaml) against `INT-20261220-004`. Two isolated rehearsals produced byte-identical SHA-256 across all 13 data files (`edges_master.csv`, `nodes_master.csv`, `graph.json`, `nodes.csv`, `assertion_evidence.jsonl`, and all 4 books' link sets/reports) and passed `74` staged Shadowdark tests (`4` skipped, `0` failures) + `mechanical_audit.py --check`. An injected post-rebuild failure restored every input byte-for-byte. Committed transactionally to live canonical state.
- **Live post-integration state verified:**
  - Retained all 1,850 assertions/IDs and added 17 Core `rule_focus` assertions + 6 registered monster activations → Graph 1.3 now has **1,867** assertions, **750** canonical nodes, **1,045** registry rows (only the 12 touched endpoints refreshed: `rule_focus=73`, `rule_critical_failure=15`, `rule_spellcasting_check=68`, `rule_spell_duration=10`, `spell_detect_magic=4`, `item_robe_of_the_druid=7`, `monster_mage=2`, 5 activated monsters=`1`; `item_weapon` and `spell_control_water` registry gaps preserved).
  - Rebuilt all 4 link sets (`SD=1,419`, `CS1=162`, `CS2=149`, `CS3=137`) and `assertion_evidence.jsonl` (`45` records: `41` tier + `4` Focus duration supports, `sha256:6f07e3cf…`). Verified **13/13** live release hashes, **13/13** rollback snapshot hashes against `INT-20261220-004`, `retrieval.py check` (`OK: 45 evidence records for 12 shared assertions`), live `mechanical_audit.py --check` (`status: structural_checks_passed`, exact snapshot match `e1a9b95a41179719b279577d42f2fad8112ef898acbc44a384ce62f577be68f4`, `11` passages, `132` reconciled findings, `23` removal tests), `33` operative `SD` Focus passages + `17 CS1` + `0 CS2` + `8 CS3` across all 15 nonempty book scopes, and `SD-013` (7 `OVERRIDES`).
  - `local-rag/build_database.py preflight` passed on `INT-20261220-005` (`750` entities, `1,867` assertions, `1,162` passages, `45` evidence records, `1,861` selected citations, `0` citation defects, `0` semantic warnings).
  - **Tests:** Shared `tooling/tests` **123** passed (`4` skipped), Reviewer **69** passed (`20` skipped), `local-rag` importer **6/6** passed, `test_canonical` Shadowdark round-trip **1/1** passed — **0** failures.
  - **Queue:** `scan_agent_queues.py --json` confirmed `APPROVED-GUP-MIG-DEC-2026-0118-r01-r01` is `INTEGRATOR-CONSUMED` (`LegacyInference: false`), `0` diagnostics on `0118`/`INT-20261220-005`, and unchanged repo baseline (`103` diagnostics, `37` pre-existing lineage errors, exit `2`).
- **Next owner — Analyst:** Relay is clear against [INT-20261220-005.json](rulesets/shadowdark/manifests/INT-20261220-005.json) (`sha256:b2339025…`). Analyst may select the next owner-authorized Shadowdark scope under Constitution `1.9` + Mechanical Coverage `1.0`.

### Entry 060 — 2026-12-21 — Independent Analyst M01–M06 & M08–M15 Audit, Mechanical Coverage 1.0 Inventory & Escalation (`INT-20261220-005`)

- **Role & scope:** Fresh history-free Analyst subagent (`analyst-m01m15-independent`, `shadowdark/sd`, Constitution `1.9` + Mechanical Coverage `1.0`), reopening **M01–M06 and M08–M15** (class/spell/resource dependencies: known-spell progression, Patron boons, Flourish healing, conditional damage/death, checks, Old Gods rest boundaries/non-token effects, and independent sinking triggers; `M07` Luck Tokens and `M16`–`M18` Focus excluded as already integrated) against [INT-20261220-005](rulesets/shadowdark/manifests/INT-20261220-005.json) (`sha256:b2339025…`).
- **Published create-only (staged-validated against `artifact-envelope.schema.json`):**
  - [ESC-2026-12-21T14.16.43.575Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-21T14.16.43.575Z.yaml) `sha256:fec9e00ab6631546f1b6a318da927ee93f4563bfd3ea42d25d5b98ae043e7fe7`
  - [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-21T14.16.43.575Z/scope.txt) `sha256:bf0517cf655cd978cb3f310fe2c92f8a997abd5f275665565c2ec5b9968a8794` (`17` passages: `SD` 2, `CS1` 5, `CS2` 2, `CS3` 8)
  - [analyst.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-21T14.16.43.575Z/analyst.json) `sha256:fa25bddcbf6a4110d66243746ae0e62a97e9850a652151e6b4a63f7032551529` (`134` unique effect-by-effect findings, `273/273` nonblank lines covered, `source_snapshot: 939abe88…`)
- **Proposed scope (Option B recommended) & Architect questions (`DEC-2026-0119`):**
  - **55** additive assertions (`4` core, `51` optional; or **53** if M10 tinkering training edges stay out of scope under Q3), **3** new ordinary node registrations (`tbl_knight_of_st_ydris_spells_known`, `tbl_witch_spells_known`, `rule_sinking`), **0** `degree: 0` activations (projecting `1,922`/`1,920` assertions, `753` canonical nodes, `1,048` registry rows).
  - **4 Architect questions:** Q1 (`tbl_knight_of_st_ydris_spells_known` & `tbl_witch_spells_known` IDs/labels), Q2 (`rule_sinking` ordinary registration on `CS3 p. 21` to avoid a `rule_boats` self-loop), Q3 (M10 tinkering training via `rule_background` + `rule_learning` `GATES rule_traps` vs. prose-only), Q4 (`spell_world_serpent MODIFIES rule_critical_success` alongside `MODIFIES cbt_damage_roll`).
- **Verification:** `mechanical_audit.py --summary` passed (`17` passages, `273` nonblank lines, `183` candidate lines, `0` citation failures); all `55` proposed keys checked (`0` collisions, `0` duplicates, `0` self-loops); `scan_agent_queues.py --json` confirmed `ARCHITECT-ESC` `ready` for `ESC-2026-12-21T14.16.43.575Z`, `0` diagnostics on the escalation, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors). Canonical files and registries untouched.
- **Next owner — Architect (Codex):** Decide [ESC-2026-12-21T14.16.43.575Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-21T14.16.43.575Z.yaml) as `DEC-2026-0119`. Relay is paused pending Architect Decision.

### Entry 061 — 2026-12-21 — Architect resolved Shadowdark M01–M06 and M08–M15

- Published [DEC-2026-0119](rulesets/shadowdark/escalations/decisions/DEC-2026-0119.yaml) (`sha256:00f5b675c0426a23f00e5cdab892cfd63720c5b3be7d79cb34d94845a78a56ae`). Archived [the original escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-21T14.16.43.575Z.yaml) unchanged.
- Authorized **56 additions** (SD 3, CS1 22, CS2 7, CS3 24) and **four registrations** for the Knight and Witch tables, Sinking and Tinkering. SD p. 114 supports trained tinkering as an alternative to Thief. It does not specify Background or Learning as its source. Added explicit Advantage dependencies for Seafarer and Loki to the scope. World Serpent affects critical-hit damage only on its critical branch.
- Both schemas passed. Verified 34 evidence hashes, 13 live release hashes, four-book passage replay, 17 scoped passages and 134 original findings. Shadowdark queue comparison shows Builder ready with no new diagnostics (26 unchanged, including 18 lineage errors). The queue does not enforce step 1. Canonical data remains at `INT-20261220-005`. Expected after integration are 1,923 assertions, 754 nodes and 1,049 registry entries.

### Entry 062 — 2026-12-21 — Analyst sealed `DEC-2026-0119` Step 1 successor inventory & lineage

- **Role & scope:** Originating Analyst (`analyst-m01m15-independent`) against `INT-20261220-005` under [DEC-2026-0119](rulesets/shadowdark/escalations/decisions/DEC-2026-0119.yaml) (`sha256:00f5b675…`), preserving all original bytes in `ESC-2026-12-21T14.16.43.575Z/`.
- **Published create-only:**
  - [analyst.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0119/r01/analyst.json) `sha256:e8c83314806c243330413732a5c2b63f016a4697ff429d99a6c063e42690cac5` (`135` unique findings, `273/273` nonblank lines, `source_snapshot: 939abe88…`)
  - [lineage.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0119/r01/lineage.json) `sha256:1bff91be09412f57599fac414c854afc1990cb3eec7584bd42df7d8061dd6d8f` (`134/134` original IDs mapped: merged `rule_background`/`rule_learning` into `rule_tinkering GATES rule_traps`; separated `rule_advantage FEEDS_INTO abil_seafarer` and `rule_advantage FEEDS_INTO abil_old_gods`; refined M15/M12 phrasing per Decision).

### Entry 063 — 2026-12-21 — Independent Builder published `GUP-MIG-DEC-2026-0119-r01`

- **Role & scope:** Fresh history-free Builder (`builder-0119-independent`, zero access to `reviewer.json`) implementing [DEC-2026-0119](rulesets/shadowdark/escalations/decisions/DEC-2026-0119.yaml) against `INT-20261220-005`.
- **Builder tooling & tests:** Added [shadowdark_0119.py](tooling/builder/src/adnd1e_builder/shadowdark_0119.py) and [test_shadowdark_0119.py](tooling/tests/test_shadowdark_0119.py) (`7/7` passing; full Builder suite `972` passed, `39` skipped, `0` failures). Verified all 34 Decision evidence pins, `4` new ordinary node registrations (`tbl_knight_of_st_ydris_spells_known`, `tbl_witch_spells_known`, `rule_sinking`, `rule_tinkering`), `0` degree-0 activations, `56` additive assertions (`SD` 3 core, `CS1` 22, `CS2` 7, `CS3` 24 optional; `41` additions + `15` pending_additions), `49` affected endpoints, and exact byte-for-byte reproduction.
- **Published create-only (both common & Shadowdark GUP schemas passed):**
  - [GUP manifest](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0119-r01.yaml) `sha256:31aa6124a071dafc529e722886244833408e99327e2113277855c39b689c1e3a`
  - [GUP edges CSV](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0119-r01.edges.csv) `sha256:e19ac48fc965f467cf38521e627e9e8060b392923ad68172ffe5648d0e2ad9d5`
  - [Validation report](build/reports/GUP-MIG-DEC-2026-0119-r01.validation.json) `sha256:f4bd55a8b311c4b2476f21a5cab24ce16d5a4482561b4b4037567946b68cb892`

### Entry 064 — 2026-12-21 — Independent Blind Reader & Graph Reviewer approved `GUP-MIG-DEC-2026-0119-r01`

- **Independent blind reading:** Fresh isolated subagent (`reviewer-blind-0119-independent`) read only `contracts/MECHANICAL_COVERAGE.md`, [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-21T14.16.43.575Z/scope.txt), and the 17 passages in `passages.jsonl` (zero exposure to `DEC-2026-0119`, `analyst.json`, GUP, or graph files) and sealed [reviewer.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0119/r01/reviewer.json) (`sha256:7034c13fe7cae1a04259e1cef9ef3e2d0177e0820fc3a91c05e101f74e196e01`, `361` findings across `273/273` nonblank lines, `sealed_utc: 2026-12-21T14:44:38Z` prior to Builder completion).
- **Independent Graph Reviewer reconciliation:** Fresh history-free Graph Reviewer (`reviewer-0119-independent`) reconciled all `496` combined findings (`135` Analyst + `361` blind Reader) into [resolution.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0119/r01/resolution.json) (`sha256:ae73a4197ab763f8bbff7a8b02fa1a69c484c9f26840ac46ee71e5f59fe05d6d`, `141` decisions: `92` represented + `49` excluded, `92` removal tests covering all `56` new additions + `36` retained in-scope effects), passed `mechanical_audit.py --check` against the isolated `retrieval.py build --include-shared-duration` projected stage (`status: structural_checks_passed`, `snapshot: 5a2b1dd4…`, saved at [projected_audit_report.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0119/r01/projected_audit_report.json) `sha256:f2f4fd5c…`), and passed `verify_bundle` **20/20** preconditions (`69` Reviewer tests + `7` `test_shadowdark_0119.py` passed).
- **Published create-only (staged schema-validated):**
  - [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0119-r01-r01.yaml) `sha256:3020b987f672d4c91e1cef17f5e94f92dcb968475e6e34d02b82a543ae185c59`
  - [Approved CSV](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0119-r01-r01.edges.csv) `sha256:e19ac48fc965f467cf38521e627e9e8060b392923ad68172ffe5648d0e2ad9d5`
  - [Approved manifest](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0119-r01-r01.yaml) `sha256:afca554c1bcb8e00ecc1f8e72552f644fa824f9c38eeef6ba51d1f85878fc55b`

### Entry 065 — 2026-12-21 — Independent Integrator published M01–M06 & M08–M15 migration (`INT-20261221-001`)

- **Role & scope:** Fresh history-free Integrator (`integrator-0119-independent`) applying [APPROVED-GUP-MIG-DEC-2026-0119-r01-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0119-r01-r01.yaml) against `INT-20261220-005`.
- **Published records:**
  - [Manifest](rulesets/shadowdark/manifests/INT-20261221-001.json) `sha256:5a3b63063aeded2cc43523729a605ed15c64faec4f1e4ddf2a3c9aa6146d1101`
  - [Validation](rulesets/shadowdark/reports/INT-20261221-001.validation.json) `sha256:96e2c95c47000e0d635a5aaa0a8ef86e0cea3e8e893ce96ffc29b0ae0a850e13`
  - [Diff](rulesets/shadowdark/reports/INT-20261221-001.diff.md) `sha256:ef9bc9446688931a681357e5747acc751cf63c65e88552b5df4725c957d6fa62`
  - [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261221-001-APPROVED-GUP-MIG-DEC-2026-0119-r01-r01.json) `sha256:f10ab2cd5cc4da5d75399a9a424333df8716b3fb3d6a4bd8aefc113f816efd5b`
  - [Rollback snapshot](build/snapshots/INT-20261221-001/) (13/13 backups verified against `INT-20261220-005`)
- **Integration tooling & tests:** Added [release_0119.py](tooling/integrator/src/adnd1e_integrator/release_0119.py), wired `--dec-0119` into [release_cleanup.py](tooling/integrator/src/adnd1e_integrator/release_cleanup.py) and [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py), updated [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py) (`754/1,923` branch keyed on `rule_sinking`), and updated [test_shadowdark_remediation.py](tooling/tests/test_shadowdark_remediation.py) (`tbl_wind` CS3 sea paths `7` with `rule_sinking`, else `6`).
- **Rehearsal, rollback & transactional commit:** Two isolated rehearsals produced **13/13 byte-identical data checksums** (`20/20` preconditions, `75` staged tests passed / `5` skipped, staged `mechanical_audit.py --check` passed); injected post-rebuild failure restored every input cleanly before live commit.
- **Live post-integration state verified:**
  - Retained all 1,867 assertions/IDs and added 56 assertions + 4 new ordinary registrations → Graph 1.3 now has **1,923** assertions, **754** canonical nodes, **1,049** registry rows (`49` touched endpoints refreshed; `item_weapon` & `spell_control_water` registry gaps preserved).
  - Rebuilt all 4 book link sets (`SD=1,422`, `CS1=184`, `CS2=156`, `CS3=161`) and `assertion_evidence.jsonl` (`45` records for `12` shared assertions, `sha256:3d1ac4ab…`). Verified **13/13** live release hashes, **13/13** rollback snapshot hashes against `INT-20261220-005`, `retrieval.py check` OK, live `mechanical_audit.py --check` (`status: structural_checks_passed`, exact snapshot match `5a2b1dd44fa98db0b7eff647f6dbf4d41feef1ccc8bf6c77e5da6b80873e7591`, `17` passages, `496` reconciled findings, `92` removal tests), `58` Focus + `20` Luck Token passages across all 15 book combinations, `30` tier + `6` duration lookups, and `SD-013`.
  - `local-rag/build_database.py preflight` passed on `INT-20261221-001` (`754` entities, `1,923` assertions, `1,162` passages, `45` evidence records, `1,917` selected citations, `0` citation defects, `0` semantic warnings).
  - **Tests:** Shared `tooling/tests` **124** passed (`5` skipped), Reviewer **69** passed (`20` skipped), `local-rag` importer **6/6** passed, `test_canonical` Shadowdark round-trip **1/1** passed — **0** failures.
  - **Queue:** `scan_agent_queues.py --json` confirmed `APPROVED-GUP-MIG-DEC-2026-0119-r01-r01` is `INTEGRATOR-CONSUMED` (`LegacyInference: false`), `0` diagnostics on `0119`/`INT-20261221-001`, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors).
- **Next owner — Analyst:** Relay is clear against [INT-20261221-001.json](rulesets/shadowdark/manifests/INT-20261221-001.json) (`sha256:5a3b6306…`). Ready for owner `git push`.

### Entry 066 — 2026-12-21 — Independent Analyst G04–G09 & Remaining Capsizing/Sinking Audit (`INT-20261221-001`)

- **Role & scope:** Fresh history-free Analyst (`analyst-g04g09-sinking-independent`, `shadowdark/sd`, Constitution `1.9` + Mechanical Coverage `1.0`) auditing **G04–G09** (direction, conditions & exceptions from `SHADOWDARK_GRAPH_REMEDIATION_PLAN.md`) plus a full 4-book scan (`1,162` passages) of all remaining **Boat Capsizing & Sinking** loci (`M12` follow-up from `DEC-2026-0119`) against [INT-20261221-001](rulesets/shadowdark/manifests/INT-20261221-001.json) (`sha256:5a3b6306…`).
- **Published create-only (staged-validated against `artifact-envelope.schema.json`):**
  - [ESC-2026-12-22T03.21.49.106Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T03.21.49.106Z.yaml) `sha256:97db8470275b6734a8ef518c3fce087119fdc6fff04d29d9a18f971be66c09d5`
  - [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T03.21.49.106Z/scope.txt) `sha256:0782c8302bb3a87af004a75b4555e431e24156e4c34062f5fdffe64c19f750dc` (`13` passages: `SD` 3, `CS2` 4, `CS3` 6; `0` new CS1 operative sinking loci)
  - [analyst.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T03.21.49.106Z/analyst.json) `sha256:c972fcd41c1c2ebd08209a5fb2ae7949d06a8b7fbff491b2a5675232e2a554fa` (`98` unique effect-by-effect findings, `196/196` nonblank lines covered, `source_snapshot: 521655b9…`)
- **Proposed scope (Option B recommended) & Architect questions (`DEC-2026-0120`):**
  - **6 key-changing in-place canonical repairs** (`L55` Last Stand condition, `L70` Relentless condition, `L71` Shield Wall condition, `L733` boat HP→capacity direction, `L790` mount morale condition, `L964` Poisons direction/condition; none in `assertion_evidence.jsonl`; all `1,917` other IDs preserved) + **22 additive assertions** (`3` core, `19` optional) + **1 existing degree-0 activation** (`monster_kraken` on `SD p. 229`) + **2 new ordinary registrations** (`rule_whirlpool` on `CS3 p. 40`, `rule_skorgalds_grave` on `CS3 p. 59`; `CS3 p. 26` megalodon wake routed via existing `tbl_arctic_sea_encounters`; `CS3 p. 61` Stuck Raft audited as `out_of_scope`), projecting **1,945** assertions, **757** canonical nodes, **1,051** registry rows, **45** shared evidence records.
  - **6 Architect questions:** Q1 (authorize 6 key-changing compare-and-swap row repairs + sidecar rebuild), Q2 (Desert Rider `"never spooks"` `EXCLUDES` vs `OVERRIDES`), Q3 (Last Stand vs Natural 20 `OVERRIDES` [`SD-013: 7→8`] vs `MODIFIES` + Core `rule_dying GATES rule_natural_twenty`), Q4 (G09 Poisons dual `mstat_monster_level` + `exp_level` vs single level), Q5 (`monster_kraken` activation + `rule_whirlpool`/`rule_skorgalds_grave` registrations + `MODIFIES rule_boats` vs direct `rule_sinking` routing), Q6 (S5 Stuck Raft `out_of_scope` vs `rule_stuck_raft`).
- **Verification:** `mechanical_audit.py --summary` passed (`13` passages, `196` nonblank lines, `119` candidate lines, `0` citation failures); all 32 evidence pins & 6 before-images verified; `0` key collisions/duplicates/self-loops; `scan_agent_queues.py --json` confirmed `ARCHITECT-ESC` `ready` for `ESC-2026-12-22T03.21.49.106Z`, `0` diagnostics on the escalation, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors). Canonical files and registries untouched.
- **Next owner — Architect (Codex):** Decide [ESC-2026-12-22T03.21.49.106Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T03.21.49.106Z.yaml) as `DEC-2026-0120`. Relay paused pending Architect Decision.

### Entry 067 — 2026-12-21 — Architect resolved G04–G09 and capsizing questions Q1–Q6

- Published [DEC-2026-0120](rulesets/shadowdark/escalations/decisions/DEC-2026-0120.yaml) (`sha256:d23277d68bb5aa23add47a06eab4985399016cce5a1c4be545c408a6b5973c32`). Preserved [the Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T03.21.49.106Z.yaml) unchanged.
- Authorized six exact replacements and 22 additions. Use the Decision pairs for L790 (combat) and L70 (HP depletion). Desert Rider excludes spooking only. Last Stand modifies the dying recovery range. Apply the poison limit through the applicable character or monster level.
- Activate Kraken and register Whirlpool and Skorgald’s Grave. Capsizing gates the chance of safe planar ejection. The text gives no explicit cancellation of sinking. Track Stuck Raft as a separate location follow-up.
- Both schemas passed. Verified 32 pins, 13 live release files, four-book source replay, 13 scoped passages, 98 findings and all six before images and ID changes. The projection has 1,945 unique assertions including 1,917 retained IDs. Shadowdark queue diagnostics unchanged (26 including 18 lineage errors). Canonical data remains at `INT-20261221-001`.

### Entry 068 — 2026-12-21 — Analyst sealed `DEC-2026-0120` Step 1 successor inventory & lineage

- **Role & scope:** Originating Analyst (`analyst-g04g09-sinking-independent`) against `INT-20261221-001` under [DEC-2026-0120](rulesets/shadowdark/escalations/decisions/DEC-2026-0120.yaml) (`sha256:d23277d6…`), preserving all original bytes in `ESC-2026-12-22T03.21.49.106Z/`.
- **Published create-only:**
  - [analyst.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0120/r01/analyst.json) `sha256:8205fc11196199af0d3c350e43e04e544c8252824695700b5e57cc06d8c650ac` (`101` unique findings, `196/196` nonblank lines, `source_snapshot: 521655b9…`)
  - [lineage.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0120/r01/lineage.json) `sha256:c836fe9b6e283ce9a46d4a58c6f3c8ca944249ba829f7eb6eeb3fc3f68bcb82e` (`98→101` complete mapping: Last Stand corrected to `MODIFIES rule_natural_twenty`; Whirlpool safe ejection corrected to `rule_boats GATES rule_whirlpool`; `L790` combat wound & `L70`/G08 `"hit point depletion"` aligned; Poisons dual target populations distinguished; S5 Stuck Raft split into `nonmechanical` overturned state + 3 tracked `out_of_scope` location effects).

### Entry 069 — 2026-12-21 — Independent Builder published `GUP-MIG-DEC-2026-0120-r01`

- **Role & scope:** Fresh history-free Builder (`builder-0120-independent`, zero access to `reviewer.json`) implementing [DEC-2026-0120](rulesets/shadowdark/escalations/decisions/DEC-2026-0120.yaml) against `INT-20261221-001`.
- **Builder tooling & tests:** Added [shadowdark_0120.py](tooling/builder/src/adnd1e_builder/shadowdark_0120.py) and [test_shadowdark_0120.py](tooling/tests/test_shadowdark_0120.py) (`8/8` passing; full Builder suite `972` passed, `39` skipped, `0` failures). Verified all 33 Decision evidence pins, `6` compare-and-swap row repairs (`L733`, `L790`, `L55`, `L71`, `L70`, `L964`), `22` additions (`19 additions + 3 pending_additions`), `1` degree-0 activation (`monster_kraken`), `2` new ordinary registrations (`rule_whirlpool`, `rule_skorgalds_grave`), `28` affected endpoints, exact byte-for-byte reproduction, and `retrieval._snapshot(include_shared_duration=True)` parity (`snapshot: 9c5f5050…`).
- **Published create-only (both common & Shadowdark GUP schemas passed):**
  - [GUP manifest](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0120-r01.yaml) `sha256:ccf2eb092e97c9b6be20a045a1befae9051cc4f8da0598fa4adf4f640609c219`
  - [GUP edges CSV](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0120-r01.edges.csv) `sha256:56e7574fbc5c57c864a53ce9771bb7623df6c91b6faceedcbef30462ad269d80` (`28` rows: `6` updates + `22` additions)
  - [Validation report](build/reports/GUP-MIG-DEC-2026-0120-r01.validation.json) `sha256:c31f87d64beb3e832ea8f5d079debe66ab4e6e62ea2cb5c92fd736c813d7fb72`
  - [Six-row repair comparison manifest](build/reports/GUP-MIG-DEC-2026-0120-r01.repairs.json) `sha256:d5759410cd977e23cdfa92dfccb46a56eaac6be4f98663ede9507dfec4704b09`

### Entry 070 — 2026-12-21 — Independent Blind Reader & Graph Reviewer approved `GUP-MIG-DEC-2026-0120-r01`

- **Independent blind reading:** Fresh isolated subagent (`reviewer-blind-0120-independent`) read only `contracts/MECHANICAL_COVERAGE.md`, [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T03.21.49.106Z/scope.txt), and the 13 passages in `passages.jsonl` (zero exposure to `DEC-2026-0120`, `analyst.json`, GUP, or graph files) and sealed [reviewer.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0120/r01/reviewer.json) (`sha256:d7944c9b0dcab86be10a7ba15f0838459a6deb8e824be91a9a96e7ced0ccf275`, `254` findings across `196/196` nonblank lines, `sealed_utc: 2026-12-22T03:36:45Z` prior to Builder start).
- **Independent Graph Reviewer reconciliation:** Fresh history-free Graph Reviewer (`reviewer-0120-independent`) reconciled all `355` combined findings (`101` Analyst + `254` blind Reader) into [resolution.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0120/r01/resolution.json) (`sha256:2843ada94bed7528ec16f7b6fecc7e6824d08ff23c92728f3ec29aed562efd0b`, `136` decisions: `90` represented + `46` excluded, `90` removal tests), reproduced Builder byte-for-byte across all 9 projected files, passed `mechanical_audit.py --check` (`status: structural_checks_passed`, `snapshot: 9c5f5050…`, saved at [projected_audit_report.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0120/r01/projected_audit_report.json) `sha256:1b19a1de…`), and passed `verify_bundle` **21/21** preconditions (`69` Reviewer tests + `8` `test_shadowdark_0120.py` passed).
- **Published create-only (staged schema-validated):**
  - [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0120-r01-r01.yaml) `sha256:71edc456be83648414763cec7262f4976454bf44f03302707429c169d76fc6e0`
  - [Approved CSV](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0120-r01-r01.edges.csv) `sha256:56e7574fbc5c57c864a53ce9771bb7623df6c91b6faceedcbef30462ad269d80`
  - [Approved manifest](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0120-r01-r01.yaml) `sha256:7037168fcbb6b4b61adb293adcc1e630daffdc539213568dc74da3bbd2acc65d`

### Entry 071 — 2026-12-21 — Independent Integrator published G04–G09 & Sinking migration (`INT-20261221-002`)

- **Role & scope:** Fresh history-free Integrator (`integrator-0120-independent`) applying [APPROVED-GUP-MIG-DEC-2026-0120-r01-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0120-r01-r01.yaml) against `INT-20261221-001`.
- **Published records:**
  - [Manifest](rulesets/shadowdark/manifests/INT-20261221-002.json) `sha256:33b25f18ed3ef5851796ab899071dac0d54cf6e2e523984a370c8fc3378704fb`
  - [Validation](rulesets/shadowdark/reports/INT-20261221-002.validation.json) `sha256:5b05e7e7cae2134b09211b38b1807cb8daeeaf39d29eb311c970a290f64d6310`
  - [Diff](rulesets/shadowdark/reports/INT-20261221-002.diff.md) `sha256:151ef951f32e8aefbb63ea9af8f4362075039f294a8609f7836e31a4df07689c`
  - [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261221-002-APPROVED-GUP-MIG-DEC-2026-0120-r01-r01.json) `sha256:ada6bb4ff9654cc4a5aed480837048af332279c7dba1fdbfa0ce3d7f7d9c30f2`
  - [Rollback snapshot](build/snapshots/INT-20261221-002/) (13/13 backups verified against `INT-20261221-001`)
- **Integration tooling & tests:** Added [release_0120.py](tooling/integrator/src/adnd1e_integrator/release_0120.py), wired `--dec-0120` into [release_cleanup.py](tooling/integrator/src/adnd1e_integrator/release_cleanup.py) and [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py), and updated [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py) (`rule_whirlpool` -> `(757, 1945)`).
- **Rehearsal, rollback & transactional commit:** Two isolated rehearsals produced **13/13 byte-identical data checksums** (`21/21` preconditions, `76` staged tests passed / `6` skipped, staged `mechanical_audit.py --check` passed); injected post-rebuild failure restored every input cleanly before live commit.
- **Live post-integration state verified:**
  - Applied `6` compare-and-swap row repairs (`6/6` retired IDs absent from canonical graph and all 4 link sidecars; `1,917` untouched rows preserved byte-equivalent in relative order) + `22` additions + `1` activation (`monster_kraken`) + `2` new ordinary registrations (`rule_whirlpool`, `rule_skorgalds_grave`) → Graph 1.3 now has **1,945** assertions, **757** canonical nodes, **1,051** registry rows (`28` touched endpoints refreshed; `item_weapon` & `spell_control_water` registry gaps preserved).
  - Rebuilt all 4 book link sets (`SD=1,425`, `CS1=184`, `CS2=169`, `CS3=167`) and `assertion_evidence.jsonl` (`45` records for `12` shared assertions, `sha256:c1361606…`). Verified **13/13** live release hashes, **13/13** rollback snapshot hashes against `INT-20261221-001`, `retrieval.py check` OK, live `mechanical_audit.py --check` (`status: structural_checks_passed`, exact snapshot `9c5f50508471b0b2319d454a227177e5c5ebb2524d635ad7abfd67b8af6f90a5`, `13` passages, `355` reconciled findings, `90` removal tests), `58` Focus + `20` Luck Token passages across all 15 book combinations, `30` tier + `6` duration lookups, and `SD-013` (`7` `OVERRIDES`).
  - `local-rag/build_database.py preflight` passed on `INT-20261221-002` (`757` entities, `1,945` assertions, `1,162` passages, `45` evidence records, `1,939` selected citations, `0` citation defects, `0` semantic warnings).
  - **Tests:** Shared `tooling/tests` **125** passed (`6` skipped), Reviewer **69** passed (`20` skipped), `local-rag` importer **6/6** passed, `test_canonical` Shadowdark round-trip **1/1** passed — **0** failures.
  - **Queue:** `scan_agent_queues.py --json` confirmed `APPROVED-GUP-MIG-DEC-2026-0120-r01-r01` is `INTEGRATOR-CONSUMED` (`LegacyInference: false`), `0` diagnostics on `0120`/`INT-20261221-002`, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors).
- **Next owner — Analyst:** Relay is clear against [INT-20261221-002.json](rulesets/shadowdark/manifests/INT-20261221-002.json) (`sha256:33b25f18…`). Ready for owner `git push`.

### Entry 072 — 2026-12-21 — Independent validation of Shadowdark INT-20261221-002

**Passed.** The [integration manifest](rulesets/shadowdark/manifests/INT-20261221-002.json) matches [DEC-2026-0120](rulesets/shadowdark/escalations/decisions/DEC-2026-0120.yaml). All 13 live files, 13 rollback files and 32 decision evidence pins verified. The six replacements and 22 additions match the approved package. The other 1,917 rows retained their bytes and relative order. All 1,945 assertions matched their book links. All 45 shared evidence records retained their content apart from the snapshot hash.

- GUP, review, approval and integration schemas passed. The Shadowdark queue shows the approval consumed. The focused scan retained 26 diagnostics including 18 lineage errors, none tied to this integration.
- Mechanical coverage passed for 13 passages, 355 reconciled findings and 90 removal tests. Shadowdark regression tests had 70 passes and six skips. LadybugDB preflight reported 1,162 passages, zero citation defects and zero semantic warnings. No database rebuild was performed.
- **Registry follow-up.** Recounting incoming plus outgoing edges confirmed all 757 canonical node degrees. Of the 223 registry mismatches in the preceding snapshot, this migration corrected `item_shield` and introduced none. All 28 touched endpoints agree. The [222 remaining discrepancies](reports/SHADOWDARK_REGISTRY_DEGREES_INT-20261221-002.csv) include old and current values. CSV SHA-256 `87b0b4bb0e94027b6ffda05119a4ec51739bab91c0d3634a1fb5fae7d5f04a6d`. The two missing registrations, `item_weapon` and `spell_control_water`, are separate from that count.
- **Publication follow-up.** Before this documentation update, Git reported 16 modified and 19 untracked entries. The previous clean-tree statement was incorrect. No commit or push was performed during validation.

### Entry 073 — 2026-12-21 — Independent Analyst G02 & G03 Five-Table Split Audit (`INT-20261221-002`)

- **Role & scope:** Fresh history-free Analyst (`analyst-table-split-independent`, `shadowdark/sd`, Constitution `1.9` + Mechanical Coverage `1.0`) auditing Section 1 **G02 & G03: Five Ambiguous Table Identities (`table_split_proposal`)** (`tbl_wind` across `CS2 p. 32`/`CS3 p. 38`, and `tbl_low/mid/high/epic_stakes` across `SD p. 95`/`CS2 p. 21`) plus a full-corpus check of all `247` Shadowdark table nodes (`229` canonical + `18` degree-0 registry; `0` other ambiguous tables found) against [INT-20261221-002](rulesets/shadowdark/manifests/INT-20261221-002.json) (`sha256:33b25f18…`).
- **Published create-only (staged-validated against `artifact-envelope.schema.json`):**
  - [ESC-2026-12-22T04.35.14.420Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T04.35.14.420Z.yaml) `sha256:6e7a9928ae9effeaa462e320fdeb57c8e8fb04bfc9087af7708153ac22614ddd`
  - [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T04.35.14.420Z/scope.txt) `sha256:1b0a0288cf4ce2298bdd87712b7111c2c7c8190bfff4baeaf87fd5a349ae33a0` (`8` passages: `SD` 1, `CS2` 5, `CS3` 2)
  - [analyst.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T04.35.14.420Z/analyst.json) `sha256:4068f1cacb1f5c88d855bb026f89c8644c9991d44c71a3ffcdfa034f2e5d2f68` (`88` unique effect-by-effect findings, `156/156` nonblank lines covered, `source_snapshot: dbcd8882…`)
- **Proposed scope (Option A recommended) & Architect questions (`DEC-2026-0121`):**
  - **25 exact 18-column compare-and-swap redirects** (`4` core SD, `13` CS2, `8` CS3 — all `24` preview redirects plus live post-preview row `L1924` `tbl_wind TRIGGERS rule_sinking` from `INT-20261221-001`), replacing `5` retired ambiguous table IDs with **10** activity-specific IDs (`tbl_desert_wind`, `tbl_sea_wind`, `tbl_gambling_{low,mid,high,epic}_stakes`, `tbl_pit_fight_{low,mid,high,epic}_stakes`; `0` collisions; `0` retired IDs in `assertion_evidence.jsonl`; `1,920` untouched IDs preserved). Plain unweighted 2-hop traversal post-split matches pre-split `retrieval.table_paths` 1-for-1 (`7` sea, `4` desert, `0` gambling, `4` pit-fighting).
  - **5 Architect questions (`Q1`–`Q5`):** Q1 (approve 10 IDs/labels & 25 redirects + no `identity_redirects.yaml` entry for 1-to-2 splits), Q2 (registry disposition of 5 retired IDs: remove 5 rows -> `1,056` [`Q2-a` recommended] vs retain at `degree: 0` -> `1,061` [`Q2-b`]; canonical nodes `757 -> 762` in both), Q3 (`5` CS2 Pit Fighting stakes reward gaps — `4` treasure-table rolls + `1` djinni `spell_wish` — Option A pure 25-redirect split [`1,945` assertions, recommended] vs Option B include `+5` additions [`1,950` assertions]), Q4 (coordinated updates to `retrieval.py`, `test_shadowdark_remediation.py`, `test_november6_audit_regressions.py`), Q5 (confirm full corpus-wide closure of Section 1 `G02`/`G03`).
- **Verification:** `mechanical_audit.py --summary` passed (`8` passages, `156` nonblank lines, `66` candidate lines, `0` citation failures); all 29 evidence pins verified; `0` key collisions/duplicates/self-loops; `scan_agent_queues.py --json` confirmed `ARCHITECT-ESC` `ready` for `ESC-2026-12-22T04.35.14.420Z`, `0` diagnostics on the escalation, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors). Canonical files and registries untouched.
- **Next owner — Architect (Codex):** Decide [ESC-2026-12-22T04.35.14.420Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T04.35.14.420Z.yaml) as `DEC-2026-0121`. Relay paused pending Architect Decision.

### Entry 074 — 2026-12-21 — Architect approved the G02/G03 table split

- Published [DEC-2026-0121](rulesets/shadowdark/escalations/decisions/DEC-2026-0121.yaml) (`sha256:8ddc2e61b6cec9dc8ed66d37ed6d333e3cc77385a06cdc9026684e579618796f`) and preserved [the Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T04.35.14.420Z.yaml) unchanged.
- Approved 25 endpoint replacements, including L1924. Retire five ambiguous table IDs from active nodes and registry and introduce ten activity-specific IDs. No unconditional aliases. Expect 1,945 assertions, 762 canonical nodes and 1,056 registry rows after integration. Live data remains at `INT-20261221-002`.
- Both schemas passed. Verified 30 evidence checksums, 13 release files, source replay, all 25 before images and ID pairs, and exact two-hop path equivalence across 15 book combinations in memory. Desert travel has four Wind paths and three Temperature paths. Shadowdark queue diagnostics unchanged.
- The five IDs are the only cross-book tables among 247 registered tables. Close G02/G03 after integration tests pass. This check cannot exclude same-book homonyms or certify inactive tables.
- The original 88 findings already distinguish the 25 changes and five deferred effects. No new Analyst inventory required. Keep the independent reader isolated from the proposal and decision until their source inventory is sealed.

### Entry 075 — 2026-12-22 — Independent Builder published `GUP-MIG-DEC-2026-0121-r02` & Q4 tooling

- **Role & scope:** Fresh history-free Builder (`builder-0121-independent`, zero access to `reviewer.json`) implementing [DEC-2026-0121](rulesets/shadowdark/escalations/decisions/DEC-2026-0121.yaml) (`sha256:8ddc2e61…`) against `INT-20261221-002`.
- **Create-only revision note:** Initial `GUP-MIG-DEC-2026-0121-r01` embedded 4 temp-path `edge_link_report.json` hashes caught on dry-run reproduction; per create-only immutability, `r01` was preserved untouched as superseded history and clean successor **`GUP-MIG-DEC-2026-0121-r02`** (`revision: 2`, `supersedes: GUP-MIG-DEC-2026-0121-r01`) was published reproducing all 4 files byte-for-byte.
- **Builder-owned tooling & tests:** Updated [retrieval.py](tooling/common/shadowdark/retrieval.py) (dual pre-split/post-split support, single-book enforcement on the 10 split IDs, fail-closed rejection of retired/mixed/partial states and unqualified retired lookups) and [test_shadowdark_remediation.py](tooling/tests/test_shadowdark_remediation.py); added [shadowdark_0121.py](tooling/builder/src/adnd1e_builder/shadowdark_0121.py) and [test_shadowdark_0121.py](tooling/tests/test_shadowdark_0121.py) (`8/8` passing; `972` Builder tests + `134` `tooling/tests` passing; live `INT-20261221-002` `retrieval.py check` passing).
- **Published create-only (`GUP-MIG-DEC-2026-0121-r02`, both GUP schemas passed):**
  - [GUP manifest](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0121-r02.yaml) `sha256:4892fded608b854d386a1fb5a0ba0b9a5a19f99f88bb9a08094c6ba34fdfa0cb`
  - [GUP edges CSV](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0121-r02.edges.csv) `sha256:bc291ccb74c2d7117527abf3095b038fdb0d07e8f06776900eace3d94d67e6c9` (`25` compare-and-swap redirects)
  - [Validation report](build/reports/GUP-MIG-DEC-2026-0121-r02.validation.json) `sha256:cc1c7a93908a2c75f1acb7cb0fb1553140fd4caa2dff0dc5e7876ad2e2d311a4`
  - [25-row comparison & retirement manifest](build/reports/GUP-MIG-DEC-2026-0121-r02.repairs.json) `sha256:d666a5bae49b79a553dbd28e57e4b66367484b196fb1c882ffe6fabe5ce584e7`

### Entry 076 — 2026-12-22 — Independent Blind Reader & Graph Reviewer approved `GUP-MIG-DEC-2026-0121-r02`

- **Independent blind reading:** Fresh isolated subagent (`reviewer-blind-0121-independent`) read only `contracts/MECHANICAL_COVERAGE.md`, [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T04.35.14.420Z/scope.txt), and the 8 passages in `passages.jsonl` (zero exposure to `DEC-2026-0121`, `analyst.json`, GUP, or graph data) and sealed [reviewer.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T04.35.14.420Z/reviewer.json) (`sha256:d67b198db2f12e0cb3506597538f98e1a52d31670baf9055be2792292facf2d9`, `193` findings across `156/156` nonblank lines, `sealed_utc: 2026-12-22T04:51:19Z` prior to Builder completion).
- **Independent Graph Reviewer reconciliation & test update:** Fresh history-free Graph Reviewer (`reviewer-0121-independent`) reconciled all `281` combined findings (`88` Analyst + `193` blind Reader) into [resolution.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T04.35.14.420Z/resolution.json) (`sha256:da7c034f90040e8af66a1120c7195efd2a0e3633e04df050cf537d658d38c733`, `41` represented + `47` excluded, `41` removal tests, all `5` deferred CS2 p. 21 reward findings individually preserved `out_of_scope`), reproduced all 9 projected file hashes byte-for-byte, passed `mechanical_audit.py --check` (`status: structural_checks_passed`, `snapshot: fc16c5c5…`, saved at [projected_audit_report.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T04.35.14.420Z/projected_audit_report.json) `sha256:dc7c5f26…`), updated Reviewer-owned [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py) (`tbl_sea_wind` -> `(762, 1945)`), reviewed `retrieval.py` & `test_shadowdark_remediation.py`, and passed `verify_bundle` **21/21** preconditions (`69` Reviewer tests + `8` `0121` + `15` remediation passed).
- **Published create-only (staged schema-validated):**
  - [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0121-r02-r01.yaml) `sha256:426730f46c4ff1fd5178dba1d644408a601111a0e797c2274cb53c4bb43096f8`
  - [Approved CSV](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0121-r02-r01.edges.csv) `sha256:bc291ccb74c2d7117527abf3095b038fdb0d07e8f06776900eace3d94d67e6c9`
  - [Approved manifest](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0121-r02-r01.yaml) `sha256:321ac5989bd39dd0339bd1c96f1c1bb7c9253c8321c11f286e99693067a05f58`

### Entry 077 — 2026-12-22 — Independent Integrator published Five-Table Split (`INT-20261222-001`, G02/G03 Closed)

- **Role & scope:** Fresh history-free Integrator (`integrator-0121-independent`) applying [APPROVED-GUP-MIG-DEC-2026-0121-r02-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0121-r02-r01.yaml) against `INT-20261221-002`.
- **Published records:**
  - [Manifest](rulesets/shadowdark/manifests/INT-20261222-001.json) `sha256:69924718d9daf0ecfa97b63ba4160cc521cbce8689b4a663c4390b0aae229ace`
  - [Validation](rulesets/shadowdark/reports/INT-20261222-001.validation.json) `sha256:e826bb13e8f5fa35eab2b72768fd981cc52821b9bab4a4696aa4763d99075632`
  - [Diff](rulesets/shadowdark/reports/INT-20261222-001.diff.md) `sha256:e5970123edf506a34524c855b7928f2764b3c0ed408c4b7a7e7114af0adda3c6`
  - [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261222-001-APPROVED-GUP-MIG-DEC-2026-0121-r02-r01.json) `sha256:387d2dc543718d5b47b1bddb1a495300dff54018ab0baccd81de496c56a65e25`
  - [Rollback snapshot](build/snapshots/INT-20261222-001/) (13/13 backups verified against `INT-20261221-002`)
- **Integration tooling & tests:** Added [release_0121.py](tooling/integrator/src/adnd1e_integrator/release_0121.py), wired `--dec-0121` into [release_cleanup.py](tooling/integrator/src/adnd1e_integrator/release_cleanup.py), [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py), and [records.py](tooling/integrator/src/adnd1e_integrator/records.py) (`node_retirements` support), and updated [test_shadowdark_0119.py](tooling/tests/test_shadowdark_0119.py) (`degree(tbl_desert_wind) + degree(tbl_sea_wind) >= 13` post-split while keeping pre-split check intact).
- **Rehearsal, rollback & transactional commit:** Two isolated rehearsals produced **13/13 byte-identical data checksums** matching all 9/9 Builder/Reviewer projected hashes (`21/21` preconditions, `78` staged tests passed / `7` skipped, staged `mechanical_audit.py --check` passed); injected post-rebuild failure restored every input cleanly before live commit.
- **Live post-integration state verified:**
  - Applied `25` compare-and-swap table-ID redirects (`25/25` retired assertion IDs and `5/5` retired table IDs absent from canonical graph, registry, and all 4 link sidecars; `1,920` untouched rows preserved byte-equivalently; `0` additions; `identity_redirects.yaml` untouched) and registered `10` activity-specific table IDs → Graph 1.3 now has **1,945** assertions, **762** canonical nodes (`234` active tables), **1,056** registry rows (`252` registered tables; `item_weapon` & `spell_control_water` gaps preserved). **Section 1 `G02`/`G03` closed.**
  - Rebuilt all 4 book link sets (`SD=1,425`, `CS1=184`, `CS2=169`, `CS3=167`) and `assertion_evidence.jsonl` (`45` records for `12` shared assertions, `sha256:ae0ab3e1…`). Verified **13/13** live release hashes, **13/13** rollback snapshot hashes against `INT-20261221-002`, `retrieval.py check` OK (`has_integrated_table_split() == True`, exact plain 2-hop equivalence across all 15 nonempty book combinations), live `mechanical_audit.py --check` (`status: structural_checks_passed`, exact snapshot `fc16c5c5a12b9884a7ec8e2be82c5b03bfbf249e6bb8bcebb719ed0ba59b8472`, `8` passages, `281` reconciled findings, `41` removal tests), `58` Focus + `20` Luck Token passages, `30` tier + `6` duration lookups, and `SD-013` (`7` `OVERRIDES`).
  - `local-rag/build_database.py preflight` passed on `INT-20261222-001` (`762` entities, `1,945` assertions, `1,162` passages, `45` evidence records, `1,939` selected citations, `0` citation defects, `0` semantic warnings).
  - **Tests:** Shared `tooling/tests` **127** passed (`7` skipped), Reviewer **69** passed (`20` skipped), `local-rag` importer **6/6** passed, `test_canonical` Shadowdark round-trip **1/1** passed — **0** failures.
  - **Queue:** `scan_agent_queues.py --json` confirmed `APPROVED-GUP-MIG-DEC-2026-0121-r02-r01` is `INTEGRATOR-CONSUMED` (`LegacyInference: false`), `0` diagnostics on `0121`/`INT-20261222-001`, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors).
- **Next owner — Analyst:** Relay is clear against [INT-20261222-001.json](rulesets/shadowdark/manifests/INT-20261222-001.json) (`sha256:69924718…`), with the 5 deferred CS2 p. 21 Pit Fighting reward findings tracked for follow-up.

### Entry 078 — 2026-12-22 — Independent validation of Shadowdark INT-20261222-001

**Passed. G02/G03 closed.** Verified [INT-20261222-001](rulesets/shadowdark/manifests/INT-20261222-001.json) against [DEC-2026-0121](rulesets/shadowdark/escalations/decisions/DEC-2026-0121.yaml) and the approved r02 CSV. Manifest SHA-256 `69924718d9daf0ecfa97b63ba4160cc521cbce8689b4a663c4390b0aae229ace`.

- All 30 decision evidence checksums, 13 live files and 13 rollback files matched. All 25 replacements matched the full before and after rows and retained their passage IDs. The other 1,920 rows were byte-identical. Verified all 1,945 links, 45 shared records and 762 canonical node degrees.
- Plain graph joins matched the prior guarded lookup and live retrieval across all 15 book combinations. Sea and desert wind stay separate. All four Pit Fighting paths reach carousing and no gambling path does.
- Live Shadowdark suite ran 78 tests with seven skips. All seven split projection tests passed separately against an isolated restoration of the prior release, including package reproduction and individual reversions. All six importer tests passed. Preflight found no citation defects or semantic warnings. No database rebuild.
- Mechanical coverage passed for eight passages, 281 reconciled findings and 41 removal tests. All four artifact schemas passed. The queue confirms r02 consumed with no related diagnostics. Entry 072’s 222 registry discrepancies and two missing registrations remain unchanged. Publication is still pending.
- **Next owner — Analyst.** Recheck the manifest and carry the five deferred CS2 p. 21 finding IDs from DEC-2026-0121 into one reward audit. Preserve the negative gambling test.

### Entry 079 — 2026-12-22 — Independent Analyst CS2 p. 21 Pit Fighting Rewards Audit (`INT-20261222-001`)

- **Role & scope:** Fresh history-free Analyst (`analyst-cs2-pit-rewards-independent`, `shadowdark/sd`, Constitution `1.9` + Mechanical Coverage `1.0`) auditing the 5 deferred **CS2 p. 21 Pit Fighting stakes rewards** (`DEC-2026-0121` Q3-a backlog) across the 4 CS2 Pit Fighting stakes passages against [INT-20261222-001](rulesets/shadowdark/manifests/INT-20261222-001.json) (`sha256:69924718…`), with `SD p. 95` (`wizards-and-thieves`) pinned in evidence and negative-isolation tests.
- **Published create-only (staged-validated against `artifact-envelope.schema.json`):**
  - [ESC-2026-12-22T15.23.37.003Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T15.23.37.003Z.yaml) `sha256:78b00fea5fe0a67a2f4be16c7bf517ad347f39784c3e16113f87c35e878259b2`
  - [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T15.23.37.003Z/scope.txt) `sha256:715bc9e89c8695fe734fc8af3f7be035e3313f31f53a2e57bf81c796ace326a8` (`4` CS2 p. 21 passages)
  - [analyst.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T15.23.37.003Z/analyst.json) `sha256:356e8b64e09aa594a2cd50af8b08aac311ec12ed43686c9e8e0cac2ceebe47c1` (`48` unique effect-by-effect findings, `66/66` nonblank lines covered, `source_snapshot: 56652a0e…`, preserving all 5 `DEC-2026-0121` deferred finding IDs verbatim plus separate `a_pfe_djinni_granter_context`)
- **Proposed scope (Option A recommended) & Architect questions (`DEC-2026-0122`):**
  - **Option A (Recommended — `5` optional CS2 additions, `0` new/retired nodes -> `1,950` assertions, `762` nodes, `1,056` registry rows):** `tbl_pit_fight_{low,mid,high,epic}_stakes RESOLVED_BY tbl_treasure_{0_3,4_6,7_9,10_plus}` (`aspect: treasure reward`, `condition: when won`, `governs/derived`) + `tbl_pit_fight_epic_stakes TRIGGERS spell_wish` (`aspect: wish reward`, `condition: when won`, `enables/read` or `neutral/read` per `L388`).
  - **Option B (`6` additions -> `1,951` assertions):** Option A plus `tbl_pit_fight_epic_stakes TRIGGERS monster_djinni` (`aspect: wish granter`; note `monster_djinni` is already active at `degree: 1` via `L386`).
  - **5 Architect questions (`Q1`–`Q5`):** Q1 (approve 4 optional CS2 `RESOLVED_BY` links to Core `tbl_treasure_*`), Q2 (`TRIGGERS spell_wish` polarity `enables/read` vs `neutral/read` + Option A `monster_djinni` `mention_only` vs Option B `TRIGGERS monster_djinni`), Q3 (confirm keeping non-stakes CS2 pp. 20–21 Pit Fighting items `out_of_scope` follow-up and `SD p. 95` as negative-isolation test), Q4 (confirm zero `retrieval.py` changes and approve test updates in `test_november6_audit_regressions.py` + `test_shadowdark_remediation.py`), Q5 (confirm pure additive invariants).
- **Verification:** `mechanical_audit.py --summary` passed (`4` passages, `66` nonblank lines, `22` candidate lines, `0` citation failures); projected `link_book_edges("cs2")` linked `174/174` (Option A) & `175/175` (Option B) with `0` defects/warnings; across all `15/15` book combinations `rule_wizards_and_thieves` has `0` 2-hop paths and `tbl_pit_fight_stakes` has `9` (Option A) / `10` (Option B) when CS2 is enabled (`0` when disabled) with exact `plain == retrieval.table_paths()` equivalence; `validate_artifact.py` passed; `scan_agent_queues.py --json` confirmed `ARCHITECT-ESC` `ready` for `ESC-2026-12-22T15.23.37.003Z`, `0` diagnostics on the escalation, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors). Canonical files and registries untouched.
- **Next owner — Architect (Codex):** Decide [ESC-2026-12-22T15.23.37.003Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T15.23.37.003Z.yaml) as `DEC-2026-0122`. Relay paused pending Architect Decision.

### Entry 080 — 2026-12-22 — Architect approved CS2 Pit Fighting rewards

[DEC-2026-0122](rulesets/shadowdark/escalations/decisions/DEC-2026-0122.yaml) `sha256:4bb95e5e8a60ed3daadbabcaff05cadf984d3a82ccbc30ed68337308796687c3` approves Option A. The [Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T15.23.37.003Z.yaml) moved unchanged to decided.

- Four treasure results use the Core tables. The epic prize enables Wish. The djinni identifies the provider without triggering a separate encounter. Eight non-stakes findings remain for later Analyst assessment.
- Both schemas and 33 input digests passed. The scoped baseline audit found zero citation failures on 66 nonblank lines across four passages. In memory, the five additions yielded 1,950 unique assertions. Plain joins through tables matched retrieval in all 15 book combinations. Pit Fighting returned nine paths with CS2 and zero without it. Wizards and Thieves returned zero throughout.
- Live data remains at `INT-20261222-001`. Independent coverage review and integration remain outstanding.

### Entry 081 — 2026-12-22 — Independent Builder published `GUP-MIG-DEC-2026-0122-r01`

- **Role & scope:** Fresh history-free Builder (`builder-0122-independent`, zero access to `reviewer.json`) implementing [DEC-2026-0122](rulesets/shadowdark/escalations/decisions/DEC-2026-0122.yaml) (`sha256:4bb95e5e…`) against `INT-20261222-001`.
- **Builder tooling & tests:** Added [shadowdark_0122.py](tooling/builder/src/adnd1e_builder/shadowdark_0122.py) and [test_shadowdark_0122.py](tooling/tests/test_shadowdark_0122.py), and updated [test_shadowdark_remediation.py](tooling/tests/test_shadowdark_remediation.py) (`retrieval.py` and `rules_retrieval.py` untouched per Q4). Verified all 34 Decision pins, `5` optional CS2 additions in listed order (`0` new/retired nodes, `9` affected endpoints, `174` CS2 links, `45` shared evidence records), `972` Builder tests + `135` `tooling/tests` passing, and exact byte-for-byte reproduction on first try (`snapshot: d41f05a7…`).
- **Published create-only (both GUP schemas passed):**
  - [GUP manifest](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0122-r01.yaml) `sha256:8c794f08f7bbebdb7f536fa68dae84b889c507f13dadde6a5ebb68875546dd30`
  - [GUP edges CSV](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0122-r01.edges.csv) `sha256:410f73d60cba26f2b63b883b83db54022839f0da9159c4888f0b69d8073b24cc` (`5` optional CS2 rows)
  - [Validation report](build/reports/GUP-MIG-DEC-2026-0122-r01.validation.json) `sha256:7af29449f0df2be956cb98fe3a5c98de43bf48f85409456168ad5a32b1230acd`

### Entry 082 — 2026-12-22 — Independent Blind Reader & Graph Reviewer approved `GUP-MIG-DEC-2026-0122-r01`

- **Independent blind reading:** Fresh isolated subagent (`reviewer-blind-0122-independent`) read only `contracts/MECHANICAL_COVERAGE.md`, [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T15.23.37.003Z/scope.txt), and the 4 scoped CS2 p. 21 passages (zero exposure to `DEC-2026-0122`, `analyst.json`, GUP, or graph data) and sealed [reviewer.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T15.23.37.003Z/reviewer.json) (`sha256:652e9bf43dd3f710d9710bdeed80a16bd7ff22d914029065e9b40030d15a8eda`, `91` findings across `66/66` nonblank lines, `sealed_utc: 2026-12-22T15:51:59Z` prior to Builder completion).
- **Independent Graph Reviewer reconciliation & test update:** Fresh history-free Graph Reviewer (`reviewer-0122-independent`) reconciled all `139` combined findings (`48` Analyst + `91` blind Reader) into [resolution.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T15.23.37.003Z/resolution.json) (`sha256:73dc7fd09f0247e77bf11d183c59420f3fa7e9a5df1d327814d612d1367f7ccb`, `18` represented + `34` excluded, `18` removal tests; `a_pfe_djinni_granter_context` preserved `mention_only`; all `8` non-stakes bout/twist findings preserved `out_of_scope`), reproduced all `9/9` projected file hashes byte-for-byte, passed `mechanical_audit.py --check` (`status: structural_checks_passed`, `snapshot: d41f05a7…`, saved at [projected_audit_report.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-22T15.23.37.003Z/projected_audit_report.json) `sha256:789069ce…`), updated Reviewer-owned [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py) (detecting low-stakes treasure addition -> `(762, 1950)` and rejecting partial states), and passed `verify_bundle` **20/20** preconditions (`70` Reviewer tests + `23` Builder/remediation tests passed).
- **Published create-only (staged schema-validated):**
  - [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0122-r01-r01.yaml) `sha256:1e01c243080aac049cffb128550a8a0ea6f28dc6447a7af8c57976e280e0d4fb`
  - [Approved CSV](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0122-r01-r01.edges.csv) `sha256:410f73d60cba26f2b63b883b83db54022839f0da9159c4888f0b69d8073b24cc`
  - [Approved manifest](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0122-r01-r01.yaml) `sha256:036453574d05276ee90d755c32dec3c116b33a0be3fcd2973be0e9e1d0a40b59`

### Entry 083 — 2026-12-22 — Independent Integrator published CS2 p. 21 Pit Fighting Rewards (`INT-20261222-002`)

- **Role & scope:** Fresh history-free Integrator (`integrator-0122-independent`) applying [APPROVED-GUP-MIG-DEC-2026-0122-r01-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0122-r01-r01.yaml) against `INT-20261222-001`.
- **Published records:**
  - [Manifest](rulesets/shadowdark/manifests/INT-20261222-002.json) `sha256:1514c5e6b5e93913f2ae173f60478a4ea961526201cb6905996e2c8c70804504`
  - [Validation](rulesets/shadowdark/reports/INT-20261222-002.validation.json) `sha256:f1a8150f683374783986bc786748abd33a0404ca12f4bc695862627168cd2010`
  - [Diff](rulesets/shadowdark/reports/INT-20261222-002.diff.md) `sha256:197d90c8821b0a83c1e68797a0500f63dbf880cf23515a13c338109bb0588d7b`
  - [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261222-002-APPROVED-GUP-MIG-DEC-2026-0122-r01-r01.json) `sha256:20c24db010837effe4d29ce57f044ea16af095fdc1d96a776af9aae68c6c4b08`
  - [Rollback snapshot](build/snapshots/INT-20261222-002/) (13/13 backups verified against `INT-20261222-001`)
- **Integration tooling:** Added [release_0122.py](tooling/integrator/src/adnd1e_integrator/release_0122.py) and wired `--dec-0122` into [release_cleanup.py](tooling/integrator/src/adnd1e_integrator/release_cleanup.py) and [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py) (`retrieval.py`, `rules_retrieval.py`, and existing `test_shadowdark_*.py` untouched).
- **Rehearsal, rollback & transactional commit:** Two isolated rehearsals produced **13/13 byte-identical data checksums** matching all 9/9 Builder/Reviewer projected hashes (`20/20` preconditions, `80` staged tests passed / `8` skipped, staged `mechanical_audit.py --check` passed); injected post-rebuild failure restored every input cleanly before live commit.
- **Live post-integration state verified:**
  - Appended `5` optional CS2 additions in listed order (preserving all `1,945` original rows byte-for-byte in exact order; `0` new/retired nodes) → Graph 1.3 now has **1,950** assertions, **762** canonical nodes, **1,056** registry rows (`9` affected endpoints refreshed; Core degrees, `monster_djinni`, `identity_redirects.yaml`, and `item_weapon`/`spell_control_water` gaps preserved).
  - Rebuilt all 4 book link sets (`SD=1,425`, `CS1=184`, `CS2=174`, `CS3=167`) and `assertion_evidence.jsonl` (`45` records for `12` shared assertions, `sha256:1c858cfc…`). Verified **13/13** live release hashes, **13/13** rollback snapshot hashes against `INT-20261222-001`, `retrieval.py check` OK, live `mechanical_audit.py --check` (`status: structural_checks_passed`, exact snapshot `d41f05a7fafe99abb0a61252ecbc0834e84193f9145ebf5d65f0886e60302052`, `4` passages, `139` reconciled findings, `18` removal tests), exact 15-book-combo plain vs `table_paths()` vs `RulesRetrievalEngine` parity (`0` gambling paths; `9` Pit Fighting paths in all 8 CS2 sets, `0` in 7 non-CS2 sets; `0` `monster_djinni` paths), `58` Focus + `20` Luck Token + `L1924` Tempest sinking + `30` tier + `6` duration lookups, and `SD-013` (`7` `OVERRIDES`).
  - `local-rag/build_database.py preflight` passed on `INT-20261222-002` (`762` entities, `1,950` assertions, `1,162` passages, `45` evidence records, `1,944` selected citations, `0` citation defects, `0` semantic warnings).
  - **Tests:** Shared `tooling/tests` **129** passed (`8` skipped), Reviewer **70** passed (`20` skipped), `local-rag` importer **6/6** passed, `test_canonical` Shadowdark round-trip **1/1** passed — **0** failures.
  - **Queue:** `scan_agent_queues.py --json` confirmed `APPROVED-GUP-MIG-DEC-2026-0122-r01-r01` is `INTEGRATOR-CONSUMED` (`LegacyInference: false`), `0` diagnostics on `0122`/`INT-20261222-002`, unchanged repo totals (`103` diagnostics, `37` pre-existing lineage errors).
- **Next owner — Analyst:** Relay is clear against [INT-20261222-002.json](rulesets/shadowdark/manifests/INT-20261222-002.json) (`sha256:1514c5e6…`), with the 8 tracked non-stakes CS2 Pit Fighting bout/twist findings (`deferred_to_analyst`) and deferred Shadowdark registry degree cleanup available for selection.

### Entry 084 — 2026-12-22 — Independent validation of Shadowdark INT-20261222-002

**Passed.** [INT-20261222-002](rulesets/shadowdark/manifests/INT-20261222-002.json) matches [DEC-2026-0122](rulesets/shadowdark/escalations/decisions/DEC-2026-0122.yaml) and the approved r01 CSV. Manifest SHA-256 `1514c5e6b5e93913f2ae173f60478a4ea961526201cb6905996e2c8c70804504`.

- Verified all 34 decision evidence checksums, 13 live files and 13 rollback files. All 1,945 earlier assertion rows remain byte-identical. The five additions match their approved IDs and source passages. All 1,950 links and 45 shared records checked out. Only the nine affected endpoints changed degree.
- In all eight book combinations that include CS2, Pit Fighting reaches four carousing bonuses, four treasure lookups and one epic Wish. The seven combinations without CS2 yield none. Gambling reaches none of these rewards. Each individual removal was detected.
- The live mechanical audit matched the recorded snapshot with four passages, 139 reconciled findings and 18 removal tests. All four artifact schemas passed. The Shadowdark suite ran 80 tests with eight skips. All six migration tests passed separately in an isolated copy restored from the rollback snapshot, including exact GUP reproduction. The targeted Reviewer regression and all six importer tests passed. Preflight reported zero citation defects and zero semantic warnings. No database rebuild.
- The queue confirms consumption with no new Shadowdark diagnostics. Entry 072's 222 degree discrepancies and the two missing registrations are unchanged. Owner publication remains pending.
- **Next owner — Analyst.** Verify the above manifest hash before selecting one packet. All eight CS2 bout and twist findings remain intact in `release.deferred_to_analyst`. No new packet started.

### Entry 085 — 2026-12-22 — CS2 Pit Fighting bouts and twists, Analyst audit

[ESC-2026-12-22T16.55.48.346Z](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T16.55.48.346Z.yaml) SHA-256 `4dc6be37f07f6d39518353fa8cd1a65635172404001dfbd14018abd29d2e8f2e` preserves all eight INT-20261222-002 deferred IDs. The [inventory](books/shadowdark/cs2/artifacts/evidence/ESC-2026-12-22T16.55.48.346Z/analyst.json) accounts for every nonblank line in one passage with 42 findings. The scoped screen found zero citation failures. The staged envelope passed and all 13 pins matched.

**Next owner — Architect.** Recheck the pins and rule on the bounded migration and 17 proposed direct dependencies. The incoming and claimed Markdown agree with the export, but the prior packet manifest checksum differs and CS2 had no signed release at audit time. Return the Decision to Analyst. No new raw claim, GUR or graph edit.

### Entry 086 — 2026-12-22 — CS2 Pit Fighting bouts and twists, Architect ruling

[DEC-2026-0123](rulesets/shadowdark/escalations/decisions/DEC-2026-0123.yaml) SHA-256 `2ca4074ad6defd16c5242179a414d9d62240b488b19c0662b44b00cf093aa02e` resolves the [archived escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T16.55.48.346Z.yaml) unchanged from Entry 085. CS2 Validator r01 matches the audited export byte for byte. The ruling preserves the historical claim and limits the migration to 17 optional additions. The twist supplies each attendee input directly and constrains spell use during the bout. No new identity is needed.

Both YAML preflights passed. The live baseline had zero graph findings. A temporary projection selected the intended passage for all 17 additions. No canonical edits.

**Next owner — Analyst.** Relay the ruling and sealed inventory unchanged to Builder for `GUP-MIG-DEC-2026-0123-r01` after rechecking the evidence pins and `INT-20261222-002`. Preserve blind Reviewer intake.

### Entry 087 — 2026-12-22 — CS2 Pit Fighting bouts and twists, Builder projection

Published [GUP-MIG-DEC-2026-0123-r01](books/shadowdark/cs2/artifacts/gup/GUP-MIG-DEC-2026-0123-r01.yaml) (`sha256:ffdf2b55b2114782de42aeea5c629f860ded03847c93625448561c7e805da01a`), [17 additions](books/shadowdark/cs2/artifacts/gup/GUP-MIG-DEC-2026-0123-r01.edges.csv) (`sha256:a81ea7fecbf8a8246213f5c63806616f78ed34e5084326364fb6bf3c05c0a8c2`) and [validation](build/reports/GUP-MIG-DEC-2026-0123-r01.validation.json) (`sha256:272ea9072a621bcf1120a3dbb5344c5a0ca767c90a2a593f5f93b08db3ba0f2f`) under DEC-2026-0123. Verified the archived escalation, INT-20261222-002, CS2 r01 replay and 42 sealed Analyst findings. The historical manifest mismatch remains documented.

The isolated projection preserves the original 1,950 assertions and yields 1,967 assertions, 762 nodes, 1,056 registry rows and 191 CS2 links. Schema, graph, link and independent removal checks passed across the applicable scopes. The shared regressions ran 17 tests with one skip across all 15 book combinations. The Builder suite ran 972 tests with 39 skipped. Replayed the previous Decision on its isolated baseline with identical output bytes. No live graph edits.

**Next owner — Graph Reviewer.** After independent inventory sealing, reconcile both inventories, reproduce the projection, run the coverage gate and update the Reviewer regression before approval.

### Entry 088 — 2026-12-22 — CS2 Pit Fighting bouts and twists, Graph Reviewer correction

Published [revision-required Review](books/shadowdark/cs2/artifacts/reviews/REV-GUP-MIG-DEC-2026-0123-r01-r01.yaml) (`sha256:4e98889048e813fe475f671b054526172899beec791c2752c44a3bdd12eebf8c`). All 17 assertions passed source and field review. The [projected audit](books/shadowdark/cs2/artifacts/evidence/REV-GUP-MIG-DEC-2026-0123-r01-r01/projected_audit_report.json) reconciled 42 Analyst and 75 blind Reviewer findings with 33 removal tests. All 18 Reviewer regressions passed on both baseline and projection. The shared suite ran 18 tests with two skipped.

**Next owner — Builder.** Publish `GUP-MIG-DEC-2026-0123-r02` against `INT-20261222-002` preserving all rows and order. The one incoming Armor assertion raises canonical degree 29 to 30 and registry degree 14 to 15. The r01 projection incorrectly absorbs historical registry drift. No bundle issued.

### Entry 089 — 2026-12-22 — CS2 Pit Fighting bouts and twists, Builder correction

Published [GUP-MIG-DEC-2026-0123-r02](books/shadowdark/cs2/artifacts/gup/GUP-MIG-DEC-2026-0123-r02.yaml) (`sha256:acb51931a52a9733db4276318df632a9a8db396627cf4015f0e6616b933fdd50`), [unchanged additions](books/shadowdark/cs2/artifacts/gup/GUP-MIG-DEC-2026-0123-r02.edges.csv) (`sha256:a81ea7fecbf8a8246213f5c63806616f78ed34e5084326364fb6bf3c05c0a8c2`) and [validation](build/reports/GUP-MIG-DEC-2026-0123-r02.validation.json) (`sha256:597927f3b148bcb4ca6ff109e7427869b90dda7b05d4b3926d341bc7c28753ad`) in response to [REV-GUP-MIG-DEC-2026-0123-r01-r01](books/shadowdark/cs2/artifacts/reviews/REV-GUP-MIG-DEC-2026-0123-r01-r01.yaml). The successor preserves all 17 approved rows, order and operation index. The registry now adds each incident delta to its own baseline. Armor changes from 14 to 15 in the registry and from 29 to 30 in canonical nodes.

The projected registry SHA-256 `8998595442a33f4053f4e1504874027688ceb1aa58c7a3a9be0c23a317438910` matches an independent update of the baseline bytes. The other eight projected checksums match r01. The shared regression suite ran 18 tests with one skip. The Builder suite ran 972 tests with 39 skipped. No live graph edits.

**Next owner — Graph Reviewer.** Verify the corrected projection and the unchanged assertions against the sealed reconciliation before approval.

### Entry 090 — 2026-12-22 — CS2 Pit Fighting bouts and twists, Graph Reviewer approval

Published [Review](books/shadowdark/cs2/artifacts/reviews/REV-GUP-MIG-DEC-2026-0123-r02-r01.yaml) (`sha256:836323f69b739ffa619d6f341be6fa82977a6bae96f730bf8310acfea5692a7f`) and [Approved bundle](books/shadowdark/cs2/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0123-r02-r01.yaml) (`sha256:342c9a002d92d07b741e1677037dc9b1c61f89d9fc873ad85c2b09d5af2d1a2c`). The 17 rows and operation order are unchanged. Compared all projected canonical and registry records against independent baseline deltas. Armor now increases by one in each. Reproduced the original 117-finding audit and 33 removal paths exactly. Live and shared tests ran 37 cases with two skipped. All 18 projected Reviewer regressions passed.

**Next owner — Integrator.** Verify unchanged `INT-20261222-002` and execute DEC-2026-0123 step 3 with two matching rehearsals, injected failure and rollback proof, importer preflight, staged and live evidence checks.

### Entry 091 — 2026-12-22 — CS2 Pit Fighting bouts and twists, Integrator

Integrated [INT-20261222-003](rulesets/shadowdark/manifests/INT-20261222-003.json) (`sha256:abedeec3a64097516d3187ba73882bf464dac3fc3eb80a76d4a1dc4de9f3a922`) under DEC-2026-0123. The [diff](rulesets/shadowdark/reports/INT-20261222-003.diff.md) and [validation](rulesets/shadowdark/reports/INT-20261222-003.validation.json) cover 17 additions after 1,950 unchanged assertions. The graph retains 762 nodes and 1,056 registry entries. Armor rose from 29 to 30 in canonical nodes and 14 to 15 in the registry. The first staging attempt exposed the existing Weapon registry gap. The runner now accepts that existing canonical endpoint only for this approved migration, preserving both registry gaps.

Two isolated rehearsals matched on all 13 release files. Each ran 82 Shadowdark tests with nine skips. Injected failure after regeneration restored all inputs. Six Shadowdark Integrator tests passed. A broader AD&D admission test run showed a failure before interruption and remains unverified. Live hashes, shared evidence and the mechanical audit matched staging with 117 findings and 33 removal tests. Importer preflight found 1,967 assertions, zero citation defects and zero semantic warnings.

**Next owner — Analyst.** Verify the terminal manifest and release pins before selecting one packet. The manifest tracks eight setup and NPC favor findings separately.

### Entry 092 — 2026-12-22 — Shadowdark registry reconciliation, Analyst

Verified both integration records and release pins. The [degree recount](reports/SHADOWDARK_REGISTRY_DEGREES_INT-20261222-003.csv) (`sha256:ddeff41dcd6761a7fa5a629d8172ba22017360e595b20fba43487a2a9eb5e4f1`) reproduces all 762 canonical degrees and the same 222 shared discrepancies. Weapons has 42 references and Control Water has five. Both lack registrations. The Weather redirect exists alongside an obsolete registry row. All three disputed registry labels agree with approved headings and five edge labels. No graph or registry edits.

**Next owner — Architect.** Recheck INT-20261222-003 and [pending escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-22T17.42.10.013Z.yaml) (`sha256:aa9d63c9809ce9c542bc27f2d73422eca54ead7f2262341bc4f1fb450b110ca7`). Decide alias retirement, display authority and release procedure separately from degree arithmetic. Return to Analyst before resuming.

### Entry 093 — 2026-12-22 — Shadowdark registry ruling, Architect

[DEC-2026-0124](rulesets/shadowdark/escalations/decisions/DEC-2026-0124.yaml) (`sha256:e451d7e95c11a2aba813288a64eea654e9a8eeb41315f20924bf9726f21c791f`) resolves [the registry escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-22T17.42.10.013Z.yaml). Verified 13 release pins, all evidence, headings, five incident labels and the 222 offsets. WORK_QUEUES 1.38 and the GUP schema scope the empty replacement incident set to this exact v1 plan. Decision and envelope checks, schema controls and ownership checks passed. Candidate preparation could not resolve the historical escalation referenced by DEC-2026-0109. Used manual publication. Canonical state remains INT-20261222-003.

**Next owner — Analyst.** Verify ruling, amendment and pins and relay unchanged to Builder for GUP-MIG-DEC-2026-0124-r01. Independent Review and transactional Integration precede further selection.

### Entry 094 — 2026-12-22 — Shadowdark registry reconciliation, Builder

Published [GUP-MIG-DEC-2026-0124-r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0124-r01.yaml) (`sha256:95adf34ee1a40a8cf8f86708f18a2b3d7e4705dc8ec1231673053c88820592bf`) and [validation](build/reports/GUP-MIG-DEC-2026-0124-r01.validation.json) (`sha256:df1bf6d7e626a8fe2d8e587ea77308242d411ccc66c586e33b2b02329276dbfc`). Verified the signed SD intake with the historical 1.8 manifest and all DEC-2026-0124 evidence and baseline pins. The projection replaces Weather with Water in place, appends Weapons, reconciles 222 existing degrees and corrects three node displays. All 1,967 assertions remain unchanged.

Both schemas, projected graph invariants and four targeted regression tests passed. The Builder suite ran 972 tests with 39 skipped and no failures. Reproduced both artifacts byte for byte and rechecked the published checksums on 2026-12-23. No canonical edits, GUR or edge CSV.

**Next owner — Reviewer.** Verify both components independently against unchanged INT-20261222-003 and DEC-2026-0124 step 4 before direct approval.

### Entry 095 — 2026-12-23 — Shadowdark registry reconciliation, Graph Reviewer

Published [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0124-r01-r01.yaml) (`sha256:2b98cffe437f063d0030dc7a2fd169caaad83ae62e1e80eae681f9fb35f4b825`) and [Approved manifest](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0124-r01-r01.yaml) (`sha256:54c38f038d2c3a0634a767a1ef307031f20d18800f1a7cdb4aa6b4b178cb3ce3`). Independent checks matched all 224 registry changes, three displays and three projected file hashes. Signed SD replay, graph invariants, schema checks and four regression tests passed. Zero new assertions. Batch preparation reported 37 repository lineage errors. The scanner marked this migration ready and its direct lineage check passed. Used manual publication.

**Next owner — Integrator.** Confirm unchanged INT-20261222-003 and both approved components. Follow DEC-2026-0124 step 5, including two rehearsals and rollback proof.

### Entry 096 — 2026-12-23 — Shadowdark registry reconciliation, Integrator pause

Verified the sole ready Shadowdark approval, signed source, reviewed bytes, all 13 INT-20261222-003 pins and four regression tests. [Bounded runner](tooling/integrator/src/adnd1e_integrator/release_0124.py) restored all inputs after injected failure. The first isolated rehearsal matched the three projected files but importer preflight rejected unchanged assertion evidence. Replaying all 45 rows changed only `snapshot_sha256`. No live release writes. The Shadowdark suite ran 86 tests with 9 skips and no failures. Separate repository-wide checks remain affected by unrelated lineage and AD&D admission issues.

**Next owner — Architect.** Resolve [ESC-2026-12-23T12.01.37.302Z](rulesets/shadowdark/escalations/pending/ESC-2026-12-23T12.01.37.302Z.yaml) (`sha256:92798cf13ae62ea7829f8d8d7dccd14c76e75b1c402fdf8aa12534d2eb7ea328`) against the unchanged baseline. Specify the permitted evidence rebuild and approval scope before returning to Integrator.

### Entry 097 — 2026-12-23 — Shadowdark snapshot binding, Architect

[DEC-2026-0125](rulesets/shadowdark/escalations/decisions/DEC-2026-0125.yaml) (`sha256:8f8df187280b69c570df4eb10874c353d80abf95816a226bb8779ea7dc0003d6`) resolves [the Integrator escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-23T12.01.37.302Z.yaml). Verified all nine evidence pins and 13 live data pins. Independently reproduced both snapshot hashes and the projected evidence digest for 45 binding changes. Preserve DEC-2026-0124 as sole migration authority. Strict replay governs release packaging. No canonical edits.

**Next owner — Integrator.** Qualify the bounded release tooling in isolation and publish IMP-DEC-2026-0125-r01. Independent implementation approval is required before live release.

### Entry 098 — 2026-12-23 — Shadowdark implementation qualification, Integrator

Published [IMP-DEC-2026-0125-r01](rulesets/shadowdark/decision-implementations/IMP-DEC-2026-0125-r01.yaml) (`sha256:3ebcfde139954fc6027de0a3808d0a2a536fe5e0c514847a6e93f32912a5ad44`). Replayed 45 evidence records with exact reverse comparison. Stale bindings, altered evidence and projection drift were rejected. Injected failure restored all four changed files and removed all staged records. Two isolated rehearsals agreed on every release hash, passed graph validation and reported no importer defects or warnings. Live data remains at INT-20261222-003.

**Next owner — Reviewer.** Reproduce the four acceptance tests against the checksummed runner and unchanged baseline. Return the independent implementation disposition to Integrator before live release.

### Entry 099 — 2026-12-23 — Shadowdark implementation approval, Reviewer

Approved [REV-IMP-DEC-2026-0125-r01-r01](rulesets/shadowdark/decision-implementation-reviews/REV-IMP-DEC-2026-0125-r01-r01.yaml) (`sha256:89d52ce3d312bff72655a0ec1772ade5df0509238c99234fb7612e5d9ed75964`). Independently reproduced both snapshot hashes and all four acceptance tests. Projection drift, stale bindings and altered evidence failed as expected. Rollback restored the full inventory. Two isolated rehearsals matched on 13 release hashes and all release records.

**Next owner — Integrator.** Recheck this approval, implementation, runner, original bundle and unchanged INT-20261222-003 baseline before resuming DEC-2026-0125 step 3.

### Entry 100 — 2026-12-23 — Shadowdark registry integration, Integrator

Published [INT-20261223-001](rulesets/shadowdark/manifests/INT-20261223-001.json) (`sha256:d451ff1749c2ea364aa0cef7cce57e5db990e2ce8d4df62fce239072e10fc0d8`) and [integrated approval](books/shadowdark/sd/artifacts/integrated/INT-20261223-001-APPROVED-GUP-MIG-DEC-2026-0124-r01-r01.json) (`sha256:28164ec99980afa4bb95269c8106ae3e83d3d9789ad51aa21b839c25316930b6`). The registry now covers all 762 endpoints with 1,057 registrations. Corrected 222 degrees and three displays. All 1,967 assertions stayed byte-identical. Only the snapshot digest changed in 45 evidence records.

Verified independent approval, rollback, two rehearsals, all 13 live hashes and four rollback copies. Live graph and importer checks passed with zero findings, citation defects or semantic warnings. See [validation](rulesets/shadowdark/reports/INT-20261223-001.validation.json) and [diff](rulesets/shadowdark/reports/INT-20261223-001.diff.md).

**Next owner — Analyst.** Verify the manifest, integrated record and release hashes before selecting one next scope.

### Entry 101 — 2026-12-23 — Shadowdark deferred encounter procedures, Analyst

Raised [ESC-2026-12-23T12.14.54.074Z](rulesets/shadowdark/escalations/decided/ESC-2026-12-23T12.14.54.074Z.yaml) (`sha256:5789173d5c0cf543a129e320f821e074977f3cd69904111f473f3bc13d03d9f6`) on INT-20261223-001. Verified all 13 release hashes and the signed CS2 and CS3 r01 releases. The [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-23T12.14.54.074Z/analyst.json) (`sha256:df48706220e099e1c883da8fc4dd54dc083ff83074e477b6c6a359bdaf78028d`) covers 48 nonblank lines and 55 findings across Pit Fighting and Stuck Raft. All prior deferred IDs remain in scope. No raw claim.

**Next owner — Architect.** Rule on the scoped migration and return the Decision to Analyst.

### Entry 102 — 2026-12-23 — Shadowdark encounter procedures, Architect

Published [DEC-2026-0126](rulesets/shadowdark/escalations/decisions/DEC-2026-0126.yaml) (`sha256:bc87cc206085f5fcee4a5af89a437225f4d3a4ac38fe138f2b1b265201247af9`) and [archived the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-23T12.14.54.074Z.yaml). Verified the thirteen release pins and both signed passage hashes. The Decision authorizes 21 CS2 and four CS3 additions with two local procedures. Independent review and all 15 enabled-book combinations remain required. Both YAML preflights passed. No graph change.

**Next owner — Analyst.** Verify and relay the unchanged Decision, scope and sealed inventory to Builder on INT-20261223-001.

### Entry 103 — 2026-12-23 — Owner governance escalation to reduce subagent startup context (`Manifest 1.3`)

- Published create-only [ESC-2026-12-23T13.33.16.000Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-23T13.33.16.000Z.yaml) (`sha256:fa050a9c5688b498d9742c8f96c48d8773a863026bd34c4dc5e2c75001932057`, validated against `artifact-envelope.schema.json`).
- Measured current Manifest 1.2 cold-start loads at **306–362 KB (~76.5k–90.5k tokens, 39–55 files)** per role, driven by `common_patterns` pulling `WORK_QUEUES.md` (72 KB), all `schemas/common/*.json` (125 KB, already enforced programmatically by `validate_artifact.py`), retired `HERDR_HANDOFFS.md` (7.5 KB), and passage-ingestion specs (32 KB) into every graph role.
- Proposes **Manifest 1.3 + `ROLE_CONTEXT_LOADING` 1.5**: cuts cold-start loads by **78–81%** (**13–16 files, 59–79 KB / ~15–20k tokens** per role) by dropping retired Herdr docs, scoping contracts per role, moving raw JSON schemas and `WORK_QUEUES`/`ARTIFACT_LIFECYCLE`/`BATCH_WORKFLOW` to on-demand reference, and endorsing persistent per-role `--session-id` reuse (`cache_hit` across batches) while keeping Blind Source Readers strictly fresh/zero-history and mutable task inputs read via bounded slices. Zero canonical/registry/artifact mutations; does not block `DEC-2026-0126`.
- **Next owner — Architect (Codex):** Decide [ESC-2026-12-23T13.33.16.000Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-23T13.33.16.000Z.yaml) as `DEC-2026-0127` (or amend `ROLE_CONTEXT_MANIFEST.yaml` + `ROLE_CONTEXT_LOADING.md` + manifest schema/tests directly).

### Entry 104 — 2026-12-23 — Expanded owner governance escalation to add Branch-per-Rotation Git Flow (`r2`)

- Published create-only successor [ESC-2026-12-23T13.42.30.000Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-23T13.42.30.000Z.yaml) (`revision: 2`, `supersedes: ESC-2026-12-23T13.33.16.000Z`, `sha256:ad347b75bdad33e1bfd542e04a71f5736075a5ce477b7f80d00f9eae51add22e`, validated against `artifact-envelope.schema.json`; `r1` preserved untouched).
- Pairs **Manifest 1.3 + `ROLE_CONTEXT_LOADING` 1.5** (~78–81% cold-start reduction + persistent per-role sessions) with **Branch-per-Rotation Git Flow** in `AGENTS.md` and `agents/*/INSTRUCTIONS.md`: Analyst branches from clean `main`, each role commits its create-only artifacts sequentially to the rotation branch (enabling exact `git diff` visibility alongside mandatory SHA-256 checks; never `reset`/`rebase`/`--amend`), Blind Source Reader stays strictly isolated from branch commits/diffs, and Integrator merges into `main` only after verified rehearsals, rollback proof, and live checks (remote `git push` remains owner-only).
- **Next owner — Architect (Codex):** Decide [ESC-2026-12-23T13.42.30.000Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-23T13.42.30.000Z.yaml) as `DEC-2026-0127`.

### Entry 105 — 2026-12-23 — Rotation governance, Architect

Published [DEC-2026-0127](rulesets/shadowdark/escalations/decisions/DEC-2026-0127.yaml) (`sha256:c0e3d87fab6e4625ad2c1e2402c29791709a05ca8b1a3e82704a9fd3f0a2e496`) and archived both escalation revisions unchanged. Updated AGENTS, seven role instructions, the loading contract and manifest schema. The pinned Manifest 1.3 projection reduces startup to 16 files for graph roles and 13 for ingestion. Decision, manifest and both escalation schema checks passed.

**Next owner — Builder.** Implement and test 1.2 and 1.3 support. Independent implementation approval must precede Architect activation.

### Entry 106 — 2026-12-23 — Role context verifier, Builder

Published [IMP-DEC-2026-0127-r01](rulesets/shadowdark/decision-implementations/IMP-DEC-2026-0127-r01.yaml) (`sha256:d54948f318560bdbfed630dfffac9a5857109702b5cd532d348f9d2f088587d5`) on `rotation/shadowdark-in-flight` following Architect checkpoint `70dd3e2`. All 82 verifier tests passed with the live 1.2 manifest and again with the isolated 1.3 projection. All 77 projected role and book combinations resolved. Shadowdark SD matched the 16 graph and 13 ingestion file targets and exact byte counts. All 13 release hashes matched.

**Next owner — Reviewer.** Independently verify the report, current 1.2 transition and projected 1.3 checks before Architect activation.

### Entry 107 — 2026-12-23 — Role context evidence, Reviewer

Published [REV-IMP-DEC-2026-0127-r01-r01](rulesets/shadowdark/decision-implementation-reviews/REV-IMP-DEC-2026-0127-r01-r01.yaml) (`sha256:a9c7036ee2836e99cdc9cff20dce4891ae3d53649218fd09b5f6fc8bc230ca71`) after `23e8b1d` on `rotation/shadowdark-in-flight`. Both 82-test runs, 77 scopes, projected sizes and release pins passed. Test 1 lacks the structured versioned contract evidence required by WORK_QUEUES.

**Next owner — Builder.** Publish report r02 with the missing test 1 evidence. Keep manifest 1.2 live.

### Entry 108 — 2026-12-23 — Role context evidence correction, Builder

Published [IMP-DEC-2026-0127-r02](rulesets/shadowdark/decision-implementations/IMP-DEC-2026-0127-r02.yaml) (`sha256:08b17500a3db95561573ea7d67e04d7d9ce59fb909e9ae0c73ca26d072e469f6`) after Review checkpoint `59f68eb`. Test 1 now pins the Decision, both authorized indices, loading contract 1.5 and all three anchors. Replayed both 82-test runs and verified the report schema and queue acceptance. The scoped queue routes r02 to Reviewer with zero diagnostics. Code and live Manifest 1.2 remain unchanged.

**Next owner — Reviewer.** Verify r02 independently and record test 1 as verified versioned contract content if it passes.

### Entry 109 — 2026-12-23 — Role context approval, Reviewer

Approved [REV-IMP-DEC-2026-0127-r02-r01](rulesets/shadowdark/decision-implementation-reviews/REV-IMP-DEC-2026-0127-r02-r01.yaml) (`sha256:9a3440bce93ca82120bfbc8635d3014963391cf5df317e08cfc2855270130936`) on `rotation/shadowdark-in-flight` after `a0902b5`. Verified all three contract anchors and structured authority, both 82-test runs, 77 scopes, 13 release pins, schemas and scoped queue checks.

**Next owner — Architect.** Verify approval and unchanged pins, then follow DEC-2026-0127 step 4. Manifest 1.2 remains live pending activation.

### Entry 110 — 2026-12-23 — Role context activation, Architect

Activated [Manifest 1.3](contracts/ROLE_CONTEXT_MANIFEST.yaml) (`sha256:db050d892fe8b6ed8c95fc8bfaa460cdc0263b1239350f3366d4d61a89d69e39`) after verifying the r02 approval, implementation, governance pins and 13 release hashes. Live schema validation, all 82 context tests and 21 role/ruleset resolutions passed. The previous Architect receipt missed on the new manifest and same-session verification hit after reload.

Shadowdark/sd graph roles read 16 files (71,515–81,853 bytes) and ingestion roles read 13 (61,718–61,972 bytes). Stable startup bytes fell 77.4–79.8%. Current task evidence remains mandatory.

**Next owner — Builder.** Reverify the active assignment and context before resuming DEC-2026-0126 on the transition branch. Preserve blind reader isolation.

### Entry 111 — 2026-12-23 — Shadowdark encounter procedures, Builder

Verified DEC-2026-0126, the sealed Analyst inventory and all 13 INT-20261223-001 release files on `rotation/shadowdark-in-flight` (main `c2c7f36`, predecessor `a237049`). Published a create-only proposal with 21 CS2 and four CS3 assertions and two new rule identities.

- [GUP-MIG-DEC-2026-0126-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0126-r01.yaml) `sha256:886e8f360bcf784426a05cb3e37ef5b2c80df15fa4790d1bc55c10afd361c7e3`
- [GUP-MIG-DEC-2026-0126-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0126-r01.edges.csv) `sha256:711bd99f615fe115c2a58e0016f7579a7505da619a2c14e17f3a24a6aa1ba342`
- [GUP-MIG-DEC-2026-0126-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0126-r01.validation.json) `sha256:5990b66453e724d7bff0cc9f84bee86c0b930542f0f82fb1c4768e375005a405`

Projected 764 nodes, 1,059 registry rows and 1,992 assertions. Checked 55 findings across 48 nonblank lines, regenerated all links and reports, and tested the 15 enabled-book combinations and individual removals. Builder ran 972 tests (39 skipped). Four migration tests and 16 remediation tests passed with two historical skips. Baseline importer preflight and projected importer graph construction passed. No live data changed.

**Next owner — Graph Reviewer.** Require a separately sealed blind inventory before review. Verify the pins, reproduce the projection, reconcile both inventories and run scoped coverage checks.

### 2026-12-23 — Graph Reviewer approved DEC-2026-0126

Reviewed Builder commit `d2e055114b6b7d21c3623fe53396dd803598e693` on `rotation/shadowdark-in-flight`. The preactivation blind inventory remained unchanged. Reproduced the 25 additions, two registrations and 1,992 projected assertions. Reconciled 134 findings with 60 removal tests and no deferrals. Four migration tests passed. All 19 Reviewer regressions passed on baseline and projection.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0126-r01-r01.yaml) `sha256:fcaf800b7e3495959ae7261a264f9602af89bfc89496da630c07499d85517620`
- [Approved](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0126-r01-r01.yaml) `sha256:a3134434d46b738d796eadf0555b8645b714acef22a8733466281054333ebf3d`

**Next owner — Integrator.** Verify the exact release, register both Decision identities before appending rows, reproduce two identical rehearsals, prove rollback after injected failure and recheck staged and live coverage before rotation completion.

### Entry 113 — 2026-12-23 — Shadowdark encounter procedures integration & branch merge (`INT-20261223-002`)

- **Published records (`DEC-2026-0126`, via `release_0126.py` `sha256:967a498f…`):**
  - [Manifest](rulesets/shadowdark/manifests/INT-20261223-002.json) `sha256:efbbbc2234182f82a76874dc97cc469159e613724daf9a9c5733405f7f1a11a3`
  - [Validation](rulesets/shadowdark/reports/INT-20261223-002.validation.json) `sha256:42b8f7c229161b74a9cca4a3f6e9949726794bafa26a66f39ee9f68634aa5541`
  - [Diff](rulesets/shadowdark/reports/INT-20261223-002.diff.md) `sha256:15c73e75140bdf999f722b64c8cb68ee345f8ff3b163787fa41b0650960c5a35`
  - [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261223-002-APPROVED-GUP-MIG-DEC-2026-0126-r01-r01.json) `sha256:888c174a3ee1c280b12b3892c42f1e19013ac3d663d454d9c39d8192e35c5829`
  - [Rollback snapshot](build/snapshots/INT-20261223-002/) (`13/13` backups verified against `INT-20261223-001`)
- **Post-integration verification (`integrator-0126-finish`, Manifest 1.3 receipt recorded):**
  - **13/13** live release hashes and **13/13** rollback snapshot hashes verified (`1,992` assertions, `764` canonical nodes, `1,059` registry rows, `45` shared evidence records).
  - Both integration records passed `validate_artifact.py` (`integration-record.schema.json`); `retrieval.py check` OK (`45` evidence records); live `mechanical_audit.py --check` passed (`status: structural_checks_passed`, `snapshot: b378c1c2…`, `2` passages, `134` reconciled findings, `60` removal tests, `0` citation failures); `adnd1e_integrator.cli validate` passed (`0` findings).
  - `local-rag`: `8/8` importer tests OK; `build_database.py preflight` passed (`INT-20261223-002`, `764` entities, `1,992` assertions, `45` evidence, `1,986` selected citations, `0` citation defects, `0` semantic warnings).
  - **Tests & queue:** Shared `tooling/tests` `135` passed (`12` skipped), Reviewer `72` passed (`20` skipped), Shadowdark canonical round-trip `1/1` passed — **0 failures**; `scan_agent_queues.py --json` confirmed `APPROVED-GUP-MIG-DEC-2026-0126-r01-r01` `INTEGRATOR-CONSUMED` with `0` diagnostics on `0126`/`INT-20261223-002`.
- **Rotation merge (`DEC-2026-0127`):** Committed Integrator step on `rotation/shadowdark-in-flight`, fast-forwarded unchanged local `main` from `c2c7f36` to the verified tip, verified clean tree and post-merge live hashes. Remote `git push` remains owner-only.
- **Next owner — Analyst:** Relay is clear on local `main` against [INT-20261223-002.json](rulesets/shadowdark/manifests/INT-20261223-002.json) (`sha256:efbbbc22…`). Start next work on a fresh `rotation/<ruleset>-<slug>` branch from clean `main`.

### Entry 114 — 2026-12-23 — Section 3 C05 Witch/Seer citations & G11 Campfire/Mithral escalation, Analyst

Branched `rotation/shadowdark-c05-g11` from clean `main` (`b07e013db31a123e77025095de763a1cb7012d7a`). Independent Analyst (`analyst-c05-g11-independent`, Manifest 1.3 receipt recorded for 16 files) audited Section 3 **C05** (`CS1` Witch & `CS3` Seer casting citations) and **G11** (`SD` Campfire & Mithral `CLASSIFIED_AS item_gear`) against `INT-20261223-002` (`1,992` assertions) and committed `c9ea88877201efbcbff57573aef5a03e39410250`:

- [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-24T02.11.52.359Z.yaml) `sha256:c5cae683fda5fa71fb2e3a00ab9b8dddaa3514ddbbc4c23f702fce7f8443964e`
- [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-24T02.11.52.359Z/scope.txt) `sha256:e091d0bfea78420c370fca38958e449aacb43f9392619bbd09875840db519016` (`4` passages: `CS1` Witch, `CS3` Seer, `SD` Armor Table, `SD` Campfire)
- [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-24T02.11.52.359Z/analyst.json) `sha256:90d06ff1b992c83574a4e6a532f4e92210d9a0b325a8f936c20d933f7c7b1da3` (`61` unique findings across `87/87` nonblank lines; `source_snapshot: 033e3603f2295cda9268c962ae236928eecf90b89b10f8f340fb9e501fccdad3`, `audit_snapshot: cfd697cb…`)

- **Key findings (Q1–Q4 for `DEC-2026-0128`):**
  - **C05 (`Q1`):** 4 citation-only CAS repairs preserving assertion IDs (`L211`, `L1481`, `L194`, `L1411` — move `source_citation` from `CS1 p.24`/`CS3 p.30` spell lists to `CS1 p.14 'WITCH'` and `CS3 p.12 'SEER CLASS'`).
  - **G11 (`Q2`–`Q3`):** Remove unsupported/unauthorized `L478` (`item_mithral CLASSIFIED_AS item_gear`, no replacement; keep `L479`/`L480`) and remove unsupported/unauthorized `L353` (`item_campfire CLASSIFIED_AS item_gear`), with **Option A (Recommended)** adding `DEC-2026-0104` `item_campfire CLASSIFIED_AS rule_light_source` (`SD p.86`, net `-1` → `1,991` assertions) vs **Option B** removal-only (`1,990` assertions).
  - **Broader `CLASSIFIED_AS` scope (`Q4`):** Out of `473` total `CLASSIFIED_AS` rows (`238` §2.4-authorized, `66` D05 Witch/Seer casting-class, `169` D06 equipment-category including 14 other `item_gear` rows), defer D05 and remaining 167 D06 rows to separate governance.
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed; `mechanical_audit.py --summary` reported `0` citation failures; `scan_agent_queues.py --json` routed `ESC-2026-12-24T02.11.52.359Z` to `ARCHITECT-ESC` ready (`0` diagnostics on it; unchanged `LineageErrorCount: 37`).

**Next owner — Architect (Codex).** Review `ESC-2026-12-24T02.11.52.359Z.yaml` on `rotation/shadowdark-c05-g11` and publish `DEC-2026-0128` deciding Q1–Q4 (and whether Builder proceeds directly or requires an Analyst follow-up packet).

### Entry 115 — 2026-12-23 — Section 3 C05 & G11 ruling (`DEC-2026-0128`), Architect

Independent Architect (`architect-0128-independent`, Manifest 1.3 receipt recorded for 16 files) reviewed `ESC-2026-12-24T02.11.52.359Z` against `INT-20261223-002` and verbatim source passages on `rotation/shadowdark-c05-g11`, published `DEC-2026-0128`, moved the escalation unchanged to `decided/`, and committed `13c15eeacf395ab663dccc4109b42b83abbf996c`:

- [Decision](rulesets/shadowdark/escalations/decisions/DEC-2026-0128.yaml) `sha256:307000b4a243d7c9737da625a64a636826d4ada549f6bd140493bf67fe207a89`
- [Decided escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-24T02.11.52.359Z.yaml) `sha256:c5cae683fda5fa71fb2e3a00ab9b8dddaa3514ddbbc4c23f702fce7f8443964e` (moved unchanged from `pending/`)

- **Rulings (Q1–Q4):**
  - **Q1 (C05) — Approved:** Citation-only CAS updates preserving assertion IDs on `L211`/`L1481` → `CS1 p. 14 WITCH` and `L194`/`L1411` → `CS3 p. 12 SEER CLASS` (all 4 become `exact_page_section`; spell lists retained for `CLASSIFIED_AS`).
  - **Q2 (G11 Mithral) — Approved removal only:** Remove `L478` (`item_mithral CLASSIFIED_AS item_gear`, no replacement); preserve `L479`, `L480`.
  - **Q3 (G11 Campfire) — Approved Option A:** Remove `L353` (`item_campfire CLASSIFIED_AS item_gear`) and add `item_campfire CLASSIFIED_AS rule_light_source` (`4e6e614800647f80ac07ab30598063f4c2aa7b6a20ec768b73883b27744aea6b`, `SD p. 86 CAMPFIRE`, Constitution §2.4 / `DEC-2026-0104`); preserve `L354`. Net assertions: `1,992` → `1,991` (`764` canonical nodes, `1,059` registry rows unchanged).
  - **Q4 — Deferred:** 66 D05 rows, remaining 167 D06 rows (14 remaining `item_gear`), and surfaced class follow-ups remain out of scope.
- **Validation & queue:** `validate_artifact.py` (`architect-decision.schema.json`) passed; `scan_agent_queues.py --json` routed `DEC-2026-0128` to `BUILDER-DECISION-MIGRATION` (`ready`, `0` diagnostics on `DEC-2026-0128`/`ESC-2026-12-24T02.11.52.359Z`). No new Analyst GUR required; **independent Blind Source Reader IS required** (4-passage `scope.txt`, sealed before Reviewer disclosure).

**Next owner — Builder (and independent Blind Source Reader).** Build `GUP-MIG-DEC-2026-0128-r01` on `rotation/shadowdark-c05-g11` against `INT-20261223-002`, with a zero-history Blind Source Reader sealing `reviewer.json` before Graph Reviewer inspection.

### Entry 116 — 2026-12-24 — C05 and G11 authority check, Builder

On `rotation/shadowdark-c05-g11` (base `b07e013`, predecessor `4e9f2c3`), Builder verified DEC-2026-0128, the Analyst evidence, 13 release pins and seven assertion IDs. The Decision passes schema validation, but its CS1 export pin has 65 hex digits. The signed r01 candidate, Validator record, export and original escalation agree on `sha256:0387a5951792878bc3fe8f9954a3856a99e5ef21933e923f16853dab51c19751`. The other 21 Decision evidence pins match. No GUP or live edits.

**Next owner — Architect.** Resolve [ESC-2026-12-24T17.15.42.051Z](rulesets/shadowdark/escalations/decided/ESC-2026-12-24T17.15.42.051Z.yaml) (`sha256:e4cde4efada540bae867a5acd8e670e6aebd4b34374da5ec7d418f9b8177afd4`) through a successor Decision with the verified checksum and complete migration instructions. Return to Builder.

### Entry 117 — 2026-12-24 — C05 and G11 Decision reissue, Architect

Published [DEC-2026-0129](rulesets/shadowdark/escalations/decisions/DEC-2026-0129.yaml) (`sha256:8c7db3cb058e2e7f9e1f2e124cc30f63a08d0aceecbdda057241445c7c21b291`) on `rotation/shadowdark-c05-g11` from `b07e013` after `f60d96b`. Revision 2 supersedes DEC-2026-0128. The CS1 r01 approval, candidate, export and original escalation agree. Verified all 13 release pins and every reissued evidence checksum. Both schema checks and focused queue lineage and ownership checks passed. The four passages and all seven operations remain unchanged.

**Next owner — Builder.** Recheck source and release pins, then prepare `GUP-MIG-DEC-2026-0129-r01` with DEC-2026-0129 as sole authority. Preserve the independent blind seal for verification at Review.

### Entry 118 — 2026-12-24 — C05 and G11 operation model, Builder

Verified all DEC-2026-0129 evidence, 13 release pins and seven assertion IDs at `8cb66ef` on `rotation/shadowdark-c05-g11` (base `b07e013`). The CSV operation reader returned four updates and one addition, omitting both exact removals in an isolated probe. Direct v1 cannot express the other five operations. No GUP or live edits.

**Next owner — Architect.** Resolve [ESC-2026-12-24T17.20.04.120Z](rulesets/shadowdark/escalations/decided/ESC-2026-12-24T17.20.04.120Z.yaml) (`sha256:65343ba2f53915a95dc103961b71ebf91a328101b76ce832ab107a12bcb30c53`) by specifying a jointly approved release or a scoped replay exception. Retain the complete seven-operation scope and return to Builder.

### Entry 119 — 2026-12-24 — C05 and G11 joint release, Architect

Published [DEC-2026-0130](rulesets/shadowdark/escalations/decisions/DEC-2026-0130.yaml) (`sha256:a2f8210c4b12ca049bb29fb85b48e0d903636843960fae578b734cdee3b2c3e5`) on `rotation/shadowdark-c05-g11` from `b07e013` after `53b329b`. Revision 3 replaces DEC-2026-0129. Preserve all seven operations and the verified scope. Require two separately approved companion plans, a common projection and one guarded transaction. Both schemas, focused three-Decision lineage and ownership checks, all evidence and 13 baseline pins passed.

**Next owner — Builder.** Prepare `GUP-MIG-DEC-2026-0130-CSV-r01` and `GUP-MIG-DEC-2026-0130-DEL-r01` together under DEC-2026-0130 alone. Neither may release independently.

### Entry 120 — 2026-12-24 — Joint C05 and G11 plans, Builder

On `rotation/shadowdark-c05-g11` from `b07e013` after `9bfb944`, Builder verified DEC-2026-0130 as sole authority, all 13 baseline files, the signed sources and the Analyst inventory. Published both companion plans together.

- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0130/r01/projection.json) `sha256:c5cf50fd76657ef1e0f8479ad0179b39ef943afdd75ab644e1b86cac551c5a64`
- [GUP-MIG-DEC-2026-0130-CSV-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0130-CSV-r01.edges.csv) `sha256:2366973ecb04892742890cad95221a0640eccac2a17d736291f963d4367acf32`
- [GUP-MIG-DEC-2026-0130-CSV-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0130-CSV-r01.validation.json) `sha256:6b41ba95e352a8733af87baf663c98271b1b3124631a20a7b945b8a8e4bf7310`
- [GUP-MIG-DEC-2026-0130-CSV-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0130-CSV-r01.yaml) `sha256:89a63299526d42a3ea318448af2127e93aa8981ba9b74e57098d86922382dc4f`
- [GUP-MIG-DEC-2026-0130-DEL-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0130-DEL-r01.validation.json) `sha256:4d103aa54c21f04b3931bb7b83398df8740e5fbbd270ea89be779e89cd569deb`
- [GUP-MIG-DEC-2026-0130-DEL-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0130-DEL-r01.yaml) `sha256:56328aeabd5b6d76053eb00af957ba4519c330586913e72c36846f5b193e597a`

The CSV and v1 readers replayed four citation changes, the Campfire addition and two exact deletions against the original baseline. All 1,986 unaffected rows retained identical bytes. The projection contains 1,991 assertions, 764 nodes, 1,059 registry entries and 45 shared evidence records. All five citations resolve to the exact page and section. All four books regenerated without citation defects or semantic warnings. Shared evidence accounts for 61 Analyst findings over 87 nonblank lines.

The Builder suite ran 972 tests with 39 skips and no failures. Targeted suites ran 27 tests with four skips and no failures. Both queue lineage checks and both schema checks passed. Two historical regression checks now locate assertions independently of shifts in row numbers. No live graph changes.

**Held at Builder.** A fresh process reproduced the same projection values and all 13 release hashes. Unordered node-screen keys changed the serialized evidence digest. Preserve r01 as history and append deterministic successors for both plans before handoff.

### Entry 121 — 2026-12-24 — Deterministic C05 and G11 successors, Builder

Both r02 plans supersede their corresponding r01 plans on `rotation/shadowdark-c05-g11` after `8091aa6`. Sorted the audit node-screen keys before serialization. All r01 operations, audit values, 13 projected hashes and the edge CSV are identical. Pinned all six historical files. Fresh processes with hash seeds 1, 31415 and 2026 matched every successor byte before create-only publication. All five joint regression tests passed again. Both schemas and focused queue checks passed.

- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0130/r02/projection.json) `sha256:2396912eb4881f55f5e1bbb7f44111c94ec5313a3fc7ad66d44bc929f217656a`
- [GUP-MIG-DEC-2026-0130-CSV-r02.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0130-CSV-r02.edges.csv) `sha256:2366973ecb04892742890cad95221a0640eccac2a17d736291f963d4367acf32`
- [GUP-MIG-DEC-2026-0130-CSV-r02.validation.json](build/reports/GUP-MIG-DEC-2026-0130-CSV-r02.validation.json) `sha256:fd69cb8f21a77f78bfac17354538cf149e12b76242b0cbf28652c69d70ed0c37`
- [GUP-MIG-DEC-2026-0130-CSV-r02.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0130-CSV-r02.yaml) `sha256:467aa2a847f7dd0c6961ba9cc508452b90c67a5b31e5d46ed9d74b49ec1dff7d`
- [GUP-MIG-DEC-2026-0130-DEL-r02.validation.json](build/reports/GUP-MIG-DEC-2026-0130-DEL-r02.validation.json) `sha256:30712ee68555fceddb5f28ef5a94e1e116dc61c048b497e3aa84f87f430df7ba`
- [GUP-MIG-DEC-2026-0130-DEL-r02.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0130-DEL-r02.yaml) `sha256:a71cf3ae3c8839fb6305a31ede88294fef32860c892d710554742a6346dd9126`

**Next owner — Graph Reviewer.** Verify the independent seal and identical signed source bytes. Reconcile both inventories against the shared projection and check both current leaves together. Pin both GUPs, reports and joint evidence in each Review. No partial approval or release.

### Entry 122 — 2026-12-24 — Joint C05/G11 approval, Graph Reviewer

Verified both r02 leaves at `fc71ad8006fdecd279b9e9bce21fbfee9a1fa87e`. Both seals preserved. Only the audit snapshot metadata changed. All 181 findings across 87 nonblank lines reconciled with 49 removal tests and one supplemental upper-tier path. Five joint tests and 20 Reviewer regressions passed, with Reviewer checks repeated on the projection. The seven operations reproduced 1,991 assertions and all 13 release hashes.

- [REV-GUP-MIG-DEC-2026-0130-CSV-r02-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0130-CSV-r02-r01.yaml) `sha256:0757e942c73aa4d532e8ccf1a33401e9e107de9809ed5378d2033a3dd4787e60`
- [APPROVED-GUP-MIG-DEC-2026-0130-CSV-r02-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0130-CSV-r02-r01.yaml) `sha256:4df3758690516f9a44c7ea3d7906acad8b1403cbd458d89c92caac3c4592daad`
- [REV-GUP-MIG-DEC-2026-0130-DEL-r02-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0130-DEL-r02-r01.yaml) `sha256:d8046ab4d607ea664f8304234d6af02312141b897837159003dabf893a16272a`
- [APPROVED-GUP-MIG-DEC-2026-0130-DEL-r02-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0130-DEL-r02-r01.yaml) `sha256:96e8b9bbb52dc3c1a3443ca6dfe376a1c58e665fa78f973f36585044194d5e82`


**Next owner — Integrator.** Bind both bundles to INT-20261223-002, guard against individual execution and verify both rehearsals, rollback, staged and live audits. Use `books/shadowdark/sd/artifacts/evidence/REV-DEC-2026-0130-r01/r02` for reconciliation and the parent scope.txt. Track reader follow-ups separately.

### Entry 123 — 2026-12-24 — Joint packaging rejection, Integrator

[INT-20261224-001](rulesets/shadowdark/reports/INT-20261224-001.rejected.json) (`sha256:3c853ab59750aee54338589bb39f8551d76e7904849253ac262542cc9681c949`) returns both approvals at `a23eb0c` to Reviewer. The DEL manifest lacks the required `authority_decisions` checksum. CSV cannot proceed alone. All 13 live hashes remain unchanged. Five migration tests and the generic dispatch guard passed.

**Next owner — Reviewer.** Pin the Decision in DEL, append both companion approvals and Reviews with this rejection, then recheck the pair together.

### Entry 124 — 2026-12-24 — Corrected joint approvals, Graph Reviewer

Both successor Reviews reference INT-20261224-001 exactly and bind the companion IDs. I omitted the DEL authority pin in r01 and restored it from the reviewed Decision provenance. All original operations and findings remain unchanged. The Integrator verifier passed all 17 CSV and 26 DEL checks in staging and after publication. All six replay and guard tests passed.

- [APPROVED-GUP-MIG-DEC-2026-0130-CSV-r02-r02.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0130-CSV-r02-r02.yaml) `sha256:db1c6b3749096c108a42e33d4c52440239dc535dc4029b73ab1b7c1a256d4b13`
- [APPROVED-GUP-MIG-DEC-2026-0130-DEL-r02-r02.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0130-DEL-r02-r02.yaml) `sha256:d404568dd1fcac0ccd7bc41cfbd0a4d6dbbfee71d84ac209987bacf98b24ea30`
- [REV-GUP-MIG-DEC-2026-0130-CSV-r02-r02.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0130-CSV-r02-r02.yaml) `sha256:95475158c120e40cddfd5e64aca0ef11eeb65d50b4d3efd8f464a25426025ad1`
- [REV-GUP-MIG-DEC-2026-0130-DEL-r02-r02.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0130-DEL-r02-r02.yaml) `sha256:ddf4e0972dfcfe85c1fa687e846551769be3098b331dce5e31f346cb28c83ecc`

**Next owner — Integrator.** Verify both r02 approvals and execute only together under DEC-2026-0130, including both rehearsals and rollback proof.

### Entry 125 — 2026-12-24 — Joint C05/G11 integration, Integrator

Verified the corrected pair at `2233248c226a0200f53762faa17a87beb4c5f680` on `rotation/shadowdark-c05-g11` against `b07e013db31a123e77025095de763a1cb7012d7a`. [Joint release](rulesets/shadowdark/manifests/INT-20261224-002.json) (`sha256:13dd7310d7cd0d39e8bdd17f97bd2f1030e8a47b7080348a07c81ebc3aa87979`) preserves 1,986 rows byte for byte and all four corrected assertion IDs. It adds Campfire as a light source and removes two gear classifications. All five new or corrected citations matched exact page and section.

- [APPROVED-GUP-MIG-DEC-2026-0130-CSV-r02-r02](books/shadowdark/sd/artifacts/integrated/INT-20261224-002-APPROVED-GUP-MIG-DEC-2026-0130-CSV-r02-r02.json) `sha256:c30de27284f9c662dce0bdaec615035a164937af8b1f08b92cfd490e79b14cb0`
- [APPROVED-GUP-MIG-DEC-2026-0130-DEL-r02-r02](books/shadowdark/sd/artifacts/integrated/INT-20261224-002-APPROVED-GUP-MIG-DEC-2026-0130-DEL-r02-r02.json) `sha256:f2a9a0515e09c329687b19de0ba8be3bb3b30e2e67b96fd9e77823b09c26dbb2`

Two isolated rehearsals matched all 13 release hashes and five terminal records. Injected failure restored the full input inventory. Staged and live checks reconciled 181 findings across 87 lines, passed 49 removal tests and found no importer warnings or citation defects.

Two older tests used pre-deletion line numbers. Both now locate the original assertions by ID. Post-integration checks passed. The owner requested a stop after local merge. No next packet selected.

### Entry 126 — 2026-12-24 — Architect, scoped source access and shared execution

On feature/shadowdark-source-rag from main 7f3b664, recorded the owner request in [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-24T23.45.49.309Z.yaml) and approved [DEC-2026-0131](rulesets/shadowdark/escalations/decisions/DEC-2026-0131.yaml) sha256:b68706abe4df29037524da4c529ac13390b370dd729e275e52ecb631872c07aa. Both artifacts passed staged schema validation. The new contract applies on demand. Compatible stages share one session with role-specific verification. Reviewer, Validator and blind reading remain independent. No changes to approved data. Builder verifies the feature before independent Review and Integrator activation.

### Entry 127 — 2026-12-24 — Builder, source retrieval verification

Verified Architect commit 0cdf5cc and [implementation report](rulesets/shadowdark/decision-implementations/IMP-DEC-2026-0131-r01.yaml) sha256:0f7fb6f4772929d48865287082283e96c80c2876df4cda98cfaafb0788ac6b30. The report covers both contracts, all role changes and all seven feature files. All 82 role context tests and 16 source/importer tests passed, including MCP search, context paging and complete passage reconstruction. No protected data changed. Independent implementation Reviewer next.

### Entry 128 — 2026-12-24 — Reviewer, independent source retrieval approval

Approved [REV-IMP-DEC-2026-0131-r01-r01](rulesets/shadowdark/decision-implementation-reviews/REV-IMP-DEC-2026-0131-r01-r01.yaml) sha256:7d200b4bd74b1bdc8db0144057019592ca887fa6428095e87f2ceec70a7ba749 on feature/shadowdark-source-rag after ab39a11. Both contracts, seven anchors, schemas and scoped queue checks passed. Reproduced 82 role and 16 retrieval and importer tests, including reconstruction of 1,162 passages. All 13 release hashes matched. Integrator next verifies approval and performs DEC-2026-0131 step 4.

### Entry 129 — 2026-12-24 — Integrator, local source tooling and governance

Verified the approved implementation at 3724faab against main 7f3b664. Two isolated fast-forwards returned byte-identical tree, feature and source-status evidence with combined SHA-256 03d0d5b1dafca0e53b25011b3a5f777fa95d2d7dd21af35004369c0e02dbd8b2. Injected failure after checkout restored the exact baseline tree and 7,427 tracked files in isolation. All 82 role context and 16 source/importer tests passed on the branch. Graph preflight found zero citation defects and zero semantic warnings. All 13 INT-20261224-002 release hashes matched. This is a tooling and governance release only. Activation is by local fast-forward of the verified feature branch. No new packet, data migration or remote operation.

### Entry 130 — 2026-12-24 — Integrator, restricted blind source tools

Independent Reviewer reviewed feature commits 18a5ad1 and ebe7e15. The
Reviewer identified a coverage snapshot mismatch, verified its correction and
reported no remaining findings. All 17 source and importer tests passed. The
AGY handoff documents preparation, checksums and the required client isolation.
The restricted server alone does not establish reader isolation. This tooling
change makes no graph or approved source changes.

### Entry 131 — 2026-12-24 — D05 Witch/Seer casting-class governance & 46 CS1 Witch heading repairs, Analyst

Branched `rotation/shadowdark-d05-cs1-headings` from clean `main` (`7ed07d3053e2929d8e7ed5707c277cd2fb67f6f7`). Analyst (`primary-agy-1210c262`, Manifest 1.3 receipt recorded for 16 files; `shadowdark_source` MCP verified against approved JSONL exports at snapshot `7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92`) audited Section 3 **D05** (`46` CS1 `class_witch` + `20` CS3 `class_seer` = `66` casting-class rows) and the `46` CS1 `WITCH SPELLS` heading citations against `INT-20261224-002` (`1,991` assertions):

- [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-25T00.16.20.347Z.yaml) `sha256:cbb7060f406717d3fdc7de634aae0adfd94ee2d2bec6d8a054703263038e5711`
- [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T00.16.20.347Z/scope.txt) `sha256:921331ed2cb26f5e9b18420da09bb7364ea824d4f76d2b4f8ab517d5d56b2aa0` (`10` Witch & Seer spell-list passages: CS1 pp. 24–25 Tiers 1–5 + CS3 p. 30 Tiers 1–5)
- [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T00.16.20.347Z/analyst.json) `sha256:1b4d4a9d30b784757d11cb6e7c1b5dd6cee4dc39bc17580129a0af945eef7486` (`142` unique findings across `76/76` nonblank lines; `source_snapshot: 1b855225c32e8154493aa9ef6d6c1c5cda6fe6a6cb422478e9ac980ca4cfa5a6`, `audit_snapshot: 0b5b8aa7…`)

- **Key findings (`Q1`–`Q4`):**
  - All 46 CS1 Witch Spell List entries and all 20 CS3 Seer Spell List entries match live canonical `CLASSIFIED_AS` rows 100% (`0` verbatim text mismatches; all 20 CS3 rows already `exact_page_section`).
  - Simulated `link_book_edges` on the 46 CS1 section-only CAS updates (`10` pp. 24–25 → `WITCH SPELL LIST`; `36` pp. 26–38 → exact spell heading matching live CS1 tier rows) eliminates all `46` `exact_page_entity_match` rows (`46 → 0`; `exact_page_section` `113 → 151`, `exact_page_embedded` `25 → 33`, `0` defects, all `1,991` assertion IDs preserved byte-for-byte).
  - Asks Architect to rule on **Q1** (Constitution §2.4 v1.10 amendment for `class_witch` & `class_seer`), **Q2** (bounded 46-row CS1 section CAS migration), **Q3** (Mechanical Coverage 1.0 blind-reader scope bound to the 10 spell-list passages with explicit non-certification of general spell-body mechanics on the 36 CS1 spells per Constitution §1.2), and **Q4** (defer D06 167 equipment-category rows + 9 CS2 `NEW WEAPONS TABLE` headings and 2 SD p. 14 `multi_passage_shared` rows to separate rotations).
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed; `mechanical_audit.py --summary` reported `0` citation failures; `scan_agent_queues.py --json` routed `ESC-2026-12-25T00.16.20.347Z` to `ARCHITECT-ESC` (`ready`, `0` diagnostics on ESC, unchanged `LineageErrorCount: 37`).

**Next owner — Architect.** Review `ESC-2026-12-25T00.16.20.347Z.yaml` on `rotation/shadowdark-d05-cs1-headings` and issue `DEC-2026-0132` deciding Q1–Q4.

### Entry 132 — 2026-12-24 — Architect, Witch and Seer casting classifications

Approved DEC-2026-0132 on rotation/shadowdark-d05-cs1-headings. Decision SHA-256 1d0a12e6b035d81d36a993b3b3537e737dd0a3d3480cf1b2a98c0364f0d790d6. Verified all 19 escalation evidence pins, 46 before-images and passage headings. Constitution 1.10 uses a closed list of Wizard, Priest, Witch and Seer. Authorized 46 section-only CAS repairs and independent 10-passage blind coverage with separate heading verification. Deferred D06 and the two shared citations. Decision schema and current graph preflight passed with zero citation defects and semantic warnings. Builder is next.

### Entry 133 — 2026-12-24 — Constitution 1.10 schema gap escalation, Builder

On `rotation/shadowdark-d05-cs1-headings` (base `7ed07d3`, predecessor `f1b531b`), Builder (`primary-agy-1210c262`, Manifest 1.3 receipt recorded) verified `DEC-2026-0132` (`sha256:1d0a12e6…`), Constitution `1.10` + `ruleset.yaml`, all `19` evidence pins, both `governance_pins`, all `13` `INT-20261224-002` baseline release hashes, isolated historical replay of all 4 Shadowdark books (`1,162` passages), all `46` exact before/after CS1 CAS rows & source headings (`CS1` `exact_page_entity_match` `46 → 0`), `135` shared tooling tests (`0` failures), and `17` `local-rag` tests (`0` failures).

However, the full Builder suite (`972` tests: `931` passed, `39` skipped, `2` failed) failed closed on `TestSchemaInputs.test_artifact_schemas_admit_historical_and_current_versions`: `schemas/shadowdark/graph/gur.schema.json` and `schemas/shadowdark/graph/gup.schema.json` still enumerate `constitution_version` only through `1.9` and gate `required: ["mechanical_coverage"]` on `const: "1.9"`, blocking schema-valid publication of `GUP-MIG-DEC-2026-0132-r01` under Constitution `1.10`. No GUP or live edits published.

- [Escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T00.39.25.514Z.yaml) `sha256:bee7fae7b07dbb85d4bbeebdf5edf9b86665b9ca62bd1387a94f8db81cc1d025` (validated against `artifact-envelope.schema.json`).

**Next owner — Architect.** Update `schemas/shadowdark/graph/gur.schema.json` and `schemas/shadowdark/graph/gup.schema.json` to admit `1.10` and enforce `mechanical_coverage` across `["1.9", "1.10"]`, and issue successor Decision `DEC-2026-0133` pinning both updated schemas while retaining the verified 46-row migration scope. Return to Builder.

### Entry 134 — 2026-12-24 — Architect, Constitution 1.10 schema correction

Approved Builder option A in [DEC-2026-0133](rulesets/shadowdark/escalations/decisions/DEC-2026-0133.yaml) sha256:8f9728c1f6b5dd77cc47b6dcc0f94aed8cd0bad8327d3bb45e94c6c2165cda18 after ce624df. Revision 2 supersedes DEC-2026-0132. Both Shadowdark graph schemas now admit 1.10 and require mechanical coverage for 1.9 and 1.10. All four rulings, 46 section-only operations, ten-passage coverage scope and 13 baseline release files remain unchanged.

All seven TestSchemaInputs tests passed. Direct checks verified historical 1.8 behavior, rejection of missing or empty coverage, blocked ready handoffs, missing references and unknown 1.11. Decision schema, ownership, reissue lineage and evidence pins passed. Builder resumes with GUP-MIG-DEC-2026-0133-r01 and reruns the full suite before publication. The Integrator must verify historical release replay against each signed version.

### Entry 135 — 2026-12-24 — D05 / 46 CS1 Witch heading CAS migration (`GUP-MIG-DEC-2026-0133-r01`), Builder

On `rotation/shadowdark-d05-cs1-headings` (base `7ed07d3`, predecessor `8259453`), Builder (`primary-agy-1210c262`, Manifest 1.3 `cache_hit`) verified `DEC-2026-0133` (`sha256:8f9728c1…`) as sole authority, Constitution `1.10` + `ruleset.yaml` + both updated 1.10 schemas (`gur.schema.json`, `gup.schema.json`), all `21` evidence pins, all `4` governance pins, all `13` `INT-20261224-002` baseline release hashes, isolated historical replay of all 4 Shadowdark books (`SD` 733, `CS1` 162, `CS2` 127, `CS3` 140 = `1,162` passages), all `46` exact before/after CS1 section-only CAS updates & verbatim source headings, and `local-rag` baseline preflight (`0` defects/warnings). Published create-only bundle:

- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0133/r01/projection.json) `sha256:0eccd5dc674391faf35030ac7c141315f8877feb9b4c017e26d59cca929de090`
- [GUP-MIG-DEC-2026-0133-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0133-r01.edges.csv) `sha256:eccf2ca19d2a0330416a35c594212e504e0d36be816e242f028bd2a5ebdc1cf3` (`46` rows)
- [GUP-MIG-DEC-2026-0133-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0133-r01.validation.json) `sha256:855db8e6a5b43709dda28c767a95263ccd8f9484ee37167ca70f3af3ec733d41`
- [GUP-MIG-DEC-2026-0133-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0133-r01.yaml) `sha256:b845a7a44937c087a462f62879b8d3aa83224293b09e5513d4ec9129cbc42fa2`

- **Projected state:** `1,991` assertions (`1,945` unchanged byte-for-byte; `46` CS1 `class_witch` section-only updates preserving all `1,991` assertion IDs; `20` CS3 `class_seer` rows unchanged), `764` canonical nodes unchanged, `1,059` registry rows & degrees unchanged, `45` shared evidence records preserved (`snapshot_sha256` rebound), `CS1` `exact_page_entity_match` `46 → 0` (`exact_page_section` `113 → 151`, `exact_page_embedded` `25 → 33`, `0` defects across all 4 books), `142` mechanical coverage findings across `76/76` nonblank lines in the `10` spell-list passages (`132` removal tests + `10` nonmechanical headings; explicit non-certification of general spell-body mechanics on the 36 CS1 spells per Constitution §1.2).
- **Tests & validation:** Full Builder suite **`972` passed (`39` skipped, `0` failures)**; `test_shadowdark_0133.py` **`3/3` passed** including byte-identical `PYTHONHASHSEED` `1`, `31415`, `2026` invariance; `test_role_context.py` **`82/82` passed**; `validate_artifact.py` passed both `schemas/common/gup.schema.json` and `schemas/shadowdark/graph/gup.schema.json`; `scan_agent_queues.py --json` routed `GUP-MIG-DEC-2026-0133-r01` to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics on `0133`/`0132`, unchanged `LineageErrorCount: 37`). Zero live canonical/registry/source edits.

**Next owner — Independent Graph Reviewer (plus fresh isolated Blind Source Reader).** Obtain a separately sealed blind inventory for the 10 Witch/Seer spell-list passages in `scope.txt` (`prepare_blind_source.py` per `local-rag/AGY_BLIND_READER.md` in an isolated client before inspecting this GUP or branch), independently verify Constitution `1.10`, all 46 CS1 headings/before-images, and reconcile both inventories.

### Entry 136 — 2026-12-24 — Independent Graph Review of DEC-2026-0133

[REV-GUP-MIG-DEC-2026-0133-r01-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0133-r01-r01.yaml) (`sha256:bf23655c87b764b8830c870e98dc8828c2dd62283b00a78b2d4df079374ad853`) requires revision on `rotation/shadowdark-d05-cs1-headings` at Builder commit `0e66009`, base `7ed07d3`. All four historical releases replayed and the Builder bundle reproduced byte for byte. All 46 heading edits passed. The sealed reader findings and Analyst inventory account for every nonblank line in the ten spell lists. The projected mechanical audit failed for lack of direct list support. [The gap list](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0133-r01-r01.evidence/missing_support.json) identifies 112 of the 132 removal cases, covering both classifications for 36 Witch and 20 Seer spells. No Approved bundle was issued.

### Entry 137 — 2026-12-24 — Escalation for spell-list supporting evidence authority, Builder

On `rotation/shadowdark-d05-cs1-headings` (base `7ed07d3`, predecessor `7be05f6`), Builder (`primary-agy-1210c262`, Manifest 1.3 `cache_hit`) verified `REV-GUP-MIG-DEC-2026-0133-r01-r01.yaml` (`sha256:bf23655c…`) and all `112` pairs in `missing_support.json` (`72` CS1 = 36 Witch spells × 2; `40` CS3 = 20 Seer spells × 2). Because all 46 CS1 heading edits and all 1,991 primary citations are approved and preserved unchanged, supplying same-passage direct list support for `mechanical_audit.py --check` requires extending `rulesets/shadowdark/cross-book/assertion_evidence.jsonl` and `tooling/common/shadowdark/retrieval.py` beyond the `45` SD+CS1 records pinned by `DEC-2026-0111`, `DEC-2026-0116`, and `DEC-2026-0133` (including `CS3` Seer Spell List support, Decision-gated replay, and narrowing `lookup_tier()` to `rule_spell_tier_*`). No `r02` GUP or live edits published pending Architect authority.

- [Escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T01.41.02.011Z.yaml) `sha256:bc44bce276475884f5d1943a54cccf0393132d9103eecf85e904656b43ea476c` (validated against `artifact-envelope.schema.json`).

**Next owner — Architect.** Decide `Q1`–`Q3` (`DEC-2026-0134`): authorize Decision-gated spell-list supporting evidence in `assertion_evidence.jsonl` & `retrieval.py` (Option A1 paired primary+list `45 → 269` vs Option A2 secondary-only `45 → 157`), authorize `lookup_tier()` target filtering + `CS3` list support, and authorize Builder to publish `GUP-MIG-DEC-2026-0133-r02` consuming `REV-GUP-MIG-DEC-2026-0133-r01-r01` while preserving all 46 approved CS1 heading edits. Return to Builder.

### Entry 138 — 2026-12-24 — Architect returns spell-list correction to Builder

[DEC-2026-0134](rulesets/shadowdark/escalations/decisions/DEC-2026-0134.yaml) (`sha256:0e517a9823ce953832ce38df27668346027487e348aa7b6c9f308644ac2d7f1a`) supplements DEC-2026-0133 on `rotation/shadowdark-d05-cs1-headings` at Builder predecessor `636c7da`. Verified the 112 missing class and tier assertions against 36 Witch and 20 Seer descriptions and ten lists. A1 pairs each primary description with its list witness. The projected sidecar grows from 45 to 269 records. Gate CS3 replay and new evidence on integration and restrict tier lookup to spell-tier targets.

Decision schema, evidence pins, ownership and an in-memory queue check of the two-Decision migration lineage passed. Live data and r01 remain unchanged.

### Entry 139 — 2026-12-24 — Corrective `GUP-MIG-DEC-2026-0133-r02` & paired spell-list evidence (`DEC-2026-0134`), Builder

On `rotation/shadowdark-d05-cs1-headings` (base `7ed07d3`, predecessor `dad3367`), Builder (`primary-agy-1210c262`, Manifest 1.3 `cache_hit`) verified `DEC-2026-0134` (`sha256:0e517a98…`), `DEC-2026-0133` (`sha256:8f9728c1…`), `REV-GUP-MIG-DEC-2026-0133-r01-r01` (`sha256:bf23655c…`), `INT-20261224-002`, and all `r01` pins. Implemented Option A1 in `tooling/common/shadowdark/retrieval.py` (Decision-gated via `_has_integrated_decision("DEC-2026-0134")`, adding `CS3 SEER SPELL LIST` to `LISTS`, gating `CS3` replay in `_snapshot`, and restricting `lookup_tier()` to `rule_spell_tier_*` targets validated 1–5), updated `shadowdark_0133.py` (preserving `r01` replay) and `test_shadowdark_0133.py`, and published create-only `r02`:

- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0133/r02/projection.json) `sha256:946f3d2a29ab8a5c983ebbc2b3023a690b31f6a7002e0d15c996428199f4bb39`
- [GUP-MIG-DEC-2026-0133-r02.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0133-r02.edges.csv) `sha256:eccf2ca19d2a0330416a35c594212e504e0d36be816e242f028bd2a5ebdc1cf3` (byte-identical to `r01.edges.csv`)
- [GUP-MIG-DEC-2026-0133-r02.validation.json](build/reports/GUP-MIG-DEC-2026-0133-r02.validation.json) `sha256:7847f8cb8038dc5580b9cb4fae3e14baeaa91992146062aedf1a66b5f580dabe`
- [GUP-MIG-DEC-2026-0133-r02.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0133-r02.yaml) `sha256:e9bf62e5e7f68ffed4a2a0fe976f13ad91927e4e1b1230c8766cc552984bcc9b`

- **Projected verification:** `1,991` assertions (`1,945` unchanged byte-for-byte; `46` CS1 Witch section-only CAS updates preserving all `1,991` IDs; `20` CS3 Seer rows untouched), `764` nodes and `1,059` registry rows unchanged, `CS1` `exact_page_entity_match` `46 → 0` (`151` `exact_page_section`, `33` `exact_page_embedded`, `0` defects across all 4 books), `269` paired `assertion_evidence.jsonl` records (`45` prior SD+CS1 preserved + `224` new paired records matching `missing_support.json` `112/112` exactly), `mechanical_audit.reconcile` passed **`132/132`** direct removal paths (`208` reconciled findings across `10` passages using unchanged sealed `reviewer.json` & `analyst.json`), all **15** nonempty book combinations verified (`lookup_tier`, `lookup_duration`, `scoped_node_evidence`), and staged `local-rag` importer verified (`269` `EVIDENCE` edges).
- **Tests & gates:** Full Builder suite **`972` ran (`933` passed, `39` skipped, `0` failures)**; `test_shadowdark_0133.py` **`7/7` OK** (including 3-seed `PYTHONHASHSEED` `1`, `31415`, `2026` invariance, `r01` replay, live 45-record gate check, and tampering rejections); `test_shadowdark_remediation.py` **`18/18` OK** (`2` historical skips); `local-rag` **`17/17` OK** + baseline preflight (`0` defects/warnings); live `retrieval.py check` **`45` records OK**; `validate_artifact.py` passed both common and Shadowdark GUP schemas; `scan_agent_queues.py --json` routed `GUP-MIG-DEC-2026-0133-r02` to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics on `0133`/`0134`, unchanged `LineageErrorCount: 37`). Live data and `r01` remain untouched.

**Next owner — Independent Graph Reviewer.** Independently verify `retrieval.py`, `GUP-MIG-DEC-2026-0133-r02` (consuming `REV-GUP-MIG-DEC-2026-0133-r01-r01` under `[DEC-2026-0133, DEC-2026-0134]`), the 269-record projection, all 15 book scopes, and `mechanical_audit.py --check` across all 132 direct removal paths reusing the unchanged sealed blind inventory.

### Entry 140 — 2026-12-24 — Independent Graph Review approves D05 r02

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0133-r02-r01.yaml) (`sha256:5699ba9527b3fd5ffb5a7f8c6d1ace3b09b7f4f318803bbded46eaa425e4a842`) of Builder commit `bb9f4cf` approves all 46 CS1 heading corrections. Four releases replayed, the four outputs reproduced byte for byte and seven migration tests passed. All 1,991 assertion IDs and selected citations remain intact. The 112 missing assertions now have paired evidence. The live baseline verifies at 45 records and the isolated projection verifies at 269 with integrated authority.

[Mechanical audit](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0133-r02-r01.evidence/check.json) reconciled 208 findings with the original sealed inventory. All 132 direct paths passed. Independent visibility checks covered every path under all 15 nonempty book selections. No integration performed.

### Entry 141 — 2026-12-24 — Review `approval_ready` admission rejection (`INT-20261224-003`), Integrator

On `rotation/shadowdark-d05-cs1-headings` (base `7ed07d3`, predecessor `aa59990`), Integrator (`primary-agy-1210c262`, Manifest 1.3 verified) ran `adnd1e_integrator.integrate.verify_bundle` on [APPROVED-GUP-MIG-DEC-2026-0133-r02-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0133-r02-r01.yaml) (`sha256:655a93cd…`) and rejected admission with [INT-20261224-003](rulesets/shadowdark/reports/INT-20261224-003.rejected.json) (`sha256:162e3970fcd8ebdb6a133b8228aa37854f15e898515822a3a4ad07d6cbe90c26`).

- **Sole blocking failure:** `REV-GUP-MIG-DEC-2026-0133-r02-r01.yaml` (`sha256:5699ba95…`) omits `approval_ready: true` (`approval_ready=None`), failing the blocking `review is approval-ready` precondition in `adnd1e_integrator.integrate.verify_bundle` (and `tooling/reviewer/publish_review.py`).
- **All other checks passed:** Remaining 15/16 `verify_bundle` preconditions, all 21 pinned input/evidence SHA-256s, both Decisions (`DEC-2026-0133`, `DEC-2026-0134`), blind-seal independence, all 46 `row_decisions`, CSV/operation_index/snapshot agreement, and Builder `r02` byte-for-byte reproduction passed with zero other defects.
- **Safety & validation:** All 13 live `INT-20261224-002` release hashes, live `retrieval.py check` (`45` records), and `local-rag` baseline preflight (`0` defects/warnings) remain untouched. `INT-20261224-003.rejected.json` passed `validate_artifact.py` (`integration-rejection.schema.json`), `adnd1e_integrator` queue (`ready: []`, `rejected: [('APPROVED-GUP-MIG-DEC-2026-0133-r02-r01', 'INT-20261224-003')]`, `0` diagnostics on `0133`/`0134`).

**Next owner — Independent Graph Reviewer.** Append `REV-GUP-MIG-DEC-2026-0133-r02-r02.yaml` (superseding `REV-GUP-MIG-DEC-2026-0133-r02-r01` with `approval_ready: true` and pinning `INT-20261224-003`) and `APPROVED-GUP-MIG-DEC-2026-0133-r02-r02.yaml` (superseding `APPROVED-GUP-MIG-DEC-2026-0133-r02-r01`) against unchanged `GUP-MIG-DEC-2026-0133-r02`, verify `adnd1e_integrator.integrate.verify_bundle` passes `16/16`, and return to Integrator.

### Entry 142 — 2026-12-24 — Graph Reviewer corrects approval flag

Reproduced the sole failure in [INT-20261224-003](rulesets/shadowdark/reports/INT-20261224-003.rejected.json) at `9c660a1`. [Successor Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0133-r02-r02.yaml) (`sha256:dab42fbb7d1512e00f5dd1d206ce34859fb594e265e76840190c87406ac84983`) pins the rejection and sets `approval_ready: true`. Builder r02, all 46 decisions, CSV content and all 13 live release hashes remain unchanged.

Both successor schemas passed. Integrator’s `verify_bundle` passed 16/16 in staging, on disk and through the queue. The prior bundle remains rejected.

### Entry 143 — 2026-12-24 — D05 & 46 CS1 Witch headings integration (`INT-20261224-004`), Integrator

Verified [APPROVED-GUP-MIG-DEC-2026-0133-r02-r02](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0133-r02-r02.yaml) (`sha256:5dec8896…`) and [REV-GUP-MIG-DEC-2026-0133-r02-r02](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0133-r02-r02.yaml) (`sha256:dab42fbb…`) on `rotation/shadowdark-d05-cs1-headings` (base `main` `7ed07d3053e2929d8e7ed5707c277cd2fb67f6f7`, Reviewer predecessor `38cd7b671c61aeb5f29e45a72fc21622789d886d`) via [release_0133.py](tooling/integrator/src/adnd1e_integrator/release_0133.py). Passed `16/16` `verify_bundle`, all pinned inputs, isolated historical replay of all 4 signed releases (`SD` 1.8, `CS1`–`CS3` 1.9 = `1,162` passages), injected post-publication rollback proof (`rollback`), and two byte-identical isolated rehearsals (`first`, `second`), then applied transactionally:

- [Manifest INT-20261224-004](rulesets/shadowdark/manifests/INT-20261224-004.json) `sha256:4961cc0eb50a02b4df1171ce826c20220b3cfea4a2646d2d7ac9a5d6aae6e819` (records both `DEC-2026-0133` and `DEC-2026-0134` in `architect_decisions` and `release.authority`)
- [Validation report](rulesets/shadowdark/reports/INT-20261224-004.validation.json) `sha256:1b4229fca2e07cecd93215bef1faf6e4f9c30591bfec9aeb492b33626165a4d5`
- [Diff summary](rulesets/shadowdark/reports/INT-20261224-004.diff.md) `sha256:392c4a7554f5e235d223a21ccbab83403c53b9d230427eb58cc9c8669fc4bd4a`
- [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261224-004-APPROVED-GUP-MIG-DEC-2026-0133-r02-r02.json) `sha256:9d4d47a511a76d3dbb5bf29a33e85f2459be0c53fe1c4b26ba9b4977adbb2e76`

- **Live release state:** `1,991` assertions (`1,945` untouched byte-for-byte; `46` CS1 Witch section-only CAS updates preserving all `1,991` assertion IDs; `20` CS3 Seer rows untouched), `764` canonical nodes & `1,059` registry rows unchanged byte-for-byte, `CS1` `exact_page_entity_match` `46 → 0` (`exact_page_section` `113 → 151`, `exact_page_embedded` `25 → 33`, `0` defects across all 4 books), `assertion_evidence.jsonl` `45 → 269` paired records, and `13/13` rollback snapshot backups preserved under `build/snapshots/INT-20261224-004/`.
- **Post-integration verification:** Live `retrieval.py check` auto-activated via `DEC-2026-0134` (`OK: 269 evidence records for 124 shared assertions`); all `15` nonempty book scopes verified; `mechanical_audit.py --check` matched `check.json` (`132/132` direct removal paths, `208` findings, `0` citation failures, snapshot `624964db…`); `adnd1e_integrator validate` (`0` findings); `local-rag` preflight (`INT-20261224-004`, `269` `EVIDENCE`, `0` defects, `0` warnings) & `local-rag` tests (`17/17` OK); updated 7 pre-`DEC-2026-0134` evidence-count checks in `test_shadowdark_remediation.py`, `test_shadowdark_0116`–`0122`, and `release_focus_0116.py` to gate on `has_integrated_supplement_spell_lists()`; full `tooling/tests` (`142` OK, `18` skipped, `0` failures) & `tooling/reviewer/tests` (`73` OK, `20` skipped, `0` failures); `adnd1e_integrator` queue (`ready: []`, bundle integrated under `INT-20261224-004`); `scan_agent_queues.py` (`0` diagnostics on `0133`/`0134`/`INT-20261224-004`, unchanged `LineageErrorCount: 37`). Fast-forwarded local `main` to exact verified branch tip (no remote push).

### Entry 144 — 2026-12-24 — D06 equipment categories & CS2 `NEW WEAPONS TABLE` audit, Analyst

Branched `rotation/shadowdark-d06-cs2-weapons` from clean pushed `main` (`b7e1baac1ae98b7da11c5fe7643710ae2a367dca`, `INT-20261224-004`). Analyst (`primary-agy-1210c262`, reloaded all 16 Manifest 1.3 authority files for Constitution `1.10` and recorded verified receipt; `shadowdark_source` MCP verified at snapshot `7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92` matching all 4 approved JSONL exports) audited final Section 3 item **D06** (`167` equipment-category `CLASSIFIED_AS` rows) and the final `9` corpus-wide `exact_page_entity_match` rows on `CS2 p. 17 NEW WEAPONS TABLE`:

- [Escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T03.39.08.883Z.yaml) `sha256:62816fa15b3b4307c297caba59feb93910d46f0408b8f098a0663905b2a0a079`
- [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T03.39.08.883Z/scope.txt) `sha256:368413da6bc742f9ace0989e80228a6998a9c8695ad53b5f081520b9e51c6e6c` (`1` passage: `shadowdark:CS2:characters:new-weapons:new-weapons-table`)
- [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T03.39.08.883Z/analyst.json) `sha256:424eaf4db5fc801464530c7a1b23fdf123ef6b8b2a361bd5907fb38d150f68a6` (`40` findings across `19/19` nonblank lines; `source_snapshot: 14ec72bc…`, `audit_snapshot: a46bc649…`)

- **Key findings (`Q1`–`Q4`):**
  - **D06 (`167` rows across `104` passages):** `41` `item_weapon`, `15` `item_armor`, `97` `item_magic_item`, `14` `item_gear` (`5` SD p. 34 `GEAR` + `9` SD p. 137 `TAVERN DRINKS TABLE`, with `25` dual-classified magic weapons/armor). Recommends Constitution `1.11` §2.4 + `ruleset.yaml` + BOTH Shadowdark graph schemas (`gur.schema.json`, `gup.schema.json`) updated together to authorize the closed `{item_weapon, item_armor, item_gear, item_magic_item}` set while deferring the `9` Tavern Drinks `item_gear` audit to a separate follow-up.
  - **CS2 p. 17 `NEW WEAPONS TABLE` (`9` CAS repairs + `7` missing direct effects, `0` new nodes):** Updating `section: WEAPONS → NEW WEAPONS TABLE` on the 9 CS2 weapon classifications eliminates the final `9` `exact_page_entity_match` links across all 4 books (`9 → 0`, all `1,991` assertion IDs preserved). Full line-by-line reading also surfaced `7` missing direct mechanical dependencies on `CS2 p. 17` using existing nodes (`weapon_pike → rule_gear_capacity`, `rule_lash → cbt_ranged_attack`, `weapon_blowgun → rule_hiding_and_sneaking`, `weapon_bolas → rule_check` + `abil_strength`/`abil_dexterity → weapon_bolas`, `weapon_shuriken → rule_damage`; projected `1,991 → 1,998` assertions, `269` evidence records preserved).
  - **Coverage & deferrals:** Bounds Mechanical Coverage 1.0 to `shadowdark:CS2:characters:new-weapons:new-weapons-table` (2-step paths from CS2 weapon `GATES` edges to SD p. 37 for reprinted `Finesse`/`Two-handed`/`Versatile`; explicit non-certification of the other 103 D06 passages); defers `SD p. 137` Tavern Drinks `item_gear` audit, `2` unclassified SD magic items (`mirror-of-mischief`, `potion-of-forgetfulness`), remaining SD Basic Gear, and `2` SD p. 14 `multi_passage_shared` rows.
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed; `mechanical_audit.py` reported `0` citation failures; `scan_agent_queues.py --json` verified routing to `ARCHITECT-ESC`.

**Next owner — Architect.** Review `ESC-2026-12-25T03.39.08.883Z.yaml` on `rotation/shadowdark-d06-cs2-weapons` and issue `DEC-2026-0135` deciding `Q1`–`Q4` (updating Constitution `1.11`, `ruleset.yaml`, `gur.schema.json`, and `gup.schema.json` together if approving Option A).

### Entry 145 — 2026-12-24 — Architect rules on D06 and CS2 weapons

[DEC-2026-0135](rulesets/shadowdark/escalations/decisions/DEC-2026-0135.yaml) (`sha256:4e64375e731eb0f8075ef3ee468ac7c0cd7386aaebcb8670da45c8c42528e1e7`) answers [the Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T03.39.08.883Z.yaml) at `d8d80ff`. Constitution 1.11, the ruleset manifest and both graph schemas now admit the four closed equipment targets. Verified 167 rows on 104 passages. This migration covers only the CS2 p. 17 table. The other 103 passages remain outside this review.

The isolated link check resolved all 219 CS2 rows with 136 section and 83 embedded matches. The nine heading repairs retain their IDs. The seven additions include revised conditions and IDs for three bolas escape assertions and shuriken contact damage. Use the Decision rows. Five paths reuse three SD p. 37 property definitions. Both schemas passed historical, current, coverage and unknown-version checks. The Decision passed schema and ownership checks. Live graph data remains at INT-20261224-004.

Track the living-creature restriction missing from the existing shuriken speed row (CSV line 1789) for a separate identity correction. Audit per-weapon attack modes and reach across books separately. Live retrieval verified 269 records. The targeted D05 historical release test failed its exact 1.10 assertion on live 1.11. Builder owns isolated replay of this test under its pinned governance before Review.

### Entry 146 — 2026-12-24 — D06 & CS2 `NEW WEAPONS TABLE` migration (`GUP-MIG-DEC-2026-0135-r01`), Builder

On `rotation/shadowdark-d06-cs2-weapons` (base `b7e1baa`, Architect predecessor `25d23b0`), Builder (`primary-agy-1210c262`, reloaded all 16 Manifest 1.3 authority files for Constitution `1.11` and recorded verified receipt) verified `DEC-2026-0135` (`sha256:4e64375e…`), Constitution `1.11` + `ruleset.yaml` + both `1.11` Shadowdark graph schemas (`gur.schema.json`, `gup.schema.json`), all `17` evidence pins, all `4` governance pins, all `13` `INT-20261224-004` baseline hashes, isolated historical replay of all 4 signed releases (`SD` 1.8, `CS1`–`CS3` 1.9 = `1,162` passages), and live `retrieval.py check` (`269` records). Implemented [shadowdark_0135.py](tooling/builder/src/adnd1e_builder/shadowdark_0135.py) and [test_shadowdark_0135.py](tooling/tests/test_shadowdark_0135.py), isolated `test_constitution_1_10_and_historical_releases` in [test_shadowdark_0133.py](tooling/tests/test_shadowdark_0133.py) under pinned `DEC-2026-0135` `prior_governance` (`1.10`), and published create-only bundle:

- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0135/r01/projection.json) `sha256:7133921b2fa7a40b6d034f89bb8cc1a9a220bfe2e1d890a5ce3c1173b75816d3`
- [GUP-MIG-DEC-2026-0135-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0135-r01.edges.csv) `sha256:b8f232586496f8f9741052715203adbc0f6b7afbea43e5a4d6f19f4671c3c774` (`16` rows: `9` updates + `7` additions)
- [GUP-MIG-DEC-2026-0135-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0135-r01.validation.json) `sha256:b2716ac17adab732f8402040eb907cebe83422e11478a17f7d929755e3ea726d`
- [GUP-MIG-DEC-2026-0135-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0135-r01.yaml) `sha256:e83fde1da38d64d174fd16dd4ec519b82cb48a437695e26490067c7ed7700279`

- **Projected state:** `1,998` unique assertions (`1,982` unchanged byte-for-byte; `9` CS2 p. 17 section-only CAS repairs preserving all `1,991` prior assertion IDs; `7` new direct additions using exact `DEC-2026-0135` conditions & IDs for Pike, Lash, Blowgun, 3 Bolas, and Shuriken), `764` canonical nodes & `1,059` registry rows (0 added/retired; exact `12` endpoint degree deltas), `CS2` links `136` `exact_page_section` + `83` `exact_page_embedded` = `219` (`exact_page_entity_match` `9 → 0`; corpus total **`0`**), `269` `assertion_evidence.jsonl` records preserved with only `snapshot_sha256` rebound, staged `local-rag` importer verified (`1,998` `Assertion`, `764` `Entity`, `269` `EVIDENCE`), `43` `mechanical_coverage` entries (`40` Analyst findings + `3` Decision-tracked out-of-scope exclusions), `39` `expected_removal_tests` including all `5` 2-step weapon-to-property-to-Core `reprint_paths` verified across all `15` nonempty book selections (`75` scope checks).
- **Tests & validation:** Full Builder suite **`972` ran (`933` passed, `39` skipped, `0` failures)**; `test_shadowdark_0133` + `test_shadowdark_0135` (including 3-seed `PYTHONHASHSEED` `1`, `31415`, `2026` invariance and tampering controls) + `test_shadowdark_remediation` **`29` ran OK (`7` skipped, `0` failures)**; `local-rag` **`17/17` OK** + baseline preflight (`0` defects/warnings); `validate_artifact.py` passed both common and Shadowdark `1.11` GUP schemas; `scan_agent_queues.py --json` routed `GUP-MIG-DEC-2026-0135-r01` to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics on `0135`, unchanged `LineageErrorCount: 37`). Zero live canonical/registry/source edits.

**Next owner — Independent Graph Reviewer (plus fresh isolated Blind Source Reader).** Obtain a separately sealed blind inventory for `shadowdark:CS2:characters:new-weapons:new-weapons-table` (`prepare_blind_source.py` per `local-rag/AGY_BLIND_READER.md` in an isolated client before inspecting this GUP or branch), independently verify Constitution `1.11`, both schemas, `test_shadowdark_0133` `1.10` isolation, all `9` CAS repairs, all `7` additions, all `5` reprint paths across `15` book selections, and publish Review (with `approval_ready: true`) + Approved bundle.

### Entry 147 — 2026-12-24 — Independent Graph Review approves CS2 weapons

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0135-r01-r01.yaml) (`sha256:a0f098ff1bf821893ba0021e0dc6f78cdc3a62f3cfbf88aeb88b49e52df749be`) approves nine section repairs and seven additions at Builder commit `f83b970`. The fresh reader sealed 84 findings across 19 lines before proposal inspection. The [audit](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0135-r01-r01.evidence/check.json) reconciled these with 40 Analyst findings. All 39 paths passed, including five Core reprint paths. Scoped retrieval passed 585 path and book selection checks. Weapon modes, reach and the legacy shuriken speed condition remain tracked under DEC-2026-0135.

All four Builder artifacts reproduced exactly. All 13 projected files matched. Registry changes were confined to 12 derived degrees. Targeted tests ran 29 cases with 22 passes and seven historical skips. Isolated 1.10 replay passed with and without Git. Both publication schemas and all 16 Integrator checks passed in staging, on disk and through the ready queue. Live release unchanged.

### Entry 148 — 2026-12-24 — D06 & CS2 `NEW WEAPONS TABLE` integration (`INT-20261224-005`), Integrator

Verified [APPROVED-GUP-MIG-DEC-2026-0135-r01-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0135-r01-r01.yaml) (`sha256:832ca6d1…`) and [REV-GUP-MIG-DEC-2026-0135-r01-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0135-r01-r01.yaml) (`sha256:a0f098ff…`) on `rotation/shadowdark-d06-cs2-weapons` (base `main` `b7e1baac1ae98b7da11c5fe7643710ae2a367dca`, Builder `f83b97063f167a01d5f91230b6507f37581c193f`, Reviewer predecessor `6ab8b3b76cdbd643337ce4278787b157f8f3f8ca`) via [release_0135.py](tooling/integrator/src/adnd1e_integrator/release_0135.py). Passed `16/16` `verify_bundle`, all pinned inputs, Constitution `1.11` & both `1.11` graph schemas, isolated historical replay of all 4 signed releases (`SD` 1.8, `CS1`–`CS3` 1.9 = `1,162` passages), injected post-publication rollback proof (`rollback`), and two byte-identical isolated rehearsals (`first`, `second`), then applied transactionally:

- [Manifest INT-20261224-005](rulesets/shadowdark/manifests/INT-20261224-005.json) `sha256:f7c9d2cf73ca94582c2f6aef35df797a42ea1a2a05db7e6af8d21ac091d7c3b4`
- [Validation report](rulesets/shadowdark/reports/INT-20261224-005.validation.json) `sha256:869c540af8b8c05e856f69d241fc834628c07dde011ff128d5e5b4d4bcdf8908`
- [Diff summary](rulesets/shadowdark/reports/INT-20261224-005.diff.md) `sha256:c1c09c248c3ccf4aee9d08b2622bffdfc0b3255cd4981695cb80a9a6c95c6650`
- [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261224-005-APPROVED-GUP-MIG-DEC-2026-0135-r01-r01.json) `sha256:74ac194fb848d863a054dea5f5e7a7ce8c573042b12c7526c031bf68252cd540`

- **Live release state:** `1,998` assertions (`1,982` untouched byte-for-byte; `9` CS2 p. 17 section-only CAS repairs preserving all `1,991` prior assertion IDs; `7` CS2 p. 17 direct mechanical additions), `764` canonical nodes & `1,059` registry rows (`0` added/retired; exact `12` endpoint degree deltas), `CS2` `exact_page_entity_match` `9 → 0` (`exact_page_section` `120 → 136`, `exact_page_embedded` `83` unchanged; **0** `exact_page_entity_match` links and **0** defects across all 4 books), `269` `assertion_evidence.jsonl` records preserved with only `snapshot_sha256` rebound, and `13/13` rollback snapshot backups preserved under `build/snapshots/INT-20261224-005/`.
- **Post-integration verification:** All `13/13` projected live file hashes matched; live `retrieval.py check` (`OK: 269 evidence records for 124 shared assertions`); all `15` nonempty book selections & `5` Core reprint paths verified; `mechanical_audit.py --check` matched `check.json` (`124` findings reconciled, `39` removal tests, `0` citation failures, snapshot `80ed0ff5…`); `adnd1e_integrator validate` (`1,998` edges, `764` nodes, `0` findings); `local-rag` preflight (`INT-20261224-005`, `1,998` `Assertion`, `764` `Entity`, `269` `EVIDENCE`, `0` defects, `0` warnings) & `local-rag` tests (`17/17` OK); updated `test_november6_audit_regressions.py` with `DEC-2026-0135` count & partial-state checks (`(764, 1998)`); full `tooling/tests` (`146` OK, `21` skipped, `0` failures) & `tooling/reviewer/tests` (`74` OK, `20` skipped, `0` failures); `adnd1e_integrator` queue (`ready: []`, bundle integrated under `INT-20261224-005`); `scan_agent_queues.py` (`0` diagnostics on `0135`/`INT-20261224-005`, unchanged `LineageErrorCount: 37`). Fast-forwarded local `main` to exact verified branch tip (no remote push). Completes the final item (`D06`) of the original Shadowdark Graph Remediation Plan.

### Entry 149 — 2026-12-24 — CS2 p. 17 shuriken speed condition identity migration escalation, Analyst

Branched `rotation/shadowdark-cs2-shuriken-speed` from clean pushed `main` (`4f1df5a257c5cb84bc188e314541632c232fc38e`, `INT-20261224-005` `sha256:f7c9d2cf…`). Analyst (`primary-agy-1210c262`, reloaded all 16 Manifest 1.3 authority files for Constitution `1.11` and recorded verified receipt; `shadowdark_source` MCP verified at snapshot `7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92` matching all 4 approved JSONL exports) audited the `DEC-2026-0135` deferred follow-up on `rulesets/shadowdark/canonical/edges_master.csv` line `1789`:

- [Escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T04.39.06.225Z.yaml) `sha256:929c43ba56df08995ac9a1b02bc4e8166f3c9b4ed5938c0b81a2ee488a90f082`
- [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T04.39.06.225Z/scope.txt) `sha256:368413da6bc742f9ace0989e80228a6998a9c8695ad53b5f081520b9e51c6e6c` (`1` passage: `shadowdark:CS2:characters:new-weapons:new-weapons-table`)
- [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T04.39.06.225Z/analyst.json) `sha256:d3c30bd7effb662e6eb8d4537ec7336d8c6ef029acea465baf27525698c0204c` (`40` findings across `19/19` nonblank lines; `source_snapshot: 14ec72bc…`, `audit_snapshot: 80ed0ff5…`)

- **Proposed identity replacement (`Q1`–`Q3`):** Retire legacy `weapon_shuriken MODIFIES ex_movement` (`f4a1688c23505712c25a2a36685ccc38a0d83b9fdb287a5992065c121683f5f4`, condition `'when stepped on in ground'`) at CSV line `1789` and replace in-place with condition `'when a living creature steps on it in the ground'` (`d01c7d07ffdffe0bdda5d2b6829328610d6754b7d8c9df224db68c2ed6a19ac1`), matching CS2 p. 17 L27 verbatim and preserving sibling `weapon_shuriken TRIGGERS rule_damage` (`52259be4dca4412e77891495804707f9b113d2b34b9b9255fdda67dec3bb2c2d`, CSV line `1999`) and all other `1,997` rows byte-for-byte (`1,998 → 1,998` assertions, `764` nodes & `1,059` registry rows unchanged with `0` degree deltas, `0` evidence references to `f4a1688c…` so all `269` `assertion_evidence.jsonl` records retain snapshot-only rebinding, `CS2` `136` `exact_page_section` + `83` `exact_page_embedded` = `219`, `0` corpus `exact_page_entity_match` and `0` defects, zero constitution/schema/registry changes). Asks Architect to confirm `section` (`NEW WEAPONS` Option A recommended vs `NEW WEAPONS TABLE` Option B), exact GUP replacement route, and bounded Mechanical Coverage 1.0 scope.
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed staged and published; `mechanical_audit.py` verified `19/19` nonblank lines and `0` citation failures; `scan_agent_queues.py --json` routed `ESC-2026-12-25T04.39.06.225Z` cleanly to `ARCHITECT-ESC` (`0` diagnostics, unchanged `LineageErrorCount: 37`). Zero live canonical/registry edits.

**Next owner — Architect.** Review `ESC-2026-12-25T04.39.06.225Z.yaml` on `rotation/shadowdark-cs2-shuriken-speed` and issue `DEC-2026-0136` ruling `Q1`–`Q3` and returning to Analyst for Builder relay.

### Entry 150 — 2026-12-24 — Architect authorizes the shuriken speed correction

[DEC-2026-0136](rulesets/shadowdark/escalations/decisions/DEC-2026-0136.yaml) (`sha256:333e40e67ea6a349b54f3addc2fa326dcc1b1aac18a95dcb17cdec1680aa3936`) resolves [the Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T04.39.06.225Z.yaml) at `44aeae9`. Option A changes only the condition at CSV line 1789. The CS2 p. 17 living-creature restriction applies to both ground effects. Preserve the damage assertion, section and all 1,997 other rows. The single CSV update maps `f4a1688c23505712c25a2a36685ccc38a0d83b9fdb287a5992065c121683f5f4` to `d01c7d07ffdffe0bdda5d2b6829328610d6754b7d8c9df224db68c2ed6a19ac1`.

Recomputed both identities, verified all release pins and checked the operation index and isolated serialization. Only the CS2 movement link changed in the link replay. All 219 links resolved cleanly. Require fresh blind reconciliation, 39 mapped removal paths, all 15 book selections and a regression guard for partial releases. Live data remains at INT-20261224-005.

### Entry 151 — 2026-12-24 — CS2 p. 17 shuriken speed condition identity migration (`GUP-MIG-DEC-2026-0136-r01`), Builder

Received [DEC-2026-0136](rulesets/shadowdark/escalations/decisions/DEC-2026-0136.yaml) (`sha256:333e40e6…`) via Analyst relay on `rotation/shadowdark-cs2-shuriken-speed` (base `main` `4f1df5a`, Architect predecessor `880e792`). Builder (`primary-agy-1210c262`, Constitution `1.11` context `cache_hit`) verified all `DEC-2026-0136` pins, `INT-20261224-005` (`sha256:f7c9d2cf…`), Constitution `1.11` + both schemas, isolated historical replay of all 4 signed releases (`1,162` passages), and live `retrieval.py check` (`269` records). Implemented [shadowdark_0136.py](tooling/builder/src/adnd1e_builder/shadowdark_0136.py) and [test_shadowdark_0136.py](tooling/tests/test_shadowdark_0136.py) and published create-only bundle:

- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0136/r01/projection.json) `sha256:9f286a49d2babf18a9e61ffcbe52c5369aff0dbf8dcd77e9b414ca4c206dd529`
- [GUP-MIG-DEC-2026-0136-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0136-r01.edges.csv) `sha256:62971366755390a534be2337acaa86e0ce2f9cb57ef1ec5233eedb9065d6cf77` (`1` row: CSV line `1789` condition-only CAS update)
- [GUP-MIG-DEC-2026-0136-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0136-r01.validation.json) `sha256:c472a88cabf24e1e2c4aca50fdd99367d86bd2adc8c5f9274e502ae5e3663373`
- [GUP-MIG-DEC-2026-0136-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0136-r01.yaml) `sha256:60f7329223b329c26ad6124ed790f6391dc05d3e4c0d8d5e5fffc77a72456fce`

- **Projected state:** Exact `expected_edges_checksum` reproduced (`sha256:6606c13636a74817b1c269722d0343ae8597435d8ca1704f41d33a554ea7f646`); `1,998` unique assertions (`1,997` unchanged byte-for-byte including CSV line `1999` `weapon_shuriken TRIGGERS rule_damage` `52259be4…`; `1` in-place condition-only replacement at CSV line `1789` mapping `f4a1688c…` → `d01c7d07…`, retaining `section: NEW WEAPONS`); `nodes_master.csv` (`764`) & `registries/nodes.csv` (`1,059`) byte-identical (`0` degree deltas); all `1,998` passage selections preserved with only CS2 movement link changing ID/condition (`CS2` `136` `exact_page_section` + `83` `exact_page_embedded` = `219`, `0` corpus `exact_page_entity_match`, `0` defects); `269` `assertion_evidence.jsonl` records preserved with only `snapshot_sha256` rebinding; staged `local-rag` importer verified (`1,998` `Assertion`, `764` `Entity`, `269` `EVIDENCE`, `0` defects, `0` warnings); `42` `mechanical_coverage` entries (`40` Analyst findings with `a39` resolved as `proposed` + `2` tracked exclusions); all `39` mapped removal paths (including `5` Core reprint paths) verified across all `15` nonempty book selections (`585` scoped checks) plus positive living vs negative nonliving / no-step / ordinary-attack / CS2-disabled shuriken checks.
- **Tests & validation:** Full Builder suite **`972` ran (`933` passed, `39` skipped, `0` failures)**; `test_shadowdark_0136` (including 3-seed `PYTHONHASHSEED` `1`, `31415`, `2026` invariance and 5 negative tampering/collision controls) + `test_shadowdark_0135` + `test_shadowdark_0133` + `test_shadowdark_remediation` **`32` ran OK (`10` skipped, `0` failures)**; `local-rag` **`17/17` OK** + baseline preflight (`0` defects/warnings); `validate_artifact.py` passed both common and Shadowdark `1.11` GUP schemas; `scan_agent_queues.py --json` routed `GUP-MIG-DEC-2026-0136-r01` cleanly to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`). Zero live canonical/registry/source edits (`13/13` `INT-20261224-005` hashes untouched).

**Next owner — Independent Graph Reviewer (plus fresh isolated Blind Source Reader).** Obtain a fresh sealed blind inventory for `shadowdark:CS2:characters:new-weapons:new-weapons-table` (never reuse prior seal), independently verify `GUP-MIG-DEC-2026-0136-r01` + `DEC-2026-0136`, vote on old `ref` `f4a1688c…` recording `successor_ref` `d01c7d07…`, reconcile all `39` mapped paths across `15` scopes + living/nonliving shuriken applicability, and publish Review (`approval_ready: true`) + Approved bundle.

### Entry 152 — 2026-12-25 — Independent Graph Review approves shuriken speed correction

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0136-r01-r01.yaml) (`sha256:ab4806743a84390388cd9970159b416e8dca560c5b7d5c0213ee8cb4624cfbb3`) approves the old movement assertion with its explicit successor at Builder commit `7de3cd8`. Only the condition at line 1789 changes. The damage sibling and all other rows are preserved. A fresh reader sealed 86 findings before proposal inspection. The [audit](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0136-r01-r01.evidence/check.json) reconciled all 126 findings and passed the 39 mapped removal tests. Scoped retrieval passed 585 checks.

All four Builder artifacts reproduced byte for byte. All 13 projected release hashes matched. The targeted run passed 22 tests with 10 historical skips. Both publication schemas and all 16 Integrator checks passed in staging, on disk and through the queue. Live data unchanged.

### Entry 153 — 2026-12-25 — CS2 p. 17 shuriken speed condition integration (`INT-20261225-001`), Integrator

Verified [APPROVED-GUP-MIG-DEC-2026-0136-r01-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0136-r01-r01.yaml) (`sha256:8b7bf3fd…`) and [REV-GUP-MIG-DEC-2026-0136-r01-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0136-r01-r01.yaml) (`sha256:ab480674…`) on `rotation/shadowdark-cs2-shuriken-speed` (base `main` `4f1df5a257c5cb84bc188e314541632c232fc38e`, Builder `7de3cd84ca48038fff5ed8835cbe81f7147ddcd4`, Reviewer predecessor `ce8c2987f36bd015f43a4591cbecd07d835f9502`) via [release_0136.py](tooling/integrator/src/adnd1e_integrator/release_0136.py). Implemented the `DEC-2026-0136` release-aware partial-state guard in [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py) (verified against `INT-20261224-005` baseline and all 6 negative partial/mixed/authority-mismatch cases). Passed `16/16` `verify_bundle`, all pinned inputs, fresh blind seal (`blind_fresh_136`), Constitution `1.11` & isolated historical replay of all 4 signed releases (`1,162` passages), injected post-publication rollback proof (`rollback`), and two byte-identical isolated rehearsals (`first`, `second`), then applied transactionally:

- [Manifest INT-20261225-001](rulesets/shadowdark/manifests/INT-20261225-001.json) `sha256:db9be90206f35c91d6404865e20ef644f9d4067439b96baed3ce247eea6066cf`
- [Validation report](rulesets/shadowdark/reports/INT-20261225-001.validation.json) `sha256:197bf741dd9c684d2e38063c84e7f8a9104e36af82a6e48f1ffc2a6d9a80557f`
- [Diff summary](rulesets/shadowdark/reports/INT-20261225-001.diff.md) `sha256:7b742904ff550fac530037df4bf1de6d3b08e51b5037fc5587025bca2e542905`
- [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261225-001-APPROVED-GUP-MIG-DEC-2026-0136-r01-r01.json) `sha256:1c0d81fe7596a1519cf0eef44a86fd0dae93c001345b16a7b562dbe198a30ada`

- **Live release state:** Exact `expected_edges_checksum` (`sha256:6606c13636a74817b1c269722d0343ae8597435d8ca1704f41d33a554ea7f646`), `1,998` assertions (`1,997` untouched byte-for-byte including CSV line `1999` `weapon_shuriken TRIGGERS rule_damage` `52259be4…`; CSV line `1789` replaced in-place `f4a1688c…` → `d01c7d07…` keeping `section: NEW WEAPONS`), `nodes_master.csv` (`764`) & `registries/nodes.csv` (`1,059`) byte-identical (`0` degree deltas), all `1,998` passage selections preserved with only the CS2 movement link changing ID/condition (`CS2` `136` `exact_page_section` + `83` `exact_page_embedded` = `219`, `0` corpus `exact_page_entity_match`, `0` defects), `269` `assertion_evidence.jsonl` records snapshot-rebound only, and `13/13` rollback snapshot backups preserved under `build/snapshots/INT-20261225-001/`.
- **Post-integration verification:** All `13/13` live hashes matched; live `retrieval.py check` (`OK: 269 evidence records for 124 shared assertions`); `39` mapped removal paths across all `15` book selections (`585` checks) + living/nonliving/no-step/ordinary-attack/CS2-disabled shuriken checks verified; `mechanical_audit.py --check` matched `check.json` (`126` findings reconciled, `39` removal tests, `0` citation failures, snapshot `79634457…`); `adnd1e_integrator validate` (`1,998` edges, `764` nodes, `0` findings); `local-rag` preflight (`INT-20261225-001`, `1,998`/`764`/`269`, `0` defects, `0` warnings) & `local-rag` tests (`17/17` OK); full `tooling/tests` (`149` OK, `24` skipped, `0` failures) & `tooling/reviewer/tests` (`75` OK, `20` skipped, `0` failures); `adnd1e_integrator` queue (`ready: []`, bundle integrated under `INT-20261225-001`); `scan_agent_queues.py` (`0` diagnostics on `0136`/`INT-20261225-001`, unchanged `LineageErrorCount: 37`). Fast-forwarded local `main` to exact verified branch tip (no remote push).

### Entry 154 — 2026-12-25 — Cross-book weapon attack modes, range & reach audit escalation, Analyst

Branched `rotation/shadowdark-weapon-modes-reach` from clean `main` (`9882b2cbfd115c07253139fa191ef09a39321517`, `INT-20261225-001` `sha256:db9be902…`). Analyst (`primary-agy-1210c262`, Constitution `1.11` context `cache_hit`; `shadowdark_source` MCP verified at snapshot `7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92` matching all 4 approved JSONL exports) audited all 4 Shadowdark books (`SD` + `CS1`–`CS3`: `26` canonical weapons across `3` weapon tables; `CS1` confirmed `0` weapon tables/new weapons) plus context passages (`SD p. 88–89 COMBAT`, `SD p. 85 MOVEMENT`, `CS3 p. 20 PROPERTIES`):

- [Escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T05.26.40.154Z.yaml) `sha256:3133b7f46a94031c8a83190c36f243bc407e29faf9d267d0310a4a91e81a73bc`
- [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T05.26.40.154Z/scope.txt) `sha256:6318e3d11e394897d00d2971670534d246ba71ebb6585ea60de42aaf9ef46eaa` (`3` weapon-table passages across `SD`, `CS2`, `CS3`; `49` nonblank lines)
- [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T05.26.40.154Z/analyst.json) `sha256:6e83187cdb8a6a2e8f2fe7bd1629302bdac131a4d574a48ab5c436e70db5ad5a` (`88` findings = `47` SD + `32` CS2 + `9` CS3 across `49/49` nonblank lines; `source_snapshot: 8958e4ef…`, `audit_snapshot: b17d4506…`)

- **Key findings (`Q1`–`Q4`):**
  - **Per-weapon attack modes (`Q1`):** Zero of the `26` canonical `weapon_*` nodes currently connect to `cbt_melee_attack` or `cbt_ranged_attack`. Proposes `32` additive `GATES` edges (`19` melee + `13` ranged across `SD` 18, `CS2` 11 including `weapon_bolas` R and dual-mode `M/R` `weapon_razor_chain`/`weapon_whip` without `Thrown`, and `CS3` 3 including `weapon_stave` M with Range `—`), with `FEEDS_INTO` as Option 1B.
  - **Weapon-specific reach vs table range parameters (`Q2`):** `weapon_pike` (`CS2 p. 17`, `M`, `2× C`) is the sole melee weapon in all 4 books extending reach beyond standard arm's reach; proposes qualitative `weapon_pike MODIFIES cbt_melee_attack` (`extended melee reach`, `improves`/`read`, omitting numeric `2×`), while keeping standard `C`/`N`/`F`/`C-N`/`C-F`/`—` range cells governed at table/distance level.
  - **Table-level constraints & `rule_distance` (`Q3`):** Proposes `rule_distance FEEDS_INTO tbl_weapons` (`SD p. 37` explicit `(see Distances, pg. 85)`) and registering disambiguated CS3 node `tbl_new_gear_weapons` (`New Gear Weapons Table`, `tbl`) with `tbl_new_gear_weapons CONSTRAINS cbt_attack_roll` (`weapon range`, `CS3 p. 20`) for cross-book parity with SD `tbl_weapons` and CS2 `tbl_new_weapons`.
  - **Bounded scope & deferrals (`Q4`):** Preserves all `1,998` existing assertion IDs and `269` evidence records untouched; flags `3` SD p. 37 `2 slots` weapons (`weapon_bastard_sword`, `weapon_greataxe`, `weapon_greatsword` → `rule_gear_capacity`) for Architect disposition (defer Option 4A recommended vs include Option 4B) and keeps all other queued follow-ups untouched in Section 4.
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed staged and published; `mechanical_audit.py` verified `49/49` nonblank lines and `0` citation failures; `scan_agent_queues.py --json` routed cleanly to `ARCHITECT-ESC` (`0` diagnostics, unchanged `LineageErrorCount: 37`). Zero live canonical/registry edits.

**Next owner — Architect.** Review `ESC-2026-12-25T05.26.40.154Z.yaml` on `rotation/shadowdark-weapon-modes-reach` and issue `DEC-2026-0137` ruling `Q1`–`Q4` and returning to Analyst for Builder relay.

### Entry 155 — 2026-12-25 — Architect authorizes weapon modes, reach and slot costs

[DEC-2026-0137](rulesets/shadowdark/escalations/decisions/DEC-2026-0137.yaml) (`sha256:f018674e9141e55d512b0cae7838c60fd380c493aa968c5142ae75012354e71b`) resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T05.26.40.154Z.yaml) at `df35c1e`. Options 1A, 2A, 3A and 4B authorize 32 attack-mode gates for 26 weapons, the pike melee reach exception, the Core distance input, a distinct CS3 table and range constraint, and three Core gear capacity inputs. The three slot costs already appear in the scoped source and follow the same treatment as the pike.

Verified 49 nonblank lines, 88 Analyst findings, all baseline pins and the 38 distinct new keys. All proposed links resolved by exact page and section in isolation. Projected totals are 2,036 assertions, 765 nodes and 1,060 registry rows. Preserve all 1,998 prior assertions and rebind the 269 evidence records. The Decision passed schema and ownership checks. No live graph changes.

### Entry 156 — 2026-12-25 — Cross-book weapon attack modes, pike reach, CS3 table & Core 2-slot costs (`GUP-MIG-DEC-2026-0137-r01`), Builder

Received [DEC-2026-0137](rulesets/shadowdark/escalations/decisions/DEC-2026-0137.yaml) (`sha256:f018674e…`) via Analyst relay on `rotation/shadowdark-weapon-modes-reach` (base `main` `9882b2c`, Analyst predecessor `df35c1e`, Architect predecessor `129989f`). Builder (`primary-agy-1210c262`, Constitution `1.11` context `cache_hit`) verified all `DEC-2026-0137` pins, `INT-20261225-001` (`sha256:db9be902…`), Constitution `1.11` + both schemas, isolated historical replay of all 4 signed releases (`1,162` passages), and live `retrieval.py check` (`269` records). Implemented [shadowdark_0137.py](tooling/builder/src/adnd1e_builder/shadowdark_0137.py) and [test_shadowdark_0137.py](tooling/tests/test_shadowdark_0137.py) (leaving Integrator-owned `test_november6_audit_regressions.py` untouched) and published create-only bundle:

- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0137/r01/projection.json) `sha256:290e6e707c8926ab91178afa1ed092495eaacfeb29371addb4aa4291cc0d6b39`
- [GUP-MIG-DEC-2026-0137-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0137-r01.edges.csv) `sha256:e503884adc1cbaf117aacb352e076e14b26d07533582e51ab4b2b8a35bb40428` (`38` exact Decision additions in listed order)
- [GUP-MIG-DEC-2026-0137-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0137-r01.validation.json) `sha256:c4ebd3916c64501e8c160eeba959593f5f0dc3e1efe4ff9969d060ff44047225`
- [GUP-MIG-DEC-2026-0137-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0137-r01.yaml) `sha256:752a23166f21823edbafe82ead31fc21e20d8de33c020939ffc5d2618403a0e2`

- **Projected state:** `2,036` unique assertions (`1,998` prior rows & IDs preserved byte-for-byte in exact relative order including `rule_thrown MODIFIES cbt_attack_roll` and both CS2 shuriken ground effects; `38` exact additions: `32` per-weapon `GATES` attack modes across `26` weapons [SD `12`M/`6`R, CS2 `5`M/`6`R, CS3 `2`M/`1`R, CS1 `0`/`0`, `6` dual-mode M/R], `1` `weapon_pike MODIFIES cbt_melee_attack` extended melee reach, `1` `rule_distance FEEDS_INTO tbl_weapons`, `1` `tbl_new_gear_weapons CONSTRAINS cbt_attack_roll`, and `3` Core 2-slot `FEEDS_INTO rule_gear_capacity` resolving `sd07`/`sd17`/`sd20` per Q4 Option 4B), `765` canonical nodes (`+1` `tbl_new_gear_weapons`), `1,060` registry rows (`33` exact derived endpoint degree deltas), projected `edges_master.csv` `sha256:fe333776b1ee31df7680cc28ee2c872684f16d9634422d020e1b5b591a618a53`; all `38` new links resolved `exact_page_section` (`0` corpus `exact_page_entity_match`, `0` defects, both SD `multi_passage_shared` preserved); `269` `assertion_evidence.jsonl` records snapshot-rebound only; staged `local-rag` importer verified (`2,036` `Assertion`, `765` `Entity`, `269` `EVIDENCE`, `0` defects, `0` warnings); `149` `mechanical_coverage` entries expanding grouped Analyst observations into individual direct 1-step checks covering all `88/88` sealed Analyst findings (with explicit Q4 Option 4B scope adjustment note), carrying forward all `39` prior CS2 paths (including `5` Core reprints), and verifying `138` removal tests across all `15` nonempty book selections (`2,070` scoped checks).
- **Tests & validation:** Full Builder suite **`972` ran (`933` passed, `39` skipped, `0` failures)**; targeted Shadowdark suites (`test_shadowdark_0137` including 3-seed `PYTHONHASHSEED` `1`/`31415`/`2026` invariance and 7 negative tampering/collision/missing-mode/legacy-drift controls + `test_shadowdark_0136` + `test_shadowdark_0135` + `test_shadowdark_0133` + `test_shadowdark_remediation`) **`35` ran (`22` passed, `13` historical skips, `0` failures)**; `local-rag` **`17/17` OK** + baseline preflight (`INT-20261225-001`, `0` defects/warnings); `validate_artifact.py` passed both common and Shadowdark `1.11` GUP schemas; `scan_agent_queues.py --json` routed `GUP-MIG-DEC-2026-0137-r01` cleanly to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`). Zero live canonical/registry/source edits (`13/13` `INT-20261225-001` hashes untouched).

**Next owner — Independent Graph Reviewer (plus fresh isolated Blind Source Reader).** Obtain a fresh sealed blind inventory for the `3` weapon-table passages (`SD p.37`, `CS2 p.17`, `CS3 p.20`; `49` nonblank lines), independently verify `GUP-MIG-DEC-2026-0137-r01` + `DEC-2026-0137` (`1` new node `tbl_new_gear_weapons`, `38` exact additions including `sd07`/`sd17`/`sd20`), reconcile all `88` Analyst + blind findings with expanded individual direct checks, carry forward all `39` CS2 paths across `15` book selections, and publish Review (`approval_ready: true`) + Approved bundle.

### Entry 157 — 2026-12-25 — Graph Review returns weapon migration to Builder

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0137-r01-r01.yaml) (`sha256:4b04ccfb12d188fb963d427fefdfd1d9f48361a65f4c55174e064617d3de9148`) requires revision of Builder commit `c269317`. The isolated reader sealed 236 findings. The [audit](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0137-r01-r01.evidence/check.json) reconciled all 324 findings across 49 nonblank lines. All 138 paths passed, including all 39 prior CS2 paths. Both endpoints passed across 15 scopes (4,140 checks). All four artifacts reproduced exactly. The targeted suite passed 22 with 13 historical skips.

The staged approval with one registration passed 16 of 17 Integrator checks. Row 35 needs the new CS3 table and fails as an ordinary addition. Moving only row 35 to pending makes Integrator append it last, violating DEC-2026-0137. The 38 assertions and table identity are supported. No Approved bundle published. All 13 live hashes unchanged.

### Entry 158 — 2026-12-25 — Builder escalation on `DEC-2026-0137` row-35 registration/append-order conflict

Consumed [REV-GUP-MIG-DEC-2026-0137-r01-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0137-r01-r01.yaml) (`sha256:4b04ccfb…`, `revision_required`, blocking finding `cs3-registration-order`) on `rotation/shadowdark-weapon-modes-reach` (Reviewer commit `e7bc314`, Builder predecessor `c269317`, base `main` `9882b2c`, unchanged `INT-20261225-001` `sha256:db9be902…` and `GUP-MIG-DEC-2026-0137-r01` `sha256:752a2316…`). Builder (`primary-agy-1210c262`, Constitution `1.11` context `cache_hit`) independently reproduced the `verify_bundle` failure on ordinary row `35` (`tbl_new_gear_weapons CONSTRAINS cbt_attack_roll`, `4feca639…`) under real `node_operations.count == 1`, verified prior Shadowdark `pending_additions` precedent (`GUP-MIG-DEC-2026-0119-r01` `[1..41]`/`[42..56]` and `GUP-MIG-DEC-2026-0120-r01` `[7..25]`/`[26..28]`), proved counterfactual `verify_bundle` passes (`0` failures) for both zero-Integrator-change options (yielding identical canonical `edges_master.csv` `sha256:85133f7f…`), and published create-only Builder escalation:

- [ESC-2026-12-25T06.03.10.603Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T06.03.10.603Z.yaml) `sha256:7eac278feaca21e9ca6cafeb0e5218b7b1eeeeb54d89f6d8dfe9a4b5488406c1`

- **Questions to Architect (`Q1`–`Q3`):** (`Q1`) Rule between **Option A1 (Recommended)** — reorder the 38 additions so ordinary additions occupy CSV rows `1..37` (shifting the 3 Core 2-slot rows to `35..37`) and `tbl_new_gear_weapons` edge `4feca639…` occupies CSV row `38` in `pending_additions` (monotonic `1..38` CSV and append order, zero Integrator code changes, `csv_sha256: ec736ff5…`, projected `edges_master.csv` `sha256:85133f7f…`) — vs **Option A2** (unchanged `r01` CSV, `pending_additions: [35]`, explicit `[1..34, 36, 37, 38, 35]` append order, same `85133f7f…` canonical hash) vs **Option B** (modify shared `operations.py` `added_rows` to sorted CSV order under `IMP`/`REV-IMP`); (`Q2`) confirm authority pinning for `GUP-MIG-DEC-2026-0137-r02` and Builder's real-registration `verify_bundle` + apply byte-match test requirement; (`Q3`) confirm carrying forward `REV-GUP-MIG-DEC-2026-0137-r01-r01`'s sealed blind inventory (`blind_fresh_137`, `324` reconciled findings, `138` paths) unchanged into `r02` review.
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed; `scan_agent_queues.py --json` routed `ESC-2026-12-25T06.03.10.603Z` cleanly to **`ARCHITECT-ESC`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`); `13/13` live `INT-20261225-001` files untouched; no `r02` GUP or live edits made.

**Next owner — Architect.** Rule on `ESC-2026-12-25T06.03.10.603Z` on `rotation/shadowdark-weapon-modes-reach` and return Decision to Builder to publish `GUP-MIG-DEC-2026-0137-r02`.

### Entry 159 — 2026-12-25 — Architect resolves CS3 registration order

[DEC-2026-0138](rulesets/shadowdark/escalations/decisions/DEC-2026-0138.yaml) (`sha256:9392232c21f92589f6f4b9842da734f356217bf0bdd926ec1763938fa051f0ea`) resolves the [Builder escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T06.03.10.603Z.yaml) at `d1ea945`. Option A1 places the independent Core slot costs at 35–37 and the CS3 table constraint alone at 38 pending registration. This preserves both the source assertions and the Integrator’s ordinary-first append order.

Verified the pins, 13 live hashes, 0119 and 0120 precedent, operation classification with one registration, expected CSV (`sha256:ec736ff5bcc6542f30a0c190dfbf116db70a07c32500b7510463108b1b6047d2`) and projected edge bytes (`sha256:85133f7f1b4dbb0c15806834b268bb2a7d6e56ea09cbfd3fbadd2c64a0cbd77c`). The unchanged scope permits reuse of the sealed blind inventory. Reconcile again against the new snapshot. No live changes.

### Entry 160 — 2026-12-25 — Builder successor `GUP-MIG-DEC-2026-0137-r02` (Option A1 under `DEC-2026-0137` + `DEC-2026-0138`)

Consumed [REV-GUP-MIG-DEC-2026-0137-r01-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0137-r01-r01.yaml) (`sha256:4b04ccfb…`) under joint authority `[DEC-2026-0137, DEC-2026-0138]` ([DEC-2026-0138](rulesets/shadowdark/escalations/decisions/DEC-2026-0138.yaml) `sha256:9392232c…`) on `rotation/shadowdark-weapon-modes-reach` (Architect predecessor `5402a28`, base `main` `9882b2c`, unchanged `INT-20261225-001` `sha256:db9be902…` and `4/4` immutable `r01` artifacts). Builder (`primary-agy-1210c262`, Constitution `1.11` context `cache_hit`) updated [shadowdark_0137.py](tooling/builder/src/adnd1e_builder/shadowdark_0137.py) and [test_shadowdark_0137.py](tooling/tests/test_shadowdark_0137.py) to implement Option A1 (`37` ordinary additions at CSV rows `1..37` with `sd07`/`sd17`/`sd20` at `35..37`; sole `tbl_new_gear_weapons` constraint `4feca639…` at CSV row `38` in `pending_additions`), verified end-to-end staged `adnd1e_integrator.integrate.verify_bundle` + isolated `adnd1e_integrator.integrate.integrate` with real `node_operations.count == 1` (`tbl_new_gear_weapons`) matching all `4/4` projected canonical/registry files byte-for-byte, and published create-only successor bundle:

- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0137/r02/projection.json) `sha256:7b24a4b7ef3ab8e00284212404e264b050443c9c8df4b50d3d3026cc93bc9fc3`
- [GUP-MIG-DEC-2026-0137-r02.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0137-r02.edges.csv) `sha256:ec736ff5bcc6542f30a0c190dfbf116db70a07c32500b7510463108b1b6047d2` (`38` rows: `1..37` ordinary + `38` pending; exact match to `DEC-2026-0138.successor.expected_csv_checksum`)
- [GUP-MIG-DEC-2026-0137-r02.validation.json](build/reports/GUP-MIG-DEC-2026-0137-r02.validation.json) `sha256:0699a1fe07319b602f131a1ab2713f0bce4b5ede0d2d656bc24e3479b1fd2946`
- [GUP-MIG-DEC-2026-0137-r02.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0137-r02.yaml) `sha256:ff8a63d95a017c035509ca22dce409946bd3805eb719472b111096b7bbc4b93f` (`revision: 2`, `supersedes: GUP-MIG-DEC-2026-0137-r01`, `operation_index_checksum: sha256:98784e23114ff186328271022fe6d590419f21a26b6e9ab74319a0896be7e768`)

- **Projected state & real-registration E2E proof:** `2,036` assertions (`1,998` preserved byte-for-byte + `37` ordinary + `1` pending = `38` additions), `765` canonical nodes (`+1` `tbl_new_gear_weapons`), `1,060` registry rows (`33` exact endpoint degree deltas), `269` snapshot-rebound evidence records (`publication_snapshot: f8a55286…`, `candidate_snapshot: f7a61459…`), `38` new `exact_page_section` links (`0` corpus `exact_page_entity_match`, `2` SD shared preserved), and staged `local-rag` (`2,036`/`765`/`269`, `0` defects/warnings). Unchanged `adnd1e_integrator.integrate.verify_bundle` passed `100%` (`0` failures) and isolated `adnd1e_integrator.integrate.integrate()` with real `tbl_new_gear_weapons` registration (`batch.after.findings == 0`) matched all `4/4` canonical/registry projected hashes byte-for-byte: `edges_master.csv` (`sha256:85133f7f1b4dbb0c15806834b268bb2a7d6e56ea09cbfd3fbadd2c64a0cbd77c`), `nodes_master.csv` (`sha256:6aecd1b319dfaa511f2e46f7483ae04ae8b28bef70562dbb15ed6a911bdb2f4e`), `graph.json` (`sha256:6a5a00d3953e1fede4ecc9bb0e2f352e27e25962fbd0f1026f00847f8fd4b259`), and `registries/nodes.csv` (`sha256:ec6898afd1f918f9ee47ae0adc40f47dfabe491ea7d0065fb00a229ae22c193d`).
- **Tests & validation:** Full Builder suite **`972` ran (`933` passed, `39` skipped, `0` failures)**; targeted Shadowdark suites (`test_shadowdark_0137` incl. 3-seed `PYTHONHASHSEED` `1`/`31415`/`2026` invariance, real `verify_bundle` + isolated `integrate()`, 4 registration controls [ordinary row 38 / missing registration / false dependency / wrong ordering] & 7 data controls + `0136`/`0135`/`0133`/remediation) **`36` ran (`23` passed, `13` historical skips, `0` failures)**; `local-rag` baseline preflight + **`17/17` OK**; dual GUP schema validation passed; `scan_agent_queues.py` routed `GUP-MIG-DEC-2026-0137-r02` cleanly to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`). Zero live canonical/registry/source edits (`13/13` `INT-20261225-001` + `4/4` `r01` hashes untouched).

**Next owner — Independent Graph Reviewer.** Verify `GUP-MIG-DEC-2026-0137-r02` under `[DEC-2026-0137, DEC-2026-0138]` (`37` ordinary rows + row `38` pending, real `tbl_new_gear_weapons` registration in `verify_bundle` + isolated apply), verify & carry forward the `blind_fresh_137` seal per `DEC-2026-0138` Q3 with fresh reconciliation bound to `r02` snapshot (`f7a61459…`) across all `324` findings, `138` paths, and `15` book scopes (`4,140` endpoint checks), and publish Review (`approval_ready: true`) + Approved bundle to Integrator.

### Entry 161 — 2026-12-25 — Independent Graph Review approves weapon migration r02

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0137-r02-r01.yaml) (`sha256:9dc5a9f4a6f4e8cecfeb5fbe1c45d5cfcadb8b25b5e4e881f93533f3cd9c1528`) closes the registration issue at Builder commit `4f262ef`. All 38 assertions and the CS3 table are approved. Only row 38 depends on registration. Both Decisions are pinned. The staged package passed 16/16 Integrator checks and isolated application reproduced the four graph and registry files byte for byte. Verification passed again on disk and through the ready queue.

Reverified the original blind seal under DEC-2026-0138 Q3. The [fresh resolution](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0137-r02-r01.evidence/resolution.json) binds all 324 findings to the r02 snapshot. The [audit](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0137-r02-r01.evidence/check.json) passed 138 paths including all 39 prior CS2 paths. Scoped retrieval passed 4,140 endpoint checks. All four Builder artifacts reproduced exactly and all 13 projected hashes matched. Targeted tests passed 23 with 13 historical skips. Live release unchanged.

### Entry 162 — 2026-12-25 — Cross-book weapon modes, reach, CS3 table & Core 2-slot integration (`INT-20261225-002`), Integrator

Verified [APPROVED-GUP-MIG-DEC-2026-0137-r02-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0137-r02-r01.yaml) (`sha256:fa626992…`) and [REV-GUP-MIG-DEC-2026-0137-r02-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0137-r02-r01.yaml) (`sha256:9dc5a9f4…`) under joint authority `[DEC-2026-0137, DEC-2026-0138]` on `rotation/shadowdark-weapon-modes-reach` (base `main` `9882b2cbfd115c07253139fa191ef09a39321517`, Builder `r02` `4f262efa7eb6cda712077dcabb38f8517561d716`, Reviewer predecessor `385942ac1820217d77b6849a2ea0e7388e1377ba`) via [release_0137.py](tooling/integrator/src/adnd1e_integrator/release_0137.py). Implemented the `DEC-2026-0137` + `DEC-2026-0138` release-aware partial-state guard in [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py) (`23/23` OK, guarding `(764, 1998)` vs `(765, 2036)` and rejecting partial modes, reach, distance, CS3 table/node, Core 2-slot, extra-mode, and authority mismatches). Passed `16/16` `verify_bundle`, all pinned inputs, `DEC-2026-0138` Q3 carried-forward `blind_fresh_137` seal, Constitution `1.11` + isolated historical replay of all 4 signed releases (`1,162` passages), injected post-publication rollback proof (`rollback`), and two byte-identical isolated rehearsals (`first`, `second`) executing unchanged `adnd1e_integrator.integrate.integrate()`, then applied transactionally:

- [Manifest INT-20261225-002](rulesets/shadowdark/manifests/INT-20261225-002.json) `sha256:63b507667125f7c264c7e436fadafe6bdd4a5fc7e6ff998c9100031da765a409`
- [Validation report](rulesets/shadowdark/reports/INT-20261225-002.validation.json) `sha256:f4aa3fcff206cfd4698d5fdf5f0e37a7f37da00e6b72c29a9e239e4bae03eb2f`
- [Diff summary](rulesets/shadowdark/reports/INT-20261225-002.diff.md) `sha256:8dd4a59d68da88a21ceb23295a7c2b70eb96189ab205353c851ff3fdd9fc0cf3`
- [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261225-002-APPROVED-GUP-MIG-DEC-2026-0137-r02-r01.json) `sha256:567cfd57158662d5476e8df556aac9ac1292d56f76b8b25963d61cda9ec1f628`

- **Live release state:** Exact Option A1 canonical/registry hashes verified (`edges_master.csv` `sha256:85133f7f…`, `nodes_master.csv` `sha256:6aecd1b3…`, `graph.json` `sha256:6a5a00d3…`, `registries/nodes.csv` `sha256:ec6898af…`), `2,036` assertions (`1,998` untouched baseline rows preserved byte-for-byte in exact order + `37` ordinary rows `1..37` [incl. `sd07`/`sd17`/`sd20` at `35..37`] + `1` pending row `38` `tbl_new_gear_weapons CONSTRAINS cbt_attack_roll`), `765` canonical nodes (`+1` `tbl_new_gear_weapons`), `1,060` registry rows (`33` exact derived endpoint degree deltas), `38` new `exact_page_section` links (`0` corpus `exact_page_entity_match`, `0` defects, `2` SD shared links preserved, CS1 links byte-identical), `269` `assertion_evidence.jsonl` records snapshot-rebound only, and `13/13` rollback snapshot backups verified under `build/snapshots/INT-20261225-002/`.
- **Post-integration verification:** All `13/13` live hashes matched; live `retrieval.py check` (`OK: 269 evidence records for 124 shared assertions`); `324` findings reconciled (`88` Analyst + `236` `blind_fresh_137`), `138` removal paths (incl. `39` carried-forward CS2 paths) across all `15` book selections (`4,140` endpoint checks) verified; `mechanical_audit.py --check` matched `check.json` (`snapshot: f7a61459…`, `0` citation failures); `adnd1e_integrator validate` (`2,036` edges, `765` nodes, `0` findings); `local-rag` preflight (`INT-20261225-002`, `2,036`/`765`/`269`, `0` defects, `0` warnings) & `local-rag` tests (`17/17` OK); full `tooling/tests` (`153` ran, `125` passed, `28` skipped, `0` failures) & full `tooling/reviewer/tests` (`76` ran, `53` passed, `23` skipped, `0` failures); Integrator `ready_queue` (`0` ready, `0` integrity issues); `scan_agent_queues.py` (`0` diagnostics on `0137`/`0138`/`INT-20261225-002`, unchanged `LineageErrorCount: 37`). Fast-forwarded local `main` to exact verified branch tip (no remote push).

### Entry 163 — 2026-12-25 — SD p. 137 `TAVERN DRINKS TABLE` `item_gear` & operative drink audit escalation, Analyst

Branched `rotation/shadowdark-tavern-drinks-audit` from clean local `main` (`74fcfdc8c4f8e9a090d4691de3e9ce276dc1ffbb`, `INT-20261225-002` `sha256:63b50766…`). Analyst (`primary-agy-1210c262`, Constitution `1.11` context `cache_hit`; `shadowdark_source` MCP verified at snapshot `7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92` matching all 4 approved JSONL exports) audited `shadowdark:SD:the-game-master:taverns:tavern-drinks-table` (SD p. 137, sole tavern drinks table across all 4 Shadowdark books; `CS1`–`CS3` confirmed `0`) with context passages (`SD pp. 136–137 TAVERNS`, `SD pp. 34–35 GEAR`, `SD p. 85 CONDITIONS`, `SD pp. 178–179 TAVERN ENCOUNTERS TABLE`):

- [Escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T16.29.41.617Z.yaml) `sha256:928ce61269fbfeec8b2fa310f330d0d01e1dee21b2e3cd1788fb6fc8ddda1d89`
- [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T16.29.41.617Z/scope.txt) `sha256:4b638f02cdf392bb7a68d1f16c9b324a600d7eea7930f6d99dcc6f13782cb0c8` (`1` passage, `15` nonblank lines)
- [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T16.29.41.617Z/analyst.json) `sha256:d8502e897820c75cf7aefa54060c29a6972648b90eaf4889420c850358a9498e` (`38` atomic findings across `15/15` nonblank lines; `source_snapshot: a00c8f6b…`, `audit_snapshot: a7bfee6c…`)

- **Key findings (`Q1`–`Q4`):**
  - **9 unsupported `CLASSIFIED_AS item_gear` rows (`Q1`):** All 9 SD p. 137 tavern drink `item_gear` rows (`L291`, `L319`, `L373`, `L377`, `L397`, `L632`, `L673`, `L675`, `L699`) violate Constitution `1.11` Section 2.4 (no gear-slot assignment or gear rule; pricing/table/prefix alone never establishes membership; all 9 drink nodes stay active via their operative drink-effect siblings; `item_gear` degree `22 → 13`, `0` nodes retired, `0` evidence rows impacted). Recommends **Option 1A** (remove all 9 following `DEC-2026-0130` precedent).
  - **4 unmodeled operative drink dependencies surfaced on the same table (`Q2`):** Using only existing registered nodes (`0` new node registrations): Barnacle grog (`d12 = 1`) `abil_constitution FEEDS_INTO item_barnacle_grog` (`resist blindness check`) + `item_barnacle_grog MODIFIES rule_check` (`lost sense`, `on failed Constitution check`, `worsens/read`, mirroring `L1153 spell_blind_deafen`); Clear spirits (`d12 = 5`, already registered at degree 0) `item_clear_spirits MODIFIES tbl_tavern_drinks` (`negative drink effect`, `when ending another drink effect`, `negates/read`); Autumn mead (`d12 = 7`, already registered at degree 0) `item_autumn_mead MODIFIES tbl_tavern_drinks` (`next drink effect`, `on next drink`, `neutral/read`). House ale (`d12 = 6`) is pricing/flavor only (`item_house_ale` stays degree 0). Recommends **Option 2A** (complete table remediation: `2,036 - 9 + 4 = 2,031` assertions, `765 → 767` canonical nodes via 2 degree-0 registered activations, `1,060` registry rows) via two mandatory companion GUPs (`DEC-2026-0130` precedent, `Q3`), vs **Option 2B** (9 removals only via single `decision_migration_v1` → `2,027` assertions, `765` nodes).
  - **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed; `mechanical_audit.py` verified `15/15` nonblank lines and `0` citation failures; `scan_agent_queues.py --json` routed cleanly to **`ARCHITECT-ESC`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`); `13/13` live `INT-20261225-002` hashes untouched.

**Next owner — Architect.** Rule on `ESC-2026-12-25T16.29.41.617Z.yaml` on `rotation/shadowdark-tavern-drinks-audit` (`Q1`–`Q4`) and return Decision to Analyst for immediate Builder relay.

### Entry 164 — 2026-12-25 — Architect resolves Tavern Drinks Table audit

[DEC-2026-0139](rulesets/shadowdark/escalations/decisions/DEC-2026-0139.yaml) (`sha256:ca256af2db3adc9054dba24f4de2fd6e36c045612a5cba00b7fda352a03623d2`) answers the [Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T16.29.41.617Z.yaml) at `abf3c7b`. Options 1A and 2A remove nine unsupported gear classifications and add four dependencies for Barnacle grog, Clear spirits and Autumn mead. Preserve all nine existing effects, selection, encounter reference and Core gear rows. House ale remains a pricing rule in prose.

Verified 13 baseline hashes, the 38 findings covering 15 nonblank lines and the single-table scope. The isolated edge replay preserved 2,027 original rows and produced four exact section links without citation defects. Expected totals are 2,031 assertions, 767 nodes and 1,060 registry entries. Require two registered activations and one atomic release of the DEL and CSV companions. Live data unchanged.

### Entry 165 — 2026-12-25 — Tavern Drinks Table companion migration plans (`GUP-MIG-DEC-2026-0139-DEL-r01` + `GUP-MIG-DEC-2026-0139-CSV-r01`), Builder

Received [DEC-2026-0139](rulesets/shadowdark/escalations/decisions/DEC-2026-0139.yaml) (`sha256:ca256af2db3adc9054dba24f4de2fd6e36c045612a5cba00b7fda352a03623d2`) on `rotation/shadowdark-tavern-drinks-audit` at Architect commit `fab81cef06ae94bebe4e280c29e4afbf16ac5df3` (Analyst predecessor `abf3c7b93a88c658453375c2e8b892a2d2c746cb`, base `main` `74fcfdc8c4f8e9a090d4691de3e9ce276dc1ffbb`, baseline [INT-20261225-002](rulesets/shadowdark/manifests/INT-20261225-002.json) `sha256:63b507667125f7c264c7e436fadafe6bdd4a5fc7e6ff998c9100031da765a409`). Following Analyst return and immediate Builder relay in primary session `primary-agy-1210c262` (`DEC-2026-0131`, Constitution `1.11` context `cache_hit`), built [shadowdark_0139.py](tooling/builder/src/adnd1e_builder/shadowdark_0139.py) and [test_shadowdark_0139.py](tooling/tests/test_shadowdark_0139.py) and published all six create-only companion artifacts under sole authority `DEC-2026-0139` (`Options 1A + 2A`, `standalone_release: false`):

- [Shared projection](books/shadowdark/sd/artifacts/evidence/DEC-2026-0139/r01/projection.json) `sha256:6322007f42929f2d77bb62865514561175716184bb13b70edc8cc9798020ea13`
- [DEL companion plan](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0139-DEL-r01.yaml) `sha256:17e83884f42749d29a928b9e06719f34ced1473ae1e4f6072255a58ce2810974` (`operation_model: decision_migration_v1`, `9` unsupported SD p. 137 `CLASSIFIED_AS item_gear` removals at `L291`, `L319`, `L373`, `L377`, `L397`, `L632`, `L673`, `L675`, `L699` with complete before-images and `replacement_edge: null`)
- [DEL validation report](build/reports/GUP-MIG-DEC-2026-0139-DEL-r01.validation.json) `sha256:7062118b6b045e84a00979811585ce96b97797d2ac4614500970ae24791dcf32`
- [CSV companion plan](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0139-CSV-r01.yaml) `sha256:8a6e142859bf91af67f125e506cb06cf92269c298391f07a37d5a7e4ad8e7d70` (`4` ordinary additions `1..4`, `pending_additions: []`, `updates: []`, `node_changes.activate_registered: [item_clear_spirits, item_autumn_mead]`, `0` new registrations)
- [CSV edges](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0139-CSV-r01.edges.csv) `sha256:992a61744096e29d1697dbb22ccc19ff2f829b9ae3784be97bf797c6d0f416c9`
- [CSV validation report](build/reports/GUP-MIG-DEC-2026-0139-CSV-r01.validation.json) `sha256:5d5b66d6250bb3c6b062113b858c23201a0e6804e7020efd460afa92fbce3a65`

- **Projected state & checks:** Exact `expected_edges_checksum` `sha256:8f19406bef470676c5a18621dcedc6e47ca3af15749ba82303583e40378adf5e`; `2,031` assertions (`2,027` preserved byte-for-byte in relative order), `767` canonical nodes (`+2` registered degree-0 activations; `item_house_ale` remains degree `0`), `1,060` registry rows (`0` added, `15` exact degree deltas with `item_gear: 22 → 13`), `2,031` passage links (`4` new `exact_page_section`, `0` entity fallback, `0` citation defects, `2` SD `multi_passage_shared` preserved, all `2,027` surviving links verified with exact `edge_csv_line` shifts), `269` evidence records preserved identically except snapshot rebinding, `14` drink dependencies verified across all `15` non-empty book scopes, and real `verify_bundle` + isolated joint replay byte-matched all 4 canonical/registry hashes (plus negative controls for missing companion, corrupted before-image, duplicate registration, partial activation, and collisions).
- **Validation:** Full Builder suite `972` tests (`OK`, `39` skipped); targeted Shadowdark regression suites `39` tests (`OK`, `17` baseline-gated skips, including `test_shadowdark_0139` 3-seed `PYTHONHASHSEED` invariance); dual GUP schema validation (`common/gup.schema.json` + `shadowdark/graph/gup.schema.json`) passed on BOTH companions; `retrieval.py check` (`269` evidence records OK); `local-rag` preflight (`INT-20261225-002`, `0` defects/warnings) + `17/17` tests OK; `scan_agent_queues.py --json` routed BOTH companions cleanly to `REVIEWER-DECISION-MIGRATION` (`0` diagnostics, unchanged `LineageErrorCount: 37`); `13/13` live `INT-20261225-002` hashes untouched. Left Integrator-owned `integrate.py` and `test_november6_audit_regressions.py` untouched.

**Next owner — Independent Graph Reviewer.** Perform fresh isolated blind reading of SD p. 137 `TAVERN DRINKS TABLE` (`15` nonblank lines, `38` Analyst findings), review BOTH companion plans together (`GUP-MIG-DEC-2026-0139-DEL-r01` + `GUP-MIG-DEC-2026-0139-CSV-r01`), pin `registered_activations_verified`, and publish both Approved bundles together (`standalone_release: false`). No live edits, no push.

### Entry 166 — 2026-12-25 — Independent Graph Review approves both Tavern Drinks plans

[CSV Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0139-CSV-r01-r01.yaml) and [DEL Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0139-DEL-r01-r01.yaml) approve only the joint release at Builder commit `21fe073`. The fresh blind reader sealed 76 findings. The [audit](books/shadowdark/sd/artifacts/evidence/REV-DEC-2026-0139-r01/r01/check.json) reconciled 114 findings, with 14 direct tests and 420 aspect-scoped endpoint checks. All nine unsupported classifications disappear. Clear Spirits and Autumn Mead activate existing identities. All six Builder artifacts reproduced exactly. Both staged and on-disk bundles passed verification (18 CSV and 26 DEL checks). Targeted tests passed 22 with 17 historical skips. All 13 live files unchanged.

The queued SD p.14 shared citation at CSV line 20 blocks unrestricted Constitution retrieval. The drink-specific aspect resolves correctly. Preserve the shared links and include this regression case in the p.14 follow-up.

### Entry 167 — 2026-12-25 — Tavern Drinks Table joint companion integration (`INT-20261225-003`, `DEC-2026-0139`), Integrator

Integrated both mandatory [DEC-2026-0139](rulesets/shadowdark/escalations/decisions/DEC-2026-0139.yaml) (`sha256:ca256af2…`) approved companion bundles atomically against [INT-20261225-002](rulesets/shadowdark/manifests/INT-20261225-002.json) (`sha256:63b50766…`) on `rotation/shadowdark-tavern-drinks-audit` from Reviewer commit `81b5ed84da58a397b7a24be3b6fec515ce12c486` (Builder `21fe073ef90f08b2814ecd6221d8897b43b7b975`, base `main` `74fcfdc8c4f8e9a090d4691de3e9ce276dc1ffbb`, Integrator session `primary-agy-1210c262` Constitution `1.11` context `cache_hit`):

- **Approved pair verified (`standalone_release: false`):**
  - [APPROVED CSV](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0139-CSV-r01-r01.yaml) `sha256:7867a12c2a11568ed6cb77a191862fbeb7daab75b9f494aa6a7683454cf78d64` (`verify_bundle 18/18`) + [CSV Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0139-CSV-r01-r01.yaml) `sha256:130dceaf…`
  - [APPROVED DEL](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0139-DEL-r01-r01.yaml) `sha256:d80a47ac0c469d2d57d4e7c14b58cdc4982ebdf2ac1a16041e179cdfa0a56e08` (`verify_bundle 26/26`) + [DEL Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0139-DEL-r01-r01.yaml) `sha256:439bc40b…`
- **Integrator-owned guards & runner (`exact_diff_ownership`):**
  - [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py): guarded both `DEC-2026-0139` lineages (`CSV`, `DEL`, and unguarded pair) against standalone generic execution before any write.
  - [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py): added release-aware `DEC-2026-0139` guard rejecting partial removals, missing/altered additions, partial activations, unauthorized `item_house_ale` activation, and authority drift while preserving prior release checks by stable identities (`24` tests, `OK`, `3` historical skips).
  - [release_0139.py](tooling/integrator/src/adnd1e_integrator/release_0139.py): verified admission, standalone dispatch rejections, injected failure & byte-for-byte rollback proof, two byte-identical isolated rehearsals, and single live atomic transaction.
- **Published integration artifacts (`INT-20261225-003`):**
  - [Manifest INT-20261225-003](rulesets/shadowdark/manifests/INT-20261225-003.json) `sha256:cee32523a1adbb5c2d1af3394ee1689b91cd30f72ff68bca9e07f34125b55f03`
  - [Validation report](rulesets/shadowdark/reports/INT-20261225-003.validation.json) `sha256:ae2f3dfbd791db9da055b3a5e4d5270c635ac05b5c83d13ec5bc6c19dda8c809`
  - [Diff summary](rulesets/shadowdark/reports/INT-20261225-003.diff.md) `sha256:26daca1d6c13610ec233445b9895d6f7326071129bcf8b051834c568ee57d381`
  - [CSV consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261225-003-APPROVED-GUP-MIG-DEC-2026-0139-CSV-r01-r01.json) `sha256:886c7bf6a758f0e893433bdfb5062abce1ae0c369447c0558da5fe2979bafd44`
  - [DEL consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261225-003-APPROVED-GUP-MIG-DEC-2026-0139-DEL-r01-r01.json) `sha256:08c0025e4a827fe5120b02a58b65756f86d07d37ba7d8f738929b59f4b3a38a9`
- **Live release state & post-integration verification:** All `13/13` live hashes matched `projection.json` (`edges_master.csv` `sha256:8f19406b…`, `nodes_master.csv` `sha256:77c1dbdc…`, `graph.json` `sha256:c46a10a8…`, `registries/nodes.csv` `sha256:5684776f…`); `2,031` assertions (`2,027` surviving rows preserved byte-for-byte in exact relative order; `9` unsupported SD p. 137 `item_gear` rows removed; `4` operative drink dependencies added), `767` canonical nodes (`+2` degree-0 registered activations `item_clear_spirits` & `item_autumn_mead`; `item_house_ale` remains degree `0`), `1,060` registry rows (`item_gear: 22 → 13`), `2,031` passage links (`4` new `exact_page_section`, `0` entity fallback, `0` citation defects, `2` SD p. 14 `multi_passage_shared` links preserved for queued follow-up — incl. line 20 `abil_constitution` unrestricted-retrieval regression case), `269` rebound evidence records, and `13/13` rollback backups under `build/snapshots/INT-20261225-003/`. Verified live `mechanical_audit.py --check` (`114` reconciled findings, `14` removal tests, `15` nonblank lines, `0` citation failures), `420` aspect-scoped endpoint checks across all `15` book scopes, `adnd1e_integrator validate` (`2,031` edges, `767` nodes, `0` findings), `retrieval.py check` (`269` OK), `local-rag` preflight (`INT-20261225-003`, `2,031`/`767`/`269`, `0` defects, `0` warnings) & `17/17` tests OK, `tooling/tests` (`156` ran, `OK`, `31` skipped), `tooling/reviewer/tests` (`77` ran, `OK`, `23` skipped), Integrator `ready_queue` (`0` ready, `0` integrity issues), and `scan_agent_queues.py` (`0` items / `0` diagnostics for `0139`, unchanged `LineageErrorCount: 37`). Fast-forwarded local `main` to exact verified tip (no remote push).

### Entry 168 — 2026-12-25 — SD p. 14 `multi_passage_shared` citations & Packet 003 audit escalation, Analyst

Branched `rotation/shadowdark-sd-p14-starting-level` from clean pushed `main` (`ee56dfc1e701a2780b361044051b9178b67541f7`, [INT-20261225-003](rulesets/shadowdark/manifests/INT-20261225-003.json) `sha256:cee32523…`). Analyst (`primary-agy-1210c262`, Constitution `1.11` context `cache_hit`; `shadowdark_source` MCP verified at snapshot `7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92` matching all 4 approved JSONL exports) audited the sole remaining `2` `multi_passage_shared` citations across the entire 4-book Shadowdark corpus (`SD`: 2, `CS1`–`CS3`: 0) and all `3` passages of packet `003-character-overview-and-starting-level.md` (`SD pp. 12–14`):

- [Escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T18.27.48.051Z.yaml) `sha256:08407da9179068834975b1ea76f1d2bb8075ba124be6d69335c466a38500f27f`
- [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T18.27.48.051Z/scope.txt) `sha256:26045815d3b693d2f6b77e5a218b97c88e83faf018984e1cc31ea0387b6422d7` (`3` passages, `58` nonblank lines)
- [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T18.27.48.051Z/analyst.json) `sha256:0f8e7a5b18b607c42a86c25fcb32653884a70271c0103f79237cace5a735c90a` (`64` atomic findings across `58/58` nonblank lines; `source_snapshot: 24ac926f…`, `audit_snapshot: b92ab02d…`)

- **Key findings (`Q1`–`Q4`):**
  - **`L20` `abil_constitution FEEDS_INTO rule_hit_points` (`e08df1b8…`, `Q1`):** Currently unconditioned on empty container heading `SD p. 14 STARTING LEVEL`, blocking unrestricted retrieval for `abil_constitution` and `rule_hit_points`. Verbatim text confirms Constitution feeds HP only at 0-level (`0-LEVEL CHARACTERS`) and 1st-level (`1ST-LEVEL CHARACTERS`), not at levels 2+ (`SD p. 39 INCREASED HP`). Recommends **Option 1A** (remove `L20`, add two level-conditioned rows `at zero level` [`fefbb63d…`] on `0-LEVEL CHARACTERS` and `at first level` [`aff5eef6…`] on `1ST-LEVEL CHARACTERS`, both `exact_page_section`).
  - **`L284` `exp_level_zero ALTERNATIVE_TO exp_level_one` (`48f7eb05…`, `Q2`):** Currently on `SD p. 14 STARTING LEVEL`, blocking unrestricted retrieval for `exp_level_zero` and `exp_level_one`. Recommends **Option 2A** (in-place citation update to `SD p. 12 OVERVIEW` `### LEVEL`: *"You start at either 0 or 1st level"*, preserving exact ID `48f7eb05…` unchanged and resolving `exact_page_section`).
  - **2 operative packet 003 gaps (`Q3`):** Using only existing registered nodes (`0` new registrations, `0` degree-0 activations): (a) `1ST-LEVEL CHARACTERS` line 13 HP replacement (`exp_level_one OVERRIDES rule_hit_points`, `zero-level hit points`, `upon reaching first level`, `8a411617…`), and (b) `OVERVIEW` line 51 weapon wielding constraint (`sys_class CONSTRAINS item_weapon`, `wieldable types`, `e28ababd…`, counterpart to `L1511 sys_class CONSTRAINS item_armor`). Recommends **Option 3A** (`2,034` assertions, `767` nodes, `1,060` registry rows, `0` `multi_passage_shared` corpus-wide).
  - **Packaging & Integrator-owned test/guard files (`Q4`):** Recommends paired `DEL` + `CSV` companions (`standalone_release: false`, since `L20` precedes `L284`) and flags `integrate.py`, `test_november6_audit_regressions.py`, and `test_shadowdark_edge_links.py` (line 156 `len(shared) == 2`) for Integrator `exact_diff_ownership` plus unrestricted `scoped_node_evidence` regression tests for all 4 previously blocked nodes.
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed; `mechanical_audit.py` verified `58/58` nonblank lines and `0` citation failures; `scan_agent_queues.py --json` routed cleanly to **`ARCHITECT-ESC`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`); `13/13` live `INT-20261225-003` hashes untouched.

**Next owner — Architect.** Rule on `ESC-2026-12-25T18.27.48.051Z.yaml` on `rotation/shadowdark-sd-p14-starting-level` (`Q1`–`Q4`) and return Decision to Analyst for immediate Builder relay.

### Entry 169 — 2026-12-25 — Architect resolves starting-level citations

[DEC-2026-0140](rulesets/shadowdark/escalations/decisions/DEC-2026-0140.yaml) (`sha256:28e1661c0eaad290763d08e36a9defb27edff8e6e9251d7f69e64b96e6c88cfa`) answers [the Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T18.27.48.051Z.yaml) at `39f61fa`. Options 1A, 2A and 3A split the Constitution input by starting level, preserve the alternative ID at SD p.12 OVERVIEW, and add the explicit HP replacement and class weapon constraint. The override requires `supersession_basis: explicit_replacement` under section 7. Apply the original L284 citation update before removing L20.

Verified all 13 baseline files and the three-passage inventory. Isolated replay produced 2,034 assertions, 767 nodes and zero shared or entity fallback citations. Unrestricted retrieval passed 90 checks across six nodes and 15 book scopes. Projected edge checksum `sha256:7e08633963182d4e0aeba955a6fe9e4f559dd472ad00251aabe4d0a12a4c2365`. Live graph unchanged.

### Entry 170 — 2026-12-25 — Packet 003 / SD p. 14 companion migration plans (`GUP-MIG-DEC-2026-0140-DEL-r01` + `GUP-MIG-DEC-2026-0140-CSV-r01`), Builder

Received [DEC-2026-0140](rulesets/shadowdark/escalations/decisions/DEC-2026-0140.yaml) (`sha256:28e1661c0eaad290763d08e36a9defb27edff8e6e9251d7f69e64b96e6c88cfa`) on `rotation/shadowdark-sd-p14-starting-level` at Architect commit `f6fd5bb4e85d459917bbf47df79b068267d6c59c` (Analyst predecessor `39f61fac3862c408065e453e88a40919161b98fe`, base `main` `ee56dfc1e701a2780b361044051b9178b67541f7`, baseline [INT-20261225-003](rulesets/shadowdark/manifests/INT-20261225-003.json) `sha256:cee32523a1adbb5c2d1af3394ee1689b91cd30f72ff68bca9e07f34125b55f03`). Following Analyst return and immediate Builder relay in primary session `primary-agy-1210c262` (`DEC-2026-0131`, Constitution `1.11` context `cache_hit`), built [shadowdark_0140.py](tooling/builder/src/adnd1e_builder/shadowdark_0140.py) and [test_shadowdark_0140.py](tooling/tests/test_shadowdark_0140.py) and published all six create-only companion artifacts under sole authority `DEC-2026-0140` (`Options 1A + 2A + 3A`, `standalone_release: false`):

- [Shared projection](books/shadowdark/sd/artifacts/evidence/DEC-2026-0140/r01/projection.json) `sha256:09edd09dfb5f1a750b99dc1fbabb731e7b02d02a23e8abff013713e33215b4ff`
- [DEL companion plan](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0140-DEL-r01.yaml) `sha256:448577ad22c09303b6f0dbab6194fd59b1f73a7f88940955fdd4c54d893e6a53` (`operation_model: decision_migration_v1`, removes original `L20` `e08df1b8…` with full before-image and `replacement_edge: null`; explicit successors `fefbb63d…` + `aff5eef6…` recorded in migration evidence)
- [DEL validation report](build/reports/GUP-MIG-DEC-2026-0140-DEL-r01.validation.json) `sha256:fa5e2422bb5b60cf6322b73ca69c912c54afc81d36faf20cf7b0be9f3b07184c`
- [CSV companion plan](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0140-CSV-r01.yaml) `sha256:6df9c2e30c0142931ec4d280d4e88e941453b12fefbfa84c5d33d45528d2d243` (row `1` updates original `L284` `48f7eb05…` to `SD p. 12 OVERVIEW` preserving exact ID; rows `2`–`5` append `abil_constitution -> rule_hit_points` [`at zero level` / `at first level`], `exp_level_one OVERRIDES rule_hit_points` [`supersession_basis: explicit_replacement`], and `sys_class CONSTRAINS item_weapon` [`wieldable types`]; `0` pending additions, `0` registrations, `0` activations)
- [CSV edges](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0140-CSV-r01.edges.csv) `sha256:63ec4f2b2b01ba787ac83c670beb2d0abd9d798b9f7048fc50b1397619b80d36`
- [CSV validation report](build/reports/GUP-MIG-DEC-2026-0140-CSV-r01.validation.json) `sha256:aea1acf7e1c29b136bea4a69fe68940c96fbfb654ae91ae48d279c465096104c`

- **Projected state & checks:** Exact `expected_edges_checksum` `sha256:7e08633963182d4e0aeba955a6fe9e4f559dd472ad00251aabe4d0a12a4c2365` (applied in order: update original `L284` → remove `L20` → append rows `2`–`5`); `2,034` assertions (`2,029` untouched rows preserved byte-for-byte in relative order), `767` canonical nodes, `1,060` registry rows (`5` exact degree deltas: `abil_constitution: 27→28`, `rule_hit_points: 56→58`, `exp_level_one: 8→9`, `sys_class: 8→9`, `item_weapon: 42→43`), `2,034` passage links (**`0` `multi_passage_shared`**, **`0` `exact_page_entity_match`**, `0` defects, `0` warnings across all 4 books; `5` changed/new `exact_page_section` links; all `2,029` surviving links verified with exact `-1` `edge_csv_line` shift after `L20`), `269` rebound evidence records, staged `local-rag` preflight (`Assertion: 2,034`, `CITATION: 2,034`, `selected_citations: 2,034`, `0` defects/warnings), all `24` direct dependencies verified, and **`90` unrestricted `scoped_node_evidence` queries** (all `6` endpoints × `15` book scopes, zero aspect/edge filters) passed. Real `verify_bundle` on both companions + isolated joint replay byte-matched all 4 canonical/registry hashes, and all negative controls passed.
- **Validation:** Full Builder suite `972` tests (`OK`, `39` skipped); targeted Shadowdark + edge-link regression suites `57` tests (`OK`, `20` baseline-gated skips, including `test_shadowdark_0140` 3-seed `PYTHONHASHSEED` invariance); dual GUP schemas valid on BOTH companions; `retrieval.py check` (`269` OK); `local-rag` preflight (`INT-20261225-003`, `0` defects/warnings) + `17/17` tests OK; `scan_agent_queues.py --json` routed BOTH companions cleanly to `REVIEWER-DECISION-MIGRATION` (`0` diagnostics, unchanged `LineageErrorCount: 37`); `13/13` live `INT-20261225-003` hashes untouched. Left all three Integrator-owned files (`integrate.py`, `test_november6_audit_regressions.py`, `test_shadowdark_edge_links.py`) untouched.

**Next owner — Independent Graph Reviewer.** Perform fresh isolated blind reading of all 3 packet 003 passages (`58` nonblank lines, `64` Analyst findings), review BOTH companion plans together (`GUP-MIG-DEC-2026-0140-DEL-r01` + `GUP-MIG-DEC-2026-0140-CSV-r01`), verify all `24` direct dependencies and unrestricted 6-node retrieval across `15` book scopes, and publish both Approved bundles together (`standalone_release: false`). No live edits, no push.

### Entry 171 — 2026-12-25 — Independent Graph Review approves packet 003 companions

[CSV Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0140-CSV-r01-r01.yaml) and [DEL Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0140-DEL-r01-r01.yaml) approve only the joint release at Builder commit `b24bb66`. The isolated reader sealed 120 findings. The [audit](books/shadowdark/sd/artifacts/evidence/REV-DEC-2026-0140-r01/r01/check.json) reconciled 184 findings over 58 nonblank lines and passed all 24 direct tests. All 90 unrestricted queries passed on the projected data, including Constitution and HP. All 2,034 assertions have selected citations.

All six Builder artifacts reproduced byte for byte. The decoded CSV update at original line 284, removal at line 20 and four additions reproduced the exact projected edges in that order. All 13 projected files matched. Staged, on-disk and queued approvals passed 18 CSV and 26 DEL checks. The targeted suite passed 37 tests with 20 historical skips. The 13 live files remain unchanged.

### Entry 172 — 2026-12-25 — Packet 003 / SD p. 14 joint companion integration (`INT-20261225-004`, `DEC-2026-0140`), Integrator

Integrated both mandatory [DEC-2026-0140](rulesets/shadowdark/escalations/decisions/DEC-2026-0140.yaml) (`sha256:28e1661c…`) approved companion bundles atomically against [INT-20261225-003](rulesets/shadowdark/manifests/INT-20261225-003.json) (`sha256:cee32523…`) on `rotation/shadowdark-sd-p14-starting-level` from Reviewer commit `d64938462c73c13980dcfc063c5a49c537ffa0bb` (Builder `b24bb66176d752ca530629c29a9f4d79b3e016b3`, base `main` `ee56dfc1e701a2780b361044051b9178b67541f7`, Integrator session `primary-agy-1210c262` Constitution `1.11` context `cache_hit`):

- **Approved pair verified (`standalone_release: false`):**
  - [APPROVED CSV](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0140-CSV-r01-r01.yaml) `sha256:be40f92d37016bc20661ce0c73bde37fdd305de52bf735231fb6d5048e03541e` (`verify_bundle 18/18`) + [CSV Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0140-CSV-r01-r01.yaml) `sha256:d845abc0…`
  - [APPROVED DEL](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0140-DEL-r01-r01.yaml) `sha256:1f53b37b8c7af76b743d9b979f6b2ce6b85cac29171373cae23816552722ead7` (`verify_bundle 26/26`) + [DEL Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0140-DEL-r01-r01.yaml) `sha256:d81fa68d…`
- **Integrator-owned guards & runner (`exact_diff_ownership`):**
  - [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py): guarded both `DEC-2026-0140` lineages (`CSV`, `DEL`, and unguarded pair) against standalone generic execution before any write.
  - [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py): added release-aware `DEC-2026-0140` guard rejecting citation-only drift, retained broad input, missing/misconditioned rows, wrong `supersession_basis`, and authority mismatches while preserving earlier release checks across shifted lines (`25` tests, `OK`, `3` skips).
  - [test_shadowdark_edge_links.py](tooling/tests/test_shadowdark_edge_links.py): required `0` live `multi_passage_shared` citations after `DEC-2026-0140` (retaining synthetic order-independence & unique treasure tests) and added `90` unrestricted `scoped_node_evidence` regression checks across all `6` endpoints × `15` book sets (`16/16` OK).
  - [release_0140.py](tooling/integrator/src/adnd1e_integrator/release_0140.py): verified admission (incl. `prior_implementation` HEAD pins), standalone dispatch rejections, injected failure & byte-for-byte rollback proof, two byte-identical rehearsals, and single live atomic transaction (update `L284` → remove `L20` → append rows `2`–`5`).
- **Published integration artifacts (`INT-20261225-004`):**
  - [Manifest INT-20261225-004](rulesets/shadowdark/manifests/INT-20261225-004.json) `sha256:07892e56180e3860060ae936b35ed62517497dbe3f0ccaae07a8373546878c5b`
  - [Validation report](rulesets/shadowdark/reports/INT-20261225-004.validation.json) `sha256:2b634862aa0958b457e1daa27f6b89abd79cf326de65c7e0396ed8fb4a8cf778`
  - [Diff summary](rulesets/shadowdark/reports/INT-20261225-004.diff.md) `sha256:58b072274c13c8747e8a46abcba6906b7183e7e08a42eda47f51a61d243c5d81`
  - [CSV consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261225-004-APPROVED-GUP-MIG-DEC-2026-0140-CSV-r01-r01.json) `sha256:77171fae18ffbfabc87fd12e6a6034a6c658fcf3157e9a137d0e853c50714062`
  - [DEL consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261225-004-APPROVED-GUP-MIG-DEC-2026-0140-DEL-r01-r01.json) `sha256:f8b74c457e616dbdf92e8ae4fcd98d7f302fb981132ee09f4f9ecc5881f04b8d`
- **Live release state & post-integration verification:** All `13/13` live hashes matched `projection.json` (`edges_master.csv` `sha256:7e086339…`, `nodes_master.csv` `sha256:708b2c8e…`, `graph.json` `sha256:b39ec5d1…`, `registries/nodes.csv` `sha256:41f577f8…`); `2,034` assertions (`2,029` untouched rows preserved byte-for-byte in relative order; `L284` updated in-place preserving `48f7eb05…`; `L20` retired with explicit successors `fefbb63d…` + `aff5eef6…`; `4` additions incl. `OVERRIDES` with `supersession_basis: explicit_replacement`), `767` canonical nodes, `1,060` registry rows (`5` exact degree deltas), **`2,034/2,034` uniquely selected passage links (`0` `multi_passage_shared`, `0` `exact_page_entity_match`, `0` defects, `0` warnings across all 4 books)**, `269` rebound evidence records, and `13/13` rollback backups under `build/snapshots/INT-20261225-004/`. Verified live `mechanical_audit.py --check` (`184` reconciled findings, `24` removal tests, `58` lines, `0` citation failures), `90` unrestricted 6-node × 15-scope queries, `adnd1e_integrator validate` (`2,034` edges, `767` nodes, `0` findings), `retrieval.py check` (`269` OK), `local-rag` preflight (`INT-20261225-004`, `Assertion == CITATION == selected_citations == 2,034`, `0` defects/warnings) & `17/17` tests OK, `tooling/tests` (`160` ran, `OK`, `34` skipped), `tooling/reviewer/tests` (`78` ran, `OK`, `23` skipped), Integrator `ready_queue` (`0/0`), and `scan_agent_queues.py` (`0` items / `0` diagnostics for `0140`, unchanged `LineageErrorCount: 37`). Fast-forwarded local `main` to exact verified tip (no remote push).

### Entry 173 — 2026-12-25 — Unclassified SD magic items audit (`ESC-2026-12-25T21.21.50.047Z`), Analyst

Opened fresh local rotation branch `rotation/shadowdark-unclassified-magic-items` from clean `main` `2326706d5cb16ea37c098b22cab1bb691b706e3d` against [INT-20261225-004](rulesets/shadowdark/manifests/INT-20261225-004.json) (`sha256:07892e56180e3860060ae936b35ed62517497dbe3f0ccaae07a8373546878c5b`, `2,034` assertions, `767` canonical nodes, `1,060` registry rows, `269` paired evidence records; Analyst session `primary-agy-1210c262`, Constitution `1.11` context `cache_hit`). Audited all 4 Shadowdark books via `shadowdark_source` MCP (`snapshot: 7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92`, `1,162` passages) and canonical graph (`SD`: `97` `unit_type=item` passages, `95` classified + `2` unclassified; `CS1`–`CS3`: `0` `unit_type=item` passages):

- **Published Analyst artifacts:**
  - [Escalation ESC-2026-12-25T21.21.50.047Z](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T21.21.50.047Z.yaml) `sha256:4878742415881bae2564eefc2730850309de1d72ecb0ced0ff008e8c5300a04d`
  - [Mechanical coverage scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T21.21.50.047Z/scope.txt) `sha256:df34450d0b1067e048d019bdb7c47a142a92774d98e1563c141e906dd8bd20bf` (`2` primary passages: `shadowdark:SD:treasure:magic-items:mirror-of-mischief`, `shadowdark:SD:treasure:magic-items:potion-of-forgetfulness`; `8` nonblank lines, `5` candidate lines, `0` citation failures; `source_snapshot: cd2d1bc09484e59992dcd5c6d5f002bd6a926ab8a0eac02a5eecf145257339df`, `audit_snapshot: f68cccbdf083e641f64c45cd0c0d3a508e4e15f80c4d0e51dd1ddd229b47eec3`)
  - [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T21.21.50.047Z/analyst.json) `sha256:f6fe7dc3d768b168ce35bd72e23f7b8c61a70340644a9982c350d63ab798cf46` (`14` atomic findings covering `8/8` nonblank lines: `8` on Mirror of Mischief, `6` on Potion of Forgetfulness)
- **Audit findings & recommended option (`Option 1A + 2A`):**
  - Both `item_mirror_of_mischief` (SD p. 307 `MIRROR OF MISCHIEF`, registered in `INT-20261004-037`) and `item_potion_of_forgetfulness` (SD p. 310 `POTION OF FORGETFULNESS`, registered in `INT-20261005-001`) already exist in `registries/nodes.csv` at degree `0` and are the sole `2` of `97` SD `TREASURE > MAGIC ITEMS` entries missing `CLASSIFIED_AS item_magic_item` (`aspect: "equipment category"`, `condition: ""`, `neutral`/`derived`, `explicit_rule`, `core`, authorized under Constitution `1.11` Section 2.4; operative rules `L422 rule_treasure`, `L763 rule_consumables`, `L435 tbl_mixing_potions`, `L1714 tbl_wizard_talents` cite `item_magic_item`).
  - Complete line-by-line review confirmed zero additional operative mechanical edges on either passage (`**Curse.**` / `**Benefit.**` are standard SD p. 282 quality labels, not `spell_curse`; Mirror of Mischief's evil duplicate and mundane-gear parenthetical are narrative curse lore with no canonical target node; Potion of Forgetfulness's memory erasure has no canonical target node, and consumable potion rules already apply via `item_magic_item`, matching all `8` other SD potions).
  - Recommended single ordinary CSV `decision_migration` GUP (`0` updates, `0` removals, `0` new node registrations, `2` registered degree-0 activations): append `L2036` (`5d95d9712773eca1abc4d32307995528b25549d65076e20b297f350a6c9deda3`) and `L2037` (`5ae24f275f7f69a33b9dc1a43c07fbdde0ab94ea0083dd0fd3ee3c8b997fd819`), yielding projected `edges_master.csv` `sha256:cf6f5dbffed42741a03f6c4399e3e435507ec372a505e18e250e994fe1f6287e`, `2,036` assertions, `769` canonical nodes, `1,060` registry rows (`item_magic_item: 137→139`, both items `0→1`, `item_house_ale` unchanged at `0`), `1,446` SD links (`+2` `exact_page_heading`), and `269` unchanged evidence records.
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed; `16/16` internal evidence pins verified; `mechanical_audit.py` verified `8/8` nonblank lines and `0` citation failures; `adnd1e_integrator validate` passed live baseline (`2,034` edges, `767` nodes, `0` findings); `scan_agent_queues.py --json` routed cleanly to **`ARCHITECT-ESC`** (`ready`, `0` diagnostics for `ESC-2026-12-25T21.21.50.047Z`, unchanged `LineageErrorCount: 37`); live `INT-20261225-004` baseline untouched.

**Next owner — Architect.** Rule on `ESC-2026-12-25T21.21.50.047Z.yaml` on `rotation/shadowdark-unclassified-magic-items` (`Q1`–`Q4`) and return Decision to Analyst for immediate Builder relay.

### Entry 174 — 2026-12-25 — Architect rules on the last two Core magic item classifications

[DEC-2026-0141](rulesets/shadowdark/escalations/decisions/DEC-2026-0141.yaml) (`sha256:ccda4b172b4e6eba011e4b6b886276a887e52e3662b28a8c53b094749864e0a5`) resolves the [Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T21.21.50.047Z.yaml) at `d61530a`. Options 1A and 2B authorize one three-row CSV migration. Activate the Mirror of Mischief and Potion of Forgetfulness and classify both. Correct mm07 with a separate conditional exclusion. Copies of magical gear are mundane. The originals and the mirror retain their properties.

All 13 live hashes matched. Isolated replay classified all 97 Core item passages, selected all 2,037 citations and passed 45 unrestricted queries across 15 book sets. Projected totals are 769 nodes and 1,060 registry rows. Magic Item degree becomes 140. Expected edge checksum `sha256:1515e2f13c6c8d68058472175415019c164ddc20eacbc5f856b8640ea357bae9`. No live edits.

### Entry 175 — 2026-12-25 — Unclassified SD magic items + conditional mirror exclusion migration plan (`GUP-MIG-DEC-2026-0141-r01`), Builder

Received [DEC-2026-0141](rulesets/shadowdark/escalations/decisions/DEC-2026-0141.yaml) (`sha256:ccda4b172b4e6eba011e4b6b886276a887e52e3662b28a8c53b094749864e0a5`) on `rotation/shadowdark-unclassified-magic-items` at Architect commit `2ffdd0cdc4365f31c089091f67fcff274fc221f5` (Analyst predecessor `d61530a5eb6954bbac9a51d6d64a720b45935b69`, base `main` `2326706d5cb16ea37c098b22cab1bb691b706e3d`, baseline [INT-20261225-004](rulesets/shadowdark/manifests/INT-20261225-004.json) `sha256:07892e56180e3860060ae936b35ed62517497dbe3f0ccaae07a8373546878c5b`). Following Analyst return and immediate Builder relay in primary session `primary-agy-1210c262` (`DEC-2026-0131`, Constitution `1.11` `analyst` and `builder` contexts `cache_hit`), preserved the immutable Analyst inventory ([analyst.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T21.21.50.047Z/analyst.json) `sha256:f6fe7dc3d768b168ce35bd72e23f7b8c61a70340644a9982c350d63ab798cf46`), documented the `mm07` Option `2B` correction, built [shadowdark_0141.py](tooling/builder/src/adnd1e_builder/shadowdark_0141.py) (`sha256:eb6427c6…`) and [test_shadowdark_0141.py](tooling/tests/test_shadowdark_0141.py) (`sha256:2a9da9af…`), and published all four create-only Builder artifacts under sole authority `DEC-2026-0141` (`Option 1A + 2B`, single ordinary CSV `decision_migration`, `0` updates, `0` removals, `0` registrations, `2` registered degree-0 activations):

- [Projection evidence](books/shadowdark/sd/artifacts/evidence/DEC-2026-0141/r01/projection.json) `sha256:c84c227222bb00993b3e5a1a987f96d7f98aa9ad3c1b90e923d57c938328ad9f`
- [Migration plan GUP-MIG-DEC-2026-0141-r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0141-r01.yaml) `sha256:a547ff381177288d5bb65268aa2ef0508fb21d190b965d95cf3e63e365ea5d1a`
- [Edges CSV](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0141-r01.edges.csv) `sha256:d59ebee16c860296680d273f6c0332e6e89ef66a13b07c59a5050c5bca07e5b6` (`3` ordinary rows: `L2036` `item_mirror_of_mischief CLASSIFIED_AS item_magic_item` [`5d95d971…`], `L2037` `item_potion_of_forgetfulness CLASSIFIED_AS item_magic_item` [`5ae24f27…`], `L2038` `item_mirror_of_mischief EXCLUDES item_magic_item` [`31164106…`, `copied gear magic`, `when the duplicate copies magical gear`, `negates`/`derived`])
- [Validation report](build/reports/GUP-MIG-DEC-2026-0141-r01.validation.json) `sha256:1fdebb011d178b130c3bfadd9e829e595d6043fa9d79852cd813392304f89546`

- **Projected state & checks:** Exact `expected_edges_checksum` `sha256:1515e2f13c6c8d68058472175415019c164ddc20eacbc5f856b8640ea357bae9` (`2,037` assertions, all `2,034` baseline rows preserved byte-for-byte in order + `3` new); `769` canonical nodes (`+2` registered degree-0 activations: `item_mirror_of_mischief` `0→2`, `item_potion_of_forgetfulness` `0→1`, `item_magic_item` `137→140`, `item_house_ale` preserved at `0`); `1,060` registry rows; `269` snapshot-rebound evidence records; `2,037/2,037` selected citations (`1,447` SD links, `+3` `exact_page_section`, `0` shared/entity fallbacks, `0` defects, `0` warnings); all `97/97` SD `unit_type=item` passages verified with exactly `1` `CLASSIFIED_AS item_magic_item` (`99` total including `item_spell_scroll` and `item_wand`); `45` unrestricted 3-node × 15-scope queries and `90` endpoint checks passed; staged `local-rag` projection (`Assertion == CITATION == 2,037`, `Entity == 769`, `Passage == 1,162`, `EVIDENCE == 269`, `0` defects/warnings); real `verify_bundle` + `read_operations` + isolated replay matched all 4 canonical/registry hashes; `972` Builder tests OK (`39` skipped), `test_shadowdark_0141.py` `3/3` OK (incl. 3-seed invariance `1`/`31415`/`2026` and 9 negative controls), both GUP schemas valid, `scan_agent_queues.py` routed cleanly to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics for `0141`, unchanged `LineageErrorCount: 37`); `13/13` live files and Integrator-owned `integrate.py` / `test_november6_audit_regressions.py` untouched.

**Next owner — Independent Graph Reviewer.** Obtain a fresh isolated blind reading of the two passages in `scope.txt`, review [GUP-MIG-DEC-2026-0141-r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0141-r01.yaml) (all 3 effects, corrected `mm07`, and both registered activations with `registered_activations_verified`), and return Approved bundle or revision ruling.

### Entry 176 — 2026-12-25 — Graph Review approves DEC-2026-0141

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0141-r01-r01.yaml) (`sha256:c690a91b180874db7c846020756524fbb332b8cc8b026b84d626b8037f522076`) approved [Builder r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0141-r01.yaml) (`sha256:a547ff381177288d5bb65268aa2ef0508fb21d190b965d95cf3e63e365ea5d1a`) at `b128587`. The [Integrator bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0141-r01-r01.yaml) (`sha256:a23949684e430198a897d822c8b5ea53eeea3ff689e45f2b26870680cbc6a6ca`) preserves the CSV (`sha256:d59ebee16c860296680d273f6c0332e6e89ef66a13b07c59a5050c5bca07e5b6`). All 18 verification checks passed.

The fresh blind reader found 28 details across eight lines. Review reconciled these with all 14 Analyst findings and tested three removal paths. Both items qualify as magic items. Under mm07 only the duplicate’s copies of magical gear lose magic. All 97 Core item passages have one projected classification each. All 45 unrestricted queries and 90 endpoint checks passed. Both existing registry activations were verified. The 13 live files remain unchanged.

### Entry 177 — 2026-12-25 — Unclassified Core magic items + copied gear exclusion integration (`INT-20261225-005`, `DEC-2026-0141`), Integrator

Integrated [APPROVED-GUP-MIG-DEC-2026-0141-r01-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0141-r01-r01.yaml) (`sha256:a23949684e430198a897d822c8b5ea53eeea3ff689e45f2b26870680cbc6a6ca`, `verify_bundle 18/18`) + [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0141-r01-r01.yaml) (`sha256:c690a91b180874db7c846020756524fbb332b8cc8b026b84d626b8037f522076`) atomically against [INT-20261225-004](rulesets/shadowdark/manifests/INT-20261225-004.json) (`sha256:07892e56…`) under sole authority [DEC-2026-0141](rulesets/shadowdark/escalations/decisions/DEC-2026-0141.yaml) (`sha256:ccda4b17…`) on `rotation/shadowdark-unclassified-magic-items` from Reviewer commit `94d173390a135f41356893368e079d361fde00cd` (Builder `b128587310c3eca5ef5e6fb048ecd34ac9c05a83`, base `main` `2326706d5cb16ea37c098b22cab1bb691b706e3d`, Integrator session `primary-agy-1210c262` Constitution `1.11` context `cache_hit`):

- **Integrator-owned guards & bounded runner (`exact_diff_ownership`):**
  - [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py): added bounded `DEC-2026-0141` dispatch rejection before any write and `validate_dec_0141_activations()` enforcing exact labels, kinds, subtypes, baseline degree `0`, dependent references (`5d95d971…`, `31164106…`, `5ae24f27…`), and `item_house_ale` degree `0`.
  - [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py): added release-aware `DEC-2026-0141` activation and partial/overbroad exception guard verifying assertion IDs and exact degrees (`Mirror 2`, `Potion 1`, `Magic Item 140`, `House Ale` absent) while preserving all prior guards (`26` tests, `OK`, `3` skips).
  - [release_0141.py](tooling/integrator/src/adnd1e_integrator/release_0141.py): verified admission, generic dispatch rejection, injected failure & byte-for-byte rollback proof, two byte-identical rehearsals, and single live atomic transaction.
- **Published integration artifacts (`INT-20261225-005`):**
  - [Manifest INT-20261225-005](rulesets/shadowdark/manifests/INT-20261225-005.json) `sha256:4dbc6373ee7725d9a6c6c72f40aac0c19b7f2034c3a8bc9b5757c79c446b942e`
  - [Validation report](rulesets/shadowdark/reports/INT-20261225-005.validation.json) `sha256:2ed89397a8ea360b4b16a080b55fdd14ad7240171eb1775febb909a05287e6a2`
  - [Diff summary](rulesets/shadowdark/reports/INT-20261225-005.diff.md) `sha256:bb4fe492de003264455bedb4e724e7ab64fcd74792d244237185308bed3c2186`
  - [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261225-005-APPROVED-GUP-MIG-DEC-2026-0141-r01-r01.json) `sha256:1c0ec2a00937b72b488fc5eeca2fe6dd39bd033a8a64bc97b1977b61f644cad5`
- **Live release state & post-integration verification:** All `13/13` live hashes matched `projection.json` (`edges_master.csv` `sha256:1515e2f1…`, `nodes_master.csv` `sha256:e7d13f8b…`, `graph.json` `sha256:e85a999f…`, `registries/nodes.csv` `sha256:ef19479d…`, `assertion_evidence.jsonl` `sha256:aa4fec1b…`); `2,037` assertions (`2,034` baseline rows preserved byte-for-byte + `L2036`–`L2038`), `769` canonical nodes (`+2` registered degree-0 activations: `item_mirror_of_mischief` `0→2`, `item_potion_of_forgetfulness` `0→1`, `item_magic_item` `137→140`, `item_house_ale` `0`), `1,060` registry rows, **`2,037/2,037` uniquely selected citations (`1,447` SD links, `97/97` Core `unit_type=item` passages classified once each, `0` shared/entity fallbacks, `0` defects/warnings)**, `269` rebound evidence records, and `13/13` rollback backups under `build/snapshots/INT-20261225-005/`. Verified live `mechanical_audit.py --check` (`42` reconciled findings, `3` removal tests, `8` lines, `0` citation failures), `45` unrestricted 3-node × 15-scope queries + `90` endpoint checks, `adnd1e_integrator validate` (`2,037` edges, `769` nodes, `0` findings), `retrieval.py check` (`269` OK), `local-rag` preflight (`INT-20261225-005`, `Assertion == CITATION == selected_citations == 2,037`, `0` defects/warnings) & `17/17` tests OK, `tooling/tests` (`163` ran, `OK`, `37` skipped), `tooling/reviewer/tests` (`79` ran, `OK`, `23` skipped), Integrator `ready_queue` (`0/0`), and `scan_agent_queues.py` (`0` items / `0` diagnostics for `0141`, unchanged `LineageErrorCount: 37`). Fast-forwarded local `main` to exact verified tip (no remote push; awaiting Codex verification & push).

### Entry 178 — 2026-12-25 — Core Basic Gear pp. 34–35, ammunition & caltrops audit (`ESC-2026-12-25T22.07.24.158Z`), Analyst

Opened fresh local rotation branch `rotation/shadowdark-sd-basic-gear-caltrops` from clean pushed `main` `30630004684033273fcfa081514f736b84c6f53d` against [INT-20261225-005](rulesets/shadowdark/manifests/INT-20261225-005.json) (`sha256:4dbc6373ee7725d9a6c6c72f40aac0c19b7f2034c3a8bc9b5757c79c446b942e`, `2,037` assertions, `769` canonical nodes, `1,060` registry rows, `269` paired evidence records; Analyst session `primary-agy-1210c262`, Constitution `1.11` context `cache_hit`). Audited the entire single passage `shadowdark:SD:characters:gear` (SD pp. 34–35: `GEAR`, all 18 item descriptions, `BASIC GEAR TABLE`, and `GEAR SLOTS`) via `shadowdark_source` MCP (`snapshot: 7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92`) and live graph:

- **Published Analyst artifacts:**
  - [Escalation ESC-2026-12-25T22.07.24.158Z](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T22.07.24.158Z.yaml) `sha256:e2986f69034863d17453bbf9ebda9dc7c95441774c71b1c0863de9d4a130479a`
  - [Mechanical coverage scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T22.07.24.158Z/scope.txt) `sha256:66dd746c99773aa7c9d7aa17dd797d644d4fd5b67d4cabf78328a3119fa81147` (`1` primary passage `shadowdark:SD:characters:gear`, `43` nonblank lines, `26` candidate lines, `0` citation failures; `source_snapshot: 9a8fe7baa2e852462fa1d787ab4bf5e8d97d36f872ee8c112154cc6ef44019f5`, `audit_snapshot: 05837dc7711e03caa19a35354d285019ee0a88d5fdd64b72f43aa9db45a14a89`)
  - [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T22.07.24.158Z/analyst.json) `sha256:4e02a0bc0b575bfd84a03946cdb109fa1be96e3236c69a141c330d07957e2e9f` (`52` atomic findings covering `43/43` nonblank lines)
- **Audit findings & recommended option (`Option 1A + 2A + 3A`):**
  - **Q1 (Caltrops living-creature repairs, current `L348`–`L349`):** Update `condition` on both `L348` (`item_caltrops MODIFIES ex_movement`, `2b1fbab2… → c69ea287…`) and `L349` (`item_caltrops TRIGGERS rule_damage`, `29eca3bf… → ff8608b1…`) from `for a creature that steps on them` to `for a living creature that steps on them` (mirroring `DEC-2026-0136`).
  - **Q2 (Operative gaps on SD pp. 34–35):** Register `item_arrows`, `item_crossbow_bolts`, and `item_flint_and_steel` (`weapon_shortbow`/`weapon_longbow CONSUMES item_arrows`, `weapon_crossbow CONSUMES item_crossbow_bolts`, `item_flint_and_steel MODIFIES rule_check` [`automatic check success`, `for routine attempts to light a fire`, `improves`/`read`]); tighten `L310` (`item_backpack EXCLUDED_FROM rule_gear_capacity`, `8f29e4d5… → 0b83cebf…`) to `for the first backpack carried`; add parallel `item_coin EXCLUDED_FROM rule_gear_capacity` (`for the first 100 coins carried`).
  - **Q3 (Basic Gear `item_gear` parity across all 18 entries):** Classify the `3` already-registered unclassified entries (`item_coin`, `item_lantern`, `item_torch`) AND register + classify the remaining `7` descriptive entries (`item_flask_or_bottle`, `item_gem`, `item_grappling_hook`, `item_iron_spikes`, `item_mirror`, `item_pole`, `item_rope`) alongside the `3` operative new items (`10` collision-free `item_*` registrations, `18/18` Basic Gear classified; Option `3B` offered if keeping the 7 descriptive entries at table level).
  - **Q4 (Single CSV GUP):** `3` identity-changing updates + `4` ordinary additions + `14` pending additions ordered monotonically after ordinary additions (`DEC-2026-0138`) → `2,055` assertions, `779` nodes, `1,070` registry rows, `item_gear` degree `13 → 26`.
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed; `19/19` internal evidence pins verified; `mechanical_audit.py` verified `43/43` nonblank lines and `0` citation failures; `scan_agent_queues.py --json` routed cleanly to **`ARCHITECT-ESC`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`); `13/13` live `INT-20261225-005` hashes untouched.

**Next owner — Architect.** Rule on `ESC-2026-12-25T22.07.24.158Z.yaml` on `rotation/shadowdark-sd-basic-gear-caltrops` (`Q1`–`Q4`) and return Decision to Analyst for immediate Builder relay.

### Entry 179 — 2026-12-25 — Architect rules on Basic Gear and caltrops

[DEC-2026-0142](rulesets/shadowdark/escalations/decisions/DEC-2026-0142.yaml) (`sha256:260f97a6eaccc45b6efe22d87c71190e2452b0aa1be7cf1e7a7adfdd9445aea8`) resolves the [Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T22.07.24.158Z.yaml) at `374cdcc`. Approve 1A, 2A and 3A with amendments. Keep the coin threshold in the table. Include the typical clothing exemption, prying advantage, shutter and alternative tools for driving spikes. Preserve the Analyst inventory. The single CSV contains three condition updates and 22 additions with 11 registrations.

All 13 live hashes matched INT-20261225-005. Isolated projection selected 2,059 citations and passed 420 unrestricted queries across 15 scopes. Projected totals are 780 nodes and 1,071 registry rows. Expected edge checksum `sha256:ab768b743cee92b16f291ec5410ed2d3e02cbd47dca5e5a185dfa60a463942d0`. No live edits.

### Entry 180 — 2026-12-25 — Core Basic Gear pp. 34–35, ammunition & caltrops migration (`GUP-MIG-DEC-2026-0142-r01`), Builder

Verified Analyst return and immediate Builder relay on `rotation/shadowdark-sd-basic-gear-caltrops` (Architect commit `76fd11be467aa7be7c02d900acd26b77668a3220`, Analyst predecessor `374cdcc9c644cb332d733cf861350b06a70c8faa`, base `main` `30630004684033273fcfa081514f736b84c6f53d`; shared session `primary-agy-1210c262`, Constitution `1.11` context `cache_hit`). Verified all `20/20` `DEC-2026-0142.yaml` evidence pins, `13/13` live `INT-20261225-005` hashes, and preserved the immutable Analyst inventory (`books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T22.07.24.158Z/analyst.json` `sha256:4e02a0bc0b575bfd84a03946cdb109fa1be96e3236c69a141c330d07957e2e9f`, documenting Architect refinements for `bg13`, `bg19`, `bg20`, `bg35`, `bg52`). Implemented [shadowdark_0142.py](tooling/builder/src/adnd1e_builder/shadowdark_0142.py) (`sha256:582ff551640703b4d80f4ed890d1d2afd0ad798c94349b9ea2d3ed795f3e06f4`) and [test_shadowdark_0142.py](tooling/tests/test_shadowdark_0142.py) (`sha256:a98d384dd35fec704685e369bee963c1bec3c5d46ff5037419a88af5e017646c`), and published create-only `GUP-MIG-DEC-2026-0142-r01` (sole authority `DEC-2026-0142`, no `DEL` companion, no `registered_activations`):

- **Published Builder artifacts:**
  - [GUP-MIG-DEC-2026-0142-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0142-r01.yaml) `sha256:de88168a1abeae668370af4e766eba5d70555795d948d346262460b7d5cb5ee4` (`operation_index_checksum` `sha256:5a13cdbfeac38a87acf8eff6f6997d46a9fbae793301c0c7874d1f6bccb83607`)
  - [GUP-MIG-DEC-2026-0142-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0142-r01.edges.csv) `sha256:2f1e8d05c62f0186631444feb83a355ac1d9fc1780249f35282c3b135bb668ef`
  - [GUP-MIG-DEC-2026-0142-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0142-r01.validation.json) `sha256:99c8ae0e2861bda54f540d8531152d922a44d96d6bbbd95d04acaa91fbb72b45`
  - [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0142/r01/projection.json) `sha256:9fba8af6673f0fc30ae3437ac0ee95924ecb06b8f9cde4c9357ef6120bf0ccfa`
- **Operations & isolated projection:** `3` condition-only CAS updates (`L310` backpack `8f29e4d5… → 0b83cebf…`, `L348` caltrops movement `2b1fbab2… → c69ea287…`, `L349` caltrops damage `29eca3bf… → ff8608b1…`), `6` ordinary additions (rows `4..9`: `item_coin`/`item_lantern`/`item_torch` `CLASSIFIED_AS item_gear`, numeric-free `item_coin EXCLUDED_FROM rule_gear_capacity`, `rule_advantage FEEDS_INTO item_crowbar`, `item_lantern EXCLUDES rule_light_source`), `16` pending additions ordered monotonically (rows `10..25` per `DEC-2026-0138`: `10` new Basic Gear `CLASSIFIED_AS item_gear` completing `18/18` parity, `3` ammunition `CONSUMES`, `item_flint_and_steel MODIFIES rule_check`, `item_iron_spikes ALTERNATIVE_TO item_weapon`, `item_typical_clothing EXCLUDED_FROM rule_gear_capacity`), and `11` new `item_*` registrations (`item_arrows`, `item_crossbow_bolts`, `item_flask_or_bottle`, `item_flint_and_steel`, `item_gem`, `item_grappling_hook`, `item_iron_spikes`, `item_mirror`, `item_pole`, `item_rope`, `item_typical_clothing`). Projected totals match `DEC-2026-0142` exactly: `2,059` assertions (`edges_master.csv` `sha256:ab768b743cee92b16f291ec5410ed2d3e02cbd47dca5e5a185dfa60a463942d0`), `780` canonical nodes (`nodes_master.csv` `sha256:0618c35441f4ed9a779fb098e66dd734cf5831b632f1f1971aae329c0cbd9c0d`), `graph.json` `sha256:714b92b5750ad8293d99ee119118e9aac1baabfee9eb788d8ad275b3875f0363`, `1,071` registry rows (`registries/nodes.csv` `sha256:1bfb845f5f1468efc43c76dd41e477259f6d35183e9e229e8d573d604262492e`), `269` rebound evidence records (`sha256:9f0cfe73…`), `1,469` SD links (`2,059/2,059` uniquely selected citations, `0` shared/entity fallbacks, `0` defects/warnings), `item_gear` degree `26`, `item_magic_item` degree `140`, `item_house_ale` degree `0`.
- **Verification:** `tooling/builder/tests` (`972` ran, `OK`, `39` skipped); `tooling/tests/test_shadowdark_0142.py` (`3/3` `OK`, including `420` unrestricted `scoped_node_evidence` queries across `28` identities × `15` book scopes, `750` endpoint checks, `34` removal tests, staged `local-rag` projection `2,059`/`780`/`269` with `0` defects/warnings, real `verify_bundle` + isolated standard `adnd1e_integrator.integrate()` exercising all `11` real registrations matching all 4 canonical/registry hashes byte-for-byte, 4 negative controls, and 3-seed hash invariance across `1`, `31415`, `2026`). `validate_artifact.py` passed all 3 schemas (`artifact-envelope`, `common/gup`, `shadowdark/graph/gup`); `scan_agent_queues.py --json` routed cleanly to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics for `0142`, unchanged `LineageErrorCount: 37`); `13/13` live `INT-20261225-005` files untouched.

**Next owner — Graph Reviewer (independent).** Review `GUP-MIG-DEC-2026-0142-r01` on `rotation/shadowdark-sd-basic-gear-caltrops` after fresh isolated blind reading of `shadowdark:SD:characters:gear` (`43` nonblank lines, `52` Analyst findings with `bg13`/`bg19`/`bg20`/`bg35`/`bg52` refinements), verify all `11` new `item_*` registrations, `3` CAS updates, `6` ordinary + `16` pending additions, and return approval/revision handoff.

### Entry 181 — 2026-12-25 — Graph Review approves DEC-2026-0142

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0142-r01-r01.yaml) (`sha256:b7aa5cf7e4064d3283059a8e8b3f21f49d885ca09a34fb124ed9c78ba7d05782`) approved [Builder r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0142-r01.yaml) (`sha256:de88168a1abeae668370af4e766eba5d70555795d948d346262460b7d5cb5ee4`) at `ebb3f61`. The [Integrator bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0142-r01-r01.yaml) (`sha256:9c3c7823fd692e03aa5df221bbc9923d0f3f242d9fd41172f9c726100a41db86`) preserves the CSV (`sha256:2f1e8d05c62f0186631444feb83a355ac1d9fc1780249f35282c3b135bb668ef`). All 18 verification checks passed.

The fresh reader sealed 144 findings across 43 nonblank lines. Review reconciled these with 52 Analyst findings, tested 58 removal paths and verified three condition updates, 22 additions and 11 registrations. The standard Integrator applied the package in isolation and reproduced all four projected graph and registry files. All 420 unrestricted queries and 750 endpoint checks passed across 15 book sets. The 13 live hashes remain unchanged.

### Entry 182 — 2026-12-25 — Core Basic Gear pp. 34–35, ammunition, Typical Clothing & caltrops integration (`INT-20261225-006`), Integrator

Executed atomic integration of [APPROVED-GUP-MIG-DEC-2026-0142-r01-r01](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0142-r01-r01.yaml) (`sha256:9c3c7823fd692e03aa5df221bbc9923d0f3f242d9fd41172f9c726100a41db86`) and [REV-GUP-MIG-DEC-2026-0142-r01-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0142-r01-r01.yaml) (`sha256:b7aa5cf7e4064d3283059a8e8b3f21f49d885ca09a34fb124ed9c78ba7d05782`) on `rotation/shadowdark-sd-basic-gear-caltrops` (Reviewer predecessor `ff8f380faf2d0012e3b6c9c033cbe44e40b7940d`, Builder `ebb3f61f8632bc8dfe91dc573d05c94e289cc4ae`, base `main` `30630004684033273fcfa081514f736b84c6f53d`; Integrator session `primary-agy-1210c262`, Constitution `1.11` context `cache_hit`) under sole authority [DEC-2026-0142](rulesets/shadowdark/escalations/decisions/DEC-2026-0142.yaml) (`sha256:260f97a6eaccc45b6efe22d87c71190e2452b0aa1be7cf1e7a7adfdd9445aea8`):

- **Integrator tooling & partial-state guard:**
  - [release_0142.py](tooling/integrator/src/adnd1e_integrator/release_0142.py) `sha256:169a196fa1ac483d9ea82e925b4bdcab6b6fc3d1c33edd0b3deaac11bd194083` (exercises unchanged standard `adnd1e_integrator.integrate()` across all `11` real registrations, `3` CAS updates, `6` ordinary + `16` pending additions, injected failure + byte-for-byte rollback proof, two byte-identical rehearsals, and live atomic transaction).
  - [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py) `sha256:62a8543a22adbde21502c14ff4101e5a7804023467bf5a5ac7400af08d9ab4fe` (release-aware `_validate_dec_0142_basic_gear_state` accepting only exact `INT-20261225-005` baseline `(769, 2037)` or exact `DEC-2026-0142` release `(780, 2059)` and rejecting missing registrations, stale `L310`/`L348`/`L349` CAS rows, dropped additions, numeric coin regression, `item_typical_clothing` misclassification, wrong degrees, and authority mismatches).
- **Published integration records (`INT-20261225-006`):**
  - [Manifest](rulesets/shadowdark/manifests/INT-20261225-006.json) `sha256:ac1d6b543c4cf422194bb1919485323dbf55c98eb18d1596b6f3074573f6b6b3`
  - [Validation report](rulesets/shadowdark/reports/INT-20261225-006.validation.json) `sha256:c80e457c66c6418d4f9b1c8269418f0e3bfcf155a4148b16ade6b6a89119d2be`
  - [Diff summary](rulesets/shadowdark/reports/INT-20261225-006.diff.md) `sha256:9f825ce87094fedda842a0a4c246b27d094d923313219873e8e801fcd1b34410`
  - [Consumption record](books/shadowdark/sd/artifacts/integrated/INT-20261225-006-APPROVED-GUP-MIG-DEC-2026-0142-r01-r01.json) `sha256:717c6566ff7709c884c82fd5ffe3720bb523c279ff92dbd9afbdcaf0fb81c6b0`
- **Live release state & post-integration verification:** All `13/13` live hashes matched `projection.json` (`edges_master.csv` `sha256:ab768b74…`, `nodes_master.csv` `sha256:0618c354…`, `graph.json` `sha256:714b92b5…`, `registries/nodes.csv` `sha256:1bfb845f…`); `2,059` assertions (`2,034` unchanged rows preserved, `3` CAS updates retiring `3` IDs, `22` new additions), `780` canonical nodes (`+11` real registrations), `1,071` registry rows (`+11`; `item_gear` degree `26`, `item_weapon` degree `44`, `item_magic_item` degree `140`, `item_house_ale` degree `0`, `18/18` Core Basic Gear classified, `item_typical_clothing` unclassified), **`2,059/2,059` uniquely selected passage links (`1,469` SD links, `0` `multi_passage_shared`, `0` `exact_page_entity_match`, `0` defects, `0` warnings across all 4 books)**, `269` rebound evidence records, and `13/13` rollback backups under `build/snapshots/INT-20261225-006/`. Verified live `mechanical_audit.py --check` (`196` reconciled findings, `58` removal paths, `43` nonblank lines, `0` citation failures), `420` unrestricted 28-node × 15-scope queries, `750` endpoint checks, `adnd1e_integrator validate` (`2,059` edges, `780` nodes, `0` findings), `retrieval.py check` (`269` OK), `local-rag` preflight (`INT-20261225-006`, `Assertion == CITATION == selected_citations == 2,059`, `0` defects/warnings) & `17/17` tests OK, `tooling/tests` (`166` ran, `OK`, `40` skipped), `tooling/reviewer/tests` (`80` ran, `OK`, `23` skipped), Integrator `ready_queue` (`0/0`), and `scan_agent_queues.py` (`0` items / `0` diagnostics for `0142`, unchanged `LineageErrorCount: 37`). Fast-forwarded local `main` to exact verified tip (no remote push; Codex verifies and pushes `main`).

### Entry 183 — 2026-12-25 — Durable dependency-screen queue & Core magic items S–W audit (`ESC-2026-12-25T22.59.49.802Z`), Analyst

Opened fresh local rotation branch `rotation/shadowdark-sd-magic-items-s-w` from clean pushed `main` `3d209cf1b7dd94db756d9946bd3ec66a63175e06` against [INT-20261225-006](rulesets/shadowdark/manifests/INT-20261225-006.json) (`sha256:ac1d6b543c4cf422194bb1919485323dbf55c98eb18d1596b6f3074573f6b6b3`, `2,059` assertions, `780` canonical nodes, `1,071` registry rows, `269` paired evidence records; Analyst session `primary-agy-1210c262`, Constitution `1.11` context `cache_hit`). Reran `shadowdark.dependency_audit` on the live baseline while preserving historical [shadowdark_dependency_screen.json](reports/shadowdark_dependency_screen.json) (`sha256:3c6695ae72d3c95c090ef3e3df6e91e060ab388ce07bfa5927108952de2be923`, `240` candidates / `185` passages / `446` cue-only / `531` unflagged) untouched, published compact durable queue [shadowdark_dependency_queue.json](reports/shadowdark_dependency_queue.json) (`sha256:82cf4bc7caf091a54fd842fc9ee78cf41f875ef6ecf3a81ea8f5a886083a3136`; current `198` candidates across `154` passages, `468` cue-only, `540` unflagged, `1,162` total passages partitioned into `8` coherent queued packets + resolved-since-historical diff + full cumulative audit buckets), and audited the first bounded coherent packet **`SD-MAGIC-ITEMS-01`** (`7` Core magic items on SD pp. 317–320: `Staff of the Cobra`, `Thrice-Blessed Sword`, `True Name`, `Wand of Unlife`, `Wand of Warding`, `War Horn of the Angels`, `Warhammer of the Dwarf Lords`) verbatim via `shadowdark_source` MCP (`snapshot: 7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92`):

- **Published Analyst artifacts:**
  - [Escalation ESC-2026-12-25T22.59.49.802Z](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T22.59.49.802Z.yaml) `sha256:4f97d38999a8ccdd390c064933be408b8c34fbf1613295c87fc8dc8428c9ef0c`
  - [Durable dependency queue](reports/shadowdark_dependency_queue.json) `sha256:82cf4bc7caf091a54fd842fc9ee78cf41f875ef6ecf3a81ea8f5a886083a3136`
  - [Mechanical coverage scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T22.59.49.802Z/scope.txt) `sha256:8021b7fbe2e0a9fc1c09274ea1a150d3927bcdb3cac03ca5d2e973c6895aa8f5` (`7` passages, `31` nonblank lines, `25` candidate lines, `0` citation failures, `0` zero-hit passages; `source_snapshot: a0ca7d5cad0b02c3959233970949fd2ea52da89eda99327b822127202e1a20c2`, `audit_snapshot: 4e6e4b3ce81c271f9ccc2eabf25ff901cf4c500f24d8a1a5a710ea880f5cd14c`)
  - [Analyst inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T22.59.49.802Z/analyst.json) `sha256:2762e08e24106d7acfeb953b88b0c52fccb12e6c9a0b0b4c8f7b8c1002bb1fc6` (`39` atomic findings covering `31/31` nonblank lines)
- **Audit findings & recommended option (`Option 1A + 2A + 3A`):** All `41` existing linked rows across the `7` passages match cleanly via `exact_page_section` with `0` defects. Proposed **`10` ordinary additions** on existing active nodes (`0` registrations, `0` activations, `0` updates, `0` deletions → `2,069` assertions, `780` nodes, `1,071` registry rows):
  - **Q1 (`2` additions):** `rule_resting GATES item_wand_of_unlife` (temporary Constitution drain recovery) and `rule_resting GATES item_wand_of_warding` (cursed lost-spell recovery).
  - **Q2 (`3` additions):** Explicit `rule_disadvantage FEEDS_INTO item_staff_of_the_cobra`, `rule_advantage FEEDS_INTO item_true_name`, and `rule_disadvantage FEEDS_INTO item_war_horn_of_the_angels` (matching `DEC-2026-0142`/`0126`/`0120`/`0114`).
  - **Q3 (`5` full-source operative gaps missed by lexical screener):** `item_wand_of_unlife CLASSIFIED_AS item_wand`, `item_wand_of_warding CLASSIFIED_AS item_wand`, `item_staff_of_the_cobra CLASSIFIED_AS item_weapon`, `rule_hit_points TRIGGERS item_staff_of_the_cobra` (`reversion to staff` at 0 HP), and `item_thrice_blessed_sword CONSTRAINS cbt_attack_roll` (`target refusal` against worshippers of lawful gods).
  - **Q4 (Lexical false positives rejected):** Do NOT add redundant `rule_damage` edges on `Thrice-Blessed Sword` (`L642`) or `Warhammer of the Dwarf Lords` (`L689`), both already represented on `cbt_damage_roll` (which feeds `rule_damage` via `L164`); keep Warhammer near-distance thrown range band alongside `L686` and returning-to-hand behavior in prose.
- **Validation:** `validate_artifact.py` (`artifact-envelope.schema.json`) passed; `20/20` evidence pins verified; `13/13` live `INT-20261225-006` hashes and historical `shadowdark_dependency_screen.json` untouched; `scan_agent_queues.py --json` routed cleanly to **`ARCHITECT-ESC`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`).

**Next owner — Architect.** Rule on `ESC-2026-12-25T22.59.49.802Z.yaml` on `rotation/shadowdark-sd-magic-items-s-w` (`Q1`–`Q4`) and return Decision to Analyst for immediate Builder relay.

### Entry 184 — 2026-12-25 — Architect recognizes individual wands and rules on SD-MAGIC-ITEMS-01

[DEC-2026-0143](rulesets/shadowdark/escalations/decisions/DEC-2026-0143.yaml) (`sha256:ff7d37035420ca008c4f815d9cfb6da4756b127ff747f2aafc636ffc1e663a31`) resolves the [Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T22.59.49.802Z.yaml) at `bbd53e2`. Constitution 1.12 and both graph schemas now permit individual wand classification alongside magic item membership. The twelve approved proposals cover both curse recoveries, three advantage or disadvantage inputs, three classifications, staff reversion, two distinct sword restrictions and the Warhammer return. Preserve existing damage paths.

All 13 live hashes matched INT-20261225-006. Isolated projection selected 2,071 citations and passed 240 unrestricted queries across 15 book sets. Expected edge checksum `sha256:cfd0f9fb75e3b23e984e0b911f90963bb90ed0a73fa82faa3e372086dd685dff`. No live graph edits.

### Entry 185 — 2026-12-25 — Builder escalation on `DEC-2026-0143` `GATES` polarity conflict (`ESC-2026-12-25T23.08.37.688Z`), Builder

Verified Analyst return & immediate Builder relay on `rotation/shadowdark-sd-magic-items-s-w` (Architect commit `472ae4b9a3c4f8e7624c0852e9f06552cf7ae262`, Analyst predecessor `bbd53e2a82cc3de014fa69f3b73889ed6af2e6e7`, base `main` `3d209cf1b7dd94db756d9946bd3ec66a63175e06`; reloaded Constitution `1.12` and recorded verified `analyst` & `builder` context receipts for `primary-agy-1210c262`; verified `19/19` evidence pins, `4/4` `1.12` governance pins, `4/4` prior `1.11` pins at `bbd53e2`, `13/13` live `INT-20261225-006` hashes). Pre-build invariant verification caught a blocking **Invariant 17 / Constitution 1.12 Section 5 conflict** in [DEC-2026-0143](rulesets/shadowdark/escalations/decisions/DEC-2026-0143.yaml):

- **Conflict:** CSV rows `1` (`rule_resting GATES item_wand_of_unlife`, `0511f6ad…`) and `2` (`rule_resting GATES item_wand_of_warding`, `560272d3…`) specify `polarity: neutral` / `polarity_basis: derived` and pin `expected_edges_checksum` `sha256:cfd0f9fb75e3b23e984e0b911f90963bb90ed0a73fa82faa3e372086dd685dff` computed with `neutral`, whereas Constitution `1.12` Section 5 and `adnd1e_integrator.invariants` Invariant 17 strictly reject both rows (`GATES must be enables/derived, found neutral/derived`).
- **Verified fix (Option A1):** Changing ONLY `polarity` on rows `1` and `2` from `neutral` to `enables` (`enables/derived`, matching `ESC-2026-12-25T22.59.49.802Z`) resolves both Invariant 17 failures (`0` findings), preserves all `12` exact `assertion_id`s, all `16` registry degree deltas, and `1,481/1,481` `exact_page_section` SD links (`0` defects), yielding `edges_master.csv` `sha256:fbcee8352c6fb9a03ed2639cb4227fb7ecd640e459b2dd3e0942520e6a8c3b89`.
- **Published Builder escalation:** [ESC-2026-12-25T23.08.37.688Z](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T23.08.37.688Z.yaml) `sha256:ebe182bc4c58b9a7d481d4ff3810cadef694abcb0ec7a578faee73087cb597eb` (`artifact-envelope.schema.json` valid, `7/7` evidence pins verified, `scan_agent_queues.py` routes to **`ARCHITECT-ESC`** `ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`; zero GUP or live edits).

**Next owner — Architect.** Issue narrow supplemental Decision (`Option A1`: `enables/derived` on rows 1–2, updated `expected_edges_checksum` `sha256:fbcee835…`, joint authority `[DEC-2026-0143, <supplemental_DEC>]`) and return directly to Builder on `rotation/shadowdark-sd-magic-items-s-w`.

### Entry 186 — 2026-12-25 — Architect corrects two wand recovery gates

[DEC-2026-0144](rulesets/shadowdark/escalations/decisions/DEC-2026-0144.yaml) (`sha256:2f6e92e69645709e39d617b00455fe6bbef80f84f9d04259e2e85282b56ce65f`) resolves the [Builder escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-25T23.08.37.688Z.yaml) at `2ac72ea`. Both rest gates require `enables/derived`. Independent replay reproduced exactly two Invariant 17 failures on the original projection and zero on the correction. All twelve IDs and sixteen degree changes were preserved. All 1,481 Core links selected cleanly. Corrected edge checksum `sha256:fbcee8352c6fb9a03ed2639cb4227fb7ecd640e459b2dd3e0942520e6a8c3b89`. No live edits.

### Entry 187 — 2026-12-25 — SD-MAGIC-ITEMS-01 migration (`GUP-MIG-DEC-2026-0143-r01`), Builder

Resumed Builder on `rotation/shadowdark-sd-magic-items-s-w` (Architect commit `dfdd45aa7c04b65d285522af5b65b55d29703e31`, predecessor `2ac72eaf7d0702071563bf5a4ae22ea71f1cca1e`, base `main` `3d209cf1b7dd94db756d9946bd3ec66a63175e06`; Builder session `primary-agy-1210c262`, Constitution `1.12` context `cache_hit`). Verified all pins for [DEC-2026-0143](rulesets/shadowdark/escalations/decisions/DEC-2026-0143.yaml) (`sha256:ff7d3703…`), [DEC-2026-0144](rulesets/shadowdark/escalations/decisions/DEC-2026-0144.yaml) (`sha256:2f6e92e6…`), prior `1.11` governance at `bbd53e2`, current `1.12` governance, `INT-20261225-006` (`13/13` live hashes untouched), immutable flat `analyst.json` (`sha256:2762e08e…`), immutable `shadowdark_dependency_queue.json` (`sha256:82cf4bc7…`), and historical `shadowdark_dependency_screen.json` (`sha256:3c6695ae…`). Updated historical governance isolation with git + archive fallbacks in [test_shadowdark_0133.py](tooling/tests/test_shadowdark_0133.py) (`sha256:868ff28c…`) and [test_shadowdark_0135.py](tooling/tests/test_shadowdark_0135.py) (`sha256:c9ba9483…`), implemented [shadowdark_0143.py](tooling/builder/src/adnd1e_builder/shadowdark_0143.py) (`sha256:7c706367…`) and [test_shadowdark_0143.py](tooling/tests/test_shadowdark_0143.py) (`sha256:449efb04…`), and published five create-only artifacts under joint authority `[DEC-2026-0143, DEC-2026-0144]` and Constitution `1.12`:

- **Published Builder artifacts:**
  - [GUP-MIG-DEC-2026-0143-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0143-r01.yaml) `sha256:dde0a3394cf82744a636697b193c171a04d67ca5489339eac0ac7e051a15f348` (`operation_index_checksum` `sha256:268cad9dca8a942897de343b1c3ef437c2ef72ad922196ddd8754c7a7471ce19`)
  - [GUP-MIG-DEC-2026-0143-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0143-r01.edges.csv) `sha256:2113494cbc4ecbd98ee18700668ca36b0d880d63f37762316b87aa3a263063da`
  - [GUP-MIG-DEC-2026-0143-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0143-r01.validation.json) `sha256:f1bdf9e131845b6392dcd025187bab0ec489c03a8e525d2564f492a45c4abd11`
  - [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0143/r01/projection.json) `sha256:214164ec9be06bf996c773a91fbbc984dc9b0ca9be5f195dd5e9056f656c7eed`
  - [analyst.normalized.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0143/r01/analyst.normalized.json) `sha256:ef5b7fcd323a00ee6ab0c2e6f83bed92a8bdb0cfa6976dcc17f130bbf1f18760` (lossless `role`/`units` derivation preserving flat `analyst.json` byte-for-byte with verified 1-to-1 bijection across all `39` findings)
- **Operations & isolated projection:** `12` ordered ordinary additions (`0` updates, `0` deletions, `0` registrations, `0` activations; rows 1–2 `GATES` `enables/derived` per `DEC-2026-0144` Option `A1`, rows 3–5 `rule_advantage`/`rule_disadvantage`, rows 6–8 `CLASSIFIED_AS item_wand` under Constitution `1.12` + `item_weapon`, row 9 Staff 0-HP qualitative depletion reversion, rows 10–11 Sword target refusal & conversion demand, row 12 Warhammer return to hand). Projected totals match `DEC-2026-0144` exactly: `2,071` assertions (`edges_master.csv` `sha256:fbcee8352c6fb9a03ed2639cb4227fb7ecd640e459b2dd3e0942520e6a8c3b89`), `780` canonical nodes (`nodes_master.csv` `sha256:61860c6b…`), `graph.json` `sha256:9edbd142…`, `1,071` registry rows (`registries/nodes.csv` `sha256:87bedb36…`, exact `16` endpoint deltas), `269` rebound evidence records (`sha256:83451bc9…`), `1,481` SD links (`2,071/2,071` uniquely selected citations, `12` new `exact_page_section`, `0` shared/entity fallbacks, `0` defects/warnings).
- **Non-operative Q4 locator erratum:** Earlier escalation/decision explanatory prose cited `cbt_damage_roll FEEDS_INTO rule_damage` (`SD p. 89 DAMAGE`) as `L164`; actual CSV line in `edges_master.csv` is **`L144`** (`L164` is `class_pit_fighter`). All immutable upstream inputs remain untouched; `find_aid()` resolved the exact `L144` assertion ID and the published GUP coverage text cites `L144`.
- **Verification:** `tooling/builder/tests` (`972` ran, `OK`, `39` skipped); `test_shadowdark_0133.py`, `test_shadowdark_0135.py`, and `test_shadowdark_0143.py` all passed (including git & archive-fallback `1.10`/`1.11` isolation, `1.12` admission/revalidation/rejection, `240` unrestricted queries across `16` endpoints × `15` scopes, `360` new endpoint checks, both damage paths `L642`/`L689 → L144`, staged `local-rag` projection `2,071`/`780`/`269` with `0` defects/warnings, isolated standard `adnd1e_integrator.integrate()` matching all 4 canonical/registry hashes with `0` polarity corrections, negative controls, and 3-seed invariance across `1`/`31415`/`2026`); `3/3` GUP schemas valid; `scan_agent_queues.py` routes `GUP-MIG-DEC-2026-0143-r01` cleanly to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`); `13/13` live files untouched.

**Next owner — Graph Reviewer (independent).** Perform fresh isolated blind reading of the `7` `SD-MAGIC-ITEMS-01` passages (`31` nonblank lines), reconcile against the preserved flat + normalized `39`-finding Analyst inventory, verify `L144` damage paths, `240` queries, `360` endpoint checks, Constitution `1.12`, and joint authority `[DEC-2026-0143, DEC-2026-0144]`, and return approval/revision handoff.

### Entry 188 — 2026-12-25 — Graph Review returns SD-MAGIC-ITEMS-01 for corrected provenance

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0143-r01-r01.yaml) (`sha256:3bf207817e1d5c887c1de8161d1e73de212ca3d0f7b16b296b41f97faf847947`) approves all twelve rows in [r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0143-r01.yaml) (`sha256:dde0a3394cf82744a636697b193c171a04d67ca5489339eac0ac7e051a15f348`) at `0b575d5` and withholds release approval. The GUP, validation and projection each embed 1,162 passages in place of four export descriptors. Use the first result of `validate_exports` and verify the path, digest, book, source and count for every export.

The fresh blind inventory and normalized Analyst findings reconciled across 123 findings, 53 direct assertions and two indirect damage paths through L144. All 240 queries and 360 endpoint checks passed. Isolated apply reproduced all four projected graph and registry files. No live edits or Approved bundle.

### Entry 189 — 2026-12-25 — Builder restores four book descriptors for SD-MAGIC-ITEMS-01

AGY generated [r02](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0143-r02.yaml) (`sha256:3e0747260fc777d838bc31861b2c4152f5080be42d3e0507f2798fdca9c128fb`) under DEC-2026-0143 and DEC-2026-0144. Codex completed verification and the Builder commit after the AGY quota interruption. The correction consumes [the r01 Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0143-r01-r01.yaml), preserves all twelve CSV rows byte for byte and restores the four pinned export descriptors in all three artifacts.

Replayed all four outputs, the 240 unrestricted queries, 360 endpoint checks and isolated standard apply. All five targeted tests passed, including rejection of incorrect provenance. Both GUP schemas passed and the queue routes r02 to Graph Reviewer. The 13 live hashes remain unchanged. Independent Graph Review is required before release.

### Entry 190 — 2026-12-25 — Independent Graph Review approves SD-MAGIC-ITEMS-01 r02

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0143-r02-r01.yaml) (`sha256:a23819bb101465e58d5a1f23c63117a7a73b1c5734f0eeac0b076c92498ee44e`) approves all twelve additions at `3fcbec9`. All three descriptor lists match the four signed releases. The original blind seal and the 123 findings remain valid for the unchanged scope. All 55 removal tests, 240 retrieval queries and 360 endpoint checks passed.

The [Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0143-r02-r01.yaml) (`sha256:c5a58d97ffec80e89e33f1ccae31cfc38563a89bb193d67b733560f822daf3a7`) passed 18 verification checks. Isolated standard integration matched the four projected graph and registry hashes with no polarity corrections. All thirteen live files retain their baseline hashes.

### Entry 191 — 2026-12-25 — Integrator releases SD-MAGIC-ITEMS-01

[INT-20261225-007](rulesets/shadowdark/manifests/INT-20261225-007.json) (`sha256:08a18e7f8dd7e15b7f864348fae943926c1623a2fd0e80c32cd0c2f41a68b313`) integrates the twelve approved additions under DEC-2026-0143 and DEC-2026-0144. [Validation](rulesets/shadowdark/reports/INT-20261225-007.validation.json) and [diff](rulesets/shadowdark/reports/INT-20261225-007.diff.md) record the release. The first isolated run exposed historical expectations for HP and Weapon degrees. The revised regression checks require the original values before this release and the Cobra staff increments afterward.

All 18 bundle checks passed. Injected failure restored the complete baseline. Two identical rehearsals preceded the atomic application. All 13 live and backup hashes matched. Coverage passed 123 findings and 55 paths. All 240 queries and 360 endpoint checks passed. Tooling ran 171 tests with 44 skips, Reviewer 81 with 23 skips, and local RAG 17 with no skips. No failures. The approval is consumed with no related diagnostics. Repository-wide lineage errors remain at 37. The original queue stays pinned and the progress file records completion separately.

### Entry 192 — 2026-12-25 — Analyst escalates SD-MAGIC-ITEMS-02

ESC-2026-12-26T00.25.18.361Z (714256cba9126073dc15f5ec68e36c0ac4aa96117f6512e1b5f861a09e1badad) covers nine queued passages plus the directly linked Blazing Javelin. MCP matched the local export for all ten and the contextual Qualities rule. Coverage includes 43 nonblank lines, 90 findings and 42 linked assertions. L400 limits any knockdown check to Strength and L469 consumes generic gear. Qualities confirms that weapon bonuses also affect damage. INT-20261225-007 remained unchanged.

### Entry 193 — 2026-12-25 — Architect rules on the ten linked magic items

[DEC-2026-0145](rulesets/shadowdark/escalations/decisions/DEC-2026-0145.yaml) (a2e88e357e3b5c2eff29db8bf2ecff4ed930efba80315bf65c43e4c521f9632c) authorizes five replacements and 34 additions. Each enhancement requires both companions. Preserve the L144 damage path and read weapon bonus semantics from Qualities. Invariant checks passed with 2,105 unique citations and no live edits.

### Entry 194 — 2026-12-25 — Builder publishes SD-MAGIC-ITEMS-02

Verified all 19 Decision evidence pins and the 13-file INT-20261225-007 baseline. [GUP-MIG-DEC-2026-0145-r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0145-r01.yaml) (sha256:75d8086a4aa622e1e2b0967b4c4c45a94bf221b409e78f5115b3f560d6868de7) contains five updates and 34 additions. All four isolated application hashes match the projection. Verified 2,105 citations, 269 evidence rows, 420 unrestricted queries, 1,170 endpoint checks, and identical projection bytes with three hash seeds. Builder suite ran 972 tests with 39 skipped and no failures. Four specific controls passed. No live changes.

### Entry 195 — 2026-12-25 — Graph Reviewer returns Javelin coverage to Builder

[Review r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0145-r01-r01.yaml) (58feb1e2ea8c28118c38582cb986319265559fe5018e4dca5c5d4d5f72ba35a9) verifies all 39 operations. The coverage swaps magic item and weapon membership on SD p. 306. Preserve the independent seal and regenerate the affected evidence.

### Entry 196 — 2026-12-25 — Builder corrects the Javelin finding references

[GUP-MIG-DEC-2026-0145-r02](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0145-r02.yaml) (sha256:5ed90b55133193cb408281f4ae7503a51df13d5d2a141263ee1554f02f68b495) consumes REV-GUP-MIG-DEC-2026-0145-r01-r01. Corrected sw080 to L460 (magic item) and sw082 to L461 (weapon). Added category checks and a negative test for both reversed references. Verified unchanged CSV, 39 operations and 13 projected file hashes. Three seeds reproduced the correction, the full suite passed, and all five focused tests passed.

### Entry 197 — 2026-12-25 — Graph Reviewer approves the corrected migration

[Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0145-r02-r01.yaml) (1a09a50f3bed1a65bbf6ee9f1188e86b20cea72d0470c24ff715f7201c459381) preserves the 39 reviewed operations. Verified both corrected Javelin references. Reconciled 223 findings across 43 lines. The scoped links contain 41 original assertions and 75 projected assertions. All 84 removal cases, 420 queries, 1,170 endpoint checks and 18 bundle checks passed. Isolated application matched all four canonical and registry hashes.

### Entry 198 — 2026-12-25 — Integrator releases Core magic items 02

[INT-20261225-008](rulesets/shadowdark/manifests/INT-20261225-008.json) (sha256:0017822892e06dcf7716746d1c35573f7ca0a04659a6310161ba1178bb831d50) applies DEC-2026-0145 with five replacements and 34 additions. Entry 192 counted 42 linked assertions. The corrected baseline count is 41 distinct assertions, increasing to 75. The activated armor command and weapon destruction use the same assertion.

Corrected the admission script to load the independent review before checking the seal. All 18 admission checks, injected rollback, two byte-identical rehearsals, live transaction and all 13 live and 13 backup hashes passed. Coverage reconciled 223 findings and 84 paths. All 420 unrestricted queries and 1,170 endpoint checks passed. Tooling ran 176 tests with 44 skips, Reviewer 82 with 23 skips and local RAG 17 without skips. No failures. The approval is consumed with zero related diagnostics. The unrelated repository lineage count remains 37.

### Entry 199 — 2026-12-25 — Analyst inventories SD-MAGIC-ITEMS-03

ESC-2026-12-26T01.03.00.566Z (a1c82e74dc2ddc566349f365aadddb95fafc1cfd9dbba5f90e6b72bcf4e2f10f) covers 8 primary and 5 contextual MCP passages. Verified all 40 primary nonblank lines, 74 findings and 45 linked assertions. The ring wrongly limits outgoing damage to melee, the shield curse omits the magical restriction, and the sphere lacks distinct control procedures. No live edits.

### Entry 200 — 2026-12-25 — Architect rules on Core magic items 03

[DEC-2026-0146](rulesets/shadowdark/escalations/decisions/DEC-2026-0146.yaml) (e38168ef615bdaa75d485c8b599f32338516f82f63d3c53baa767d5d112110ac) authorizes 15 replacements and 16 additions. Distinguish incoming from outgoing damage and check opposition before selecting the sphere control procedure. Require an attack hit before obliterating a creature in the destination space. Projected 2,121 unique citations with zero invariant findings. All 13 live hashes unchanged.

### Entry 201 — 2026-12-25 — Builder publishes Core magic items 03

[GUP-MIG-DEC-2026-0146-r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0146-r01.yaml) (sha256:7c10e14fa666abb8f08aa522d428920bf093c96971d21131a357d032bbf6db77) contains 15 updates and 16 ordinary additions. Corrected an initial test expectation from 20 to 19 changed degrees after matching all keyed deltas. Verified 2,121 selected citations, 375 unrestricted queries, 930 endpoint checks, and three byte-identical projections. The Builder suite, five focused tests, bundle checks and isolated application passed. All 13 live files remain at INT-20261225-008.

### Entry 202 — 2026-12-25 — Graph Reviewer approves Core magic items 03

[Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0146-r01-r01.yaml) (sha256:a860c41f9de30056ef46b1041835952c4d7f6b46efd5f780b81e091595a2757b) covers 15 replacements and 16 additions. Reconciled 148 findings across 40 nonblank lines. All 69 removal tests passed. Corrected the review check to account for independent CS1 support for Shapechange Focus. Verified 375 queries across all 15 book scopes and 930 changed endpoint cases. All 18 bundle checks passed and isolated application reproduced the four projected graph and registry files.

### Entry 203 — 2026-12-25 — Integrator releases Core magic items 03

[INT-20261225-009](rulesets/shadowdark/manifests/INT-20261225-009.json) (sha256:5252f9d6de9bdb1310ae6be5c12348b06d11ca005378114343252588dd49dc3b) applies DEC-2026-0146. The 15 replacements and 16 additions preserve 2,090 original assertions. All 18 bundle checks, rollback injection, two identical rehearsals and atomic publication passed. Verified 13 live and 13 backup hashes, 148 findings, 69 paths, 375 unrestricted queries and 930 endpoint checks. Tooling ran 181 tests with 44 skips, Reviewer 83 with 23 skips, and local RAG 17 without skips. Zero failures. No related queue diagnostics. The unrelated repository lineage count remains 37. Five flagged groups remain, covering 130 passages and 171 candidates in the pinned queue.

### Entry 204 — 2026-12-25 — Analyst scopes the three flagged priest spells

ESC-2026-12-26T01.26.10.386Z (c633b534f39f64c58d23224a552037889c1a7e5dca590a8a18264845004e5403) covers Blind/Deafen, Cleansing Weapon and Wrath. Read three primary and five supporting passages, verified 16 nonblank lines, 28 findings and 11 linked assertions. The three passages form one bounded subset of SD-CORE-RULES-CLASSES-SPELLS-TABLES. The remaining 22 passages stay queued.

### Entry 205 — 2026-12-25 — Architect rules on three Core priest spells

[DEC-2026-0147](rulesets/shadowdark/escalations/decisions/DEC-2026-0147.yaml) (d243cded0c38b240c25e4d134ff4072b24f7637b0b95fe076cce3636e333f19e) authorizes four updates and 14 additions. The Cleansing Weapon variants are exclusive. Wrath adds a separate damage die beyond the magical bonus. Preserve Focus for Blind/Deafen and require a visible target for either choice. The projection passes invariants with 2,135 unique citations.

### Entry 206 — 2026-12-25 — Builder publishes SD-CORE-SPELL-EFFECTS

[GUP-MIG-DEC-2026-0147-r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0147-r01.yaml) (sha256:a5d5233865701569065e2a619558036518821780391c957a8856d8ad7186c54e) contains four replacements and fourteen additions under DEC-2026-0147. Three seeds reproduced the same projection, with 2,135 selected citations, 180 unrestricted queries and 540 endpoint checks. The Builder suite ran 972 tests with 39 skips and zero failures. All five focused tests and isolated standard apply passed. INT-20261225-009 remains unchanged.

### Entry 207 — 2026-12-25 — Graph Reviewer approves SD-CORE-SPELL-EFFECTS

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0147-r01-r01.yaml) reconciles 56 findings across all 16 nonblank lines. The [Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0147-r01-r01.yaml) (sha256:cdaf6b7a89c5e4e28f6594e5b0366077f16733d18df514ee7d4deb8be1b77b94) passed 18 bundle checks, 29 removal tests and 540 endpoint checks across 15 book selections. Isolated application reproduced the projected graph.

### Entry 208 — 2026-12-25 — Integrator releases SD-CORE-SPELL-EFFECTS

[INT-20261225-010](rulesets/shadowdark/manifests/INT-20261225-010.json) (sha256:6eb05ad3e02731f63feb0ca55dad6e6735cd5bacad3bd317ab90497df6d48bb3) applies DEC-2026-0147. The four replacements and fourteen additions preserve 2,117 original assertions. All 18 admission checks, rollback injection, two identical rehearsals and atomic publication passed. Verified 13 live and 13 backup hashes, 56 findings, 29 paths, 180 unrestricted queries and 540 endpoint checks. Tooling ran 186 tests with 44 skips, Reviewer 84 with 23 skips, and local RAG 17 without skips. Zero failures. Both Shadowdark Integrator queues are empty. No related diagnostics. Unrelated lineage count remains 37.

The pinned queue has 127 flagged passages and 168 candidate dependencies left after subtracting completed scopes. Core has 22 general and 55 monster passages. CS1, CS2 and CS3 have 24, 17 and 9 respectively. Review the four Core class entries together next. The original cue-only and unflagged buckets still need reconciliation against earlier audits.

### Entry 209 — 2026-12-25 — Analyst scopes the four Core class passages (`SD-CORE-CLASS-EFFECTS`)

Started fresh local branch `rotation/shadowdark-core-class-effects` from clean `main` (`bd487c1037ae28214e379ba839ce674abe9a2f79`, `INT-20261225-010` `sha256:6eb05ad3e02731f63feb0ca55dad6e6735cd5bacad3bd317ab90497df6d48bb3`, `13/13` live pins verified, Analyst context `cache_hit` under Constitution `1.12`). Preserved pinned [shadowdark_dependency_queue.json](reports/shadowdark_dependency_queue.json) (`sha256:82cf4bc7…`) and [shadowdark_dependency_progress.jsonl](reports/shadowdark_dependency_progress.jsonl) (`sha256:e517a680…`); subtracted 28 completed passages to select the first four remaining passages of `SD-CORE-RULES-CLASSES-SPELLS-TABLES` (`18` parent passages remain queued): Fighter (`p. 18`), Priest (`pp. 20–21`), Thief (`p. 22`), and Wizard (`pp. 24–25`).

Read all four primary passages and ten supporting context passages via `shadowdark_source` MCP (`snapshot: 7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92`). Published [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T01.54.30.515Z/scope.txt) (`sha256:57237c4e5341af8230e85b836864f7ad6f73c0fc819c56a5aa23b5b6364cf439`), role/units [analyst.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T01.54.30.515Z/analyst.json) (`sha256:2a41568d901ac8bc3dcb0ec9c3e2342042d39740999fe63088d081c0c83a7de7`; `106/106` nonblank lines, `61` candidate lines, `79` atomic findings, `0` citation failures, `69` existing linked assertions across `41` canonical nodes), and [ESC-2026-12-26T01.54.30.515Z.yaml](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T01.54.30.515Z.yaml) (`sha256:91382504570803424217b2d79aa8f32d84f75864fddf1aaf0ac5b0dbfb197276`). All 69 existing assertions stay intact; escalation presents Q1–Q4 (recommended `1A+2A+3A+4A`: 5 `rule_advantage` inputs, 6 feature/subsystem edges including Grit STR/DEX, Thievery climbing/hiding/traps, and Learning Spells→`spell_wizard_spells` while retaining `L4`/`L86→L144` damage bridges; 4 `class_* CONSTRAINS item_weapon` edges; zero-slot holy symbol & secreted tools exemptions with `3A` direct vs `3B` 2 item registrations; Priest named starting languages with `4A` activating registered `lang_celestial` `deg=0` vs `4B` `sys_language`-only). Verified `artifact-envelope.schema.json`, `24/24` evidence pins, `scan_agent_queues.py` routing cleanly to **`ARCHITECT-ESC`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`), and zero live edits.

**Next owner — Architect.** Rule on `ESC-2026-12-26T01.54.30.515Z.yaml` (`Q1`–`Q4`) on `rotation/shadowdark-core-class-effects` and return Decision to Analyst for immediate Builder relay.

### Entry 210 — 2026-12-25 — Architect decides the four Core class effects

[DEC-2026-0148](rulesets/shadowdark/escalations/decisions/DEC-2026-0148.yaml) (sha256:1bbbb25344dbdc5d5fe9c6e03c19179955b579668e1fa7266060f999849d5610) adopts expanded 1A, 2A, 3B and 4A. Model the holy symbol and tools as the exempt objects. Activate the existing Celestial node as one language option. Preserve L1687 and record the duplicate reroll separately. Include the hit, weapon type and armor selection dependencies.

All 24 input pins, 13 baseline files, 106 lines, 79 findings and 69 existing linked assertions verified. The isolated projection passes invariants with 2,161 unique citations, 783 nodes and 1,073 registry rows. Builder must preserve 22 ordinary rows followed by four pending rows. Require an independent blind reading and bounded activation verification. After integration, audit holy symbol presentation for Turn Undead and Rebuke Unholy in a separate packet.

### Entry 211 — 2026-12-25 — Builder publishes `SD-CORE-CLASS-EFFECTS` (`GUP-MIG-DEC-2026-0148-r01`)

Verified Analyst return and immediate Builder relay on `rotation/shadowdark-core-class-effects` (Architect commit `24e50ecdaeaae79bf81183dcb742ee19ffb743f4`, Analyst predecessor `c1c85748cc7c6821c6af564bcebe0b9947eaec27`, base `main` `bd487c1037ae28214e379ba839ce674abe9a2f79`; shared session `primary-agy-1210c262`, Builder context `cache_hit`, Constitution `1.12`). Verified [DEC-2026-0148](rulesets/shadowdark/escalations/decisions/DEC-2026-0148.yaml) (`sha256:1bbbb25344dbdc5d5fe9c6e03c19179955b579668e1fa7266060f999849d5610`), all `25` Decision evidence pins (`24` Analyst pins + archived escalation), `13/13` live `INT-20261225-010` files, `4` signed passage exports, and `0` live edits.

Implemented [shadowdark_0148.py](tooling/builder/src/adnd1e_builder/shadowdark_0148.py) (`sha256:13cf6ad59e278279e311a61189709a170f1918632c46b551b45d8b3c25a94998`) and [test_shadowdark_0148.py](tooling/tests/test_shadowdark_0148.py) (`sha256:030adfe5174023d49de7b979e4ac0fe2906190250ea416f657172110fe6b719d`), publishing four create-only artifacts:
- [GUP-MIG-DEC-2026-0148-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0148-r01.yaml) — `sha256:225ec032f39c2bb58e907b5aa63eaaf5a04d32e57069a0a4c0ca0431bb8809db` (`operation_index_checksum: sha256:e916e5cccaf3436ecb7c72ade5b72154d189bdf0ebe16907d4540a183a7ba372`)
- [GUP-MIG-DEC-2026-0148-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0148-r01.edges.csv) — `sha256:c1d5ec2b0f2b9fe54ca165fbfa7a8cbed5947d7090730f0489640e1978957db6` (`22` ordinary + `4` pending additions; `2` equipment registrations `item_holy_symbol` [`Holy Symbol`] & `item_thieves_tools` [`Thieves’ Tools` U+2019]; `1` registered activation `lang_celestial` [`Celestial`, baseline deg `0 -> 1`]; `0` updates/removals)
- [GUP-MIG-DEC-2026-0148-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0148-r01.validation.json) — `sha256:becaf5ae3c4dc0d4af5143f18573a656a296e9fb8579756475332f188c6c5715`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0148/r01/projection.json) — `sha256:fb5f13298b90fd3a8b44a88710ce406e57d33f20464c61dd5db61383f470f058`

Projected totals match `DEC-2026-0148` byte-for-byte: `2,161` assertions (`edges_master.csv` `sha256:8f66a2f08c9ca105e1e830c4be3fbee708fe3dbb17f3e5db12f6afda85880968`), `783` canonical nodes (`nodes_master.csv` `sha256:c18de151…`, `graph.json` `sha256:187b7e8f…`), `1,073` registry rows (`registries/nodes.csv` `sha256:4eb3f681…`, exact `30` endpoint deltas, `item_house_ale` degree `0` preserved), `269` snapshot-rebound evidence records (`sha256:baf7f97e…`), `1,571` SD links (`2,161/2,161` unique citations, `0` shared/entity fallbacks, `0` defects/warnings), `450` unrestricted queries (`30` endpoints × `15` scopes), `780` added endpoint checks, `79` Analyst findings mapped across `106/106` lines and all `95` direct scoped assertions + both `L144` damage paths, duplicate initiative reroll modeled separately from preserved `L1687`, exact 4-descriptor `book_sources` in all 3 artifacts, staged `local-rag` projection (`2,161`/`783`/`269`), real `verify_bundle` + bounded `0141`/`0142` activation/registration checks + isolated temporary replay matching all 4 projected hashes. Builder suite ran `972` tests (`OK`, `39` skipped); `test_shadowdark_0148.py` passed `4/4` (0 skipped, including 3-seed invariance `1`/`31415`/`2026` and all negative controls); `3/3` GUP schemas valid; `scan_agent_queues.py` routes cleanly to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`). Live baseline and Integrator files remain untouched.

**Next owner — Graph Reviewer (independent).** Perform fresh isolated blind reading across the `4` Core class passages (`106` nonblank lines), reconcile against the `79` Analyst findings, verify all `95` direct + `2` `L144` paths, exact labels (`Thieves’ Tools`), `450` queries / `780` endpoint checks, both registrations and `registered_activations_verified` (`lang_celestial`), and return approval/revision handoff.

### Entry 212 — 2026-12-25 — Independent Graph Review approves SD-CORE-CLASS-EFFECTS

On `rotation/shadowdark-core-class-effects` at Builder commit `21e82af3d999185848c2897f54c5eb975b57ddb3`, verified the baseline, Decision and GUP pins in Entry 211. The fresh isolated reader sealed [195 findings](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0148-r01-r01.evidence/reviewer.json) before proposal access. Independent source review reconciled those and all 79 Analyst findings across 106 lines. The projected [audit](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0148-r01-r01.evidence/check.json) passed 95 direct removals, two damage paths and four reverse talent table cases. All 450 scoped queries and 780 added endpoint checks passed. Verified the 13 projected hashes, 26 additions, both equipment registrations, the single Celestial activation and negative controls. All 18 bundle preconditions passed. Live graph unchanged.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0148-r01-r01.yaml) `sha256:fdd34bcb0d0ca3cd92dbf1fc55a8715e3e2d3e53570e906156fe07cdd429b2c8`
- [Approved manifest](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0148-r01-r01.yaml) `sha256:85419765b5f4486f9355d91fd7a8570788f5d5df95f3248a3b3acf8918803f12`
- [Approved edges](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0148-r01-r01.edges.csv) `sha256:c1d5ec2b0f2b9fe54ca165fbfa7a8cbed5947d7090730f0489640e1978957db6`

### Entry 213 — 2026-12-25 — Integrator releases `SD-CORE-CLASS-EFFECTS` (`INT-20261225-011`)

[INT-20261225-011](rulesets/shadowdark/manifests/INT-20261225-011.json) (`sha256:a0fc1ae09b71566341765ac61b14e4a70d43fa455036594edb5ea892a49adb7e`), [validation](rulesets/shadowdark/reports/INT-20261225-011.validation.json) (`sha256:e0c7c3f584df01d1bfb9c53c3c3efc97540f1c383c5e72a2f77f98d8abd6223b`), [diff](rulesets/shadowdark/reports/INT-20261225-011.diff.md) (`sha256:4ca32c4112cb9c77becad361ef9548bb06bfd9ec388e190af9ab1fd6427ce1fd`), and [terminal record](books/shadowdark/sd/artifacts/integrated/INT-20261225-011-APPROVED-GUP-MIG-DEC-2026-0148-r01-r01.json) (`sha256:bfdadca156640fbdf6d98053378407cebe58d9c0138ce19bc3869a3e05b429bc`) apply `DEC-2026-0148` atomically via [release_0148.py](tooling/integrator/src/adnd1e_integrator/release_0148.py). Implemented the bounded dispatch/registration/activation guard in [integrate.py](tooling/integrator/src/adnd1e_integrator/integrate.py) (`validate_dec_0148_release_ops`, rejecting unguarded generic `integrate()` dispatch), extended release-aware partial-state and degree guards in [test_november6_audit_regressions.py](tooling/reviewer/tests/test_november6_audit_regressions.py), and made `abil_weapon_mastery`'s linked-edge assertion release-aware (`5 -> 6`) in [test_shadowdark_edge_links.py](tooling/tests/test_shadowdark_edge_links.py).

Preserved all `2,135` baseline assertions and applied `22` ordinary + `4` pending additions, `2` equipment registrations (`item_holy_symbol` [`Holy Symbol`], `item_thieves_tools` [`Thieves’ Tools` U+2019]), and `1` registered activation (`lang_celestial` [`Celestial`, deg `0 -> 1`]), yielding **`2,161` assertions** (`edges_master.csv` `sha256:8f66a2f08c9ca105e1e830c4be3fbee708fe3dbb17f3e5db12f6afda85880968`), **`783` canonical nodes**, **`1,073` registry rows**, and **`269` snapshot-rebound evidence records** (`item_house_ale` deg `0` preserved). Passed all `18/18` bundle checks, injected rollback proof, two byte-identical rehearsals, live atomic integration, `13/13` live + `13/13` backup hash verification, `274` reconciled findings across `106` nonblank lines, `101` removal cases, `450` unrestricted queries, `780` added endpoint checks, and `local-rag` preflight (`2,161`/`783`/`269`, `0` defects/warnings). Post-integration suites: `tooling/tests` `190` ran (`OK`, `47` skipped), `tooling/reviewer/tests` `85` ran (`OK`, `23` skipped), `local-rag` `17` ran (`OK`, `0` skipped). Both Shadowdark Integrator queues are empty with `0` diagnostics for `0148` (unchanged `LineageErrorCount: 37`). Advanced only the four completed Core class passages in [shadowdark_dependency_progress.jsonl](reports/shadowdark_dependency_progress.jsonl) (`sha256:4e68b21851854ca6f4d11178298ba10d6582f2077eaa49cd08bc20668d2503f9`, preserving pinned [shadowdark_dependency_queue.json](reports/shadowdark_dependency_queue.json) `sha256:82cf4bc7…`; `123` flagged passages / `163` candidates remain, `18` left in `SD-CORE-RULES-CLASSES-SPELLS-TABLES`). Fast-forwarded local `main` cleanly; awaiting Codex verification and push.

### Entry 214 — 2026-12-25 — Analyst scopes holy symbol presentation follow-up (`SD-HOLY-SYMBOL-PRESENTATION`)

Started fresh local branch `rotation/shadowdark-holy-symbol-presentation` from clean `main == origin/main` (`4bd03ec37047fcc4fa75ee6b1f998b7a88dc9ec9`, [INT-20261225-011](rulesets/shadowdark/manifests/INT-20261225-011.json) `sha256:a0fc1ae09b71566341765ac61b14e4a70d43fa455036594edb5ea892a49adb7e`, `13/13` live pins verified, Analyst context `cache_hit` under Constitution `1.12`). Preserved pinned [shadowdark_dependency_queue.json](reports/shadowdark_dependency_queue.json) (`sha256:82cf4bc7…`) and [shadowdark_dependency_progress.jsonl](reports/shadowdark_dependency_progress.jsonl) (`sha256:4e68b218…`) untouched, keeping this `DEC-2026-0148` follow-up strictly separate from the `18` remaining passages of `SD-CORE-RULES-CLASSES-SPELLS-TABLES` (neither target spell belongs to `shadowdark_dependency_queue.json`; both were cue-only in `shadowdark_dependency_screen.json`).

Read both primary passages—`shadowdark:SD:magic:spells:rebuke-unholy` (`SD p. 69`, `text_sha256: 0b86380a…`) and `shadowdark:SD:magic:spells:turn-undead` (`SD p. 72`, `text_sha256: d8a84781…`)—plus `12` supporting context passages via `shadowdark_source` MCP (`snapshot: 7265dcf418a005412024848df89bf4112edf4ea1681850d3cf0d91a231e99a92`; verified across all `1,162` passages that no other spell or rule mentions a holy symbol). Published [scope.txt](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T02.57.34.398Z/scope.txt) (`sha256:79bdd4875fa93b26cf82d15d689469b4261e0ee615678daf7209da3ab75c4ec4`), role/units [analyst.json](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T02.57.34.398Z/analyst.json) (`sha256:2c47962ca147746df8068cf599af08884cde92a7850e357e786b69c4b9fb827a`; `13/13` nonblank lines, `9` candidate lines, `25` atomic findings, `0` citation failures, `15` existing linked assertions across both spells), and [ESC-2026-12-26T02.57.34.398Z.yaml](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T02.57.34.398Z.yaml) (`sha256:35e06f67a810e95549317dcce5769c971962fdf4a213d024d5b303b98b0f4e42`). Escalation presents `Q1`–`Q3` (recommended `1A+2A+3A`: `10` ordinary additions, `0` updates/removals, `0` registrations, `0` activations—`2` `item_holy_symbol GATES` edges, `2` `abil_charisma FEEDS_INTO` resistance-stat edges, `2` `mstat_monster_level CONSTRAINS` target-level ceiling edges, `2` `rule_spell_range CONSTRAINS` Near-range edges, and `2` `rule_round FEEDS_INTO` fleeing-duration edges, preserving all `15` baseline assertions and avoiding conflation with `rule_contested_check` or `rule_morale`). Validated `artifact-envelope.schema.json`, `25/25` evidence pins, `scan_agent_queues.py` routing cleanly to **`ARCHITECT-ESC`**, and zero live edits.

**Next owner — Architect.** Rule on `ESC-2026-12-26T02.57.34.398Z.yaml` (`Q1`–`Q3`) on `rotation/shadowdark-holy-symbol-presentation` and return Decision to Analyst for immediate Builder relay.

### Entry 215 — 2026-12-25 — Architect resolves holy symbol presentation

[DEC-2026-0149](rulesets/shadowdark/escalations/decisions/DEC-2026-0149.yaml) (`sha256:e2311e3fe935c8563d9e06d868ce0c6ddfc6cfab0f7974a25aa0e7aeaa52af19`) adopts 1A, 2A and 3A for the [Analyst escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T02.57.34.398Z.yaml). Both spells require presentation. The resistance stat, target level ceiling, Near range and flight countdown are separate inputs. Instant describes the spell. Five rounds measures flight after a failed check without destruction.

Verified the 14 scoped source reads, 25 Analyst pins and 13 live files. The projected 2,171 assertions passed graph and derived checks. The experimental batch preparation check compares historical paths with current files. The DEC-2026-0148 edge pin matches the INT-20261225-011 rollback copy and this escalation matches the live file. Used the active manual workflow. No graph or queue changes.

### Entry 216 — 2026-12-25 — Builder publishes `SD-HOLY-SYMBOL-PRESENTATION` (`GUP-MIG-DEC-2026-0149-r01`)

Verified Analyst return and immediate Builder relay on `rotation/shadowdark-holy-symbol-presentation` (Architect commit `9ff5335d2bcb2bc7ac9fc6e325812e6080da7f28`, Analyst predecessor `298b13570ce89214c6ba8a16765f7a57e6186689`, base `main` `4bd03ec37047fcc4fa75ee6b1f998b7a88dc9ec9`; shared session `primary-agy-1210c262`, Builder context `cache_hit`, Constitution `1.12`). Verified [DEC-2026-0149](rulesets/shadowdark/escalations/decisions/DEC-2026-0149.yaml) (`sha256:e2311e3fe935c8563d9e06d868ce0c6ddfc6cfab0f7974a25aa0e7aeaa52af19`), all `26` Decision evidence pins (`25` Analyst pins + archived escalation), `13/13` live `INT-20261225-011` files, `4` signed passage exports, untouched queue (`sha256:82cf4bc7…`) and progress (`sha256:4e68b218…`), and `0` live edits.

Implemented [shadowdark_0149.py](tooling/builder/src/adnd1e_builder/shadowdark_0149.py) (`sha256:c80a8f220c5a5586b235508299d0c8f77534d0f9a09c45f241b5d730ce49ebdc`) and [test_shadowdark_0149.py](tooling/tests/test_shadowdark_0149.py) (`sha256:8ac303a2a20d150ff8174fdba57116dc1889f7870cc9de6a50cbc280165d31ac`), publishing four create-only artifacts:
- [GUP-MIG-DEC-2026-0149-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0149-r01.yaml) — `sha256:0c760cd65e2639259fa98ac380c9d3906368de3021ddd535fb57adcaa30d5c43` (`operation_index_checksum: sha256:ec6427f975816a00b6bf0e89d4f87b7984aab14c55574a018d424c1b430f4548`)
- [GUP-MIG-DEC-2026-0149-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0149-r01.edges.csv) — `sha256:c2e240013ee2c52e57d03872f2e49e04af5a205ddb8b1692cdbd937217d7db94` (`10` ordered ordinary additions; `0` updates, `0` removals, `0` registrations, `0` activations)
- [GUP-MIG-DEC-2026-0149-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0149-r01.validation.json) — `sha256:bff2bfd24f87b6c142a68c66e2c63598ef29e317d50d3de7a9cbd74edff905c7`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0149/r01/projection.json) — `sha256:e77158867e6930ede60e66b756ea10bb6742b77d631729d4db261577222ac207`

Projected totals match `DEC-2026-0149` byte-for-byte: `2,171` assertions (`edges_master.csv` `sha256:4996d2f3a90474a94323fbd29adeb9ae72e3da7c044847b726210294957b3b56`), `783` canonical nodes (`nodes_master.csv` `sha256:73aa697d…`, `graph.json` `sha256:d03664df…`), `1,073` registry rows (`registries/nodes.csv` `sha256:6450f535…`, exact `7` endpoint deltas including `item_holy_symbol` `2 -> 4`, `item_house_ale` deg `0` preserved), `269` snapshot-rebound evidence records (`sha256:2ec17167…`), `1,581` SD links (`2,171/2,171` unique citations, `0` shared/entity fallbacks, `0` defects/warnings), `25` Analyst findings mapped across `13/13` nonblank lines and `25` direct removal cases (`15` existing + `10` new), `750` bidirectional scoped endpoint checks (`300` added) and `105` changed-node unrestricted queries across all `15` book scopes, `9` behavioral truth-table cases (absent/presented symbol, alignment branches, undead eligibility, near/beyond range, success vs miss by 9 vs 10+, equal/higher target level, destruction vs 5-round flight, Instant via `L995`, no magic-item bypass, no numeric values in added edges), Priest kit (`L2159`/`L2160`) and spell count (`L175`/`L1449`) preserved, exact 4-descriptor `book_sources` in all 3 artifacts, staged `local-rag` projection (`2,171`/`783`/`269`), and real `verify_bundle` + isolated standard `integrate()` matching all 4 projected hashes. Builder suite ran `972` tests (`OK`, `39` skipped); `test_shadowdark_0149.py` passed `4/4` (`0` skipped, including negative controls and 3-seed invariance `1`/`31415`/`2026`); `3/3` GUP schemas valid; `scan_agent_queues.py` routes cleanly to **`REVIEWER-DECISION-MIGRATION`** (`ready`, `0` diagnostics, unchanged `LineageErrorCount: 37`). Live baseline, queue, progress, and Integrator files remain untouched.

**Next owner — Graph Reviewer (independent).** Perform fresh isolated blind reading across `rebuke-unholy` (`SD p. 69`) and `turn-undead` (`SD p. 72`) (`13` nonblank lines), reconcile against the `25` Analyst findings, verify all `25` removal cases, `750` bidirectional endpoint checks / `105` changed-node queries, `10` ordered ordinary additions, and return approval/revision handoff.

### Entry 217 — 2026-12-25 — Independent Graph Review approves SD-HOLY-SYMBOL-PRESENTATION

Reviewed [GUP-MIG-DEC-2026-0149-r01](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0149-r01.yaml) (`sha256:0c760cd65e2639259fa98ac380c9d3906368de3021ddd535fb57adcaa30d5c43`) on `rotation/shadowdark-holy-symbol-presentation` at Builder commit `cf76099e13eb1b91d8b37114c1e1127a0f22e8a8`, base `4bd03ec37047fcc4fa75ee6b1f998b7a88dc9ec9`. Verified the independent seal before proposal access. All 14 scoped reads matched the signed sources. The [coverage check](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0149-r01-r01.evidence/check.json) reconciled 25 Analyst and 23 blind findings over 13 nonblank lines. All 25 direct removals and four additional paths passed. Verified 750 endpoint checks across 15 book combinations, 105 changed-node queries and 2,592 spell cases. Confirmed all 13 projected hashes, 2,171 unique citations and seven degree changes. Both spell effects resolve instantly. Flight lasts five rounds unless destruction replaces it on qualifying failure.

Approved ten ordinary additions without revisions or node changes. Both YAML schemas and all 18 bundle checks passed. No canonical, queue or progress edits.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0149-r01-r01.yaml) — `sha256:f379239becd0c9d87b61d9ffd6ccf31526a8b701027b46b4ae36cf60d0fa2d6f`
- [Approved manifest](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0149-r01-r01.yaml) — `sha256:fe3ab942a9cf1e43fd89635689c3cea24f97f99c1b71def450b32ddc9a1d061b`
- [Approved edges](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0149-r01-r01.edges.csv) — `sha256:c2e240013ee2c52e57d03872f2e49e04af5a205ddb8b1692cdbd937217d7db94`

### Entry 218 — 2026-12-25 — Integrator releases holy symbol presentation

[INT-20261225-012](rulesets/shadowdark/manifests/INT-20261225-012.json) (`sha256:8a00cefeafb7d27b07c544cf4b28a9cdea8ad36610b22c5de4dcd5236b4c35ea`) consumes the [approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0149-r01-r01.yaml) under DEC-2026-0149. Preserved the in-progress release guard, confirmed all 18 bundle checks and replayed all four Builder outputs. Proved rollback after injected failure, matched two isolated rehearsals and applied one atomic transaction. Verified all 13 live and 13 backup files. The ten additions bring the total to 2,171 assertions with unique citations, 783 nodes, 1,073 registry entries and 269 evidence records. No changes to the queue or progress ledger.

[Validation](rulesets/shadowdark/reports/INT-20261225-012.validation.json) covers 48 findings, 29 removal tests, 255 queries including 105 for changed nodes, 750 endpoint checks and importer preflight. All post-release suites passed (tooling 194 run, 50 skipped, Reviewer 86 run, 23 skipped, local RAG 17 run, 0 skipped). The Integrator queue is clear. The repository scanner retains 37 historical lineage errors. The prior Fighter class component checksum warning contains 0149 in an unrelated hash. Decision checks use the full ID.

### Entry 219 — 2026-12-25 — Analyst scopes Core armor

On `rotation/shadowdark-core-armor-table` from `fbceae74a2acd1f0768f4d46f3ea8f3b2b713a8d` verified INT-20261225-012, four signed releases and eight MCP passages. [Escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T04.04.04.573Z.yaml) `sha256:cf18b294f0f2194cd82dbd3960b179dfadd606496f79ff9088aea42dac8cc2c0` asks Architect about direct slot, Dexterity and penalty dependencies. [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T04.04.04.573Z/scope.txt) `sha256:54d8c515df4c5c974734d1129b7ef9e7bb7aef557066c65f3758c69df24dd8cc` covers SD p. 36. [Inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T04.04.04.573Z/analyst.json) `sha256:91a4e718f6d1b748a4976643080781884707d58d69df82bb62bed9684cf546c3` records 37 findings on eight nonblank lines with 14 linked assertions. Track hand occupancy with the CS3 round shield and weapon modes in SD-HAND-USE.

### Entry 220 — 2026-12-25 — Architect sets armor dependency grain

[DEC-2026-0150](rulesets/shadowdark/escalations/decisions/DEC-2026-0150.yaml) `sha256:a7c042bbb7f2ea9df1488e30bba45652771ce641623d8a923216220658e8f4f5` authorizes 15 ordinary additions for slot costs, Dexterity, disadvantage, specific stealth and swimming effects and metal eligibility. Projected graph passed invariant checks at 2,186 assertions. Preserve 14 existing links. Analyst must verify and relay to Builder. SD-HAND-USE remains mandatory for the shared hand constraint after release.

### Entry 221 — 2026-12-25 — Builder projects the Core armor release

On `rotation/shadowdark-core-armor-table` at Architect predecessor `e7d6216c8c53f68cd45ea03c32f70d576339c277`, verified the Decision, Analyst inventory, four signed source releases and all 13 live INT-20261225-012 files. Projected 15 ordinary additions, 2,186 assertions, 783 nodes, 1,073 registry rows and 269 evidence records. All 29 scoped dependencies passed 870 endpoint checks and 225 unrestricted queries in 15 book scopes. Retained the separate SD-HAND-USE boundary. The full Builder suite passed with 39 skips in 972 tests. Four targeted tests passed. Three hash seeds reproduced identical components. Standard isolated integration matched all four graph and registry files.

- [GUP-MIG-DEC-2026-0150-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0150-r01.yaml) `sha256:56664916d8391032ef917fc3a8c242798c7c3df723d1fff7656ebaad83c99cca`
- [GUP-MIG-DEC-2026-0150-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0150-r01.edges.csv) `sha256:a81b25b46d0b5e84cede6f08e0406e41c16a8491b17b3ec58d13697c3eb60b38`
- [GUP-MIG-DEC-2026-0150-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0150-r01.validation.json) `sha256:1452525b574150341fa4782f2dd11bc6b94797e9a53c2bf2f0f7bcfaa3d4fd17`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0150/r01/projection.json) `sha256:aa4b424ea37b07db2209cedb0950efbb02a107878c6f0af80605a279a6359b36`

Independent Graph Review must reconcile the isolated inventory and verify the exact operations before integration.

### Entry 222 — 2026-12-25 — Independent Graph Review approves Core armor

Verified the isolated seal before inspecting the rotation at Builder commit `f7eff1315154e32915cb928eec949b253564971c`. Checked eight complete passages against four signed releases and replayed all four Builder outputs. [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0150-r01-r01.yaml) `sha256:5b850e43ea7f5e54bab1af1b8a7de3ad6eb25cf905772d7847f907c67a90c000` reconciles 29 blind and 37 Analyst findings on eight nonblank lines. The 29 removal tests, 225 unrestricted queries and 870 endpoint checks passed across 15 book combinations. All 2,186 projected assertions have unique citations. Shield occupancy remains assigned to SD-HAND-USE.

[Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0150-r01-r01.yaml) `sha256:10cea7586cd70bd4d9f4345f0435c5fe71bea5c9535f778b2c7ccb1fc5a10908` passed all 18 checks. Integrator must verify INT-20261225-012, guard the 15 ordered additions, prove rollback and match both rehearsals before release.

### Entry 223 — 2026-12-25 — Integrator releases Core armor

[INT-20261225-013](rulesets/shadowdark/manifests/INT-20261225-013.json) `sha256:2047aa041240ede834e4a6f632a662077182e18e02f1881575c92e5f2f9ebf69` consumes DEC-2026-0150 with 15 ordinary additions. Verified 18 approval checks, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261225-013.validation.json) records 66 findings, 29 removal cases, 225 unrestricted queries and 870 endpoint checks. All 2,186 citations resolve uniquely. Post-release suites passed (tooling 198 run, 50 skipped, Reviewer 87 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors.

Recorded one flagged table and one candidate. The separate SD-HAND-USE audit remains mandatory for ar031 on SD p. 36, CS3 p. 20 and related weapon properties.

### Entry 224 — 2026-12-25 — Analyst traces hand use

On `rotation/shadowdark-hand-use` from `7e1df3b8da279f9afc233a80cf86bd21ddb11496`, verified INT-20261225-013, four signed releases, seven scoped reads and all 13 live files. [ESC-2026-12-26T04.34.23.113Z](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T04.34.23.113Z.yaml) `sha256:ea4ad16824e45497f6796425f29dbfbdc0064a7caa1eee3ed23e6717bc91ddff` asks Architect to resolve hand occupancy across shields, weapon properties and the Black Lotus dual-wield AC bonus. [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T04.34.23.113Z/scope.txt) `sha256:cf82d5735c5ba59aa384c2ab39a593ca39497b4bbeeb2ab3423689f6ed56ead3` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T04.34.23.113Z/analyst.json) `sha256:277af2123f4c88a1ab6c8cf9cfdbe476d4445103e556c521018f069aa43155ec` cover 52 nonblank lines, 172 findings and 112 existing assertions. Keep unrelated Black Lotus work queued.

### Entry 225 — 2026-12-25 — Architect establishes shared hand use

[DEC-2026-0151](rulesets/shadowdark/escalations/decisions/DEC-2026-0151.yaml) `sha256:bca96cbfa19d1d3605ec1381f3095e5ae4410409df776a857ef56a0c2242cd25` requires a single Hand Use combat node, five dependent additions, one ordinary addition and a condition-only correction to L1109. Graph invariants passed with 2,192 projected assertions. The hand use packet closes the shield occupancy question without making assumptions about anatomy or consuming an item. Retain the Black Lotus queue entry. Analyst verifies the pins before Builder proceeds.

### Entry 226 — 2026-12-25 — Builder projects the hand use release

On `rotation/shadowdark-hand-use` at Architect predecessor `92ed9ecbc3e84bf8af9ac6bff27a6d47f917b8b3`, verified the Decision, Analyst inventory, four signed source releases and all 13 live INT-20261225-013 files. Projected one CAS, one ordinary addition and five pending on Hand Use, 2,192 assertions, 784 nodes, 1,074 registry rows and 269 evidence records. All 118 scoped dependencies plus three supplement bridges passed 3,630 endpoint checks and 810 unrestricted queries in 15 book scopes. Other Black Lotus results remain in the CS2 queue. The full Builder suite passed with 39 skips in 972 tests. Five targeted tests passed. Three hash seeds reproduced identical components. Standard isolated integration matched all four graph and registry files.

- [GUP-MIG-DEC-2026-0151-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0151-r01.yaml) `sha256:478e614a8265878a285541c392f726e037c7ba38de339832c6d52c78ea1a6301`
- [GUP-MIG-DEC-2026-0151-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0151-r01.edges.csv) `sha256:4c1cb320212faf79a1bdfbabe2079612a9ab79ae7c4b66968099eb58c436743a`
- [GUP-MIG-DEC-2026-0151-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0151-r01.validation.json) `sha256:21856960a93e39bb668f6bc425061d1dc96d34f3447a4587c39fd530bc5aca1f`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0151/r01/projection.json) `sha256:c24cd3e54a38df7466d21ec7ea77f62ba137feb16d098d03a59adefac02bba47`

Independent Graph Review must reconcile the isolated inventory and verify the exact operations before integration.

### Entry 227 — 2026-12-25 — Graph Review returns Finesse evidence to Builder

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0151-r01-r01.yaml) `sha256:8f6e99fec3436b2456cb2d7eef0ce4a4681a1c15a8b266101c14e55898e42c9f` requires revision of Builder `732abbd34d5bafffecc93edcf2e6a8aaf4edaa58` on `rotation/shadowdark-hand-use`. The seven CSV operations and Hand Use registration passed. In both coverage and removal expectations hu129 points to Dexterity and hu130 to Strength. SD p. 37 requires hu129 to use L80 and hu130 to use L31. Reconciled 352 findings with the correct references. All 118 removal tests, 3,630 endpoint checks and 810 queries passed on the projection. Builder must preserve the patch and publish GUP-MIG-DEC-2026-0151-r02 with this Review in provenance. No Approved bundle issued.

### Entry 228 — 2026-12-25 — Builder corrects Finesse evidence in r02

Consumed [REV-GUP-MIG-DEC-2026-0151-r01-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0151-r01-r01.yaml) at `96d0efbcc72bc911bba18257b4272c4b2fec67b7`. Corrected hu129 (Strength, L80) and hu130 (Dexterity, L31) in the coverage and removal evidence. Only those two findings and tests changed. Enforced matching stat inputs and rejected both negative controls. The CSV, registration, 13 projected hashes and degree changes match r01. The Builder suite passed (972 tests, 39 skipped), six targeted tests passed, three hash seeds produced identical outputs and the isolated Integrator reproduced all four graph and registry files.

- [GUP-MIG-DEC-2026-0151-r02.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0151-r02.yaml) `sha256:e63a3a03cf6653d48765ff98dd58abe2023a28dee89d33cf0da42ec8f024409d`
- [GUP-MIG-DEC-2026-0151-r02.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0151-r02.edges.csv) `sha256:4c1cb320212faf79a1bdfbabe2079612a9ab79ae7c4b66968099eb58c436743a`
- [GUP-MIG-DEC-2026-0151-r02.validation.json](build/reports/GUP-MIG-DEC-2026-0151-r02.validation.json) `sha256:625d8f8a4a192a178299d726d46fb32e27a8e8e33a715419a4ecdf17003c18d8`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0151/r02/projection.json) `sha256:52d58d372fba9bc52ca03e663cdc96ae6188d6da588636b0ca4b3d60199c5756`

Independent Graph Review rechecks the unchanged source scope against r02.

### Entry 229 — 2026-12-25 — Graph Review approves the hand use correction

Verified Builder `5799b0ccaf592a4afcb2a1b8f6933b1e41c61fc4` on `rotation/shadowdark-hand-use`. Both Finesse inputs now match the source and independent resolution. The seven operations and Hand Use registration are unchanged. Rechecked 352 findings, 118 removal cases, 3,630 endpoint checks and 810 queries in 15 book scopes. Six tests passed. The Integrator queue returned one bundle and all 18 verification checks passed.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0151-r02-r02.yaml) `sha256:7198000bca074ad12304a44a125c0f0881bce4e4c460245cf8b0e37166a19fbf`
- [Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0151-r02-r01.yaml) `sha256:cee94426f8cfd70a23ce3deec7dcc26e75e6a4ddf372198c2ad058e447dd9afc`
- [Edges](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0151-r02-r01.edges.csv) `sha256:4c1cb320212faf79a1bdfbabe2079612a9ab79ae7c4b66968099eb58c436743a`

Integrator verifies the INT-20261225-013 pins, extends the guard and proves rehearsals and rollback before release.

### Entry 230 — 2026-12-26 — Integrator releases Hand Use

[INT-20261225-014](rulesets/shadowdark/manifests/INT-20261225-014.json) `sha256:13d559a73b1c6c7c6ab912f020c46de333823bae9f6c4be3bd7b1c1d8ee9db61` completes DEC-2026-0151. Verified 18 approval checks, reproduced all four Builder outputs, proved rollback, matched two isolated rehearsals, applied one atomic transaction and verified all 13 live and 13 backup files. The first isolated rehearsal exposed an obsolete four-link Round Shield assertion. The global citation regression now requires all five targets, exact CS3 hand-use citation and optional visibility. Restarted admission and rollback before the successful runs. One standard registration connects the two shields, Two-Handed, Versatile and Black Lotus. One ordinary addition supplies the weapon prerequisite. L1109 now states the actual grip condition.

[Validation](rulesets/shadowdark/reports/INT-20261225-014.validation.json) records 352 findings and 118 removal cases. Passed 810 unrestricted queries, 3,630 endpoint checks, 2,192 unique citations and post-release tests (tooling 204 run, 50 skipped, Reviewer 88 run, 23 skipped, local RAG 17 run, 0 skipped). The Integrator queue is clear. The scanner retains 37 historical errors. The 122 flagged passages remain queued, including unrelated Black Lotus results in CS2.

### Entry 231 — 2026-12-26 — Analyst inventories Wizard Mishaps

On rotation/shadowdark-wizard-mishaps from 7402c3a3ccdd210b968e234b443fddcf1651ab83 verified INT-20261225-014, four signed releases and six MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T05.06.27.068Z.yaml) `sha256:6782246c1c122d4f03e8d7ea6cf90bb661557d41eb0c81d82493fd6f992fb845` covers all 36 outcomes on SD pp. 46–48. [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T05.06.27.068Z/scope.txt) `sha256:861d0ba83882663d153dd657b56c9923ce2a9a965ae222327f2af0f5578ff751` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T05.06.27.068Z/analyst.json) `sha256:56c419c60c19d38ed67aa9ba82cd74a62df07a8c17ecb2822f851ef26515d2af` cover 45 nonblank lines, 113 findings and three existing tier selection assertions. Check result-specific effects, recovery, and the registered Grimlow activation.

### Entry 232 — 2026-12-26 — Architect rules on Wizard Mishap outcomes

[DEC-2026-0152](rulesets/shadowdark/escalations/decisions/DEC-2026-0152.yaml) `sha256:2931bfbf8ef1019d5e003beca688e8bed8db06e2197cdd250b766648cc04fc09` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T05.06.27.068Z.yaml). Preserve every assertion and append 90 result dependencies. Activate registered Grimlow. The projected 2,282 assertions pass invariants. The release must distinguish the five recovery conditions, temporary restrictions and permanent losses. Verify both directions in all 15 scopes. Return to the originating Analyst for Builder relay.

### Entry 233 — 2026-12-26 — Builder stages Wizard Mishaps

Preserved INT-20261225-014 and the immutable inventories. Projected 90 ordinary additions, 2,282 unique citations, 785 active nodes, 1,074 registry rows and 269 rebound evidence records. The generic writer missed the registered Grimlow metadata during a trial. Following the DEC-2026-0148 precedent, real verify_bundle plus bounded activation replay from CSV and the registered identity reproduced all four hashes. Integrator must block generic dispatch and enforce the approved activation before writing. Verified 435 retrievals and 2,910 endpoint checks in all 15 scopes, including the three critical failure triggers and indirect Falling path. Builder suite 972 run, 39 skipped, zero failures. Four focused tests passed. Three seeds and publication matched.

- [GUP-MIG-DEC-2026-0152-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0152-r01.yaml) `sha256:5b153fd040c04b92886cd7fd461267b19544f9b1e9c6b7cc972a7d53dcc6e911`
- [GUP-MIG-DEC-2026-0152-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0152-r01.edges.csv) `sha256:51f712c332c0da14a6750479cb79241aad4834a01e79ae5f6cc58c56d9b4e99d`
- [GUP-MIG-DEC-2026-0152-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0152-r01.validation.json) `sha256:3598127d1bd726a4b27a00f2355e74a755e710a096cb420cd869f78303b7d62e`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0152/r01/projection.json) `sha256:643ddaa845c8a028bfd63b1c6c6ae03c3bd1f00ca2c4a88e0fed4aa8900d5529`

Independent Graph Review requires a sealed source inventory and exact Grimlow activation in both Review and Approved.

### Entry 234 — 2026-12-26 — Graph Reviewer approves Wizard Mishaps

Verified all 25 listed Decision inputs despite the acceptance text counting 24. Independently reconciled 113 Analyst and 88 sealed reader findings across 45 nonblank lines. Passed 93 distinct removal tests, 435 queries and 2,910 endpoint checks across 15 scopes. Four focused tests passed. The 90 additions preserve 2,192 assertions. All 2,282 citations resolve uniquely. Bounded replay reproduced the four graph and registry hashes. Both manifests pin Grimlow to CSV row 62 only.

- [APPROVED-GUP-MIG-DEC-2026-0152-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0152-r01-r01.yaml) `sha256:ac0600558b81841631888d885f8d9ba1663232e7642bedaa4456d3520ca82d18`
- [REV-GUP-MIG-DEC-2026-0152-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0152-r01-r01.yaml) `sha256:affb327e8717fb19e8cfea8f55fa8d2898403ceb8358be165723e22fcf4a9c4f`

Integrator must enforce both activation records before rehearsal and atomic release.

### Entry 235 — 2026-12-26 — Integrator releases Wizard Mishaps

[INT-20261226-001](rulesets/shadowdark/manifests/INT-20261226-001.json) `sha256:1249b3c95ab41b89804d1dc25d7f9d7d47d0f810901bdda8d08edd00965a3031` consumes DEC-2026-0152. Preserved 2,192 assertions and appended 90. Verified registered Grimlow before activation and rejected malformed activation metadata and generic dispatch. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-001.validation.json) records 201 findings, 93 removal cases, 435 unrestricted queries and 2,910 endpoint checks. All 2,282 citations resolve uniquely. Post-release suites passed (tooling 208 run, 50 skipped, Reviewer 89 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded three tables and ten candidates.

### Entry 236 — 2026-12-26 — Analyst inventories Core gameplay

On rotation/shadowdark-core-gameplay from 3e9b29ea97451f6ed109c47798f67802f94ae354 verified INT-20261226-001, four signed releases and 17 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T05.34.16.701Z.yaml) `sha256:5fe1424876b86c49df72ed454bf815f5cf58b0ea26a6e797c1af9cf4d8371a87` covers darkness, conditions, rest, Grinder Mode and Example of Play. [Scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T05.34.16.701Z/scope.txt) `sha256:e8d55479d83bb76e6902c15e217b87bb3d3b0ccf9ce3454bdefa588b217a7af0` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T05.34.16.701Z/analyst.json) `sha256:c4f14aa340825bf2c9cb95b54d6fd04038c2068c0b84c3cafd803e4687609225` cover 91 nonblank lines, 149 findings and 11 linked assertions. Resolve the boundary between examples and general rules, separate stat damage from HP and distinguish light loss from blindness.

### Entry 237 — 2026-12-26 — Architect rules on Core gameplay

[DEC-2026-0153](rulesets/shadowdark/escalations/decisions/DEC-2026-0153.yaml) `sha256:b4787acaa2aa43b0220a1d1581a7a5fa849804a8833661df4e5720fcb310e05d` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T05.34.16.701Z.yaml). Register Conditions and Stat Damage. Six ordinary and eight dependent additions pass invariants. Keep all existing assertions and distinguish examples from general rules. Return to Analyst for Builder relay.

### Entry 238 — 2026-12-26 — Builder stages Core gameplay

Preserved INT-20261226-001 and both immutable Analyst inputs. Projected six ordinary and eight dependent additions with two registrations. Verified 2,296 citations, 787 nodes, 1,076 registry rows, 269 rebound evidence records and four isolated standard integration hashes. Corrected the coverage mapping for the Vision input before publication. Checked 480 unrestricted retrievals and 1,350 endpoint checks including support for demonstration cases. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed. Three seeds and publication matched.

- [GUP-MIG-DEC-2026-0153-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0153-r01.yaml) `sha256:cf80c909cad4e621ab56f3d665ca49bb6e65e801f0a6bccae3147ae6b0117f6d`
- [GUP-MIG-DEC-2026-0153-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0153-r01.edges.csv) `sha256:52b95bec53c2306bf638e25b99506102c4564715772b14fc59b8b46cdefc1003`
- [GUP-MIG-DEC-2026-0153-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0153-r01.validation.json) `sha256:638206fdfd27e57bcf43aa1b69470b8bcdf04ca412480c5823b0c531ddec2ea1`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0153/r01/projection.json) `sha256:4d111b717a6858d2a99cb2754d1cb408058bc182a01e05aadf9eb0f744f0619a`

Independent Graph Review requires a sealed source inventory and both registration decisions in both Review and Approved.

### Entry 239 — 2026-12-26 — Independent Graph Review approves Core gameplay

Verified the seal and 17 complete source reads. Reconciled 282 findings across 91 nonblank lines. All 28 removal tests and 1,350 endpoint checks passed. Verified 480 retrievals across 15 book combinations. Four focused tests and 18 bundle checks passed. The isolated standard application reproduced all four expected graph and registry hashes after 14 additions and two registrations.

- [REV-GUP-MIG-DEC-2026-0153-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0153-r01-r01.yaml) `sha256:94490c6da41d9b5c0a450698ba36b63f6ffd69f4a4f2c3fd3b311defd6545428`
- [APPROVED-GUP-MIG-DEC-2026-0153-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0153-r01-r01.yaml) `sha256:0732d27093845ab99f6a03f5f5b048306a12efd2ff4a0a9c197c2be4951accdd`
- [APPROVED-GUP-MIG-DEC-2026-0153-r01-r01.edges.csv](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0153-r01-r01.edges.csv) `sha256:52b95bec53c2306bf638e25b99506102c4564715772b14fc59b8b46cdefc1003`

Integrator must verify INT-20261226-001 and all artifact pins, extend the authorized guard, repeat coverage, demonstrate rollback and two identical rehearsals before atomic integration.

### Entry 240 — 2026-12-26 — Integrator releases Core gameplay

[INT-20261226-002](rulesets/shadowdark/manifests/INT-20261226-002.json) `sha256:bbb5f6cfb542a8cd05796a74d85c2364fa12295aba288c311f81938b6d289b58` consumes DEC-2026-0153. Preserved 2,282 assertions and appended 14. Registered Conditions and Stat Damage. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-002.validation.json) records 282 findings, 28 removal cases, 480 unrestricted queries and 1,350 endpoint checks. All 2,296 citations resolve uniquely. Post-release suites passed (tooling 212 run, 50 skipped, Reviewer 90 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded five passages and seven candidates.

### Entry 241 — 2026-12-26 — Analyst inventories remaining Core tables

On rotation/shadowdark-core-remaining-tables from dd1b7f51f340d86f2cceacab3c003e3e52d9523e verified INT-20261226-002, four signed releases and 18 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T05.55.55.304Z.yaml) `sha256:863a01b7626271c8c12ef71ec4295e8379f5f5b9dc55146e370505a373116114`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T05.55.55.304Z/scope.txt) `sha256:0004d7f08c44ccc279b2267f40edec3780211cbfe2a384dc78645eae9b8f3082` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T05.55.55.304Z/analyst.json) `sha256:3138371993e0794f869faad68f6f4447ff8e5eb84ae3fe2ff1daedf94c76cee6` cover 172 nonblank lines, 310 findings and 11 linked assertions. Resolve the discrepancy between the Potion of Healing on pp. 272–273 and p. 310. The other two higher bands show different values too. Keep their follow-up separate.

### Entry 242 — 2026-12-26 — Architect rules on remaining Core table effects

[DEC-2026-0154](rulesets/shadowdark/escalations/decisions/DEC-2026-0154.yaml) `sha256:c66e10c6e9a4986e8e7ecc1dc6c2bf0a685b7fdb5421f1eff7154e333ee72e3e` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T05.55.55.304Z.yaml). Trace 183 results and procedure inputs. Register Elementals and Monster Attacks. Preserve the local potion amount alongside the general entry without assigning precedence. Track both higher bands separately. Return to Analyst for Builder relay.

### Entry 243 — 2026-12-26 — Builder stages remaining Core tables

Preserved INT-20261226-002 and both immutable inventories. Projected 177 ordinary and six dependent additions with two registrations. Verified 2,479 citations, 789 nodes, 1,078 registry rows, 269 rebound evidence records and four isolated standard integration hashes. Corrected the treasure row locators before publication. Checked 1,320 unrestricted retrievals and 6,270 endpoint checks including all 15 contextual references. Keep p. 273 and p. 310 independently discoverable. Builder suite 972 run, 39 skipped, no failures. Five focused tests passed. Three seeds and publication matched.

- [GUP-MIG-DEC-2026-0154-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0154-r01.yaml) `sha256:d08947e45e06ae69ee16987acc0dc0bfeb036b6b0b2cf0e7205136c9a52d60dd`
- [GUP-MIG-DEC-2026-0154-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0154-r01.edges.csv) `sha256:87cdabd7fab1ac626e2ce7f223191433b0d8d85711f29e9f9b84d0142d8b4dd0`
- [GUP-MIG-DEC-2026-0154-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0154-r01.validation.json) `sha256:f10f8136b05a949b55425ce46f668d002503786792d42eb417e3e0c2a5de1393`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0154/r01/projection.json) `sha256:08b95974b11826c4e4ae2ab0fc959a473c7871fb04e05954a4eb7e4d58d00e9f`

Independent Graph Review requires a sealed source inventory and both registration decisions in both Review and Approved.

### Entry 244 — 2026-12-26 — Graph Reviewer approves remaining Core tables

Verified the independent blind seal and reconciled 310 Analyst and 346 blind findings over 172 nonblank lines. All 190 removal paths passed, covering 194 distinct assertions. Checked 205 individual expectations, 1,320 retrievals and 6,270 endpoint checks across 15 book combinations. All 183 additions and both registrations pass. The isolated standard application matched all four graph and registry hashes. The p. 273 and p. 310 healing clauses remain distinct. Both higher bands remain separate follow-ups after integration.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0154-r01-r01.yaml) `sha256:9d96f2526d2bdac7c938f4c3f607bdc5a93b0a3b9f3c19e9bcec5f2e1af22766`
- [Approved](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0154-r01-r01.yaml) `sha256:20ab83f15aa9b0af59153fb493c85ecd8367f1024710ccfebcb3475728423b63`
- [Approved edges](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0154-r01-r01.edges.csv) `sha256:87cdabd7fab1ac626e2ce7f223191433b0d8d85711f29e9f9b84d0142d8b4dd0`

Integrator must verify the pins against INT-20261226-002 and complete DEC-2026-0154 step 4.

### Entry 245 — 2026-12-26 — Integrator releases remaining Core tables

[INT-20261226-003](rulesets/shadowdark/manifests/INT-20261226-003.json) `sha256:f4e6e4d12271d60b152f5c5f6ed7b9f4895e8ba1ab225e90d9bb2a728f68ce2a` consumes DEC-2026-0154. Preserved 2,296 assertions and appended 183. Registered Elementals and Monster Attacks. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-003.validation.json) records 656 findings, 190 removal cases, 1,320 unrestricted queries and 6,270 endpoint checks. All 2,479 citations resolve uniquely. Post-release suites passed (tooling 217 run, 50 skipped, Reviewer 91 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded nine passages and sixteen candidates. Both Potion of Healing citations remain discoverable. The higher two treasure tables remain a separate follow-up.

### Entry 246 — 2026-12-26 — Analyst inventories higher treasure tables

On rotation/shadowdark-higher-treasure from 04924b4ff56638fc135ef7b1af733ac3bee945d8 verified INT-20261226-003, four signed releases and 8 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T06.23.33.386Z.yaml) `sha256:052990b51a2d61df498f85f8ab0ff411c099ac4befafece80591f38e257c4d24`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T06.23.33.386Z/scope.txt) `sha256:46afa82a8eee17dcc5944f6d7294eb480fc8a12e45b97034c203ba116af56bf1` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T06.23.33.386Z/analyst.json) `sha256:0a4113a9452feb6d0df65a78bb896d069f20e565f654790f6e55897118b68b61` cover 106 nonblank lines, 145 findings and 2 linked assertions. DEC-2026-0154 follow-up outside the queue. The two local healing expressions disagree with the general item. Named blessings and the guaranteed Wish require separate analysis.

### Entry 247 — 2026-12-26 — Architect rules on higher treasure results

[DEC-2026-0155](rulesets/shadowdark/escalations/decisions/DEC-2026-0155.yaml) `sha256:4a7a27e6b644dca7bbe67e7b3c8ba150cc7b13d00bf8831d338e68de44831b13` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T06.23.33.386Z.yaml). Authorize 83 ordinary additions only. Preserve conflicting potion values, trace blessings separately from spells and scope guaranteed Wish success to the diamond. Keep the ledger unchanged. Return to Analyst for Builder relay.

### Entry 248 — 2026-12-26 — Builder stages higher treasure outcomes

Preserved INT-20261226-003 and both queue files. Staged 83 ordinary additions, 2,562 citations, 789 nodes, 1,078 registry rows and 269 rebound evidence records. Verified 750 unrestricted queries, 2,880 endpoint checks and 124 removal cases. Both local healing clauses remain separate from the general item. Verified four isolated integration hashes. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed.

- [GUP-MIG-DEC-2026-0155-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0155-r01.yaml) `sha256:819a19af1d3c5f5831795fe7247a0044a20ca041050136ea7f81d6ec589f3d0f`
- [GUP-MIG-DEC-2026-0155-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0155-r01.edges.csv) `sha256:132e8264a5478f0288b51bdf3e1e38f161b379c7698232a20b9f6411aac6290e`
- [GUP-MIG-DEC-2026-0155-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0155-r01.validation.json) `sha256:d8de79f400a4f670ac4b904cd8a6595af4982f809f66faddee41a2c53a1b82b5`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0155/r01/projection.json) `sha256:89710df8bbfade029f7b7a078e5fb8ecd746c7b2dcf0b6ee0b8984189f417e9b`

Independent Graph Review requires a sealed source inventory.

### Entry 249 — 2026-12-26 — Graph Review approves higher treasure outcomes

Approved the 83 ordinary additions under DEC-2026-0155 at Builder commit `efd286daee86324eecb7ce3707c8a9abf44b1424`. Reconciled 145 Analyst and 249 blind findings across 106 nonblank lines. All 85 distinct removal tests passed, covering 124 expectations. Verified 750 queries and 2,880 endpoint checks across 15 book combinations. Four focused tests and 18 bundle checks passed. The isolated application reproduced the four graph and registry hashes. Preserve each potion citation and the ordinary failed Wish rule.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0155-r01-r01.yaml) `sha256:7d4243a288ed746f516ba7ccd25443a66c2924a6a1a1320110e63a3af9df5e0c`
- [Approved](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0155-r01-r01.yaml) `sha256:e4fd696e62c7d844b1dc4b963c4d481bd5e1c46d7c3e3c68cfd73cb4d0d638b6`
- [Approved rows](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0155-r01-r01.edges.csv) `sha256:132e8264a5478f0288b51bdf3e1e38f161b379c7698232a20b9f6411aac6290e`

Integrator must recheck INT-20261226-003 and the approved pins, extend the release guard, rehearse twice and prove rollback before live integration.

### Entry 250 — 2026-12-26 — Integrator releases higher treasure tables

[INT-20261226-004](rulesets/shadowdark/manifests/INT-20261226-004.json) `sha256:26ffb916471768e4716b2ccc309f90b2bf6707589698b7bb02b273d7d1154c4d` consumes DEC-2026-0155. Preserved 2,479 assertions and appended 83. Verified approval, reproduced all Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-004.validation.json) records 394 findings, 85 removal cases, 750 unrestricted queries and 2,880 endpoint checks. All 2,562 citations resolve uniquely. Post-release suites passed (tooling 221 run, 50 skipped, Reviewer 92 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Potion of Healing amounts at pp. 273, 275 and 277 conflict with p. 310. All four sources remain discoverable without a precedence ruling. Both queue files remain unchanged.

### Entry 251 — 2026-12-26 — Analyst inventories Core monsters from Acolyte through Giant Crab

On rotation/shadowdark-monsters-acolyte-crab from 7a086f84a04d4da8de5e380950ec7484e73d4306 verified INT-20261226-004, four signed releases and 21 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T06.47.47.132Z.yaml) `sha256:d0b638f143874baea19c065e1ca4dc72d53f7346ff3de2465906b12d86037307`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T06.47.47.132Z/scope.txt) `sha256:ef5880f7db4af49ea5fd29f265ff7cc39c9188ac704198e2602061651ac33419` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T06.47.47.132Z/analyst.json) `sha256:9c47e5551b356c00f82ee2d38c51b02171538045db3a611977d59bbacd32beb1` cover 104 nonblank lines, 192 findings and 0 linked assertions. The first ten SD-MONSTERS entries have registered identities at degree zero. Separate operative riders and special abilities from printed stat values.

### Entry 252 — 2026-12-26 — Architect rules on first monster abilities

[DEC-2026-0156](rulesets/shadowdark/escalations/decisions/DEC-2026-0156.yaml) `sha256:1cd1b37f904e1dd1f9550c02af857ab6b41d170c0a9ab70bc105c7bedf70fa2b` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T06.47.47.132Z.yaml). Trace 50 direct dependencies. Activate ten existing identities, validate each dependency list and test the damage roll paths. Preserve local statistics in the source. Return to Analyst for Builder relay.

### Entry 253 — 2026-12-26 — Builder stages Core monster abilities

Preserved INT-20261226-004 and both queue files. Staged 50 ordinary additions, ten registered activations, 2,612 citations, 799 nodes, 1,078 registry rows and 269 rebound evidence records. Verified 480 unrestricted queries, 1,830 endpoint checks, four indirect damage paths and 60 removal cases. Verified four isolated bounded activation hashes. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed.

- [GUP-MIG-DEC-2026-0156-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0156-r01.yaml) `sha256:a65c1a14f4c8adaf6e52060a6d57b4aca9eabbf8e919510b193afde836f4ad56`
- [GUP-MIG-DEC-2026-0156-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0156-r01.edges.csv) `sha256:0c09b18d34282d73eb3c9a5a0c605a9f7db19454ff56c8a5f841629bbf08cf8f`
- [GUP-MIG-DEC-2026-0156-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0156-r01.validation.json) `sha256:298ed1f24333e7eae3ebf759738be2f09c20da2d89e198414a3bcd3ab4d6b3ba`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0156/r01/projection.json) `sha256:344c5175b3046aeb39f117f0ce7a16c849858d2b1e9a32ebdf10f05564ecf195`

Independent Graph Review requires a sealed source inventory and ten registered activation verifications.

### Entry 254 — 2026-12-26 — Graph Review approves Core monster abilities

Approved 50 rows and ten ordered activations. Reconciled 192 Analyst and 203 sealed independent findings across 104 lines. Verified 60 removal cases through 50 distinct tests, four damage paths, 480 queries, 1,830 endpoint checks and all 18 bundle checks. Four focused tests passed. Isolated replay matched the projected hashes.

- [REV-GUP-MIG-DEC-2026-0156-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0156-r01-r01.yaml) `sha256:53ebe63f6a2a58031f3139420fdf05f68189cf744c5eb136a0f623a779c6d33b`
- [APPROVED-GUP-MIG-DEC-2026-0156-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0156-r01-r01.yaml) `sha256:9a88a56802c4db9cd489cda90f7bf9c978e8f6c6c6bd024c1afeb4d263b51c15`
- [APPROVED-GUP-MIG-DEC-2026-0156-r01-r01.edges.csv](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0156-r01-r01.edges.csv) `sha256:0c09b18d34282d73eb3c9a5a0c605a9f7db19454ff56c8a5f841629bbf08cf8f`

Integrator must verify both activation lists, guard dispatch and prove rehearsals and rollback before atomic release.

### Entry 255 — 2026-12-26 — Integrator releases first Core monster abilities

[INT-20261226-005](rulesets/shadowdark/manifests/INT-20261226-005.json) `sha256:3c4b299a80ec9513ab24ea580d215070626e832afc4bd330da9ae5662f1a8f09` consumes DEC-2026-0156. Preserved 2,562 assertions and appended 50. Activated ten previously registered monsters from Acolyte through Giant Crab. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-005.validation.json) records 395 findings, 50 removal cases, 480 unrestricted queries and 1,830 endpoint checks. All 2,612 citations resolve uniquely. Post-release suites passed (tooling 225 run, 50 skipped, Reviewer 93 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded ten passages and ten candidates. Four extra damage dice reach damage through the damage roll.

### Entry 256 — 2026-12-26 — Analyst inventories Glabrezu through Flesh Golem

On rotation/shadowdark-monsters-glabrezu-golem from 8891e0b26a8192d18d1a727fa057a35eb854081a verified INT-20261226-005, four signed releases and 26 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T07.09.30.674Z.yaml) `sha256:e6460990d3322f1e26b0d727b5c3bbd713e79e6cd3adc433cd61f447e823b3c9`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T07.09.30.674Z/scope.txt) `sha256:bcfbc1e43cabb85ba2bb58f3bf653f6ee7b0d96f90936748c5c7971b66db1a66` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T07.09.30.674Z/analyst.json) `sha256:981e3ab494c82e08e2e11b9c2e36f445b66b59f1eea98a6ee90b28936ffacb30` cover 172 nonblank lines, 378 findings and 0 linked assertions. Fourteen degree-zero identities and one active Efreeti. Preserve the lamp and brown bear references. Flag the separate dragon lair treasure procedure.

### Entry 257 — 2026-12-26 — Architect rules on Glabrezu through Flesh Golem

[DEC-2026-0157](rulesets/shadowdark/escalations/decisions/DEC-2026-0157.yaml) `sha256:7ef49bf8aaa1956386e3d4aca0ecc8c793b12b844fc6fc20aad646b3a6398487` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T07.09.30.674Z.yaml). Trace 166 direct dependencies. Activate fourteen existing identities, keep Efreeti and Brown Bear active, and track the SD 210 lair rule after the monster queue. Return to Analyst for Builder relay.

### Entry 258 — 2026-12-26 — Builder stages Glabrezu through Flesh Golem

Preserved INT-20261226-005 and both queue files. Staged 166 ordinary additions, fourteen registered activations, 2,778 citations, 813 nodes, 1,078 registry rows and 269 rebound evidence records. Verified 885 unrestricted queries, 5,460 endpoint checks, damage and summon paths and 180 removal cases. Corrected the baseline path before publication. Verified four bounded activation hashes. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed.

- [GUP-MIG-DEC-2026-0157-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0157-r01.yaml) `sha256:f14b7d7ed47d18d57fcb0444466ea667b27ab853401d17904017fa7fd08c1072`
- [GUP-MIG-DEC-2026-0157-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0157-r01.edges.csv) `sha256:523e63e62e08deee13c966d1807b33e43f0480bcc0254e2900d6b2f691a6fa1a`
- [GUP-MIG-DEC-2026-0157-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0157-r01.validation.json) `sha256:abb742e461f32570c6d0c50e0d9921e3c526c744d47992f53a4de8cabe0ce7ca`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0157/r01/projection.json) `sha256:51d9fd04904f8fc4f307ba142d5d40d4e6f95a8558536624de5206047276ba56`

Independent Graph Review requires a sealed source inventory and fourteen registered activation verifications.

### Entry 259 — 2026-12-26 — Graph Reviewer approves Glabrezu through Flesh Golem

Reconciled 378 Analyst and 358 isolated findings across 172 lines. Verified 26 complete source records, 166 additions, fourteen ordered activations, 180 removal cases and 5,460 endpoint checks in 15 scopes. Four focused tests and 18 bundle checks passed. The bounded replay matched all four projected graph and registry hashes.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0157-r01-r01.yaml) `sha256:02a54ed26ff9dd3c81bd611f8519061349d442463b2175abfcdf5d5b4f8c59be`
- [Approved](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0157-r01-r01.yaml) `sha256:9a7596eb3066f16e06181c0a048149c754a3abdafb0d0867e886d5c21b13527d`
- [Edges](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0157-r01-r01.edges.csv) `sha256:523e63e62e08deee13c966d1807b33e43f0480bcc0254e2900d6b2f691a6fa1a`

Integrator must verify INT-20261226-005 and implement the DEC-2026-0157 release guards before rehearsals and rollback proof.

### Entry 260 — 2026-12-26 — Integrator releases second Core monster abilities

[INT-20261226-006](rulesets/shadowdark/manifests/INT-20261226-006.json) `sha256:31e4a335826f3d8c85013ca7b7d26f9d614a785d782bdd54a1ba88bf0e8ed5c2` consumes DEC-2026-0157. Preserved 2,612 assertions and appended 166. Activated fourteen registered identities for Glabrezu through Flesh Golem. Preserved Efreeti and the summoned Brown Bear. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-006.validation.json) records 736 findings, 166 removal cases, 885 unrestricted queries and 5,460 endpoint checks. All 2,778 citations resolve uniquely. Post-release suites passed (tooling 229 run, 50 skipped, Reviewer 94 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded fifteen passages and fifteen candidates. Audit dragon lair treasure after the monster queue.

### Entry 261 — 2026-12-26 — Analyst inventories Sea Hag through Rathgamnon

On rotation/shadowdark-monsters-hag-rathgamnon from 3e94d56b2697085abc273ecf3e982788c9c645ce verified INT-20261226-006, four signed releases and 24 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T07.31.41.752Z.yaml) `sha256:14de42ba93a5616a5b33e81f468e472507e50cbbe146a45ee6611f86169e8bc1`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T07.31.41.752Z/scope.txt) `sha256:6d023f015852aeb514176f7b9b5faf905680f56b5152e46e03ecd518bce7288b` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T07.31.41.752Z/analyst.json) `sha256:4f060d47310eacc45e9a2e51a62c0403298a48493d28919f4a3b025b2a2eeee4` cover 193 nonblank lines, 467 findings and 4 linked assertions. Twelve primary creatures and five explicitly referenced creatures require activation. Preserve four existing assertions.

### Entry 262 — 2026-12-26 — Architect rules on Sea Hag through Rathgamnon

[DEC-2026-0158](rulesets/shadowdark/escalations/decisions/DEC-2026-0158.yaml) `sha256:ee7f925d786eba9933d2c2602f1a10bd8a4f4e70ea74e111d0400994b126bd0e` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T07.31.41.752Z.yaml). Trace 263 dependencies with seventeen activations. Keep the two prior Focus and two Kraken links. Return to Analyst for Builder relay.

### Entry 263 — 2026-12-26 — Builder stages Sea Hag through Rathgamnon

Preserved INT-20261226-006 and both queue files. Staged 263 ordinary additions, seventeen registered activations, 3,041 citations, 830 nodes, 1,078 registry rows and 269 rebound evidence records. Verified 900 unrestricted queries, 8,400 endpoint checks, damage and True Name paths and 287 removal cases. Verified four bounded activation hashes. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed.

- [GUP-MIG-DEC-2026-0158-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0158-r01.yaml) `sha256:f5081d79ea9c8f23f870672f5819fed31b8d2e8ec2f1056baf24e7d349d45df4`
- [GUP-MIG-DEC-2026-0158-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0158-r01.edges.csv) `sha256:606b8708e59fbafabdf1dd40f3881e5267f70fd564b6ab3796435f3fb4138c94`
- [GUP-MIG-DEC-2026-0158-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0158-r01.validation.json) `sha256:6fd95b712033c4ff6c8e4e3c516ba5560ec3cdf207ca42c7720587c10bd55abb`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0158/r01/projection.json) `sha256:def4dbcdd58750d813510503c1d9187ce16fbf4895a4da9403a79bc5b58921f8`

Independent Graph Review requires a sealed source inventory and seventeen registered activation verifications.

### Entry 264 — 2026-12-26 — Independent Graph Review approves Sea Hag through Rathgamnon

Verified 24 source records, 193 scoped lines, 467 Analyst and 404 sealed findings. Reviewed 263 additions and 17 registered activations. The 266 removal paths cover 267 distinct assertions, including both steps of the Stumpy drag check. Verified 287 projected cases, 900 retrieval queries and 8,400 endpoint checks. Four focused tests and 18 bundle checks passed. Isolated activation replay matched all four projected hashes.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0158-r01-r01.yaml) `sha256:a546cf6c8716a9a1444e674426e2ef1039ad1ed00d45f39f024c71a80c905452`
- [Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0158-r01-r01.yaml) `sha256:bbb1379ff20fb8cadd11e727cd60d21093f8809de4abc205f948468c088a5f8f`
- [Approved rows](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0158-r01-r01.edges.csv) `sha256:606b8708e59fbafabdf1dd40f3881e5267f70fd564b6ab3796435f3fb4138c94`

Integrator may proceed under DEC-2026-0158 after verifying all pins against INT-20261226-006.

### Entry 265 — 2026-12-26 — Integrator releases third Core monster abilities

[INT-20261226-007](rulesets/shadowdark/manifests/INT-20261226-007.json) `sha256:b6db380436eb04bd7710baeec971d65383735c39ca5ffa628b42674a9ca40922` consumes DEC-2026-0158. Preserved 2,778 assertions and appended 263. Activated seventeen identities for Sea Hag through Rathgamnon. Preserved Focus links and Kraken rules. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-007.validation.json) records 871 findings, 266 removal cases, 900 unrestricted queries and 8,400 endpoint checks. All 3,041 citations resolve uniquely. Post-release suites passed (tooling 233 run, 50 skipped, Reviewer 95 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded fifteen passages and nineteen candidates. Audit dragon lair treasure after the monster queue.

### Entry 266 — 2026-12-26 — Analyst inventories Remorhaz through Wyvern

On rotation/shadowdark-monsters-remorhaz-wyvern from 4f2841d33ee71e51335df276581e55e647f88395 verified INT-20261226-007, four signed releases and 21 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T07.54.48.570Z.yaml) `sha256:b5c0fab07fece44c0d0e00dca99bda735ffc28ddf73f12827e767df85402ee08`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T07.54.48.570Z/scope.txt) `sha256:0a6cc9e25821b0878a065ebbd467a11ac1157ce07552fd5bec39282b2eb4303d` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T07.54.48.570Z/analyst.json) `sha256:06e2039ae617a718c6ff0480c1f8528915c0dad8a759d3c067b8e70da763041d` cover 178 nonblank lines, 407 findings and 1 linked assertions. Eleven unused primary identities plus Cobra require activation. Preserve four previously active identities.

### Entry 267 — 2026-12-26 — Architect rules on Remorhaz through Wyvern

[DEC-2026-0159](rulesets/shadowdark/escalations/decisions/DEC-2026-0159.yaml) `sha256:c59b2fead9bc40d607bfadfa6ea82bf6cc982c7e9d7bb4fff55eb4b7a44d3a7b` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T07.54.48.570Z.yaml). Trace 191 dependencies and twelve activations. Preserve four active monsters and the Whispers Focus link. Return to Analyst for Builder relay.

### Entry 268 — 2026-12-26 — Builder stages Remorhaz through Wyvern

Preserved INT-20261226-007 and both queue files. Staged 191 ordinary additions, twelve registered activations, 3,232 citations, 842 nodes, 1,078 registry rows and 269 rebound evidence records. Verified 810 unrestricted queries, 6,210 endpoint checks, distinct troll cautery and vampire rules and 210 removal cases. Verified four bounded activation hashes. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed.

- [GUP-MIG-DEC-2026-0159-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0159-r01.yaml) `sha256:4d5e3b701a29847e31812a463e1592d395078317c338ab6f37078079eecd2007`
- [GUP-MIG-DEC-2026-0159-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0159-r01.edges.csv) `sha256:1c471976b3d3ce1895c6f801e5bcc182b6b969b58f24f60140923b22e3606166`
- [GUP-MIG-DEC-2026-0159-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0159-r01.validation.json) `sha256:296dab59adaedda7f29e6ed53cc1fb549a5168e674fd67ed6441d2a8b8215391`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0159/r01/projection.json) `sha256:95cdea11714d93098ba7ab2b8629f462ab96994f39f11bf11e0c29fe393f8b2b`

Independent Graph Review requires a sealed source inventory and twelve registered activation verifications.

### Entry 269 — 2026-12-26 — Independent Graph Review approves Remorhaz through Wyvern

Reconciled 407 Analyst and 412 sealed blind findings. Verified 191 additions, Whispers Focus reuse and twelve registered activations. Passed 192 direct removal tests, 210 expected cases, 810 scoped queries, 6,210 endpoint checks, four focused tests, all 18 bundle checks and four replay hashes. Integrator must verify the unchanged INT-20261226-007 baseline and complete release safeguards.

- [APPROVED-GUP-MIG-DEC-2026-0159-r01-r01.edges.csv](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0159-r01-r01.edges.csv) `sha256:1c471976b3d3ce1895c6f801e5bcc182b6b969b58f24f60140923b22e3606166`
- [APPROVED-GUP-MIG-DEC-2026-0159-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0159-r01-r01.yaml) `sha256:fb5ba89a46b95d2b0729a0659b7ca1fe870ba1fd62747f3d2064a88b70c83579`
- [REV-GUP-MIG-DEC-2026-0159-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0159-r01-r01.yaml) `sha256:cb3c1d8199211b99af9c5a04f4997ff9e2df63c831ad7b23ad0e31ff43caff5b`

### Entry 270 — 2026-12-26 — Integrator releases final queued Core monster abilities

[INT-20261226-008](rulesets/shadowdark/manifests/INT-20261226-008.json) `sha256:3a42fb9e7e2a366e4fbc18fd10844436d907b1bd8b2125ec3d7593bb2f574962` consumes DEC-2026-0159. Preserved 3,041 assertions and appended 191. Activated twelve identities for Remorhaz through Wyvern. Preserved Whispers Focus and earlier references. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-008.validation.json) records 819 findings, 192 removal cases, 810 unrestricted queries and 6,210 endpoint checks. All 3,232 citations resolve uniquely. Post-release suites passed (tooling 237 run, 50 skipped, Reviewer 96 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded fifteen passages and twenty-two candidates. Audit dragon lair treasure after the monster queue.

### Entry 271 — 2026-12-26 — Analyst inventories dragon lair treasure

On rotation/shadowdark-dragon-lair from e3da554018e0faf312281a28b5d9988bdc952f51 verified INT-20261226-008, four signed releases and 3 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T08.16.34.196Z.yaml) `sha256:bcde3c09bbe9d9f32ec19e4f816eb04d598e5412aba181a80d61eef91fea32a7`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T08.16.34.196Z/scope.txt) `sha256:44b912fa236c2cfc823febe6125b0ac3d32242f62c517121725a03329d078416` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T08.16.34.196Z/analyst.json) `sha256:becff6c6c221810f8a3b91ce456fb723fc59fe7dc4626c452040c19a3ff1d216` cover 3 nonblank lines, 8 findings and 0 linked assertions. Separate DEC-2026-0157 follow-up. The level multiplier and restricted item result range need shared family coverage.

### Entry 272 — 2026-12-26 — Architect rules on dragon lair treasure

[DEC-2026-0160](rulesets/shadowdark/escalations/decisions/DEC-2026-0160.yaml) `sha256:a109f5adf4eee3ab7f28ca3e7037b8e8894507a8fabb838d71bbb9414f78aac5` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T08.16.34.196Z.yaml). Five dependent additions on one shared Dragons registration. Preserve the existing quality rule and four table paths. No progress ledger change. Return to Analyst for Builder relay.

### Entry 273 — 2026-12-26 — Builder stages dragon lair treasure

Preserved INT-20261226-008 and both immutable inventories. Projected five dependent additions and one registration. Verified 3,237 citations, 843 nodes, 1,079 registry rows, 269 rebound evidence records and four isolated standard integration hashes. Checked 135 unrestricted retrievals and 330 endpoint checks across 15 scopes. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed. Three seeds and publication matched.

- [GUP-MIG-DEC-2026-0160-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0160-r01.yaml) `sha256:71c53278a8c7d71e44654a4d46d53db90b82d17c1ad23ad5732fded751c5ae59`
- [GUP-MIG-DEC-2026-0160-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0160-r01.edges.csv) `sha256:ac42f31fd90d68a91b792ad7fc015ca5075bc9e2ea4dd4ac6db886cc79571a94`
- [GUP-MIG-DEC-2026-0160-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0160-r01.validation.json) `sha256:245232e9baf94a1f75d9e7f9dc529e05dfedd828c02635d9728f162adb67d3fc`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0160/r01/projection.json) `sha256:b2ea872b1e1ad1c5f0973efe0655ee2943ea487a69c5ddf890579ed8bad82c05`

Independent Graph Review requires a sealed source inventory and the registration decision in both Review and Approved.

### Entry 274 — 2026-12-26 — Graph Reviewer approves dragon lair treasure

Approved the shared Dragons registration and all five dependent additions under DEC-2026-0160. Reconciled 8 Analyst and 12 sealed findings. Five removal tests passed. Verified 135 retrievals and 330 endpoint checks in 15 book combinations. All 18 bundle checks passed. An isolated standard application matched all four graph and registry hashes.

- [REV-GUP-MIG-DEC-2026-0160-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0160-r01-r01.yaml) `sha256:b9189b21733fe83be139596258743254f4c8a0106510645eacf0d74f66fe075d`
- [APPROVED-GUP-MIG-DEC-2026-0160-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0160-r01-r01.yaml) `sha256:28e730f550062a95705137f91ae2ffc659844bb86ca1444c15074a7b964c04aa`
- [APPROVED-GUP-MIG-DEC-2026-0160-r01-r01.edges.csv](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0160-r01-r01.edges.csv) `sha256:ac42f31fd90d68a91b792ad7fc015ca5075bc9e2ea4dd4ac6db886cc79571a94`

Integrator must verify INT-20261226-008 and follow DEC-2026-0160 step 4 before release.

### Entry 275 — 2026-12-26 — Integrator releases dragon lair treasure

[INT-20261226-009](rulesets/shadowdark/manifests/INT-20261226-009.json) `sha256:62440a726597e03a33da23311516fd80cd6f7db904e4613f6ee1e7bf0ae0535a` consumes DEC-2026-0160. Preserved 3,232 assertions and appended five. Registered Dragons. An isolated rehearsal caught the new Monster Level dependency in the historical degree check. Accounted for the exact release delta and restarted. Verified approval, reproduced all Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-009.validation.json) records 20 findings, 5 removal cases, 135 unrestricted queries and 330 endpoint checks. All 3,237 citations resolve uniquely. Post-release suites passed (tooling 241 run, 50 skipped, Reviewer 97 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. The four treasure tables remain reachable from Dragons. Both queue files remain unchanged.

### Entry 276 — 2026-12-26 — Analyst inventories CS1 dependencies

On rotation/shadowdark-cs1-dependencies from cbb9410d18fbc4121d4ec5be79ecc2f4e42f550f verified INT-20261226-009, four signed releases and 29 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T08.40.18.044Z.yaml) `sha256:047bcc446f74d6bf0f6d43ec409487b90df4867da30158156b712393a0390b1d`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T08.40.18.044Z/scope.txt) `sha256:8188704b9c03073699fd9becdbbf73f9b8151445d3e7e7479194a8bafcca1bbb` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T08.40.18.044Z/analyst.json) `sha256:c2df8eea9626ffab091a2bfea62562689502433e4d46d3cecb17079c9b7ae81f` cover 250 nonblank lines, 404 findings and 70 linked assertions. Trace classes, boons, mishaps, spells, monsters and local adventure mechanics. Preserve printed stat values in source.

### Entry 277 — 2026-12-26 — Architect rules on CS1 dependencies

[DEC-2026-0161](rulesets/shadowdark/escalations/decisions/DEC-2026-0161.yaml) `sha256:b6a60e59e661ba746d9668306904e96a87f115bbf24fefdd2807e88ccf30826e` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T08.40.18.044Z.yaml). Authorize 156 ordinary and 12 pending additions, eight registered activations and four new identities. Verified graph invariants and all 352 CS1 links in isolation. Include SD p. 282 bonus paths and preserve the distinct transfer hazard. Track Area 25 and The Willowman in cumulative checks. Return to Analyst for Builder relay.

### Entry 278 — 2026-12-26 — Builder stages CS1 dependencies

Preserved INT-20261226-009 and both queue files. Staged 156 ordinary and 12 pending additions, eight activations and four registrations. Verified 3,405 citations, 855 nodes, 1,083 registry rows, 269 rebound evidence records, 1,290 unrestricted queries and 7,380 endpoint checks. Bounded replay reproduced four hashes. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed.

- [GUP-MIG-DEC-2026-0161-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0161-r01.yaml) `sha256:22de067307594b8c58102e969b9230362292c4cf6530a922301a13265797712e`
- [GUP-MIG-DEC-2026-0161-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0161-r01.edges.csv) `sha256:5411669030fbea848fa59a31389604890dcc6c26bbec63e6ba4141193588dbd9`
- [GUP-MIG-DEC-2026-0161-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0161-r01.validation.json) `sha256:c3ee3b98747fec2d9c2faa6b7c2f3e0ea8dc3a4697421994c3a95b183e11fb1a`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0161/r01/projection.json) `sha256:47ed546b4d9312bc7c2c688dca5745f8d1508928d61ac3cfb5fef4f10f23b9a8`

Independent Graph Review requires a sealed source inventory and verification of both registrations and activations.

### Entry 279 — 2026-12-26 — Graph Reviewer returns CS1 dependencies to Builder

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0161-r01-r01.yaml) `sha256:c19573870fb1e8595d256ce7c8e182fc4fdd922bf38da9da1316b1bdd3a21b0c` requires revision. Preserve the sealed 406 findings. All 168 proposed rows passed structural review and isolated replay. Frog Rain, Mistletoe and Swarm still require direct visibility gates. Repair coverage links and the baseline registry count. Builder must obtain supplemental authority before changing the pinned plan. No Approved bundle.

### Entry 280 — 2026-12-26 — Builder escalates the CS1 visibility correction

Consumed the r01 Review at 281105a. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T08.58.56.925Z.yaml) `sha256:14cb641f87f49f69b37e8c24b6600bc538a7c205cbee02bd4e9a1b231347834f` requests authority for three new visibility gates. Retain all supported assertions. Correct the contextual paths, finding references and baseline registry count in r02. No live edits.

### Entry 281 — 2026-12-26 — Architect rules on CS1 sight requirements

[DEC-2026-0162](rulesets/shadowdark/escalations/decisions/DEC-2026-0162.yaml) `sha256:cb38525ec2298e71d2b738ae6fcf4368f6461479885c0ab9bd4777e7addfc015` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T08.58.56.925Z.yaml). Retain the original 168 rows. Add three explicit sight gates before the pending additions. Require corrected finding references and local-first evidence. Preserve the source seal. Return to Builder for r02.

### Entry 282 — 2026-12-26 — Builder revises CS1 coverage

Consumed r01 Review, corrected sight gates, context paths, evidence locators and baseline metadata. Preserved INT-20261226-009 and both queue files. Staged 159 ordinary and 12 pending additions, eight activations and four registrations. Verified 3,408 citations, 855 nodes, 1,083 registry rows, 269 rebound evidence records, 1,305 unrestricted queries and 7,470 endpoint checks. Bounded replay reproduced four hashes. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Five focused tests passed.

- [GUP-MIG-DEC-2026-0161-r02.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0161-r02.yaml) `sha256:4441f7d340fe4d5e94e07d16e1d83b19e7dbc3273c52f8774380a449f8577b3f`
- [GUP-MIG-DEC-2026-0161-r02.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0161-r02.edges.csv) `sha256:d65488ed4c581b7b126d6dcdf64cac5c9ab37cb3f4607191d5eec297cd06718a`
- [GUP-MIG-DEC-2026-0161-r02.validation.json](build/reports/GUP-MIG-DEC-2026-0161-r02.validation.json) `sha256:b75876d668120ab714c9f76d21a94b23946b05cc2ae49409e8578c7f76e698c7`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0161/r02/projection.json) `sha256:d4c8691f488475d4295b127f923f3b2f62139bc06a8aa62f79dca23db2088e86`

Independent Graph Review requires a sealed source inventory and verification of both registrations and activations.

### Entry 283 — 2026-12-26 — Graph Reviewer approves revised CS1 coverage

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0161-r02-r01.yaml) `sha256:eab78483193547a5fe306a5d74a21f3ffda336685ff980b45c28796d355e23ab` verifies the three visibility gates, corrected coverage and registry provenance. Reconciled 810 findings and passed 252 removal tests, 7,470 endpoint checks and 18 bundle checks. Isolated replay reproduced all four graph and registry hashes.

[Approved](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0161-r02-r01.yaml) `sha256:cd8af87e085196447c5292b757a478c44dbaaa0dd76ab9a75a7e925d79598483` hands Integrator 171 additions, eight activations and four registrations under both Decisions. Verify INT-20261226-009, rehearse twice and prove rollback before release.

### Entry 284 — 2026-12-26 — Integrator releases CS1 dependencies

[INT-20261226-010](rulesets/shadowdark/manifests/INT-20261226-010.json) `sha256:d1da484be29feb7dc998879f1ebdc48712bd4bb5985294c1404a7a57359aa23e` consumes DEC-2026-0161 and DEC-2026-0162. Preserved 3,237 assertions and appended 171. Activated eight registered identities and registered four new identities. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-010.validation.json) records 810 findings, 252 removal cases, 1,305 unrestricted queries and 7,470 endpoint checks. All 3,408 citations resolve uniquely. Post-release suites passed (tooling 250 run, 50 skipped, Reviewer 98 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded 24 passages and 29 candidates. Preserve the Area 25 and Willowman follow-ups for cumulative checks.

### Entry 285 — 2026-12-26 — Analyst inventories CS2 dependencies

On rotation/shadowdark-cs2-dependencies from 3356ced906a68b49ebbc305332493dd2087b2e33 verified INT-20261226-010, four signed releases and 21 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T09.21.42.104Z.yaml) `sha256:a258d34bd679841e4c25b93db0e0dc3cb522eca9e7be20ee77c47b52182389de`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T09.21.42.104Z/scope.txt) `sha256:94dc531617fbd8d10985eacddcb867e1c18c341bb15012f1afc0ec2e3e79e1e4` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T09.21.42.104Z/analyst.json) `sha256:9fb22453730df9cb7be19c0640647d29c12118c243979892e4e7fc3055ff00e6` cover 212 nonblank lines, 399 findings and 50 linked assertions. Keep the class and creature called Ras-Godai distinct. Check all timing, vision, mount, terrain, wound and local adventure dependencies.

### Entry 286 — 2026-12-26 — Architect rules on CS2 dependencies

[DEC-2026-0163](rulesets/shadowdark/escalations/decisions/DEC-2026-0163.yaml) `sha256:8a0373c9a7e39edfbe77074c3be1df0d9dae600a7db8246329876f31a4cd0f84` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T09.21.42.104Z.yaml). Preserve 50 existing links. Authorize 231 additions, six registrations and eleven activations, differentiating mounted abilities, monster effects, NPCs and hazards. All 464 CS2 links verified in isolation. Return to Analyst for Builder relay.

### Entry 287 — 2026-12-26 — Builder stages CS2 dependencies

Preserved INT-20261226-010 and both queue files. Staged 180 ordinary and 51 pending additions, eleven activations and six registrations. Verified 3,639 citations, 872 nodes, 1,089 registry rows, 269 rebound evidence records, 1,365 unrestricted queries and 8,700 endpoint checks. Bounded replay reproduced four hashes. Corrected an initial repeated CS2 code in the isolated harness and require all 15 distinct book combinations. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed.

- [GUP-MIG-DEC-2026-0163-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0163-r01.yaml) `sha256:a36e23a5a7bc5fd481a50f4ba6561018dab41856ea0649a50b41c25e65658786`
- [GUP-MIG-DEC-2026-0163-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0163-r01.edges.csv) `sha256:abf9db85f0bcb232bf368a178d609e34ea02eb7498f955a7b1ddaa066712d30d`
- [GUP-MIG-DEC-2026-0163-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0163-r01.validation.json) `sha256:d09dda22e81fff67cafb196c32c64e06f38c695a5e632e8fa6d9ab5f342de0e9`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0163/r01/projection.json) `sha256:884b7ea4ca82ef7f36978f886df3081a8134e867a708111058d21711d05b3273`

Independent Graph Review requires a sealed source inventory and verification of both registrations and activations.

### Entry 288 — 2026-12-26 — Independent Graph Review approves CS2

Verified the isolated seal and reconciled 399 Analyst and 423 blind findings over all 212 nonblank lines. The projected audit passed 279 mechanical removals. Pike and Blowgun page pointers were checked separately from class weapon constraints. All 281 local and nine support assertions passed 8,700 endpoint checks across 15 scopes. Reproduced the four Builder artifacts, verified all 13 projected files and passed four focused tests. The actual staged and published bundles each passed 18 verifier checks and reproduced the four graph and registry hashes in isolation.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0163-r01-r01.yaml) `sha256:fd84ff8d65fb5a9886f3976341d485836822b3e13d3c500408321dbde85ef8e5`
- [Approved](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0163-r01-r01.yaml) `sha256:3b8a9f1ac9cc7698d2d2486c3f26858aeba2480e26f17f267829e22af3bf95b2`
- [Edges](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0163-r01-r01.edges.csv) `sha256:abf9db85f0bcb232bf368a178d609e34ea02eb7498f955a7b1ddaa066712d30d`

Integrator must verify DEC-2026-0163 and INT-20261226-010, guard eleven activations and six registrations, rehearse twice and prove rollback before release. Retain mount and poison context for cumulative review.

### Entry 289 — 2026-12-26 — Integrator releases CS2 dependencies

[INT-20261226-011](rulesets/shadowdark/manifests/INT-20261226-011.json) `sha256:733af924e107739cfc044b5e68ab9cf8d60adc9de5c2b54e4b58ea07bbb5d58b` consumes DEC-2026-0163. Preserved 3,408 assertions and appended 231. Activated eleven registered identities and registered six new identities. The first rehearsal caught CS2 rope hazards in the Core gear guard. Separated the exact two later rows and restarted. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Corrected an external post-check expectation for Mirage consuming attacks from 18 to 19 connections. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-011.validation.json) records 822 findings, 279 removal cases, 1,365 unrestricted queries and 8,700 endpoint checks. All 3,639 citations resolve uniquely. Post-release suites passed (tooling 254 run, 50 skipped, Reviewer 99 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded 17 passages and 24 candidates. Preserve mount and poison context for cumulative checks.

### Entry 290 — 2026-12-26 — Analyst inventories CS3 and linked Core lycanthropy

On rotation/shadowdark-cs3-dependencies from 7117cab48a7b409bc7fd2f963ffb178bbecbd40a verified INT-20261226-011, four signed releases and 16 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T09.51.29.022Z.yaml) `sha256:fd69b913f413fd263d7a068f20bf14f4cb3d920903c1969b0a2fc277fbf68796`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T09.51.29.022Z/scope.txt) `sha256:0e1b94e7971b0b688e8ed0b4aa874abc013a73ffe30dbd572e37f299041b5ef3` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T09.51.29.022Z/analyst.json) `sha256:a9f6a0507335761f3e8777c7138fee3b712009e29097f05c6e5c395e04c8f807` cover 148 nonblank lines, 246 findings and 70 linked assertions. Read all nine CS3 passages plus three Core loci under a fresh extended scope. The first nine-only inventory is not eligible for this scope. Separate monster and character Fate.

### Entry 291 — 2026-12-26 — Architect rules on CS3 and linked Core lycanthropy

[DEC-2026-0164](rulesets/shadowdark/escalations/decisions/DEC-2026-0164.yaml) `sha256:dff4b33e6eb0eb7b5e664e68f0a3647b1ebfd07eaabedabc4c73bafb5f7ab538` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T09.51.29.022Z.yaml). Require 73 additions with five monster activations and a shared Lycanthropy node. Preserve the different thresholds, damage exceptions, independent Core multiplier, and distinct Oracle spells. Return to Analyst for Builder relay.

### Entry 292 — 2026-12-26 — Builder stages CS3 and linked Core dependencies

Preserved INT-20261226-011 and both queue files. Staged 69 ordinary and four pending additions, five activations and one registration. Verified 3,712 citations, 878 nodes, 1,090 registry rows, 269 rebound evidence records, 1,050 unrestricted queries and 4,500 endpoint checks. Bounded replay reproduced four hashes. Verified all 15 distinct book combinations. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed.

- [GUP-MIG-DEC-2026-0164-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0164-r01.yaml) `sha256:86e9d4a0799ff4c85c82173a72121c70096c55866e30573f2449ac46e24ae3dc`
- [GUP-MIG-DEC-2026-0164-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0164-r01.edges.csv) `sha256:0cc6564e5e06220eadb4529f5ff222597863774c08e41d6d303f477683722f80`
- [GUP-MIG-DEC-2026-0164-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0164-r01.validation.json) `sha256:a66f759964cb411a14848b63a6942aae38225f07bda0e2a537c70818e47883de`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0164/r01/projection.json) `sha256:efbe0914566711cf07748185a2d8473b056188016c2751805ba955dc634fb142`

Independent Graph Review requires a sealed source inventory and verification of both registrations and activations.

### Entry 293 — 2026-12-26 — Graph Reviewer approves CS3 and linked Core dependencies

Verified DEC-2026-0164 and Builder commit `52d964e2c3032a4af629b9fece37ce27d963e24b`. Approved 69 ordinary and four pending rows, five registered activations and one Lycanthropy registration. Reconciled 246 Analyst and 268 sealed findings over 148 lines across nine CS3 and three Core passages. Passed 139 mechanical removal tests, 1,050 retrieval queries and 4,500 endpoint checks across 15 book combinations. Verified 3,712 citations, four focused tests, 18 bundle checks and four isolated replay hashes.

- [APPROVED-GUP-MIG-DEC-2026-0164-r01-r01.edges.csv](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0164-r01-r01.edges.csv) `sha256:0cc6564e5e06220eadb4529f5ff222597863774c08e41d6d303f477683722f80`
- [APPROVED-GUP-MIG-DEC-2026-0164-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0164-r01-r01.yaml) `sha256:b58a935aaa912d93378d9e0e2e67f258dcde9063ef6061131f90f2c95dae69e6`
- [REV-GUP-MIG-DEC-2026-0164-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0164-r01-r01.yaml) `sha256:dd0a5a761dd1b5566dafbe94d3aa9a6801d55f9d4f83f6e59740306146611aeb`

Integrator must verify INT-20261226-011 and all pins, guard the mixed operations, rehearse twice, prove rollback and verify committed coverage before fast-forward.

### Entry 294 — 2026-12-26 — Integrator releases CS3 dependencies

[INT-20261226-012](rulesets/shadowdark/manifests/INT-20261226-012.json) `sha256:fadd27fb136f416ad442057b0652eca49059f1db3bed72c20816d1724c3dbb03` consumes DEC-2026-0164. Preserved 3,639 assertions and appended 73. Activated five monsters and registered Lycanthropy. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-012.validation.json) records 514 findings, 139 removal cases, 1,050 unrestricted queries and 4,500 endpoint checks. All 3,712 citations resolve uniquely. Post-release suites passed (tooling 258 run, 50 skipped, Reviewer 100 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. Recorded nine flagged passages, ten candidates and three additional Core passages.

### Entry 295 — 2026-12-26 — Analyst inventories cross-book follow-ups

On rotation/shadowdark-cumulative-coverage from 26dc02d3a1fb75bff665f4a5bc75fa81242567f7 verified INT-20261226-012, four signed releases and 11 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T10.20.42.879Z.yaml) `sha256:b2968c35ddff621afbf686fb07af226a904df0b30e6dfffccd1b54078f2773f5`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T10.20.42.879Z/scope.txt) `sha256:ed61223f40b507a999d63d21272bb562384a0a14b1a97dc325ca6d4004c3ce04` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T10.20.42.879Z/analyst.json) `sha256:600cbcc9caf46498b81442e89112803c881ac150887989dad68078666d1d8441` cover 68 nonblank lines, 188 findings and 22 linked assertions. [Cumulative screen](reports/shadowdark_cumulative_INT-20261226-012.json) `sha256:0806698dc2991c7741016b14cdc92a4bfb3c2d39daf158f89ae4d651ff23dbe5` covers 1,162 passages and 11,387 nonblank lines. The ledger contains 158 passage occurrences and 157 distinct IDs because Silver Mace was revisited. All 154 flagged IDs are included. Replayed 2,022 removal cases and 13,170 endpoint queries across 15 book scopes. All 34 remaining lexical matches occur in prior scopes. The 535 passages without local citations include nonmechanical content and still need semantic triage. The five current follow-ups are independent of lexical matches. Keep the Scrag rarity discrepancy explicit.

### Entry 296 — 2026-12-26 — Architect rules on five cumulative follow-ups

[DEC-2026-0165](rulesets/shadowdark/escalations/decisions/DEC-2026-0165.yaml) `sha256:243852641021559369e38e50b3f15b1757d79ce7bd5d48e6052d7ebfedcc2179` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T10.20.42.879Z.yaml). Authorize 108 additions. Keep the Scrag example and table discrepancy visible without assigning an individual restriction. Require exact historical degree reconciliation. Return to Analyst for Builder relay.

### Entry 297 — 2026-12-26 — Builder stages cumulative follow-ups

Preserved INT-20261226-012 and both queue files. Staged 93 ordinary and 15 pending additions, five activations and two registrations. Verified 3,820 citations, 885 nodes, 1,092 registry rows, 269 rebound evidence records, 870 unrestricted queries and 4,260 endpoint checks. Bounded replay reproduced four hashes. Verified all 15 distinct book combinations. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed.

- [GUP-MIG-DEC-2026-0165-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0165-r01.yaml) `sha256:e217a0cc8751e6950ad51ac02111d9f034a3797ef0b62f2ab5d155ecf15fc723`
- [GUP-MIG-DEC-2026-0165-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0165-r01.edges.csv) `sha256:0272f9e2d4b015b35f23456618853e5a8671a73e5cf723ee567c59fb4a83b3fe`
- [GUP-MIG-DEC-2026-0165-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0165-r01.validation.json) `sha256:1917c042c9ad3ff7f43066bfd57c7cc6593caf121932a2cd16a9de11f4109998`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0165/r01/projection.json) `sha256:0deee8601bb1dec9ea46c1c61415be75e96dd15bf54551ddd78a47870f1b377e`

Independent Graph Review requires a sealed source inventory and verification of both registrations and activations.

### Entry 298 — 2026-12-26 — Graph Reviewer approves cumulative follow-ups

Verified the independent seal and reconciled 193 blind and 188 Analyst findings on 68 lines. All 129 removal tests, 870 queries, 4,260 endpoint checks across 15 scopes and four focused tests passed. Reproduced all four Builder artifacts. Approved 108 additions, five activations and two registrations. All 18 bundle checks and four isolated replay hashes matched. Ordinary Scrag training remains open for owner clarification. Approval covers these five passages only.

- [APPROVED-GUP-MIG-DEC-2026-0165-r01-r01.edges.csv](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0165-r01-r01.edges.csv) `sha256:0272f9e2d4b015b35f23456618853e5a8671a73e5cf723ee567c59fb4a83b3fe`
- [APPROVED-GUP-MIG-DEC-2026-0165-r01-r01.yaml](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0165-r01-r01.yaml) `sha256:7358b8deaead776940af2b83ebb4decb8c615df4a67271e4f447d791e7e9fdd2`
- [REV-GUP-MIG-DEC-2026-0165-r01-r01.yaml](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0165-r01-r01.yaml) `sha256:981d68c0872a1f059bb1a44985fc0627cc72241abdec3a36d482e9f732094e16`

Integrator must verify INT-20261226-012 and the pins, guard both node operations, rehearse twice, prove rollback and verify committed coverage before fast-forward.

### Entry 299 — 2026-12-26 — Integrator releases cumulative follow-ups

[INT-20261226-013](rulesets/shadowdark/manifests/INT-20261226-013.json) `sha256:4152d27f80d55362022771743ff034263cfa9dcf2fd01bc283b07960050b7083` consumes DEC-2026-0165. Preserved 3,712 assertions and appended 108. Activated five monsters and registered Monster Spellcasting and Bittermold Family Tomb. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-013.validation.json) records 381 findings, 129 removal cases, 870 unrestricted queries and 4,260 endpoint checks. All 3,820 citations resolve uniquely. Post-release suites passed (tooling 262 run, 50 skipped, Reviewer 101 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. All 2,022 earlier queue removal tests passed on the new snapshot. Preserve the ordinary Scrag discrepancy recorded in DEC-2026-0165.

### Entry 300 — 2026-12-26 — Analyst inventories all remaining unlinked monster passages

On rotation/shadowdark-monster-coverage from 2d9a8d8f8c64b84bb5747a640b040141ffee9340 verified INT-20261226-013, four signed releases and 207 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T10.48.33.625Z.yaml) `sha256:9266b8bd1928745296b3fb1422ec7e68aadda681183085ce60717334448889f0`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T10.48.33.625Z/scope.txt) `sha256:6fa55719a5d61c0aa64aa06076bd0178ad2afe4421c4f125a1a9723a1a962348` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T10.48.33.625Z/analyst.json) `sha256:d7ccd6275945a4485dab5173ed66f183835bdd63b9fcd56eccb4f5b24a5a7f78` cover 2148 nonblank lines, 4233 findings and 0 linked assertions. The scope spans the four active books. Review attack-line effects, explicit languages, power text and named items. Exclude standalone printed statistics under section 2.5. Source access verified against the current export.

### Entry 301 — 2026-12-26 — Architect rules on remaining monster abilities

[DEC-2026-0166](rulesets/shadowdark/escalations/decisions/DEC-2026-0166.yaml) `sha256:259769261451fbac685368dda099185c93f84281d03d306f6183e0eeda90b3e1` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T10.48.33.625Z.yaml). Approve 1,265 rows with three named possessions and 150 existing identity activations. Limit linker changes to the nested Core Drow section and preserve all previous links. Return to Analyst for Builder relay.

### Entry 302 — 2026-12-26 — Builder stages residual monster dependencies

Preserved INT-20261226-013 and both queue files. Staged 1,256 ordinary and nine pending additions, 150 activations and three registrations. Verified 5,085 citations, 1,038 nodes, 1,095 registry rows, 269 rebound evidence records, 3,405 unrestricted queries and 38,070 endpoint checks. Bounded replay reproduced four hashes. Verified all 15 distinct book combinations. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Five focused tests passed, including nested Drow evidence and fail-closed tests.

- [GUP-MIG-DEC-2026-0166-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0166-r01.yaml) `sha256:076b03fc8be34b32101ef599c177dc102b5e791be130b22fc4a6de4d596b1aba`
- [GUP-MIG-DEC-2026-0166-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0166-r01.edges.csv) `sha256:dc1970984d3e6b7b8a072deea0a3683bb0fdb16301bd518399ebe067f13e3e49`
- [GUP-MIG-DEC-2026-0166-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0166-r01.validation.json) `sha256:01334cdb3d4079c8e9cb16f17988b35abb08ccbc5d70e1343284803a96896301`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0166/r01/projection.json) `sha256:0cda413d917e0a3c714960ae7a9e2a2061f3465f1bed113fa325c03fbc1841e6`

Independent Graph Review requires a sealed source inventory and verification of both registrations and activations.

### Entry 303 — 2026-12-26 — Graph Review requires monster corrections

[REV-GUP-MIG-DEC-2026-0166-r01-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0166-r01-r01.yaml) `sha256:c52cf2dc755aa65ac76e8187672395e06b482b725dfba80d1e449c39d2df2f82` reviews GUP `sha256:076b03fc8be34b32101ef599c177dc102b5e791be130b22fc4a6de4d596b1aba` under DEC-2026-0166 on rotation/shadowdark-monster-coverage at Builder 253d6dc5787b577143a65da3a1e0438e7db23aa0.

Compared 207 passages and both inventories. Reproduced four artifacts, 15 verifier checks, four replay hashes, 3,405 retrieval queries and 38,070 endpoint checks. Nine row corrections and the missing Bound termination block approval. The coverage check stopped at Invisible Stalker. Builder returns the source corrections through Analyst for replacement authority. No Approved bundle or canonical change.

### Entry 304 — 2026-12-26 — Analyst escalates returned monster corrections

Builder returned the [r01 Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0166-r01-r01.yaml) from fd7566f to Analyst. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T11.15.13.312Z.yaml) `sha256:82db0ec62207b2e25dc49a304fbb62ae2dea0626222c8a9b9a55568d9902f13a` requests replacement authority for nine corrections and Bound termination. Retain all 207 sources and both inventories. No live changes.

### Entry 305 — 2026-12-26 — Architect rules on monster corrections

[DEC-2026-0167](rulesets/shadowdark/escalations/decisions/DEC-2026-0167.yaml) `sha256:cbc1bd135bf82a9bf070d1c8906891f0b84822ac6d43fb9273c8bc3c5b86a87f` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T11.15.13.312Z.yaml). Preserve the 207 passages and original seal. Amend nine rows and add Bound at 1257. Require 5,086 unique citations and joint authority for r02. Return to Analyst for Builder relay.

### Entry 306 — 2026-12-26 — Builder revises residual monster dependencies

Consumed r01 Review under joint DEC-2026-0166 and DEC-2026-0167. Corrected nine rows and added Bound termination at 1257 with negative controls. Preserved INT-20261226-013 and both queue files. Staged 1,257 ordinary and nine pending additions, 150 activations and three registrations. Verified 5,086 citations, 1,038 nodes, 1,095 registry rows, 269 rebound evidence records, 3,405 unrestricted queries and 38,100 endpoint checks. Bounded replay reproduced four hashes. Verified all 15 distinct book combinations. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Six focused tests passed, including nested Drow evidence and fail-closed tests.

- [GUP-MIG-DEC-2026-0166-r02.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0166-r02.yaml) `sha256:ec75ee8a7a035fd69f0076a3a2743001bfc6b617415b04c993a666c2e671e3ac`
- [GUP-MIG-DEC-2026-0166-r02.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0166-r02.edges.csv) `sha256:c7ae385e7698fef4a4b62f97e83520757d5beaafcd441210606a4f1c63d7ed04`
- [GUP-MIG-DEC-2026-0166-r02.validation.json](build/reports/GUP-MIG-DEC-2026-0166-r02.validation.json) `sha256:f31ecefdc165b530bb7b79a1c4c4f86825aba61f8c757e575c8af2345506f007`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0166/r02/projection.json) `sha256:8b031a7f439fadcb1a942b2287595d2cd9d8401443df24f45fa8badde14f2889`

Independent Graph Review requires a sealed source inventory and verification of both registrations and activations.

### Entry 307 — 2026-12-26 — Graph Review approves the corrected monster migration

Verified GUP r02 on rotation/shadowdark-monster-coverage at Builder 69f83a979072668d7b758099daba74239090a8a7 under DEC-2026-0166 and DEC-2026-0167. Confirmed all nine corrections, Bound termination, 150 activations and three registrations. Reconciled 8,552 independent findings from 207 passages. All 1,265 mechanical removal tests, 3,405 retrieval queries and 38,100 endpoint checks passed. Freya remains reference-only. Verified all 18 bundle checks and four mixed replay hashes.

- [Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0166-r02-r01.yaml) `sha256:bcd672d500e6141175f03dbeb09b88ee556776fc2b1d039db8aa68a2c4d1f19c`
- [Approved](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0166-r02-r01.yaml) `sha256:2ca13013adb038b71f774d6d49b86f3a3750f04bf8bb3956dfd1d89ba901963e`
- [Approved edges](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0166-r02-r01.edges.csv) `sha256:c7ae385e7698fef4a4b62f97e83520757d5beaafcd441210606a4f1c63d7ed04`

Integrator verifies INT-20261226-013 and the exact approval before cumulative replay, paired rehearsals, failure injection and rollback proof.

### Entry 308 — 2026-12-26 — Integrator releases residual monster dependencies

[INT-20261226-014](rulesets/shadowdark/manifests/INT-20261226-014.json) `sha256:0e0ab06720ab8e2eb1f2d0d13d14e6c3369080083979dbb52b44efbe6e61f004` consumes DEC-2026-0166 and DEC-2026-0167. Preserved 3,820 assertions and appended 1,266. Activated 150 identities and registered three named possessions. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-014.validation.json) records 8552 findings, 1265 removal cases, 3,405 unrestricted queries and 38,100 endpoint checks. All 5,086 citations resolve uniquely. Post-release suites passed (tooling 273 run, 50 skipped, Reviewer 102 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. All 2,151 earlier queue removal tests passed on the new snapshot. The nested Drow path links the individual creature, preserving the family introduction.

### Entry 309 — 2026-12-26 — Analyst inventories remaining Core passages

On rotation/shadowdark-core-residual-rules from 30da66f5749f0e51bc310ce805ad8c9bbebea702 verified INT-20261226-014, four signed releases and 135 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T11.54.23.791Z.yaml) `sha256:521489441fa5e4e2bc2e30e1b9e8e3e5f48fd38820557e13e363f263787568ca`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T11.54.23.791Z/scope.txt) `sha256:97cfab8be056b26d0554f3454d1781118d31f82491be976c7c86dcddbb6ebab6` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T11.54.23.791Z/analyst.json) `sha256:e02cac3a5c86da19abab07c5e3eba8ff54f8ae90c2287709042157892cc532e9` cover 1180 nonblank lines, 1242 findings and 0 linked assertions. Review explicit triggers, conditional benefits and shared table procedures separately from narrative, publication metadata, examples and stat fields. Preserve the queue and progress record.

### Entry 310 — 2026-12-26 — Architect rules on residual Core dependencies

[DEC-2026-0168](rulesets/shadowdark/escalations/decisions/DEC-2026-0168.yaml) `sha256:1dc4c721596eeac2d6804dd19dfec1f45d182e341b8fce644bedb1db7d9fc73d` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T11.54.23.791Z.yaml). Authorize 82 additions with 21 activations and 16 registrations. Preserve 59 prior support rows. Separate the Drow family dark sight rule from the nested creature by its exact heading path. Return to Analyst for Builder relay.

### Entry 311 — 2026-12-26 — Builder stages remaining Core dependencies

Preserved INT-20261226-014 and both queue files. Staged 54 ordinary and 28 pending additions, 21 activations and 16 registrations. Verified 5,168 citations, 1,075 nodes, 1,111 registry rows, 269 rebound evidence records, 1,995 unrestricted queries and 4,230 endpoint checks. Bounded replay reproduced four hashes. Verified all 15 distinct book combinations. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Five focused tests passed, including Drow family evidence and fail-closed tests.

- [GUP-MIG-DEC-2026-0168-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0168-r01.yaml) `sha256:ecf3a957f4f1a97e431bc0ff0ef68b6c0d13e6d78a20a4b54175333e676f6f42`
- [GUP-MIG-DEC-2026-0168-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0168-r01.edges.csv) `sha256:c735af8f72956f1a269fb91ee0d1763e2b7938f9eca13af6162b548b1ecefd4a`
- [GUP-MIG-DEC-2026-0168-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0168-r01.validation.json) `sha256:7db6768f6d3bfdd2708b033f3208128e788e78722dd978d36aa2142291e9bc0f`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0168/r01/projection.json) `sha256:12227685de39f87e7935f802f8c025bad95d4d3abf55823115161a5213559c22`

Independent Graph Review requires the sealed source inventory and verification of both registrations and activations.

### Entry 312 — 2026-12-26 — Graph Reviewer returns Core residual migration

[REV-GUP-MIG-DEC-2026-0168-r01-r01](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0168-r01-r01.yaml) `sha256:dc76880dd8692979fc6c6c6dd30b174c7ac1be1e66403cbe94092bdc2940dd4e` requires revision. Of 82 rows, 80 pass individually. Remove the Thief discovery improvement in row 37 and correct the extinction citation in row 45 to SD p. 119. Distinguish level-based table selection on SD p. 269 from treasure quality.

Compared all 3,382 findings across 135 passages. The projected mechanical check blocks at cr0205. [External evidence index](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0168-r01-r01.evidence/external.json) enumerates 64 findings using 59 prior assertions without selected local support. Replay and 4,230 endpoint checks passed. Builder receives the Review for correction through Analyst and successor authority. No Approved bundle.

### Entry 313 — 2026-12-26 — Analyst escalates Core review and optionality

Builder returned the [Core Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0168-r01-r01.yaml) from 43de7e7 to Analyst. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T12.18.08.210Z.yaml) `sha256:a5dd81466f9e174e36c5b4c9a79c1c7860ecd31b47994e456688d0ddf27f82f8` requests correction of the trap example, light page, treasure table dependency and external references. The four Gauntlet additions also require optional status per both passage metadata and rows 286, 1064 and 1065. No live changes.

### Entry 314 — 2026-12-26 — Architect rules on Core corroboration and procedure corrections

[DEC-2026-0169](rulesets/shadowdark/escalations/decisions/DEC-2026-0169.yaml) `sha256:dca89799407af6c14fa1aa68e150c8a7c600d6951cda740a1af5ab46ea5be0f6` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T12.18.08.210Z.yaml). The corrected 82 rows require 56 additional local witnesses. Separate illustrative context from operative support. Retain historical evidence and the exact sealed source scope. Return to Analyst for Builder relay.

### Entry 315 — 2026-12-26 — Builder revises remaining Core dependencies

Consumed the r01 Review under DEC-2026-0168 and DEC-2026-0169. Corrected trap discovery, table band selection, outcome page and Gauntlet optionality. Preserved INT-20261226-014 and both queue files. Staged 54 ordinary and 28 pending additions, 21 activations and 16 registrations. Verified 5,168 citations, 1,075 nodes, 1,111 registry rows, 269 rebound evidence records and 56 local supports, 1,980 unrestricted queries and 4,230 endpoint checks. Bounded replay reproduced four hashes. Verified all 15 distinct book combinations. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Seven focused tests passed, including Drow family evidence and fail-closed tests.

- [GUP-MIG-DEC-2026-0168-r02.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0168-r02.yaml) `sha256:d982d5ce750fa0c6dee05c4a553fe96c6cdbd26d2d3ee48ffb7b56805a01fb7b`
- [GUP-MIG-DEC-2026-0168-r02.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0168-r02.edges.csv) `sha256:e5a3e44ba864a10e944da82bcff58e3d34bd9bc0810fee55a6e9d9a92a9ee4ef`
- [GUP-MIG-DEC-2026-0168-r02.validation.json](build/reports/GUP-MIG-DEC-2026-0168-r02.validation.json) `sha256:fa230b8c387d15a90a9d41cca9f52b2d1585a40e1a79fcf7c0131d7c8d187e88`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0168/r02/projection.json) `sha256:f15bfe397ba3007358217666709c527b2dc93940ee30c28f50e4df0063a2af12`

Independent Graph Review requires the sealed source inventory and verification of both registrations and activations.

### Entry 316 — 2026-12-26 — Graph Reviewer approves corrected Core migration

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0168-r02-r01.yaml) `sha256:f3e598d00e8ba77740bd7fc93255ef3dc17a6397b18d64726e76d6ba8ef1a81d` verifies DEC-2026-0168 and DEC-2026-0169. The successor resolves the specific search, level-based table selection and page attribution defects. All four Gauntlet rows are optional. Confirmed 82 additions, 16 registrations and 21 activations.

Reconciled 3,382 findings across 135 passages including 14 with no automated matches. Passed 139 removal cases, 59 external checks and 4,230 endpoint checks in 15 book combinations. Verified 56 secondary supports and retained five contextual findings as mentions. The isolated bundle passed all 18 checks and reproduced four graph hashes.

Integrator receives the [Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0168-r02-r01.yaml) `sha256:68f83d2800024b567399cd285d5cb1f99b7907f1440010dcb27dcc33407a57d8` against INT-20261226-014. Require ordered registration and activation checks, two identical rehearsals, failure and rollback proof and live verification.

### Entry 317 — 2026-12-26 — Integrator holds Core release on the rotation branch

[INT-20261226-015](rulesets/shadowdark/manifests/INT-20261226-015.json) passed its atomic transaction, rollback injection, paired rehearsals, 13 live and backup checks, coverage and importer preflight. General tooling ran 285 tests with 50 skips, one failure and one error. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T12.45.57.867Z.yaml) `sha256:e7980390939d5d9f747ec7e56741fe868b5074d6f0e30dc6843410f5eb0c997f` records two consumers assuming only spell evidence. Keep main unchanged pending independent implementation review and validation.

### Entry 318 — 2026-12-26 — Architect rules on Core evidence verification compatibility

[DEC-2026-0170](rulesets/shadowdark/escalations/decisions/DEC-2026-0170.yaml) `sha256:baf18f075836dbd6d476136cfa8ca586933df83b777053bc9629ebc2bb3cb216` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T12.45.57.867Z.yaml). Verify both historical spell records and the new 56 source witnesses. Leave all approved inputs and release outputs unchanged. Return to Integrator for implementation and independent review.

### Entry 319 — 2026-12-26 — Integrator verifies both evidence sets

[Implementation](rulesets/shadowdark/decision-implementations/IMP-DEC-2026-0170-r01.yaml) `sha256:9f60b38ea581e5f054cf5e9646be5f271e09f1131672c5db0378593b528b2d6f` retains historical checks for 269 spell records including four duration records. Verified 56 extra supports independently, including corruption cases, and passed the complete evidence set to traversal. Reversed source passages reproduce the published evidence. All post-release suites passed. Await independent implementation review before merge.

### Entry 320 — 2026-12-26 — Reviewer verifies Core and spell evidence compatibility

[Independent implementation review](rulesets/shadowdark/decision-implementation-reviews/REV-IMP-DEC-2026-0170-r01-r01.yaml) `sha256:19d4f0eae61dca325000d5045173bb19205606e6695bba6acf1aa463a15d6502` verifies both DEC-2026-0170 acceptance tests. Confirmed 269 historical spell records including four Focus witnesses, 56 ordered Core supports and rejection of eight corrupted inputs. All three post-release suites passed. Rechecked 13 live hashes, 13 backups, 3,416 earlier removal cases and zero graph findings. The implementation review is terminal. Integrator resumes release checks under step 3.

### Entry 321 — 2026-12-26 — Integrator releases remaining Core dependencies

[INT-20261226-015](rulesets/shadowdark/manifests/INT-20261226-015.json) `sha256:bada97ec788e09b481cf986dc3985460fe42f021ce349c4eb34451cd58649cb8` consumes DEC-2026-0168 and DEC-2026-0169. Verified 56 new secondary supports alongside the original 269 payloads. Preserved 5,086 assertions and appended 82. Activated 21 identities and registered 16 new nodes. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-015.validation.json) records 3382 findings, 139 removal cases, 1,980 unrestricted queries and 4,230 endpoint checks. All 5,168 citations resolve uniquely. After independent DEC-2026-0170 implementation review, post-release suites passed (tooling 286 run, 50 skipped, Reviewer 103 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. All 3,416 earlier queue removal tests passed on the new snapshot. The Drow family sight citation resolves separately from the nested stat block.

### Entry 322 — 2026-12-26 — Analyst inventories remaining Cursed Scroll passages

On rotation/shadowdark-supplement-residual-rules from 7d0bbf729e1b48c32990ea6ce4edeff6c33b341b verified INT-20261226-015, four signed releases and 235 MCP passages. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T13.04.05.040Z.yaml) `sha256:da483c369f01fa03e992b77df4a1511ddccde54c6165de6318aed511b7eeea0d`, [scope](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T13.04.05.040Z/scope.txt) `sha256:7fb54034a4d2a8f70fe5e5c3817e14aa0c9dcddf1d74dae9fb1348563de26fc9` and [inventory](books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T13.04.05.040Z/analyst.json) `sha256:8a68e9c099021e0b80274990434eeddf8f05ecb93e1d6d117869c2fb642e14e1` cover 1155 nonblank lines, 1559 findings and 0 linked assertions. Include the location-specific orb durations, catfish encounter odds, ritual and boat rules. No live changes.

### Entry 323 — 2026-12-26 — Architect rules on remaining Cursed Scroll dependencies

[DEC-2026-0171](rulesets/shadowdark/escalations/decisions/DEC-2026-0171.yaml) `sha256:3db498d3806c5ca2676f516aeceadf55baf799318e053615fbcc51df1866a580` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T13.04.05.040Z.yaml). Keep localized exceptions distinct. Project 610 additions, 109 registrations, five activations, 5,778 exact citations and unchanged evidence payloads. Return to Analyst for Builder relay.

### Entry 324 — 2026-12-26 — Builder stages remaining supplement dependencies

Preserved INT-20261226-015 and both queue files. Staged 72 ordinary and 538 pending additions, 5 activations and 109 registrations. Verified 5,778 citations, 1,189 nodes, 1,220 registry rows, 325 rebound evidence records, 3,570 unrestricted queries and 18,300 endpoint checks. Bounded replay reproduced four hashes. Verified all 15 distinct book combinations. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Four focused tests passed, including tampered identities and incomplete activations.

- [GUP-MIG-DEC-2026-0171-r01.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0171-r01.yaml) `sha256:0af8dff5551636b74aa73864ae38f75f639ac9e7a6632d4234b2e7d1792afe42`
- [GUP-MIG-DEC-2026-0171-r01.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0171-r01.edges.csv) `sha256:d862d37af8d7736a0971f594a1b6dfb97e30d1efcf72b817ba79395b3e4a91d9`
- [GUP-MIG-DEC-2026-0171-r01.validation.json](build/reports/GUP-MIG-DEC-2026-0171-r01.validation.json) `sha256:87d8261e555904f881f79befe2c37a61a361b28c9c50de48907a41639e5a5dc0`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0171/r01/projection.json) `sha256:60790218a3f122994d3e5791414f25eaa331cc487dd9096752b1fba8e50261ea`

Independent Graph Review requires the sealed source inventory and verification of both registrations and activations.

### Entry 325 — 2026-12-26 — Analyst receives returned Graph Review through Builder

[Revision required](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0171-r01-r01.yaml) `sha256:8bd14009fd58f4888eee4bf266e5d064232066e0dd8da187a800d86201393c67` at 44913728ba89efd8291aff37ec70bc8c8874f31c. The independent Reader recorded 1,834 findings. Review found eleven row corrections and nineteen unresolved findings. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T13.27.51.772Z.yaml) `sha256:f51c4d09398a56d58719499e8c5bf239fba210ee1fee116de38835a14d8ecdc5` requests revised authority for the existing 235 passages and additional evidence at repeated loci. No live changes.

### Entry 326 — 2026-12-26 — Architect rules on supplement corrections

[DEC-2026-0172](rulesets/shadowdark/escalations/decisions/DEC-2026-0172.yaml) `sha256:697959418af90c6c34cce1086a5d5c95aac47d6177b22957710484a6a745e405` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T13.27.51.772Z.yaml). Apply all eleven exact revisions, append fourteen dependencies and fourteen local witnesses. Reconcile the unchanged sealed inventories against the corrected snapshot. Return to Analyst for Builder relay.

### Entry 327 — 2026-12-26 — Builder escalates taxonomy mismatch

Isolated graph export rejected abil_spellcasting under Shadowdark 1.3. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T13.31.51.755Z.yaml) `sha256:944c0159faec8e7ee3b98eb4791c5e61dc4977225ef2150a5520382bb1e8560d` requests the named Spellcasting procedure for eligibility. No r02 package published. Builder edits remain in progress.

### Entry 328 — 2026-12-26 — Architect rules on Spellcasting eligibility

[DEC-2026-0173](rulesets/shadowdark/escalations/decisions/DEC-2026-0173.yaml) `sha256:8b12ca1ccdae4613cd6350318ac93d9087bfed252d13306e70f4fb9ec4ab41e5` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T13.31.51.755Z.yaml). Export taxonomy and invariants checked. Only the proposed row 611 and associated registration, references and checksums change. Return to Builder.

### Entry 329 — 2026-12-26 — Builder revises supplement dependencies after Graph Review

Preserved INT-20261226-015 and both queue files. Staged 72 ordinary and 552 pending additions, 5 activations and 111 registrations. Verified 5,792 citations, 1,191 nodes, 1,222 registry rows, 325 rebound evidence records plus 14 local witnesses, 3,675 unrestricted queries and 18,720 endpoint checks. Bounded replay reproduced four hashes. Verified all 15 distinct book combinations. Three seeds matched publication. Builder suite 972 run, 39 skipped, no failures. Five focused tests passed, including tampered identities and incomplete activations.

- [GUP-MIG-DEC-2026-0171-r02.yaml](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0171-r02.yaml) `sha256:292df0253e593c9b7a8be3df72dbd69499e3afe8691e5a111219ea1ddd3051c6`
- [GUP-MIG-DEC-2026-0171-r02.edges.csv](books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0171-r02.edges.csv) `sha256:4e89ea0febf8006f3c27bb450bc9ad69bbc6ce40bca207f157fed30abed7412a`
- [GUP-MIG-DEC-2026-0171-r02.validation.json](build/reports/GUP-MIG-DEC-2026-0171-r02.validation.json) `sha256:7d6f86e713d8f5383948847fd3cd727ad424d9fd8030966a3968d734cab5170a`
- [projection.json](books/shadowdark/sd/artifacts/evidence/DEC-2026-0171/r02/projection.json) `sha256:98a56412c1522afa1dfed83d8695c19eff4ac23db5f4ea3b619e9fcf55348970`

Independent Graph Review requires the sealed source inventory and verification of both registrations and activations.

### Entry 330 — 2026-12-26 — Reviewer approves corrected supplement dependencies

[Review](books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0171-r02-r01.yaml) `sha256:a34f11b174e4180c30a11f1d2d448bf910a43c0cf37cd6e238b4f5dd59cf3d17` resolves all 11 corrections and 19 coverage findings. Verified 624 additions, 111 registrations, five activations and 14 secondary witnesses under DEC-2026-0171 through DEC-2026-0173. Reconciled 3,393 findings across 235 passages including 12 with no automated hits. The audit passed 634 removal tests. Independent replay verified all 638 distinct cases, including four additional facets of the combined slope and barricade findings. All 15 scopes passed 3,675 queries and 18,720 endpoint checks. Confirmed historical and proposed evidence and rejected nine malformed states.

Integrator receives the [Approved bundle](books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0171-r02-r01.yaml) `sha256:3c5731ee7e1bb5ee3173c474ee944018af7ba2b4b8be0c55c93a154199f9fd60` for guarded rehearsal, rollback proof and atomic release against INT-20261226-015.

### Entry 331 — 2026-12-26 — Integrator holds INT-20261226-016 on rotation for regression repair

Admission, injected rollback and two identical rehearsals passed. Applied the transaction on the branch and verified 13 outputs and backups. The staged check for first level now includes the exact new graduation edge only on complete adoption. All 3,555 earlier removal cases passed. The broad suite found one incomplete CS2 fixture and three sea wind count failures. [Escalation](rulesets/shadowdark/escalations/pending/ESC-2026-12-26T14.12.43.584Z.yaml) `sha256:78e4e51f90a7609636fb54fd55849500670567f5fa51d3451fabfe49b3469fb8` requests test-only compatibility repair. Main remains at 7d0bbf7.

### Entry 332 — 2026-12-26 — Architect rules on test fixture and wind path compatibility

[DEC-2026-0174](rulesets/shadowdark/escalations/decisions/DEC-2026-0174.yaml) `sha256:7e80dc8493fe5524fe0bc31ba8ce685a4707964c48d657b8a6046bdce8b74d8e` resolves [the escalation](rulesets/shadowdark/escalations/decided/ESC-2026-12-26T14.12.43.584Z.yaml). Only the regression module changes. Retain signed release outputs and historical input hash. Return to Integrator for implementation and independent review.

### Entry 333 — 2026-12-26 — Integrator verifies supplement compatibility

[Implementation](rulesets/shadowdark/decision-implementations/IMP-DEC-2026-0174-r01.yaml) `sha256:a8844afae88b8d3c6216e978f85544064ad1101cc7953b18b9911d1168d16146` repairs the CS2 fixture and checks the eighth sea wind path. All suites passed and all 13 live and backup files match. The release is held for independent implementation review.

### Entry 334 — 2026-12-26 — Reviewer verifies wind paths and supplement evidence

[Independent implementation review](rulesets/shadowdark/decision-implementation-reviews/REV-IMP-DEC-2026-0174-r01-r01.yaml) `sha256:141bc1c4ca30cb8e035c51c8b02d4b7b1f34d27e8a8bf667509eb879be96b777` verifies both DEC-2026-0174 acceptance tests. Confirmed 339 evidence records and the eighth sea wind path. Verified 15 book combinations and rejected missing, substituted and mixed-book evidence. All three post-release suites passed. Rechecked 13 live hashes, 13 backups, 3,555 earlier removal cases and zero graph findings. The implementation review is terminal. Integrator resumes release checks under step 3.

### Entry 335 — 2026-12-26 — Integrator releases remaining Cursed Scroll dependencies

[INT-20261226-016](rulesets/shadowdark/manifests/INT-20261226-016.json) `sha256:119b5dcd978d6725f945b622969bb2fcf4779c9ab9b8a8c3db48849d89e8e32b` consumes DEC-2026-0171 through DEC-2026-0173. Preserved the prior 325 evidence payloads and all 5,168 assertions. Appended fourteen local witnesses and 624 assertions, activated 5 identities and registered 111 new nodes. Verified approval, reproduced the four Builder outputs, proved rollback, ran two identical rehearsals and applied one atomic transaction. Rechecked all 13 live and 13 backup files. The [validation report](rulesets/shadowdark/reports/INT-20261226-016.validation.json) records 3393 findings, 634 removal cases, 3,675 unrestricted queries and 18,720 endpoint checks. All 5,792 citations resolve uniquely. After independent DEC-2026-0174 test compatibility review, post-release suites passed (tooling 296 run, 50 skipped, Reviewer 104 run, 23 skipped, local RAG 17 run, 0 skipped). Integrator queue cleared. Repository scan retains the 37 historical lineage errors. All 3,555 earlier queue removal tests passed on the new snapshot.

### Entry 336 — 2026-12-26 — Integrator verifies cumulative coverage and local LadybugDB

[Cumulative audit](reports/shadowdark_cumulative_INT-20261226-016.json) `sha256:624e3698edc03646bfc94c86191cefe668ec8b9bd28794c2f6071b72b14bbbc7` covers 154 flagged, 468 cue-only and 540 unflagged passages. All 34 remaining lexical matches have recorded dispositions. The 20 ledger entries include 695 distinct passage IDs. Earlier bounded reviews and automatic screening do not certify exhaustive semantic coverage. Replayed 4,189 removal cases and 6 further direct cases from independent evidence, including the four additional supplement cases. All 17,865 queries across the fifteen book combinations matched the expected 96,112 results. No citation failures.

Built and verified the local release-specific LadybugDB using `cd local-rag && .venv/bin/python build_database.py verify --integration INT-20261226-016` after the corresponding build command. The database includes 1,162 passages, 5,792 primary citations and 339 evidence records. Verified live queries for Luck Token, Wand of Moonbeam, Mine Junction, Wand of Wisdom and Jelly Orb. Left the previous default database untouched.

### Entry 337 — 2026-12-26 — Architect records the graph generation boundary

Saved the [three-tier graph generation design reference](reports/GRAPH_GENERATION_DESIGN_REFERENCE.md) for future planning. It separates publication authority, access, and optionality and records which responsibilities belong in the SaaS repository. No graph, schema, or workflow change.

## 4. Open Questions & Next Steps

1. **Shadowdark** dependency queue closed for the four approved sources. The coverage report distinguishes screening from independent review. SHADOWDOME and WRPG remain outside this release pending source review.
2. **Source differences** remain visible without inferred precedence. Check CS1 pp. 51 and 61 for the river odds, CS2 pp. 28–29 for scrag rarity and CS3 pp. 39 and 58 for jelly orb duration. Preserve the distinct Core potion entries on pp. 273, 275, 277 and 310.
3. **Next major ruleset priority (after Shadowdark follow-ups):** **D&D 5e (`dnd5e`)**; wait for complete Rules Cyclopedia XML before resuming RC conversion.

### Entry 338 — 2026-12-28 — Ingestor submits Rules Cyclopedia XML r02

Generated the [r02 conversion report](books/basicdnd/rc/jsonl/candidates/rc-steward-intake/r02/conversion.json) for basicdnd / rc / rc-steward-intake from the corrected RC.xml and matching bookset.xsd. Preserved the partial Markdown r01 and its changes_requested review. The registered source snapshot matches the supplied root XML. [Bookset instructions](tooling/common/ingestion/README.md#bookset-xml-and-client-metadata) describe the client metadata join.

The candidate contains 2,214 passages and 2,214 metadata records. All 795 correction uses resolve to 510 definitions across 514 passages. Coverage includes all supplied text. Eighteen empty map elements and the blank hex grid have no readable text. Chapter 5 and Druid-exclusive spells inherit optionality. Full candidate replay passed. No graph or MCP release was made.

Next owner is an independent Validator. Check the report against sha256:feed50ef51aaef0807a39bb4a30055aa22f08a043054a908b8cf31a37983ccbb, review the eight earlier findings, XML fidelity, optionality, joins, print metadata and coverage, and record a disposition before downstream use.

### Entry 339 — 2026-12-28 — RC XML r04 approved and retrieval tested

Independent Validator requested changes to r02 for alignment and table ownership, optionality, captions, list structure and record-sheet boundaries. r03 corrected these except for lists inside table cells. r04 preserved all seven such lists including nested items. [Approval](books/basicdnd/rc/jsonl/validations/rc-steward-intake/r04.json) sha256:70f3e7f43fadd4239fc9643490e948eb283934e826d494b186c58d52a70e2598 covers [r04](books/basicdnd/rc/jsonl/candidates/rc-steward-intake/r04/conversion.json) sha256:f5a82b53bd62b0d64674e174086718d008c75880f31f0fac0b1a690e455c10c1. Earlier submissions and reviews remain intact.

Imported only the approved release into local-rag/databases/basicdnd-rc-r04.lbug and verified complete readback. All 23 cases matched across five retrieval modes. See [comparison and limitations](reports/RC_RETRIEVAL_BENCHMARK_r04.md). Passed 46 ingestion and passage tests, 17 existing local retrieval tests and three RC database tests. No MCP publication, graph packet or canonical graph change. The approved r04 release is available for the next Analyst handoff.

### Entry 340 — 2026-12-28 — BECMI source MCP

Registered [becmi_source](local-rag/README.md#becmi-source-mcp) alongside shadowdark_source in local Codex. The read-only stdio server verifies approved RC r04 against the LadybugDB source database and exposes search, corrected passage windows, context, release status and separate client metadata. Snapshot ce65ef2d865ed3990f8d0a61083195ab8e6a3f9af2e23950fc2a68c9edcd9a27 covers 2,217 passages including 299 optional passages. All 22 local-rag tests passed including a live stdio client exercising all five tools. Existing source links are preserved, including the absent explicit parent of magical Wish. No graph packet started.

### Entry 341 — 2026-12-28 — Portable source retrieval and workstation handoff

Added [bootstrap-mcp](bootstrap-mcp) and [workstation instructions](RESUME.md).
Tested a clean archive of 9d85410 plus the bootstrap in a directory containing
a space with fresh environments and a separate temporary Codex profile. Both
live stdio tests passed. A second run offline verified the database and left its
digest and the profile configuration digest unchanged. All 46 ingestion and
22 local retrieval tests passed there. No graph or release changes. The next
RC task when authorized is Analyst reconciliation against prior integrations
before selecting one JSONL packet.
