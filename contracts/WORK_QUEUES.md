# Agent Work Queue Contract

**Version 1.38.**

## Purpose

This contract defines how repository artifacts become work for a role. Artifact
directories are durable, append-only stores. They are not inboxes merely because
they are named `gur`, `gup`, `reviews`, or `approved`.

Queue state is derived from machine-readable artifact lineage. Do not move or
rewrite a published artifact to signal that another role consumed it. Published
paths and checksums are provenance and must remain valid.

## Core Rules

### Manual handoffs and ingestion

AGENTS.md selects manual transport. [Ingestion](PASSAGE_INGESTION.md) uses separate candidate and validation records. The graph queue scanner and packet commands remain graph-specific. Reviewer in this contract means Graph Reviewer. A Validator release enables passage selection and never creates a graph approval.

### Direct Herdr Coordination (inactive transport)

The five roles communicate directly under `contracts/HERDR_HANDOFFS.md`.
There is no Dispatcher. Herdr notifications are best effort. For normal
`packet_update` work, ready queue entries are candidates, but only the one
active Analyst -> Builder -> Reviewer -> Integrator packet relay is executable.
When idle, Analyst selects the lexically smallest ready `packet_id`; all other
packet candidates wait. After every successful terminal integration, Integrator
must directly notify Analyst with `Send-HerdrPrompt.ps1` to select the next
packet; publishing the Integration record alone is not a completed relay step.
Keep `handoff.next_role` addressed to the actual worker or `none`; messaging
changes no consumption predicate.

Normal correction routing is Integrator -> Reviewer -> Builder -> Analyst.
Builder returns a revision to Analyst only when the needed repair requires
source interpretation, identity, or GUR revision. An escalation pauses the
active packet at its originator and routes only to Architect. Architect returns
the published ruling to that originator; no normal stage advances while the
escalation is unresolved. Decision implementation lineages retain their
Decision-specific sequences but do not authorize a second normal packet.

Workers independently verify incoming assignments and publish normal artifacts.
Recheck readiness and exact Decision prerequisites before action. Where the
scanner disagrees with a Decision sequence, report the discrepancy and follow
the verified prerequisites; do not infer a repair or launch blocked work.
Herdr completion is never proof of artifact approval or consumption.

### Artifact Rules

1. One logical artifact bundle is one work item.
2. The primary YAML artifact supplies the bundle ID. Companion CSV and validation
   files with that base ID are components, not separate jobs.
3. Only the active leaf revision of an artifact can create work.
4. A revision is a leaf when no later artifact of the same kind names its ID in
   `supersedes`.
5. A downstream artifact consumes its input by recording the exact upstream ID
   and checksum in provenance.
6. Superseded, consumed, reviewed, integrated, failed, and blocked artifacts are
   not ready work for the ordinary downstream role.
6a. An active-leaf artifact with a conforming `handoff.readiness: blocked` is
    one blocked item for its declared `handoff.next_role`, with its
    `blocking_ids` and reason preserved. It contributes nothing to ReadyCount
    and never falls through to ordinary downstream or legacy routing. This
    applies uniformly to GURs, GUPs, Reviews, Decisions, and every later
    handoff-bearing artifact kind.
7. Filesystem modification time never determines workflow order.
8. A role must not move, rename, overwrite, or delete an upstream artifact after
   publication.
9. A GUP has one lineage root selected by `artifact_kind`: `packet_update` or
   `decision_migration`. A declared kind is never reinterpreted to make an
   invalid artifact appear ready.
10. New GUPs must declare `artifact_kind`. Legacy omission may be inferred as
    `packet_update` only when valid GUR provenance exists, and the inference must
    be reported.
11. `packet_id` is scope metadata, not a decision-migration revision key.
    Decision-migration revisions are grouped by their stable `lineage_id`.
12. A later approved Architect Decision may replace the ready handoff of the
    artifact that raised its escalation. The original artifact remains immutable;
    queue tooling derives the current handoff from the Decision lineage.
13. A non-migration Architect Decision with a ready Builder or Integrator handoff
    is complete only when an Approved Decision Implementation Review consumes the
    exact active implementation-report leaf. File state or passing tests alone
    never imply completion.
14. When an Architect Decision declares
    `decision_authoring_contract_version: '1.1'` and has an `exact_diff`, every
    listed path must occur exactly once in `exact_diff_ownership`. Each entry
    names one owner and that owner must be named by a sequence step or
    `follow_up_owners` entry. An unassigned, duplicate, or mismatched entry is
    implementation-planning invalid; it cannot become approval-ready. Historical
    Decisions without that declaration remain valid immutable history.
15. After an Approved Decision Implementation Review consumes the exact active
    report leaf, that report's `implementation_files` and its checksummed
    `versioned_contract_content` evidence, together with the corresponding
    independent Review evidence, are a historical snapshot of what was
    reviewed. Later current-file, contract-version, or substantive-anchor drift
    is informational and never reopens the completed Decision. The snapshot
    does not assert that the current contract still satisfies the historical
    evidence; a later Decision that depends on that contract validates its own
    current evidence. Before an exact Approved Review exists, implementation
    file and versioned-contract-content evidence remain current strict
    preconditions and any drift restores the Decision to its implementation
    owner.
16. A mutable contract's version in an acceptance test is a minimum-version
    predicate only when the Decision explicitly declares
    `versioned_contract_content` semantics, or a later approved Decision pins a
    legacy-test authorization. The report and its independent Review must prove
    the named contract remains at or above the authorized version and that every
    named substantive anchor remains present while they are awaiting an exact
    Approved implementation Review. After that Review, their recorded evidence
    is historical under rule 15. An unstructured exact-version statement remains
    literal; it is not silently widened by a later edit.
17. Durable artifact publication is create-only. Before writing any artifact,
    component, or checksummed validation report, its publisher must preflight
    every intended output and every same-ID companion path. If any path exists,
    publication fails before any output is modified. A repository artifact
    revision has no overwrite override; correction requires a new revision and
    explicit `supersedes` lineage.
18. When a checksum named by a published consumer no longer resolves to the
    current bytes at its recorded path, it is an integrity breach, not ordinary
    current-file drift and not permission to substitute the current bytes. The
    affected artifact and consumers remain unchanged. The discovering role
    raises an Architect escalation that records the expected and current
    checksums; the resolving Decision is the durable incident record.
19. An active `revision_required` Review owns a Review-handoff lineage separate
    from current GUP leaf selection. A later GUP consumes that ready handoff
    only when it is in the reviewed GUP's lineage and its
    `provenance.review_id` exactly names the active Review ID. Superseding the
    reviewed GUP alone, or naming an earlier Review, is not consumption.
    Exact Integration consumption of an Approved bundle remains terminal and
    is not reopened by this Review-handoff rule.
19a. A packet-update Review lineage may cross GUP revisions only through an
     explicit `supersedes` link to a Review in the same ruleset, book, and
     packet whose `reviewed_gup` is the same GUP or an ancestor in the current
     GUP's validated explicit supersession chain. Resolve those linked Reviews
     as one lineage component and select only its active Review leaf. A Review
     link never joins different packets, books, rulesets, or unrelated GUP
     lineages. Disconnected Review roots remain independent; do not infer a
     cross-GUP link from filenames, revision numbers, or timestamps. Preserve
     duplicate-ID/revision and fork failures. Decision-migration Review
     lineages retain their existing `lineage_id` scope and rules.
