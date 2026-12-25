"""Build the bounded D05 / 46-row CS1 Witch heading CAS migration authorized by DEC-2026-0133."""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jsonschema
import yaml

from artifact_io import Output, artifact_schemas, digest, json_bytes, publish, validate_outputs, verify_inputs
from ingestion.review import verify_release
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

KEY = "DEC-2026-0133"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:8f9728c1f6b5dd77cc47b6dcc0f94aed8cd0bad8327d3bb45e94c6c2165cda18"
BASE = SD / "manifests/INT-20261224-002.json"
ART = BOOKS / "sd/artifacts"
GID = f"GUP-MIG-{KEY}-r01"
GUP = ART / f"gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJECTION = ART / f"evidence/{KEY}/r01/projection.json"
EDGE = str(SD / "canonical/edges_master.csv")
REG = str(SD / "registries/nodes.csv")
TEST = "tooling/tests/test_shadowdark_0133.py"

RULESET_PINS = {
    "1.10": "sha256:7b30a831a140c78c47a07e63e9fc7bd68c0791ec86a98097768ad6358171512d",
    "1.9": "sha256:f8a1df3c815cfafa778f826e40815d5a9a215c5eba996c568891a4f05ec00e55",
    "1.8": "sha256:e112efbbdd93f20e3b4147b69cf7b4a28897699abcf5812c5c88d40ee22a39a0",
}
VAL_PINS = {
    "sd": ("1.8", "sha256:780a2de29671636c269a3cbf34971b0b79380aee98b0263f30f1a6ca7944d760"),
    "cs1": ("1.9", "sha256:b550a894b31d6ac57549814fd17f4300a824f985c46d58360588955daa95a79d"),
    "cs2": ("1.9", "sha256:9f904377ca2d9f5c74da93982c6929fac7f83a9ac5cff2ad578eae9bbf17bfd3"),
    "cs3": ("1.9", "sha256:8eedf99e9f09a3dd8722c92dc00ea651c2f451f104552aa96ab3adb3afe7613d"),
}


def verify_historical_releases(root):
    """Replay signed historical 1.8/1.9 Shadowdark passage releases in isolation under Constitution 1.10."""
    rules_rel = SD / "ruleset.yaml"
    raw = (root / rules_rel).read_bytes()
    require(digest(raw) == RULESET_PINS["1.10"], "Unexpected ruleset.yaml 1.10 digest")
    hist_19 = raw.replace(
        b"constitution_version: '1.10'", b"constitution_version: '1.9'", 1
    ).replace(b"  - '1.9'\n", b"", 1)
    hist_18 = hist_19.replace(
        b"constitution_version: '1.9'", b"constitution_version: '1.8'", 1
    ).replace(b"  - '1.8'\n", b"", 1)
    require(digest(hist_19) == RULESET_PINS["1.9"], "Historical 1.9 ruleset replay mismatch")
    require(digest(hist_18) == RULESET_PINS["1.8"], "Historical 1.8 ruleset replay mismatch")
    hist_map = {"1.8": hist_18, "1.9": hist_19}

    records = {}
    for book, (ver, vpin) in VAL_PINS.items():
        book_dir = BOOKS / book
        val_rel = book_dir / f"jsonl/validations/{book}-steward-intake/r01.json"
        with TemporaryDirectory() as td:
            replay_root = Path(td)
            shutil.copytree(root / book_dir, replay_root / book_dir, symlinks=True)
            shutil.copytree(root / SD / "registries", replay_root / SD / "registries", symlinks=True)
            (replay_root / rules_rel).write_bytes(hist_map[ver])
            rec = verify_release(replay_root, replay_root / val_rel, vpin)
            verify_inputs(root, {str(book_dir / "jsonl/passages.jsonl"): rec["passages"]["checksum"]})
            records[book] = rec
    return records


