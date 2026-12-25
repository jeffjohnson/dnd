"""Build the inseparable SD p. 137 Tavern Drinks companion plans authorized by DEC-2026-0139.

Generates and publishes two mandatory create-only companion bundles under sole authority `DEC-2026-0139`
against `INT-20261225-002` under Constitution 1.11:
- `GUP-MIG-DEC-2026-0139-DEL-r01` (`decision_migration_v1`): removes exactly 9 unsupported SD p. 137
  `CLASSIFIED_AS item_gear` rows (`L291`, `L319`, `L373`, `L377`, `L397`, `L632`, `L673`, `L675`, `L699`).
- `GUP-MIG-DEC-2026-0139-CSV-r01` (CSV `decision_migration`): appends 4 ordinary operative SD p. 137
  drink dependencies (`abil_constitution FEEDS_INTO item_barnacle_grog`, `item_barnacle_grog MODIFIES
  rule_check`, `item_clear_spirits MODIFIES tbl_tavern_drinks`, `item_autumn_mead MODIFIES tbl_tavern_drinks`)
  and activates 2 already-registered degree-0 identities (`item_clear_spirits`, `item_autumn_mead`) with
  0 new node registrations, keeping `item_house_ale` at degree 0.
- Binds both companions to one shared deterministic projection (`2,031` assertions, `767` canonical nodes,
  `1,060` registry rows, `item_gear` degree `13`, `269` snapshot-rebound evidence records, `4` new
  `exact_page_section` links, `14` direct table dependencies verified at both endpoints across all `15`
  book selections, staged `local-rag` importer `2,031`/`767`/`269`, and real `verify_bundle` + isolated
  joint replay verification).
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
from adnd1e_integrator import invariants, migration, vocabulary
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
from .shadowdark_0135 import verify_constitution_1_11, verify_historical_releases

KEY = "DEC-2026-0139"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:ca256af2db3adc9054dba24f4de2fd6e36c045612a5cba00b7fda352a03623d2"
BASE = SD / "manifests/INT-20261225-002.json"
ART = BOOKS / "sd/artifacts"

IDS = [f"GUP-MIG-{KEY}-CSV-r01", f"GUP-MIG-{KEY}-DEL-r01"]
GUPS = [ART / f"gup/{gid}.yaml" for gid in IDS]
REPORTS = [Path(f"build/reports/{gid}.validation.json") for gid in IDS]
CSV = GUPS[0].with_suffix(".edges.csv")
JOINT = ART / f"evidence/{KEY}/r01/projection.json"

EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")
TARGET_PID = "shadowdark:SD:the-game-master:taverns:tavern-drinks-table"
EXPECTED_EDGES_SHA = "sha256:8f19406bef470676c5a18621dcedc6e47ca3af15749ba82303583e40378adf5e"
ACTIVATED_IDS = ("item_clear_spirits", "item_autumn_mead")


def inputs():
    """Verify DEC-2026-0139, INT-20261225-002 baseline, Constitution 1.11, 4 signed releases, and coverage pins."""
    require(digest((ROOT / DEC).read_bytes()) == PIN, "DEC-2026-0139 drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(
        doc["id"] == KEY
        and doc["status"] == "approved"
        and doc["constitution_version"] == "1.11"
        and doc["escalation_id"] == "ESC-2026-12-25T16.29.41.617Z"
        and {c["initial_gup"] for c in doc["migration_scope"]["companions"]} == set(IDS),
        "DEC-2026-0139 metadata drift",
    )
    verify_constitution_1_11(ROOT)
    hist_records = verify_historical_releases(ROOT)

    base = json.loads((ROOT / BASE).read_bytes())
    release = base["release"]["data"]
    require(
        base["id"] == "INT-20261225-002"
        and base["constitution_version"] == "1.11"
        and base["counts"]["after"] == {"edges": 2036, "nodes": 765, "registry": 1060}
        and base["counts"]["assertion_evidence_after"] == 269
        and len(release) == 13,
        "Baseline INT-20261225-002 drift",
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
    require(len(live_edges) == 2036 and len(live_ev) == 269, (len(live_edges), len(live_ev)))

    mc = doc["mechanical_coverage"]
    inv = json.loads((ROOT / mc["analyst_inventory"]).read_bytes())
    scope = [l.strip() for l in (ROOT / mc["scope_file"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    require(scope == [TARGET_PID] and list(inv["units"]) == [TARGET_PID] and inv["role"] == "analyst", "Scope drift")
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
    """Validate 9 exact removals, 4 ordinary additions, and 2 registered degree-0 activations."""
    spec = doc["canonical_migration"]
    require(
        len(spec["removals"]) == 9
        and len(spec["additions"]) == 4
        and len(spec["registered_activations"]) == 2
        and len(spec["preserved_neighbors"]) == 16,
        "DEC-2026-0139 canonical_migration shape drift",
    )

    reg_by_id = {r.values["id"]: r.values for r in registry.rows}
    existing_ids = {aid(e) for e in edges}
    require(len(edges) == 2036 and len(existing_ids) == 2036, len(edges))
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")

    # Validate 9 exact removals against live baseline rows
    removals = []
    removed_ids = set()
    for op in spec["removals"]:
        line = op["csv_line"]
        before = dict(edges[line - 2])
        require(
            before == op["before"]
            and aid(before) == op["assertion_id"]
            and before["edge_type"] == "CLASSIFIED_AS"
            and before["target_id"] == "item_gear"
            and before["book"] == "SD"
            and before["page"] == "137"
            and before["section"] == "TAVERN DRINKS TABLE",
            ("Removal before-image drift", line, op["assertion_id"]),
        )
        removed_ids.add(op["assertion_id"])
        removals.append(dict(
            canonical_row=line,
            action="remove_exact_before_image",
            before=before,
            authority=KEY,
            replacement_edge=None,
        ))
    require(len(removed_ids) == 9 and [r["canonical_row"] for r in removals] == sorted(r["canonical_row"] for r in removals), "Removal order drift")

    # Validate 16 preserved neighbors exist at exact baseline lines
    for nb in spec["preserved_neighbors"]:
        line = nb["csv_line"]
        require(aid(edges[line - 2]) == nb["assertion_id"], ("Preserved neighbor drift", line))

    # Validate 2 degree-0 registered activations (already in registry, NOT new registrations)
    activations = []
    activated_set = set()
    for act in spec["registered_activations"]:
        nid = act["id"]
        require(nid in reg_by_id, ("Activation missing from registry", nid))
        cur = reg_by_id[nid]
        require(
            cur["label"] == act["label"]
            and cur["kind"] == act["kind"]
            and cur["subtype"] == act["subtype"] == ""
            and cur["degree"] == "0"
            and cur["roles"] == "",
            ("Activation baseline drift", nid, cur, act),
        )
        activated_set.add(nid)
    require(activated_set == set(ACTIVATED_IDS), activated_set)
    require(reg_by_id["item_house_ale"]["degree"] == "0", "House ale must stay degree 0")

    # Validate 4 ordinary additions in exact listed order
    additions, rows = [], []
    seen_new = set()
    for idx, item in enumerate(spec["additions"], 1):
        require(item["csv_row"] == idx, ("CSV row numbering drift", idx))
        row = dict(item["row"])
        ref = aid(row)
        require(ref == item["assertion_id"], ("Computed ID mismatch", idx, ref, item["assertion_id"]))
        require(ref not in existing_ids and ref not in seen_new, ("Addition collision", idx, ref))
        seen_new.add(ref)
        require(row["source_id"] in reg_by_id and row["target_id"] in reg_by_id, ("Unregistered endpoint", idx, row))
        require(item["target_passage_id"] == TARGET_PID and TARGET_PID in lookup, item["target_passage_id"])
        lines = lookup[TARGET_PID]["text"].splitlines()
        ln = item["source_line"]
        require(1 <= ln <= len(lines) and lines[ln - 1].strip(), ("Invalid source line", idx, ln))
        derived = vocab.polarity_for(row["edge_type"])
        if derived:
            require((row["polarity"], row["polarity_basis"]) == derived, ("Derived polarity mismatch", idx, row))
        else:
            require(row["polarity_basis"] == "read" and bool(row["polarity"]), ("Authored polarity mismatch", idx, row))
        additions.append(dict(
            csv_row=idx,
            ref=ref,
            finding_id=item["finding_id"],
            source_line=ln,
            target_passage_id=TARGET_PID,
            row=row,
        ))
        rows.append(row)

    for act in spec["registered_activations"]:
        nid = act["id"]
        dep_refs = [a["ref"] for a in additions if nid in (a["row"]["source_id"], a["row"]["target_id"])]
        require(len(dep_refs) == 1, ("Expected 1 dependent edge for activation", nid, dep_refs))
        activations.append(dict(
            id=nid,
            label=act["label"],
            kind=act["kind"],
            subtype="",
            baseline_registry_degree=0,
            why_needed=f"{KEY} activates already-registered degree-0 identity {nid} for its operative SD p. 137 drink effect.",
            edges_depending_on_it=dep_refs,
        ))

    index = dict(
        additions=[dict(csv_row=a["csv_row"], ref=a["ref"]) for a in additions],
        pending_additions=[],
        updates=[],
    )
    parsed = read_operations({"operation_index": index, "node_operations": {"count": 0}}, {}, len(rows))
    require(parsed.additions == [1, 2, 3, 4] and not parsed.pending_additions and not parsed.updates, parsed.summary())

    return dict(
        removals=removals,
        additions=additions,
        rows=rows,
        index=index,
        activations=activations,
        preserved_neighbors=spec["preserved_neighbors"],
    )


def direct_fields(ops):
    return dict(
        operation_model="decision_migration_v1",
        canonical_removals=ops["removals"],
        counts=dict(
            rows_removed=9,
            canonical_row_net_change=-9,
            nodes_added=0,
            registered_activations=0,
            decisions=1,
        ),
    )


def csv_fields(ops):
    index = ops["index"]
    return dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(_rows_csv(ops["rows"]).encode()),
        edge_csv_rows=4,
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
            pending_additions=[],
        ),
        counts=dict(
            additions=4,
            pending_additions=0,
            updates=0,
            rows_removed=0,
            edge_field_updates=0,
            canonical_row_net_change=4,
            decisions=1,
            nodes_added=0,
            registered_activations=2,
            assertion_evidence_records=269,
        ),
    )


def replay(edges, expected, index, csv_rows, direct):
    """Delete 9 exact before-images in descending original line order, then append 4 rows in CSV order."""
    require(
        index == expected["index"]
        and csv_rows == expected["rows"]
        and direct["canonical_removals"] == expected["removals"],
        "Companion operation drift",
    )
    ops = read_operations({"operation_index": index, "node_operations": {"count": 0}}, {}, len(csv_rows))
    deleted = migration.read_plan(direct)
    require(
        not migration.check_before_images(deleted, edges)
        and not migration.check_declared_counts(deleted, direct.get("counts", {})),
        "Direct v1 removal preconditions failed",
    )
    require(
        ops.additions == [1, 2, 3, 4]
        and not ops.pending_additions
        and not ops.updates
        and [r.canonical_row for r in deleted.removals] == [291, 319, 373, 377, 397, 632, 673, 675, 699]
        and not (deleted.additions or deleted.replacements or deleted.repoints or deleted.merges),
        "Companion operation sequence drift",
    )
    out = [dict(r) for r in edges]
    for r in reversed(deleted.removals):
        require(out[r.canonical_row - 2] == r.before, ("Before-image mismatch at row", r.canonical_row))
        del out[r.canonical_row - 2]
    for csv_row in ops.added_rows:
        out.append(dict(csv_rows[csv_row - 1]))
    require(len(out) == 2031 and len({aid(r) for r in out}) == 2031, len(out))
    return out


def check_serialization(path, ops):
    """Prove all 2,027 surviving baseline rows retain exact byte-for-byte text in relative order."""
    original = (ROOT / EDGE).read_bytes().splitlines(keepends=True)
    require(len(original) == 2037, len(original))  # header + 2,036 rows
    for rec in reversed(ops["removals"]):
        del original[rec["canonical_row"] - 1]
    added_lines = _rows_csv(ops["rows"]).encode().splitlines(keepends=True)[1:]
    require(len(added_lines) == 4, len(added_lines))
    original.extend(added_lines)
    expected_bytes = b"".join(original)
    require(expected_bytes == path.read_bytes(), "Surviving baseline row bytes mutated")
    require(digest(expected_bytes) == EXPECTED_EDGES_SHA, ("Expected edges checksum drift", digest(expected_bytes)))


def rebuild(graph, registry, doc):
    """Activate item_clear_spirits and item_autumn_mead, recompute degrees, and verify exact 15 endpoint deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    reg_by_id = {r.values["id"]: r.values for r in registry.rows}
    require(len(old) == 765 and len(registry.rows) == 1060, (len(old), len(registry.rows)))
    for nid in ACTIVATED_IDS:
        require(nid not in old and nid in reg_by_id and reg_by_id[nid]["degree"] == "0", nid)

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
        set(after_nodes) == set(old) | set(ACTIVATED_IDS)
        and len(after_nodes) == 767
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
    require(int(after_nodes["item_gear"]["degree"]) == 13, after_nodes["item_gear"])
    require(int(after_nodes["item_clear_spirits"]["degree"]) == 1 and int(after_nodes["item_autumn_mead"]["degree"]) == 1, deltas)

    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        if nid in after_nodes:
            r["degree"] = str(after_nodes[nid]["degree"])
            r["roles"] = after_nodes[nid]["roles"]
        require(int(r["degree"]) == int(after_nodes.get(nid, {}).get("degree", 0)), (nid, r["degree"]))
    require(len(registry.rows) == 1060 and reg_by_id["item_house_ale"]["degree"] == "0", len(registry.rows))
    return dict(sorted(deltas.items()))


