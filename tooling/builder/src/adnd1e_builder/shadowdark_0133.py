"""Build DEC-2026-0133 / DEC-2026-0134 r02 (D05 & 46 CS1 Witch headings + 269-record paired spell-list evidence).

Preserves r01 historical replay (`--revision 1`) while generating and publishing deterministic r02
(`GUP-MIG-DEC-2026-0133-r02`, superseding `GUP-MIG-DEC-2026-0133-r01` and consuming
`REV-GUP-MIG-DEC-2026-0133-r01-r01`) under `[DEC-2026-0133, DEC-2026-0134]`.
"""
import argparse
import csv
import io
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import sys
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
KEY_SUPP = "DEC-2026-0134"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
DEC_SUPP = SD / f"escalations/decisions/{KEY_SUPP}.yaml"
PIN = "sha256:8f9728c1f6b5dd77cc47b6dcc0f94aed8cd0bad8327d3bb45e94c6c2165cda18"
PIN_SUPP = "sha256:0e517a9823ce953832ce38df27668346027487e348aa7b6c9f308644ac2d7f1a"
BASE = SD / "manifests/INT-20261224-002.json"
ART = BOOKS / "sd/artifacts"

REV_ID = "REV-GUP-MIG-DEC-2026-0133-r01-r01"
REV_PATH = ART / f"reviews/{REV_ID}.yaml"
REV_PIN = "sha256:bf23655c87b764b8830c870e98dc8828c2dd62283b00a78b2d4df079374ad853"
REV_EV_DIR = ART / f"reviews/{REV_ID}.evidence"

GID_R01 = f"GUP-MIG-{KEY}-r01"
GUP_R01 = ART / f"gup/{GID_R01}.yaml"
CSV_R01 = GUP_R01.with_suffix(".edges.csv")
REPORT_R01 = Path(f"build/reports/{GID_R01}.validation.json")
PROJECTION_R01 = ART / f"evidence/{KEY}/r01/projection.json"

GID = f"GUP-MIG-{KEY}-r02"
GUP = ART / f"gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJECTION = ART / f"evidence/{KEY}/r02/projection.json"
EDGE = str(SD / "canonical/edges_master.csv")
REG = str(SD / "registries/nodes.csv")
TEST = "tooling/tests/test_shadowdark_0133.py"

R01_PINS = {
    str(PROJECTION_R01): "sha256:0eccd5dc674391faf35030ac7c141315f8877feb9b4c017e26d59cca929de090",
    str(CSV_R01): "sha256:eccf2ca19d2a0330416a35c594212e504e0d36be816e242f028bd2a5ebdc1cf3",
    str(REPORT_R01): "sha256:855db8e6a5b43709dda28c767a95263ccd8f9484ee37167ca70f3af3ec733d41",
    str(GUP_R01): "sha256:b845a7a44937c087a462f62879b8d3aa83224293b09e5513d4ec9129cbc42fa2",
}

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
        rs["historical_gur_constitution_versions"]
        == ["1.0", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8", "1.9"],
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


def inputs(*, include_supp=True):
    verify_inputs(ROOT, {str(DEC): PIN})
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(doc["id"] == KEY and doc["constitution_version"] == "1.10", "Decision identity/version mismatch")
    pins = {e["path"]: e["checksum"] for e in doc["evidence"]}
    pins.update({g["path"]: g["checksum"] for g in doc["governance_pins"]})
    pins.update({str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})

    supp_doc = None
    if include_supp:
        verify_inputs(ROOT, {str(DEC_SUPP): PIN_SUPP})
        supp_doc = yaml.safe_load((ROOT / DEC_SUPP).read_bytes())
        require(supp_doc["id"] == KEY_SUPP and supp_doc["constitution_version"] == "1.10", "DEC-2026-0134 mismatch")
        for e in supp_doc["evidence"]:
            pins[e["path"]] = e["checksum"]
        for g in supp_doc["governance_pins"]:
            require(pins.get(g["path"], g["checksum"]) == g["checksum"], g["path"])
            pins[g["path"]] = g["checksum"]
        pins[str(DEC_SUPP)] = PIN_SUPP
        pins[str(REV_PATH)] = REV_PIN
        pins.update(R01_PINS)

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
    require(
        release["validator_release"]
        == dict(path=str(BOOKS / "sd/jsonl/validations/sd-steward-intake/r01.json"), checksum=VAL_PINS["sd"][1]),
        "SD validator release mismatch",
    )

    for path in (
        str(SD / "profiles/mechanical_aliases.json"),
        "tooling/common/shadowdark/retrieval.py",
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
    return doc, supp_doc, pins, release["data"], inv, audit["snapshot"]


def plan(doc, edges, lookup):
    spec = doc["canonical_migration"]
    updates_spec = spec["updates"]
    require(len(updates_spec) == 46, f"Expected 46 updates, got {len(updates_spec)}")

    cs1_tiers = {
        e["source_id"]: (e["page"], e["section"])
        for e in edges
        if e["book"] == "CS1" and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"].startswith("rule_spell_tier_")
    }
    require(len(cs1_tiers) == 36, "Expected 36 CS1-only spell tier rows")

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
        require(
            before["book"] == "CS1" and before["edge_type"] == "CLASSIFIED_AS" and before["target_id"] == "class_witch",
            line,
        )
        require(before["section"] == "WITCH SPELLS", line)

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
        edits.append(dict(
            entry, before=before, after=after, authority=KEY,
            target_passage_id=pid, projected_link_status=op["projected_link_status"],
        ))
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
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in old.items()},
        {i: r["kind"] for i, r in old.items()},
        {},
        tier2_enabled=False,
    )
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


