"""Build the single CSV-backed SD Core Basic Gear & Caltrops migration plan authorized by DEC-2026-0142.

Generates and publishes four create-only artifacts under sole authority `DEC-2026-0142` against
`INT-20261225-005` under Constitution 1.11:
- `books/shadowdark/sd/artifacts/evidence/DEC-2026-0142/r01/projection.json`
- `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0142-r01.edges.csv` (25 rows: 3 CAS + 6 ordinary + 16 pending)
- `build/reports/GUP-MIG-DEC-2026-0142-r01.validation.json`
- `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0142-r01.yaml`

Operations (Options 1A + 2A + 3A with Architect amendments, single GUP, no DEL companion, 11 new registrations):
- Updates (CSV rows 1-3, identity-changing CAS on L310, L348, L349):
  - L310: item_backpack EXCLUDED_FROM rule_gear_capacity -> condition 'for the first backpack carried'
  - L348: item_caltrops MODIFIES ex_movement -> condition 'for a living creature that steps on them'
  - L349: item_caltrops TRIGGERS rule_damage -> condition 'for a living creature that steps on them'
- Ordinary additions (CSV rows 4-9, existing endpoints only):
  - item_coin/item_lantern/item_torch CLASSIFIED_AS item_gear
  - item_coin EXCLUDED_FROM rule_gear_capacity ('within the initial free coin allowance', numeric-free)
  - rule_advantage FEEDS_INTO item_crowbar ('prying advantage', 'when prying open stuck objects')
  - item_lantern EXCLUDES rule_light_source ('visible light', 'when the shutter hides the light')
- Pending additions (CSV rows 10-25, referencing the 11 newly registered item_* identities in monotonic order):
  - 10 CLASSIFIED_AS item_gear for remaining Basic Gear entries (18/18 total Basic Gear classified)
  - 3 CONSUMES ammunition (weapon_shortbow/longbow -> item_arrows, weapon_crossbow -> item_crossbow_bolts)
  - item_flint_and_steel MODIFIES rule_check ('automatic check success', 'for routine attempts to light a fire')
  - item_iron_spikes ALTERNATIVE_TO item_weapon ('hammering tool', 'when driving another iron spike')
  - item_typical_clothing EXCLUDED_FROM rule_gear_capacity ('slot occupancy', '', NOT classified as item_gear)
- Projects 2,059 assertions (2,034 unchanged + 3 updated + 22 added), 780 canonical nodes, 1,071 registry rows,
  269 snapshot-rebound evidence records, 2,059/2,059 selected citations, 420 unrestricted 28-node x 15-scope
  queries, 750 endpoint checks, staged local-rag projection (2,059/780/269), real verify_bundle, and isolated
  standard Integrator apply with 11 real registrations matching all 4 canonical/registry hashes byte-for-byte.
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
from adnd1e_integrator.integrate import integrate as run_integrate, verify_bundle as run_verify_bundle
from adnd1e_integrator.operations import read_operations
from shadowdark import retrieval
from shadowdark.jsonl import link_edges
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only
from .shadowdark_0122 import ROOT, SD, BOOKS, IDENTITY_REDIRECTS, IDENTITY_REDIRECTS_PIN, aid, require, validate_exports
from .shadowdark_0135 import verify_constitution_1_11, verify_historical_releases

KEY = "DEC-2026-0142"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:260f97a6eaccc45b6efe22d87c71190e2452b0aa1be7cf1e7a7adfdd9445aea8"
BASE = SD / "manifests/INT-20261225-005.json"
ART = BOOKS / "sd/artifacts"

GID = f"GUP-MIG-{KEY}-r01"
LINEAGE = f"MIG-{KEY}"
GUP = ART / f"gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJ = ART / f"evidence/{KEY}/r01/projection.json"

EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")
TARGET_PID = "shadowdark:SD:characters:gear"
EXPECTED_EDGES_SHA = "sha256:ab768b743cee92b16f291ec5410ed2d3e02cbd47dca5e5a185dfa60a463942d0"

NEW_NODE_IDS = (
    "item_arrows",
    "item_crossbow_bolts",
    "item_flint_and_steel",
    "item_flask_or_bottle",
    "item_gem",
    "item_grappling_hook",
    "item_iron_spikes",
    "item_mirror",
    "item_pole",
    "item_rope",
    "item_typical_clothing",
)
BASIC_GEAR_18 = (
    "item_arrows",
    "item_backpack",
    "item_caltrops",
    "item_coin",
    "item_crossbow_bolts",
    "item_crowbar",
    "item_flask_or_bottle",
    "item_flint_and_steel",
    "item_gem",
    "item_grappling_hook",
    "item_iron_spikes",
    "item_lantern",
    "item_mirror",
    "item_oil_flask",
    "item_pole",
    "item_rations",
    "item_rope",
    "item_torch",
)

OLD_L310 = "8f29e4d5993a012558a9594e168046ee0cc89f8b9ad1de3b947d6b82b7ed928f"
NEW_L310 = "0b83cebf9c6a4b67ee5852dd6086ce975456dfee1054ea1c7ded8f0829b304ed"
OLD_L348 = "2b1fbab27848572ca32ceeb200056aacddc4428b1a0bdcc8758d0eb5aa3e6139"
NEW_L348 = "c69ea2877d991d732c834649e58546d2c44a73e01ceef23a37d9a23a7494d27d"
OLD_L349 = "29eca3bf228ab081b387bb30f644ccfe3865133436bc945e15b2502cd76b4aa7"
NEW_L349 = "ff8608b18c2bbaa489ccf1068013e4aa8dbabb02adfe76d188dd1ba165ea3410"
RETIRED_IDS = frozenset({OLD_L310, OLD_L348, OLD_L349})

REFINEMENT_NOTE = (
    "Per DEC-2026-0142 (Options 1A + 2A + 3A with Architect amendments), the immutable Analyst inventory "
    "at books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T22.07.24.158Z/analyst.json is preserved "
    "byte-for-byte, with five explicit refinements reconciled in mechanical_coverage and projection: "
    "(1) bg13 expands to include rule_advantage FEEDS_INTO item_crowbar ('prying advantage', 'when prying "
    "open stuck objects'); (2) bg19 expands to include item_iron_spikes ALTERNATIVE_TO item_weapon "
    "('hammering tool', 'when driving another iron spike'); (3) bg20 expands to include item_lantern "
    "EXCLUDES rule_light_source ('visible light', 'when the shutter hides the light'); (4) bg35 refines "
    "item_coin EXCLUDED_FROM rule_gear_capacity to numeric-free condition 'within the initial free coin "
    "allowance' per Constitution Section 4; (5) bg52 registers item_typical_clothing (without classifying "
    "it as item_gear) and adds item_typical_clothing EXCLUDED_FROM rule_gear_capacity ('slot occupancy')."
)


def _registration_review_stub(node_proposals):
    """Build in-memory approval stub for read_operations() and isolated e2e apply tests (never published)."""
    return {
        "node_registry_decisions": [
            {
                "proposed_id": p["proposed_id"],
                "submitted_label": p["proposed_label"],
                "kind": p["kind"],
                "subtype": p.get("subtype", ""),
                "disposition": "approved",
                "basis": p["why_needed"],
                "edges_depending_on_it": list(p["edges_depending_on_it"]),
            }
            for p in node_proposals
        ]
    }


def _validate_partition(csv_rows, index, new_node_ids):
    """Enforce DEC-2026-0138 partition: updates 1..3, ordinary 4..9 (existing endpoints), pending 10..25 (new endpoints)."""
    upd_rows = [u["csv_row"] for u in index["updates"]]
    ord_rows = [a["csv_row"] for a in index["additions"]]
    pend_rows = [a["csv_row"] for a in index["pending_additions"]]
    require(upd_rows == [1, 2, 3], ("Expected updates at CSV rows 1..3", upd_rows))
    require(ord_rows == list(range(4, 10)), ("Expected ordinary additions at CSV rows 4..9", ord_rows))
    require(pend_rows == list(range(10, 26)), ("Expected pending additions at CSV rows 10..25", pend_rows))
    for i in upd_rows + ord_rows:
        r = csv_rows[i - 1]
        require(
            r["source_id"] not in new_node_ids and r["target_id"] not in new_node_ids,
            ("Ordinary/update row references unregistered node", i, r),
        )
    for i in pend_rows:
        r = csv_rows[i - 1]
        require(
            r["source_id"] in new_node_ids or r["target_id"] in new_node_ids,
            ("Pending row does not reference a newly registered node", i, r),
        )


def inputs():
    """Verify DEC-2026-0142, INT-20261225-005 baseline, Constitution 1.11, 4 signed releases, and coverage pins."""
    require(digest((ROOT / DEC).read_bytes()) == PIN, "DEC-2026-0142 drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(
        doc["id"] == KEY
        and doc["status"] == "approved"
        and doc["constitution_version"] == "1.11"
        and doc["escalation_id"] == "ESC-2026-12-25T22.07.24.158Z"
        and doc["migration_required"] is True,
        "DEC-2026-0142 metadata drift",
    )
    verify_constitution_1_11(ROOT)
    hist_records = verify_historical_releases(ROOT)

    base = json.loads((ROOT / BASE).read_bytes())
    release = base["release"]["data"]
    require(
        base["id"] == "INT-20261225-005"
        and base["constitution_version"] == "1.11"
        and base["counts"]["after"] == {"edges": 2037, "nodes": 769, "registry": 1060}
        and len(release) == 13,
        "Baseline INT-20261225-005 drift",
    )

    pins = {str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN}
    pins.update({item["path"]: item["checksum"] for item in doc["evidence"]})
    for book, rec in hist_records.items():
        p_path, p_sha = str(BOOKS / book / "jsonl/passages.jsonl"), rec["passages"]["checksum"]
        require(pins.get(p_path, p_sha) == p_sha, ("Historical passage pin conflict", p_path))
        pins[p_path] = p_sha
    for path, sha in release.items():
        require(pins.get(path, sha) == sha, ("Pin conflict", path))
        pins[path] = sha
    verify_inputs(ROOT, pins)

    live_edges, live_ev = retrieval.verified_snapshot()
    require(len(live_edges) == 2037 and len(live_ev) == 269, (len(live_edges), len(live_ev)))

    mc = doc["mechanical_coverage"]
    inv = json.loads((ROOT / mc["analyst_inventory"]).read_bytes())
    scope = [l.strip() for l in (ROOT / mc["scope_file"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    require(
        scope == [TARGET_PID]
        and list(inv["units"]) == [TARGET_PID]
        and inv["role"] == "analyst"
        and len(inv["units"][TARGET_PID]) == 52,
        "Scope or Analyst inventory drift",
    )
    snapshot, ok = ma.scan(ROOT, "shadowdark", {TARGET_PID})
    snapshot["node_screen"] = dict(sorted(snapshot["node_screen"].items()))
    require(
        ok
        and not snapshot["citation_failures"]
        and snapshot["source_snapshot"] == mc["source_snapshot"] == inv["source_snapshot"]
        and snapshot["snapshot"] == mc["audit_snapshot"],
        "Baseline mechanical audit drift",
    )
    require(
        {n for f in inv["units"][TARGET_PID] for n in f["lines"]} == set(snapshot["units"][TARGET_PID]["source_lines"]),
        "Incomplete Analyst line coverage",
    )
    return doc, pins, release, inv, snapshot


def plan(doc, edges, registry, lookup):
    """Validate 3 CAS updates, 6 ordinary additions, 16 pending additions, and 11 new item_* registrations."""
    spec = doc["canonical_migration"]
    require(
        len(spec["updates"]) == 3
        and len(spec["additions"]) == 22
        and not spec["removals"]
        and not spec["registered_activations"]
        and len(spec["registrations"]) == 11
        and spec["expected_edges_checksum"] == EXPECTED_EDGES_SHA,
        "DEC-2026-0142 canonical_migration shape drift",
    )

    reg_by_id = {r.values["id"]: r.values for r in registry.rows}
    existing_ids = {aid(e) for e in edges}
    require(len(edges) == 2037 and len(existing_ids) == 2037, len(edges))
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    lines_text = lookup[TARGET_PID]["text"].splitlines()

    # Validate 11 new node proposals
    node_proposals = []
    proposed_ids = []
    for reg in spec["registrations"]:
        nid = reg["id"]
        require(nid not in reg_by_id and nid not in proposed_ids, ("Duplicate or preexisting registration", nid))
        require(reg["kind"] == "item" and reg.get("subtype", "") == "" and nid.startswith("item_"), reg)
        proposed_ids.append(nid)
        node_proposals.append(dict(
            proposed_id=nid,
            proposed_label=reg["label"],
            kind=reg["kind"],
            subtype="",
            already_canonical=False,
            why_needed=f"{KEY} registers SD pp. 34-35 item {reg['label']!r} ({nid}).",
            edges_depending_on_it=list(reg["edges_depending_on_it"]),
        ))
    require(tuple(proposed_ids) == NEW_NODE_IDS, proposed_ids)
    new_node_set = set(proposed_ids)
    all_valid_ids = set(reg_by_id) | new_node_set

    # Validate 3 identity-changing CAS updates (CSV rows 1..3)
    updates = []
    rows = []
    seen_new = set()
    for idx, u in enumerate(spec["updates"], 1):
        require(u["csv_row"] == idx, ("Update CSV row drift", idx, u["csv_row"]))
        line_no = u["csv_line"]
        before = dict(u["before"])
        after = dict(u["row"])
        live = dict(edges[line_no - 2])
        require(live == before, ("Stale before-image on update", line_no, live, before))
        old_ref = aid(before)
        new_ref = aid(after)
        require(old_ref == u["old_ref"] and new_ref == u["successor_ref"], ("Update ref mismatch", line_no, old_ref, new_ref))
        require(new_ref not in existing_ids and new_ref not in seen_new, ("Update successor collision", line_no, new_ref))
        seen_new.add(new_ref)
        diff = {k: {"canonical": before[k], "patch": after[k]} for k in before if before[k] != after[k]}
        require(list(diff) == ["condition"], ("Update changed non-condition column", line_no, diff))
        ln = u["source_line"]
        require(u["target_passage_id"] == TARGET_PID and 1 <= ln <= len(lines_text) and lines_text[ln - 1].strip(), u)
        updates.append(dict(
            csv_row=idx,
            canonical_row=line_no,
            ref=old_ref,
            successor_ref=new_ref,
            changes=diff,
            before=before,
            after=after,
            source_line=ln,
            target_passage_id=TARGET_PID,
        ))
        rows.append(after)

    # Validate 22 additions: CSV rows 4..9 ordinary (existing nodes), CSV rows 10..25 pending (new nodes)
    ordinary, pending, all_additions = [], [], []
    for item in spec["additions"]:
        csv_row = item["csv_row"]
        row = dict(item["row"])
        ref = aid(row)
        require(ref == item["assertion_id"], ("Addition ID mismatch", csv_row, ref, item["assertion_id"]))
        require(ref not in existing_ids and ref not in seen_new, ("Addition collision", csv_row, ref))
        seen_new.add(ref)
        require(row["source_id"] in all_valid_ids and row["target_id"] in all_valid_ids, ("Unknown endpoint", csv_row, row))
        ln = item["source_line"]
        require(item["target_passage_id"] == TARGET_PID and 1 <= ln <= len(lines_text) and lines_text[ln - 1].strip(), item)
        derived = vocab.polarity_for(row["edge_type"])
        if derived:
            require((row["polarity"], row["polarity_basis"]) == derived, ("Derived polarity mismatch", csv_row, row))
        else:
            require(row["polarity_basis"] == "read" and bool(row["polarity"]), ("Authored polarity mismatch", csv_row, row))
        rec = dict(
            csv_row=csv_row,
            ref=ref,
            source_line=ln,
            target_passage_id=TARGET_PID,
            row=row,
            is_pending=(row["source_id"] in new_node_set or row["target_id"] in new_node_set),
        )
        all_additions.append(rec)
        (pending if rec["is_pending"] else ordinary).append(rec)
        rows.append(row)

    require(len(ordinary) == 6 and len(pending) == 16 and len(rows) == 25, (len(ordinary), len(pending), len(rows)))

    # Verify each new registration's edges_depending_on_it matches the exact pending rows referencing it
    for prop in node_proposals:
        nid = prop["proposed_id"]
        dep = [a["ref"] for a in pending if nid in (a["row"]["source_id"], a["row"]["target_id"])]
        require(dep == prop["edges_depending_on_it"], ("Registration dependent edges drift", nid, dep, prop["edges_depending_on_it"]))

    index = dict(
        updates=[
            dict(
                csv_row=u["csv_row"],
                canonical_row=u["canonical_row"],
                ref=u["ref"],
                successor_ref=u["successor_ref"],
                changes=u["changes"],
            )
            for u in updates
        ],
        additions=[dict(csv_row=a["csv_row"], ref=a["ref"]) for a in ordinary],
        pending_additions=[dict(csv_row=a["csv_row"], ref=a["ref"]) for a in pending],
    )
    _validate_partition(rows, index, new_node_set)
    parsed = read_operations(
        {"operation_index": index, "node_operations": {"count": len(node_proposals)}},
        _registration_review_stub(node_proposals),
        len(rows),
    )
    require(
        len(parsed.updates) == 3
        and parsed.additions == list(range(4, 10))
        and parsed.pending_additions == list(range(10, 26))
        and parsed.added_rows == list(range(4, 26))
        and len(parsed.registrations) == 11,
        parsed.summary(),
    )
    return dict(
        updates=updates,
        ordinary_additions=ordinary,
        pending_additions=pending,
        additions=all_additions,
        node_proposals=node_proposals,
        rows=rows,
        index=index,
        before_after_id_map={u["ref"]: u["successor_ref"] for u in updates},
    )


def csv_fields(ops):
    index = ops["index"]
    return dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(_rows_csv(ops["rows"]).encode()),
        edge_csv_rows=25,
        operation_index=index,
        operation_index_checksum=digest(
            json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        canonical_changes=[],
        canonical_removals=[],
        edge_changes=dict(
            updates=[dict(u, row=ops["rows"][u["csv_row"] - 1]) for u in index["updates"]],
            additions=[dict(a, row=ops["rows"][a["csv_row"] - 1]) for a in index["additions"]],
            removals=[],
            pending_additions=[dict(a, row=ops["rows"][a["csv_row"] - 1]) for a in index["pending_additions"]],
        ),
        counts=dict(
            additions=6,
            pending_additions=16,
            updates=3,
            rows_removed=0,
            edge_field_updates=3,
            canonical_row_net_change=22,
            decisions=1,
            nodes_added=11,
            registered_activations=0,
            assertion_evidence_records=269,
        ),
    )


def replay(edges, ops, index, csv_rows):
    """Apply 3 CAS updates in place then append 6 ordinary + 16 pending rows monotonically."""
    _validate_partition(csv_rows, index, set(NEW_NODE_IDS))
    parsed = read_operations(
        {"operation_index": index, "node_operations": {"count": 11}},
        _registration_review_stub(ops["node_proposals"]),
        len(csv_rows),
    )
    require(
        len(parsed.updates) == 3
        and parsed.additions == list(range(4, 10))
        and parsed.pending_additions == list(range(10, 26))
        and len(parsed.registrations) == 11,
        parsed.summary(),
    )
    out = [dict(r) for r in edges]
    for u, spec in zip(parsed.updates, ops["updates"]):
        patch_row = csv_rows[u.csv_row - 1]
        require(
            u.canonical_line == spec["canonical_row"]
            and u.ref == spec["ref"]
            and u.changes == spec["changes"]
            and out[u.canonical_index] == spec["before"]
            and patch_row == spec["after"],
            ("CAS precondition failure", u.canonical_line),
        )
        out[u.canonical_index] = dict(patch_row)
    for csv_row in parsed.added_rows:
        out.append(dict(csv_rows[csv_row - 1]))
    ids = [aid(r) for r in out]
    require(len(out) == 2059 and len(set(ids)) == 2059, len(out))
    require(RETIRED_IDS.isdisjoint(ids), "Retired assertion ID survived replay")
    unchanged = sum(
        1 for i, (a, b) in enumerate(zip(edges, out[:2037], strict=True))
        if (i + 2) not in (310, 348, 349) and a == b
    )
    require(unchanged == 2034, ("Expected 2,034 unchanged baseline rows", unchanged))
    return out


def check_serialization(path, ops):
    """Prove all 2,034 untouched rows keep exact bytes, L310/L348/L349 update in place, and 22 rows append cleanly."""
    original = (ROOT / EDGE).read_bytes().splitlines(keepends=True)
    require(len(original) == 2038, len(original))  # header + 2,037 rows
    csv_lines = _rows_csv(ops["rows"]).encode("utf-8").splitlines(keepends=True)[1:]
    require(len(csv_lines) == 25, len(csv_lines))
    for u in ops["updates"]:
        original[u["canonical_row"] - 1] = csv_lines[u["csv_row"] - 1]
    original.extend(csv_lines[3:])
    expected_bytes = b"".join(original)
    require(expected_bytes == path.read_bytes(), "Projected edges_master.csv serialization drift")
    require(digest(expected_bytes) == EXPECTED_EDGES_SHA, ("Expected edges checksum drift", digest(expected_bytes)))


def rebuild(graph, registry, doc):
    """Register all 11 new item_* nodes, recompute degrees, and verify all 24 expected degree deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    require(len(old) == 769 and len(registry.rows) == 1060, (len(old), len(registry.rows)))
    for reg in doc["canonical_migration"]["registrations"]:
        require(reg["id"] not in registry.ids, ("Node already registered", reg["id"]))
        registry.add(dict(id=reg["id"], label=reg["label"], kind=reg["kind"], degree="0", roles="", subtype=""))

    meta = {entry.values["id"]: entry.values for entry in registry.rows}
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in (meta | old).items()},
        {i: r["kind"] for i, r in (meta | old).items()},
        {},
        tier2_enabled=False,
    )
    after_nodes = {n["id"]: dict(n, subtype=old.get(n["id"], meta[n["id"]])["subtype"]) for n in rebuilt}
    require(
        set(after_nodes) == set(old) | set(NEW_NODE_IDS)
        and len(after_nodes) == 780
        and "item_house_ale" not in after_nodes,
        ("Canonical node set drift", len(after_nodes)),
    )
    graph.nodes = [after_nodes[n["id"]] for n in rebuilt]

    deltas = {}
    for nid, node in after_nodes.items():
        d0 = int(old[nid]["degree"]) if nid in old else 0
        d1 = int(node["degree"])
        if d0 != d1 or (nid in old and old[nid]["roles"] != node["roles"]):
            deltas[nid] = {
                "degree_before": d0,
                "degree_after": d1,
                "delta": d1 - d0,
                "core_degree_before": int(old[nid]["core_degree"]) if nid in old else 0,
                "core_degree_after": int(node["core_degree"]),
                "roles_before": old[nid]["roles"] if nid in old else "",
                "roles_after": node["roles"],
            }

    expected_deltas = doc["canonical_migration"]["expected_registry_degree_changes"]
    require({k: v["delta"] for k, v in deltas.items()} == expected_deltas, (deltas, expected_deltas))
    require(
        int(after_nodes["item_gear"]["degree"]) == 26
        and int(after_nodes["item_magic_item"]["degree"]) == 140
        and int(after_nodes["item_typical_clothing"]["degree"]) == 1,
        deltas,
    )

    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        if nid in after_nodes:
            r["degree"] = str(after_nodes[nid]["degree"])
            r["roles"] = after_nodes[nid]["roles"]
        require(int(r["degree"]) == int(after_nodes.get(nid, {}).get("degree", 0)), (nid, r["degree"]))
    reg_by_id = {e.values["id"]: e.values for e in registry.rows}
    require(len(registry.rows) == 1071 and reg_by_id["item_house_ale"]["degree"] == "0", len(registry.rows))
    return dict(sorted(deltas.items()))


