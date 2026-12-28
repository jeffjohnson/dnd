# Shadowdark source retrieval

Use this when you know the passage ID or need to find source references before
the graph exists. It works immediately from the repository root with Python
and SQLite FTS5. No model, API key, network, graph build or daemon is needed.

```bash
python local-rag/source_rag.py status
python local-rag/source_rag.py get shadowdark:SD:gameplay:luck-tokens
python local-rag/source_rag.py search "luck token" --limit 3
python local-rag/source_rag.py search "luck token" --mode phrase --book SD
python local-rag/source_rag.py search --book CS3 --page 12
python local-rag/source_rag.py search witch --field header --book CS1 --unit class
python local-rag/source_rag.py context shadowdark:SD:gameplay:luck-tokens
```

## Agent procedure

1. If assigned IDs, retrieve those directly. For a broad scope, enumerate it
   with an empty search and exact filters. Page filters include every passage
   spanning that page. SD includes optional Core material. CS1, CS2 and CS3
   are separate books. Omit the book filter to check across releases.
2. Follow every non-null `next_cursor` with the same arguments and
   `--cursor VALUE`. This includes context lists. Each result represents a
   passage, even when multiple matches occur inside it. Default search returns
   six references and at most 25 per call. Cursors are tied to the query and
   snapshot. Empty search returns references without prose.
3. Use `get` for evidence. The text is verbatim JSONL, including tables and
   internal line breaks. Offsets are zero-based Unicode characters, line
   numbers are one-based within the passage. Repeat with `--start NEXT_START`
   until `next_start` is null. Concatenate without separators and verify
   `text_sha256` over UTF-8. Default 2,400 characters, maximum 8,000.
   Keep `snapshot` fixed across calls. `source_sha256` identifies the
   originating Markdown file. Use `context` to find linked IDs when needed.
4. For coverage, compare a local file containing one processed passage ID per
   line to the full selection. No source text is printed. The CLI shows counts
   and up to five examples per discrepancy. Exit codes are 0 for exact nonempty
   coverage, 1 for gaps, extras, duplicates or empty scope, 2 for invalid inputs.
   The Python method Sources.audit returns the complete discrepancy lists.

```bash
python local-rag/source_rag.py audit /tmp/processed-ids.txt --book CS3 --page 12
```

An ID inventory only verifies membership. It cannot certify reasoning, reading
every line, or complete mechanical dependencies. Continue full release checks,
independent inventories and removal tests. Blind readers must receive only
their approved, isolated inputs. Do not enable unrestricted search for them.

## Search semantics

- `literal` scans for a contiguous case-insensitive substring including punctuation
  and whitespace. It finds "luck token" inside "luck tokens". It returns the
  first matching location per passage. For body matches, `match_start` is
  usable with `get`. Header offsets refer only to the header.
- `all`, `any` and `phrase` use SQLite FTS5 whole tokens without stemming.
  Punctuation separates terms. Phrase requires adjacent ordered tokens.
  Ranked hits use source order to break ties. Search syntax is treated as data.
- Default `--field text` searches the original text. Use `header` for the
  hierarchy or `both` for discovery. Results can include headings, front matter,
  examples and tables. Search snippets may be shortened. Never infer absence
  from one keyword, one page of results or a graph link.

## Release and transport

The process verifies pinned Validator records and compares approved candidates
to live exports byte for byte. It creates an in-memory, query-only index for
the 733 Core, 162 CS1, 127 CS2 and 140 CS3 passages. This consumes local memory,
not model context. A running process checks file metadata on each call and
rejects detected changes. Restart to verify hashes again. Adding a release
requires review of the approval pins in source_rag.py and updating tests.
This layer does not revalidate original Markdown or grant release approval.

For a client supporting MCP stdio, install local-rag/requirements.txt in
local-rag/.venv using the setup in README.md. Example client settings below
use placeholders. Substitute the absolute path to your checkout. For Codex see
[workstation setup](../RESUME.md). Only enable for permitted agents.

```toml
[mcp_servers.shadowdark_source]
command = "/absolute/path/to/dnd/local-rag/.venv/bin/python"
args = ["-B", "/absolute/path/to/dnd/local-rag/source_mcp.py"]
```

The client launches one persistent process. It exposes source_status,
source_search, source_context and source_get. There is no HTTP listener,
arbitrary file access tool or SQL interface. The inventory audit stays local
to avoid sending large ID lists through the model. The CLI rebuilds the small
index per process. The server reuses it.

## Blind reader access

A trusted preparer verifies the assigned release and writes a file of the exact
ordered passage IDs, one per line. Create a new bundle with

```bash
local-rag/.venv/bin/python -B local-rag/prepare_blind_source.py /path/to/scope.txt /path/to/new-bundle.json
```

Record the printed scope, bundle, service snapshot and coverage source snapshot
hashes with the assignment. The inventory uses `coverage_source_snapshot`.
The preparer must check the scope against the assignment and source release.
The bundle contains complete original records. The output path is create-only.
Configure a separate MCP session with the bundle and its printed SHA-256

```toml
[mcp_servers.blind_source]
command = "/absolute/path/to/dnd/local-rag/.venv/bin/python"
args = ["-B", "/absolute/path/to/dnd/local-rag/blind_source_mcp.py", "/path/to/new-bundle.json", "BUNDLE_SHA256"]
```

The reader receives only the coverage contract, exact scope and the restricted
server. Its two tools list assigned IDs and return assigned text in windows.
The server checks the bundle hash at startup and rejects IDs outside its scope.
The allowlist does not sandbox the client. Launch the reader in an isolated
environment without the ordinary source server, repository, shell access to
other files, network, graph, branch history, or prior findings. Preserve the
reader's create-only inventory seal and have the Reviewer verify its hashes.
Never give the reader the preparer's full repository access.

## Validation and measurement

```bash
cd local-rag
.venv/bin/python -B -m unittest test_blind_source test_source_rag test_importer
.venv/bin/python -B benchmark_source.py
```

The benchmark uses o200k_base, which may require a first-run tokenizer
download. It compares complete, verified Markdown file reads against four
known-ID responses, including citation and hash metadata. On the pinned
release these were 10,037 versus 2,838 tokens. This excludes discovery,
protocol overhead, and agent reasoning. Timings cover 100 warm in-process
calls including JSON serialization. Tests also reconstruct every passage,
compare search with raw scans, check stale inputs and exercise MCP stdio.
