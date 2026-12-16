# Shadowdark graph audit comparison

15 December 2026 · Core and Cursed Scrolls 1–3

**The audits agree on the main Core problems.** Both found 223 flagged Core relationships, the same five class or tier conflicts on p. 70, the same five spells losing their tier when supplements are disabled, and the wrong book for Round Shield. Both used the same underlying files. The biggest new risk from comparing the results is that a valid source citation can still produce a wrong answer when the graph is filtered or traversed.

[AGY report](../SHADOWDARK_JSONL_GRAPH_AUDIT_AGY.md) · [AGY evidence](../shadowdark_jsonl_graph_audit_agy.json) · [Codex report](../codex-shadowdark-audit-2026-12-15/README.md) · [Codex details](../codex-shadowdark-audit-2026-12-15/details.md) · [Crosswalk](crosswalk.csv) · [Verified evidence](evidence.json)

## What each audit found

The crosswalk maps 13 of the 45 Codex groups to a shared observation in AGY’s report. The other 32 contain additional observations, including 18 coverage candidates. AGY groups several checks under each of nine headings. These counts measure how the reports are organized. They do not measure accuracy or the number of independent errors.

| AGY | Codex | Result after checking the files |
|---|---|---|
| A01 | D03 | Both found two canonical IDs missing from the registry. AGY counted 46 references. All endpoints resolve in the canonical graph. The registry lacks `item_weapon` (30 SD, 9 CS2, 2 CS3) and `spell_control_water` (5 SD). |
| A02 | S04, D03 | Both found Control Water in the lists and Control Weather over a water effect on p. 57. Row 863 already associates the effect with Control Water. The registry shows degree 2 for Control Weather, but it has zero current canonical edges. The printed page is needed to establish the origin of the discrepancy. |
| A03 | G01 | Both found five missing tiers under a Core filter. AGY also checked the reverse filter and found five more. Each shared spell has a single tier in the combined graph. |
| A04 | S01–S03 | Same five conflicts across Sending, Shapechange and Shield of Faith. The graph follows the spell lists. Check the original page before changing any spell facts. |
| A05 | C02 | Row 568 says Core p. 38. CS3 p. 20 supplies the armor entry and rows 569–571 are optional. Review citation and status together. |
| A06 | D04 | The same 36 nodes split into 6 primary attributes, 24 class features and 6 ancestry traits. Both identify Dark-Adapted as monster-related. Codex favors a derived modifier for Stat Modifier. AGY leaves that decision open. |
| A07 | C01–C04, S04 | Core totals agree. AGY additionally flags 55 supplement section names. All 55 cited pages support the entity. See the count reconciliation below. |
| A08 | D03, D05 | Both found the three registry label differences and pending authority for all 416 optional supplement edges. AGY additionally found 44 differences in how the Builder and Integrator compare assertions. I reproduced all 44 and found zero duplicate keys under either method. |
| A09 | Codex coverage summary, M01–M18 | Both counted 9 SD, 38 CS1 and 20 CS3 spell entries with only classification links. AGY also checked monster and item registration. Codex checked which effects are reachable. A named feature can be present while its effect is missing. |

## Where the counts differ

**A07 totals 273 locator issues** using AGY’s own categories. The report and work log say 269. Counting the five Core header conflicts separately gives **278 distinct rows** under this combined screen. These numbers include section aliases and source conflicts, so they are unsuitable as a count of incorrect rules.

| Check | Rows | Reconciliation |
|---|---:|---|
| SD locators | 218 | 143 equipment, 69 spell placeholders and 6 adjacent pages. Round Shield and three Control Water rows are already included. |
| CS1 heading aliases | 46 | All cite WITCH SPELLS. Ten cited pages contain the Witch list entry. The other 36 contain the description. The JSON labels all 46 as wrong-page matches, even though 36 matched pages equal the cited page. Fix the section label first. |
| CS2 heading aliases | 9 | All nine names occur on the cited p. 17 under NEW WEAPONS TABLE. AGY marks them unresolved. Codex accepted the short heading. |
| CS3 heading mismatches in AGY’s screen | 0 | The two CS3 suggestions below concern the strength of evidence. |
| SD header conflicts | 5 | Rows 1413, 1417, 1418, 1420 and 1421. Together with 218 locators these explain the reported 223 Core flags. |

