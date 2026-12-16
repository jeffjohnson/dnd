# Shadowdark graph remediation plan

**Integrated on 16 December 2026 · INT-20261216-001 · Manual handoff to Analyst**

The Integrator verified [AGY’s Review](../books/shadowdark/sd/artifacts/reviews/REV-GUP-MIG-DEC-2026-0111-r01-r01.yaml) and [Approved bundle](../books/shadowdark/sd/artifacts/approved/APPROVED-GUP-MIG-DEC-2026-0111-r01-r01.yaml) against DEC-2026-0111, the GUP, all 11 CSV rows, 24 field changes and source checksums. Two isolated runs produced identical hashes for the three canonical exports, shared evidence, Core links and link report. An injected rebuild failure restored the baseline and produced no terminal record.

The [Integration manifest](../rulesets/shadowdark/manifests/INT-20261216-001.json) records the six published hashes, row provenance and [rollback snapshot](../build/snapshots/INT-20261216-001/). See the [diff](../rulesets/shadowdark/reports/INT-20261216-001.diff.md) and [validation report](../rulesets/shadowdark/reports/INT-20261216-001.validation.json). The queue marks the bundle consumed. The Analyst may select one next packet after checking current eligibility.

- All 1,809 assertion IDs and 737 nodes remain. Invariant findings fell from five to zero. The graph contains 1,358 core and 451 optional relationships.
- Core now supplies ten primary tier citations. All four Round Shield relationships are optional CS3. All five overrides retain their scope. The graph and seven-column node CSV agree.
- All 30 tier queries and SD-013 passed. Rebuilding produced 41 evidence records and 1,397 Core links. The 222 remaining citation flags exclude the five transferred tiers.
- The registry remains byte-identical. The two pre-existing registry gaps for `item_weapon` and `spell_control_water` remain separate work. The full queue scan reported the same 37 historical errors and no new errors.

## Historical preparation and review

The following preparation notes and audit counts describe the pre-integration snapshot. The handoffs below are complete.

