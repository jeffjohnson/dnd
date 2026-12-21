# Proposed Change Plan — Shadowdark Follow-Up Cleanup (For Codex Review & Implementation)

**Author:** AGY | **Date:** 2026-12-19 | **Scope:** `shadowdark` (`SD`, `CS1`, `CS2`, `CS3`)
**Status:** Proposed — read-only audit & change specification; **no canonical, registry, source, or tooling files modified**
**Baseline verified:** `rulesets/shadowdark/canonical/` (`INT-20261216-001`, 737 canonical nodes, 1,040 registered nodes, 1,809 edges: 1,397 `SD`, 142 `CS1`, 149 `CS2`, 121 `CS3`), `books/shadowdark/{sd,cs1,cs2,cs3}/jsonl/passages.jsonl`, `books/shadowdark/sd/jsonl/edge_link_report.json`

---

## Executive Summary

This proposal bundles all four remaining Shadowdark cleanup items from `WORK_LOG.md` into an ordered, governed implementation plan for Codex to review (as Architect/Steward/Builder) and execute:

| Workstream | What Changes | Governance Path | Key Verified Finding |
|---|---|---|---|
| **WS-1: SD Source Errata & 222 Citation Repairs** | Fix 2 OCR/steward errors in `SD` Markdown (`p. 57` & `p. 70`), regenerate `SD` JSONL, and repair 222 `SD` edge citations (`211` placeholders, `6` off-by-one pages, `5` `SPELLS` section labels) | Source steward correction (with Architect Decision) -> re-export `SD` JSONL -> Builder GUP -> Reviewer -> Integrator | **All 3 unresolved edges (`Control Water`)** stem from a typo heading `### CONTROL WEATHER` on `SD p. 57` (text describes shaping water). **All 5 source conflicts (`Sending`, `Shapechange`, `Shield of Faith`)** stem from cyclically rotated statblock headers on `SD p. 70` — the canonical graph is already right! |
| **WS-2: `kind: abil` Semantic Taxonomy Migration** | Reclassify all **38** `kind: abil` nodes (`6` stats, `1` derived stat, `6` ancestry traits, `24` class features, `1` monster trait) while preserving existing IDs (`abil_*`) + update generator/schema/tests (`TAX-01`–`TAX-09`) | Architect Decision (schema v1.3 / ontology contract) -> Builder GUP + tooling/test updates -> Reviewer -> Integrator | Exact 38-node parity between `canonical/nodes_master.csv` and `registries/nodes.csv` (`0` isolated `abil` nodes). |
| **WS-3: `CS1`–`CS3` Registry Authority Reconciliation** | Update `rulesets/shadowdark/registries/books.yaml` (and review `sources.yaml` intake status) for `cs1`, `cs2`, `cs3` from `pending_source_review` to their governed supplement/optional authority | Architect Decision (per `DEC-2026-0083` scope policy) -> registry update | `CS1`–`CS3` already have full steward packets, 429 validated JSONL passages (`is_optional: true`), and 412 canonical optional edges. |
| **WS-4: Generalize `link_edges.py` & Link `CS1`–`CS3`** | Extend `tooling/common/shadowdark/jsonl/link_edges.py` to accept `--book sd|cs1|cs2|cs3` (or `--all`) and emit `edge_passage_links.jsonl` + `edge_link_report.json` for `CS1`–`CS3` | Tooling PR + read-only regeneration (never touches `canonical/`) | Dry-run matched **412 / 412 (100.0%, 0 unresolved)** `CS1`–`CS3` edges (`CS1`: 140 unique + 2 shared; `CS2`: 149 unique; `CS3`: 119 unique + 2 shared). |

---

## Recommended Execution Order

1. **WS-3 (Registry Authority)** + **WS-4 (Generalize & Run `link_edges.py` on `CS1`–`CS3`)** — fastest, lowest-risk; immediately achieves 100% edge-to-passage linkage visibility across all four Shadowdark books (`SD` + `CS1`–`CS3`) and confirms whether `CS1`–`CS3` have any citation defects before opening a canonical migration GUP.
2. **WS-1 (SD Source Errata + 222 Citation Repairs)** — fix the two verified OCR transcription bugs in `SD` Markdown first, regenerate `SD` JSONL, then issue one clean citation-repair GUP (or combine with WS-2 if Architect prefers a single canonical migration).
3. **WS-2 (`kind: abil` Taxonomy Migration)** — Architect Decision defines the cross-ruleset `stat` / `derived_stat` / `feature` / `rule` ontology & `subtype` column/field, then Builder updates extraction/validation/tests and migrates all 38 nodes without renaming IDs.
4. **Re-run `link_edges.py --all`** — confirm `SD` reaches `1,397 / 1,397` linked (`0` unresolved, `0` citation defects, `0` source conflicts) and `CS1`–`CS3` remain `412 / 412` linked.