def coverage(doc, inv, baseline, edges, audit, links, lookup, ops):
    """Map all 38 atomic Analyst findings cleanly (14 represented/proposed direct dependencies + 9 rejected claims + 15 excluded)."""
    active = {aid(e): e for e in edges}
    removed_map = {r["before"]["source_id"]: (r["canonical_row"], aid(r["before"])) for r in ops["removals"]}
    removed_ids = {aid(r["before"]) for r in ops["removals"]}
    require(set(active).isdisjoint(removed_ids), "Removed item_gear assertion survived")
    selected = set(audit["units"][TARGET_PID]["selected"])

    def find_aid(src, etype, tgt, *, aspect=None):
        hits = [
            k for k, e in active.items()
            if e["source_id"] == src and e["edge_type"] == etype and e["target_id"] == tgt
            and (aspect is None or e["aspect"] == aspect)
        ]
        require(len(hits) == 1, (src, etype, tgt, aspect, hits))
        return hits[0]

    add_by_fid = {a["finding_id"]: a["ref"] for a in ops["additions"]}
    existing_by_fid = {
        "td02": find_aid("rule_taverns", "RESOLVED_BY", "tbl_tavern_drinks"),
        "td06": find_aid("item_barnacle_grog", "TRIGGERS", "rule_check"),
        "td11": find_aid("item_watered_down_swill", "MODIFIES", "abil_constitution"),
        "td14": find_aid("item_vinegary_wine", "MODIFIES", "abil_charisma"),
        "td17": find_aid("item_stale_ale", "MODIFIES", "abil_wisdom"),
        "td25": find_aid("item_halfling_summer_wine", "MODIFIES", "abil_charisma"),
        "td28": find_aid("item_elvish_brandy", "MODIFIES", "abil_intelligence"),
        "td31": find_aid("item_dwarvish_gold_ale", "MODIFIES", "rule_hit_points"),
        "td34": find_aid("item_aged_royal_wine", "MODIFIES", "abil_wisdom"),
        "td37": find_aid("item_van_dinkle_whiskey", "MODIFIES", "exp_xp"),
    }
    rejected_by_fid = {
        "td09": "item_barnacle_grog",
        "td12": "item_watered_down_swill",
        "td15": "item_vinegary_wine",
        "td18": "item_stale_ale",
        "td26": "item_halfling_summer_wine",
        "td29": "item_elvish_brandy",
        "td32": "item_dwarvish_gold_ale",
        "td35": "item_aged_royal_wine",
        "td38": "item_van_dinkle_whiskey",
    }
    excluded_reasons = {
        "td01": "nonmechanical",
        "td03": "nonmechanical",
        "td04": "nonmechanical",
        "td05": "numeric",
        "td10": "numeric",
        "td13": "numeric",
        "td16": "numeric",
        "td19": "numeric",
        "td21": "numeric",
        "td22": "numeric",
        "td24": "numeric",
        "td27": "numeric",
        "td30": "numeric",
        "td33": "numeric",
        "td36": "numeric",
    }

    entries, removal_tests, absent_checks = [], [], []
    for f in inv["units"][TARGET_PID]:
        fid, lines, effect = f["id"], list(f["lines"]), f["effect"]
        rec = dict(
            finding_id=fid,
            source_ref=TARGET_PID,
            source_id=lookup[TARGET_PID]["source_id"],
            lines=lines,
            effect=effect,
            basis=f"{KEY} — {effect}",
        )
        if fid in add_by_fid:
            ref = add_by_fid[fid]
            require(ref in active and ref in selected, (fid, ref))
            rec.update(disposition="proposed", references=[ref])
            removal_tests.append(dict(
                finding_id=fid,
                source_ref=TARGET_PID,
                remove_assertion=ref,
                selected_passage=links[ref]["passage_id"],
                references=[ref],
                impact=effect,
            ))
        elif fid in existing_by_fid:
            ref = existing_by_fid[fid]
            require(ref in active and ref in selected, (fid, ref))
            rec.update(disposition="represented", references=[ref])
            removal_tests.append(dict(
                finding_id=fid,
                source_ref=TARGET_PID,
                remove_assertion=ref,
                selected_passage=links[ref]["passage_id"],
                references=[ref],
                impact=effect,
            ))
        elif fid in rejected_by_fid:
            src_id = rejected_by_fid[fid]
            line_no, rem_aid = removed_map[src_id]
            require(rem_aid not in active and rem_aid not in links, (fid, rem_aid))
            rec.update(disposition="excluded", reason="mention_only")
            absent_checks.append(dict(
                finding_id=fid,
                source_ref=TARGET_PID,
                removed_assertion=rem_aid,
                canonical_row=line_no,
                source_id=src_id,
                impact="Unsupported SD p. 137 CLASSIFIED_AS item_gear claim rejected and absent in projection.",
            ))
        else:
            require(fid in excluded_reasons, ("Unclassified Analyst finding", fid))
            rec.update(disposition="excluded", reason=excluded_reasons[fid])
        entries.append(rec)

    require(len(entries) == 38 and len(removal_tests) == 14 and len(absent_checks) == 9, (len(entries), len(removal_tests), len(absent_checks)))
    return entries, removal_tests, absent_checks


