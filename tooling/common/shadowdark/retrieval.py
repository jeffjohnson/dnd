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
SUPPLEMENT_LIST_DECISION = "DEC-2026-0134"
SUPPLEMENT_LIST_BOOKS = {"CS1": "class_witch", "CS3": "class_seer"}
FOCUS_DURATION_RE = re.compile(r"^\*\*Duration:\*\*\s*Focus\b", re.M | re.I)
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
LISTS = {
    "SD": {"PRIEST SPELLS LIST": "class_priest", "WIZARD SPELL LIST": "class_wizard"},
    "CS1": {"WITCH SPELL LIST": "class_witch"},
    "CS3": {"SEER SPELL LIST": "class_seer"},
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


def _supplement_spell_list_evidence(book, class_id, nid, label, class_row, tier_row, desc, list_entries):
    """Build paired primary-description and secondary-list support for a CS1-only Witch or CS3 Seer spell."""
    if book not in SUPPLEMENT_LIST_BOOKS or SUPPLEMENT_LIST_BOOKS[book] != class_id:
        raise ValueError(f"Unsupported supplement spell-list scope: {book} / {class_id}")
    expected_class_word = class_id.removeprefix("class_").lower()
    if (
        class_row["book"] != book
        or tier_row["book"] != book
        or class_row["status"] != "optional"
        or tier_row["status"] != "optional"
        or class_row["edge_type"] != "CLASSIFIED_AS"
        or tier_row["edge_type"] != "CLASSIFIED_AS"
        or class_row["source_id"] != nid
        or tier_row["source_id"] != nid
        or class_row["target_id"] != class_id
        or class_row["aspect"] != "casting class"
        or not tier_row["target_id"].startswith("rule_spell_tier_")
        or tier_row["aspect"] != "spell tier"
    ):
        raise ValueError(f"Mismatched supplement classification rows for {nid} in {book}")
    tier_str = tier_row["target_id"].removeprefix("rule_spell_tier_")
    if not tier_str.isdigit() or not (1 <= int(tier_str) <= 5):
        raise ValueError(f"Invalid spell tier target for {nid}: {tier_row['target_id']!r}")
    expected_tier = int(tier_str)

    if (
        desc.get("unit_type") != "spell"
        or desc.get("citation_code") != book
        or not bool(desc.get("is_optional"))
        or norm_heading(desc["section"]) != norm_heading(label)
    ):
        raise ValueError(f"Invalid spell description for {nid} in {book}: {desc.get('passage_id')!r}")
    _require_hex64(desc.get("source_sha256"), desc["passage_id"])
    match = SPELL_HEADER_RE.search(desc["text"])
    if not match:
        raise ValueError(f"Unreadable tier/class header in {desc['passage_id']}")
    desc_tier = int(match.group(1))
    desc_classes = {c.strip().lower() for c in match.group(2).split(",")}
    if desc_tier != expected_tier or expected_class_word not in desc_classes:
        raise ValueError(
            f"Description header tier/class mismatch for {nid} in {desc['passage_id']}: "
            f"tier={desc_tier} classes={sorted(desc_classes)} expected=({expected_tier}, {expected_class_word})"
        )

    if len(list_entries) != 1:
        raise ValueError(f"Expected unique {book} spell-list bullet for {nid}, found {len(list_entries)}")
    list_tier, list_p = list_entries[0]
    if (
        list_tier != expected_tier
        or list_p.get("citation_code") != book
        or not bool(list_p.get("is_optional"))
        or len(list_p.get("heading_path") or ()) < 2
        or LISTS.get(book, {}).get(list_p["heading_path"][-2]) != class_id
        or list_p["passage_id"] == desc["passage_id"]
    ):
        raise ValueError(f"Spell-list passage mismatch for {nid} in {book}: {list_p.get('passage_id')!r}")
    _require_hex64(list_p.get("source_sha256"), list_p["passage_id"])

    desc_headings = {norm_heading(h) for h in desc["heading_path"]} | {norm_heading(desc["section"])}
    records = []
    for row, observed_tier in ((class_row, None), (tier_row, expected_tier)):
        if not (
            desc["page_start"] <= int(row["page"]) <= desc["page_end"]
            and norm_heading(row["section"]) in desc_headings
        ):
            raise ValueError(
                f"Primary canonical citation disagrees with {desc['passage_id']} for {nid} ({row['target_id']})"
            )
        assertion_id = compute_assertion_id("shadowdark", row)
        pair = [
            {
                "ruleset_id": "shadowdark",
                "assertion_id": assertion_id,
                "source_node_id": nid,
                "edge_type": row["edge_type"],
                "target_node_id": row["target_id"],
                "book": book,
                "source_id": desc["source_id"],
                "passage_id": desc["passage_id"],
                "page_start": desc["page_start"],
                "page_end": desc["page_end"],
                "section": desc["section"],
                "is_optional": bool(desc["is_optional"]),
                "source_sha256": desc["source_sha256"],
                "primary": True,
                "role": "support",
                "list_class_id": None,
                "observed_tier": observed_tier,
            },
            {
                "ruleset_id": "shadowdark",
                "assertion_id": assertion_id,
                "source_node_id": nid,
                "edge_type": row["edge_type"],
                "target_node_id": row["target_id"],
                "book": book,
                "source_id": list_p["source_id"],
                "passage_id": list_p["passage_id"],
                "page_start": list_p["page_start"],
                "page_end": list_p["page_end"],
                "section": list_p["section"],
                "is_optional": bool(list_p["is_optional"]),
                "source_sha256": list_p["source_sha256"],
                "primary": False,
                "role": "support",
                "list_class_id": class_id,
                "observed_tier": observed_tier,
            },
        ]
        if sum(r["primary"] for r in pair) != 1 or len({r["passage_id"] for r in pair}) != 2:
            raise ValueError(f"Invalid paired supplement support for {nid} ({row['target_id']})")
        records.extend(pair)
    return records


def build_evidence(edges, labels, passages, *, include_shared_duration=False, include_supplement_spell_lists=False):
    edges = list(edges)
    passages = list(passages)
    descriptions, lists = _source_index(passages)
    shared = {name for name, by_book in descriptions.items() if SHARED_BOOKS <= set(by_book)}
    listed = {name for name, by_book in lists.items() if SHARED_BOOKS <= set(by_book)}
    classes = defaultdict(lambda: defaultdict(set))
    class_rows = defaultdict(lambda: defaultdict(list))
    tiers = defaultdict(list)
    focus_durations = defaultdict(list)
    for row in edges:
        nid = row["source_id"]
        if row["edge_type"] == "CLASSIFIED_AS" and nid.startswith("spell_"):
            if row["target_id"].startswith("class_") and row["aspect"] == "casting class":
                classes[nid][row["book"]].add(row["target_id"])
                class_rows[nid][(row["book"], row["target_id"])].append(row)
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

    if include_supplement_spell_lists:
        shared_ids = set(ids)
        for book, class_id in sorted(SUPPLEMENT_LIST_BOOKS.items()):
            supp_ids = sorted(
                n for n, scope in classes.items()
                if class_id in scope.get(book, ()) and n not in shared_ids
            )
            supp_names = {norm_heading(labels[n]) for n in supp_ids}
            expected_desc_names = {
                name for name, by_book in descriptions.items()
                if book in by_book and name not in shared
            }
            expected_list_names = {
                name for name, by_book in lists.items()
                if book in by_book and name not in shared
            }
            if (
                not supp_ids
                or len(supp_names) != len(supp_ids)
                or supp_names != expected_desc_names
                or supp_names != expected_list_names
            ):
                raise ValueError(f"{book} supplement spell identities disagree across graph, lists and descriptions")
            for nid in supp_ids:
                c_rows = class_rows[nid][(book, class_id)]
                t_rows = tiers[nid]
                if len(c_rows) != 1 or len(t_rows) != 1:
                    raise ValueError(f"Expected one class and one tier assertion for {nid} in {book}")
                name = norm_heading(labels[nid])
                records.extend(
                    _supplement_spell_list_evidence(
                        book, class_id, nid, labels[nid], c_rows[0], t_rows[0],
                        descriptions[name][book], lists[name][book],
                    )
                )

    keys = [(r["assertion_id"], r["passage_id"]) for r in records]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate (assertion_id, passage_id) in assertion evidence")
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


def has_integrated_supplement_spell_lists(ruleset_dir=None):
    """Return True when an integrated Shadowdark manifest includes DEC-2026-0134."""
    return _has_integrated_decision(SUPPLEMENT_LIST_DECISION, ruleset_dir=ruleset_dir)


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


# DEC-2026-0169. Corroborating Core text keeps its own source identity and never
# replaces a selected citation. Each entry pins the original edge and local text.
_CORE_SUPPORT = (
    (4513, 'ac434fa9a01cab98a3cd380384748b97a0d4a5eb78274c0526af74b86865d3af', 'shadowdark:SD:characters:languages:common-languages-table', '4e69b7ec850d2ddeeaadba0e151993a4769089057c190b7ea6cc2a71be43c10d', (14,)),
    (2475, 'ee3690c4d1e69b774f2fb4b7b66bf0f55000a349637a5c2aeafaf10b3ab8fd7f', 'shadowdark:SD:characters:rare-languages-table', 'a9c92c63b7cc50f15bf5d64c7c71f1fe4b97e3ad8341051ab99ad849be165161', (8,)),
    (1092, 'fe057b4a8eada98b7337578471bbc8a741b48c0ab9383511e58b732d1a4b021b', 'shadowdark:SD:characters:level-advancement:experience-points', 'bb3bd929272f6ef91322d3cda968d84ca4b016c37eda8938fdefc273eab91051', (5,)),
    (712, 'fdb4e16cef54d040f2136303d0f5cdade768014fe3ca2103630ae5c2c037e1df', 'shadowdark:SD:characters:level-advancement:experience-points', 'bb3bd929272f6ef91322d3cda968d84ca4b016c37eda8938fdefc273eab91051', (5,)),
    (1189, 'ffb32d4c0a6ca5363009814f0824e790d63fa1f518b1f5ca920690fd0c740ff6', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (3,)),
    (1190, '74531b1bd3ec325dd738199641d7f66ce6f0552d539ad3b8b5a95ff3f967cb89', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (3,)),
    (1272, '76538d0258d815e65ff49701795583e73e6655963ba71f4dcb314ed51dd1e2cc', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (4,)),
    (1273, '69b656abb4567c9259dda9e25772fea885a367dc68e08c03573ca6db46112ad6', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (4,)),
    (1297, '1a0df517ed3462d019512dc554e56b9487c999bac442af8897ffc02ab926e194', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (5,)),
    (1299, '22f0dc5fcdbb838b72ce9597d963bab12b9091b4f19c760b2769e6417c04f2e6', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (5,)),
    (1369, '968299a716c7fbf9ca4a2feb49b2009acd9ec0fb2ce810c262ddd223830e97d6', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (6,)),
    (1371, '09e0de89d771ac5a47736148d248b90b5cdd1060b0d3883fd02ad21e6609e9e8', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (6,)),
    (1408, 'ff87a447586f87205b301afdb44c6e86d3d89ccfc0f389473909feb6fb240f7d', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (7,)),
    (1409, '2a136ddbd9391eeed9d6c7802b16de0211d05e26a1124339123480ebe655769a', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (7,)),
    (1447, '106d17d7aff8313bb7ba6ea4b674153fbfd691a4287cc6c71310198e868330cc', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (8,)),
    (1448, 'f5e7c0e8ba59c388a89d4673c2a1ca284f2316178d6bb5213b13e89a65d69b5b', 'shadowdark:SD:magic:priest-spells-list:tier-1', '064c3fccdab210068459031d362e3f8182ed952937562f203fe9cd79cd847865', (8,)),
    (1175, 'aac934cb505a6892d8d28191e7430ca5f75debc45a0fdf44dbaf9fb86d8f223f', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (3,)),
    (1176, '908300d8bfe178f6cf8374953b3a40469dcbe42a0bd93addb3e77272bf9ca44d', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (3,)),
    (1182, '4b9100f5d32012fbc8ab571da5c7ad4c44452bbf8a167e176cac7e1bbd14cc90', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (4,)),
    (1184, 'db4b5a8f63d6c97fc9437f3c1888267638af64f42744eaba59e9b915b3dfdf8e', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (4,)),
    (1240, 'd16d1de99c0888cb3da2e735c161bfb65965ab584668e51048f69f89890d4133', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (5,)),
    (1241, 'a7e5dcc7e165c6b00a0246d640ffeef39e6645b1aa517a22d2bb3040f4acb82b', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (5,)),
    (1339, 'e3ab2a053b53e804980b937c1eec5649cdb19051910fe7920d449f2828b0d96c', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (6,)),
    (1340, '5adb4409c0d0df8c629ca0d5e1d9874af664f162042eee7dc830ba9a1d7b0e3e', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (6,)),
    (1385, '3c14936c451aeb61ab2a326d624834f50d933e32678cac137be4e9859ba4701d', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (7,)),
    (1386, '43c50f988104e62805a1b8f5a310abe1334254bd50b2aedc079ddfd77cbb4301', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (7,)),
    (1480, '26c2e8de092ab57e5186b95af6349d331dfdd312fd9b326567c62e88dfc33efa', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (8,)),
    (1481, '8f355eb6af9fdaf63c3244888dad627cabd91df00704cbadf9398e46a94f4ea5', 'shadowdark:SD:magic:priest-spells-list:tier-4', '154921514eee07df9f673df10200c0091ab074b8118a7a309ff6cdef4fa65374', (8,)),
    (1212, 'c5cc5e7ba37998a77c2ee305497449017ac70fe65a8a3e2e3a09062d2ea607f0', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (3,)),
    (1213, 'f4bdd04b378633aab9a49d0a3e7a8e30c9124fb4b94e28fea98de53659eec5b3', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (3,)),
    (1217, 'ce07d00da61de8b98282329888f1f2b1e33625f71f36ca36f88cb9528d8b8ce7', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (4,)),
    (1218, 'af3aaf9143f937efcb927008cb73c503bcc4a856150055da89e345d5a90c63bc', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (4,)),
    (1263, '336614ed46a0bbdc0067eb653a4efcb4c2e20391e06289acc7b44d3a4e2fd88e', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (5,)),
    (1264, '8bc2009f362f2367462a963d1a9137955f187d5cbd7ed92e7be726f6f4ab0a71', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (5,)),
    (1286, '8a0afeb20ea93cb018cca3ce737564bda23f325ffac6b24a81131b47cb357496', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (6,)),
    (1287, 'e876ce1784e77e1fb51581931e4d0467cdcd326c655dd8a331b857f8778fbb66', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (6,)),
    (1343, 'db3a51fb061617922ff78676f3b7fce144acf823c176b0a18388e983cd12da94', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (7,)),
    (1345, '37a87736c645932c913150d78b319245f282de9919e674c9aed33d2ed6ee8dbe', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (7,)),
    (1364, 'd1a8de107ec0f6fdc4729bcc2e191ae493d77f500dea4739feae51b9f743d6da', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (8,)),
    (1365, '60611d634dff4d3d6e426d5393eb2ab7ccc79fadaeb9cf5738d12cb105f3a887', 'shadowdark:SD:magic:priest-spells-list:tier-5', 'c664f170b48afcfa6c76458ef6816a6ab6616c814c8716af4780bc8f83dfeb43', (8,)),
    (757, 'b9e44d6be105ee1c248b91f0c87ac44cd5dae40b60c9ebd8508ae7599e9c7352', 'shadowdark:SD:gameplay:making-checks:when-to-roll', 'fa641fa6153ddeb4a30de85456f702a5232ce35a9c90533068910fd926ca7078', (5,)),
    (704, 'b66baa8c85ec089e770d055a95878737d4ea0f2681617e0d66328877deaa72a2', 'shadowdark:SD:gameplay:making-checks:when-to-roll', 'fa641fa6153ddeb4a30de85456f702a5232ce35a9c90533068910fd926ca7078', (11,)),
    (789, '060a13748d23836b02e02837167892236ca825531d9a37b60bf141070116851d', 'shadowdark:SD:gameplay:making-checks:difficulty-class', '935ad975ab9e848af102e895c948028f4860255184b4579c7e169018d6d2047d', (3,)),
    (789, '060a13748d23836b02e02837167892236ca825531d9a37b60bf141070116851d', 'shadowdark:SD:the-game-master:running-the-game:setting-dcs', '86071c6bed4103b6d327a93041b2e99703d68f443e4d5cd3ffe5ee9bd5ff64a1', (3, 7)),
    (789, '060a13748d23836b02e02837167892236ca825531d9a37b60bf141070116851d', 'shadowdark:SD:the-game-master:running-the-game:rules-vs-rulings', '24290e9fc6c55b814e88dabfa0de8257e138bcc915e4e9ef1ff8a0608a9e28b8', (5,)),
    (1105, '7c47b75a56a14a90e48a206df619d9797ff22313a8b0f117bcd2bb8891d25944', 'shadowdark:SD:gameplay:time:turns-and-rounds', '850272ecbd282c00f4f7767eabb91b00dda0820e316d52243e82c5d4fa5cf08f', (7,)),
    (1106, 'f632f67b8b3305f707b6b6723e6e71037268b6d6314eda706f9fc83dcaf77342', 'shadowdark:SD:gameplay:turn-order:player-turn', 'a9ffbb1efe1f8792f906507464eb67df22ff4e91aa0d24e94d61a709de239d39', (4,)),
    (1107, 'fd947623fe8a557ecbf868fa0af582f2cd0ae560000d52f52cd9e6e5933e6330', 'shadowdark:SD:gameplay:turn-order:player-turn', 'a9ffbb1efe1f8792f906507464eb67df22ff4e91aa0d24e94d61a709de239d39', (4,)),
    (701, '73be9d90d267658536a699ae35696801755096a32ab1ce83a882747b10f08838', 'shadowdark:SD:gameplay:turn-order:player-turn', 'a9ffbb1efe1f8792f906507464eb67df22ff4e91aa0d24e94d61a709de239d39', (4,)),
    (805, '8b8420890715c0bb5c5c6cb98df2d45363258f97a0ae8966babda9e400cba846', 'shadowdark:SD:the-game-master:random-encounters:treasure', 'b8801d380682ac3165b552a4feb5da707a0022b5df2fda4ab5078580e1ef44fd', (3,)),
    (286, 'baa4c52a2f1c3b73fe2130dce505c020a5bb236e3dff711aecb30c3b6a038b06', 'shadowdark:SD:the-game-master:the-gauntlet:how-to-run-it', '033f3bfd7a5e18c6c3486053847c0a58ba0a643061634885b51e8529374f01f3', (9,)),
    (1106, 'f632f67b8b3305f707b6b6723e6e71037268b6d6314eda706f9fc83dcaf77342', 'shadowdark:SD:monsters:monster-attributes:movement', 'cd432267e598e3767a41b8cf455f625e84b08253a0f4ba34e60fef446f7d003e', (3,)),
    (1099, '4580dcb85a4aca3c329abbfe39af5436d7e89d4a61009057196673704654e677', 'shadowdark:SD:treasure:treasure-overview:treasure-tables', 'b3b203ff032e02c8cf1c45d059a6efca4e80d0aa55d5fc1ef01dd11bb1db43af', (3,)),
    (1100, '0e1abab57efdb110eca326492eec8fb39cf6545044e63ed9fe9f654f54c5bce6', 'shadowdark:SD:treasure:treasure-overview:treasure-tables', 'b3b203ff032e02c8cf1c45d059a6efca4e80d0aa55d5fc1ef01dd11bb1db43af', (3,)),
    (1101, 'd5a91690a3596e67516a58387ec45358ce82827df57e8f68bde030eb81903247', 'shadowdark:SD:treasure:treasure-overview:treasure-tables', 'b3b203ff032e02c8cf1c45d059a6efca4e80d0aa55d5fc1ef01dd11bb1db43af', (3,)),
    (1102, '2c0cc2a4bb5400c3a58e8bb1046d7a3fcf70c25e523caea8fd5c604e20dcd8db', 'shadowdark:SD:treasure:treasure-overview:treasure-tables', 'b3b203ff032e02c8cf1c45d059a6efca4e80d0aa55d5fc1ef01dd11bb1db43af', (3,)),
)
_CORE_SUPPORT_KEYS = {(aid, pid) for _, aid, pid, _, _ in _CORE_SUPPORT}
_CORE_PATCH = "913b16eb765c999a75eac059ef11a6ca4fa5345786de4b4e0789441d24e37fa4"


def has_core_support(edges):
    """Recognize the complete historical release and reject partial adoption."""
    if len(edges) <= 5086:
        return False
    if hashlib.sha256(json.dumps(edges[5086:5168], sort_keys=True).encode()).hexdigest() != _CORE_PATCH:
        raise ValueError("Partial or altered DEC-2026-0169 Core patch")
    return True


def _core_support(edges, passages):
    by_id = {p["passage_id"]: p for p in passages}
    for line, aid, pid, sha, lines in _CORE_SUPPORT:
        row = edges[line-2]
        p = by_id.get(pid)
        if (not p or p["citation_code"] != "SD" or row["book"] != "SD"
                or compute_assertion_id("shadowdark", row) != aid
                or hashlib.sha256(p["text"].encode()).hexdigest() != sha
                or not all(p["text"].splitlines()[i-1].strip() for i in lines)):
            raise ValueError(f"Changed Core support for {pid} / {aid}")
        tier = int(pid[-1]) if ":tier-" in pid else None
        if tier is not None and row["target_id"] not in ("class_priest", f"rule_spell_tier_{tier}"):
            raise ValueError(f"Wrong Priest class or tier at {pid}")
        yield dict(ruleset_id="shadowdark", assertion_id=aid, book="SD",
                   edge_type=row["edge_type"], source_node_id=row["source_id"], target_node_id=row["target_id"],
                   primary=False, role="support", observed_tier=tier,
                   list_class_id="class_priest" if tier else None,
                   **{k: p[k] for k in ("source_id", "source_sha256", "passage_id",
                                        "section", "page_start", "page_end", "is_optional")})


def _is_core_support(record):
    return (record["assertion_id"], record["passage_id"]) in _CORE_SUPPORT_KEYS


# DEC-2026-0172. Local restatements have no spell-list or duration semantics.
_SUPPLEMENT_SUPPORT = (
    (5612, '01e8df92d0b239ff884eef4a4b9c78d840e94789393be5a74eff5fc7f755e2f6', 'shadowdark:CS2:fortress-of-the-burning-brothers:iron-fortress-1-19:13-desecrated-temple', '4e3189b301178b0e54c00279a579345ac86456011e80d578dac2003d6e53de5d', [5]),
    (5630, 'd1183e6a3e07664d81ff231c6a03f283a5ce2e62c205ffb54401c911ca612183', 'shadowdark:CS2:fortress-of-the-burning-brothers:iron-fortress-1-19:13-desecrated-temple', '4e3189b301178b0e54c00279a579345ac86456011e80d578dac2003d6e53de5d', [6]),
    (5631, 'bc9d85385696e9d7020741e08ea8904a19eae3f4783500c0846eed3855e36b1c', 'shadowdark:CS2:fortress-of-the-burning-brothers:iron-fortress-1-19:13-desecrated-temple', '4e3189b301178b0e54c00279a579345ac86456011e80d578dac2003d6e53de5d', [6]),
    (5612, '01e8df92d0b239ff884eef4a4b9c78d840e94789393be5a74eff5fc7f755e2f6', 'shadowdark:CS2:fortress-of-the-burning-brothers:mines-20-35:30-silent-gallery', '51774b9975377b3741a3d82e7afdfc643156f39a733ed79bbb9fe55c76798f30', [6]),
    (5779, '8a534025eff441044e064288f349f78c791384d40201cc52c25fb7e5660897f4', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:areas-1-29:21-hidden-hoard', '3dbbdb204f2d33c1ec1528611b47e341f170b632135daccaacf96a3d1ff7f3ba', [5]),
    (5668, 'bdab76e22cf14a656040c19baad472fcd63d495dca3c72ec5f88d5f0fcedab3e', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:join-the-dark:map-navigation-notes', '2403d930979fe38d3d8e2938be42e264f056cbf2c4f609d45987110d7e0adbfa', [11]),
    (5672, '0a57f27fc9daa8e2b217596b8de8693495b38b9522a96acc142a9c19335628e7', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:join-the-dark:map-navigation-notes', '2403d930979fe38d3d8e2938be42e264f056cbf2c4f609d45987110d7e0adbfa', [13, 19]),
    (5673, 'e590281dadaff3078838d30b411266523e521e7bc73a9a48eaeb93c54fc77ffa', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:join-the-dark:map-navigation-notes', '2403d930979fe38d3d8e2938be42e264f056cbf2c4f609d45987110d7e0adbfa', [13, 19]),
    (5674, 'd1396237e694cb6e05070606f161cdcebdace21148745077e2bc9e3c249a4aa3', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:join-the-dark:map-navigation-notes', '2403d930979fe38d3d8e2938be42e264f056cbf2c4f609d45987110d7e0adbfa', [13, 19]),
    (5675, 'c3e2045ed046de5b7708b4b92d38b0542442b8800be88518b1d7a4a9d256c938', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:join-the-dark:map-navigation-notes', '2403d930979fe38d3d8e2938be42e264f056cbf2c4f609d45987110d7e0adbfa', [13, 19]),
    (5676, 'e03b9cf377a73d3e002ed75a9f409d8e05880575472db9340aa9dcc4b328647a', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:join-the-dark:map-navigation-notes', '2403d930979fe38d3d8e2938be42e264f056cbf2c4f609d45987110d7e0adbfa', [13, 19]),
    (5677, 'c9e46c7cbf9a398e91fd6248739219a7ea6e4520c44a025f2f1f2f764a14d89c', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:join-the-dark:map-navigation-notes', '2403d930979fe38d3d8e2938be42e264f056cbf2c4f609d45987110d7e0adbfa', [13, 19]),
    (5756, 'cefc2b71ee4a911783c39b576750c7b99c3ec1e273a3f3fd616efe7a934b2674', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:join-the-dark:map-navigation-notes', '2403d930979fe38d3d8e2938be42e264f056cbf2c4f609d45987110d7e0adbfa', [15]),
    (5779, '8a534025eff441044e064288f349f78c791384d40201cc52c25fb7e5660897f4', 'shadowdark:CS3:hoard-of-the-sea-wolf-king:join-the-dark:map-navigation-notes', '2403d930979fe38d3d8e2938be42e264f056cbf2c4f609d45987110d7e0adbfa', [15]),
)
_SUPPLEMENT_KEYS = {(aid, pid) for _, aid, pid, _, _ in _SUPPLEMENT_SUPPORT}


def has_supplement_support(edges):
    if len(edges) <= 5168:
        return False
    patch = edges[5168:5792]
    if hashlib.sha256(json.dumps(patch, sort_keys=True).encode()).hexdigest() != "a82cf3f360d584c9b21713b940df2751eb116c1ea6fcc7df70008c448573c450":
        raise ValueError("Partial or altered DEC-2026-0172 supplement patch")
    return True


def _supplement_support(edges, passages):
    by_id = {p["passage_id"]: p for p in passages}
    for line, aid, pid, sha, lines in _SUPPLEMENT_SUPPORT:
        row = edges[line-2]
        p = by_id.get(pid)
        if (not p or p["citation_code"] != row["book"] or row["book"] not in ("CS1", "CS2", "CS3")
                or compute_assertion_id("shadowdark", row) != aid
                or hashlib.sha256(p["text"].encode()).hexdigest() != sha
                or not all(p["text"].splitlines()[i-1].strip() for i in lines)):
            raise ValueError(f"Changed supplement support for {pid} / {aid}")
        yield dict(ruleset_id="shadowdark", assertion_id=aid, book=row["book"],
                   edge_type=row["edge_type"], source_node_id=row["source_id"], target_node_id=row["target_id"],
                   primary=False, role="support", observed_tier=None, list_class_id=None,
                   **{k: p[k] for k in ("source_id", "source_sha256", "passage_id",
                                        "section", "page_start", "page_end", "is_optional")})


def _is_supplement_support(record):
    return (record["assertion_id"], record["passage_id"]) in _SUPPLEMENT_KEYS


def _is_local_support(record):
    return _is_core_support(record) or _is_supplement_support(record)


def _snapshot(*, include_shared_duration=None, require_post_split=None, include_supplement_spell_lists=None):
    """Validate the graph and replay required source books before accepting evidence."""
    inputs = {}
    if include_shared_duration is None:
        include_shared_duration = has_integrated_shared_duration(RULESET)
    if require_post_split is None:
        require_post_split = has_integrated_table_split(RULESET)
    if include_supplement_spell_lists is None:
        include_supplement_spell_lists = has_integrated_supplement_spell_lists(RULESET)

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
    replay_books = sorted(SHARED_BOOKS | ({"CS3"} if include_supplement_spell_lists else set()))
    if has_supplement_support(edges):
        replay_books = sorted(BOOKS)
    for book in replay_books:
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
    records = build_evidence(
        edges,
        labels,
        passages,
        include_shared_duration=include_shared_duration,
        include_supplement_spell_lists=include_supplement_spell_lists,
    )
    if has_core_support(edges):
        records.extend(_core_support(edges, passages))
    if has_supplement_support(edges):
        records.extend(_supplement_support(edges, passages))
    if any(hashlib.sha256((ROOT / f).read_bytes()).hexdigest() != h for f, h in inputs.items()):
        raise ValueError("Inputs changed during validation")
    snapshot = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    for r in records:
        r.update(schema_version=1, snapshot_sha256=snapshot)
    return edges, records


def _serialize(records):
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)


def verified_snapshot(
    path=None,
    *,
    include_shared_duration=None,
    require_post_split=None,
    include_supplement_spell_lists=None,
):
    target = EVIDENCE if path is None else Path(path)
    edges, records = _snapshot(
        include_shared_duration=include_shared_duration,
        require_post_split=require_post_split,
        include_supplement_spell_lists=include_supplement_spell_lists,
    )
    if target.read_bytes() != _serialize(records).encode():
        raise ValueError("Stale or invalid assertion evidence. Review inputs before rebuilding.")
    return edges, records


def lookup_tier(records, spell_id, books):
    """One supported spell tier, with only evidence visible in the selected books."""
    enabled = set(books)
    if not enabled or not enabled <= set(BOOKS):
        raise ValueError("Select one or more registered graph books")
    hits = [
        r for r in records
        if r.get("edge_type") == "CLASSIFIED_AS"
        and isinstance(r.get("target_node_id"), str)
        and r["target_node_id"].startswith("rule_spell_tier_")
        and r["source_node_id"] == spell_id
        and r["book"] in enabled
    ]
    if not hits:
        return None
    if len({r["assertion_id"] for r in hits}) != 1:
        raise ValueError(f"Ambiguous tier for {spell_id}")
    support = [r for r in hits if r["role"] == "support"]
    if not support:
        raise ValueError(f"No supporting evidence for {spell_id}")
    tiers = set()
    target_tiers = set()
    for r in support:
        obs = r.get("observed_tier")
        target_str = r["target_node_id"].removeprefix("rule_spell_tier_")
        if not target_str.isdigit() or not (1 <= int(target_str) <= 5):
            raise ValueError(f"Invalid tier target for {spell_id}: {r['target_node_id']!r}")
        if type(obs) is not int or not (1 <= obs <= 5):
            raise ValueError(f"Conflicting supporting tiers for {spell_id}: invalid observed_tier {obs!r}")
        tiers.add(obs)
        target_tiers.add(int(target_str))
    if len(tiers) != 1 or tiers != target_tiers:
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

    records = list(records)
    extra = [r for r in records if _is_core_support(r)]
    if has_core_support(edges):
        expected = list(_core_support(edges, passages))
        actual = [{k:v for k,v in r.items() if k not in ("snapshot_sha256","schema_version")} for r in extra]
        if sorted(actual, key=lambda r: (r["assertion_id"], r["passage_id"])) != sorted(
                expected, key=lambda r: (r["assertion_id"], r["passage_id"])):
            raise ValueError("Missing or changed DEC-2026-0169 Core support")
    elif extra:
        raise ValueError("Premature Core support")
    local = [r for r in records if _is_supplement_support(r)]
    if has_supplement_support(edges):
        expected = list(_supplement_support(edges, passages))
        actual = [{k:v for k,v in r.items() if k not in ("snapshot_sha256","schema_version")} for r in local]
        if sorted(actual, key=lambda r: (r["assertion_id"], r["passage_id"])) != sorted(
                expected, key=lambda r: (r["assertion_id"], r["passage_id"])):
            raise ValueError("Missing or changed DEC-2026-0172 supplement support")
    elif local:
        raise ValueError("Premature supplement support")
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
        if r.get("edge_type") == "FEEDS_INTO" and not _is_local_support(r):
            if r.get("observed_tier") is not None or r.get("list_class_id") is not None:
                raise ValueError(f"List/tier fields forbidden on duration evidence {r['assertion_id']}")
            if p.get("unit_type") != "spell" or not FOCUS_DURATION_RE.search(p["text"]):
                raise ValueError(f"Non-spell or non-Focus passage in duration evidence: {pid}")
        evidence_by_aid[r["assertion_id"]].append(r)

    # Check completeness of any FEEDS_INTO duration evidence groups present.
    for aid, evs in evidence_by_aid.items():
        if any(r["edge_type"] == "FEEDS_INTO" and not _is_local_support(r) for r in evs):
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
            if ev["edge_type"] == "FEEDS_INTO" and not _is_local_support(ev):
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
        cmd.add_argument(
            "--include-supplement-spell-lists",
            action="store_true",
            default=None,
            help="Explicitly include DEC-2026-0134 CS1 Witch and CS3 Seer spell-list evidence",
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
        include_supp = getattr(args, "include_supplement_spell_lists", None)
        if args.command == "build":
            _, records = _snapshot(
                include_shared_duration=include_dur,
                include_supplement_spell_lists=include_supp,
            )
            _atomic_write_text(EVIDENCE, _serialize(records))
        else:
            edges, records = verified_snapshot(
                include_shared_duration=include_dur,
                include_supplement_spell_lists=include_supp,
            )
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
