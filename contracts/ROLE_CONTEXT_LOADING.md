# Role Context Loading

**Version 1.5.**

This contract limits repeated role-context loading without weakening the
repository as the source of authority. It distinguishes stable governance
context from current task evidence and mutable repository state.

## Stable Authority Context

`contracts/ROLE_CONTEXT_MANIFEST.yaml` declares the stable authority files for
each role. The manifest itself, its schema, and every resolved file are hashed
with SHA-256. The resolved path list is deterministic for a role, ruleset, and
book scope; paths outside the repository root, missing literal paths, duplicate
paths, and an unrecognized role are verifier errors.

The Builder-owned verifier interface is:

```text
python tooling/common/role_context.py verify \
  --root . --role <architect|ingestor|validator|analyst|builder|reviewer|integrator> \
  --ruleset <ruleset-id> [--book <book-id>] --session-id <opaque-session-id>

python tooling/common/role_context.py record \
  --root . --role <role> --ruleset <ruleset-id> [--book <book-id>] \
  --session-id <opaque-session-id>
```

`verify` emits `reload_required` and the exact stable authority paths on a cache
miss. The role reads those files before calling `record`. It emits `cache_hit`
only when the current session's receipt has the same repository root, role,
scope, manifest checksum, manifest-schema checksum, and checksum for every
resolved authority file.

Until `tooling/common/role_context.py` is installed and passes its Decision
Implementation review, every role treats the verifier as unavailable and follows
the cache-miss path directly from the manifest. No role may create a receipt by
hand or treat a missing verifier as a cache hit.

Receipts live under `.local/role-context/`, which is ignored by Git. They are
operational cache records, never provenance, an artifact input, an approval, or
authority to edit data. A receipt contains only cache format version, repository
root, role, scope, manifest and schema checksums, and the exact resolved
path/checksum set.

## Seven active roles

Manifest 1.2 adds Ingestor and Validator to the five graph roles. Graph Reviewer
uses `reviewer`. All seven roles inherit the common authority set. Manifest
versions 1.0 through 1.2 remain readable for history. DEC-2026-0082 keeps Dispatcher
retired. Receipt format remains 1. Follow the manual handoff mode in AGENTS.md.
Instruction-only reloads authorize no packet claim or corpus scan.

## Session Boundary

A cache hit is permitted only for the same persistent actor session identified by
`--session-id`. A fresh agent, a changed session ID, a missing receipt, a changed
authority file, a changed manifest, or an unverifiable checksum is a cache miss.
No role may reuse another actor's receipt or infer instructions from a checksum
list alone. This preserves the repository's stateless-agent rule while avoiding
repeated loading by a continuing actor.

Hashing a file to verify the receipt is allowed and expected. A hash check does
not place the file's contents in the role's working context. `record` is an
attestation that the role loaded the stable authority set after the matching
`verify` result; it must not be called on a miss to bypass loading.

Keep a separate persistent session for each role when available. Reuse an ID
only while that same actor retains the loaded authorities. Lost context, a
replacement worker or a new session requires fresh verification and reading.
Never derive an ID from a role or branch alone. Verify before every task.

## Blind inventory

For every new mechanical scope use a fresh zero-history reader isolated from
all proposals, prior analysis, graph hints, branch artifacts, Git history and
diffs. This is an independent reading step within Review, no eighth role or
receipt. Supply only MECHANICAL_COVERAGE.md, the exact scope list and verbatim
scoped passages from the verified release. Seal reviewer.json create-only with
actor, time and SHA-256 before disclosure. Graph Reviewer verifies independence,
scope and source hashes, then independently reviews the original sources and
reconciles both inventories under the coverage contract. A contaminated read
requires a fresh reader. A cached Reviewer cannot stand in for one.

## On-demand authority

Manifest 1.3 narrows startup only. Read the applicable current sections before
acting, including WORK_QUEUES and ARTIFACT_LIFECYCLE for queue, lineage and
publication decisions, relevant schemas for artifact work, and BATCH_WORKFLOW
for candidate tooling. Load source, passage, identity, taxonomy, profiles,
general rules, escalation and graph contracts whenever applicable outside the
stable set. Preserve all schema, queue, checksum, graph and repository checks.
Use bounded path and ID queries. Never truncate required source or validation
coverage. Manual handoffs supersede dormant Herdr instructions.

## Always-Read Inputs

The cache never covers a task's live evidence or mutable state. Each role reads
the exact current inputs in its role instructions every task and verifies their
artifact-level checksums or transaction preconditions where required. In
particular:

- Architect reads the pending escalation and only its named evidence and local
  graph slice.
- Ingestor reads the registered source inventory, original files, format schema, adapter and any correction history.
- Validator independently reads the source, structure, candidate, converter, checksums and previous findings.
- Analyst reads the signed release and selected passages for new passage work, or the existing claimed raw packet and supplied slices.
- Builder reads the active GUR or revision request, current registry and local
  neighborhood, and named Decisions.
- Reviewer independently reads the current GUP, validation report, cited source
  evidence, and named governed records.
- Integrator reads the Approved bundle, Review, current canonical and registry
  state, authority Decisions, and transaction inputs.
- Every role verifies the manual assignment and current artifact evidence.

No role may recursively enumerate a book, an artifact store, the full graph, or
the whole codebase merely to establish context. The queue scanner, manifest, or
the task's explicit provenance must first identify the bounded inputs.

## Failure Behavior

The verifier fails closed. A cache-verification error requires a stable-context
reload and emits no `cache_hit`. It must never silently fall back to a previous
receipt, a file modification time, a different scope, or an unverified summary.
The role may continue only after reading the emitted stable set and recording a
new receipt.

## Version History

- **1.5 – 2026-12-23** DEC-2026-0127 scopes startup, retains live checks and isolates blind inventory work.

- **1.4 – 2026-12-16** Added independent Ingestor and Validator startup under ADR-0002. Graph Reviewer retains the `reviewer` ID.

- **1.3 - 2026-09-22:** DEC-2026-0089 made Herdr notifications best effort and
  permitted concurrent independent role work without changing receipt scope.

- **1.2 - 2026-09-19:** Retired Dispatcher under DEC-2026-0082 without activating
  DEC-2026-0081; restored the supported five-role manifest and direct handoffs.

- **1.1 - 2026-09-07:** Defined bounded Dispatcher startup before verifier
  support, without borrowing receipts or changing existing-role startup.

- **1.0 - 2026-08-17:** Introduced checksum-verified, same-session role context
  receipts and bounded always-read task inputs.