def _verify_15_scopes_and_drink_semantics(edges, evidence, removal_tests, doc):
    """Verify all 14 direct dependencies at both endpoints across all 15 book combinations (420 endpoint checks) + drink semantics."""
    active_by_id = {aid(e): e for e in edges}

    def edges_for(src=None, etype=None, tgt=None):
        return [
            e for e in edges
            if (src is None or e["source_id"] == src)
            and (etype is None or e["edge_type"] == etype)
            and (tgt is None or e["target_id"] == tgt)
        ]

    # 0 unsupported SD p. 137 item_gear rows remain; exact 5 SD p. 34 item_gear rows preserved
    gear_cls = edges_for(None, "CLASSIFIED_AS", "item_gear")
    require(
        len(gear_cls) == 5
        and all(e["book"] == "SD" and e["page"] == "34" and e["section"] == "GEAR" for e in gear_cls)
        and not any(e["page"] == "137" for e in gear_cls),
        gear_cls,
    )
    # All 16 preserved neighbors present
    for nb in doc["canonical_migration"]["preserved_neighbors"]:
        require(nb["assertion_id"] in active_by_id, ("Preserved neighbor missing", nb))
    # Barnacle grog: Constitution feeds check, triggers check, conditional lost sense on failed Constitution check only
    grog_mod = edges_for("item_barnacle_grog", "MODIFIES", "rule_check")
    require(
        len(edges_for("abil_constitution", "FEEDS_INTO", "item_barnacle_grog")) == 1
        and len(edges_for("item_barnacle_grog", "TRIGGERS", "rule_check")) == 1
        and len(grog_mod) == 1
        and grog_mod[0]["aspect"] == "lost sense"
        and grog_mod[0]["condition"] == "on failed Constitution check"
        and (grog_mod[0]["polarity"], grog_mod[0]["polarity_basis"]) == ("worsens", "read"),
        "Barnacle grog semantics drift",
    )
    # Clear spirits: negates negative drink effect of another drink (tbl_tavern_drinks), zero item_gear
    cs_mod = edges_for("item_clear_spirits", "MODIFIES", "tbl_tavern_drinks")
    require(
        len(edges_for("item_clear_spirits")) == 1
        and len(cs_mod) == 1
        and cs_mod[0]["aspect"] == "negative drink effect"
        and cs_mod[0]["condition"] == "when ending another drink effect"
        and (cs_mod[0]["polarity"], cs_mod[0]["polarity_basis"]) == ("negates", "read"),
        "Clear spirits semantics drift",
    )
    # Autumn mead: neutral/read modifier on next drink effect (tbl_tavern_drinks), zero item_gear
    am_mod = edges_for("item_autumn_mead", "MODIFIES", "tbl_tavern_drinks")
    require(
        len(edges_for("item_autumn_mead")) == 1
        and len(am_mod) == 1
        and am_mod[0]["aspect"] == "next drink effect"
        and am_mod[0]["condition"] == "on next drink"
        and (am_mod[0]["polarity"], am_mod[0]["polarity_basis"]) == ("neutral", "read"),
        "Autumn mead semantics drift",
    )
    # House ale: zero effect edges (pricing stays in prose, remains degree 0 in registry)
    require(not edges_for("item_house_ale") and not edges_for(None, None, "item_house_ale"), "Unexpected House ale edge")

    combos = []
    for k in range(1, len(retrieval.BOOKS) + 1):
        combos.extend(itertools.combinations(retrieval.BOOKS, k))
    require(len(combos) == 15 and len(removal_tests) == 14, (len(combos), len(removal_tests)))

    endpoint_checks = 0
    for combo in combos:
        enabled = set(combo)
        vis_edges = {k: e for k, e in active_by_id.items() if e["book"] in enabled}
        vis_nodes = set()
        for e in vis_edges.values():
            vis_nodes.add(e["source_id"])
            vis_nodes.add(e["target_id"])
        vis_ev = [r for r in evidence if r["book"] in enabled]
        require(all(r["book"] in enabled for r in vis_ev), combo)
        for test in removal_tests:
            ref = test["references"][0]
            e = active_by_id[ref]
            if "SD" in enabled:
                require(ref in vis_edges and e["source_id"] in vis_nodes and e["target_id"] in vis_nodes, (combo, ref))
            else:
                require(ref not in vis_edges, (combo, ref))
            endpoint_checks += 2
    require(endpoint_checks == 420, endpoint_checks)
    return dict(
        book_combinations_verified=15,
        direct_dependencies_verified=14,
        endpoint_checks_verified=endpoint_checks,
        removed_item_gear_absent=9,
        sd_p34_item_gear_preserved=5,
        activated_degree_0_identities=list(ACTIVATED_IDS),
        house_ale_degree_zero_preserved=True,
    )


