# Local RAG testing

For agent access to approved JSONL independent of the rules graph, see
[Shadowdark source retrieval](SOURCE_RAG.md). The CLI requires only Python
with SQLite FTS5. The optional stdio server uses the local MCP SDK.

Run the LadybugDB smoke test from this directory.

```sh
.venv/bin/python smoke_test.py
```

The test creates a temporary database, writes a rule linked to a passage, reopens it read-only and checks the citation with Cypher. It removes the temporary database when finished.

For local imports, keep one database per ruleset under `databases/`, such as `databases/shadowdark.lbug`. Git ignores generated databases and the Python environment. No book data is loaded during setup.

To set up a fresh checkout with uv and Python 3.14, run the following from this directory.

```sh
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements.txt
mkdir -p databases
.venv/bin/python smoke_test.py
```

## Shadowdark importer

The first local import used Shadowdark integration `INT-20261220-002`. Run these commands from `local-rag/` to test with invented records and check the current repository inputs.

```sh
.venv/bin/python -B -m unittest -v test_importer
.venv/bin/python -B build_database.py preflight
```

Preflight reads the repository without opening a database. It checks all 13 graph and evidence files against the latest Shadowdark integration manifest, verifies the approved Core passage checksum, and reports the projected table counts. For `INT-20261220-002`, expect 737 entities, 1,809 assertions and 1,162 passages. Six assertions have multiple candidate passages, leaving 1,803 selected citations.

Use `build` only when the database is absent. Run `verify` independently to check an existing database read-only.

```sh
.venv/bin/python -B build_database.py build
.venv/bin/python -B build_database.py verify
```

The default destination is `databases/shadowdark.lbug`. It reads the canonical graph, registered books, Core and CS1–CS3 passage exports, and evidence sidecars. It runs the repository's source replay and graph parity checks, verifies shared spell evidence, and regenerates all four books’ links in temporary storage to detect stale results. A local import grants no release approval.

The build writes a temporary database, reopens it read-only, compares every projected property and relationship, rechecks input hashes and publishes by hard link on the same filesystem. Existing files are never overwritten. For a rebuild, close any connections and move the previous database aside first. Verification compares against the current source files, including SHA-256 hashes in the Snapshot node.

### Keep multiple releases

Use the integration ID printed by preflight to create a separate file for the current release, for example `databases/shadowdark-INT-20261222-003.lbug`. The importer refuses to overwrite either file. A named build, verification or benchmark requires the selected ID to match the live release. The graph worker checks the stored input hashes before timing queries. Older files remain available for independent use.

```sh
release=$(.venv/bin/python -B build_database.py preflight | .venv/bin/python -c 'import json,sys; print(json.load(sys.stdin)["integration"])')
.venv/bin/python -B build_database.py build --integration "$release"
.venv/bin/python -B build_database.py verify --integration "$release"
.venv/bin/python -B benchmark.py --integration "$release" --repeats 100
```

### Query model

- `(Entity)-[MECHANIC]->(Entity)` allows direct traversal. Filter on the relationship's `edge_type`, `status` and `book`. For homonymous tables, keep the book consistent across hops.
- `(Entity)-[:SUBJECT_OF]->(Assertion)<-[:OBJECT_OF]-(Entity)` gives access to the same assertion by ID, including its qualifiers and complete original CSV record in `edge_json`.
- `(Assertion)-[CITATION]->(Passage)` stores all candidates across the four books. Only a unique match without citation defects or semantic warnings can be selected. The original record is in `link_json`.
- `(Assertion)-[:SUPPORTING]->(Passage)` adds class prose to spell list matches. Entity `subtype` preserves the graph 1.3 classification where assigned.
- `(Assertion)-[EVIDENCE]->(Passage)` keeps cross-book evidence separate, including its role, primary flag and full record. Filter on `role = 'support'` for supporting evidence. A citation and an evidence record can refer to the same passage.
- `(Passage)-[:IN_BOOK]->(Book)`, `NEXT_PASSAGE` and `PARENT_OF` preserve book and reading context. The complete JSONL record is in `passage_json`. For Core-only queries filter both assertions and passages, including `p.is_optional`.

