"""Build DEC-2026-0136 r01 (CS2 p. 17 shuriken speed living-creature condition identity replacement).

Generates and publishes deterministic create-only bundle `GUP-MIG-DEC-2026-0136-r01` against
`INT-20261224-005` under Constitution 1.11:
- Single condition-only CAS identity replacement at canonical CSV line 1789:
  retires `f4a1688c23505712c25a2a36685ccc38a0d83b9fdb287a5992065c121683f5f4`
  (`when stepped on in ground`) and replaces it in place with
  `d01c7d07ffdffe0bdda5d2b6829328610d6754b7d8c9df224db68c2ed6a19ac1`
  (`when a living creature steps on it in the ground`).
- Preserves `section: NEW WEAPONS`, `aspect: caltrop speed reduction`, `worsens`/`read`,
  CS2 optionality, page `17`, sibling contact damage assertion
  `52259be4dca4412e77891495804707f9b113d2b34b9b9255fdda67dec3bb2c2d` (CSV line 1999),
  and all other 1,997 canonical rows byte-for-byte in exact relative order.
- Preserves `nodes_master.csv` and `registries/nodes.csv` byte-for-byte (764 nodes, 1,059 registry,
  0 degree deltas), preserves all 269 `assertion_evidence.jsonl` records with only `snapshot_sha256`
  rebound, preserves all 1,998 passage selections (only CS2 movement link changes ID/condition;
  CS2 136 `exact_page_section` + 83 `exact_page_embedded` = 219, 0 corpus `exact_page_entity_match`),
  and verifies all 39 mapped removal paths (including 5 Core reprint paths) across all 15 nonempty
  book selections plus living/nonliving/no-step/ordinary-attack shuriken applicability and staged
  `local-rag` importer projection (`1,998` Assertions, `764` Entities, `269` EVIDENCE).
"""
import argparse
import csv
import io
import itertools
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

from artifact_io import Output, artifact_schemas, digest, json_bytes, publish, validate_outputs, verify_inputs
import mechanical_audit as ma
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import rebuild_nodes
from adnd1e_integrator.operations import read_operations
from shadowdark import retrieval
from shadowdark.jsonl import link_edges
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only
from .shadowdark_0122 import ROOT, SD, BOOKS, IDENTITY_REDIRECTS, IDENTITY_REDIRECTS_PIN, aid, require, validate_exports
from .shadowdark_0135 import verify_constitution_1_11, verify_historical_releases

KEY = "DEC-2026-0136"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:333e40e67ea6a349b54f3addc2fa326dcc1b1aac18a95dcb17cdec1680aa3936"
BASE = SD / "manifests/INT-20261224-005.json"
ART = BOOKS / "sd/artifacts"

GID = f"GUP-MIG-{KEY}-r01"
GUP = ART / f"gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJECTION = ART / f"evidence/{KEY}/r01/projection.json"
EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
REG = str(SD / "registries/nodes.csv")
TARGET_PID = "shadowdark:CS2:characters:new-weapons:new-weapons-table"
CONTEXT_PID = "shadowdark:SD:characters:gear:weapons-table"

OLD_AID = "f4a1688c23505712c25a2a36685ccc38a0d83b9fdb287a5992065c121683f5f4"
NEW_AID = "d01c7d07ffdffe0bdda5d2b6829328610d6754b7d8c9df224db68c2ed6a19ac1"
CONTACT_AID = "52259be4dca4412e77891495804707f9b113d2b34b9b9255fdda67dec3bb2c2d"
EXPECTED_EDGES_SHA = "sha256:6606c13636a74817b1c269722d0343ae8597435d8ca1704f41d33a554ea7f646"


