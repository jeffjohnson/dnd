"""Build the single CSV-backed SD-CORE-CLASS-EFFECTS migration authorized by DEC-2026-0148.

Generates and publishes four create-only artifacts under sole authority `[DEC-2026-0148]`
against `INT-20261225-010` under Constitution 1.12:
- `books/shadowdark/sd/artifacts/evidence/DEC-2026-0148/r01/projection.json`
- `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0148-r01.edges.csv` (22 ordinary + 4 pending additions)
- `build/reports/GUP-MIG-DEC-2026-0148-r01.validation.json`
- `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0148-r01.yaml`

Operations (Expanded 1A + 2A + 3B + 4A, 0 updates, 0 removals, 2 registrations, 1 registered activation):
- CSV rows 1-22 (ordinary additions): 5 `rule_advantage FEEDS_INTO` inputs (`abil_grit`, `tbl_priest_talents`,
  `abil_thievery`, `tbl_thief_talents`, `tbl_wizard_talents`), 6 feature/subsystem edges (`abil_strength`/
  `abil_dexterity -> abil_grit`, `abil_thievery -> rule_climbing`/`rule_hiding_and_sneaking`/`rule_traps`,
  `abil_learning_spells -> spell_wizard_spells`), 3 prerequisite/selection edges (`cbt_attack_roll -> abil_backstab`,
  `item_weapon -> abil_weapon_mastery`, `item_armor -> tbl_fighter_talents`), 1 duplicate reroll exception
  (`tbl_thief_talents OVERRIDES rule_talent_roll`, separate from preserved `L1687`), 4 `class_* CONSTRAINS
  item_weapon` edges, and 3 Priest starting language gates (`lang_celestial` [activating registered degree-0
  node], `lang_diabolic`, `lang_primordial`).
- CSV rows 23-26 (pending additions): 2 equipment registrations (`item_holy_symbol` -> `Holy Symbol`,
  `item_thieves_tools` -> `Thieves’ Tools` [U+2019]) with `GATES` + conditional `EXCLUDED_FROM rule_gear_capacity`.

Projects `2,161` assertions (`edges_master.csv` `sha256:8f66a2f08c9ca105e1e830c4be3fbee708fe3dbb17f3e5db12f6afda85880968`),
`783` canonical nodes (`+3`), `1,073` registry rows (`+2`), `30` affected endpoints, `269` snapshot-rebound evidence
records, `1,571` SD links (`2,161/2,161` uniquely selected citations, `0` shared/entity fallbacks, `0` defects/warnings),
`450` unrestricted queries (`30` endpoints x `15` scopes), `780` added endpoint checks (`26` x `2` x `15`), both `L144`
damage paths (`L4` and `L86`), exact 4-descriptor `book_sources` across all three artifacts, staged `local-rag`
projection (`2,161`/`783`/`269`), real `verify_bundle` with both registrations + `registered_activations_verified`,
and isolated temporary replay matching all four projected canonical/registry hashes byte-for-byte.
"""
import argparse
import csv
import io
import itertools
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jsonschema
import yaml

from artifact_io import Output, artifact_schemas, digest, json_bytes, publish, validate_outputs, verify_inputs
import mechanical_audit as ma
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.bundles import Bundle
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import rebuild_nodes
from adnd1e_integrator.integrate import verify_bundle as run_verify_bundle
from adnd1e_integrator.operations import read_operations
from shadowdark import retrieval
from shadowdark.jsonl import link_edges
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only
from .shadowdark_0122 import ROOT, SD, BOOKS, IDENTITY_REDIRECTS, IDENTITY_REDIRECTS_PIN, aid, require, validate_exports
from .shadowdark_0143 import (
    EXPECTED_BOOK_SOURCES,
    validate_book_sources,
    verify_constitution_1_12,
    verify_historical_releases_1_12,
)

KEY = "DEC-2026-0148"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:1bbbb25344dbdc5d5fe9c6e03c19179955b579668e1fa7266060f999849d5610"
BASE = SD / "manifests/INT-20261225-010.json"
ART = BOOKS / "sd/artifacts"

LINEAGE = f"MIG-{KEY}"
GID = f"GUP-{LINEAGE}-r01"
GUP = ART / f"gup/{GID}.yaml"
CSV = ART / f"gup/{GID}.edges.csv"
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJ = ART / f"evidence/{KEY}/r01/projection.json"

EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")

SCOPED_PIDS = (
    "shadowdark:SD:characters:fighter-class",
    "shadowdark:SD:characters:priest-class",
    "shadowdark:SD:characters:thief-class",
    "shadowdark:SD:characters:wizard-class",
)

EXPECTED_EDGES_SHA = "sha256:8f66a2f08c9ca105e1e830c4be3fbee708fe3dbb17f3e5db12f6afda85880968"
NEW_NODE_SPECS = (
    (
        "item_holy_symbol",
        "Holy Symbol",
        "item",
        "",
        (
            "9241716cfbae36c82ef8d3a68617ac3e92e3e47e8dbbfe31dd456e3f9e473e38",
            "b920aca883d070d3908435be1d9e15bd425db3ffb257cb74e1a6c5f9ec13f36e",
        ),
    ),
    (
        "item_thieves_tools",
        "Thieves\u2019 Tools",
        "item",
        "",
        (
            "5c73a3c40dbd3373f10c1c327796b714a9062b5462e854236dfdf35168624466",
            "3da92146d94135d33527a5e70d9e6fd12def27203369348e709d5548337447d2",
        ),
    ),
)
NEW_NODE_IDS = tuple(s[0] for s in NEW_NODE_SPECS)

EXPECTED_ACTIVATIONS = (
    (
        "lang_celestial",
        "Celestial",
        "lang",
        "",
        ("0b205bfffeafaff9e9d9307a3d84bccef828dad0e3748e199ae1c38a9e5cb182",),
    ),
)
ACTIVATED_IDS = tuple(s[0] for s in EXPECTED_ACTIVATIONS)

REFINEMENT_NOTE = (
    "Preserves the Analyst role/units inventory at "
    "books/shadowdark/sd/artifacts/evidence/ESC-2026-12-26T01.54.30.515Z/analyst.json byte-for-byte "
    "(4 Core class passages, 106 nonblank lines, 79 findings) and applies DEC-2026-0148 expanded "
    "1A + 2A + 3B + 4A: 22 ordinary additions (5 advantage inputs, 6 feature/subsystem edges, "
    "3 hit/weapon/armor selection inputs, 1 duplicate initiative reroll override separate from preserved L1687, "
    "4 class weapon constraints, 3 Priest starting language gates activating registered degree-0 lang_celestial) "
    "followed monotonically by 4 pending additions on 2 new equipment registrations (item_holy_symbol -> 'Holy Symbol', "
    "item_thieves_tools -> 'Thieves\u2019 Tools' [U+2019]) carrying conditional gear-slot exemptions. "
    "Turn Undead / Rebuke Unholy holy-symbol presentation remains deferred to the next separate packet after integration."
)


