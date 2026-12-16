"""Duplicate detection and local-neighborhood conflict analysis.

Constitution 1.7 section 5.1 defines edge identity and GRAPH_INVARIANTS 1.0
invariant 12 requires tooling to implement that key rather than choose one. The
five fields are `vocab.ASSERTION_KEY`; widening or narrowing them here would put
the build in breach of the constitution, not merely change a heuristic.

Three grades are reported, because section 5.1 gives them different dispositions:

exact      identical assertion key -> one assertion; must not be inserted again
near       same endpoints and type, different aspect/condition -> a distinct
           assertion when the facet is genuinely source-supported, which is the
           Reviewer's call and never the build's
neighbour  same endpoints, any type/direction -> context, not a defect
"""

from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .vocab import ASSERTION_KEY, SYMMETRIC_EDGE_TYPES

_COMMON = str(Path(__file__).resolve().parents[3] / "common")
if _COMMON not in sys.path:
    sys.path.insert(0, _COMMON)
from shadowdark import assertions as sd_assertions


def _normalize_text(value: str) -> str:
    """Section 5.1 text comparison: case-folded, separator runs collapsed.

    Cosmetic wording or punctuation changes do not create a new assertion, so
    `aspect` and `condition` are compared through this. Canonical IDs and the
    controlled edge type are compared directly and never pass through here.
    """
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def assertion_key(edge: dict, ruleset_id: str | None = None) -> tuple:
    """The identity of an assertion, per constitution 1.7 section 5.1.

    The five fields are `vocab.ASSERTION_KEY`. IDs and edge type are compared
    directly; only `aspect` and `condition` are text-normalized. Comparing IDs
    through the text normalizer would fold two genuinely distinct IDs together
    wherever they differed only in a separator character.
    """
    if sd_assertions.is_shadowdark(edge, ruleset_id):
        return sd_assertions.assertion_key(edge)
    source = (edge.get("source_id") or "").strip()
    target = (edge.get("target_id") or "").strip()
    edge_type = (edge.get("edge_type") or "").strip()
    if edge_type in SYMMETRIC_EDGE_TYPES:
        # Symmetric types assert the same thing with endpoints swapped.
        source, target = sorted((source, target))
    return (
        source,
        edge_type,
        target,
        _normalize_text(edge.get("aspect", "")),
        _normalize_text(edge.get("condition", "")),
    )


def endpoint_type_key(edge: dict) -> tuple[str, str, str]:
    source = (edge.get("source_id") or "").strip()
    target = (edge.get("target_id") or "").strip()
    edge_type = (edge.get("edge_type") or "").strip()
    if edge_type in SYMMETRIC_EDGE_TYPES:
        source, target = sorted((source, target))
    return (source, edge_type, target)


def endpoint_pair(edge: dict) -> tuple[str, str]:
    source = (edge.get("source_id") or "").strip()
    target = (edge.get("target_id") or "").strip()
    return tuple(sorted((source, target)))  # type: ignore[return-value]