def verify_constitution_1_10():
    rs = yaml.safe_load((ROOT / SD / "ruleset.yaml").read_bytes())
    require(rs["constitution_version"] == "1.10", "ruleset.yaml constitution_version != 1.10")
    require(
        rs["historical_gur_constitution_versions"] == ["1.0", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8", "1.9"],
        "Unexpected historical_gur_constitution_versions",
    )
    text = (ROOT / SD / "governance/constitution.md").read_text(encoding="utf-8")
    require("**Version 1.10.**" in text, "Constitution version header mismatch")
    require("`class_wizard`, `class_priest`, `class_witch`, or `class_seer`" in text, "Closed casting-class list missing")
    require("DEC-2026-0132" in text, "DEC-2026-0132 authority missing from constitution")
    for sname in ("gur.schema.json", "gup.schema.json"):
        sdoc = json.loads((ROOT / "schemas/shadowdark/graph" / sname).read_bytes())
        require("1.10" in sdoc["properties"]["constitution_version"]["enum"], sname)
        require(sdoc["if"]["properties"]["constitution_version"]["enum"] == ["1.9", "1.10"], sname)



def inputs():
    verify_inputs(ROOT, {str(DEC): PIN})
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(doc["id"] == KEY and doc["constitution_version"] == "1.10", "Decision identity/version mismatch")
    pins = {e["path"]: e["checksum"] for e in doc["evidence"]}
    pins.update({g["path"]: g["checksum"] for g in doc["governance_pins"]})
    pins.update({str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    verify_inputs(ROOT, pins)
    verify_constitution_1_10()

    release = json.loads((ROOT / BASE).read_bytes())["release"]
    require(len(release["data"]) == 13, "Unexpected baseline release file count")
    for path, expected in release["data"].items():
        pins.setdefault(path, expected)
        require(pins[path] == expected, f"Baseline release drift on {path}")
    verify_inputs(ROOT, pins)

    rel_records = verify_historical_releases(ROOT)
    for book, rec in rel_records.items():
        val_path = str(BOOKS / book / f"jsonl/validations/{book}-steward-intake/r01.json")
        pins[val_path] = VAL_PINS[book][1]
        pins[str(BOOKS / book / "jsonl/passages.jsonl")] = rec["passages"]["checksum"]
        pins[rec["passages"]["path"]] = rec["passages"]["checksum"]
    require(release["validator_release"] == dict(path=str(BOOKS / "sd/jsonl/validations/sd-steward-intake/r01.json"),
                                                 checksum=VAL_PINS["sd"][1]), "SD validator release mismatch")

    for path in (
        str(SD / "profiles/mechanical_aliases.json"),
        str(Path(__file__).relative_to(ROOT)),
        TEST,
        "tooling/tests/test_shadowdark_remediation.py",
    ):
        if (ROOT / path).exists():
            pins[path] = digest((ROOT / path).read_bytes())
    verify_inputs(ROOT, pins)

    cov = doc["coverage"]
    inv = json.loads((ROOT / cov["analyst_inventory"]).read_bytes())
    scope = (ROOT / cov["scope_file"]).read_text(encoding="utf-8").splitlines()
    require(scope == list(inv["units"]) and len(scope) == 10 and inv["role"] == "analyst", "Coverage scope mismatch")
    audit, _ = ma.scan(ROOT, "shadowdark", only=set(scope), blind=False)
    require(inv["source_snapshot"] == audit["source_snapshot"] and not audit["citation_failures"], "Source snapshot mismatch")
    require(audit["nonblank_lines"] == 76, f"Expected 76 nonblank lines, got {audit['nonblank_lines']}")
    for pid, findings in inv["units"].items():
        require({n for f in findings for n in f["lines"]} == set(audit["units"][pid]["source_lines"]), pid)
    return doc, pins, release["data"], inv, audit["snapshot"]


def plan(doc, edges, lookup):
    spec = doc["canonical_migration"]
    updates_spec = spec["updates"]
    require(len(updates_spec) == 46, f"Expected 46 updates, got {len(updates_spec)}")

    # Index live CS1 spell-tier rows to independently verify the 36 spell-description headings
    cs1_tiers = {
        e["source_id"]: (e["page"], e["section"])
        for e in edges
        if e["book"] == "CS1" and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"].startswith("rule_spell_tier_")
    }
    require(len(cs1_tiers) == 36, "Expected 36 CS1-only spell tier rows")

    # Verify all 20 CS3 class_seer rows exist untouched
    cs3_seer = [e for e in edges if e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "class_seer"]
    require(len(cs3_seer) == 20 and all(e["book"] == "CS3" for e in cs3_seer), "CS3 Seer baseline drift")

    index = dict(updates=[], additions=[], pending_additions=[])
    edits, rows = [], []
    heading_checks = []
    for i, op in enumerate(updates_spec, 1):
        line = op["csv_line"]
        before = edges[line - 2]
        require(before == op["before"], f"Before-image mismatch at L{line}")
        after = dict(op["after"])
        require(aid(before) == op["assertion_id"] == aid(after), f"Assertion ID changed at L{line}")
        changes = {k: dict(canonical=before[k], patch=after[k]) for k in before if before[k] != after[k]}
        require(set(changes) == {"section"}, f"Non-section change at L{line}: {changes}")
        require(before["book"] == "CS1" and before["edge_type"] == "CLASSIFIED_AS" and before["target_id"] == "class_witch", line)
        require(before["section"] == "WITCH SPELLS", line)

        # Independently verify exact source passage heading, page anchor, and verbatim membership
        pid = op["target_passage_id"]
        p = lookup[pid]
        pg = int(after["page"])
        require(p["page_start"] <= pg <= p["page_end"], f"Page anchor mismatch for {pid} vs p.{pg}")
        if after["page"] in ("24", "25"):
            require(after["section"] == "WITCH SPELL LIST", line)
            require("WITCH SPELL LIST" in p["context_header"], pid)
            require(f"- {after['source_label']}" in p["text"], f"Missing bullet {after['source_label']} in {pid}")
        else:
            t_pg, t_sec = cs1_tiers[after["source_id"]]
            require(t_pg == after["page"] and t_sec == after["section"], f"Tier heading mismatch for {after['source_id']}")
            hdr_leaf = p["context_header"].split(" > ")[-1]
            require(hdr_leaf == after["section"], f"Passage heading mismatch {hdr_leaf!r} != {after['section']!r}")
            require(re.search(r"\*Tier\s+[1-5],\s+witch\*", p["text"], re.I), f"Missing witch tier line in {pid}")

        entry = dict(csv_row=i, canonical_row=line, ref=aid(before), successor_ref=aid(after), changes=changes)
        index["updates"].append(entry)
        edits.append(dict(entry, before=before, after=after, authority=KEY,
                          target_passage_id=pid, projected_link_status=op["projected_link_status"]))
        rows.append(after)
        heading_checks.append(dict(
            csv_line=line, assertion_id=op["assertion_id"], source_id=after["source_id"],
            page=after["page"], old_section=before["section"], new_section=after["section"],
            target_passage_id=pid, projected_link_status=op["projected_link_status"],
            passage_text_sha256=digest(p["text"].encode("utf-8")),
        ))
    return dict(index=index, rows=rows, updates=edits, heading_checks=heading_checks)


def replay(edges, expected, index, rows):
    require(index == expected["index"] and rows == expected["rows"], "Operation drift")
    ops = read_operations(dict(operation_index=index), {}, len(rows))
    require(not ops.added_rows and len(ops.updates) == 46, "Unexpected operation counts")
    require([u.canonical_line for u in ops.updates] == [u["canonical_row"] for u in expected["updates"]], "Update order drift")
    out = list(edges)
    for u, e in zip(ops.updates, expected["updates"], strict=True):
        before = edges[u.canonical_index]
        require(before == e["before"] and aid(before) == u.ref, u.ref)
        after = dict(before)
        for k, diff in u.changes.items():
            require(before[k] == diff["canonical"], k)
            after[k] = diff["patch"]
        require(after == rows[u.csv_row - 1] and aid(after) == u.ref, u.ref)
        out[u.canonical_index] = after
    require(len(out) == len(set(map(aid, out))) == 1991, "Duplicate or incomplete result")
    return out


def rebuild(graph, registry):
    old = {n["id"]: n for n in graph.nodes}
    rebuilt = rebuild_nodes(graph.edges, {i: r["label"] for i, r in old.items()},
                            {i: r["kind"] for i, r in old.items()}, {}, tier2_enabled=False)
    nodes = {n["id"]: dict(n, subtype=old[n["id"]]["subtype"]) for n in rebuilt}
    require(old.keys() == nodes.keys() and len(old) == 764 and len(registry.rows) == 1059, "Node identity drift")
    for i in old:
        require(old[i] == nodes[i], f"Unexpected node change on {i}")
    graph.nodes = [nodes[i] for i in old]
    for entry in registry.rows:
        r = entry.values
        i = r["id"]
        require(int(r["degree"]) == int(nodes.get(i, {}).get("degree", 0)), i)
    return {}


def check_serialization(path, ops):
    original = (ROOT / EDGE).read_bytes().splitlines(keepends=True)
    require(len(original) == 1992, f"Expected 1992 CSV lines (header+1991), got {len(original)}")
    for change in ops["updates"]:
        original[change["canonical_row"] - 1] = _rows_csv([change["after"]]).encode().splitlines(keepends=True)[1]
    require(b"".join(original) == path.read_bytes(), "Unaffected baseline row bytes changed")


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

        require(stats["CS1"]["by_match_status"] == {"exact_page_embedded": 33, "exact_page_section": 151}, stats["CS1"])
        for u in operations["updates"]:
            lnk = link_records_by_aid[u["ref"]]
            require(
                lnk["passage_id"] == u["target_passage_id"] and lnk["match_status"] == u["projected_link_status"],
                (u["ref"], lnk, u["target_passage_id"], u["projected_link_status"]),
            )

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
        unbound = lambda entries: [{k: v for k, v in e.items() if k != "snapshot_sha256"} for e in entries]
        require(len(evidence) == 45 and unbound(evidence) == unbound(current), "Evidence drift")
        require(len(link_records_by_aid) == len(graph.edges) == 1991, "Incomplete links")

        audit, _ = ma.scan(stage_root, "shadowdark", only=set(scope), blind=False)
        require(not audit["citation_failures"], "Projected citation failure")
        # Sort node_screen deterministically so projection.json is hash-seed invariant.
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        hashes = {p: digest((stage_root / p).read_bytes()) for p in release}
        return hashes, stats, audit, link_records_by_aid, evidence[0]["snapshot_sha256"]


def coverage(doc, inv, projected_edges, audit, links, lookup):
    active = set(links)
    updated_aids = {u["assertion_id"] for u in doc["canonical_migration"]["updates"]}

    # Index projected CLASSIFIED_AS assertions by (normalized_label, target_id)
    def norm(s):
        return re.sub(r"[^a-z0-9]", "", s.lower())

    by_spell_target = {}
    for e in projected_edges:
        if e["edge_type"] == "CLASSIFIED_AS":
            by_spell_target[(norm(e["source_label"]), e["target_id"])] = aid(e)

    findings, tests = [], []
    for pid, fs in inv["units"].items():
        is_witch = ":CS1:" in pid
        cls_id = "class_witch" if is_witch else "class_seer"
        tier_num = int(pid.rsplit("tier-", 1)[1])
        tier_id = f"rule_spell_tier_{tier_num}"
        p_lines = lookup[pid]["text"].splitlines()

        for f in fs:
            fid, effect = f["id"], f["effect"]
            entry = dict(
                finding_id=fid,
                source_ref=pid,
                source_id=lookup[pid]["source_id"],
                effect=effect,
                lines=f["lines"],
                basis=f"{KEY} — {effect}",
            )
            if "-h" in fid:
                entry.update(disposition="excluded", reason="nonmechanical")
                findings.append(entry)
                continue

            line_text = p_lines[f["lines"][0] - 1].strip()
            require(line_text.startswith("- "), (fid, line_text))
            spell_name = line_text[2:].strip()
            if "-c" in fid:
                ref = by_spell_target[(norm(spell_name), cls_id)]
                disp = "proposed" if ref in updated_aids else "represented"
            elif "-s" in fid:
                ref = by_spell_target[(norm(spell_name), tier_id)]
                disp = "represented"
            else:
                raise ValueError(f"Unrecognized finding ID pattern: {fid}")

            require(ref in active, (fid, ref))
            entry.update(references=[ref], disposition=disp)
            tests.append(dict(
                analyst_finding=fid,
                source_ref=pid,
                remove_assertion=ref,
                selected_passage=links[ref]["passage_id"],
                references=[ref],
                impact=effect,
            ))
            findings.append(entry)

    require(len(findings) == len({r["finding_id"] for r in findings}) == 142, "Incomplete 142-finding inventory")
    require(len(tests) == 132, f"Expected 132 removal tests, got {len(tests)}")
    return findings, tests


def project():
    doc, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, baseline, lookup)
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"])
    degrees = rebuild(graph, registry)
    hashes, stats, audit, links, publication = stage(graph, registry, inv["units"], release, ops)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    findings, tests = coverage(doc, inv, graph.edges, audit, links, lookup)
    verify_inputs(ROOT, pins)
    return dict(
        gup_id=GID,
        decision_input=dict(id=KEY, path=str(DEC), checksum=PIN),
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        edge_csv_checksum=digest(_rows_csv(ops["rows"]).encode()),
        affected_endpoints=degrees,
        projected_assertions=1991,
        preserved_assertions=1945,
        section_updates=46,
        cs3_seer_rows_unchanged=20,
        projected_nodes=764,
        projected_registry=1059,
        projected_files=hashes,
        projected_publication=publication,
        links=stats,
        candidate_review=audit,
        analyst_evidence=doc["coverage"],
        mechanical_coverage=findings,
        expected_removal_tests=tests,
        non_certification_notice=(
            "Per DEC-2026-0133 Q3 and Constitution 1.2, the 36 CS1 spell description passages receive "
            "section-heading citation repair only and are NOT certified for general spell-body mechanics."
        ),
    )


def csv_fields(ops):
    index = ops["index"]
    changes = [
        dict(
            canonical_row=r["canonical_row"],
            before=r["before"],
            after=r["after"],
            kind="citation_only",
            authority=KEY,
            touches_assertion_identity=False,
            assertion_id=r["ref"],
            target_passage_id=r["target_passage_id"],
            projected_link_status=r["projected_link_status"],
            changes={k: {"from": c["canonical"], "to": c["patch"]} for k, c in r["changes"].items()},
        )
        for r in ops["updates"]
    ]
    return dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(_rows_csv(ops["rows"]).encode()),
        edge_csv_rows=46,
        operation_index=index,
        operation_index_checksum=digest(
            json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        canonical_changes=changes,
        edge_changes=dict(
            updates=[dict(e, after=ops["rows"][e["csv_row"] - 1]) for e in index["updates"]],
            additions=[],
            removals=[],
            pending_additions=[],
        ),
        counts=dict(
            additions=0,
            updates=46,
            rows_removed=0,
            edge_field_updates=46,
            canonical_row_net_change=0,
            decisions=1,
            nodes_added=0,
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
        constitution_version="1.10",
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
        canonical_rows_read=1991,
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
                "Obtain fresh sealed blind inventory for the 10 Witch/Seer spell-list passages in scope.txt "
                "(prepared via local-rag/prepare_blind_source.py per AGY_BLIND_READER.md), reconcile against "
                "Analyst inventory, verify Constitution 1.10 and all 46 CS1 section-only CAS rows, and review."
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
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == {PROJECTION, CSV, REPORT, GUP}, "Component paths mismatch")
    gup_doc = yaml.safe_load(data[GUP])
    require(gup_doc["id"] == GID and "operation_model" not in gup_doc, "GUP shape drift")
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    rows = list(csv.DictReader(io.StringIO(data[CSV].decode("utf-8"))))
    require(len(rows) == 46, "CSV row count mismatch")
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph = CanonicalGraph.load(paths)
    expected = projection["operations"]
    graph.edges = replay(graph.edges, expected, gup_doc["operation_index"], rows)
    with TemporaryDirectory() as tmp:
        sp = CanonicalPaths(Path(tmp), "shadowdark")
        graph.save(sp)
        require(digest(sp.edges.read_bytes()) == projection["projected_files"][EDGE], "Replay hash mismatch")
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
