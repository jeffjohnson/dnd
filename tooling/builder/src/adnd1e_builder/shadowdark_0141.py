"""Build the single CSV-backed SD magic item migration plan authorized by DEC-2026-0141.

Generates and publishes four create-only artifacts under sole authority `DEC-2026-0141` against
`INT-20261225-004` under Constitution 1.11:
- `books/shadowdark/sd/artifacts/evidence/DEC-2026-0141/r01/projection.json`
- `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0141-r01.edges.csv` (3 rows: L2036-L2038)
- `build/reports/GUP-MIG-DEC-2026-0141-r01.validation.json`
- `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0141-r01.yaml`

Operations (Option 1A + 2B, indivisible, no DEL companion, no new node registrations):
1. Append `item_mirror_of_mischief CLASSIFIED_AS item_magic_item` (L2036, mm02, SD p. 307 MIRROR OF MISCHIEF)
2. Append `item_potion_of_forgetfulness CLASSIFIED_AS item_magic_item` (L2037, pf02, SD p. 310 POTION OF FORGETFULNESS)
3. Append `item_mirror_of_mischief EXCLUDES item_magic_item` (L2038, mm07 corrected, aspect `copied gear magic`,
   condition `when the duplicate copies magical gear`, negates/derived, SD p. 307 MIRROR OF MISCHIEF)
- Activates two already-registered degree-0 identities (`item_mirror_of_mischief`, `item_potion_of_forgetfulness`)
  without registration; preserves immutable Analyst inventory (`mm07` correction documented here and in projection).
- Projects `2,037` assertions (`2,034` preserved byte-for-byte + `3` new), `769` canonical nodes, `1,060`
  registry rows (`item_magic_item` degree `140`, `item_mirror_of_mischief` `2`, `item_potion_of_forgetfulness` `1`,
  `item_house_ale` `0`), `269` snapshot-rebound evidence records, `1,447` SD links (`2,037/2,037` selected citations,
  `3` new `exact_page_section`, `0` shared or entity fallbacks), `97/97` SD item passages with exactly one
  `CLASSIFIED_AS item_magic_item`, `45` unrestricted 3-node x 15-scope queries, `90` endpoint checks, staged
  `local-rag` projection (`2,037`/`769`/`269`), and real `verify_bundle` + isolated replay verification.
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
from .shadowdark_0135 import verify_constitution_1_11, verify_historical_releases

KEY = "DEC-2026-0141"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:ccda4b172b4e6eba011e4b6b886276a887e52e3662b28a8c53b094749864e0a5"
BASE = SD / "manifests/INT-20261225-004.json"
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

MIRROR_PID = "shadowdark:SD:treasure:magic-items:mirror-of-mischief"
POTION_PID = "shadowdark:SD:treasure:magic-items:potion-of-forgetfulness"
SCOPED_PIDS = (MIRROR_PID, POTION_PID)

ADD_MIRROR_CLS = "5d95d9712773eca1abc4d32307995528b25549d65076e20b297f350a6c9deda3"
ADD_POTION_CLS = "5ae24f275f7f69a33b9dc1a43c07fbdde0ab94ea0083dd0fd3ee3c8b997fd819"
ADD_MIRROR_EXC = "31164106f56734fea297edec19894771852d3396b9b70f6aab0029eea531d565"

ACTIVATED_IDS = ("item_mirror_of_mischief", "item_potion_of_forgetfulness")
AFFECTED_THREE = ("item_mirror_of_mischief", "item_potion_of_forgetfulness", "item_magic_item")
EXPECTED_EDGES_SHA = "sha256:1515e2f13c6c8d68058472175415019c164ddc20eacbc5f856b8640ea357bae9"

MM07_CORRECTION_NOTE = (
    "Per DEC-2026-0141 Option 2B, the immutable Analyst inventory at "
    "books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T21.21.50.047Z/analyst.json is preserved "
    "byte-for-byte, while Analyst finding mm07 (SD p. 307 line 7: '(except for magical gear, which "
    "looks identical but is mundane in nature)') is corrected from exclusion to proposed assertion "
    "31164106f56734fea297edec19894771852d3396b9b70f6aab0029eea531d565 "
    "(item_mirror_of_mischief EXCLUDES item_magic_item, aspect 'copied gear magic', condition "
    "'when the duplicate copies magical gear', negates/derived). This excludes only magical properties "
    "of the duplicate's copied gear, never original items, the mirror itself, or mundane lookalikes, "
    "and remains distinct from mm02 and pf02 category membership."
)


def inputs():
    """Verify DEC-2026-0141, INT-20261225-004 baseline, Constitution 1.11, 4 signed releases, and coverage pins."""
    require(digest((ROOT / DEC).read_bytes()) == PIN, "DEC-2026-0141 drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(
        doc["id"] == KEY
        and doc["status"] == "approved"
        and doc["constitution_version"] == "1.11"
        and doc["escalation_id"] == "ESC-2026-12-25T21.21.50.047Z"
        and doc["migration_required"] is True,
        "DEC-2026-0141 metadata drift",
    )
    verify_constitution_1_11(ROOT)
    hist_records = verify_historical_releases(ROOT)

    base = json.loads((ROOT / BASE).read_bytes())
    release = base["release"]["data"]
    require(
        base["id"] == "INT-20261225-004"
        and base["constitution_version"] == "1.11"
        and base["counts"]["after"] == {"edges": 2034, "nodes": 767, "registry": 1060}
        and len(release) == 13,
        "Baseline INT-20261225-004 drift",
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
    require(len(live_edges) == 2034 and len(live_ev) == 269, (len(live_edges), len(live_ev)))

    mc = doc["mechanical_coverage"]
    inv = json.loads((ROOT / mc["analyst_inventory"]).read_bytes())
    scope = [l.strip() for l in (ROOT / mc["scope_file"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    require(
        scope == list(SCOPED_PIDS)
        and list(inv["units"]) == list(SCOPED_PIDS)
        and inv["role"] == "analyst"
        and sum(len(v) for v in inv["units"].values()) == 14,
        "Scope or Analyst inventory drift",
    )
    snapshot, ok = ma.scan(ROOT, "shadowdark", set(SCOPED_PIDS))
    snapshot["node_screen"] = dict(sorted(snapshot["node_screen"].items()))
    require(
        ok
        and not snapshot["citation_failures"]
        and snapshot["source_snapshot"] == mc["source_snapshot"] == inv["source_snapshot"]
        and snapshot["snapshot"] == mc["audit_snapshot"],
        "Baseline mechanical audit drift",
    )
    for pid in SCOPED_PIDS:
        require(
            {n for f in inv["units"][pid] for n in f["lines"]} == set(snapshot["units"][pid]["source_lines"]),
            ("Incomplete Analyst line coverage", pid),
        )
    return doc, pins, release, inv, snapshot


def plan(doc, edges, registry, lookup):
    """Validate exact 3 ordinary additions and 2 already-registered degree-0 activations."""
    spec = doc["canonical_migration"]
    require(
        len(spec["additions"]) == 3
        and not spec["updates"]
        and not spec["removals"]
        and len(spec["registered_activations"]) == 2
        and spec["expected_edges_checksum"] == EXPECTED_EDGES_SHA,
        "DEC-2026-0141 canonical_migration shape drift",
    )

    reg_by_id = {r.values["id"]: r.values for r in registry.rows}
    existing_ids = {aid(e) for e in edges}
    require(len(edges) == 2034 and len(existing_ids) == 2034, len(edges))
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")

    # Validate baseline registry state of the two degree-0 activations and House Ale
    activated_ids = []
    for act in spec["registered_activations"]:
        nid = act["id"]
        require(nid in reg_by_id, ("Activation missing from registry", nid))
        cur = reg_by_id[nid]
        require(
            cur["label"] == act["label"]
            and cur["kind"] == act["kind"]
            and cur["subtype"] == act["subtype"] == ""
            and cur["degree"] == "0"
            and cur["roles"] == ""
            and act["baseline_registry_degree"] == 0,
            ("Activation baseline drift", nid, cur, act),
        )
        activated_ids.append(nid)
    require(tuple(activated_ids) == ACTIVATED_IDS, activated_ids)
    require(reg_by_id["item_house_ale"]["degree"] == "0", "House ale must remain degree 0")
    require(reg_by_id["item_magic_item"]["degree"] == "137", reg_by_id["item_magic_item"])

    # Validate exact 3 ordinary additions in listed order
    additions, rows = [], []
    seen_new = set()
    for idx, item in enumerate(spec["additions"], 1):
        require(item["csv_row"] == idx, ("CSV row numbering drift", idx))
        row = dict(item["row"])
        ref = aid(row)
        require(ref == item["assertion_id"], ("Computed assertion_id mismatch", idx, ref, item["assertion_id"]))
        require(ref not in existing_ids and ref not in seen_new, ("Addition collision", idx, ref))
        seen_new.add(ref)
        require(row["source_id"] in reg_by_id and row["target_id"] in reg_by_id, ("Unregistered endpoint", idx, row))
        pid = item["target_passage_id"]
        require(pid in SCOPED_PIDS and pid in lookup, ("Target passage out of scope", pid))
        lines = lookup[pid]["text"].splitlines()
        ln = item["source_line"]
        require(1 <= ln <= len(lines) and lines[ln - 1].strip(), ("Invalid source line", idx, pid, ln))
        derived = vocab.polarity_for(row["edge_type"])
        require(derived and (row["polarity"], row["polarity_basis"]) == derived, ("Derived polarity mismatch", idx, row))
        additions.append(dict(
            csv_row=idx,
            ref=ref,
            finding_id=item["finding_id"],
            source_line=ln,
            target_passage_id=pid,
            row=row,
        ))
        rows.append(row)

    require([a["ref"] for a in additions] == [ADD_MIRROR_CLS, ADD_POTION_CLS, ADD_MIRROR_EXC], "Addition ID order drift")
    # Strict semantic guards on the three rows
    r_mcls, r_pcls, r_mexc = rows
    require(
        r_mcls["edge_type"] == "CLASSIFIED_AS"
        and r_mcls["source_id"] == "item_mirror_of_mischief"
        and r_mcls["target_id"] == "item_magic_item"
        and r_mcls["aspect"] == "equipment category"
        and r_mcls["condition"] == "",
        ("Mirror classification drift", r_mcls),
    )
    require(
        r_pcls["edge_type"] == "CLASSIFIED_AS"
        and r_pcls["source_id"] == "item_potion_of_forgetfulness"
        and r_pcls["target_id"] == "item_magic_item"
        and r_pcls["aspect"] == "equipment category"
        and r_pcls["condition"] == "",
        ("Potion classification drift", r_pcls),
    )
    require(
        r_mexc["edge_type"] == "EXCLUDES"
        and r_mexc["source_id"] == "item_mirror_of_mischief"
        and r_mexc["target_id"] == "item_magic_item"
        and r_mexc["aspect"] == "copied gear magic"
        and r_mexc["condition"] == "when the duplicate copies magical gear"
        and (r_mexc["polarity"], r_mexc["polarity_basis"]) == ("negates", "derived"),
        ("Mirror exclusion drift", r_mexc),
    )

    activations = []
    for act in spec["registered_activations"]:
        nid = act["id"]
        dep_refs = [a["ref"] for a in additions if nid in (a["row"]["source_id"], a["row"]["target_id"])]
        require(dep_refs == list(act["edges_depending_on_it"]), ("Activation dependent refs drift", nid, dep_refs))
        activations.append(dict(
            id=nid,
            label=act["label"],
            kind=act["kind"],
            subtype="",
            baseline_registry_degree=0,
            why_needed=(
                f"{KEY} activates already-registered degree-0 identity {nid} without new registration."
            ),
            edges_depending_on_it=dep_refs,
        ))

    index = dict(
        additions=[dict(csv_row=a["csv_row"], ref=a["ref"]) for a in additions],
        pending_additions=[],
        updates=[],
    )
    parsed = read_operations({"operation_index": index, "node_operations": {"count": 0}}, {}, len(rows))
    require(parsed.additions == [1, 2, 3] and not parsed.pending_additions and not parsed.updates, parsed.summary())

    return dict(
        additions=additions,
        rows=rows,
        index=index,
        activations=activations,
    )


def csv_fields(ops):
    index = ops["index"]
    return dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(_rows_csv(ops["rows"]).encode()),
        edge_csv_rows=3,
        operation_index=index,
        operation_index_checksum=digest(
            json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        canonical_changes=[],
        canonical_removals=[],
        edge_changes=dict(
            updates=[],
            additions=[dict(e, row=ops["rows"][e["csv_row"] - 1]) for e in index["additions"]],
            removals=[],
            pending_additions=[],
        ),
        counts=dict(
            additions=3,
            pending_additions=0,
            updates=0,
            rows_removed=0,
            edge_field_updates=0,
            canonical_row_net_change=3,
            decisions=1,
            nodes_added=0,
            registered_activations=2,
            assertion_evidence_records=269,
        ),
    )


def replay(edges, expected, index, csv_rows):
    """Append the 3 exact rows at lines 2036-2038 without altering any of the 2,034 baseline rows."""
    require(index == expected["index"] and csv_rows == expected["rows"], "Operation drift")
    ops = read_operations({"operation_index": index, "node_operations": {"count": 0}}, {}, len(csv_rows))
    require(ops.additions == [1, 2, 3] and not ops.pending_additions and not ops.updates, ops.summary())
    out = [dict(r) for r in edges]
    for csv_row in ops.added_rows:
        out.append(dict(csv_rows[csv_row - 1]))
    require(len(out) == 2037 and len({aid(r) for r in out}) == 2037, len(out))
    return out


def check_serialization(path, ops):
    """Prove all 2,034 baseline rows retain exact byte-for-byte text in order plus the 3 appended rows."""
    original = (ROOT / EDGE).read_bytes().splitlines(keepends=True)
    require(len(original) == 2035, len(original))  # header + 2,034 rows
    added_lines = _rows_csv(ops["rows"]).encode("utf-8").splitlines(keepends=True)[1:]
    require(len(added_lines) == 3, len(added_lines))
    expected_bytes = b"".join(original + added_lines)
    require(expected_bytes == path.read_bytes(), "Baseline row bytes mutated")
    require(digest(expected_bytes) == EXPECTED_EDGES_SHA, ("Expected edges checksum drift", digest(expected_bytes)))


def rebuild(graph, registry, doc):
    """Activate item_mirror_of_mischief and item_potion_of_forgetfulness and verify exact 3 endpoint deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    reg_by_id = {r.values["id"]: r.values for r in registry.rows}
    require(len(old) == 767 and len(registry.rows) == 1060, (len(old), len(registry.rows)))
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
        and len(after_nodes) == 769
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
        int(after_nodes["item_magic_item"]["degree"]) == 140
        and int(after_nodes["item_mirror_of_mischief"]["degree"]) == 2
        and int(after_nodes["item_potion_of_forgetfulness"]["degree"]) == 1,
        deltas,
    )

    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        if nid in after_nodes:
            r["degree"] = str(after_nodes[nid]["degree"])
            r["roles"] = after_nodes[nid]["roles"]
        require(int(r["degree"]) == int(after_nodes.get(nid, {}).get("degree", 0)), (nid, r["degree"]))
    require(len(registry.rows) == 1060 and reg_by_id["item_house_ale"]["degree"] == "0", len(registry.rows))
    return dict(sorted(deltas.items()))


