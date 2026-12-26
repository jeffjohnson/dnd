"""Build the single CSV-backed SD-MAGIC-ITEMS-01 migration plan authorized by DEC-2026-0143 + DEC-2026-0144 (r02).

Generates and publishes four create-only revision-2 artifacts under joint authority `[DEC-2026-0143, DEC-2026-0144]`
consuming `REV-GUP-MIG-DEC-2026-0143-r01-r01` (`BOOK_SOURCE_PROVENANCE`) against `INT-20261225-006` under
Constitution 1.12, while preserving all five immutable `r01` artifacts untouched (including the lossless
normalized Analyst inventory `books/shadowdark/sd/artifacts/evidence/DEC-2026-0143/r01/analyst.normalized.json`):
- `books/shadowdark/sd/artifacts/evidence/DEC-2026-0143/r02/projection.json`
- `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0143-r02.edges.csv` (exact preserved 12 ordinary additions)
- `build/reports/GUP-MIG-DEC-2026-0143-r02.validation.json`
- `books/shadowdark/sd/artifacts/gup/GUP-MIG-DEC-2026-0143-r02.yaml`

Operations (Options 1A + 2A + amended 3A + DEC-2026-0144 Option A1, 0 updates, 0 deletions, 0 registrations):
- CSV rows 1-2: `rule_resting GATES item_wand_of_unlife` and `rule_resting GATES item_wand_of_warding`
  (`enables/derived` per DEC-2026-0144 Option A1, Constitution 1.12 Section 5, Invariant 17)
- CSV rows 3-5: `rule_disadvantage FEEDS_INTO item_staff_of_the_cobra`, `rule_advantage FEEDS_INTO item_true_name`,
  `rule_disadvantage FEEDS_INTO item_war_horn_of_the_angels`
- CSV rows 6-8: `item_wand_of_unlife CLASSIFIED_AS item_wand`, `item_wand_of_warding CLASSIFIED_AS item_wand`
  (authorized by Constitution 1.12 Section 2.4), `item_staff_of_the_cobra CLASSIFIED_AS item_weapon`
- CSV row 9: `rule_hit_points TRIGGERS item_staff_of_the_cobra` (`reversion to staff`, qualitative depletion)
- CSV rows 10-11: `item_thrice_blessed_sword CONSTRAINS cbt_attack_roll` (`target refusal`) and
  `item_thrice_blessed_sword CONSTRAINS rule_death` (`conversion demand`)
- CSV row 12: `rule_thrown TRIGGERS item_warhammer_of_the_dwarf_lords` (`return to hand`)

Projects `2,071` assertions (`edges_master.csv` `sha256:fbcee8352c6fb9a03ed2639cb4227fb7ecd640e459b2dd3e0942520e6a8c3b89`),
`780` canonical nodes, `1,071` registry rows (`16` affected endpoints), `269` snapshot-rebound evidence records,
`1,481` SD links (`2,071/2,071` uniquely selected citations, `12` new `exact_page_section`, `0` shared/entity
fallbacks, `0` defects/warnings), `240` unrestricted queries (`16` endpoints x `15` book scopes), `360` new
endpoint checks, both damage paths (`L642` and `L689` -> `L144`), staged `local-rag` projection (`2,071`/`780`/`269`),
exact four-book `book_sources` provenance across all three artifacts, and isolated standard
`adnd1e_integrator.integrate()` matching all 4 canonical/registry files byte-for-byte.
"""
import argparse
import csv
import io
import itertools
import json
from pathlib import Path
import shutil
import subprocess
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
from ingestion.review import verify_release
from .compiler import TOOL_NAME, TOOL_VERSION
from .emit import _dump, _rows_csv, preflight_create_only
from .shadowdark_0122 import ROOT, SD, BOOKS, IDENTITY_REDIRECTS, IDENTITY_REDIRECTS_PIN, aid, require, validate_exports
from .shadowdark_0135 import RULESET_PINS, VAL_PINS

KEY = "DEC-2026-0143"
KEY_SUPP = "DEC-2026-0144"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
DEC_SUPP = SD / f"escalations/decisions/{KEY_SUPP}.yaml"
PIN = "sha256:ff7d37035420ca008c4f815d9cfb6da4756b127ff747f2aafc636ffc1e663a31"
PIN_SUPP = "sha256:2f6e92e69645709e39d617b00455fe6bbef80f84f9d04259e2e85282b56ce65f"
BASE = SD / "manifests/INT-20261225-006.json"
ART = BOOKS / "sd/artifacts"

REV_ID = f"REV-GUP-MIG-{KEY}-r01-r01"
REV_PATH = ART / f"reviews/{REV_ID}.yaml"
REV_PIN = "sha256:3bf207817e1d5c887c1de8161d1e73de212ca3d0f7b16b296b41f97faf847947"

GID_R01 = f"GUP-MIG-{KEY}-r01"
LINEAGE = f"MIG-{KEY}"
NORM_INV = ART / f"evidence/{KEY}/r01/analyst.normalized.json"
NORM_INV_PIN = "sha256:ef5b7fcd323a00ee6ab0c2e6f83bed92a8bdb0cfa6976dcc17f130bbf1f18760"
R01_CSV_SHA = "sha256:2113494cbc4ecbd98ee18700668ca36b0d880d63f37762316b87aa3a263063da"
R01_OI_SHA = "sha256:268cad9dca8a942897de343b1c3ef437c2ef72ad922196ddd8754c7a7471ce19"
R01_PINS = {
    str(ART / f"gup/{GID_R01}.yaml"): "sha256:dde0a3394cf82744a636697b193c171a04d67ca5489339eac0ac7e051a15f348",
    str(ART / f"gup/{GID_R01}.edges.csv"): R01_CSV_SHA,
    str(Path(f"build/reports/{GID_R01}.validation.json")): "sha256:f1bdf9e131845b6392dcd025187bab0ec489c03a8e525d2564f492a45c4abd11",
    str(ART / f"evidence/{KEY}/r01/projection.json"): "sha256:214164ec9be06bf996c773a91fbbc984dc9b0ca9be5f195dd5e9056f656c7eed",
    str(NORM_INV): NORM_INV_PIN,
}

EXPECTED_BOOK_SOURCES = [
    dict(
        path="books/shadowdark/sd/jsonl/passages.jsonl",
        checksum="sha256:f2381c28b067cdff4cc4a4bc7db21c6383acfa018100527225c7449fafdfe096",
        book_id="sd",
        source_id="sd-steward-intake",
        passages=733,
    ),
    dict(
        path="books/shadowdark/cs1/jsonl/passages.jsonl",
        checksum="sha256:0387a5951792878bc3fe8f9954a3856a99e5ef21933e923f16853dab51c19751",
        book_id="cs1",
        source_id="cs1-steward-intake",
        passages=162,
    ),
    dict(
        path="books/shadowdark/cs2/jsonl/passages.jsonl",
        checksum="sha256:88e42ec9d613892328a63ec8a3ba9e3c360610c630ec5fd6679f765e5b6e775e",
        book_id="cs2",
        source_id="cs2-steward-intake",
        passages=127,
    ),
    dict(
        path="books/shadowdark/cs3/jsonl/passages.jsonl",
        checksum="sha256:097eb19390d60478820bf40230305b95b940546b775d2556f82175de879a8b47",
        book_id="cs3",
        source_id="cs3-steward-intake",
        passages=140,
    ),
]
BOOK_SOURCE_KEYS = frozenset({"path", "checksum", "book_id", "source_id", "passages"})
FORBIDDEN_PASSAGE_KEYS = frozenset({"passage_id", "text", "section", "page_start", "page_end", "citation_code", "ruleset_id", "unit_type"})

GID = f"GUP-MIG-{KEY}-r02"
GUP = ART / f"gup/{GID}.yaml"
CSV = GUP.with_suffix(".edges.csv")
REPORT = Path(f"build/reports/{GID}.validation.json")
PROJ = ART / f"evidence/{KEY}/r02/projection.json"

