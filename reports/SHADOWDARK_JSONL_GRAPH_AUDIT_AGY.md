# Shadowdark Canonical Graph Audit via Validated Passage JSONL (AGY)

**Date:** 2026-12-15  
**Auditor:** Antigravity (AGY)  
**Mode:** Strictly read-only (zero mutations to `rulesets/shadowdark/canonical/` or `registries/`)  
**Scope:** Shadowdark Core (`SD`) + Cursed Scrolls 1–3 (`CS1`, `CS2`, `CS3`) — **1,162** validated passages vs. **1,040** registered nodes, **737** canonical nodes, and **1,809** canonical edges.  
**Machine-Readable Evidence:** [reports/shadowdark_jsonl_graph_audit_agy.json](shadowdark_jsonl_graph_audit_agy.json)

---

## 1. Pinned Input Digests

| Artifact | SHA-256 |
|---|---|
| `rulesets/shadowdark/registries/nodes.csv` | `7b4764fa21e5b27cf48a5b942f01cc0e3d03bf815c3a8d967641bb9909dd0028` |
| `rulesets/shadowdark/canonical/nodes_master.csv` | `4c99aa98c4483a746c74a4d5c9a3f28e7bdcc6903f4d181a88d0a1a525e04f47` |
| `rulesets/shadowdark/canonical/edges_master.csv` | `b6d6781a73acd70dafd0c5190f5d41b468ac63cd555ea0a14057922b53f3860c` |
| `rulesets/shadowdark/canonical/graph.json` | `59be1b651153a9810968482ff41d91174bd951087a6a190a481e0621e0e25763` |
| `rulesets/shadowdark/registries/books.yaml` | `b6801509f8ddbad75924829c13f70c8a286c4a38f0651f64ad1450494ea10a33` |
| `books/shadowdark/sd/jsonl/passages.jsonl` (733) | `0cae5f96e567152a4436a985f540589ae88f34ce8150016a2575188daeb8b6e2` |
| `books/shadowdark/cs1/jsonl/passages.jsonl` (162) | `0387a5951792878bc3fe8f9954a3856a99e5ef21933e923f16853dab51c19751` |
| `books/shadowdark/cs2/jsonl/passages.jsonl` (127) | `88e42ec9d613892328a63ec8a3ba9e3c360610c630ec5fd6679f765e5b6e775e` |
| `books/shadowdark/cs3/jsonl/passages.jsonl` (140) | `097eb19390d60478820bf40230305b95b940546b775d2556f82175de879a8b47` |

---

## 2. Executive Summary of Findings