def coverage(inv, edges, audit, links, lookup, ops):
    """Map all 14 immutable Analyst findings across 2 passages (3 proposed incl. corrected mm07 + 11 excluded)."""
    active = {aid(e): e for e in edges}
    add_by_fid = {a["finding_id"]: a for a in ops["additions"]}
    require(set(add_by_fid) == {"mm02", "pf02", "mm07"}, add_by_fid)

    excluded_spec = {
        "mm01": ("nonmechanical", f"{KEY} — Structural section heading MIRROR OF MISCHIEF."),
        "mm03": ("nonmechanical", f"{KEY} — Physical appearance flavor description excluded under Invariant 11."),
        "mm04": ("nonmechanical", f"{KEY} — Magic item Curse quality label (SD p. 282 QUALITIES), not CS1 Witch spell_curse."),
        "mm05": (
            "nonmechanical",
            f"{KEY} — Local item curse trigger creating an evil duplicate retained at SD p. 307 source; "
            "no separate stat, alignment, summoning, or spell procedure is invoked.",
        ),
        "mm06": (
            "nonmechanical",
            f"{KEY} — Local duplicate manifestation and copying behavior retained at SD p. 307 source; "
            "no separate rule procedure is altered.",
        ),
        "mm08": (
            "nonmechanical",
            f"{KEY} — Local duplicate persistence and chaos-sowing behavior retained at SD p. 307 source; "
            "no separate mechanical procedure is invoked.",
        ),
        "pf01": ("nonmechanical", f"{KEY} — Structural section heading POTION OF FORGETFULNESS."),
        "pf03": ("nonmechanical", f"{KEY} — Physical appearance flavor description excluded under Invariant 11."),
        "pf04": ("nonmechanical", f"{KEY} — Magic item Benefit quality label (SD p. 282 QUALITIES)."),
        "pf05": (
            "out_of_scope",
            f"{KEY} — Whole-dose consumption (SD p. 283 L763 rule_consumables CONSTRAINS item_magic_item) and "
            "potion mixing (SD p. 286 L435 item_magic_item RESOLVED_BY tbl_mixing_potions, only when mixing) "
            "apply via item_magic_item without per-potion duplication; serving/drinking eligibility for an "
            "intelligent recipient is preserved as a local item rule at SD p. 310.",
        ),
        "pf06": (
            "nonmechanical",
            f"{KEY} — Potion-specific permanent memory erasure chosen by server is preserved as a local item "
            "effect rule at SD p. 310; it does not alter a separate memory procedure or prescribe an Intelligence check.",
        ),
    }

    entries, removal_tests = [], []
    for pid in SCOPED_PIDS:
        selected = set(audit["units"][pid]["selected"])
        for f in inv["units"][pid]:
            fid, lines, effect = f["id"], list(f["lines"]), f["effect"]
            rec = dict(
                finding_id=fid,
                source_ref=pid,
                source_id=lookup[pid]["source_id"],
                lines=lines,
                effect=effect,
            )
            if fid in add_by_fid:
                a = add_by_fid[fid]
                ref = a["ref"]
                require(ref in active and ref in selected and a["target_passage_id"] == pid, (fid, ref))
                basis = (
                    MM07_CORRECTION_NOTE
                    if fid == "mm07"
                    else f"{KEY} — Authorized CLASSIFIED_AS item_magic_item membership ({effect})."
                )
                rec.update(basis=basis, disposition="proposed", references=[ref])
                if fid == "mm07":
                    rec["analyst_disposition_corrected"] = True
                removal_tests.append(dict(
                    finding_id=fid,
                    source_ref=pid,
                    remove_assertion=ref,
                    selected_passage=links[ref]["passage_id"],
                    references=[ref],
                    impact=effect,
                ))
            else:
                require(fid in excluded_spec, ("Unclassified Analyst finding", fid))
                reason, basis = excluded_spec[fid]
                rec.update(basis=basis, disposition="excluded", reason=reason)
            entries.append(rec)

    require(len(entries) == 14 and len(removal_tests) == 3, (len(entries), len(removal_tests)))
    return entries, removal_tests