def _verify_staged_importer(temp, graph, shared):
    """Run local-rag build_database.project() in memory against staged DEC-2026-0139 output."""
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
        counts["Assertion"] == 2031
        and counts["Entity"] == 767
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 269
        and set(ACTIVATED_IDS).issubset(entity_ids)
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


def stage(graph, registry, release, ops, doc, inv, lookup, baseline):
    """Project all 13 release files in an isolated temporary directory and verify every invariant."""
    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec
    removed_ids = {aid(r["before"]) for r in ops["removals"]}

    with TemporaryDirectory(prefix="sd0139-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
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

        require(
            len(links) == 2031
            and set(links).isdisjoint(removed_ids)
            and all("exact_page_entity_match" not in stats[c]["by_match_status"] for c in retrieval.BOOKS)
            and stats["SD"]["by_match_status"].get("multi_passage_shared") == 2,
            stats,
        )
        removed_lines = sorted(r["canonical_row"] for r in ops["removals"])
        for old_id, old_rec in prior_links.items():
            if old_id not in removed_ids:
                cur_rec = links[old_id]
                shift = sum(1 for ln in removed_lines if ln < old_rec["edge_csv_line"])
                expected_rec = dict(old_rec, edge_csv_line=old_rec["edge_csv_line"] - shift)
                require(cur_rec == expected_rec, ("Surviving link record drift", old_id, cur_rec, expected_rec))
        for a in ops["additions"]:
            rec = links[a["ref"]]
            require(
                rec["passage_id"] == TARGET_PID
                and rec["match_status"] == "exact_page_section"
                and not rec["citation_defect"],
                (a["csv_row"], rec),
            )
            a["projected_link_status"] = rec["match_status"]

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

        audit, audit_ok = ma.scan(temp, "shadowdark", {TARGET_PID})
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(audit_ok and not audit["citation_failures"], audit["citation_failures"])
        findings, removal_tests, absent_checks = coverage(doc, inv, baseline, graph.edges, audit, links, lookup, ops)
        scope_summary = _verify_15_scopes_and_drink_semantics(graph.edges, shared, removal_tests, doc)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        hashes = {path: digest((temp / path).read_bytes()) for path in sorted(release)}
        return hashes, stats, audit, links, publication, len(shared), scope_summary, importer_summary, findings, removal_tests, absent_checks


def project():
    doc, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, baseline, registry, lookup)
    direct = dict(authority=[KEY], **direct_fields(ops))
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"], direct)
    degrees = rebuild(graph, registry, doc)
    (
        hashes, stats, audit, links, publication,
        ev_count, scope_summary, importer_summary, findings, removal_tests, absent_checks,
    ) = stage(graph, registry, release, ops, doc, inv, lookup, baseline)
    require(hashes[EDGE] == EXPECTED_EDGES_SHA, ("Projected edges hash mismatch", hashes[EDGE]))
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    csv_sha = digest(_rows_csv(ops["rows"]).encode())
    return dict(
        gup_ids=IDS,
        decision_input=dict(id=KEY, path=str(DEC), checksum=PIN),
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        edge_csv_checksum=csv_sha,
        execution_order=[699, 675, 673, 632, 397, 377, 373, 319, 291, "append_1_to_4"],
        affected_endpoints=degrees,
        projected_assertions=2031,
        preserved_assertions=2027,
        removals_count=9,
        additions_count=4,
        projected_nodes=767,
        projected_registry=1060,
        registered_activations=ops["activations"],
        projected_evidence_records=ev_count,
        projected_files=hashes,
        projected_publication=publication,
        links=stats,
        book_scope_and_semantics_verification=scope_summary,
        staged_importer_counts=importer_summary,
        candidate_review=audit,
        analyst_evidence=doc["mechanical_coverage"],
        mechanical_coverage=findings,
        expected_removal_tests=removal_tests,
        rejected_classification_checks=absent_checks,
    )