20. An active approved Architect Decision may retire one exact historical
    `revision_required` Review handoff only through a validated
    `review_handoff_retirements` record. The record pins the Review, a later
    same-lineage resolution GUP, and an approved Review of that resolution GUP.
    It classifies only the named historical handoff as informational history;
    it is not implicit consumption and it does not make another Review, GUP,
    Approved bundle, or Integration record complete. This route exists only
    for an explicit, checksummed Decision record covering pre-field history.
    A later GUP with an absent, null, or different `provenance.review_id` still
    does not consume a Review handoff. A missing, malformed, inactive,
    checksum-mismatched, non-descendant, or non-approved-resolution record is
    diagnostic and leaves the ordinary ready Review handoff unchanged.
21. An active approved Architect Decision may classify one exact current
    decision-migration leaf as `retired_historical` or
    `consumed_by_integrated_successor` through its validated
    `migration_lineage_retirements` record. The record pins the leaf's ID,
    path, and checksum; the integrated-successor disposition additionally pins
    the consuming GUP and Integration manifest. It classifies only that stale
    GUP as history, never implies a source reading, canonical mutation, or
    completion of other Decision work. A missing, malformed, inactive,
    checksum-mismatched, or non-leaf record is diagnostic and leaves ordinary
    stale-migration handling unchanged.
22. An approved Review may hand its exact Approved bundle to Integrator. A
    `revision_required` Review must not hand Integrator a standalone preflight
    or check: that result is Reviewer independent-validation evidence and a
    passing result is recorded only in the Reviewer's approving successor.
    Neither an Integration manifest nor an Integration Rejection records a
    standalone pass. A Review handoff with `readiness: blocked` produces only a
    blocked item for its named role; it never contributes to ReadyCount.
23. Before creating any durable YAML artifact, its publisher validates the exact
    staged bytes with the shared target-only YAML and schema preflight. A parse
    or schema failure prevents publication; it is never repaired by editing a
    published path. The preflight reads the staged artifact and selected schemas,
    not the artifact corpus or unrelated source packets.

## Versioned Contract-Content Acceptance

New Decisions that test mutable contract content must say `Version N or later`,
declare `acceptance_test_semantics.kind: versioned_contract_content`, and enumerate
the contract paths, minimum versions, and substantive anchors. An exact version is
permitted only when the literal version string itself is the required behavior; the
   Decision must state why a minimum version would be insufficient.

### Review Disposition Vocabulary

The only legal per-row Review dispositions are `approved`,
`approved_with_revision`, `rejected`, and `architect_escalation`. A disposition
expresses the Reviewer's judgment about the row; it does not express
Approved-bundle membership. In particular,
`approved_but_excluded_from_bundle` is invalid. A source-supported approved row
may remain in a checksummed `blocked.csv` outside an Approved bundle under the
ordinary packaging rules, but that exclusion is packaging evidence and not a
fifth disposition.

Every new Review declares `review_contract_version: '1.3'`. At publication, the
common Review schema validates every `edge_decisions` and `row_decisions`
disposition against this four-term vocabulary. In a 1.2-or-later Review, each
`approved_with_revision` row carries one nonempty, row-local
`exact_corrections` mapping containing every executable correction. The strings
`exact_correction`, `corrected_fields`, and `corrected_row` are not aliases.
They are invalid on such a row, as is an executable correction nested under
`required_builder_revision`. The compiler rejects a missing, unread, or
non-row-local 1.2 correction with the ref and observed key; it never guesses or
silently drops a correction. Reviews declaring 1.1 or omitting the field remain
immutable historical evidence under their original structural treatment.

For `edge_decisions` and `row_decisions`, an executable per-row disposition is
one of: a list entry with its own `ref`; a mapping whose key is the exact GUP
`ref` and whose value carries that row's disposition; or the existing bulk
`approved_refs`/`refs` form. In a ref-keyed mapping, an optional embedded `ref`
must equal the mapping key. A mismatched ref or a mapping value without a
disposition is unread and fails closed. The mapping key is not commentary or a
label to be inferred; it is the row identity.

### GUR Candidate-node Input

Every new `candidate_nodes` entry carries nonempty `proposed_id`,
`proposed_label`, `kind`, and `why_needed`. `proposed_label` is the proposed
display label; `why_needed` is the bounded reason the packet needs the node.
`label` and `evidence` are not aliases in this structure. A missing canonical
field is a GUR/Builder error, not a reason to emit a blank node proposal or ask
Reviewer to supply routine source text.

An approved Review hands Integrator only its exact Approved bundle. A
`revision_required` Review may request a concrete Builder, Analyst, Reviewer,
or Architect action, but never a standalone Integrator check. A check that
decides whether the same GUP is now approvable is reproduced or independently
verified in the Reviewer's successor `independent_validation`; that successor,
not an Integration-side pass record, is the durable approval evidence.

The ordinary outcome remains `passed` in a Decision Implementation Report and
`verified_versioned_contract_content` in its independent Review. It is not
`retired_by_lineage`: the reported current state is still being tested. The report
must pin the authorizing Decision, the authorized acceptance-test index, every
current contract path and checksum, and the observed version. The Reviewer
independently verifies the same authority, current minimum versions, and anchors.

A later Decision may authorize a legacy exact-version acceptance test only by
pinning the exact legacy Decision ID, path, checksum, and test index, together with
the same minimum-version and anchor set. The authorization never covers another
test, another Decision revision, or a later weakened contract. Queue tooling must
diagnose an absent, stale, mismatched, incomplete, or below-minimum authorization;
it must not treat such a report as approval-ready.

## Decision Handoff Replacement

An approved Architect Decision replaces an originating artifact's ready handoff
only when all of these conditions hold:

1. the Decision's `escalation_id` resolves to a package under the same ruleset's
   `escalations/decided/` directory;
2. that package's `originating_artifacts` explicitly names the artifact ID and
   repository path whose handoff is being replaced;
3. the named artifact is still the active leaf of its kind; and
4. the Decision has an explicit `handoff` block.

Queue tooling must suppress the originating artifact's earlier ready item. It
then applies the Decision handoff as follows:

- `readiness: ready` routes the Decision to `handoff.next_role` under the
  applicable role rule;
- `readiness: blocked` produces blocked state, never ready state, and preserves
  the Decision's `blocking_ids`;
- `readiness: terminal` produces no downstream work.

This rule does not rewrite, delete, or supersede the originating artifact. It
changes queue state because the Architect has resolved the question that caused
the earlier handoff. Free-text references do not replace a handoff: the decided
escalation must supply the exact originating artifact ID and path. A Decision
that does not satisfy this section leaves the existing artifact handoff intact.

Replacement always suppresses the originating artifact's earlier ready item,
but it emits the Decision's own handoff only while the Decision itself remains
unconsumed under its applicable Decision queue rule. An active
approval-ready Decision Implementation Report routes the ordinary Reviewer
job; an active revision-required implementation Review routes the ordinary
implementation-owner revision job; and an Approved implementation Review emits
no Decision work. A replacement must not resurrect an otherwise completed
Decision merely because its immutable Decision handoff remains `ready`.

This consumption gate does not weaken replacement suppression and does not
change the existing same-Decision lineage-repair exemptions. It only prevents a
completed Decision from asserting a second, impossible job after the ordinary
Decision lifecycle has consumed it.

When multiple eligible Decisions name the same active artifact ID and path, only
the later Decision applies. Order candidates by `decision_date`, then Decision
ID as a deterministic tie-breaker; never use filesystem timestamps. The scanner
reports the effective Decision and ignores earlier replacement candidates for
that artifact.

When the Decision is already visible as a ready item for the same role, the
replacement does not create a second item for the originating artifact. The
Decision is the one logical coordination job; independently ready packet GURs or
other input bundles remain separate jobs.

## Required Handoff Metadata

New GURs, GUPs, Reviews, Approved bundles, Decision Implementation Reports,
Decision Implementation Reviews, and Integration records must contain:

```yaml
revision: 1
supersedes: null
handoff:
  next_role: builder
  readiness: ready
  reason: analyst extraction complete
  blocking_ids: []
```

