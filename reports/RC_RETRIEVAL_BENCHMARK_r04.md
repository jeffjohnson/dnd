# Rules Cyclopedia r04 retrieval comparison

On 2026-12-28 all 23 cases agreed in five modes over ten measured runs each (1,150 comparisons plus warmups). The [independent approval](../books/basicdnd/rc/jsonl/validations/rc-steward-intake/r04.json) follows corrections to r02 and r03. The [machine report](RC_RETRIEVAL_BENCHMARK_r04.json) includes source and release pins, result counts and individual timings. [Reproduction instructions](../local-rag/README.md#rules-cyclopedia-r04) use the local test database.

| Retrieval method | Overall ms | 14 structured lookups ms | 9 phrase counts ms |
|---|---:|---:|---:|
| LadybugDB, open connection | 1.063 | 0.808 | 14.048 |
| LadybugDB, open and close per query | 14.233 | 13.771 | 25.624 |
| XML, parsed tree in memory | 2.984 | 2.723 | 60.374 |
| XML, read and parse per query | 68.306 | 61.246 | 119.478 |
| XML, stream from file per query | 77.575 | 76.059 | 134.913 |

Times are medians of case medians after one warmup per case and mode. Opening LadybugDB for each lookup cost more than searching a resident XML tree overall. Keeping the database open gave the best overall time. XML streaming releases each direct book child after reading it. All file modes allow OS caching, so these measure application reopen or reread costs, not physically cold storage. The reference tree used to compute expected answers sits outside the timed streaming and reopen operations. No memory footprint, network, MCP or LLM costs were measured.

The XML reference uses ElementTree directly, without the converter. Structured lookups compare spell tradition, level, page, range, duration and effect, selected monster stats and pages, three tables including headers, original text and rationale for three errata, and an absent spell. Phrase searches count occurrences in corrected text excluding the print registry. They do not establish ranking or semantic completeness.

Full readback checked all stored properties and relationship multiplicities against the release, including both raw JSONL records for each of 2,217 passages. Independent XML comparisons checked all 201 spell identities with tradition, level and reversibility, 314 monster names, 510 errata definitions and 795 uses with element and corrected text. The Validator also checked all 5,655 source blocks. Nineteen image-only placeholders have no searchable text. This establishes fidelity to the supplied source within these checks. Future rules extraction requires separate review.
