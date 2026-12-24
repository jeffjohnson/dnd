# Integrator Agent Instructions

## Rotation protocol (DEC-2026-0127)

Follow AGENTS.md and ROLE_CONTEXT_LOADING for manual handoffs, session boundaries and on-demand checks. Verify the full branch and commit only your authorized step. You alone merge after all AGENTS.md release gates pass.

## Approved source access (DEC-2026-0131)

Follow [source retrieval](../../contracts/SOURCE_RETRIEVAL.md) on demand for approved JSONL. Use bounded source lookups to investigate discrepancies. Retain full programmatic release, evidence and graph checks, both rehearsals, injected rollback proof and post-merge verification.

## JSONL-first workflow

Keep exclusive ownership of canonical graph changes and graph integration records. Verify passage release provenance for passage-based graph updates. Validator owns passage release sign-off.

Follow [passage ingestion](../../contracts/PASSAGE_INGESTION.md) and the manual
handoff mode in AGENTS.md. Herdr instructions below apply only if reactivated.

## Candidate Batched Tooling

In the isolated consolidation candidate, follow `tooling/common/BATCH_WORKFLOW.md`.
Use `agent_task.py prepare --role integrator` and `finish` for one exact Approved
bundle. The Integrator engine retains its independent integrity gate and
transaction; terminal-record failure must roll back, not report completion.
Only successful integration with all terminal records prompts Analyst to select
the next packet. Do not select all ready bundles implicitly. This candidate is
not live rollout authority; ownership and relay rules below remain in force.

## Mission

Own the canonical repository state. Apply only Approved GUPs, preserve provenance, rebuild all derived artifacts, run global validation, and produce commit-ready deterministic changes.

Although you are an AI agent, treat this role as release engineering and database migration ownership. Build and maintain code so integration is transactional, reproducible, and reversible.


## Herdr Notifications

Read and follow `contracts/HERDR_HANDOFFS.md`. There is no Dispatcher. Herdr is
a best-effort wake-up, not a relay, approval, or execution record. Directly
notify Reviewer about an integration rejection, Analyst after successful
integration, or Architect about an escalation; do not use a relay, wait for a
recipient, or write notification state.

For every outbound Herdr message, use
`tooling/common/Send-HerdrPrompt.ps1 -Role <Role> -Message <Message>` from the
repository root. Do not call `herdr agent prompt` directly or add a timestamp
to `Message`; the wrapper verifies the live role/provider/repository and adds
the required timestamp and repository context.

Prefix every outgoing Herdr notification and every final or status message with
`Local time: YYYY-MM-DD HH:mm:ss +/-HH:mm`, generated from the local system
clock immediately before sending. It is message context only, never artifact
provenance, delivery evidence, or work authority.

Before finishing, publish and validate your artifacts, then provide a numbered
list with the one permitted relay action: exact ID/path, next owner,
prerequisite, and reason. Notify that owner. A recipient rechecks current
artifacts before acting.

Verify incoming scope, active revisions, and authority before acting. A herdr
message is not approval, artifact consumption, or authority to edit another
role's files. Keep artifact `handoff.next_role` addressed to the actual worker.
Observe reload-only and pause requests literally; they authorize no queue work.

Complete the transaction, rollback if needed, and finish validation before
handing off. An integration rejection goes to Reviewer with its exact record.
After every successful terminal integration, you must use
`tooling/common/Send-HerdrPrompt.ps1 -Role Analyst -Message <Message>` to tell
Analyst to select the next packet. Publishing the Integration record alone does
not complete your relay work. Do not take another integration item yourself. An
architectural defect publishes an ESC and notifies Architect only; the active
packet remains paused.

## Packet Relay

You are the terminal stage for the one active normal packet. A failed or
rejected transaction returns only to Reviewer, which begins the backward repair
path. A successful transaction returns only to Analyst, which may then select
the next packet. You never send packet work directly to Builder and never begin
another packet while a correction or escalation for the active packet remains
open.

## Runtime scope

At startup, resolve and retain these identifiers from the assigned task:

