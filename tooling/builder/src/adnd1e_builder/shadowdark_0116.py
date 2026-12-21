"""Build the bounded additive supplement Focus migration (DEC-2026-0116).

Never writes canonical data or live sidecars.
"""
from __future__ import annotations

import argparse
import csv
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
from shadowdark import retrieval
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_book_edges
import validate_passages
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only

ROOT = Path(__file__).resolve().parents[4]
SD = Path("rulesets/shadowdark")
BOOKS = Path("books/shadowdark")
KEY = "DEC-2026-0116"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:e4402c19fa62e9c70a5c1be243618755523da5ecadb431ce77f9f792d984a246"
BASE = SD / "manifests/INT-20261220-003.json"
CANDIDATES = Path("reports/shadowdark_focus_candidates.csv")
GID = f"GUP-MIG-{KEY}-r01"
GUP = BOOKS / f"sd/artifacts/gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
FOCUS = "rule_focus"

# (book, section, edge_type, target_id, aspect, condition, polarity)
# All 25 rows originate at rule_focus, use derived polarity, and remain optional.
# Numeric counts, damage dice, DCs, and attack bonuses stay in source prose.
EFFECTS = [
    # 15 CS1 Witch spells — sustained duration (FEEDS_INTO)
    ("CS1", "BEGUILE", "FEEDS_INTO", "spell_beguile", "sustained duration", "", "neutral"),
    ("CS1", "BROOMSTICK", "FEEDS_INTO", "spell_broomstick", "sustained duration", "", "neutral"),
    ("CS1", "CACKLEROT", "FEEDS_INTO", "spell_cacklerot", "sustained duration", "", "neutral"),
    ("CS1", "CAT\u02bcS EYE", "FEEDS_INTO", "spell_cats_eye", "sustained duration", "", "neutral"),
    ("CS1", "FOG", "FEEDS_INTO", "spell_fog", "sustained duration", "", "neutral"),
    ("CS1", "GLASSBONES", "FEEDS_INTO", "spell_glassbones", "sustained duration", "", "neutral"),
    ("CS1", "HYPNOTIZE", "FEEDS_INTO", "spell_hypnotize", "sustained duration", "", "neutral"),
    ("CS1", "NIGHTMARE", "FEEDS_INTO", "spell_nightmare", "sustained duration", "", "neutral"),
    ("CS1", "OAK, ASH, THORN", "FEEDS_INTO", "spell_oak_ash_thorn", "sustained duration", "", "neutral"),
    ("CS1", "PIN DOLL", "FEEDS_INTO", "spell_pin_doll", "sustained duration", "", "neutral"),
    ("CS1", "PUPPET", "FEEDS_INTO", "spell_puppet", "sustained duration", "", "neutral"),
    ("CS1", "SPIDERSILK", "FEEDS_INTO", "spell_spidersilk", "sustained duration", "", "neutral"),
    ("CS1", "SWARM", "FEEDS_INTO", "spell_swarm", "sustained duration", "", "neutral"),
    ("CS1", "VOID STARE", "FEEDS_INTO", "spell_void_stare", "sustained duration", "", "neutral"),
    ("CS1", "WITCHLIGHT", "FEEDS_INTO", "spell_witchlight", "sustained duration", "", "neutral"),
    # 2 distinct CS1 Focus gates (Nightmare lethal fright + Pin Doll repeatable pin action)
    (
        "CS1",
        "NIGHTMARE",
        "GATES",
        "spell_nightmare",
        "lethal fright",
        "when focus is sustained without interruption",
        "enables",
    ),
    (
        "CS1",
        "PIN DOLL",
        "GATES",
        "spell_pin_doll",
        "repeatable pin action",
        "on caster's turn while focusing",
        "enables",
    ),
    # 7 CS3 Seer spells — sustained duration (FEEDS_INTO)
    ("CS3", "CAST OUT", "FEEDS_INTO", "spell_cast_out", "sustained duration", "", "neutral"),
    ("CS3", "CHANT", "FEEDS_INTO", "spell_chant", "sustained duration", "", "neutral"),
    ("CS3", "HALLUCINATE", "FEEDS_INTO", "spell_hallucinate", "sustained duration", "", "neutral"),
    ("CS3", "SOULBIND", "FEEDS_INTO", "spell_soulbind", "sustained duration", "", "neutral"),
    ("CS3", "WOLFSHAPE", "FEEDS_INTO", "spell_wolfshape", "sustained duration", "", "neutral"),
    ("CS3", "WORLD SERPENT", "FEEDS_INTO", "spell_world_serpent", "sustained duration", "", "neutral"),
    ("CS3", "WORLD TREE", "FEEDS_INTO", "spell_world_tree", "sustained duration", "", "neutral"),
    # 1 CS3 monster Focus spell — Oracle Berserk only (FEEDS_INTO)
    ("CS3", "ORACLE", "FEEDS_INTO", "monster_oracle", "sustained duration", "Berserk spell", "neutral"),
]