Example Cypher for selected, unflagged Core citations after import

```cypher
MATCH (n:Entity)-[:SUBJECT_OF]->(a:Assertion)-[c:CITATION]->(p:Passage)
WHERE n.id = 'rule_focus' AND a.status = 'core' AND a.book = 'SD'
  AND c.selected AND p.book = 'SD' AND NOT p.is_optional
RETURN DISTINCT a.edge_type, p.context_header, p.page_start, p.text
```

This stage builds graph and passage storage. Full-text indexing, embeddings and model calls are separate work.

## Core retrieval benchmark

From this directory, with the verified database present and requirements installed, run the following commands.

```sh
.venv/bin/python -B build_database.py verify
.venv/bin/python -B benchmark.py --repeats 100
```

The runner compares LadybugDB, fresh Markdown reads and cached Markdown in separate processes. It prints JSON timing and token counts and checks excerpt and citation parity. The first run may need network access to cache the o200k_base tokenizer. Use `--contexts /tmp/sd-contexts` to save the actual book excerpts locally for isolated answer checks. Keep these files outside version control. See the [first benchmark report](../reports/SHADOWDARK_RETRIEVAL_BENCHMARK.md) for scope and limitations.

The current eight-question suite adds a [Luck Token dependency audit](../reports/SHADOWDARK_LUCK_BENCHMARK.md). It measures direct graph coverage separately from graph traversal supplemented by passage text search. The original seven-question report remains available for comparison.

## Rules Cyclopedia r04

This separate local database holds approved source passages, client metadata,
page citations, hierarchy, reading order and change references. It has no
mechanical rules edges. Use corrected passage text for rules. Look up print
history separately through CHANGE or the stored metadata JSON.

Run from the repository root with the ingestion and local-rag virtual environments installed.

```sh
pin=sha256:70f3e7f43fadd4239fc9643490e948eb283934e826d494b186c58d52a70e2598
local-rag/.venv/bin/python local-rag/rc_database.py build r04 --checksum "$pin"
local-rag/.venv/bin/python local-rag/rc_database.py verify r04 --checksum "$pin"
local-rag/.venv/bin/python local-rag/benchmark_rc.py r04 --checksum "$pin" --repeats 10
```

Skip build if `local-rag/databases/basicdnd-rc-r04.lbug` already exists.
The importer refuses to overwrite it. Each command checks the Validator
record, replays the release and requires root RC.xml to match the registered
snapshot. The benchmark checks every stored property and relationship before
timing the searches. See the [comparison report](../reports/RC_RETRIEVAL_BENCHMARK_r04.md).

### BECMI source MCP

After building the r04 database, register the local read-only stdio server once from the repository root.

```sh
codex mcp add becmi_source -- "$PWD/local-rag/.venv/bin/python" -B "$PWD/local-rag/rc_source_mcp.py"
codex mcp get becmi_source
```

Open a new Codex session. The client launches the process. No network listener is required.
Startup checks the pinned approval and both JSONL files against the stored LadybugDB records.
The server uses the shared in-memory SQLite FTS5 index for token searches, a literal scan
for substrings, and the read-only database for client metadata. Restart after any file change.
A new revision needs explicit pin updates and its own database.

- `source_status` returns the snapshot, release pins and count.
- `source_search` accepts an empty query to enumerate passages. Try
  `{"section":"Wish","tradition":"magical","level":9}` or
  `{"query":"saving throw","mode":"phrase","optional":false}`.
  Use `erratum` to filter by reference ID. Repeat filters with each next_cursor.
  Pages are explicit lists, including discontinuous spans. Optional filtering applies to
  whole passages in search. Context and ID reads can still return optional passages.
- `source_get` returns corrected evidence. Follow next_start until null.
- `source_context` lists existing parent, child and adjacent links. Heading paths
  may contain headings with no separate parent record.
- `source_metadata` returns original readings and rationales for client display.
  Use full=true to read the complete companion JSON in character windows. Keep
  historical readings separate from graph extraction.

This general source server is outside the isolated blind reader workflow.
