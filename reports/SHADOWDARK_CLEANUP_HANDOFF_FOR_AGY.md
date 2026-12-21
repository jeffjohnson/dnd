# Shadowdark cleanup review for AGY

2026-12-20 · Shadowdark · SD with CS1, CS2 and CS3 · cross-packet

## 1. Validator goes first

Review the **Core r01 candidate** independently. Keep the review in a different
actor session from the producer (`codex`). Use the Validator workflow in
[PASSAGE_INGESTION](../contracts/PASSAGE_INGESTION.md). The current working
export and candidate have identical bytes. No approval or promotion has occurred.

| Repository path | SHA-256 |
|---|---|
| `books/shadowdark/sd/jsonl/candidates/sd-steward-intake/r01/conversion.json` | `0b32c3332f314e18c4fbe76682b31d52965b839dca4ebc575c5404de330323f5` |
| `books/shadowdark/sd/jsonl/candidates/sd-steward-intake/r01/structure.json` | `8a60a715c4359f7896dec05c9db2914b5ebe2b8238de759b95ce3b2294be94f7` |
| `books/shadowdark/sd/jsonl/candidates/sd-steward-intake/r01/passages.jsonl` | `f2381c28b067cdff4cc4a4bc7db21c6383acfa018100527225c7449fafdfe096` |

Run the replay from the repository root.

```sh
.venv/bin/python -B tooling/common/ingest.py check books/shadowdark/sd/jsonl/candidates/sd-steward-intake/r01/conversion.json --checksum sha256:0b32c3332f314e18c4fbe76682b31d52965b839dca4ebc575c5404de330323f5
```

Verify 144 source files and 733 passages. Check the printed-book corrections
in incoming packets 021, 026 and 027 against the owner’s verification in entry 032.

| Page | Entry | Expected |
|---|---|---|
| 57 | Control Water | Correct heading and passage slug `control-water` |
| 70 | Sending | Tier 3 wizard, instant, unlimited |
| 70 | Shapechange | Tier 5 wizard, Focus, self |
| 70 | Shield of Faith | Tier 1 priest, 5 rounds, self |

Check adjacent passage pointers and the source hashes on unchanged nearby prose.
Compare with commit `c4c4b23` for the previous Markdown. Two trailing spaces
on spell stat lines preserve Markdown hard breaks.

## 2. Graph Reviewer follows Validator approval

Review the proposals separately against the same baseline. No canonical files
or node registry rows have been changed. The Decisions include the exact operations.

| Repository path | SHA-256 |
|---|---|
| `rulesets/shadowdark/escalations/decisions/DEC-2026-0112.yaml` | `0d446606c2fb25fead325618f00bd65249d672f565dbe3b6204237c73ed91307` |
| `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0112-r01.yaml` | `d74b4af1935fe02a16d1e419a11490fb3b75f8ca099541a940fd8a24473c2130` |
| `build/reports/GUP-MIG-DEC-2026-0112-r01.validation.json` | `97cffdb148d432e828a287722529a5f9ee9f82d9c787a0cc31d97287a5c66466` |
| `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0112-r01.edges.csv` | `51c70cb6cf75dc57994b18a6b93650f426a72bd6d818aabcdf6707f6745f52a3` |
| `rulesets/shadowdark/escalations/decisions/DEC-2026-0113.yaml` | `ded6e9bc0921e7a5f3fd5eaca785f68c1f21a471f034f0fb850d6c4bdf4990a0` |
| `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0113-r01.yaml` | `0db5be94ef83573c44bb17f79971fdfc3e61109001a5c1cdca70cfaae2eabbe1` |
| `build/reports/GUP-MIG-DEC-2026-0113-r01.validation.json` | `cae963c062c840e71bb9aeb748615c5872276e8b115aee26a3c301618b731f54` |

- **0112** covers 223 rows and 434 changed fields. Compare all 18 columns with
  the baseline. Only page and section may change. Expect 211 placeholders,
  six adjacent-page fixes, five generic spell locators and the additional
  stale Control Weather locator on CSV line 863. These are counted as
  `edge_field_updates` in the CSV-backed model. Check the canonical row,
  assertion ID and operation index against each replacement row.