def coverage(inv, edges, audit, links, lookup, ops):
    """Reconcile all 52 immutable Analyst findings with explicit DEC-2026-0142 refinements for bg13/bg19/bg20/bg35/bg52."""
    active = {aid(e): e for e in edges}
    selected = set(audit["units"][TARGET_PID]["selected"])
    new_or_upd = {u["successor_ref"] for u in ops["updates"]} | {a["ref"] for a in ops["additions"]}

    def find_aid(src, etype, tgt, *, aspect=None):
        hits = [
            k for k, e in active.items()
            if e["source_id"] == src and e["edge_type"] == etype and e["target_id"] == tgt
            and (aspect is None or e["aspect"] == aspect)
        ]
        require(len(hits) == 1, (src, etype, tgt, aspect, hits))
        return hits[0]

    entries, removal_tests = [], []
    seen_ids, covered_analyst = set(), set()
    inv_map = {f["id"]: f for f in inv["units"][TARGET_PID]}

    def add_entry(entry_id, analyst_id, lines, effect, disp, refs, basis, *, reason=None, add_test=True, refined=False):
        require(entry_id not in seen_ids, entry_id)
        seen_ids.add(entry_id)
        covered_analyst.add(analyst_id)
        rec = dict(
            finding_id=entry_id,
            analyst_finding=analyst_id,
            source_ref=TARGET_PID,
            source_id=lookup[TARGET_PID]["source_id"],
            lines=list(lines),
            effect=effect,
            basis=basis,
            disposition=disp,
        )
        if refined:
            rec["architect_refinement"] = True
        if disp == "excluded":
            rec["reason"] = reason
        else:
            for r in refs:
                require(r in active, (entry_id, r))
            if add_test:
                require(refs[0] in selected, (entry_id, refs[0]))
            rec["references"] = list(refs)
            if add_test:
                removal_tests.append(dict(
                    finding_id=entry_id,
                    analyst_finding=analyst_id,
                    source_ref=TARGET_PID,
                    remove_assertion=refs[0],
                    selected_passage=links[refs[0]]["passage_id"],
                    references=list(refs),
                    impact=effect,
                ))
        entries.append(rec)

    def prop(eid, aid_id, lines, effect, ref, basis, *, refined=False):
        require(ref in new_or_upd, (eid, ref))
        add_entry(eid, aid_id, lines, effect, "proposed", [ref], f"{KEY} — {basis}", refined=refined)

    def rep(eid, aid_id, lines, effect, ref, basis, *, add_test=True):
        add_entry(eid, aid_id, lines, effect, "represented", [ref], f"{KEY} — {basis}", add_test=add_test)

    def exc(eid, lines, reason, basis):
        add_entry(eid, eid, lines, inv_map[eid]["effect"], "excluded", None, f"{KEY} — {basis}", reason=reason, add_test=False)

    exc("bg01", [1], "nonmechanical", "Structural section heading GEAR.")
    prop("bg02", "bg02", [3], inv_map["bg02"]["effect"], find_aid("item_arrows", "CLASSIFIED_AS", "item_gear"), "Register item_arrows and classify as item_gear.")
    prop("bg03", "bg03", [3], inv_map["bg03"]["effect"], find_aid("weapon_shortbow", "CONSUMES", "item_arrows"), "Shortbow consumes arrows.")
    prop("bg04", "bg04", [3], inv_map["bg04"]["effect"], find_aid("weapon_longbow", "CONSUMES", "item_arrows"), "Longbow consumes arrows.")
    rep("bg05", "bg05", [5], inv_map["bg05"]["effect"], find_aid("item_backpack", "CLASSIFIED_AS", "item_gear"), "Existing L309 Backpack item_gear classification.")
    rep("bg06", "bg06", [7], inv_map["bg06"]["effect"], find_aid("item_caltrops", "CLASSIFIED_AS", "item_gear"), "Existing L347 Caltrops item_gear classification.")
    prop("bg07", "bg07", [7], inv_map["bg07"]["effect"], NEW_L349, "Updated L349 living-creature contact damage condition.")
    prop("bg08", "bg08", [7], inv_map["bg08"]["effect"], NEW_L348, "Updated L348 living-creature reduced speed condition.")
    prop("bg09", "bg09", [9], inv_map["bg09"]["effect"], find_aid("item_coin", "CLASSIFIED_AS", "item_gear"), "Classify already-registered item_coin as item_gear.")
    prop("bg10", "bg10", [11], inv_map["bg10"]["effect"], find_aid("item_crossbow_bolts", "CLASSIFIED_AS", "item_gear"), "Register item_crossbow_bolts and classify as item_gear.")
    prop("bg11", "bg11", [11], inv_map["bg11"]["effect"], find_aid("weapon_crossbow", "CONSUMES", "item_crossbow_bolts"), "Crossbow consumes crossbow bolts.")
    rep("bg12", "bg12", [13], inv_map["bg12"]["effect"], find_aid("item_crowbar", "CLASSIFIED_AS", "item_gear"), "Existing L363 Crowbar item_gear classification.")
    # bg13 refinement: existing L364 check modifier + new rule_advantage FEEDS_INTO item_crowbar
    rep("bg13__check", "bg13", [13], "Crowbar improves prying open checks (existing L364 item_crowbar MODIFIES rule_check)", find_aid("item_crowbar", "MODIFIES", "rule_check"), "Existing L364 check modifier.")
    prop("bg13__advantage", "bg13", [13], "Advantage feeds Crowbar prying open stuck objects (DEC-2026-0142 refinement)", find_aid("rule_advantage", "FEEDS_INTO", "item_crowbar"), "Refines bg13: Advantage rule feeds Crowbar when prying open stuck objects.", refined=True)
    prop("bg14", "bg14", [15], inv_map["bg14"]["effect"], find_aid("item_flask_or_bottle", "CLASSIFIED_AS", "item_gear"), "Register item_flask_or_bottle and classify as item_gear.")
    prop("bg15", "bg15", [17], inv_map["bg15"]["effect"], find_aid("item_flint_and_steel", "CLASSIFIED_AS", "item_gear"), "Register item_flint_and_steel and classify as item_gear.")
    prop("bg16", "bg16", [17], inv_map["bg16"]["effect"], find_aid("item_flint_and_steel", "MODIFIES", "rule_check"), "Flint and steel automatic check success for routine fire lighting.")
    prop("bg17", "bg17", [19], inv_map["bg17"]["effect"], find_aid("item_gem", "CLASSIFIED_AS", "item_gear"), "Register item_gem and classify as item_gear.")
    prop("bg18", "bg18", [21], inv_map["bg18"]["effect"], find_aid("item_grappling_hook", "CLASSIFIED_AS", "item_gear"), "Register item_grappling_hook and classify as item_gear.")
    # bg19 refinement: item_iron_spikes CLASSIFIED_AS item_gear + ALTERNATIVE_TO item_weapon when driving another iron spike
    prop("bg19__classified", "bg19", [23], "Iron spikes classified as equipment category item_gear", find_aid("item_iron_spikes", "CLASSIFIED_AS", "item_gear"), "Register item_iron_spikes and classify as item_gear.")
    prop("bg19__hammer", "bg19", [23], "Another iron spike is an alternative hammering tool to weapons when driving an iron spike (DEC-2026-0142 refinement)", find_aid("item_iron_spikes", "ALTERNATIVE_TO", "item_weapon"), "Refines bg19: conditional hammering tool alternative without classifying spikes as weapons.", refined=True)
    # bg20 refinement: item_lantern CLASSIFIED_AS item_gear + EXCLUDES rule_light_source when shutter hides light
    prop("bg20__classified", "bg20", [25], "Lantern classified as equipment category item_gear while preserving L412 rule_light_source", find_aid("item_lantern", "CLASSIFIED_AS", "item_gear"), "Classify already-registered item_lantern as item_gear.")
    prop("bg20__shutter", "bg20", [25], "Lantern shutter hides visible light without revoking light source classification (DEC-2026-0142 refinement)", find_aid("item_lantern", "EXCLUDES", "rule_light_source"), "Refines bg20: conditional visible light suppression when shutter hides the light.", refined=True)
    rep("bg21", "bg21", [25], inv_map["bg21"]["effect"], find_aid("item_lantern", "CONSUMES", "item_oil_flask"), "Existing L413 Lantern oil fuel dependency.")
    prop("bg22", "bg22", [27], inv_map["bg22"]["effect"], find_aid("item_mirror", "CLASSIFIED_AS", "item_gear"), "Register mundane item_mirror (distinct from item_mirror_of_mischief) and classify as item_gear.")
    rep("bg23", "bg23", [29], inv_map["bg23"]["effect"], find_aid("item_oil_flask", "CLASSIFIED_AS", "item_gear"), "Existing L493 Oil Flask item_gear classification (fuel link at L413).")
    rep("bg24", "bg24", [29], inv_map["bg24"]["effect"], find_aid("item_oil_flask", "TRIGGERS", "rule_damage"), "Existing L494 Oil Flask burning area damage.")
    prop("bg25", "bg25", [31], inv_map["bg25"]["effect"], find_aid("item_pole", "CLASSIFIED_AS", "item_gear"), "Register item_pole and classify as item_gear.")
    rep("bg26", "bg26", [33], inv_map["bg26"]["effect"], find_aid("item_rations", "CLASSIFIED_AS", "item_gear"), "Existing L535 Rations item_gear classification (sustenance/rest rules on SD p. 86/90).")
    prop("bg27", "bg27", [35], inv_map["bg27"]["effect"], find_aid("item_rope", "CLASSIFIED_AS", "item_gear"), "Register item_rope and classify as item_gear.")
    prop("bg28", "bg28", [37], inv_map["bg28"]["effect"], find_aid("item_torch", "CLASSIFIED_AS", "item_gear"), "Classify already-registered item_torch as item_gear while preserving L654 rule_light_source.")
    rep("bg29", "bg29", [39], inv_map["bg29"]["effect"], find_aid("tbl_basic_gear", "CONSTRAINS", "item_gear"), "Existing L1529 Basic Gear Table slot quantity constraint.")
    exc("bg30", [41], "nonmechanical", "Table header row naming Item, Cost, and Quantity Per Gear Slot.")
    exc("bg31", [42], "nonmechanical", "Markdown table separator row.")
    exc("bg32", [43], "numeric", "Numeric price and bundle count for Arrows (governed by L1529).")
    prop("bg33", "bg33", [44], inv_map["bg33"]["effect"], NEW_L310, "Updated L310 narrowing backpack slot exclusion to 'for the first backpack carried'.")
    exc("bg34", [45], "numeric", "Numeric price and slot count for Caltrops (governed by L1529).")
    # bg35 refinement: numeric-free condition 'within the initial free coin allowance'
    prop("bg35", "bg35", [46], "Coins within the initial free coin allowance are excluded from gear slot occupancy (DEC-2026-0142 numeric-free refinement)", find_aid("item_coin", "EXCLUDED_FROM", "rule_gear_capacity"), "Refines bg35 per Constitution Section 4: numeric-free condition 'within the initial free coin allowance'.", refined=True)
    for eid, ln in [
        ("bg36", 47), ("bg37", 48), ("bg38", 49), ("bg39", 50), ("bg40", 51), ("bg41", 52), ("bg42", 53),
        ("bg43", 54), ("bg44", 55), ("bg45", 56), ("bg46", 57), ("bg47", 58), ("bg48", 59), ("bg49", 60),
    ]:
        exc(eid, [ln], "numeric", "Numeric price and slot quantity table row (governed by L1529).")
    exc("bg50", [62], "nonmechanical", "Structural subheading GEAR SLOTS.")
    exc("bg51", [64], "out_of_scope", "Strength carry limit already represented by L81 abil_strength FEEDS_INTO rule_gear_capacity on SD p. 13 OVERVIEW; floor 10 is numeric.")
    # bg52 refinement: Typical Clothing registered & excluded from gear capacity; default 1-slot rule on SD p. 13/35
    prop("bg52__clothing", "bg52", [66], "Typical clothing is excluded from gear slot occupancy (DEC-2026-0142 refinement)", find_aid("item_typical_clothing", "EXCLUDED_FROM", "rule_gear_capacity"), "Refines bg52: registers item_typical_clothing (without item_gear classification) and adds EXCLUDED_FROM rule_gear_capacity.", refined=True)
    add_entry("bg52__default_slots", "bg52", [66], "Default one-slot gear occupancy and hard-to-transport GM discretion (L874 on SD p. 13 and L1529 on SD p. 35)", "excluded", None, f"{KEY} — Default slot occupancy already represented by L874/L1529; hard-to-transport discretion remains open prose qualification.", reason="out_of_scope", add_test=False)

    require(covered_analyst == set(inv_map), ("Uncovered Analyst findings", set(inv_map) - covered_analyst))
    require(len(removal_tests) == 34, ("Expected exact 34 direct passage removal tests (12 existing/updated + 22 added)", len(removal_tests)))
    return entries, removal_tests


