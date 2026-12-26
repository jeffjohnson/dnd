---
title: Graph generation and the SaaS application
date: 2026-12-26
tags: [architecture, graph-generation, provenance]
---

# Graph generation and the SaaS application

Owner discussion, 26 December 2026. This note records design intent for future planning. It creates no workflow requirements or schema changes.

## Repository boundary

This repository produces and updates a separate rules graph for each ruleset. It owns source ingestion, passage JSONL, provenance, dependency analysis, graph generation, review, validation, and portable release artifacts. The SaaS application will consume graph generation as a submodule.

The application repository owns authentication, licensing, entitlements, tenant isolation, campaign settings, runtime graph composition, retrieval, LLM responses, feedback collection, and production infrastructure. LadybugDB is a local test tool here. Google Cloud Spanner Graph is one production candidate. The database choice remains open.

## Three publication tiers

Use the same governed generation process for each tier. Keep each collection independently identifiable so a supplement or house rule can reference or override another collection without rewriting it.

| Tier | Content | Example | Intended visibility |
| --- | --- | --- | --- |
| First-party | Official rules and supplements | The Arcane Library for Shadowdark, Wizards of the Coast for 5e | Canonical collection for that ruleset |
| Third-party | Independently published supplements | *Unnatural Selection* for Shadowdark | Shared among entitled clients, separate from the official graph |
| Client | Private supplements and house rules | A campaign removes Carousing | Restricted to the owning client |

Keep three questions separate. Who published the rule? Who owns or may access the collection? Is the rule optional within its scope? For example, Cursed Scroll 2 is first-party and optional. A third-party supplement may require a rule whenever that supplement is enabled. A single optional flag cannot express these distinctions.

## Example for future design reviews

A client removes Carousing and plays without CS2. The application should exclude CS2 from graph and text results before LLM summarization. An impact analysis should still be able to inspect Carousing and its consequences in the allowed sources. Other clients retain the published rule.

During testing, text search found a conditional objection to Carousing in Shadowdark Core p. 295, Item Flaw Table, result 7, subroll 2. Direct traversal missed it. The application could deduplicate such observations and submit a reproducible graph update request with the source locator, graph release, and observed discrepancy. The graph team would assess whether to add a dependency or document a text-only reference. A client observation alone never changes the canonical graph.

## Decisions still open

- How should an extension identify a compatible base release and flag an override whose target changed?
- How should the application resolve conflicts between two enabled supplements?
- Where should cross-repository design notes live long term? Obsidian and Nouri were mentioned. No knowledge base has been selected.
