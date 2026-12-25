# AGY blind source reader handoff

The blind reader independently inventories the assigned passages before seeing
the Analyst's findings, proposed graph changes or branch history. The Reviewer
reconciles its sealed inventory with the Analyst's inventory.

## Before starting the reader

The trusted preparer verifies the approved source release and the assignment.
Write the exact ordered passage IDs to a scope file, one ID per line. Then run

```bash
/home/jeff/Projects/dnd/local-rag/.venv/bin/python -B /home/jeff/Projects/dnd/local-rag/prepare_blind_source.py /absolute/path/scope.txt /absolute/path/new-bundle.json
```

The output file must not exist already. Record the printed scope hash, bundle
hash, service snapshot, coverage source snapshot and passage count. Confirm the
IDs and hashes against the assignment and approved release. The inventory's
`source_snapshot` is the printed `coverage_source_snapshot`.

## Launch the isolated reader

Start a fresh AGY reader with only the assigned scope, `MECHANICAL_COVERAGE.md`
and the restricted `blind_source` MCP server. Configure its stdio command as

```text
/home/jeff/Projects/dnd/local-rag/.venv/bin/python -B /home/jeff/Projects/dnd/local-rag/blind_source_mcp.py /absolute/path/new-bundle.json BUNDLE_SHA256
```

Replace `BUNDLE_SHA256` with the printed bundle hash. Expose only this MCP
server to the reader. It offers `assigned_passages` and
`get_assigned_passage`. Follow `next_start` until null for each assigned ID,
and preserve the exact passage text and its returned hash.

The server restricts its own responses. It does not restrict AGY's filesystem,
network, shell or other tools. The reader environment must prevent access to
the normal source server, the bundle file itself, repository, graph, branch
history, prior findings and unrelated passages. Do not treat a new conversation
or the server allowlist as proof of that isolation. If the client cannot enforce
it, use the existing isolated input-only workflow until isolation is available.

## Finish the handoff

The reader analyzes all assigned text under the mechanical coverage contract,
writes its inventory with its own actor identity and coverage source snapshot,
and seals it create-only with time and SHA-256 before seeing any proposal. The
Reviewer verifies the scope, release and seal, then reconciles the two
independent inventories. See `contracts/ROLE_CONTEXT_LOADING.md` and
`contracts/MECHANICAL_COVERAGE.md` for the complete requirements.

The existing `shadowdark_source` registration is for normal source access. It
must not be exposed to the blind reader. The restricted server is configured
for each bundle and requires no changes to that existing registration.