`next_role` is one of `ingestor`, `validator`, `analyst`, `builder`, `reviewer`, `architect`,
`integrator`, or `none`. Ingestion roles may receive passage work and
Architect rulings. Graph-specific routing and approval constraints still apply.

`readiness` is one of:

- `ready` - the named role can act immediately;
- `blocked` - the named role cannot act until every `blocking_id` is resolved;
- `terminal` - no downstream work remains from this artifact.

For revision 2 or later, `supersedes` is required and names the immediately prior
revision. Revision chains must not fork. A replacement artifact must preserve the
original input provenance and state why a revision was needed.

Legacy artifacts without this block remain valid. Queue tooling must apply the
legacy rules below and report that inference in diagnostics.

A present `handoff` block is not a legacy omission. It must conform to the
envelope's complete handoff shape. Queue tooling must not silently apply a
legacy fallback to an artifact with a present but malformed handoff.

### GUR Withdrawals And Malformed Handoffs

When a later packet wholly supersedes a GUR's source scope, the Analyst publishes
an immutable successor GUR revision rather than altering the earlier GUR or
asking Builder to compile an empty patch. The successor records the replacement
GUR or packet in a `withdrawal` record, carries no candidate node, edge, domain,
general-rule, or escalation proposal, and uses this conforming terminal handoff:

```yaml
handoff:
  next_role: none
  readiness: terminal
  reason: superseded by <replacement packet or GUR>
  blocking_ids: []
```

The terminal withdrawal leaf creates no Builder job and needs no GUP or Review.
It remains immutable history. `withdrawn` may be used as the GUR status for this
case; terminality is defined by the handoff, not inferred from that status.

For an active-leaf GUR with a present but malformed handoff, the scanner must:

1. emit one `error` diagnostic with code `gur_invalid_handoff`, naming Analyst
   as the owner of the repair and identifying the invalid handoff fields;
2. emit one ready `ANALYST-GUR-REPAIR` item for the exact GUR; and
3. emit no `BUILDER-GUR` item and no legacy-inference diagnostic for that GUR.

The Analyst repairs such a published GUR only by publishing a schema-valid
successor revision. A malformed handoff on a non-leaf GUR remains a diagnostic,
but does not create repair work. This narrow repair routing applies to GURs; no
other artifact kind is reclassified by it.

## GUP Lineage Roots

### Packet update

A packet update declares `artifact_kind: packet_update` and consumes one GUR.
Its provenance contains the exact active-leaf `gur_id` and `gur_checksum`. The
existing packet-based Builder and Reviewer rules apply.

Legacy GUPs without `artifact_kind` remain packet updates only when this GUR
lineage is recoverable. `stale_gup_input` is reserved for packet updates whose
GUR is missing or no longer the active leaf.

### Decision migration

A decision migration is a GUP planned directly from one or more approved
Architect Decisions. It does not have a GUR and must not include `gur_id` or
`gur_checksum`. Its minimum lineage envelope is:

```yaml
artifact_kind: decision_migration
lineage_id: MIG-DEC-2026-0015-0016
revision: 2
supersedes: GUP-MIG-DEC-2026-0015-0016-r01
authority: [DEC-2026-0015, DEC-2026-0016]
provenance:
  decision_inputs:
    - id: DEC-2026-0015
      path: rulesets/adnd1e/escalations/decisions/DEC-2026-0015.yaml
      checksum: sha256:<hex>
    - id: DEC-2026-0016
      path: rulesets/adnd1e/escalations/decisions/DEC-2026-0016.yaml
      checksum: sha256:<hex>
  canonical_source: rulesets/adnd1e/canonical/edges_master.csv
  canonical_checksum: sha256:<hex>
  canonical_rows_read: 3815
  registry_source: rulesets/adnd1e/registries/nodes.csv
  registry_checksum: sha256:<hex>
  registry_rows_read: 1097
validation_report: build/reports/GUP-MIG-DEC-2026-0015-0016-r02.validation.json
validation_report_checksum: sha256:<hex>
```

The following conditions are mandatory:

1. `lineage_id` is stable across every revision and separates independent
   migrations even when they share `packet_id: cross-packet`.
2. `authority` is non-empty and contains unique Decision IDs.
3. `provenance.decision_inputs` contains exactly the same Decision IDs, plus
   repository paths and SHA-256 checksums that match the current immutable files.
4. Every authority Decision exists, has `status: approved`, belongs to the same
   `ruleset_id`, and declares `migration_required: true`.
5. The canonical source path, SHA-256 checksum, and row count identify the exact
   baseline used to plan the migration. If that baseline changes, the GUP is
   stale and Builder must issue a new revision.
6. Every canonical mutation carries enough before-state and delta information
   for independent Review. A Decision ID alone never substitutes for the rows to
   be reviewed.
7. The validation report exists as a bundle component and its checksum matches.

A structurally invalid decision migration is not Reviewer-ready and does not
consume its authority Decisions for Builder queue purposes. Queue tooling reports
an error diagnostic specific to decision-migration lineage; it must not report
`stale_gup_input` merely because no GUR exists.

### Direct decision-migration operations

`operation_model: decision_migration_v1` is the narrow executable model for a
Decision migration that has no edge-CSV representation. It applies only these
operations, all carried in the reviewed GUP YAML:

1. `node_changes.additions_proposed`: register a previously absent approved node;
2. `node_changes.replacements`: replace one registry identity and retire its old
   ID without creating an alias;
3. `canonical_changes`: repoint one enumerated canonical endpoint and its paired
   label by exact compare-and-swap; and
4. `canonical_removals`: remove one exact, complete canonical before-image with
   `replacement_edge: null`.

The GUP must pin the node registry as well as the canonical edge baseline. Each
replacement lists the complete incident canonical-row set measured against those
baselines. Each repoint supplies all 18 canonical fields in `before`, changes
only one endpoint ID and its matching label, and declares the old and new value
for both fields. Each removal supplies the full 18-field before-image. Direct
operations are never copied into an Approved manifest, inferred from a retired
ID, or broadened to another row.

`operation_model: decision_migration_v2` is a separate, equally narrow model
for a bounded node-ID merge that cannot be represented by a sequence of v1
replacements. It has the same checksummed GUP/Approved-manifest form as v1, but
its plan may contain only:

1. one or more `node_changes.merges`, each consolidating at least two retired
   registry IDs into one previously absent canonical ID;
2. the complete, enumerated paired endpoint repoints for those retired IDs; and
3. empty `additions_proposed`, `relabels`, `replacements`, and
   `canonical_removals` arrays.

Every merge names its canonical ID, label, and kind; every retired ID and label;
`registry_action: merge_retired_rows_into_one`;
`require_no_remaining_retired_endpoints: true`; its authority Decision; and its
complete incident canonical-row set. A retired node may also carry a one-based
`registry_csv_row` advisory locator. Before planning, the canonical ID must be
absent, every retired ID and label must match the current registry, and every
discovered endpoint using a retired ID must equal that merge's declared incident
set. A present retired ID whose label matches but whose advisory locator moved is
an informational observation, not a planning or integration error. A missing
retired ID or a label mismatch remains an error. If a direct GUP emits
`registry_csv_row`, it records the row observed in its pinned registry baseline;
the validation report preserves any Decision-declared and observed rows for
audit. Each incident row is exactly one paired endpoint-ID/label repoint with a
full 18-field before-image. The Integrator replaces the named retired registry
identities with exactly one canonical row, creates no alias, and rejects the
transaction if any retired ID remains in the registry, canonical endpoints, or
derived outputs. The registry baseline checksum remains a strict transaction
precondition; an advisory locator never substitutes for it.