def verify_missing_support_and_book_scopes(
    edges,
    links_list,
    evidence,
    all_passages,
    missing_support,
):
    """Verify exact 269-record match against missing_support.json and all 15 nonempty book combinations."""
    _, baseline_ev = retrieval.verified_snapshot()
    require(len(baseline_ev) == 45, f"Live baseline evidence drift: {len(baseline_ev)}")
    unbound = lambda entries: [{k: v for k, v in e.items() if k != "snapshot_sha256"} for e in entries]
    baseline_set = {json.dumps(r, sort_keys=True) for r in unbound(baseline_ev)}
    projected_unbound = unbound(evidence)
    require(len(evidence) == 269, f"Expected 269 projected evidence records, got {len(evidence)}")
    kept = [r for r in projected_unbound if json.dumps(r, sort_keys=True) in baseline_set]
    added = [r for r in projected_unbound if json.dumps(r, sort_keys=True) not in baseline_set]
    require(len(kept) == 45 and len(added) == 224, f"Expected 45 kept + 224 added, got {len(kept)} + {len(added)}")

    # Verify exact match to missing_support.json (112 assertions x 2 paired records = 224)
    by_aid = {}
    for r in added:
        by_aid.setdefault(r["assertion_id"], []).append(r)
    require(len(by_aid) == 112 == len(missing_support), "Added assertion count disagrees with missing_support.json")
    for item in missing_support:
        pair = by_aid[item["ref"]]
        require(len(pair) == 2, item)
        primaries = [r for r in pair if r["primary"]]
        secondaries = [r for r in pair if not r["primary"]]
        require(len(primaries) == 1 and len(secondaries) == 1, item)
        p_rec, s_rec = primaries[0], secondaries[0]
        book = item["source_ref"].split(":")[1]
        expected_cls = "class_witch" if book == "CS1" else "class_seer"
        require(
            p_rec["passage_id"] == item["selected"]
            and s_rec["passage_id"] == item["source_ref"]
            and p_rec["source_node_id"] == s_rec["source_node_id"] == item["affected"]
            and p_rec["target_node_id"] == s_rec["target_node_id"] == item["target"]
            and p_rec["book"] == s_rec["book"] == book
            and p_rec["role"] == s_rec["role"] == "support"
            and p_rec["list_class_id"] is None
            and s_rec["list_class_id"] == expected_cls,
            item,
        )
        if item["target"].startswith("rule_spell_tier_"):
            t = int(item["target"].removeprefix("rule_spell_tier_"))
            require(p_rec["observed_tier"] == s_rec["observed_tier"] == t, item)
        else:
            require(p_rec["observed_tier"] is None and s_rec["observed_tier"] is None, item)

    # Verify all 15 nonempty book combinations of {SD, CS1, CS2, CS3}
    support_only = [r for r in evidence if r["role"] == "support"]
    combos = [
        combo
        for size in range(1, len(retrieval.BOOKS) + 1)
        for combo in itertools.combinations(retrieval.BOOKS, size)
    ]
    require(len(combos) == 15, "Expected 15 book combinations")
    for combo in combos:
        enabled = set(combo)
        # 1. Shared SD+CS1 tier (Shapechange = Tier 5; p.70 errata fixed in DEC-2026-0112, 0 conflicts)
        sh = retrieval.lookup_tier(evidence, "spell_shapechange", combo)
        if enabled & {"SD", "CS1"}:
            require(
                sh is not None
                and sh["tier"] == 5
                and not sh["conflicts"]
                and all(r["book"] in enabled for r in sh["support"]),
                combo,
            )
        else:
            require(sh is None, combo)
        # 2. CS1-only Witch spell tier (Cauldron = Tier 1) — must not collide with class_witch evidence
        ca = retrieval.lookup_tier(evidence, "spell_cauldron", combo)
        if "CS1" in enabled:
            require(ca is not None and ca["tier"] == 1 and len(ca["support"]) == 2
                    and {r["passage_id"] for r in ca["support"]}
                    == {"shadowdark:CS1:magic:spells:cauldron", "shadowdark:CS1:magic:witch-spell-list:tier-1"}, combo)
        else:
            require(ca is None, combo)
        # 3. CS3 Seer spell tier (Chant = Tier 1) — must not collide with class_seer evidence
        ch = retrieval.lookup_tier(evidence, "spell_chant", combo)
        if "CS3" in enabled:
            require(ch is not None and ch["tier"] == 1 and len(ch["support"]) == 2
                    and {r["passage_id"] for r in ch["support"]}
                    == {"shadowdark:CS3:magic:seer-spells:chant", "shadowdark:CS3:magic:seer-spell-list:tier-1"}, combo)
        else:
            require(ch is None, combo)
        # 4. Shared Focus duration (Scrying)
        dur = retrieval.lookup_duration(evidence, "spell_scrying", combo)
        if enabled & {"SD", "CS1"}:
            require(dur is not None and all(r["book"] in enabled for r in dur["support"]), combo)
        else:
            require(dur is None, combo)
        # 5. Scoped node traversal (disabled-book exclusion + list witness reachability)
        sc_cauldron = retrieval.scoped_node_evidence(
            edges, links_list, support_only, all_passages, "spell_cauldron", combo,
            edge_types=("CLASSIFIED_AS",),
        )
        if "CS1" in enabled:
            require("shadowdark:CS1:magic:witch-spell-list:tier-1" in sc_cauldron["passages"]
                    and "shadowdark:CS1:magic:spells:cauldron" in sc_cauldron["passages"], combo)
        else:
            require(not sc_cauldron["items"], combo)
        sc_chant = retrieval.scoped_node_evidence(
            edges, links_list, support_only, all_passages, "spell_chant", combo,
            edge_types=("CLASSIFIED_AS",),
        )
        if "CS3" in enabled:
            require("shadowdark:CS3:magic:seer-spell-list:tier-1" in sc_chant["passages"]
                    and "shadowdark:CS3:magic:seer-spells:chant" in sc_chant["passages"], combo)
        else:
            require(not sc_chant["items"], combo)
    return dict(
        total_records=len(evidence),
        preserved_prior_records=len(kept),
        added_paired_records=len(added),
        verified_missing_support_pairs=len(missing_support),
        book_combinations_verified=len(combos),
    )


