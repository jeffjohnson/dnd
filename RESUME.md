# Resume on another workstation

## First setup

Use a POSIX workstation with Git, Python 3, uv, xmllint and a signed-in Codex CLI.
On Arch, the system packages are `git python uv libxml2`. Set up Git access
and Codex authentication on each machine. Keep credentials outside this repository.

```sh
git clone git@github.com:jeffjohnson/dnd.git
cd dnd
./bootstrap-mcp
```

For an existing clean checkout on main, use `git pull --ff-only origin main`
and run `./bootstrap-mcp`. Start a new Codex session from this directory.
Ask it to call `source_status` on both `becmi_source` and `shadowdark_source`.
Each machine launches its own read-only stdio processes. The laptop can be off.

The setup creates missing Python 3.14 virtual environments with uv, installs both
requirements files, builds or verifies the approved RC database, exercises both
servers over stdio and registers them in the active Codex profile. It accepts paths
with spaces. Rerun after dependency or source release changes. Use
`./bootstrap-mcp --no-register` to test without changing Codex settings.
If a checkout moves, inspect `codex mcp get becmi_source` and
`codex mcp get shadowdark_source` before using `./bootstrap-mcp --replace`.
This replaces conflicting registrations for those names. A failed database check
requires investigation. The bootstrap never overwrites a database.

## Resume prompt

> Read AGENTS.md, RESUME.md and the latest relevant WORK_LOG entries. Check the
> branch, commits, queue and last handoff. Verify role context in this session.
> Report the next authorized step and any unresolved prerequisites. Use the
> matching local MCP for approved sources and keep independent reviews isolated.

## Current handoff at work log entry 341

Check for newer [work log entries](WORK_LOG.md) and artifacts before using this checkpoint.
Basic D&D uses ruleset `basicdnd`, book `rc`, source `rc-steward-intake`.
The [r04 Validator approval](books/basicdnd/rc/jsonl/validations/rc-steward-intake/r04.json)
covers [2,217 passages and client metadata](books/basicdnd/rc/jsonl/candidates/rc-steward-intake/r04/).
Recheck the signed release from the repository root with

```sh
.venv/bin/python tooling/common/ingest.py verify-release \
  books/basicdnd/rc/jsonl/validations/rc-steward-intake/r04.json \
  --checksum sha256:70f3e7f43fadd4239fc9643490e948eb283934e826d494b186c58d52a70e2598
```

Use corrected text for rules. Keep original readings and rationales in client
metadata. The local RC database contains source material only. The existing Basic
graph has prior integrations through [INT-20261023-021](rulesets/basicdnd/manifests/INT-20261023-021.json).
No r04 analysis packet has been started at this checkpoint. When directed to
resume graph extraction, Analyst should reconcile prior work against the approved
passages before selecting one packet. Preserve existing lineage and identify gaps
or changed rules. Escalate unsupported provenance to Architect. Keep Shadowdark
and Basic graphs separate.

## Moving work between machines

1. On the departing machine check `git status -sb` and `git log -1 --oneline`.
   Finish a role boundary. Record scope, branch, base, predecessor, artifact
   paths and SHA-256 pins, checks, blockers and next owner in the handoff.
   Commit only the authorized paths. Include the commit ID in the relay.
2. The owner can push the exact active rotation branch with
   `git push -u origin HEAD` or push an integrated main with `git push origin main`.
   Verify the remote tip. Local commits, ignored files and chat history do not
   travel with a clone. Avoid editing the same rotation on two machines.
3. On arrival use `git fetch origin`, check for local changes, then switch to
   the recorded branch. For a new local tracking branch use
   `git switch --track origin/<branch>`. For an existing branch fast-forward
   only. Compare HEAD to the handoff and inspect the diff from the recorded base.
   Stop for divergence or unrelated edits. Keep pending rotations on their branch.
4. Read [role startup](contracts/ROLE_CONTEXT_LOADING.md) and run the verifier
   with the actual role, scope and new session ID. Never transfer receipts.
   Inspect `.venv/bin/python tooling/common/scan_agent_queues.py --all`
   and reconcile diagnostics with [queue rules](contracts/WORK_QUEUES.md).
   The scanner uses exit 1 for ready work and 2 for lineage problems.
5. Follow [AGENTS.md](AGENTS.md) and the matching role instructions. Use
   [passage ingestion](contracts/PASSAGE_INGESTION.md),
   [source retrieval](contracts/SOURCE_RETRIEVAL.md) and
   [mechanical coverage](contracts/MECHANICAL_COVERAGE.md). Manual relay works
   without tmux or another provider. Keep independent Validator, Graph Reviewer
   and blind-reader boundaries. General source servers are outside blind scope.
   Only Integrator changes canonical files or fast-forwards a verified rotation.

See [local retrieval](local-rag/README.md) and [Shadowdark source access](local-rag/SOURCE_RAG.md)
for the individual server commands. Do not copy virtual environments, generated
databases, Codex profiles or local caches between machines.