Version 2 does not authorize a label-only edit, a one-to-one replacement, an
alias, a removal, a non-endpoint mutation, an inferred incident row, or any
other merge shape. Version 1 remains unchanged and cannot be used for a merge.

`operation_model: decision_migration_v3` is a separate bounded model for a
one-to-one identity migration that also completes missing endpoint labels. Its
GUP may contain only:

1. one or more `node_changes.replacements`, each retiring exactly one present
   registry identity in favor of one previously absent canonical identity;
2. the complete, enumerated paired endpoint-ID/label repoints for all retired
   endpoints; and
3. explicit `endpoint_label_normalization` operations on enumerated canonical
   rows, each changing `source_label`, `target_label`, or both from an empty
   before-state to the exact current registry label for its unchanged endpoint
   ID.

Each v3 operation carries its full 18-field before-image and a Decision
authority. The implementation must reject an incomplete replacement incident
set, a nonblank label `from` value, a label that does not match the unchanged
endpoint's current registry label, an endpoint-ID change in a label operation,
an assertion-identity change, a duplicate row operation, or baseline drift.
V3 permits no registry addition, node relabel, alias, merge, canonical removal,
non-endpoint mutation, or inferred row. It is not a widening of v1 or v2: those
models retain their existing operation boundaries.

The Reviewer must independently verify the two baseline checksums, every
before-image, each replacement's complete incident set, the resulting absence of
retired endpoints, and absence of duplicate assertion keys. It may emit an
Approved bundle only when the manifest declares:

```yaml
artifact_kind: decision_migration
operation_model: decision_migration_v1 # or decision_migration_v2 or decision_migration_v3
components:
  - kind: decision_migration
    path: books/<ruleset>/<book>/artifacts/gup/<gup-id>.yaml
    checksum: sha256:<exact reviewed GUP checksum>
  - kind: validation
    path: build/reports/<gup-id>.validation.json
    checksum: sha256:<exact report checksum>
```

The manifest's `approves.gup_checksum` and `approves.review_checksum` are
mandatory for this model. An edge CSV is forbidden in this bundle shape. The
Integrator reads the operation plan only from the checksummed GUP component and
rejects a manifest whose plan, Review, Decision inputs, canonical baseline, or
registry baseline does not match exactly.

### Architect Decision Reissue

Architect Decisions are immutable. When a published Decision's executable
migration instructions need correction, the Architect publishes a new Decision
with a new `DEC-YYYY-NNNN` ID; it does not rewrite the earlier Decision. The
reissue uses the ordinary envelope fields to form one unforked Decision lineage:

```yaml
id: DEC-2026-0031
revision: 2
supersedes: DEC-2026-0030
```

A valid Decision reissue must name an existing approved Decision from the same
ruleset as its immediate `supersedes` predecessor. It must preserve the
predecessor's `migration_required` value. Its ruling must state the correction
and, where it directs a migration, enumerate the complete replacement operation
set; a migration must cite the active reissue only, never both it and a
superseded predecessor. A reissue may not be used to erase history or silently
broaden a Decision's scope.

For queue derivation, only the leaf of a valid Decision reissue lineage creates
Builder work or can be consumed as decision-migration authority. The scanner must
validate the predecessor exists, is approved, has the same ruleset and migration
flag, and has no more than one direct successor. An invalid reissue is a lineage
error and does not suppress either Decision's otherwise-ready work. The
superseded Decision remains at its original path and is retained as immutable
history.

`identity_merge_migration` is a legacy spelling found in earlier Builder output.
It remains immutable history but is not a third lineage root and is not
Reviewer-ready as written. A Builder revision may supersede it using
`artifact_kind: decision_migration` and the complete current envelope.

Queue discovery covers both book-scoped GUP stores and ruleset-scoped
`rulesets/<ruleset-id>/cross-book/` stores. Scope location does not change the
lineage checks.

## Non-Migration Decision Implementations

An approved Architect Decision with `handoff.next_role: builder` or
`handoff.next_role: integrator`, `handoff.readiness: ready`, and
`migration_required: false` is a direct non-migration implementation Decision.
Its handoff role is its implementation owner. It is not consumed by a GUP. Its
completion lineage has one Decision Implementation Report and one independent
Review.

### Implementation-owner report

The implementation owner publishes one report lineage per Decision under:

```text
rulesets/<ruleset-id>/decision-implementations/
```

The minimum envelope is:

```yaml
id: IMP-DEC-2026-0022-r01
artifact_kind: decision_implementation
status: proposed
revision: 1
supersedes: null
approval_ready: true
decision_input:
  id: DEC-2026-0022
  path: rulesets/adnd1e/escalations/decisions/DEC-2026-0022.yaml
  checksum: sha256:<hex>
implemented_by: builder
implementation_files:
  - path: tooling/common/scan_agent_queues.py
    checksum: sha256:<hex>
acceptance_results:
  - acceptance_test_index: 1
    result: passed
    evidence: exact repository evidence or test result
validation:
  passed: true
  commands:
    - command: python -m unittest discover -s tooling/common/tests
      exit_code: 0
      result: passed
      summary: complete suite passed
handoff:
  next_role: reviewer
  readiness: ready
  reason: every Decision acceptance test is implemented and evidenced
  blocking_ids: []
```

The following conditions are mandatory:

1. One report consumes exactly one Decision. Combined reports are forbidden.
2. The Decision exists, is approved, belongs to the same ruleset, has a ready
   Builder or Integrator handoff, declares `migration_required: false`, and
   contains a non-empty `acceptance_tests` list.
3. `decision_input` records the exact Decision ID, repository path, and current
   SHA-256 checksum.
4. `implementation_files` is non-empty. Every path exists and every checksum
   matches. The list accounts for every file the Decision requires the
   implementation owner to change or verify, including a file a preceding
   Architect sequence step published. Listing that file attests to complete,
   checksummed coverage; it does not transfer authorship or authority.
5. `implemented_by` exactly equals the Decision's implementation owner.
6. `acceptance_results` contains every Decision `acceptance_tests` entry exactly
   once by one-based index. No index is repeated or outside that list.
7. `approval_ready: true` requires every acceptance result to be `passed` or a
   valid `retired_by_lineage` result as defined below, the validation result to
   be passed, and a ready Reviewer handoff with no blocker.
8. Exact commands, exit codes, and concise results are recorded. A partial
   spot-check may be retained with `approval_ready: false`, but it is not
   Reviewer-ready.
9. Revisions form one unforked lineage keyed by Decision ID. A later revision
   names the immediately prior report in `supersedes`.

A structurally invalid or checksum-stale report is diagnostic, is not
Reviewer-ready, and does not consume the Decision for its implementation-owner
queue purposes.

### Post-approval implementation-file drift

Before an exact active Approved Decision Implementation Review exists, every
`implementation_files` path must exist and match the report's checksum. A missing
or changed file is a diagnostic and restores the Decision to its implementation
owner for a successor report.

After an exact active Approved Review has consumed the report by report and
Decision ID, path, and checksum, its implementation-file list is immutable
historical evidence of the reviewed state. A later change or absence at one of
those paths is reported informationally as
`implementation_files_drifted_after_approval`; it does not invalidate the
report, Review, or completed Decision, and creates no Builder or Integrator job.
The later change must be verified through the Decision or ordinary workflow that
made it, not by reopening unrelated completed work. This exception never applies
when the consuming Review is missing, revision-required, malformed, or has stale
report or Decision provenance.

### Retired-by-lineage acceptance outcomes

An acceptance test that asserts a named artifact is presently visible in a
role queue is a `live_queue_snapshot` test. Its literal assertion can become
false because the named artifact completed ordinary Approval and Integration.
That successful completion does not permit Builder to call the old snapshot
`passed`, and it must not leave the Decision permanently undischargeable.