---

## Workstream 1 — Shadowdark Core (`SD`) Source Errata & 222 Citation Repairs

### 1A. Root-Cause Findings in `SD` Source Markdown (Not Graph Bugs!)

Independent inspection of `books/shadowdark/sd/jsonl/passages.jsonl` and `books/shadowdark/sd/packets/incoming/` revealed that **both** the 3 unresolved edges and all 5 source conflicts in `edge_link_report.json` are transcription errors in the `SD` source Markdown:

1. **Unresolved `spell_control_water` (3 edges, CSV lines 1194–1196):**
   - **File:** `books/shadowdark/sd/packets/incoming/021-spells-charm-person-to-detect-magic.md` (printed page 57).
   - **Observed:** Heading reads `### CONTROL WEATHER`, followed by `*Tier 4, priest, wizard* / Duration: Focus / Range: Far / You move and shape water. You can cause a section of water up to 100 feet in width and depth to change shape, defy gravity, or flow in a different direction.`
   - **Evidence:** `Priest Spells List` (p. 51), `Wizard Spell List` (p. 53), and `Scroll and Wand Tier 4 Spell Table` (p. 289) all list **`Control Water`** (there is no `Control Weather` spell in Shadowdark Core). **Owner book verification (2026-12-19):** Confirmed directly against printed Shadowdark RPG p. 57 that the title is **`CONTROL WATER`**.
   - **Proposed fix:** Steward/Architect-approved correction of heading `### CONTROL WEATHER` -> `### CONTROL WATER` in `021-spells-charm-person-to-detect-magic.md` (updating any source checksum manifest), re-export `books/shadowdark/sd/jsonl/passages.jsonl`, and update CSV lines 1194–1196 from `p. 54 SPELLS` -> `p. 57 CONTROL WATER`.