def inputs():
    """Verify DEC-2026-0148, all 24 Analyst evidence pins, INT-20261225-010, Constitution 1.12, 4 signed releases, and baseline scan."""
    require(digest((ROOT / DEC).read_bytes()) == PIN, "DEC-2026-0148 drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(
        doc["id"] == KEY
        and doc["status"] == "approved"
        and doc["constitution_version"] == "1.12"
        and doc["escalation_id"] == "ESC-2026-12-26T01.54.30.515Z"
        and doc["migration_required"] is True
        and doc["canonical_migration"]["expected_edges_checksum"] == EXPECTED_EDGES_SHA
        and len(doc["evidence"]) == 25,
        "DEC-2026-0148 metadata drift",
    )

    verify_constitution_1_12(ROOT)
    hist_records = verify_historical_releases_1_12(ROOT)

    base = json.loads((ROOT / BASE).read_bytes())
    release = base["release"]["data"]
    require(
        base["id"] == "INT-20261225-010"
        and base["constitution_version"] == "1.12"
        and base["counts"]["after"] == {"edges": 2135, "nodes": 780, "registry": 1071}
        and len(release) == 13,
        "Baseline INT-20261225-010 drift",
    )

    pins = {str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN}
    for item in doc["evidence"]:
        require(pins.get(item["path"], item["checksum"]) == item["checksum"], ("Evidence pin conflict", item["path"]))
        pins[item["path"]] = item["checksum"]
    for book, rec in hist_records.items():
        p_path, p_sha = str(BOOKS / book / "jsonl/passages.jsonl"), rec["passages"]["checksum"]
        require(pins.get(p_path, p_sha) == p_sha, ("Historical passage pin conflict", p_path))
        pins[p_path] = p_sha
    for path, sha in release.items():
        require(pins.get(path, sha) == sha, ("Release pin conflict", path))
        pins[path] = sha
    verify_inputs(ROOT, pins)

    live_edges, live_ev = retrieval.verified_snapshot()
    require(len(live_edges) == 2135 and len(live_ev) == 269, (len(live_edges), len(live_ev)))

    ev_by_role = {e["role"]: e["path"] for e in doc["evidence"]}
    scope = [l.strip() for l in (ROOT / ev_by_role["scope"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    inv = json.loads((ROOT / ev_by_role["analyst"]).read_bytes())
    mc = doc["mechanical_coverage"]
    require(
        scope == list(SCOPED_PIDS)
        and list(inv["units"]) == list(SCOPED_PIDS)
        and mc["primary_passages"] == list(SCOPED_PIDS)
        and sum(len(v) for v in inv["units"].values()) == 79,
        "Scope or Analyst inventory drift",
    )

    snapshot, ok = ma.scan(ROOT, "shadowdark", set(SCOPED_PIDS))
    snapshot["node_screen"] = dict(sorted(snapshot["node_screen"].items()))
    require(
        ok
        and not snapshot["citation_failures"]
        and snapshot["passages"] == 4
        and snapshot["nonblank_lines"] == 106
        and snapshot["candidate_lines"] == 61
        and snapshot["source_snapshot"] == mc["source_snapshot"] == inv["source_snapshot"]
        and snapshot["snapshot"] == mc["snapshot"],
        "Baseline mechanical audit drift",
    )
    for pid in SCOPED_PIDS:
        require(
            {n for item in inv["units"][pid] for n in item["lines"]} == set(snapshot["units"][pid]["source_lines"]),
            ("Incomplete Analyst line coverage", pid),
        )
    return doc, pins, release, inv, snapshot


def _registration_review_stub(node_proposals):
    return {
        "node_registry_decisions": [
            dict(
                proposed_id=p["proposed_id"],
                proposed_label=p["proposed_label"],
                kind=p["kind"],
                subtype=p.get("subtype", ""),
                disposition="approved",
                edges_depending_on_it=list(p["edges_depending_on_it"]),
                basis=f"Temporary e2e registration decision for {p['proposed_id']}",
            )
            for p in node_proposals
        ]
    }


def _validate_partition(csv_rows, index, new_node_set):
    require(not index["updates"], "DEC-2026-0148 expects 0 updates")
    ord_rows = [e["csv_row"] for e in index["additions"]]
    pend_rows = [e["csv_row"] for e in index["pending_additions"]]
    require(ord_rows == list(range(1, 23)) and pend_rows == list(range(23, 27)), (ord_rows, pend_rows))
    for rno in ord_rows:
        row = csv_rows[rno - 1]
        require(not (new_node_set & {row["source_id"], row["target_id"]}), ("Ordinary row uses unregistered node", rno))
    for rno in pend_rows:
        row = csv_rows[rno - 1]
        require(bool(new_node_set & {row["source_id"], row["target_id"]}), ("Pending row lacks new node", rno))


def validate_dec_0148_activations_and_registrations(registry, manifest, review, *, expected_rows=None):
    """Validate exact bounded DEC-2026-0148 activations (0141 pattern) and registrations (0142 pattern)."""
    reg_by_id = {entry.values["id"]: entry.values for entry in registry.rows}

    # 1. Exact 1 verified activation (lang_celestial at baseline degree 0) in both manifest and review
    for source_name, doc in (("manifest", manifest), ("review", review)):
        acts = doc.get("registered_activations_verified")
        require(
            isinstance(acts, list) and len(acts) == len(EXPECTED_ACTIVATIONS),
            f"DEC-2026-0148 {source_name} requires exactly 1 registered_activations_verified entry",
        )
        seen = set()
        for act, (exp_id, exp_label, exp_kind, exp_sub, exp_refs) in zip(acts, EXPECTED_ACTIVATIONS):
            aid_val = act.get("id")
            require(aid_val not in seen, f"DEC-2026-0148 duplicate activation {aid_val!r}")
            seen.add(aid_val)
            require(
                aid_val == exp_id
                and act.get("label") == exp_label
                and act.get("kind") == exp_kind
                and act.get("subtype", "") == exp_sub
                and act.get("baseline_registry_degree") == 0
                and tuple(act.get("edges_depending_on_it") or ()) == exp_refs,
                f"DEC-2026-0148 {source_name} activation mismatch for {exp_id}: {act}",
            )
            cur = reg_by_id.get(exp_id)
            require(cur is not None, f"DEC-2026-0148 activation {exp_id} missing from registry")
            require(
                cur.get("label") == exp_label
                and cur.get("kind") == exp_kind
                and cur.get("subtype", "") == exp_sub
                and str(cur.get("degree", "")) == "0"
                and cur.get("roles", "") == "",
                f"DEC-2026-0148 registry entry {exp_id} is not at baseline degree 0: {cur}",
            )

    # 2. Exact 2 registrations (item_holy_symbol, item_thieves_tools with U+2019 label)
    decs = review.get("node_registry_decisions")
    require(
        isinstance(decs, list) and len(decs) == len(NEW_NODE_SPECS),
        f"DEC-2026-0148 review requires exactly 2 node_registry_decisions",
    )
    require(
        (manifest.get("node_operations") or {}).get("count") == len(NEW_NODE_SPECS),
        "DEC-2026-0148 manifest node_operations.count must equal 2",
    )
    seen_reg = set()
    for dec, (exp_id, exp_label, exp_kind, exp_sub, exp_refs) in zip(decs, NEW_NODE_SPECS):
        nid = dec.get("proposed_id")
        require(nid not in seen_reg, f"DEC-2026-0148 duplicate registration {nid!r}")
        seen_reg.add(nid)
        require(nid not in reg_by_id, f"DEC-2026-0148 duplicate registration of existing node {nid!r}")
        require(
            nid == exp_id
            and dec.get("proposed_label") == exp_label
            and dec.get("kind") == exp_kind
            and dec.get("subtype", "") == exp_sub
            and dec.get("disposition") == "approved"
            and tuple(dec.get("edges_depending_on_it") or ()) == exp_refs,
            f"DEC-2026-0148 registration mismatch for {exp_id}: {dec}",
        )

    # 3. Ensure item_house_ale stays untouched at baseline degree 0
    require(
        str((reg_by_id.get("item_house_ale") or {}).get("degree", "")) == "0",
        "DEC-2026-0148 requires item_house_ale to remain at registry degree 0",
    )

    # 4. If CSV rows supplied, confirm exact dependent refs and exact labels on rows 20 and 23..26
    if expected_rows is not None:
        require(len(expected_rows) == 26, ("Expected 26 rows", len(expected_rows)))
        by_ref = {aid(r): r for r in expected_rows}
        for exp_id, exp_label, _, _, exp_refs in (*NEW_NODE_SPECS, *EXPECTED_ACTIVATIONS):
            for ref in exp_refs:
                require(ref in by_ref, ("Missing dependent edge ref", exp_id, ref))
                row = by_ref[ref]
                if row["source_id"] == exp_id:
                    require(row["source_label"] == exp_label, ("Source label mismatch", exp_id, row["source_label"], exp_label))
                if row["target_id"] == exp_id:
                    require(row["target_label"] == exp_label, ("Target label mismatch", exp_id, row["target_label"], exp_label))


def plan(doc, baseline, registry, lookup):
    """Validate 22 ordinary additions, 4 pending additions, 2 registrations, and 1 registered activation."""
    spec = doc["canonical_migration"]
    require(
        not spec["updates"]
        and not spec["removals"]
        and len(spec["additions"]) == 26
        and len(spec["registrations"]) == 2
        and len(spec["registered_activations"]) == 1
        and spec["counts"] == {
            "assertions": 2161,
            "canonical_nodes": 783,
            "registry_rows": 1073,
            "evidence_records": 269,
            "registrations": 2,
            "registered_activations": 1,
            "ordinary_additions": 22,
            "pending_additions": 4,
        },
        "DEC-2026-0148 canonical_migration shape drift",
    )

    reg_by_id = {r.values["id"]: r.values for r in registry.rows}
    existing_aids = {aid(e) for e in baseline}
    require(len(baseline) == 2135 and len(existing_aids) == 2135, len(baseline))

    # Validate 2 new equipment registrations
    node_proposals = []
    for reg, (exp_id, exp_label, exp_kind, exp_sub, exp_refs) in zip(spec["registrations"], NEW_NODE_SPECS):
        nid = reg["id"]
        require(
            nid == exp_id
            and reg["label"] == exp_label
            and reg["kind"] == exp_kind
            and reg.get("subtype", "") == exp_sub
            and tuple(reg["edges_depending_on_it"]) == exp_refs
            and nid not in reg_by_id,
            ("Registration spec drift", reg),
        )
        node_proposals.append(dict(
            proposed_id=nid,
            proposed_label=exp_label,
            kind=exp_kind,
            subtype=exp_sub,
            already_canonical=False,
            why_needed=f"{KEY} registers Core class zero-slot equipment {exp_label!r} ({nid}).",
            edges_depending_on_it=list(exp_refs),
        ))
    new_node_labels = {p["proposed_id"]: p["proposed_label"] for p in node_proposals}
    new_node_set = set(new_node_labels)

    # Validate 1 registered activation (lang_celestial at degree 0)
    activations = []
    for act, (exp_id, exp_label, exp_kind, exp_sub, exp_refs) in zip(spec["registered_activations"], EXPECTED_ACTIVATIONS):
        nid = act["id"]
        cur = reg_by_id.get(nid)
        require(
            cur is not None
            and nid == exp_id
            and act["label"] == exp_label == cur["label"]
            and act["kind"] == exp_kind == cur["kind"]
            and act.get("subtype", "") == exp_sub == cur.get("subtype", "")
            and act["baseline_registry_degree"] == 0
            and str(cur["degree"]) == "0"
            and cur["roles"] == ""
            and tuple(act["edges_depending_on_it"]) == exp_refs,
            ("Activation spec drift", act, cur),
        )
        activations.append(dict(
            id=nid,
            label=exp_label,
            kind=exp_kind,
            subtype=exp_sub,
            baseline_registry_degree=0,
            why_needed=f"{KEY} activates already-registered degree-0 identity {nid} ({exp_label}) without new registration.",
            edges_depending_on_it=list(exp_refs),
        ))

    rows, additions, ord_index, pend_index = [], [], [], []
    for idx, entry in enumerate(spec["additions"], 1):
        require(entry["csv_row"] == idx, ("Row numbering drift", idx, entry["csv_row"]))
        row = dict(entry["row"])
        for side in ("source", "target"):
            nid = row[f"{side}_id"]
            lbl = row[f"{side}_label"]
            if nid in new_node_labels:
                require(lbl == new_node_labels[nid], ("New node label mismatch", idx, nid, lbl))
            else:
                require(nid in reg_by_id, ("Unknown endpoint", idx, nid))
                require(reg_by_id[nid]["label"] == lbl, ("Registry label mismatch", idx, nid, lbl))
                if nid not in ACTIVATED_IDS:
                    require(int(reg_by_id[nid]["degree"]) >= 1, ("Unapproved degree-0 activation", idx, nid))

        ref = aid(row)
        require(ref == entry["assertion_id"] and ref not in existing_aids, ("Assertion ID error", idx, ref))
        existing_aids.add(ref)
        pid = entry["target_passage_id"]
        require(pid in SCOPED_PIDS and pid in lookup, ("Unknown target passage", pid))
        lines_text = lookup[pid]["text"].splitlines()
        ln = entry["source_line"]
        require(1 <= ln <= len(lines_text) and lines_text[ln - 1].strip(), ("Bad source_line", idx, pid, ln))

        rows.append(row)
        additions.append(dict(
            csv_row=idx,
            canonical_line_after=2136 + idx,
            ref=ref,
            target_passage_id=pid,
            source_line=ln,
            pending=bool(new_node_set & {row["source_id"], row["target_id"]}),
            row=row,
        ))
        if idx <= 22:
            ord_index.append(dict(csv_row=idx, ref=ref))
        else:
            pend_index.append(dict(csv_row=idx, ref=ref))

    # Verify exact dependent refs match additions
    for exp_id, _, _, _, exp_refs in (*NEW_NODE_SPECS, *EXPECTED_ACTIVATIONS):
        actual_refs = tuple(a["ref"] for a in additions if exp_id in (a["row"]["source_id"], a["row"]["target_id"]))
        require(actual_refs == exp_refs, ("Dependent refs mismatch", exp_id, actual_refs, exp_refs))

    index = dict(updates=[], additions=ord_index, pending_additions=pend_index)
    _validate_partition(rows, index, new_node_set)
    parsed = read_operations(
        {"operation_index": index, "node_operations": {"count": 2}},
        _registration_review_stub(node_proposals),
        len(rows),
    )
    require(
        not parsed.updates
        and parsed.additions == list(range(1, 23))
        and parsed.pending_additions == list(range(23, 27))
        and len(parsed.registrations) == 2,
        parsed.summary(),
    )
    return dict(
        rows=rows,
        additions=additions,
        index=index,
        node_proposals=node_proposals,
        activations=activations,
    )


def csv_fields(ops):
    index = ops["index"]
    csv_bytes = _rows_csv(ops["rows"]).encode("utf-8")
    oi_bytes = json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(csv_bytes),
        edge_csv_rows=26,
        operation_index=index,
        operation_index_checksum=digest(oi_bytes),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        canonical_changes=[],
        canonical_removals=[],
        edge_changes=dict(
            updates=[],
            additions=[dict(e, row=ops["rows"][e["csv_row"] - 1]) for e in index["additions"]],
            removals=[],
            pending_additions=[dict(e, row=ops["rows"][e["csv_row"] - 1]) for e in index["pending_additions"]],
        ),
        counts=dict(
            additions=22,
            pending_additions=4,
            updates=0,
            rows_removed=0,
            edge_field_updates=0,
            canonical_row_net_change=26,
            decisions=1,
            nodes_added=2,
            registered_activations=1,
            assertion_evidence_records=269,
        ),
    )


def replay(baseline, ops, index, csv_rows):
    """Apply the 22 ordinary + 4 pending additions in strict monotonic append order."""
    _validate_partition(csv_rows, index, set(NEW_NODE_IDS))
    parsed = read_operations(
        {"operation_index": index, "node_operations": {"count": 2}},
        _registration_review_stub(ops["node_proposals"]),
        len(csv_rows),
    )
    require(
        not parsed.updates
        and parsed.additions == list(range(1, 23))
        and parsed.pending_additions == list(range(23, 27))
        and csv_rows == ops["rows"],
        "Operation replay mismatch",
    )
    out = [dict(r) for r in baseline] + [dict(csv_rows[i - 1]) for i in parsed.added_rows]
    require(len(out) == 2161 and len({aid(r) for r in out}) == 2161, len(out))
    require(out[:2135] == baseline, "Baseline rows modified during replay")
    return out


def check_serialization(edges_path, ops):
    original = (ROOT / EDGE).read_bytes()
    csv_lines = _rows_csv(ops["rows"]).encode("utf-8").splitlines(keepends=True)[1:]
    require(len(csv_lines) == 26, len(csv_lines))
    expected_bytes = original + b"".join(csv_lines)
    require(edges_path.read_bytes() == expected_bytes, "Projected edges_master.csv serialization drift")
    require(digest(expected_bytes) == EXPECTED_EDGES_SHA, ("Expected edges checksum drift", digest(expected_bytes)))


def rebuild(graph, registry, doc):
    """Register item_holy_symbol and item_thieves_tools, activate lang_celestial, and verify exact 30 degree deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    require(len(old) == 780 and len(registry.rows) == 1071, (len(old), len(registry.rows)))
    for reg in doc["canonical_migration"]["registrations"]:
        require(reg["id"] not in registry.ids, ("Node already registered", reg["id"]))
        registry.add(dict(id=reg["id"], label=reg["label"], kind=reg["kind"], degree="0", roles="", subtype=""))

    meta = {entry.values["id"]: entry.values for entry in registry.rows}
    profile = yaml.safe_load((ROOT / SD / "profiles/roles.yaml").read_bytes())
    thresholds = profile.get("thresholds") or {}
    tier2 = bool(profile.get("tier2"))
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in (meta | old).items()},
        {i: r["kind"] for i, r in (meta | old).items()},
        thresholds,
        tier2_enabled=tier2,
    )
    after_nodes = {n["id"]: dict(n, subtype=old.get(n["id"], meta[n["id"]])["subtype"]) for n in rebuilt}
    expected_new_canonical = set(NEW_NODE_IDS) | set(ACTIVATED_IDS)
    require(
        set(after_nodes) == set(old) | expected_new_canonical
        and len(after_nodes) == 783
        and "item_house_ale" not in after_nodes,
        ("Canonical node set drift", len(after_nodes)),
    )
    graph.nodes = [after_nodes[n["id"]] for n in rebuilt]

    deltas = {}
    for nid, node in after_nodes.items():
        d0 = int(old[nid]["degree"]) if nid in old else 0
        d1 = int(node["degree"])
        if d0 != d1 or (nid in old and old[nid]["roles"] != node["roles"]):
            deltas[nid] = dict(
                degree_before=d0,
                degree_after=d1,
                delta=d1 - d0,
                core_degree_before=int(old[nid]["core_degree"]) if nid in old else 0,
                core_degree_after=int(node["core_degree"]),
                roles_before=old[nid]["roles"] if nid in old else "",
                roles_after=node["roles"],
            )

    expected_deltas = doc["canonical_migration"]["expected_registry_degree_changes"]
    require(
        len(expected_deltas) == 30 and {k: v["delta"] for k, v in deltas.items()} == expected_deltas,
        (len(deltas), deltas, expected_deltas),
    )

    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        if nid in after_nodes:
            r["degree"] = str(after_nodes[nid]["degree"])
            r["roles"] = after_nodes[nid]["roles"]
        else:
            r["degree"] = "0"
            r["roles"] = ""
    reg_by_id = {e.values["id"]: e.values for e in registry.rows}
    require(
        len(registry.rows) == 1073
        and reg_by_id["item_holy_symbol"]["degree"] == "2"
        and reg_by_id["item_thieves_tools"]["degree"] == "2"
        and reg_by_id["item_thieves_tools"]["label"] == "Thieves\u2019 Tools"
        and reg_by_id["lang_celestial"]["degree"] == "1"
        and reg_by_id["item_house_ale"]["degree"] == "0",
        "Projected registry state drift",
    )
    return dict(sorted(deltas.items()))


def build_coverage_entries(edges, links_by_aid, inv):
    """Map all 79 Analyst findings across 106 nonblank lines, 69 preserved + 26 added edges, and both L144 paths."""
    by_aid = {aid(e): e for e in edges}

    def find_aid(src, etype, tgt, aspect=None):
        hits = [
            k for k, e in by_aid.items()
            if e["source_id"] == src and e["edge_type"] == etype and e["target_id"] == tgt
            and (aspect is None or e["aspect"] == aspect)
        ]
        require(len(hits) == 1, ("Expected unique edge", src, etype, tgt, aspect, hits))
        return hits[0]

    l144_damage = find_aid("cbt_damage_roll", "FEEDS_INTO", "rule_damage", "damage amount")
    P_F, P_P, P_T, P_W = SCOPED_PIDS
    A = {item["id"]: (pid, item) for pid, items in inv["units"].items() for item in items}

    entries = []
    removal_tests = []
    covered_ids = set()
    referenced_direct = set()

    def add_entry(cid, fid, pid, lines, effect, disp, refs, basis, reason=None, remove=None, affected=None):
        covered_ids.add(fid)
        e = dict(
            source_ref=pid,
            effect=effect,
            disposition=disp,
            basis=basis,
            analyst_finding_ids=[fid],
            source_lines=list(lines),
        )
        if refs:
            e["references"] = list(refs)
            referenced_direct.add(refs[0])
        if reason is not None:
            e["exclusion_reason"] = reason
        entries.append(e)
        if refs:
            e0 = by_aid[refs[0]]
            r_node = remove or e0["source_id"]
            a_node = affected or (e0["target_id"] if r_node == e0["source_id"] else e0["source_id"])
            removal_tests.append(dict(
                id=cid, passage_id=pid, remove=r_node, affected=a_node, references=list(refs),
            ))

    # --- FIGHTER CLASS (cl001..cl018) ---
    add_entry("cl001", "cl001", P_F, [1], A["cl001"][1]["effect"], "excluded", [],
              "Section heading introduces no mechanical effect.", reason="nonmechanical")
    add_entry("cl002", "cl002", P_F, [3], A["cl002"][1]["effect"], "excluded", [],
              "Class flavor prose.", reason="nonmechanical")
    add_entry("cl003", "cl003", P_F, [5], A["cl003"][1]["effect"], "proposed",
              [find_aid("class_fighter", "CONSTRAINS", "item_weapon", "permitted weapons")],
              "DEC-2026-0148 Q2: Fighter weapon permission constraint (permits all weapons).")
    add_entry("cl004", "cl004", P_F, [7], A["cl004"][1]["effect"], "represented",
              [find_aid("class_fighter", "CONSTRAINS", "item_armor", "permitted armor")],
              "Preserved L153 Fighter armor constraint; L572 classifies item_shield under item_armor.")
    add_entry("cl005", "cl005", P_F, [9], A["cl005"][1]["effect"], "represented",
              [find_aid("class_fighter", "FEEDS_INTO", "rule_hit_points", "hit dice")],
              "Preserved L154 Fighter hit dice dependency; 1d8 remains numeric prose.")
    add_entry("cl006_gate", "cl006", P_F, [11], "Fighter class gates Hauler feature", "represented",
              [find_aid("class_fighter", "GATES", "abil_hauler")],
              "Preserved L156 Hauler access.")
    add_entry("cl006_con", "cl006", P_F, [11], "Positive Constitution modifier feeds Hauler slot bonus", "represented",
              [find_aid("abil_constitution", "FEEDS_INTO", "abil_hauler")],
              "Preserved L15 positive Constitution input.")
    add_entry("cl006_cap", "cl006", P_F, [11], "Hauler increases gear capacity", "represented",
              [find_aid("abil_hauler", "MODIFIES", "rule_gear_capacity")],
              "Preserved L41 gear slots modification.")
    add_entry("cl007_gate", "cl007", P_F, [13], "Fighter class gates Weapon Mastery feature", "represented",
              [find_aid("class_fighter", "GATES", "abil_weapon_mastery")],
              "Preserved L157 Weapon Mastery access.")
    add_entry("cl007_weap", "cl007", P_F, [13], "Chosen weapon type feeds Weapon Mastery", "proposed",
              [find_aid("item_weapon", "FEEDS_INTO", "abil_weapon_mastery", "weapon type selection")],
              "DEC-2026-0148 Q1: explicit weapon type selection dependency.")
    add_entry("cl007_atk", "cl007", P_F, [13], "Weapon Mastery modifies attack rolls with chosen weapon", "represented",
              [find_aid("abil_weapon_mastery", "MODIFIES", "cbt_attack_roll", "chosen weapon")],
              "Preserved L85 attack bonus.")
    add_entry("cl008_dmg", "cl008", P_F, [13], "Weapon Mastery modifies damage rolls with chosen weapon (reaching rule_damage via L144)", "represented",
              [find_aid("abil_weapon_mastery", "MODIFIES", "cbt_damage_roll", "chosen weapon"), l144_damage],
              "Preserved L86 -> L144 (SD p. 89 DAMAGE) two-step path; no direct rule_damage shortcut.",
              remove="abil_weapon_mastery", affected="rule_damage")
    add_entry("cl009", "cl009", P_F, [13], A["cl009"][1]["effect"], "represented",
              [find_aid("exp_level", "FEEDS_INTO", "abil_weapon_mastery", "mastery bonus")],
              "Preserved L250 level scaling; half-level rounding stays numeric prose.")
    add_entry("cl010_gate", "cl010", P_F, [15], "Fighter class gates Grit feature", "represented",
              [find_aid("class_fighter", "GATES", "abil_grit")],
              "Preserved L155 Grit access.")
    add_entry("cl010_str", "cl010", P_F, [15], "Grit accepts Strength as chosen opposing-force stat", "proposed",
              [find_aid("abil_strength", "FEEDS_INTO", "abil_grit", "chosen stat")],
              "DEC-2026-0148 Q1: Strength choice input to Grit.")
    add_entry("cl010_dex", "cl010", P_F, [15], "Grit accepts Dexterity as chosen opposing-force stat", "proposed",
              [find_aid("abil_dexterity", "FEEDS_INTO", "abil_grit", "chosen stat")],
              "DEC-2026-0148 Q1: Dexterity choice input to Grit.")
    add_entry("cl011_adv", "cl011", P_F, [15], "Advantage mechanic feeds Grit opposing-force checks", "proposed",
              [find_aid("rule_advantage", "FEEDS_INTO", "abil_grit", "opposing force advantage")],
              "DEC-2026-0148 Q1: explicit rule_advantage dependency.")
    add_entry("cl011_chk", "cl011", P_F, [15], "Grit modifies opposing-force checks for the chosen stat", "represented",
              [find_aid("abil_grit", "MODIFIES", "rule_check", "opposing force")],
              "Preserved L40 check modification.")
    add_entry("cl012", "cl012", P_F, [17, 19, 20], A["cl012"][1]["effect"], "represented",
              [find_aid("rule_talent_roll", "RESOLVED_BY", "tbl_fighter_talents")],
              "Preserved L1043 Fighter Talents Table resolution.")
    add_entry("cl013", "cl013", P_F, [21], A["cl013"][1]["effect"], "represented",
              [find_aid("tbl_fighter_talents", "FEEDS_INTO", "abil_weapon_mastery")],
              "Preserved L1560 additional weapon mastery talent.")
    add_entry("cl014", "cl014", P_F, [22], A["cl014"][1]["effect"], "represented",
              [find_aid("tbl_fighter_talents", "MODIFIES", "cbt_attack_roll")],
              "Preserved L1565 melee and ranged attack bonus.")
    add_entry("cl015_str", "cl015", P_F, [23], "Fighter talent 7-9 increases Strength when chosen", "represented",
              [find_aid("tbl_fighter_talents", "MODIFIES", "abil_strength")],
              "Preserved L1563 Strength increase.")
    add_entry("cl015_dex", "cl015", P_F, [23], "Fighter talent 7-9 increases Dexterity when chosen", "represented",
              [find_aid("tbl_fighter_talents", "MODIFIES", "abil_dexterity")],
              "Preserved L1562 Dexterity increase.")
    add_entry("cl015_con", "cl015", P_F, [23], "Fighter talent 7-9 increases Constitution when chosen", "represented",
              [find_aid("tbl_fighter_talents", "MODIFIES", "abil_constitution")],
              "Preserved L1561 Constitution increase.")
    add_entry("cl016_arm", "cl016", P_F, [24], "Chosen armor type feeds Fighter AC talent", "proposed",
              [find_aid("item_armor", "FEEDS_INTO", "tbl_fighter_talents", "armor type selection")],
              "DEC-2026-0148 Q1: explicit armor type selection dependency for AC talent.")
    add_entry("cl016_ac", "cl016", P_F, [24], "Fighter talent 10-11 grants +1 AC from chosen armor", "represented",
              [find_aid("tbl_fighter_talents", "MODIFIES", "cbt_armor_class")],
              "Preserved L1564 AC bonus when chosen armor is worn.")
    add_entry("cl017", "cl017", P_F, [25], A["cl017"][1]["effect"], "represented",
              [find_aid("rule_talent_roll", "RESOLVED_BY", "tbl_fighter_talents")],
              "DEC-2026-0148 Q4: final talent choice preserved at existing table grain (L1043).")
    add_entry("cl018", "cl018", P_F, [27, 28], A["cl018"][1]["effect"], "excluded", [],
              "Character flavor quotation.", reason="nonmechanical")

    # --- PRIEST CLASS (cl019..cl039) ---
    add_entry("cl019", "cl019", P_P, [1], A["cl019"][1]["effect"], "excluded", [],
              "Section heading introduces no mechanical effect.", reason="nonmechanical")
    add_entry("cl020", "cl020", P_P, [3], A["cl020"][1]["effect"], "excluded", [],
              "Class flavor prose.", reason="nonmechanical")
    add_entry("cl021", "cl021", P_P, [5], A["cl021"][1]["effect"], "proposed",
              [find_aid("class_priest", "CONSTRAINS", "item_weapon", "permitted weapons")],
              "DEC-2026-0148 Q2: Priest weapon permission constraint; restricted weapon list stays in source.")
    add_entry("cl022", "cl022", P_P, [7], A["cl022"][1]["effect"], "represented",
              [find_aid("class_priest", "CONSTRAINS", "item_armor", "permitted armor")],
              "Preserved L168 Priest armor constraint; L572 classifies item_shield under item_armor.")
    add_entry("cl023", "cl023", P_P, [9], A["cl023"][1]["effect"], "represented",
              [find_aid("class_priest", "FEEDS_INTO", "rule_hit_points", "hit dice")],
              "Preserved L170 Priest hit dice dependency; 1d6 remains numeric prose.")
    add_entry("cl024_sys", "cl024", P_P, [11], "Priest class feeds starting language selection", "represented",
              [find_aid("class_priest", "FEEDS_INTO", "sys_language")],
              "Preserved L171 system-level language link.")
    add_entry("cl024_cel", "cl024", P_P, [11], "Priest may choose Celestial as starting language", "proposed",
              [find_aid("class_priest", "GATES", "lang_celestial", "known language")],
              "DEC-2026-0148 Q4: activates registered degree-0 lang_celestial as one alternative starting language.")
    add_entry("cl024_dia", "cl024", P_P, [11], "Priest may choose Diabolic as starting language", "proposed",
              [find_aid("class_priest", "GATES", "lang_diabolic", "known language")],
              "DEC-2026-0148 Q4: Diabolic alternative starting language.")
    add_entry("cl024_pri", "cl024", P_P, [11], "Priest may choose Primordial as starting language", "proposed",
              [find_aid("class_priest", "GATES", "lang_primordial", "known language")],
              "DEC-2026-0148 Q4: Primordial alternative starting language.")
    add_entry("cl025", "cl025", P_P, [13], A["cl025"][1]["effect"], "represented",
              [find_aid("class_priest", "GATES", "spell_turn_undead")],
              "Preserved L175 Turn Undead access.")
    add_entry("cl026", "cl026", P_P, [13], A["cl026"][1]["effect"], "represented",
              [find_aid("spell_turn_undead", "EXCLUDED_FROM", "tbl_priest_spells_known")],
              "Preserved L1449 exclusion from Priest spells known count.")
    add_entry("cl027_deity", "cl027", P_P, [15], "Priest class gates deity selection", "represented",
              [find_aid("class_priest", "GATES", "sys_deity")],
              "Preserved L176 deity selection.")
    add_entry("cl027_align", "cl027", P_P, [15], "Alignment constrains chosen deity", "represented",
              [find_aid("sys_alignment", "CONSTRAINS", "sys_deity")],
              "Preserved L1486 matching alignment constraint.")
    add_entry("cl028_gate", "cl028", P_P, [15], "Priest class supplies a starting holy symbol for chosen deity", "proposed",
              [find_aid("class_priest", "GATES", "item_holy_symbol", "class equipment")],
              "DEC-2026-0148 Q3: registers item_holy_symbol ('Holy Symbol') supplied by Priest class.")
    add_entry("cl028_slot", "cl028", P_P, [15], "Starting holy symbol takes up no gear slots", "proposed",
              [find_aid("item_holy_symbol", "EXCLUDED_FROM", "rule_gear_capacity", "slot occupancy")],
              "DEC-2026-0148 Q3: conditional slot exemption limited to the starting holy symbol.")
    add_entry("cl029_gate", "cl029", P_P, [17, 23], "Priest class gates casting priest spells", "represented",
              [find_aid("class_priest", "GATES", "spell_priest_spells")],
              "Preserved L174 priest spellcasting access.")
    add_entry("cl029_res", "cl029", P_P, [17, 23], "Priest spells resolve via spellcasting check", "represented",
              [find_aid("spell_priest_spells", "RESOLVED_BY", "rule_spellcasting_check")],
              "Preserved L1358 spellcasting resolution.")
    add_entry("cl030", "cl030", P_P, [19], A["cl030"][1]["effect"], "represented",
              [find_aid("class_priest", "GATES", "tbl_priest_spells_known")],
              "Preserved L177 Priest Spells Known table applicability (level 1 starting two tier-1 spells).")
    add_entry("cl031", "cl031", P_P, [21], A["cl031"][1]["effect"], "represented",
              [find_aid("exp_level", "FEEDS_INTO", "tbl_priest_spells_known")],
              "Preserved L266 level progression feeding Priest Spells Known.")
    add_entry("cl032", "cl032", P_P, [25, 27, 28], A["cl032"][1]["effect"], "represented",
              [find_aid("rule_talent_roll", "RESOLVED_BY", "tbl_priest_talents")],
              "Preserved L1046 Priest Talents Table resolution.")
    add_entry("cl033_adv", "cl033", P_P, [29], "Advantage mechanic feeds Priest chosen-spell casting talent", "proposed",
              [find_aid("rule_advantage", "FEEDS_INTO", "tbl_priest_talents", "chosen spell advantage")],
              "DEC-2026-0148 Q1: explicit rule_advantage dependency.")
    add_entry("cl033_chk", "cl033", P_P, [29], "Priest talent 2 modifies spellcasting check for chosen spell", "represented",
              [find_aid("tbl_priest_talents", "MODIFIES", "rule_spellcasting_check", "chosen spell")],
              "Preserved L1634 chosen-spell advantage effect.")
    add_entry("cl034", "cl034", P_P, [30], A["cl034"][1]["effect"], "represented",
              [find_aid("tbl_priest_talents", "MODIFIES", "cbt_attack_roll")],
              "Preserved L1633 melee or ranged attack bonus.")
    add_entry("cl035", "cl035", P_P, [31], A["cl035"][1]["effect"], "represented",
              [find_aid("tbl_priest_talents", "MODIFIES", "rule_spellcasting_check", "priest checks")],
              "Preserved L1635 priest spellcasting check bonus.")
    add_entry("cl036_str", "cl036", P_P, [32], "Priest talent 10-11 increases Strength when chosen", "represented",
              [find_aid("tbl_priest_talents", "MODIFIES", "abil_strength")],
              "Preserved L1631 Strength increase.")
    add_entry("cl036_wis", "cl036", P_P, [32], "Priest talent 10-11 increases Wisdom when chosen", "represented",
              [find_aid("tbl_priest_talents", "MODIFIES", "abil_wisdom")],
              "Preserved L1632 Wisdom increase.")
    add_entry("cl037", "cl037", P_P, [33], A["cl037"][1]["effect"], "represented",
              [find_aid("rule_talent_roll", "RESOLVED_BY", "tbl_priest_talents")],
              "DEC-2026-0148 Q4: final talent choice preserved at existing table grain (L1046).")
    add_entry("cl038", "cl038", P_P, [35, 37, 38], A["cl038"][1]["effect"], "excluded", [],
              "Table heading and column headers introduce no separate effect beyond table assertions.", reason="nonmechanical")
    add_entry("cl039", "cl039", P_P, [39, 40, 41, 42, 43, 44, 45, 46, 47, 48], A["cl039"][1]["effect"], "represented",
              [find_aid("tbl_priest_spells_known", "CONSTRAINS", "spell_priest_spells")],
              "Preserved L1630 Priest spells-known count constraint; numeric tier cells stay in table.")

    # --- THIEF CLASS (cl040..cl059) ---
    add_entry("cl040", "cl040", P_T, [1], A["cl040"][1]["effect"], "excluded", [],
              "Section heading introduces no mechanical effect.", reason="nonmechanical")
    add_entry("cl041", "cl041", P_T, [3], A["cl041"][1]["effect"], "excluded", [],
              "Class flavor prose.", reason="nonmechanical")
    add_entry("cl042", "cl042", P_T, [5], A["cl042"][1]["effect"], "proposed",
              [find_aid("class_thief", "CONSTRAINS", "item_weapon", "permitted weapons")],
              "DEC-2026-0148 Q2: Thief weapon permission constraint; restricted weapon list stays in source.")
    add_entry("cl043", "cl043", P_T, [7], A["cl043"][1]["effect"], "represented",
              [find_aid("class_thief", "CONSTRAINS", "item_armor", "permitted armor")],
              "Preserved L194 Thief armor constraint; leather/mithral chainmail list stays in source.")
    add_entry("cl044", "cl044", P_T, [9], A["cl044"][1]["effect"], "represented",
              [find_aid("class_thief", "FEEDS_INTO", "rule_hit_points", "hit dice")],
              "Preserved L195 Thief hit dice dependency; 1d4 remains numeric prose.")
    add_entry("cl045_gate", "cl045", P_T, [11], "Thief class gates Backstab feature", "represented",
              [find_aid("class_thief", "GATES", "abil_backstab")],
              "Preserved L196 Backstab access.")
    add_entry("cl045_hit", "cl045", P_T, [11], "Qualifying attack roll hit gates Backstab against unaware creature", "proposed",
              [find_aid("cbt_attack_roll", "GATES", "abil_backstab", "qualifying hit")],
              "DEC-2026-0148 Q1: explicit attack-hit prerequisite for Backstab.")
    add_entry("cl045_dmg", "cl045", P_T, [11], "Backstab adds extra weapon damage dice (reaching rule_damage via L144)", "represented",
              [find_aid("abil_backstab", "MODIFIES", "cbt_damage_roll", "extra weapon dice"), l144_damage],
              "Preserved L4 -> L144 (SD p. 89 DAMAGE) two-step path; no direct rule_damage shortcut.",
              remove="abil_backstab", affected="rule_damage")
    add_entry("cl046", "cl046", P_T, [11], A["cl046"][1]["effect"], "represented",
              [find_aid("exp_level", "FEEDS_INTO", "abil_backstab", "damage dice")],
              "Preserved L247 level scaling; half-level rounding stays numeric prose.")
    add_entry("cl047_feat", "cl047", P_T, [13], "Thief class gates Thievery feature", "represented",
              [find_aid("class_thief", "GATES", "abil_thievery")],
              "Preserved L197 Thievery access.")
    add_entry("cl047_gate", "cl047", P_T, [13], "Thievery supplies secreted Thieves\u2019 Tools", "proposed",
              [find_aid("abil_thievery", "GATES", "item_thieves_tools", "class equipment")],
              "DEC-2026-0148 Q3: registers item_thieves_tools ('Thieves\u2019 Tools') as one kit supplied by Thievery.")
    add_entry("cl047_slot", "cl047", P_T, [13], "Secreted Thieves\u2019 Tools take up no gear slots", "proposed",
              [find_aid("item_thieves_tools", "EXCLUDED_FROM", "rule_gear_capacity", "slot occupancy")],
              "DEC-2026-0148 Q3: conditional slot exemption limited to secreted tools of the trade.")
    add_entry("cl048_adv", "cl048", P_T, [15], "Advantage mechanic feeds Thievery trained checks", "proposed",
              [find_aid("rule_advantage", "FEEDS_INTO", "abil_thievery", "trained task advantage")],
              "DEC-2026-0148 Q1: explicit rule_advantage dependency.")
    add_entry("cl048_chk", "cl048", P_T, [15], "Thievery modifies checks for trained thieving tasks", "represented",
              [find_aid("abil_thievery", "MODIFIES", "rule_check", "trained tasks")],
              "Preserved L84 general associated check advantage.")
    add_entry("cl049", "cl049", P_T, [17], A["cl049"][1]["effect"], "proposed",
              [find_aid("abil_thievery", "MODIFIES", "rule_climbing", "trained check advantage")],
              "DEC-2026-0148 Q1: explicit climbing check advantage.")
    add_entry("cl050", "cl050", P_T, [18], A["cl050"][1]["effect"], "proposed",
              [find_aid("abil_thievery", "MODIFIES", "rule_hiding_and_sneaking", "trained check advantage")],
              "DEC-2026-0148 Q1: explicit sneaking and hiding check advantage.")
    add_entry("cl051", "cl051", P_T, [19], A["cl051"][1]["effect"], "represented",
              [find_aid("abil_thievery", "MODIFIES", "rule_check", "trained tasks")],
              "Covered by preserved L84 associated-task check advantage (no dedicated disguise rule node).")
    add_entry("cl052", "cl052", P_T, [20], A["cl052"][1]["effect"], "proposed",
              [find_aid("abil_thievery", "MODIFIES", "rule_traps", "trained check advantage")],
              "DEC-2026-0148 Q1: advantage on trap checks when required; preserves L198 and automatic discovery.")
    add_entry("cl053", "cl053", P_T, [21], A["cl053"][1]["effect"], "represented",
              [find_aid("abil_thievery", "MODIFIES", "rule_check", "trained tasks")],
              "Covered by preserved L84 associated-task check advantage (picking pockets and opening locks).")
    add_entry("cl054", "cl054", P_T, [23, 25, 26], A["cl054"][1]["effect"], "represented",
              [find_aid("rule_talent_roll", "RESOLVED_BY", "tbl_thief_talents")],
              "Preserved L1050 Thief Talents Table resolution.")
    add_entry("cl055_adv", "cl055", P_T, [27], "Advantage mechanic feeds Thief initiative talent", "proposed",
              [find_aid("rule_advantage", "FEEDS_INTO", "tbl_thief_talents", "initiative advantage")],
              "DEC-2026-0148 Q1: explicit rule_advantage dependency.")
    add_entry("cl055_init", "cl055", P_T, [27], "Thief talent 2 grants advantage on initiative rolls", "represented",
              [find_aid("tbl_thief_talents", "MODIFIES", "cbt_initiative", "initiative advantage")],
              "Preserved L1687 unchanged per DEC-2026-0148 Q4.")
    add_entry("cl055_dup", "cl055", P_T, [27], "Duplicate Thief initiative advantage talent rerolls instead of stacking", "proposed",
              [find_aid("tbl_thief_talents", "OVERRIDES", "rule_talent_roll", "duplicate reroll")],
              "DEC-2026-0148 Q4: explicit non-stacking reroll exception distinct from L1687.")
    add_entry("cl056", "cl056", P_T, [28], A["cl056"][1]["effect"], "represented",
              [find_aid("tbl_thief_talents", "MODIFIES", "abil_backstab")],
              "Preserved L1682 Backstab extra damage die talent.")
    add_entry("cl057_str", "cl057", P_T, [29], "Thief talent 6-9 increases Strength when chosen", "represented",
              [find_aid("tbl_thief_talents", "MODIFIES", "abil_strength")],
              "Preserved L1685 Strength increase.")
    add_entry("cl057_dex", "cl057", P_T, [29], "Thief talent 6-9 increases Dexterity when chosen", "represented",
              [find_aid("tbl_thief_talents", "MODIFIES", "abil_dexterity")],
              "Preserved L1684 Dexterity increase.")
    add_entry("cl057_cha", "cl057", P_T, [29], "Thief talent 6-9 increases Charisma when chosen", "represented",
              [find_aid("tbl_thief_talents", "MODIFIES", "abil_charisma")],
              "Preserved L1683 Charisma increase.")
    add_entry("cl058", "cl058", P_T, [30], A["cl058"][1]["effect"], "represented",
              [find_aid("tbl_thief_talents", "MODIFIES", "cbt_attack_roll")],
              "Preserved L1686 melee and ranged attack bonus.")
    add_entry("cl059", "cl059", P_T, [31], A["cl059"][1]["effect"], "represented",
              [find_aid("rule_talent_roll", "RESOLVED_BY", "tbl_thief_talents")],
              "DEC-2026-0148 Q4: final talent choice preserved at existing table grain (L1050).")

    # --- WIZARD CLASS (cl060..cl079) ---
    add_entry("cl060", "cl060", P_W, [1], A["cl060"][1]["effect"], "excluded", [],
              "Section heading introduces no mechanical effect.", reason="nonmechanical")
    add_entry("cl061", "cl061", P_W, [3], A["cl061"][1]["effect"], "excluded", [],
              "Class flavor prose.", reason="nonmechanical")
    add_entry("cl062", "cl062", P_W, [5], A["cl062"][1]["effect"], "proposed",
              [find_aid("class_wizard", "CONSTRAINS", "item_weapon", "permitted weapons")],
              "DEC-2026-0148 Q2: Wizard weapon permission constraint; restricted list (dagger, staff) stays in source.")
    add_entry("cl063", "cl063", P_W, [7], A["cl063"][1]["effect"], "represented",
              [find_aid("class_wizard", "CONSTRAINS", "item_armor", "permitted armor")],
              "Preserved L211 Wizard armor constraint (none).")
    add_entry("cl064", "cl064", P_W, [9], A["cl064"][1]["effect"], "represented",
              [find_aid("class_wizard", "FEEDS_INTO", "rule_hit_points", "hit dice")],
              "Preserved L212 Wizard hit dice dependency; 1d4 remains numeric prose.")
    add_entry("cl065", "cl065", P_W, [11], A["cl065"][1]["effect"], "represented",
              [find_aid("class_wizard", "FEEDS_INTO", "sys_language")],
              "Preserved L213 starting languages; DEC-2026-0148 Q4 keeps wizard language categories unexpanded.")
    add_entry("cl066_gate", "cl066", P_W, [13], "Wizard class gates Learning Spells feature", "represented",
              [find_aid("class_wizard", "GATES", "abil_learning_spells")],
              "Preserved L214 Learning Spells access.")
    add_entry("cl066_int", "cl066", P_W, [13], "Intelligence feeds the Learning Spells check", "represented",
              [find_aid("abil_intelligence", "FEEDS_INTO", "rule_check", "learning check")],
              "Preserved L46 Intelligence check input.")
    add_entry("cl066_chk", "cl066", P_W, [13], "Passing the check gates Learning Spells success", "represented",
              [find_aid("rule_check", "GATES", "abil_learning_spells", "learning success")],
              "Preserved L758 check success gate (DC 15 bridged via L789; 1-day study in prose).")
    add_entry("cl066_wiz", "cl066", P_W, [13], "Learning Spells permanently grants access to a wizard spell", "proposed",
              [find_aid("abil_learning_spells", "FEEDS_INTO", "spell_wizard_spells", "permanent spell access")],
              "DEC-2026-0148 Q1: explicit permanent wizard spell access output.")
    add_entry("cl067", "cl067", P_W, [15], A["cl067"][1]["effect"], "represented",
              [find_aid("abil_learning_spells", "CONSUMES", "item_spell_scroll")],
              "Preserved L55 scroll expenditure on either success or failure.")
    add_entry("cl068", "cl068", P_W, [17], A["cl068"][1]["effect"], "represented",
              [find_aid("abil_learning_spells", "EXCLUDED_FROM", "tbl_wizard_spells_known")],
              "Preserved L56 exclusion from Wizard Spells Known count.")
    add_entry("cl069_gate", "cl069", P_W, [19, 25], "Wizard class gates casting wizard spells", "represented",
              [find_aid("class_wizard", "GATES", "spell_wizard_spells")],
              "Preserved L221 wizard spellcasting access.")
    add_entry("cl069_res", "cl069", P_W, [19, 25], "Wizard spells resolve via spellcasting check", "represented",
              [find_aid("spell_wizard_spells", "RESOLVED_BY", "rule_spellcasting_check")],
              "Preserved L1472 spellcasting resolution.")
    add_entry("cl070", "cl070", P_W, [21], A["cl070"][1]["effect"], "represented",
              [find_aid("class_wizard", "GATES", "tbl_wizard_spells_known")],
              "Preserved L222 Wizard Spells Known table applicability (level 1 starting three tier-1 spells).")
    add_entry("cl071", "cl071", P_W, [23], A["cl071"][1]["effect"], "represented",
              [find_aid("exp_level", "FEEDS_INTO", "tbl_wizard_spells_known")],
              "Preserved L275 level progression feeding Wizard Spells Known.")
    add_entry("cl072", "cl072", P_W, [27, 29, 30], A["cl072"][1]["effect"], "excluded", [],
              "Table heading and column headers introduce no separate effect beyond table assertions.", reason="nonmechanical")
    add_entry("cl073", "cl073", P_W, [31, 32, 33, 34, 35, 36, 37, 38, 39, 40], A["cl073"][1]["effect"], "represented",
              [find_aid("tbl_wizard_spells_known", "CONSTRAINS", "spell_wizard_spells")],
              "Preserved L1713 Wizard spells-known count constraint; numeric tier cells stay in table.")
    add_entry("cl074", "cl074", P_W, [42, 44, 45], A["cl074"][1]["effect"], "represented",
              [find_aid("rule_talent_roll", "RESOLVED_BY", "tbl_wizard_talents")],
              "Preserved L1053 Wizard Talents Table resolution.")
    add_entry("cl075", "cl075", P_W, [46], A["cl075"][1]["effect"], "represented",
              [find_aid("tbl_wizard_talents", "GATES", "item_magic_item")],
              "Preserved L1714 random magic item creation (pg. 282 bridged via L441).")
    add_entry("cl076_int", "cl076", P_W, [47], "Wizard talent 3-7 increases Intelligence when that branch is chosen", "represented",
              [find_aid("tbl_wizard_talents", "MODIFIES", "abil_intelligence")],
              "Preserved L1715 Intelligence increase.")
    add_entry("cl076_chk", "cl076", P_W, [47], "Wizard talent 3-7 increases wizard spellcasting checks when that branch is chosen", "represented",
              [find_aid("tbl_wizard_talents", "MODIFIES", "rule_spellcasting_check", "wizard checks")],
              "Preserved L1717 wizard spellcasting bonus.")
    add_entry("cl077_adv", "cl077", P_W, [48], "Advantage mechanic feeds Wizard chosen-spell casting talent", "proposed",
              [find_aid("rule_advantage", "FEEDS_INTO", "tbl_wizard_talents", "chosen spell advantage")],
              "DEC-2026-0148 Q1: explicit rule_advantage dependency.")
    add_entry("cl077_chk", "cl077", P_W, [48], "Wizard talent 8-9 modifies spellcasting check for chosen spell", "represented",
              [find_aid("tbl_wizard_talents", "MODIFIES", "rule_spellcasting_check", "chosen spell")],
              "Preserved L1716 chosen-spell advantage effect.")
    add_entry("cl078", "cl078", P_W, [49], A["cl078"][1]["effect"], "represented",
              [find_aid("tbl_wizard_talents", "MODIFIES", "tbl_wizard_spells_known")],
              "Preserved L1718 additional wizard spell known.")
    add_entry("cl079", "cl079", P_W, [50], A["cl079"][1]["effect"], "represented",
              [find_aid("rule_talent_roll", "RESOLVED_BY", "tbl_wizard_talents")],
              "DEC-2026-0148 Q4: final talent choice preserved at existing table grain (L1053).")

    require(covered_ids == set(A), ("Uncovered Analyst findings", set(A) - covered_ids))
    # Verify all 69 preserved + 26 added = 95 direct scoped assertions are covered
    scoped_direct = {a for a, rec in links_by_aid.items() if rec["passage_id"] in SCOPED_PIDS}
    require(len(scoped_direct) == 95 and scoped_direct == referenced_direct, (len(scoped_direct), scoped_direct ^ referenced_direct))
    for rt in removal_tests:
        require(links_by_aid[rt["references"][0]]["passage_id"] == rt["passage_id"], ("Removal test not directly cited", rt))
    return entries, removal_tests


def verify_semantics_and_unrestricted_retrieval(doc, edges, links_list, evidence_records, all_passages):
    """Verify all DEC-2026-0148 Q1-Q4 semantic boundaries, 450 unrestricted queries (30 x 15), and 780 endpoint checks."""
    by_aid = {aid(e): e for e in edges}
    links_by_aid = {l["assertion_id"]: l for l in links_list}

    new_refs = []
    for a in doc["canonical_migration"]["additions"]:
        ref = a["assertion_id"]
        require(ref in by_aid and ref in links_by_aid, ("Missing addition or link", ref))
        link = links_by_aid[ref]
        require(
            link["passage_id"] == a["target_passage_id"]
            and link["match_status"] in ("exact_page_section", "exact_page_embedded")
            and not link.get("citation_defect")
            and not link.get("semantic_warning"),
            ("Bad link on new addition", ref, link),
        )
        new_refs.append(ref)

    # Q1: no direct rule_damage shortcuts; both L4 and L86 reach rule_damage via L144
    for feat in ("abil_backstab", "abil_weapon_mastery"):
        require(not any(e["source_id"] == feat and e["target_id"] == "rule_damage" for e in edges), ("Forbidden damage shortcut", feat))
    require(
        any(e["source_id"] == "abil_backstab" and e["target_id"] == "cbt_damage_roll" for e in edges)
        and any(e["source_id"] == "abil_weapon_mastery" and e["target_id"] == "cbt_damage_roll" for e in edges)
        and any(e["source_id"] == "cbt_damage_roll" and e["edge_type"] == "FEEDS_INTO" and e["target_id"] == "rule_damage" for e in edges),
        "L4/L86 -> L144 damage bridges missing",
    )
    # Q1: Grit accepts only Strength and Dexterity (not other stats); L198 preserved
    grit_stats = sorted(e["source_id"] for e in edges if e["target_id"] == "abil_grit" and e["edge_type"] == "FEEDS_INTO" and e["source_id"].startswith("abil_"))
    require(grit_stats == ["abil_dexterity", "abil_strength"], grit_stats)
    require(any(e["source_id"] == "class_thief" and e["edge_type"] == "GATES" and e["target_id"] == "rule_traps" for e in edges), "L198 missing")

    # Q2: all 4 Core classes constrain item_weapon; no per-weapon edges from the 4 class passages; L572 & L2035 preserved
    cls_weap = sorted(e["source_id"] for e in edges if e["edge_type"] == "CONSTRAINS" and e["target_id"] == "item_weapon" and e["source_id"].startswith("class_"))
    require(cls_weap == ["class_fighter", "class_priest", "class_thief", "class_wizard"], cls_weap)
    for ref, rec in links_by_aid.items():
        if rec["passage_id"] in SCOPED_PIDS:
            e = by_aid[ref]
            require(not e["target_id"].startswith("weapon_") and not e["source_id"].startswith("weapon_"), ("Unexpected per-weapon edge on class passage", e))
    require(any(e["source_id"] == "item_shield" and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_armor" for e in edges), "L572 missing")
    require(any(e["source_id"] == "sys_class" and e["edge_type"] == "CONSTRAINS" and e["target_id"] == "item_weapon" for e in edges), "L2035 missing")

    # Q3: no Basic Gear classification on item_holy_symbol / item_thieves_tools; no spell gates on holy symbol yet
    for eq in NEW_NODE_IDS:
        require(not any(e["source_id"] == eq and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_gear" for e in edges), ("Unexpected Basic Gear classification", eq))
    require(
        not any(e["source_id"] == "item_holy_symbol" and e["target_id"] in ("spell_turn_undead", "spell_rebuke_unholy") for e in edges),
        "Holy symbol spell gates belong in separate follow-up packet",
    )

    # Q4: Priest 3 alternative languages + L171 preserved; L1687 preserved + separate OVERRIDES duplicate reroll only on tbl_thief_talents
    priest_langs = sorted(e["target_id"] for e in edges if e["source_id"] == "class_priest" and e["edge_type"] == "GATES" and e["target_id"].startswith("lang_"))
    require(priest_langs == ["lang_celestial", "lang_diabolic", "lang_primordial"], priest_langs)
    require(any(e["source_id"] == "class_priest" and e["edge_type"] == "FEEDS_INTO" and e["target_id"] == "sys_language" for e in edges), "L171 missing")
    require(
        any(e["source_id"] == "tbl_thief_talents" and e["edge_type"] == "MODIFIES" and e["target_id"] == "cbt_initiative" and e["condition"] == "" for e in edges),
        "L1687 modified or missing",
    )
    dup_overrides = [e for e in edges if e["edge_type"] == "OVERRIDES" and e["target_id"] == "rule_talent_roll"]
    require(
        len(dup_overrides) == 1
        and dup_overrides[0]["source_id"] == "tbl_thief_talents"
        and dup_overrides[0]["supersession_basis"] == "explicit_replacement",
        dup_overrides,
    )
    require(not any("item_house_ale" in (e["source_id"], e["target_id"]) for e in edges), "item_house_ale activated")

    # Unrestricted retrieval: 30 affected endpoints x 15 book combinations = 450 queries; 26 x 2 x 15 = 780 added endpoint checks
    affected_30 = sorted(doc["canonical_migration"]["expected_registry_degree_changes"])
    require(len(affected_30) == 30, len(affected_30))
    combos = [combo for r in range(1, 5) for combo in itertools.combinations(retrieval.BOOKS, r)]
    require(len(combos) == 15, len(combos))

    scoped_cache = {}
    queries = 0
    for nid in affected_30:
        incident_sd = {aid(e) for e in edges if e["book"] == "SD" and nid in (e["source_id"], e["target_id"])}
        for combo in combos:
            res = retrieval.scoped_node_evidence(edges, links_list, evidence_records, all_passages, nid, combo)
            queries += 1
            got = set(res["assertions"])
            scoped_cache[(nid, combo)] = got
            if "SD" in combo:
                require(incident_sd.issubset(got), (nid, combo, incident_sd - got))
            else:
                require(incident_sd.isdisjoint(got), (nid, combo, incident_sd & got))

    endpoint_checks = 0
    for combo in combos:
        sd_on = "SD" in combo
        for ref in new_refs:
            e = by_aid[ref]
            for ep in (e["source_id"], e["target_id"]):
                got = scoped_cache[(ep, combo)]
                require((ref in got) == sd_on, (combo, ref, ep))
                endpoint_checks += 1

    require(queries == 450 and endpoint_checks == 780, (queries, endpoint_checks))
    return dict(
        new_additions_verified=26,
        ordinary_additions_verified=22,
        pending_additions_verified=4,
        affected_endpoints_verified=30,
        book_combinations_verified=15,
        unrestricted_scoped_queries_passed=queries,
        endpoint_checks_verified=endpoint_checks,
        damage_two_step_paths_verified=2,
        registered_nodes_verified=list(NEW_NODE_IDS),
        activated_nodes_verified=list(ACTIVATED_IDS),
        house_ale_degree_zero_preserved=True,
    )


def _verify_staged_importer(temp, graph, shared):
    import types
    rag_dir = str(ROOT / "local-rag")
    if rag_dir not in sys.path:
        sys.path.insert(0, rag_dir)
    injected = "ladybug" not in sys.modules
    try:
        import build_database as bd
    except ModuleNotFoundError as exc:
        if exc.name != "ladybug":
            raise
        sys.modules["ladybug"] = types.ModuleType("ladybug")
        import build_database as bd
    finally:
        if injected and "ladybug" in sys.modules and getattr(sys.modules["ladybug"], "__file__", None) is None:
            sys.modules.pop("ladybug", None)
    all_passages, links_list = [], []
    for code in retrieval.BOOKS:
        folder = temp / BOOKS / code.lower() / "jsonl"
        all_passages.extend(json.loads(l) for l in (folder / "passages.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
        links_list.extend(json.loads(l) for l in (folder / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
    reg = yaml.safe_load((ROOT / SD / "registries/books.yaml").read_bytes())
    books = [b for b in reg["books"] if b["citation_code"] in retrieval.BOOKS]
    plan_obj = bd.project(graph.to_graph_json()["nodes"], graph.edges, books, all_passages, links_list, shared, {})
    counts = {k: len(v) for k, v in plan_obj.rows.items()}
    citation_defects = sum(bool(row["citation_defect"]) for row in plan_obj.rows["Assertion"])
    semantic_warnings = sum(bool(row["semantic_warning"]) for row in plan_obj.rows["Assertion"])
    entity_ids = {row["id"] for row in plan_obj.rows["Entity"]}
    require(
        counts["Assertion"] == 2161
        and counts["CITATION"] == 2161
        and counts["Entity"] == 783
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 269
        and (set(NEW_NODE_IDS) | set(ACTIVATED_IDS)).issubset(entity_ids)
        and "item_house_ale" not in entity_ids
        and citation_defects == 0
        and semantic_warnings == 0,
        (counts, citation_defects, semantic_warnings),
    )
    return dict(sorted(counts.items()), citation_defects=citation_defects, semantic_warnings=semantic_warnings)


def stage(graph, registry, release, ops, doc, inv):
    """Project all 13 release files in an isolated temporary directory and verify every invariant."""
    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec

    with TemporaryDirectory(prefix="sd0148-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        for book in ("sd", "cs1", "cs2", "cs3"):
            shutil.copytree(ROOT / BOOKS / book, temp / BOOKS / book, symlinks=True)
        paths = CanonicalPaths(temp, "shadowdark")
        registry.save(paths.registry)
        graph.save(paths)
        check_serialization(paths.edges, ops)

        export = graph.to_graph_json()
        for key, name in (("nodes", "node-1.3"), ("edges", "edge")):
            schema = jsonschema.Draft202012Validator(
                json.loads((ROOT / f"schemas/shadowdark/graph/{name}.schema.json").read_bytes())
            )
            for rec in export[key]:
                schema.validate(rec)

        vocab = vocabulary.load_vocabulary(temp, "shadowdark")
        profile = yaml.safe_load((temp / SD / "profiles/roles.yaml").read_bytes())
        general = set(json.loads((temp / SD / "registries/general_rules.json").read_bytes()))
        res = invariants.check(
            graph.edges, graph.nodes, vocab.prefixes, general,
            list(graph.edges[0]), vocabulary=vocab,
        )
        invariants.check_derived_state(
            graph.edges, graph.nodes, profile.get("thresholds") or {}, res,
            tier2_enabled=bool(profile.get("tier2")),
        )
        require(res.ok, [f.as_dict() for f in res.findings[:5]])

        stats, links_by_aid, links_list, all_passages = {}, {}, [], []
        for code in retrieval.BOOKS:
            book = code.lower()
            folder = temp / BOOKS / book
            dest = folder / "jsonl"
            link_edges.link_book_edges(
                book, paths.edges, dest / "passages.jsonl",
                dest / "edge_passage_links.jsonl", dest / "edge_link_report.json",
                source_dir=folder / "packets/incoming",
            )
            rep = json.loads((dest / "edge_link_report.json").read_bytes())["summary"]
            stats[code] = rep
            require(
                rep["citation_defects"] == 0
                and rep["source_conflicts"] == 0
                and rep["semantic_warnings"] == 0
                and rep["unresolved_edges"] == 0
                and rep["multi_passage_shared_edges"] == 0
                and "exact_page_entity_match" not in rep["by_match_status"],
                (code, rep),
            )
            for line in (dest / "passages.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    all_passages.append(json.loads(line))
            for line in (dest / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    links_list.append(rec)
                    links_by_aid[rec["assertion_id"]] = rec

        require(stats["SD"]["total_edges"] == 1571 and len(links_list) == 2161, (stats["SD"], len(links_list)))
        for old_aid, old_rec in prior_links.items():
            require(links_by_aid.get(old_aid) == old_rec, ("Prior link drifted", old_aid))

        ev_path = temp / SD / "cross-book/assertion_evidence.jsonl"
        old_ev = [json.loads(l) for l in (ROOT / SD / "cross-book/assertion_evidence.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        with patch.object(retrieval, "ROOT", temp), patch.object(retrieval, "RULESET", temp / SD), patch.object(retrieval, "EVIDENCE", ev_path):
            ev_edges, shared = retrieval._snapshot(
                include_shared_duration=True,
                require_post_split=True,
                include_supplement_spell_lists=True,
            )
            require(ev_edges == graph.edges and len(shared) == 269, (len(ev_edges), len(shared)))
            pub_sha = shared[0]["snapshot_sha256"]
            require([dict(r, snapshot_sha256=pub_sha) for r in old_ev] == shared, "Evidence changed beyond snapshot_sha256")
            ev_path.write_bytes(retrieval._serialize(shared).encode("utf-8"))
            verified_edges, verified_ev = retrieval.verified_snapshot()
            require(verified_edges == graph.edges and verified_ev == shared, "Staged retrieval snapshot check failed")

        sem_summary = verify_semantics_and_unrestricted_retrieval(doc, graph.edges, links_list, shared, all_passages)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        findings, removal_tests = build_coverage_entries(graph.edges, links_by_aid, inv)

        audit, ok = ma.scan(temp, "shadowdark", set(SCOPED_PIDS))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(ok and not audit["citation_failures"] and audit["assertions"] == 2161, "Staged mechanical_audit failed")

        projected_hashes = {rel: digest((temp / rel).read_bytes()) for rel in sorted(release)}
        return projected_hashes, stats, audit, pub_sha, len(shared), sem_summary, importer_summary, findings, removal_tests


def project():
    doc, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    validate_book_sources(sources, pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, baseline, registry, lookup)
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"])
    degrees = rebuild(graph, registry, doc)
    (
        hashes, stats, audit, publication, ev_count,
        sem_summary, importer_summary, findings, removal_tests,
    ) = stage(graph, registry, release, ops, doc, inv)
    require(hashes[EDGE] == EXPECTED_EDGES_SHA, ("Projected edges hash mismatch", hashes[EDGE]))
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    fields = csv_fields(ops)
    return dict(
        gup_id=GID,
        lineage_id=LINEAGE,
        authority=[KEY],
        decision_inputs=[dict(id=KEY, path=str(DEC), checksum=PIN)],
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        edge_csv_checksum=fields["edge_csv_checksum"],
        execution_order=["append_1_to_22_including_lang_celestial", "register_2_and_append_23_to_26"],
        new_nodes=list(NEW_NODE_IDS),
        node_proposals=ops["node_proposals"],
        registered_activations=ops["activations"],
        affected_endpoints=degrees,
        projected_assertions=2161,
        preserved_assertions=2135,
        updates_count=0,
        ordinary_additions_count=22,
        pending_additions_count=4,
        removals_count=0,
        projected_nodes=783,
        projected_registry_rows=1073,
        projected_evidence_records=ev_count,
        projected_files=hashes,
        projected_publication=publication,
        links=stats,
        semantics_and_unrestricted_retrieval=sem_summary,
        staged_importer_counts=importer_summary,
        candidate_review=audit,
        analyst_evidence=doc["mechanical_coverage"],
        scope_adjustment_note=REFINEMENT_NOTE,
        mechanical_coverage=findings,
        expected_removal_tests=removal_tests,
    )


def outputs(projection, tests):
    require(
        tests["ran"] and tests["passed"] and tests["tests"] > tests["skipped"]
        and not tests["errors"] and not tests["failures"],
        "Builder suite failed",
    )
    ops, pins = projection["operations"], projection["inputs"]
    validate_book_sources(projection["book_sources"], pins)
    evidence = json_bytes(projection)
    proj_ref = dict(path=str(PROJ), checksum=digest(evidence))
    env = dict(
        schema_version="1.0",
        ruleset_id="shadowdark",
        book_id="sd",
        source_id="sd-steward-intake",
        packet_id="cross-packet",
        constitution_version="1.12",
        revision=1,
        supersedes=None,
    )
    prov = dict(
        builder_tool=TOOL_NAME,
        builder_version=TOOL_VERSION,
        test_result=tests,
        decision_inputs=projection["decision_inputs"],
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=pins[str(BASE)],
        canonical_source=EDGE,
        canonical_checksum=pins[EDGE],
        canonical_rows_read=2135,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1071,
        book_sources=projection["book_sources"],
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=IDENTITY_REDIRECTS_PIN,
    )
    fields = csv_fields(ops)
    report = json_bytes(dict(
        **env,
        gup_id=GID,
        authority=[KEY],
        test_result=tests,
        findings=[],
        inputs=pins,
        input_provenance=prov,
        projection_evidence=proj_ref,
        projected_files=projection["projected_files"],
        projected_evidence_records=269,
        new_nodes=projection["new_nodes"],
        registered_activations=projection["registered_activations"],
        affected_endpoints=projection["affected_endpoints"],
        semantics_and_unrestricted_retrieval=projection["semantics_and_unrestricted_retrieval"],
        staged_importer_counts=projection["staged_importer_counts"],
        candidate_snapshot=projection["candidate_review"]["snapshot"],
        scope_adjustment_note=REFINEMENT_NOTE,
        validation_summary=dict(errors=0, warnings=0),
        **fields,
    ))
    gup = dict(
        **env,
        id=GID,
        artifact_kind="decision_migration",
        status="proposed",
        lineage_id=LINEAGE,
        authority=[KEY],
        provenance=prov,
        approval_ready=True,
        validation_report=str(REPORT),
        validation_report_checksum=digest(report),
        validation_summary=dict(errors=0, warnings=0),
        findings=[],
        unresolved_escalations=[],
        node_changes=dict(
            additions_proposed=projection["node_proposals"],
            activate_registered=projection["registered_activations"],
            relabels=[],
            replacements=[],
        ),
        scope_adjustment_note=REFINEMENT_NOTE,
        mechanical_coverage=projection["mechanical_coverage"],
        mechanical_coverage_evidence=proj_ref,
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=(
                "Review GUP-MIG-DEC-2026-0148-r01 under sole authority [DEC-2026-0148] and Constitution 1.12 "
                "(22 ordinary additions including lang_celestial activation + 4 pending additions on 2 new "
                "equipment registrations item_holy_symbol ['Holy Symbol'] and item_thieves_tools "
                "['Thieves\u2019 Tools'], 0 updates/removals). Reconcile fresh isolated blind reading across "
                "the 4 Core class passages (106 nonblank lines, 79 Analyst findings, 69 preserved + 26 added "
                "direct dependencies + 2 L144 paths), pin registered_activations_verified and both "
                "node_registry_decisions in Review and Approved manifest, verify 450 unrestricted queries, "
                "780 endpoint checks, and bounded isolated replay."
            ),
        ),
    )
    gup.update(fields)
    return [
        Output(ROOT / PROJ, evidence),
        Output(ROOT / CSV, _rows_csv(ops["rows"]).encode("utf-8")),
        Output(ROOT / REPORT, report),
        Output(ROOT / GUP, _dump(gup).encode("utf-8"), artifact_schemas(ROOT, "gup", "shadowdark")),
    ]


def verify_e2e(
    data,
    projection,
    *,
    override_index=None,
    override_node_decisions=None,
    override_node_count=None,
    override_activations=None,
    override_csv_bytes=None,
    stale_registry_degree=None,
    run_replay=True,
):
    """Run real verify_bundle + bounded 0141/0142 validation + isolated temporary replay matching all 4 hashes."""
    gup = yaml.safe_load(data[GUP])
    ops = projection["operations"]
    oi = ops["index"] if override_index is None else override_index
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    used_csv = data[CSV] if override_csv_bytes is None else override_csv_bytes
    node_decisions = (
        _registration_review_stub(ops["node_proposals"])["node_registry_decisions"]
        if override_node_decisions is None
        else override_node_decisions
    )
    node_count = len(node_decisions) if override_node_count is None else override_node_count
    activations = [dict(a) for a in ops["activations"]] if override_activations is None else override_activations

    with TemporaryDirectory(prefix="sd0148-e2e-") as td:
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        shutil.copytree(ROOT / "schemas", temp / "schemas")
        (temp / "build/snapshots").mkdir(parents=True)
        (temp / "build/reports").mkdir(parents=True)
        for rel in (GUP, REPORT):
            (temp / rel).parent.mkdir(parents=True, exist_ok=True)
            (temp / rel).write_bytes(data[rel])

        if stale_registry_degree is not None:
            reg_tmp = Registry.load(CanonicalPaths(temp, "shadowdark").registry)
            nid_t, deg_t = stale_registry_degree
            for e in reg_tmp.rows:
                if e.values["id"] == nid_t:
                    e.values["degree"] = str(deg_t)
            reg_tmp.save(CanonicalPaths(temp, "shadowdark").registry)

        app_dir, rev_dir = temp / ART / "approved", temp / ART / "reviews"
        app_dir.mkdir(parents=True)
        rev_dir.mkdir(parents=True)
        cpath = app_dir / f"APPROVED-{GID}-r01.edges.csv"
        cpath.write_bytes(used_csv)

        rev_id = f"REV-{GID}-r01"
        rev = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.12", revision=1, supersedes=None,
            id=rev_id, status="approved", approval_ready=True,
            overall_disposition="approved", review_contract_version="1.3",
            reviewed_gup=dict(id=GID, path=str(GUP), checksum=digest(data[GUP]), operation_index_checksum=gup["operation_index_checksum"]),
            authority=[KEY],
            registered_activations_verified=activations,
            row_decisions=[
                dict(
                    csv_row=a["csv_row"], ref=a["ref"], disposition="approved",
                    source_ref=a["target_passage_id"], source_line=a["source_line"],
                    page=a["row"]["page"], section=a["row"]["section"], basis="temporary e2e test",
                )
                for a in ops["additions"]
            ],
            node_registry_decisions=node_decisions,
            rejected_edges=[], architectural_escalations=[],
            handoff=dict(next_role="integrator", readiness="ready", blocking_ids=[], reason="temporary e2e test"),
        )
        rpath = rev_dir / f"{rev_id}.yaml"
        rpath.write_text(yaml.safe_dump(rev, sort_keys=False), encoding="utf-8")

        bid = f"APPROVED-{GID}-r01"
        manifest = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.12", revision=1, supersedes=None,
            id=bid, status="approved", lineage_id=LINEAGE, authority=[KEY],
            approves=dict(
                review_id=rev_id, review_checksum=digest(rpath.read_bytes()),
                gup_id=GID, gup_checksum=digest(data[GUP]),
            ),
            components=[
                dict(kind="edges", path=str(cpath.relative_to(temp)), checksum=digest(used_csv)),
                dict(kind="validation", path=str(REPORT), checksum=digest(data[REPORT])),
            ],
            edge_csv_checksum=digest(used_csv),
            operation_index=oi, operation_index_checksum=oi_sha,
            node_operations=dict(count=node_count),
            registered_activations_verified=activations,
            reviewer_checklist=dict(canonical_files_modified=False, registry_files_modified=False, source_files_modified=False),
        )
        mpath = app_dir / f"{bid}.yaml"
        mpath.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")

        bundle = Bundle(
            bundle_id=bid, book_id="sd", manifest_path=mpath, edges_path=cpath,
            review_id=rev_id, review_path=rpath, gup_id=GID, gur_id=None,
            packet_id="cross-packet", constitution_version="1.12", manifest=manifest, review=rev,
        )
        verdict = run_verify_bundle(bundle, temp)
        if not run_replay:
            return verdict, {}

        require(
            all(c.passed for c in verdict.checks) and not verdict.blocking_failures,
            [(c.name, c.detail) for c in verdict.checks if not c.passed],
        )
        csv_rows = list(csv.DictReader(io.StringIO(used_csv.decode("utf-8"))))
        tp = CanonicalPaths(temp, "shadowdark")
        reg = Registry.load(tp.registry)
        validate_dec_0148_activations_and_registrations(reg, manifest, rev, expected_rows=csv_rows)

        g = CanonicalGraph.load(tp)
        g.edges = replay(g.edges, ops, oi, csv_rows)
        rebuild(g, reg, yaml.safe_load((ROOT / DEC).read_bytes()))
        reg.save(tp.registry)
        g.save(tp)
        actual_hashes = {
            EDGE: digest(tp.edges.read_bytes()),
            NODES: digest(tp.nodes.read_bytes()),
            GRAPH_JSON: digest(tp.graph_json.read_bytes()),
            REG: digest(tp.registry.read_bytes()),
        }
        for rel, sha in actual_hashes.items():
            require(sha == projection["projected_files"][rel], ("Isolated replay hash mismatch", rel, sha, projection["projected_files"][rel]))
        return verdict, actual_hashes


def verify_bundle_outputs(files, projection, tests):
    require(len(files) == 4, "Expected 4 bundle components")
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == {PROJ, CSV, REPORT, GUP}, "Component paths mismatch")
    proj_doc = json.loads(data[PROJ])
    rep_doc = json.loads(data[REPORT])
    gup = yaml.safe_load(data[GUP])
    require(
        gup["id"] == GID
        and gup["lineage_id"] == LINEAGE
        and gup["constitution_version"] == "1.12"
        and gup["revision"] == 1
        and gup["supersedes"] is None
        and gup["authority"] == [KEY]
        and "operation_model" not in gup
        and not gup["operation_index"]["updates"]
        and len(gup["operation_index"]["additions"]) == 22
        and len(gup["operation_index"]["pending_additions"]) == 4
        and [p["proposed_id"] for p in gup["node_changes"]["additions_proposed"]] == list(NEW_NODE_IDS)
        and [a["id"] for a in gup["node_changes"]["activate_registered"]] == list(ACTIVATED_IDS),
        "GUP shape drift",
    )
    for bs in (
        proj_doc.get("book_sources"),
        rep_doc.get("input_provenance", {}).get("book_sources"),
        gup.get("provenance", {}).get("book_sources"),
    ):
        validate_book_sources(bs, projection["inputs"])
        require(bs == EXPECTED_BOOK_SOURCES, bs)
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    verify_e2e(data, projection)
    for f in outputs(projection, tests):
        require(f.content == data[f.path.relative_to(ROOT)], f"Nondeterministic component {f.path}")


def finish(projection, tests, create=False):
    files = outputs(projection, tests)
    verify_bundle_outputs(files, projection, tests)
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    forbidden = [ROOT / GUP.with_suffix(s) for s in (".pending.csv", ".nodes.csv", ".blocked.csv")]
    if create:
        preflight_create_only([f.path for f in files] + forbidden, KEY)
        publish(ROOT, files, companions=forbidden, expected_inputs=projection["inputs"])
    require(not any(p.exists() for p in forbidden), "Unexpected companion component")
    for f in files:
        if create or f.path.exists():
            require(f.path.read_bytes() == f.content, f.path)
        print(f.path.relative_to(ROOT), digest(f.content))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    projection = project()
    if args.publish:
        from .cli import run_tests
        tests = run_tests(ROOT / "tooling/builder/tests")
    else:
        tests = json.loads((ROOT / REPORT).read_bytes())["test_result"]
    finish(projection, tests, args.publish)
