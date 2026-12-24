"""Build the inseparable C05/G11 plans authorized by DEC-2026-0130."""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jsonschema
import yaml

from artifact_io import Output, artifact_schemas, digest, json_bytes, publish, validate_outputs, verify_inputs
from ingestion.review import verify_release
import mechanical_audit as ma
from adnd1e_integrator import invariants, migration, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import rebuild_nodes
from adnd1e_integrator.operations import read_operations
from shadowdark import retrieval
from shadowdark.jsonl import link_edges
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only
from .shadowdark_0122 import ROOT, SD, BOOKS, IDENTITY_REDIRECTS, IDENTITY_REDIRECTS_PIN, aid, require, validate_exports

KEY = "DEC-2026-0130"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:a2f8210c4b12ca049bb29fb85b48e0d903636843960fae578b734cdee3b2c3e5"
BASE = SD / "manifests/INT-20261223-002.json"
ART = BOOKS / "sd/artifacts"
PRIOR = [f"GUP-MIG-{KEY}-{kind}-r01" for kind in ("CSV", "DEL")]
IDS = [gid[:-1] + "2" for gid in PRIOR]
GUPS = [ART / f"gup/{gid}.yaml" for gid in IDS]
REPORTS = [Path(f"build/reports/{gid}.validation.json") for gid in IDS]
CSV = GUPS[0].with_suffix(".edges.csv")
JOINT = ART / f"evidence/{KEY}/r02/projection.json"
EDGE = str(SD / "canonical/edges_master.csv")
REG = str(SD / "registries/nodes.csv")
TEST = "tooling/tests/test_shadowdark_0130.py"


PRIOR_PINS = {
    "books/shadowdark/sd/artifacts/evidence/DEC-2026-0130/r01/projection.json":
        "sha256:c5cf50fd76657ef1e0f8479ad0179b39ef943afdd75ab644e1b86cac551c5a64",
    "books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0130-CSV-r01.edges.csv":
        "sha256:2366973ecb04892742890cad95221a0640eccac2a17d736291f963d4367acf32",
    "build/reports/GUP-MIG-DEC-2026-0130-CSV-r01.validation.json":
        "sha256:6b41ba95e352a8733af87baf663c98271b1b3124631a20a7b945b8a8e4bf7310",
    "books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0130-CSV-r01.yaml":
        "sha256:89a63299526d42a3ea318448af2127e93aa8981ba9b74e57098d86922382dc4f",
    "build/reports/GUP-MIG-DEC-2026-0130-DEL-r01.validation.json":
        "sha256:4d103aa54c21f04b3931bb7b83398df8740e5fbbd270ea89be779e89cd569deb",
    "books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0130-DEL-r01.yaml":
        "sha256:56328aeabd5b6d76053eb00af957ba4519c330586913e72c36846f5b193e597a",
}


