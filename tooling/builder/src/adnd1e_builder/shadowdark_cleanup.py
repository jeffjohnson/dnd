"""Preview DEC-2026-0112/0113. Only --publish creates review artifacts."""
import argparse
import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import jsonschema
import yaml

from artifact_io import (Output, artifact_schemas, digest, json_bytes, publish,
                         validate_outputs, verify_inputs)
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import Degrees
from adnd1e_integrator.migration import read_plan
from shadowdark import retrieval, taxonomy
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_book_edges
from .cli import run_tests
from .compiler import TOOL_NAME, TOOL_VERSION
from .decision_migration import DecisionMigration, RowChange, to_gup, validation_report
from .emit import _dump, _rows_csv, preflight_create_only

ROOT = taxonomy.ROOT
BASE = ROOT / "rulesets/shadowdark"
BOOKS = ROOT / "books/shadowdark"
CANDIDATE = BOOKS / "sd/jsonl/candidates/sd-steward-intake/r01"
PINS = {"DEC-2026-0112": "0d446606c2fb25fead325618f00bd65249d672f565dbe3b6204237c73ed91307",
        taxonomy.DECISION: taxonomy.PIN}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def relative(path):
    return path.relative_to(ROOT).as_posix()


def inputs():
    pins, docs = {}, {}
    for key, checksum in PINS.items():
        path = BASE / f"escalations/decisions/{key}.yaml"
        raw = path.read_bytes()
        require(digest(raw) == "sha256:" + checksum, key)
        pins[relative(path)] = digest(raw)
        doc = docs[key] = yaml.safe_load(raw)
        for item in [*doc["evidence"], *doc["baseline"].values()]:
            require(pins.setdefault(item["path"], item["checksum"]) == item["checksum"], item)
        for item in doc.get("source_amendments", []):
            pins[item["path"]] = item["corrected"]
    for name in ("source", "book"):
        path = BASE / f"registries/{name}s.yaml"
        schema = ROOT / f"schemas/shadowdark/registries/{name}.schema.json"
        pins[relative(path)] = digest(path.read_bytes())
        jsonschema.validate(yaml.safe_load(path.read_bytes()), json.loads(schema.read_bytes()))
    conversion = CANDIDATE / "conversion.json"
    pins[relative(conversion)] = "sha256:0b32c3332f314e18c4fbe76682b31d52965b839dca4ebc575c5404de330323f5"
    pins[relative(CANDIDATE / "structure.json")] = "sha256:8a60a715c4359f7896dec05c9db2914b5ebe2b8238de759b95ce3b2294be94f7"
    pins[relative(CANDIDATE / "passages.jsonl")] = pins["books/shadowdark/sd/jsonl/passages.jsonl"]
    verify_inputs(ROOT, pins)
    return docs, pins