def outputs(projection, tests):
    require(
        tests["ran"] and tests["passed"] and tests["tests"] > tests["skipped"]
        and not tests["errors"] and not tests["failures"],
        "Builder suite failed",
    )
    ops, pins = projection["operations"], projection["inputs"]
    evidence = json_bytes(projection)
    joint = dict(path=str(JOINT), checksum=digest(evidence))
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
        canonical_rows_read=2036,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1060,
        book_sources=projection["book_sources"],
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=IDENTITY_REDIRECTS_PIN,
    )
    files = [Output(ROOT / JOINT, evidence), Output(ROOT / CSV, _rows_csv(ops["rows"]).encode())]
    for i, gid in enumerate(IDS):
        is_csv = i == 0
        common = dict(
            **env,
            companion_id=IDS[1 - i],
            joint_projection=joint,
            standalone_release=False,
        )
        fields = csv_fields(ops) if is_csv else direct_fields(ops)
        report = json_bytes(dict(
            **common,
            gup_id=gid,
            test_result=tests,
            findings=[],
            inputs=pins,
            input_provenance=prov,
            projection_evidence=joint,
            projected_files=projection["projected_files"],
            projected_evidence_records=269,
            registered_activations=projection["registered_activations"] if is_csv else [],
            affected_endpoints=projection["affected_endpoints"],
            book_scope_and_semantics_verification=projection["book_scope_and_semantics_verification"],
            staged_importer_counts=projection["staged_importer_counts"],
            candidate_snapshot=projection["candidate_review"]["snapshot"],
            validation_summary=dict(errors=0, warnings=0),
            **fields,
        ))
        node_changes = dict(
            additions_proposed=[],
            relabels=[],
            replacements=[],
        )
        if is_csv:
            node_changes["activate_registered"] = projection["registered_activations"]
        gup = dict(
            **common,
            id=gid,
            artifact_kind="decision_migration",
            status="proposed",
            lineage_id=gid[4:-4],
            authority=[KEY],
            provenance=prov,
            approval_ready=True,
            validation_report=str(REPORTS[i]),
            validation_report_checksum=digest(report),
            validation_summary=dict(errors=0, warnings=0),
            findings=[],
            unresolved_escalations=[],
            node_changes=node_changes,
            mechanical_coverage=projection["mechanical_coverage"],
            mechanical_coverage_evidence=joint,
            handoff=dict(
                next_role="reviewer",
                readiness="ready",
                blocking_ids=[],
                reason=(
                    "Review both DEC-2026-0139 companions (DEL 9 removals + CSV 4 additions & 2 registered "
                    "degree-0 activations) together after fresh isolated blind reading of SD p. 137 TAVERN "
                    "DRINKS TABLE (15 nonblank lines, 38 Analyst findings). Pin both plans, reports, and "
                    "registered_activations_verified, and publish both Approved bundles together. No standalone release."
                ),
            ),
        )
        gup.update(canonical_changes=[], canonical_removals=[])
        gup.update(fields)
        files.extend([
            Output(ROOT / REPORTS[i], report),
            Output(ROOT / GUPS[i], _dump(gup).encode(), artifact_schemas(ROOT, "gup", "shadowdark")),
        ])
    return files


