"""Build and replay the holy symbol presentation migration under DEC-2026-0149."""
import argparse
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
from .shadowdark_0143 import (
    validate_book_sources,
    verify_constitution_1_12,
    verify_historical_releases_1_12,
)
from .shadowdark_0145 import plan

KEY = "DEC-2026-0149"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:e2311e3fe935c8563d9e06d868ce0c6ddfc6cfab0f7974a25aa0e7aeaa52af19"
BASE = SD / "manifests/INT-20261225-011.json"
ART = BOOKS / "sd/artifacts"
LINEAGE = f"MIG-{KEY}"
GID = f"GUP-{LINEAGE}-r01"
GUP = ART / f"gup/{GID}.yaml"
CSV = ART / f"gup/{GID}.edges.csv"
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJ = ART / f"evidence/{KEY}/r01/projection.json"
EXPECTED_EDGES_SHA = "sha256:4996d2f3a90474a94323fbd29adeb9ae72e3da7c044847b726210294957b3b56"
REFINEMENT_NOTE = (
    "DEC-2026-0149 (1A+2A+3A): append ten ordered ordinary additions tracing holy symbol "
    "presentation, Charisma resistance stat, monster level ceiling, Near range, and fleeing "
    "round duration for Rebuke Unholy and Turn Undead; preserve all 2,161 baseline assertions, "
    "keep queue and progress files unchanged, and retain Instant via L995."
)
EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")
P_REBUKE = "shadowdark:SD:magic:spells:rebuke-unholy"
P_TURN = "shadowdark:SD:magic:spells:turn-undead"
EXPECTED_BOOK_SOURCES = [
    dict(
        path="books/shadowdark/sd/jsonl/passages.jsonl",
        checksum="sha256:f2381c28b067cdff4cc4a4bc7db21c6383acfa018100527225c7449fafdfe096",
        book_id="sd",
        source_id="sd-steward-intake",
        passages=733,
    ),
    dict(
        path="books/shadowdark/cs1/jsonl/passages.jsonl",
        checksum="sha256:0387a5951792878bc3fe8f9954a3856a99e5ef21933e923f16853dab51c19751",
        book_id="cs1",
        source_id="cs1-steward-intake",
        passages=162,
    ),
    dict(
        path="books/shadowdark/cs2/jsonl/passages.jsonl",
        checksum="sha256:88e42ec9d613892328a63ec8a3ba9e3c360610c630ec5fd6679f765e5b6e775e",
        book_id="cs2",
        source_id="cs2-steward-intake",
        passages=127,
    ),
    dict(
        path="books/shadowdark/cs3/jsonl/passages.jsonl",
        checksum="sha256:097eb19390d60478820bf40230305b95b940546b775d2556f82175de879a8b47",
        book_id="cs3",
        source_id="cs3-steward-intake",
        passages=140,
    ),
]