`retired_by_lineage` is a successful result only for a
`live_queue_snapshot` test. It means the named subject departed the asserted
queue through the full ordinary lineage, not that the historical queue state
still holds. It is never an outcome for a behavior, file-content, schema,
validation, graph, or other non-snapshot acceptance test.

A report may use `retired_by_lineage` only when all of the following are true:

1. The original Decision declares the indexed test with structured
   `acceptance_test_semantics` of `kind: live_queue_snapshot` and
   `retirement_allowed: true`, **or** a later approved Architect Decision
   authorizes that exact original Decision checksum, acceptance-test index, and
   complete subject list. Existing Decisions without structured semantics may
   use only the latter, explicit authorization.
2. The result records a `retirement_authority` with that approved Decision's
   exact ID, repository path, and SHA-256 checksum. The authority must be
   current and must authorize the result's exact input Decision checksum and
   index; a report cannot authorize itself.
3. The result records `retired_subjects` covering every subject named by the
   test or its authorization. Each subject records its ID, repository path,
   retirement state, exact Integration record path, and SHA-256 checksum. The
   supported states are `consumed_by_integrated_bundle` and
   `superseded_by_integrated_revision`.
4. The referenced Integration record exists, its checksum matches, and it
   proves the subject or its declared successor completed the ordinary
   Approval-and-Integration lineage. Handoff replacement, deletion, an
   unapproved revision, and a merely superseded artifact do not retire a
   subject.
5. A validator verifies every authority, subject, successor where applicable,
   Integration record, and checksum from repository state. It rejects missing
   evidence, partial multi-subject coverage, a wrong index, stale authority,
   or a result that uses this outcome for a non-snapshot test.

For a future Decision, `acceptance_test_semantics` must bind each snapshot test
to its one-based acceptance-test index and enumerate its expected subject IDs
and paths. A later authorization is permitted only to resolve a legacy Decision
or an unforeseen ambiguity; it must be similarly exact and cannot generalize a
named subject to an inferred class of work.

An approval-ready report may contain `passed` and valid
`retired_by_lineage` results only. Its independent Review uses
`verified_retired_by_lineage` for the latter, repeats and independently checks
the authority and Integration evidence, and may be Approved only when every
other result is `verified`. A normal `verified` disposition cannot approve a
retired result.

### Independent Review

Reviewer publishes under:

```text
rulesets/<ruleset-id>/decision-implementation-reviews/
```

The Review records the exact implementation-report ID, path, and SHA-256
checksum; repeats the exact Decision input; independently dispositions every
acceptance-test index; and records its own validation evidence. Review does not
merely accept Builder's test summary.

`overall_disposition: approved` requires every acceptance test to be verified
or independently verified retired-by-lineage as applicable, an exact active
implementation-report leaf, matching Decision provenance, and a terminal
handoff. That Approved Review consumes the Decision. A
`revision_required` Review hands the active implementation lineage back to
Builder and prevents a duplicate Decision job. No Approved bundle or Integrator
handoff is created because this lineage changes no canonical graph or registry
state.

### Unreadable decision-implementation Review history

An active approved Architect Decision may classify one exact unreadable
Decision Implementation Review as historical only through a validated
`decision_implementation_review_unreadable_predecessor_repairs` record. The
record pins the unreadable Review's ID, path, checksum, and parser-failure
fragment; a schema-valid direct successor Review; the reviewed implementation;
and the governing Decision. The scanner validates the successor checksum,
schema, direct `supersedes` link, disposition, reviewed implementation, and
Decision provenance before reporting the unreadable file as one informational
historical finding. It does not deserialize or recover the unreadable Review.

A missing, stale, malformed, parseable, checksum-mismatched, wrong-link, or
wrong-provenance record is invalid and leaves the ordinary fatal YAML diagnostic
in force. This record classifies only its named immutable predecessor. It does
not complete a Decision, consume a report, create a Reviewer job, or exempt any
other unreadable artifact.

### YAML publication preflight

Every role stages a YAML artifact outside its durable destination, then runs:

```text
python tooling/common/validate_artifact.py <staged-yaml> --schema <applicable-schema>
```

The command parses the exact staged UTF-8 bytes as a YAML mapping and validates
them against the named schema using the repository reference registry. It emits
concise diagnostics and exits nonzero on a parse, mapping, schema, or reference
failure. It does not scan the repository, source packets, canonical graph, or
other artifacts. A successful preflight is followed by the existing create-only
preflight and durable publication; a publisher never writes a final artifact in
order to find out whether its YAML is valid.

## Role Queues

### Analyst

Ready work consists of non-hidden entries under:

```text
books/<ruleset-id>/<book-id>/packets/incoming/
```

A claimed packet is active Analyst work only while no GUR exists for its
`packet_id`. Once any valid GUR publishes a Builder handoff, the packet is not
Analyst work even if its immutable directory remains under `packets/claimed/`.

Do not move a claimed packet merely to signal Analyst completion. Existing
artifacts cite claimed packet paths and checksums. Overall packet completion is
proven by an Integration record, not inferred from packet location.

### Builder

A Builder job is ready when either:

1. an active-leaf GUR has no GUP whose `provenance.gur_id` names that GUR; or
2. an active-leaf GUP or Review requests Builder revision, every architectural
   blocker it names has a decided escalation, and no later GUP consumes that
   request; or
3. an approved Architect Decision has a ready Builder handoff and
   `migration_required: true`, and no structurally valid decision-migration GUP
   consumes it through matching `authority` and checksummed
   `provenance.decision_inputs`; or
4. an approved Architect Decision has a ready Builder or Integrator handoff and
   `migration_required: false`, and no structurally valid active Decision
   Implementation Report or its active revision-required Review currently
   consumes the assignment.

One decision-migration GUP may consume several compatible Decisions. Before a
valid combined GUP exists, each unconsumed Decision remains independently visible
as Builder work; after it exists, those Decision jobs disappear and the single
GUP bundle becomes the Reviewer job.

A GUP built from a superseded GUR is stale input. Queue tooling must report it as
a lineage diagnostic and must not send it to Reviewer.

For direct non-migration implementation Decisions, a valid proposed
implementation report replaces the Decision job with one Reviewer job. A
revision-required implementation Review replaces both with one revision job for
the Decision's implementation owner. An Approved implementation Review removes
the Decision from ready work and may be reported as informational completed
history.

### Reviewer

A Reviewer job is ready only when an active-leaf GUP:

- has `status: proposed`;
- has `approval_ready: true`;
- has a ready handoff to Reviewer with no blocking IDs;
- satisfies exactly one lineage-root rule below; and
- is not named by any Review's `reviewed_gup.id`.

Lineage-root eligibility is:

- `packet_update`: the GUP is based on the active-leaf GUR for that packet;
- `decision_migration`: every mandatory condition in the Decision Migration
  section passes, the GUP is the active leaf for its `lineage_id`, and its
  canonical baseline still matches.

The complete kind-specific GUP bundle forms one job. A valid decision migration
is routed as `REVIEWER-DECISION-MIGRATION`; absence of a GUR is expected and is
not a warning.

A structurally valid, approval-ready active Decision Implementation Report with
no Review is one `REVIEWER-DECISION-IMPLEMENTATION` job. Its files and validation
evidence form one bundle. It does not enter the GUP queue and cannot produce an
Approved GUP.

### Architect

Architect work consists only of complete escalation packages under:

```text
rulesets/<ruleset-id>/escalations/pending/
```

Once decided, the package moves to `escalations/decided/` and the Decision names
its ID. A blocked GUP that references the same escalation is not a second
Architect job.

An incomplete package is not a decided escalation. Architect writes a return
Decision, moves the package to:

```text
rulesets/<ruleset-id>/escalations/returned/
```

