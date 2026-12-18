# ADR-0002 — Independent passage ingestion and validation

**Accepted 2026-12-16** by owner direction. Applies to new JSONL-first intake across rulesets. Extends [ADR-0001](ADR-0001-jsonl-first-passage-ingestion.md).

## Decision

Separate publication of faithful source passages from interpretation of game mechanics. The Ingestor owns conversion. A different actor, the Validator, owns independent JSONL review and final sign-off. The existing Reviewer retains the machine ID `reviewer` and the display name **Graph Reviewer**. The Architect governs both workflows.

Both retrieval and graph analysis can consume the same approved passage release. The registered original remains authoritative. The Analyst constructs bounded packets by reference to that release. The graph relay and graph approval requirements continue unchanged.

## Consequences

- The Ingestor records logical boundaries once, including decisions that a format adapter cannot infer. Conversion must be reproducible.
- The Validator can return defects without starting graph work. Automated checks supply evidence for the Validator.
- Revisions keep their original checksums and consumers. A corrected release requires an impact check for affected packet and retrieval references.
- Existing books retain their history. Existing JSONL does not gain retrospective approval. Adoption for a new analysis task requires Validator review of the exact version.
- Handoffs are manual. [The ingestion contract](../contracts/PASSAGE_INGESTION.md) defines ownership, evidence and release conditions. Automated routing, XML adapters and graph compiler changes are separate implementation work.
