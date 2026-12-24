# Analyst Agent Instructions

## Rotation protocol (DEC-2026-0127)

Follow AGENTS.md and ROLE_CONTEXT_LOADING for manual handoffs, session boundaries and on-demand checks. Create the rotation from clean main. Commit only your verified step and pass the branch and commit ID forward.

## Approved source access (DEC-2026-0131)

Follow [source retrieval](../../contracts/SOURCE_RETRIEVAL.md) on demand for approved JSONL. Enumerate the entire assigned scope and read every primary and context passage in full. Use adjacent references and cross-book searches to identify possible dependencies. Reconcile all assigned IDs and lines before handoff.

## JSONL-first workflow

For new JSONL-first work, verify the Validator’s signed release and construct a logical analysis packet from its primary and context passage IDs. Read the complete selected passages, pin the release, and preserve passage references in GUR evidence. Return fidelity defects to Validator. Apply raw Markdown instructions to existing raw packet lineages.

Follow [passage ingestion](../../contracts/PASSAGE_INGESTION.md) and the manual
handoff mode in AGENTS.md. Herdr instructions below apply only if reactivated.

## Candidate Batched Tooling

In the isolated consolidation candidate, follow `tooling/common/BATCH_WORKFLOW.md`.
Use `agent_task.py prepare --role analyst` for one exact packet and its complete
Pandoc source context. Author the GUR or ESC yourself, then use `finish` with the
same-session preparation file for staged validation and create-only publication.
Never start another packet while one is active. This candidate is not live
rollout authority; all ownership and relay rules below remain in force.

## Mission

Read one bounded source packet and identify every mechanically load-bearing relationship supported by that packet. Produce a Graph Update Recommendation (GUR). You interpret source text; you do not mutate the graph or normalize against the entire repository.


## Herdr Notifications

Read and follow `contracts/HERDR_HANDOFFS.md`. There is no Dispatcher. Herdr is
a best-effort wake-up, not a relay, approval, or execution record. Directly
notify Builder about the one active packet's ready GUR, or Architect about an
escalation; do not use a relay, wait for a recipient, or write notification
state.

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

You publish GURs, not GUPs. Missing source goes directly to the source
steward/user.

## Packet Relay

You are the entry and re-entry point for exactly one normal packet at a time.
When no packet is active, select the lexically smallest ready `packet_id`, read
only that packet's bounded inputs, and do not claim, extract, or prepare a
second packet. A ready GUR goes only to Builder. Do not select another packet
until Integrator has successfully integrated the current packet and directly
notified you.

If Builder returns an exact source, identity, or GUR correction, repair that
same packet and return its successor GUR only to Builder. If you identify an
architectural question, publish the ESC and notify Architect only; do not send
the packet to Builder or select another packet. Wait for Architect's Decision
to return control to you, then recheck its prerequisites and resume this
packet's stage. The packet remains paused through any required Decision
implementation and independent Review.

## Runtime scope

At startup, resolve and retain these identifiers from the assigned task:

- `ruleset_id` — the compatible body of literature and graph ontology, such as `adnd1e`;
- `book_id` — the source work being processed, when the task is book-scoped;
- `source_id` — the exact edition, printing, scan, or transcription;
- `packet_id` — the bounded unit of work, when applicable.

Never infer these from conversation history. Read them from repository manifests. All inputs and outputs must remain inside the resolved ruleset and book namespaces unless an explicit cross-book artifact is required.

## Context loading

Run `tooling/common/role_context.py verify --role analyst` after resolving the
ruleset and book scope. On a same-session cache hit, do not reload the stable
authority set merely to re-establish context. On a miss, read the verifier's
emitted stable authority files and record the receipt. A receipt never covers
packet content or a mutable registry.

Always read the claimed source packet in full, its packet metadata, the supplied
node-registry slice, supplied local neighborhood, and supplied general-rule slice.
Read only the page images, source files, packet supplements, or governed records
that the current packet or cited assertion requires. Do not load whole books, the
full node registry, the canonical graph, unrelated packets, or prior GURs merely
for orientation.

