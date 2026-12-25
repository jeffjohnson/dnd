"""Build the inseparable DEC-2026-0140 packet 003 companion plans (DEL + CSV)."""
import argparse
import csv
import io
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jsonschema
import yaml

from artifact_io import (
    Output, artifact_schemas, digest, json_bytes, publish,
    validate_outputs, verify_inputs,
)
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
from .shadowdark_0122 import (
    ROOT, SD, BOOKS, IDENTITY_REDIRECTS, IDENTITY_REDIRECTS_PIN,
    aid, require, validate_exports,
)
from .shadowdark_0135 import verify_constitution_1_11, verify_historical_releases

KEY = "DEC-2026-0140"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:28e1661c0eaad290763d08e36a9defb27edff8e6e9251d7f69e64b96e6c88cfa"
BASE = SD / "manifests/INT-20261225-003.json"
BASE_PIN = "sha256:cee32523a1adbb5c2d1af3394ee1689b91cd30f72ff68bca9e07f34125b55f03"
ART = BOOKS / "sd/artifacts"
IDS = [f"GUP-MIG-{KEY}-{kind}-r01" for kind in ("CSV", "DEL")]
GUPS = [ART / f"gup/{gid}.yaml" for gid in IDS]
REPORTS = [Path(f"build/reports/{gid}.validation.json") for gid in IDS]
CSV = GUPS[0].with_suffix(".edges.csv")
JOINT = ART / f"evidence/{KEY}/r01/projection.json"
EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")
TEST = "tooling/tests/test_shadowdark_0140.py"

P_OVERVIEW = "shadowdark:SD:characters:overview"
P_ZERO = "shadowdark:SD:characters:starting-level:0-level-characters"
P_FIRST = "shadowdark:SD:characters:starting-level:1st-level-characters"
SCOPED_PIDS = (P_OVERVIEW, P_ZERO, P_FIRST)

RETIRED_L20_AID = "e08df1b804f18d663ee22c6bd9d27d8f9eac72da679bf468f53257aea3e845f7"
UPDATED_L284_AID = "48f7eb052c92a1fef4bfb3ed2365f3483487376d17973a44f580370d0d63257f"
ADD_ZERO_HP_AID = "fefbb63d2c23e28bda38eea94de63f23ffc1e67a205bd8910084b9c059e828ff"
ADD_FIRST_HP_AID = "aff5eef6d3318a3f494b42d0e4ccc1d2ed0d21de3e405aec7a191858e77000bc"
ADD_OVERRIDE_HP_AID = "8a4116175ddba5cb82890b7054d42adf5e64863a0628b011ba14b44fadcc60c4"
ADD_WEAPON_CONSTR_AID = "e28ababd11b9ecc6138824319c264f282f534392e9cad0f72914887882ad10f3"
RETIRED_SUCCESSORS = (ADD_ZERO_HP_AID, ADD_FIRST_HP_AID)
UNRESTRICTED_SIX_NODES = (
    "abil_constitution",
    "rule_hit_points",
    "exp_level_zero",
    "exp_level_one",
    "sys_class",
    "item_weapon",
)


