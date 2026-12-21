"""Build the bounded additive Luck Token migration. Never writes canonical data."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import jsonschema
import yaml
from artifact_io import (Output, artifact_schemas, digest, json_bytes, publish,
                         validate_outputs, verify_inputs)
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import rebuild_nodes
from adnd1e_integrator.operations import read_operations
from shadowdark import retrieval
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_book_edges
import validate_passages
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only

ROOT = Path(__file__).resolve().parents[4]
SD = Path("rulesets/shadowdark")
BOOKS = Path("books/shadowdark")
KEY = "DEC-2026-0115"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:cb9da0e0bbf7b194cdf001bef6362c7c1d5d0088576fa88715d255d620011a41"
BASE = SD / "manifests/INT-20261220-002.json"
GID = f"GUP-MIG-{KEY}-r01"
GUP = BOOKS / f"sd/artifacts/gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
TOKEN = "rule_luck_token"
ROLL = "rule_rolling_the_dice"
TRANSFER = "rule_luck_token_transfer"
NEW = {ROLL: "Rolling the Dice", TRANSFER: "Luck Token Transfer",
       "rule_pipe_organ_vault": "Pipe Organ Vault", "rule_stalactite_cavern": "Stalactite Cavern",
       "rule_shrine_to_mugdulblub": "Shrine to Mugdulblub"}
ACTIVATE = {"monster_angel_seraph", "monster_oracle"}

# One source locus per effect. The three room IDs denote the specific award
# procedures, never geography. Numeric details stay in their passages.
# book, section, actor, aspect, applicability, authored polarity
EFFECTS = [
    ("SD", "BLESS", "spell_bless", "token grant", "on touching a creature", "improves"),
    ("SD", "ANGEL, SERAPH", "monster_angel_seraph", "bless grant", "using Bless on a touched target", "improves"),
    ("SD", "LUCK TOKENS", ROLL, "personal reroll", "spend after own roll and keep new result", "governs"),
    ("SD", "LUCK TOKENS", TRANSFER, "voluntary transfer", "holder gives token to a companion", "enables"),
    ("SD", "PULP MODE", ROLL, "forced GM reroll", "spend to force GM reroll in Pulp Mode", "governs"),
    ("CS1", "3. PIPE ORGAN VAULT", "rule_pipe_organ_vault", "token reward", "first grave or unholy dirge per character", "improves"),
    ("CS1", "13. STALACTITE CAVERN", "rule_stalactite_cavern", "token reward", "on hitting marked stalactite", "improves"),
    ("CS1", "28. SHRINE TO MUGDULBLUB", "rule_shrine_to_mugdulblub", "token reward", "faithful touches shrine", "improves"),
    ("CS3", "SEA WOLF CLASS", "abil_old_gods", "token grant", "Freya chosen and no token held", "improves"),
    ("CS3", "SEA WOLF CLASS", "abil_old_gods", "token roll bonus", "while aligned with Freya on token use", "improves"),
    ("CS3", "SEER CLASS", "abil_omen", "token grant", "successful Omen check subject to token cap", "improves"),
    ("CS3", "SEER CLASS", "abil_destined", "token roll bonus", "whenever using a token", "improves"),
    ("CS3", "FATE", "spell_fate", "token loss", "target loses held tokens", "worsens"),
    ("CS3", "TRANCE", "spell_trance", "token grant", "touch another humanoid subject to token cap", "improves"),
    ("CS3", "ORACLE", "monster_oracle", "fate grant", "Fate grants target a token", "improves"),
    ("CS3", "ORACLE", "monster_oracle", "fate loss", "Fate removes a token from target", "worsens"),
]


def require(ok, message):
    if not ok:
        raise ValueError(str(message))


def aid(row):
    return compute_assertion_id("shadowdark", row)


def inputs():
    pins = {str(DEC): PIN}
    verify_inputs(ROOT, pins)
    doc = yaml.safe_load((ROOT/DEC).read_bytes())
    pins.update({e["path"]: e["checksum"] for e in doc["evidence"]})
    verify_inputs(ROOT, pins)
    release = json.loads((ROOT/BASE).read_bytes())["release"]
    pins.update(release["data"])
    pins[release["validator_release"]["path"]] = release["validator_release"]["checksum"]
    for p in (SD/"governance/constitution.md", SD/"ruleset.yaml", SD/"registries/sources.yaml",
              SD/"registries/books.yaml", Path("schemas/shadowdark/graph/gup.schema.json")):
        pins[str(p)] = digest((ROOT/p).read_bytes())
    verify_inputs(ROOT, pins)
    require(yaml.safe_load((ROOT/SD/"ruleset.yaml").read_bytes())["constitution_version"] == "1.9", "Wrong version")
    retrieval.verified_snapshot()
    sources, passages = [], {}
    for code in retrieval.BOOKS:
        folder = BOOKS/code.lower()
        path = folder/"jsonl/passages.jsonl"
        errors = validate_passages.validate_jsonl(ROOT/path, source_dir=ROOT/folder/"packets/incoming")
        require(not errors, errors[:2])
        rows = [json.loads(line) for line in (ROOT/path).read_bytes().splitlines()]
        sources.append(dict(path=str(path), checksum=pins[str(path)], book_id=code.lower(),
                            source_id=rows[0]["source_id"], passages=len(rows)))
        for p in rows:
            require(p["citation_code"] == code and p["ruleset_id"] == "shadowdark", p["passage_id"])
            if "luck token" in p["text"].lower() and p["unit_type"] != "front_matter":
                k = (code, p["section"])
                require(k not in passages, k)
                passages[k] = p
    require(len(passages) == 20, "Reassess token scope")
    return pins, sources, passages


def plan(graph, registry, passages):
    labels = graph.node_labels()
    original = set(labels)
    registered = {r.values["id"]: r.values for r in registry.rows}
    require(not set(NEW) & (original | set(registered)), "Registration collision")
    require(ACTIVATE <= registered.keys() - original, "Creature identity drift")
    labels.update({k: registered[k]["label"] for k in ACTIVATE})
    labels.update(NEW)
    rows = []
    for code, section, actor, aspect, condition, polarity in EFFECTS:
        p = passages[code, section]
        src, dst = (TOKEN, actor) if actor in (ROLL, TRANSFER) else (actor, TOKEN)
        rows.append(dict(source_id=src, source_label=labels[src],
                         edge_type="GATES" if actor == TRANSFER else "MODIFIES",
                         target_id=dst, target_label=labels[dst], aspect=aspect, condition=condition,
                         polarity=polarity, polarity_basis="derived" if actor == TRANSFER else "read",
                         book=code, page=str(p["page_start"]), section=section, evidence="explicit_rule",
                         **{"pass": "1"}, status="optional" if p["is_optional"] or code != "SD" else "core",
                         supersession_basis="", general_rule_id="", review_flag=""))
    require(len(set(map(aid, graph.edges+rows))) == 1809+len(rows), "Duplicate assertion")
    rows.sort(key=lambda r: bool({r["source_id"],r["target_id"]} & NEW.keys()))
    index = dict(additions=[], pending_additions=[], updates=[])
    for i, r in enumerate(rows, 1):
        pending = {r["source_id"], r["target_id"]} & NEW.keys()
        index["pending_additions" if pending else "additions"].append(dict(csv_row=i, ref=aid(r)))
    require(read_operations({"operation_index": index}, {}, len(rows)).added_rows == list(range(1,len(rows)+1)),
            "Application order mismatch")
    return rows, index


def project():
    pins, sources, passages = inputs()
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    rows, index = plan(graph, registry, passages)
    old = {n["id"]: n for n in graph.nodes}
    for nid, label in NEW.items():
        registry.add(dict(id=nid, label=label, kind="rule", degree="0"))
    meta = {r.values["id"]: r.values for r in registry.rows}
    meta.update(old)
    graph.edges.extend(rows)
    rebuilt = rebuild_nodes(graph.edges, {i:r["label"] for i,r in meta.items()},
                            {i:r["kind"] for i,r in meta.items()}, {}, tier2_enabled=False)
    nodes = {n["id"]: dict(n, subtype=meta[n["id"]]["subtype"]) for n in rebuilt}
    require(nodes.keys() == old.keys() | NEW.keys() | ACTIVATE, "Unexpected nodes")
    graph.nodes = [nodes[i] for i in list(old)+sorted(nodes.keys()-old.keys())]
    touched = {e[k] for e in rows for k in ("source_id","target_id")}
    for r in registry.rows:
        nid = r.values["id"]
        if nid in touched:
            r.values["degree"] = nodes[nid]["degree"]
    require(all(old[i] == nodes[i] for i in old.keys()-touched), "Unrelated node changed")
    vocab = vocabulary.load_vocabulary(ROOT,"shadowdark")
    rules = json.loads((ROOT/SD/"registries/general_rules.json").read_bytes())
    checks = invariants.check(graph.edges, graph.nodes, vocab.prefixes, set(rules), list(graph.edges[0]), vocab)
    invariants.check_derived_state(graph.edges, graph.nodes, {}, checks, tier2_enabled=False)
    require(not checks.findings, checks.findings[:4])
    export = graph.to_graph_json()
    for key, name in [("nodes","node-1.3"),("edges","edge")]:
        schema = jsonschema.Draft202012Validator(json.loads((ROOT/f"schemas/shadowdark/graph/{name}.schema.json").read_bytes()))
        for record in export[key]:
            schema.validate(record)
    links, stats = {}, {}
    with TemporaryDirectory() as tmp:
        stage = CanonicalPaths(Path(tmp), "shadowdark")
        graph.save(stage)
        registry.save(Path(tmp)/"registry.csv")
        require(Registry.load(Path(tmp)/"registry.csv").rows == registry.rows, "Registry parity")
        require(CanonicalGraph.load(stage).to_graph_json() == export == json.loads(stage.graph_json.read_bytes()), "Graph parity")
        for code in retrieval.BOOKS:
            folder = ROOT/BOOKS/code.lower()/"jsonl"
            linked, report = link_book_edges(code.lower(), stage.edges, folder/"passages.jsonl",
                                             Path(tmp)/"links.jsonl", Path(tmp)/"report.json")
            summary = stats[code] = report["summary"]
            require(not any(summary[k] for k in ("citation_defects","source_conflicts","unresolved_edges","semantic_warnings")), summary)
            links.update({l["assertion_id"]: l["passage_id"] for l in linked})
    require(len(links) == len(graph.edges), "Missing projected links")
    shared = [json.loads(s) for book in sorted(retrieval.SHARED_BOOKS)
              for s in (ROOT/BOOKS/book.lower()/"jsonl/passages.jsonl").read_bytes().splitlines()]
    evidence = retrieval.build_evidence(graph.edges, graph.node_labels(), shared)
    require(len(evidence) == 41 and all(r["role"] == "support" for r in evidence), "Evidence drift")
    spells = {r["source_node_id"] for r in evidence}
    require(len(spells) == 10, "Shared spell count")
    for spell in spells:
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            answer = retrieval.lookup_tier(evidence, spell, scope)
            require(not answer["conflicts"] and {s["book"] for s in answer["support"]} == scope, spell)
    coverage = []
    for i, r in enumerate(graph.edges):
        if TOKEN not in (r["source_id"],r["target_id"]):
            continue
        p = passages[r["book"],r["section"]]
        require(links[aid(r)] == p["passage_id"], r)
        coverage.append(dict(source_ref=p["passage_id"], source_id=p["source_id"], page=r["page"],
            effect=r["aspect"], disposition="proposed" if i>=1809 else "represented",
            references=[aid(r)], basis=f"{r['source_label']} {r['edge_type']} {r['target_label']} ({r['condition'] or r['aspect']})"))
    require({c["source_ref"] for c in coverage} == {p["passage_id"] for p in passages.values()}, "Coverage gap")
    verify_inputs(ROOT,pins)
    return rows, index, coverage, dict(inputs=pins, book_sources=sources, links=stats,
        shared_evidence=len(evidence), tier_checks=3*len(spells),
        preserved_assertions=1809, projected_assertions=len(graph.edges), projected_nodes=len(nodes),
        projected_registry=len(registry.rows),
        touched_nodes={i:{"before":old.get(i),"after":nodes[i]} for i in sorted(touched)})


def outputs(projection, tests):
    rows, index, coverage, summary = projection
    require(tests["ran"] and tests["passed"] and tests["tests"] > tests["skipped"]
            and not tests["errors"] and not tests["failures"], tests)
    pins = summary["inputs"]
    edges = _rows_csv(rows).encode()
    parts = dict(edge_csv=str(CSV), edge_csv_checksum=digest(edges), edge_csv_rows=len(rows),
                 operation_index_checksum=digest(json.dumps(index, sort_keys=True, ensure_ascii=False,
                                                           separators=(",",":")).encode()),
                 operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline")
    base = yaml.safe_load((ROOT/DEC).read_bytes())
    env = {k:base[k] for k in ("schema_version","ruleset_id","book_id","source_id","packet_id",
                              "constitution_version","revision","supersedes")}
    reg = base["baseline"]["nodes_registry"]
    canon = base["baseline"]["canonical_edges"]
    prov = dict(builder_tool=TOOL_NAME, builder_version=TOOL_VERSION, test_result=tests,
                decision_inputs=[dict(id=KEY,path=str(DEC),checksum=PIN)],
                canonical_source=canon["path"],canonical_checksum=canon["checksum"],canonical_rows_read=canon["rows"],
                registry_source=reg["path"],registry_checksum=reg["checksum"],registry_rows_read=reg["rows"],
                integrated_baseline=str(BASE),integrated_baseline_checksum=pins[str(BASE)],
                book_sources=summary["book_sources"])
    report = json_bytes(dict(**env, **parts, **summary, gup_id=GID, test_result=tests,
                             findings=[], coverage=coverage, input_provenance=prov))
    proposals = [dict(proposed_id=n, proposed_label=label, kind="rule", already_canonical=False,
                      why_needed="Distinct source procedure required by "+KEY,
                      edges_depending_on_it=[aid(r) for r in rows if n in (r["source_id"],r["target_id"])])
                 for n,label in NEW.items()]
    changes = {k:[dict(rows[e["csv_row"]-1], ref=e["ref"]) for e in index[k]]
               for k in ("additions","pending_additions")}
    gup = dict(**env, **parts, id=GID, status="proposed", artifact_kind="decision_migration",
               lineage_id="MIG-"+KEY, authority=[KEY], provenance=prov,
               validation_report=str(REPORT), validation_report_checksum=digest(report),
               validation_summary=dict(errors=0,warnings=0), findings=[], unresolved_escalations=[],
               approval_ready=True, mechanical_coverage=coverage,
               node_changes=dict(additions_proposed=proposals, activate_registered=sorted(ACTIVATE),
                                 relabels=[],replacements=[]),
               edge_changes=dict(**changes,updates=[],removals=[]),
               canonical_changes=[], canonical_removals=[], operation_index=index,
               counts=dict(decisions=1,nodes_added=len(NEW),registered_activations=len(ACTIVATE),
                           canonical_row_net_change=len(rows), rows_removed=0, edge_field_updates=0),
               handoff=dict(next_role="reviewer",readiness="ready",blocking_ids=[],
                            reason="Independently verify all Luck Token dependencies, retained evidence, "
                                   "five registrations and two activations before approving any rows."))
    return [Output(ROOT/CSV,edges), Output(ROOT/REPORT,report),
            Output(ROOT/GUP,_dump(gup).encode(),artifact_schemas(ROOT,"gup","shadowdark"))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish",action="store_true",help="Run Builder tests and publish once")
    args = parser.parse_args()
    projection = project()
    if args.publish:
        from .cli import run_tests
        tests = run_tests(ROOT/"tooling/builder/tests")
    else:
        tests = json.loads((ROOT/REPORT).read_bytes())["test_result"]
    files = outputs(projection, tests)
    companions = [(ROOT/GUP).with_suffix(s) for s in (".pending.csv",".blocked.csv",".nodes.csv")]
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    if args.publish:
        preflight_create_only([f.path for f in files]+companions,GID)
        publish(ROOT, files, companions=companions, expected_inputs=projection[-1]["inputs"])
    for f in files:
        require(f.path.read_bytes() == f.content, f.path)
    require(not any(p.exists() for p in companions), "Unexpected companion")
    print(GID, digest(files[-1].content))


if __name__ == "__main__":
    main()
