# Work Log — JSONL-First Ingestion & Graph Retrieval

**Started:** 2026-12-12 | **Repo HEAD:** `296e494` (`main`) | **ADR:** [ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md) (`Accepted`)

## Summary
- **Goal:** Enable natural-language rules Q&A combining the mechanical relationship graph with verbatim book text (e.g., *"how does weapon specialization work in Shadowdark?"* → `abil_weapon_mastery` + `SD p. 18`).
- **Strategy shift:** Build **JSONL text passages first** (don't wait for all rulesets/graphs to finish). Link existing Shadowdark edges to passages; use JSONL as cleaner input for future books (`RC`, `5e`, `shadowdome`, `WRPG`).
- **Accepted architecture ([ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md)):** Deterministic pre-split + fail-closed validation; AI only for ambiguous boundary IDs; **800-token** soft combine ceiling; **no cross-section token overlap** (`parent`/`prev`/`next` IDs); required `page_start`/`page_end` (inherited from `prev_passage_id` when unmarked); required `is_optional` boolean; page-free `context_header` & `passage_id`; outputs under `books/<ruleset>/<book>/jsonl/`; converters under `tooling/common/<ruleset>/jsonl/`.
- **Done so far:** Accepted [ADR-0001](adr/ADR-0001-jsonl-first-passage-ingestion.md), published the cross-ruleset standard, generated & full-replay-validated Passage JSONL for **Shadowdark (`SD` + `CS1`–`CS3`: 1,162 passages)** AND **Basic D&D Rules Cyclopedia (`RC`, 21 completed packets pp. 2–61: 352 passages, SHA-256 `f68a5ea7…`)**, completed `DEC-2026-0111` (Codex Architect) + `GUP-MIG-DEC-2026-0111-r01` (Codex Builder), and **completed independent Reviewer approval & bundle packaging** (`REV-GUP-MIG-DEC-2026-0111-r01-r01` + `APPROVED-GUP-MIG-DEC-2026-0111-r01-r01`; 20/20 Integrator preconditions passing, queued as `INTEGRATOR-APPROVED`).
- **Next up:** Switch to Integrator, fix Shadowdark's 7-column `nodes_master.csv` writer parity in `canonical.py`/`integrate.py`, rehearse twice in isolation + test rollback, and apply `APPROVED-GUP-MIG-DEC-2026-0111-r01-r01` with atomic rebuild of `assertion_evidence.jsonl` and Core links.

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

## 4. Open Questions & Next Steps (For Next Turn or Codex Handoff)

1. **Build local Shadowdark Core Graph + Passage retrieval prototype** (SQLite + FTS5/hybrid lookup) and test natural-language queries (e.g., *"how does weapon specialization work in Shadowdark?"*).
2. **Shadowdark graph prerequisites / upstream fixes:**
   - Execute Nov 9 `kind: abil` taxonomy audit (`audit.11.09.2026/2026-11-09-shadowdark-node-taxonomy-audit.md`).
   - Route the **223** flagged `SD` citation defects (including the 5 p. 70 spell metadata conflicts, `item_round_shield` mis-tagged `SD`, and missing `Control Water` spell entry in packet 021) through normal Integrator/steward governance if desired.
   - Reconcile `source_authority` for `CS1`–`CS3` in `rulesets/shadowdark/registries/books.yaml` and unify `assertion_key()` across Builder and Integrator into `tooling/common/`.
3. **Extend JSONL converter & linker** to `CS1`–`CS3`, `basicdnd/rc`, and `dnd5e` when ready.