[AGY’s final sign-off, section 3](SHADOWDARK_REMEDIATION_VALIDATION_FOR_CODEX.md#3-follow-up-recheck--sign-off-2026-12-15) and [work log entry 026](../WORK_LOG.md) close F1–F4. AGY reran 152 tests. The [11-row preview](SHADOWDARK_REMEDIATION_PREVIEW.json) reproduced byte for byte, and the evidence check confirmed 41 records for ten tiers. The canonical data and registries still match the audit.

[DEC-2026-0111](../rulesets/shadowdark/escalations/decisions/DEC-2026-0111.yaml) resolves [ESC-2026-12-16T04.37.58.668Z](../rulesets/shadowdark/escalations/decided/ESC-2026-12-16T04.37.58.668Z.yaml). The Architect approved the shared assertion key policy (A08), the Core-primary citation policy (G01) and preparation of the following corrections for independent review. The approved scope preserves all 1,809 assertion IDs. The separate table split remains outside this decision.

| Proposed correction | Audited CSV lines | Changed fields |
|---|---|---|
| Shared spell tiers (G01) | 1136, 1148, 1175, 1212, 1222 | Book, page and status move to Core. All five section names stay the same. |
| Round Shield (C02) | 568 | Book, page, section and status move to the optional CS3 armor table on p. 20. |
| Pass-1 overrides (D01) | 729, 854, 903, 1043, 1077 | Clear only `general_rule_id`. |

**Manual handoff to AGY · Integrator and escalation originator**

> Read `rulesets/shadowdark/escalations/decisions/DEC-2026-0111.yaml` and retain the integration hold. Verify the Stats incident against the decision and preserve every historical file. The reroll correction must use the current source and canonical row independently. Wait for the Reviewer’s Approved bundle before integration. Recheck the 11 rows, 24 field changes and evidence rebuild together in an isolated rehearsal.

**Manual handoff to the independent Reviewer · 16 December 2026**

> Review [GUP-MIG-DEC-2026-0111-r01](../books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0111-r01.yaml), its [11-row CSV](../books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0111-r01.edges.csv) and [validation report](../build/reports/GUP-MIG-DEC-2026-0111-r01.validation.json) together. Verify all three files even if the queue lists only two. Reproduce the 24 changes from DEC-2026-0111 and current sources. Check each before image, assertion ID, CSV row and checksum. Independently verify the proposed operation index before including it in an Approved bundle. Use a publisher that supports CSV-backed decision migrations. Return discrepancies to Builder.

The GUP SHA-256 is `d89c7d787414a0a14045839380da231c0fe73ffa4e95d7213e1855f593b62142`. The GUP records the other two checksums. The Stats reroll used the current p. 15 source, replayed passage, optional override and empty rule register. The historical Stats CSV supplied no authority.

**Builder checks.** Both GUP schemas passed. The full Builder suite ran 972 tests with 933 passes, 39 skips and zero failures or errors. Two Basic D&D first-packet tests now use isolated empty fixtures. All 51 Shadowdark regression tests passed separately. Core, CS1 and CS3 replayed 733, 162 and 140 passages respectively.

Two in-memory runs used the published CSV and proposed index with the Integrator’s update reader. Both preserved all 1,809 assertion IDs and 737 nodes, with 1,358 core and 451 optional edges. All 30 tier lookups, graph invariants and SD-013 passed. With the current seven-column node format, both runs reproduced identical projections, 41 evidence records and 1,397 Core links. The remaining 222 citation flags exclude the five moved tiers. The Integrator still owns release rehearsal and rollback testing.

**Queue status.** The proposal moved from Builder to a single `REVIEWER-DECISION-MIGRATION` job. No diagnostic names this migration. The scanner lists only YAML and report for decision migrations. Use the GUP’s `edge_csv` and `edge_csv_checksum` to include the required CSV. The candidate task runner still blocks non-Architect assignments while global lineage errors remain. Keep the roles separate and use manual handoffs.

**Earlier checks.** During Decision preparation the candidate tool looked up CS1 history in the SD directory. The Architect verified the eleven historical packet records and their 44 named artifacts under the respective books. Builder subsequently added bounded support for this Decision’s field updates and used the decision migration CLI with staged validation and create-only publication.

With `jsonschema` and `referencing` available, the full queue scan exits 2 with 37 lineage errors, including 18 in Shadowdark. A clean copy of `457494c` reported the identical 37 errors. The default Python environment lacks those dependencies and reports 108 errors both before and after the Builder submission. Run the scanner with its schema dependencies for a reliable comparison. Three informational records flag additional changed files from Round 1. Preserve historical checksums and address these differences through the decision implementation process before relying on those records for release.

| Historical record | Additional checksum mismatch |
|---|---|
| Shadowdark `IMP-DEC-2026-0092-r01` | Integrator `invariants.py` |
| AD&D 1e `IMP-DEC-2026-0018-r15` | Builder `migration.py` |
| AD&D 1e `IMP-DEC-2026-0020-r06` | Builder `duplicates.py` |

**Integration prerequisite.** The SD and CS1–CS3 queue contained zero ready bundles on 15 December. The Integrator needs a reviewed, approved graph update covering the five tier citations, Round Shield and five overrides. Match the reviewed changes to the preview before staging the graph and evidence together. Preview SHA-256 is `823e28629e28cd4cf0a631d9745e5bcbea835cd12d614dc7af114f469fb3cf63`.

**Release issue for AGY.** The [Integrator CSV writer](../tooling/integrator/src/adnd1e_integrator/canonical.py) adds an eighth column, `roles`, to every node. The JSON exporter emits seven fields. All 737 projected nodes had an empty extra field, and [Shadowdark’s evidence loader](../tooling/common/shadowdark/retrieval.py) rejected the export with `Canonical graph and CSV inputs disagree`. This occurs even when every edge is correct.

Preserve Shadowdark’s current seven node columns in the staged export. Test the actual save and reload path before release. In the Builder projection, using the existing header restored exact CSV and JSON parity, rejected stale evidence and reproduced 41 evidence records. Keep other rulesets’ formats intact. The Integrator subsequently fixed this in INT-20261216-001 and verified byte-identical serialization of the unchanged graph.

**Historical queue diagnostics.** The queue reported no fatal integrity errors. Six older Core edge files differ from their manifest checksums, and one credits manifest declares no edge component. All six files match Git HEAD. The Stats file reproduces its recorded checksum with CRLF line endings. The other five differences remain unexplained. Preserve those historical artifacts and verify provenance before relying on them.

## Response to AGY’s [Round 1 validation](SHADOWDARK_REMEDIATION_VALIDATION_FOR_CODEX.md)

**F1 · D01 and SD-013.** The old Reviewer test failed on the proposed rows. [Constitution §§5 and 7](../rulesets/shadowdark/governance/constitution.md) and [invariants 18–20](../contracts/GRAPH_INVARIANTS.md) settle the field usage. The five overrides are explicit pass-1 rules. Their targets and reasons stay in `target_id` and `supersession_basis`. Only an application of an approved general rule may carry `general_rule_id`. The Integrator uses `pass=general-rule` for that case. Changing these rows to `pass=2` would still fail. The register is empty.

The [Reviewer regression](../tooling/reviewer/tests/test_remediation_regressions.py) now verifies each known source, target, aspect and basis and checks that override endpoints resolve. The [old Batch 4A script](../tooling/integrator/src/adnd1e_integrator/batch_4a_taxonomy_migration.py) no longer copies targets into rule IDs. It was not run. All 19 Reviewer remediation tests passed on an in-memory projection. Altering the target, aspect or basis independently failed SD-013. The preview still changes only `general_rule_id` on those five rows. The live graph still has five findings. This resolves the test contradiction. Identifying the specific superseded claim when several share a target remains a separate design issue.

**F2 and F3.** The retrieval module loads in an isolated Python process without importing the Builder package first. Contradictory supporting tiers now fail in either order. Explicit source conflicts remain visible for enabled books.

**F4 · Release checks.** Stage the approved graph, `assertion_evidence.jsonl`, Core `edge_passage_links.jsonl` and `edge_link_report.json` together. Rebuild with `retrieval.py build` and `jsonl/link_edges.py` in the staged release. Verify ten SD primaries, CS1 support for all ten, 1,397 Core links and exact reproduction before publishing the release as a unit. The commands alone do not provide a multi-file transaction. If the separate table split is approved, update the two 737-node expectations in [REPLAY-01 and EXP-01](../tooling/reviewer/tests/test_november6_audit_regressions.py) to 742 in that release. Individual engine calls still replay SD and CS1. Batch validation can reuse one verified snapshot.

**Follow-up checks.** All 312 tests in the rerun passed. These comprised 70 common tests (14 remediation), 160 Builder tests, 47 Integrator tests (invariants and vocabulary) and 35 Reviewer tests. The original 18 Integrator operations tests are counted only in the Round 1 totals below. The two published Core files and the saved preview reproduced byte for byte. All four books replayed successfully. The graph and passage schemas passed again.

## First implementation

The Builder, Integrator and linker now use the [same Shadowdark key](../tooling/common/shadowdark/assertions.py). It preserves the published linker’s v1 normalization and ID encoding. All 1,809 rows agree, with zero duplicates and all 1,393 published Core link IDs preserved. DEC-2026-0111 approves this policy for Shadowdark.

The new [lookup tool](../tooling/common/shadowdark/retrieval.py) reads [41 evidence records](../rulesets/shadowdark/cross-book/assertion_evidence.jsonl) for ten shared tiers. It verifies 21 list entries and 20 descriptions against SD and CS1. One description conflicts with the lists. The tool reports that conflict for Shapechange when SD is enabled. Class access comes from the enabled books’ lists. For the five ambiguous tables, the tool follows the book of the incoming relationship on the second hop. Direct queries against the old graph can still cross activities.

| Check | Current graph queried directly | New lookup against current graph |
|---|---|---|
| Shared tiers found in SD / CS1 / both | 5 / 5 / 10 | 10 / 10 / 10 |
| Sea and desert wind results with both books enabled | 10 each | 6 at sea, 4 in the desert |
| Carousing rewards reachable from gambling / pit fighting | 4 / 4 | 0 / 4 |

The [existing retrieval engine](../tooling/builder/src/adnd1e_builder/rules_retrieval.py) exposes these checks through `query_shadowdark_shared_tier(spell_id, books)` and `query_shadowdark_table_paths(start, books)`. Load this repository’s Shadowdark canonical graph first. The engine checks the loaded edges against the evidence snapshot. These methods cover shared tiers and two-hop paths via tables. Other callers that join the CSV directly still need the same protection.

**Proposed graph changes.** The [review file](SHADOWDARK_REMEDIATION_PREVIEW.json) records the original and proposed values for five shared tiers, Round Shield and five overrides. The [preview](../tooling/common/shadowdark/preview_remediation.py) has no apply mode. The proposal preserves every assertion ID, moves the five remaining shared tiers to Core with CS1 evidence retained, limits Round Shield to CS3 and reduces invariant 19 findings from five to zero. Core and optional totals would change from 1,354 / 455 to 1,358 / 451. The Core linker would still flag 222 citations. No canonical graph, registry, source passage or published Core link has changed. Graph edits require an approved update bundle.

**Independent checks.** From the repository root, run the following with Python and PyYAML available. Check the existing evidence before using the tool’s `build` command, which replaces the evidence file.

```sh
python3 -B tooling/common/shadowdark/retrieval.py check
python3 -B -m unittest discover -s tooling/tests -p test_shadowdark_remediation.py -v
python3 -B tooling/common/shadowdark/preview_remediation.py | diff -u reports/SHADOWDARK_REMEDIATION_PREVIEW.json -
python3 -B tooling/common/shadowdark/retrieval.py tier spell_shapechange --books SD CS1
python3 -B tooling/common/shadowdark/retrieval.py paths rule_travel_in_the_sands --books CS2 CS3
python3 -B tooling/common/shadowdark/retrieval.py paths rule_wizards_and_thieves --books SD CS2
```

Expect no preview diff, one tier 5 result with the Core header conflict, four desert wind paths alongside three temperature paths and no gambling path to carousing. The [tests](../tooling/tests/test_shadowdark_remediation.py) also check the opposite paths, run all 11 edits through the Integrator’s update checks in memory and repeat all 30 tier lookups with the proposed primary citations.

**Round 1 validation record, 15 December.** All 1,162 passages passed source replay and schema validation. All 1,809 live edges and the 1,809 edges in the 11-row preview passed the edge schema. The graph export matched both canonical CSVs. The 14 audited inputs covering data, registries, constitution and schemas retained their original hashes. The preview reproduced byte for byte.

| Focused tests | Passed |
|---|---:|
| Common tests, including 11 remediation tests | 67 |
| Builder tooling audit, duplicates, migration and Shadowdark ancestry | 160 |
| Integrator invariants, operations and vocabulary | 65 |
| Reviewer remediation and November 6 regressions | 35 |
| **Total** | **327** |

**Broader test runs.** The full Builder run lacked Pandoc. All 150 errors were in the two affected suites, which passed on rerun with temporary Pandoc 3.9 (86 passed, one skipped). Two Builder failures reproduced on an unmodified copy of commit `457494c`. Those tests assume Basic D&D has no canonical graph and an empty registry. The Integrator test `test_an_unrelated_packets_review_is_never_history` also fails there because three AD&D reviews are unreadable where it expects one. The full Integrator run was stopped during the AD&D tests. The focused checks above passed. These results cover the implementation and preview only. AGY signed off on the follow-up. Independent approval of the migration GUP remains open.

## Audit baseline and remaining work

Start with two ways the graph can give a wrong answer even when its citation is valid. **Filtering to one book hides spell tiers. Combining books joins unrelated tables.** Preserve the evidence for each book and test both problems before expanding the graph.

| Order | Work | How to tell it is done |
|---|---|---|
| Before migration | [Align assertion identity](#align-assertion-identity-before-migration) | Builder, Integrator and linker agree on which rows express the same fact. Existing links remain traceable. |
| 1 | [Keep book and activity context](#1-keep-book-and-activity-context) | Each book can supply its own spell tiers. Travel and gambling queries stay in the right activity. |
| 2 | [Repair graph integrity and resolve source conflicts](#2-repair-graph-integrity-and-resolve-source-conflicts) | Registry identities, optionality and override fields reconcile. Disputed source text has a recorded disposition. |
| 3 | [Correct citations and graph rules](#3-correct-citations-and-graph-rules) | Citations reach the right evidence and rule conditions survive retrieval. |
| 4 | [Review missing mechanics](#4-review-missing-mechanics) | Test eight priority groups for missing graph paths. Use passage retrieval for the other ten unless a test demonstrates a gap. |

**Scope.** Shadowdark only. SD means Shadowdark Core. CS1, CS2 and CS3 mean Cursed Scrolls 1–3. The audits covered 1,162 passages, 737 canonical nodes, 1,040 registered nodes and 1,809 relationships. All relationships received citation checks. Semantic review covered selected mechanics. A citation match alone cannot establish that an answer is complete.

| Book | Passages | Relationships | Core status | Optional status |
|---|---:|---:|---:|---:|
| SD | 733 | 1,393 | 1,354 | 39 |
| CS1 | 162 | 147 | 0 | 147 |
| CS2 | 127 | 149 | 0 | 149 |
| CS3 | 140 | 120 | 0 | 120 |

**How to use this plan.** The references retain AGY’s A01–A09 and Codex’s C, S, G, D and M identifiers. Row numbers refer to the [audited edge CSV](../rulesets/shadowdark/canonical/edges_master.csv) with its header on line 1. Once that file changes, locate a relationship by its endpoint IDs, type, aspect and condition. For a missing relationship, the cited rows provide context.

## Align assertion identity before migration

**A08.** Capture the failing book-filter and table-path cases in step 1 now. Align identity **before the first canonical change**, including changes to shared tiers. Evidence links depend on stable assertion IDs.

- [x] Use one Shadowdark implementation of the [five-field key](../rulesets/shadowdark/governance/constitution.md) in the [Builder](../tooling/builder/src/adnd1e_builder/duplicates.py), [Integrator](../tooling/integrator/src/adnd1e_integrator/invariants.py) and [linker](../tooling/common/shadowdark/jsonl/link_edges.py). Only `ALTERNATIVE_TO` is symmetric. Keep book and citation fields outside the key.
- [x] Compare the five fields before hashing. Originally the Builder and Integrator differed on 44 rows. The linker’s normalized fields differed from the Integrator on 34 rows and from the Builder on 13. These sets overlap. All three yielded 1,809 distinct keys. Tests cover case, punctuation, whitespace, reversed endpoints and meaningful qualifiers such as day versus night.
- [x] Require zero differences across the three implementations and zero duplicate keys on the baseline. A citation-only edit must preserve identity. Verify all 1,393 existing Core link IDs. If the agreed normalization changes IDs, version the encoding, map old IDs to new ones and rebuild dependent links together. Reject collisions and orphaned evidence.

## 1. Keep book and activity context

### Shared spell tiers · A03, G01

Each of the ten shared spells has **one** tier relationship in the full graph. A filter on the relationship’s book hides five tiers in SD alone and the other five in CS1 alone. The two lists agree on all ten tiers. Shapechange has a separate description conflict.

**Storage policy approved in DEC-2026-0111.** Keep the 18-column CSV and one tier assertion per spell. Use SD as the primary citation with Core status for all ten shared tiers. Move only the five currently sourced to CS1 and verify the other five. Preserve the p. 70 conflict on Shapechange. Apply this rule only to shared tiers supported by both lists.

1. Keep the current Core-only `edge_passage_links.jsonl` contract intact. The linker checks one SD source directory and emits one record per SD edge. The separate ruleset-level `assertion_evidence.jsonl` follows the proposed [AssertionEvidence model](../SPANNER_GRAPH_CONVERSION_REVIEW.md).
2. Within a versioned snapshot, key each evidence record by ruleset, assertion ID and passage ID. Record source, book, page, section, optionality, primary status and whether the passage supports or conflicts with the claim. Require one primary record matching the canonical citation. Retain all supporting SD and CS1 passages, including multiple lists in one book. Validate each passage against its own book and source. Pin the graph and passage hashes.
3. For book-scoped retrieval, select supporting evidence from enabled books **before** filtering out assertions. Join to the full assertion set by ID, return each assertion once and cite enabled evidence only. Keep conflicting evidence visible for the selected books. Preserve separate class membership, duration and other book-specific rules.

**Book filtering.** Each number counts how many of the ten spells returned a tier. The second row simulates a change to the primary citations alone. The third row uses the new lookup.

| Lookup | SD alone | CS1 alone | Both |
|---|---:|---:|---:|
| Current CSV filtered by book | 5 | 5 | 10 |
| All primary citations moved to SD, CSV filtered first | 10 | 0 | 10 |
| Enabled evidence selected first, results grouped by assertion | 10 | 10 | 10 |

**Regression cases**

| Spell | Listed tier | SD list page | CS1 list page | Current tier row | Filter losing the tier |
|---|---:|---:|---:|---:|---|
| Alter Self | 2 | 52 | 24 | 1136 | SD only |
| Augury | 2 | 51 | 24 | 1148 | SD only |
| Charm Person | 1 | 52 | 24 | 1175 | SD only |
| Dimension Door | 4 | 53 | 24 | 1212 | SD only |
| Divination | 4 | 53 | 24 | 1222 | SD only |
| Invisibility | 2 | 52 | 24 | 1296 | CS1 only |
| Polymorph | 4 | 53 | 24 | 1363 | CS1 only |
| Scrying | 5 | 53 | 25 | 1409 | CS1 only |
| Shapechange | 5 | 53 | 25 | 1418 | CS1 only |
| Speak with Dead | 3 | 51, 53 | 24 | 1437 | CS1 only |

- [x] Run all ten lookups in SD alone, CS1 alone and both together. Each of the 30 cases must return one listed tier with a citation from an enabled book. Keep the Shapechange warning visible when Core evidence is in scope.
- [x] Verify that SD alone never grants Witch access. CS1 alone must cite Witch membership from its own list. The combined graph must retain one tier per individual spell.

### Five table identities · G02, G03

| Evidence | Incorrect path to test | Expected behavior after repair |
|---|---|---|
| `tbl_wind` · CS2 p. 32 and CS3 p. 38 · rows 994, 1102, 1712–1721 | Following 1102 then 1714 takes desert travel to a sea hazard. | A roll of two yields a desert sandstorm or a sea tempest according to the travel activity. Day and night results come from the same table. |
| Low, mid, high and epic stakes · SD p. 95 and CS2 p. 21 · rows 1125–1128, 1571, 1587, 1603, 1614, 1631–1634 | Following 1127 then 1603 gives a gambling game a pit-fight carousing reward. | Wizards and Thieves uses its gambling stakes. Pit fighting uses its bout rewards. Test all four stakes in both activities. |

- [x] Test valid and forbidden paths with all supplements enabled. The second hop through these tables now respects the originating book. A book filter alone cannot protect this case.
- [ ] Have the Architect review the separate `table_split_proposal` in the [preview](SHADOWDARK_REMEDIATION_PREVIEW.json). It replaces five ambiguous IDs with ten activity-specific IDs. None of the proposed IDs collide with existing nodes. The proposal records all 24 old and new assertion IDs. An in-memory join with the proposed IDs yields the same four sets of paths as the lookup tool. These changes are excluded from the 11 row repairs and their projected counts. Any approved split must migrate links and evidence with the affected assertions.

## 2. Repair graph integrity and resolve source conflicts

### Graph and registry checks

| References | Evidence and action | Acceptance test |
|---|---|---|
| C02, A05 | Round Shield row 568 says SD p. 38, Core. Align it with the armor table on CS3 p. 20 and optional rows 569–571. | SD alone excludes the item. Enabling CS3 returns all four related claims with CS3 evidence. |
| D01, G10 | Rows 729, 854, 903, 1043 and 1077 are `OVERRIDES`. Each copies the target into `general_rule_id` on pass 1. The general rule register is empty. Clear unsupported values through review and preserve the supersession basis. | The Integrator returns zero invariant 19 failures. Row 1043 remains an optional reroll within the Core Stats passage on p. 15. When optional rules are disabled, omit the reroll. Otherwise label it optional. |
| A01, A02, D03 | All canonical endpoints resolve. Two IDs are absent from the registry. `item_weapon` has 41 references across SD (30), CS2 (9) and CS3 (2). `spell_control_water` has five. Reconcile the water identity with the source decision below. | Every canonical ID resolves in the registry. Verify all 46 references and preserve historical mappings. Review the 305 registry-only IDs before considering any removal. |
| A08, D02, D03 | Reconcile 256 shared-node degree differences and three registry label differences for `monster_rat_giant`, `monster_snake_giant` and `rule_d6_decider`. Separately, 93 endpoint labels on 90 edges differ from canonical labels. Nine display raw spell IDs. | Recompute degrees where the registry is intended to mirror the graph. Join by ID, preserve approved aliases and remove raw IDs from display labels. |

### Source decisions · A02, A04, S01–S05

Ask the source steward to check the original Core pages against the Markdown. Record the evidence and disposition for each conflict. Until a decision is available, retain both citations and identify the disagreement in answers. JSONL replay establishes fidelity to the supplied Markdown only.

| Issue | Evidence to reconcile | Rows |
|---|---|---|
| Control Water · S04 | Lists on pp. 51 and 53 and the table on p. 289 name Control Water. The water effect on p. 57 is headed Control Weather. The registry records degree 2 for `spell_control_weather`, which has zero canonical edges. | 1194–1196 cite p. 54. Check 863 and 667 when resolving identity. |
| Sending · S01 | Wizard tier 3 on pp. 53 and 289. The p. 70 header says Wizard tier 5. | 1413 |
| Shapechange · S02 | Wizard tier 5 on the p. 53 list, with tier 5 also on p. 289. The p. 70 header says Priest tier 1. CS1 pp. 25 and 36 support Witch tier 5. | 1417–1418 |
| Shield of Faith · S03 | Priest tier 1 on p. 51. The p. 70 header says Wizard tier 3. The random Priest list on pp. 40–41 corroborates membership. | 1420–1421 |
| Judgment / Judgement · S05 | List on p. 51 and description on p. 63 agree on class and tier. Preserve both spellings for search. | 1298–1299 |

- [ ] Verify the duration and range fields on p. 70 independently. Preserve unresolved evidence if the printed source itself conflicts. After any approved source correction, regenerate the affected JSONL and links, replay the source and rerun the book-filter tests.

## 3. Correct citations and graph rules

### Citation worklist · A07, C01–C05, G11

**273 locator issues** comprise 218 Core rows and 55 supplement headings. The five p. 70 conflicts bring the combined screen to **278 distinct rows**. The Core subtotal including conflicts is **223**. These counts overlap with earlier work, including Round Shield and Control Water. Count each row once.

| Set | Rows | Action |
|---|---:|---|
| SD p. 38 equipment · C01, C02 | 143 | The cited page contains character names. Review the 142 Core candidates individually and handle Round Shield in step 2. For rows 605 and 679, p. 282 supports item type and p. 49 supports use. |
| SD p. 54 spells · C03, S04 | 69 | Resolve 66 against named descriptions and three through the Control Water review. Preserve the seven valid p. 54 matches outside this set. |
| SD adjacent pages · C04 | 6 | Move rows 236, 1178, 1183 and 1184 from 57 to 56. Move 759 and 865 from 59 to 58. |
| CS1 Witch headings | 46 | Keep the cited pages. Ten rows use Witch Spell List on pp. 24–25. The remaining 36 use named descriptions under Spells on pp. 26–38. Replace the generic WITCH SPELLS label with the actual supporting heading. |
| CS2 table headings | 9 | Keep p. 17. Use NEW WEAPONS TABLE for rows 1737, 1739, 1771, 1774, 1777, 1781, 1789, 1792 and 1807. |
| CS3 heading issues | 0 | Preserve valid citations. Review the evidence strength of the two casting claims below separately. |

- [ ] **C05.** For access and casting checks, cite the class rules for Witch (211, 1481, CS1 pp. 14–15) and Seer (194, 1411, CS3 pp. 12–13). Retain lists for membership. These four suggestions fall outside the 278.
- [ ] **G11.** Check whether Core explicitly classifies Campfire (353, p. 86) and Mithral (478, p. 36) as generic gear. A name match alone cannot establish the category.
- [ ] Recheck all 278 rows against the [edge evidence](codex-shadowdark-audit-2026-12-15/edges.csv) and [supplement heading evidence](shadowdark-audit-comparison-2026-12-15/evidence.json). Record each outcome as corrected, retained with evidence or awaiting a source decision. No row should disappear from the review solely because its page now matches.

### Authority and taxonomy

- [ ] **A06, D04.** Review [all 38 ability IDs](codex-shadowdark-audit-2026-12-15/abilities.csv) against the [November taxonomy audit](../audit.11.09.2026/2026-11-09-shadowdark-node-taxonomy-audit.md). Distinguish six primary attributes, 24 class features, six ancestry traits and Dark-Adapted as a monster trait (SD p. 189). For Stat Modifier (SD p. 15), prefer a derived quantity if the node represents the value. Use a rule if it represents the calculation. Confirm with the Architect and preserve existing relationships. Test that excluding class features keeps primary stats reachable.
- [ ] **A08, D05, D06.** All 416 supplement relationships are optional. The [book registry](../rulesets/shadowdark/registries/books.yaml) still marks their authority pending. Have the steward confirm their authority. Reconcile constitution §2.4 with the 66 Witch and Seer casting classifications and 169 equipment category rows. Record the decision before extending this pattern to more books.

### Direction and conditions

Test each positive case alongside a case where the effect must stay inactive. Preserve numerical details in the passage under the current graph rules.

| ID and row | Rule to verify |
|---|---|
| G04 · 733 | CS3 p. 21 uses boat HP to determine passenger capacity. Model HP as the input to capacity. |
| G05 · 790 | CS2 pp. 28–29 call for morale on the first wound to a susceptible mount or rider. The Desert Rider mount on p. 10 never spooks. |
| G06 · 55 | Last Stand expands the normal recovery range. Compare CS2 p. 12 with SD pp. 78 and 89. A qualifying roll below a natural 20 must work. |
| G07 · 71 | CS3 p. 10 requires an action to adopt Shield Wall. Carrying a shield alone cannot activate it. |
| G08 · 70 | Relentless depends on a successful Constitution check, CS2 p. 12. Row 44 addresses advantage on that check. |
| G09 · 964 | CS2 p. 27 uses level and living status to determine eligibility. Review the direction against the level inputs in rows 236–247. |

## 4. Review missing mechanics

**A09. Add an edge only when a required graph traversal fails.** State the starting node, expected destination and book scope. Test the current path and the passage-based answer. If a direct lookup gives the complete rule and no cross-rule query needs the relationship, keep the detail in the passage. For a missing path, document the failing query and supporting passage before proposing the smallest change. Retest the path and a case where the effect must stay inactive.

The graph has 141 individual spell nodes for 151 descriptions, plus four spell families. Only classification relationships exist for 9 SD, 38 CS1 and 20 CS3 spell entries. All 283 monsters have registry entries. Eleven Core monsters have graph relationships. Of 97 Core magic items, 95 have mechanical links. Review Mirror of Mischief and Potion of Forgetfulness for intended coverage. The 32 named class and ancestry terms found by AGY have incident edges, which can still omit their effects.

### Eight priority groups for graph tests

Test progression first, then Focus, then the three effect groups. These are candidates for review. The test determines whether each needs a new relationship.

- [ ] **Progression.** Starting from each class, reach the correct spell family and its own spells-known table. Compare Knight and Witch at the same level. Check the Seer path in both directions.
- [ ] **Focus.** Starting from Focus, enumerate the eligible spells in each enabled book. Compare the result with the 22 cases below and the existing Core links. Keep spell duration specific to the book.
- [ ] **Effects.** Starting from death, HP recovery or luck tokens, find the relevant spells and features. Check conditions in the linked passage, including hearing, a qualifying hit and the distinction between earning and spending a token.

| ID | Evidence | Expected answer or behavior |
|---|---|---|
| M02 | CS1 pp. 10–11 · 10, 159–162 | The Knight of St. Ydris can access Witch magic according to its own progression. |
| M03 | CS1 pp. 10–11, 14–15 | Knight and Witch spells-known tables retain different starting levels and tier ranges. |
| M04 | CS3 pp. 12–13 · 194, 271, 1017, 1411 | The Seer progression connects to the class and its known spells. |
| M16 | CS1 pp. 27–38 | Check the 15 Witch spells below against Focus on SD p. 50. |
| M17 | CS3 pp. 31–35 | Check the seven Seer spells below against the same rule. |
| M01 | SD p. 67 · 242, 1367–1369 | Power Word Kill includes the outcome for an eligible target that hears the word. |
| M06 | CS2 p. 12 · 165, 1636 | Flourish restores HP on a qualifying hit. The answer includes the healing effect as well as access. |
| M07 | CS3 pp. 12–13 · 192–193, 1667–1668 | Omen can earn a luck token after a check, subject to its cap. Destined affects the roll when one is spent. |

**Focus test set.** The [spell index](codex-shadowdark-audit-2026-12-15/spells.csv) includes the list and description evidence. Retain Scrying’s existing shared link. Keep Shapechange separate from these 22 cases.

- **CS1** — Beguile, Broomstick, Cacklerot, Cat’s Eye, Fog, Glassbones, Hypnotize, Nightmare, *Oak, Ash, Thorn*, Pin Doll, Puppet, Spidersilk, Swarm, Void Stare and Witchlight.
- **CS3** — Cast Out, Chant, Hallucinate, Soulbind, Wolfshape, World Serpent and World Tree.

### Ten groups deferred to passage retrieval

Use the cited text for these answers. Reopen a group if a required query cannot reach the evidence. Retain M18 as a book-isolation test in step 1 even while its mechanics remain in the passages.

| ID | Evidence | Expected answer or behavior |
|---|---|---|
| M05 | CS1 p. 12 · 64–69, 203–204 | Patron choice determines the boon table. Preserve withholding and the alternative talent roll. |
| M08 | CS3 p. 10 · 188 | Seafarer affects navigation and crewing checks. |
| M09 | CS3 pp. 10, 17 · 61–63, 187 | Old Gods returns the chosen benefit and the rest boundary. |
| M10 | SD p. 114 · 199, 755, 769 | Trap access includes characters trained in tinkering as well as Thieves. |
| M11 | CS2 pp. 28–29 · 928 | Pushing a mount includes the check, increasing difficulty and possible loss of next-day travel. |
| M12 | CS3 pp. 21, 38 · 731, 733, 1714 | Capsizing and depleted boat HP can initiate sinking independently of wind. |
| M13 | CS1 p. 31 · 1245–1246 | Finger of Death includes eligibility, the effect and failed-casting consequences. |
| M14 | CS1 p. 32 and CS3 p. 34 · 1339–1340, 1453–1454 | Moonbeam and Thor’s Thunder both reach their direct damage effects. |
| M15 | CS3 p. 35 · 1488–1489 | World Serpent distinguishes ordinary and critical damage changes. |
| M18 | SD p. 70 and CS1 p. 36 · 1416–1419 | Preserve the recorded fixed duration in Core and Focus in CS1 separately pending verification of the Core header. |

## Implementation and verification

Begin with the identity checks and regression cases above. Route identity or schema decisions to the Architect and disputed text to the source steward. Use the existing Analyst → Builder → Reviewer → Integrator process for approved corrections. Only the Integrator changes canonical files.

For each integrated change, record the affected IDs, before and after evidence, test results and unresolved questions. Validate affected passages against their incoming Markdown, run the passage and edge schemas, rerun graph invariants and compare CSVs with the graph export. Regenerate affected links and check the retrieval cases above. Compare counts to the baseline and explain intentional changes.

**Evidence and corrections.** This plan consolidates the [AGY audit](SHADOWDARK_JSONL_GRAPH_AUDIT_AGY.md), [Codex audit](codex-shadowdark-audit-2026-12-15/README.md), [comparison](shadowdark-audit-comparison-2026-12-15/README.md) and [work log entries 020–022](../WORK_LOG.md). All nine input hashes in [AGY’s JSON](shadowdark_jsonl_graph_audit_agy.json) agree with the [verified snapshot](codex-shadowdark-audit-2026-12-15/inputs.sha256). Use those hashes in place of the three inconsistent AGY Markdown values for the node registry, canonical nodes and graph export.

The reconciled count is 273 locator issues. CS3 Valkyrie rows 1463–1464 refer to the spell on p. 35, distinct from the monster on p. 47. The actual graph IDs for Turn Undead and Pit Fighting are `spell_turn_undead` and `rule_pit_fighting`. The [comparison evidence](shadowdark-audit-comparison-2026-12-15/evidence.json) preserves the row sets and exceptions for follow-up.
