"""Build DEC-2026-0137 / DEC-2026-0138 r02 (cross-book per-weapon M/R attack modes, pike reach, range/distance linkage, CS3 weapons table, and Core 2-slot costs).

Generates and publishes deterministic create-only successor bundle `GUP-MIG-DEC-2026-0137-r02`
(revision 2, superseding `GUP-MIG-DEC-2026-0137-r01` and consuming `REV-GUP-MIG-DEC-2026-0137-r01-r01`)
under joint authority `[DEC-2026-0137, DEC-2026-0138]` against `INT-20261225-001` under Constitution 1.11:
- Registers 1 new CS3 table node: `tbl_new_gear_weapons` (`New Gear Weapons Table`, kind `tbl`, blank subtype).
- Applies Option A1 row permutation (`1..34` unchanged, Core 2-slot costs `sd07`/`sd17`/`sd20` at CSV rows
  `35..37` as ordinary additions, and sole `tbl_new_gear_weapons` constraint at CSV row `38` as
  `pending_additions: [38]`), yielding monotonic `1..38` append order (`37` ordinary + `1` pending),
  `2,036` assertions (`1,998` preserved byte-for-byte), `765` canonical nodes, `1,060` registry rows,
  `33` exact derived endpoint degree deltas, and `269` snapshot-rebound evidence records.
- Verifies real end-to-end staged `adnd1e_integrator.integrate.verify_bundle` and isolated
  `adnd1e_integrator.integrate.integrate` with `node_operations.count == 1` (`tbl_new_gear_weapons`)
  matching projected canonical/registry release bytes identically without modifying Integrator code.
"""
import argparse
from collections import Counter
import csv
import io
import itertools
import json
from pathlib import Path
import re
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

KEY = "DEC-2026-0137"
KEY_SUPP = "DEC-2026-0138"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
DEC_SUPP = SD / f"escalations/decisions/{KEY_SUPP}.yaml"
PIN = "sha256:f018674e9141e55d512b0cae7838c60fd380c493aa968c5142ae75012354e71b"
PIN_SUPP = "sha256:9392232c21f92589f6f4b9842da734f356217bf0bdd926ec1763938fa051f0ea"
BASE = SD / "manifests/INT-20261225-001.json"
ART = BOOKS / "sd/artifacts"

REV_ID = f"REV-GUP-MIG-{KEY}-r01-r01"
REV_PATH = ART / f"reviews/{REV_ID}.yaml"
REV_PIN = "sha256:4b04ccfb12d188fb963d427fefdfd1d9f48361a65f4c55174e064617d3de9148"

GID_R01 = f"GUP-MIG-{KEY}-r01"
R01_PINS = {
    str(ART / f"evidence/{KEY}/r01/projection.json"): "sha256:290e6e707c8926ab91178afa1ed092495eaacfeb29371addb4aa4291cc0d6b39",
    str(ART / f"gup/{GID_R01}.edges.csv"): "sha256:e503884adc1cbaf117aacb352e076e14b26d07533582e51ab4b2b8a35bb40428",
    str(Path(f"build/reports/{GID_R01}.validation.json")): "sha256:c4ebd3916c64501e8c160eeba959593f5f0dc3e1efe4ff9969d060ff44047225",
    str(ART / f"gup/{GID_R01}.yaml"): "sha256:752a23166f21823edbafe82ead31fc21e20d8de33c020939ffc5d2618403a0e2",
}

GID = f"GUP-MIG-{KEY}-r02"
GUP = ART / f"gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJECTION = ART / f"evidence/{KEY}/r02/projection.json"
EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")

SD_PID = "shadowdark:SD:characters:gear:weapons-table"
CS2_PID = "shadowdark:CS2:characters:new-weapons:new-weapons-table"
CS3_PID = "shadowdark:CS3:gameplay:new-gear:weapons-table"
PRIMARY_PIDS = [SD_PID, CS2_PID, CS3_PID]

NEW_NODE_ID = "tbl_new_gear_weapons"
NEW_NODE_LABEL = "New Gear Weapons Table"
PENDING_AID = "4feca639c899b4db04535870bcf589bbce41b532216b4974b19d3a2be75d97ec"
SHURIKEN_SPEED_AID = "d01c7d07ffdffe0bdda5d2b6829328610d6754b7d8c9df224db68c2ed6a19ac1"
SHURIKEN_DAMAGE_AID = "52259be4dca4412e77891495804707f9b113d2b34b9b9255fdda67dec3bb2c2d"
THROWN_MOD_AID = "30f8af81d3394f4dd8a96b59a148c328ad2ac73c68f6f270e2660f3028204af1"


