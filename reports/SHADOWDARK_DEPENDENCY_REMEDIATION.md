# Shadowdark mechanical dependency remediation

The owner made impact analysis mandatory. [DEC-2026-0115](../rulesets/shadowdark/escalations/decisions/DEC-2026-0115.yaml) applies [Constitution 1.9 §§1.1–1.2](../rulesets/shadowdark/governance/constitution.md) to Shadowdark. The [governance diff](SHADOWDARK_DEC_0115.diff) includes the version and schema changes. The [current integration](../rulesets/shadowdark/manifests/INT-20261220-002.json) remains the baseline for this review.

## First migration — Luck Tokens

Independently check the scope of direct Luck Token effects, including the optional books. The [benchmark](SHADOWDARK_LUCK_BENCHMARK.md) demonstrated why semantic coverage cannot be inferred from clean citations. The intervention is a hypothetical removal test. It does not remove tokens from the game.

| Source | Review the proposed effect | Added assertions |
|---|---|---:|
| SD 55, 195 | Priest Bless and seraph Bless each grant a token | 2 |
| SD 78–79 | General personal reroll plus voluntary transfer to a companion | 2 |
| SD 111 | Pulp Mode can force the GM to reroll | 1 |
| CS1 53, 56, 63 | Dirge, marked stalactite and shrine award procedures | 3 |
| CS3 10 | Freya choice grants a token and augments token use | 2 |
| CS3 12 | Omen supplies a token and Destined modifies its roll | 2 |
| CS3 31, 34, 46 | Fate removes, Trance grants, Oracle Fate can grant or remove | 4 |

The projected change adds 16 assertions to 1,809, retains all 13 prior incident assertions and reaches 20 distinct source passages in one hop. No assertion ID is retired. Five proposed registry additions identify the roll, transfer and three award procedures. Two existing registry identities enter the graph for the first time. Expect 744 graph nodes, 1,045 registry entries, no identity merges and no change to the two pre-existing registry gaps.

## Independent Graph Reviewer instructions for AGY

The review input is [GUP-MIG-DEC-2026-0115-r01](../books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0115-r01.yaml) with SHA-256 `455fd74c6318df8811c1c01f1f71f05b57031083d7361941ca1ffbd4f63c06e1`. Keep the [edge CSV](../books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0115-r01.edges.csv) and [validation report](../build/reports/GUP-MIG-DEC-2026-0115-r01.validation.json) together with the manifest. Both component hashes are pinned there. Independent review is pending.

1. Recheck the Decision, live hashes, registry, book authority, signed Core release and source packets. Reproduce the proposal from the root with the following commands.

   ```sh
   export PYTHONPATH=tooling/common:tooling/builder/src:tooling/integrator/src
   .venv/bin/python -B -m adnd1e_builder.shadowdark_0115
   .venv/bin/python -B -m unittest discover -s tooling/tests -p 'test_shadowdark_0115.py'
   local-rag/.venv/bin/python -B local-rag/check_luck_projection.py
   ```

   The temporary LadybugDB replay reached 12 Core, three CS1 and five CS3 passages through direct assertions. CS2 had no matching passage. Equality with the mention scan verifies retrieval of the known sources. Review the individual effects separately.

2. Independently enumerate operative effects in all four exports. Check the actual changes against source text, not only the Builder's list. Ignore the contents entry and distinguish Beginner’s Luck. Check scope, source page, direction, conditions and polarity. Exclude other effects in the same passages from this bounded migration. They remain open for review.
3. Verify the 29 coverage entries, including 13 retained assertions. Do not approve transfer as a token creation effect. Confirm that a ban on transferring a held token leaves creation by Bless and Trance intact. Check general reroll scope against the retained Check specialization. Verify the optional status of Pulp Mode and all supplements.
4. Confirm the five proposed registrations independently before packaging their six dependent additions. Check the Seraph and Oracle against the existing registry. Verify all 18 fields of the 16 rows, the operation index, and the combined projected graph. Record any corrections back to Builder.
5. After independent approval, Integrator must support these specific additions and registered activations, preserve graph 1.3 subtype and registry formats, honor the pinned baseline, rehearse twice and test rollback. Rebuild all four links and reports plus shared evidence in the transaction. Verify 41 support records and 30 tier lookups. Recheck direct traversal and every scoped assertion after publication. The disposable database remains at the old baseline until separately rebuilt.

## Corpus screening and remaining review

[Screening output](shadowdark_dependency_screen.json) records candidate names and cue line numbers for every passage. Run `.venv/bin/python -B -m shadowdark.dependency_audit` with the PYTHONPATH above. CSV line numbers are tied to the reported edge hash. Cue lines are one-based within passage text.

| Book | Passages | Rule cues without a linked assertion | Targeted effect candidates |
|---|---:|---:|---:|
| SD | 733 | 162 | 138 |
| CS1 | 162 | 42 | 50 |
| CS2 | 127 | 33 | 27 |
| CS3 | 140 | 26 | 25 |
| Total | 1,162 | 263 | 240 |

The screen checks all 737 node labels and examines each passage independently for rule language. It found 27 nodes without a literal label hit. Review alternate spellings and implicit concepts. Eight targeted patterns produced 240 candidate pairs across 185 passages. These queues overlap. A pattern may match incidental text or miss a synonym. Co-occurrence with a node in another assertion may hide a missing effect, as it did for transfer. No automated count is an estimate of confirmed omissions.

### Subsequent scopes

- **Focus.** [24 supplement descriptions](shadowdark_focus_candidates.csv) explicitly give Focus duration. Matched spell identities through classification citations or supporting evidence. Fifteen CS1 and seven CS3 spells lack a direct Focus path. Scrying and Shapechange already have Core edges. Review secondary support for those two without duplicating assertion keys. The old M18 fixed-duration assumption was superseded by the source correction and INT-20261220-002.
- **Class, spell and resource dependencies.** Reopen the [previous M01–M18 review](SHADOWDARK_GRAPH_REMEDIATION_PLAN.md) under 1.9. Include known-spell progression, Flourish healing, conditional damage, checks, rest boundaries and independent sinking triggers. M07 is covered by this first proposal. M09 still needs non-token effects. Do not blanket-approve all candidates.
- **Remaining passages.** Independently compare effects with the source, including numeric-only exclusions, mechanics with no node, and implicit and cross-book references. Retain evidence for every decision. Exhaust the candidate list and check units with no automated hits before claiming completeness.

Only the Luck Token scope has migration authority under DEC-2026-0115. Recheck subsequent scopes on the next integrated baseline before issuing another migration.