AGY publishes aggregate Core counts and individual supplement exceptions. I reconstructed the Core rows from the Codex findings and checked them against the existing Core link file. Agreement on the total does not establish an independent AGY match for every Core row. The four Codex suggestions in C05 are outside the 278. For casting access or checks, rows 211 and 1481 have stronger evidence on CS1 pp. 14–15, and rows 194 and 1411 on CS3 pp. 12–13. The cited lists still establish membership.

## Findings to carry forward

**AGY additions verified**

- A CS1-only filter loses the tiers for Invisibility, Polymorph, Scrying, Shapechange and Speak with Dead. Core alone loses them for Alter Self, Augury, Charm Person, Dimension Door and Divination. Preserve one tier assertion and associate it with the supporting sources. Duplicating by book conflicts with the [assertion key](../../rulesets/shadowdark/governance/constitution.md).
- The [Builder](../../tooling/builder/src/adnd1e_builder/duplicates.py) normalizes case and separators in aspect and condition. The [Integrator](../../tooling/integrator/src/adnd1e_integrator/invariants.py) compares the raw strings. The 44 affected rows are in the evidence file.
- All 97 Core item passages resolve to registry IDs. Only Mirror of Mischief and Potion of Forgetfulness lack edges. All 283 monster passages also resolve to registry IDs.

**Codex additions with direct implications for answers**

- G02–G03. Desert travel can reach a sea tempest through rows 1102 and 1714. Core gambling can reach a pit-fight reward through rows 1127 and 1603. The shared names hide five different table contexts. Keep book and activity context across every step.
- G04–G08. The boat capacity edge points toward HP even though HP determines passenger capacity. Mount morale, Last Stand, Shield Wall and Relentless need their conditions preserved when answering.
- M01–M18. The Pit Fighter has Flourish and a talent that improves it, yet no outgoing edge records its healing. Twenty-two supplement spells lack a Focus relationship. CS1 Shapechange needs separate treatment because the Core duration differs. These are coverage decisions for the intended retrieval system.
- D01–D03. All five override rows fail Integrator invariant 19. Separately, 90 edge rows have endpoint labels differing from the canonical node labels, and 256 shared nodes have different stored degrees between the registry and canonical graph. These are different comparisons from AGY’s three registry label differences.

## Corrections to retain with the original reports

- **Snapshot.** All nine hashes in AGY’s JSON agree with the Codex manifest and current files. AGY’s Markdown lists different hashes for `registries/nodes.csv`, `canonical/nodes_master.csv` and `canonical/graph.json`. Use the JSON hashes for this comparison.
- **Monster count.** Matching monster IDs by kind and normalized heading gives **11 linked monsters**, all Core. No CS3 monster ID appears in a canonical edge. CS3 has a Valkyrie spell on p. 35 and a monster on p. 47. Rows 1463–1464 belong to the spell. AGY’s evidence does not identify which CS3 monster it counted.
- **Examples.** Row 1043 is `OVERRIDES`. Its optional flag is correct inside the Core Stats passage. AGY’s Markdown names two nonexistent ability IDs. The graph uses `spell_turn_undead` and `rule_pit_fighting`. The actual 24 class-feature IDs in AGY’s JSON agree with Codex.
- **Coverage.** The AGY inventory establishes 32 selected named class or ancestry terms with incident edges, including two outside the ability kind. This does not establish complete mechanics coverage. The Codex inventory associates the disputed p. 57 description with Control Water for analysis. AGY treats the literal heading as a separate zero-edge Control Weather entry. Count that identity problem once.

## Suggested order

1. Test the ten spell tiers under each book filter and prevent unrelated table paths. These can silently change answers.
2. Review Round Shield, the five override failures and registry identity differences. Ask the source steward to confirm Core pp. 57 and 70 before revising the text.
3. Normalize citations, align assertion comparison, then review missing effects against intended query coverage.

The comparison used the two saved reports, their evidence, the [work log](../../WORK_LOG.md), the current CSVs, JSONL, graph export and project checks. No canonical, registry, source, handoff or original audit files were edited.