2. **Source conflicts on `Sending`, `Shapechange`, `Shield of Faith` (5 edges, CSV lines 1413, 1417–1418, 1420–1421):**
   - **Files:** `026-spells-prophecy-to-shapechange.md` (`SENDING`, `SHAPECHANGE`) and `027-spells-shield-of-faith-to-turn-undead.md` (`SHIELD OF FAITH`) — all on printed page 70.
   - **Observed:** The three spell statblock headers on p. 70 were **cyclically shifted by one spell** during PDF/OCR conversion:

     | Spell (p. 70) | Current (Scrambled) Header in Markdown | Correct Header (Matches Spell Lists p. 51/53 & Spell Body) |
     |---|---|---|
     | `SENDING` | `*Tier 5, wizard*` · Focus · Self *(Shapechange's)* | `*Tier 3, wizard*` · Instant · Unlimited |
     | `SHAPECHANGE` | `*Tier 1, priest*` · 5 rounds · Self *(Shield of Faith's)* | `*Tier 5, wizard*` · Focus · Self |
     | `SHIELD OF FAITH` | `*Tier 3, wizard*` · Instant · Unlimited *(Sending's)* | `*Tier 1, priest*` · 5 rounds · Self |

   - **Owner book verification (2026-12-19):** Confirmed directly against printed Shadowdark RPG p. 70 that all three un-shifted statblocks above (`SENDING` Tier 3 wizard / Instant / Unlimited; `SHAPECHANGE` Tier 5 wizard / Focus / Self; `SHIELD OF FAITH` Tier 1 priest / 5 rounds / Self) are exact.
   - **Proposed fix:** Keep the canonical graph's class/tier targets unchanged (they are already correct!), correct the three cyclically shifted statblock headers in `026` and `027` via steward errata, regenerate `books/shadowdark/sd/jsonl/passages.jsonl`, and tighten the `section` field on those 5 edges from generic `SPELLS` to `SENDING`, `SHAPECHANGE`, and `SHIELD OF FAITH` (keeping `page: 70`).

### 1B. Canonical Citation Repairs (`222` `SD` Edges)

All 222 defective `SD` citations break down cleanly into deterministic, verifiable edits in `rulesets/shadowdark/canonical/edges_master.csv` (zero changes to `source_id`, `edge_type`, `target_id`, `aspect`, `condition`, or `assertion_id` — **all 1,809 assertion IDs stay 100% preserved**):

| Category | Count | Current Citation | Proposed Target Citation |
|---|---:|---|---|
| **Unresolved (`Control Water`)** | 3 | `p. 54`, `SPELLS` (CSV L1194–1196) | `p. 57`, `CONTROL WATER` (after 1A heading fix) |
| **Source conflicts (p. 70 spells)** | 5 | `p. 70`, `SPELLS` (CSV L1413, L1417–1418, L1420–1421) | `p. 70`, `SENDING` / `SHAPECHANGE` / `SHIELD OF FAITH` (after 1A statblock fix) |
| **Off-by-one page** | 6 | See exact table below | Exact verified page from `SD` JSONL |
| **Equipment placeholders** | 142 | `p. 38`, `EQUIPMENT` (all `CLASSIFIED_AS`) | Exact item/table `page` & `section` already uniquely resolved in `edge_passage_links.jsonl` (`120` magic items pp. 298–321, `9` tavern drinks p. 137, `5` gear p. 34, `5` armor table p. 36, `2` scrolls/wands p. 49, `1` campfire `gameplay:resting:campfire`) |
| **Spell placeholders** | 66 | `p. 54`, `SPELLS` (all `CLASSIFIED_AS`, across 35 spells) | Exact spell `page` & `section` already uniquely resolved in `edge_passage_links.jsonl` |
| **Total** | **222** | — | **0 defects, 0 unresolved, 0 conflicts** |

**Exact 6 off-by-one page repairs:**

| CSV Line | Assertion ID (prefix) | Edge | Current | Proposed |
|---:|---|---|---|---|
| 236 | `5eb6f43bde6bc7` | `exp_level -[CONSTRAINS]-> spell_charm_person` | `p. 57`, `CHARM PERSON` | `p. 56`, `CHARM PERSON` |
| 759 | `3b1c05204cfd85` | `rule_check -[CONSTRAINS]-> spell_detect_thoughts` | `p. 59`, `DETECT THOUGHTS` | `p. 58`, `DETECT THOUGHTS` |
| 865 | `427065e3591cb4` | `rule_focus -[FEEDS_INTO]-> spell_detect_thoughts` | `p. 59`, `DETECT THOUGHTS` | `p. 58`, `DETECT THOUGHTS` |
| 1178 | `a574d7b93adc5c` | `spell_cleansing_weapon -[MODIFIES]-> cbt_damage_roll` | `p. 57`, `CLEANSING WEAPON` | `p. 56`, `CLEANSING WEAPON` |
| 1183 | `b7e2235c5103a7` | `spell_cloudkill -[TRIGGERS]-> rule_damage` | `p. 57`, `CLOUDKILL` | `p. 56`, `CLOUDKILL` |
| 1184 | `9863c0ed41b55a` | `spell_cloudkill -[TRIGGERS]-> rule_death` | `p. 57`, `CLOUDKILL` | `p. 56`, `CLOUDKILL` |

*(Note: The 2 `multi_passage_shared` edges on `p. 14 STARTING LEVEL` — CSV L20 `abil_constitution -> rule_hit_points` and L284 `exp_level_zero -> exp_level_one` — legitimately span both `0-level-characters` and `1st-level-characters` and are NOT defects; keep as-is.)*

**Verification gate:** After applying 1A + 1B and re-running `link_edges.py`, `edge_link_report.json` must report:
- `uniquely_linked_edges: 1395`, `multi_passage_shared_edges: 2`, `unresolved_edges: 0`
- `clean_citations: 1397`, `citation_defects: 0`, `source_conflicts: 0`

---

## Workstream 2 — Semantic Node Taxonomy Migration (`kind: abil`, 38 Nodes)

Per `audit.11.09.2026/2026-11-09-shadowdark-node-taxonomy-audit.md` (P1):

### 2A. Schema & Engine Changes (Architect Decision Required)
1. **Ontology contract (ruleset-independent):**
   - Introduce top-level kinds `stat`, `derived_stat`, and `feature` (alongside existing `rule`, `cbt`, `class`, `ancestry`, `spell`, `item`, `weapon`, `tbl`, etc.).
   - Add an optional/conditional `subtype` column/property (`primary_attribute`, `modifier`, `class_feature`, `ancestry_trait`, `talent`, `special_ability`, `other_feature`) in `nodes_master.csv`, `registries/nodes.csv`, and `canonical/graph.json`, keeping `id` unchanged (`abil_*` preserved as legacy stable IDs in migration 1).
   - Confirm whether `legacy_kind` is kept temporarily or omitted (recommend omitting from canonical CSV to keep schema lean, since `id` already preserves the `abil_` prefix and migration diffs record `abil -> new_kind`).
2. **Tooling & validation updates:**
   - Update Shadowdark vocabulary/schema definitions and `tooling/integrator/` + `tooling/builder/` node-kind validators and CSV export column checks (remember the 7-column `nodes_master.csv` parity check from `INT-20261216-001` — bump expected column list explicitly to include `subtype` if added to CSV!).
   - Update Builder extraction/reprocessing logic and existing tests (`test_shadowdark_ancestry.py`, `test_genesis.py`, `test_invariants.py`, `test_decision_migration.py`) so reprocessing old packets never reverts reclassified nodes back to `kind: abil`.
   - Add regression tests `TAX-01` through `TAX-09` per the Nov 9 audit (including a 5e profile test verifying ability score vs modifier vs skill vs saving throw vs feature).

### 2B. Complete Source-Backed Classification Table (All 38 `kind: abil` Nodes)

Verified across both `rulesets/shadowdark/canonical/nodes_master.csv` (38) and `rulesets/shadowdark/registries/nodes.csv` (38, zero isolated extras):

| # | Node ID | Label | Granting / Cited Source | Proposed `kind` | Proposed `subtype` |
|---:|---|---|---|---|---|
| 1 | `abil_strength` | Strength | `SD p. 15 STATS` | `stat` | `primary_attribute` |
| 2 | `abil_dexterity` | Dexterity | `SD p. 15 STATS` | `stat` | `primary_attribute` |
| 3 | `abil_constitution` | Constitution | `SD p. 15 STATS` | `stat` | `primary_attribute` |
| 4 | `abil_intelligence` | Intelligence | `SD p. 15 STATS` | `stat` | `primary_attribute` |
| 5 | `abil_wisdom` | Wisdom | `SD p. 15 STATS` | `stat` | `primary_attribute` |
| 6 | `abil_charisma` | Charisma | `SD p. 15 STATS` | `stat` | `primary_attribute` |
| 7 | `abil_stat_modifier` | Stat Modifier | `SD p. 15 STAT MODIFIERS TABLE`, `p. 9 CHECKS`, `p. 193 ATTACK BONUS` | `derived_stat` | `modifier` |
| 8 | `abil_ambitious` | Ambitious | `ancestry_human` (`SD p. 17 HUMAN`) | `feature` | `ancestry_trait` |
| 9 | `abil_farsight` | Farsight | `ancestry_elf` (`SD p. 16 ELF`) | `feature` | `ancestry_trait` |
| 10 | `abil_keen_senses` | Keen Senses | `ancestry_goblin` (`SD p. 16 GOBLIN`) | `feature` | `ancestry_trait` |
| 11 | `abil_mighty` | Mighty | `ancestry_half_orc` (`SD p. 16 HALF-ORC`) | `feature` | `ancestry_trait` |
| 12 | `abil_stealthy` | Stealthy | `ancestry_halfling` (`SD p. 17 HALFLING`) | `feature` | `ancestry_trait` |
| 13 | `abil_stout` | Stout | `ancestry_dwarf` (`SD p. 16 DWARF`) | `feature` | `ancestry_trait` |
| 14 | `abil_grit` | Grit | `class_fighter` (`SD p. 18 FIGHTER CLASS`) | `feature` | `class_feature` |
| 15 | `abil_hauler` | Hauler | `class_fighter` (`SD p. 18 FIGHTER CLASS`) | `feature` | `class_feature` |
| 16 | `abil_weapon_mastery` | Weapon Mastery | `class_fighter` (`SD p. 18 FIGHTER CLASS`) | `feature` | `class_feature` |
| 17 | `abil_backstab` | Backstab | `class_thief` (`SD p. 22 THIEF CLASS`) | `feature` | `class_feature` |
| 18 | `abil_thievery` | Thievery | `class_thief` (`SD p. 22 THIEF CLASS`) | `feature` | `class_feature` |
| 19 | `abil_learning_spells` | Learning Spells | `class_wizard` (`SD p. 24 WIZARD CLASS`) | `feature` | `class_feature` |
| 20 | `abil_demonic_possession` | Demonic Possession | `class_knight_of_st_ydris` (`CS1 p. 10`) | `feature` | `class_feature` |
| 21 | `abil_patron` | Patron | `class_warlock` (`CS1 p. 12`) | `feature` | `class_feature` |
| 22 | `abil_patron_boon` | Patron Boon | `class_warlock` (`CS1 p. 12`) | `feature` | `class_feature` |
| 23 | `abil_familiar` | Familiar | `class_witch` (`CS1 p. 14`) | `feature` | `class_feature` |
| 24 | `abil_charge` | Charge | `class_desert_rider` (`CS2 p. 10`) | `feature` | `class_feature` |
| 25 | `abil_mount` | Mount | `class_desert_rider` (`CS2 p. 10`) | `feature` | `class_feature` |
| 26 | `abil_flourish` | Flourish | `class_pit_fighter` (`CS2 p. 12`) | `feature` | `class_feature` |
| 27 | `abil_implacable` | Implacable | `class_pit_fighter` (`CS2 p. 12`) | `feature` | `class_feature` |
| 28 | `abil_last_stand` | Last Stand | `class_pit_fighter` (`CS2 p. 12`) | `feature` | `class_feature` |
| 29 | `abil_relentless` | Relentless | `class_pit_fighter` (`CS2 p. 12`) | `feature` | `class_feature` |
| 30 | `abil_assassinate` | Assassinate | `class_ras_godai` (`CS2 p. 14`) | `feature` | `class_feature` |
| 31 | `abil_black_lotus` | Black Lotus | `class_ras_godai` (`CS2 p. 14`) | `feature` | `class_feature` |
| 32 | `abil_smoke_step` | Smoke Step | `class_ras_godai` (`CS2 p. 14`) | `feature` | `class_feature` |
| 33 | `abil_old_gods` | Old Gods | `class_sea_wolf` (`CS3 p. 10`) | `feature` | `class_feature` |
| 34 | `abil_seafarer` | Seafarer | `class_sea_wolf` (`CS3 p. 10`) | `feature` | `class_feature` |
| 35 | `abil_shield_wall` | Shield Wall | `class_sea_wolf` (`CS3 p. 10`) | `feature` | `class_feature` |
| 36 | `abil_destined` | Destined | `class_seer` (`CS3 p. 12`) | `feature` | `class_feature` |
| 37 | `abil_omen` | Omen | `class_seer` (`CS3 p. 12`) | `feature` | `class_feature` |
| 38 | `abil_dark_adapted` | Dark-Adapted | Monster attribute (`SD p. 189 DARK-ADAPTED`: *"All non-humanoid monsters are dark-adapted."*) | `feature` | `special_ability` *(or `monster_trait` if Architect adds it)* |

**Design note for Architect on #7 (`abil_stat_modifier`):** In Shadowdark, `Stat Modifier` is modeled as a numeric value (`-4` to `+4`) derived from `tbl_stat_modifiers` (p. 15) and feeding into `rule_check` (p. 9) and `cbt_attack_roll` (p. 193) — `derived_stat` / `modifier` matches its actual edges cleanly.

---

## Workstream 3 — Reconcile `CS1`–`CS3` Registry Metadata

### Current State
- `rulesets/shadowdark/registries/books.yaml`:
  - `sd`: `source_authority: main_rules`
  - `cs1`, `cs2`, `cs3`: `source_authority: pending_source_review`
  - `shadowdome`, `western-reaches-pg`: `source_authority: pending_source_review` (leave untouched — not yet ingested)
- `rulesets/shadowdark/registries/sources.yaml`:
  - `sd-steward-intake`, `cs1-steward-intake`, `cs2-steward-intake`, `cs3-steward-intake` all still show `status: awaiting_intake` despite having completed intake packets, validated JSONL (`1,162` passages), and `1,809` canonical edges.
- `books/shadowdark/{sd,cs1,cs2,cs3}/book.yaml`:
  - All four still show `status: initialized`.

### Proposed Change (Subject to Architect Confirmation of Enum Value)
1. In `rulesets/shadowdark/registries/books.yaml`, update `cs1`, `cs2`, and `cs3` from `source_authority: pending_source_review` to **`source_authority: optional_supplement`** (or `optional_rules`, matching `DEC-2026-0083` and `is_optional: true` on all `CS1`–`CS3` passages and edges). Leave `shadowdome` and `western-reaches-pg` as `pending_source_review`.
2. In `rulesets/shadowdark/registries/sources.yaml`, confirm with Architect whether `sd-steward-intake` and `cs1`/`cs2`/`cs3-steward-intake` should advance from `status: awaiting_intake` to `active` (or schema-valid ingested status) while leaving `shadowdome-steward-intake` and `western-reaches-pg-steward-intake` as `awaiting_intake`.
3. Validate against Shadowdark registry schemas and run full registry/context test suite.

---

## Workstream 4 — Generalize `link_edges.py` & Link `CS1`–`CS3` Edges to Passages

### Current Limitation
`tooling/common/shadowdark/jsonl/link_edges.py` currently hardcodes `EXPECTED_SD_SCOPE = ("shadowdark", "sd", "SD", "sd-steward-intake")`, `DEFAULT_SD_SOURCE_DIR`, and `total_sd_edges` in `edge_link_report.json`.

### Proposed Tooling Change
1. Generalize `link_sd_edges(...)` -> `link_book_edges(..., book_id, citation_code, source_id, ...)` (keeping `link_sd_edges` as a backwards-compatible wrapper so existing tests pass untouched).
2. Add `--book {sd,cs1,cs2,cs3}` and `--all` flags to `link_edges.py` CLI:
   - Maps `sd` -> `(SD, sd-steward-intake, books/shadowdark/sd/packets/incoming, books/shadowdark/sd/jsonl/)`
   - Maps `cs1` -> `(CS1, cs1-steward-intake, books/shadowdark/cs1/packets/incoming, books/shadowdark/cs1/jsonl/)`
   - Maps `cs2` -> `(CS2, cs2-steward-intake, books/shadowdark/cs2/packets/incoming, books/shadowdark/cs2/jsonl/)`
   - Maps `cs3` -> `(CS3, cs3-steward-intake, books/shadowdark/cs3/packets/incoming, books/shadowdark/cs3/jsonl/)`
   - Add a `total_edges` summary key (retaining `total_sd_edges` when `book_id == "sd"` for backwards compatibility, or updating consumers/tests cleanly).
3. Support the `exact_page_entity_match` fallback (already verified in dry-run) for supplement class/spell list citations like `CS1` `WITCH SPELLS` on pp. 27–38 where the passage heading is the individual spell name (`BEGUILE`, `EYEBITE`, `VOID STARE`, etc.) and `CS2` `WEAPONS` / `MOUNTS` / `PIT FIGHTING` sub-tables.
4. Emit validated `edge_passage_links.jsonl` and `edge_link_report.json` under:
   - `books/shadowdark/cs1/jsonl/` (`142` edges)
   - `books/shadowdark/cs2/jsonl/` (`149` edges)
   - `books/shadowdark/cs3/jsonl/` (`121` edges)

### Dry-Run Verification Results (AGY Read-Only Audit, 2026-12-19)

| Book | Canonical Edges | JSONL Passages | Unique Links | Shared Links | Unresolved | Match Rate |
|---|---:|---:|---:|---:|---:|---:|
| `CS1` | 142 | 162 | 140 | 2 | **0** | **100.0%** |
| `CS2` | 149 | 127 | 149 | 0 | **0** | **100.0%** |
| `CS3` | 121 | 140 | 119 | 2 | **0** | **100.0%** |
| **Total `CS1`–`CS3`** | **412** | **429** | **408** | **4** | **0** | **100.0%** |

*(Add unit tests covering `CS1`–`CS3` linking and `0` unresolved assertions.)*

---

## Codex Review Checklist & Open Decisions

Before implementing, Codex (Architect) should confirm:
1. **WS-1 packaging:** Run SD source errata (`p. 57` + `p. 70`) + 222 citation repairs as one dedicated GUP, or combine with WS-2 (`kind: abil`) into a single migration Decision? *(Recommended: separate WS-1 and WS-2 into two focused Decisions/GUPs so citation-only diff review stays tiny and taxonomy schema changes get isolated regression gates.)*
2. **WS-2 CSV column choice:** Confirm `subtype` as an 8th column in `nodes_master.csv` / `registries/nodes.csv` (updating Integrator export schema + tests accordingly) vs JSON-only property, and confirm `special_ability` vs `monster_trait` for `abil_dark_adapted`.
3. **WS-3 enum values:** Confirm exact `source_authority` value for `CS1`–`CS3` (`optional_supplement` vs `optional_rules`) and whether `sources.yaml` `status` should move from `awaiting_intake` to `active`.
4. **Handoff back to AGY:** Once Codex prepares the Decision(s) and Builder GUP(s), hand off to **AGY (Reviewer)** for independent review before Integrator touches `rulesets/shadowdark/canonical/`.