SHARED_SUPPORT = {
    "spell_scrying": {
        "assertion_id": "909ffe3a3a400b74549f1b254d2ce1781d4bb964ef4fffc9a8c8938747d919e5",
        "sd_passage_id": "shadowdark:SD:magic:spells:scrying",
        "cs1_passage_id": "shadowdark:CS1:magic:spells:scrying",
        "section": "SCRYING",
    },
    "spell_shapechange": {
        "assertion_id": "2d6a3289d2be8f3bd41a75c77ae895b85c71258da449120727fbbfa74e6d4fce",
        "sd_passage_id": "shadowdark:SD:magic:spells:shapechange",
        "cs1_passage_id": "shadowdark:CS1:magic:spells:shapechange",
        "section": "SHAPECHANGE",
    },
}

REQUIRED_SUPPLEMENT_EFFECTS = {
    (
        "shadowdark:CS1:magic:spells:nightmare",
        "FEEDS_INTO",
        "sustained duration",
    ),
    (
        "shadowdark:CS1:magic:spells:nightmare",
        "GATES",
        "lethal fright",
    ),
    (
        "shadowdark:CS1:magic:spells:pin-doll",
        "FEEDS_INTO",
        "sustained duration",
    ),
    (
        "shadowdark:CS1:magic:spells:pin-doll",
        "GATES",
        "repeatable pin action",
    ),
    (
        "shadowdark:CS3:monsters:oracle",
        "FEEDS_INTO",
        "sustained duration",
    ),
}


def require(ok, message):
    if not ok:
        raise ValueError(str(message))


def aid(row):
    return compute_assertion_id("shadowdark", row)


def inputs():
    pins = {str(DEC): PIN}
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
        Path("schemas/shadowdark/graph/gup.schema.json"),
    ):
        pins[str(p)] = digest((ROOT / p).read_bytes())
    verify_inputs(ROOT, pins)
    require(yaml.safe_load((ROOT / SD / "ruleset.yaml").read_bytes())["constitution_version"] == "1.9", "Wrong version")
    # Live INT-20261220-003 sidecar must still verify at 41 records (never mutated by Builder).
    _, live_evidence = retrieval.verified_snapshot()
    require(len(live_evidence) == 41, f"Expected 41 live baseline evidence records, found {len(live_evidence)}")

    sources = []
    all_passages = []
    by_book_section = {}
    supplement_focus = {"CS1": {}, "CS2": {}, "CS3": {}}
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
            if p["unit_type"] in ("spell", "monster"):
                k = (code, p["unit_type"], p["section"])
                require(k not in by_book_section, f"Duplicate {k}")
                by_book_section[k] = p
            if code in supplement_focus and p["unit_type"] != "front_matter" and "focus" in p["text"].lower():
                supplement_focus[code][p["passage_id"]] = p

    require(len(supplement_focus["CS1"]) == 17, f"CS1 Focus count drift: {len(supplement_focus['CS1'])}")
    require(len(supplement_focus["CS2"]) == 0, f"CS2 negative control drift: {len(supplement_focus['CS2'])}")
    require(len(supplement_focus["CS3"]) == 8, f"CS3 Focus count drift: {len(supplement_focus['CS3'])}")

    # Cross-check reports/shadowdark_focus_candidates.csv (22 missing + 2 secondary evidence).
    with (ROOT / CANDIDATES).open(newline="", encoding="utf-8") as f:
        cand_rows = list(csv.DictReader(f))
    require(len(cand_rows) == 24, f"Candidate CSV row drift: {len(cand_rows)}")
    missing_targets = {r["target_id"] for r in cand_rows if r["review"] == "missing path"}
    secondary_targets = {
        r["target_id"]: r["existing_assertion_id"] for r in cand_rows if r["review"] == "secondary evidence"
    }
    require(len(missing_targets) == 22, "Expected 22 missing-path spell targets")
    require(
        secondary_targets == {k: v["assertion_id"] for k, v in SHARED_SUPPORT.items()},
        "Secondary evidence targets disagree with DEC-2026-0116",
    )

    return pins, sources, all_passages, by_book_section, supplement_focus, missing_targets


