# Shadowdark node taxonomy

**Version 1.0.**

DEC-2026-0113 defines the full mapping. Until joint integration, the published
graph remains at its existing version. Graph 1.3 appends a string `subtype` to
the seven canonical and five registry columns and emits it on each JSON node.
Unchanged nodes use an empty string. No roles column is added to the canonical CSV.

| Kind | Subtype | Count |
| --- | --- | ---: |
| stat | primary_attribute | 6 |
| derived_stat | modifier | 1 |
| feature | ancestry_trait | 6 |
| feature | class_feature | 24 |
| feature | monster_trait | 1 |

Preserve the registered identity, including the historical `abil_` prefix.
Resolve kind and subtype from the current registry when replaying packets.
Never infer either from the prefix. Gate specific feature traversal by subtype
without hiding stats or modifiers. Other rulesets own their own vocabulary.

DEC-2026-0112 and DEC-2026-0113 share an immutable baseline. Require Validator
sign-off on the corrected SD conversion and independent Graph Reviewer approval
of both proposals. Rehearse and roll back in isolation before a single Integrator
transaction. Regenerate the four link sets, reports and cross-book evidence from
the resulting graph. Preserve the separate Sending warning pending adjudication.
