# Mechanical dependency coverage

**Version 1.0.** DEC-2026-0117. Common graph workflow, all rulesets.

## Applicability

Every new graph packet and newly authorized migration requires independent effect inventories, reconciliation and removal tests. Apply this rule to all future rulesets. Keep each ruleset's vocabulary, assertion key, source authority, graph and exclusions separate. Existing in-flight lineages through DEC-2026-0116 retain their approved gates. This contract changes no prior approval, passage release, graph or queue ownership.

For each procedure ask what else needs reconsideration if it changes or disappears. Inspect both directions, including consumers, prerequisites, modifiers, exceptions, replacements, costs, grants, losses, alternatives, triggers and termination. Include optional books and adventure-specific encounters. Keep distinct effects separate even on one line with the same endpoints. Record each direct dependency once. Reuse shared assertions with scoped evidence. Verify indirect consequences through their direct steps. Numeric parameters stay in prose where local governance excludes them. Missing vocabulary or conflicting sources require escalation.

## Mandatory manual release gate

1. Analyst pins the authorized packet manifest, validated sources, enabled books and baseline. Use original packet authority where legacy rules apply. Generate an exact list of passage IDs for the packet, including tables and nonmechanical content. For a bounded repair state the effect boundary explicitly. Inventory every operative effect and justify every exclusion. Send the inventory and its digest with the GUR. New dependencies without an existing node remain in scope.
2. Builder reconciles against source, proposes each needed direct assertion or justified reuse, and supplies a projected graph, passage links, candidate report, expected removal paths and any unresolved items with the GUP. Keep local mechanical_coverage fields where required. Inspect aliases, unlinked mentions and sources without lexical hits. Resolve missing reusable aliases in the local profile through Architect.
3. Graph Reviewer must independently read the source and seal a separate inventory before inspecting the GUR, GUP, graph-derived hints or Analyst inventory. Record actor, time and SHA-256 in the Review evidence. Compare both inventories to source, including findings unique to either reader. An omission returns to Builder. Unsupported exclusions, unproven paths, absent evidence or unresolved disagreements block approval. Maintain normal correction ownership. A Reviewer may add regression expectations and reconciliation evidence but cannot silently amend a GUP.
4. Run the check below against the exact projected repository. Require 100% of scoped passages and identified effects accounted for, all confirmed dependencies represented, all removal cases passing, zero unresolved candidates, unsupported exclusions, broken paths and citation defects. Compare scope against the independently pinned packet list. Reject aggregate counts as sole proof. Verify source authority, semantics, book visibility, evidence freshness, actor independence and graph invariants separately. The checker verifies structural evidence only.
5. Integrator repeats the check against staged and committed data with the same scope. Carry forward earlier removal cases, including negative tests for disabled books. Rebind the resolution to each new snapshot after rechecking the paths. Require rollback on regressions. Record the check report and hashes in integration evidence. Keep the role files with the owning artifact revision, create-only, under its existing evidence directory or a uniquely named sibling evidence directory. Reference paths and hashes from the parent artifact. Never alter a published inventory.
6. At book release run a cumulative check against the complete registered active export set. Compare its book list with the registry and approved delivery list. Reconcile cross-book effects and every omitted source explicitly. A partial check cannot certify a book or corpus. A clean automated report cannot certify that neither reader overlooked an effect.

## Tool and evidence format

Use Python 3.11 or later from the repository root. Run the tool in a projected repository for a proposed graph. The commands write only stdout. The full run needs selected edge links using the repository edge-passage fields, canonical CSVs and any supporting evidence. A ruleset without equivalent verifiable links must provide an adapter before release. Never borrow another ruleset's assertion keys or use text fallback to satisfy a graph test.

    python tooling/common/mechanical_audit.py shadowdark --blind --scope ids.txt
    python tooling/common/mechanical_audit.py shadowdark --scope ids.txt
    python tooling/common/mechanical_audit.py shadowdark --scope ids.txt --check evidence --summary

Omit --scope for all exported books. Each line of ids.txt is a passage ID. The blind run reads passages only. Each reader must inspect the entire source, including unflagged lines. The full scan adds a ruleset-local label index, overlapping names, optional profiles/mechanical_aliases.json v1.0, cue lines and local citations. A missing local edge may be a legitimate indirect dependency. Check named sources in both directions and reject misleading classification, container or shared-passage shortcuts. Screens without --check remain unreviewed. Failed checks exit nonzero.

The evidence directory contains three UTF-8 JSON files. Hashes are lowercase SHA-256 hex over exact bytes. The example shows one direct effect. Replace illustrative IDs and hashes. Use a separate finding for each effect or exclusion. Lines are one-based within passage text, including blank lines in numbering. Each reader accounts for all nonblank lines. IDs are unique within an inventory.

    {"role":"analyst","actor":"reader-a","source_snapshot":"SOURCE_HASH",
     "units":{"P":[{"id":"a1","lines":[1],"effect":"grant"}]}}

Save as analyst.json. Supply reviewer.json with role reviewer, an independent actor and independently extracted findings. Include effects outside automated candidates. In resolution.json reference every finding exactly once, combining only equivalent findings. Justify single-reader findings explicitly.

    {"snapshot":"PROJECTED_HASH","inventories":{"analyst":"HASH_A","reviewer":"HASH_B"},
     "decisions":[{"source_ref":"P","findings":["analyst/a1","reviewer/r1"],
     "effect":"grant","basis":"This procedure awards the resource.",
     "disposition":"represented","remove":"resource","affected":"procedure",
     "impact":"Replace the award.","references":["ASSERTION_ID"]}]}

Ordered assertion references trace the removal path in either direction. The first step needs selected or independently verified supporting evidence from P. Test each distinct direct effect even if another path reaches P. For an exclusion supply disposition excluded, a specific basis and reason numeric, nonmechanical, mention_only or out_of_scope. The last requires an explicit scope boundary and tracked follow-up for operative findings. Exclusions have no references. Blocked or proposed findings cannot pass. Check each approved book combination independently under the ruleset's retrieval policy.

## Changelog

1.0 establishes the common process, independent review requirement and structural audit command. The Shadowdark pilot is a screen pending human reconciliation.