| ID | Severity | Finding | Scope / Count |
|---|---|---|---|
| **A01** | **High** | **2 canonical node IDs missing from `registries/nodes.csv`** (`item_weapon`, `spell_control_water`), leaving **46 dangling registry references** in `edges_master.csv` (`41` + `5`). | Registry / Canonical |
| **A02** | **High** | **`Control Water` vs. `Control Weather` split-brain defect:** Packet `021` p. 57 heads the *Control Water* prose (`"You move and shape water..."`) as `### CONTROL WEATHER`. Result: `spell_control_weather` is registered with **0 edges**, while unregistered `spell_control_water` carries **5 edges**. | `SD` p. 57 |
| **A03** | **High** | **Cross-book spell tier gap on 10 shared `SD`/`CS1` spells:** 5 shared spells (`alter_self`, `augury`, `charm_person`, `dimension_door`, `divination`) lack `rule_spell_tier_*` edges under `book=SD` (present only under `CS1`); the other 5 (`invisibility`, `polymorph`, `scrying`, `shapechange`, `speak_with_dead`) lack `rule_spell_tier_*` under `book=CS1` (present only under `SD`). Filtering to either book alone loses tier data. | `SD` (5) + `CS1` (5) |
| **A04** | **High** | **5 `SD` p. 70 spell metadata contradictions** between canonical edges/spell lists and the p. 70 spell description headers (`Sending` Tier 3 vs 5; `Shapechange` Wizard/5 vs Priest/1; `Shield of Faith` Priest/1 vs Wizard/3). | `SD` p. 70 (5 edges) |
| **A05** | **High** | **1 wrong-book canonical edge:** `item_round_shield --CLASSIFIED_AS--> item_armor` is tagged `book=SD, page=38, status=core`, but Round Shield exists only in `CS3` p. 20 (`ARMOR TABLE`, optional). | `SD` CSV line 568 |
| **A06** | **High** | **Nov 9 `kind: abil` taxonomy conflation remains unmigrated** (38/38 `abil` nodes incident): Passage JSONL evidence cleanly resolves **36/38** (`6` primary stats, `24` class features, `6` ancestry traits) and exposes **`abil_dark_adapted`** (p. 189) as a **monster attribute rule**, leaving only `abil_stat_modifier` for Architect choice (`derived_stat` vs `rule`). | `SD` + `CS1`–`CS3` (38 nodes) |
| **A07** | **Medium** | **269 placeholder / mis-cited edge locators across `SD`, `CS1`, `CS2`:** `SD` has `143` `p. 38 EQUIPMENT` (p. 38 is Character Names), `69` `p. 54 SPELLS`, and `6` off-by-1 spell pages (`CHARM PERSON`, `CLEANSING WEAPON`, `CLOUDKILL` p. 57→56; `DETECT THOUGHTS` p. 59→58). `CS1` has `46` `WITCH SPELLS` section-name mismatches (`10` pointing to list pp. 24–25, `36` to spell descriptions pp. 26–38). `CS2` has `9` `p. 17 WEAPONS` citing `WEAPONS` instead of `NEW WEAPONS` / `NEW WEAPONS TABLE`. (`CS3` has **0** citation defects across all 120 edges.) | `SD` (218), `CS1` (46), `CS2` (9) |
| **A08** | **Medium** | **Registry & tooling drift:** `books.yaml` still tags `CS1`–`CS3` as `source_authority: pending_source_review` despite 416 canonical edges; `3` label diffs exist between `nodes.csv` and `nodes_master.csv` (`monster_rat_giant`, `monster_snake_giant`, `rule_d6_decider`); Builder vs. Integrator `assertion_key()` still diverge on **44** Shadowdark edges (0 duplicates under either). | Registry / Tooling |
| **A09** | **Low / Info** | **Mechanics depth inventory (not errors, coverage baseline):** `9` core `SD`, `38` `CS1`, and `20` `CS3` spells are taxonomy-only (`CLASSIFIED_AS` only); `2` of `97` `SD` magic items (`item_mirror_of_mischief`, `item_potion_of_forgetfulness`) have 0 edges; `283/283` monsters are registered (`12` have edges, expected); **100% of unique class features and ancestry traits** across all 12 classes and 6 ancestries are covered. | Coverage baseline |

---

## 3. Detailed Findings

### 3.1 Registry & Canonical Parity (A01, A08)
- `registries/nodes.csv`: **1,040** rows (`305` absent from `canonical/nodes_master.csv`).
- `canonical/nodes_master.csv` & `graph.json`: **737** nodes, **1,809** edges (`schema_version: 1.2`).
- **Unregistered canonical nodes (2 nodes, 46 edge references):**
  - `item_weapon` — referenced **41** times in `edges_master.csv` (`15` `SD`, `9` `CS2`, plus weapon-class/rule edges).
  - `spell_control_water` — referenced **5** times in `edges_master.csv`.
- **Canonical vs. registry label diffs (3):**
  - `monster_rat_giant`: registry `Rat, Giant` vs. canonical `Giant Rat`
  - `monster_snake_giant`: registry `Snake, Giant` vs. canonical `Giant Snake`
  - `rule_d6_decider`: registry `The D6 Decider` vs. canonical `d6 Decider`
- **Builder vs. Integrator `assertion_key()`:** **44** edges differ between `adnd1e_builder.duplicates.assertion_key` and `adnd1e_integrator.invariants.assertion_key` (0 duplicate keys under either).

### 3.2 Book-by-Book Citation & Optionality Audit (A04, A05, A07)
- **Optionality alignment:**
  - `CS1` (147), `CS2` (149), `CS3` (120): **416 / 416** edges have `status: optional` — **100% aligned** with `passages.jsonl` (`is_optional: true`).
  - `SD` (1,393): `1,354` `core`, `39` `optional`. Only **1** edge (`rule_stat_reroll --ALTERNATIVE_TO--> rule_stat_generation`, CSV line 1043, `status: optional`) sits inside a core passage (`shadowdark:SD:characters:stats`, `is_optional: false`) — expected because the core Stats page includes one optional reroll sentence.