EDGE = str(SD / "canonical/edges_master.csv")
NODES = str(SD / "canonical/nodes_master.csv")
GRAPH_JSON = str(SD / "canonical/graph.json")
REG = str(SD / "registries/nodes.csv")

SCOPED_PIDS = (
    "shadowdark:SD:treasure:magic-items:staff-of-the-cobra",
    "shadowdark:SD:treasure:magic-items:thrice-blessed-sword",
    "shadowdark:SD:treasure:magic-items:true-name",
    "shadowdark:SD:treasure:magic-items:wand-of-unlife",
    "shadowdark:SD:treasure:magic-items:wand-of-warding",
    "shadowdark:SD:treasure:magic-items:war-horn-of-the-angels",
    "shadowdark:SD:treasure:magic-items:warhammer-of-the-dwarf-lords",
)

EXPECTED_EDGES_SHA = "sha256:fbcee8352c6fb9a03ed2639cb4227fb7ecd640e459b2dd3e0942520e6a8c3b89"
RULESET_1_11_PIN = "sha256:4ee55bc4e7796a66181561eb5363eac21e93c4f9942a86e8398728fdc1468dd4"

QUEUE_PATH = Path("reports/shadowdark_dependency_queue.json")
QUEUE_PIN = "sha256:82cf4bc7caf091a54fd842fc9ee78cf41f875ef6ecf3a81ea8f5a886083a3136"
HIST_SCREEN_PATH = Path("reports/shadowdark_dependency_screen.json")
HIST_SCREEN_PIN = "sha256:3c6695ae72d3c95c090ef3e3df6e91e060ab388ce07bfa5927108952de2be923"

REFINEMENT_NOTE = (
    "Preserves the original flat Analyst inventory at "
    "books/shadowdark/sd/artifacts/evidence/ESC-2026-12-25T22.59.49.802Z/analyst.json byte-for-byte and "
    "derives books/shadowdark/sd/artifacts/evidence/DEC-2026-0143/r01/analyst.normalized.json losslessly "
    "(grouping by passage_id, copying claim to effect, retaining IDs, lines, order, actor, and "
    "source_snapshot, setting role analyst). Refines Analyst findings per DEC-2026-0143 + DEC-2026-0144: "
    "(1) mi06 uses qualitative depletion condition 'when the transformed giant snake runs out of hit points' "
    "(08f6f498...); (2) mi13/mi14 split Thrice-Blessed Sword personality into target refusal CONSTRAINS "
    "cbt_attack_roll ('against worshippers of lawful gods', 4e0e2562...) and conversion demand CONSTRAINS "
    "rule_death ('before slaying a foe with the sword', 0a9bc6c0...); (3) mi38 elevates Warhammer return to "
    "hand to rule_thrown TRIGGERS item_warhammer_of_the_dwarf_lords ('after the warhammer is thrown', "
    "improves/read, 2ddd73ff...); (4) rows 1 and 2 (mi22, mi28) use enables/derived per DEC-2026-0144 Option A1 "
    "and Constitution 1.12 Section 5."
)


def verify_historical_releases_1_12(root=ROOT):
    """Verify all four signed passage releases against pinned historical ruleset.yaml snapshots from 1.12."""
    rules_rel = SD / "ruleset.yaml"
    cur_rules = (root / rules_rel).read_bytes()
    hist_111 = cur_rules.replace(
        b"constitution_version: '1.12'", b"constitution_version: '1.11'", 1
    ).replace(b"  - '1.11'\n", b"", 1)
    hist_110 = hist_111.replace(
        b"constitution_version: '1.11'", b"constitution_version: '1.10'", 1
    ).replace(b"  - '1.10'\n", b"", 1)
    hist_19 = hist_110.replace(
        b"constitution_version: '1.10'", b"constitution_version: '1.9'", 1
    ).replace(b"  - '1.9'\n", b"", 1)
    hist_18 = hist_19.replace(
        b"constitution_version: '1.9'", b"constitution_version: '1.8'", 1
    ).replace(b"  - '1.8'\n", b"", 1)
    require(digest(hist_111) == RULESET_1_11_PIN, "Historical 1.11 ruleset replay mismatch")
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


