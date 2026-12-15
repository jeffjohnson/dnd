# Shadowdark graph audit

**Codex · 15 December 2026 · Independent review of Core and Cursed Scrolls 1–3**

**Use the graph to find candidate rules and check the passage before answering.** Two problems can change an answer even when the linked text is correct. Filtering to Core drops the only tier for five spells. Enabling supplements allows a path from Core gambling to unrelated pit-fighting rewards.

This review produced **45 grouped findings**. A group may describe one row, multiple rows, or an absent relationship. The groups overlap. The 223 flagged Core citations are a separate count of rows. The [finding register](findings.csv) and [detailed notes](details.md) distinguish source conflicts, graph issues, coverage candidates and metadata.

## What to review first

1. **Keep Core complete when supplements are off (G01).** The five rows in the table below are the only tier edges for these spells. Each is optional and cites CS1. Core alone supplies the same tier. Keep one assertion per spell and retain the Core evidence when deciding which facts are available.
2. **Keep different tables separate (G02–G03).** Row 1102 takes desert travel to `tbl_wind`. Row 1714 takes that node to a sea hazard. CS2 p. 32 says sandstorm where CS3 p. 38 says tempest. Four stakes tables also share IDs across Core p. 95 and CS2 p. 21. Following 1127 then 1603 gives a gambling game a pit-fight carousing reward. Test both paths with supplements enabled.
3. **Review the source before revising spell facts (S01–S04).** Core p. 70 disagrees with the spell lists on five claims across three descriptions. A fourth spell has a heading problem. The classifications have list support. Changing the graph to follow the headers alone would discard that support.
4. **Repair citations and check the integration rules (C01–C05, D01).** Resolve the wrong-book Round Shield row first. Verify each candidate before reassigning bulk citations. The Integrator also reports five failures for `general_rule_id` on override rows.
5. **Test for missing effects (M01–M18).** A citation check cannot find an absent edge. A check starting from source text found, for example, that Flourish grants healing in CS2 p. 12. Graph rows 165 and 1636 describe access and improvement, but no relationship reaches hit points.

| Spell | Tier | Core list | Core description | Only tier row |
|---|---|---|---|---|
| Alter Self | 2 | 52 | 54 | 1136 |
| Augury | 2 | 51 | 55 | 1148 |
| Charm Person | 1 | 52 | 56 | 1175 |
| Dimension Door | 4 | 53 | 59 | 1212 |
| Divination | 4 | 53 | 59 | 1222 |

## Scope and results

| Source | Passages | Edges | Core status | Optional status | Passages selected as primary candidates |
|---|---:|---:|---:|---:|---:|
| Shadowdark Core | 733 | 1,393 | 1,354 | 39 | 381 |
| Cursed Scroll 1 | 162 | 147 | 0 | 147 | 64 |
| Cursed Scroll 2 | 127 | 149 | 0 | 149 | 29 |
| Cursed Scroll 3 | 140 | 120 | 0 | 120 | 42 |
| **All four** | **1,162** | **1,809** | **1,354** | **455** | **516** |

Candidate counts use the book of the passage. Each selected passage counts once, even when many rows point to it. The 646 passages outside that set include additional evidence, front matter, examples, creatures and adventure material. A passage without a primary match does not establish an omission.

### Core citations

I matched the canonical CSV directly against JSONL first. The resulting 223 flagged row IDs agree with the existing Core link file. This agreement is limited to the citation checks below. For two classifications, rows 605 and 679, I prefer the explicit magic item type table on p. 282 over the usage rules on p. 49.

| Rows | Issue | Evidence |
|---:|---|---|
| 142 | Equipment placeholder | Core p. 38 is the character names table. Candidate passages occur elsewhere in Core. |
| 1 | Wrong book and status | Round Shield, row 568, belongs with the CS3 p. 20 evidence used by rows 569–571. |
| 66 | Spell placeholder | Named descriptions are elsewhere. Seven other p. 54 rows actually match that page. |
| 6 | Adjacent page | Rows 236, 1178, 1183 and 1184 point to 57 instead of 56. Rows 759 and 865 point to 59 instead of 58. |
| 5 | Spell header conflicts | Rows 1413, 1417–1418 and 1420–1421. |
| 3 | Control Water | Rows 1194–1196 cite 54. The lists on 51 and 53 name Control Water. The water effect on 57 is headed Control Weather. |

The other **1,170** Core rows passed this citation screen. They include two cases with shared evidence, rows 20 and 284. Row 863 reaches the disputed Control Weather heading directly and is additional evidence for S04. For the supplements, four access or resolution claims cite lists where the class description is better evidence (C05). The ten CS1 class claims citing a page of the Witch list are supported there.

### Spell and feature coverage

