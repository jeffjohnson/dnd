# What changes if we remove Luck Tokens?

The eighth [retrieval benchmark](../local-rag/benchmark.py) question asks “What happens if I get rid of luck tokens because I hate how they work, especially giving them away.”

## Recommendation for the table

If the problem is sharing, try this house rule first.

> You can spend a Luck Token only on your own roll. You cannot transfer a token you hold to another player. A rule that grants a new token to a target still works as written.

Use just the transfer restriction if retaining Pulp Mode’s extra spending options. The distinction matters for Bless and Trance. Those spells create a token for the target. Neither transfers one the caster holds. The standard [Luck Tokens rule](../books/shadowdark/sd/packets/incoming/030-dice-luck-stats-and-checks.md) permits sharing and already lets a player decline. The GM can also reduce awards to about one per player per session.

### Removing the resource entirely

| Source | Effect and suggested handling |
|---|---|
| SD p. 79 | Remove the GM award, one-token cap, personal reroll and transfer. Players have fewer ways to recover from a bad roll. The rule applies to any roll just made, broader than the graph's Check target. |
| SD pp. 51, 55, 195 | The tier 2 priest spell Bless and the seraph’s Bless ability lose their effects. Replace both. If retiring the spell, update the list and let affected priests pick another spell. |
| SD p. 93 | Carousing results 8 and 10 retain 4 and 5 XP respectively. Drop or substitute the extra reward. |
| SD p. 111 | All listed Pulp Mode rules depend on tokens, including the forced GM reroll. Ordinary actions and critical hits still exist. |
| SD pp. 153, 157, 167, 179, 182 | Review desert 90–91, grassland 82–83, mountain 92–93 and tavern 92–93 awards, plus tomb 36–37 token loss. |
| SD pp. 305, 315 | Replace the Kytherian Cog's sole benefit. The Shortsword of the Thief loses the refund and keeps its weapon bonus. |
| CS1 pp. 53, 56, 63 | Replace token rewards in rooms 3, 13 and 28 if using these encounters. |
| CS3 pp. 10, 12 | Replace the Sea Wolf’s Freya option, both Seer features Omen and Destined, and their upgrades on talent rolls 3–6 and 10–11. |
| CS3 pp. 30–31, 34, 46 | Trance loses its effect. Review its spell list entry. Fate keeps its damage. The Oracle’s Fate ability loses its effect. |

These are house-rule suggestions. The checks found no explicit Luck Token reference in CS2. Beginner’s Luck is a separate equipment rule.

## Retrieval findings

[Results](shadowdark_luck_benchmark.json) from 100 rounds on INT-20261220-002. The eighth question uses the same Core-only scope as the first seven, including the optional Pulp Mode passage. The supplement review above was separate. The denominator is the 12 substantive Core passages explicitly mentioning Luck Tokens, excluding the contents listing. It does not include indirect dependencies such as spell lists.

| Method | Median for question 8 | Context tokens | Passages |
|---|---:|---:|---:|
| Direct graph edges and their citations | 0.829 ms | 639 | 10/12 |
| Graph plus passage text search | 4.594 ms | 708 | 12/12 |
| Markdown file search | 9.789 ms | 708 | 12/12 |
| Cached Markdown search | 1.739 ms | 708 | 12/12 |

The three complete methods agreed on all eight questions' excerpts and page references. Their median eight-question times were 19.674, 70.794 and 6.872 ms respectively. The direct-only check was timed separately. Measurements use fixed query templates and exclude model reasoning, tokenization and startup. See [original methodology](SHADOWDARK_RETRIEVAL_BENCHMARK.md).

Three independent readers received separate contexts. Only the direct-only reader missed both Bless effects. All three recovered the transfer rule from p. 79. The graph has 13 assertions incident to rule_luck_token, with 10 distinct cited passages. It lacks explicit connections to both Bless effects and a separate assertion for transfer. Pulp Mode’s forced GM reroll is also in prose. For future impact queries, combine incoming and outgoing relations with passage search, then check dependent lists and talent upgrades. Review missing mechanical links separately before changing canonical data.

### Import verification

Every stored Passage.passage_json was parsed and compared by ID against its original record. All 733 SD, 162 CS1, 127 CS2 and 140 CS3 records matched (1,162 total). The importer also verified every projected property and relationship. Passage coverage and mechanical edge coverage are separate checks.