def verify_semantics_and_unrestricted_retrieval(doc, edges, links_list, evidence_records, all_passages):
    """Verify all DEC-2026-0142 semantic boundaries, 18 Basic Gear classifications, 420 unrestricted queries (28 x 15), and 750 endpoint checks."""
    by_aid = {aid(e): e for e in edges}
    links_by_aid = {l["assertion_id"]: l for l in links_list}

    # 1. Zero retired IDs in edges, links, or evidence
    for rid in RETIRED_IDS:
        require(rid not in by_aid and rid not in links_by_aid, ("Retired ID leaked", rid))
    ev_aids = {r["assertion_id"] for r in evidence_records}
    require(RETIRED_IDS.isdisjoint(ev_aids), "Retired ID leaked into evidence sidecar")

    # 2. Exact 18 distinct Basic Gear CLASSIFIED_AS item_gear rows; Typical Clothing NOT classified as item_gear
    gear_cls = [e for e in edges if e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_gear"]
    require(
        len(gear_cls) == 18
        and sorted(e["source_id"] for e in gear_cls) == sorted(BASIC_GEAR_18)
        and all(e["aspect"] == "equipment category" and e["condition"] == "" for e in gear_cls),
        ("Basic Gear 18-item classification drift", len(gear_cls), sorted(e["source_id"] for e in gear_cls)),
    )
    require(
        not any(e["source_id"] == "item_typical_clothing" and e["edge_type"] == "CLASSIFIED_AS" for e in edges),
        "Typical Clothing must NOT be classified as item_gear",
    )

    # 3. Semantic boundary checks from DEC-2026-0142 acceptance test 3
    # Living vs nonliving caltrops
    c_mov, c_dmg = by_aid[NEW_L348], by_aid[NEW_L349]
    require(
        c_mov["condition"] == "for a living creature that steps on them"
        and c_dmg["condition"] == "for a living creature that steps on them",
        (c_mov, c_dmg),
    )
    # First vs later backpack; numeric-free initial free coin allowance; typical clothing unconditional exclusion
    bp = by_aid[NEW_L310]
    require(bp["condition"] == "for the first backpack carried" and bp["edge_type"] == "EXCLUDED_FROM", bp)
    coin_exc = [e for e in edges if e["source_id"] == "item_coin" and e["edge_type"] == "EXCLUDED_FROM" and e["target_id"] == "rule_gear_capacity"]
    require(len(coin_exc) == 1 and coin_exc[0]["condition"] == "within the initial free coin allowance" and not any(ch.isdigit() for ch in coin_exc[0]["condition"]), coin_exc)
    cloth_exc = [e for e in edges if e["source_id"] == "item_typical_clothing" and e["edge_type"] == "EXCLUDED_FROM" and e["target_id"] == "rule_gear_capacity"]
    require(len(cloth_exc) == 1 and cloth_exc[0]["condition"] == "", cloth_exc)
    # Matched vs wrong ammunition
    ammo = {(e["source_id"], e["target_id"]) for e in edges if e["edge_type"] == "CONSUMES" and e["aspect"] == "ammunition"}
    require(
        ammo == {
            ("weapon_shortbow", "item_arrows"),
            ("weapon_longbow", "item_arrows"),
            ("weapon_crossbow", "item_crossbow_bolts"),
        },
        ammo,
    )
    # Routine vs exceptional fire lighting
    flint_mod = [e for e in edges if e["source_id"] == "item_flint_and_steel" and e["edge_type"] == "MODIFIES" and e["target_id"] == "rule_check"]
    require(len(flint_mod) == 1 and flint_mod[0]["condition"] == "for routine attempts to light a fire", flint_mod)
    # Prying advantage vs other checks
    adv_crow = [e for e in edges if e["source_id"] == "rule_advantage" and e["edge_type"] == "FEEDS_INTO" and e["target_id"] == "item_crowbar"]
    require(len(adv_crow) == 1 and adv_crow[0]["condition"] == "when prying open stuck objects", adv_crow)
    # Shutter hides visible light without revoking lantern light_source or oil fuel
    shutter = [e for e in edges if e["source_id"] == "item_lantern" and e["edge_type"] == "EXCLUDES" and e["target_id"] == "rule_light_source"]
    require(
        len(shutter) == 1
        and shutter[0]["condition"] == "when the shutter hides the light"
        and any(e["source_id"] == "item_lantern" and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "rule_light_source" for e in edges)
        and any(e["source_id"] == "item_torch" and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "rule_light_source" for e in edges),
        shutter,
    )
    # Iron spikes hammering alternative without classifying spikes as weapon
    spike_alt = [e for e in edges if e["source_id"] == "item_iron_spikes" and e["edge_type"] == "ALTERNATIVE_TO" and e["target_id"] == "item_weapon"]
    require(
        len(spike_alt) == 1
        and spike_alt[0]["condition"] == "when driving another iron spike"
        and not any(e["source_id"] == "item_iron_spikes" and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_weapon" for e in edges),
        spike_alt,
    )
    # Distinct mundane Mirror vs magical Mirror of Mischief + House Ale degree 0
    require(
        any(e["source_id"] == "item_mirror" and e["target_id"] == "item_gear" for e in edges)
        and any(e["source_id"] == "item_mirror_of_mischief" and e["target_id"] == "item_magic_item" for e in edges)
        and not any("item_house_ale" in (e["source_id"], e["target_id"]) for e in edges),
        "Mirror distinction or House Ale invariant failed",
    )

    # 4. Unrestricted retrieval for all 28 affected identities across all 15 nonempty book sets (420 queries)
    #    + both endpoints of all 25 new/changed assertions across all 15 book sets (750 endpoint checks)
    changed_refs = [u["successor_ref"] for u in doc["canonical_migration"]["updates"]] + [
        a["assertion_id"] for a in doc["canonical_migration"]["additions"]
    ]
    require(len(changed_refs) == 25, len(changed_refs))
    affected_28 = sorted(
        set(doc["canonical_migration"]["expected_registry_degree_changes"])
        | {"item_backpack", "item_caltrops", "ex_movement", "rule_damage"}
    )
    require(len(affected_28) == 28, (len(affected_28), affected_28))

    book_codes = ("SD", "CS1", "CS2", "CS3")
    combos = [combo for r in range(1, 5) for combo in itertools.combinations(book_codes, r)]
    require(len(combos) == 15, len(combos))

    scoped_cache = {}
    queries = 0
    for nid in affected_28:
        incident_sd = {aid(e) for e in edges if e["book"] == "SD" and nid in (e["source_id"], e["target_id"])}
        for combo in combos:
            res = retrieval.scoped_node_evidence(edges, links_list, evidence_records, all_passages, nid, combo)
            queries += 1
            got = set(res["assertions"])
            scoped_cache[(nid, combo)] = got
            require(RETIRED_IDS.isdisjoint(got), (nid, combo, "retired ID leaked"))
            for item in res["items"]:
                require(item["book"] in combo, (nid, combo, item))
            if "SD" in combo:
                require(incident_sd.issubset(got), (nid, combo, incident_sd - got))
            else:
                for ref in changed_refs:
                    require(ref not in got, (nid, combo, ref, "SD-only assertion leaked"))

    endpoint_checks = 0
    for combo in combos:
        sd_on = "SD" in combo
        for ref in changed_refs:
            e = by_aid[ref]
            for ep in (e["source_id"], e["target_id"]):
                got = scoped_cache[(ep, combo)]
                if sd_on:
                    require(ref in got, (combo, ref, ep))
                else:
                    require(ref not in got, (combo, ref, ep))
                endpoint_checks += 1

    require(queries == 420 and endpoint_checks == 750, (queries, endpoint_checks))
    return dict(
        basic_gear_classified_count=18,
        typical_clothing_unclassified=True,
        changed_and_added_assertions=25,
        affected_identities_verified=28,
        unrestricted_scoped_queries_passed=queries,
        endpoint_checks_verified=endpoint_checks,
        house_ale_degree_zero_preserved=True,
        mundane_vs_magical_mirror_distinct=True,
    )


def _verify_staged_importer(temp, graph, shared):
    """Run local-rag build_database.project() in memory against staged DEC-2026-0142 output."""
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
        counts["Assertion"] == 2059
        and counts["CITATION"] == 2059
        and counts["Entity"] == 780
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 269
        and set(NEW_NODE_IDS).issubset(entity_ids)
        and "item_house_ale" not in entity_ids
        and citation_defects == 0
        and semantic_warnings == 0,
        (counts, citation_defects, semantic_warnings),
    )
    return dict(
        sorted(counts.items()),
        citation_defects=citation_defects,
        semantic_warnings=semantic_warnings,
    )


def stage(graph, registry, release, ops, doc, inv, lookup):
    """Project all 13 release files in an isolated temporary directory and verify every invariant."""
    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec

    with TemporaryDirectory(prefix="sd0142-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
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

        stats, links, links_list, all_passages = {}, {}, [], []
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
            require(
                not rep["unresolved_edges"]
                and not rep["citation_defects"]
                and not rep["source_conflicts"]
                and rep.get("multi_passage_shared_edges", 0) == 0
                and "exact_page_entity_match" not in rep["by_match_status"],
                (code, rep),
            )
            stats[code] = rep
            for line in (dest / "passages.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    all_passages.append(json.loads(line))
            for line in (dest / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    links[rec["assertion_id"]] = rec
                    links_list.append(rec)

        require(len(links) == 2059 and stats["SD"]["total_edges"] == 1469, (len(links), stats["SD"]))
        # Every unchanged prior link preserved byte-for-byte
        for old_id, old_rec in prior_links.items():
            if old_id in RETIRED_IDS:
                require(old_id not in links, ("Retired link survived", old_id))
            else:
                require(links[old_id] == old_rec, ("Prior link record drift", old_id))
        for u in ops["updates"]:
            rec = links[u["successor_ref"]]
            require(rec["passage_id"] == TARGET_PID and not rec["citation_defect"], (u["csv_row"], rec))
            u["projected_link_status"] = rec["match_status"]
        for a in ops["additions"]:
            rec = links[a["ref"]]
            require(rec["passage_id"] == TARGET_PID and not rec["citation_defect"], (a["csv_row"], rec))
            a["projected_link_status"] = rec["match_status"]

        _, old_ev = retrieval.verified_snapshot()
        ev_path = temp / SD / "cross-book/assertion_evidence.jsonl"
        with (
            patch.object(retrieval, "ROOT", temp),
            patch.object(retrieval, "RULESET", temp / SD),
            patch.object(retrieval, "EVIDENCE", ev_path),
        ):
            ev_edges, shared = retrieval._snapshot(
                include_shared_duration=True,
                require_post_split=True,
                include_supplement_spell_lists=True,
            )
            require(ev_edges == graph.edges and len(shared) == 269, len(shared))
            publication = shared[0]["snapshot_sha256"]
            require(
                [dict(r, snapshot_sha256=publication) for r in old_ev] == shared,
                "Prior 269 evidence records changed beyond snapshot rebinding",
            )
            ev_path.write_bytes(retrieval._serialize(shared).encode())
            require(
                retrieval.verified_snapshot(
                    include_shared_duration=True,
                    require_post_split=True,
                    include_supplement_spell_lists=True,
                ) == (graph.edges, shared),
                "Staged evidence verification mismatch",
            )

        audit, audit_ok = ma.scan(temp, "shadowdark", {TARGET_PID})
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(audit_ok and not audit["citation_failures"], audit["citation_failures"])
        findings, removal_tests = coverage(inv, graph.edges, audit, links, lookup, ops)
        sem_summary = verify_semantics_and_unrestricted_retrieval(doc, graph.edges, links_list, shared, all_passages)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        hashes = {path: digest((temp / path).read_bytes()) for path in sorted(release)}
        return hashes, stats, audit, links, publication, len(shared), sem_summary, importer_summary, findings, removal_tests


def project():
    doc, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, baseline, registry, lookup)
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"])
    degrees = rebuild(graph, registry, doc)
    (
        hashes, stats, audit, links, publication,
        ev_count, sem_summary, importer_summary, findings, removal_tests,
    ) = stage(graph, registry, release, ops, doc, inv, lookup)
    require(hashes[EDGE] == EXPECTED_EDGES_SHA, ("Projected edges hash mismatch", hashes[EDGE]))
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    csv_sha = digest(_rows_csv(ops["rows"]).encode())
    return dict(
        gup_id=GID,
        lineage_id=LINEAGE,
        decision_input=dict(id=KEY, path=str(DEC), checksum=PIN),
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        edge_csv_checksum=csv_sha,
        execution_order=["update_310_348_349", "append_4_to_9", "register_11_and_append_10_to_25"],
        new_nodes=[p["proposed_id"] for p in ops["node_proposals"]],
        node_proposals=ops["node_proposals"],
        before_after_id_map=ops["before_after_id_map"],
        affected_endpoints=degrees,
        projected_assertions=2059,
        preserved_assertions=2034,
        updates_count=3,
        ordinary_additions_count=6,
        pending_additions_count=16,
        removals_count=0,
        projected_nodes=780,
        projected_registry_rows=1071,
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
    evidence = json_bytes(projection)
    proj_ref = dict(path=str(PROJ), checksum=digest(evidence))
    env = dict(
        schema_version="1.0",
        ruleset_id="shadowdark",
        book_id="sd",
        source_id="sd-steward-intake",
        packet_id="cross-packet",
        constitution_version="1.11",
        revision=1,
        supersedes=None,
    )
    prov = dict(
        builder_tool=TOOL_NAME,
        builder_version=TOOL_VERSION,
        test_result=tests,
        decision_inputs=[projection["decision_input"]],
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=pins[str(BASE)],
        canonical_source=EDGE,
        canonical_checksum=pins[EDGE],
        canonical_rows_read=2037,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1060,
        book_sources=projection["book_sources"],
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=IDENTITY_REDIRECTS_PIN,
    )
    fields = csv_fields(ops)
    report = json_bytes(dict(
        **env,
        gup_id=GID,
        test_result=tests,
        findings=[],
        inputs=pins,
        input_provenance=prov,
        projection_evidence=proj_ref,
        projected_files=projection["projected_files"],
        projected_evidence_records=269,
        new_nodes=projection["new_nodes"],
        before_after_id_map=projection["before_after_id_map"],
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
            activate_registered=[],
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
                "Review GUP-MIG-DEC-2026-0142-r01 (3 CAS updates at L310/L348/L349, 6 ordinary additions, "
                "16 pending additions, 11 new item_* registrations including item_typical_clothing) after "
                "fresh isolated blind reading of shadowdark:SD:characters:gear (43 nonblank lines, 52 Analyst "
                "findings with bg13/bg19/bg20/bg35/bg52 refinements). Exercise verify_bundle and isolated "
                "standard Integrator apply with 11 real registrations matching projected hashes."
            ),
        ),
    )
    gup.update(fields)
    return [
        Output(ROOT / PROJ, evidence),
        Output(ROOT / CSV, _rows_csv(ops["rows"]).encode()),
        Output(ROOT / REPORT, report),
        Output(ROOT / GUP, _dump(gup).encode(), artifact_schemas(ROOT, "gup", "shadowdark")),
    ]


def verify_integrator_e2e(
    gup_bytes,
    csv_bytes,
    report_bytes,
    projection,
    *,
    override_index=None,
    override_node_decisions=None,
    override_node_count=None,
    corrupt_live_before=False,
    run_apply=True,
):
    """Run real adnd1e_integrator verify_bundle + isolated standard integrate() with 11 real registrations."""
    ops = projection["operations"]
    oi = ops["index"] if override_index is None else override_index
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    node_decisions = (
        _registration_review_stub(ops["node_proposals"])["node_registry_decisions"]
        if override_node_decisions is None
        else override_node_decisions
    )
    node_count = len(node_decisions) if override_node_count is None else override_node_count

    with TemporaryDirectory(prefix="sd0142-e2e-") as td:
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        shutil.copytree(ROOT / "schemas", temp / "schemas")
        (temp / "build/snapshots").mkdir(parents=True)
        (temp / "build/reports").mkdir(parents=True)
        (temp / REPORT).write_bytes(report_bytes)

        if corrupt_live_before:
            ep = temp / EDGE
            raw = ep.read_text(encoding="utf-8")
            ep.write_text(raw.replace("for a creature that steps on them", "stale mutated condition", 1), encoding="utf-8")

        gup_dir = temp / ART / "gup"
        rev_dir = temp / ART / "reviews"
        app_dir = temp / ART / "approved"
        gup_dir.mkdir(parents=True)
        rev_dir.mkdir(parents=True)
        app_dir.mkdir(parents=True)

        gpath = gup_dir / f"{GID}.yaml"
        gpath.write_bytes(gup_bytes)
        cpath = app_dir / f"APPROVED-{GID}-r01.edges.csv"
        cpath.write_bytes(csv_bytes)

        row_decisions = [
            dict(
                csv_row=u["csv_row"], ref=u["ref"], successor_ref=u["successor_ref"],
                disposition="approved", source_ref=TARGET_PID, source_line=u["source_line"],
                page=u["after"]["page"], section=u["after"]["section"], basis="temporary e2e update decision",
            )
            for u in ops["updates"]
        ] + [
            dict(
                csv_row=a["csv_row"], ref=a["ref"], disposition="approved",
                source_ref=TARGET_PID, source_line=a["source_line"],
                page=a["row"]["page"], section=a["row"]["section"], basis="temporary e2e addition decision",
            )
            for a in ops["additions"]
        ]
        rev_id = f"REV-{GID}-r01"
        rdict = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.11", revision=1, supersedes=None,
            id=rev_id, status="approved", approval_ready=True,
            overall_disposition="approved", review_contract_version="1.3",
            reviewed_gup=dict(
                id=GID,
                path=str(gpath.relative_to(temp)),
                checksum=digest(gup_bytes),
                operation_index_checksum=yaml.safe_load(gup_bytes)["operation_index_checksum"],
            ),
            authority=[KEY],
            row_decisions=row_decisions,
            node_registry_decisions=node_decisions,
            rejected_edges=[], architectural_escalations=[],
            handoff=dict(next_role="integrator", readiness="ready", blocking_ids=[], reason="temporary e2e test"),
        )
        rpath = rev_dir / f"{rev_id}.yaml"
        rpath.write_text(yaml.safe_dump(rdict, sort_keys=False), encoding="utf-8")
        rbytes = rpath.read_bytes()

        bid = f"APPROVED-{GID}-r01"
        manifest = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.11", revision=1, supersedes=None,
            id=bid, status="approved", lineage_id=LINEAGE, authority=[KEY],
            approves=dict(review_id=rev_id, review_checksum=digest(rbytes), gup_id=GID, gup_checksum=digest(gup_bytes)),
            components=[
                dict(kind="edges", path=str(cpath.relative_to(temp)), checksum=digest(csv_bytes)),
                dict(kind="validation", path=str(REPORT), checksum=digest(report_bytes)),
            ],
            edge_csv_checksum=digest(csv_bytes),
            operation_index=oi, operation_index_checksum=oi_sha,
            node_operations=dict(count=node_count),
            reviewer_checklist=dict(canonical_files_modified=False, registry_files_modified=False, source_files_modified=False),
        )
        mpath = app_dir / f"{bid}.yaml"
        mpath.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        bundle = Bundle(
            bundle_id=bid, book_id="sd", manifest_path=mpath, edges_path=cpath,
            review_id=rev_id, review_path=rpath, gup_id=GID, gur_id=None,
            packet_id="cross-packet", constitution_version="1.11", manifest=manifest, review=rdict,
        )
        verification = run_verify_bundle(bundle, temp)
        if not run_apply:
            return verification, None, {}
        batch = run_integrate(temp, "shadowdark", [bundle], integration_id="INT-TEST-0142", dry_run=False)
        p = CanonicalPaths(temp, "shadowdark")
        actual_hashes = {
            EDGE: digest(p.edges.read_bytes()),
            NODES: digest(p.nodes.read_bytes()),
            GRAPH_JSON: digest(p.graph_json.read_bytes()),
            REG: digest(p.registry.read_bytes()),
        }
        return verification, batch, actual_hashes


def verify_bundle_outputs(files, projection, tests):
    require(len(files) == 4, "Expected 4 bundle components")
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == {PROJ, CSV, REPORT, GUP}, "Component paths mismatch")
    gup = yaml.safe_load(data[GUP])
    require(
        gup["id"] == GID
        and gup["lineage_id"] == LINEAGE
        and gup["revision"] == 1
        and gup["supersedes"] is None
        and gup["authority"] == [KEY]
        and "operation_model" not in gup
        and len(gup["operation_index"]["updates"]) == 3
        and len(gup["operation_index"]["additions"]) == 6
        and len(gup["operation_index"]["pending_additions"]) == 16
        and len(gup["node_changes"]["additions_proposed"]) == 11
        and not gup["node_changes"]["activate_registered"],
        "GUP shape drift",
    )
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    verdict, batch, actual_hashes = verify_integrator_e2e(data[GUP], data[CSV], data[REPORT], projection)
    require(
        all(c.passed for c in verdict.checks) and not verdict.blocking_failures,
        [(c.name, c.detail) for c in verdict.checks if not c.passed],
    )
    require(batch is not None, "Isolated integrate() did not return batch")
    for rel, sha in actual_hashes.items():
        require(sha == projection["projected_files"][rel], ("Isolated standard apply hash mismatch", rel, sha, projection["projected_files"][rel]))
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
