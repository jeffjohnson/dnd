"""Build DEC-2026-0135 r01 (D06 equipment-category governance & CS2 p. 17 NEW WEAPONS TABLE migration).

Generates and publishes deterministic create-only bundle `GUP-MIG-DEC-2026-0135-r01` against
`INT-20261224-004` under Constitution 1.11:
- 9 CS2 p. 17 section-only CAS updates (`WEAPONS` -> `NEW WEAPONS TABLE`), preserving all 1,991
  prior assertion IDs and eliminating the final 9 `exact_page_entity_match` links corpus-wide (9 -> 0).
- 7 direct mechanical dependency additions on CS2 p. 17 `NEW WEAPONS TABLE` using existing nodes
  (`1,991 -> 1,998` assertions, 0 new nodes, 0 removals, 12 endpoint degree updates).
- Preserves all 269 `assertion_evidence.jsonl` records with only `snapshot_sha256` rebinding.
- Reconciles all 40 Analyst findings across 19/19 nonblank lines, verifies all 5 weapon-to-property-to-Core
  reprint paths across all 15 nonempty book selections, verifies Lash/Bolas/Shuriken applicability,
  and validates staged `local-rag` importer projection (`1,998` Assertions, `764` Entities, `269` EVIDENCE).
"""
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

KEY = "DEC-2026-0135"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:4e64375e731eb0f8075ef3ee468ac7c0cd7386aaebcb8670da45c8c42528e1e7"
BASE = SD / "manifests/INT-20261224-004.json"
ART = BOOKS / "sd/artifacts"

GID = f"GUP-MIG-{KEY}-r01"
GUP = ART / f"gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJECTION = ART / f"evidence/{KEY}/r01/projection.json"
EDGE = str(SD / "canonical/edges_master.csv")
REG = str(SD / "registries/nodes.csv")
TEST = "tooling/tests/test_shadowdark_0135.py"
TARGET_PID = "shadowdark:CS2:characters:new-weapons:new-weapons-table"
CONTEXT_PID = "shadowdark:SD:characters:gear:weapons-table"