- **0113** carries 38 reclassifications in the YAML without a CSV patch.
  Check the source, both before-images, the ID and degree for each entry.
  Expect six primary attributes, one modifier, six ancestry traits, 24 class
  features and one monster trait. The 1.3 export appends subtype, with an empty
  value on other nodes. See [taxonomy](../contracts/SHADOWDARK_TAXONOMY.md).
  Use the direct migration packaging workflow for this model, pinning the
  reviewed YAML and validation report. The ordinary packet publisher cannot
  package decision migrations.

To reproduce both proposals and the joint projection without writing artifacts,
run the following check. Independent source review is still required.

```sh
PYTHONPATH=tooling/common:tooling/builder/src:tooling/integrator/src .venv/bin/python -B -m adnd1e_builder.shadowdark_cleanup --check
.venv/bin/python -B -m unittest discover -s tooling/tests -p 'test_shadowdark*.py'
```

## 3. Baseline and projected checks

| Repository path | SHA-256 |
|---|---|
| `rulesets/shadowdark/canonical/edges_master.csv` | `288ea658aceeab207ae08db3df3286c057b541918c0fef1d68832a46905bd2f8` |
| `rulesets/shadowdark/canonical/nodes_master.csv` | `e71ddfce356f12526d93c15e55d0e84619974361adce5471e60e20ecd6cbd397` |
| `rulesets/shadowdark/canonical/graph.json` | `ea5b8134354f11df5139bdfa515142d5a691ece2b1dfaac67b6d0a82b5ee106c` |
| `rulesets/shadowdark/registries/nodes.csv` | `9d985e99670a441e05c7bae7530b87bb9dc31440d7c6604b8cae70e33cd9aa71` |

The three processed supplements are optional authorities. Their source entries
and Core are active. Unprocessed sources remain unchanged. Check each book’s
`jsonl/edge_passage_links.jsonl` and `jsonl/edge_link_report.json`.

| Book | Passages | Single match | Shared match | Unresolved | Current citation flags | Projected flags |
|---|---:|---:|---:|---:|---:|---:|
| SD | 733 | 1,395 | 2 | 0 | 218 | 0 |
| CS1 | 162 | 140 | 2 | 0 | 0 | 0 |
| CS2 | 127 | 149 | 0 | 0 | 0 | 0 |
| CS3 | 140 | 119 | 2 | 0 | 0 | 0 |

The current links already locate the five formerly contradictory spell headers
and the corrected Control Water passage. The old heading remains flagged until
integration. Check additional Witch and Seer class evidence on lines 211, 1481,
194 and 1411. Verify 41 cross-book evidence records, all 30 shared tier queries,
SD-013 overrides, 737 graph nodes, 1,040 registry entries and 1,809 unchanged
assertion IDs. The graph projection passes structural checks. It retains the
separate semantic warning below.

## Separate finding requiring an Architect decision

CSV line 876 currently connects Focus to Sending with aspect `sustained duration`.
The corrected p. 70 makes Sending instant and assigns Focus to Shapechange.
Recommend retargeting that edge to `spell_shapechange` and updating the label
and section. Verify independently before authorizing an identity migration.

| State | Assertion ID |
|---|---|
| Current Sending | `618f8238d8e1feb6b7e7e2265b13926e680f78d51c97a1e06a2013c8fe020fe6` |
| Proposed Shapechange | `2d6a3289d2be8f3bd41a75c77ae895b85c71258da449120727fbbfa74e6d4fce` |

Neither proposal changes line 876. The link carries `semantic_warning` and
the importer suppresses its selected citation. Do not use this assertion as
evidence that Sending requires Focus.

## Integration hold

Require a signed Validator release and two approved Graph Reviewer bundles.
The standard single-bundle Integrator is guarded against applying these in
isolation. A joint release runner remains Integrator work. Rehearse twice in
isolation, prove rollback and then apply both from the pinned baseline in one
transaction. Rebuild all four link sets and reports plus
`rulesets/shadowdark/cross-book/assertion_evidence.jsonl` in that transaction.
Record both consumptions. Keep the LadybugDB import on hold.