def inputs():
    verify_inputs(ROOT, {str(DEC): PIN})
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    pins = {e["path"]: e["checksum"] for e in doc["evidence"]}
    pins.update(PRIOR_PINS)
    pins.update({str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    verify_inputs(ROOT, pins)
    release = json.loads((ROOT / BASE).read_bytes())["release"]
    require(set(release["data"]) == set(doc["affected_release_files"]) and len(release["data"]) == 13
            and all(pins[p] == h for p, h in release["data"].items()), "Release drift")
    require([c["initial_gup"] for c in doc["migration_scope"]["companions"]] == PRIOR, "Pair identity")
    for b in ("sd", "cs1", "cs3"):
        folder = BOOKS / b / "jsonl"
        v = folder / f"validations/{b}-steward-intake/r01.json"
        pins.setdefault(str(v), digest((ROOT / v).read_bytes()))
        if b == "sd":
            require(release["validator_release"] == dict(path=str(v), checksum=pins[str(v)]), "SD signature")
            # The signed historical Core conversion predates the current ingestion manifest.
            from adnd1e_integrator.release_cleanup import verify_historical_core
            verify_historical_core(ROOT)
            record = json.loads((ROOT / v).read_bytes())
        else:
            record = verify_release(ROOT, ROOT / v, pins[str(v)])
        require(record["passages"]["checksum"] == pins[str(folder / "passages.jsonl")], b)
        pins[record["passages"]["path"]] = record["passages"]["checksum"]
    for path in (str(BOOKS / "cs2/jsonl/passages.jsonl"), str(SD / "profiles/mechanical_aliases.json"),
                 str(Path(__file__).relative_to(ROOT)), TEST, "tooling/tests/test_shadowdark_0126.py",
                 "tooling/tests/test_shadowdark_remediation.py"):
        pins[path] = digest((ROOT / path).read_bytes())
    verify_inputs(ROOT, pins)
    mc = doc["mechanical_coverage"]
    inv = json.loads((ROOT / mc["analyst_inventory"]).read_bytes())
    scope = (ROOT / mc["scope_file"]).read_text().splitlines()
    require(scope == list(inv["units"]) and len(scope) == 4 and inv["role"] == "analyst", "Source scope")
    audit, _ = ma.scan(ROOT, "shadowdark", only=set(scope), blind=False)
    require(inv["source_snapshot"] == audit["source_snapshot"] and not audit["citation_failures"], "Source snapshot")
    for pid, findings in inv["units"].items():
        require({n for f in findings for n in f["lines"]} == set(audit["units"][pid]["source_lines"]), pid)
    return doc, pins, release["data"], inv, audit["snapshot"]


def plan(doc, edges):
    spec = doc["canonical_migration"]
    index = dict(updates=[], additions=[], pending_additions=[])
    edits, deletions, rows = [], [], []
    for i, op in enumerate(spec["citation_only_updates"], 1):
        line = op["csv_line"]
        before = edges[line-2]
        require(aid(before) == op["assertion_id"] and all(before[k] == v for k, v in op["before_citation"].items()), line)
        after = dict(before, **op["after_citation"])
        changes = {k: dict(canonical=before[k], patch=after[k]) for k in before if before[k] != after[k]}
        require(aid(after) == aid(before) and set(changes) == {"page", "section"}, line)
        entry = dict(csv_row=i, canonical_row=line, ref=aid(before), successor_ref=aid(after), changes=changes)
        index["updates"].append(entry)
        edits.append(dict(entry, before=before, after=after, authority=KEY))
        rows.append(after)
    addition, = spec["additions"]
    new = addition["row"]
    require(aid(new) == addition["assertion_id"] and aid(new) not in set(map(aid, edges)), "Addition collision")
    rows.append(new)
    index["additions"].append(dict(csv_row=5, ref=aid(new)))
    for op in spec["removals"]:
        line = op["csv_line"]
        before = edges[line-2]
        require(len(before) == 18 and aid(before) == op["assertion_id"]
                and all(before[k] == v for k, v in op.items() if k in before), line)
        deletions.append(dict(canonical_row=line, action="remove_exact_before_image", before=before,
                              authority=KEY, replacement_edge=None))
    return dict(index=index, rows=rows, updates=edits, removals=deletions)


def replay(edges, expected, index, rows, direct):
    require(index == expected["index"] and rows == expected["rows"] and direct["canonical_removals"] ==
            expected["removals"], "Operation drift")
    ops = read_operations(dict(operation_index=index), {}, len(rows))
    deleted = migration.read_plan(direct)
    require(not migration.check_before_images(deleted, edges) and not migration.check_declared_counts(
        deleted, direct.get("counts", {})), "Removal preconditions")
    require(ops.added_rows == [5] and [u.canonical_line for u in ops.updates] == [211, 1481, 194, 1411]
            and [r.canonical_row for r in deleted.removals] == [353, 478]
            and not (deleted.additions or deleted.replacements or deleted.repoints), "Operation sequence")
    out = list(edges)
    for u, e in zip(ops.updates, expected["updates"], strict=True):
        before = edges[u.canonical_index]
        require(before == e["before"] and aid(before) == u.ref, u.ref)
        after = dict(before)
        for k, diff in u.changes.items():
            require(before[k] == diff["canonical"], k)
            after[k] = diff["patch"]
        require(after == rows[u.csv_row-1] and aid(after) == u.ref, u.ref)
        out[u.canonical_index] = after
    out.append(rows[4])
    for r in reversed(deleted.removals):
        require(out[r.canonical_row-2] == r.before, r.canonical_row)
        del out[r.canonical_row-2]
    require(len(out) == len(set(map(aid, out))) == 1991, "Duplicate or incomplete result")
    return out


def rebuild(graph, registry, doc):
    old = {n["id"]: n for n in graph.nodes}
    rebuilt = rebuild_nodes(graph.edges, {i: r["label"] for i,r in old.items()},
                            {i: r["kind"] for i,r in old.items()}, {}, tier2_enabled=False)
    nodes = {n["id"]: dict(n, subtype=old[n["id"]]["subtype"]) for n in rebuilt}
    require(old.keys() == nodes.keys() and len(old) == 764 and len(registry.rows) == 1059, "Node identity")
    graph.nodes = [nodes[i] for i in old]
    changes = doc["canonical_migration"]["expected_registry_degree_changes"]
    for entry in registry.rows:
        r = entry.values
        i = r["id"]
        if i in changes:
            require(int(r["degree"]) == changes[i]["before"] and int(nodes[i]["degree"]) == changes[i]["after"], i)
            r["degree"] = nodes[i]["degree"]
        elif i in old:
            require(old[i] == nodes[i], i)
        require(int(r["degree"]) == int(nodes.get(i, {}).get("degree", 0)), i)
    return {i: dict(before=old[i], after=nodes[i]) for i in changes}


def direct_fields(operations):
    return dict(operation_model="decision_migration_v1", canonical_removals=operations["removals"],
                counts=dict(rows_removed=2, canonical_row_net_change=-2, nodes_added=0, decisions=1))


def stage(graph, registry, scope, release, operations):
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    rules = json.loads((ROOT / SD / "registries/general_rules.json").read_bytes())
    checks = invariants.check(graph.edges, graph.nodes, vocab.prefixes, set(rules), list(graph.edges[0]), vocab)
    invariants.check_derived_state(graph.edges, graph.nodes, {}, checks, tier2_enabled=False)
    require(not checks.findings, checks.findings[:4])
    overrides = [e for e in graph.edges if e["edge_type"] == "OVERRIDES"]
    require(len(overrides) == 7 and all(not e["general_rule_id"] and e["supersession_basis"] for e in overrides), "SD-013 drift")

    export = graph.to_graph_json()
    for key, name in [("nodes", "node-1.3"), ("edges", "edge")]:
        schema = jsonschema.Draft202012Validator(
            json.loads((ROOT / f"schemas/shadowdark/graph/{name}.schema.json").read_bytes())
        )
        for record in export[key]:
            schema.validate(record)

    link_records_by_aid = {}
    stats = {}
    with TemporaryDirectory() as tmp, patch.object(link_edges, "REPO_ROOT", Path(tmp)):
        stage_root = Path(tmp)
        stage_paths = CanonicalPaths(stage_root, "shadowdark")
        graph.save(stage_paths)
        stage_paths.registry.parent.mkdir(parents=True, exist_ok=True)
        registry.save(stage_paths.registry)
        require(Registry.load(stage_paths.registry).rows == registry.rows, "Registry parity")
        require(
            CanonicalGraph.load(stage_paths).to_graph_json()
            == export
            == json.loads(stage_paths.graph_json.read_bytes()),
            "Graph parity",
        )
        check_serialization(stage_paths.edges, operations)

        alias_dest = stage_root / SD / "profiles/mechanical_aliases.json"
        alias_dest.parent.mkdir(parents=True, exist_ok=True)
        alias_dest.write_bytes((ROOT / SD / "profiles/mechanical_aliases.json").read_bytes())
        for code in retrieval.BOOKS:
            src_folder = ROOT / BOOKS / code.lower() / "jsonl"
            dst_folder = stage_root / BOOKS / code.lower() / "jsonl"
            dst_folder.mkdir(parents=True, exist_ok=True)
            (dst_folder / "passages.jsonl").write_bytes((src_folder / "passages.jsonl").read_bytes())
            incoming_link = stage_root / BOOKS / code.lower() / "packets/incoming"
            incoming_link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(ROOT / BOOKS / code.lower() / "packets/incoming", incoming_link)

            linked, report = link_edges.link_book_edges(
                code.lower(),
                stage_paths.edges,
                dst_folder / "passages.jsonl",
                dst_folder / "edge_passage_links.jsonl",
                dst_folder / "edge_link_report.json",
                source_dir=ROOT / BOOKS / code.lower() / "packets/incoming",
            )
            summary = stats[code] = report["summary"]
            require(
                not any(
                    summary[k]
                    for k in ("citation_defects", "source_conflicts", "unresolved_edges", "semantic_warnings")
                ),
                summary,
            )
            for lnk in linked:
                link_records_by_aid[lnk["assertion_id"]] = lnk


        ev_path = stage_root / SD / "cross-book/assertion_evidence.jsonl"
        ev_path.parent.mkdir(parents=True, exist_ok=True)
        with (
            patch.object(retrieval, "ROOT", stage_root),
            patch.object(retrieval, "RULESET", stage_root / SD),
            patch.object(retrieval, "EVIDENCE", ev_path),
            patch.object(retrieval, "has_integrated_shared_duration", return_value=True),
            patch.object(retrieval, "has_integrated_table_split", return_value=True),
        ):
            snap_edges, evidence = retrieval._snapshot(include_shared_duration=True, require_post_split=True)
            require(snap_edges == graph.edges, "Staged snapshot edge drift")
            ev_path.write_text(retrieval._serialize(evidence), encoding="utf-8")
            ver_edges, ver_evidence = retrieval.verified_snapshot(
                ev_path, include_shared_duration=True, require_post_split=True
            )
            require(ver_edges == graph.edges and ver_evidence == evidence, "Staged verified_snapshot mismatch")
        _, current = retrieval.verified_snapshot()
        def unbound(entries):
            return [{k: v for k, v in e.items() if k != "snapshot_sha256"} for e in entries]
        require(len(evidence) == 45 and unbound(evidence) == unbound(current), "Evidence drift")
        require(len(link_records_by_aid) == len(graph.edges), "Incomplete links")
        audit, _ = ma.scan(stage_root, "shadowdark", only=set(scope), blind=False)
        require(not audit["citation_failures"], "Projected citation failure")
        hashes = {p: digest((stage_root / p).read_bytes()) for p in release}
        return hashes, stats, audit, link_records_by_aid, evidence[0]["snapshot_sha256"]


def check_serialization(path, ops):
    original = (ROOT / EDGE).read_bytes().splitlines(keepends=True)
    require(len(original) == 1993, "Line count")
    for change in ops["updates"]:
        original[change["canonical_row"]-1] = _rows_csv([change["after"]]).encode().splitlines(keepends=True)[1]
    original.append(_rows_csv([ops["rows"][-1]]).encode().splitlines(keepends=True)[1])
    for rec in reversed(ops["removals"]):
        del original[rec["canonical_row"]-1]
    require(b"".join(original) == path.read_bytes(), "Baseline row bytes changed")


def coverage(doc, inv, baseline, audit, links, lookup):
    spec = doc["canonical_migration"]
    active = set(links)
    removed = {op["assertion_id"] for op in spec["removals"]}
    require(active.isdisjoint(removed), "Unsupported classification survived")
    tests, findings = [], []
    for op in spec["citation_only_updates"] + spec["additions"]:
        key = op["assertion_id"]
        link = links[key]
        require(link["match_status"] == "exact_page_section" and link["passage_id"] == op["target_passage_id"], op)
    followups = {fid for item in doc["out_of_scope_followups"] for fid in
                 item.get("finding_ids", [item.get("finding_id")]) if fid}
    followups.add("a_armor_table_standard_rows")
    for pid, fs in inv["units"].items():
        for f in fs:
            fid, effect = f["id"], f["effect"]
            reason = None
            if fid in followups:
                reason = "out_of_scope"
            elif effect.startswith(("numeric:", "nonmechanical:")):
                reason = effect.split(":")[0]
            elif "g11_invalid" in fid:
                reason = "mention_only"
            entry = dict(finding_id=fid, source_ref=pid, source_id=lookup[pid]["source_id"], effect=effect,
                         lines=f["lines"], basis=f"{KEY} — {effect}")
            if reason:
                entry.update(disposition="excluded", reason=reason)
                if "g11_invalid" in fid:
                    line = int(re.search(r"L(\d+)", effect)[1])
                    key = aid(baseline[line-2])
                    require(key in removed, key)
                    tests.append(dict(analyst_finding=fid, removed_assertion=key, canonical_row=line,
                                      impact="Unsupported gear classification absent in projection."))
                findings.append(entry)
                continue
            lines = [int(x) for x in re.findall(r"L(\d+)", effect)]
            if fid == "a_witch_spells_known_table_rows":
                lines = [1915, 1916, 1917]
            refs = [aid(baseline[n-2]) for n in lines]
            if fid == "a_campfire_light_source_supported":
                refs = [spec["additions"][0]["assertion_id"]]
            require(refs and set(refs) <= active, fid)
            entry.update(references=refs, disposition="proposed" if fid.endswith(("_c05", "_supported")) else "represented")
            for i, key in enumerate(refs):
                path = [key]
                if fid == "a_witch_crit_fail_mishap":
                    route = [1481, 1040, 781 + i%2] + ([lines[i]] if i >= 2 else [])
                    path = [aid(baseline[n-2]) for n in route]
                require(path[0] in audit["units"][pid]["selected"] and set(path) <= active, fid)
                require(not set(path) <= active - {key}, fid)
                tests.append(dict(analyst_finding=fid, source_ref=pid, remove_assertion=key,
                                  selected_passage=links[key]["passage_id"], references=path, impact=effect))
            findings.append(entry)
    require(len(findings) == len({r["finding_id"] for r in findings}) == 61, "Incomplete inventory")
    return findings, tests


def project():
    doc, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, baseline)
    direct = dict(authority=[KEY], **direct_fields(ops))
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"], direct)
    degrees = rebuild(graph, registry, doc)
    hashes, stats, audit, links, publication = stage(graph, registry, inv["units"], release, ops)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    # The scanner collects node hits from sets. Order only the presentation, never the findings.
    audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
    initial = json.loads((ROOT / ART / f"evidence/{KEY}/r01/projection.json").read_bytes())
    require(initial["candidate_review"] == audit and initial["operations"] == ops
            and initial["projected_files"] == hashes, "Serialization correction changed the migration")
    findings, tests = coverage(doc, inv, baseline, audit, links, lookup)
    verify_inputs(ROOT, pins)
    return dict(gup_ids=IDS, decision_input=dict(id=KEY, path=str(DEC), checksum=PIN), inputs=pins,
                baseline=str(BASE), baseline_files=release, baseline_audit=snapshot, book_sources=sources,
                operations=ops, edge_csv_checksum=digest(_rows_csv(ops["rows"]).encode()),
                execution_order=[211, 1481, 194, 1411, "append", 478, 353], affected_endpoints=degrees,
                projected_assertions=1991, preserved_assertions=1986, projected_nodes=764, projected_registry=1059,
                projected_files=hashes, projected_publication=publication, links=stats,
                candidate_review=audit, analyst_evidence=doc["mechanical_coverage"], mechanical_coverage=findings,
                expected_removal_tests=tests, deferred_to_analyst=doc["out_of_scope_followups"])


def csv_fields(ops):
    index = ops["index"]
    changes = [dict(canonical_row=r["canonical_row"], before=r["before"], after=r["after"],
                    kind="citation_only", authority=KEY, touches_assertion_identity=False, assertion_id=r["ref"],
                    changes={k: {"from": c["canonical"], "to": c["patch"]} for k,c in r["changes"].items()})
               for r in ops["updates"]]
    return dict(edge_csv=str(CSV), edge_csv_checksum=digest(_rows_csv(ops["rows"]).encode()), edge_csv_rows=5,
                operation_index=index, operation_index_checksum=digest(json.dumps(
                    index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()),
                operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
                canonical_changes=changes,
                edge_changes=dict(updates=[dict(e, after=ops["rows"][e["csv_row"]-1]) for e in index["updates"]],
                                  additions=[dict(ops["rows"][4], ref=index["additions"][0]["ref"])],
                                  removals=[], pending_additions=[]),
                counts=dict(additions=1, updates=4, rows_removed=0, edge_field_updates=8,
                            canonical_row_net_change=1, decisions=1, nodes_added=0))


def outputs(projection, tests):
    require(tests["ran"] and tests["passed"] and tests["tests"] > tests["skipped"]
            and not tests["errors"] and not tests["failures"], "Builder suite failed")
    ops, pins = projection["operations"], projection["inputs"]
    evidence = json_bytes(projection)
    joint = dict(path=str(JOINT), checksum=digest(evidence))
    env = dict(schema_version="1.0", ruleset_id="shadowdark", book_id="sd", source_id="sd-steward-intake",
               packet_id="cross-packet", constitution_version="1.9", revision=2)
    prov = dict(builder_tool=TOOL_NAME, builder_version=TOOL_VERSION, test_result=tests,
                decision_inputs=[projection["decision_input"]], integrated_baseline=str(BASE),
                integrated_baseline_checksum=pins[str(BASE)], canonical_source=EDGE,
                canonical_checksum=pins[EDGE], canonical_rows_read=1992, registry_source=REG,
                registry_checksum=pins[REG], registry_rows_read=1059, book_sources=projection["book_sources"],
                identity_redirects_source=str(IDENTITY_REDIRECTS), identity_redirects_checksum=IDENTITY_REDIRECTS_PIN)
    files = [Output(ROOT / JOINT, evidence), Output(ROOT / CSV, _rows_csv(ops["rows"]).encode())]
    for i, gid in enumerate(IDS):
        common = dict(**env, supersedes=PRIOR[i], companion_id=IDS[1-i], joint_projection=joint, standalone_release=False)
        fields = csv_fields(ops) if i == 0 else direct_fields(ops)
        report = json_bytes(dict(**common, gup_id=gid, test_result=tests, findings=[], inputs=pins,
                                 input_provenance=prov, projected_files=projection["projected_files"],
                                 candidate_snapshot=projection["candidate_review"]["snapshot"],
                                 validation_summary=dict(errors=0, warnings=0), **fields))
        gup = dict(**common, id=gid, artifact_kind="decision_migration", status="proposed",
                   lineage_id=gid[4:-4], authority=[KEY], provenance=prov, approval_ready=True,
                   validation_report=str(REPORTS[i]), validation_report_checksum=digest(report),
                   validation_summary=dict(errors=0, warnings=0), findings=[], unresolved_escalations=[],
                   node_changes=dict(additions_proposed=[], relabels=[], replacements=[]),
                   mechanical_coverage=projection["mechanical_coverage"], mechanical_coverage_evidence=joint,
                   handoff=dict(next_role="reviewer", readiness="ready", blocking_ids=[],
                                reason="Review both companions together and pin both bundles. No standalone release."))
        gup.update(canonical_changes=[], canonical_removals=[])
        gup.update(fields)
        files.extend([Output(ROOT / REPORTS[i], report),
                      Output(ROOT / GUPS[i], _dump(gup).encode(), artifact_schemas(ROOT, "gup", "shadowdark"))])
    return files


def verify_pair(files, projection, tests):
    require(len(files) == 6, "Incomplete pair")
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == {JOINT, CSV, *REPORTS, *GUPS}, "Component paths")
    csv_plan, direct = [yaml.safe_load(data[path]) for path in GUPS]
    require(csv_plan["id"] == IDS[0] and direct["id"] == IDS[1] and "operation_model" not in csv_plan
            and "edge_csv" not in direct and "operation_index" not in direct, "Plan shapes")
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum")
    rows = list(csv.DictReader(io.StringIO(data[CSV].decode())))
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph = CanonicalGraph.load(paths)
    expected = plan(yaml.safe_load((ROOT / DEC).read_bytes()), graph.edges)
    require(expected == projection["operations"], "Decision mismatch")
    graph.edges = replay(graph.edges, expected, csv_plan["operation_index"], rows, direct)
    with TemporaryDirectory() as tmp:
        paths = CanonicalPaths(Path(tmp), "shadowdark")
        graph.save(paths)
        require(digest(paths.edges.read_bytes()) == projection["projected_files"][EDGE], "Replay mismatch")
    for f in outputs(projection, tests):
        require(f.content == data[f.path.relative_to(ROOT)], f"Changed component {f.path}")


def finish(projection, tests, create=False):
    files = outputs(projection, tests)
    verify_pair(files, projection, tests)
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    forbidden = [ROOT / g.with_suffix(s) for g in GUPS for s in
                 (".pending.csv", ".nodes.csv", ".blocked.csv", ".edges.csv") if g.with_suffix(s) != CSV]
    if create:
        preflight_create_only([f.path for f in files] + forbidden, KEY)
        publish(ROOT, files, companions=forbidden, expected_inputs=projection["inputs"])
    require(not any(p.exists() for p in forbidden), "Unexpected component")
    for f in files:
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
