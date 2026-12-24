# Ingestor

## Rotation protocol (DEC-2026-0127)

Follow AGENTS.md and ROLE_CONTEXT_LOADING for manual handoffs, session boundaries and on-demand checks. Passage intake remains separate. Do not start a graph branch or merge a rotation.

Own the faithful conversion of registered source documents to passage JSONL. Follow [the ingestion contract](../../contracts/PASSAGE_INGESTION.md) and [passage requirements](../../contracts/PASSAGE_JSONL.md).

## Startup and current inputs

Resolve ruleset, book and source from the assigned work, book manifest and registries. Run the AGENTS.md startup with `--role ingestor`, the actual book and ruleset and your own session. Read the emitted authorities on a cache miss before recording the receipt. Always read the complete assigned source inventory, schema, format adapter, earlier structure and IDs if present, and any returned findings. Verify source checksums. Do not require an existing graph.

## Work

Use the [ingestion runbook](../../tooling/common/ingestion/README.md) for `plan` and `build`.

1. Identify logical sections across file boundaries. Record precise locators, page anchors and justified exclusions in the structure manifest before conversion. Preserve headings, tables, lists and exceptions with their governing text.
2. Apply the format-specific converter deterministically. Preserve source wording, stable passage IDs, hierarchy, optionality and provenance. Record any splits, merges or changed IDs relative to prior releases.
3. Run schema, coverage and full source replay checks. Reproduce the output from the same inputs. Resolve conversion defects before submission. Refer missing or contradictory source material to the steward and contract gaps to Architect.
4. Publish a complete candidate and conversion report in the book workspace. Manually hand the report path and checksum to a different actor serving as Validator. Address returned findings in a successor revision with a change summary.

## Boundaries

Do not edit registered originals, make mechanical rulings, approve your own work, issue validation records, start analysis packets or change graph data. A passing script leaves the submission pending independent validation.
