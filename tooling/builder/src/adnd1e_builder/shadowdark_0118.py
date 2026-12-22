"""Build the bounded additive Core (SD) Focus migration (DEC-2026-0118).

Never writes canonical data or live sidecars.
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import jsonschema
import yaml
from artifact_io import (
    Output,
    artifact_schemas,
    digest,
    json_bytes,
    publish,
    validate_outputs,
    verify_inputs,
)
from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import rebuild_nodes
from adnd1e_integrator.operations import read_operations
import mechanical_audit as ma
from shadowdark import retrieval
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_book_edges
import validate_passages
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only

ROOT = Path(__file__).resolve().parents[4]
SD = Path("rulesets/shadowdark")
BOOKS = Path("books/shadowdark")
KEY = "DEC-2026-0118"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:3f8964593e9258417f928da110fdadd3040ca29db951c03b9a427dc1d6e73031"
BASE = SD / "manifests/INT-20261220-004.json"
SCOPE_FILE = BOOKS / "sd/artifacts/evidence/ESC-2026-12-21T03.12.06.379Z/scope.txt"
ORIG_ANALYST = BOOKS / "sd/artifacts/evidence/ESC-2026-12-21T03.12.06.379Z/analyst.json"
SUCC_ANALYST = BOOKS / f"sd/artifacts/evidence/{KEY}/r01/analyst.json"
SUCC_LINEAGE = BOOKS / f"sd/artifacts/evidence/{KEY}/r01/lineage.json"
SUCC_ANALYST_PIN = "sha256:428b058471438f9b8b3d36d3a2e7cb68913631c8eccdcf56e56e1272a2e30552"
SUCC_LINEAGE_PIN = "sha256:28cdc1cb5695c95873077359af3f5943c3a562ff9de7d17a58dcde740a156c10"

GID = f"GUP-MIG-{KEY}-r01"
GUP = BOOKS / f"sd/artifacts/gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
FOCUS = "rule_focus"

ACTIVATE = {
    "monster_apprentice",
    "monster_archmage",
    "monster_mage",
    "monster_naga",
    "monster_priest",
    "monster_viperian_wizard",
}

# (passage_id, page, section, source_id, edge_type, target_id, aspect, condition, polarity, polarity_basis, supersession_basis, analyst_finding_id, removal_impact)
EFFECTS = [
    (
        "shadowdark:SD:monsters:monster-statistics:apprentice",
        "196",
        "APPRENTICE",
        "rule_focus",
        "FEEDS_INTO",
        "monster_apprentice",
        "sustained duration",
        "Beguile spell",
        "neutral",
        "derived",
        "",
        "a_apprentice_beguile_focus",
        "Reassign duration for Apprentice Beguile spell.",
    ),
    (
        "shadowdark:SD:monsters:monster-statistics:archmage",
        "197",
        "ARCHMAGE",
        "rule_focus",
        "FEEDS_INTO",
        "monster_archmage",
        "sustained duration",
        "Enervate spell",
        "neutral",
        "derived",
        "",
        "a_archmage_enervate_focus",
        "Reassign duration for Archmage Enervate spell.",
    ),
    (
        "shadowdark:SD:monsters:monster-statistics:mage",
        "231",
        "MAGE",
        "rule_focus",
        "FEEDS_INTO",
        "monster_mage",
        "sustained duration",
        "Levitate spell",
        "neutral",
        "derived",
        "",
        "a_mage_levitate_focus",
        "Reassign duration for Mage Levitate spell.",
    ),
    (
        "shadowdark:SD:monsters:monster-statistics:mage",
        "231",
        "MAGE",
        "rule_focus",
        "FEEDS_INTO",
        "monster_mage",
        "sustained duration",
        "Snare spell",
        "neutral",
        "derived",
        "",
        "a_mage_snare_focus",
        "Reassign duration for Mage Snare spell.",
    ),
    (
        "shadowdark:SD:monsters:monster-statistics:naga",
        "237",
        "NAGA",
        "rule_focus",
        "FEEDS_INTO",
        "monster_naga",
        "sustained duration",
        "Hypnotize spell",
        "neutral",
        "derived",
        "",
        "a_naga_hypnotize_focus",
        "Reassign duration for Naga Hypnotize spell.",
    ),
    (
        "shadowdark:SD:monsters:monster-statistics:priest",
        "243",
        "PRIEST",
        "rule_focus",
        "FEEDS_INTO",
        "monster_priest",
        "sustained duration",
        "Rebuke spell",
        "neutral",
        "derived",
        "",
        "a_priest_rebuke_focus",
        "Reassign duration for Priest Rebuke spell.",
    ),
    (
        "shadowdark:SD:monsters:monster-statistics:viperians:viperian-wizard",
        "262",
        "VIPERIAN WIZARD",
        "rule_focus",
        "FEEDS_INTO",
        "monster_viperian_wizard",
        "sustained duration",
        "Whispers spell",
        "neutral",
        "derived",
        "",
        "a_viperian_wizard_whispers_focus",
        "Reassign duration for Viperian Wizard Whispers spell.",
    ),
    (
        "shadowdark:SD:treasure:magic-items:robe-of-the-druid",
        "313",
        "ROBE OF THE DRUID",
        "item_robe_of_the_druid",
        "OVERRIDES",
        "rule_focus",
        "shapechange duration",
        "when casting shapechange with robe",
        "neutral",
        "derived",
        "explicit_replacement",
        "a_robe_druid_focus_override",
        "Re-evaluate Shapechange duration override when casting with Robe of the Druid.",
    ),
    (
        "shadowdark:SD:magic:spells:detect-magic",
        "58",
        "DETECT MAGIC",
        "rule_focus",
        "GATES",
        "spell_detect_magic",
        "discern magic properties",
        "when focus is sustained",
        "enables",
        "derived",
        "",
        "a_detect_magic_sustained_properties",
        "Re-evaluate sustained-Focus gate for discerning general properties with Detect Magic.",
    ),
    (
        "shadowdark:SD:magic:casting-spells",
        "45",
        "CRITICAL FAILURE",
        "rule_critical_failure",
        "CONSTRAINS",
        "rule_focus",
        "immediate termination",
        "on a focus spell",
        "negates",
        "read",
        "",
        "a_casting_focus_crit_failure",
        "Re-evaluate immediate termination of active Focus spells on Critical Failure.",
    ),
    (
        "shadowdark:SD:magic:spell-attributes:focus",
        "50",
        "FOCUS",
        "rule_focus",
        "TRIGGERS",
        "rule_critical_failure",
        "standard critical failure",
        "on critical failure maintaining focus",
        "inflicts",
        "read",
        "",
        "a_focus_crit_failure_trigger",
        "Re-evaluate standard Critical Failure trigger on Focus maintenance critical failure.",
    ),
    (
        "shadowdark:SD:magic:spell-attributes:focus",
        "50",
        "FOCUS",
        "rule_focus",
        "OVERRIDES",
        "rule_spellcasting_check",
        "failed casting restriction",
        "on noncritical failed focus maintenance",
        "neutral",
        "derived",
        "explicit_replacement",
        "a_focus_retained_casting",
        "Re-evaluate recast permission override on ordinary failed Focus maintenance.",
    ),
    (
        "shadowdark:SD:magic:spell-attributes:focus",
        "50",
        "FOCUS",
        "rule_focus",
        "CONSTRAINS",
        "rule_spellcasting_check",
        "concurrent focus casting",
        "casting another focus spell while focusing",
        "negates",
        "read",
        "",
        "a_focus_concurrent_casting",
        "Re-evaluate prohibition on casting another Focus spell while already focusing.",
    ),
    (
        "shadowdark:SD:magic:spell-attributes:focus",
        "50",
        "FOCUS",
        "rule_focus",
        "CONSTRAINS",
        "rule_spell_duration",
        "voluntary termination",
        "caster ends focus spell at will",
        "negates",
        "read",
        "",
        "a_focus_voluntary_ending",
        "Re-evaluate caster option to end a Focus spell voluntarily at any time.",
    ),
    (
        "shadowdark:SD:magic:spell-attributes:focus",
        "50",
        "FOCUS",
        "rule_focus",
        "FEEDS_INTO",
        "rule_spell_duration",
        "duration renewal",
        "on successful focus maintenance check",
        "neutral",
        "derived",
        "",
        "a_focus_success_renewal",
        "Re-evaluate spell duration renewal until next turn after successful maintenance.",
    ),
    (
        "shadowdark:SD:magic:spell-attributes:focus",
        "50",
        "FOCUS",
        "rule_focus",
        "CONSTRAINS",
        "rule_spell_duration",
        "failed maintenance termination",
        "on ordinary failed focus check",
        "negates",
        "read",
        "",
        "a_focus_failed_termination",
        "Re-evaluate ending active spell duration on ordinary failed maintenance.",
    ),
    (
        "shadowdark:SD:magic:spell-attributes:focus",
        "50",
        "FOCUS",
        "rule_focus",
        "TRIGGERS",
        "rule_spellcasting_check",
        "immediate maintenance check",
        "when distracted while focusing",
        "governs",
        "read",
        "",
        "a_focus_distraction_check",
        "Re-evaluate immediate Spellcasting Check triggered by distraction without damage.",
    ),
]

# Six retained baseline Focus assertions inside the 11-passage scope.
RETAINED_SCOPED_EFFECTS = [
    ("shadowdark:SD:magic:casting-spells", "rule_critical_success", "MODIFIES", "rule_focus", "sustained doubling", "a_casting_focus_crit_success"),
    ("shadowdark:SD:magic:spell-attributes:focus", "rule_focus", "FEEDS_INTO", "rule_spell_duration", "focus duration", "a_focus_duration"),
    ("shadowdark:SD:magic:spell-attributes:focus", "rule_focus", "RESOLVED_BY", "rule_spellcasting_check", "focus check", "a_focus_check_resolution"),
    ("shadowdark:SD:magic:spell-attributes:focus", "rule_turn", "FEEDS_INTO", "rule_focus", "check timing", "a_focus_turn_timing"),
    ("shadowdark:SD:magic:spell-attributes:focus", "rule_damage", "CONSTRAINS", "rule_focus", "maintenance check", "a_focus_damage_check"),
    ("shadowdark:SD:magic:spells:detect-magic", "rule_focus", "FEEDS_INTO", "spell_detect_magic", "sustained duration", "a_detect_magic_duration"),
]

EXPECTED_DEGREES = {
    "rule_focus": 73,
    "rule_critical_failure": 15,
    "rule_spellcasting_check": 68,
    "rule_spell_duration": 10,
    "spell_detect_magic": 4,
    "item_robe_of_the_druid": 7,
    "monster_mage": 2,
    "monster_apprentice": 1,
    "monster_archmage": 1,
    "monster_naga": 1,
    "monster_priest": 1,
    "monster_viperian_wizard": 1,
}


def require(ok, message):
    if not ok:
        raise ValueError(str(message))


def aid(row):
    return compute_assertion_id("shadowdark", row)


def _verify_effect_source(pid, source_id, edge_type, target_id, aspect, condition, passage):
    text = passage["text"].lower()
    if target_id in ACTIVATE:
        spell_name = condition.removesuffix(" spell").lower()
        require(passage["unit_type"] == "monster", f"Expected monster passage: {pid}")
        require(f"**{spell_name} (" in text and "focus." in text, f"Missing monster Focus spell {spell_name} in {pid}")
    elif source_id == "item_robe_of_the_druid" and target_id == FOCUS:
        require("shapechange" in text and "instead of focus" in text, pid)
    elif target_id == "spell_detect_magic" and edge_type == "GATES":
        require("focus for two rounds" in text and "discern its general properties" in text, pid)
    elif source_id == "rule_critical_failure" and target_id == FOCUS:
        require("natural 1" in text and "focus" in text and "immediately ends" in text, pid)
    elif source_id == FOCUS and target_id == "rule_critical_failure":
        require("critically fail" in text and "standard critical failure" in text, pid)
    elif source_id == FOCUS and target_id == "rule_spellcasting_check" and edge_type == "OVERRIDES":
        require("do not lose the ability to cast that spell" in text, pid)
    elif source_id == FOCUS and target_id == "rule_spellcasting_check" and edge_type == "CONSTRAINS":
        require("cast other focus spells while focusing" in text, pid)
    elif source_id == FOCUS and target_id == "rule_spell_duration" and aspect == "voluntary termination":
        require("end a focus spell at any time" in text, pid)
    elif source_id == FOCUS and target_id == "rule_spell_duration" and aspect == "duration renewal":
        require("remains in effect until the start of your next turn" in text, pid)
    elif source_id == FOCUS and target_id == "rule_spell_duration" and aspect == "failed maintenance termination":
        require("**failure.** the spell ends" in text, pid)
    elif source_id == FOCUS and target_id == "rule_spellcasting_check" and edge_type == "TRIGGERS":
        require("become distracted while focusing" in text and "immediately make a spellcasting check" in text, pid)
    else:
        raise ValueError(f"Unexpected effect spec: {(pid, source_id, edge_type, target_id, aspect)}")


def inputs():
    pins = {
        str(DEC): PIN,
        str(SUCC_ANALYST): SUCC_ANALYST_PIN,
        str(SUCC_LINEAGE): SUCC_LINEAGE_PIN,
    }
    verify_inputs(ROOT, pins)
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(doc["id"] == KEY and doc["status"] == "approved", "Decision not approved")
    pins.update({e["path"]: e["checksum"] for e in doc["evidence"]})
    verify_inputs(ROOT, pins)
    release = json.loads((ROOT / BASE).read_bytes())["release"]
    pins.update(release["data"])
    pins[release["validator_release"]["path"]] = release["validator_release"]["checksum"]
    for p in (
        SD / "governance/constitution.md",
        SD / "ruleset.yaml",
        SD / "registries/sources.yaml",
        SD / "registries/books.yaml",
        SD / "profiles/mechanical_aliases.json",
        Path("contracts/MECHANICAL_COVERAGE.md"),
        Path("schemas/shadowdark/graph/gup.schema.json"),
        BOOKS / "cs1/jsonl/passages.jsonl",
        BOOKS / "cs2/jsonl/passages.jsonl",
        BOOKS / "cs3/jsonl/passages.jsonl",
    ):
        pins[str(p)] = digest((ROOT / p).read_bytes())
    verify_inputs(ROOT, pins)
    require(yaml.safe_load((ROOT / SD / "ruleset.yaml").read_bytes())["constitution_version"] == "1.9", "Wrong version")

    # Verify live INT-20261220-004 sidecar automatically selects 45 records.
    _, live_evidence = retrieval.verified_snapshot()
    require(len(live_evidence) == 45, f"Expected 45 live evidence records, found {len(live_evidence)}")

    # Verify all 4 passage exports replay cleanly from registered incoming packets.
    sources = []
    all_passages = []
    passages_by_id = {}
    focus_by_book = {code: set() for code in retrieval.BOOKS}
    for code in retrieval.BOOKS:
        folder = BOOKS / code.lower()
        path = folder / "jsonl/passages.jsonl"
        errors = validate_passages.validate_jsonl(ROOT / path, source_dir=ROOT / folder / "packets/incoming")
        require(not errors, errors[:2])
        rows = [json.loads(line) for line in (ROOT / path).read_bytes().splitlines()]
        sources.append(
            dict(
                path=str(path),
                checksum=pins[str(path)],
                book_id=code.lower(),
                source_id=rows[0]["source_id"],
                passages=len(rows),
            )
        )
        for p in rows:
            require(p["citation_code"] == code and p["ruleset_id"] == "shadowdark", p["passage_id"])
            all_passages.append(p)
            passages_by_id[p["passage_id"]] = p
            if p["unit_type"] != "front_matter" and "focus" in p["text"].lower():
                focus_by_book[code].add(p["passage_id"])

    require(len(focus_by_book["SD"]) == 34, f"SD Focus mentions drift: {len(focus_by_book['SD'])}")
    require(len(focus_by_book["CS1"]) == 17 and len(focus_by_book["CS2"]) == 0 and len(focus_by_book["CS3"]) == 8,
            "Supplement Focus passage counts drifted")

    # Verify Analyst successor inventory and lineage against blind source snapshot.
    scope_ids = [line.strip() for line in (ROOT / SCOPE_FILE).read_text(encoding="utf-8").splitlines() if line.strip()]
    require(len(scope_ids) == 11 and len(set(scope_ids)) == 11, "Scope file drift")
    blind_report, _ = ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)
    succ_inv = json.loads((ROOT / SUCC_ANALYST).read_bytes())
    lineage = json.loads((ROOT / SUCC_LINEAGE).read_bytes())
    require(succ_inv["role"] == "analyst" and ma.nonblank(succ_inv["actor"]), "Invalid Analyst successor")
    require(succ_inv["source_snapshot"] == blind_report["source_snapshot"] == doc["mechanical_coverage"]["original"]["source_snapshot"],
            "Source snapshot drift")
    require(set(succ_inv["units"]) == set(scope_ids), "Successor scope mismatch")
    require(
        lineage["original_inventory"]["checksum"] == doc["mechanical_coverage"]["original"]["analyst_inventory_checksum"]
        and lineage["successor_inventory"]["checksum"] == SUCC_ANALYST_PIN,
        "Lineage checksum mismatch",
    )
    analyst_ids = {}
    for pid, unit in blind_report["units"].items():
        covered = set()
        for entry in succ_inv["units"][pid]:
            fid = entry["id"]
            require(fid not in analyst_ids, f"Duplicate Analyst finding {fid}")
            analyst_ids[fid] = pid
            covered.update(entry["lines"])
        require(covered == set(unit["source_lines"]), f"Incomplete Analyst line coverage on {pid}")

    return pins, sources, all_passages, passages_by_id, focus_by_book, scope_ids, analyst_ids


def plan(graph, registry, passages_by_id, analyst_ids):
    labels = graph.node_labels()
    original = set(labels)
    registered = {r.values["id"]: r.values for r in registry.rows}
    require(len(graph.edges) == 1850, f"Expected 1850 baseline edges, found {len(graph.edges)}")
    require(len(graph.nodes) == 744, f"Expected 744 baseline nodes, found {len(graph.nodes)}")
    require(len(registry.rows) == 1045, f"Expected 1045 baseline registry rows, found {len(registry.rows)}")
    require(ACTIVATE <= registered.keys() - original, "Registered monster activation drift")
    for nid in ACTIVATE:
        require(registered[nid]["degree"] == "0" and registered[nid]["kind"] == "monster", f"Unexpected activation state: {nid}")
    labels.update({k: registered[k]["label"] for k in ACTIVATE})

    rows = []
    seen_specs = set()
    for (
        pid,
        page,
        section,
        source_id,
        edge_type,
        target_id,
        aspect,
        condition,
        polarity,
        polarity_basis,
        supersession_basis,
        finding_id,
        _impact,
    ) in EFFECTS:
        require(source_id != target_id, f"Self-edge forbidden: {source_id}")
        require(FOCUS in (source_id, target_id), f"Effect must touch rule_focus: {(source_id, target_id)}")
        require(source_id in labels and target_id in labels, f"Unknown endpoint: {(source_id, target_id)}")
        require(analyst_ids.get(finding_id) == pid, f"Missing or mismatched Analyst finding {finding_id}")
        p = passages_by_id[pid]
        require(p["citation_code"] == "SD" and not p["is_optional"], f"Expected Core SD passage: {pid}")
        require(p["page_start"] <= int(page) <= p["page_end"], f"Page {page} outside {pid}")
        _verify_effect_source(pid, source_id, edge_type, target_id, aspect, condition, p)
        seen_specs.add((pid, source_id, edge_type, target_id, aspect, condition))
        rows.append(
            dict(
                source_id=source_id,
                source_label=labels[source_id],
                edge_type=edge_type,
                target_id=target_id,
                target_label=labels[target_id],
                aspect=aspect,
                condition=condition,
                polarity=polarity,
                polarity_basis=polarity_basis,
                book="SD",
                page=page,
                section=section,
                evidence="explicit_rule",
                **{"pass": "1"},
                status="core",
                supersession_basis=supersession_basis,
                general_rule_id="",
                review_flag="",
            )
        )

    require(len(rows) == 17 and len(seen_specs) == 17, f"Expected 17 distinct Core Focus rows, built {len(rows)}")
    require(len(set(map(aid, graph.edges + rows))) == 1850 + len(rows), "Duplicate assertion")

    index = dict(
        additions=[dict(csv_row=i, ref=aid(r)) for i, r in enumerate(rows, 1)],
        pending_additions=[],
        updates=[],
    )
    require(
        read_operations({"operation_index": index}, {}, len(rows)).added_rows == list(range(1, len(rows) + 1)),
        "Application order mismatch",
    )
    return rows, index


def project():
    pins, sources, all_passages, passages_by_id, focus_by_book, scope_ids, analyst_ids = inputs()
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    rows, index = plan(graph, registry, passages_by_id, analyst_ids)

    old_nodes = {n["id"]: dict(n) for n in graph.nodes}
    old_reg = {r.values["id"]: dict(r.values) for r in registry.rows}
    meta = {r.values["id"]: r.values for r in registry.rows}
    meta.update(old_nodes)

    graph.edges.extend(rows)
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in meta.items()},
        {i: r["kind"] for i, r in meta.items()},
        {},
        tier2_enabled=False,
    )
    nodes = {n["id"]: dict(n, subtype=meta[n["id"]]["subtype"]) for n in rebuilt}
    require(nodes.keys() == old_nodes.keys() | ACTIVATE, "Unexpected node set")
    graph.nodes = [nodes[i] for i in list(old_nodes) + sorted(ACTIVATE)]

    touched = {e[k] for e in rows for k in ("source_id", "target_id")}
    require(touched == set(EXPECTED_DEGREES) and len(touched) == 12, f"Touched endpoint set mismatch: {sorted(touched)}")
    for nid, expected_deg in EXPECTED_DEGREES.items():
        require(int(nodes[nid]["degree"]) == expected_deg, f"Degree mismatch on {nid}: {nodes[nid]['degree']} != {expected_deg}")
    for r in registry.rows:
        nid = r.values["id"]
        if nid in touched:
            r.values["degree"] = nodes[nid]["degree"]
        else:
            require(r.values == old_reg[nid], f"Unrelated registry row changed: {nid}")
    require(all(old_nodes[i] == nodes[i] for i in old_nodes.keys() - touched), "Unrelated canonical node changed")

    # Invariants and Graph 1.3 schema checks.
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    rules = json.loads((ROOT / SD / "registries/general_rules.json").read_bytes())
    checks = invariants.check(graph.edges, graph.nodes, vocab.prefixes, set(rules), list(graph.edges[0]), vocab)
    invariants.check_derived_state(graph.edges, graph.nodes, {}, checks, tier2_enabled=False)
    require(not checks.findings, checks.findings[:4])
    export = graph.to_graph_json()
    for key, name in [("nodes", "node-1.3"), ("edges", "edge")]:
        schema = jsonschema.Draft202012Validator(
            json.loads((ROOT / f"schemas/shadowdark/graph/{name}.schema.json").read_bytes())
        )
        for record in export[key]:
            schema.validate(record)

    # Isolated projection stage: save graph/registry, rebuild links & 45-record evidence, run mechanical_audit screen.
    links_list = []
    links_by_aid = {}
    stats = {}
    with TemporaryDirectory() as tmp:
        stage_root = Path(tmp)
        stage_paths = CanonicalPaths(stage_root, "shadowdark")
        graph.save(stage_paths)
        stage_paths.registry.parent.mkdir(parents=True, exist_ok=True)
        registry.save(stage_paths.registry)
        require(Registry.load(stage_paths.registry).rows == registry.rows, "Registry parity")
        require(
            CanonicalGraph.load(stage_paths).to_graph_json() == export == json.loads(stage_paths.graph_json.read_bytes()),
            "Graph parity",
        )
        # Copy alias profile & passages into stage_root so mechanical_audit.scan runs against the exact projected repo.
        alias_dest = stage_root / SD / "profiles/mechanical_aliases.json"
        alias_dest.parent.mkdir(parents=True, exist_ok=True)
        alias_dest.write_bytes((ROOT / SD / "profiles/mechanical_aliases.json").read_bytes())
        for code in retrieval.BOOKS:
            src_folder = ROOT / BOOKS / code.lower() / "jsonl"
            dst_folder = stage_root / BOOKS / code.lower() / "jsonl"
            dst_folder.mkdir(parents=True, exist_ok=True)
            (dst_folder / "passages.jsonl").write_bytes((src_folder / "passages.jsonl").read_bytes())
            linked, report = link_book_edges(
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
            links_list.extend(linked)
            links_by_aid.update({lnk["assertion_id"]: lnk["passage_id"] for lnk in linked})

        shared_passages = [p for p in all_passages if p["citation_code"] in retrieval.SHARED_BOOKS]
        evidence = retrieval.build_evidence(
            graph.edges, graph.node_labels(), shared_passages, include_shared_duration=True
        )
        ev_path = stage_root / SD / "cross-book/assertion_evidence.jsonl"
        ev_path.parent.mkdir(parents=True, exist_ok=True)
        ev_path.write_text(retrieval._serialize(evidence), encoding="utf-8")

        proj_audit, proj_graph_map = ma.scan(stage_root, "shadowdark", only=set(scope_ids), blind=False)
        require(not proj_audit["citation_failures"], f"Projected citation failures: {proj_audit['citation_failures']}")
        require(proj_audit["source_snapshot"] == ma.scan(ROOT, "shadowdark", only=set(scope_ids), blind=True)[0]["source_snapshot"],
                "Projected source_snapshot drift")

    require(len(links_by_aid) == len(graph.edges) == 1867, "Missing projected links")
    tier_ev = [r for r in evidence if r["edge_type"] == "CLASSIFIED_AS"]
    dur_ev = [r for r in evidence if r["edge_type"] == "FEEDS_INTO"]
    require(len(evidence) == 45 and len(tier_ev) == 41 and len(dur_ev) == 4, "Evidence count drift")
    for spell in sorted({r["source_node_id"] for r in tier_ev}):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_tier(evidence, spell, scope)
            require(not ans["conflicts"] and {s["book"] for s in ans["support"]} == scope, spell)
    for spell in ("spell_scrying", "spell_shapechange"):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_duration(evidence, spell, scope)
            require(ans is not None and {s["book"] for s in ans["support"]} == scope, spell)

    # Verify all 15 nonempty book combinations via direct Focus traversal without text fallback.
    operative_sd_focus = focus_by_book["SD"] - {"shadowdark:SD:magic:spell-attributes:duration"}
    require(len(operative_sd_focus) == 33, f"Expected 33 operative SD Focus passages, got {len(operative_sd_focus)}")
    expected_by_book = {
        "SD": operative_sd_focus,
        "CS1": focus_by_book["CS1"],
        "CS2": focus_by_book["CS2"],
        "CS3": focus_by_book["CS3"],
    }
    for size in range(1, len(retrieval.BOOKS) + 1):
        for combo in itertools.combinations(retrieval.BOOKS, size):
            res = retrieval.scoped_node_evidence(
                graph.edges, links_list, evidence, all_passages, FOCUS, combo, require_shared_duration_evidence=True
            )
            expected_set = set().union(*(expected_by_book[b] for b in combo))
            require(set(res["passages"]) == expected_set, f"Scoped Focus mismatch for {combo}: {set(res['passages']) ^ expected_set}")

    # Build mechanical_coverage (17 proposed + 6 represented + 1 excluded mention_only = 24 entries)
    # and expected_removal_tests (23 direct removal tests covering every proposed + represented Focus effect).
    coverage = []
    expected_removal_tests = []
    for spec, row in zip(EFFECTS, rows, strict=True):
        pid, page, section, source_id, edge_type, target_id, aspect, condition, *_rest = spec
        finding_id, impact = spec[11], spec[12]
        row_aid = aid(row)
        require(links_by_aid[row_aid] == pid, f"Projected link mismatch for {row_aid}: {links_by_aid[row_aid]} != {pid}")
        require(row_aid in proj_audit["units"][pid]["selected"], f"Unselected proposed assertion {row_aid} on {pid}")
        p = passages_by_id[pid]
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=page,
                effect=aspect,
                disposition="proposed",
                references=[row_aid],
                basis=f"{row['source_label']} {edge_type} {row['target_label']} ({condition or aspect})",
            )
        )
        other_endpoint = target_id if source_id == FOCUS else source_id
        expected_removal_tests.append(
            dict(
                source_ref=pid,
                analyst_finding=f"analyst/{finding_id}",
                effect=aspect,
                remove=FOCUS,
                affected=other_endpoint,
                references=[row_aid],
                impact=impact,
            )
        )

    for pid, src, rel, dst, aspect, finding_id in RETAINED_SCOPED_EFFECTS:
        matches = [
            e for e in graph.edges[:1850]
            if e["source_id"] == src and e["edge_type"] == rel and e["target_id"] == dst and e["aspect"] == aspect
        ]
        require(len(matches) == 1, f"Expected 1 retained assertion for {(src, rel, dst, aspect)}, got {len(matches)}")
        row = matches[0]
        row_aid = aid(row)
        require(links_by_aid[row_aid] == pid, f"Retained link mismatch for {row_aid}")
        p = passages_by_id[pid]
        coverage.append(
            dict(
                source_ref=pid,
                source_id=p["source_id"],
                page=row["page"],
                effect=aspect,
                disposition="represented",
                references=[row_aid],
                basis=f"Retained baseline: {row['source_label']} {rel} {row['target_label']} ({row['condition'] or aspect})",
            )
        )
        other_endpoint = dst if src == FOCUS else src
        expected_removal_tests.append(
            dict(
                source_ref=pid,
                analyst_finding=f"analyst/{finding_id}",
                effect=aspect,
                remove=FOCUS,
                affected=other_endpoint,
                references=[row_aid],
                impact=f"Retained Core Focus dependency on {other_endpoint} ({aspect}).",
            )
        )

    dur_p = passages_by_id["shadowdark:SD:magic:spell-attributes:duration"]
    coverage.append(
        dict(
            source_ref=dur_p["passage_id"],
            source_id=dur_p["source_id"],
            page=str(dur_p["page_start"]),
            effect="focus duration cross-reference pointer",
            disposition="excluded",
            basis="mention_only: 'See Focus for spells with a focus duration' points to SD p. 50 FOCUS (L856).",
        )
    )
    require(len(coverage) == 24, f"Expected 24 mechanical_coverage entries, found {len(coverage)}")
    require({c["source_ref"] for c in coverage} == set(scope_ids), "mechanical_coverage must cover all 11 scoped passages")

    # Confirm zero live input drift.
    verify_inputs(ROOT, pins)
    candidate_screen_summary = {
        "projected_snapshot": proj_audit["snapshot"],
        "source_snapshot": proj_audit["source_snapshot"],
        "passages": proj_audit["passages"],
        "nonblank_lines": proj_audit["nonblank_lines"],
        "candidate_lines": proj_audit["candidate_lines"],
        "citation_failures": proj_audit["citation_failures"],
        "assertions": proj_audit["assertions"],
    }
    return (
        rows,
        index,
        coverage,
        dict(
            inputs=pins,
            book_sources=sources,
            links=stats,
            shared_evidence=len(evidence),
            tier_checks=30,
            duration_checks=6,
            scoped_focus_passages={"SD": 33, "CS1": 17, "CS2": 0, "CS3": 8},
            registered_activations=[
                dict(
                    id=nid,
                    label=old_reg[nid]["label"],
                    kind=old_reg[nid]["kind"],
                    baseline_registry_degree=int(old_reg[nid]["degree"]),
                    projected_degree=int(nodes[nid]["degree"]),
                )
                for nid in sorted(ACTIVATE)
            ],
            analyst_evidence=dict(
                scope_file=str(SCOPE_FILE),
                scope_checksum=pins[str(SCOPE_FILE)],
                original_inventory=str(ORIG_ANALYST),
                original_inventory_checksum=pins[str(ORIG_ANALYST)],
                successor_inventory=str(SUCC_ANALYST),
                successor_inventory_checksum=SUCC_ANALYST_PIN,
                lineage=str(SUCC_LINEAGE),
                lineage_checksum=SUCC_LINEAGE_PIN,
                source_snapshot=proj_audit["source_snapshot"],
            ),
            candidate_review=candidate_screen_summary,
            expected_removal_tests=expected_removal_tests,
            preserved_assertions=1850,
            projected_assertions=len(graph.edges),
            projected_nodes=len(nodes),
            projected_registry=len(registry.rows),
            touched_nodes={i: {"before": old_nodes.get(i), "after": nodes[i]} for i in sorted(touched)},
        ),
    )


def outputs(projection, tests):
    rows, index, coverage, summary = projection
    require(
        tests["ran"]
        and tests["passed"]
        and tests["tests"] > tests["skipped"]
        and not tests["errors"]
        and not tests["failures"],
        tests,
    )
    pins = summary["inputs"]
    edges = _rows_csv(rows).encode()
    parts = dict(
        edge_csv=str(CSV),
        edge_csv_checksum=digest(edges),
        edge_csv_rows=len(rows),
        operation_index_checksum=digest(
            json.dumps(index, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
    )
    base = yaml.safe_load((ROOT / DEC).read_bytes())
    env = {
        k: base[k]
        for k in (
            "schema_version",
            "ruleset_id",
            "book_id",
            "source_id",
            "packet_id",
            "constitution_version",
            "revision",
            "supersedes",
        )
    }
    reg = base["baseline"]["nodes_registry"]
    canon = base["baseline"]["canonical_edges"]
    prov = dict(
        builder_tool=TOOL_NAME,
        builder_version=TOOL_VERSION,
        test_result=tests,
        decision_inputs=[dict(id=KEY, path=str(DEC), checksum=PIN)],
        canonical_source=canon["path"],
        canonical_checksum=canon["checksum"],
        canonical_rows_read=canon["rows"],
        registry_source=reg["path"],
        registry_checksum=reg["checksum"],
        registry_rows_read=reg["rows"],
        integrated_baseline=str(BASE),
        integrated_baseline_checksum=pins[str(BASE)],
        book_sources=summary["book_sources"],
        analyst_evidence=summary["analyst_evidence"],
    )
    report = json_bytes(
        dict(
            **env,
            **parts,
            **summary,
            gup_id=GID,
            test_result=tests,
            findings=[],
            coverage=coverage,
            input_provenance=prov,
        )
    )
    changes = {
        k: [dict(rows[e["csv_row"] - 1], ref=e["ref"]) for e in index[k]]
        for k in ("additions", "pending_additions")
    }
    gup = dict(
        **env,
        **parts,
        id=GID,
        status="proposed",
        artifact_kind="decision_migration",
        lineage_id="MIG-" + KEY,
        authority=[KEY],
        provenance=prov,
        validation_report=str(REPORT),
        validation_report_checksum=digest(report),
        validation_summary=dict(errors=0, warnings=0),
        findings=[],
        unresolved_escalations=[],
        approval_ready=True,
        mechanical_coverage=coverage,
        node_changes=dict(
            additions_proposed=[],
            activate_registered=sorted(ACTIVATE),
            relabels=[],
            replacements=[],
        ),
        edge_changes=dict(**changes, updates=[], removals=[]),
        canonical_changes=[],
        canonical_removals=[],
        operation_index=index,
        counts=dict(
            decisions=1,
            nodes_added=0,
            registered_activations=len(ACTIVATE),
            canonical_row_net_change=len(rows),
            rows_removed=0,
            edge_field_updates=0,
        ),
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=(
                "Independently audit all 17 Core (SD) Focus additions, 6 registered monster activations, "
                "both explicit_replacement overrides, and all 11 scoped passages under Mechanical Coverage 1.0 "
                "using an independently sealed blind reviewer.json before approving any rows."
            ),
        ),
    )
    return [
        Output(ROOT / CSV, edges),
        Output(ROOT / REPORT, report),
        Output(ROOT / GUP, _dump(gup).encode(), artifact_schemas(ROOT, "gup", "shadowdark")),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true", help="Run Builder tests and publish once")
    args = parser.parse_args()
    projection = project()
    if args.publish:
        from .cli import run_tests

        tests = run_tests(ROOT / "tooling/builder/tests")
    else:
        tests = json.loads((ROOT / REPORT).read_bytes())["test_result"]
    files = outputs(projection, tests)
    companions = [(ROOT / GUP).with_suffix(s) for s in (".pending.csv", ".blocked.csv", ".nodes.csv")]
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    if args.publish:
        preflight_create_only([f.path for f in files] + companions, GID)
        publish(ROOT, files, companions=companions, expected_inputs=projection[-1]["inputs"])
    for f in files:
        require(f.path.read_bytes() == f.content, f.path)
    require(not any(p.exists() for p in companions), "Unexpected companion")
    print(GID, digest(files[-1].content))


if __name__ == "__main__":
    main()
