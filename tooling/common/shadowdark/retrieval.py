"""Read-only Shadowdark graph queries and reproducible cross-book assertion evidence.

Run from the repository root with python tooling/common/shadowdark/retrieval.py --help.
Only 'build' writes a file. The canonical graph is never rewritten by this tool.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_COMMON = str(ROOT / "tooling" / "common")
if _COMMON not in sys.path:
    sys.path.insert(0, _COMMON)

import validate_passages
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import SPELL_HEADER_RE, _atomic_write_text, norm_heading

RULESET = ROOT / "rulesets" / "shadowdark"
EVIDENCE = RULESET / "cross-book" / "assertion_evidence.jsonl"
BOOKS = ("SD", "CS1", "CS2", "CS3")
SHARED_BOOKS = {"SD", "CS1"}
SHARED_DURATION_DECISION = "DEC-2026-0116"
SPLIT_DECISION = "DEC-2026-0121"
FOCUS_DURATION_RE = re.compile(r"^\*\*Duration:\*\*\s*Focus\b", re.M | re.I)
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
LISTS = {
    "SD": {"PRIEST SPELLS LIST": "class_priest", "WIZARD SPELL LIST": "class_wizard"},
    "CS1": {"WITCH SPELL LIST": "class_witch"},
}
# Historical pre-split homonymous tables that required a book-scoped traversal
# guard prior to DEC-2026-0121. Retained for explicit historical snapshot checks
# and backward compatibility with preview tooling.
RETIRED_TABLE_BOOKS = {
    "tbl_wind": {"CS2", "CS3"},
    **{f"tbl_{level}_stakes": {"SD", "CS2"} for level in ("low", "mid", "high", "epic")},
}
TABLE_BOOKS = RETIRED_TABLE_BOOKS
# Post-split single-book table identities established by DEC-2026-0121.
SPLIT_TABLE_BOOKS = {
    "tbl_desert_wind": {"CS2"},
    "tbl_sea_wind": {"CS3"},
    **{f"tbl_gambling_{level}_stakes": {"SD"} for level in ("low", "mid", "high", "epic")},
    **{f"tbl_pit_fight_{level}_stakes": {"CS2"} for level in ("low", "mid", "high", "epic")},
}
RETIRED_TABLE_IDS = frozenset(RETIRED_TABLE_BOOKS)
SPLIT_TABLE_IDS = frozenset(SPLIT_TABLE_BOOKS)


def _source_index(passages):
    descriptions = defaultdict(dict)
    lists = defaultdict(lambda: defaultdict(list))
    for p in passages:
        book = p["citation_code"]
        if p["unit_type"] == "spell":
            name = norm_heading(p["section"])
            if book in descriptions[name]:
                raise ValueError(f"Ambiguous spell description in {book}: {name}")
            descriptions[name][book] = p
        elif len(p["heading_path"]) >= 2 and p["heading_path"][-2] in LISTS.get(book, ()):
            tier = re.fullmatch(r"TIER ([1-5])", p["section"])
            if tier:
                for entry in re.findall(r"^- (.+)$", p["text"], re.M):
                    lists[norm_heading(entry)][book].append((int(tier[1]), p))
    return descriptions, lists


def _tier_evidence(nid, row, descriptions, lists):
    """Reconcile a single assertion with all list entries and both descriptions."""
    tier = int(row["target_id"].removeprefix("rule_spell_tier_"))
    records = []
    for book in sorted(SHARED_BOOKS):
        desc = descriptions[book]
        match = SPELL_HEADER_RE.search(desc["text"])
        if not match:
            raise ValueError(f"Unreadable tier header in {desc['passage_id']}")
        sources = [(int(match[1]), desc), *lists[book]]
        if not lists[book] or any(list_tier != tier for list_tier, _ in lists[book]):
            raise ValueError(f"{book} list does not support {nid} tier {tier}")
        for actual, p in sources:
            # The old SPELLS locator is a chapter heading. Resolve it against
            # the named description, retaining a contradictory header as such.
            primary = (book == row["book"] and p["page_start"] <= int(row["page"]) <= p["page_end"]
                       and row["section"] in p["heading_path"])
            if primary and row["status"] != ("optional" if p["is_optional"] else "core"):
                raise ValueError(f"Canonical status disagrees with primary source for {nid}")
            records.append({
                "ruleset_id": "shadowdark", "assertion_id": compute_assertion_id("shadowdark", row),
                "source_node_id": nid, "edge_type": row["edge_type"], "target_node_id": row["target_id"],
                "book": book, "source_id": p["source_id"], "passage_id": p["passage_id"],
                "page_start": p["page_start"], "page_end": p["page_end"], "section": p["section"],
                "is_optional": p["is_optional"], "source_sha256": p["source_sha256"],
                "primary": primary, "role": "support" if actual == tier else "conflict",
                "list_class_id": None if p is desc else LISTS[book][p["heading_path"][-2]],
                "observed_tier": actual,
            })
    if sum(r["primary"] for r in records) != 1:
        raise ValueError(f"Missing or ambiguous canonical citation for {nid}")
    if len({r["passage_id"] for r in records}) != len(records):
        raise ValueError(f"Repeated evidence for {nid}")
    return records


def _require_hex64(value, context):
    if not isinstance(value, str) or not HEX64_RE.fullmatch(value):
        raise ValueError(f"Corrupt source_sha256 for {context}: {value!r}")


def _duration_evidence(nid, label, row, descriptions):
    """Build primary SD and secondary CS1 description support for a shared Focus spell."""
    if row["source_id"] != "rule_focus" or row["edge_type"] != "FEEDS_INTO" or row["target_id"] != nid:
        raise ValueError(f"Mismatched Focus duration assertion for {nid}")
    if row["book"] != "SD" or row["status"] != "core":
        raise ValueError(f"Shared Focus duration assertion must keep core SD primary row for {nid}")
    assertion_id = compute_assertion_id("shadowdark", row)
    expected_name = norm_heading(label)
    records = []
    for book in sorted(SHARED_BOOKS):
        if book not in descriptions:
            raise ValueError(f"Missing {book} description for shared Focus spell {nid}")
        desc = descriptions[book]
        if desc.get("unit_type") != "spell":
            raise ValueError(f"Duration evidence must come from a spell description, not {desc.get('unit_type')}: {nid}")
        if norm_heading(desc["section"]) != expected_name:
            raise ValueError(f"Swapped spell target for {nid}: {desc['passage_id']} ({desc['section']})")
        if not FOCUS_DURATION_RE.search(desc["text"]):
            raise ValueError(f"Missing Focus duration in {desc['passage_id']} for {nid}")
        _require_hex64(desc.get("source_sha256"), desc["passage_id"])
        expected_optional = book == "CS1"
        if bool(desc["is_optional"]) != expected_optional:
            raise ValueError(f"Unexpected optionality for {desc['passage_id']}")
        primary = (
            book == row["book"]
            and desc["page_start"] <= int(row["page"]) <= desc["page_end"]
            and norm_heading(row["section"]) == norm_heading(desc["section"])
        )
        if book == "SD" and not primary:
            raise ValueError(f"Primary SD locator disagrees with {desc['passage_id']} for {nid}")
        if book != "SD" and primary:
            raise ValueError(f"Secondary {book} description cannot be primary for {nid}")
        if primary and row["status"] != ("optional" if desc["is_optional"] else "core"):
            raise ValueError(f"Canonical status disagrees with primary source for {nid}")
        records.append({
            "ruleset_id": "shadowdark",
            "assertion_id": assertion_id,
            "source_node_id": row["source_id"],
            "edge_type": row["edge_type"],
            "target_node_id": row["target_id"],
            "book": book,
            "source_id": desc["source_id"],
            "passage_id": desc["passage_id"],
            "page_start": desc["page_start"],
            "page_end": desc["page_end"],
            "section": desc["section"],
            "is_optional": desc["is_optional"],
            "source_sha256": desc["source_sha256"],
            "primary": primary,
            "role": "support",
            "list_class_id": None,
            "observed_tier": None,
        })
    if sum(r["primary"] for r in records) != 1 or len({r["book"] for r in records}) != len(SHARED_BOOKS):
        raise ValueError(f"Incomplete primary/secondary duration evidence for {nid}")
    if len({r["passage_id"] for r in records}) != len(records):
        raise ValueError(f"Repeated duration evidence for {nid}")
    return records


def build_evidence(edges, labels, passages, *, include_shared_duration=False):
    edges = list(edges)
    passages = list(passages)
    descriptions, lists = _source_index(passages)
    shared = {name for name, by_book in descriptions.items() if set(by_book) == SHARED_BOOKS}
    listed = {name for name, by_book in lists.items() if set(by_book) == SHARED_BOOKS}
    classes = defaultdict(lambda: defaultdict(set))
    tiers = defaultdict(list)
    focus_durations = defaultdict(list)
    for row in edges:
        nid = row["source_id"]
        if row["edge_type"] == "CLASSIFIED_AS" and nid.startswith("spell_"):
            if row["target_id"].startswith("class_") and row["aspect"] == "casting class":
                classes[nid][row["book"]].add(row["target_id"])
            if row["target_id"].startswith("rule_spell_tier_"):
                tiers[nid].append(row)
        if (
            row["source_id"] == "rule_focus"
            and row["edge_type"] == "FEEDS_INTO"
            and row["target_id"].startswith("spell_")
            and row["aspect"] == "sustained duration"
            and row["condition"] == ""
        ):
            focus_durations[row["target_id"]].append(row)

    ids = sorted(n for n, scope in classes.items() if SHARED_BOOKS <= scope.keys())
    names = {norm_heading(labels[n]) for n in ids}
    if not ids or len(names) != len(ids) or names != shared or names != listed:
        raise ValueError("Shared spell identities disagree across graph, lists and descriptions")
    records = []
    for nid in ids:
        if len(tiers[nid]) != 1:
            raise ValueError(f"Expected exactly one tier assertion for {nid}")
        name = norm_heading(labels[nid])
        evidence = _tier_evidence(nid, tiers[nid][0], descriptions[name], lists[name])
        for book in SHARED_BOOKS:
            listed_classes = {r["list_class_id"] for r in evidence if r["book"] == book and r["list_class_id"]}
            if classes[nid][book] != listed_classes:
                raise ValueError(f"Class membership disagrees with {book} lists for {nid}")
        records.extend(evidence)

    if include_shared_duration:
        for nid in ids:
            name = norm_heading(labels[nid])
            by_book = descriptions[name]
            has_focus = {b: bool(FOCUS_DURATION_RE.search(by_book[b]["text"])) for b in SHARED_BOOKS}
            if len(set(has_focus.values())) != 1:
                raise ValueError(f"Conflicting Focus duration across SD and CS1 for {nid}")
            rows = focus_durations[nid]
            if has_focus["SD"]:
                if len(rows) != 1:
                    raise ValueError(f"Expected exactly one shared Focus duration assertion for {nid}, found {len(rows)}")
                records.extend(_duration_evidence(nid, labels[nid], rows[0], by_book))
            elif rows:
                raise ValueError(f"Unexpected Focus duration assertion for non-Focus shared spell {nid}")

    return sorted(records, key=lambda r: (r["assertion_id"], r["passage_id"]))


def _has_integrated_decision(decision_id, ruleset_dir=None):
    manifests_dir = (RULESET if ruleset_dir is None else Path(ruleset_dir)) / "manifests"
    if not manifests_dir.is_dir():
        return False
    for path in sorted(manifests_dir.glob("INT-????????-???.json")):
        doc = json.loads(path.read_bytes())
        if doc.get("ruleset_id") != "shadowdark" or doc.get("status") != "integrated":
            continue
        authorities = set(doc.get("architect_decisions") or ()) | set((doc.get("release") or {}).get("authority") or ())
        if decision_id in authorities:
            return True
    return False


def has_integrated_shared_duration(ruleset_dir=None):
    """Return True when an integrated Shadowdark manifest includes DEC-2026-0116."""
    return _has_integrated_decision(SHARED_DURATION_DECISION, ruleset_dir=ruleset_dir)


def has_integrated_table_split(ruleset_dir=None):
    """Return True when an integrated Shadowdark manifest includes DEC-2026-0121."""
    return _has_integrated_decision(SPLIT_DECISION, ruleset_dir=ruleset_dir)


def validate_table_split_state(
    edges,
    node_ids=None,
    *,
    require_post_split=False,
    allow_pre_split=True,
):
    """Validate whether a Shadowdark graph is a clean post-split or pre-split state.

    Fails closed on mixed pre/post-split states, partial split sets, isolated
    retired IDs on post-split graphs, and wrong-book endpoints for any of the
    10 DEC-2026-0121 split tables or 5 historical pre-split homonymous tables.
    """
    edge_endpoints = set()
    for row in edges:
        book = row.get("book")
        if book not in BOOKS:
            raise ValueError(f"Unknown book context: {book!r}")
        edge_endpoints.add(row["source_id"])
        edge_endpoints.add(row["target_id"])

    all_ids = edge_endpoints | (set(node_ids) if node_ids is not None else set())
    retired_present = all_ids & RETIRED_TABLE_IDS
    split_present = all_ids & SPLIT_TABLE_IDS
    retired_in_edges = edge_endpoints & RETIRED_TABLE_IDS
    split_in_edges = edge_endpoints & SPLIT_TABLE_IDS

    if retired_present and split_present:
        raise ValueError(
            "Mixed pre-split and post-split table identities: "
            f"retired={sorted(retired_present)}, split={sorted(split_present)}"
        )

    if require_post_split or not allow_pre_split or split_present:
        if retired_present:
            raise ValueError(
                f"Retired ambiguous table IDs forbidden on post-split graph: {sorted(retired_present)}"
            )
        if split_present != SPLIT_TABLE_IDS or split_in_edges != SPLIT_TABLE_IDS:
            missing = sorted(SPLIT_TABLE_IDS - split_in_edges)
            raise ValueError(f"Incomplete post-split table set; missing={missing}")
        for row in edges:
            for endpoint in (row["source_id"], row["target_id"]):
                if endpoint in SPLIT_TABLE_BOOKS and row["book"] not in SPLIT_TABLE_BOOKS[endpoint]:
                    raise ValueError(
                        f"Wrong book context for split table {endpoint}: "
                        f"{row['book']} not in {sorted(SPLIT_TABLE_BOOKS[endpoint])}"
                    )
        return "post_split"

    if retired_present != RETIRED_TABLE_IDS or retired_in_edges != RETIRED_TABLE_IDS:
        missing = sorted(RETIRED_TABLE_IDS - retired_in_edges)
        raise ValueError(f"Incomplete pre-split historical table set; missing={missing}")
    for row in edges:
        for endpoint in (row["source_id"], row["target_id"]):
            if endpoint in RETIRED_TABLE_BOOKS and row["book"] not in RETIRED_TABLE_BOOKS[endpoint]:
                raise ValueError(f"Unknown endpoint or book context: {endpoint} in {row['book']}")
    return "pre_split"


def _snapshot(*, include_shared_duration=None, require_post_split=None):
    """Validate the graph and replay both source books before accepting evidence."""
    inputs = {}
    if include_shared_duration is None:
        include_shared_duration = has_integrated_shared_duration(RULESET)
    if require_post_split is None:
        require_post_split = has_integrated_table_split(RULESET)

    def read(path):
        data = path.read_bytes()
        inputs[path.relative_to(ROOT).as_posix()] = hashlib.sha256(data).hexdigest()
        return data.decode("utf-8")

    base = RULESET / "canonical"
    edges = list(csv.DictReader(io.StringIO(read(base / "edges_master.csv"))))
    nodes = list(csv.DictReader(io.StringIO(read(base / "nodes_master.csv"))))
    labels = {n["id"]: n["label"] for n in nodes}
    graph = json.loads(read(base / "graph.json"))
    exported = [{k: str(v) for k, v in n.items()} for n in graph["nodes"]]
    if graph["edges"] != edges or exported != nodes:
        raise ValueError("Canonical graph and CSV inputs disagree")
    if len(labels) != len(nodes) or len({compute_assertion_id("shadowdark", e) for e in edges}) != len(edges):
        raise ValueError("Duplicate canonical identity")
    for e in edges:
        for endpoint in (e["source_id"], e["target_id"]):
            if endpoint not in labels or e["book"] not in BOOKS:
                raise ValueError(f"Unknown endpoint or book context: {endpoint} in {e['book']}")
    split_state = validate_table_split_state(
        edges,
        labels.keys(),
        require_post_split=require_post_split,
        allow_pre_split=not require_post_split,
    )
    registry_path = RULESET / "registries" / "nodes.csv"
    if registry_path.exists():
        reg_ids = {
            r["id"]
            for r in csv.DictReader(io.StringIO(registry_path.read_bytes().decode("utf-8")))
        }
        if split_state == "post_split":
            retired_in_reg = reg_ids & RETIRED_TABLE_IDS
            if retired_in_reg:
                raise ValueError(f"Retired ambiguous table IDs still in registry: {sorted(retired_in_reg)}")
            missing_split_in_reg = SPLIT_TABLE_IDS - reg_ids
            if missing_split_in_reg:
                raise ValueError(f"Missing post-split table IDs in registry: {sorted(missing_split_in_reg)}")
        else:
            split_in_reg = reg_ids & SPLIT_TABLE_IDS
            if split_in_reg:
                raise ValueError(f"Mixed split table IDs in pre-split registry: {sorted(split_in_reg)}")

    passages = []
    for book in sorted(SHARED_BOOKS):
        base = ROOT / "books" / "shadowdark" / book.lower()
        path = base / "jsonl" / "passages.jsonl"
        data = read(path)
        errors = validate_passages.validate_jsonl(path, source_dir=base / "packets" / "incoming")
        if errors:
            raise ValueError(f"{book} replay failed: {errors[:3]}")
        for line in data.splitlines():
            p = json.loads(line)
            if (p["ruleset_id"], p["book_id"], p["citation_code"]) != ("shadowdark", book.lower(), book):
                raise ValueError(f"Wrong passage scope in {path}")
            passages.append(p)
    records = build_evidence(edges, labels, passages, include_shared_duration=include_shared_duration)
    if any(hashlib.sha256((ROOT / f).read_bytes()).hexdigest() != h for f, h in inputs.items()):
        raise ValueError("Inputs changed during validation")
    snapshot = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    for r in records:
        r.update(schema_version=1, snapshot_sha256=snapshot)
    return edges, records


def _serialize(records):
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)


def verified_snapshot(path=None, *, include_shared_duration=None, require_post_split=None):
    target = EVIDENCE if path is None else Path(path)
    edges, records = _snapshot(
        include_shared_duration=include_shared_duration,
        require_post_split=require_post_split,
    )
    if target.read_bytes() != _serialize(records).encode():
        raise ValueError("Stale or invalid assertion evidence. Review inputs before rebuilding.")
    return edges, records


def lookup_tier(records, spell_id, books):
    """One supported shared tier, with only evidence visible in the selected books."""
    enabled = set(books)
    if not enabled or not enabled <= set(BOOKS):
        raise ValueError("Select one or more registered graph books")
    hits = [
        r for r in records
        if r.get("edge_type") == "CLASSIFIED_AS" and r["source_node_id"] == spell_id and r["book"] in enabled
    ]
    if not hits:
        return None
    if len({r["assertion_id"] for r in hits}) != 1:
        raise ValueError(f"Ambiguous tier for {spell_id}")
    support = [r for r in hits if r["role"] == "support"]
    if not support:
        raise ValueError(f"No supporting evidence for {spell_id}")
    tiers = {r["observed_tier"] for r in support}
    if len(tiers) != 1 or None in tiers:
        raise ValueError(f"Conflicting supporting tiers for {spell_id}")
    tier, = tiers
    return {"spell": spell_id, "tier": tier,
            "assertion_id": hits[0]["assertion_id"], "support": support,
            "conflicts": [r for r in hits if r["role"] == "conflict"]}


def lookup_duration(records, spell_id, books):
    """One supported shared Focus duration assertion, scoped to the selected books."""
    enabled = set(books)
    if not enabled or not enabled <= set(BOOKS):
        raise ValueError("Select one or more registered graph books")
    all_hits = [
        r for r in records
        if r.get("edge_type") == "FEEDS_INTO"
        and r.get("source_node_id") == "rule_focus"
        and r.get("target_node_id") == spell_id
    ]
    if not all_hits:
        return None
    if len({r["assertion_id"] for r in all_hits}) != 1:
        raise ValueError(f"Ambiguous shared duration for {spell_id}")
    if {r["book"] for r in all_hits} != SHARED_BOOKS or sum(bool(r["primary"]) for r in all_hits) != 1:
        raise ValueError(f"Incomplete shared duration evidence for {spell_id}")
    for r in all_hits:
        if r.get("role") != "support":
            raise ValueError(f"Unsupported duration evidence role for {spell_id}: {r.get('role')}")
        if r.get("observed_tier") is not None or r.get("list_class_id") is not None:
            raise ValueError(f"List or tier metadata forbidden on duration evidence for {spell_id}")
        _require_hex64(r.get("source_sha256"), f"{spell_id}:{r.get('passage_id')}")
    scoped = [r for r in all_hits if r["book"] in enabled]
    if not scoped:
        return None
    return {
        "spell": spell_id,
        "assertion_id": scoped[0]["assertion_id"],
        "support": sorted(scoped, key=lambda r: (not r["primary"], r["book"], r["passage_id"])),
    }


def scoped_node_evidence(
    edges,
    links,
    records,
    passages,
    node_id,
    books,
    *,
    edge_types=None,
    aspect=None,
    require_shared_duration_evidence=False,
):
    """Query direct assertions for node_id using selected citations plus verified evidence.

    Filters evidence on its own enabled book before deduplicating by (assertion_id, passage_id),
    so secondary CS1 support survives an SD-excluded filter without exposing disabled SD prose or
    double-counting primary evidence. Fails closed on missing, corrupt, stale, or mismatched inputs.
    """
    enabled = set(books)
    if not enabled or not enabled <= set(BOOKS):
        raise ValueError("Select one or more registered graph books")
    edges = list(edges)
    if node_id in RETIRED_TABLE_IDS:
        edge_endpoints = {e[f] for e in edges for f in ("source_id", "target_id")}
        if has_integrated_table_split() or (edge_endpoints & SPLIT_TABLE_IDS):
            raise ValueError(
                f"Retired ambiguous table ID {node_id!r} cannot be queried on a post-split graph; "
                "specify an activity-specific table ID instead."
            )
    allowed_types = set(edge_types) if edge_types is not None else None

    passages_by_id = {}
    for p in passages:
        pid = p["passage_id"]
        if pid in passages_by_id:
            raise ValueError(f"Duplicate passage_id in scoped traversal: {pid}")
        _require_hex64(p.get("source_sha256"), pid)
        passages_by_id[pid] = p

    links_by_aid = {}
    for lnk in links:
        aid = lnk["assertion_id"]
        if aid in links_by_aid:
            raise ValueError(f"Duplicate selected citation for assertion {aid}")
        links_by_aid[aid] = lnk

    evidence_by_aid = defaultdict(list)
    for r in records:
        if r.get("role") != "support":
            raise ValueError(f"Conflicting or unsupported evidence record for {r.get('assertion_id')}")
        pid = r.get("passage_id")
        if not pid or pid not in passages_by_id:
            raise ValueError(f"Evidence passage missing from verified passages: {pid!r}")
        p = passages_by_id[pid]
        _require_hex64(r.get("source_sha256"), pid)
        if (
            r["book"] != p["citation_code"]
            or r["source_id"] != p["source_id"]
            or r["page_start"] != p["page_start"]
            or r["page_end"] != p["page_end"]
            or r["section"] != p["section"]
            or bool(r["is_optional"]) != bool(p["is_optional"])
            or r["source_sha256"] != p["source_sha256"]
        ):
            raise ValueError(f"Stale or mismatched evidence record for {r['assertion_id']} / {pid}")
        if r.get("edge_type") == "FEEDS_INTO":
            if r.get("observed_tier") is not None or r.get("list_class_id") is not None:
                raise ValueError(f"List/tier fields forbidden on duration evidence {r['assertion_id']}")
            if p.get("unit_type") != "spell" or not FOCUS_DURATION_RE.search(p["text"]):
                raise ValueError(f"Non-spell or non-Focus passage in duration evidence: {pid}")
        evidence_by_aid[r["assertion_id"]].append(r)

    # Check completeness of any FEEDS_INTO duration evidence groups present.
    for aid, evs in evidence_by_aid.items():
        if any(r["edge_type"] == "FEEDS_INTO" for r in evs):
            if {r["book"] for r in evs} != SHARED_BOOKS or sum(bool(r["primary"]) for r in evs) != 1:
                raise ValueError(f"Missing primary or secondary shared duration evidence for {aid}")

    if require_shared_duration_evidence:
        descriptions, _ = _source_index(passages)
        shared_focus_names = {
            name for name, by_book in descriptions.items()
            if set(by_book) == SHARED_BOOKS
            and all(FOCUS_DURATION_RE.search(by_book[b]["text"]) for b in SHARED_BOOKS)
        }
        for row in edges:
            if (
                row["source_id"] == "rule_focus"
                and row["edge_type"] == "FEEDS_INTO"
                and row["target_id"].startswith("spell_")
                and row["aspect"] == "sustained duration"
                and row["condition"] == ""
                and norm_heading(row["target_label"]) in shared_focus_names
            ):
                aid = compute_assertion_id("shadowdark", row)
                evs = [r for r in evidence_by_aid.get(aid, ()) if r["edge_type"] == "FEEDS_INTO"]
                if {r["book"] for r in evs} != SHARED_BOOKS or sum(bool(r["primary"]) for r in evs) != 1:
                    raise ValueError(f"Absent secondary shared duration evidence for {row['target_id']} ({aid})")

    items = []
    seen = set()
    by_assertion = defaultdict(list)
    for row in edges:
        if node_id not in (row["source_id"], row["target_id"]):
            continue
        if allowed_types is not None and row["edge_type"] not in allowed_types:
            continue
        if aspect is not None and row["aspect"] != aspect:
            continue
        aid = compute_assertion_id("shadowdark", row)
        if aid not in links_by_aid:
            raise ValueError(f"Missing selected citation for incident assertion {aid}")
        lnk = links_by_aid[aid]
        if lnk.get("citation_defect") or lnk.get("semantic_warning"):
            raise ValueError(f"Citation defect or semantic warning on {aid}")
        selected_pid = lnk.get("passage_id")
        if not selected_pid or selected_pid not in passages_by_id:
            raise ValueError(f"Unresolved selected citation {selected_pid!r} for {aid}")
        if passages_by_id[selected_pid]["citation_code"] != lnk["citation_code"]:
            raise ValueError(f"Selected citation book mismatch for {aid}: {selected_pid}")
        if (
            lnk["source_node_id"] != row["source_id"]
            or lnk["target_node_id"] != row["target_id"]
            or lnk["edge_type"] != row["edge_type"]
            or lnk["citation_code"] != row["book"]
        ):
            raise ValueError(f"Selected citation identity mismatch for {aid}")

        candidates = []
        if row["book"] in enabled:
            candidates.append((selected_pid, True))
        for ev in evidence_by_aid.get(aid, ()):
            if (
                ev["edge_type"] != row["edge_type"]
                or ev["source_node_id"] != row["source_id"]
                or ev["target_node_id"] != row["target_id"]
            ):
                raise ValueError(f"Swapped or mismatched evidence endpoints for {aid}")
            if ev["edge_type"] == "FEEDS_INTO":
                p = passages_by_id[ev["passage_id"]]
                if norm_heading(p["section"]) != norm_heading(row["target_label"]):
                    raise ValueError(f"Swapped spell target in duration evidence for {aid}: {p['section']}")
            if ev["book"] in enabled:
                candidates.append((ev["passage_id"], bool(ev["primary"])))

        # Deduplicate by (assertion_id, passage_id) after book filtering.
        per_passage = {}
        for pid, is_primary in candidates:
            per_passage[pid] = per_passage.get(pid, False) or is_primary
        for pid, is_primary in sorted(per_passage.items()):
            key = (aid, pid)
            if key in seen:
                continue
            seen.add(key)
            p = passages_by_id[pid]
            if p["citation_code"] not in enabled:
                raise ValueError(f"Disabled book prose leaked into scoped traversal: {pid}")
            by_assertion[aid].append(pid)
            items.append({
                "assertion_id": aid,
                "edge": row,
                "passage_id": pid,
                "book": p["citation_code"],
                "page_start": p["page_start"],
                "page_end": p["page_end"],
                "section": p["section"],
                "primary": is_primary,
            })

    items.sort(key=lambda x: (x["book"], x["page_start"], x["section"], x["assertion_id"], x["passage_id"]))
    return {
        "node_id": node_id,
        "books": sorted(enabled),
        "items": items,
        "assertions": sorted(by_assertion),
        "passages": sorted({x["passage_id"] for x in items}),
        "by_assertion": {k: sorted(v) for k, v in sorted(by_assertion.items())},
    }


def _iter_table_paths(edges, start, enabled, *, legacy_guard):
    outgoing = defaultdict(list)
    for row in edges:
        if row["book"] in enabled:
            outgoing[row["source_id"]].append(row)
    for first in outgoing[start]:
        via = first["target_id"]
        if not via.startswith("tbl_"):
            continue
        for second in outgoing[via]:
            if legacy_guard and via in RETIRED_TABLE_BOOKS and second["book"] != first["book"]:
                continue
            yield first, second


def table_paths(edges, start, books, *, historical_pre_split=None):
    """Yield two-hop paths via one table, validating post-split or historical table state.

    On post-split graphs (DEC-2026-0121 and successors), validates single-book
    membership for all 10 split tables, rejects retired ambiguous table IDs
    (including unqualified lookups on ``start``) and mixed/partial split states,
    and performs a plain book-scoped two-hop join without legacy homonym guards.
    For explicitly identified historical pre-split snapshots, retains the legacy
    book guard on the 5 homonymous tables.
    """
    enabled = set(books)
    if not enabled or not enabled <= set(BOOKS):
        raise ValueError("Select one or more registered graph books")
    edges = list(edges)
    if historical_pre_split is True:
        state = validate_table_split_state(edges, require_post_split=False, allow_pre_split=True)
        if state != "pre_split":
            raise ValueError("historical_pre_split=True requires a pre-split historical graph")
    elif historical_pre_split is False:
        state = validate_table_split_state(edges, require_post_split=True, allow_pre_split=False)
    else:
        require_post = has_integrated_table_split()
        state = validate_table_split_state(
            edges,
            require_post_split=require_post,
            allow_pre_split=not require_post,
        )
    if state == "post_split" and start in RETIRED_TABLE_IDS:
        raise ValueError(
            f"Retired ambiguous table ID {start!r} cannot be queried on a post-split graph; "
            "specify an activity-specific table ID instead."
        )
    return _iter_table_paths(edges, start, enabled, legacy_guard=(state == "pre_split"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command, help_text in (
        ("build", "Regenerate the shared SD / CS1 assertion evidence sidecar"),
        ("check", "Verify evidence against current graph and replayed sources"),
    ):
        cmd = sub.add_parser(command, help=help_text)
        cmd.add_argument(
            "--include-shared-duration",
            action="store_true",
            default=None,
            help="Explicitly include DEC-2026-0116 shared Focus duration evidence",
        )
    for command, help_text in (
        ("tier", "Look up a shared spell tier"),
        ("duration", "Look up shared Focus duration support for a spell"),
        ("paths", "Follow two hops via a table"),
    ):
        query = sub.add_parser(command, help=help_text)
        query.add_argument("node")
        query.add_argument("--books", choices=BOOKS, nargs="+", required=True)
    args = parser.parse_args(argv)
    try:
        include_dur = getattr(args, "include_shared_duration", None)
        if args.command == "build":
            _, records = _snapshot(include_shared_duration=include_dur)
            _atomic_write_text(EVIDENCE, _serialize(records))
        else:
            edges, records = verified_snapshot(include_shared_duration=include_dur)
        if args.command == "tier":
            result = lookup_tier(records, args.node, args.books)
            if result is None:
                parser.error("No shared SD / CS1 tier for this node in the selected books")
            print(json.dumps(result, indent=2))
        elif args.command == "duration":
            result = lookup_duration(records, args.node, args.books)
            if result is None:
                parser.error("No shared SD / CS1 Focus duration for this node in the selected books")
            print(json.dumps(result, indent=2))
        elif args.command == "paths":
            print(json.dumps(list(table_paths(edges, args.node, args.books)), indent=2))
        else:
            print(f"OK: {len(records)} evidence records for {len({r['assertion_id'] for r in records})} shared assertions")
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