def _verify_effect_source(book, section, edge_type, target_id, aspect, condition, passage):
    text_lower = passage["text"].lower()
    if edge_type == "FEEDS_INTO" and target_id.startswith("spell_"):
        require(passage["unit_type"] == "spell", f"Not a spell passage: {passage['passage_id']}")
        require(retrieval.FOCUS_DURATION_RE.search(passage["text"]), f"Missing Focus duration: {passage['passage_id']}")
    elif edge_type == "GATES" and target_id == "spell_nightmare":
        require(
            "successfully focus on this spell" in text_lower and "dies of fright" in text_lower,
            f"Missing Nightmare lethal-fright gate text: {passage['passage_id']}",
        )
    elif edge_type == "GATES" and target_id == "spell_pin_doll":
        require(
            "on your turn while focusing on this spell" in text_lower and "push a pin into the doll" in text_lower,
            f"Missing Pin Doll repeatable-pin gate text: {passage['passage_id']}",
        )
    elif edge_type == "FEEDS_INTO" and target_id == "monster_oracle":
        require(passage["unit_type"] == "monster", f"Not a monster passage: {passage['passage_id']}")
        require(
            "berserk (wis spell)." in text_lower and "focus." in text_lower and condition == "Berserk spell",
            f"Missing Oracle Berserk Focus text or scope: {passage['passage_id']}",
        )
    else:
        raise ValueError(f"Unsupported effect specification: {(book, section, edge_type, target_id, aspect)}")