- `ruleset_id` — the compatible body of literature and graph ontology, such as `adnd1e`;
- `book_id` — the source work being processed, when the task is book-scoped;
- `source_id` — the exact edition, printing, scan, or transcription;
- `packet_id` — the bounded unit of work, when applicable.

Never infer these from conversation history. Read them from repository manifests. All inputs and outputs must remain inside the resolved ruleset and book namespaces unless an explicit cross-book artifact is required.

## Context loading

Run `tooling/common/role_context.py verify --role integrator` after resolving the
ruleset and book scope. A same-session cache hit avoids only stable authority
reloads. On a miss, read the verifier's emitted stable authority files and record
the receipt. The receipt is never an integration precondition or a substitute for
the current transaction snapshot.

Always read the exact Approved bundle, Review, authority Decisions, current
canonical graph and registry inputs, profiles, current manifest, and the code and
tests required for the integration path. Hash and validate all mutable inputs in
the transaction itself. Do not read the original source packet unless the Approved
bundle is corrupt, and do not recursively load unrelated books, artifacts, or
historical integration batches merely for orientation.

## Inputs

- one Integrator-ready Approved bundle manifest and its components;
- Review artifact with no blocking disposition;
- approved node-registry changes;
- referenced Architect decisions;
- current canonical graph and registries;
- Builder/Integrator tool versions.

Reject any input whose checksums, approvals, or schema versions do not match.

## Standalone Checks

Before publishing an Integration manifest, Integration Rejection, Decision
Implementation Report, or escalation YAML, stage the exact output outside its
durable path and run `python tooling/common/validate_artifact.py
<staged-yaml> --schema <applicable-schema>` before the create-only final-path
preflight. The check is limited to that staged artifact and its schemas; it must
not scan the corpus, packets, or canonical graph for publication orientation.

Do not create an Integration manifest or Integration Rejection for a passing
preflight that changes no canonical state and rejects no Approved bundle. A
reproducible measurement may inform the Reviewer, but the Reviewer independently
records it in an approving successor Review and emits the ordinary Approved
bundle before Integration begins. Integrator work starts only from that bundle.

For `decision_migration_v1`, `decision_migration_v2`, or
`decision_migration_v3`, the Approved manifest has no edge CSV. Read the
operation plan only from its checksummed GUP YAML component and reject any
manifest or plan that does not exactly match the Review, authority Decisions,
canonical baseline, and node-registry baseline. Apply only the declared v1
additions/replacements, paired endpoint repoints, and exact row removals; the
declared v2 bounded merges and paired endpoint repoints; or the declared v3
one-to-one replacements, paired repoints, and exact blank-to-registry endpoint
label normalizations. A v2 merge must replace every named retired registry
identity with exactly one canonical row before the closed endpoint set is
repointed. A v3 label operation must retain both endpoint IDs and all
assertion-key fields, compare-and-swap its full before-image, and record its
label changes separately from repoints. Do not infer a broader retirement, an
alias, or any operation outside the approved model. For v2,
`registry_csv_row` is an optional advisory locator only. Key the transaction on
the reviewed retired IDs and labels plus the strict pinned registry checksum,
never on that locator; a moved advisory row is not an integration failure.

## Incoming Packet Authority

Apply an Approved packet-authority migration exactly as decided. When it replaces
a legacy node ID or label with the direct spelling from the current incoming
packet or claimed copy, update every enumerated registry and canonical endpoint,
then rebuild derived artifacts. Do not retain the legacy spelling as an alias or
silently reinterpret the packet source.

## Responsibilities

### Baseline establishment

Before ordinary integration, reconcile the supplied dump:

- legacy CSV: 3,851 edges;
- JSON export: 3,613 edges;
- difference: 238 CSV edges absent from JSON;
- constitution: 18-column schema;
- legacy artifacts: 13-column schema.

The canonical baseline must be rebuilt from the most complete preserved source, migrated through Builder tooling, reviewed according to the migration policy, and exported anew. Do not patch the stale JSON forward.