and records a `handoff` to the originating role. A returned escalation never
resolves a `blocking_id` and must not unblock Builder, Reviewer, or Integrator.
The replacement package uses a new timestamped escalation ID and records
`prior_escalation_id` naming the return.

Queue tooling attaches a ready returned-escalation handoff to an existing work
item for the same packet or input artifact rather than counting it twice. If no
matching work item exists, the handoff is one correction job for
`handoff.next_role`. Once a replacement escalation names the returned ID, the
return is informational history.

### Integrator

An Integrator job is one Approved bundle whose approving Review is complete and
whose bundle ID is not named by any Integration manifest.

An Approved bundle consists of one manifest plus its declared, checksummed
components. Components never count as separate jobs.

### Manifest component authority

For a manifested Approved bundle, the manifest's `components` entries are the
only authority for component discovery. A packet-update manifest declares
exactly one `edges` component; the Integrator resolves that declared repository-
relative path and validates its declared checksum. The component filename need
not share the manifest's stem. A colocated stem-named CSV that the manifest does
not declare is not an inferred component of that manifest.

Filename-stem component discovery remains a legacy-only fallback for an
Approved bundle that has no manifest. Direct decision-migration manifests retain
their declared `decision_migration` and `validation` components and must not
carry an edge CSV.

An active, checksummed Architect unreadable-Review repair record may name one
`historical_bundle` whose approving Review is the record's exact unreadable
Review. After independently validating the complete record, the Integrator
reports that exact manifest as historical unadmitted evidence and excludes it
from ready-bundle discovery. This does not make the Review or bundle valid,
does not infer a broader exclusion, and does not suppress any bundle if the
record, manifest identity, manifest checksum, or approving-Review identity
fails validation.

### Unreadable-review repair continuation

A `review_direct_predecessor_repairs` record pins the immutable direct
successor that establishes its unreadable predecessor as historical. Its field
name `active_successor_review` means that direct successor for record
validation; it does not require that immutable Review to remain the current
leaf forever. A later ordinary Review successor may supersede that direct
successor without reopening the unreadable predecessor only when the pinned
direct successor, its checksum, its direct `supersedes` link, and the complete
repair record remain valid. The later Review and its Approved bundle are
evaluated solely through ordinary same-lineage, schema, provenance, and
handoff rules.

An Architect Decision that says a named Review or Approved bundle is eligible
for ordinary Integrator verification must require the current Review and bundle
handoffs to be `next_role: integrator` and `readiness: ready`. A historical
direct-predecessor record cannot require another handoff for a later ordinary
leaf. A malformed, stale, or altered pinned direct successor invalidates the
repair record and restores the ordinary fail-closed unreadable-Review outcome.

New packet-update Approved bundles must use:

```text
APPROVED-<gup-id>-rNN.yaml
APPROVED-<gup-id>-rNN.edges.csv
```

New `decision_migration_v1`, `decision_migration_v2`, and `decision_migration_v3` Approved bundles use the
same manifest filename but no edge CSV. Their required `decision_migration` and
`validation` components are the existing checksummed reviewed GUP YAML and
validation report described in the Direct decision-migration operations section.
The manifest records the Review ID, GUP ID, component paths, checksums, artifact
kind, and operation model.

### Integration rejection remediation

An Integrator rejection is a first-class queue signal. A new rejection record
conforms to `schemas/common/integration-rejection.schema.json` and carries the
exact rejected Approved-bundle, approving Review, and reviewed GUP IDs and
SHA-256 checksums, plus at least one machine-readable blocking failure.

A valid active rejection record suppresses only its exact active, unintegrated
Approved bundle's Integrator item and creates one
`REVIEWER-INTEGRATION-REJECTION` item. Missing, stale, checksum-mismatched,
wrong-ruleset, malformed, ambiguous, or superseded evidence is diagnostic and
suppresses no bundle. A Reviewer successor that records the exact rejection
record consumes the remediation item; its ordinary handoff supplies the repair.
The rejected bundle and its prior Review remain immutable history.

### Packaging-only rejection correction

When an Integration rejection establishes that the current GUP's assertions,
operation index, and node changes remain correct and only the Approved bundle's
edge component is incomplete, the correction is Reviewer packaging work. Builder
does not publish a no-op GUP revision or an Approved bundle.

The Reviewer publishes a successor Review for the same immutable GUP and, only
when it independently verifies the required row set, emits the successor Approved
bundle. The Approved edge component may be a deterministic concatenation of the
GUP's `edges.csv` and `pending.csv` inputs in their declared `csv_row` order. The
successor Review records each input path and checksum, the output path and
checksum, the exact row count, and every excluded `blocked.csv` input. This
construction adds no assertion beyond the reviewed GUP; it only materializes the
complete approved component the manifest already declares.

`blocked.csv` remains excluded. It may not become an Approved-bundle component
unless a later Architect Decision defines its component kind, eligibility, and
Integrator behavior. A normal Review that identifies the same packaging defect
without consuming a rejection record may use this correction only after the
Reviewer independently verifies the current GUP and records that it is not
consuming an unrelated rejection.

## Scanner Output

A queue scanner must separate:

- `ready` - available work;
- `active` - claimed by a role but not complete;
- `blocked` - waiting on a named blocker;
- `diagnostic` - broken or ambiguous lineage;
- `informational` - retained history and in-flight pipeline context.

`PendingCount` or `ReadyCount` counts logical `ready` jobs only. It does not count
active, blocked, diagnostic, informational, superseded, or companion files.

Recommended process exit codes:

- `0` - no ready work and no lineage errors;
- `1` - one or more ready jobs;
- `2` - invalid or ambiguous lineage prevents a trustworthy result.

JSON output must include the input artifact ID, bundle component paths, readiness
reason, and any legacy inference or lineage diagnostic.

## Legacy Queue Derivation

For artifacts published before this contract:

1. Prefer explicit `supersedes`, provenance, Review, and Integration links.
2. When `supersedes` is absent, infer the latest `rNN` only within one artifact
   kind and packet. Mark the result `legacy_revision_inference`.
3. Never infer order from creation or modification time.
4. Treat a claimed packet with any GUR as Analyst-handed-off, not Analyst-active.
5. Group GUP YAML and `.edges.csv` files by the GUP ID.
6. Group legacy Approved components by the Approved filename stem and approving
   Review. Report a diagnostic if the approving Review cannot be identified.
7. Do not relocate or edit legacy artifacts solely to improve queue display.
8. Treat `identity_merge_migration` as a legacy decision-migration spelling that
   requires a conforming superseding revision; do not silently alias it into
   Reviewer readiness.

## Acceptance Tests

Queue tooling must prove that:

1. two GUR revisions with an explicit supersession produce at most one Builder
   job;
2. a GUP YAML and its edge CSV produce one Reviewer job;
3. a reviewed GUP produces no Reviewer job;
4. a blocked GUP produces no Reviewer job;
5. a GUP based on a superseded GUR is diagnostic, not Reviewer-ready;
6. a claimed packet with a GUR is not counted as active Analyst work;
7. an Approved bundle with several components produces one Integrator job;
8. an integrated Approved bundle produces no Integrator job;
9. modification times do not change queue results;
10. invalid or forked revision lineage returns the lineage-error exit code;
11. a returned incomplete escalation neither resolves its blocker nor creates
    a duplicate correction job when its originating work is already active.
12. a valid `decision_migration` with no GUR produces exactly one Reviewer job
    and no `stale_gup_input` diagnostic;
13. a missing, non-approved, wrong-ruleset, or checksum-mismatched authority
    Decision prevents Review and produces a lineage-error diagnostic;
14. missing `lineage_id`, revision metadata, canonical checksum, decision-input
    checksum, validation report, or validation-report checksum prevents Review;