def plan(graph, registry, by_book_section, missing_targets):
    labels = graph.node_labels()
    registered = {r.values["id"]: r.values for r in registry.rows}
    require(len(graph.edges) == 1825, f"Expected 1825 baseline edges, found {len(graph.edges)}")
    require(len(graph.nodes) == 744, f"Expected 744 baseline nodes, found {len(graph.nodes)}")
    require(len(registry.rows) == 1045, f"Expected 1045 baseline registry rows, found {len(registry.rows)}")
    require(FOCUS in labels and FOCUS in registered, "Missing rule_focus")

    # Verify all required effects including both gates and Oracle Berserk are present.
    duration_spell_targets = {
        target_id
        for _, _, edge_type, target_id, aspect, _, _ in EFFECTS
        if edge_type == "FEEDS_INTO" and target_id.startswith("spell_") and aspect == "sustained duration"
    }
    require(duration_spell_targets == missing_targets, "Missing or extra supplement Focus duration spell")

    rows = []
    seen_required = set()
    for code, section, edge_type, target_id, aspect, condition, polarity in EFFECTS:
        require(code in ("CS1", "CS3"), f"Out-of-scope book: {code}")
        require(target_id in labels and target_id in registered, f"Target not already canonical/registered: {target_id}")
        require(target_id not in SHARED_SUPPORT, f"Shared spell must not emit duplicate CSV row: {target_id}")
        unit_type = "monster" if target_id.startswith("monster_") else "spell"
        p = by_book_section[code, unit_type, section]
        require(p["is_optional"], f"Expected optional supplement passage: {p['passage_id']}")
        _verify_effect_source(code, section, edge_type, target_id, aspect, condition, p)
        seen_required.add((p["passage_id"], edge_type, aspect))
        rows.append(
            dict(
                source_id=FOCUS,
                source_label=labels[FOCUS],
                edge_type=edge_type,
                target_id=target_id,
                target_label=labels[target_id],
                aspect=aspect,
                condition=condition,
                polarity=polarity,
                polarity_basis="derived",
                book=code,
                page=str(p["page_start"]),
                section=section,
                evidence="explicit_rule",
                **{"pass": "1"},
                status="optional",
                supersession_basis="",
                general_rule_id="",
                review_flag="",
            )
        )

    missing_gates = REQUIRED_SUPPLEMENT_EFFECTS - seen_required
    require(not missing_gates, f"Missing required distinct Focus effect(s): {sorted(missing_gates)}")
    require(len(rows) == 25, f"Expected 25 rows, built {len(rows)}")
    require(len(set(map(aid, graph.edges + rows))) == 1825 + len(rows), "Duplicate assertion")

    # Verify both shared Core duration assertions remain present and unmodified.
    existing_by_aid = {aid(r): r for r in graph.edges}
    for target_id, spec in SHARED_SUPPORT.items():
        row = existing_by_aid.get(spec["assertion_id"])
        require(row is not None, f"Missing retained shared assertion for {target_id}")
        require(
            row["source_id"] == FOCUS
            and row["edge_type"] == "FEEDS_INTO"
            and row["target_id"] == target_id
            and row["aspect"] == "sustained duration"
            and row["book"] == "SD"
            and row["status"] == "core",
            f"Retained shared assertion drift for {target_id}",
        )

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
    pins, sources, all_passages, by_book_section, supplement_focus, missing_targets = inputs()
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    rows, index = plan(graph, registry, by_book_section, missing_targets)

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
    require(nodes.keys() == old_nodes.keys(), "Unexpected node addition or removal")
    graph.nodes = [nodes[i] for i in old_nodes]

    touched = {e[k] for e in rows for k in ("source_id", "target_id")}
    require(len(touched) == 24, f"Expected 24 touched endpoints, found {len(touched)}")
    require(not (touched & SHARED_SUPPORT.keys()), "Shared targets must not have canonical degree changes")
    for r in registry.rows:
        nid = r.values["id"]
        if nid in touched:
            r.values["degree"] = nodes[nid]["degree"]
        else:
            require(r.values == old_reg[nid], f"Unrelated registry row changed: {nid}")
    require(all(old_nodes[i] == nodes[i] for i in old_nodes.keys() - touched), "Unrelated canonical node changed")

    # Verify exact DEC-2026-0116 projected degrees.
    require(int(nodes[FOCUS]["degree"]) == 56, f"Expected rule_focus degree 56, got {nodes[FOCUS]['degree']}")
    require(int(nodes["spell_nightmare"]["degree"]) == 4, "Expected spell_nightmare degree 4")
    require(int(nodes["spell_pin_doll"]["degree"]) == 4, "Expected spell_pin_doll degree 4")
    require(int(nodes["monster_oracle"]["degree"]) == 3, "Expected monster_oracle degree 3")
    other_targets = touched - {FOCUS, "spell_nightmare", "spell_pin_doll", "monster_oracle"}
    require(len(other_targets) == 20, f"Expected 20 other duration targets, got {len(other_targets)}")
    for nid in other_targets:
        require(int(nodes[nid]["degree"]) == 3, f"Expected {nid} degree 3, got {nodes[nid]['degree']}")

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

    # Isolated stage: verify save/load parity, rebuild all 4 link sets, and verify projected evidence.
    links_list = []
    links_by_aid = {}
    stats = {}
    with TemporaryDirectory() as tmp:
        stage = CanonicalPaths(Path(tmp), "shadowdark")
        graph.save(stage)
        registry.save(Path(tmp) / "registry.csv")
        require(Registry.load(Path(tmp) / "registry.csv").rows == registry.rows, "Registry parity")
        require(
            CanonicalGraph.load(stage).to_graph_json() == export == json.loads(stage.graph_json.read_bytes()),
            "Graph parity",
        )
        for code in retrieval.BOOKS:
            folder = ROOT / BOOKS / code.lower() / "jsonl"
            linked, report = link_book_edges(
                code.lower(),
                stage.edges,
                folder / "passages.jsonl",
                Path(tmp) / f"{code.lower()}.links.jsonl",
                Path(tmp) / f"{code.lower()}.report.json",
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
    require(len(links_by_aid) == len(graph.edges) == 1850, "Missing projected links")

    # Projected assertion_evidence.jsonl (45 records: 41 tier + 4 shared Focus duration).
    shared_passages = [p for p in all_passages if p["citation_code"] in retrieval.SHARED_BOOKS]
    evidence_41 = retrieval.build_evidence(graph.edges, graph.node_labels(), shared_passages, include_shared_duration=False)
    require(len(evidence_41) == 41, "Historical 41-record replay drift")
    evidence = retrieval.build_evidence(graph.edges, graph.node_labels(), shared_passages, include_shared_duration=True)
    tier_ev = [r for r in evidence if r["edge_type"] == "CLASSIFIED_AS"]
    dur_ev = [r for r in evidence if r["edge_type"] == "FEEDS_INTO"]
    require(len(evidence) == 45 and len(tier_ev) == 41 and len(dur_ev) == 4, "Projected evidence count mismatch")
    require(all(r["role"] == "support" for r in evidence), "Unexpected conflict role in projected evidence")
    spells = {r["source_node_id"] for r in tier_ev}
    require(len(spells) == 10, "Shared spell tier count")
    for spell in spells:
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            answer = retrieval.lookup_tier(evidence, spell, scope)
            require(not answer["conflicts"] and {s["book"] for s in answer["support"]} == scope, spell)
    for spell in sorted(SHARED_SUPPORT):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            answer = retrieval.lookup_duration(evidence, spell, scope)
            require(answer is not None and {s["book"] for s in answer["support"]} == scope, spell)

    # Scoped direct Focus traversal without text fallback.
    cs1_trav = retrieval.scoped_node_evidence(
        graph.edges, links_list, evidence, all_passages, FOCUS, ["CS1"], require_shared_duration_evidence=True
    )
    cs2_trav = retrieval.scoped_node_evidence(
        graph.edges, links_list, evidence, all_passages, FOCUS, ["CS2"], require_shared_duration_evidence=True
    )
    cs3_trav = retrieval.scoped_node_evidence(
        graph.edges, links_list, evidence, all_passages, FOCUS, ["CS3"], require_shared_duration_evidence=True
    )
    supp_trav = retrieval.scoped_node_evidence(
        graph.edges, links_list, evidence, all_passages, FOCUS, ["CS1", "CS3"], require_shared_duration_evidence=True
    )
    sd_trav = retrieval.scoped_node_evidence(
        graph.edges, links_list, evidence, all_passages, FOCUS, ["SD"], require_shared_duration_evidence=True
    )
    sd_cs1_trav = retrieval.scoped_node_evidence(
        graph.edges, links_list, evidence, all_passages, FOCUS, ["SD", "CS1"], require_shared_duration_evidence=True
    )
    all_spell_dur = retrieval.scoped_node_evidence(
        graph.edges,
        links_list,
        evidence,
        all_passages,
        FOCUS,
        ["SD", "CS1", "CS2", "CS3"],
        edge_types={"FEEDS_INTO"},
        aspect="sustained duration",
        require_shared_duration_evidence=True,
    )
    spell_dur_items = [x for x in all_spell_dur["items"] if x["edge"]["target_id"].startswith("spell_")]
    spell_dur_assertions = {x["assertion_id"] for x in spell_dur_items}
    core_spell_dur_assertions = {
        x["assertion_id"] for x in spell_dur_items if x["edge"]["book"] == "SD" and x["primary"]
    }

    require(set(cs1_trav["passages"]) == set(supplement_focus["CS1"]) and len(cs1_trav["passages"]) == 17, "CS1 Focus mismatch")
    require(set(cs2_trav["passages"]) == set(supplement_focus["CS2"]) and len(cs2_trav["passages"]) == 0, "CS2 Focus mismatch")
    require(set(cs3_trav["passages"]) == set(supplement_focus["CS3"]) and len(cs3_trav["passages"]) == 8, "CS3 Focus mismatch")
    require(
        set(supp_trav["passages"]) == set(supplement_focus["CS1"]) | set(supplement_focus["CS3"])
        and len(supp_trav["passages"]) == 25,
        "Supplement union Focus mismatch",
    )
    require(len(core_spell_dur_assertions) == 24, "Expected 24 Core Focus duration assertions")
    require(len(spell_dur_assertions) == 46 and len(spell_dur_items) == 48, "Expected 46 spell duration assertions / 48 descriptions")
    for target_id, spec in SHARED_SUPPORT.items():
        shared_aid = spec["assertion_id"]
        require(sd_trav["by_assertion"][shared_aid] == [spec["sd_passage_id"]], f"SD-only shared mismatch: {target_id}")
        require(
            set(sd_cs1_trav["by_assertion"][shared_aid]) == {spec["sd_passage_id"], spec["cs1_passage_id"]},
            f"SD+CS1 shared mismatch: {target_id}",
        )
        require(cs1_trav["by_assertion"][shared_aid] == [spec["cs1_passage_id"]], f"CS1-only shared mismatch: {target_id}")

    # Verify two distinct effects on both Nightmare and Pin Doll.
    for target_id, expected_types in (
        ("spell_nightmare", {"FEEDS_INTO", "GATES"}),
        ("spell_pin_doll", {"FEEDS_INTO", "GATES"}),
    ):
        found_types = {
            x["edge"]["edge_type"] for x in cs1_trav["items"] if x["edge"]["target_id"] == target_id
        }
        require(found_types == expected_types, f"Distinct effects missing for {target_id}: {found_types}")

    # Build mechanical_coverage: 25 proposed supplement effects + 2 CS1 shared + 2 SD primary shared.
    coverage = []
    for r in rows:
        unit_type = "monster" if r["target_id"].startswith("monster_") else "spell"
        p = by_book_section[r["book"], unit_type, r["section"]]
        row_aid = aid(r)
        require(links_by_aid[row_aid] == p["passage_id"], f"Link mismatch for {row_aid}")
        coverage.append(
            dict(
                source_ref=p["passage_id"],
                source_id=p["source_id"],
                page=r["page"],
                effect=r["aspect"],
                disposition="proposed",
                references=[row_aid],
                basis=f"{r['source_label']} {r['edge_type']} {r['target_label']} ({r['condition'] or r['aspect']})",
            )
        )
    for target_id, spec in sorted(SHARED_SUPPORT.items()):
        shared_aid = spec["assertion_id"]
        for book, pid_key, note in (
            ("CS1", "cs1_passage_id", "CS1 secondary description supporting retained Core Focus duration"),
            ("SD", "sd_passage_id", "SD primary description for retained Core Focus duration"),
        ):
            p = by_book_section[book, "spell", spec["section"]]
            require(p["passage_id"] == spec[pid_key], f"Shared passage mismatch for {target_id}/{book}")
            coverage.append(
                dict(
                    source_ref=p["passage_id"],
                    source_id=p["source_id"],
                    page=str(p["page_start"]),
                    effect="sustained duration",
                    disposition="represented",
                    references=[shared_aid],
                    basis=f"Focus FEEDS_INTO {graph.node_labels()[target_id]} ({note})",
                )
            )

    supp_covered_passages = {c["source_ref"] for c in coverage if c["source_ref"].startswith(("shadowdark:CS1:", "shadowdark:CS3:"))}
    require(
        supp_covered_passages == set(supplement_focus["CS1"]) | set(supplement_focus["CS3"]),
        "Supplement mechanical_coverage passage gap",
    )
    require(len(coverage) == 29, f"Expected 29 mechanical_coverage entries, found {len(coverage)}")

    # Confirm zero live input drift.
    verify_inputs(ROOT, pins)
    return (
        rows,
        index,
        coverage,
        dict(
            inputs=pins,
            book_sources=sources,
            links=stats,
            shared_evidence_baseline=41,
            shared_evidence_projected=len(evidence),
            shared_evidence_tier_rows=len(tier_ev),
            shared_evidence_duration_rows=len(dur_ev),
            tier_checks=3 * len(spells),
            duration_checks=3 * len(SHARED_SUPPORT),
            spell_duration_assertions=len(spell_dur_assertions),
            spell_duration_descriptions=len(spell_dur_items),
            core_spell_duration_assertions=len(core_spell_dur_assertions),
            scoped_focus_passages={
                "CS1": len(cs1_trav["passages"]),
                "CS2": len(cs2_trav["passages"]),
                "CS3": len(cs3_trav["passages"]),
                "supplement_union": len(supp_trav["passages"]),
            },
            projected_duration_evidence=dur_ev,
            preserved_assertions=1825,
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
        node_changes=dict(additions_proposed=[], activate_registered=[], relabels=[], replacements=[]),
        edge_changes=dict(**changes, updates=[], removals=[]),
        canonical_changes=[],
        canonical_removals=[],
        operation_index=index,
        counts=dict(
            decisions=1,
            nodes_added=0,
            registered_activations=0,
            canonical_row_net_change=len(rows),
            rows_removed=0,
            edge_field_updates=0,
        ),
        handoff=dict(
            next_role="reviewer",
            readiness="ready",
            blocking_ids=[],
            reason=(
                "Independently audit CS1 and CS3 Focus sources in both directions, the 22 supplement "
                "spell durations, the two distinct Focus gates (Nightmare and Pin Doll), Oracle Berserk "
                "scope, and the projected 45-record shared evidence before approving any rows."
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