@dataclass
class CanonicalEdges:
    """`rulesets/<ruleset>/canonical/edges_master.csv`, read-only to the Builder."""

    path: Path
    rows: list[dict] = field(default_factory=list)
    by_assertion: dict[tuple, list[int]] = field(default_factory=lambda: defaultdict(list))
    by_endpoint_type: dict[tuple, list[int]] = field(default_factory=lambda: defaultdict(list))
    by_pair: dict[tuple, list[int]] = field(default_factory=lambda: defaultdict(list))

    ruleset_id: str | None = None

    def key(self, row: dict) -> tuple:
        return assertion_key(row, self.ruleset_id)

    @classmethod
    def load(cls, path: str | Path, ruleset_id: str | None = None) -> "CanonicalEdges":
        path = Path(path)
        store = cls(path=path, ruleset_id=ruleset_id)
        with path.open(newline="", encoding="utf-8") as handle:
            for index, row in enumerate(csv.DictReader(handle)):
                store.rows.append(row)
                store.by_assertion[store.key(row)].append(index)
                store.by_endpoint_type[endpoint_type_key(row)].append(index)
                store.by_pair[endpoint_pair(row)].append(index)
        return store

    def _describe(self, index: int) -> dict:
        row = self.rows[index]
        return {
            # `canonical_row` is the 1-based line number in the CSV including
            # its header, for a human opening the file. `canonical_index` is the
            # list position, for code. Keep both; deriving one from the other at
            # the call site is an off-by-one waiting to happen.
            "canonical_row": index + 2,
            "canonical_index": index,
            "source_id": row["source_id"],
            "edge_type": row["edge_type"],
            "target_id": row["target_id"],
            "aspect": row["aspect"],
            "condition": row["condition"],
            "book": row["book"],
            "page": row["page"],
            "section": row["section"],
        }

    def exact_matches(self, edge: dict) -> list[dict]:
        return [self._describe(i) for i in self.by_assertion.get(self.key(edge), [])]

    def near_matches(self, edge: dict) -> list[dict]:
        exact = set(self.by_assertion.get(self.key(edge), []))
        return [
            self._describe(i)
            for i in self.by_endpoint_type.get(endpoint_type_key(edge), [])
            if i not in exact
        ]

    def neighbourhood(self, edge: dict) -> list[dict]:
        seen = set(self.by_endpoint_type.get(endpoint_type_key(edge), []))
        return [self._describe(i) for i in self.by_pair.get(endpoint_pair(edge), []) if i not in seen]

    def reversed_edges(self, edge: dict) -> list[dict]:
        """Canonical edges joining the same pair in the opposite direction."""
        source = (edge.get("source_id") or "").strip()
        target = (edge.get("target_id") or "").strip()
        return [
            self._describe(i)
            for i in self.by_pair.get(endpoint_pair(edge), [])
            if self.rows[i]["source_id"] == target and self.rows[i]["target_id"] == source
        ]

    def incident(self, node_id: str) -> list[dict]:
        return [
            self._describe(i)
            for i, row in enumerate(self.rows)
            if row["source_id"] == node_id or row["target_id"] == node_id
        ]


def intra_patch_duplicates(edges: list[dict], ruleset_id: str | None = None) -> list[dict]:
    """Exact and near duplicate pairs inside one patch."""
    findings: list[dict] = []

    by_assertion: dict[tuple, list[dict]] = defaultdict(list)
    for edge in edges:
        by_assertion[assertion_key(edge, ruleset_id)].append(edge)
    for group in by_assertion.values():
        if len(group) > 1:
            refs = [e["ref"] for e in group]
            for edge in group[1:]:
                findings.append(
                    {
                        "grade": "exact",
                        "ref": edge["ref"],
                        "conflicts_with": [r for r in refs if r != edge["ref"]],
                        "detail": (
                            f"identical assertion key to {', '.join(r for r in refs if r != edge['ref'])} "
                            f"within this patch (invariant 12)"
                        ),
                    }
                )

    by_endpoint: dict[tuple, list[dict]] = defaultdict(list)
    for edge in edges:
        by_endpoint[endpoint_type_key(edge)].append(edge)
    for group in by_endpoint.values():
        if len(group) < 2:
            continue
        keys = {assertion_key(e, ruleset_id) for e in group}
        if len(keys) == 1:
            continue  # already reported as exact
        refs = [e["ref"] for e in group]
        findings.append(
            {
                "grade": "near",
                "ref": refs[0],
                "conflicts_with": refs[1:],
                "detail": (
                    f"{len(group)} edges share endpoints and type "
                    f"({group[0]['source_id']} {group[0]['edge_type']} {group[0]['target_id']}) "
                    f"but differ in aspect or condition; Reviewer must confirm they are "
                    f"distinct assertions rather than one restated"
                ),
            }
        )

    return findings


def self_edges(edges: list[dict]) -> list[dict]:
    """Invariant: self-edges are legal only with explicit justification."""
    return [
        {
            "ref": edge["ref"],
            "node": edge["source_id"],
            "edge_type": edge["edge_type"],
            "detail": (
                f"self-edge {edge['source_id']} {edge['edge_type']} {edge['target_id']}; "
                f"legal only with explicit justification (Builder instruction 11)"
            ),
        }
        for edge in edges
        if edge.get("source_id") and edge.get("source_id") == edge.get("target_id")
    ]
