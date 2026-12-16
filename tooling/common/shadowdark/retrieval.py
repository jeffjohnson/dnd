"""Read-only Shadowdark graph queries and reproducible evidence for shared spell tiers.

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
LISTS = {
    "SD": {"PRIEST SPELLS LIST": "class_priest", "WIZARD SPELL LIST": "class_wizard"},
    "CS1": {"WITCH SPELL LIST": "class_witch"},
}
# Only these homonymous tables need separate traversal contexts. Other shared
# nodes (classes, spell families, etc.) can still connect across books.
TABLE_BOOKS = {
    "tbl_wind": {"CS2", "CS3"},
    **{f"tbl_{level}_stakes": {"SD", "CS2"} for level in ("low", "mid", "high", "epic")},
}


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
        elif len(p["heading_path"]) >= 2 and p["heading_path"][-2] in LISTS[book]:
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


def build_evidence(edges, labels, passages):
    descriptions, lists = _source_index(passages)
    shared = {name for name, by_book in descriptions.items() if set(by_book) == SHARED_BOOKS}
    listed = {name for name, by_book in lists.items() if set(by_book) == SHARED_BOOKS}
    classes = defaultdict(lambda: defaultdict(set))
    tiers = defaultdict(list)
    for row in edges:
        nid = row["source_id"]
        if row["edge_type"] != "CLASSIFIED_AS" or not nid.startswith("spell_"):
            continue
        if row["target_id"].startswith("class_") and row["aspect"] == "casting class":
            classes[nid][row["book"]].add(row["target_id"])
        if row["target_id"].startswith("rule_spell_tier_"):
            tiers[nid].append(row)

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
    return sorted(records, key=lambda r: (r["assertion_id"], r["passage_id"]))


def _snapshot():
    """Validate the graph and replay both source books before accepting evidence."""
    inputs = {}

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
            if endpoint not in labels or e["book"] not in TABLE_BOOKS.get(endpoint, BOOKS):
                raise ValueError(f"Unknown endpoint or book context: {endpoint} in {e['book']}")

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
    records = build_evidence(edges, labels, passages)
    if any(hashlib.sha256((ROOT / f).read_bytes()).hexdigest() != h for f, h in inputs.items()):
        raise ValueError("Inputs changed during validation")
    snapshot = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    for r in records:
        r.update(schema_version=1, snapshot_sha256=snapshot)
    return edges, records


def _serialize(records):
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)


def verified_snapshot(path=EVIDENCE):
    edges, records = _snapshot()
    if path.read_bytes() != _serialize(records).encode():
        raise ValueError("Stale or invalid assertion evidence. Review inputs before rebuilding.")
    return edges, records


def lookup_tier(records, spell_id, books):
    """One supported shared tier, with only evidence visible in the selected books."""
    enabled = set(books)
    if not enabled or not enabled <= set(BOOKS):
        raise ValueError("Select one or more registered graph books")
    hits = [r for r in records if r["source_node_id"] == spell_id and r["book"] in enabled]
    if not hits:
        return None
    if len({r["assertion_id"] for r in hits}) != 1:
        raise ValueError(f"Ambiguous tier for {spell_id}")
    support = [r for r in hits if r["role"] == "support"]
    if not support:
        raise ValueError(f"No supporting evidence for {spell_id}")
    tiers = {r["observed_tier"] for r in support}
    if len(tiers) != 1:
        raise ValueError(f"Conflicting supporting tiers for {spell_id}")
    tier, = tiers
    return {"spell": spell_id, "tier": tier,
            "assertion_id": hits[0]["assertion_id"], "support": support,
            "conflicts": [r for r in hits if r["role"] == "conflict"]}


def table_paths(edges, start, books):
    """Yield two-hop paths via one table, scoped by its incoming relationship."""
    enabled = set(books)
    if not enabled or not enabled <= set(BOOKS):
        raise ValueError("Select one or more registered graph books")
    outgoing = defaultdict(list)
    for row in edges:
        if row["book"] in enabled:
            outgoing[row["source_id"]].append(row)
    for first in outgoing[start]:
        via = first["target_id"]
        if not via.startswith("tbl_"):
            continue
        for second in outgoing[via]:
            if via in TABLE_BOOKS and second["book"] != first["book"]:
                continue
            yield first, second


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build", help="Regenerate the shared SD / CS1 spell tier sidecar")
    sub.add_parser("check", help="Verify evidence against current graph and replayed sources")
    for command, help_text in (("tier", "Look up a shared spell tier"), ("paths", "Follow two hops via a table")):
        query = sub.add_parser(command, help=help_text)
        query.add_argument("node")
        query.add_argument("--books", choices=BOOKS, nargs="+", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            _, records = _snapshot()
            _atomic_write_text(EVIDENCE, _serialize(records))
        else:
            edges, records = verified_snapshot()
        if args.command == "tier":
            result = lookup_tier(records, args.node, args.books)
            if result is None:
                parser.error("No shared SD / CS1 tier for this node in the selected books")
            print(json.dumps(result, indent=2))
        elif args.command == "paths":
            print(json.dumps(list(table_paths(edges, args.node, args.books)), indent=2))
        else:
            print(f"OK: {len(records)} evidence records for {len({r['assertion_id'] for r in records})} shared tiers")
    except (OSError, ValueError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