15. an invalid decision migration does not consume its authority Decisions, so
    their ready Builder handoffs remain visible;
16. two decision migrations sharing `packet_id: cross-packet` but using different
    `lineage_id` values remain independent jobs;
17. two revisions with one decision-migration `lineage_id` produce at most one
    Reviewer job, and only the active leaf is eligible;
18. a reviewed decision migration produces no Reviewer job.
19. new packet GUPs declare `artifact_kind: packet_update`, while a published
    `identity_merge_migration` remains non-ready until superseded by a conforming
    `decision_migration` revision;
20. decision-migration discovery produces equivalent results from book-scoped
    GUP stores and ruleset-scoped cross-book stores.
21. an approved Decision whose decided escalation exactly names an active Review
    suppresses that Review's earlier ready handoff, routes only the Decision's
    current handoff, and leaves the Review file byte-immutable.
22. an unconsumed approved direct non-migration implementation Decision produces
    exactly one job for its ready Builder or Integrator handoff owner;
23. a valid active Decision Implementation Report suppresses the separate
    Decision job and produces exactly one Reviewer job;
24. a report with a missing or mismatched Decision ID, path, checksum, status,
    ruleset, handoff, or migration flag is diagnostic and leaves the Decision
    visible to Builder;
25. an approval-ready report accounts for every Decision acceptance-test index
    exactly once, has only passed or valid retired-by-lineage results, and
    records passed validation;
26. a partial acceptance-test spot-check is not Reviewer-ready;
27. implementation-file checksum drift before an exact Approved implementation
    Review makes the report diagnostic and restores the Decision as work for its
    implementation owner;
28. a revision-required implementation Review produces one Builder revision job
    and does not also republish the Decision as a second job;
29. an Approved implementation Review with exact report and Decision checksums
    consumes the non-migration Decision and creates no Integrator job;
30. implementation reports for two Decisions remain independent even when the
    Decisions share ruleset, book, source, or packet scope.
31. a `decision_migration_v1` or `decision_migration_v2` Approved manifest with no edge CSV and exactly one
    checksummed migration-GUP component plus one validation component discovers
    as one Integrator job;
32. a packet-update manifest without its required edge CSV remains a diagnostic;
33. a direct-migration manifest with an edge CSV, missing/multiple migration
    components, absent/mismatched Review or GUP checksum, or a plan not equal to
    the reviewed GUP is rejected before snapshotting canonical state;
34. a direct migration rejects a canonical or registry baseline checksum drift,
    an incomplete before-image, an unlisted endpoint field, a non-paired
    ID/label change, or a replacement whose incident set is incomplete;
35. a valid direct migration makes only its declared registry additions,
    replacements, bounded merges, canonical repoints, and exact removals; it
    never creates an alias, mutates another row, or leaves a retired endpoint;
36. a direct migration rejects a post-operation duplicate assertion key and
    rebuilds nodes and graph outputs only after every post-operation invariant
    passes; and
37. every direct-migration failure, including a late invariant failure, restores
    all canonical and registry files byte-for-byte.
38. a `decision_migration_v2` merge rejects fewer than two or duplicate retired
    IDs, an existing canonical ID, a missing retired ID or label mismatch, an
    incomplete incident set, a non-paired repoint, or any nonempty operation
    array outside `node_changes.merges`;
39. a valid `decision_migration_v2` merge replaces every named retired registry
    identity with exactly one canonical registry row, repoints every and only
    its enumerated endpoints, leaves no retired ID in registry or derived
    output, and remains fully transactional; and
40. a present but moved v2 Decision `registry_csv_row`, with matching retired ID
    and label, produces an informational validation observation rather than a
    planning failure. A direct GUP that emits the locator uses the observed row
    from its pinned baseline; the Integrator keys the transaction on the strict
    registry checksum and declared identities, never on that advisory row.
41. a valid rejection record suppresses only its exact active unintegrated
    bundle and creates one Reviewer remediation item;
42. malformed, stale, checksum-mismatched, wrong-ruleset, ambiguous, or already
    superseded rejection evidence is diagnostic and suppresses no bundle;
43. a Review successor recording the exact rejection consumes the remediation
    item and its ordinary handoff creates the next job; and
44. a direct non-migration Decision routes to its ready Builder or Integrator
    implementation owner, rejects an `implemented_by` mismatch diagnostically,
    and reaches Reviewer only through a valid matching report; and
45. implementation-file drift after an exact Approved implementation Review is
    informational only, does not reopen that Decision, and does not suppress
    diagnostics or revision work for a report without such a Review.
46. a packaging-only rejection correction leaves the current GUP immutable,
    routes the successor Review and Approved bundle to Reviewer, and creates no
    Builder GUP revision or Builder-authored Approved bundle; and
47. its derived Approved edge component is exactly the verified `edges.csv` plus
    `pending.csv` row set in declared order, with every `blocked.csv` row
    excluded and recorded.
48. a versioned-contract-content report or Review is approval-ready only when its
    exact Decision authority, authorized acceptance-test index, current contract
    checksums, minimum versions, and substantive-anchor evidence validate; a
    legacy exact-version test has this path only through a later checksummed
    authorization that names it exactly.
49. an active revision-required Review remains one ready handoff even when its
    reviewed GUP has a later unconsuming revision; a same-lineage successor GUP
    with the exact `provenance.review_id` consumes that handoff, while an
    unrelated or earlier Review reference does not; and an exact Integration
    record continues to consume its Approved bundle.
50. an exact active Decision Review-handoff retirement record makes only its
    named historical `revision_required` Review informational history when its
    resolution GUP is a later same-lineage descendant and its exact resolution
    Review is approved; absent, null, or different `provenance.review_id` never
    supplies an inferred exception.
51. an exact active Decision retirement record makes only its named current
    decision-migration leaf informational history; each legal disposition
    requires its exact evidence, and a missing or invalid record leaves an
    otherwise stale migration as the normal Builder reissue diagnostic.
52. a manifested packet-update bundle resolves its one edge component from the
    declared repository-relative manifest path and checksum rather than its
    filename stem; manifestless legacy bundles retain their reported stem-based
    inference, and direct decision-migration manifests retain their no-edge-CSV
    model.
53. a validated exact unreadable-Review repair record excludes only its pinned
    historical bundle whose manifest still names the pinned unreadable approving
    Review; the record's named active successor bundle remains eligible for
    ordinary verification, and a missing or invalid record suppresses nothing.
54. a valid direct-unreadable-predecessor repair record remains historical
    evidence after a later same-lineage Review successor, provided the pinned
    direct successor and complete record are unchanged; the later leaf and its
    Approved bundle independently satisfy ordinary Integrator-ready handoffs.
55. an unreadable Decision Implementation Review is informational history only
    through a validated, checksummed direct-successor record; every other
    unreadable implementation Review remains fatal.
56. each durable YAML publication is parsed and schema-validated from exact
    staged bytes before its create-only final write; that preflight is
    target-only and does not require a corpus scan.
57. a packet-update Review that explicitly supersedes a Review for an ancestor
    GUP in the same validated packet lineage selects the successor as the sole
    active Review leaf for its exact reviewed GUP and emits no lineage error;
    no earlier GUP Review handoff is resurrected.
58. cross-packet, cross-book, cross-ruleset, unrelated-GUP, absent-target,
    duplicate, revision-collision, and forked Review links remain diagnostics;
    disconnected Review roots remain separate, and decision-migration Review
    grouping remains unchanged.
59. the active Monster Family Angels Review and its exact pinned zero-row
    Approved bundle are the sole scoped packet Review leaf and Integrator item
    after the authorized cross-GUP link is resolved; unrelated queue state is
    unchanged.

## Version History

