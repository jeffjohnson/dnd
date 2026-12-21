# Shadowdark Core retrieval benchmark

2026-12-20 · [Integration INT-20261220-002](../rulesets/shadowdark/manifests/INT-20261220-002.json) · [Measured results](shadowdark_retrieval_benchmark.json) · [Runner](../local-rag/benchmark.py)

For these seven questions, keeping Markdown in memory was fastest overall. LadybugDB beat scanning files on every question and was fastest for the two list queries. Both routes produced identical targeted excerpts. Reducing the context to relevant lines saved 76.3% of tokens compared with sending whole matched sections.

## Results

Median warm retrieval and excerpt formatting in milliseconds, with targeted context tokens per question.

| Core question | LadybugDB | Markdown files | Cached Markdown | Tokens |
|---|---:|---:|---:|---:|
| Fighter Weapon Mastery | 2.486 | 9.219 | 0.348 | 55 |
| Thief Backstab | 2.510 | 9.348 | 0.287 | 51 |
| Wizard spellcasting failure | 1.419 | 10.835 | 1.153 | 216 |
| Sending duration | 1.588 | 9.648 | 0.467 | 53 |
| Shapechange forms and duration | 1.616 | 10.022 | 0.606 | 110 |
| All Core Focus spells | 1.410 | 11.746 | 1.623 | 381 |
| Giants with multiple attacks | 0.485 | 9.974 | 0.624 | 241 |
| **Seven-question suite** | **12.145** | **71.720** | **5.176** | **1,107** |

The suite median uses each round's total. One-time setup from backend import through opening the reader took 102.260 ms for LadybugDB, 3.154 ms for file search and 10.268 ms for cached Markdown. Each setup was sampled once. All readers stayed open between questions.

## Answer checks

Two isolated readers each received a question set with only one method's extracted evidence. Their answers agreed on all seven questions. Checked against the source material, the relevant facts are as follows.

1. Weapon Mastery adds one plus half the fighter's level rounded down to attack and damage with the chosen weapon type (p. 18).
2. Backstab requires hitting a creature unaware of the attack. Add one weapon die plus half the thief's level rounded down in additional weapon dice (p. 22).
3. A failed spell has no effect and becomes unavailable until a rest. A natural 1 also ends the affected Focus spell immediately and requires a wizard mishap roll for that tier (pp. 44–45).
4. Sending is instantaneous (p. 70).
5. Shapechange lasts while Focus is maintained. The caster and gear transform into a previously seen natural creature of level 10 or lower (p. 70).
6. Both methods returned the same 24 [Focus spell names and page references](shadowdark_retrieval_benchmark.json), including Shapechange and excluding Sending.
7. All seven members of the Giants family have multiple melee attacks. Cloud, fire, frost and storm have three. Goat, hill and stone have two. The latter three can instead throw one boulder, and storm can instead use one lightning bolt ([pp. 218–219](../books/shadowdark/sd/packets/incoming/099-monster-family-giants.md)).

## Interpretation and limits

- Each backend ran in its own Python process with one warm-up round followed by 100 rounds in the same seeded shuffled order. Timings exclude the interpreter launch, verification, tokenization, model calls and answer generation. Reopening Markdown files benefits from OS caching. Cached Markdown keeps the primary source text and its lowercase copy in memory.
- Seven fixed query templates supply intent and labels. This tests retrieval after question interpretation. It does not measure open-ended question routing or generalize to all rules. The first six graph queries follow selected citations from mechanical assertions. Giants uses the Giants family's parent-to-child passage links and reads attack lines. Attack counts are not modeled as mechanical edges here.
- The file reader searches 144 Core Markdown packets, excluding duplicate supporting material. All three methods agree on every matched heading and page range. Matching whole sections cost 4,674 tokens per suite. The same question-specific extraction on each backend reduces this to 1,107 tokens, including page labels. Counts use o200k_base and exclude instructions, questions, model outputs and tooling overhead.
- Sending every matched Markdown packet in full would cost 62,778 tokens across independent questions, including supporting context duplicated across packets. This is a hypothetical baseline. Neither isolated reader was sent those full files.
- For direct local lookups, cached source search is a strong baseline. For traversal, maintain an open database connection. Preserve the same targeted evidence formatting whichever backend is used. A follow-up should test previously unseen questions and include query planning and generation time.