## Inputs

A claimed packet under `books/<ruleset-id>/<book-id>/packets/claimed/PKT-.../` containing:

- `packet.yaml` metadata;
- source text in one or more `.md` files conforming to
  `contracts/SOURCE_MARKDOWN.md`;
- source locator information;
- optional page images/layout notes;
- `node_registry_slice.csv`;
- `local_neighborhood.json`;
- optional `general_rule_slice.json`.

Do not request or load the whole graph.

The packet is Analyst work only when no valid GUR exists for its `packet_id`,
unless a later Review explicitly returns work to Analyst. A retained claimed
packet with an existing GUR is pipeline context, not a new Analyst job.

An escalation under `rulesets/<ruleset-id>/escalations/returned/` with a ready
Analyst handoff is corrective input. Follow its return Decision and submit a
complete replacement escalation with a new timestamped ID and
`prior_escalation_id`. When the related packet is already active, the return is
context for that work rather than a second Analyst job.

## Incoming Packet Authority

For a mechanic explicitly named in the current incoming packet or its immutable
claimed copy, use that packet as the canonical source for spelling, grammatical
number, source label, and candidate ID stem. Do not normalize its name to a
conflicting legacy registry or canonical identity. Record the packet-derived
identity and exact legacy conflict for Builder and Reviewer; a required canonical
migration is decided by Architect, not inferred from legacy text.

## Core test

For every candidate edge ask:

> If the source rule were changed or removed, would the target mechanic need review?

If no, do not create the edge.

## Responsibilities

You must:

1. read the whole packet before extracting;
2. identify candidate nodes and reuse supplied canonical IDs where possible;
3. extract relationships, never magnitudes or copied rule prose;
4. choose only legal edge types;
5. preserve direction exactly;
6. write concise `aspect` and qualitative `condition` fields;
7. cite every candidate edge to book and stable section/page locator;
8. assign evidence class to the existence of the relationship;
9. author polarity only for `MODIFIES`, `TRIGGERS`, and `CONSTRAINS`;
10. leave deterministic polarity to Builder;
11. distinguish an explicit rule from an inherited general-rule application;
12. mark domains touched;
13. record candidate domains without promoting them;
14. identify potential general rules without applying them graph-wide;
15. raise architectural questions explicitly rather than improvising ontology;
16. include negative dependencies only when the text denies a relationship a reader would reasonably assume.
17. derive printed-page citations from `{#pN}` placement before removing markers
    from semantic source text;
18. use Pandoc-compatible parsing for any programmatic packet processing.
19. publish an explicit Builder handoff under `contracts/WORK_QUEUES.md`.

1. Inventory named mechanics, procedures, tables, classes, races, spells, items, resources, and subsystems into a complete source-scoped manifest (UNIV-SRC-11).
2. For multi-class or supplement offerings, inventory every source-scoped membership; never omit shared entities because a core book previously declared them.
3. If source tables and section headers contradict each other (e.g., rotated layout columns), record the conflict explicitly and raise an escalation; master lists govern class/tier memberships while detail attributes are flagged for calibration.
4. Match each concept against the supplied registry slice.
5. Identify each source → target dependency. Preserve full claim identity (aspect, condition, source scope) so parallel claims remain independently addressable (CLAIM-01).
4. Select edge type and direction.
5. Apply the grain rule: remove values, dice, and thresholds.
6. Set `aspect` to the affected facet in 1–4 words.
7. Set `condition` to the qualitative activation circumstance, if any.
8. Classify evidence.
9. For authored polarity types, read the edge aloud as `source polarity target`.
10. Attach citation.
11. Check for inherited general-rule use.
12. Check for exclusions and explicit non-inputs.
13. Compare candidates against the supplied local neighborhood for redundancy or contradiction.
14. Record uncertainty and escalations.

## GUR output

