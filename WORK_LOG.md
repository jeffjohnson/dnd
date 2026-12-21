# Work Log — JSONL-First Ingestion & Graph Retrieval

**Started:** 2026-12-12 | **Repo HEAD:** `296e494` (`main`) | **ADR:** [ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md) (`Accepted`)

## Summary
- **Goal:** Enable natural-language rules Q&A combining the mechanical relationship graph with verbatim book text (e.g., *"how does weapon specialization work in Shadowdark?"* → `abil_weapon_mastery` + `SD p. 18`).
- **Strategy shift:** Build **JSONL text passages first** (don't wait for all rulesets/graphs to finish). Link existing Shadowdark edges to passages; use JSONL as cleaner input for future books (`RC`, `5e`, `shadowdome`, `WRPG`).
- **Accepted architecture ([ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md)):** Deterministic pre-split + fail-closed validation; AI only for ambiguous boundary IDs; **800-token** soft combine ceiling; **no cross-section token overlap** (`parent`/`prev`/`next` IDs); required `page_start`/`page_end` (inherited from `prev_passage_id` when unmarked); required `is_optional` boolean; page-free `context_header` & `passage_id`; outputs under `books/<ruleset>/<book>/jsonl/`; converters under `tooling/common/<ruleset>/jsonl/`.
- **Done so far:** Accepted [ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md), published the cross-ruleset standard, generated & full-replay-validated Passage JSONL for **Shadowdark (`SD` + `CS1`–`CS3`: 1,162 passages)** AND **Basic D&D Rules Cyclopedia (`RC`, 21 completed packets pp. 2–61: 352 passages, SHA-256 `f68a5ea7…`)**. Shadowdark migration `DEC-2026-0111` was approved and integrated on 2026-12-16 under [INT-20261216-001](rulesets/shadowdark/manifests/INT-20261216-001.json). Entry 029 verifies the committed result.
- **Shadowdark** — Graph 1.3 includes the [Focus correction](rulesets/shadowdark/manifests/INT-20261220-002.json) independently verified by AGY in Entry 046 and the [Luck Token integration](rulesets/shadowdark/manifests/INT-20261220-003.json) (1,825 assertions, 744 nodes, 1,045 registry rows; Entry 047). [DEC-2026-0116](rulesets/shadowdark/escalations/decisions/DEC-2026-0116.yaml) authorizes Builder to propose the supplement Focus migration (Entry 049). Rules Cyclopedia r02 awaits complete XML (Entry 031).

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

## 4. Open Questions & Next Steps

1. Builder should recheck all [DEC-2026-0116](rulesets/shadowdark/escalations/decisions/DEC-2026-0116.yaml) pins against `INT-20261220-003` and prepare one CSV-backed `GUP-MIG-DEC-2026-0116-r01` with projected coverage and evidence for independent review.
2. Separate Core (`SD`) non-spell Focus follow-up (`item_robe_of_the_druid` + 6 Core monster Focus abilities) remains deferred after supplement Focus completes.
3. A follow-up benchmark could measure end-to-end response time and token use with unseen questions and automatic routing.
4. Wait for the complete Rules Cyclopedia XML before resuming that conversion.