def verify_semantics_and_unrestricted_retrieval(edges, links_list, evidence_records, all_passages):
    """Verify all DEC-2026-0141 acceptance tests: 97 SD items, exclusion boundaries, category links, 45 unrestricted queries, 90 endpoint checks."""
    by_aid = {aid(e): e for e in edges}
    links_by_aid = {l["assertion_id"]: l for l in links_list}

    # 1. Enumerate all 97 SD unit_type=item passages by selected identity: exactly 1 CLASSIFIED_AS item_magic_item each
    sd_item_pids = sorted(p["passage_id"] for p in all_passages if p["book_id"] == "sd" and p.get("unit_type") == "item")
    require(len(sd_item_pids) == 97, len(sd_item_pids))
    selected_by_pid = {}
    for lnk in links_list:
        selected_by_pid.setdefault(lnk["passage_id"], []).append(lnk["assertion_id"])

    for pid in sd_item_pids:
        aids = selected_by_pid.get(pid, [])
        cls_hits = [
            ref for ref in aids
            if by_aid[ref]["edge_type"] == "CLASSIFIED_AS" and by_aid[ref]["target_id"] == "item_magic_item"
        ]
        require(len(cls_hits) == 1, ("SD item passage must have exactly one CLASSIFIED_AS item_magic_item", pid, cls_hits))
    # Preserve non-chapter item_spell_scroll and item_wand memberships (total 99 CLASSIFIED_AS item_magic_item)
    all_mi_cls = [e for e in edges if e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_magic_item"]
    require(
        len(all_mi_cls) == 99
        and any(e["source_id"] == "item_spell_scroll" for e in all_mi_cls)
        and any(e["source_id"] == "item_wand" for e in all_mi_cls),
        len(all_mi_cls),
    )

    # 2. Mirror of Mischief semantics: 1 membership + 1 conditional copied-gear-magic exclusion (distinct from membership)
    mirror_edges = [e for e in edges if "item_mirror_of_mischief" in (e["source_id"], e["target_id"])]
    require(len(mirror_edges) == 2, mirror_edges)
    mirror_cls = by_aid[ADD_MIRROR_CLS]
    mirror_exc = by_aid[ADD_MIRROR_EXC]
    require(
        mirror_cls["edge_type"] == "CLASSIFIED_AS"
        and mirror_cls["aspect"] == "equipment category"
        and mirror_cls["condition"] == ""
        and mirror_exc["edge_type"] == "EXCLUDES"
        and mirror_exc["target_id"] == "item_magic_item"
        and mirror_exc["aspect"] == "copied gear magic"
        and mirror_exc["condition"] == "when the duplicate copies magical gear"
        and (mirror_exc["polarity"], mirror_exc["polarity_basis"]) == ("negates", "derived"),
        (mirror_cls, mirror_exc),
    )
    # No potion procedures or consumables directly attached to Mirror or Potion
    for nid in ("item_mirror_of_mischief", "item_potion_of_forgetfulness"):
        require(
            not any(
                e["source_id"] == nid and e["target_id"] in ("rule_consumables", "tbl_mixing_potions", "spell_curse", "alignment_chaotic", "item_gear")
                or e["target_id"] == nid and e["source_id"] in ("rule_consumables", "tbl_mixing_potions", "spell_curse", "alignment_chaotic", "item_gear")
                for e in edges
            ),
            ("Spurious direct edge on item", nid),
        )

    # 3. Potion of Forgetfulness semantics: 1 membership, category rules L422/L435/L763 verified at baseline lines
    potion_edges = [e for e in edges if "item_potion_of_forgetfulness" in (e["source_id"], e["target_id"])]
    require(len(potion_edges) == 1 and aid(potion_edges[0]) == ADD_POTION_CLS, potion_edges)
    l422, l435, l763 = edges[422 - 2], edges[435 - 2], edges[763 - 2]
    require(
        (l422["source_id"], l422["edge_type"], l422["target_id"]) == ("item_magic_item", "FEEDS_INTO", "rule_treasure")
        and (l435["source_id"], l435["edge_type"], l435["target_id"], l435["condition"])
        == ("item_magic_item", "RESOLVED_BY", "tbl_mixing_potions", "when mixing potions")
        and (l763["source_id"], l763["edge_type"], l763["target_id"], l763["condition"])
        == ("rule_consumables", "CONSTRAINS", "item_magic_item", "for consumable items"),
        (l422, l435, l763),
    )
    # House ale stays degree 0
    require(not any("item_house_ale" in (e["source_id"], e["target_id"]) for e in edges), "Unexpected House Ale edge")

    # 4. Unrestricted retrieval for all 3 affected identities across all 15 nonempty book sets (45 queries)
    #    + both endpoints of all 3 new assertions with SD on and off (90 endpoint checks)
    book_codes = ("SD", "CS1", "CS2", "CS3")
    new_refs = (ADD_MIRROR_CLS, ADD_POTION_CLS, ADD_MIRROR_EXC)
    unrestricted_summary = {}
    total_scoped_queries = 0
    endpoint_checks = 0
    combos = [combo for r in range(1, 5) for combo in itertools.combinations(book_codes, r)]
    require(len(combos) == 15, len(combos))

    for nid in AFFECTED_THREE:
        incident = [e for e in edges if nid in (e["source_id"], e["target_id"])]
        sd_expected_ids = {aid(e) for e in incident if e["book"] == "SD"}
        for combo in combos:
            res = retrieval.scoped_node_evidence(
                edges, links_list, evidence_records, all_passages, nid, combo,
            )
            total_scoped_queries += 1
            got_ids = set(res["assertions"])
            for item in res["items"]:
                require(item["book"] in combo, (nid, combo, item))
            if "SD" in combo:
                require(sd_expected_ids.issubset(got_ids), (nid, combo, sd_expected_ids - got_ids))
            else:
                for ref in new_refs:
                    require(ref not in got_ids, (nid, combo, ref, "SD-only assertion leaked"))
        full_res = retrieval.scoped_node_evidence(
            edges, links_list, evidence_records, all_passages, nid, book_codes,
        )
        unrestricted_summary[nid] = dict(
            assertions_all_books=len(full_res["assertions"]),
            passages_all_books=len(full_res["passages"]),
            items_all_books=len(full_res["items"]),
        )

    for combo in combos:
        enabled = set(combo)
        for ref in new_refs:
            e = by_aid[ref]
            for ep in (e["source_id"], e["target_id"]):
                res = retrieval.scoped_node_evidence(
                    edges, links_list, evidence_records, all_passages, ep, combo,
                )
                got_ids = set(res["assertions"])
                if "SD" in enabled:
                    require(ref in got_ids, (combo, ref, ep))
                else:
                    require(ref not in got_ids, (combo, ref, ep))
                endpoint_checks += 1

    require(total_scoped_queries == 45 and endpoint_checks == 90, (total_scoped_queries, endpoint_checks))
    return dict(
        sd_item_passages_verified=97,
        classified_as_magic_item_total=99,
        non_chapter_preserved=["item_spell_scroll", "item_wand"],
        direct_dependencies_verified=3,
        unrestricted_scoped_queries_passed=total_scoped_queries,
        endpoint_checks_verified=endpoint_checks,
        unrestricted_three_node_retrieval=unrestricted_summary,
        baseline_category_rules_traced={"L422": aid(l422), "L435": aid(l435), "L763": aid(l763)},
        house_ale_degree_zero_preserved=True,
    )


def _verify_staged_importer(temp, graph, shared):
    """Run local-rag build_database.project() in memory against staged DEC-2026-0141 output."""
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
        counts["Assertion"] == 2037
        and counts["CITATION"] == 2037
        and counts["Entity"] == 769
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


def stage(graph, registry, release, ops, doc, inv, lookup):
    """Project all 13 release files in an isolated temporary directory and verify every invariant."""
    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec

    with TemporaryDirectory(prefix="sd0141-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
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

        require(len(links) == 2037 and stats["SD"]["total_edges"] == 1447, (len(links), stats["SD"]))
        # Every prior selection preserved byte-for-byte (purely additive append!)
        for old_id, old_rec in prior_links.items():
            require(links[old_id] == old_rec, ("Prior link record drift", old_id, links[old_id], old_rec))
        for a in ops["additions"]:
            rec = links[a["ref"]]
            require(
                rec["passage_id"] == a["target_passage_id"]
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

        audit, audit_ok = ma.scan(temp, "shadowdark", set(SCOPED_PIDS))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(audit_ok and not audit["citation_failures"], audit["citation_failures"])
        findings, removal_tests = coverage(inv, graph.edges, audit, links, lookup, ops)
        sem_summary = verify_semantics_and_unrestricted_retrieval(graph.edges, links_list, shared, all_passages)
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
        execution_order=["append_1_to_3"],
        affected_endpoints=degrees,
        projected_assertions=2037,
        preserved_assertions=2034,
        additions_count=3,
        updates_count=0,
        removals_count=0,
        projected_nodes=769,
        projected_registry_rows=1060,
        registered_activations=ops["activations"],
        projected_evidence_records=ev_count,
        projected_files=hashes,
        projected_publication=publication,
        links=stats,
        semantics_and_unrestricted_retrieval=sem_summary,
        staged_importer_counts=importer_summary,
        candidate_review=audit,
        analyst_evidence=doc["mechanical_coverage"],
        mm07_correction_note=MM07_CORRECTION_NOTE,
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
        canonical_rows_read=2034,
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
        registered_activations=projection["registered_activations"],
        affected_endpoints=projection["affected_endpoints"],
        semantics_and_unrestricted_retrieval=projection["semantics_and_unrestricted_retrieval"],
        staged_importer_counts=projection["staged_importer_counts"],
        candidate_snapshot=projection["candidate_review"]["snapshot"],
        mm07_correction_note=MM07_CORRECTION_NOTE,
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
            additions_proposed=[],
            activate_registered=projection["registered_activations"],
            relabels=[],
            replacements=[],
        ),
        scope_adjustment_note=MM07_CORRECTION_NOTE,
        mechanical_coverage=projection["mechanical_coverage"],
        mechanical_coverage_evidence=proj_ref,
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=(
                "Review GUP-MIG-DEC-2026-0141-r01 (3 ordinary additions + 2 registered degree-0 "
                "activations, 0 registrations) after fresh isolated blind reading of SD p. 307 "
                "MIRROR OF MISCHIEF and SD p. 310 POTION OF FORGETFULNESS (8 nonblank lines, 14 "
                "Analyst findings with mm07 corrected to conditional copied-gear-magic EXCLUDES). "
                "Pin registered_activations_verified with both mirror refs and the potion ref."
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


def verify_e2e(
    data,
    projection,
    *,
    drop_activation=False,
    stale_activation_degree=False,
    duplicate_registration=False,
    drop_classification=False,
    drop_exclusion=False,
    bad_exclusion_condition=False,
    alter_legacy_row=False,
):
    """Exercise read_operations, real verify_bundle, and isolated replay (never published)."""
    gup = yaml.safe_load(data[GUP])
    ops = projection["operations"]
    activations = [dict(a) for a in ops["activations"]]

    if drop_activation:
        activations = activations[:-1]
    require(
        {a["id"] for a in activations} == set(ACTIVATED_IDS),
        ("Partial registered activation rejected", [a["id"] for a in activations]),
    )

    if stale_activation_degree:
        activations[0]["baseline_registry_degree"] = 1
    for a in activations:
        require(a["baseline_registry_degree"] == 0, ("Stale activation degree rejected", a))

    if duplicate_registration:
        reg = Registry.load(CanonicalPaths(ROOT, "shadowdark").registry)
        require(ACTIVATED_IDS[0] not in reg.ids, f"Duplicate registration rejected: {ACTIVATED_IDS[0]} already registered")

    csv_rows = list(csv.DictReader(io.StringIO(data[CSV].decode("utf-8"))))
    if drop_classification:
        csv_rows = [r for r in csv_rows if aid(r) != ADD_POTION_CLS]
    if drop_exclusion:
        csv_rows = [r for r in csv_rows if aid(r) != ADD_MIRROR_EXC]
    if bad_exclusion_condition:
        csv_rows = [dict(r) for r in csv_rows]
        csv_rows[2]["condition"] = ""

    require(len(csv_rows) == 3, ("Incomplete 3-row CSV rejected", len(csv_rows)))
    require(
        any(aid(r) == ADD_MIRROR_CLS for r in csv_rows) and any(aid(r) == ADD_POTION_CLS for r in csv_rows),
        "Missing magic item classification rejected",
    )
    require(
        any(
            aid(r) == ADD_MIRROR_EXC
            and r["edge_type"] == "EXCLUDES"
            and r["aspect"] == "copied gear magic"
            and r["condition"] == "when the duplicate copies magical gear"
            for r in csv_rows
        ),
        "Missing or overbroad mirror exclusion rejected",
    )

    with TemporaryDirectory(prefix="sd0141-e2e-") as td:
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        shutil.copytree(ROOT / "schemas", temp / "schemas")
        (temp / "build/reports").mkdir(parents=True)
        for rel in (GUP, REPORT):
            (temp / rel).parent.mkdir(parents=True, exist_ok=True)
            (temp / rel).write_bytes(data[rel])

        app_dir = temp / ART / "approved"
        rev_dir = temp / ART / "reviews"
        app_dir.mkdir(parents=True)
        rev_dir.mkdir(parents=True)

        cpath = app_dir / f"APPROVED-{GID}-r01.edges.csv"
        cpath.write_bytes(data[CSV])
        oi = gup["operation_index"]
        oi_sha = gup["operation_index_checksum"]
        rev_id = f"REV-{GID}-r01"
        rev = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.11", revision=1, supersedes=None,
            id=rev_id, status="approved", approval_ready=True,
            overall_disposition="approved", review_contract_version="1.3",
            reviewed_gup=dict(id=GID, path=str(GUP), checksum=digest(data[GUP]), operation_index_checksum=oi_sha),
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
            node_registry_decisions=[], rejected_edges=[], architectural_escalations=[],
            handoff=dict(next_role="integrator", readiness="ready", blocking_ids=[], reason="temporary e2e test"),
        )
        rpath = rev_dir / f"{rev_id}.yaml"
        rpath.write_text(yaml.safe_dump(rev, sort_keys=False), encoding="utf-8")
        bid = f"APPROVED-{GID}-r01"
        manifest = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.11", revision=1, supersedes=None,
            id=bid, status="approved", lineage_id=LINEAGE, authority=[KEY],
            approves=dict(
                review_id=rev_id, review_checksum=digest(rpath.read_bytes()),
                gup_id=GID, gup_checksum=digest(data[GUP]),
            ),
            components=[
                dict(kind="edges", path=str(cpath.relative_to(temp)), checksum=digest(data[CSV])),
                dict(kind="validation", path=str(REPORT), checksum=digest(data[REPORT])),
            ],
            edge_csv_checksum=digest(data[CSV]),
            operation_index=oi, operation_index_checksum=oi_sha,
            node_operations=dict(count=0),
            reviewer_checklist=dict(canonical_files_modified=False, registry_files_modified=False, source_files_modified=False),
        )
        mpath = app_dir / f"{bid}.yaml"
        mpath.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        bundle = Bundle(
            bundle_id=bid, book_id="sd", manifest_path=mpath, edges_path=cpath,
            review_id=rev_id, review_path=rpath, gup_id=GID, gur_id=None,
            packet_id="cross-packet", constitution_version="1.11", manifest=manifest, review=rev,
        )
        verdict = run_verify_bundle(bundle, temp)
        require(
            all(c.passed for c in verdict.checks) and not verdict.blocking_failures,
            [(c.name, c.detail) for c in verdict.checks if not c.passed],
        )

        # Isolated replay matching all 4 canonical/registry projected hashes
        tp = CanonicalPaths(temp, "shadowdark")
        g, r = CanonicalGraph.load(tp), Registry.load(tp.registry)
        if alter_legacy_row:
            g.edges[422 - 2]["aspect"] = "altered xp source"
        g.edges = replay(g.edges, ops, gup["operation_index"], csv_rows)
        rebuild(g, r, yaml.safe_load((ROOT / DEC).read_bytes()))
        r.save(tp.registry)
        g.save(tp)
        for rel, pth in ((EDGE, tp.edges), (NODES, tp.nodes), (GRAPH_JSON, tp.graph_json), (REG, tp.registry)):
            require(digest(pth.read_bytes()) == projection["projected_files"][rel], ("E2E projected hash mismatch", rel))
        return verdict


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
        and "companion_id" not in gup
        and len(gup["operation_index"]["additions"]) == 3
        and not gup["operation_index"]["pending_additions"]
        and not gup["operation_index"]["updates"]
        and not gup["node_changes"]["additions_proposed"]
        and [a["id"] for a in gup["node_changes"]["activate_registered"]] == list(ACTIVATED_IDS),
        "GUP shape drift",
    )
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