def inputs():
    """Verify DEC-2026-0137, DEC-2026-0138, REV-0137-r01-r01, r01 immutability, INT-20261225-001, Constitution 1.11, and coverage pins."""
    require(digest((ROOT / DEC).read_bytes()) == PIN, "DEC-2026-0137 drift")
    require(digest((ROOT / DEC_SUPP).read_bytes()) == PIN_SUPP, "DEC-2026-0138 drift")
    require(digest((ROOT / REV_PATH).read_bytes()) == REV_PIN, "REV-0137-r01-r01 drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    doc_supp = yaml.safe_load((ROOT / DEC_SUPP).read_bytes())
    rev = yaml.safe_load((ROOT / REV_PATH).read_bytes())
    require(
        doc["id"] == KEY
        and doc["status"] == "approved"
        and doc["constitution_version"] == "1.11"
        and doc["escalation_id"] == "ESC-2026-12-25T05.26.40.154Z",
        "DEC-2026-0137 metadata drift",
    )
    require(
        doc_supp["id"] == KEY_SUPP
        and doc_supp["status"] == "approved"
        and doc_supp["constitution_version"] == "1.11"
        and doc_supp["escalation_id"] == "ESC-2026-12-25T06.03.10.603Z"
        and doc_supp["authority"] == [KEY, KEY_SUPP]
        and doc_supp["successor"]["id"] == GID
        and doc_supp["successor"]["revision"] == 2
        and doc_supp["successor"]["supersedes"] == GID_R01
        and doc_supp["successor"]["consumes_review"] == REV_ID,
        "DEC-2026-0138 metadata drift",
    )
    require(
        rev["id"] == REV_ID
        and rev["overall_disposition"] == "revision_required"
        and rev["reviewed_gup"]["id"] == GID_R01
        and any(b["id"] == "cs3-registration-order" for b in rev.get("blocking_findings") or []),
        "REV-0137-r01-r01 metadata drift",
    )
    verify_constitution_1_11(ROOT)
    verify_historical_releases(ROOT)

    base = json.loads((ROOT / BASE).read_bytes())
    release = base["release"]["data"]
    require(
        base["id"] == "INT-20261225-001"
        and base["constitution_version"] == "1.11"
        and base["counts"]["after"] == {"edges": 1998, "nodes": 764, "registry": 1059}
        and base["counts"]["assertion_evidence_after"] == 269
        and len(release) == 13,
        "Baseline INT-20261225-001 drift",
    )

    builder_owned = set(doc_supp.get("exact_diff") or {})
    pins = {
        str(DEC): PIN,
        str(DEC_SUPP): PIN_SUPP,
        str(REV_PATH): REV_PIN,
        str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN,
    }
    pins.update(R01_PINS)
    pins.update({item["path"]: item["checksum"] for item in doc["evidence"]})
    for item in doc_supp["evidence"]:
        if item["path"] in builder_owned:
            continue
        require(pins.get(item["path"], item["checksum"]) == item["checksum"], ("Supp pin conflict", item["path"]))
        pins[item["path"]] = item["checksum"]
    for path, sha in release.items():
        require(pins.get(path, sha) == sha, ("Pin conflict", path))
        pins[path] = sha
    verify_inputs(ROOT, pins)

    live_edges, live_ev = retrieval.verified_snapshot()
    require(len(live_edges) == 1998 and len(live_ev) == 269, (len(live_edges), len(live_ev)))

    cov = doc["coverage"]
    inv = json.loads((ROOT / cov["analyst_inventory"]).read_bytes())
    scope = [l.strip() for l in (ROOT / cov["scope_file"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    require(scope == PRIMARY_PIDS and list(inv["units"]) == PRIMARY_PIDS, "Scope drift")
    snapshot, ok = ma.scan(ROOT, "shadowdark", set(PRIMARY_PIDS))
    snapshot["node_screen"] = dict(sorted(snapshot["node_screen"].items()))
    require(
        ok
        and not snapshot["citation_failures"]
        and snapshot["source_snapshot"] == cov["source_snapshot"] == inv["source_snapshot"]
        and snapshot["snapshot"] == cov["audit_snapshot"],
        "Baseline mechanical audit drift",
    )
    return doc, doc_supp, pins, release, inv, snapshot


def _registration_review_stub(node_proposals):
    """Minimal Review node_registry_decisions structure for registration-aware read_operations checks."""
    return {
        "node_registry_decisions": [
            {
                "proposed_id": p["proposed_id"],
                "submitted_label": p["proposed_label"],
                "kind": p["kind"],
                "subtype": p["subtype"],
                "disposition": "approved",
                "basis": p["why_needed"],
                "edges_depending_on_it": list(p["edges_depending_on_it"]),
            }
            for p in node_proposals
        ]
    }


def validate_row_classification(rows, index, registered_nodes):
    """Enforce exact ordinary vs pending_additions partition: only rows referencing a registered node may be pending."""
    reg = set(registered_nodes)
    for entry in index.get("additions") or []:
        row = rows[entry["csv_row"] - 1]
        needed = reg & {row["source_id"], row["target_id"]}
        require(not needed, ("Ordinary row depends on registered node", entry["csv_row"], sorted(needed)))
    for entry in index.get("pending_additions") or []:
        row = rows[entry["csv_row"] - 1]
        needed = reg & {row["source_id"], row["target_id"]}
        require(bool(needed), ("False pending dependency: row does not reference a registered node", entry["csv_row"], row))


def plan(doc, doc_supp, edges, registry, lookup):
    """Validate tbl_new_gear_weapons and all 38 additions in DEC-2026-0138 Option A1 order (1..37 ordinary, 38 pending)."""
    mig = doc["canonical_migration"]
    succ = doc_supp["successor"]
    expected_perm = list(range(1, 35)) + [36, 37, 38, 35]
    require(
        not mig["updates"]
        and not mig["removals"]
        and len(mig["additions"]) == 38
        and mig["new_nodes"] == [{"id": NEW_NODE_ID, "label": NEW_NODE_LABEL, "kind": "tbl", "subtype": ""}]
        and succ["r01_csv_rows_in_r02_order"] == expected_perm
        and succ["registration"] == NEW_NODE_ID
        and succ["pending_assertion_id"] == PENDING_AID,
        "Decision canonical_migration / successor shape drift",
    )

    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    reg_labels = {r.values["id"]: r.values["label"] for r in registry.rows}
    require(
        NEW_NODE_ID not in reg_labels
        and norm(NEW_NODE_LABEL) not in set(map(norm, reg_labels.values()))
        and NEW_NODE_ID not in (ROOT / IDENTITY_REDIRECTS).read_text(encoding="utf-8"),
        "New node identity collision",
    )
    allowed_nodes = set(reg_labels) | {NEW_NODE_ID}

    existing_ids = {aid(e) for e in edges}
    require(len(existing_ids) == len(edges), "Baseline duplicate assertion")
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")

    by_r01_row = {item["csv_row"]: item for item in mig["additions"]}
    require(set(by_r01_row) == set(range(1, 39)), "DEC-2026-0137 row numbering drift")

    additions, rows = [], []
    seen_new = set()
    for r02_idx, r01_row in enumerate(succ["r01_csv_rows_in_r02_order"], 1):
        item = by_r01_row[r01_row]
        row = dict(item["row"])
        ref = aid(row)
        require(ref == item["assertion_id"], ("Computed ID mismatch", r02_idx, ref, item["assertion_id"]))
        require(ref not in existing_ids and ref not in seen_new, ("Assertion collision", r02_idx, ref))
        seen_new.add(ref)
        require(row["source_id"] in allowed_nodes and row["target_id"] in allowed_nodes, ("Unknown endpoint", r02_idx, row))
        pid = item["target_passage_id"]
        require(pid in lookup and lookup[pid]["citation_code"] == row["book"], ("Book/passage mismatch", r02_idx, pid, row["book"]))
        lines = lookup[pid]["text"].splitlines()
        ln = item["source_line"]
        require(1 <= ln <= len(lines) and lines[ln - 1].strip(), ("Invalid source line", r02_idx, pid, ln))
        derived = vocab.polarity_for(row["edge_type"])
        if derived:
            require((row["polarity"], row["polarity_basis"]) == derived, ("Derived polarity mismatch", r02_idx, row))
        else:
            require(row["polarity_basis"] == "read" and bool(row["polarity"]), ("Authored polarity mismatch", r02_idx, row))
        additions.append(dict(
            csv_row=r02_idx,
            r01_csv_row=r01_row,
            ref=ref,
            source_line=ln,
            target_passage_id=pid,
            mode=item.get("mode"),
            pending_on_registration=(NEW_NODE_ID in (row["source_id"], row["target_id"])),
            row=row,
        ))
        rows.append(row)

    # Confirm exact A1 positions: 35..37 are Core 2-slot costs (sd07, sd17, sd20); 38 is sole CS3 table constraint
    require(
        [additions[i]["row"]["source_id"] for i in (34, 35, 36)]
        == ["weapon_bastard_sword", "weapon_greataxe", "weapon_greatsword"]
        and all(additions[i]["row"]["target_id"] == "rule_gear_capacity" for i in (34, 35, 36))
        and additions[37]["ref"] == PENDING_AID
        and additions[37]["row"]["source_id"] == NEW_NODE_ID
        and additions[37]["pending_on_registration"] is True
        and all(not a["pending_on_registration"] for a in additions[:37]),
        "DEC-2026-0138 Option A1 row positions drift",
    )

    # Confirm exact per-book counts: SD 22 (18 modes + 1 distance + 3 slots), CS2 12 (11 modes + 1 reach), CS3 4 (3 modes + 1 table)
    require(Counter(r["book"] for r in rows) == {"SD": 22, "CS2": 12, "CS3": 4}, Counter(r["book"] for r in rows))

    # Confirm exact mode breakdown: SD 12M/6R, CS2 5M/6R, CS3 2M/1R, CS1 0/0, 6 dual-mode weapons
    mode_rows = [r for r in rows if r["edge_type"] == "GATES" and r["target_id"] in ("cbt_melee_attack", "cbt_ranged_attack")]
    require(len(mode_rows) == 32, len(mode_rows))
    by_book_mode = Counter((r["book"], r["target_id"]) for r in mode_rows)
    require(
        by_book_mode == {
            ("SD", "cbt_melee_attack"): 12,
            ("SD", "cbt_ranged_attack"): 6,
            ("CS2", "cbt_melee_attack"): 5,
            ("CS2", "cbt_ranged_attack"): 6,
            ("CS3", "cbt_melee_attack"): 2,
            ("CS3", "cbt_ranged_attack"): 1,
        },
        dict(by_book_mode),
    )
    modes_by_weapon = {}
    for r in mode_rows:
        modes_by_weapon.setdefault(r["source_id"], set()).add(r["target_id"])
    dual = sorted(w for w, ms in modes_by_weapon.items() if len(ms) == 2)
    require(
        len(modes_by_weapon) == 26
        and dual == ["weapon_dagger", "weapon_handaxe", "weapon_javelin", "weapon_razor_chain", "weapon_spear", "weapon_whip"],
        (len(modes_by_weapon), dual),
    )

    index = dict(
        additions=[dict(csv_row=a["csv_row"], ref=a["ref"]) for a in additions if not a["pending_on_registration"]],
        pending_additions=[dict(csv_row=a["csv_row"], ref=a["ref"]) for a in additions if a["pending_on_registration"]],
        updates=[],
    )
    validate_row_classification(rows, index, {NEW_NODE_ID})

    oi_sha = digest(json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    csv_sha = digest(_rows_csv(rows).encode())
    require(oi_sha == succ["operation_index_checksum"], ("operation_index_checksum mismatch", oi_sha, succ["operation_index_checksum"]))
    require(csv_sha == succ["expected_csv_checksum"], ("CSV checksum mismatch", csv_sha, succ["expected_csv_checksum"]))

    node_proposals = [
        dict(
            proposed_id=NEW_NODE_ID,
            proposed_label=NEW_NODE_LABEL,
            kind="tbl",
            subtype="",
            already_canonical=False,
            why_needed=f"{KEY} / {KEY_SUPP} registers CS3 p. 20 NEW GEAR > WEAPONS TABLE as a distinct range-constraining table.",
            edges_depending_on_it=[a["ref"] for a in additions if a["pending_on_registration"]],
        )
    ]
    parsed = read_operations(
        {"operation_index": index, "node_operations": {"count": 1}},
        _registration_review_stub(node_proposals),
        len(rows),
    )
    require(
        parsed.additions == list(range(1, 38))
        and parsed.pending_additions == [38]
        and parsed.added_rows == list(range(1, 39))
        and not parsed.updates
        and len(parsed.registrations) == 1
        and parsed.registrations[0].node_id == NEW_NODE_ID,
        parsed.summary(),
    )
    return dict(
        updates=[],
        additions=additions,
        rows=rows,
        index=index,
        new_nodes=mig["new_nodes"],
        node_proposals=node_proposals,
    )


def replay(edges, ops, index, csv_rows):
    """Append the 37 ordinary additions then 1 pending addition in exact monotonic order, preserving all 1,998 baseline rows."""
    validate_row_classification(csv_rows, index, {NEW_NODE_ID})
    parsed = read_operations(
        {"operation_index": index, "node_operations": {"count": 1}},
        _registration_review_stub(ops["node_proposals"]),
        len(csv_rows),
    )
    require(
        parsed.additions == list(range(1, 38))
        and parsed.pending_additions == [38]
        and parsed.added_rows == list(range(1, 39))
        and not parsed.updates
        and len(parsed.registrations) == 1,
        parsed.summary(),
    )
    require(len(csv_rows) == 38 and csv_rows == ops["rows"], "CSV rows drift")
    ordered = [dict(csv_rows[i - 1]) for i in parsed.added_rows]
    out = [dict(r) for r in edges] + ordered
    require(len(out) == 2036 and len({aid(r) for r in out}) == 2036, len(out))
    require(out[:1998] == edges, "Baseline row drift")
    return out


def rebuild(graph, registry, doc):
    """Register tbl_new_gear_weapons, recompute derived degrees (matching unchanged integrate.integrate order), and verify exact 33 deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    require(len(old) == 764 and len(registry.rows) == 1059, (len(old), len(registry.rows)))
    require(NEW_NODE_ID not in registry.ids, "tbl_new_gear_weapons already registered")
    registry.add(dict(id=NEW_NODE_ID, label=NEW_NODE_LABEL, kind="tbl", degree="0", roles="", subtype=""))

    meta = {entry.values["id"]: entry.values for entry in registry.rows}
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in (meta | old).items()},
        {i: r["kind"] for i, r in (meta | old).items()},
        {},
        tier2_enabled=False,
    )
    after_nodes = {n["id"]: dict(n, subtype=old.get(n["id"], meta[n["id"]])["subtype"]) for n in rebuilt}
    require(set(after_nodes) == set(old) | {NEW_NODE_ID} and len(after_nodes) == 765, "Canonical node set drift")
    # Preserve rebuild_nodes() deterministic alphabetical order so unchanged adnd1e_integrator.integrate.integrate() matches byte-for-byte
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

    expected_deltas = doc["canonical_migration"]["affected_endpoint_degrees_expected_delta"]
    require({k: v["delta"] for k, v in deltas.items()} == expected_deltas, (deltas, expected_deltas))

    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        if nid in after_nodes:
            r["degree"] = str(after_nodes[nid]["degree"])
            r["roles"] = after_nodes[nid]["roles"]
    require(len(registry.rows) == 1060, len(registry.rows))
    return dict(sorted(deltas.items()))


def coverage(doc, inv, edges, audit, links, lookup, ops):
    """Expand grouped Analyst observations into individual direct 1-step checks + carry forward 39 CS2 paths."""
    active = {aid(e): e for e in edges}
    selected_by_pid = {pid: set(audit["units"][pid]["selected"]) for pid in PRIMARY_PIDS}

    def find_aid(src, etype, tgt, *, book=None, aspect=None):
        hits = [
            k for k, e in active.items()
            if e["source_id"] == src and e["edge_type"] == etype and e["target_id"] == tgt
            and (book is None or e["book"] == book)
            and (aspect is None or e["aspect"] == aspect)
        ]
        require(len(hits) == 1, (src, etype, tgt, book, aspect, hits))
        return hits[0]

    new_aids = {a["ref"] for a in ops["additions"]}
    entries, removal_tests = [], []
    seen_entry_ids = set()
    covered_analyst_ids = set()

    def add_entry(entry_id, analyst_id, pid, lines, effect, disp, refs, basis, *, reason=None, add_test=True):
        require(entry_id not in seen_entry_ids, ("Duplicate coverage id", entry_id))
        seen_entry_ids.add(entry_id)
        covered_analyst_ids.add(analyst_id)
        rec = dict(
            finding_id=entry_id,
            analyst_finding=analyst_id,
            source_ref=pid,
            source_id=lookup[pid]["source_id"],
            lines=list(lines),
            effect=effect,
            disposition=disp,
            basis=basis,
        )
        if reason is not None:
            rec["reason"] = reason
        if refs is not None:
            for r in refs:
                require(r in active, (entry_id, r))
            require(refs[0] in selected_by_pid[pid], (entry_id, pid, refs[0]))
            rec["references"] = list(refs)
            if add_test:
                removal_tests.append(dict(
                    finding_id=entry_id,
                    analyst_finding=analyst_id,
                    source_ref=pid,
                    remove_assertion=refs[0],
                    selected_passage=links[refs[0]]["passage_id"],
                    references=list(refs),
                    impact=effect,
                ))
        entries.append(rec)

    def add_weapon_existing(analyst_id, pid, lines, wid, wlabel, book, *, damage=True, props=(), extra_existing=()):
        """Expand a grouped existing-weapon Analyst finding into individual 1-step direct checks."""
        add_entry(
            f"{analyst_id}__classified", analyst_id, pid, lines,
            f"{wlabel} classified as equipment category weapon",
            "represented", [find_aid(wid, "CLASSIFIED_AS", "item_weapon", book=book)],
            f"{KEY} — existing {book} weapon classification (expanded from {analyst_id})",
        )
        if damage:
            add_entry(
                f"{analyst_id}__damage", analyst_id, pid, lines,
                f"{wlabel} damage die feeds combat damage roll",
                "represented", [find_aid(wid, "FEEDS_INTO", "cbt_damage_roll", book=book)],
                f"{KEY} — existing {book} damage die (expanded from {analyst_id})",
            )
        for prop_id, prop_name in props:
            add_entry(
                f"{analyst_id}__{prop_id}", analyst_id, pid, lines,
                f"{wlabel} gates {prop_name} property",
                "represented", [find_aid(wid, "GATES", prop_id, book=book)],
                f"{KEY} — existing {book} property gate (expanded from {analyst_id})",
            )
        for suffix, eff, ref in extra_existing:
            add_entry(
                f"{analyst_id}__{suffix}", analyst_id, pid, lines, eff,
                "represented", [ref],
                f"{KEY} — existing {book} mechanic (expanded from {analyst_id})",
            )

    def add_proposed(entry_id, pid, lines, effect, ref, note, *, analyst_id=None):
        require(ref in new_aids, (entry_id, ref))
        add_entry(entry_id, analyst_id or entry_id, pid, lines, effect, "proposed", [ref], f"{KEY} — {note}")

    inv_by_id = {}
    for pid in PRIMARY_PIDS:
        for f in inv["units"][pid]:
            inv_by_id[f["id"]] = (pid, f)
    require(len(inv_by_id) == 88, len(inv_by_id))

    # --- SD p. 37 WEAPONS TABLE (47 Analyst findings: sd01..sd47) ---
    add_entry("sd01", "sd01", SD_PID, [1], inv_by_id["sd01"][1]["effect"], "excluded", None, f"{KEY} — structural heading", reason="nonmechanical", add_test=False)
    add_entry("sd02", "sd02", SD_PID, [3], inv_by_id["sd02"][1]["effect"], "represented", [find_aid("tbl_weapons", "CONSTRAINS", "cbt_attack_roll", book="SD")], f"{KEY} — existing SD table range constraint")
    add_entry("sd03", "sd03", SD_PID, [3], inv_by_id["sd03"][1]["effect"], "excluded", None, f"{KEY} — numeric weapon prices excluded per Constitution 1 & 4", reason="numeric", add_test=False)
    add_entry("sd04", "sd04", SD_PID, [4], inv_by_id["sd04"][1]["effect"], "excluded", None, f"{KEY} — table separator formatting", reason="nonmechanical", add_test=False)

    sd_specs = [
        ("sd05", [5], "weapon_bastard_sword", "Bastard Sword", [("rule_versatile", "Versatile")]),
        ("sd08", [6], "weapon_club", "Club", []),
        ("sd10", [7], "weapon_crossbow", "Crossbow", [("rule_two_handed", "Two-Handed"), ("rule_loading", "Loading")]),
        ("sd12", [8], "weapon_dagger", "Dagger", [("rule_finesse", "Finesse"), ("rule_thrown", "Thrown")]),
        ("sd15", [9], "weapon_greataxe", "Greataxe", [("rule_versatile", "Versatile")]),
        ("sd18", [10], "weapon_greatsword", "Greatsword", [("rule_two_handed", "Two-Handed")]),
        ("sd21", [11], "weapon_javelin", "Javelin", [("rule_thrown", "Thrown")]),
        ("sd24", [12], "weapon_longbow", "Longbow", [("rule_two_handed", "Two-Handed")]),
        ("sd26", [13], "weapon_longsword", "Longsword", []),
        ("sd28", [14], "weapon_mace", "Mace", []),
        ("sd30", [15], "weapon_shortbow", "Shortbow", [("rule_two_handed", "Two-Handed")]),
        ("sd32", [16], "weapon_shortsword", "Shortsword", []),
        ("sd34", [17], "weapon_spear", "Spear", [("rule_thrown", "Thrown")]),
        ("sd37", [18], "weapon_staff", "Staff", [("rule_two_handed", "Two-Handed")]),
        ("sd39", [19], "weapon_warhammer", "Warhammer", [("rule_two_handed", "Two-Handed")]),
    ]
    for fid, lines, wid, wlbl, props in sd_specs:
        add_weapon_existing(fid, SD_PID, lines, wid, wlbl, "SD", props=props)

    sd_modes = [
        ("sd06", [5], "weapon_bastard_sword", "cbt_melee_attack"),
        ("sd09", [6], "weapon_club", "cbt_melee_attack"),
        ("sd11", [7], "weapon_crossbow", "cbt_ranged_attack"),
        ("sd13", [8], "weapon_dagger", "cbt_melee_attack"),
        ("sd14", [8], "weapon_dagger", "cbt_ranged_attack"),
        ("sd16", [9], "weapon_greataxe", "cbt_melee_attack"),
        ("sd19", [10], "weapon_greatsword", "cbt_melee_attack"),
        ("sd22", [11], "weapon_javelin", "cbt_melee_attack"),
        ("sd23", [11], "weapon_javelin", "cbt_ranged_attack"),
        ("sd25", [12], "weapon_longbow", "cbt_ranged_attack"),
        ("sd27", [13], "weapon_longsword", "cbt_melee_attack"),
        ("sd29", [14], "weapon_mace", "cbt_melee_attack"),
        ("sd31", [15], "weapon_shortbow", "cbt_ranged_attack"),
        ("sd33", [16], "weapon_shortsword", "cbt_melee_attack"),
        ("sd35", [17], "weapon_spear", "cbt_melee_attack"),
        ("sd36", [17], "weapon_spear", "cbt_ranged_attack"),
        ("sd38", [18], "weapon_staff", "cbt_melee_attack"),
        ("sd40", [19], "weapon_warhammer", "cbt_melee_attack"),
    ]
    for fid, lines, wid, tgt in sd_modes:
        add_proposed(fid, SD_PID, lines, inv_by_id[fid][1]["effect"], find_aid(wid, "GATES", tgt, book="SD"), "Q1 Option 1A weapon attack mode")

    # Q4 Option 4B: sd07, sd17, sd20 explicitly promoted into scope as Core 2-slot costs
    for fid, lines, wid in [
        ("sd07", [5], "weapon_bastard_sword"),
        ("sd17", [9], "weapon_greataxe"),
        ("sd20", [10], "weapon_greatsword"),
    ]:
        add_proposed(
            fid, SD_PID, lines,
            f"{wid} occupies two gear slots feeding gear capacity (promoted in-scope by DEC-2026-0137 Q4 Option 4B)",
            find_aid(wid, "FEEDS_INTO", "rule_gear_capacity", book="SD"),
            "Q4 Option 4B Core 2-slot cost (overrides provisional deferral in sealed Analyst inventory)",
        )

    # SD p. 37 properties & footer prose (expanded into individual 1-step checks)
    add_entry("sd41__str", "sd41", SD_PID, [21], "Strength feeds Finesse attack stat choice", "represented", [find_aid("abil_strength", "FEEDS_INTO", "rule_finesse", book="SD")], f"{KEY} — existing SD Finesse STR input (expanded from sd41)")
    add_entry("sd41__dex", "sd41", SD_PID, [21], "Dexterity feeds Finesse attack stat choice", "represented", [find_aid("abil_dexterity", "FEEDS_INTO", "rule_finesse", book="SD")], f"{KEY} — existing SD Finesse DEX input (expanded from sd41)")
    add_entry("sd41__modifies", "sd41", SD_PID, [21], "Finesse modifies attack roll stat choice", "represented", [find_aid("rule_finesse", "MODIFIES", "cbt_attack_roll", book="SD")], f"{KEY} — existing SD Finesse attack modifier (expanded from sd41)")
    add_entry("sd42", "sd42", SD_PID, [23], inv_by_id["sd42"][1]["effect"], "represented", [find_aid("rule_loading", "CONSTRAINS", "ex_movement", book="SD")], f"{KEY} — existing SD Loading movement constraint")
    add_entry("sd43__str", "sd43", SD_PID, [25], "Strength feeds Thrown attack stat", "represented", [find_aid("abil_strength", "FEEDS_INTO", "rule_thrown", book="SD")], f"{KEY} — existing SD Thrown STR input (expanded from sd43)")
    add_entry("sd43__modifies", "sd43", SD_PID, [25], "Thrown modifies attack roll for ranged use", "represented", [find_aid("rule_thrown", "MODIFIES", "cbt_attack_roll", book="SD")], f"{KEY} — existing SD Thrown attack modifier preserved unchanged (expanded from sd43)")
    add_entry("sd44", "sd44", SD_PID, [27], inv_by_id["sd44"][1]["effect"], "represented", [find_aid("rule_two_handed", "CONSTRAINS", "cbt_attack_roll", book="SD")], f"{KEY} — existing SD Two-handed constraint")
    add_entry("sd45", "sd45", SD_PID, [29], inv_by_id["sd45"][1]["effect"], "represented", [find_aid("rule_versatile", "MODIFIES", "cbt_damage_roll", book="SD")], f"{KEY} — existing SD Versatile damage modifier")
    add_entry("sd46__melee_type", "sd46", SD_PID, [31], "Weapon types prose defines melee (M) attack mode eligibility", "proposed", [find_aid("weapon_bastard_sword", "GATES", "cbt_melee_attack", book="SD")], f"{KEY} — Q1 Option 1A melee type semantics represented across all 19 M/M-R weapons (expanded from sd46)", add_test=False)
    add_entry("sd46__ranged_type", "sd46", SD_PID, [31], "Weapon types prose defines ranged (R) attack mode eligibility", "proposed", [find_aid("weapon_crossbow", "GATES", "cbt_ranged_attack", book="SD")], f"{KEY} — Q1 Option 1A ranged type semantics represented across all 13 R/M-R weapons (expanded from sd46)", add_test=False)

    dist_aid = find_aid("rule_distance", "FEEDS_INTO", "tbl_weapons", book="SD")
    tbl_weapons_aid = find_aid("tbl_weapons", "CONSTRAINS", "cbt_attack_roll", book="SD")
    add_proposed("sd47__distance", SD_PID, [33], "Distances (SD p. 85) supply close/near/far range bands to Weapons Table", dist_aid, "Q3 Option 3A rule_distance FEEDS_INTO tbl_weapons", analyst_id="sd47")
    add_entry(
        "sd47__distance_path", "sd47", SD_PID, [33],
        "Two-step weapon range path from Distances through Weapons Table to Attack Roll",
        "proposed", [dist_aid, tbl_weapons_aid],
        f"{KEY} — Q3 Option 3A sequential 2-step path rule_distance -> tbl_weapons -> cbt_attack_roll (no transitive shortcut)",
    )

    # --- CS2 p. 17 NEW WEAPONS TABLE (32 Analyst findings: cs2_01..cs2_32) ---
    add_entry("cs2_01", "cs2_01", CS2_PID, [1], inv_by_id["cs2_01"][1]["effect"], "excluded", None, f"{KEY} — structural heading", reason="nonmechanical", add_test=False)
    add_entry("cs2_02", "cs2_02", CS2_PID, [3], inv_by_id["cs2_02"][1]["effect"], "represented", [find_aid("tbl_new_weapons", "CONSTRAINS", "cbt_attack_roll", book="CS2")], f"{KEY} — existing CS2 table range constraint")
    add_entry("cs2_03", "cs2_03", CS2_PID, [3], inv_by_id["cs2_03"][1]["effect"], "excluded", None, f"{KEY} — numeric weapon prices excluded per Constitution 1 & 4", reason="numeric", add_test=False)
    add_entry("cs2_04", "cs2_04", CS2_PID, [4], inv_by_id["cs2_04"][1]["effect"], "excluded", None, f"{KEY} — table separator formatting", reason="nonmechanical", add_test=False)

    cs2_existing = [
        ("cs2_05", [5], "weapon_blowgun", "Blowgun", True, [], []),
        ("cs2_07", [6], "weapon_bolas", "Bolas", False, [], []),
        ("cs2_09", [7], "weapon_morningstar", "Morningstar", True, [("rule_versatile", "Versatile")], []),
        ("cs2_11", [8], "weapon_pike", "Pike", True, [("rule_two_handed", "Two-Handed")], [("gear_slots", "Pike feeds gear capacity (2 slots)", find_aid("weapon_pike", "FEEDS_INTO", "rule_gear_capacity", book="CS2"))]),
        ("cs2_14", [9], "weapon_razor_chain", "Razor Chain", True, [("rule_finesse", "Finesse"), ("rule_lash", "Lash")], []),
        ("cs2_17", [10], "weapon_scimitar", "Scimitar", True, [("rule_finesse", "Finesse")], []),
        ("cs2_19", [11], "weapon_shuriken", "Shuriken", True, [], []),
        ("cs2_21", [12], "weapon_sling", "Sling", True, [], []),
        ("cs2_23", [13], "weapon_whip", "Whip", True, [("rule_finesse", "Finesse"), ("rule_lash", "Lash")], []),
    ]
    for fid, lines, wid, wlbl, has_dmg, props, extras in cs2_existing:
        add_weapon_existing(fid, CS2_PID, lines, wid, wlbl, "CS2", damage=has_dmg, props=props, extra_existing=extras)

    cs2_modes = [
        ("cs2_06", [5], "weapon_blowgun", "cbt_ranged_attack"),
        ("cs2_08", [6], "weapon_bolas", "cbt_ranged_attack"),
        ("cs2_10", [7], "weapon_morningstar", "cbt_melee_attack"),
        ("cs2_12", [8], "weapon_pike", "cbt_melee_attack"),
        ("cs2_15", [9], "weapon_razor_chain", "cbt_melee_attack"),
        ("cs2_16", [9], "weapon_razor_chain", "cbt_ranged_attack"),
        ("cs2_18", [10], "weapon_scimitar", "cbt_melee_attack"),
        ("cs2_20", [11], "weapon_shuriken", "cbt_ranged_attack"),
        ("cs2_22", [12], "weapon_sling", "cbt_ranged_attack"),
        ("cs2_24", [13], "weapon_whip", "cbt_melee_attack"),
        ("cs2_25", [13], "weapon_whip", "cbt_ranged_attack"),
    ]
    for fid, lines, wid, tgt in cs2_modes:
        add_proposed(fid, CS2_PID, lines, inv_by_id[fid][1]["effect"], find_aid(wid, "GATES", tgt, book="CS2"), "Q1 Option 1A CS2 weapon attack mode")

    add_proposed(
        "cs2_13", CS2_PID, [8], inv_by_id["cs2_13"][1]["effect"],
        find_aid("weapon_pike", "MODIFIES", "cbt_melee_attack", book="CS2"),
        "Q2 Option 2A Pike extended melee reach (qualitative; numeric 2x stays in prose)",
    )

    # CS2 reprinted core properties (carried forward as genuine 2-step CS2->SD paths) & unique CS2 weapon rules
    reprint_finesse = [
        ("reprint_01", "cs2_26", "weapon_razor_chain", find_aid("weapon_razor_chain", "GATES", "rule_finesse", book="CS2"), find_aid("rule_finesse", "MODIFIES", "cbt_attack_roll", book="SD")),
        ("reprint_02", "cs2_26", "weapon_scimitar", find_aid("weapon_scimitar", "GATES", "rule_finesse", book="CS2"), find_aid("rule_finesse", "MODIFIES", "cbt_attack_roll", book="SD")),
        ("reprint_03", "cs2_26", "weapon_whip", find_aid("weapon_whip", "GATES", "rule_finesse", book="CS2"), find_aid("rule_finesse", "MODIFIES", "cbt_attack_roll", book="SD")),
    ]
    for eid, aid_src, wid, s1, s2 in reprint_finesse:
        add_entry(eid, aid_src, CS2_PID, [15], f"Reprinted Core Finesse via {wid} -> cbt_attack_roll", "represented", [s1, s2], f"{KEY} — carried-forward CS2->SD reprint path")
    add_entry("cs2_27", "cs2_27", CS2_PID, [17], inv_by_id["cs2_27"][1]["effect"], "represented", [find_aid("rule_lash", "MODIFIES", "cbt_ranged_attack", book="CS2")], f"{KEY} — existing CS2 Lash ranged retention")
    add_entry("reprint_04", "cs2_28", CS2_PID, [19], "Reprinted Core Two-handed via weapon_pike -> cbt_attack_roll", "represented", [find_aid("weapon_pike", "GATES", "rule_two_handed", book="CS2"), find_aid("rule_two_handed", "CONSTRAINS", "cbt_attack_roll", book="SD")], f"{KEY} — carried-forward CS2->SD reprint path")
    add_entry("reprint_05", "cs2_29", CS2_PID, [21], "Reprinted Core Versatile via weapon_morningstar -> cbt_damage_roll", "represented", [find_aid("weapon_morningstar", "GATES", "rule_versatile", book="CS2"), find_aid("rule_versatile", "MODIFIES", "cbt_damage_roll", book="SD")], f"{KEY} — carried-forward CS2->SD reprint path")
    add_entry("cs2_30", "cs2_30", CS2_PID, [23], inv_by_id["cs2_30"][1]["effect"], "represented", [find_aid("weapon_blowgun", "MODIFIES", "rule_hiding_and_sneaking", book="CS2")], f"{KEY} — existing CS2 Blowgun concealment")
    add_entry("cs2_31__speed", "cs2_31", CS2_PID, [25], "Bolas hit reduces legged target speed to close", "represented", [find_aid("weapon_bolas", "MODIFIES", "ex_movement", book="CS2")], f"{KEY} — existing CS2 Bolas speed reduction (expanded from cs2_31)")
    add_entry("cs2_31__escape_check", "cs2_31", CS2_PID, [25], "Bolas hit triggers voluntary escape check", "represented", [find_aid("weapon_bolas", "TRIGGERS", "rule_check", book="CS2")], f"{KEY} — existing CS2 Bolas escape check (expanded from cs2_31)")
    add_entry("cs2_31__str", "cs2_31", CS2_PID, [25], "Strength feeds Bolas escape check", "represented", [find_aid("abil_strength", "FEEDS_INTO", "weapon_bolas", book="CS2")], f"{KEY} — existing CS2 Bolas STR escape input (expanded from cs2_31)")
    add_entry("cs2_31__dex", "cs2_31", CS2_PID, [25], "Dexterity feeds Bolas escape check", "represented", [find_aid("abil_dexterity", "FEEDS_INTO", "weapon_bolas", book="CS2")], f"{KEY} — existing CS2 Bolas DEX escape input (expanded from cs2_31)")
    add_entry("cs2_32__speed", "cs2_32", CS2_PID, [27], "Shuriken grounded living-creature speed reduction", "represented", [SHURIKEN_SPEED_AID], f"{KEY} — existing CS2 Shuriken living-creature speed reduction preserved (expanded from cs2_32)")
    add_entry("cs2_32__damage", "cs2_32", CS2_PID, [27], "Shuriken grounded living-creature contact damage", "represented", [SHURIKEN_DAMAGE_AID], f"{KEY} — existing CS2 Shuriken living-creature contact damage preserved (expanded from cs2_32)")

    # --- CS3 p. 20 WEAPONS TABLE (9 Analyst findings: cs3_01..cs3_09) ---
    add_entry("cs3_01", "cs3_01", CS3_PID, [1], inv_by_id["cs3_01"][1]["effect"], "excluded", None, f"{KEY} — structural heading", reason="nonmechanical", add_test=False)
    add_proposed("cs3_02", CS3_PID, [3], inv_by_id["cs3_02"][1]["effect"], find_aid(NEW_NODE_ID, "CONSTRAINS", "cbt_attack_roll", book="CS3"), "Q3 Option 3A CS3 New Gear Weapons Table range constraint")
    add_entry("cs3_03", "cs3_03", CS3_PID, [3], inv_by_id["cs3_03"][1]["effect"], "excluded", None, f"{KEY} — numeric weapon prices excluded per Constitution 1 & 4", reason="numeric", add_test=False)
    add_entry("cs3_04", "cs3_04", CS3_PID, [4], inv_by_id["cs3_04"][1]["effect"], "excluded", None, f"{KEY} — table separator formatting", reason="nonmechanical", add_test=False)
    add_weapon_existing("cs3_05", CS3_PID, [5], "weapon_handaxe", "Handaxe", "CS3", props=[("rule_finesse", "Finesse"), ("rule_thrown", "Thrown")])
    add_proposed("cs3_06", CS3_PID, [5], inv_by_id["cs3_06"][1]["effect"], find_aid("weapon_handaxe", "GATES", "cbt_melee_attack", book="CS3"), "Q1 Option 1A CS3 Handaxe melee mode")
    add_proposed("cs3_07", CS3_PID, [5], inv_by_id["cs3_07"][1]["effect"], find_aid("weapon_handaxe", "GATES", "cbt_ranged_attack", book="CS3"), "Q1 Option 1A CS3 Handaxe ranged mode")
    add_weapon_existing("cs3_08", CS3_PID, [6], "weapon_stave", "Stave", "CS3", props=[("rule_two_handed", "Two-Handed"), ("rule_sundering", "Sundering")])
    add_proposed("cs3_09", CS3_PID, [6], inv_by_id["cs3_09"][1]["effect"], find_aid("weapon_stave", "GATES", "cbt_melee_attack", book="CS3"), "Q1 Option 1A CS3 Stave melee mode (Range em-dash unquantified)")

    # Verify all 88 sealed Analyst findings are explicitly mapped
    require(covered_analyst_ids == set(inv_by_id), ("Unmapped Analyst findings", set(inv_by_id) - covered_analyst_ids))

    # Verify exact carry-forward of all 39 prior CS2 paths from REV-GUP-MIG-DEC-2026-0136-r01-r01
    prior_res = json.loads((ROOT / doc["coverage"]["prior_resolution"]).read_bytes())
    prior_cs2_paths = sorted(
        d["references"]
        for d in prior_res["decisions"]
        if d["disposition"] == "represented"
    )
    require(len(prior_cs2_paths) == 39, len(prior_cs2_paths))
    cs2_test_paths = [t["references"] for t in removal_tests if t["source_ref"] == CS2_PID]
    for p in prior_cs2_paths:
        require(p in cs2_test_paths, ("Missing carried-forward CS2 path", p))

    # Verify every single one of the 38 new additions has a direct 1-step removal test
    direct_new_tests = {t["references"][0] for t in removal_tests if len(t["references"]) == 1 and t["references"][0] in new_aids}
    require(direct_new_tests == new_aids, ("Missing direct removal test for new additions", new_aids - direct_new_tests))

    return entries, removal_tests, prior_cs2_paths


def _verify_15_scopes_and_semantics(root, edges, evidence, removal_tests, prior_cs2_paths):
    """Verify all 15 nonempty book selections, mode/reach/table/slot isolation, and preserved semantics."""
    active_by_id = {aid(e): e for e in edges}
    links_by_id = {}
    for code in retrieval.BOOKS:
        p = root / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                links_by_id[rec["assertion_id"]] = rec

    combos = []
    for k in range(1, len(retrieval.BOOKS) + 1):
        combos.extend(itertools.combinations(retrieval.BOOKS, k))
    require(len(combos) == 15, len(combos))

    # Verify semantic invariants on full graph
    def edges_for(src=None, etype=None, tgt=None):
        return [
            e for e in edges
            if (src is None or e["source_id"] == src)
            and (etype is None or e["edge_type"] == etype)
            and (tgt is None or e["target_id"] == tgt)
        ]

    # Bolas: R-only, no damage die, speed reduction + escape check preserved
    require(
        len(edges_for("weapon_bolas", "GATES", "cbt_ranged_attack")) == 1
        and not edges_for("weapon_bolas", "GATES", "cbt_melee_attack")
        and not edges_for("weapon_bolas", "FEEDS_INTO", "cbt_damage_roll"),
        "Bolas semantics drift",
    )
    # Stave: M-only, no ranged mode, no invented fixed range/reach modifier
    require(
        len(edges_for("weapon_stave", "GATES", "cbt_melee_attack")) == 1
        and not edges_for("weapon_stave", "GATES", "cbt_ranged_attack")
        and not edges_for("weapon_stave", "MODIFIES", "cbt_melee_attack")
        and not edges_for("weapon_stave", "MODIFIES", "rule_distance"),
        "Stave semantics drift",
    )
    # Pike: M-only (no ranged mode), extended melee reach independent of mode and slot cost
    require(
        len(edges_for("weapon_pike", "GATES", "cbt_melee_attack")) == 1
        and not edges_for("weapon_pike", "GATES", "cbt_ranged_attack")
        and len(edges_for("weapon_pike", "MODIFIES", "cbt_melee_attack")) == 1
        and edges_for("weapon_pike", "MODIFIES", "cbt_melee_attack")[0]["aspect"] == "extended melee reach"
        and len(edges_for("weapon_pike", "FEEDS_INTO", "rule_gear_capacity")) == 1,
        "Pike semantics drift",
    )
    # Razor chain & Whip: M/R + Lash + Finesse, no Thrown, no invented extended melee reach
    for wid in ("weapon_razor_chain", "weapon_whip"):
        require(
            len(edges_for(wid, "GATES", "cbt_melee_attack")) == 1
            and len(edges_for(wid, "GATES", "cbt_ranged_attack")) == 1
            and len(edges_for(wid, "GATES", "rule_lash")) == 1
            and len(edges_for(wid, "GATES", "rule_finesse")) == 1
            and not edges_for(wid, "GATES", "rule_thrown")
            and not edges_for(wid, "MODIFIES", "cbt_melee_attack"),
            (wid, "Lash weapon semantics drift"),
        )
    # Preserved legacy rule_thrown & shuriken living-creature effects
    require(
        THROWN_MOD_AID in active_by_id
        and SHURIKEN_SPEED_AID in active_by_id
        and SHURIKEN_DAMAGE_AID in active_by_id,
        "Preserved legacy assertion missing",
    )
    # Distance -> Weapons Table -> Attack Roll (no transitive rule_distance -> cbt_attack_roll shortcut)
    require(
        len(edges_for("rule_distance", "FEEDS_INTO", "tbl_weapons")) == 1
        and len(edges_for("tbl_weapons", "CONSTRAINS", "cbt_attack_roll")) == 1
        and not edges_for("rule_distance", None, "cbt_attack_roll"),
        "Distance path / transitive shortcut drift",
    )
    # All 3 distinct weapon tables + 4 two-slot weapons (3 Core + Pike)
    require(
        len(edges_for("tbl_weapons", "CONSTRAINS", "cbt_attack_roll")) == 1
        and len(edges_for("tbl_new_weapons", "CONSTRAINS", "cbt_attack_roll")) == 1
        and len(edges_for(NEW_NODE_ID, "CONSTRAINS", "cbt_attack_roll")) == 1
        and {e["source_id"] for e in edges_for(None, "FEEDS_INTO", "rule_gear_capacity") if e["source_id"].startswith("weapon_")}
        == {"weapon_bastard_sword", "weapon_greataxe", "weapon_greatsword", "weapon_pike"},
        "Weapon tables or 2-slot costs drift",
    )

    scoped_checks = 0
    for combo in combos:
        enabled = set(combo)
        vis_edges = {k for k, e in active_by_id.items() if e["book"] in enabled}
        vis_ev = [r for r in evidence if r["book"] in enabled]
        require(all(r["book"] in enabled for r in vis_ev), combo)

        # Every removal test step is visible iff its edge's book is enabled
        for test in removal_tests:
            for ref in test["references"]:
                require((ref in vis_edges) == (active_by_id[ref]["book"] in enabled), (combo, test["finding_id"], ref))
            scoped_checks += 1

        # CS1 contributes zero weapon attack modes, tables, or slot costs
        cs1_modes = [e for e in edges if e["book"] == "CS1" and e["source_id"].startswith("weapon_")]
        require(not cs1_modes, "Unexpected CS1 weapon edge")

        # Book-specific visibility of new mechanics
        cs3_tbl_vis = any(active_by_id[k]["source_id"] == NEW_NODE_ID for k in vis_edges)
        require(cs3_tbl_vis == ("CS3" in enabled), (combo, "CS3 table visibility"))
        pike_reach_vis = any(
            active_by_id[k]["source_id"] == "weapon_pike" and active_by_id[k]["edge_type"] == "MODIFIES"
            for k in vis_edges
        )
        require(pike_reach_vis == ("CS2" in enabled), (combo, "Pike reach visibility"))
        sd_dist_vis = any(
            active_by_id[k]["source_id"] == "rule_distance" and active_by_id[k]["target_id"] == "tbl_weapons"
            for k in vis_edges
        )
        require(sd_dist_vis == ("SD" in enabled), (combo, "SD distance linkage visibility"))

    return dict(
        book_combinations_verified=15,
        total_removal_tests=len(removal_tests),
        scoped_path_checks=scoped_checks,
        carried_forward_cs2_paths=len(prior_cs2_paths),
        modes_by_book={"SD": {"melee": 12, "ranged": 6}, "CS1": {"melee": 0, "ranged": 0}, "CS2": {"melee": 5, "ranged": 6}, "CS3": {"melee": 2, "ranged": 1}},
        dual_mode_weapons=["weapon_dagger", "weapon_handaxe", "weapon_javelin", "weapon_razor_chain", "weapon_spear", "weapon_whip"],
        two_slot_weapons=["weapon_bastard_sword", "weapon_greataxe", "weapon_greatsword", "weapon_pike"],
        distinct_weapon_tables=["tbl_weapons", "tbl_new_weapons", NEW_NODE_ID],
    )


def _verify_staged_importer(temp, graph, shared):
    """Run local-rag build_database.project() in memory against staged DEC-2026-0137 output."""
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
        counts["Assertion"] == 2036
        and counts["Entity"] == 765
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 269
        and NEW_NODE_ID in entity_ids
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

    with TemporaryDirectory(prefix="sd0137-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        for book in ("sd", "cs1", "cs2", "cs3"):
            shutil.copytree(ROOT / BOOKS / book, temp / BOOKS / book, symlinks=True)
        paths = CanonicalPaths(temp, "shadowdark")
        registry.save(paths.registry)
        graph.save(paths)

        # Verify baseline edges bytes preserved as prefix
        require(
            paths.edges.read_bytes().startswith((ROOT / EDGE).read_bytes()),
            "Baseline edges_master.csv bytes modified",
        )

        # Validate node-1.3 and edge schemas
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

        stats, links = {}, {}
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
                not rep["unresolved_edges"] and not rep["citation_defects"] and not rep["source_conflicts"],
                (code, rep),
            )
            stats[code] = rep
            for line in (dest / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    links[rec["assertion_id"]] = rec

        # Zero corpus entity fallback; exact 2,036 links; all 1,998 prior selections preserved; all 38 new links exact_page_section
        require(
            len(links) == 2036
            and all("exact_page_entity_match" not in stats[c]["by_match_status"] for c in retrieval.BOOKS)
            and stats["SD"]["by_match_status"].get("multi_passage_shared") == 2,
            stats,
        )
        for old_id, old_rec in prior_links.items():
            require(links[old_id] == old_rec, ("Prior link record drift", old_id))
        for a in ops["additions"]:
            rec = links[a["ref"]]
            require(
                rec["passage_id"] == a["target_passage_id"]
                and rec["match_status"] == "exact_page_section"
                and not rec["citation_defect"],
                (a["csv_row"], rec),
            )
            a["projected_link_status"] = rec["match_status"]
        # CS1 link jsonl must remain byte-identical
        cs1_links_rel = str(BOOKS / "cs1/jsonl/edge_passage_links.jsonl")
        require(digest((temp / cs1_links_rel).read_bytes()) == release[cs1_links_rel], "CS1 links changed unexpectedly")

        # Rebuild 269 evidence records: byte-identical except snapshot_sha256 rebound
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

        audit, audit_ok = ma.scan(temp, "shadowdark", set(PRIMARY_PIDS))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(audit_ok and not audit["citation_failures"], audit["citation_failures"])
        findings, removal_tests, prior_cs2_paths = coverage(doc, inv, graph.edges, audit, links, lookup, ops)
        scope_summary = _verify_15_scopes_and_semantics(temp, graph.edges, shared, removal_tests, prior_cs2_paths)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        hashes = {path: digest((temp / path).read_bytes()) for path in sorted(release)}
        return hashes, stats, audit, links, publication, len(shared), scope_summary, importer_summary, findings, removal_tests


def project():
    doc, doc_supp, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, doc_supp, baseline, registry, lookup)
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"])
    degrees = rebuild(graph, registry, doc)
    (
        hashes, stats, audit, links, publication,
        ev_count, scope_summary, importer_summary, findings, removal_tests,
    ) = stage(graph, registry, release, ops, doc, inv, lookup)
    require(hashes[EDGE] == doc_supp["successor"]["expected_edges_checksum"], ("Projected edges hash mismatch", hashes[EDGE]))
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    csv_sha = digest(_rows_csv(ops["rows"]).encode())
    require(csv_sha == doc_supp["successor"]["expected_csv_checksum"], ("CSV hash mismatch", csv_sha))
    return dict(
        gup_id=GID,
        revision=2,
        supersedes=GID_R01,
        review_consumed=dict(id=REV_ID, path=str(REV_PATH), checksum=REV_PIN),
        decision_inputs=[
            dict(id=KEY, path=str(DEC), checksum=PIN),
            dict(id=KEY_SUPP, path=str(DEC_SUPP), checksum=PIN_SUPP),
        ],
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        edge_csv_checksum=csv_sha,
        affected_endpoints=degrees,
        projected_assertions=2036,
        preserved_assertions=1998,
        direct_additions=37,
        pending_additions=1,
        total_additions=38,
        projected_nodes=765,
        projected_registry=1060,
        new_nodes=ops["new_nodes"],
        node_proposals=ops["node_proposals"],
        projected_evidence_records=ev_count,
        projected_files=hashes,
        projected_publication=publication,
        links=stats,
        book_scope_and_semantics_verification=scope_summary,
        staged_importer_counts=importer_summary,
        candidate_review=audit,
        analyst_evidence=doc["coverage"],
        scope_adjustment_note=(
            "Per DEC-2026-0137 Q4 Option 4B, sealed Analyst findings sd07, sd17, and sd20 "
            "(Bastard Sword, Greataxe, Greatsword 2-slot costs) are promoted in-scope and mapped to "
            "proposed FEEDS_INTO rule_gear_capacity assertions while preserving the sealed Analyst inventory. "
            "Per DEC-2026-0138 Option A1 (consuming REV-GUP-MIG-DEC-2026-0137-r01-r01), r02 places the 37 "
            "ordinary additions at CSV rows 1..37 (sd07/sd17/sd20 at 35..37) and the sole tbl_new_gear_weapons "
            "constraint (4feca639...) at CSV row 38 in pending_additions for monotonic 1..38 append order."
        ),
        mechanical_coverage=findings,
        expected_removal_tests=removal_tests,
        deferred_follow_up=doc["deferred_follow_up"],
    )


def csv_fields(ops):
    index = ops["index"]
    return dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(_rows_csv(ops["rows"]).encode()),
        edge_csv_rows=38,
        operation_index=index,
        operation_index_checksum=digest(
            json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        canonical_changes=[],
        edge_changes=dict(
            updates=[],
            additions=[dict(e, row=ops["rows"][e["csv_row"] - 1]) for e in index["additions"]],
            removals=[],
            pending_additions=[dict(e, row=ops["rows"][e["csv_row"] - 1]) for e in index["pending_additions"]],
        ),
        counts=dict(
            additions=37,
            pending_additions=1,
            updates=0,
            rows_removed=0,
            edge_field_updates=0,
            canonical_row_net_change=38,
            decisions=2,
            nodes_added=1,
            nodes_retired=0,
            assertion_evidence_records=269,
        ),
    )


def outputs(projection, tests):
    require(
        tests["ran"] and tests["passed"] and tests["tests"] > tests["skipped"]
        and not tests["errors"] and not tests["failures"],
        "Builder suite failed",
    )
    ops, pins = projection["operations"], projection["inputs"]
    evidence = json_bytes(projection)
    proj_ref = dict(path=str(PROJECTION), checksum=digest(evidence))
    env = dict(
        schema_version="1.0",
        ruleset_id="shadowdark",
        book_id="sd",
        source_id="sd-steward-intake",
        packet_id="cross-packet",
        constitution_version="1.11",
        revision=2,
        supersedes=GID_R01,
    )
    prov = dict(
        builder_tool=TOOL_NAME,
        builder_version=TOOL_VERSION,
        test_result=tests,
        review_id=REV_ID,
        review_path=str(REV_PATH),
        review_checksum=REV_PIN,
        decision_inputs=projection["decision_inputs"],
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=pins[str(BASE)],
        canonical_source=EDGE,
        canonical_checksum=pins[EDGE],
        canonical_rows_read=1998,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1059,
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
        affected_endpoints=projection["affected_endpoints"],
        book_scope_and_semantics_verification=projection["book_scope_and_semantics_verification"],
        staged_importer_counts=projection["staged_importer_counts"],
        candidate_snapshot=projection["candidate_review"]["snapshot"],
        validation_summary=dict(errors=0, warnings=0),
        **fields,
    ))
    gup = dict(
        **env,
        id=GID,
        artifact_kind="decision_migration",
        status="proposed",
        lineage_id=f"MIG-{KEY}",
        authority=[KEY, KEY_SUPP],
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
        canonical_removals=[],
        scope_adjustment_note=projection["scope_adjustment_note"],
        mechanical_coverage=projection["mechanical_coverage"],
        mechanical_coverage_evidence=proj_ref,
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=(
                "Under DEC-2026-0137 + DEC-2026-0138 (Option A1, consuming REV-GUP-MIG-DEC-2026-0137-r01-r01), "
                "verify r02 (37 ordinary additions at rows 1..37 with sd07/sd17/sd20 at 35..37, and sole "
                "tbl_new_gear_weapons constraint at row 38 in pending_additions), verify real registration "
                "verify_bundle and isolated apply byte match, carry forward blind_fresh_137 seal per Q3 "
                "with fresh reconciliation bound to r02 snapshot across 138 paths and 15 scopes, and publish "
                "Review (approval_ready: true) + Approved bundle."
            ),
        ),
        **fields,
    )
    return [
        Output(ROOT / PROJECTION, evidence),
        Output(ROOT / CSV, _rows_csv(ops["rows"]).encode()),
        Output(ROOT / REPORT, report),
        Output(ROOT / GUP, _dump(gup).encode(), artifact_schemas(ROOT, "gup", "shadowdark")),
    ]


def verify_integrator_e2e(
    gup_bytes,
    csv_bytes,
    projection,
    *,
    override_index=None,
    override_node_decisions=None,
    override_node_count=None,
    run_apply=True,
):
    """Run real adnd1e_integrator verify_bundle + isolated integrate() in a temporary workspace (never published)."""
    gup_doc = yaml.safe_load(gup_bytes)
    ops = projection["operations"]
    oi = ops["index"] if override_index is None else override_index
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    node_decisions = (
        _registration_review_stub(ops["node_proposals"])["node_registry_decisions"]
        if override_node_decisions is None
        else override_node_decisions
    )
    node_count = len(node_decisions) if override_node_count is None else override_node_count

    with TemporaryDirectory(prefix="sd0137-e2e-") as td:
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        shutil.copytree(ROOT / "schemas", temp / "schemas")
        (temp / "build/snapshots").mkdir(parents=True)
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
                csv_row=a["csv_row"],
                ref=a["ref"],
                disposition="approved",
                source_ref=a["target_passage_id"],
                source_line=a["source_line"],
                page=a["row"]["page"],
                section=a["row"]["section"],
                basis=f"Temporary test fixture decision for row {a['csv_row']}",
            )
            for a in ops["additions"]
        ]
        rev_id = f"REV-{GID}-r01"
        rdict = dict(
            schema_version="1.0",
            ruleset_id="shadowdark",
            book_id="sd",
            source_id="sd-steward-intake",
            packet_id="cross-packet",
            constitution_version="1.11",
            revision=1,
            supersedes=None,
            id=rev_id,
            status="approved",
            approval_ready=True,
            overall_disposition="approved",
            review_contract_version="1.3",
            reviewed_gup=dict(
                id=GID,
                path=str(gpath.relative_to(temp)),
                checksum=digest(gup_bytes),
                operation_index_checksum=oi_sha,
            ),
            authority=[KEY, KEY_SUPP],
            row_decisions=row_decisions,
            node_registry_decisions=node_decisions,
            rejected_edges=[],
            architectural_escalations=[],
            handoff=dict(next_role="integrator", readiness="ready", blocking_ids=[], reason="temporary e2e test"),
        )
        rpath = rev_dir / f"{rev_id}.yaml"
        rpath.write_text(yaml.safe_dump(rdict, sort_keys=False), encoding="utf-8")
        rbytes = rpath.read_bytes()

        bid = f"APPROVED-{GID}-r01"
        manifest = dict(
            schema_version="1.0",
            ruleset_id="shadowdark",
            book_id="sd",
            source_id="sd-steward-intake",
            packet_id="cross-packet",
            constitution_version="1.11",
            revision=1,
            supersedes=None,
            id=bid,
            status="approved",
            lineage_id=f"MIG-{KEY}",
            authority=[KEY, KEY_SUPP],
            approves=dict(
                review_id=rev_id,
                review_checksum=digest(rbytes),
                gup_id=GID,
                gup_checksum=digest(gup_bytes),
            ),
            components=[dict(kind="edges", path=str(cpath.relative_to(temp)), checksum=digest(csv_bytes))],
            edge_csv_checksum=digest(csv_bytes),
            operation_index=oi,
            operation_index_checksum=oi_sha,
            node_operations=dict(count=node_count),
            reviewer_checklist=dict(
                canonical_files_modified=False,
                registry_files_modified=False,
                source_files_modified=False,
            ),
        )
        mpath = app_dir / f"{bid}.yaml"
        mpath.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")

        bundle = Bundle(
            bundle_id=bid,
            book_id="sd",
            manifest_path=mpath,
            edges_path=cpath,
            review_id=rev_id,
            review_path=rpath,
            gup_id=GID,
            gur_id=None,
            packet_id="cross-packet",
            constitution_version="1.11",
            manifest=manifest,
            review=rdict,
        )
        verification = run_verify_bundle(bundle, temp)
        if not run_apply:
            return verification, None, {}

        batch = run_integrate(temp, "shadowdark", [bundle], integration_id="INT-TEST-0137", dry_run=False)
        p = CanonicalPaths(temp, "shadowdark")
        actual_hashes = {
            EDGE: digest(p.edges.read_bytes()),
            NODES: digest(p.nodes.read_bytes()),
            GRAPH_JSON: digest(p.graph_json.read_bytes()),
            REG: digest(p.registry.read_bytes()),
        }
        return verification, batch, actual_hashes


def verify_bundle(files, projection, tests):
    require(len(files) == 4, "Expected 4 bundle components")
    expected_paths = {PROJECTION, CSV, REPORT, GUP}
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == expected_paths, "Component paths mismatch")
    gup_doc = yaml.safe_load(data[GUP])
    require(
        gup_doc["id"] == GID
        and gup_doc["lineage_id"] == f"MIG-{KEY}"
        and gup_doc["revision"] == 2
        and gup_doc["supersedes"] == GID_R01
        and gup_doc["constitution_version"] == "1.11"
        and gup_doc["authority"] == [KEY, KEY_SUPP]
        and gup_doc["provenance"]["review_id"] == REV_ID
        and gup_doc["provenance"]["review_checksum"] == REV_PIN
        and [d["id"] for d in gup_doc["provenance"]["decision_inputs"]] == [KEY, KEY_SUPP]
        and "operation_model" not in gup_doc
        and len(gup_doc["operation_index"]["additions"]) == 37
        and gup_doc["operation_index"]["pending_additions"] == [dict(csv_row=38, ref=PENDING_AID)]
        and not gup_doc["operation_index"]["updates"]
        and len(gup_doc["node_changes"]["additions_proposed"]) == 1
        and gup_doc["node_changes"]["additions_proposed"][0]["proposed_id"] == NEW_NODE_ID,
        "GUP r02 shape/authority/node drift",
    )
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    rows = list(csv.DictReader(io.StringIO(data[CSV].decode("utf-8"))))
    require(len(rows) == 38, "CSV row count mismatch")
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph = CanonicalGraph.load(paths)
    expected = projection["operations"]
    graph.edges = replay(graph.edges, expected, gup_doc["operation_index"], rows)
    with TemporaryDirectory() as tmp:
        sp = CanonicalPaths(Path(tmp), "shadowdark")
        graph.save(sp)
        require(digest(sp.edges.read_bytes()) == projection["projected_files"][EDGE], "Replay hash mismatch")

    # End-to-end verification against unchanged Integrator verify_bundle + isolated integrate() with real registration
    verification, batch, applied_hashes = verify_integrator_e2e(data[GUP], data[CSV], projection)
    require(
        all(c.passed for c in verification.checks)
        and not verification.blocking_failures
        and len(verification.operations.registrations) == 1
        and verification.operations.registrations[0].node_id == NEW_NODE_ID
        and verification.operations.additions == list(range(1, 38))
        and verification.operations.pending_additions == [38]
        and verification.operations.added_rows == list(range(1, 39)),
        [(c.name, c.detail) for c in verification.checks if not c.passed],
    )
    require(
        len(batch.registrations) == 1
        and batch.registrations[0]["id"] == NEW_NODE_ID
        and len(batch.added) == 38
        and batch.added[-1]["pending_on_registration"] is True
        and all(not x["pending_on_registration"] for x in batch.added[:-1])
        and batch.after["findings"] == 0,
        (batch.registrations, batch.after),
    )
    for rel, sha in applied_hashes.items():
        require(sha == projection["projected_files"][rel], ("Isolated integrate() byte mismatch", rel, sha, projection["projected_files"][rel]))

    for f in outputs(projection, tests):
        require(f.content == data[f.path.relative_to(ROOT)], f"Nondeterministic component {f.path}")


def finish(projection, tests, create=False):
    files = outputs(projection, tests)
    verify_bundle(files, projection, tests)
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