- **1.36 - 2026-10-01:** DEC-2026-0107 permits explicit packet-update Review
  supersession across ancestor GUP revisions within one validated packet
  lineage, while preserving scope checks, disconnected roots, and migration
  lineage behavior.

- **1.35 - 2026-09-30:** DEC-2026-0105 made the existing blocked-handoff
  exclusion executable for every artifact kind, including GURs; a blocked
  active leaf is never inferred as ordinary ready work.

- **1.34 - 2026-09-26:** Required Integrator's direct Analyst next-packet
  notification after every successful terminal integration.

- **1.33 - 2026-09-26:** Adopted the single normal packet relay, its backward
  correction path, deterministic idle Analyst selection, and escalation pause
  behavior from HERDR_HANDOFFS 2.3. Queue discovery remains lineage-derived.

- **1.32 - 2026-09-22:** DEC-2026-0091 standardized executable candidate-node
  and ref-keyed Review decision input, and corrected the staged-validator
  command to its positional interface.

- **1.31 - 2026-09-22:** DEC-2026-0089 made Herdr notification-only and
  permitted concurrent independent role work; queue consumption is unchanged.

- **1.30 - 2026-09-19:** Replaced Dispatcher with direct priority-ordered herdr
  handoffs and repository-wide single-agent execution; consumption is unchanged.

- **1.29 - 2026-09-07:** Added Dispatcher coordination over existing worker
  handoffs, preserving artifact ownership and queue-consumption semantics.

- **1.27 - 2026-08-29:** Added exact repair-record handling for an unreadable
  Decision Implementation Review and required target-only staged YAML/schema
  preflight for every durable YAML publication.

- **1.26 - 2026-08-29:** Clarified that a checksummed direct unreadable-Review
  repair record preserves its historical direct link after a later ordinary
  Review successor, and prohibited Decisions from pinning a handoff that
  contradicts the ordinary Integrator lifecycle they authorize.

- **1.25 - 2026-08-28:** Made manifest-declared components authoritative for
  manifested Approved bundles while retaining filename inference only for
  manifestless legacy bundles; defined exact historical-bundle exclusion for a
  validated unreadable-Review repair record.

- **1.24 - 2026-08-26:** Established Review-contract 1.3: standalone
  preflights are Reviewer approval evidence, not Integrator artifacts; a
  revision-required Review cannot route Integrator a check, and blocked Review
  handoffs never count as ready work.
- **1.23 - 2026-08-25:** Established Review-contract 1.2: executable
  `approved_with_revision` corrections are nonempty row-local
  `exact_corrections` mappings; alias and non-row-local forms fail explicitly
  without retroactively rewriting historical Reviews.
- **1.22 - 2026-08-23:** Made approved implementation-report and independent
  Review versioned-contract-content evidence a historical snapshot, while
  preserving strict current verification before approval.
- **1.21 - 2026-08-23:** Added explicit, checksummed Architect retirement of
  exact pre-field Review handoffs after a later same-lineage GUP has an
  independently approved Review; missing Review provenance remains
  non-consumption.
- **1.20 - 2026-08-22:** Added exact active-Decision retirement of obsolete
  decision-migration leaves while retaining strict handling of unretired stale
  work.
- **1.19 - 2026-08-22:** Made active revision-required Review handoffs a
  distinct lineage, consumed only by exact same-lineage GUP provenance, without
  reopening exact Integrated Approved bundles.
- **1.18 - 2026-08-20:** Made durable publication create-only across all
  artifact components and validation reports, and defined Architect-recorded
  handling of a published checksum that no longer resolves.
- **1.15 - 2026-08-19:** Defined minimum-version, anchor-preserving acceptance
  evidence for mutable contract tests, including tightly scoped authorization of
  legacy exact-version wording.
- **1.14 - 2026-08-18:** Defined Reviewer-owned packaging-only correction of an
  incomplete packet-update Approved edge component without a no-op Builder GUP
  revision or a new pending/blocked bundle-component kind.
- **1.13 - 2026-08-18:** Made implementation-file checksums a historical
  snapshot after an exact Approved implementation Review consumes a report;
  later shared-file drift is informational while pre-approval drift remains
  strict.
- **1.12 - 2026-08-18:** Defined checksummed Integration rejection remediation,
  generalized direct non-migration implementation ownership to Builder or
  Integrator, and required every Decision `exact_diff` path to have an explicit
  accountable owner.
- **1.11 - 2026-08-15:** Defined terminal GUR withdrawals and exact Analyst
  repair routing for an active GUR with a present malformed handoff. Such a
  handoff never triggers legacy Builder inference.
- **1.10 - 2026-08-15:** Made a v2 merge's optional
  `retired_nodes[].registry_csv_row` an advisory, auditable planning locator.
  Retired ID/label, the closed incident set, and the checksummed registry
  baseline remain strict preconditions.
- **1.9 - 2026-08-14:** Defined `decision_migration_v2`: a direct-YAML,
  two-or-more-retired-IDs-to-one-new-ID merge model with closed incident sets
  and no other operation shapes.
- **1.8 - 2026-08-14:** Defined `decision_migration_v1`: a checksummed direct
  GUP operation plan and Approved-bundle form for exact registry replacement,
  endpoint repoint, and row-removal migrations without an edge CSV.
- **1.7 - 2026-08-13:** Defined immutable Architect Decision reissues using the
  standard revision and `supersedes` lineage, including queue and migration
  authority derivation.
- **1.6 - 2026-08-06:** Defined the narrowly scoped, independently verifiable
  `retired_by_lineage` acceptance outcome for live queue-snapshot tests whose
  named subjects completed ordinary Approval and Integration.

- **1.5 - 2026-08-06:** Defined deterministic later-Decision precedence when
  multiple eligible Decisions replace the same active artifact handoff.
- **1.4 - 2026-08-04:** Added checksummed Builder Decision Implementation
  Reports and independent Reviews as the uniform completion lineage for
  non-migration Decisions, with Builder/Reviewer routing and consumption tests.
- **1.3 - 2026-08-03:** Defined exact, provenance-backed replacement of a stale
  originating-artifact handoff by the approved Decision that resolves its
  escalation, without rewriting immutable artifacts or double-counting work.
- **1.2 - 2026-07-31:** Added decision migrations as a first-class GUP lineage
  root, defined checksummed Decision and canonical provenance, separated their
  revision grouping from packet IDs, and added Builder/Reviewer queue rules and
  acceptance tests.
- **1.1 - 2026-07-30:** Added the returned-escalation state, unresolved-blocker
  semantics, replacement lineage, and correction-job coalescing.
- **1.0 - 2026-07-30:** Established append-only artifact stores,
  lineage-derived logical queues, bundle grouping, role readiness rules, and
  legacy inference.

## 1.37 — Shadowdark node reclassification

`decision_migration_v4` is restricted to DEC-2026-0113 under
[Shadowdark node taxonomy](SHADOWDARK_TAXONOMY.md). Compare all 38 ordered
`node_changes.reclassifications` and both before-images to the Decision and
pinned baseline. Reject any other node operations, CSV patch, edge edits,
removals or identity changes. Direct approval must pin the reviewed plan.
The separate DEC-2026-0112 edge CSV follows the established update protocol.
Hold both approvals together for the joint release described in that contract.

## 1.38 — Shadowdark registry reconciliation, 2026-12-22

DEC-2026-0124 permits one v1 registry replacement with an empty incident
set only for its exact Shadowdark SD plan on INT-20261222-003. Check the
full Decision, GUP and live baseline independently at each stage. Require
zero Weather endpoints, the immutable redirect and both absent destination
registrations. Reject drift, invented incident rows or additional operations.
All other v1 and v3 replacements still require nonempty incident sets.
Review the separately enumerated degree and node display rebuild alongside
the plan. Preserve the direct YAML bundle, approval and transaction gates.
