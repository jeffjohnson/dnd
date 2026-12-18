# Passage ingestion and independent validation

[ADR-0002](../adr/ADR-0002-independent-passage-validation.md) governs new passage work. Use the [passage contract](PASSAGE_JSONL.md) and common passage schema. This workflow is independent of the one-packet graph relay.

## Scope and ownership

Use one registered ruleset, book, exact source edition and revision per submission. Resolve them from book metadata and the ruleset registries. A whole-book task has no graph packet ID. Preserve any existing source packet IDs on passages. Never invent an ID to satisfy a graph tool.

| Stage | Owner | Next action |
|---|---|---|
| Registered Markdown or schema-defined XML | Source steward | Supply exact source and applicable schema |
| Structure manifest, candidate JSONL and conversion report | Ingestor | Request independent validation |
| Corrections required | Validator | Return findings to Ingestor for a successor revision |
| Approved passage release | Validator | Provide the release record to the Analyst and retrieval consumers |
| Passage selection and GUR | Analyst | Start the normal graph relay when eligible |

The Ingestor and Validator must be different actors for a submission. Switching role names in the same session does not establish independence. Keep actor identity and revision in each record. Neither role approves or edits graph artifacts. Graph Reviewer approval cannot substitute for Validator sign-off. Integrator retains exclusive canonical graph ownership.

## Manual artifact exchange

Use the [ingestion CLI](../tooling/common/ingestion/README.md) and the schemas for the [Document Structure Manifest](../schemas/common/document-structure.schema.json), [conversion report](../schemas/common/passage-conversion.schema.json) and [Validator record](../schemas/common/passage-validation.schema.json). The record pins all source inputs through its structure checksum. Coverage refers to the supplied inventory. The Validator must independently establish whole-book completeness.

Under `books/<ruleset>/<book>/jsonl/`, use the following paths for new work. All published files are append-only. Record repository-relative paths and SHA-256 checksums of exact bytes. Keep all input and output paths in the resolved scope.

- `candidates/<source-id>/rNN/structure.json` records identity, revision, predecessor, source inventory, format, checksums, schema and converter versions, producer and ordered section boundaries. Include stable section IDs, headings, unit types, precise source locators, page evidence, split or join rules, explicit exclusions with reasons and optionality evidence. Cover every input span exactly once or explain the overlap.
- `candidates/<source-id>/rNN/passages.jsonl` contains the reproducible candidate. For adoption of an existing file, pin an immutable copy of its exact bytes. Preserve the existing file.
- `candidates/<source-id>/rNN/conversion.json` binds the manifest and JSONL checksums, generation command, tool versions, passage counts by type, coverage, exclusions, validation results and unresolved findings. Publish this last to signal a complete submission.
- `validations/<source-id>/rNN.json` records the independent actor, scope, candidate revision, paths and checksums of all components and inputs, independent commands and results, counts, findings with locators, and disposition. Use `changes_requested` or `approved`. An approved record is the release manifest for those exact bytes. No second copy or mutable latest pointer is required.

Hand off the record path, checksum, role, scope and requested action manually. Recheck all pins before acting. A missing or ambiguous revision, stale checksum, unresolved defect, incomplete replay or self-review prevents publication. Corrections use a new candidate revision and a new validation. A pending revision cannot silently supersede a signed version. Flag discovered defects to consumers and suspend use of affected bytes until resolved.

## Source checks

For Markdown, follow SOURCE_MARKDOWN.md and run the registered converter and full replay against the original source directory.

```sh
python3 tooling/common/validate_passages.py <passages.jsonl> --source-dir <source-directory>
```

For XML, pin the supplied schema and verify schema conformance, element paths or IDs, namespaces, reading order and source replay using a compatible adapter. If the format lacks an approved adapter or replay support, record the gap and refer it to Architect. Never represent an unsupported XML conversion as verified Markdown.

Review section and passage boundaries, omissions, duplicate spans, heading hierarchy, tables and lists, page anchors, optionality, exact prose and citations. Check ID uniqueness and stability, parent and neighbor links, cross-references, source hashes and coverage. Document evidence for exceptions. Preserve source ambiguity and route source defects to the steward. Refer contract questions to Architect.

## Consumer boundary

For new JSONL-first work, Analyst verifies the signed release and builds one logical analysis packet. Pin the validation path and checksum, JSONL path and checksum, ruleset, book, source, packet ID, ordered primary passage IDs and separately listed context IDs. Resolve every ID exactly once. Preserve passage provenance with each recommendation in the packet evidence or supported GUR fields. Context alone does not authorize extraction outside the packet. Never repurpose a passage's source `packet_id` as an analysis packet ID.

Follow existing claim, revision and single-packet rules. No approval automatically starts another packet. Builder and Graph Reviewer must be able to replay cited evidence from the same release. If existing packet tooling cannot carry that provenance, stop at the boundary and report the gap to Architect. Existing raw packet lineages continue under their original contracts. Never rewrite history or create a second GUR for already processed evidence solely because the source format changed.
