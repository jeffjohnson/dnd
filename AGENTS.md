# Repository Instructions

This repository builds ruleset-specific mechanical relationship graphs.

## Workstation continuity

When resuming on another machine, use [RESUME.md](RESUME.md) for setup and
handoff discovery. Verify current repository artifacts and session context
under the startup rules below. End user-facing messages or consecutive message
bundles with a local timestamp on its own line using `date "+%F %T"`. Label UTC
if only UTC is available.

## Current Owner Scope: Basic D&D Rules Cyclopedia

Owner instruction on 2026-10-22 explicitly authorized beginning work on
Basic D&D Rules Cyclopedia (`basicdnd/rc`), lifting the DEC-2026-0086 pause.
Rules Cyclopedia is now an active processing priority.


## Required startup

Before performing work:

1. Determine the assigned role from the user's task.
2. Resolve `ruleset_id`, `book_id`, `source_id`, and `packet_id` from the work
   item and its repository manifest.
3. Run `tooling/common/role_context.py verify` for that role and scope, as
   specified by `contracts/ROLE_CONTEXT_LOADING.md` and
   `contracts/ROLE_CONTEXT_MANIFEST.yaml`. Until the verifier is installed,
   read the manifest and treat startup as a cache miss; do not manufacture or
   trust a receipt.
4. On a cache miss, read every stable authority file emitted by the verifier,
   then record the verified context receipt. On a same-session cache hit, do not
   reload those files merely for orientation.
5. Always read the current task inputs named in the matching role instructions;
   their content, checksums, and current baselines are never supplied by the
   stable context cache.
6. Never rely on prior conversation history or a receipt from another actor
   session as project state. A missing, malformed, stale, or different-session
   receipt is a cache miss.

## Shared execution and source access (DEC-2026-0131)

Default to one continuing primary session for compatible Architect, Analyst,
Builder and Integrator stages. Do not spawn an agent merely to change roles.
Keep the manual relay, role-specific startup, artifact ownership, checks and
separate commits. Require independent Graph Review, implementation Review,
Validator sign-off and fresh isolated blind reading as applicable. Never
self-approve. Follow the session boundaries in contracts/ROLE_CONTEXT_LOADING.md.

For approved JSONL graph work, read contracts/SOURCE_RETRIEVAL.md on demand.
Prefer verified, scoped MCP reads with a deterministic local fallback.
Keep complete coverage and all mandatory source and validation checks.

## Roles and manual handoffs

Architect governs both workflows. Use the role IDs from the context manifest.
For new JSONL-first work follow `contracts/PASSAGE_INGESTION.md`.
Ingestor proposes the structure and builds passage JSONL. A separate Validator
reviews and signs off on the exact release. Analyst constructs logical packets
from approved passages. Graph Reviewer retains the ID `reviewer` and reviews GUPs.
Existing raw packet lineages retain their original processing rules.

Handoffs are manual. Provide the next owner, exact artifact path, checksum and
prerequisites to the user. This manual mode supersedes Herdr notification
instructions throughout the role files. No Herdr or PowerShell is required.
Normal packet work is one repository-wide
relay: Analyst -> Builder -> Reviewer -> Integrator -> Analyst. The Analyst may
begin exactly one packet and may not begin another until its current packet has
integrated successfully and Integrator prompts the next selection. Corrections
run only backward through Integrator -> Reviewer -> Builder -> Analyst. An
escalation pauses that packet at its originating stage until Architect returns
a Decision to the originator. Finish with the one next relay action and directly
notify its permitted next owner. There is no Dispatcher. Communication never
changes artifact ownership or approval requirements.

## Local rotation branches (DEC-2026-0127)

For new graph rotations after activation, Analyst starts from clean local
`main`, records its commit and creates a fresh `rotation/<ruleset>-<slug>`
or `migration/<dec-or-esc-slug>`. Leave existing work in place, including
DEC-2026-0126. Stop on dirty baseline, unrelated edits or diverged history.
Never stash, discard or relocate owner changes to start a rotation.

Each role checks branch, base and predecessor commit, validates inputs and
commits only its own approved paths locally before manual handoff. Include
branch, commit and original artifact pins. Inspect `git diff --stat main..HEAD`
and relevant step diffs alongside mandatory SHA-256 and source checks. Blind
readers have no Git or branch visibility. Append correction revisions. Never
reset, rebase, amend or rewrite published work.

Only Integrator may fast-forward unchanged main to the exact verified tip,
after independent approval, two byte-identical rehearsals, injected failure
and rollback proof, successful live transaction on the branch, post-integration
tests and a clean final tree. On failure preserve the branch, follow rollback
and correction rules and leave main unchanged. Verify the merged tip and live
hashes before returning to Analyst. Only the owner may push.

## Safety and ownership

Follow the authority hierarchy in `REPOSITORY_STRUCTURE.md` and the ownership and
prohibited-action boundaries in the matching `agents/<role>/INSTRUCTIONS.md`.

Only the Integrator may modify files under:

`rulesets/<ruleset-id>/canonical/`

Do not reinterpret legacy files as current artifacts unless they have been migrated and validated.

## Validation

Run applicable schema, graph, and repository validation before declaring work complete.