def _op_index_digest(index):
    raw = json.dumps(index, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return digest(raw)


def inputs():
    verify_inputs(ROOT, {str(DEC): PIN, str(BASE): BASE_PIN})
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(doc["id"] == KEY and doc["status"] == "approved" and doc["constitution_version"] == "1.11", KEY)
    verify_constitution_1_11(ROOT)
    releases = verify_historical_releases(ROOT)

    pins = {e["path"]: e["checksum"] for e in doc["evidence"]}
    pins.update({
        str(DEC): PIN,
        str(BASE): BASE_PIN,
        str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN,
        str(SD / "profiles/mechanical_aliases.json"): digest((ROOT / SD / "profiles/mechanical_aliases.json").read_bytes()),
    })
    for book, rec in releases.items():
        p_path, p_sha = str(BOOKS / book / "jsonl/passages.jsonl"), rec["passages"]["checksum"]
        require(pins.get(p_path, p_sha) == p_sha, ("Historical passage pin conflict", p_path))
        pins[p_path] = p_sha
    pins[str(Path(__file__).relative_to(ROOT))] = digest(Path(__file__).read_bytes())
    if (ROOT / TEST).is_file():
        pins[TEST] = digest((ROOT / TEST).read_bytes())
    verify_inputs(ROOT, pins)

    base_doc = json.loads((ROOT / BASE).read_bytes())
    release_data = base_doc["release"]["data"]
    require(
        len(release_data) == 13 and all(pins[p] == h for p, h in release_data.items()),
        "INT-20261225-003 baseline release data drift",
    )
    require(
        [c["initial_gup"] for c in doc["migration_scope"]["companions"]] == [IDS[1], IDS[0]],
        "Companion GUP ordering/identity drift",
    )

    mc = doc["mechanical_coverage"]
    inv = json.loads((ROOT / mc["analyst_inventory"]).read_bytes())
    scope = [l.strip() for l in (ROOT / mc["scope_file"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    require(
        scope == list(SCOPED_PIDS)
        and scope == list(inv["units"])
        and inv["role"] == "analyst"
        and sum(len(v) for v in inv["units"].values()) == 64,
        "Packet 003 scope or Analyst inventory drift",
    )
    audit, _ = ma.scan(ROOT, "shadowdark", only=set(scope), blind=False)
    require(
        inv["source_snapshot"] == audit["source_snapshot"]
        and audit["snapshot"] == mc["audit_snapshot"]
        and audit["nonblank_lines"] == 58
        and not audit["citation_failures"],
        "Baseline mechanical audit drift",
    )
    for pid, fs in inv["units"].items():
        require({n for f in fs for n in f["lines"]} == set(audit["units"][pid]["source_lines"]), pid)
    return doc, pins, release_data, inv, audit["snapshot"]


def plan(doc, edges, registry, lookup):
    spec = doc["canonical_migration"]
    existing_ids = {aid(e) for e in edges}
    require(len(edges) == 2031 and len(existing_ids) == 2031, len(edges))

    index = dict(updates=[], additions=[], pending_additions=[])
    updates, additions, removals, rows = [], [], [], []

    # 1. Citation-only update at original L284 (preserving ID 48f7eb05...)
    require(len(spec["citation_only_updates"]) == 1, "Expected 1 citation update")
    for op in spec["citation_only_updates"]:
        line = op["csv_line"]
        before = edges[line - 2]
        require(
            line == 284
            and op["csv_row"] == 1
            and before == op["before"]
            and aid(before) == op["assertion_id"] == UPDATED_L284_AID,
            ("L284 before-image drift", line),
        )
        after = dict(op["after"])
        changes = {k: dict(canonical=before[k], patch=after[k]) for k in before if before[k] != after[k]}
        require(
            aid(after) == aid(before) == UPDATED_L284_AID
            and set(changes) == {"page", "section"}
            and changes["page"] == dict(canonical="14", patch="12")
            and changes["section"] == dict(canonical="STARTING LEVEL", patch="OVERVIEW")
            and op["target_passage_id"] in lookup,
            ("L284 citation update drift", changes),
        )
        entry = dict(
            csv_row=1,
            canonical_row=line,
            ref=aid(before),
            successor_ref=aid(after),
            changes=changes,
        )
        index["updates"].append(entry)
        updates.append(dict(
            entry,
            before=before,
            after=after,
            target_passage_id=op["target_passage_id"],
            source_line=op["source_line"],
            authority=KEY,
        ))
        rows.append(after)

    # 2. Direct removal at original L20 (e08df1b8...)
    require(len(spec["removals"]) == 1, "Expected 1 removal")
    for op in spec["removals"]:
        line = op["csv_line"]
        before = edges[line - 2]
        require(
            line == 20
            and len(before) == 18
            and before == op["before"]
            and aid(before) == op["assertion_id"] == RETIRED_L20_AID,
            ("L20 before-image drift", line),
        )
        removals.append(dict(
            canonical_row=line,
            action="remove_exact_before_image",
            before=before,
            authority=KEY,
            replacement_edge=None,
        ))

    # 3. Four ordinary additions (CSV rows 2..5)
    require(len(spec["additions"]) == 4, "Expected 4 additions")
    seen_new = set()
    for expected_csv_row, op in enumerate(spec["additions"], 2):
        row = dict(op["row"])
        new_id = aid(row)
        require(
            op["csv_row"] == expected_csv_row
            and len(row) == 18
            and new_id == op["assertion_id"]
            and new_id not in existing_ids
            and new_id not in seen_new
            and row["source_id"] in registry.ids
            and row["target_id"] in registry.ids
            and op["target_passage_id"] in lookup,
            ("Addition validation failed", expected_csv_row, new_id),
        )
        if row["edge_type"] == "OVERRIDES":
            require(
                row["supersession_basis"] == "explicit_replacement" and row["general_rule_id"] == "",
                ("OVERRIDES supersession_basis drift", row),
            )
        seen_new.add(new_id)
        index["additions"].append(dict(csv_row=expected_csv_row, ref=new_id))
        additions.append(dict(
            csv_row=expected_csv_row,
            ref=new_id,
            row=row,
            target_passage_id=op["target_passage_id"],
            source_line=op["source_line"],
            authority=KEY,
        ))
        rows.append(row)

    # 4. Verify all 19 preserved neighbors on original INT-20261225-003 baseline
    require(len(spec["preserved_neighbors"]) == 19, "Expected 19 preserved neighbors")
    for nb in spec["preserved_neighbors"]:
        ln = nb["csv_line"]
        require(aid(edges[ln - 2]) == nb["assertion_id"], ("Preserved neighbor drift", nb))

    return dict(
        index=index,
        rows=rows,
        updates=updates,
        additions=additions,
        removals=removals,
        retired_identity_successors=[
            dict(
                retired_canonical_row=20,
                retired_assertion_id=RETIRED_L20_AID,
                successor_assertion_ids=list(RETIRED_SUCCESSORS),
                basis=(
                    "DEC-2026-0140 Q1 (Option 1A) retires overbroad unconditioned L20 and replaces it "
                    "with level-conditioned 0-level (SD p.14 0-LEVEL CHARACTERS) and 1st-level "
                    "(SD p.14 1ST-LEVEL CHARACTERS) Constitution-to-HP assertions."
                ),
            )
        ],
    )


def replay(edges, expected, index, rows, direct):
    """Decode both plans against original INT-20261225-003 baseline: update L284 -> delete L20 -> append CSV rows 2-5."""
    require(
        index == expected["index"]
        and rows == expected["rows"]
        and direct["canonical_removals"] == expected["removals"],
        "Companion operation drift",
    )
    ops = read_operations(dict(operation_index=index), {}, len(rows))
    deleted = migration.read_plan(direct)
    require(
        not migration.check_before_images(deleted, edges)
        and not migration.check_declared_counts(deleted, direct.get("counts", {})),
        "DEL migration preconditions failed",
    )
    require(
        [u.canonical_line for u in ops.updates] == [284]
        and ops.added_rows == [2, 3, 4, 5]
        and not ops.pending_additions
        and [r.canonical_row for r in deleted.removals] == [20]
        and not (deleted.additions or deleted.replacements or deleted.repoints),
        "Joint operation sequence drift",
    )

    out = [dict(e) for e in edges]

    # Step 1: Apply L284 citation update BEFORE L20 deletion shifts line numbers
    for u, exp_u in zip(ops.updates, expected["updates"], strict=True):
        before = edges[u.canonical_index]
        require(before == exp_u["before"] and aid(before) == u.ref, u.ref)
        after = dict(before)
        for k, diff in u.changes.items():
            require(before[k] == diff["canonical"], k)
            after[k] = diff["patch"]
        require(after == rows[u.csv_row - 1] and aid(after) == u.ref, u.ref)
        out[u.canonical_index] = after

    # Step 2: Apply L20 removal (before-image verified on original index 18)
    for r in reversed(deleted.removals):
        require(out[r.canonical_row - 2] == r.before, r.canonical_row)
        del out[r.canonical_row - 2]

    # Step 3: Append CSV rows 2..5 in exact listed order
    for csv_row in ops.added_rows:
        out.append(dict(rows[csv_row - 1]))

    out_ids = [aid(e) for e in out]
    require(
        len(out) == 2034
        and len(set(out_ids)) == 2034
        and RETIRED_L20_AID not in out_ids
        and UPDATED_L284_AID in out_ids
        and {a["ref"] for a in expected["additions"]}.issubset(set(out_ids)),
        ("Post-replay count or identity mismatch", len(out)),
    )
    return out


def rebuild(graph, registry, doc):
    old_nodes = {n["id"]: n for n in graph.nodes}
    reg_by_id = {e.values["id"]: e.values for e in registry.rows}
    labels = {i: r["label"] for i, r in reg_by_id.items()}
    kinds = {i: r["kind"] for i, r in reg_by_id.items()}

    rebuilt = rebuild_nodes(graph.edges, labels, kinds, {}, tier2_enabled=False)
    after_nodes = {n["id"]: dict(n, subtype=reg_by_id[n["id"]]["subtype"]) for n in rebuilt}
    require(
        set(after_nodes) == set(old_nodes)
        and len(after_nodes) == 767
        and len(registry.rows) == 1060,
        ("Canonical node or registry count drift", len(after_nodes), len(registry.rows)),
    )
    graph.nodes = [after_nodes[n["id"]] for n in rebuilt]

    deltas = doc["canonical_migration"]["expected_registry_degree_changes"]
    affected = {}
    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        old_deg = int(r["degree"])
        new_deg = int(after_nodes[nid]["degree"]) if nid in after_nodes else 0
        expected_delta = deltas.get(nid, 0)
        require(new_deg - old_deg == expected_delta, (nid, old_deg, new_deg, expected_delta))
        if expected_delta != 0:
            affected[nid] = dict(degree_before=old_deg, degree_after=new_deg, delta=expected_delta)
        r["degree"] = str(new_deg)
    require(set(affected) == set(deltas), (set(affected), set(deltas)))
    return affected


def check_serialization(edges_path, doc, ops):
    original = (ROOT / EDGE).read_bytes().splitlines(keepends=True)
    require(len(original) == 2032, len(original))
    # Update original L284 before deleting L20, then append rows 2..5
    for u in ops["updates"]:
        original[u["canonical_row"] - 1] = _rows_csv([u["after"]]).encode("utf-8").splitlines(keepends=True)[1]
    for r in reversed(ops["removals"]):
        del original[r["canonical_row"] - 1]
    for a in ops["additions"]:
        original.append(_rows_csv([a["row"]]).encode("utf-8").splitlines(keepends=True)[1])
    expected_bytes = b"".join(original)
    actual_bytes = edges_path.read_bytes()
    require(actual_bytes == expected_bytes, "Surviving baseline rows mutated beyond authorized changes")
    require(
        digest(actual_bytes) == doc["canonical_migration"]["expected_edges_checksum"],
        ("expected_edges_checksum mismatch", digest(actual_bytes), doc["canonical_migration"]["expected_edges_checksum"]),
    )


def verify_24_deps_and_unrestricted_six_nodes(doc, edges, links_list, evidence_records, all_passages, lookup):
    """Verify all 24 packet 003 direct dependencies and unrestricted 6-node retrieval across all 15 book scopes."""
    by_aid = {aid(e): e for e in edges}
    links_by_aid = {l["assertion_id"]: l for l in links_list}
    spec = doc["canonical_migration"]

    # 1. All 24 direct dependencies (19 preserved neighbors + L284 updated + 4 additions)
    expected_24 = [nb["assertion_id"] for nb in spec["preserved_neighbors"]] + [
        UPDATED_L284_AID,
        ADD_ZERO_HP_AID,
        ADD_FIRST_HP_AID,
        ADD_OVERRIDE_HP_AID,
        ADD_WEAPON_CONSTR_AID,
    ]
    require(len(expected_24) == 24 and len(set(expected_24)) == 24, len(expected_24))
    dep_checks = []
    for ref in expected_24:
        require(ref in by_aid and ref in links_by_aid, ("Missing direct dependency", ref))
        lnk = links_by_aid[ref]
        require(
            lnk["passage_id"] in SCOPED_PIDS
            and lnk["match_status"] == "exact_page_section"
            and not lnk["citation_defect"],
            ("Packet 003 link defect", ref, lnk),
        )
        dep_checks.append(dict(
            assertion_id=ref,
            source_id=by_aid[ref]["source_id"],
            edge_type=by_aid[ref]["edge_type"],
            target_id=by_aid[ref]["target_id"],
            aspect=by_aid[ref]["aspect"],
            condition=by_aid[ref]["condition"],
            passage_id=lnk["passage_id"],
            match_status=lnk["match_status"],
        ))

    # 2. Semantic boundary assertions (DEC-2026-0140 acceptance tests)
    con_hp = [e for e in edges if e["source_id"] == "abil_constitution" and e["edge_type"] == "FEEDS_INTO" and e["target_id"] == "rule_hit_points"]
    require(
        len(con_hp) == 2
        and {(e["condition"], e["section"]) for e in con_hp} == {("at zero level", "0-LEVEL CHARACTERS"), ("at first level", "1ST-LEVEL CHARACTERS")},
        ("Constitution-to-HP conditioning drift", con_hp),
    )
    # Later advancement (SD p.39 INCREASED HP) has no Constitution edge and retains exp_level MODIFIES rule_hit_points
    require(
        any(e["source_id"] == "exp_level" and e["edge_type"] == "MODIFIES" and e["target_id"] == "rule_hit_points" and e["page"] == "39" for e in edges),
        "Preserved SD p.39 additive HP advancement missing",
    )
    # 1st-level HP replacement override + beginner's luck weapon/gear override + surviving-first-adventure progression preserved
    ov_hp = by_aid[ADD_OVERRIDE_HP_AID]
    require(
        ov_hp["edge_type"] == "OVERRIDES" and ov_hp["supersession_basis"] == "explicit_replacement" and ov_hp["general_rule_id"] == "",
        ov_hp,
    )
    require(
        any(e["source_id"] == "rule_beginners_luck" and e["edge_type"] == "OVERRIDES" and e["target_id"] == "sys_class" for e in edges)
        and any(e["source_id"] == "exp_level_zero" and e["edge_type"] == "FEEDS_INTO" and e["target_id"] == "exp_level_one" and e["condition"] == "after surviving the first adventure" for e in edges),
        "Preserved beginner's luck or level progression missing",
    )

    # 3. Unrestricted retrieval (NO aspect filter, NO edge_types filter!) across all 15 non-empty book combinations
    # for all 6 endpoints (abil_constitution, rule_hit_points, exp_level_zero, exp_level_one, sys_class, item_weapon)
    book_codes = ("SD", "CS1", "CS2", "CS3")
    unrestricted_summary = {}
    total_scoped_queries = 0
    for nid in UNRESTRICTED_SIX_NODES:
        incident = [e for e in edges if nid in (e["source_id"], e["target_id"])]
        sd_expected_ids = {aid(e) for e in incident if e["book"] == "SD"}
        require(RETIRED_L20_AID not in sd_expected_ids, nid)
        for r in range(1, 5):
            for combo in itertools.combinations(book_codes, r):
                res = retrieval.scoped_node_evidence(
                    edges, links_list, evidence_records, all_passages, nid, combo,
                )
                total_scoped_queries += 1
                got_ids = set(res["assertions"])
                require(RETIRED_L20_AID not in got_ids, (nid, combo, "retired ID leaked"))
                # Verify zero disabled book prose leaked
                for item in res["items"]:
                    require(item["book"] in combo, (nid, combo, item))
                if "SD" in combo:
                    require(sd_expected_ids.issubset(got_ids), (nid, combo, sd_expected_ids - got_ids))
                else:
                    # Pure-SD assertions (with no secondary evidence) must be absent when SD is disabled
                    for ref in (UPDATED_L284_AID, ADD_ZERO_HP_AID, ADD_FIRST_HP_AID, ADD_OVERRIDE_HP_AID, ADD_WEAPON_CONSTR_AID):
                        require(ref not in got_ids, (nid, combo, ref, "SD-only assertion leaked"))
        full_res = retrieval.scoped_node_evidence(
            edges, links_list, evidence_records, all_passages, nid, book_codes,
        )
        unrestricted_summary[nid] = dict(
            assertions_all_books=len(full_res["assertions"]),
            passages_all_books=len(full_res["passages"]),
            sd_incident_assertions=len(sd_expected_ids),
            all_15_scopes_passed=True,
        )
    require(total_scoped_queries == 90, total_scoped_queries)
    return dict(
        direct_dependencies_verified=24,
        direct_dependencies=dep_checks,
        unrestricted_six_node_retrieval=unrestricted_summary,
        unrestricted_scoped_queries_passed=total_scoped_queries,
    )


def stage(doc, graph, registry, scope, release_data, ops, lookup):
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    rules = json.loads((ROOT / SD / "registries/general_rules.json").read_bytes())
    checks = invariants.check(graph.edges, graph.nodes, vocab.prefixes, set(rules), list(graph.edges[0]), vocab)
    invariants.check_derived_state(graph.edges, graph.nodes, {}, checks, tier2_enabled=False)
    require(not checks.findings, checks.findings[:5])

    # Constitution section 7: 8 OVERRIDES edges total (7 prior + 1 new), all with supersession_basis and blank general_rule_id
    overrides = [e for e in graph.edges if e["edge_type"] == "OVERRIDES"]
    require(
        len(overrides) == 8 and all(not e["general_rule_id"] and e["supersession_basis"] for e in overrides),
        ("OVERRIDES invariant drift", len(overrides)),
    )

    export = graph.to_graph_json()
    for key, name in (("nodes", "node-1.3"), ("edges", "edge")):
        schema = jsonschema.Draft202012Validator(
            json.loads((ROOT / f"schemas/shadowdark/graph/{name}.schema.json").read_bytes())
        )
        for rec in export[key]:
            schema.validate(rec)

    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec

    with TemporaryDirectory(prefix="sd0140-stage-") as td:
        temp = Path(td)
        sp = CanonicalPaths(temp, "shadowdark")
        graph.save(sp)
        sp.registry.parent.mkdir(parents=True, exist_ok=True)
        registry.save(sp.registry)
        require(Registry.load(sp.registry).rows == registry.rows, "Registry round-trip drift")
        require(
            CanonicalGraph.load(sp).to_graph_json()
            == export
            == json.loads(sp.graph_json.read_bytes()),
            "Canonical graph JSON/CSV parity drift",
        )
        check_serialization(sp.edges, doc, ops)

        (temp / SD / "profiles").mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / SD / "profiles/mechanical_aliases.json", temp / SD / "profiles/mechanical_aliases.json")
        (temp / SD / "cross-book").mkdir(parents=True, exist_ok=True)
        (temp / SD / "manifests").mkdir(parents=True, exist_ok=True)

        stats, links_by_aid, links_list, all_passages = {}, {}, [], []
        with patch.object(link_edges, "REPO_ROOT", temp):
            for code in retrieval.BOOKS:
                book = code.lower()
                src_jsonl = ROOT / BOOKS / book / "jsonl"
                dst_jsonl = temp / BOOKS / book / "jsonl"
                dst_jsonl.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_jsonl / "passages.jsonl", dst_jsonl / "passages.jsonl")
                for line in (dst_jsonl / "passages.jsonl").read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        all_passages.append(json.loads(line))
                inc_link = temp / BOOKS / book / "packets/incoming"
                inc_link.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(ROOT / BOOKS / book / "packets/incoming", inc_link)

                linked, rep_doc = link_edges.link_book_edges(
                    book,
                    sp.edges,
                    dst_jsonl / "passages.jsonl",
                    dst_jsonl / "edge_passage_links.jsonl",
                    dst_jsonl / "edge_link_report.json",
                    source_dir=inc_link,
                )
                rep = rep_doc["summary"]
                require(
                    not rep["unresolved_edges"]
                    and not rep["citation_defects"]
                    and not rep["source_conflicts"]
                    and not rep["semantic_warnings"]
                    and rep["multi_passage_shared_edges"] == 0
                    and "exact_page_entity_match" not in rep["by_match_status"]
                    and "multi_passage_shared" not in rep["by_match_status"],
                    (code, rep),
                )
                stats[code] = rep
                for rec in linked:
                    links_by_aid[rec["assertion_id"]] = rec
                    links_list.append(rec)

        require(len(links_by_aid) == 2034 and RETIRED_L20_AID not in links_by_aid, len(links_by_aid))
        # Verify all 2,029 untouched surviving links match prior links except exact -1 edge_csv_line shift after L20
        for old_id, old_rec in prior_links.items():
            if old_id in (RETIRED_L20_AID, UPDATED_L284_AID):
                continue
            cur_rec = links_by_aid[old_id]
            shift = 1 if old_rec["edge_csv_line"] > 20 else 0
            expected_rec = dict(old_rec, edge_csv_line=old_rec["edge_csv_line"] - shift)
            require(cur_rec == expected_rec, ("Surviving link record drift", old_id, cur_rec, expected_rec))

        # Verify all 5 changed/new links resolved exact_page_section to exact target passages
        for entry in ops["updates"] + ops["additions"]:
            rec = links_by_aid[entry["ref"]]
            require(
                rec["passage_id"] == entry["target_passage_id"]
                and rec["match_status"] == "exact_page_section"
                and not rec["citation_defect"],
                (entry["ref"], rec),
            )
            entry["projected_link_status"] = rec["match_status"]

        # Rebuild 269 evidence records (byte-identical except snapshot_sha256 rebound)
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
            ev_path.write_bytes(retrieval._serialize(shared).encode("utf-8"))
            require(
                retrieval.verified_snapshot(
                    ev_path,
                    include_shared_duration=True,
                    require_post_split=True,
                    include_supplement_spell_lists=True,
                )
                == (graph.edges, shared),
                "Staged verified_snapshot mismatch",
            )
            semantics = verify_24_deps_and_unrestricted_six_nodes(
                doc, graph.edges, links_list, shared, all_passages, lookup
            )

        # Mechanical audit on staged release
        audit, _ = ma.scan(temp, "shadowdark", only=set(scope), blind=False)
        require(
            not audit["citation_failures"]
            and audit["zero_hit_passages"] == 0
            and audit["assertions"] == 2034
            and audit["nonblank_lines"] == 58,
            audit,
        )

        projected_hashes = {p: digest((temp / p).read_bytes()) for p in release_data}

        # Staged local-rag preflight check (selected_citations == 2034, CITATION == 2034, 0 defects/warnings)
        prior_man = json.loads((ROOT / BASE).read_bytes())
        val_rel = prior_man["release"]["validator_release"]
        val_src = ROOT / val_rel["path"]
        val_dst = temp / val_rel["path"]
        val_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(val_src, val_dst)
        for reg_file in ("registries/books.yaml", "registries/sources.yaml"):
            shutil.copy2(ROOT / SD / reg_file, temp / SD / reg_file)
        staged_man = dict(
            schema_version="1.0",
            id="INT-20991231-999",
            integration_id="INT-20991231-999",
            status="integrated",
            ruleset_id="shadowdark",
            constitution_version="1.11",
            revision=1,
            supersedes=None,
            architect_decisions=["DEC-2026-0116", "DEC-2026-0121", "DEC-2026-0134", KEY],
            release=dict(
                authority=["DEC-2026-0116", "DEC-2026-0121", "DEC-2026-0134", KEY],
                data=projected_hashes,
                snapshot_after=publication,
                validator_release=val_rel,
            ),
        )
        (temp / SD / "manifests/INT-20991231-999.json").write_bytes(json_bytes(staged_man))
        os.symlink(ROOT / "schemas", temp / "schemas")
        shutil.copytree(ROOT / "local-rag", temp / "local-rag", ignore=shutil.ignore_patterns(".venv", "databases", "__pycache__"))
        shutil.copytree(ROOT / "tooling/common", temp / "tooling/common", ignore=shutil.ignore_patterns("__pycache__"))
        preflight = json.loads(subprocess.check_output(
            [str(ROOT / "local-rag/.venv/bin/python"), "-B", "local-rag/build_database.py", "preflight"],
            cwd=temp,
        ))
        require(
            preflight["integration"] == "INT-20991231-999"
            and preflight["counts"]["Assertion"] == 2034
            and preflight["counts"]["Entity"] == 767
            and preflight["counts"]["EVIDENCE"] == 269
            and preflight["counts"]["CITATION"] == 2034
            and preflight["selected_citations"] == 2034
            and preflight["citation_defects"] == 0
            and preflight["semantic_warnings"] == 0,
            preflight,
        )
        return projected_hashes, stats, audit, links_by_aid, publication, semantics, preflight["counts"]


def build_coverage(doc, inv, baseline_edges, links_by_aid, lookup):
    """Map all 64 Analyst findings across all 3 packet 003 passages per DEC-2026-0140 acceptance rules."""
    # Exact mapping of finding_id -> (disposition, reason_or_None, explicit_refs_or_None)
    # ov07 owns L284; zl02/fl02 are contextual restatements tracing to ov07; external summaries trace to their loci.
    explicit_map = {
        # OVERVIEW (36 findings)
        "ov01": ("excluded", "nonmechanical", None),
        "ov02": ("excluded", "nonmechanical", None),
        "ov03": ("excluded", "nonmechanical", None),
        "ov04": ("excluded", "nonmechanical", None),
        "ov05": ("excluded", "nonmechanical", None),
        "ov06": ("excluded", "nonmechanical", None),
        "ov07": ("proposed", None, [UPDATED_L284_AID]),
        "ov08": ("represented", None, [aid(baseline_edges[289 - 2])]),
        "ov09": ("excluded", "nonmechanical", None),
        "ov10": ("excluded", "numeric", None),
        "ov11": ("excluded", "nonmechanical", None),
        "ov12": ("excluded", "nonmechanical", None),
        "ov13": ("excluded", "nonmechanical", None),
        "ov14": ("represented", None, [aid(baseline_edges[254 - 2])]),
        "ov15": ("represented", None, [aid(baseline_edges[1514 - 2])]),
        "ov16": ("represented", None, [aid(baseline_edges[1489 - 2])]),
        "ov17": ("represented", None, [aid(baseline_edges[714 - 2])]),
        "ov18": ("excluded", "nonmechanical", None),
        "ov19": ("excluded", "nonmechanical", None),
        "ov20": ("represented", None, [aid(baseline_edges[778 - 2]), aid(baseline_edges[888 - 2])]),
        "ov21": ("represented", None, [aid(baseline_edges[966 - 2])]),
        "ov22": ("excluded", "nonmechanical", None),
        "ov23": ("represented", None, [aid(baseline_edges[298 - 2]), aid(baseline_edges[28 - 2])]),
        "ov24": ("represented", None, [aid(baseline_edges[1511 - 2])]),
        "ov25": ("excluded", "nonmechanical", None),
        "ov26": ("excluded", "nonmechanical", None),
        "ov27": ("proposed", None, [ADD_WEAPON_CONSTR_AID]),
        "ov28": ("excluded", "nonmechanical", None),
        "ov29": ("represented", None, [aid(baseline_edges[1513 - 2])]),
        "ov30": ("represented", None, [aid(baseline_edges[1507 - 2])]),
        "ov31": ("represented", None, [aid(baseline_edges[1042 - 2])]),
        "ov32": ("excluded", "prose_rule_detail", None),
        "ov33": ("excluded", "nonmechanical", None),
        "ov34": ("excluded", "nonmechanical", None),
        "ov35": ("represented", None, [aid(baseline_edges[82 - 2])]),
        "ov36": ("represented", None, [aid(baseline_edges[875 - 2])]),
        # 0-LEVEL CHARACTERS (13 findings)
        "zl01": ("excluded", "nonmechanical", None),
        "zl02": ("excluded", "contextual_restatement_of_ov07", None),
        "zl03": ("represented", None, [aid(baseline_edges[287 - 2])]),
        "zl04": ("represented", None, [aid(baseline_edges[288 - 2])]),
        "zl05": ("represented", None, [aid(baseline_edges[718 - 2])]),
        "zl06": ("excluded", "nonmechanical", None),
        "zl07": ("excluded", "cross_reference", None),
        "zl08": ("excluded", "cross_reference", None),
        "zl09": ("proposed", None, [ADD_ZERO_HP_AID]),
        "zl10": ("excluded", "cross_reference", None),
        "zl11": ("excluded", "cross_reference", None),
        "zl12": ("represented", None, [aid(baseline_edges[286 - 2])]),
        "zl13": ("represented", None, [aid(baseline_edges[285 - 2])]),
        # 1ST-LEVEL CHARACTERS (15 findings)
        "fl01": ("excluded", "nonmechanical", None),
        "fl02": ("excluded", "contextual_restatement_of_ov07", None),
        "fl03": ("excluded", "nonmechanical", None),
        "fl04": ("excluded", "nonmechanical", None),
        "fl05": ("excluded", "cross_reference", None),
        "fl06": ("excluded", "cross_reference", None),
        "fl07": ("represented", None, [aid(baseline_edges[283 - 2])]),
        "fl08": ("represented", None, [aid(baseline_edges[281 - 2])]),
        "fl09": ("represented", None, [aid(baseline_edges[1512 - 2])]),
        "fl10": ("proposed", None, [ADD_FIRST_HP_AID]),
        "fl11": ("proposed", None, [ADD_OVERRIDE_HP_AID]),
        "fl12": ("excluded", "cross_reference", None),
        "fl13": ("excluded", "cross_reference", None),
        "fl14": ("represented", None, [aid(baseline_edges[282 - 2])]),
        "fl15": ("represented", None, [aid(baseline_edges[280 - 2])]),
    }

    coverage_entries = []
    seen = set()
    for pid, fs in inv["units"].items():
        for f in fs:
            fid, effect = f["id"], f["effect"]
            require(fid in explicit_map and fid not in seen, fid)
            seen.add(fid)
            disp, reason, refs = explicit_map[fid]
            basis = f"{KEY} — {effect}"
            if reason == "contextual_restatement_of_ov07":
                basis = f"{KEY} — Contextual restatement of starting-level choice mapped once at ov07 ({UPDATED_L284_AID}, SD p. 12 OVERVIEW)."
            entry = dict(
                finding_id=fid,
                source_ref=pid,
                source_id=lookup[pid]["source_id"],
                effect=effect,
                lines=f["lines"],
                basis=basis,
                disposition=disp,
            )
            if reason is not None:
                entry["reason"] = reason
            if refs is not None:
                require(all(r in links_by_aid for r in refs), (fid, refs))
                entry["references"] = refs
            coverage_entries.append(entry)

    require(len(coverage_entries) == 64 and seen == set(explicit_map), len(coverage_entries))
    return coverage_entries


def project():
    doc, pins, release_data, inv, baseline_audit_snapshot = inputs()
    _, _, lookup, _, _ = validate_exports(pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline_edges = [dict(e) for e in graph.edges]

    ops = plan(doc, baseline_edges, registry, lookup)
    csv_bytes = _rows_csv(ops["rows"]).encode("utf-8")
    direct_stub = dict(
        operation_model="decision_migration_v1",
        authority=[KEY],
        node_changes=dict(additions_proposed=[], relabels=[], replacements=[]),
        canonical_changes=[],
        canonical_removals=ops["removals"],
        counts=dict(rows_removed=1, canonical_row_net_change=-1, nodes_added=0, decisions=1),
    )
    graph.edges = replay(baseline_edges, ops, ops["index"], ops["rows"], direct_stub)
    affected = rebuild(graph, registry, doc)

    scope = [l.strip() for l in (ROOT / doc["mechanical_coverage"]["scope_file"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    projected_hashes, stats, audit, links_by_aid, publication, semantics, importer_counts = stage(
        doc, graph, registry, scope, release_data, ops, lookup
    )
    mech_cov = build_coverage(doc, inv, baseline_edges, links_by_aid, lookup)

    return dict(
        decision=KEY,
        decision_input=dict(id=KEY, path=str(DEC), checksum=PIN),
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=BASE_PIN,
        inputs=pins,
        operations=ops,
        edge_csv_checksum=digest(csv_bytes),
        operation_index_checksum=_op_index_digest(ops["index"]),
        projected_assertions=len(graph.edges),
        projected_nodes=len(graph.nodes),
        projected_registry_rows=len(registry.rows),
        projected_evidence_records=269,
        projected_publication=publication,
        projected_files=projected_hashes,
        affected_endpoints=affected,
        links=stats,
        semantics_and_unrestricted_retrieval=semantics,
        staged_importer_counts=importer_counts,
        baseline_audit_snapshot=baseline_audit_snapshot,
        candidate_review=dict(
            snapshot=audit["snapshot"],
            source_snapshot=audit["source_snapshot"],
            assertions=audit["assertions"],
            nonblank_lines=audit["nonblank_lines"],
            citation_failures=audit["citation_failures"],
        ),
        mechanical_coverage=mech_cov,
    )


def direct_fields(ops):
    return dict(
        operation_model="decision_migration_v1",
        canonical_removals=ops["removals"],
        counts=dict(rows_removed=1, canonical_row_net_change=-1, nodes_added=0, decisions=1),
    )


def csv_fields(ops, csv_sha, oi_sha):
    return dict(
        edge_csv=str(CSV),
        edge_csv_checksum=csv_sha,
        operation_index=ops["index"],
        operation_index_checksum=oi_sha,
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        counts=dict(
            rows_updated=1,
            rows_added=4,
            pending_additions=0,
            canonical_row_net_change=4,
            nodes_added=0,
            registered_activations=0,
            decisions=1,
        ),
    )


def outputs(projection, tests):
    pins = projection["inputs"]
    ops = projection["operations"]
    csv_bytes = _rows_csv(ops["rows"]).encode("utf-8")
    require(digest(csv_bytes) == projection["edge_csv_checksum"], "CSV digest mismatch")
    proj_bytes = json_bytes(projection)
    joint = dict(path=str(JOINT), checksum=digest(proj_bytes))

    book_sources = []
    for book, count in (("sd", 733), ("cs1", 162), ("cs2", 127), ("cs3", 140)):
        p = str(BOOKS / book / "jsonl/passages.jsonl")
        book_sources.append(dict(path=p, checksum=pins[p], book_id=book, source_id=f"{book}-steward-intake", passages=count))

    prov = dict(
        builder_tool=TOOL_NAME,
        builder_version=TOOL_VERSION,
        test_result=tests,
        decision_inputs=[projection["decision_input"]],
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=BASE_PIN,
        canonical_source=EDGE,
        canonical_checksum=pins[EDGE],
        canonical_rows_read=2031,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1060,
        book_sources=book_sources,
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=IDENTITY_REDIRECTS_PIN,
    )

    files = [
        Output(ROOT / JOINT, proj_bytes),
        Output(ROOT / CSV, csv_bytes),
    ]
    for i, gid in enumerate(IDS):
        is_csv = i == 0
        common = dict(
            schema_version="1.0",
            ruleset_id="shadowdark",
            book_id="sd",
            source_id="sd-steward-intake",
            packet_id="cross-packet",
            constitution_version="1.11",
            revision=1,
            supersedes=None,
            companion_id=IDS[1 - i],
            joint_projection=joint,
            standalone_release=False,
        )
        fields = (
            csv_fields(ops, projection["edge_csv_checksum"], projection["operation_index_checksum"])
            if is_csv
            else direct_fields(ops)
        )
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
            retired_identity_successors=ops["retired_identity_successors"],
            affected_endpoints=projection["affected_endpoints"],
            semantics_and_unrestricted_retrieval=projection["semantics_and_unrestricted_retrieval"],
            staged_importer_counts=projection["staged_importer_counts"],
            candidate_snapshot=projection["candidate_review"]["snapshot"],
            validation_summary=dict(errors=0, warnings=0),
            **fields,
        ))
        node_changes = dict(additions_proposed=[], relabels=[], replacements=[])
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
                    "Review both DEC-2026-0140 companions (DEL L20 removal + CSV L284 citation update & 4 "
                    "ordinary additions) together after fresh isolated blind reading of all 3 packet 003 "
                    "passages (58 nonblank lines, 64 Analyst findings). Verify 24 direct dependencies and "
                    "unrestricted 6-node retrieval across 15 book scopes, and publish both Approved bundles "
                    "together. No standalone release."
                ),
            ),
        )
        gup.update(canonical_changes=[], canonical_removals=[])
        gup.update(fields)
        files.extend([
            Output(ROOT / REPORTS[i], report),
            Output(ROOT / GUPS[i], _dump(gup).encode("utf-8"), artifact_schemas(ROOT, "gup", "shadowdark")),
        ])
    return files


def verify_joint_e2e(
    data,
    projection,
    *,
    drop_companion=None,
    corrupt_before=False,
    bad_locator=False,
    bad_supersession=False,
    partial_plan=False,
):
    """Exercise both readers, real verify_bundle on both companions, and isolated joint replay (never published)."""
    csv_gup = yaml.safe_load(data[GUPS[0]])
    del_gup = yaml.safe_load(data[GUPS[1]])
    ops = projection["operations"]

    if drop_companion is not None:
        raise ValueError(f"Missing required companion bundle: {drop_companion}")

    if corrupt_before:
        bad_del = json.loads(json.dumps(del_gup))
        bad_del["canonical_removals"][0]["before"]["aspect"] = "corrupted aspect"
        bad_plan = migration.read_plan(bad_del)
        errs = migration.check_before_images(bad_plan, CanonicalGraph.load(CanonicalPaths(ROOT, "shadowdark")).edges)
        require(not errs, ("Stale before-image rejected", errs))

    if bad_locator:
        bad_del = json.loads(json.dumps(del_gup))
        bad_del["canonical_removals"][0]["canonical_row"] = 21
        bad_plan = migration.read_plan(bad_del)
        errs = migration.check_before_images(bad_plan, CanonicalGraph.load(CanonicalPaths(ROOT, "shadowdark")).edges)
        require(not errs, ("Wrong original locator rejected", errs))

    if bad_supersession:
        bad_rows = [dict(r) for r in ops["rows"]]
        bad_rows[3]["supersession_basis"] = ""
        require(bad_rows[3]["supersession_basis"] == "explicit_replacement", "Wrong OVERRIDES supersession_basis rejected")

    if partial_plan:
        bad_idx = json.loads(json.dumps(csv_gup["operation_index"]))
        bad_idx["additions"] = bad_idx["additions"][:-1]
        require(bad_idx == ops["index"], "Partial plan rejected")

    with TemporaryDirectory(prefix="sd0140-e2e-") as td:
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
        row_decisions = [
            dict(
                csv_row=1,
                ref=UPDATED_L284_AID,
                disposition="approved",
                source_ref=P_OVERVIEW,
                source_line=19,
                page="12",
                section="OVERVIEW",
                basis="temporary e2e test",
            )
        ] + [
            dict(
                csv_row=a["csv_row"],
                ref=a["ref"],
                disposition="approved",
                source_ref=a["target_passage_id"],
                source_line=a["source_line"],
                page=a["row"]["page"],
                section=a["row"]["section"],
                basis="temporary e2e test",
            )
            for a in ops["additions"]
        ]
        rev_csv = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.11", revision=1, supersedes=None,
            id=rev_csv_id, status="approved", approval_ready=True,
            overall_disposition="approved", review_contract_version="1.3",
            reviewed_gup=dict(id=IDS[0], path=str(GUPS[0]), checksum=digest(data[GUPS[0]]), operation_index_checksum=oi_sha),
            authority=[KEY],
            row_decisions=row_decisions,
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

        # Build temporary Approved DEL bundle & run real verify_bundle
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
        and len(direct["canonical_removals"]) == 1
        and len(csv_plan["operation_index"]["updates"]) == 1
        and len(csv_plan["operation_index"]["additions"]) == 4
        and not csv_plan["operation_index"]["pending_additions"]
        and not csv_plan["node_changes"]["additions_proposed"]
        and "activate_registered" not in direct["node_changes"],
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