def verify_staged_importer(nodes_export, edges, all_passages, links_list, evidence):
    """Run local-rag/build_database.py project() in memory on the staged r02 release."""
    import types
    lr_dir = str(ROOT / "local-rag")
    if lr_dir not in sys.path:
        sys.path.insert(0, lr_dir)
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
    registry = yaml.safe_load((ROOT / SD / "registries/books.yaml").read_bytes())
    books = [b for b in registry["books"] if b["citation_code"] in retrieval.BOOKS]
    plan_obj = bd.project(nodes_export, edges, books, all_passages, links_list, evidence, {})
    require(len(plan_obj.rows["Entity"]) == 764, "Importer entity count drift")
    require(len(plan_obj.rows["Assertion"]) == 1991, "Importer assertion count drift")
    require(len(plan_obj.rows["EVIDENCE"]) == len(evidence), "Importer evidence count drift")
    return {k: len(v) for k, v in plan_obj.rows.items()}


def stage(graph, registry, scope, release, operations, *, include_supp=True):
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

    links_list = []
    link_records_by_aid = {}
    all_passages = []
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
            raw_p = (src_folder / "passages.jsonl").read_bytes()
            (dst_folder / "passages.jsonl").write_bytes(raw_p)
            all_passages.extend(json.loads(l) for l in raw_p.decode("utf-8").splitlines() if l.strip())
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
            links_list.extend(linked)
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
            patch.object(retrieval, "has_integrated_supplement_spell_lists", return_value=include_supp),
        ):
            snap_edges, evidence = retrieval._snapshot(
                include_shared_duration=True,
                require_post_split=True,
                include_supplement_spell_lists=include_supp,
            )
            require(snap_edges == graph.edges, "Staged snapshot edge drift")
            ev_path.write_text(retrieval._serialize(evidence), encoding="utf-8")
            ver_edges, ver_evidence = retrieval.verified_snapshot(
                ev_path,
                include_shared_duration=True,
                require_post_split=True,
                include_supplement_spell_lists=include_supp,
            )
            require(ver_edges == graph.edges and ver_evidence == evidence, "Staged verified_snapshot mismatch")

        require(len(link_records_by_aid) == len(graph.edges) == 1991, "Incomplete links")
        audit, audit_graph = ma.scan(stage_root, "shadowdark", only=set(scope), blind=False)
        require(not audit["citation_failures"], "Projected citation failure")
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))

        supp_summary = None
        reconcile_summary = None
        importer_summary = None
        if include_supp:
            missing_support = json.loads((ROOT / REV_EV_DIR / "missing_support.json").read_bytes())
            supp_summary = verify_missing_support_and_book_scopes(
                graph.edges, links_list, evidence, all_passages, missing_support,
            )
            analyst_inv = json.loads((ROOT / REV_EV_DIR / "analyst.json").read_bytes())
            reviewer_inv = json.loads((ROOT / REV_EV_DIR / "reviewer.json").read_bytes())
            base_res = json.loads((ROOT / REV_EV_DIR / "resolution.json").read_bytes())
            bound_res = dict(base_res, snapshot=audit["snapshot"])
            reconcile_result = ma.reconcile(
                audit, audit_graph, {"analyst": analyst_inv, "reviewer": reviewer_inv}, bound_res,
            )
            require(
                reconcile_result["accounted_passages"] == 10
                and reconcile_result["reconciled_findings"] == 208
                and reconcile_result["removal_tests"] == 132,
                reconcile_result,
            )
            reconcile_summary = dict(
                accounted_passages=reconcile_result["accounted_passages"],
                reconciled_findings=reconcile_result["reconciled_findings"],
                removal_tests=reconcile_result["removal_tests"],
                dispositions=dict(sorted(reconcile_result["dispositions"].items())),
                bound_snapshot=audit["snapshot"],
                analyst_inventory_sha256=digest((ROOT / REV_EV_DIR / "analyst.json").read_bytes()),
                sealed_reviewer_inventory_sha256=digest((ROOT / REV_EV_DIR / "reviewer.json").read_bytes()),
            )
            importer_summary = verify_staged_importer(export["nodes"], graph.edges, all_passages, links_list, evidence)
        else:
            _, current = retrieval.verified_snapshot()
            unbound = lambda entries: [{k: v for k, v in e.items() if k != "snapshot_sha256"} for e in entries]
            require(len(evidence) == 45 and unbound(evidence) == unbound(current), "Evidence drift")

        hashes = {p: digest((stage_root / p).read_bytes()) for p in release}
        return (
            hashes, stats, audit, link_records_by_aid, evidence[0]["snapshot_sha256"],
            len(evidence), supp_summary, reconcile_summary, importer_summary,
        )