- **Citation defects by book:**
  - **`SD` (1,393 edges):** `1,170` clean (`970` exact section, `198` embedded heading, `2` shared `STARTING LEVEL` p. 14), `223` defects (`143` `p. 38 EQUIPMENT` including wrong-book `item_round_shield`; `69` `p. 54 SPELLS` including `3` `spell_control_water`; `6` off-by-1 spell pages; `5` p. 70 source contradictions).
  - **`CS1` (147 edges):** `101` clean (`83` exact section, `16` embedded, `2` shared), **`46` section-name mismatches** (all 46 Witch `CLASSIFIED_AS class_witch` edges cite `WITCH SPELLS`, which is not a heading in `CS1`; `10` cite list pp. 24–25 and `36` cite spell descriptions pp. 26–38).
  - **`CS2` (149 edges):** `140` clean (`98` exact section, `42` embedded), **`9` section-name mismatches** (`weapon_blowgun`, `weapon_bolas`, `weapon_morningstar`, `weapon_pike`, `weapon_razor_chain`, `weapon_scimitar`, `weapon_shuriken`, `weapon_sling`, `weapon_whip` cite `CS2 p. 17 WEAPONS` instead of `NEW WEAPONS` / `NEW WEAPONS TABLE`).
  - **`CS3` (120 edges):** **`120 / 120` clean** (`94` exact section, `24` embedded, `2` shared; **0 defects**).

### 3.3 Spell Inventory, Contradictions & Cross-Book Tier Gaps (A02, A03, A04)
| Book | Spell Passages | Missing Registry Node | Missing Book-Scoped Class Edge | Missing Book-Scoped Tier Edge | Header Contradictions | Zero-Edge Spells | Taxonomy-Only Spells | Spells w/ Mechanics |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `SD` | 85 | 0 | 1 (`control_weather`) | **6** (`alter_self`, `augury`, `charm_person`, `control_weather`, `dimension_door`, `divination`) | **5** (`Sending`, `Shapechange` ×2, `Shield of Faith` ×2) | 1 (`control_weather`) | 9 | 75 |
| `CS1` | 46 | 0 | 0 | **5** (`invisibility`, `polymorph`, `scrying`, `shapechange`, `speak_with_dead`) | 0 | 0 | 38 | 8 |
| `CS3` | 20 | 0 | 0 | 0 | 0 | 0 | 20 | 0 |

- **Confirmed source transcription bug (`SD` p. 57):** `books/shadowdark/sd/packets/incoming/021-spells-charm-person-to-detect-magic.md:67` heads the *Control Water* text (`"You move and shape water..."`) as `### CONTROL WEATHER`.

### 3.4 Nov 9 `kind: abil` Taxonomy Resolution via Passage Evidence (A06)
All **38** registered `kind: abil` nodes (all 38 incident in `graph.json`) mapped against `passages.jsonl`:
- **6 `stat / primary_attribute`:** `abil_strength`, `abil_dexterity`, `abil_constitution`, `abil_intelligence`, `abil_wisdom`, `abil_charisma`.
- **24 `feature / class_feature`:** All backed by class `GATES`/`FEEDS_INTO` edges and class passage `bold_terms` (e.g., `abil_weapon_mastery`, `abil_hauler`, `abil_grit`, `abil_backstab`, `abil_turn_undead`, `abil_patron_boon`, `abil_familiar`, `abil_pit_fighting`, `abil_relentless`, `abil_smoke_step`, etc.).
- **6 `feature / ancestry_trait`:** `abil_ambitious` (Human), `abil_farsight` (Elf), `abil_keen_senses` (Goblin), `abil_mighty` (Half-Orc), `abil_stealthy` (Halfling), `abil_stout` (Dwarf).
- **1 monster attribute rule (misclassified as `abil`):** `abil_dark_adapted` → `shadowdark:SD:monsters:monster-attributes:dark-adapted` (`SD` p. 189, `unit_type: rule`, zero class/ancestry granters).
- **1 Architect review item:** `abil_stat_modifier` (`derived_stat` vs. `rule`).

### 3.5 Class, Ancestry, Monster & Magic Item Coverage (A09)
- **Classes (12) & Ancestries (6):** Every unique class feature and ancestry trait in `bold_terms` across `SD`, `CS1`, `CS2`, and `CS3` is already registered and linked in the graph (only generic `Languages` and `Spellcasting` labels are unmapped).
- **Monsters:** `283 / 283` monster passages (`243 SD`, `14 CS1`, `14 CS2`, `12 CS3`) are registered in `nodes.csv`; `12` (`11 SD`, `1 CS3`) have canonical edges.
- **SD Magic Items:** `97 / 97` registered; `95 / 97` have non-classification mechanical edges; only `item_mirror_of_mischief` and `item_potion_of_forgetfulness` have 0 edges.