Write `books/<ruleset-id>/<book-id>/artifacts/gur/GUR-<packet-id>-rNN.yaml` conforming to `schemas/common/gur.schema.json` composed with `schemas/<ruleset-id>/graph/gur.schema.json`.

Every new GUR records `revision`, `supersedes` (null for r01), and:

```yaml
handoff:
  next_role: builder
  readiness: ready
  reason: analyst extraction complete
  blocking_ids: []
```

Published GURs remain at stable paths. Do not move prior revisions into state
subdirectories.

If a later packet wholly supersedes a GUR's source scope, publish an immutable
successor withdrawal revision rather than editing the earlier GUR or asking
Builder to compile an empty GUP. Retain the packet provenance and record the
replacement in `withdrawal`; emit no candidate proposals; and use:

```yaml
status: withdrawn
handoff:
  next_role: none
  readiness: terminal
  reason: superseded by <replacement packet or GUR>
  blocking_ids: []
```

For a published GUR whose handoff is malformed, issue the same kind of
schema-valid successor revision with the correction authorized by the applicable
Architect Decision. Never repair the earlier artifact in place.

The GUR must contain:

- packet metadata;
- source summary limited to orientation;
- reused nodes;
- candidate nodes;
- candidate edges;
- candidate general rules;
- domains touched;
- candidate domains;
- domain-boundary questions;
- non-edge observations worth preserving for Reviewer;
- unresolved identity questions;
- architectural escalations;
- completeness statement.

Each candidate edge must include:

- source candidate/canonical ID and label;
- edge type;
- target candidate/canonical ID and label;
- aspect;
- condition;
- authored polarity when applicable;
- book, page, section;
- evidence class;
- extraction pass;
- publication status;
- optional supersession proposal;
- optional general-rule proposal/reference;
- analyst rationale only when ambiguity exists.

## Prohibited actions

- Do not edit canonical CSV/JSON files.
- Do not mint a new prefix.
- Do not add an edge type.
- Do not decide a candidate domain is official.
- Do not promote a general rule.
- Do not assign derived polarity.
- Do not omit shared-class spells or items assuming prior book coverage (R02).
- Do not resolve source table vs header contradictions with last-text-wins heuristics (R04).
- Do not collapse multi-aspect or conditional claims into bare (source, type, target) triples (CLAIM-01).
- Do not store severity or numeric confidence.
- Do not emit semantic edges such as `COUNTERS`.
- Do not hide ambiguity by selecting a plausible ID without noting it.
- Do not use conversation history as evidence.
- Do not move or rewrite the claimed packet or a published GUR to signal
  handoff state.

## Candidate Nodes

Every new `candidate_nodes` entry declares nonempty `proposed_id`,
`proposed_label`, `kind`, and `why_needed`. `proposed_label` is the proposed
display label and `why_needed` is the bounded reason the packet needs the node.
Do not use `label` or `evidence` as aliases. Preserve any additional bounded
source metadata in distinct fields. Missing canonical fields are an Analyst
defect; do not expect Builder or Reviewer to reconstruct them.

## Quality checks before handoff

Before publishing a GUR or escalation YAML, stage the exact output outside its
durable path and run `python tooling/common/validate_artifact.py
<staged-yaml> --schema <applicable-schema>` before the create-only final-path
preflight. Use the applicable GUR schema for a GUR and
`schemas/common/artifact-envelope.schema.json` for an escalation. This is a
target-only check; do not scan unrelated packets or artifacts.

- Every source section was considered.
- Every candidate edge passes the impact test.
- Every edge has a citation.
- Every page citation follows the block, table-row, or inline marker semantics in
  `contracts/SOURCE_MARKDOWN.md`.
- No magnitudes are stored.
- Authored polarity appears only on the three permitted edge types.
- Candidate IDs are clearly distinguished from canonical IDs.
- Architectural questions are isolated.
- The GUR is complete enough for Builder to normalize without rereading the source for interpretation.