def verify_constitution_1_12(root=ROOT):
    """Verify Constitution 1.12, ruleset.yaml, both 1.12 graph schemas, historical revalidation, and unknown-version rejection."""
    rs = yaml.safe_load((root / SD / "ruleset.yaml").read_bytes())
    require(rs["constitution_version"] == "1.12", "ruleset.yaml constitution_version != 1.12")
    expected_hist = ["1.0", "1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.8", "1.9", "1.10", "1.11"]
    require(rs["historical_gur_constitution_versions"] == expected_hist, "Unexpected historical versions")

    text = (root / SD / "governance/constitution.md").read_text(encoding="utf-8")
    require("**Version 1.12.**" in text, "Constitution version header mismatch")
    require("DEC-2026-0143" in text, "DEC-2026-0143 authority missing from constitution")
    require(
        "| `item_` | `item_weapon`, `item_armor`, `item_gear`, `item_magic_item`, or `item_wand` | equipment category | at most one per supported target |" in text,
        "item_wand equipment-category row missing",
    )
    require("An individual expressly identified as a wand may carry both `item_wand`" in text, "Wand overlap clause missing")

    valid_entry = {
        "source_ref": SCOPED_PIDS[3],
        "effect": "Wand of Unlife is classified as an individual wand",
        "disposition": "proposed",
        "basis": "SD p. 319 WAND OF UNLIFE",
        "references": ["20bbc2781e2ac3e6e956a127bcf83cef8329822c7bbcddeca49ba63d4319097d"],
    }
    for sname in ("gur.schema.json", "gup.schema.json"):
        sdoc = json.loads((root / "schemas/shadowdark/graph" / sname).read_bytes())
        require(
            sdoc["properties"]["constitution_version"]["enum"] == expected_hist + ["1.12"],
            f"{sname}: enum drift",
        )
        require(
            sdoc["if"]["properties"]["constitution_version"]["enum"] == ["1.9", "1.10", "1.11", "1.12"],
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
        # Historical 1.0..1.8 valid without mechanical_coverage
        for ver in ("1.0", "1.8"):
            require(not list(validator.iter_errors({**base, "constitution_version": ver})), f"{sname}: {ver} rejected")
        # 1.9..1.12 require non-empty mechanical_coverage
        for ver in ("1.9", "1.10", "1.11", "1.12"):
            require(bool(list(validator.iter_errors({**base, "constitution_version": ver}))), f"{sname}: {ver} missing cov")
            require(
                bool(list(validator.iter_errors({**base, "constitution_version": ver, "mechanical_coverage": []}))),
                f"{sname}: {ver} empty cov",
            )
            ok_doc = {**base, "constitution_version": ver, "mechanical_coverage": [valid_entry]}
            require(not list(validator.iter_errors(ok_doc)), f"{sname}: {ver} valid doc rejected")
        # Unknown/future versions fail
        for bad_ver in ("1.13", "2.0", "0.9"):
            require(
                bool(list(validator.iter_errors({**base, "constitution_version": bad_ver, "mechanical_coverage": [valid_entry]}))),
                f"{sname}: {bad_ver} accepted",
            )


def normalize_analyst_inventory(flat_inv, scope_pids=SCOPED_PIDS):
    """Losslessly derive the mechanical_audit role/units inventory from the preserved flat Analyst inventory."""
    require(
        flat_inv.get("version") == 1
        and flat_inv.get("ruleset") == "shadowdark"
        and isinstance(flat_inv.get("findings"), list)
        and len(flat_inv["findings"]) == 39,
        "Unexpected flat Analyst inventory shape",
    )
    units = {pid: [] for pid in scope_pids}
    seen_ids = set()
    for row in flat_inv["findings"]:
        pid = row["passage_id"]
        require(pid in units, ("Unknown passage in flat inventory", pid))
        fid = row["id"]
        require(fid not in seen_ids, ("Duplicate finding id", fid))
        seen_ids.add(fid)
        units[pid].append(dict(id=fid, lines=list(row["lines"]), effect=row["claim"]))

    normalized = dict(
        version=flat_inv["version"],
        ruleset=flat_inv["ruleset"],
        role="analyst",
        actor=flat_inv["actor"],
        source_snapshot=flat_inv["source_snapshot"],
        units=units,
    )
    # Prove exact one-to-one lossless bijection back to flat findings
    reconstructed = [
        dict(id=item["id"], passage_id=pid, lines=item["lines"], claim=item["effect"])
        for pid in scope_pids
        for item in normalized["units"][pid]
    ]
    require(reconstructed == flat_inv["findings"], "Lossless normalization bijection failed")
    return normalized


def validate_book_sources(book_sources, expected_pins=None, *, expected_descriptors=EXPECTED_BOOK_SOURCES):
    """Validate that book_sources holds the exact four book export descriptors (no missing, duplicate, stale, or passage entries)."""
    require(isinstance(book_sources, list), "book_sources must be a list")
    require(len(book_sources) == len(expected_descriptors), f"Expected {len(expected_descriptors)} book_sources, got {len(book_sources)}")
    seen_books, seen_paths = set(), set()
    for idx, entry in enumerate(book_sources):
        require(isinstance(entry, dict), f"book_sources[{idx}] must be a mapping")
        keys = set(entry)
        require(not (keys & FORBIDDEN_PASSAGE_KEYS), f"Full-passage entry forbidden in book_sources[{idx}]: {sorted(keys & FORBIDDEN_PASSAGE_KEYS)}")
        require(keys == BOOK_SOURCE_KEYS, f"Unexpected book_sources[{idx}] keys: {sorted(keys)}")
        bid, bpath = entry["book_id"], entry["path"]
        require(bid not in seen_books, f"Duplicate book_id in book_sources: {bid}")
        require(bpath not in seen_paths, f"Duplicate path in book_sources: {bpath}")
        seen_books.add(bid)
        seen_paths.add(bpath)
        if expected_pins is not None:
            require(
                bpath in expected_pins and entry["checksum"] == expected_pins[bpath],
                f"Stale or unpinned book_sources checksum for {bpath}: {entry['checksum']}",
            )
    require(book_sources == expected_descriptors, ("book_sources descriptors drift", book_sources, expected_descriptors))
    return book_sources


def inputs():
    """Verify DEC-2026-0143, DEC-2026-0144, REV-0143-r01-r01, r01 immutability, INT-20261225-006, Constitution 1.12, prior 1.11 pins, 4 signed releases, and coverage pins."""
    require(digest((ROOT / DEC).read_bytes()) == PIN, "DEC-2026-0143 drift")
    require(digest((ROOT / DEC_SUPP).read_bytes()) == PIN_SUPP, "DEC-2026-0144 drift")
    require(digest((ROOT / REV_PATH).read_bytes()) == REV_PIN, "REV-GUP-MIG-DEC-2026-0143-r01-r01 drift")
    doc = yaml.safe_load((ROOT / DEC).read_bytes())
    supp = yaml.safe_load((ROOT / DEC_SUPP).read_bytes())
    rev = yaml.safe_load((ROOT / REV_PATH).read_bytes())
    require(
        doc["id"] == KEY
        and doc["status"] == "approved"
        and doc["constitution_version"] == "1.12"
        and doc["escalation_id"] == "ESC-2026-12-25T22.59.49.802Z"
        and doc["migration_required"] is True
        and supp["id"] == KEY_SUPP
        and supp["status"] == "approved"
        and supp["constitution_version"] == "1.12"
        and supp["escalation_id"] == "ESC-2026-12-25T23.08.37.688Z"
        and supp["joint_authority"] == [KEY, KEY_SUPP]
        and supp["canonical_migration"]["expected_edges_checksum"] == EXPECTED_EDGES_SHA
        and rev["id"] == REV_ID
        and rev["overall_disposition"] == "revision_required"
        and rev["reviewed_gup"]["id"] == GID_R01
        and rev["reviewed_gup"]["operation_index_checksum"] == R01_OI_SHA
        and rev["required_builder_revision"]["supersedes"] == GID_R01
        and rev["required_builder_revision"]["review_id"] == REV_ID
        and len(rev["findings"]) == 1
        and rev["findings"][0]["code"] == "BOOK_SOURCE_PROVENANCE"
        and rev["findings"][0]["expected_book_sources"] == EXPECTED_BOOK_SOURCES,
        "DEC-2026-0143 / DEC-2026-0144 / REV-0143-r01-r01 metadata drift",
    )

    # Verify current 1.12 governance pins AND prior 1.11 governance pins at Analyst commit
    verify_constitution_1_12(ROOT)
    verify_inputs(ROOT, {gp["path"]: gp["checksum"] for gp in doc["governance_pins"]})
    if (ROOT / ".git").exists():
        prior_commit = doc["prior_governance"]["commit"]
        for rel, exp in doc["prior_governance"]["pins"].items():
            raw = subprocess.check_output(["git", "show", f"{prior_commit}:{rel}"], cwd=ROOT)
            require(digest(raw) == exp, ("Prior 1.11 governance pin drift", prior_commit, rel))

    hist_records = verify_historical_releases_1_12(ROOT)

    base = json.loads((ROOT / BASE).read_bytes())
    release = base["release"]["data"]
    require(
        base["id"] == "INT-20261225-006"
        and base["constitution_version"] == "1.11"
        and base["counts"]["after"] == {"edges": 2059, "nodes": 780, "registry": 1071}
        and len(release) == 13,
        "Baseline INT-20261225-006 drift",
    )

    pins = {
        str(DEC): PIN,
        str(DEC_SUPP): PIN_SUPP,
        str(REV_PATH): REV_PIN,
        str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN,
        str(QUEUE_PATH): QUEUE_PIN,
        str(HIST_SCREEN_PATH): HIST_SCREEN_PIN,
        **R01_PINS,
    }
    for d in (doc, supp):
        for item in d["evidence"]:
            require(pins.get(item["path"], item["checksum"]) == item["checksum"], ("Evidence pin conflict", item["path"]))
            pins[item["path"]] = item["checksum"]
    for gp in doc["governance_pins"]:
        require(pins.get(gp["path"], gp["checksum"]) == gp["checksum"], ("Gov pin conflict", gp["path"]))
        pins[gp["path"]] = gp["checksum"]
    for book, rec in hist_records.items():
        p_path, p_sha = str(BOOKS / book / "jsonl/passages.jsonl"), rec["passages"]["checksum"]
        require(pins.get(p_path, p_sha) == p_sha, ("Historical passage pin conflict", p_path))
        pins[p_path] = p_sha
    for path, sha in release.items():
        require(pins.get(path, sha) == sha, ("Release pin conflict", path))
        pins[path] = sha
    verify_inputs(ROOT, pins)

    live_edges, live_ev = retrieval.verified_snapshot()
    require(len(live_edges) == 2059 and len(live_ev) == 269, (len(live_edges), len(live_ev)))

    mc = doc["mechanical_coverage"]
    require(mc == supp["mechanical_coverage"], "mechanical_coverage mismatch between 0143 and 0144")
    flat_inv = json.loads((ROOT / mc["analyst_inventory"]).read_bytes())
    norm_inv = normalize_analyst_inventory(flat_inv, SCOPED_PIDS)
    require(
        digest(json_bytes(norm_inv)) == NORM_INV_PIN
        and (ROOT / NORM_INV).read_bytes() == json_bytes(norm_inv),
        "Preserved immutable r01 normalized Analyst inventory drift",
    )
    scope = [l.strip() for l in (ROOT / mc["scope_file"]).read_text(encoding="utf-8").splitlines() if l.strip()]
    require(scope == list(SCOPED_PIDS), "Scope file drift")

    snapshot, ok = ma.scan(ROOT, "shadowdark", set(SCOPED_PIDS))
    snapshot["node_screen"] = dict(sorted(snapshot["node_screen"].items()))
    require(
        ok
        and not snapshot["citation_failures"]
        and snapshot["passages"] == 7
        and snapshot["nonblank_lines"] == 31
        and snapshot["source_snapshot"] == mc["source_snapshot"] == flat_inv["source_snapshot"]
        and snapshot["snapshot"] == mc["audit_snapshot"],
        "Baseline mechanical audit drift",
    )
    for pid in SCOPED_PIDS:
        require(
            {n for item in norm_inv["units"][pid] for n in item["lines"]} == set(snapshot["units"][pid]["source_lines"]),
            ("Incomplete Analyst line coverage", pid),
        )
    return doc, supp, pins, release, flat_inv, norm_inv, snapshot


def plan(doc, supp, baseline, registry, lookup):
    """Build the exact 12 ordered ordinary additions authorized by DEC-2026-0143 + DEC-2026-0144."""
    reg_by_id = {r.values["id"]: r.values for r in registry.rows}
    dec_adds = doc["canonical_migration"]["additions"]
    supp_adds = supp["canonical_migration"]["additions"]
    require(len(dec_adds) == 12 and len(supp_adds) == 12, (len(dec_adds), len(supp_adds)))
    require(
        not supp["canonical_migration"]["updates"]
        and not supp["canonical_migration"]["removals"]
        and not supp["canonical_migration"]["registrations"]
        and not supp["canonical_migration"]["registered_activations"],
        "Unexpected non-addition operations in DEC-2026-0144",
    )

    existing_aids = {aid(e) for e in baseline}
    rows, additions, index_adds = [], [], []
    for idx, (orig, corr) in enumerate(zip(dec_adds, supp_adds), 1):
        require(orig["csv_row"] == idx and corr["csv_row"] == idx, ("Row numbering drift", idx))
        require(orig["assertion_id"] == corr["assertion_id"], ("ID mismatch between 0143 and 0144", idx))
        orig_row = dict(orig["row"])
        corr_row = dict(corr["row"])
        if idx in (1, 2):
            require(
                orig_row["edge_type"] == "GATES"
                and orig_row["polarity"] == "neutral"
                and corr_row["polarity"] == "enables"
                and corr_row["polarity_basis"] == "derived",
                ("Expected DEC-2026-0144 enables/derived correction on rows 1-2", idx),
            )
            require({**orig_row, "polarity": "enables"} == corr_row, ("Unexpected field drift on row", idx))
        else:
            require(orig_row == corr_row, ("Unexpected diff between 0143 and 0144 on row", idx))

        for side in ("source", "target"):
            nid = corr_row[f"{side}_id"]
            require(nid in reg_by_id and int(reg_by_id[nid]["degree"]) >= 1, ("Endpoint not active", nid))
            require(reg_by_id[nid]["label"] == corr_row[f"{side}_label"], ("Label mismatch", nid))

        ref = aid(corr_row)
        require(ref == corr["assertion_id"] and ref not in existing_aids, ("Assertion ID error", idx, ref))
        existing_aids.add(ref)
        require(corr["target_passage_id"] in lookup, ("Unknown target passage", corr["target_passage_id"]))

        rows.append(corr_row)
        additions.append(dict(
            csv_row=idx,
            canonical_line_after=2060 + idx,
            ref=ref,
            target_passage_id=corr["target_passage_id"],
            source_line=corr["source_line"],
            row=corr_row,
        ))
        index_adds.append(dict(csv_row=idx, ref=ref))

    index = dict(updates=[], additions=index_adds, pending_additions=[])
    return dict(rows=rows, additions=additions, index=index)


def replay(baseline, ops, index, csv_rows):
    """Apply the 12 exact ordinary additions by strict append."""
    require(index == ops["index"] and csv_rows == ops["rows"], "Operation replay mismatch")
    out = [dict(r) for r in baseline] + [dict(r) for r in csv_rows]
    require(len(out) == 2071, len(out))
    return out


def rebuild(graph, registry, supp):
    """Rebuild canonical nodes and registry degrees; verify exact 16 degree deltas and 780/1071 totals."""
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
    require(len(expected_deltas) == 16 and {k: v["delta"] for k, v in deltas.items()} == expected_deltas, (deltas, expected_deltas))

    for entry in registry.rows:
        nid = entry.values["id"]
        if nid in after_nodes:
            entry.values["degree"] = str(after_nodes[nid]["degree"])
            entry.values["roles"] = after_nodes[nid]["roles"]
        else:
            entry.values["degree"] = "0"
            entry.values["roles"] = ""
    return dict(sorted(deltas.items()))


def check_serialization(edges_path, ops):
    with edges_path.open(encoding="utf-8-sig", newline="") as fh:
        written = list(csv.DictReader(fh))
    require(len(written) == 2071, len(written))
    require(written[2059:] == ops["rows"], "Appended 12 rows serialization mismatch")


def build_coverage_entries(edges, links_by_aid, flat_inv, norm_inv):
    """Build mechanical_coverage entries covering all 39 Analyst findings across 7 passages (31 nonblank lines) and removal tests."""
    by_aid = {aid(e): e for e in edges}

    def find_aid(src, etype, tgt, aspect=None):
        hits = [
            k for k, e in by_aid.items()
            if e["source_id"] == src and e["edge_type"] == etype and e["target_id"] == tgt
            and (aspect is None or e["aspect"] == aspect)
        ]
        require(len(hits) == 1, ("Expected unique edge", src, etype, tgt, aspect, hits))
        return hits[0]

    l164_damage = find_aid("cbt_damage_roll", "FEEDS_INTO", "rule_damage", "damage amount")

    entries = []
    removal_tests = []
    covered_ids = set()

    def add_entry(cid, fid, pid, lines, effect, disp, refs, basis, reason=None, remove=None, affected=None):
        covered_ids.add(fid)
        e = dict(
            source_ref=pid,
            effect=effect,
            disposition=disp,
            basis=basis,
            analyst_finding_ids=[fid],
            source_lines=list(lines),
        )
        if refs:
            e["references"] = list(refs)
        if reason is not None:
            e["exclusion_reason"] = reason
        entries.append(e)
        if refs:
            e0 = by_aid[refs[0]]
            r_node = remove or e0["source_id"]
            a_node = affected or (e0["target_id"] if r_node == e0["source_id"] else e0["source_id"])
            removal_tests.append(dict(
                id=cid, passage_id=pid, remove=r_node, affected=a_node, references=list(refs),
            ))

    # Map every single one of the 39 Analyst findings explicitly
    P_COBRA, P_SWORD, P_NAME, P_UNLIFE, P_WARD, P_HORN, P_HAMMER = SCOPED_PIDS
    A = {r["id"]: r for r in flat_inv["findings"]}

    # Staff of the Cobra (mi01..mi07)
    add_entry("mi01", "mi01", P_COBRA, [1], A["mi01"]["claim"], "represented",
              [find_aid("item_staff_of_the_cobra", "CLASSIFIED_AS", "item_magic_item")],
              "Existing L619 magic item classification.")
    add_entry("mi02", "mi02", P_COBRA, [3], A["mi02"]["claim"], "excluded", [],
              "Descriptive flavor text.", reason="nonmechanical")
    add_entry("mi03_cls", "mi03", P_COBRA, [5], "Staff of the Cobra is classified as a weapon (item_weapon)", "proposed",
              [find_aid("item_staff_of_the_cobra", "CLASSIFIED_AS", "item_weapon")],
              "DEC-2026-0143 Q3: +1 staff classified as item_weapon.")
    add_entry("mi03_atk", "mi03", P_COBRA, [5], "Staff of the Cobra grants +1 attack bonus", "represented",
              [find_aid("item_staff_of_the_cobra", "MODIFIES", "cbt_attack_roll", "attack bonus")],
              "Existing L622 attack bonus.")
    add_entry("mi03_dmg", "mi03", P_COBRA, [5], "Staff of the Cobra grants +1 damage bonus", "represented",
              [find_aid("item_staff_of_the_cobra", "MODIFIES", "cbt_damage_roll", "damage bonus")],
              "Existing L623 damage bonus.")
    add_entry("mi04", "mi04", P_COBRA, [7], A["mi04"]["claim"], "represented",
              [find_aid("item_staff_of_the_cobra", "MODIFIES", "rule_reaction_check")],
              "Existing L624 snake reaction attitude.")
    add_entry("mi05", "mi05", P_COBRA, [9], A["mi05"]["claim"], "represented",
              [find_aid("item_staff_of_the_cobra", "TRIGGERS", "monster_snake_giant")],
              "Existing L625 giant snake transformation; daily frequency and 5-round duration remain numeric prose.")
    add_entry("mi06", "mi06", P_COBRA, [9], "Transformed giant snake reverts to staff when it runs out of hit points", "proposed",
              [find_aid("rule_hit_points", "TRIGGERS", "item_staff_of_the_cobra", "reversion to staff")],
              "DEC-2026-0143 Q3 refinement: qualitative hit-point depletion trigger.")
    add_entry("mi07_disadv", "mi07", P_COBRA, [11], "Disadvantage input on attacks and hostile spells targeting snakes", "proposed",
              [find_aid("rule_disadvantage", "FEEDS_INTO", "item_staff_of_the_cobra")],
              "DEC-2026-0143 Q2: explicit rule_disadvantage dependency.")
    add_entry("mi07_atk", "mi07", P_COBRA, [11], "Attack roll disadvantage when targeting snakes", "represented",
              [find_aid("item_staff_of_the_cobra", "CONSTRAINS", "cbt_attack_roll")],
              "Existing L620 attack disadvantage constraint.")
    add_entry("mi07_cast", "mi07", P_COBRA, [11], "Spellcasting check disadvantage on hostile spells targeting snakes", "represented",
              [find_aid("item_staff_of_the_cobra", "CONSTRAINS", "rule_spellcasting_check")],
              "Existing L621 hostile spellcasting disadvantage constraint.")

    # Thrice-Blessed Sword (mi08..mi14)
    add_entry("mi08", "mi08", P_SWORD, [1], A["mi08"]["claim"], "represented",
              [find_aid("item_thrice_blessed_sword", "CLASSIFIED_AS", "item_magic_item")],
              "Existing L638 magic item classification.")
    add_entry("mi09", "mi09", P_SWORD, [3], A["mi09"]["claim"], "excluded", [],
              "Descriptive flavor text.", reason="nonmechanical")
    add_entry("mi10_cls", "mi10", P_SWORD, [5], "Thrice-Blessed Sword is classified as item_weapon", "represented",
              [find_aid("item_thrice_blessed_sword", "CLASSIFIED_AS", "item_weapon")],
              "Existing L639 weapon classification.")
    add_entry("mi10_atk", "mi10", P_SWORD, [5], "Thrice-Blessed Sword grants +3 attack bonus", "represented",
              [find_aid("item_thrice_blessed_sword", "MODIFIES", "cbt_attack_roll", "attack bonus")],
              "Existing L640 attack bonus.")
    add_entry("mi10_dmg", "mi10", P_SWORD, [5], "Thrice-Blessed Sword grants +3 damage bonus", "represented",
              [find_aid("item_thrice_blessed_sword", "MODIFIES", "cbt_damage_roll", "damage bonus")],
              "Existing L641 damage bonus.")
    add_entry("mi11_law", "mi11", P_SWORD, [5], "Lawful alignment gates wielding Thrice-Blessed Sword", "represented",
              [find_aid("alignment_lawful", "GATES", "item_thrice_blessed_sword")],
              "Existing L114 lawful alignment gate.")
    add_entry("mi11_cls", "mi11", P_SWORD, [5], "Priest class gates wielding Thrice-Blessed Sword", "represented",
              [find_aid("class_priest", "GATES", "item_thrice_blessed_sword")],
              "Existing L173 priest class gate.")
    add_entry("mi11_tit", "mi11", P_SWORD, [5], "Priest Templar title or higher gates wielding Thrice-Blessed Sword", "represented",
              [find_aid("tbl_priest_titles", "GATES", "item_thrice_blessed_sword")],
              "Existing L1636 priest title gate.")
    add_entry("mi12_path", "mi12", P_SWORD, [7], "Double damage against demons, devils, and undead reaches rule_damage via cbt_damage_roll -> L144", "represented",
              [find_aid("item_thrice_blessed_sword", "MODIFIES", "cbt_damage_roll", "damage multiplier"), l164_damage],
              "DEC-2026-0143 Q4: existing L642 -> L144 (SD p. 89 DAMAGE) two-step path; no duplicate rule_damage shortcut.",
              remove="item_thrice_blessed_sword", affected="rule_damage")
    add_entry("mi13_conv", "mi13", P_SWORD, [9], "Thrice-Blessed Sword demands each foe be given a chance to convert before being slain", "proposed",
              [find_aid("item_thrice_blessed_sword", "CONSTRAINS", "rule_death", "conversion demand")],
              "DEC-2026-0143 Q3 refinement: lethal-use constraint without granting immunity or altering death rolls.")
    add_entry("mi13_prose", "mi13", P_SWORD, [9], "Lawful, virtuous, naive personality descriptors", "excluded", [],
              "Roleplay personality descriptors outside the conversion demand.", reason="nonmechanical")
    add_entry("mi14", "mi14", P_SWORD, [9], "Thrice-Blessed Sword refuses to be wielded against worshippers of lawful gods", "proposed",
              [find_aid("item_thrice_blessed_sword", "CONSTRAINS", "cbt_attack_roll", "target refusal")],
              "DEC-2026-0143 Q3: target refusal constraint distinct from wielder alignment gate L114.")

    # True Name (mi15..mi17)
    add_entry("mi15", "mi15", P_NAME, [1], A["mi15"]["claim"], "represented",
              [find_aid("item_true_name", "CLASSIFIED_AS", "item_magic_item")],
              "Existing L663 magic item classification.")
    add_entry("mi16", "mi16", P_NAME, [3], A["mi16"]["claim"], "excluded", [],
              "Descriptive lore text.", reason="nonmechanical")
    add_entry("mi17_adv", "mi17", P_NAME, [5], "Advantage input when uttering a creature's True Name", "proposed",
              [find_aid("rule_advantage", "FEEDS_INTO", "item_true_name")],
              "DEC-2026-0143 Q2: explicit rule_advantage dependency.")
    add_entry("mi17_atk", "mi17", P_NAME, [5], "Attack roll advantage when uttering target's True Name", "represented",
              [find_aid("item_true_name", "MODIFIES", "cbt_attack_roll")],
              "Existing L664 attack advantage.")
    add_entry("mi17_cast", "mi17", P_NAME, [5], "Spellcasting check advantage when uttering target's True Name", "represented",
              [find_aid("item_true_name", "MODIFIES", "rule_spellcasting_check")],
              "Existing L665 spellcasting advantage.")

    # Wand of Unlife (mi18..mi23)
    add_entry("mi18", "mi18", P_UNLIFE, [1], A["mi18"]["claim"], "represented",
              [find_aid("item_wand_of_unlife", "CLASSIFIED_AS", "item_magic_item")],
              "Existing L670 magic item classification.")
    add_entry("mi19", "mi19", P_UNLIFE, [3], A["mi19"]["claim"], "excluded", [],
              "Descriptive flavor text.", reason="nonmechanical")
    add_entry("mi20_wand", "mi20", P_UNLIFE, [5], "Wand of Unlife is classified as an individual wand (item_wand)", "proposed",
              [find_aid("item_wand_of_unlife", "CLASSIFIED_AS", "item_wand")],
              "DEC-2026-0143 Q3 & Constitution 1.12 Section 2.4: individual wand membership linking SD p. 49 wand rules.")
    add_entry("mi20_anim", "mi20", P_UNLIFE, [5], "Wand of Unlife contains animate dead", "represented",
              [find_aid("item_wand_of_unlife", "FEEDS_INTO", "spell_animate_dead")],
              "Existing L671 contained spell.")
    add_entry("mi20_crea", "mi20", P_UNLIFE, [5], "Wand of Unlife contains create undead", "represented",
              [find_aid("item_wand_of_unlife", "FEEDS_INTO", "spell_create_undead")],
              "Existing L672 contained spell.")
    add_entry("mi21", "mi21", P_UNLIFE, [7], A["mi21"]["claim"], "represented",
              [find_aid("item_wand_of_unlife", "MODIFIES", "abil_constitution")],
              "Existing L673 temporary Constitution drain on use; 1d4 die remains numeric prose.")
    add_entry("mi22", "mi22", P_UNLIFE, [7], "Completed rest gates recovery of temporary Constitution lost from casting with Wand of Unlife", "proposed",
              [find_aid("rule_resting", "GATES", "item_wand_of_unlife")],
              "DEC-2026-0143 Q1 + DEC-2026-0144 Option A1 (enables/derived): personal curse recovery separate from SD p. 49 device restoration L962.")
    add_entry("mi23_death", "mi23", P_UNLIFE, [7], "Reaching 0 Constitution kills the caster", "represented",
              [find_aid("item_wand_of_unlife", "TRIGGERS", "rule_death")],
              "Existing L675 death trigger (not reversible by rest).")
    add_entry("mi23_zomb", "mi23", P_UNLIFE, [7], "Dying from Constitution loss turns the caster into a zombie", "represented",
              [find_aid("item_wand_of_unlife", "TRIGGERS", "monster_zombie")],
              "Existing L674 zombie conversion trigger (not reversible by rest).")

    # Wand of Warding (mi24..mi28)
    add_entry("mi24", "mi24", P_WARD, [1], A["mi24"]["claim"], "represented",
              [find_aid("item_wand_of_warding", "CLASSIFIED_AS", "item_magic_item")],
              "Existing L676 magic item classification.")
    add_entry("mi25", "mi25", P_WARD, [3], A["mi25"]["claim"], "excluded", [],
              "Descriptive flavor text.", reason="nonmechanical")
    add_entry("mi26_wand", "mi26", P_WARD, [5], "Wand of Warding is classified as an individual wand (item_wand)", "proposed",
              [find_aid("item_wand_of_warding", "CLASSIFIED_AS", "item_wand")],
              "DEC-2026-0143 Q3 & Constitution 1.12 Section 2.4: individual wand membership linking SD p. 49 wand rules.")
    add_entry("mi26_disp", "mi26", P_WARD, [5], "Wand of Warding contains dispel magic", "represented",
              [find_aid("item_wand_of_warding", "FEEDS_INTO", "spell_dispel_magic")],
              "Existing L678 contained spell.")
    add_entry("mi26_prot", "mi26", P_WARD, [5], "Wand of Warding contains protection from energy", "represented",
              [find_aid("item_wand_of_warding", "FEEDS_INTO", "spell_protection_from_energy")],
              "Existing L679 contained spell.")
    add_entry("mi27", "mi27", P_WARD, [7], A["mi27"]["claim"], "represented",
              [find_aid("item_wand_of_warding", "CONSTRAINS", "rule_spellcasting_check")],
              "Existing L677 random known spell loss penalty on failed spellcasting check.")
    add_entry("mi28", "mi28", P_WARD, [7], "Completed rest gates regaining a known spell lost from a failed spellcasting check with Wand of Warding", "proposed",
              [find_aid("rule_resting", "GATES", "item_wand_of_warding")],
              "DEC-2026-0143 Q1 + DEC-2026-0144 Option A1 (enables/derived): personal curse recovery separate from SD p. 49 device restoration L962.")

    # War Horn of the Angels (mi29..mi33)
    add_entry("mi29", "mi29", P_HORN, [1], A["mi29"]["claim"], "represented",
              [find_aid("item_war_horn_of_the_angels", "CLASSIFIED_AS", "item_magic_item")],
              "Existing L680 magic item classification.")
    add_entry("mi30", "mi30", P_HORN, [3], A["mi30"]["claim"], "excluded", [],
              "Descriptive flavor text.", reason="nonmechanical")
    add_entry("mi31", "mi31", P_HORN, [5], A["mi31"]["claim"], "represented",
              [find_aid("alignment_lawful", "GATES", "item_war_horn_of_the_angels")],
              "Existing L115 lawful alignment gate.")
    add_entry("mi32_cast", "mi32", P_HORN, [5], "Blowing War Horn of the Angels casts rebuke unholy once per day", "represented",
              [find_aid("item_war_horn_of_the_angels", "FEEDS_INTO", "spell_rebuke_unholy")],
              "Existing L682 rebuke unholy casting; daily frequency remains numeric prose.")
    add_entry("mi32_bonus", "mi32", P_HORN, [5], "War Horn of the Angels grants +4 spellcasting bonus to rebuke unholy", "represented",
              [find_aid("item_war_horn_of_the_angels", "MODIFIES", "rule_spellcasting_check")],
              "Existing L683 spellcasting bonus; +4 remains numeric prose.")
    add_entry("mi33_disadv", "mi33", P_HORN, [7], "Disadvantage input on demon/devil Charisma check against rebuke unholy when hearing the horn", "proposed",
              [find_aid("rule_disadvantage", "FEEDS_INTO", "item_war_horn_of_the_angels")],
              "DEC-2026-0143 Q2: explicit rule_disadvantage dependency.")
    add_entry("mi33_cha", "mi33", P_HORN, [7], "Demon or devil hearing the horn suffers contested Charisma check disadvantage", "represented",
              [find_aid("item_war_horn_of_the_angels", "CONSTRAINS", "abil_charisma")],
              "Existing L681 contested Charisma check constraint.")

    # Warhammer of the Dwarf Lords (mi34..mi39)
    add_entry("mi34", "mi34", P_HAMMER, [1], A["mi34"]["claim"], "represented",
              [find_aid("item_warhammer_of_the_dwarf_lords", "CLASSIFIED_AS", "item_magic_item")],
              "Existing L684 magic item classification.")
    add_entry("mi35", "mi35", P_HAMMER, [3], A["mi35"]["claim"], "excluded", [],
              "Descriptive flavor text.", reason="nonmechanical")
    add_entry("mi36_cls", "mi36", P_HAMMER, [5], "Warhammer of the Dwarf Lords is classified as item_weapon", "represented",
              [find_aid("item_warhammer_of_the_dwarf_lords", "CLASSIFIED_AS", "item_weapon")],
              "Existing L685 weapon classification.")
    add_entry("mi36_atk", "mi36", P_HAMMER, [5], "Warhammer grants +1 attack bonus", "represented",
              [find_aid("item_warhammer_of_the_dwarf_lords", "MODIFIES", "cbt_attack_roll", "attack bonus")],
              "Existing L687 attack bonus.")
    add_entry("mi36_dmg", "mi36", P_HAMMER, [5], "Warhammer grants +1 damage bonus", "represented",
              [find_aid("item_warhammer_of_the_dwarf_lords", "MODIFIES", "cbt_damage_roll", "damage bonus")],
              "Existing L688 damage bonus.")
    add_entry("mi36_datk", "mi36", P_HAMMER, [5], "Dwarf wielder improves Warhammer attack bonus to +2", "represented",
              [find_aid("ancestry_dwarf", "MODIFIES", "cbt_attack_roll", "dwarf attack bonus")],
              "Existing L121 dwarf attack modifier.")
    add_entry("mi36_ddmg", "mi36", P_HAMMER, [5], "Dwarf wielder improves Warhammer damage bonus to +2", "represented",
              [find_aid("ancestry_dwarf", "MODIFIES", "cbt_damage_roll", "dwarf damage bonus")],
              "Existing L122 dwarf damage modifier.")
    add_entry("mi37", "mi37", P_HAMMER, [7], A["mi37"]["claim"], "represented",
              [find_aid("item_warhammer_of_the_dwarf_lords", "FEEDS_INTO", "rule_thrown")],
              "Existing L686 thrown property; near distance band remains in prose.")
    add_entry("mi38", "mi38", P_HAMMER, [7], "Throwing the Warhammer triggers its automatic return to the wielder's hand", "proposed",
              [find_aid("rule_thrown", "TRIGGERS", "item_warhammer_of_the_dwarf_lords", "return to hand")],
              "DEC-2026-0143 Q4 refinement: distinct returning effect triggered by throwing.")
    add_entry("mi39_path", "mi39", P_HAMMER, [9], "Double damage against giants reaches rule_damage via cbt_damage_roll -> L144", "represented",
              [find_aid("item_warhammer_of_the_dwarf_lords", "MODIFIES", "cbt_damage_roll", "damage multiplier"), l164_damage],
              "DEC-2026-0143 Q4: existing L689 -> L144 (SD p. 89 DAMAGE) two-step path; no duplicate rule_damage shortcut.",
              remove="item_warhammer_of_the_dwarf_lords", affected="rule_damage")

    require(covered_ids == set(A), ("Uncovered Analyst findings", set(A) - covered_ids))
    # Verify every removal test starts from a direct selected citation of its passage
    for rt in removal_tests:
        first_aid = rt["references"][0]
        require(links_by_aid[first_aid]["passage_id"] == rt["passage_id"], ("Removal test not directly cited", rt))
    return entries, removal_tests


def verify_semantics_and_unrestricted_retrieval(supp, edges, links_list, evidence_records, all_passages):
    """Verify all DEC-2026-0143/0144 semantic boundaries, 240 unrestricted queries (16 x 15), and 360 endpoint checks."""
    by_aid = {aid(e): e for e in edges}
    links_by_aid = {l["assertion_id"]: l for l in links_list}

    # 1. Exact 12 new additions present and linked via exact_page_section; zero duplicate rule_damage shortcuts
    new_refs = []
    for a in supp["canonical_migration"]["additions"]:
        ref = a["assertion_id"]
        require(ref in by_aid and ref in links_by_aid, ("Missing addition or link", ref))
        link = links_by_aid[ref]
        require(
            link["passage_id"] == a["target_passage_id"]
            and link["match_status"] == "exact_page_section"
            and not link.get("citation_defect")
            and not link.get("semantic_warning"),
            ("Bad link on new addition", ref, link),
        )
        new_refs.append(ref)

    for sword_or_hammer in ("item_thrice_blessed_sword", "item_warhammer_of_the_dwarf_lords"):
        require(
            not any(e["source_id"] == sword_or_hammer and e["target_id"] == "rule_damage" for e in edges),
            ("Forbidden direct rule_damage shortcut", sword_or_hammer),
        )
    # Prove L642 and L689 both connect through L144 cbt_damage_roll FEEDS_INTO rule_damage
    require(
        any(e["source_id"] == "item_thrice_blessed_sword" and e["edge_type"] == "MODIFIES" and e["target_id"] == "cbt_damage_roll" and e["aspect"] == "damage multiplier" for e in edges)
        and any(e["source_id"] == "item_warhammer_of_the_dwarf_lords" and e["edge_type"] == "MODIFIES" and e["target_id"] == "cbt_damage_roll" and e["aspect"] == "damage multiplier" for e in edges)
        and any(e["source_id"] == "cbt_damage_roll" and e["edge_type"] == "FEEDS_INTO" and e["target_id"] == "rule_damage" for e in edges),
        "Damage two-step paths L642/L689 -> L144 missing",
    )

    # Staff of Ord retains functional FEEDS_INTO item_wand, NOT CLASSIFIED_AS item_wand
    require(
        any(e["source_id"] == "item_staff_of_ord" and e["edge_type"] == "FEEDS_INTO" and e["target_id"] == "item_wand" for e in edges)
        and not any(e["source_id"] == "item_staff_of_ord" and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_wand" for e in edges),
        "Staff of Ord functional wand precedent drifted",
    )
    # Exact 2 individual wands classified as item_wand
    wand_cls = [e["source_id"] for e in edges if e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_wand"]
    require(sorted(wand_cls) == ["item_wand_of_unlife", "item_wand_of_warding"], ("Unexpected item_wand classifications", wand_cls))
    require(not any("item_house_ale" in (e["source_id"], e["target_id"]) for e in edges), "item_house_ale activated")

    # 2. All 16 affected endpoints x 15 book combinations = 240 unrestricted queries + 360 endpoint checks
    affected_16 = sorted(supp["canonical_migration"]["expected_registry_degree_changes"])
    require(len(affected_16) == 16, len(affected_16))
    book_codes = ("SD", "CS1", "CS2", "CS3")
    combos = [combo for r in range(1, 5) for combo in itertools.combinations(book_codes, r)]
    require(len(combos) == 15, len(combos))

    scoped_cache = {}
    queries = 0
    for nid in affected_16:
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

    require(queries == 240 and endpoint_checks == 360, (queries, endpoint_checks))
    return dict(
        new_additions_verified=12,
        affected_endpoints_verified=16,
        book_combinations_verified=15,
        unrestricted_scoped_queries_passed=queries,
        endpoint_checks_verified=endpoint_checks,
        damage_two_step_paths_verified=2,
        individual_wands_classified=2,
        staff_of_ord_functional_preserved=True,
        house_ale_degree_zero_preserved=True,
    )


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
        counts["Assertion"] == 2071
        and counts["CITATION"] == 2071
        and counts["Entity"] == 780
        and counts["Passage"] == 1162
        and counts["EVIDENCE"] == 269
        and citation_defects == 0
        and semantic_warnings == 0,
        (counts, citation_defects, semantic_warnings),
    )
    return dict(sorted(counts.items()), citation_defects=citation_defects, semantic_warnings=semantic_warnings)


def stage(graph, registry, release, ops, supp, flat_inv, norm_inv):
    """Project all 13 release files in an isolated temporary directory and verify every invariant."""
    prior_links = {}
    for code in retrieval.BOOKS:
        p = ROOT / BOOKS / code.lower() / "jsonl/edge_passage_links.jsonl"
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                prior_links[rec["assertion_id"]] = rec

    with TemporaryDirectory(prefix="sd0143-stage-") as td, patch.object(link_edges, "REPO_ROOT", Path(td)):
        temp = Path(td)
        shutil.copytree(ROOT / SD, temp / SD)
        for book in ("sd", "cs1", "cs2", "cs3"):
            shutil.copytree(ROOT / BOOKS / book, temp / BOOKS / book, symlinks=True)
        paths = CanonicalPaths(temp, "shadowdark")
        registry.save(paths.registry)
        graph.save(paths)
        check_serialization(paths.edges, ops)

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

        require(stats["SD"]["total_edges"] == 1481 and len(links_list) == 2071, (stats["SD"], len(links_list)))
        # All 2,059 prior links preserved identically
        for old_aid, old_rec in prior_links.items():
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
        findings, removal_tests = build_coverage_entries(graph.edges, links_by_aid, flat_inv, norm_inv)

        audit, ok = ma.scan(temp, "shadowdark", set(SCOPED_PIDS))
        audit["node_screen"] = dict(sorted(audit["node_screen"].items()))
        require(ok and not audit["citation_failures"] and audit["assertions"] == 2071, "Staged mechanical_audit failed")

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
    doc, supp, pins, release, flat_inv, norm_inv, snapshot = inputs()
    sources, _, lookup, _, _ = validate_exports(pins)
    validate_book_sources(sources, pins)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    baseline = graph.edges
    ops = plan(doc, supp, baseline, registry, lookup)
    fields = csv_fields(ops)
    require(fields["edge_csv_checksum"] == R01_CSV_SHA, ("r02 CSV drifted from r01", fields["edge_csv_checksum"]))
    require(fields["operation_index_checksum"] == R01_OI_SHA, ("r02 operation index drifted from r01", fields["operation_index_checksum"]))
    graph.edges = replay(baseline, ops, ops["index"], ops["rows"])
    degrees = rebuild(graph, registry, supp)
    (
        hashes, stats, audit, publication, ev_count,
        sem_summary, importer_summary, findings, removal_tests,
    ) = stage(graph, registry, release, ops, supp, flat_inv, norm_inv)
    require(hashes[EDGE] == EXPECTED_EDGES_SHA, ("Projected edges hash mismatch", hashes[EDGE]))
    require(audit["source_snapshot"] == flat_inv["source_snapshot"], "Projected source drift")
    verify_inputs(ROOT, pins)
    norm_bytes = json_bytes(norm_inv)
    require(digest(norm_bytes) == NORM_INV_PIN, "Normalized Analyst inventory checksum drift")
    return dict(
        gup_id=GID,
        lineage_id=LINEAGE,
        revision=2,
        supersedes=GID_R01,
        authority=[KEY, KEY_SUPP],
        review_input=dict(id=REV_ID, path=str(REV_PATH), checksum=REV_PIN),
        decision_inputs=[
            dict(id=KEY, path=str(DEC), checksum=PIN),
            dict(id=KEY_SUPP, path=str(DEC_SUPP), checksum=PIN_SUPP),
        ],
        inputs=pins,
        baseline=str(BASE),
        baseline_files=release,
        baseline_audit=snapshot,
        book_sources=sources,
        operations=ops,
        edge_csv_checksum=fields["edge_csv_checksum"],
        affected_endpoints=degrees,
        projected_assertions=2071,
        preserved_assertions=2059,
        updates_count=0,
        ordinary_additions_count=12,
        pending_additions_count=0,
        removals_count=0,
        projected_nodes=780,
        projected_registry_rows=1071,
        projected_evidence_records=ev_count,
        projected_files=hashes,
        projected_publication=publication,
        links=stats,
        semantics_and_unrestricted_retrieval=sem_summary,
        staged_importer_counts=importer_summary,
        candidate_review=audit,
        analyst_evidence=doc["mechanical_coverage"],
        normalized_analyst_inventory=dict(path=str(NORM_INV), checksum=NORM_INV_PIN),
        normalized_analyst_inventory_doc=norm_inv,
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
    proj_clean = {k: v for k, v in projection.items() if k != "normalized_analyst_inventory_doc"}
    evidence = json_bytes(proj_clean)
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
        canonical_rows_read=2059,
        registry_source=REG,
        registry_checksum=pins[REG],
        registry_rows_read=1071,
        book_sources=projection["book_sources"],
        identity_redirects_source=str(IDENTITY_REDIRECTS),
        identity_redirects_checksum=IDENTITY_REDIRECTS_PIN,
        normalized_analyst_inventory=projection["normalized_analyst_inventory"],
    )
    fields = csv_fields(ops)
    report = json_bytes(dict(
        **env,
        gup_id=GID,
        authority=[KEY, KEY_SUPP],
        test_result=tests,
        findings=[],
        inputs=pins,
        input_provenance=prov,
        projection_evidence=proj_ref,
        normalized_analyst_inventory=projection["normalized_analyst_inventory"],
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
        authority=[KEY, KEY_SUPP],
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
            reason=(
                "Review GUP-MIG-DEC-2026-0143-r02 under joint authority [DEC-2026-0143, DEC-2026-0144] and "
                "Constitution 1.12, superseding immutable GUP-MIG-DEC-2026-0143-r01 and consuming "
                "REV-GUP-MIG-DEC-2026-0143-r01-r01 (BOOK_SOURCE_PROVENANCE resolved: exact four book export "
                "descriptors bound in GUP provenance.book_sources, validation input_provenance.book_sources, "
                "and projection book_sources). Preserves all 12 approved ordinary additions, exact CSV bytes, "
                "operation_index_checksum, projected release hashes, preserved flat + lossless normalized "
                "Analyst inventory, 240 unrestricted queries, 360 endpoint checks, both damage paths through "
                "L144, verify_bundle, and isolated standard Integrator apply."
            ),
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
    """Run real adnd1e_integrator verify_bundle + isolated standard integrate() on the 12 ordinary additions."""
    ops = projection["operations"]
    oi = ops["index"]
    oi_sha = digest(json.dumps(oi, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    used_csv = csv_bytes if override_csv_bytes is None else override_csv_bytes

    with TemporaryDirectory(prefix="sd0143-e2e-") as td:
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

        row_decisions = [
            dict(
                csv_row=a["csv_row"], ref=a["ref"], disposition="approved",
                source_ref=a["target_passage_id"], source_line=a["source_line"],
                page=a["row"]["page"], section=a["row"]["section"], basis="temporary e2e addition decision",
            )
            for a in ops["additions"]
        ]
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
            authority=[KEY, KEY_SUPP],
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
            id=bid, status="approved", lineage_id=LINEAGE, authority=[KEY, KEY_SUPP],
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
        batch = run_integrate(temp, "shadowdark", [bundle], integration_id="INT-TEST-0143", dry_run=False)
        p = CanonicalPaths(temp, "shadowdark")
        actual_hashes = {
            EDGE: digest(p.edges.read_bytes()),
            NODES: digest(p.nodes.read_bytes()),
            GRAPH_JSON: digest(p.graph_json.read_bytes()),
            REG: digest(p.registry.read_bytes()),
        }
        return verification, batch, actual_hashes


def verify_bundle_outputs(files, projection, tests):
    require(len(files) == 4, "Expected 4 create-only r02 bundle components")
    data = {f.path.relative_to(ROOT): f.content for f in files}
    require(set(data) == {PROJ, CSV, REPORT, GUP}, "Component paths mismatch")
    verify_inputs(ROOT, R01_PINS)
    proj_doc = json.loads(data[PROJ])
    rep_doc = json.loads(data[REPORT])
    gup = yaml.safe_load(data[GUP])
    require(
        gup["id"] == GID
        and gup["lineage_id"] == LINEAGE
        and gup["constitution_version"] == "1.12"
        and gup["revision"] == 2
        and gup["supersedes"] == GID_R01
        and gup["authority"] == [KEY, KEY_SUPP]
        and gup["provenance"]["review_id"] == REV_ID
        and gup["provenance"]["review_path"] == str(REV_PATH)
        and gup["provenance"]["review_checksum"] == REV_PIN
        and gup["operation_index_checksum"] == R01_OI_SHA
        and "operation_model" not in gup
        and not gup["operation_index"]["updates"]
        and len(gup["operation_index"]["additions"]) == 12
        and not gup["operation_index"]["pending_additions"]
        and not gup["node_changes"]["additions_proposed"]
        and not gup["node_changes"]["activate_registered"],
        "GUP r02 shape drift",
    )
    for label, bs in (
        ("projection.book_sources", proj_doc.get("book_sources")),
        ("validation.input_provenance.book_sources", rep_doc.get("input_provenance", {}).get("book_sources")),
        ("gup.provenance.book_sources", gup.get("provenance", {}).get("book_sources")),
    ):
        validate_book_sources(bs, projection["inputs"])
        require(bs == EXPECTED_BOOK_SOURCES, (label, bs))
    require(digest(data[CSV]) == R01_CSV_SHA == projection["edge_csv_checksum"], "CSV checksum mismatch")
    verdict, batch, actual_hashes = verify_integrator_e2e(data[GUP], data[CSV], data[REPORT], projection)
    require(
        all(c.passed for c in verdict.checks) and not verdict.blocking_failures,
        [(c.name, c.detail) for c in verdict.checks if not c.passed],
    )
    require(
        batch is not None
        and len(batch.added) == 12
        and not batch.updated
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
