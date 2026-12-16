"""Shadowdark constitution §4. Keep linker v1 IDs stable across citation repairs."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping


def is_shadowdark(row: Mapping[str, str], ruleset_id: str | None) -> bool:
    """Prefer explicit scope. Legacy one-argument callers pass bare CSV rows."""
    scope = ruleset_id or row.get("ruleset_id")
    if scope:
        return scope == "shadowdark"
    return row.get("book") in {"SD", "CS1", "CS2", "CS3", "SHADOWDOME", "WRPG"}


def norm_assertion_field(value: str) -> str:
    """Fold case, whitespace and apostrophe variants. Preserve punctuation and qualifiers."""
    value = value.replace("\u02bc", "'").replace("\u2019", "'").replace("\u2018", "'")
    return " ".join(value.lower().split())


def assertion_key(row: Mapping[str, str]) -> tuple[str, str, str, str, str]:
    src, rel, dst = (row[field].strip() for field in ("source_id", "edge_type", "target_id"))
    if rel == "ALTERNATIVE_TO":
        src, dst = sorted((src, dst))
    return (src, rel, dst, norm_assertion_field(row.get("aspect") or ""),
            norm_assertion_field(row.get("condition") or ""))


def compute_assertion_id(ruleset_id: str, row: Mapping[str, str]) -> str:
    payload = json.dumps(["v1", ruleset_id, *assertion_key(row)], separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