def project(docs):
    graph = CanonicalGraph.load(CanonicalPaths(ROOT, "shadowdark"))
    registry = Registry.load(BASE / "registries/nodes.csv")
    passages = {}
    for code in retrieval.BOOKS:
        path = BOOKS / code.lower() / "jsonl/passages.jsonl"
        for p in map(json.loads, path.read_text().splitlines()):
            passages[p["passage_id"]] = p
    updates = docs["DEC-2026-0112"]["canonical_migration"]["citation_updates"]
    ops = docs[taxonomy.DECISION]["canonical_migration"]["node_reclassifications"]
    for op in ops:
        p = passages[op["passage_id"]]
        require((op["page"], op["source_sha256"]) == (p["page_start"], p["source_sha256"]), op["id"])
        label = op["before"]["label"]
        if op["subtype"] in ("modifier", "monster_trait"):
            require(p["section"] == ("STAT MODIFIERS TABLE" if op["subtype"] == "modifier"
                                     else "DARK-ADAPTED"), label)
        else:
            require(label in p["bold_terms"], label)
    schemas = ROOT / "schemas/shadowdark/graph"
    validator = jsonschema.Draft202012Validator
    edge_schema = validator(json.loads((schemas / "edge.schema.json").read_bytes()))
    node_schema = validator(json.loads((schemas / "node-1.3.schema.json").read_bytes()))
    rows, identifiers = [], []
    for item in updates:
        line = item["line"]
        before, after = item["before"], item["after"]
        edge_schema.validate(after)
        delta = {k: (v, after[k]) for k, v in before.items() if v != after[k]}
        aid = compute_assertion_id("shadowdark", before)
        require(graph.edges[line-2] == before and delta and delta.keys() <= {"section", "page"}
                and aid == item["assertion_id"] == compute_assertion_id("shadowdark", after), line)
        rows.append(RowChange(line, line-2, "edge_field_update", delta, "DEC-2026-0112",
                              before, item["finding"]))
        graph.edges[line-2] = after
    require(len(rows) == 223 and sum(len(r.changes) for r in rows) == 434, "Citation totals")
    taxonomy.apply(graph.nodes, registry, ops)
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    general = json.loads((BASE / "registries/general_rules.json").read_bytes())
    result = invariants.check(graph.edges, graph.nodes, vocab.prefixes, set(general),
                              list(graph.edges[0]), vocab)
    require(not result.findings, result.findings[:3])
    degrees = Degrees(graph.edges, tier2_enabled=False)
    for n in graph.nodes:
        nid = n["id"]
        require([int(n[k]) for k in ("degree", "core_degree", "in_degree", "out_degree")] ==
                [degrees.degree(nid), degrees.core[nid], degrees.inbound[nid], degrees.outbound[nid]], nid)
    stats = {}
    with TemporaryDirectory() as tmp:
        paths = CanonicalPaths(Path(tmp), "shadowdark")
        graph.save(paths)
        registry_path = Path(tmp) / "nodes.csv"
        registry.save(registry_path)
        require(Registry.load(registry_path).rows == registry.rows, "Registry roundtrip")
        export = json.loads(paths.graph_json.read_bytes())
        for node in export["nodes"]:
            node_schema.validate(node)
        require(export == graph.to_graph_json() and export["meta"]["schema_version"] == "1.3"
                and CanonicalGraph.load(paths).nodes == graph.nodes
                and CanonicalGraph.load(paths).edges == graph.edges, "Export parity")
        for code in retrieval.BOOKS:
            links, report = link_book_edges(code.lower(), paths.edges,
                BOOKS / code.lower() / "jsonl/passages.jsonl", Path(tmp) / "links", Path(tmp) / "report")
            summary = report["summary"]
            require(not any(summary[k] for k in ("citation_defects", "source_conflicts", "unresolved_edges")), summary)
            stats[code] = summary
            identifiers.extend(r["assertion_id"] for r in links)
    require(len(set(identifiers)) == len(identifiers) == 1809, "Assertion coverage")
    evidence = retrieval.build_evidence(graph.edges, graph.node_labels(),
        [p for p in passages.values() if p["citation_code"] in retrieval.SHARED_BOOKS])
    require(len(evidence) == 41, "Shared evidence count")
    for nid in {e["source_node_id"] for e in evidence}:
        for books in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            answer = retrieval.lookup_tier(evidence, nid, books)
            require(answer["tier"] and not answer["conflicts"], nid)
    return rows, ops, dict(links=stats, evidence=len(evidence), assertion_ids=len(identifiers),
                           nodes=len(graph.nodes), semantic_warning="SD row 876 pending separate ruling")