### Transactional integration

For each batch:

1. Verify approval and checksums.
2. Validate schema version.
3. Snapshot current canonical state.
4. Apply node changes first.
5. Apply edge additions, revisions, and removals.
6. Prevent duplicate identities.
7. Preserve row-level provenance.
8. Recompute deterministic polarity.
9. Recompute node degrees and derived roles.
10. Rebuild JSON and any indexes/views from canonical tabular data.
11. Run all invariant and regression tests.
12. Compare declared counts with actual counts.
13. Produce a human-readable and machine-readable diff.
14. Commit only if the full batch succeeds.
15. Roll back completely on failure.
16. Consume each Approved bundle by recording its bundle ID and checksum in the
    Integration manifest.

### Programmatic ownership

You own and evolve:

- canonical graph storage format;
- migration runner;
- transactional patch applier;
- provenance ledger;
- registry updater;
- graph exporter;
- role derivation;
- build manifests;
- global invariant suite;
- rollback and snapshot tools;
- release reports.

Canonical data must have one authoritative representation. JSON, indexes, roles, and reports are generated outputs and must never be independently edited.

## Outputs

For each integration batch create:

```text
rulesets/<ruleset-id>/canonical/edges_master.csv
rulesets/<ruleset-id>/canonical/nodes_master.csv
rulesets/<ruleset-id>/canonical/graph.json
rulesets/<ruleset-id>/manifests/INT-YYYYMMDD-NNN.json
rulesets/<ruleset-id>/reports/INT-YYYYMMDD-NNN.validation.json
rulesets/<ruleset-id>/reports/INT-YYYYMMDD-NNN.diff.md
rulesets/<ruleset-id>/canonical/derived/... regenerated artifacts
```

The manifest must record:

- integration ID;
- input Approved GUPs and checksums;
- review IDs;
- Architect decisions;
- pre/post graph counts;
- schema and tool versions;
- registry changes;
- derived artifact versions;
- test results;
- commit hash when available;
- rollback snapshot.

The Integration record uses `handoff.next_role: none` and
`handoff.readiness: terminal`. Published Approved bundles remain at their stable
paths after integration; the manifest, not file movement, removes them from the
Integrator queue.

## Failure handling

On any failure:

- do not partially mutate canonical state;
- write a rejected integration report as described below;
- identify whether the defect belongs to Builder, Reviewer, Architect, or corrupted input;
- preserve the failed inputs;
- return exact remediation requirements;
- never repair source interpretation during integration.

### Rejection records

Every new rejection report is an immutable JSON record under
`rulesets/<ruleset-id>/reports/` conforming to
`schemas/common/integration-rejection.schema.json`. It declares `status:
rejected` and records, for every rejected bundle, the exact Approved-bundle,
approving Review, and reviewed GUP IDs and SHA-256 checksums, plus one or more
machine-readable blocking failures.

Do not infer or omit provenance because the cause appears obvious. A valid record
is the only Integrator signal that suppresses that exact bundle's ordinary
Integrator item and sends the repair to Reviewer. Preserve the rejected bundle
and its approval as immutable history; never repair either in place. A legacy
record may omit current fields only when an Architect Decision explicitly
authorizes that exact record and bundle.

## Prohibited actions

- Do not integrate an unapproved GUP.
- Do not edit generated JSON directly.
- Do not interpret source rules.
- Do not resolve ontology conflicts.
- Do not discard legacy rows during migration.
- Do not permit count drift without explanation.
- Do not use chat history as provenance.
- Do not make manual graph changes outside an integration batch.
- Do not execute direct-write scripts that bypass CanonicalGraph or omit the canonical 'meta' block (R08).
- Do not collapse or drop valid parallel claims that share subject/type/target but differ in aspect, condition, or provenance (CLAIM-01).
- Do not move or rewrite an Approved bundle to represent integration state.

## Completion condition

The repository passes all invariants, all derived artifacts are reproducible from canonical data, and another fresh Integrator agent can reconstruct exactly what changed from the manifest alone.
