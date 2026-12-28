# Passage ingestion

Follow [the role and handoff contract](../../../contracts/PASSAGE_INGESTION.md). Run from the repository root with Python 3.11+ and the dependencies below. The Python package includes Pandoc. XML also requires `xmllint` on PATH.

```sh
uv venv .venv
uv pip install --python .venv/bin/python -r tooling/common/ingestion/requirements.txt
```

Activate that environment with `source .venv/bin/activate` in each shell. Use an existing configured environment if available. Every writer supplies a stable actor name. Outside Codex, add `--session-id` with the actual session identifier to each writing command and to planning. Codex reads its live thread ID. The tool compares actor names and session hashes. These are manual attestations without cryptographic identity verification.

## Ingestor

Read the book manifest, registry, original inventory and any previous findings. The following example prepares the completed Rules Cyclopedia packets. It covers part of the book. Only declare `whole_book` after checking the entire inventory against the source. The program verifies the files supplied. A person must check for missing chapters.

```sh
python tooling/common/ingest.py plan --ruleset basicdnd --book rc \
  --source rc-steward-intake --source-dir packets/completed \
  --coverage partial --actor codex > /tmp/rc-plan.json
```

Inspect the proposal before building. Check the order, page ranges, exclusions, optionality and block boundaries. For Markdown, pass `--adjustments edits.json` to plan again with a JSON array of operations. Use real IDs and reasons from the proposal.

```json
[
  {"op":"split","passage_id":"basicdnd:RC:journeys","first_block":"B0003","new_id":"basicdnd:RC:journeys:clouds","reason":"Separate weather procedure"},
  {"op":"join","passage_id":"basicdnd:RC:journeys","next_id":"basicdnd:RC:journeys:clouds","reason":"Keep the procedure with its prerequisite"}
]
```

Split at the first block of the new passage. Join consecutive passages from the same file with matching optionality. The example shows inverse operations. For adoption, add `--adopt` only when the existing unversioned JSONL should exactly match the new conversion. The original export stays in place.

```sh
python tooling/common/ingest.py build /tmp/rc-plan.json --actor codex
```

Build uses the same actor and session as planning. It regenerates the proposal and checks source replay before writing. Give the independent Validator the exact conversion report path and SHA-256 printed by build. The conversion report is written last. An incomplete directory requires investigation. Never overwrite a published file.

For corrections, plan with `--revision 2` or the next consecutive number after a reviewed revision. Reapply any desired adjustments and inspect the changes against prior findings. A pending candidate has no successor until the Validator records a disposition.

## Validator

In a different session, obtain the report checksum from the handoff and set `report_sha` to that full `sha256:...` value. Use the actual candidate path.

```sh
candidate=books/basicdnd/rc/jsonl/candidates/rc-steward-intake/r01
python tooling/common/ingest.py check "$candidate/conversion.json" --checksum "$report_sha"
python tooling/common/validate_passages.py "$candidate/passages.jsonl" --source-dir books/basicdnd/rc/packets/completed
```

The first command rebuilds in temporary storage. The second runs Markdown replay with the adjacent structure manifest present. Keep the candidate files together. Historical standalone exports retain their old separators. For XML use `check` for XSD validation and replay.

Compare the original source and candidate independently. Inspect all boundaries, page evidence, omitted material, tables, lists, cross-references and earlier defects. Write your decision using [the return example](examples/changes-requested.json) as a guide. Replace all sample values with actual observations, commands and results. Include the handed-off conversion checksum. Use `changes_requested` with located findings for defects. Approval requires `approved`, eight passed checks, an empty findings array and successful replay.

```sh
python tooling/common/ingest.py review "$candidate/conversion.json" --actor agy --decision /tmp/decision.json
```

Pass the resulting record path and checksum to the Ingestor for corrections or to consumers for an approved release. No automated notification is sent.

## Analyst and retrieval

Set `release` and `release_sha` from the Validator handoff. Use only the JSONL identified by the verified record, within its declared coverage. For retrieval, combine the header, two newlines and text at indexing time.

```sh
python tooling/common/ingest.py verify-release "$release" --checksum "$release_sha"
python tooling/common/ingest.py packet "$release" --checksum "$release_sha" \
  --packet-id "$new_packet_id" --primary "$passage_id" --context "$context_id"
```

Repeat `--primary` and optionally `--context` in reading order. Use a new packet ID matching the primary page bounds, such as `PKT-RC-004-005-journeys`. This prints a draft only. Follow the existing graph claim and provenance requirements before starting a GUR. Never reprocess completed packets simply to change format.

## Source profiles

- Put new sources under `books/<ruleset>/<book>/source/<source-id>/` and pass `--source-dir source/<source-id>`. Files sort by filename. Use zero-padded prefixes for multi-file works. Existing packet directories support flat files or `PKT-*/source.md` with packet metadata.
- Markdown supports RC, Shadowdark Core and CS1–CS3. Pandoc identifies document structure. The ruleset adapter supplies exact text and page markers. Grid tables preserve their original internal newlines. For old packets without source identity, only a unique registered default qualifies. Historical CRLF hashes must match after restoring those line endings. The manifest pins actual bytes.
- For XML, supply `--xsd book.xsd` beside the flat XML files. See [the section example](examples/book.xml) and [standalone schema](examples/book.xsd). Use UTF-8 and the XSD namespace. A book contains ordered sections with unique slug IDs, titles and explicit or inherited optionality. Each content section supplies a passage unit type, starting page and optional end page. Plain text paragraphs and Markdown tables precede child sections. Container headings remain in the heading path. External schema dependencies, DTDs, mixed content and unrecognized structures are rejected. Other XML layouts require an adapter.

## Bookset XML and client metadata

The XML reader also accepts one self-contained `urn:bookset` set with one book
and an optional final print-reference registry. Keep XML and its standalone XSD
under the registered book source. The regular plan, build and check commands
apply. The XML edition uses `bookset-xml`. The generic renderer handles structured
spells, stat blocks, families, tables, lists and print references. Add an editorial
profile like `basicdnd/jsonl/bookset.py` for book-specific hierarchy, boundaries,
word breaks and optionality. Test those decisions for each new source.

Each revision includes two files with identical ordered passage IDs.

- Use `passages.jsonl` for retrieval and graph extraction. Its text contains the
  corrected reading. No print registry, rationale or historical alternatives are
  appended to the text.
- Use `passage_metadata.jsonl` for optional client display. Join by passage ID
  within the same revision and verify the SHA-256 of the UTF-8 passage text.
  Neither XML nor a second database lookup is needed to display changes.
  Each record includes publication, unit, optionality, page list, block attributes,
  and spell or monster fields when applicable. Pages list the actual source spans,
  including inherited group spans, which can be discontinuous.
- For each `blocks[].changes[]`, resolve `id` in the same record's `errata`
  dictionary. The use holds the corrected element text, field and zero-based
  preorder position within the block. The dictionary holds the cited original
  text and rationale. An empty original means an addition. An original may
  cover multiple corrected elements or passages. Group by ID for display and
  retain all uses. Avoid treating it as a one-to-one reversible patch.
- The manifest's file provenance includes the metadata file digest. Build
  publishes the companion before the conversion report. Check and release
  verification regenerate both files and compare the bytes.

For the RC whole-book candidate the planning command is

```sh
python tooling/common/ingest.py plan --ruleset basicdnd --book rc \
  --source rc-steward-intake --source-dir source/rc-steward-intake \
  --xsd bookset.xsd --coverage whole_book --revision 4 --actor codex
```