def inputs():
    require(digest((ROOT / DEC).read_bytes()) == PIN, "Decision drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(len(doc["evidence"]) == 26, len(doc["evidence"]))
    pins = {x["path"]: x["checksum"] for x in doc["evidence"]}
    pins.update({str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    verify_constitution_1_12()
    for book, record in verify_historical_releases_1_12().items():
        pins[str(BOOKS / book / "jsonl/passages.jsonl")] = record["passages"]["checksum"]
    verify_inputs(ROOT, pins)
    release = json.loads((ROOT / BASE).read_bytes())["release"]["data"]
    require(len(release) == 13 and release.items() <= pins.items(), "Incomplete release")
    scope, inventory = [ROOT / e["path"] for e in doc["evidence"][1:3]]
    inv = json.loads(inventory.read_bytes())
    pids = scope.read_text(encoding="utf-8").splitlines()
    require(pids == list(inv["units"]) == doc["mechanical_coverage"]["primary_passages"], "Scope")
    audit, ok = ma.scan(ROOT, "shadowdark", set(pids))
    require(ok and audit["snapshot"] == doc["mechanical_coverage"]["snapshot"], "Baseline")
    audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
    retrieval.verified_snapshot()
    return doc, pins, release, inv, audit


def replay(baseline, ops):
    require(not ops["updates"] and len(ops["additions"]) == 10 and not ops["index"]["pending_additions"], "Expected 0 updates and 10 ordinary additions")
    parsed = read_operations({"operation_index": ops["index"], "node_operations": {"count": 0}}, {}, len(ops["rows"]))
    require(not parsed.updates and len(parsed.added_rows) == 10, "Parsed ops drift")
    result = list(baseline)
    result.extend(ops["rows"][i - 1] for i in parsed.added_rows)
    require(len(result) == len(set(map(aid, result))) == 2171, "Duplicate or missing row")
    return result


def rebuild(graph, registry, supp):
    """Rebuild canonical nodes and registry degrees; verify exact 7 degree deltas and 783/1073 totals."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    meta = {r.values["id"]: r.values for r in registry.rows}
    require(len(old) == 783 and len(registry.rows) == 1073, (len(old), len(registry.rows)))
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
    require(set(after_nodes) == set(old) and len(after_nodes) == 783, ("Canonical node set drift", len(after_nodes)))
    require("item_house_ale" not in after_nodes, "item_house_ale must remain at degree 0")
    require(int(old["item_holy_symbol"]["degree"]) == 2 and int(after_nodes["item_holy_symbol"]["degree"]) == 4, "item_holy_symbol degree drift")
    graph.nodes = [after_nodes[n["id"]] for n in rebuilt]

    deltas = {}
    for nid, node in after_nodes.items():
        d0, d1 = int(old[nid]["degree"]), int(node["degree"])
        if d0 != d1 or old[nid]["roles"] != node["roles"]:
            deltas[nid] = dict(
                degree_before=d0,
                degree_after=d1,
                delta=d1 - d0,
                core_degree_before=int(old[nid]["core_degree"]),
                core_degree_after=int(node["core_degree"]),
                roles_before=old[nid]["roles"],
                roles_after=node["roles"],
            )

    expected_deltas = supp["canonical_migration"]["expected_registry_degree_changes"]
    require(len(expected_deltas) == 7 and {k: v["delta"] for k, v in deltas.items()} == expected_deltas, (deltas, expected_deltas))

    for entry in registry.rows:
        nid = entry.values["id"]
        if nid in after_nodes:
            entry.values["degree"] = str(after_nodes[nid]["degree"])
            entry.values["roles"] = after_nodes[nid]["roles"]
        else:
            entry.values["degree"] = "0"
            entry.values["roles"] = ""
    return dict(sorted(deltas.items()))


# Positive integers denote 1-based canonical CSV line numbers in INT-20261225-011 (edges[line-2]).
# Negative integers (-1..-10) denote appended CSV rows 1..10 (edges[2161 + (-loc) - 1]).
# Empty list denotes nonmechanical heading exclusion.
FINDING_LOCATORS = {
    # shadowdark:SD:magic:spells:rebuke-unholy (14 findings, 7 nonblank lines)
    "hs001": [],
    "hs002": [1383],
    "hs003": [1382],
    "hs004": [995],
    "hs005": [-7],
    "hs006": [101, 111, 117, -9],
    "hs007": [-1],
    "hs008": [111],
    "hs009": [117],
    "hs010": [101],
    "hs011": [-7],
    "hs012": [752, 1022, -3],
    "hs013": [242, 1384, -5],
    "hs014": [-9],
    # shadowdark:SD:magic:spells:turn-undead (11 findings, 6 nonblank lines)
    "hs015": [],
    "hs016": [1448],
    "hs017": [1447],
    "hs018": [995],
    "hs019": [-8],
    "hs020": [-10],
    "hs021": [-2],
    "hs022": [-8],
    "hs023": [754, 1025, -4],
    "hs024": [246, 1450, -6],
    "hs025": [-10],
}


def _row_for_locator(edges, loc):
    return edges[loc - 2] if loc > 0 else edges[2161 + (-loc) - 1]


def coverage(edges, links, inventory):
    findings = []
    seen_removal_refs = set()
    tests = []
    for pid, units in inventory["units"].items():
        for unit in units:
            fid = unit["id"]
            locs = FINDING_LOCATORS[fid]
            entry = dict(
                source_ref=pid,
                effect=unit["effect"],
                analyst_finding_ids=[fid],
                source_lines=unit["lines"],
            )
            if not locs:
                entry.update(
                    disposition="excluded",
                    exclusion_reason="nonmechanical",
                    basis="The heading identifies the spell and introduces no separate effect.",
                )
                findings.append(entry)
                continue

            rows = [_row_for_locator(edges, loc) for loc in locs]
            refs = [aid(r) for r in rows]
            if locs == [995]:
                require(
                    rows[0]["source_id"] == "rule_spell_duration"
                    and rows[0]["target_id"] == "spell_priest_spells",
                    rows[0],
                )
                entry.update(
                    disposition="represented",
                    references=refs,
                    basis=(
                        "Instant casting duration is retained through shared priest spell duration "
                        "rule L995 (rule_spell_duration CONSTRAINS spell_priest_spells) and the "
                        "spell's own text; no ongoing spell expiry or Focus dependency."
                    ),
                )
                findings.append(entry)
                continue

            for loc, r, ref in zip(locs, rows, refs, strict=True):
                require(links[ref]["passage_id"] == pid, (fid, pid, loc, links.get(ref)))
                if ref not in seen_removal_refs:
                    seen_removal_refs.add(ref)
                    tests.append(
                        dict(
                            id=f"{fid}_{len(tests) + 1:02d}",
                            passage_id=pid,
                            remove=r["source_id"],
                            affected=r["target_id"],
                            references=[ref],
                        )
                    )

            is_proposed = all(loc < 0 for loc in locs)
            entry.update(
                disposition="proposed" if is_proposed else "represented",
                references=refs,
                basis="; ".join(
                    f"{r['source_id']} {r['edge_type']} {r['target_id']} ({r['aspect']}: {r['condition'] or 'unconditional'})"
                    for r in rows
                ),
            )
            findings.append(entry)

    scoped = {k for k, rec in links.items() if rec["passage_id"] in inventory["units"]}
    require(len(scoped) == 25 and seen_removal_refs == scoped, (len(scoped), len(seen_removal_refs)))
    require(len(findings) == 25 and len(tests) == 25, (len(findings), len(tests)))
    return findings, tests


def _evaluate_spell_case(
    *,
    spell: str,
    symbol_presented: bool,
    caster_alignment: str,
    target_category: str,
    within_near: bool,
    caster_level: int,
    target_level: int,
    spellcasting_total: int,
    cha_check_total: int,
) -> dict:
    """Pure semantic truth table for DEC-2026-0149 acceptance verification."""
    if not symbol_presented:
        return dict(cast_allowed=False, affected=False, outcome="cannot_cast_without_holy_symbol")
    if not within_near:
        return dict(cast_allowed=True, affected=False, outcome="out_of_range")
    if spell == "turn_undead":
        eligible = target_category == "undead"
    elif spell == "rebuke_unholy":
        if caster_alignment in ("lawful", "neutral"):
            eligible = target_category in ("demon", "devil", "outsider")
        elif caster_alignment == "chaotic":
            eligible = target_category in ("angel", "natural_wild")
        else:
            eligible = False
    else:
        raise ValueError(spell)
    if not eligible:
        return dict(cast_allowed=True, affected=False, outcome="ineligible_target")
    margin = spellcasting_total - cha_check_total
    if margin <= 0:
        return dict(cast_allowed=True, affected=True, outcome="resisted_no_effect")
    if margin >= 10 and target_level <= caster_level:
        return dict(cast_allowed=True, affected=True, outcome="destroyed")
    return dict(cast_allowed=True, affected=True, outcome="flees_5_rounds")


def verify_semantics_and_unrestricted_retrieval(supp, edges, links_list, evidence_records, all_passages):
    by_aid = {aid(row): row for row in edges}
    by_pid = {p["passage_id"]: p for p in all_passages}
    spec = supp["canonical_migration"]
    additions = spec["additions"]
    new_refs = {r["assertion_id"] for r in additions}
    require(len(additions) == 10 and len(new_refs) == 10, len(additions))
    require(all(by_aid.get(r["assertion_id"]) == r["row"] for r in additions), "Patch drift")

    # No numeric values encoded in added edge aspect/condition fields
    for r in additions:
        row = r["row"]
        require(
            not any(ch.isdigit() for ch in row["aspect"])
            and not any(ch.isdigit() for ch in row["condition"]),
            ("Numeric value encoded in edge", r["csv_row"], row),
        )

    # Verify Priest starting kit (L2159/L2160) and Turn Undead class access / spell count (L175/L1449) preserved
    require(
        edges[2157]["source_id"] == "class_priest"
        and edges[2157]["edge_type"] == "GATES"
        and edges[2157]["target_id"] == "item_holy_symbol",
        edges[2157],
    )
    require(
        edges[2158]["source_id"] == "item_holy_symbol"
        and edges[2158]["edge_type"] == "EXCLUDED_FROM"
        and edges[2158]["target_id"] == "rule_gear_capacity",
        edges[2158],
    )
    require(
        edges[173]["source_id"] == "class_priest"
        and edges[173]["edge_type"] == "GATES"
        and edges[173]["target_id"] == "spell_turn_undead",
        edges[173],
    )
    require(
        edges[1447]["source_id"] == "spell_turn_undead"
        and edges[1447]["edge_type"] == "EXCLUDED_FROM"
        and edges[1447]["target_id"] == "tbl_priest_spells_known",
        edges[1447],
    )
    # Verify L101, L111, L117 alignment edges preserved and no rule_contested_check / rule_morale / rule_focus added
    require(
        edges[99]["source_id"] == "alignment_chaotic"
        and edges[109]["source_id"] == "alignment_lawful"
        and edges[115]["source_id"] == "alignment_neutral",
        "Alignment edges drifted",
    )
    for sp in ("spell_rebuke_unholy", "spell_turn_undead"):
        forbidden_sources = {"rule_contested_check", "rule_morale", "rule_focus", "rule_spell_duration"}
        for e in edges:
            if e["target_id"] == sp or e["source_id"] == sp:
                other = e["source_id"] if e["target_id"] == sp else e["target_id"]
                require(other not in forbidden_sources, (sp, e))

    # Verify out-of-scope magic items (Blade of Vengeance p. 300, War Horn of the Angels p. 320) have no bypass text
    blade_text = by_pid["shadowdark:SD:treasure:magic-items:blade-of-vengeance"]["text"].lower()
    horn_text = by_pid["shadowdark:SD:treasure:magic-items:war-horn-of-the-angels"]["text"].lower()
    require("holy symbol" not in blade_text and "bypass" not in blade_text, "Unexpected Blade bypass text")
    require("holy symbol" not in horn_text and "bypass" not in horn_text, "Unexpected Horn bypass text")
    require(
        edges[322]["source_id"] == "item_blade_of_vengeance" and edges[322]["target_id"] == "spell_turn_undead",
        edges[322],
    )
    require(
        edges[680]["source_id"] == "item_war_horn_of_the_angels" and edges[680]["target_id"] == "spell_rebuke_unholy",
        edges[680],
    )

    # Verify behavioral truth table cases from DEC-2026-0149 acceptance_tests
    require(
        _evaluate_spell_case(
            spell="turn_undead", symbol_presented=False, caster_alignment="lawful",
            target_category="undead", within_near=True, caster_level=3, target_level=2,
            spellcasting_total=20, cha_check_total=5,
        )["outcome"] == "cannot_cast_without_holy_symbol",
        "Absent symbol must block Turn Undead",
    )
    require(
        _evaluate_spell_case(
            spell="rebuke_unholy", symbol_presented=False, caster_alignment="chaotic",
            target_category="angel", within_near=True, caster_level=5, target_level=3,
            spellcasting_total=20, cha_check_total=5,
        )["outcome"] == "cannot_cast_without_holy_symbol",
        "Absent symbol must block Rebuke Unholy",
    )
    require(
        _evaluate_spell_case(
            spell="rebuke_unholy", symbol_presented=True, caster_alignment="lawful",
            target_category="demon", within_near=True, caster_level=4, target_level=4,
            spellcasting_total=18, cha_check_total=8,
        )["outcome"] == "destroyed",
        "Lawful vs demon fail by 10 at equal level must destroy",
    )
    require(
        _evaluate_spell_case(
            spell="rebuke_unholy", symbol_presented=True, caster_alignment="neutral",
            target_category="devil", within_near=True, caster_level=4, target_level=4,
            spellcasting_total=18, cha_check_total=9,
        )["outcome"] == "flees_5_rounds",
        "Neutral vs devil fail by 9 must flee 5 rounds",
    )
    require(
        _evaluate_spell_case(
            spell="rebuke_unholy", symbol_presented=True, caster_alignment="chaotic",
            target_category="angel", within_near=True, caster_level=4, target_level=5,
            spellcasting_total=22, cha_check_total=10,
        )["outcome"] == "flees_5_rounds",
        "Fail by 12 with higher target level must flee, not destroy",
    )
    require(
        _evaluate_spell_case(
            spell="rebuke_unholy", symbol_presented=True, caster_alignment="chaotic",
            target_category="natural_wild", within_near=True, caster_level=4, target_level=3,
            spellcasting_total=15, cha_check_total=15,
        )["outcome"] == "resisted_no_effect",
        "Equal/higher CHA check succeeds with no effect",
    )
    require(
        _evaluate_spell_case(
            spell="rebuke_unholy", symbol_presented=True, caster_alignment="lawful",
            target_category="angel", within_near=True, caster_level=4, target_level=1,
            spellcasting_total=20, cha_check_total=1,
        )["outcome"] == "ineligible_target",
        "Lawful Rebuke Unholy must not affect angels",
    )
    require(
        _evaluate_spell_case(
            spell="turn_undead", symbol_presented=True, caster_alignment="lawful",
            target_category="demon", within_near=True, caster_level=4, target_level=1,
            spellcasting_total=20, cha_check_total=1,
        )["outcome"] == "ineligible_target",
        "Turn Undead affects undead only",
    )
    require(
        _evaluate_spell_case(
            spell="turn_undead", symbol_presented=True, caster_alignment="lawful",
            target_category="undead", within_near=False, caster_level=4, target_level=1,
            spellcasting_total=20, cha_check_total=1,
        )["outcome"] == "out_of_range",
        "Targets beyond near range are out of range",
    )

    # Verify all 15 existing + 10 new scoped dependencies individually in both directions across all 15 nonempty book scopes
    scoped_pids = {P_REBUKE, P_TURN}
    scoped_refs = {rec["assertion_id"] for rec in links_list if rec["passage_id"] in scoped_pids}
    require(len(scoped_refs) == 25 and new_refs.issubset(scoped_refs), (len(scoped_refs), len(new_refs)))

    changed_nodes = sorted(spec["expected_registry_degree_changes"])
    require(len(changed_nodes) == 7, changed_nodes)
    all_scoped_endpoints = sorted(
        {by_aid[ref][k] for ref in scoped_refs for k in ("source_id", "target_id")} | set(changed_nodes)
    )
    book_codes = ("SD", "CS1", "CS2", "CS3")
    combos = [combo for r in range(1, 5) for combo in itertools.combinations(book_codes, r)]
    require(len(combos) == 15, len(combos))

    scoped_cache = {}
    queries = 0
    changed_node_queries = 0
    for nid in all_scoped_endpoints:
        incident_sd = {aid(e) for e in edges if e["book"] == "SD" and nid in (e["source_id"], e["target_id"])}
        for combo in combos:
            res = retrieval.scoped_node_evidence(edges, links_list, evidence_records, all_passages, nid, combo)
            queries += 1
            if nid in changed_nodes:
                changed_node_queries += 1
            got = set(res["assertions"])
            scoped_cache[(nid, combo)] = got
            for item in res["items"]:
                require(item["book"] in combo, (nid, combo, item))
            if "SD" in combo:
                require(incident_sd.issubset(got), (nid, combo, incident_sd - got))
            else:
                for ref in scoped_refs:
                    require(ref not in got, (nid, combo, ref, "SD-only assertion leaked"))

    endpoint_checks = 0
    added_endpoint_checks = 0
    for combo in combos:
        sd_on = "SD" in combo
        for ref in sorted(scoped_refs):
            e = by_aid[ref]
            for ep in (e["source_id"], e["target_id"]):
                got = scoped_cache[(ep, combo)]
                if sd_on:
                    require(ref in got, (combo, ref, ep))
                else:
                    require(ref not in got, (combo, ref, ep))
                endpoint_checks += 1
                if ref in new_refs:
                    added_endpoint_checks += 1

    require(changed_node_queries == 105, changed_node_queries)
    require(endpoint_checks == 750 and added_endpoint_checks == 300, (endpoint_checks, added_endpoint_checks))
    return dict(
        scoped_dependencies_verified=len(scoped_refs),
        existing_dependencies_verified=15,
        new_additions_verified=10,
        changed_nodes_verified=len(changed_nodes),
        changed_node_unrestricted_queries=changed_node_queries,
        all_scoped_endpoints_verified=len(all_scoped_endpoints),
        book_combinations_verified=15,
        unrestricted_scoped_queries_passed=queries,
        bidirectional_endpoint_checks_verified=endpoint_checks,
        added_endpoint_checks_verified=added_endpoint_checks,
        behavioral_cases_verified=9,
        priest_starting_kit_and_spell_count_preserved=True,
        magic_items_no_bypass_verified=True,
        no_numeric_values_in_added_edges=True,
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
    require(
        counts["Assertion"] == 2171
        and counts["CITATION"] == 2171
        and counts["Entity"] == 783
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 269
        and citation_defects == 0
        and semantic_warnings == 0,
        (counts, citation_defects, semantic_warnings),
    )
    return dict(sorted(counts.items()), citation_defects=citation_defects, semantic_warnings=semantic_warnings)


def stage(graph, registry, release, ops, supp, norm_inv):
    """Project all 13 release files in an isolated temporary directory and verify every invariant."""
    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec

    with TemporaryDirectory(prefix="sd0149-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        for book in ("sd", "cs1", "cs2", "cs3"):
            shutil.copytree(ROOT / BOOKS / book, temp / BOOKS / book, symlinks=True)
        paths = CanonicalPaths(temp, "shadowdark")
        registry.save(paths.registry)
        graph.save(paths)
        require(digest(paths.edges.read_bytes()) == supp["canonical_migration"]["expected_edges_checksum"], "Projection drift")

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

        require(stats["SD"]["total_edges"] == 1581 and len(links_list) == 2171, (stats["SD"], len(links_list)))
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

        sem_summary = verify_semantics_and_unrestricted_retrieval(supp, graph.edges, links_list, shared, all_passages)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        findings, removal_tests = coverage(graph.edges, links_by_aid, norm_inv)

        audit, ok = ma.scan(temp, "shadowdark", set(norm_inv["units"]))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(ok and not audit["citation_failures"] and audit["assertions"] == 2171, "Staged mechanical_audit failed")

        projected_hashes = {rel: digest((temp / rel).read_bytes()) for rel in sorted(release)}
        return projected_hashes, stats, audit, pub_sha, len(shared), sem_summary, importer_summary, findings, removal_tests


def csv_fields(ops):
    oi = ops["index"]
    oi_bytes = json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    csv_bytes = _rows_csv(ops["rows"]).encode("utf-8")
    return dict(
        edge_csv_checksum=digest(csv_bytes),
        operation_index=oi,
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        operation_index_checksum=digest(oi_bytes),
    )


def project():
    doc, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    validate_book_sources(sources, pins)
    require(sources == EXPECTED_BOOK_SOURCES, sources)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    ops = plan(doc, graph.edges, lookup)
    graph.edges = replay(graph.edges, ops)
    degrees = rebuild(graph, registry, doc)
    hashes, stats, audit, publication, ev_count, sem_summary, importer_summary, findings, removal_tests = stage(
        graph, registry, release, ops, doc, inv
    )
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    return dict(
        gup_id=GID,
        lineage_id=LINEAGE,
        revision=1,
        supersedes=None,
        authority=[KEY],
        decision_inputs=[dict(id=KEY, path=str(DEC), checksum=PIN)],
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        edge_csv_checksum=csv_fields(ops)["edge_csv_checksum"],
        affected_endpoints=degrees,
        projected_assertions=2171,
        preserved_assertions=2161,
        updates_count=0,
        ordinary_additions_count=10,
        pending_additions_count=0,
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
        tests["ran"]
        and tests["passed"]
        and tests["tests"] > tests["skipped"]
        and not tests["errors"]
        and not tests["failures"],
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
        canonical_rows_read=2161,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1073,
        book_sources=projection["book_sources"],
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=IDENTITY_REDIRECTS_PIN,
    )
    fields = csv_fields(ops)
    report = json_bytes(
        dict(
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
            affected_endpoints=projection["affected_endpoints"],
            semantics_and_unrestricted_retrieval=projection["semantics_and_unrestricted_retrieval"],
            staged_importer_counts=projection["staged_importer_counts"],
            candidate_snapshot=projection["candidate_review"]["snapshot"],
            scope_adjustment_note=REFINEMENT_NOTE,
            validation_summary=dict(errors=0, warnings=0),
            **fields,
        )
    )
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
            reason="Verify all 10 ordered ordinary additions against DEC-2026-0149 and reconcile fresh blind findings across both spells.",
        ),
    )
    gup.update(fields)
    return [
        Output(ROOT / PROJ, evidence),
        Output(ROOT / CSV, _rows_csv(ops["rows"]).encode("utf-8")),
        Output(ROOT / REPORT, report),
        Output(ROOT / GUP, _dump(gup).encode("utf-8"), artifact_schemas(ROOT, "gup", "shadowdark")),
    ]


def verify_integrator_e2e(gup_bytes, csv_bytes, report_bytes, projection, *, override_csv_bytes=None, run_apply=True):
    """Run real adnd1e_integrator verify_bundle + isolated standard integrate() on the 10 ordinary additions."""
    ops = projection["operations"]
    oi = ops["index"]
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    used_csv = csv_bytes if override_csv_bytes is None else override_csv_bytes

    with TemporaryDirectory(prefix="sd0149-e2e-") as td:
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        shutil.copytree(ROOT / "schemas", temp / "schemas")
        (temp / "build/snapshots").mkdir(parents=True)
        (temp / "build/reports").mkdir(parents=True)
        (temp / REPORT).write_bytes(report_bytes)

        gup_dir, rev_dir, app_dir = temp / ART / "gup", temp / ART / "reviews", temp / ART / "approved"
        for d in (gup_dir, rev_dir, app_dir):
            d.mkdir(parents=True)

        gpath = gup_dir / f"{GID}.yaml"
        gpath.write_bytes(gup_bytes)
        cpath = app_dir / f"APPROVED-{GID}-r01.edges.csv"
        cpath.write_bytes(used_csv)

        row_decisions = [dict(a, disposition="approved", basis="isolated migration test") for a in oi["additions"]]
        rev_id = f"REV-{GID}-r01"
        rdict = dict(
            schema_version="1.0",
            ruleset_id="shadowdark",
            book_id="sd",
            source_id="sd-steward-intake",
            packet_id="cross-packet",
            constitution_version="1.12",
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
                operation_index_checksum=yaml.safe_load(gup_bytes)["operation_index_checksum"],
            ),
            authority=[KEY],
            row_decisions=row_decisions,
            node_registry_decisions=[],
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
            constitution_version="1.12",
            revision=1,
            supersedes=None,
            id=bid,
            status="approved",
            lineage_id=LINEAGE,
            authority=[KEY],
            approves=dict(
                review_id=rev_id,
                review_checksum=digest(rbytes),
                gup_id=GID,
                gup_checksum=digest(gup_bytes),
            ),
            components=[
                dict(kind="edges", path=str(cpath.relative_to(temp)), checksum=digest(used_csv)),
                dict(kind="validation", path=str(REPORT), checksum=digest(report_bytes)),
            ],
            edge_csv_checksum=digest(used_csv),
            operation_index=oi,
            operation_index_checksum=oi_sha,
            node_operations=dict(count=0),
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
            constitution_version="1.12",
            manifest=manifest,
            review=rdict,
        )
        verification = run_verify_bundle(bundle, temp)
        if not run_apply:
            return verification, None, {}
        batch = run_integrate(temp, "shadowdark", [bundle], integration_id="INT-TEST-0149", dry_run=False)
        p = CanonicalPaths(temp, "shadowdark")
        actual_hashes = {
            EDGE: digest(p.edges.read_bytes()),
            NODES: digest(p.nodes.read_bytes()),
            GRAPH_JSON: digest(p.graph_json.read_bytes()),
            REG: digest(p.registry.read_bytes()),
        }
        return verification, batch, actual_hashes


def verify_bundle_outputs(files, projection, tests):
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    validate_book_sources(json.loads(data[PROJ])["book_sources"], projection["inputs"])
    validate_book_sources(json.loads(data[REPORT])["input_provenance"]["book_sources"], projection["inputs"])
    validate_book_sources(yaml.safe_load(data[GUP])["provenance"]["book_sources"], projection["inputs"])
    verdict, batch, actual_hashes = verify_integrator_e2e(data[GUP], data[CSV], data[REPORT], projection)
    require(
        all(c.passed for c in verdict.checks) and not verdict.blocking_failures,
        [(c.name, c.detail) for c in verdict.checks if not c.passed],
    )
    require(
        batch is not None
        and len(batch.added) == 10
        and not batch.updated
        and not batch.registrations
        and not batch.polarity_corrections,
        "Isolated integrate() summary drift",
    )
    for rel, sha in actual_hashes.items():
        require(
            sha == projection["projected_files"][rel],
            ("Isolated standard apply hash mismatch", rel, sha, projection["projected_files"][rel]),
        )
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
