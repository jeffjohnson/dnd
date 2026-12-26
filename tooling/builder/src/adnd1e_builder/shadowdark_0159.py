"""Build and replay the fourth Core monster migration under DEC-2026-0159."""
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


from .shadowdark_0145 import plan
from .shadowdark_0143 import (
    validate_book_sources, verify_historical_releases_1_12, verify_constitution_1_12,
)

KEY = "DEC-2026-0159"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:c59b2fead9bc40d607bfadfa6ea82bf6cc982c7e9d7bb4fff55eb4b7a44d3a7b"
BASE = SD / "manifests/INT-20261226-007.json"
ART = BOOKS / "sd/artifacts"
LINEAGE = f"MIG-{KEY}"
GID = f"GUP-{LINEAGE}-r01"
GUP = ART / f"gup/{GID}.yaml"
CSV = ART / f"gup/{GID}.edges.csv"
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJ = ART / f"evidence/{KEY}/r01/projection.json"
REFINEMENT_NOTE = "Section 2.5 retains descriptive stat values in source. Represent abilities and attack riders separately."
EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")


def inputs():
    require(digest((ROOT / DEC).read_bytes()) == PIN, "Decision drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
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
    pids = scope.read_text().splitlines()
    require(pids == list(inv["units"]) == doc["mechanical_coverage"]["primary_passages"], "Scope")
    audit, ok = ma.scan(ROOT, "shadowdark", set(pids))
    require(ok and audit["snapshot"] == doc["mechanical_coverage"]["snapshot"], "Baseline")
    audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
    retrieval.verified_snapshot()
    return doc, pins, release, inv, audit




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
    require(len(result) == len(set(map(aid,result))) == 3232, "Duplicate or missing row")
    return result


def rebuild(graph, registry, supp):
    """Rebuild canonical nodes and registry degrees; verify exact 49 degree deltas and 842/1078 totals."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    meta = {r.values["id"]: r.values for r in registry.rows}
    require(len(old) == 830 and len(registry.rows) == 1078, (len(old), len(registry.rows)))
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
    require(set(after_nodes) == set(old) | {x["id"] for x in supp["canonical_migration"]["registered_activations"]} and len(after_nodes) == 842, ("Canonical node set drift", len(after_nodes)))
    require("item_house_ale" not in after_nodes, "item_house_ale must remain at degree 0")
    graph.nodes = [after_nodes[n["id"]] for n in rebuilt]

    for act in supp["canonical_migration"]["registered_activations"]:
        old[act["id"]] = dict(degree=0, core_degree=0, roles="")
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
    require(len(expected_deltas) == 49 and {k: v["delta"] for k, v in deltas.items()} == expected_deltas, (deltas, expected_deltas))

    for entry in registry.rows:
        nid = entry.values["id"]
        if nid in after_nodes:
            entry.values["degree"] = str(after_nodes[nid]["degree"])
            entry.values["roles"] = after_nodes[nid]["roles"]
        else:
            entry.values["degree"] = "0"
            entry.values["roles"] = ""
    return dict(sorted(deltas.items()))



SUPPORT = (32,144,708,736,791,871,999,1035,1468,1851,1852,1856,2922,2923,2938)
# Positive references are CSV row numbers. Preserve existing Focus at L1846.
LOCATORS = {
    6:1,16:2,17:3,18:4,19:4,20:5,21:6,22:7,23:8,24:9,25:10,26:11,27:12,
    43:13,44:14,45:14,46:(15,17),47:16,48:18,49:19,50:(20,21),51:22,52:23,53:24,
    54:25,55:26,56:(27,28),57:29,58:31,59:30,60:31,61:32,62:(33,34),63:35,
    64:36,65:(37,39),66:38,67:40,68:41,69:(42,43),70:44,71:45,72:46,73:47,
    74:(48,49),75:50,76:51,77:52,83:53,93:(54,56),94:55,95:57,
    110:(58,61),111:(59,62),112:60,113:63,114:64,115:65,122:66,124:67,125:68,
    135:69,136:(70,71),137:72,138:73,140:76,141:74,142:75,143:77,144:78,145:79,146:80,
    147:81,148:81,149:82,150:83,151:84,152:85,153:86,154:88,155:87,156:89,157:91,
    158:90,159:90,160:90,161:90,162:(92,94),163:93,164:95,165:96,166:97,167:98,
    168:99,169:100,170:101,188:(102,105),189:(103,106),190:107,191:104,192:108,193:109,
    209:111,210:110,211:112,212:113,228:114,229:115,230:117,231:116,232:118,
    247:(119,120,121),248:119,249:120,250:121,256:122,267:123,268:124,269:125,270:126,
    271:127,272:128,273:129,274:130,275:(129,130),276:131,277:132,278:(133,135),279:134,
    280:136,282:137,283:137,284:138,285:137,286:139,287:139,288:(140,141),289:142,
    290:143,291:144,292:145,293:144,299:146,309:147,310:148,311:149,312:150,313:151,
    314:152,315:153,316:154,317:154,318:(155,156),319:157,320:158,321:159,322:160,323:159,
    339:(161,162),340:163,341:164,342:165,343:(166,167),344:168,345:170,346:169,
    347:171,348:(172,173),349:174,350:175,351:176,352:(177,178),353:179,354:-1846,
    355:180,356:(181,182),371:184,372:183,387:186,388:185,395:187,405:(188,190),406:189,407:191,
}
LOCATORS = {n:(x,) if isinstance(x,int) else x for n,x in LOCATORS.items()}


def coverage(edges, links, inventory):
    findings, tests = [], []
    for pid, units in inventory["units"].items():
        for unit in units:
            n = int(unit["id"][2:])
            refs = []
            bases = []
            for k in LOCATORS.get(n, ()):
                row = edges[3040+k if k>0 else -k-2]
                ref = aid(row)
                require(links[ref]["passage_id"] == pid, (pid,k))
                refs.append(ref)
                bases.append(row["aspect"]+" "+row["condition"])
                tests.append(dict(id=unit["id"]+"-"+str(k),passage_id=pid,remove=row["source_id"],
                                  affected=row["target_id"], references=[ref]))
            entry = dict(source_ref=pid, effect=unit["effect"], analyst_finding_ids=[unit["id"]],
                         source_lines=unit["lines"])
            findings.append(entry)
            if refs:
                entry.update(disposition="represented", references=refs, basis=" and ".join(bases))
            else:
                reason, basis = "out_of_scope", "Local stat or narrative detail under sections 1 and 2.5."
                if unit["effect"] in ("Description","Heading","Quotation"):
                    reason, basis = "nonmechanical", "Heading or introductory description."
                elif n in (281,):
                    reason, basis = "numeric", "Frequency, dimension or local duration under Q3."
                elif unit["lines"][0] >= 13 or unit["effect"]=="Water breathing":
                    basis = "No separate procedure under Q2 or Q3: "+unit["effect"]
                entry.update(disposition="excluded", exclusion_reason=reason, basis=basis)
    scoped = {k for k,r in links.items() if r["passage_id"] in inventory["units"]}
    require({t["references"][0] for t in tests} == scoped, "Missing scoped dependency")
    return findings, tests


def validate_monsters(changes):
    rows = [x["row"] for x in changes]
    require(len(rows)==191 and len(set(map(aid,rows)))==191, "Missing dependencies")
    require([r["condition"].split()[-1] for r in rows if r["aspect"]=="regeneration prevention"
             and r["source_id"]=="monster_troll_frost"]==["acid"], "Frost cautery drift")
    require([r["condition"].split()[-1] for r in rows if r["aspect"]=="regeneration prevention"
             and r["source_id"]=="monster_troll"]==["fire","acid"], "Cautery drift")
    require(len([r for r in rows if r["aspect"]=="stake restriction" and "wooden stake" in r["condition"]
                 and "Tal-Yool" not in r["condition"]])==2, "Stake drift")
    require(rows[73]["source_id"]=="spell_wish" and rows[75]["target_id"]=="rule_death"
            and "permanent" in rows[75]["aspect"], "Permanent death drift")


def activation(doc, registry):
    spec = doc["canonical_migration"]
    acts = spec["registered_activations"]
    meta = {r.values["id"]:r.values for r in registry.rows}
    names = ["monster_"+p.split(":")[-1].replace("-","_") for p in doc["mechanical_coverage"]["primary_passages"]]
    active = {"monster_vampire","monster_vampire_spawn","monster_wolf_dire","monster_viperian_wizard"}
    names = [k for k in names if k not in active] + ["monster_snake_cobra"]
    require([x["id"] for x in acts]==names and len(set(names))==12, "Activation order")
    result = []
    for act in acts:
        nid = act["id"]
        cur = meta[nid]
        refs = [x["assertion_id"] for x in spec["additions"]
                if nid in (x["row"]["source_id"],x["row"]["target_id"])]
        require(dict(cur)=={k:act[k] for k in cur} and cur["degree"]=="0" and not cur["roles"]
                and cur["kind"]=="monster" and act["baseline_registry_degree"]==0
                and refs and act["edges_depending_on_it"]==refs, "Activation drift")
        result.append(dict({k:act[k] for k in ("id","label","kind","subtype","baseline_registry_degree","edges_depending_on_it")},
                           why_needed="Trace the operative abilities of "+act["label"]+"."))
    return result


def verify_semantics_and_unrestricted_retrieval(supp, edges, links_list, evidence_records, all_passages):
    by_aid = {aid(row):row for row in edges}
    spec = supp["canonical_migration"]
    changes = spec["updates"]+spec["additions"]
    require(all(by_aid.get(r["assertion_id"]) == r["row"] for r in changes), "Patch drift")
    require(not any(r["previous_assertion_id"] in by_aid for r in spec["updates"]), "Retired assertion")
    validate_monsters(changes)
    scope_refs = {r["assertion_id"] for r in links_list
                  if r.get("passage_id") in supp["mechanical_coverage"]["primary_passages"]}
    require(len(scope_refs)==192, "Missing abilities")
    require(edges[142]["source_id"]=="cbt_damage_roll" and edges[142]["target_id"]=="rule_damage",
            "Damage path")
    scope_refs.update(aid(edges[line-2]) for line in SUPPORT)
    endpoints = sorted({by_aid[ref][k] for ref in scope_refs for k in ("source_id","target_id")})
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
                for ref in scope_refs:
                    require(ref not in got, (nid, combo, ref, "SD-only assertion leaked"))

    endpoint_checks = 0
    for combo in combos:
        sd_on = "SD" in combo
        for ref in scope_refs:
            e = by_aid[ref]
            for ep in (e["source_id"], e["target_id"]):
                got = scoped_cache[(ep, combo)]
                if sd_on:
                    require(ref in got, (combo, ref, ep))
                else:
                    require(ref not in got, (combo, ref, ep))
                endpoint_checks += 1

    require(endpoint_checks == 6210, endpoint_checks)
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
        counts["Assertion"] == 3232
        and counts["CITATION"] == 3232
        and counts["Entity"] == 842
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

    with TemporaryDirectory(prefix="sd0159-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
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

        require(stats["SD"]["total_edges"] == 2639 and len(links_list) == 3232, (stats["SD"], len(links_list)))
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
        require(ok and not audit["citation_failures"] and audit["assertions"] == 3232, "Staged mechanical_audit failed")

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
    acts = activation(doc, registry)
    graph.edges = replay(graph.edges, ops)
    degrees = rebuild(graph, registry, doc)
    hashes, stats, audit, publication, ev_count, sem_summary, importer_summary, findings, removal_tests = stage(
        graph, registry, release, ops, doc, inv)
    for pid, units in inv["units"].items():
        for unit in units:
            for k in LOCATORS.get(int(unit["id"][2:]), ()):
                if k < 0:
                    continue
                change = doc["canonical_migration"]["additions"][k-1]
                require(change["source_line"] in unit["lines"] and change["target_passage_id"]==pid, unit)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    return dict(gup_id=GID,lineage_id=LINEAGE,revision=1,supersedes=None,authority=[KEY],
        decision_inputs=[dict(id=KEY,path=str(DEC),checksum=PIN)], inputs=pins,baseline=str(BASE),
        registered_activations=acts, baseline_files=release,baseline_audit=snapshot,book_sources=sources,operations=ops,
        edge_csv_checksum=csv_fields(ops)["edge_csv_checksum"],affected_endpoints=degrees,
        projected_assertions=3232,preserved_assertions=3041, updates_count=0,ordinary_additions_count=191,
        pending_additions_count=0,removals_count=0,projected_nodes=842,
        projected_registry_rows=1078,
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
        canonical_rows_read=3041,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1078,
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
            reason="Verify all 191 operations against DEC-2026-0159 and reconcile independent blind findings.",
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
    """Run real adnd1e_integrator verify_bundle + bounded isolated activation replay on the 191 additions."""
    ops = projection["operations"]
    oi = ops["index"]
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    used_csv = csv_bytes if override_csv_bytes is None else override_csv_bytes

    with TemporaryDirectory(prefix="sd0159-e2e-") as td:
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
            node_registry_decisions=[], registered_activations_verified=projection["registered_activations"],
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
            node_operations=dict(count=0), registered_activations_verified=projection["registered_activations"],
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
        require(not verification.blocking_failures and all(c.passed for c in verification.checks), "Verification failed")
        p = CanonicalPaths(temp, "shadowdark")
        doc = yaml.safe_load((ROOT / DEC).read_bytes())
        reg = Registry.load(p.registry)
        acts = activation(doc, reg)
        require(acts == rdict["registered_activations_verified"] == manifest["registered_activations_verified"]
                == yaml.safe_load(gup_bytes)["node_changes"]["activate_registered"], "Monster activation drift")
        rows = list(csv.DictReader(io.StringIO(used_csv.decode())))
        require(rows == [r["row"] for r in doc["canonical_migration"]["additions"]], "Approved CSV drift")
        graph = CanonicalGraph.load(p)
        graph.edges = replay(graph.edges, dict(ops, rows=rows))
        rebuild(graph, reg, doc)
        reg.save(p.registry)
        graph.save(p)
        actual_hashes = {
            EDGE: digest(p.edges.read_bytes()),
            NODES: digest(p.nodes.read_bytes()),
            GRAPH_JSON: digest(p.graph_json.read_bytes()),
            REG: digest(p.registry.read_bytes()),
        }
        return verification, rows, actual_hashes



def verify_bundle_outputs(files, projection, tests):
    data = {f.path.relative_to(ROOT):f.content for f in files}
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    verdict, rows, actual_hashes = verify_integrator_e2e(data[GUP], data[CSV], data[REPORT], projection)
    require(
        all(c.passed for c in verdict.checks) and not verdict.blocking_failures,
        [(c.name, c.detail) for c in verdict.checks if not c.passed],
    )
    require(len(rows) == 191 and len(actual_hashes) == 4, "Incomplete activation replay")
    for rel, sha in actual_hashes.items():
        require(sha == projection["projected_files"][rel], ("Isolated activation replay hash mismatch", rel, sha, projection["projected_files"][rel]))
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