def inputs():
    """Verify Decision, INT-20261224-005 baseline, Constitution 1.11, signed releases, and coverage pins."""
    require(digest((ROOT / DEC).read_bytes()) == PIN, "Decision drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(
        doc["id"] == KEY
        and doc["status"] == "approved"
        and doc["constitution_version"] == "1.11"
        and doc["escalation_id"] == "ESC-2026-12-25T04.39.06.225Z",
        "Decision metadata drift",
    )
    verify_constitution_1_11(ROOT)
    verify_historical_releases(ROOT)

    base = json.loads((ROOT / BASE).read_bytes())
    release = base["release"]["data"]
    require(
        base["id"] == "INT-20261224-005"
        and base["constitution_version"] == "1.11"
        and base["counts"]["after"] == {"edges": 1998, "nodes": 764, "registry": 1059}
        and base["counts"]["assertion_evidence_after"] == 269
        and len(release) == 13,
        "Baseline INT-20261224-005 drift",
    )

    pins = {str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN}
    pins.update({item["path"]: item["checksum"] for item in doc["evidence"]})
    for path, sha in release.items():
        require(pins.get(path, sha) == sha, ("Pin conflict", path))
        pins[path] = sha
    for book in ("sd", "cs1", "cs2", "cs3"):
        pins.setdefault(
            str(BOOKS / book / "jsonl/passages.jsonl"),
            digest((ROOT / BOOKS / book / "jsonl/passages.jsonl").read_bytes()),
        )
    verify_inputs(ROOT, pins)

    # Confirm live retrieval baseline verifies cleanly at 269 records
    live_edges, live_ev = retrieval.verified_snapshot()
    require(len(live_edges) == 1998 and len(live_ev) == 269, (len(live_edges), len(live_ev)))

    cov = doc["coverage"]
    inv = json.loads((ROOT / cov["analyst_inventory"]).read_bytes())
    scope = [l.strip() for l in (ROOT / cov["scope_file"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    require(scope == [TARGET_PID] and set(inv["units"]) == {TARGET_PID}, "Scope drift")
    snapshot, ok = ma.scan(ROOT, "shadowdark", set(inv["units"]))
    snapshot["node_screen"] = dict(sorted(snapshot["node_screen"].items()))
    require(
        ok
        and not snapshot["citation_failures"]
        and snapshot["source_snapshot"] == cov["source_snapshot"] == inv["source_snapshot"]
        and snapshot["snapshot"] == cov["audit_snapshot"],
        "Baseline mechanical audit drift",
    )
    return doc, pins, release, inv, snapshot


def plan(doc, edges, registry, lookup):
    """Validate the single DEC-2026-0136 condition-only CAS replacement and build operation_index."""
    mig = doc["canonical_migration"]
    updates = mig["updates"]
    require(
        len(updates) == 1
        and not mig["additions"]
        and not mig["removals"]
        and mig["before_after_id_map"] == {OLD_AID: NEW_AID}
        and mig["preserve_contact_damage_id"] == CONTACT_AID
        and mig["expected_edges_checksum"] == EXPECTED_EDGES_SHA,
        "Decision canonical_migration shape drift",
    )

    u = updates[0]
    row_no = u["csv_line"]
    require(
        row_no == u["canonical_row"] == 1789
        and u["csv_row"] == 1
        and u["ref"] == u["retired_assertion_id"] == OLD_AID
        and u["successor_ref"] == u["replacement_assertion_id"] == NEW_AID
        and u["target_passage_id"] == TARGET_PID
        and u["projected_link_status"] == "exact_page_section",
        "Update locator or ID drift",
    )

    live = edges[row_no - 2]
    before = dict(u["before"])
    after = dict(u["after"])
    require(live == before, ("Before-image drift", row_no, live, before))
    require(aid(before) == OLD_AID, ("Before assertion ID drift", aid(before)))
    require(aid(after) == NEW_AID, ("After assertion ID drift", aid(after)))

    diff = {k: {"canonical": before[k], "patch": after[k]} for k in before if before[k] != after[k]}
    require(
        diff == u["changes"] == {
            "condition": {
                "canonical": "when stepped on in ground",
                "patch": "when a living creature steps on it in the ground",
            }
        },
        ("Unexpected field delta", diff),
    )

    # Confirm NEW_AID does not collide with any existing assertion and CONTACT_AID is intact at CSV line 1999
    existing_ids = {aid(e): idx + 2 for idx, e in enumerate(edges)}
    require(OLD_AID in existing_ids and existing_ids[OLD_AID] == 1789, "Old assertion missing at L1789")
    require(NEW_AID not in existing_ids, "Successor assertion ID collides with existing canonical row")
    require(CONTACT_AID in existing_ids and existing_ids[CONTACT_AID] == 1999, "Contact damage sibling missing at L1999")
    require(after["source_id"] in registry.ids and after["target_id"] in registry.ids, "Missing canonical endpoint")
    require(TARGET_PID in lookup and CONTEXT_PID in lookup, "Missing CS2/SD weapon passage")

    op_entry = dict(
        csv_row=1,
        canonical_row=1789,
        ref=OLD_AID,
        successor_ref=NEW_AID,
        changes=diff,
    )
    index = dict(updates=[op_entry], additions=[], pending_additions=[])
    require(index == doc["packaging"]["operation_index"], "operation_index mismatch against Decision")
    return dict(
        updates=[
            dict(
                **op_entry,
                retired_assertion_id=OLD_AID,
                replacement_assertion_id=NEW_AID,
                before=before,
                after=after,
                target_passage_id=TARGET_PID,
                projected_link_status="exact_page_section",
            )
        ],
        additions=[],
        rows=[after],
        index=index,
        before_after_id_map={OLD_AID: NEW_AID},
    )


def replay(edges, ops, index, csv_rows):
    """Apply the single reviewed CAS replacement via read_operations and verify 1,997 unchanged rows."""
    parsed = read_operations({"operation_index": index, "node_operations": {"count": 0}}, {}, len(csv_rows))
    require(
        len(parsed.updates) == 1
        and not parsed.additions
        and not parsed.pending_additions
        and not parsed.registrations,
        parsed.summary(),
    )
    out = [dict(row) for row in edges]
    u = parsed.updates[0]
    spec = ops["updates"][0]
    patch_row = csv_rows[u.csv_row - 1]
    require(
        u.canonical_line == spec["canonical_row"] == 1789
        and u.ref == spec["ref"] == OLD_AID
        and u.changes == spec["changes"]
        and out[u.canonical_index] == spec["before"]
        and patch_row == spec["after"],
        "Replay CAS precondition failure",
    )
    out[u.canonical_index] = dict(patch_row)

    # Confirm exact 1,997 preserved rows, 0 retired ID present, 1 successor ID present, contact sibling preserved
    require(len(out) == 1998, len(out))
    ids = [aid(r) for r in out]
    require(len(set(ids)) == 1998, "Duplicate assertion identity after replay")
    require(OLD_AID not in ids and NEW_AID in ids and CONTACT_AID in ids, "ID mapping invariant failure")
    require(ids[1789 - 2] == NEW_AID and ids[1999 - 2] == CONTACT_AID, "Row position drift")
    unchanged = sum(1 for i, (a, b) in enumerate(zip(edges, out, strict=True)) if i != (1789 - 2) and a == b)
    require(unchanged == 1997, ("Unchanged sibling count drift", unchanged))
    return out


def rebuild(graph, registry):
    """Recompute derived node state and assert zero node or registry deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in old.items()},
        {i: r["kind"] for i, r in old.items()},
        {},
        tier2_enabled=False,
    )
    after_nodes = {n["id"]: dict(n, subtype=old[n["id"]]["subtype"]) for n in rebuilt}
    require(set(old) == set(after_nodes) and len(after_nodes) == 764, "Canonical node set changed")
    graph.nodes = [after_nodes[i] for i in old]
    for nid, node in after_nodes.items():
        require(node == old[nid], ("Unexpected canonical node delta", nid, old[nid], node))
    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        if nid in after_nodes:
            require(
                r["degree"] == str(after_nodes[nid]["degree"])
                and r["roles"] == after_nodes[nid]["roles"],
                ("Unexpected registry delta", nid, r, after_nodes[nid]),
            )
    require(len(registry.rows) == 1059, len(registry.rows))
    return {}


def _verify_book_scopes_reprints_and_shuriken(root, edges, evidence, doc, mapped_tests):
    """Verify all 39 mapped paths across all 15 nonempty book selections plus shuriken applicability."""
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

    reprint_paths = doc["coverage"]["reprint_paths"]
    require(len(reprint_paths) == 5, len(reprint_paths))
    require(len(mapped_tests) == 39, len(mapped_tests))

    # 1. All 39 mapped removal paths across all 15 nonempty book selections (585 scoped checks)
    scoped_checks = 0
    reprint_scope_checks = 0
    for combo in combos:
        enabled = set(combo)
        has_cs2 = "CS2" in enabled
        has_sd = "SD" in enabled
        vis_edges = {k for k, e in active_by_id.items() if e["book"] in enabled}
        vis_ev = [r for r in evidence if r["book"] in enabled]
        require(all(r["book"] in enabled for r in vis_ev), combo)

        for test in mapped_tests:
            refs = test["references"]
            if len(refs) == 1:
                # Single-step CS2 p. 17 assertion: visible iff CS2 enabled
                require((refs[0] in vis_edges) == has_cs2, (combo, test["analyst_finding"]))
            else:
                step1, step2 = refs
                require((step1 in vis_edges) == has_cs2, (combo, test["analyst_finding"], "step1"))
                require((step2 in vis_edges) == has_sd, (combo, test["analyst_finding"], "step2"))
                if has_cs2 and has_sd:
                    require(links_by_id[step1]["passage_id"] == TARGET_PID, (combo, step1))
                    require(links_by_id[step2]["passage_id"] == CONTEXT_PID, (combo, step2))
                reprint_scope_checks += 1
            scoped_checks += 1

        # Grounded shuriken effects visibility: both absent when CS2 disabled, both present when CS2 enabled
        require((NEW_AID in vis_edges) == has_cs2, (combo, "shuriken_speed"))
        require((CONTACT_AID in vis_edges) == has_cs2, (combo, "shuriken_damage"))
        require(OLD_AID not in vis_edges, (combo, "retired_id_leaked"))

    require(scoped_checks == 585 and reprint_scope_checks == 75, (scoped_checks, reprint_scope_checks))

    # 2. Positive and negative shuriken applicability matrix
    speed_row = active_by_id[NEW_AID]
    damage_row = active_by_id[CONTACT_AID]
    thrown_dmg_row = next(
        e for e in edges
        if e["source_id"] == "weapon_shuriken" and e["edge_type"] == "FEEDS_INTO" and e["target_id"] == "cbt_damage_roll"
    )
    class_row = next(
        e for e in edges
        if e["source_id"] == "weapon_shuriken" and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_weapon"
    )

    def ground_effect_applies(row, *, cs2_enabled, placed_in_ground, stepped_on, is_living_creature):
        if not cs2_enabled:
            return False
        cond = row["condition"].lower()
        require("living creature" in cond and "steps on it in the ground" in cond, row["condition"])
        return placed_in_ground and stepped_on and is_living_creature

    # Positive: living creature steps on grounded shuriken -> both speed reduction & contact damage apply
    require(
        ground_effect_applies(speed_row, cs2_enabled=True, placed_in_ground=True, stepped_on=True, is_living_creature=True)
        and ground_effect_applies(damage_row, cs2_enabled=True, placed_in_ground=True, stepped_on=True, is_living_creature=True),
        "Living creature stepping on grounded shuriken must trigger both effects",
    )
    # Negative 1: nonliving creature steps on grounded shuriken -> neither ground effect applies
    require(
        not ground_effect_applies(speed_row, cs2_enabled=True, placed_in_ground=True, stepped_on=True, is_living_creature=False)
        and not ground_effect_applies(damage_row, cs2_enabled=True, placed_in_ground=True, stepped_on=True, is_living_creature=False),
        "Nonliving creature must be excluded from both ground effects",
    )
    # Negative 2: grounded shuriken not stepped on -> neither ground effect applies
    require(
        not ground_effect_applies(speed_row, cs2_enabled=True, placed_in_ground=True, stepped_on=False, is_living_creature=True)
        and not ground_effect_applies(damage_row, cs2_enabled=True, placed_in_ground=True, stepped_on=False, is_living_creature=True),
        "Unstepped grounded shuriken must trigger neither ground effect",
    )
    # Negative 3: ordinary thrown attack (not placed in ground) -> neither ground effect applies; ordinary damage intact
    require(
        not ground_effect_applies(speed_row, cs2_enabled=True, placed_in_ground=False, stepped_on=False, is_living_creature=True)
        and not ground_effect_applies(damage_row, cs2_enabled=True, placed_in_ground=False, stepped_on=False, is_living_creature=True)
        and thrown_dmg_row["condition"] == ""
        and class_row["condition"] == "",
        "Ordinary thrown shuriken attack must remain independent of ground effects",
    )
    # Negative 4: CS2 disabled -> neither ground effect applies
    require(
        not ground_effect_applies(speed_row, cs2_enabled=False, placed_in_ground=True, stepped_on=True, is_living_creature=True)
        and not ground_effect_applies(damage_row, cs2_enabled=False, placed_in_ground=True, stepped_on=True, is_living_creature=True),
        "Disabled CS2 must expose neither ground effect",
    )
    # Exact identical living-creature condition wording on both grounded effects, independent edge types & targets
    require(
        speed_row["condition"] == damage_row["condition"] == "when a living creature steps on it in the ground"
        and speed_row["edge_type"] == "MODIFIES" and speed_row["target_id"] == "ex_movement"
        and speed_row["polarity"] == "worsens" and speed_row["polarity_basis"] == "read"
        and speed_row["section"] == "NEW WEAPONS"
        and damage_row["edge_type"] == "TRIGGERS" and damage_row["target_id"] == "rule_damage"
        and damage_row["polarity"] == "inflicts" and damage_row["polarity_basis"] == "read"
        and damage_row["section"] == "NEW WEAPONS TABLE",
        (speed_row, damage_row),
    )

    return dict(
        book_combinations_verified=15,
        mapped_paths_verified=39,
        scoped_path_checks=scoped_checks,
        reprint_paths_verified=5,
        reprint_scope_checks=reprint_scope_checks,
        shuriken_applicability_verified=dict(
            living_stepper_triggers_both=True,
            nonliving_stepper_excluded=True,
            no_step_excluded=True,
            ordinary_thrown_attack_independent=True,
            cs2_disabled_exposes_neither=True,
            shared_condition="when a living creature steps on it in the ground",
            speed_assertion_id=NEW_AID,
            damage_assertion_id=CONTACT_AID,
            retired_assertion_id=OLD_AID,
        ),
    )


def _verify_staged_importer(temp, graph, shared):
    """Run local-rag build_database.project() in memory against staged DEC-2026-0136 output."""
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
    aids = {row["id"] for row in plan_obj.rows["Assertion"]}
    citation_defects = sum(bool(row["citation_defect"]) for row in plan_obj.rows["Assertion"])
    semantic_warnings = sum(bool(row["semantic_warning"]) for row in plan_obj.rows["Assertion"])
    require(
        counts["Assertion"] == 1998
        and counts["Entity"] == 764
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 269
        and citation_defects == 0
        and semantic_warnings == 0
        and OLD_AID not in aids
        and NEW_AID in aids
        and CONTACT_AID in aids,
        (counts, citation_defects, semantic_warnings),
    )
    return dict(
        sorted(counts.items()),
        citation_defects=citation_defects,
        semantic_warnings=semantic_warnings,
    )


def stage(graph, registry, units, release, ops, doc, inv, lookup):
    """Project all 13 release files in an isolated temporary directory and verify every invariant."""
    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec

    with TemporaryDirectory(prefix="sd0136-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        for book in ("sd", "cs1", "cs2", "cs3"):
            shutil.copytree(ROOT / BOOKS / book, temp / BOOKS / book, symlinks=True)
        paths = CanonicalPaths(temp, "shadowdark")
        registry.save(paths.registry)
        graph.save(paths)

        # Verify exact Decision-pinned edges_master.csv checksum and unchanged node/registry bytes
        require(digest(paths.edges.read_bytes()) == EXPECTED_EDGES_SHA, ("Edges checksum mismatch", digest(paths.edges.read_bytes())))
        require(digest(paths.nodes.read_bytes()) == release[NODES], "nodes_master.csv changed unexpectedly")
        require(digest(paths.registry.read_bytes()) == release[REG], "registries/nodes.csv changed unexpectedly")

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

        # CS2 exact counts & zero corpus entity fallback
        require(
            stats["CS2"]["total_edges"] == 219
            and stats["CS2"]["by_match_status"] == {"exact_page_embedded": 83, "exact_page_section": 136}
            and all("exact_page_entity_match" not in stats[c]["by_match_status"] for c in retrieval.BOOKS),
            stats,
        )

        # Preserve all 1,998 passage selections under OLD_AID -> NEW_AID mapping; only the CS2 movement link changes ID & condition
        require(len(links) == 1998 and OLD_AID not in links and NEW_AID in links, len(links))
        for old_id, old_rec in prior_links.items():
            mapped_id = NEW_AID if old_id == OLD_AID else old_id
            new_rec = links[mapped_id]
            require(new_rec["passage_id"] == old_rec["passage_id"], (old_id, old_rec["passage_id"], new_rec["passage_id"]))
            if old_id == OLD_AID:
                require(
                    new_rec["match_status"] == "exact_page_section"
                    and new_rec["cited_section"] == "NEW WEAPONS"
                    and new_rec["condition"] == "when a living creature steps on it in the ground"
                    and new_rec["edge_csv_line"] == 1789,
                    new_rec,
                )
            else:
                require(new_rec == old_rec, ("Unexpected link drift on non-target assertion", old_id))

        # Verify SD, CS1, CS3 edge_passage_links.jsonl are byte-identical
        for book in ("sd", "cs1", "cs3"):
            rel = str(BOOKS / book / "jsonl/edge_passage_links.jsonl")
            require(digest((temp / rel).read_bytes()) == release[rel], ("Unexpected link file drift", rel))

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

        audit, audit_ok = ma.scan(temp, "shadowdark", set(units))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(audit_ok and not audit["citation_failures"], audit["citation_failures"])
        findings, tests = coverage(doc, inv, graph.edges, audit, links, lookup)
        scope_summary = _verify_book_scopes_reprints_and_shuriken(temp, graph.edges, shared, doc, tests)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        hashes = {path: digest((temp / path).read_bytes()) for path in sorted(release)}
        return hashes, stats, audit, links, publication, len(shared), scope_summary, importer_summary, findings, tests


def coverage(doc, inv, edges, audit, links, lookup):
    """Map all 40 Analyst findings + 2 Decision-tracked exclusions and all 39 mapped removal paths."""
    active = {aid(e): e for e in edges}
    selected_at_pid = set(audit["units"][TARGET_PID]["selected"])

    def find_aid(src, etype, tgt, aspect=None):
        hits = [
            k for k, e in active.items()
            if e["source_id"] == src and e["edge_type"] == etype and e["target_id"] == tgt
            and (aspect is None or e["aspect"] == aspect)
        ]
        require(len(hits) == 1, (src, etype, tgt, aspect, hits))
        return hits[0]

    reprint_by_prop = {}
    for rp in doc["coverage"]["reprint_paths"]:
        reprint_by_prop.setdefault(rp["property"], []).append(rp)

    mapping = {
        "a01": ("excluded", "nonmechanical", None, "Section heading for CS2 New Weapons Table"),
        "a02": ("represented", None, [find_aid("tbl_new_weapons", "CONSTRAINS", "cbt_attack_roll", "weapon range")], "Table header range constraint"),
        "a03": ("excluded", "numeric", None, "Weapon Cost column lists numeric coin prices"),
        "a04": ("excluded", "nonmechanical", None, "Markdown table separator row"),
        "a05": ("represented", None, [find_aid("weapon_blowgun", "CLASSIFIED_AS", "item_weapon")], "Integrated in INT-20261224-005"),
        "a06": ("represented", None, [find_aid("weapon_blowgun", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a07": ("represented", None, [find_aid("weapon_bolas", "CLASSIFIED_AS", "item_weapon")], "Integrated in INT-20261224-005"),
        "a08": ("represented", None, [find_aid("weapon_morningstar", "CLASSIFIED_AS", "item_weapon")], "Integrated in INT-20261224-005"),
        "a09": ("represented", None, [find_aid("weapon_morningstar", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a10": ("represented", None, [find_aid("weapon_morningstar", "GATES", "rule_versatile")], "Existing CS2 Versatile gate"),
        "a11": ("represented", None, [find_aid("weapon_pike", "CLASSIFIED_AS", "item_weapon")], "Integrated in INT-20261224-005"),
        "a12": ("represented", None, [find_aid("weapon_pike", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a13": ("represented", None, [find_aid("weapon_pike", "GATES", "rule_two_handed")], "Existing CS2 Two-handed gate"),
        "a14": ("represented", None, ["3ffe8c3ee17a3ddfe1e85916e42b1216aa905d6dccf9aaa3674832673d85720f"], "Integrated in INT-20261224-005: Pike 2 gear slots"),
        "a15": ("represented", None, [find_aid("weapon_razor_chain", "CLASSIFIED_AS", "item_weapon")], "Integrated in INT-20261224-005"),
        "a16": ("represented", None, [find_aid("weapon_razor_chain", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a17": ("represented", None, [find_aid("weapon_razor_chain", "GATES", "rule_finesse")], "Existing CS2 Finesse gate"),
        "a18": ("represented", None, [find_aid("weapon_razor_chain", "GATES", "rule_lash")], "Existing CS2 Lash gate"),
        "a19": ("represented", None, [find_aid("weapon_scimitar", "CLASSIFIED_AS", "item_weapon")], "Integrated in INT-20261224-005"),
        "a20": ("represented", None, [find_aid("weapon_scimitar", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a21": ("represented", None, [find_aid("weapon_scimitar", "GATES", "rule_finesse")], "Existing CS2 Finesse gate"),
        "a22": ("represented", None, [find_aid("weapon_shuriken", "CLASSIFIED_AS", "item_weapon")], "Integrated in INT-20261224-005"),
        "a23": ("represented", None, [find_aid("weapon_shuriken", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a24": ("represented", None, [find_aid("weapon_sling", "CLASSIFIED_AS", "item_weapon")], "Integrated in INT-20261224-005"),
        "a25": ("represented", None, [find_aid("weapon_sling", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a26": ("represented", None, [find_aid("weapon_whip", "CLASSIFIED_AS", "item_weapon")], "Integrated in INT-20261224-005"),
        "a27": ("represented", None, [find_aid("weapon_whip", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a28": ("represented", None, [find_aid("weapon_whip", "GATES", "rule_finesse")], "Existing CS2 Finesse gate"),
        "a29": ("represented", None, [find_aid("weapon_whip", "GATES", "rule_lash")], "Existing CS2 Lash gate"),
        "a30": ("represented", None, reprint_by_prop["rule_finesse"][0]["references"], "Reprinted Core Finesse via 2-step CS2->SD path (all 3 Finesse weapons tested in reprint_paths)"),
        "a31": ("represented", None, ["d9f27dac577ca3c811ca103389f7860fd071ea74b99413a4eb98857e34c0bbe4"], "Integrated in INT-20261224-005: Lash ranged weapon retention"),
        "a32": ("represented", None, reprint_by_prop["rule_two_handed"][0]["references"], "Reprinted Core Two-handed via 2-step CS2->SD path"),
        "a33": ("represented", None, reprint_by_prop["rule_versatile"][0]["references"], "Reprinted Core Versatile via 2-step CS2->SD path"),
        "a34": ("represented", None, ["458eb9e34fa5338ad93ae23677d840c5651e92dc0b79d6070817781864e7807f"], "Integrated in INT-20261224-005: Blowgun concealment when firing from hiding"),
        "a35": ("represented", None, [find_aid("weapon_bolas", "MODIFIES", "ex_movement")], "Existing CS2 Bolas speed reduction"),
        "a36": ("represented", None, ["4ba8475ab450a857f1396254cfbb565c3ecc0089d2f94ec41480d67404b4a0fe"], "Integrated in INT-20261224-005: Bolas voluntary escape check"),
        "a37": ("represented", None, ["28608f84096f159211981338ff19e5bb5d9dacd71cba0897dc481a2b39cf1d37"], "Integrated in INT-20261224-005: Strength alternate escape input"),
        "a38": ("represented", None, ["bd58b78db5cee9b0868e70799f38b38a406673dc7aa16458764e02c131f3d434"], "Integrated in INT-20261224-005: Dexterity alternate escape input"),
        "a39": ("proposed", None, [NEW_AID], "DEC-2026-0136 Q1 Option A: in-place identity replacement at CSV line 1789 adding living-creature condition to weapon_shuriken MODIFIES ex_movement (replaces prior DEC-2026-0135 deferral)"),
        "a40": ("represented", None, [CONTACT_AID], "Preserved unchanged from INT-20261224-005: Shuriken contact damage to living creatures"),
    }

    findings, tests = [], []
    fs = inv["units"][TARGET_PID]
    require(len(fs) == 40 and {f["id"] for f in fs} == set(mapping), "Analyst inventory drift")
    for f in fs:
        fid, effect = f["id"], f["effect"]
        disp, reason, refs, note = mapping[fid]
        entry = dict(
            finding_id=fid,
            source_ref=TARGET_PID,
            source_id=lookup[TARGET_PID]["source_id"],
            effect=effect,
            lines=f["lines"],
            disposition=disp,
            basis=f"{KEY} — {note}",
        )
        if reason is not None:
            entry["reason"] = reason
        if refs is not None:
            for r in refs:
                require(r in active, (fid, r))
            require(refs[0] in selected_at_pid, (fid, refs[0]))
            entry["references"] = refs
            if fid not in ("a30", "a32", "a33"):
                tests.append(dict(
                    analyst_finding=fid,
                    source_ref=TARGET_PID,
                    remove_assertion=refs[0],
                    selected_passage=links[refs[0]]["passage_id"],
                    references=refs,
                    impact=effect,
                ))
        findings.append(entry)

    # All 5 Decision-mandated 2-step reprint paths
    for idx, rp in enumerate(doc["coverage"]["reprint_paths"], 1):
        step1, step2 = rp["references"]
        require(step1 in selected_at_pid and step2 in active, rp)
        tests.append(dict(
            analyst_finding=f"reprint_{idx:02d}",
            source_ref=TARGET_PID,
            remove_assertion=step1,
            selected_passage=links[step1]["passage_id"],
            references=[step1, step2],
            remove=rp["remove"],
            affected=rp["affected"],
            property=rp["property"],
            impact=f"Reprinted Core {rp['property']} via {rp['remove']} -> {rp['affected']}",
        ))

    # Verify exact carry-forward of all 39 prior removal paths with OLD_AID -> NEW_AID substitution
    prior_res = json.loads((ROOT / doc["coverage"]["prior_resolution"]).read_bytes())
    prior_refs = sorted(
        [NEW_AID if ref == OLD_AID else ref for ref in d["references"]]
        for d in prior_res["decisions"]
        if d["disposition"] == "represented"
    )
    mapped_refs = sorted(t["references"] for t in tests)
    require(prior_refs == mapped_refs and len(tests) == 39, ("Prior 39 path carry-forward drift", len(prior_refs), len(mapped_refs)))

    # Decision-tracked out-of-scope exclusions (prior shuriken speed deferral is now resolved in a39)
    tracked_exclusions = [
        dict(
            finding_id="excl_deferred_weapon_modes_and_reach",
            source_ref=TARGET_PID,
            source_id=lookup[TARGET_PID]["source_id"],
            effect="Per-weapon M/R attack-mode dependencies and weapon-specific reach (e.g., Pike 2x C) across Core and supplements",
            lines=[3, 5, 6, 7, 8, 9, 10, 11, 12, 13],
            disposition="excluded",
            reason="out_of_scope",
            basis="DEC-2026-0136 deferred_follow_up: audit per-weapon M/R attack-mode dependencies and weapon-specific reach across Core and supplements in a separate rotation while preserving tbl_new_weapons CONSTRAINS cbt_attack_roll.",
        ),
        dict(
            finding_id="excl_deferred_other_followups",
            source_ref=TARGET_PID,
            source_id=lookup[TARGET_PID]["source_id"],
            effect="SD p. 137 Tavern Drinks gear claims, unclassified magic items & Basic Gear, SD p. 14 shared citations, SD p. 34 caltrops applicability (lines 351-352), and remaining dependency-screen candidates",
            lines=[1],
            disposition="excluded",
            reason="out_of_scope",
            basis="DEC-2026-0136 Q3 & Constitution 1.2: bounded to CS2 p. 17 line 27 shuriken speed condition replacement; no broader passage or corpus certification.",
        ),
    ]
    findings.extend(tracked_exclusions)
    require(len(findings) == 42 and len(tests) == 39, (len(findings), len(tests)))
    return findings, tests


def project():
    doc, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, baseline, registry, lookup)
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"])
    degrees = rebuild(graph, registry)
    (
        hashes, stats, audit, links, publication,
        ev_count, scope_summary, importer_summary, findings, tests,
    ) = stage(graph, registry, inv["units"], release, ops, doc, inv, lookup)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    csv_sha = digest(_rows_csv(ops["rows"]).encode())
    return dict(
        gup_id=GID,
        revision=1,
        supersedes=None,
        decision_input=dict(id=KEY, path=str(DEC), checksum=PIN),
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        before_after_id_map={OLD_AID: NEW_AID},
        preserve_contact_damage_id=CONTACT_AID,
        edge_csv_checksum=csv_sha,
        affected_endpoints=degrees,
        projected_assertions=1998,
        preserved_assertions=1997,
        replaced_assertions=1,
        retired_assertions=1,
        direct_additions=0,
        projected_nodes=764,
        projected_registry=1059,
        projected_evidence_records=ev_count,
        projected_files=hashes,
        projected_publication=publication,
        links=stats,
        book_scope_and_reprint_verification=scope_summary,
        staged_importer_counts=importer_summary,
        candidate_review=audit,
        analyst_evidence=doc["coverage"],
        mechanical_coverage=findings,
        expected_removal_tests=tests,
        deferred_follow_up=doc["deferred_follow_up"],
    )


def csv_fields(ops):
    index = ops["index"]
    u = ops["updates"][0]
    changes = [
        dict(
            canonical_row=u["canonical_row"],
            before=u["before"],
            after=u["after"],
            kind="identity_replacement",
            authority=KEY,
            touches_assertion_identity=True,
            assertion_id=OLD_AID,
            successor_assertion_id=NEW_AID,
            target_passage_id=u["target_passage_id"],
            projected_link_status=u["projected_link_status"],
            changes={k: {"from": c["canonical"], "to": c["patch"]} for k, c in u["changes"].items()},
        )
    ]
    return dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(_rows_csv(ops["rows"]).encode()),
        edge_csv_rows=1,
        operation_index=index,
        operation_index_checksum=digest(
            json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        before_after_id_map={OLD_AID: NEW_AID},
        preserve_contact_damage_id=CONTACT_AID,
        canonical_changes=changes,
        edge_changes=dict(
            updates=[dict(e, after=ops["rows"][e["csv_row"] - 1]) for e in index["updates"]],
            additions=[],
            removals=[],
            pending_additions=[],
        ),
        counts=dict(
            additions=0,
            updates=1,
            rows_removed=0,
            edge_field_updates=1,
            assertions_retired=1,
            assertions_replaced=1,
            canonical_row_net_change=0,
            decisions=1,
            nodes_added=0,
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
        book_scope_and_reprint_verification=projection["book_scope_and_reprint_verification"],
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
        authority=[KEY],
        provenance=prov,
        approval_ready=True,
        validation_report=str(REPORT),
        validation_report_checksum=digest(report),
        validation_summary=dict(errors=0, warnings=0),
        findings=[],
        unresolved_escalations=[],
        node_changes=dict(additions_proposed=[], relabels=[], replacements=[]),
        canonical_removals=[],
        mechanical_coverage=projection["mechanical_coverage"],
        mechanical_coverage_evidence=proj_ref,
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=(
                "Obtain a fresh isolated blind inventory for shadowdark:CS2:characters:new-weapons:new-weapons-table "
                "(prepared via local-rag/prepare_blind_source.py per AGY_BLIND_READER.md; never reuse prior seal), "
                "reconcile against Analyst inventory and DEC-2026-0136 exclusions, vote on old ref "
                "f4a1688c23505712c25a2a36685ccc38a0d83b9fdb287a5992065c121683f5f4 recording successor_ref "
                "d01c7d07ffdffe0bdda5d2b6829328610d6754b7d8c9df224db68c2ed6a19ac1, verify all 39 mapped paths across "
                "15 book selections plus living/nonliving shuriken applicability and exact 13 projected hashes, and "
                "publish Review (approval_ready: true) + Approved bundle."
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


def verify_bundle(files, projection, tests):
    require(len(files) == 4, "Expected 4 bundle components")
    expected_paths = {PROJECTION, CSV, REPORT, GUP}
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == expected_paths, "Component paths mismatch")
    gup_doc = yaml.safe_load(data[GUP])
    require(
        gup_doc["id"] == GID
        and gup_doc["lineage_id"] == f"MIG-{KEY}"
        and gup_doc["revision"] == 1
        and gup_doc["supersedes"] is None
        and gup_doc["constitution_version"] == "1.11"
        and gup_doc["authority"] == [KEY]
        and "operation_model" not in gup_doc
        and gup_doc["operation_index"]["updates"][0]["ref"] == OLD_AID
        and gup_doc["operation_index"]["updates"][0]["successor_ref"] == NEW_AID,
        "GUP shape/authority/ID drift",
    )
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    rows = list(csv.DictReader(io.StringIO(data[CSV].decode("utf-8"))))
    require(len(rows) == 1, "CSV row count mismatch")
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph = CanonicalGraph.load(paths)
    expected = projection["operations"]
    graph.edges = replay(graph.edges, expected, gup_doc["operation_index"], rows)
    with TemporaryDirectory() as tmp:
        sp = CanonicalPaths(Path(tmp), "shadowdark")
        graph.save(sp)
        require(digest(sp.edges.read_bytes()) == EXPECTED_EDGES_SHA == projection["projected_files"][EDGE], "Replay hash mismatch")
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