def coverage(doc, inv, projected_edges, audit, links, lookup, *, check_same_passage=True):
    active = set(links)
    updated_aids = {u["assertion_id"] for u in doc["canonical_migration"]["updates"]}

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
        selected_at_pid = set(audit["units"][pid]["selected"])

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
            if check_same_passage:
                require(ref in selected_at_pid, f"Missing same-passage support at {pid} for {fid} ({ref})")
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


def project(*, revision=2):
    include_supp = revision >= 2
    doc, supp_doc, pins, release, inv, snapshot = inputs(include_supp=include_supp)
    sources, _, lookup, _, _ = validate_exports(pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, baseline, lookup)
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"])
    degrees = rebuild(graph, registry)
    (
        hashes, stats, audit, links, publication,
        ev_count, supp_summary, reconcile_summary, importer_summary,
    ) = stage(graph, registry, inv["units"], release, ops, include_supp=include_supp)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    findings, tests = coverage(doc, inv, graph.edges, audit, links, lookup, check_same_passage=include_supp)
    verify_inputs(ROOT, pins)
    csv_sha = digest(_rows_csv(ops["rows"]).encode())
    if include_supp:
        require(csv_sha == R01_PINS[str(CSV_R01)], "r02 edge CSV drifted from approved r01 46 edits")
        decision_inputs = [
            dict(id=KEY, path=str(DEC), checksum=PIN),
            dict(id=KEY_SUPP, path=str(DEC_SUPP), checksum=PIN_SUPP),
        ]
        return dict(
            gup_id=GID,
            revision=2,
            supersedes=GID_R01,
            review_input=dict(id=REV_ID, path=str(REV_PATH), checksum=REV_PIN),
            decision_inputs=decision_inputs,
            inputs=pins,
            baseline=str(BASE),
            baseline_files=release,
            baseline_audit=snapshot,
            book_sources=sources,
            operations=ops,
            edge_csv_checksum=csv_sha,
            affected_endpoints=degrees,
            projected_assertions=1991,
            preserved_assertions=1945,
            section_updates=46,
            cs3_seer_rows_unchanged=20,
            projected_nodes=764,
            projected_registry=1059,
            projected_evidence_records=ev_count,
            projected_files=hashes,
            projected_publication=publication,
            links=stats,
            supplement_spell_list_verification=supp_summary,
            mechanical_audit_reconciliation=reconcile_summary,
            staged_importer_counts=importer_summary,
            candidate_review=audit,
            analyst_evidence=doc["coverage"],
            mechanical_coverage=findings,
            expected_removal_tests=tests,
            non_certification_notice=(
                "Per DEC-2026-0133 Q3, DEC-2026-0134, and Constitution 1.2, the 36 CS1 spell description passages "
                "receive section-heading citation repair and paired spell-list support only and are NOT certified "
                "for general spell-body mechanics."
            ),
        )
    return dict(
        gup_id=GID_R01,
        decision_input=dict(id=KEY, path=str(DEC), checksum=PIN),
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        edge_csv_checksum=csv_sha,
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


def csv_fields(ops, *, csv_path=CSV, ev_count=269):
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
    counts = dict(
        additions=0,
        updates=46,
        rows_removed=0,
        edge_field_updates=46,
        canonical_row_net_change=0,
        decisions=2 if ev_count == 269 else 1,
        nodes_added=0,
    )
    if ev_count == 269:
        counts["assertion_evidence_records"] = 269
    return dict(
        edge_csv=str(csv_path),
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
        counts=counts,
    )


def outputs(projection, tests, *, revision=2):
    require(
        tests["ran"] and tests["passed"] and tests["tests"] > tests["skipped"]
        and not tests["errors"] and not tests["failures"],
        "Builder suite failed",
    )
    ops, pins = projection["operations"], projection["inputs"]
    evidence = json_bytes(projection)
    if revision == 1:
        proj_path, csv_path, rep_path, gup_path, gid = PROJECTION_R01, CSV_R01, REPORT_R01, GUP_R01, GID_R01
        proj_ref = dict(path=str(proj_path), checksum=digest(evidence))
        env = dict(
            schema_version="1.0", ruleset_id="shadowdark", book_id="sd", source_id="sd-steward-intake",
            packet_id="cross-packet", constitution_version="1.10", revision=1, supersedes=None,
        )
        prov = dict(
            builder_tool=TOOL_NAME, builder_version=TOOL_VERSION, test_result=tests,
            decision_inputs=[projection["decision_input"]], integrated_baseline=str(BASE),
            integrated_baseline_checksum=pins[str(BASE)], canonical_source=EDGE,
            canonical_checksum=pins[EDGE], canonical_rows_read=1991, registry_source=REG,
            registry_checksum=pins[REG], registry_rows_read=1059, book_sources=projection["book_sources"],
            identity_redirects_source=str(IDENTITY_REDIRECTS), identity_redirects_checksum=IDENTITY_REDIRECTS_PIN,
        )
        fields = csv_fields(ops, csv_path=csv_path, ev_count=45)
        report = json_bytes(dict(
            **env, gup_id=gid, test_result=tests, findings=[], inputs=pins,
            input_provenance=prov, projection_evidence=proj_ref,
            projected_files=projection["projected_files"],
            candidate_snapshot=projection["candidate_review"]["snapshot"],
            validation_summary=dict(errors=0, warnings=0), **fields,
        ))
        gup = dict(
            **env, id=gid, artifact_kind="decision_migration", status="proposed",
            lineage_id=f"MIG-{KEY}", authority=[KEY], provenance=prov, approval_ready=True,
            validation_report=str(rep_path), validation_report_checksum=digest(report),
            validation_summary=dict(errors=0, warnings=0), findings=[], unresolved_escalations=[],
            node_changes=dict(additions_proposed=[], relabels=[], replacements=[]),
            canonical_removals=[], mechanical_coverage=projection["mechanical_coverage"],
            mechanical_coverage_evidence=proj_ref,
            handoff=dict(
                next_role="reviewer", readiness="ready", blocking_ids=[],
                reason=(
                    "Obtain fresh sealed blind inventory for the 10 Witch/Seer spell-list passages in scope.txt "
                    "(prepared via local-rag/prepare_blind_source.py per AGY_BLIND_READER.md), reconcile against "
                    "Analyst inventory, verify Constitution 1.10 and all 46 CS1 section-only CAS rows, and review."
                ),
            ),
            **fields,
        )
        return [
            Output(ROOT / proj_path, evidence),
            Output(ROOT / csv_path, _rows_csv(ops["rows"]).encode()),
            Output(ROOT / rep_path, report),
            Output(ROOT / gup_path, _dump(gup).encode(), artifact_schemas(ROOT, "gup", "shadowdark")),
        ]

    proj_ref = dict(path=str(PROJECTION), checksum=digest(evidence))
    env = dict(
        schema_version="1.0",
        ruleset_id="shadowdark",
        book_id="sd",
        source_id="sd-steward-intake",
        packet_id="cross-packet",
        constitution_version="1.10",
        revision=2,
        supersedes=GID_R01,
    )
    prov = dict(
        builder_tool=TOOL_NAME,
        builder_version=TOOL_VERSION,
        test_result=tests,
        review_id=REV_ID,
        review_path=str(REV_PATH),
        review_checksum=REV_PIN,
        decision_inputs=projection["decision_inputs"],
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
    fields = csv_fields(ops, csv_path=CSV, ev_count=269)
    report = json_bytes(dict(
        **env,
        gup_id=GID,
        test_result=tests,
        findings=[],
        inputs=pins,
        input_provenance=prov,
        projection_evidence=proj_ref,
        projected_files=projection["projected_files"],
        projected_evidence_records=269,
        supplement_spell_list_verification=projection["supplement_spell_list_verification"],
        mechanical_audit_reconciliation=projection["mechanical_audit_reconciliation"],
        staged_importer_counts=projection["staged_importer_counts"],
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
        authority=[KEY, KEY_SUPP],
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
                "Independently review GUP-MIG-DEC-2026-0133-r02 under DEC-2026-0133 and DEC-2026-0134 "
                "(consuming REV-GUP-MIG-DEC-2026-0133-r01-r01): verify all 46 preserved CS1 Witch heading edits, "
                "269-record paired assertion_evidence projection, all 15 book combinations, and mechanical_audit.py --check "
                "across all 132 direct removal paths using the unchanged sealed blind inventory."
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


def verify_bundle(files, projection, tests, *, revision=2):
    require(len(files) == 4, "Expected 4 bundle components")
    expected_paths = {PROJECTION_R01, CSV_R01, REPORT_R01, GUP_R01} if revision == 1 else {PROJECTION, CSV, REPORT, GUP}
    gup_key = GUP_R01 if revision == 1 else GUP
    csv_key = CSV_R01 if revision == 1 else CSV
    gid_expected = GID_R01 if revision == 1 else GID
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == expected_paths, "Component paths mismatch")
    gup_doc = yaml.safe_load(data[gup_key])
    require(gup_doc["id"] == gid_expected and "operation_model" not in gup_doc, "GUP shape drift")
    if revision == 2:
        require(
            gup_doc["revision"] == 2
            and gup_doc["supersedes"] == GID_R01
            and gup_doc["authority"] == [KEY, KEY_SUPP]
            and gup_doc["provenance"]["review_id"] == REV_ID
            and gup_doc["provenance"]["review_checksum"] == REV_PIN,
            "r02 lineage/authority drift",
        )
    require(digest(data[csv_key]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    rows = list(csv.DictReader(io.StringIO(data[csv_key].decode("utf-8"))))
    require(len(rows) == 46, "CSV row count mismatch")
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph = CanonicalGraph.load(paths)
    expected = projection["operations"]
    graph.edges = replay(graph.edges, expected, gup_doc["operation_index"], rows)
    with TemporaryDirectory() as tmp:
        sp = CanonicalPaths(Path(tmp), "shadowdark")
        graph.save(sp)
        require(digest(sp.edges.read_bytes()) == projection["projected_files"][EDGE], "Replay hash mismatch")
    for f in outputs(projection, tests, revision=revision):
        require(f.content == data[f.path.relative_to(ROOT)], f"Nondeterministic component {f.path}")


def finish(projection, tests, create=False, *, revision=2):
    files = outputs(projection, tests, revision=revision)
    verify_bundle(files, projection, tests, revision=revision)
    errors = validate_outputs(ROOT, files)
    require(not errors, errors[:3])
    gup_path = GUP_R01 if revision == 1 else GUP
    forbidden = [ROOT / gup_path.with_suffix(s) for s in (".pending.csv", ".nodes.csv", ".blocked.csv")]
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
    parser.add_argument("--revision", type=int, choices=(1, 2), default=2)
    args = parser.parse_args()
    projection = project(revision=args.revision)
    rep_path = REPORT_R01 if args.revision == 1 else REPORT
    if args.publish:
        require(args.revision == 2, "r01 is immutable; publish r02 only")
        from .cli import run_tests
        tests = run_tests(ROOT / "tooling/builder/tests")
    else:
        tests = json.loads((ROOT / rep_path).read_bytes())["test_result"]
    finish(projection, tests, args.publish, revision=args.revision)
