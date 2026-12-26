"""Build and replay the ten-item Core migration under DEC-2026-0145."""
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
    validate_book_sources, verify_historical_releases_1_12, verify_constitution_1_12,
)

KEY = "DEC-2026-0145"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:a2e88e357e3b5c2eff29db8bf2ecff4ed930efba80315bf65c43e4c521f9632c"
BASE = SD / "manifests/INT-20261225-007.json"
ART = BOOKS / "sd/artifacts"
LINEAGE = f"MIG-{KEY}"
GID_R01 = f"GUP-{LINEAGE}-r01"
REV_ID = f"REV-{GID_R01}-r01"
REV_PATH = ART / f"reviews/{REV_ID}.yaml"
REV_PIN = "sha256:58feb1e2ea8c28118c38582cb986319265559fe5018e4dca5c5d4d5f72ba35a9"
GID = f"GUP-{LINEAGE}-r02"
GUP = ART / f"gup/{GID}.yaml"
CSV = ART / f"gup/{GID}.edges.csv"
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJ = ART / f"evidence/{KEY}/r02/projection.json"
REFINEMENT_NOTE = "Include the Blazing Javelin for reciprocal set bonuses. Apply Qualities to bonus weapons."
EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")


def inputs():
    require(digest((ROOT / DEC).read_bytes()) == PIN, "Decision drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    pins = {x["path"]: x["checksum"] for x in doc["evidence"]}
    pins.update({str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    pins[str(REV_PATH)] = REV_PIN
    prior = {
        ART / f"gup/{GID_R01}.yaml": "75d8086a4aa622e1e2b0967b4c4c45a94bf221b409e78f5115b3f560d6868de7",
        ART / f"gup/{GID_R01}.edges.csv": "9e2d0574c1da5dc729c1c28b27681ebcc8a5c4b464fa171b80ef5006338a44b4",
        ART / f"evidence/{KEY}/r01/projection.json": "5236d380e428590f158bca23421ef9208f2ac19ca5f884e0b6db83152e54b77b",
        Path(f"build/reports/{GID_R01}.validation.json"): "28012db50135ae0c3fd72ea8317ecce4ffb48026518aef29fd37e3f3a4fd8309",
    }
    pins.update({str(path):"sha256:"+checksum for path,checksum in prior.items()})
    review = yaml.safe_load((ROOT / REV_PATH).read_bytes())
    require(review["id"] == REV_ID and review["overall_disposition"] == "revision_required"
            and review["reviewed_gup"]["id"] == GID_R01, "Wrong correction review")
    verify_constitution_1_12()
    for book, record in verify_historical_releases_1_12().items():
        pins[str(BOOKS / book / "jsonl/passages.jsonl")] = record["passages"]["checksum"]
    verify_inputs(ROOT, pins)
    release = json.loads((ROOT / BASE).read_bytes())["release"]["data"]
    require(len(release) == 13 and release.items() <= pins.items(), "Incomplete release")
    scope, inventory = [ROOT / e["path"] for e in doc["evidence"][1:3]]
    inv = json.loads(inventory.read_bytes())
    pids = scope.read_text().splitlines()
    require(pids == list(inv["units"]) == doc["mechanical_coverage"]["primary_passages"], "Scope")
    audit, ok = ma.scan(ROOT, "shadowdark", set(pids))
    require(ok and audit["snapshot"] == doc["mechanical_coverage"]["snapshot"], "Baseline")
    audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
    retrieval.verified_snapshot()
    return doc, pins, release, inv, audit


def plan(doc, baseline, lookup):
    spec = doc["canonical_migration"]
    updates, additions, rows = [], [], []
    for record in spec["updates"] + spec["additions"]:
        pid, line = record["target_passage_id"], record["source_line"]
        require(lookup[pid]["text"].splitlines()[line-1].strip(), pid)
        row = record["row"]
        rows.append(row)
        require(len(rows) == record["csv_row"] and aid(row) == record["assertion_id"], record)
        if "canonical_line" in record:
            number = record["canonical_line"]
            prior = baseline[number-2]
            require(prior == record["canonical"] and aid(prior) == record["previous_assertion_id"], number)
            changes = {k: dict(canonical=v, patch=row[k]) for k,v in prior.items() if row[k] != v}
            updates.append(dict(csv_row=len(rows), canonical_row=number, ref=aid(prior),
                                successor_ref=aid(row), changes=changes))
        else:
            additions.append(dict(csv_row=len(rows), ref=aid(row)))
    index = dict(updates=updates, additions=additions, pending_additions=[])
    return dict(index=index, rows=rows, updates=updates, additions=additions)


def replay(baseline, ops):
    parsed = read_operations({"operation_index": ops["index"], "node_operations": {"count": 0}}, {}, len(ops["rows"]))
    result = list(baseline)
    for change in parsed.updates:
        row = result[change.canonical_index]
        require(all(row[k] == d["canonical"] for k,d in change.changes.items()), change.ref)
        patch = dict(row, **{k:d["patch"] for k,d in change.changes.items()})
        require(patch == ops["rows"][change.csv_row-1], change.ref)
        result[change.canonical_index] = patch
    result.extend(ops["rows"][i-1] for i in parsed.added_rows)
    require(len(result) == len(set(map(aid,result))) == 2105, "Duplicate or missing row")
    return result


def rebuild(graph, registry, supp):
    """Rebuild canonical nodes and registry degrees; verify exact 27 degree deltas and 780/1071 totals."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    meta = {r.values["id"]: r.values for r in registry.rows}
    require(len(old) == 780 and len(registry.rows) == 1071, (len(old), len(registry.rows)))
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
    require(set(after_nodes) == set(old) and len(after_nodes) == 780, ("Canonical node set drift", len(after_nodes)))
    require("item_house_ale" not in after_nodes, "item_house_ale must remain at degree 0")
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
    require(len(expected_deltas) == 27 and {k: v["delta"] for k, v in deltas.items()} == expected_deltas, (deltas, expected_deltas))

    for entry in registry.rows:
        nid = entry.values["id"]
        if nid in after_nodes:
            entry.values["degree"] = str(after_nodes[nid]["degree"])
            entry.values["roles"] = after_nodes[nid]["roles"]
        else:
            entry.values["degree"] = "0"
            entry.values["roles"] = ""
    return dict(sorted(deltas.items()))



# Positive locators denote projected canonical lines. Negative locators denote CSV
# additions. Zero denotes local prose with no independent graph procedure.
LOCATORS = [
    [303,0,302,307,306,-6,308,-7,304,305],
    [320,0,321,323,-12,-16,-8,322,324,-17,0],
    [332,0,333], [385,0,-19,-18,-20,386],
    [399,0,401,-9,400,0], [416,0,417,419,-13,-10,418,0],
    [464,0,465,103,466,-14,-23,-25,-27,-28,-29,-30,-31,-32,0,-34,-33,-35],
    [468,0,467,104,470,-21,-26,469,-36,469,-37],
    [498,0,497,499,-11,500],
    [460,0,461,102,462,-15,-22,-24,-38,463,-39],
]


def check_category(unit, row):
    effect = unit["effect"]
    if effect.startswith("Identity and magic item"):
        target = "item_magic_item"
    elif effect.endswith(" membership"):
        target = "item_armor" if effect in {"Plate mail membership", "Leather armor membership"} else "item_weapon"
    else:
        return
    require(row["edge_type"] == "CLASSIFIED_AS" and row["target_id"] == target,
            ("Wrong category", unit["id"], target))


def coverage(edges, links, inventory):
    findings, tests = [], []
    for (pid, units), locators in zip(inventory["units"].items(), LOCATORS, strict=True):
        for unit, loc in zip(units, locators, strict=True):
            entry = dict(source_ref=pid, effect=unit["effect"], analyst_finding_ids=[unit["id"]],
                         source_lines=unit["lines"])
            findings.append(entry)
            if not loc:
                entry.update(disposition="excluded", exclusion_reason="nonmechanical",
                             basis=unit["effect"] + ". Local description or instruction without an independent procedure under DEC-2026-0145 Q3.")
                continue
            row = edges[loc-2 if loc > 0 else 2071-loc-6]
            check_category(unit, row)
            ref = aid(row)
            require(links[ref]["passage_id"] == pid, (pid,loc))
            entry.update(disposition="represented", references=[ref], basis=row["aspect"]+" "+row["condition"])
            tests.append(dict(id=unit["id"],passage_id=pid,remove=row["source_id"],
                              affected=row["target_id"], references=[ref]))
            if row["target_id"] == "cbt_damage_roll":
                bridge = edges[142]
                require(bridge["source_id"] == "cbt_damage_roll" and bridge["target_id"] == "rule_damage", bridge)
                tests.append(dict(id=unit["id"]+"_damage",passage_id=pid,remove=row["source_id"],
                                  affected="rule_damage",references=[ref,aid(bridge)]))
    scoped = {k for k,r in links.items() if r["passage_id"] in inventory["units"]}
    require({t["references"][0] for t in tests} == scoped, "Missing scoped dependency")
    return findings, tests


def verify_semantics_and_unrestricted_retrieval(supp, edges, links_list, evidence_records, all_passages):
    by_aid = {aid(row):row for row in edges}
    spec = supp["canonical_migration"]
    changes = spec["updates"]+spec["additions"]
    new_refs = {r["assertion_id"] for r in changes}
    require(all(by_aid.get(r["assertion_id"]) == r["row"] for r in changes), "Patch drift")
    require(not any(r["previous_assertion_id"] in by_aid for r in spec["updates"]), "Retired assertion")
    set_rows = [row for row in edges if row["aspect"] == "set bonus" and row["target_id"].startswith("item_memnons_")]
    trio = {r["target_id"]:r["target_label"] for r in set_rows}
    require(len(trio)==3 and len(set_rows)==6, "Incomplete set")
    for item, other, third in itertools.permutations(trio):
        require(any(r["source_id"]==other and r["target_id"]==item and r["edge_type"]=="GATES"
                    and r["condition"] == "for the enhanced bonus only with "+trio[third]+" also equipped"
                    for r in set_rows), (item,other,third))
    endpoints = sorted({r["row"][k] for r in changes for k in ("source_id","target_id")} |
                       set(spec["expected_registry_degree_changes"]))
    book_codes = ("SD", "CS1", "CS2", "CS3")
    combos = [combo for r in range(1, 5) for combo in itertools.combinations(book_codes, r)]
    require(len(combos) == 15, len(combos))

    scoped_cache = {}
    queries = 0
    for nid in endpoints:
        incident_sd = {aid(e) for e in edges if e["book"] == "SD" and nid in (e["source_id"], e["target_id"])}
        for combo in combos:
            res = retrieval.scoped_node_evidence(edges, links_list, evidence_records, all_passages, nid, combo)
            queries += 1
            got = set(res["assertions"])
            scoped_cache[(nid, combo)] = got
            for item in res["items"]:
                require(item["book"] in combo, (nid, combo, item))
            if "SD" in combo:
                require(incident_sd.issubset(got), (nid, combo, incident_sd - got))
            else:
                for ref in new_refs:
                    require(ref not in got, (nid, combo, ref, "SD-only assertion leaked"))

    endpoint_checks = 0
    for combo in combos:
        sd_on = "SD" in combo
        for ref in new_refs:
            e = by_aid[ref]
            for ep in (e["source_id"], e["target_id"]):
                got = scoped_cache[(ep, combo)]
                if sd_on:
                    require(ref in got, (combo, ref, ep))
                else:
                    require(ref not in got, (combo, ref, ep))
                endpoint_checks += 1

    require(endpoint_checks == 1170, endpoint_checks)
    return dict(affected_endpoints_verified=len(endpoints), book_combinations_verified=15,
                unrestricted_scoped_queries_passed=queries, endpoint_checks_verified=endpoint_checks)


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
        counts["Assertion"] == 2105
        and counts["CITATION"] == 2105
        and counts["Entity"] == 780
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

    with TemporaryDirectory(prefix="sd0145-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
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

        require(stats["SD"]["total_edges"] == 1515 and len(links_list) == 2105, (stats["SD"], len(links_list)))
        retired = {u["ref"] for u in ops["updates"]}
        for old_aid, old_rec in prior_links.items():
            if old_aid in retired:
                continue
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
        require(ok and not audit["citation_failures"] and audit["assertions"] == 2105, "Staged mechanical_audit failed")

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
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    ops = plan(doc, graph.edges, lookup)
    previous = json.loads((ROOT / ART / f"evidence/{KEY}/r01/projection.json").read_bytes())
    require(ops == previous["operations"], "Evidence correction changed graph operations")
    graph.edges = replay(graph.edges, ops)
    degrees = rebuild(graph, registry, doc)
    hashes, stats, audit, publication, ev_count, sem_summary, importer_summary, findings, removal_tests = stage(
        graph, registry, release, ops, doc, inv)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    require(hashes == previous["projected_files"], "Evidence correction changed graph projection")
    verify_inputs(ROOT, pins)
    return dict(gup_id=GID,lineage_id=LINEAGE,revision=2,supersedes=GID_R01,authority=[KEY],
        decision_inputs=[dict(id=KEY,path=str(DEC),checksum=PIN)], inputs=pins,baseline=str(BASE),
        baseline_files=release,baseline_audit=snapshot,book_sources=sources,operations=ops,
        edge_csv_checksum=csv_fields(ops)["edge_csv_checksum"],affected_endpoints=degrees,
        projected_assertions=2105,preserved_assertions=2066, updates_count=5,ordinary_additions_count=34,
        pending_additions_count=0,removals_count=0,projected_nodes=780,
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
        revision=2,
        supersedes=GID_R01,
    )
    prov = dict(
        review_id=REV_ID, review_path=str(REV_PATH), review_checksum=REV_PIN,
        builder_tool=TOOL_NAME,
        builder_version=TOOL_VERSION,
        test_result=tests,
        decision_inputs=projection["decision_inputs"],
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=pins[str(BASE)],
        canonical_source=EDGE,
        canonical_checksum=pins[EDGE],
        canonical_rows_read=2071,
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
            reason="Verify all 39 operations against DEC-2026-0145 and reconcile independent blind findings.",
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
    """Run real adnd1e_integrator verify_bundle + isolated standard integrate() on the five updates and 34 additions."""
    ops = projection["operations"]
    oi = ops["index"]
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    used_csv = csv_bytes if override_csv_bytes is None else override_csv_bytes

    with TemporaryDirectory(prefix="sd0145-e2e-") as td:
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

        row_decisions = [dict(a,disposition="approved",basis="isolated migration test")
                         for a in oi["updates"] + oi["additions"]]
        rev_id = f"REV-{GID}-r01"
        rdict = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd",
            source_id="sd-steward-intake", packet_id="cross-packet",
            constitution_version="1.12", revision=1, supersedes=None,
            id=rev_id, status="approved", approval_ready=True,
            overall_disposition="approved", review_contract_version="1.3",
            reviewed_gup=dict(
                id=GID, path=str(gpath.relative_to(temp)), checksum=digest(gup_bytes),
                operation_index_checksum=yaml.safe_load(gup_bytes)["operation_index_checksum"],
            ),
            authority=[KEY],
            row_decisions=row_decisions,
            node_registry_decisions=[],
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
            constitution_version="1.12", revision=1, supersedes=None,
            id=bid, status="approved", lineage_id=LINEAGE, authority=[KEY],
            approves=dict(review_id=rev_id, review_checksum=digest(rbytes), gup_id=GID, gup_checksum=digest(gup_bytes)),
            components=[
                dict(kind="edges", path=str(cpath.relative_to(temp)), checksum=digest(used_csv)),
                dict(kind="validation", path=str(REPORT), checksum=digest(report_bytes)),
            ],
            edge_csv_checksum=digest(used_csv),
            operation_index=oi, operation_index_checksum=oi_sha,
            node_operations=dict(count=0),
            reviewer_checklist=dict(canonical_files_modified=False, registry_files_modified=False, source_files_modified=False),
        )
        mpath = app_dir / f"{bid}.yaml"
        mpath.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")
        bundle = Bundle(
            bundle_id=bid, book_id="sd", manifest_path=mpath, edges_path=cpath,
            review_id=rev_id, review_path=rpath, gup_id=GID, gur_id=None,
            packet_id="cross-packet", constitution_version="1.12", manifest=manifest, review=rdict,
        )
        verification = run_verify_bundle(bundle, temp)
        if not run_apply:
            return verification, None, {}
        batch = run_integrate(temp, "shadowdark", [bundle], integration_id="INT-TEST-0145", dry_run=False)
        p = CanonicalPaths(temp, "shadowdark")
        actual_hashes = {
            EDGE: digest(p.edges.read_bytes()),
            NODES: digest(p.nodes.read_bytes()),
            GRAPH_JSON: digest(p.graph_json.read_bytes()),
            REG: digest(p.registry.read_bytes()),
        }
        return verification, batch, actual_hashes



def verify_bundle_outputs(files, projection, tests):
    data = {f.path.relative_to(ROOT):f.content for f in files}
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    verdict, batch, actual_hashes = verify_integrator_e2e(data[GUP], data[CSV], data[REPORT], projection)
    require(
        all(c.passed for c in verdict.checks) and not verdict.blocking_failures,
        [(c.name, c.detail) for c in verdict.checks if not c.passed],
    )
    require(
        batch is not None
        and len(batch.added) == 34
        and len(batch.updated) == 5
        and not batch.registrations
        and not batch.polarity_corrections,
        "Isolated integrate() summary drift",
    )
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