- **All 297 individual spell classifications** were compared with the lists. The graph has 141 individual spells and four spell-family nodes. The lists support all 156 class and 141 tier rows after allowing for Judgment/Judgement. Ten spells are shared between Core and CS1. Each individual spell has exactly one tier in the full graph.
- **All 151 spell descriptions** were compared with their lists. Sending is listed as Wizard 3 and headed Wizard 5. Shapechange is listed as Wizard 5 and headed Priest 1. Shield of Faith is listed as Priest 1 and headed Wizard 3. The Core p. 289 tables also support Sending 3 and Shapechange 5. Check the original page before deciding what to correct.
- **Focus** is explicit in 24 Core, 17 CS1 and seven CS3 descriptions. Core has 24 corresponding relationships if the disputed Control Water identity is accepted. CS1 Scrying already has a shared Core link. Fifteen other CS1 spells and seven CS3 spells lack one. CS1 Shapechange is a separate case because its Core duration is fixed.
- **Ability taxonomy** covers all 38 `abil` nodes. Their evidence distinguishes six primary attributes, one derived modifier, six ancestry traits, 24 class features and one monster trait. Dark-Adapted comes from Core p. 189. Treating it as a class benefit would be misleading.
- **Effect coverage** is uneven. Of 46 CS1 and 20 CS3 spell descriptions, 38 and 20 respectively map to spell nodes with only classification edges in the full graph. Coverage candidates need a scope decision. A graph intended only to index spell lists can omit effects that a rules-answering system needs.

### Structural checks

All 1,809 edge records and 1,162 passages passed their Draft 2020-12 schemas. The project validator replayed all four books against their Markdown. The graph export agrees with the node and edge CSVs. All 737 node IDs and 1,809 assertion keys are unique, endpoints resolve and stored degrees recompute. These checks do not establish semantic correctness.

The ruleset-aware Integrator check returned only invariant 19 on rows 729, 854, 903, 1043 and 1077. All five copy their target into `general_rule_id` while using pass 1. The general rule registry is empty. Separately, 90 edges have at least one display label that differs from the canonical node label. Use IDs for comparisons. The node registry differs from the canonical graph, so this audit used the canonical CSVs as its baseline.

## Comparing independent reports

Use [inputs.sha256](inputs.sha256) to confirm the snapshot. From the repository root run `sha256sum -c reports/codex-shadowdark-audit-2026-12-15/inputs.sha256`. Match on the following fields.

- For an existing relationship, use `edge_csv_line` if the CSV hashes agree. The header is line 1. Across versions use source ID, relation, target ID, aspect and condition. Sort endpoints only for ALTERNATIVE_TO. The comparison hash is SHA-256 of this compact UTF-8 JSON array with literal Unicode. The existing Core linker ID is supplied separately.
- For a missing relationship, use the affected node IDs, passage ID and expected effect. Listed rows provide context for the gap. They need not be erroneous.
- Compare the diagnosis as well as the row. Two reviewers can identify the same spell while disagreeing about whether the graph, citation or source needs correction.

| File | Contents |
|---|---|
| [Detailed notes](details.md) | Findings by stable ID with evidence, affected rows and review steps |
| [Findings](findings.csv) · [JSON](findings.json) | 45 groups for comparison, with pipe-separated IDs and pages |
| [Edges](edges.csv) | 1,809 canonical assertions, candidate passages, findings and existing Core flags |
| [Passages](passages.csv) | Reverse index for all 1,162 passages and their source filenames |
| [Spells](spells.csv) | 151 descriptions, list evidence, graph rows, Core availability and Focus |
| [Abilities](abilities.csv) | All 38 nodes, proposed roles, granting relationships and outgoing counts |
| [Registry](registry.csv) | Differences between the node registry and canonical nodes |

## Method and limits

I used the [Shadowdark constitution](../../rulesets/shadowdark/governance/constitution.md), [canonical graph](../../rulesets/shadowdark/canonical/graph.json) and [edge CSV](../../rulesets/shadowdark/canonical/edges_master.csv). I normalized case, punctuation and spacing for heading searches, checked page containment and embedded headings, then used named tables, spell lists, descriptions and manually reviewed exceptions. For each source, page bounds are inclusive. A passage spanning two pages cannot by itself establish which line belongs on each page.

In the edge file, `section`, `heading_qualifier` and `table_alias` denote heading matches, including embedded headings and table names. `named_spell`, `group_page` and `list_page` identify spell description or membership evidence. `shared` retains both starting-level passages. The other locator values flag exceptions described above. Candidate pages point to the evidence selected for review. Additional passages can corroborate or conflict with it.

Every edge received a locator check. Semantic review concentrated on spell classifications, Focus, class and ancestry grants, selected effects, conditions, direction and shared tables. The audit does not certify every rule interpretation or exhaustively enumerate missing relationships. Markdown replay verifies transcription into the JSONL. It cannot resolve a possible error already in the Markdown. No original printed pages or other agent’s independent audit were used. Only this report package was added to the repository.