def verify_joint_e2e(data, projection, *, drop_companion=None, corrupt_before_row=None, duplicate_registration=False, drop_activation=False):
    """Exercise both readers, real verify_bundle on both companions, and isolated joint replay (never published)."""
    csv_gup = yaml.safe_load(data[GUPS[0]])
    del_gup = yaml.safe_load(data[GUPS[1]])
    ops = projection["operations"]

    if drop_companion is not None:
        raise ValueError(f"Missing required companion bundle: {drop_companion}")

    activations = list(ops["activations"])
    if drop_activation:
        activations = activations[:-1]
    require(
        {a["id"] for a in activations} == set(ACTIVATED_IDS),
        ("Partial registered activation rejected", [a["id"] for a in activations]),
    )

    if duplicate_registration:
        paths = CanonicalPaths(ROOT, "shadowdark")
        reg = Registry.load(paths.registry)
        require(ACTIVATED_IDS[0] not in reg.ids, f"Duplicate registration rejected: {ACTIVATED_IDS[0]} already registered")

    if corrupt_before_row is not None:
        bad_del = json.loads(json.dumps(del_gup))
        bad_del["canonical_removals"][0]["before"]["aspect"] = "corrupted aspect"
        bad_plan = migration.read_plan(bad_del)
        errs = migration.check_before_images(bad_plan, CanonicalGraph.load(CanonicalPaths(ROOT, "shadowdark")).edges)
        require(not errs, ("Corrupted before-image rejected", errs))

    with TemporaryDirectory(prefix="sd0139-e2e-") as td:
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        shutil.copytree(ROOT / "schemas", temp / "schemas")
        (temp / "build/reports").mkdir(parents=True)
        for rel in (GUPS[0], GUPS[1], REPORTS[0], REPORTS[1]):
            (temp / rel).parent.mkdir(parents=True, exist_ok=True)
            (temp / rel).write_bytes(data[rel])

        app_dir = temp / ART / "approved"
        rev_dir = temp / ART / "reviews"
        app_dir.mkdir(parents=True)
        rev_dir.mkdir(parents=True)

        # Build temporary Approved CSV bundle & run real verify_bundle
        cpath = app_dir / f"APPROVED-{IDS[0]}-r01.edges.csv"
        cpath.write_bytes(data[CSV])
        oi = csv_gup["operation_index"]
        oi_sha = csv_gup["operation_index_checksum"]
        rev_csv_id = f"REV-{IDS[0]}-r01"
        rev_csv = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.11", revision=1, supersedes=None,
            id=rev_csv_id, status="approved", approval_ready=True,
            overall_disposition="approved", review_contract_version="1.3",
            reviewed_gup=dict(id=IDS[0], path=str(GUPS[0]), checksum=digest(data[GUPS[0]]), operation_index_checksum=oi_sha),
            authority=[KEY],
            registered_activations_verified=activations,
            row_decisions=[
                dict(csv_row=a["csv_row"], ref=a["ref"], disposition="approved",
                     source_ref=TARGET_PID, source_line=a["source_line"],
                     page="137", section="TAVERN DRINKS TABLE", basis="temporary e2e test")
                for a in ops["additions"]
            ],
            node_registry_decisions=[], rejected_edges=[], architectural_escalations=[],
            handoff=dict(next_role="integrator", readiness="ready", blocking_ids=[], reason="temporary e2e test"),
        )
        rcsv_path = rev_dir / f"{rev_csv_id}.yaml"
        rcsv_path.write_text(yaml.safe_dump(rev_csv, sort_keys=False), encoding="utf-8")
        bid_csv = f"APPROVED-{IDS[0]}-r01"
        m_csv = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.11", revision=1, supersedes=None,
            id=bid_csv, status="approved", lineage_id=f"MIG-{KEY}-CSV", authority=[KEY],
            approves=dict(review_id=rev_csv_id, review_checksum=digest(rcsv_path.read_bytes()),
                          gup_id=IDS[0], gup_checksum=digest(data[GUPS[0]])),
            components=[
                dict(kind="edges", path=str(cpath.relative_to(temp)), checksum=digest(data[CSV])),
                dict(kind="validation", path=str(REPORTS[0]), checksum=digest(data[REPORTS[0]])),
            ],
            edge_csv_checksum=digest(data[CSV]),
            operation_index=oi, operation_index_checksum=oi_sha,
            node_operations=dict(count=0),
            reviewer_checklist=dict(canonical_files_modified=False, registry_files_modified=False, source_files_modified=False),
        )
        mcsv_path = app_dir / f"{bid_csv}.yaml"
        mcsv_path.write_text(yaml.safe_dump(m_csv, sort_keys=False), encoding="utf-8")
        b_csv = Bundle(
            bundle_id=bid_csv, book_id="sd", manifest_path=mcsv_path, edges_path=cpath,
            review_id=rev_csv_id, review_path=rcsv_path, gup_id=IDS[0], gur_id=None,
            packet_id="cross-packet", constitution_version="1.11", manifest=m_csv, review=rev_csv,
        )
        v_csv = run_verify_bundle(b_csv, temp)
        require(all(c.passed for c in v_csv.checks) and not v_csv.blocking_failures,
                [(c.name, c.detail) for c in v_csv.checks if not c.passed])

        # Build temporary Approved DEL (decision_migration_v1) bundle & run real verify_bundle
        rev_del_id = f"REV-{IDS[1]}-r01"
        rev_del = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.11", revision=1, supersedes=None,
            id=rev_del_id, status="approved", approval_ready=True,
            overall_disposition="approved", review_contract_version="1.3",
            reviewed_gup=dict(id=IDS[1], path=str(GUPS[1]), checksum=digest(data[GUPS[1]])),
            authority=[KEY],
            row_decisions=[],
            node_registry_decisions=[], rejected_edges=[], architectural_escalations=[],
            handoff=dict(next_role="integrator", readiness="ready", blocking_ids=[], reason="temporary e2e test"),
        )
        rdel_path = rev_dir / f"{rev_del_id}.yaml"
        rdel_path.write_text(yaml.safe_dump(rev_del, sort_keys=False), encoding="utf-8")
        bid_del = f"APPROVED-{IDS[1]}-r01"
        m_del = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.11", revision=1, supersedes=None,
            id=bid_del, artifact_kind="decision_migration", status="approved",
            lineage_id=f"MIG-{KEY}-DEL", authority=[KEY],
            operation_model="decision_migration_v1",
            approves=dict(review_id=rev_del_id, review_checksum=digest(rdel_path.read_bytes()),
                          gup_id=IDS[1], gup_checksum=digest(data[GUPS[1]])),
            authority_decisions=[dict(id=KEY, path=str(DEC), checksum=digest((ROOT / DEC).read_bytes()))],
            components=[
                dict(kind="decision_migration", path=str(GUPS[1]), checksum=digest(data[GUPS[1]])),
                dict(kind="validation", path=str(REPORTS[1]), checksum=digest(data[REPORTS[1]])),
            ],
            reviewer_checklist=dict(canonical_files_modified=False, registry_files_modified=False, source_files_modified=False),
        )
        mdel_path = app_dir / f"{bid_del}.yaml"
        mdel_path.write_text(yaml.safe_dump(m_del, sort_keys=False), encoding="utf-8")
        b_del = Bundle(
            bundle_id=bid_del, book_id="sd", manifest_path=mdel_path, edges_path=None,
            review_id=rev_del_id, review_path=rdel_path, gup_id=IDS[1], gur_id=None,
            packet_id="cross-packet", constitution_version="1.11", manifest=m_del, review=rev_del,
        )
        v_del = run_verify_bundle(b_del, temp)
        require(all(c.passed for c in v_del.checks) and not v_del.blocking_failures,
                [(c.name, c.detail) for c in v_del.checks if not c.passed])

        # Isolated joint replay matching all 4 canonical/registry projected hashes
        tp = CanonicalPaths(temp, "shadowdark")
        g, r = CanonicalGraph.load(tp), Registry.load(tp.registry)
        csv_rows = list(csv.DictReader(io.StringIO(data[CSV].decode("utf-8"))))
        g.edges = replay(g.edges, ops, csv_gup["operation_index"], csv_rows, del_gup)
        rebuild(g, r, yaml.safe_load((ROOT / DEC).read_bytes()))
        r.save(tp.registry)
        g.save(tp)
        for rel, pth in ((EDGE, tp.edges), (NODES, tp.nodes), (GRAPH_JSON, tp.graph_json), (REG, tp.registry)):
            require(digest(pth.read_bytes()) == projection["projected_files"][rel], ("Joint E2E hash mismatch", rel))
        return v_csv, v_del