RULESET_PINS = {
    "1.11": "sha256:4ee55bc4e7796a66181561eb5363eac21e93c4f9942a86e8398728fdc1468dd4",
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


def verify_historical_releases(root=ROOT):
    """Replay all four signed Shadowdark passage releases in isolation under Constitution 1.11."""
    rules_rel = SD / "ruleset.yaml"
    raw = (root / rules_rel).read_bytes()
    require(digest(raw) == RULESET_PINS["1.11"], "Unexpected ruleset.yaml 1.11 digest")
    hist_110 = raw.replace(
        b"constitution_version: '1.11'", b"constitution_version: '1.10'", 1
    ).replace(b"  - '1.10'\n", b"", 1)
    hist_19 = hist_110.replace(
        b"constitution_version: '1.10'", b"constitution_version: '1.9'", 1
    ).replace(b"  - '1.9'\n", b"", 1)
    hist_18 = hist_19.replace(
        b"constitution_version: '1.9'", b"constitution_version: '1.8'", 1
    ).replace(b"  - '1.8'\n", b"", 1)
    require(digest(hist_110) == RULESET_PINS["1.10"], "Historical 1.10 ruleset replay mismatch")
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


def verify_constitution_1_11(root=ROOT):
    """Verify Constitution 1.11, ruleset.yaml, and both 1.11 Shadowdark graph schemas."""
    rs = yaml.safe_load((root / SD / "ruleset.yaml").read_bytes())
    require(rs["constitution_version"] == "1.11", "ruleset.yaml constitution_version != 1.11")
    expected_hist = ["1.0", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8", "1.9", "1.10"]
    require(rs["historical_gur_constitution_versions"] == expected_hist, "Unexpected historical versions")

    text = (root / SD / "governance/constitution.md").read_text(encoding="utf-8")
    require("**Version 1.11.**" in text, "Constitution version header mismatch")
    require("DEC-2026-0135" in text, "DEC-2026-0135 authority missing from constitution")
    require("| `weapon_` | `item_weapon` | equipment category | at most one |" in text, "weapon_ row missing")
    require(
        "| `item_` | `item_weapon`, `item_armor`, `item_gear`, or `item_magic_item` | equipment category | at most one per supported target |" in text,
        "item_ equipment-category row missing",
    )

    valid_entry = {
        "source_ref": TARGET_PID,
        "effect": "Pike occupies two gear slots",
        "disposition": "proposed",
        "basis": "CS2 p. 17 NEW WEAPONS TABLE",
        "references": ["3ffe8c3ee17a3ddfe1e85916e42b1216aa905d6dccf9aaa3674832673d85720f"],
    }
    for sname in ("gur.schema.json", "gup.schema.json"):
        sdoc = json.loads((root / "schemas/shadowdark/graph" / sname).read_bytes())
        require(
            sdoc["properties"]["constitution_version"]["enum"] == expected_hist + ["1.11"],
            f"{sname}: enum drift",
        )
        require(
            sdoc["if"]["properties"]["constitution_version"]["enum"] == ["1.9", "1.10", "1.11"],
            f"{sname}: coverage gate drift",
        )
        validator = jsonschema.Draft202012Validator(sdoc)
        base = {
            "schema_version": "1.0",
            "id": "TEST-1",
            "status": "proposed",
            "ruleset_id": "shadowdark",
            "book_id": "sd",
            "source_id": "sd-steward-intake",
            "packet_id": "cross-packet",
        }
        # Historical 1.8 valid without mechanical_coverage
        require(not list(validator.iter_errors({**base, "constitution_version": "1.8"})), f"{sname}: 1.8 rejected")
        # 1.9, 1.10, 1.11 require non-empty mechanical_coverage
        for ver in ("1.9", "1.10", "1.11"):
            require(bool(list(validator.iter_errors({**base, "constitution_version": ver}))), f"{sname}: {ver} missing cov")
            require(
                bool(list(validator.iter_errors({**base, "constitution_version": ver, "mechanical_coverage": []}))),
                f"{sname}: {ver} empty cov",
            )
            ok_doc = {
                **base,
                "constitution_version": ver,
                "mechanical_coverage": [valid_entry],
                "handoff": {"next_role": "reviewer", "readiness": "ready", "blocking_ids": []},
            }
            require(not list(validator.iter_errors(ok_doc)), f"{sname}: valid {ver} rejected")
            # Ready handoff must reject blocked findings
            blocked_doc = {
                **ok_doc,
                "mechanical_coverage": [{**valid_entry, "disposition": "blocked"}],
            }
            require(bool(list(validator.iter_errors(blocked_doc))), f"{sname}: {ver} ready+blocked accepted")
            # Represented/proposed require references
            noref = dict(valid_entry)
            noref.pop("references")
            require(
                bool(list(validator.iter_errors({**ok_doc, "mechanical_coverage": [noref]}))),
                f"{sname}: {ver} missing references accepted",
            )
        # Unknown 1.12 must fail
        require(
            bool(list(validator.iter_errors({**base, "constitution_version": "1.12", "mechanical_coverage": [valid_entry]}))),
            f"{sname}: unknown 1.12 accepted",
        )


def inputs():
    verify_inputs(ROOT, {str(DEC): PIN})
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    require(doc["id"] == KEY and doc["constitution_version"] == "1.11", "Decision identity/version mismatch")
    pins = {e["path"]: e["checksum"] for e in doc["evidence"]}
    pins.update({g["path"]: g["checksum"] for g in doc["governance_pins"]})
    pins.update({str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    verify_inputs(ROOT, pins)
    verify_constitution_1_11(ROOT)
    hist_records = verify_historical_releases(ROOT)
    for b, rec in hist_records.items():
        rel_p = str(BOOKS / b / "jsonl/passages.jsonl")
        require(pins.get(rel_p, rec["passages"]["checksum"]) == rec["passages"]["checksum"], rel_p)
        pins[rel_p] = rec["passages"]["checksum"]

    release = json.loads((ROOT / BASE).read_bytes())["release"]
    require(len(release["data"]) == 13, "Unexpected baseline release file count")
    for path, expected in release["data"].items():
        require(pins.get(path, expected) == expected, f"Baseline pin mismatch for {path}")
        pins[path] = expected
    verify_inputs(ROOT, pins)

    # Live retrieval check (269 records active under INT-20261224-004 / DEC-2026-0134)
    require(retrieval.has_integrated_supplement_spell_lists(), "Expected DEC-2026-0134 active on INT-20261224-004")
    live_edges, live_ev = retrieval.verified_snapshot()
    require(len(live_edges) == 1991 and len(live_ev) == 269, (len(live_edges), len(live_ev)))

    cov = doc["coverage"]
    inv = json.loads((ROOT / cov["analyst_inventory"]).read_bytes())
    scope_ids = [
        line.strip()
        for line in (ROOT / cov["scope_file"]).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    require(scope_ids == [TARGET_PID] and list(inv["units"]) == [TARGET_PID], "Scope drift")
    snapshot, ok = ma.scan(ROOT, "shadowdark", set(scope_ids))
    snapshot["node_screen"] = dict(sorted(snapshot["node_screen"].items()))
    require(
        ok
        and snapshot["source_snapshot"] == cov["source_snapshot"] == inv["source_snapshot"]
        and snapshot["snapshot"] == cov["audit_snapshot"]
        and not snapshot["citation_failures"],
        "Baseline mechanical_audit snapshot drift",
    )
    return doc, pins, release["data"], inv, snapshot


def plan(doc, edges, registry, lookup):
    mig = doc["canonical_migration"]
    require(len(mig["updates"]) == 9 and len(mig["additions"]) == 7, "Expected 9 updates and 7 additions")
    p_text = lookup[TARGET_PID]["text"]
    p_lines = p_text.splitlines()
    existing_aids = {aid(e) for e in edges}

    updates, rows = [], []
    seen_lines, seen_refs = set(), set()
    for item in mig["updates"]:
        line_no = item["csv_line"]
        require(line_no not in seen_lines and 2 <= line_no <= len(edges) + 1, item)
        seen_lines.add(line_no)
        before = dict(item["before"])
        after = dict(item["after"])
        require(edges[line_no - 2] == before, f"Before-image drift at CSV line {line_no}")
        ref = aid(before)
        require(ref == item["assertion_id"] == aid(after) and ref not in seen_refs, f"ID drift at line {line_no}")
        seen_refs.add(ref)
        changed = {k: {"canonical": before[k], "patch": after[k]} for k in before if before[k] != after[k]}
        require(changed == {"section": {"canonical": "WEAPONS", "patch": "NEW WEAPONS TABLE"}}, (line_no, changed))
        require(item["target_passage_id"] == TARGET_PID, item)
        require(before["source_label"].lower() in p_text.lower(), (line_no, before["source_label"]))

        rows.append(after)
        updates.append(dict(
            csv_row=len(rows),
            canonical_row=line_no,
            ref=ref,
            successor_ref=ref,
            target_passage_id=TARGET_PID,
            before=before,
            after=after,
            changes=changed,
        ))

    derived_map = {
        "GATES": "enables",
        "RESOLVED_BY": "governs",
        "EXCLUDES": "negates",
        "EXCLUDED_FROM": "negates",
        "DERIVED_FROM": "neutral",
        "ALTERNATIVE_TO": "neutral",
        "OVERRIDES": "neutral",
        "FEEDS_INTO": "neutral",
        "CROSS_REFERENCES": "neutral",
        "CONSUMES": "neutral",
        "CLASSIFIED_AS": "neutral",
    }
    authored_types = {"MODIFIES", "TRIGGERS", "CONSTRAINS"}
    reg_by_id = {entry.values["id"]: entry.values for entry in registry.rows}

    additions = []
    seen_new_refs = set()
    for item in mig["additions"]:
        row = dict(item["row"])
        src_line = item["source_line"]
        require(1 <= src_line <= len(p_lines) and p_lines[src_line - 1].strip(), item)
        require(row["source_id"] in reg_by_id and row["target_id"] in reg_by_id, item)
        require(reg_by_id[row["source_id"]]["label"] == row["source_label"], item)
        require(reg_by_id[row["target_id"]]["label"] == row["target_label"], item)
        require(row["book"] == "CS2" and row["page"] == "17" and row["section"] == "NEW WEAPONS TABLE", item)
        require(row["evidence"] == "explicit_rule" and row["pass"] == "1" and row["status"] == "optional", item)
        require(not row["supersession_basis"] and not row["general_rule_id"] and not row["review_flag"], item)
        if row["edge_type"] in derived_map:
            require(row["polarity"] == derived_map[row["edge_type"]] and row["polarity_basis"] == "derived", item)
        else:
            require(row["edge_type"] in authored_types and row["polarity_basis"] == "read" and row["polarity"], item)
        ref = aid(row)
        require(ref == item["assertion_id"] and ref not in existing_aids and ref not in seen_new_refs, item)
        seen_new_refs.add(ref)
        rows.append(row)
        additions.append(dict(
            csv_row=len(rows),
            source_line=src_line,
            ref=ref,
            basis=item["basis"],
            row=row,
        ))

    index = dict(
        updates=[
            dict(
                csv_row=u["csv_row"],
                canonical_row=u["canonical_row"],
                ref=u["ref"],
                successor_ref=u["successor_ref"],
                changes=u["changes"],
            )
            for u in updates
        ],
        additions=[dict(csv_row=a["csv_row"], ref=a["ref"]) for a in additions],
        pending_additions=[],
    )
    parsed = read_operations(dict(operation_index=index), {}, len(rows))
    require(
        len(parsed.updates) == 9 and len(parsed.additions) == 7 and not parsed.pending_additions,
        parsed.summary(),
    )
    return dict(updates=updates, additions=additions, rows=rows, index=index)


def replay(baseline, ops, index, csv_rows):
    """Apply the 9 verified CS2 section CAS updates and 7 additions deterministically."""
    require(len(csv_rows) == 16, "Expected 16 CSV rows (9 updates + 7 additions)")
    require(ops["index"] == index and ops["rows"] == csv_rows, "Operation index or CSV row drift")
    edges = [dict(r) for r in baseline]
    seen_aids = {aid(r) for r in edges}
    for u in ops["updates"]:
        pos = u["canonical_row"] - 2
        require(edges[pos] == u["before"] and aid(edges[pos]) == u["ref"], u)
        patch_row = csv_rows[u["csv_row"] - 1]
        require(patch_row == u["after"] and aid(patch_row) == u["successor_ref"] == u["ref"], u)
        edges[pos] = dict(patch_row)
    for a in ops["additions"]:
        patch_row = csv_rows[a["csv_row"] - 1]
        require(patch_row == a["row"] and aid(patch_row) == a["ref"] and a["ref"] not in seen_aids, a)
        seen_aids.add(a["ref"])
        edges.append(dict(patch_row))
    require(len(edges) == 1998 and len({aid(r) for r in edges}) == 1998, len(edges))
    return edges


def rebuild(graph, registry, doc):
    """Recompute derived nodes/degrees and verify exact 12 endpoint degree deltas."""
    old = {n["id"]: dict(n) for n in graph.nodes}
    rebuilt = rebuild_nodes(
        graph.edges,
        {i: r["label"] for i, r in old.items()},
        {i: r["kind"] for i, r in old.items()},
        {},
        tier2_enabled=False,
    )
    after_nodes = {n["id"]: dict(n, subtype=old[n["id"]]["subtype"]) for n in rebuilt}
    require(set(old) == set(after_nodes) and len(after_nodes) == 764, "Canonical node set changed")
    graph.nodes = [after_nodes[i] for i in old]

    deltas = {}
    for nid, node in after_nodes.items():
        d0, d1 = int(old[nid]["degree"]), int(node["degree"])
        if d0 != d1 or old[nid]["roles"] != node["roles"]:
            deltas[nid] = {
                "degree_before": d0,
                "degree_after": d1,
                "delta": f"{d1 - d0:+d}",
                "roles_before": old[nid]["roles"],
                "roles_after": node["roles"],
            }
    expected_deltas = doc["canonical_migration"]["counts"]["affected_endpoint_degrees_expected_delta"]
    require(
        {k: v["delta"] for k, v in deltas.items()} == expected_deltas,
        (deltas, expected_deltas),
    )

    before_reg_ids = {entry.values["id"] for entry in registry.rows}
    for entry in registry.rows:
        r = entry.values
        nid = r["id"]
        if nid in after_nodes:
            r["degree"] = str(after_nodes[nid]["degree"])
            r["roles"] = after_nodes[nid]["roles"]
    require(len(registry.rows) == 1059 and {e.values["id"] for e in registry.rows} == before_reg_ids, "Registry count changed")
    return dict(sorted(deltas.items()))


def _verify_book_scopes_and_reprints(stage_root, edges, evidence, doc):
    """Verify all 15 nonempty book combinations, 5 reprint paths, Lash, Bolas STR/DEX, and Shuriken applicability."""
    edges_by_aid = {aid(e): e for e in edges}
    all_passages = {}
    links_by_aid = {}
    all_links = []
    for code in retrieval.BOOKS:
        folder = stage_root / BOOKS / code.lower() / "jsonl"
        for line in (folder / "passages.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                p = json.loads(line)
                all_passages[p["passage_id"]] = p
        for line in (folder / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                lk = json.loads(line)
                links_by_aid[lk["assertion_id"]] = lk
                all_links.append(lk)

    reprint_paths = doc["coverage"]["reprint_paths"]
    require(len(reprint_paths) == 5, "Expected 5 reprint paths")
    # Verify verbatim match between CS2 and SD definitions for Finesse, Two-handed, Versatile
    cs2_text = all_passages[TARGET_PID]["text"]
    sd_text = all_passages[CONTEXT_PID]["text"]
    for snippet in (
        "**Finesse (F).** You can use your Strength or Dexterity when attacking with this weapon.",
        "**Two-handed (2H).** You must use this weapon with two hands.",
        "**Versatile (V).** You can use this weapon with one or two hands. Use the higher damage die if youʼre wielding it with two.",
    ):
        require(snippet in cs2_text and snippet in sd_text, snippet)

    support_only = [r for r in evidence if r["role"] == "support"]
    combos = [
        combo
        for size in range(1, len(retrieval.BOOKS) + 1)
        for combo in itertools.combinations(retrieval.BOOKS, size)
    ]
    require(len(combos) == 15, "Expected 15 nonempty book combinations")

    reprint_checks = 0
    for combo in combos:
        enabled = set(combo)
        active_edges = [e for e in edges if e["book"] in enabled]
        active_aids = {aid(e) for e in active_edges}
        active_passages = {pid for pid in all_passages if pid.split(":")[1] in enabled}

        # Existing shared spell tier/duration retrieval stays intact
        ca = retrieval.lookup_tier(evidence, "spell_cauldron", combo)
        ch = retrieval.lookup_tier(evidence, "spell_chant", combo)
        sh = retrieval.lookup_tier(evidence, "spell_shapechange", combo)
        dur = retrieval.lookup_duration(evidence, "spell_scrying", combo)
        require((ca is not None and ca["tier"] == 1) == ("CS1" in enabled), combo)
        require((ch is not None and ch["tier"] == 1) == ("CS3" in enabled), combo)
        require((sh is not None and sh["tier"] == 5) == bool(enabled & {"SD", "CS1"}), combo)
        require((dur is not None) == bool(enabled & {"SD", "CS1"}), combo)

        # Q3 reprint paths across all 15 combinations
        for rp in reprint_paths:
            step1, step2 = rp["references"]
            e1, e2 = edges_by_aid[step1], edges_by_aid[step2]
            require(e1["book"] == "CS2" and e2["book"] == "SD", rp)
            require(e1["source_id"] == rp["remove"] and e1["target_id"] == rp["property"], rp)
            require(e2["source_id"] == rp["property"] and e2["target_id"] == rp["affected"], rp)
            if {"CS2", "SD"} <= enabled:
                require(step1 in active_aids and step2 in active_aids, (combo, rp))
                require(TARGET_PID in active_passages and CONTEXT_PID in active_passages, combo)
            elif "CS2" in enabled:
                require(step1 in active_aids and step2 not in active_aids, (combo, rp))
                require(TARGET_PID in active_passages and CONTEXT_PID not in active_passages, combo)
            else:
                require(step1 not in active_aids and TARGET_PID not in active_passages, (combo, rp))
            reprint_checks += 1

        # Verify all 7 new CS2 additions appear if and only if CS2 is enabled
        for add_item in doc["canonical_migration"]["additions"]:
            add_aid = add_item["assertion_id"]
            require((add_aid in active_aids) == ("CS2" in enabled), (combo, add_aid))
            if "CS2" in enabled:
                require(links_by_aid[add_aid]["passage_id"] == TARGET_PID, add_aid)

        # Scoped evidence check on weapon_bolas & rule_lash
        sc_lash = retrieval.scoped_node_evidence(
            edges, all_links, support_only, list(all_passages.values()), "rule_lash", combo
        )
        require((TARGET_PID in sc_lash["passages"]) == ("CS2" in enabled), combo)
        require((len(sc_lash["assertions"]) == 3) == ("CS2" in enabled), (combo, sc_lash["assertions"]))

    # Explicit positive and negative applicability checks on new conditions (Q2)
    by_id = {a["assertion_id"]: a["row"] for a in doc["canonical_migration"]["additions"]}
    lash_row = by_id["d9f27dac577ca3c811ca103389f7860fd071ea74b99413a4eb98857e34c0bbe4"]
    require(lash_row["target_id"] == "cbt_ranged_attack", "Lash must target ranged attack only")
    blowgun_row = by_id["458eb9e34fa5338ad93ae23677d840c5651e92dc0b79d6070817781864e7807f"]
    require(blowgun_row["condition"] == "when firing from hiding", "Blowgun concealment condition drift")
    bolas_trig = by_id["4ba8475ab450a857f1396254cfbb565c3ecc0089d2f94ec41480d67404b4a0fe"]
    bolas_str = by_id["28608f84096f159211981338ff19e5bb5d9dacd71cba0897dc481a2b39cf1d37"]
    bolas_dex = by_id["bd58b78db5cee9b0868e70799f38b38a406673dc7aa16458764e02c131f3d434"]
    require(
        "attempts to free itself" in bolas_trig["condition"]
        and "chooses this ability" in bolas_str["condition"]
        and "chooses this ability" in bolas_dex["condition"],
        "Bolas voluntary alternate-input conditions drift",
    )
    shuriken_dmg = by_id["52259be4dca4412e77891495804707f9b113d2b34b9b9255fdda67dec3bb2c2d"]
    require("living creature" in shuriken_dmg["condition"], "Shuriken living-creature restriction missing")

    return dict(
        book_combinations_verified=len(combos),
        reprint_paths_verified=len(reprint_paths),
        reprint_scope_checks=reprint_checks,
        verbatim_property_match=True,
        applicability_checks_passed=True,
    )


def _verify_staged_importer(stage_root, graph, evidence_records):
    """Run local-rag build_database.project() in memory against staged DEC-2026-0135 output."""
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
        folder = stage_root / BOOKS / code.lower() / "jsonl"
        all_passages.extend(json.loads(l) for l in (folder / "passages.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
        links_list.extend(json.loads(l) for l in (folder / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
    reg = yaml.safe_load((ROOT / SD / "registries/books.yaml").read_bytes())
    books = [b for b in reg["books"] if b["citation_code"] in retrieval.BOOKS]
    plan_obj = bd.project(graph.to_graph_json()["nodes"], graph.edges, books, all_passages, links_list, evidence_records, {})
    counts = {k: len(v) for k, v in plan_obj.rows.items()}
    require(
        counts["Assertion"] == 1998
        and counts["Entity"] == 764
        and counts["EVIDENCE"] == 269,
        counts,
    )
    return counts


def stage(graph, registry, units, release, ops, doc):
    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec["passage_id"]

    with TemporaryDirectory(prefix="sd0135-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        for book in ("sd", "cs1", "cs2", "cs3"):
            shutil.copytree(ROOT / BOOKS / book, temp / BOOKS / book, symlinks=True)
        paths = CanonicalPaths(temp, "shadowdark")
        registry.save(paths.registry)
        graph.save(paths)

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

        stats, links = {}, {}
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
            require(
                not rep["unresolved_edges"] and not rep["citation_defects"] and not rep["source_conflicts"],
                (code, rep),
            )
            stats[code] = rep
            for line in (dest / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    links[rec["assertion_id"]] = rec

        # CS2 exact counts & zero corpus entity fallback
        require(
            stats["CS2"]["total_edges"] == 219
            and stats["CS2"]["by_match_status"] == {"exact_page_embedded": 83, "exact_page_section": 136}
            and all("exact_page_entity_match" not in stats[c]["by_match_status"] for c in retrieval.BOOKS),
            stats,
        )
        # Preserve all 1,991 original selected passage IDs
        for old_aid, old_pid in prior_links.items():
            require(links[old_aid]["passage_id"] == old_pid, (old_aid, old_pid, links[old_aid]["passage_id"]))
        # All 9 updated + 7 added rows link exact_page_section to TARGET_PID
        for u in ops["updates"]:
            rec = links[u["ref"]]
            require(rec["passage_id"] == TARGET_PID and rec["match_status"] == "exact_page_section", rec)
            u["projected_link_status"] = rec["match_status"]
        for a in ops["additions"]:
            rec = links[a["ref"]]
            require(rec["passage_id"] == TARGET_PID and rec["match_status"] == "exact_page_section", rec)

        # Rebuild 269 evidence records: identical except snapshot_sha256 rebound
        _, old_ev = retrieval.verified_snapshot()
        ev_path = temp / SD / "cross-book/assertion_evidence.jsonl"
        with (
            patch.object(retrieval, "ROOT", temp),
            patch.object(retrieval, "RULESET", temp / SD),
            patch.object(retrieval, "EVIDENCE", ev_path),
        ):
            ev_edges, shared = retrieval._snapshot(
                include_shared_duration=True,
                require_post_split=True,
                include_supplement_spell_lists=True,
            )
            require(ev_edges == graph.edges and len(shared) == 269, len(shared))
            publication = shared[0]["snapshot_sha256"]
            require(
                [dict(r, snapshot_sha256=publication) for r in old_ev] == shared,
                "Prior 269 evidence records changed beyond snapshot rebinding",
            )
            ev_path.write_bytes(retrieval._serialize(shared).encode())
            require(
                retrieval.verified_snapshot(
                    include_shared_duration=True,
                    require_post_split=True,
                    include_supplement_spell_lists=True,
                ) == (graph.edges, shared),
                "Staged evidence verification mismatch",
            )

        audit, audit_ok = ma.scan(temp, "shadowdark", set(units))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(audit_ok and not audit["citation_failures"], audit["citation_failures"])
        scope_summary = _verify_book_scopes_and_reprints(temp, graph.edges, shared, doc)
        importer_summary = _verify_staged_importer(temp, graph, shared)
        hashes = {path: digest((temp / path).read_bytes()) for path in sorted(release)}
        return hashes, stats, audit, links, publication, len(shared), scope_summary, importer_summary


def coverage(doc, inv, edges, audit, links, lookup):
    """Map all 40 Analyst findings plus explicit DEC-2026-0135 tracked exclusions & 5 reprint paths."""
    active = {aid(e): e for e in edges}
    selected_at_pid = set(audit["units"][TARGET_PID]["selected"])

    def find_aid(src, etype, tgt, aspect=None):
        hits = [
            k for k, e in active.items()
            if e["source_id"] == src and e["edge_type"] == etype and e["target_id"] == tgt
            and (aspect is None or e["aspect"] == aspect)
        ]
        require(len(hits) == 1, (src, etype, tgt, aspect, hits))
        return hits[0]

    reprint_by_prop = {}
    for rp in doc["coverage"]["reprint_paths"]:
        reprint_by_prop.setdefault(rp["property"], []).append(rp)

    mapping = {
        "a01": ("excluded", "nonmechanical", None, "Section heading for CS2 New Weapons Table"),
        "a02": ("represented", None, [find_aid("tbl_new_weapons", "CONSTRAINS", "cbt_attack_roll", "weapon range")], "Table header range constraint"),
        "a03": ("excluded", "numeric", None, "Weapon Cost column lists numeric coin prices"),
        "a04": ("excluded", "nonmechanical", None, "Markdown table separator row"),
        "a05": ("proposed", None, [find_aid("weapon_blowgun", "CLASSIFIED_AS", "item_weapon")], "CS2 heading CAS repair"),
        "a06": ("represented", None, [find_aid("weapon_blowgun", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a07": ("proposed", None, [find_aid("weapon_bolas", "CLASSIFIED_AS", "item_weapon")], "CS2 heading CAS repair"),
        "a08": ("proposed", None, [find_aid("weapon_morningstar", "CLASSIFIED_AS", "item_weapon")], "CS2 heading CAS repair"),
        "a09": ("represented", None, [find_aid("weapon_morningstar", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a10": ("represented", None, [find_aid("weapon_morningstar", "GATES", "rule_versatile")], "Existing CS2 Versatile gate"),
        "a11": ("proposed", None, [find_aid("weapon_pike", "CLASSIFIED_AS", "item_weapon")], "CS2 heading CAS repair"),
        "a12": ("represented", None, [find_aid("weapon_pike", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a13": ("represented", None, [find_aid("weapon_pike", "GATES", "rule_two_handed")], "Existing CS2 Two-handed gate"),
        "a14": ("proposed", None, ["3ffe8c3ee17a3ddfe1e85916e42b1216aa905d6dccf9aaa3674832673d85720f"], "DEC-2026-0135 addition: Pike 2 gear slots"),
        "a15": ("proposed", None, [find_aid("weapon_razor_chain", "CLASSIFIED_AS", "item_weapon")], "CS2 heading CAS repair"),
        "a16": ("represented", None, [find_aid("weapon_razor_chain", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a17": ("represented", None, [find_aid("weapon_razor_chain", "GATES", "rule_finesse")], "Existing CS2 Finesse gate"),
        "a18": ("represented", None, [find_aid("weapon_razor_chain", "GATES", "rule_lash")], "Existing CS2 Lash gate"),
        "a19": ("proposed", None, [find_aid("weapon_scimitar", "CLASSIFIED_AS", "item_weapon")], "CS2 heading CAS repair"),
        "a20": ("represented", None, [find_aid("weapon_scimitar", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a21": ("represented", None, [find_aid("weapon_scimitar", "GATES", "rule_finesse")], "Existing CS2 Finesse gate"),
        "a22": ("proposed", None, [find_aid("weapon_shuriken", "CLASSIFIED_AS", "item_weapon")], "CS2 heading CAS repair"),
        "a23": ("represented", None, [find_aid("weapon_shuriken", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a24": ("proposed", None, [find_aid("weapon_sling", "CLASSIFIED_AS", "item_weapon")], "CS2 heading CAS repair"),
        "a25": ("represented", None, [find_aid("weapon_sling", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a26": ("proposed", None, [find_aid("weapon_whip", "CLASSIFIED_AS", "item_weapon")], "CS2 heading CAS repair"),
        "a27": ("represented", None, [find_aid("weapon_whip", "FEEDS_INTO", "cbt_damage_roll")], "Existing CS2 damage row"),
        "a28": ("represented", None, [find_aid("weapon_whip", "GATES", "rule_finesse")], "Existing CS2 Finesse gate"),
        "a29": ("represented", None, [find_aid("weapon_whip", "GATES", "rule_lash")], "Existing CS2 Lash gate"),
        "a30": ("represented", None, reprint_by_prop["rule_finesse"][0]["references"], "Reprinted Core Finesse via 2-step CS2->SD path (all 3 Finesse weapons tested in reprint_paths)"),
        "a31": ("proposed", None, ["d9f27dac577ca3c811ca103389f7860fd071ea74b99413a4eb98857e34c0bbe4"], "DEC-2026-0135 addition: Lash ranged weapon retention"),
        "a32": ("represented", None, reprint_by_prop["rule_two_handed"][0]["references"], "Reprinted Core Two-handed via 2-step CS2->SD path"),
        "a33": ("represented", None, reprint_by_prop["rule_versatile"][0]["references"], "Reprinted Core Versatile via 2-step CS2->SD path"),
        "a34": ("proposed", None, ["458eb9e34fa5338ad93ae23677d840c5651e92dc0b79d6070817781864e7807f"], "DEC-2026-0135 addition: Blowgun concealment when firing from hiding"),
        "a35": ("represented", None, [find_aid("weapon_bolas", "MODIFIES", "ex_movement")], "Existing CS2 Bolas speed reduction"),
        "a36": ("proposed", None, ["4ba8475ab450a857f1396254cfbb565c3ecc0089d2f94ec41480d67404b4a0fe"], "DEC-2026-0135 addition: Bolas voluntary escape check"),
        "a37": ("proposed", None, ["28608f84096f159211981338ff19e5bb5d9dacd71cba0897dc481a2b39cf1d37"], "DEC-2026-0135 addition: Strength alternate escape input"),
        "a38": ("proposed", None, ["bd58b78db5cee9b0868e70799f38b38a406673dc7aa16458764e02c131f3d434"], "DEC-2026-0135 addition: Dexterity alternate escape input"),
        "a39": ("represented", None, [find_aid("weapon_shuriken", "MODIFIES", "ex_movement")], "Existing CS2 Shuriken speed reduction (legacy condition preserved untouched; living-creature replacement tracked as deferred_follow_up)"),
        "a40": ("proposed", None, ["52259be4dca4412e77891495804707f9b113d2b34b9b9255fdda67dec3bb2c2d"], "DEC-2026-0135 addition: Shuriken contact damage to living creatures"),
    }

    findings, tests = [], []
    fs = inv["units"][TARGET_PID]
    require(len(fs) == 40 and {f["id"] for f in fs} == set(mapping), "Analyst inventory drift")
    for f in fs:
        fid, effect = f["id"], f["effect"]
        disp, reason, refs, note = mapping[fid]
        entry = dict(
            finding_id=fid,
            source_ref=TARGET_PID,
            source_id=lookup[TARGET_PID]["source_id"],
            effect=effect,
            lines=f["lines"],
            disposition=disp,
            basis=f"{KEY} — {note}",
        )
        if reason is not None:
            entry["reason"] = reason
        if refs is not None:
            for r in refs:
                require(r in active, (fid, r))
            require(refs[0] in selected_at_pid, (fid, refs[0]))
            entry["references"] = refs
            if fid not in ("a30", "a32", "a33"):
                tests.append(dict(
                    analyst_finding=fid,
                    source_ref=TARGET_PID,
                    remove_assertion=refs[0],
                    selected_passage=links[refs[0]]["passage_id"],
                    references=refs,
                    impact=effect,
                ))
        findings.append(entry)

    # All 5 Decision-mandated 2-step reprint paths
    for idx, rp in enumerate(doc["coverage"]["reprint_paths"], 1):
        step1, step2 = rp["references"]
        require(step1 in selected_at_pid and step2 in active, rp)
        tests.append(dict(
            analyst_finding=f"reprint_{idx:02d}",
            source_ref=TARGET_PID,
            remove_assertion=step1,
            selected_passage=links[step1]["passage_id"],
            references=[step1, step2],
            remove=rp["remove"],
            affected=rp["affected"],
            property=rp["property"],
            impact=f"Reprinted Core {rp['property']} via {rp['remove']} -> {rp['affected']}",
        ))

    # Explicit Decision-tracked out-of-scope exclusions per DEC-2026-0135 deferred_follow_up & coverage.boundary
    tracked_exclusions = [
        dict(
            finding_id="excl_deferred_shuriken_speed_cond",
            source_ref=TARGET_PID,
            source_id=lookup[TARGET_PID]["source_id"],
            effect="Legacy weapon_shuriken MODIFIES ex_movement (CSV line 1789) omits living-creature applicability restriction",
            lines=[27],
            disposition="excluded",
            reason="out_of_scope",
            basis="DEC-2026-0135 deferred_follow_up: preserve legacy ID f4a1688c23505712c25a2a36685ccc38a0d83b9fdb287a5992065c121683f5f4 untouched here; track living-creature condition replacement for a separate migration.",
        ),
        dict(
            finding_id="excl_deferred_weapon_modes_and_reach",
            source_ref=TARGET_PID,
            source_id=lookup[TARGET_PID]["source_id"],
            effect="Per-weapon M/R attack-mode dependencies and weapon-specific reach (e.g., Pike 2x C) across Core and supplements",
            lines=[3, 5, 6, 7, 8, 9, 10, 11, 12, 13],
            disposition="excluded",
            reason="out_of_scope",
            basis="DEC-2026-0135 deferred_follow_up: audit per-weapon M/R attack-mode dependencies and weapon-specific reach across Core and supplements separately while preserving tbl_new_weapons CONSTRAINS cbt_attack_roll.",
        ),
        dict(
            finding_id="excl_deferred_other_d06_passages",
            source_ref=TARGET_PID,
            source_id=lookup[TARGET_PID]["source_id"],
            effect="Remaining 103 D06 equipment passages (SD/CS3 weapons, armor, basic gear, 9 SD p. 137 Tavern Drinks, 97 magic items) and 2 SD p. 14 shared citations",
            lines=[1],
            disposition="excluded",
            reason="out_of_scope",
            basis="DEC-2026-0135 Q4 & Constitution 1.2: bounded to CS2 p. 17 NEW WEAPONS TABLE; no implicit certification of other equipment passages.",
        ),
    ]
    findings.extend(tracked_exclusions)
    require(len(findings) == 43 and len(tests) == 39, (len(findings), len(tests)))
    return findings, tests


def project():
    doc, pins, release, inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, baseline, registry, lookup)
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"])
    degrees = rebuild(graph, registry, doc)
    (
        hashes, stats, audit, links, publication,
        ev_count, scope_summary, importer_summary,
    ) = stage(graph, registry, inv["units"], release, ops, doc)
    require(audit["source_snapshot"] == inv["source_snapshot"], "Projected source drift")
    findings, tests = coverage(doc, inv, graph.edges, audit, links, lookup)
    verify_inputs(ROOT, pins)
    csv_sha = digest(_rows_csv(ops["rows"]).encode())
    return dict(
        gup_id=GID,
        revision=1,
        supersedes=None,
        decision_input=dict(id=KEY, path=str(DEC), checksum=PIN),
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        edge_csv_checksum=csv_sha,
        affected_endpoints=degrees,
        projected_assertions=1998,
        preserved_assertions=1982,
        section_updates=9,
        direct_additions=7,
        projected_nodes=764,
        projected_registry=1059,
        projected_evidence_records=ev_count,
        projected_files=hashes,
        projected_publication=publication,
        links=stats,
        book_scope_and_reprint_verification=scope_summary,
        staged_importer_counts=importer_summary,
        candidate_review=audit,
        analyst_evidence=doc["coverage"],
        mechanical_coverage=findings,
        expected_removal_tests=tests,
        deferred_follow_up=doc["deferred_follow_up"],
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
        edge_csv_rows=16,
        operation_index=index,
        operation_index_checksum=digest(
            json.dumps(index, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ),
        operation_index_encoding="UTF-8 JSON, sorted keys, compact separators, unescaped Unicode, no newline",
        canonical_changes=changes,
        edge_changes=dict(
            updates=[dict(e, after=ops["rows"][e["csv_row"] - 1]) for e in index["updates"]],
            additions=[dict(e, row=ops["rows"][e["csv_row"] - 1]) for e in index["additions"]],
            removals=[],
            pending_additions=[],
        ),
        counts=dict(
            additions=7,
            updates=9,
            rows_removed=0,
            edge_field_updates=9,
            canonical_row_net_change=7,
            decisions=1,
            nodes_added=0,
            assertion_evidence_records=269,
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
        constitution_version="1.11",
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
        projected_evidence_records=269,
        book_scope_and_reprint_verification=projection["book_scope_and_reprint_verification"],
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
                "Obtain a fresh isolated blind inventory for shadowdark:CS2:characters:new-weapons:new-weapons-table "
                "(prepared via local-rag/prepare_blind_source.py per AGY_BLIND_READER.md), reconcile against Analyst "
                "inventory and DEC-2026-0135 exclusions, verify Constitution 1.11 + both schemas + 9 CAS repairs + "
                "7 additions + 5 reprint paths across 15 book scopes + test_shadowdark_0133 1.10 isolation, and "
                "publish Review with approval_ready: true."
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
    expected_paths = {PROJECTION, CSV, REPORT, GUP}
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == expected_paths, "Component paths mismatch")
    gup_doc = yaml.safe_load(data[GUP])
    require(
        gup_doc["id"] == GID
        and gup_doc["constitution_version"] == "1.11"
        and gup_doc["authority"] == [KEY]
        and "operation_model" not in gup_doc,
        "GUP shape/authority drift",
    )
    require(digest(data[CSV]) == projection["edge_csv_checksum"], "CSV checksum mismatch")
    rows = list(csv.DictReader(io.StringIO(data[CSV].decode("utf-8"))))
    require(len(rows) == 16, "CSV row count mismatch")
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