def outputs(docs, pins, projection, tests):
    rows, ops, summary = projection
    files, companions = [], []
    for key, doc in docs.items():
        is_node = key == taxonomy.DECISION
        lineage = "MIG-" + key
        gid = "GUP-" + lineage + "-r01"
        out = BOOKS / "sd/artifacts/gup" / (gid + ".yaml")
        env = {k: doc[k] for k in ("ruleset_id", "book_id", "source_id", "packet_id",
                                   "constitution_version", "revision", "supersedes")}
        env.update(lineage_id=lineage, validation_report=f"build/reports/{gid}.validation.json")
        for prefix, name in (("canonical", "canonical_edges"), ("registry", "nodes_registry")):
            base = doc["baseline"][name]
            for field, attr in (("source", "path"), ("checksum", "checksum"), ("rows_read", "rows")):
                env[prefix+"_"+field] = base[attr]
        path = relative(BASE / f"escalations/decisions/{key}.yaml")
        plan = DecisionMigration(decisions=[key], decision_inputs=[dict(id=key, path=path, checksum=pins[path])],
                                 row_changes=[] if is_node else rows, field_migration=not is_node)
        plan.counts = dict(decisions=1, nodes_added=0, nodes_relabelled=0, nodes_replaced=0,
                           nodes_merged=0, retired_by_merge=0, endpoint_repoints=0, label_normalizations=0,
                           endpoint_labels_normalized=0, citation_corrections=0, rows_removed=0,
                           canonical_row_net_change=0, edge_field_updates=len(plan.row_changes),
                           fields_changed=sum(len(r.changes) for r in plan.row_changes))
        for item in doc["evidence"]:
            if item["role"] == "source_replay_input":
                lines = (ROOT / item["path"]).read_text().splitlines()
                p = json.loads(lines[0])
                plan.book_sources.append(dict(item, book_id=p["book_id"], source_id=p["source_id"],
                                              passages=len(lines)))
        provenance = {k: v for k, v in env.items() if k.startswith("registry_")}
        provenance.update(book_sources=plan.book_sources, conversion=relative(CANDIDATE / "conversion.json"),
                          conversion_checksum=pins[relative(CANDIDATE / "conversion.json")])
        components = {}
        if is_node:
            plan.counts["nodes_reclassified"] = len(ops)
            components["operation_model"] = "decision_migration_v4"
            companions.append(out.with_suffix(".edges.csv"))
        else:
            after = doc["canonical_migration"]["citation_updates"]
            csv_path = out.with_suffix(".edges.csv")
            payload = _rows_csv([a["after"] for a in after])
            require(list(csv.DictReader(io.StringIO(payload))) == [a["after"] for a in after], "CSV parity")
            files.append(Output(csv_path, payload.encode()))
            index = dict(additions=[], pending_additions=[], updates=[
                dict(csv_row=i, canonical_row=row.canonical_row, ref=compute_assertion_id("shadowdark", row.before),
                     changes={k: dict(canonical=v[0], patch=v[1]) for k, v in sorted(row.changes.items())})
                for i, row in enumerate(rows, 1)])
            components.update(edge_csv=relative(csv_path), edge_csv_checksum=digest(payload.encode()),
                edge_csv_rows=len(rows), operation_index_checksum=digest(json.dumps(index, sort_keys=True,
                    ensure_ascii=False, separators=(",", ":")).encode()),
                operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline")
        args = (plan, gid, env, dict(name=TOOL_NAME, version=TOOL_VERSION), tests)
        report = validation_report(*args)
        report.update(components, **provenance, joint_projection=summary)
        if is_node:
            report["direct_operations"] = {"node_reclassifications": len(ops)}
        data = json_bytes(report)
        files.append(Output(ROOT / env["validation_report"], data))
        env["validation_report_checksum"] = digest(data)
        gup = to_gup(*args)
        gup.update(components)
        gup["provenance"].update(provenance)
        gup["handoff"]["reason"] = ("38 node reclassifications" if is_node else "223 citation updates") + (
            ". Require corrected SD Validator sign-off before graph approval and joint integration.")
        if is_node:
            gup["node_changes"] = dict(reclassifications=ops)
            require(read_plan(gup).operation_count == len(ops), "Direct migration count")
        else:
            gup["operation_index"] = index
        files.append(Output(out, _dump(gup).encode(), artifact_schemas(ROOT, "gup", "shadowdark")))
        companions.extend(out.with_suffix(ext) for ext in (".pending.csv", ".blocked.csv", ".nodes.csv"))
    return files, companions


def check_published(docs, pins, projection):
    """Check the proposed bytes without granting independent review or writing output."""
    reports = [ROOT / f"build/reports/GUP-MIG-{key}-r01.validation.json" for key in docs]
    tests = json.loads(reports[0].read_bytes())["test_result"]
    require(tests["ran"] and tests["passed"] and tests["tests"] > tests["skipped"]
            and not (tests["failures"] or tests["errors"]), "Invalid Builder test record")
    files, companions = outputs(docs, pins, projection, tests)
    require(not any(path.exists() for path in companions), "Unexpected sidecar")
    for item in files:
        require(item.path.read_bytes() == item.content, f"Proposal drift at {item.path}")
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    verify_inputs(ROOT, pins)
    print("Both proposals reproduce exactly")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    docs, pins = inputs()
    projection = project(docs)
    print(json.dumps(projection[2], indent=2))
    if args.check:
        check_published(docs, pins, projection)
    if args.publish:
        tests = run_tests(ROOT / "tooling/builder/tests")
        require(tests.get("passed") and tests["tests"], tests)
        files, companions = outputs(docs, pins, projection, tests)
        preflight_create_only([o.path for o in files] + companions, "Shadowdark cleanup")
        print(publish(ROOT, files, companions=companions, expected_inputs=pins))


if __name__ == "__main__":
    main()