def verify_pair(files, projection, tests):
    require(len(files) == 6, "Expected 6 companion bundle components")
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == {JOINT, CSV, *REPORTS, *GUPS}, "Component paths mismatch")
    csv_plan, direct = [yaml.safe_load(data[path]) for path in GUPS]
    require(
        csv_plan["id"] == IDS[0]
        and direct["id"] == IDS[1]
        and csv_plan["lineage_id"] == f"MIG-{KEY}-CSV"
        and direct["lineage_id"] == f"MIG-{KEY}-DEL"
        and csv_plan["companion_id"] == IDS[1]
        and direct["companion_id"] == IDS[0]
        and csv_plan["standalone_release"] is False
        and direct["standalone_release"] is False
        and csv_plan["authority"] == [KEY]
        and direct["authority"] == [KEY]
        and "operation_model" not in csv_plan
        and direct["operation_model"] == "decision_migration_v1"
        and "edge_csv" not in direct
        and "operation_index" not in direct
        and len(direct["canonical_removals"]) == 9
        and len(csv_plan["operation_index"]["additions"]) == 4
        and not csv_plan["operation_index"]["pending_additions"]
        and not csv_plan["operation_index"]["updates"]
        and [a["id"] for a in csv_plan["node_changes"]["activate_registered"]] == list(ACTIVATED_IDS),
        "Companion GUP shape drift",
    )
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    verify_joint_e2e(data, projection)
    for f in outputs(projection, tests):
        require(f.content == data[f.path.relative_to(ROOT)], f"Nondeterministic component {f.path}")


def finish(projection, tests, create=False):
    files = outputs(projection, tests)
    verify_pair(files, projection, tests)
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    forbidden = [
        ROOT / g.with_suffix(s)
        for g in GUPS
        for s in (".pending.csv", ".nodes.csv", ".blocked.csv", ".edges.csv")
        if g.with_suffix(s) != CSV
    ]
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
        tests = json.loads((ROOT / REPORTS[0]).read_bytes())["test_result"]
    finish(projection, tests, args.publish)
