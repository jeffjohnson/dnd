"""Bounded DEC-2026-0139 joint companion release (DEL + CSV). Run as a module, defaulting to isolated verification."""
import argparse
from datetime import date, datetime, timezone
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile

from artifact_io import (
    Output, artifact_schemas, json_bytes, load_mapping, publish,
    validate_content, validate_outputs, verify_inputs,
)
from adnd1e_builder import shadowdark_0139 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .canonical import CanonicalGraph, CanonicalPaths, Registry, read_csv_rows
from .checksums import checksum_file, checksum_bytes
from .integrate import IntegrationError, integrate as run_integrate, verify_bundle
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

ROOT = plan.ROOT
BASE = "74fcfdc8c4f8e9a090d4691de3e9ce276dc1ffbb"
BUILDER_HEAD = "21fe073ef90f08b2814ecd6221d8897b43b7b975"
HEAD = "81b5ed84da58a397b7a24be3b6fec515ce12c486"
BRANCH = "rotation/shadowdark-tavern-drinks-audit"
IDS = [f"APPROVED-{gid}-r01" for gid in plan.IDS]
PINS = dict(zip(IDS, [
    "sha256:7867a12c2a11568ed6cb77a191862fbeb7daab75b9f494aa6a7683454cf78d64",
    "sha256:d80a47ac0c469d2d57d4e7c14b58cdc4982ebdf2ac1a16041e179cdfa0a56e08",
]))
REV_IDS = [f"REV-{gid}-r01" for gid in plan.IDS]
REV_PINS = dict(zip(REV_IDS, [
    "sha256:130dceaf5daace456573d8422746217a59c484dd59c26000d813b8f67301250e",
    "sha256:439bc40b9bd874669c660621bd6682956b92787cdeea589887df5b7fe670a313",
]))
ART = plan.ART
AUDIT = ART / "evidence/REV-DEC-2026-0139-r01/r01"
SCOPE = AUDIT / "scope.txt"
SELF = Path(__file__).relative_to(ROOT)
INTEGRATE_MOD = Path("tooling/integrator/src/adnd1e_integrator/integrate.py")
GUARD_TEST = Path("tooling/reviewer/tests/test_november6_audit_regressions.py")

# Exact 14 SD p. 137 tavern-drinks table direct dependencies (9 preserved effects + 1 selection + 4 new)
FOURTEEN_DEPS = [
    ("item_aged_royal_wine", "MODIFIES", "abil_wisdom", "stat bonus"),
    ("item_barnacle_grog", "TRIGGERS", "rule_check", "drink resolution"),
    ("item_dwarvish_gold_ale", "MODIFIES", "rule_hit_points", "drink recovery"),
    ("item_elvish_brandy", "MODIFIES", "abil_intelligence", "stat bonus"),
    ("item_halfling_summer_wine", "MODIFIES", "abil_charisma", "stat bonus"),
    ("item_stale_ale", "MODIFIES", "abil_wisdom", "stat penalty"),
    ("item_van_dinkle_whiskey", "MODIFIES", "exp_xp", "drink award"),
    ("item_vinegary_wine", "MODIFIES", "abil_charisma", "stat penalty"),
    ("item_watered_down_swill", "MODIFIES", "abil_constitution", "stat penalty"),
    ("rule_taverns", "RESOLVED_BY", "tbl_tavern_drinks", "drink selection"),
    ("abil_constitution", "FEEDS_INTO", "item_barnacle_grog", "resist blindness check"),
    ("item_barnacle_grog", "MODIFIES", "rule_check", "lost sense"),
    ("item_clear_spirits", "MODIFIES", "tbl_tavern_drinks", "negative drink effect"),
    ("item_autumn_mead", "MODIFIES", "tbl_tavern_drinks", "next drink effect"),
]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def guard():
    status_lines = {l.strip() for l in git("status", "--porcelain").splitlines() if l.strip()}
    allowed = {f"?? {SELF}", f"M {INTEGRATE_MOD}", f"M {GUARD_TEST}"}
    require(
        git("branch", "--show-current") == BRANCH
        and git("rev-parse", "HEAD") == HEAD
        and git("rev-parse", "HEAD^") == BUILDER_HEAD
        and git("rev-parse", "main") == git("merge-base", "main", "HEAD") == BASE
        and status_lines.issubset(allowed)
        and f"?? {SELF}" in status_lines,
        ("Branch or working tree drift", sorted(status_lines)),
    )
    require(max((ROOT / SD / "manifests").glob("INT-*.json")) == ROOT / plan.BASE, "Unexpected release")


def admit():
    guard()
    q = ready_queue(ROOT, "shadowdark", list(BOOKS))
    bundles = sorted(q["ready"], key=lambda b: b.bundle_id)
    require(
        not q["queue_integrity"]
        and [b.bundle_id for b in bundles] == IDS
        and "0139" not in str(q["diagnostics"]),
        ("Expected exact active DEC-2026-0139 pair", [b.bundle_id for b in bundles], q["queue_integrity"]),
    )

    # Guard standalone generic dispatch on CSV alone, DEL alone, and generic pair dispatch before any write
    for bad_batch in ([bundles[0]], [bundles[1]], list(bundles)):
        try:
            run_integrate(ROOT, "shadowdark", bad_batch, dry_run=True)
        except IntegrationError as exc:
            require("DEC-2026-0139 requires the bounded joint runner" in str(exc), str(exc))
        else:
            raise ValueError(f"Generic integrate() failed to reject {[b.bundle_id for b in bad_batch]}")

    projection = plan.project()
    report = json.loads((ROOT / plan.REPORTS[0]).read_bytes())
    files = plan.outputs(projection, report["test_result"])
    require(
        not validate_outputs(ROOT, files) and all(f.path.read_bytes() == f.content for f in files),
        "Builder companion reproduction drift",
    )

    plan.verify_constitution_1_11(ROOT)
    plan.verify_historical_releases(ROOT)

    seal = json.loads((ROOT / AUDIT / "seal.json").read_bytes())
    analyst_inv = json.loads((ROOT / AUDIT / "analyst.json").read_bytes())
    require(
        seal["actor"] == "blind_fresh_139"
        and seal["actor"] != analyst_inv["actor"]
        and seal["inventory_sha256"] == checksum_file(ROOT / AUDIT / "reviewer.json")[7:],
        "Fresh blind seal independence drift",
    )

    for i, b in enumerate(bundles):
        require(checksum_file(b.manifest_path) == PINS[b.bundle_id], ("Approval drift", b.bundle_id))
        require(checksum_file(b.review_path) == REV_PINS[REV_IDS[i]], ("Review drift", REV_IDS[i]))
        v = verify_bundle(b, ROOT)
        expected_checks = 18 if i == 0 else 26
        require(
            not v.blocking_failures
            and all(c.passed for c in v.checks)
            and len(v.checks) == expected_checks,
            (b.bundle_id, len(v.checks), expected_checks, [(c.name, c.detail) for c in v.checks if not c.passed]),
        )
        a, r = b.manifest, load_mapping(b.review_path)
        for file, kind in (
            (b.manifest_path, "approved-bundle"),
            (b.review_path, "review"),
            (ROOT / plan.DEC, "architect-decision"),
        ):
            errors = validate_content(file.read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
            require(not errors, (file, errors))

        audit = r["mechanical_coverage_reconciliation"]
        iv = r["independent_validation"]
        verify_inputs(ROOT, {
            x["path"]: x["checksum"]
            for x in [*a["components"], *a["authority_decisions"], *r["decision_inputs"], *iv["inputs"], *audit["evidence"]]
        })
        require(
            a["companion_bundle_id"] == IDS[1 - i]
            and a["companion_review_id"] == REV_IDS[1 - i]
            and a["standalone_release"] is False
            and r["companion_bundle_id"] == IDS[1 - i]
            and r["companion_review_id"] == REV_IDS[1 - i]
            and r["standalone_release"] is False
            and a["authority"] == [plan.KEY]
            and r["authority"] == [plan.KEY]
            and a["constitution_version"] == "1.11"
            and r["constitution_version"] == "1.11"
            and a["joint_projection"] == r["joint_projection"]
            and a["joint_projection"]["path"] == str(plan.JOINT)
            and a["joint_projection"]["checksum"] == checksum_file(ROOT / plan.JOINT)
            and r["overall_disposition"] == "approved"
            and r["approval_ready"] is True
            and iv["branch"] == BRANCH
            and iv["predecessor"] == BUILDER_HEAD
            and iv["main"] == BASE
            and iv["blind_seal"] == seal
            and audit["analyst_findings"] == 38
            and audit["blind_findings"] == 76
            and audit["removal_tests"] == 14
            and audit["lines"] == 15,
            ("Joint companion metadata drift", b.bundle_id),
        )
        if i == 0:
            # CSV companion checks: 4 approved additions + 2 registered activations verified
            require(
                b.edges_path.read_bytes() == (ROOT / plan.CSV).read_bytes()
                and a["operation_index"] == projection["operations"]["index"]
                and a["node_operations"]["count"] == 0
                and a["registered_activations_verified"] == r["registered_activations_verified"]
                and [x["id"] for x in r["registered_activations_verified"]] == list(plan.ACTIVATED_IDS)
                and len(r["row_decisions"]) == 4
                and all(d["disposition"] == "approved" for d in r["row_decisions"]),
                "CSV companion review/activation drift",
            )
            for act, exp in zip(r["registered_activations_verified"], projection["registered_activations"]):
                require(
                    act["id"] == exp["id"]
                    and act["label"] == exp["label"]
                    and act["kind"] == exp["kind"]
                    and act["subtype"] == ""
                    and act["baseline_registry_degree"] == 0
                    and act["edges_depending_on_it"] == exp["edges_depending_on_it"],
                    ("Registered activation verification drift", act, exp),
                )
        else:
            # DEL companion checks: 9 approved removals with before_verified: true
            require(
                a["artifact_kind"] == "decision_migration"
                and a["operation_model"] == "decision_migration_v1"
                and len(r["row_decisions"]) == 9
                and all(d["disposition"] == "approved" and d["before_verified"] is True for d in r["row_decisions"]),
                "DEL companion review drift",
            )

    require(
        bundles[0].review["mechanical_coverage_reconciliation"]
        == bundles[1].review["mechanical_coverage_reconciliation"],
        "Companion coverage reconciliation mismatch",
    )
    return bundles, bundles[0].review["mechanical_coverage_reconciliation"], projection


def hashes(report):
    return report["projected_files"]


def rebuild():
    """Apply DEL (9 removals in descending line order) + CSV (4 additions + 2 activations) atomically in isolated rehearsal."""
    require(ROOT.parent.name.startswith("sd139-"), "Expected isolated rehearsal checkout")
    report = json.loads((ROOT / plan.JOINT).read_bytes())
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    _, old_ev = retrieval.verified_snapshot()
    csv_app, del_app = [load_mapping(ROOT / ART / f"approved/{bid}.yaml") for bid in IDS]
    rows = read_csv_rows(ROOT / csv_app["components"][0]["path"])
    deletions = load_mapping(ROOT / del_app["components"][0]["path"])
    doc = load_mapping(ROOT / plan.DEC)
    _, _, lookup, _, _ = plan.validate_exports(report["inputs"])
    expected = plan.plan(doc, graph.edges, registry, lookup)
    require(
        expected["removals"] == report["operations"]["removals"]
        and [dict(a, projected_link_status="exact_page_section") for a in expected["additions"]] == report["operations"]["additions"]
        and expected["index"] == report["operations"]["index"],
        "Operation drift against original baseline",
    )
    # Apply 9 removals in descending original line order, then append 4 CSV additions in listed order
    graph.edges = plan.replay(graph.edges, expected, csv_app["operation_index"], rows, deletions)
    affected = plan.rebuild(graph, registry, doc)
    require(affected == report["affected_endpoints"], "Endpoint degree delta drift")
    require(len(graph.edges) == 2031 and len(graph.nodes) == 767 and len(registry.rows) == 1060,
            (len(graph.edges), len(graph.nodes), len(registry.rows)))
    registry.save(paths.registry)
    graph.save(paths)
    for book in BOOKS:
        folder = ROOT / "books/shadowdark" / book
        dest = folder / "jsonl"
        link_book_edges(
            book, paths.edges, dest / "passages.jsonl", dest / "edge_passage_links.jsonl",
            dest / "edge_link_report.json", source_dir=folder / "packets/incoming",
        )
    ev_edges, shared = retrieval._snapshot(
        include_shared_duration=True,
        require_post_split=True,
        include_supplement_spell_lists=True,
    )
    require(
        ev_edges == graph.edges
        and len(shared) == 269
        and [dict(x, snapshot_sha256=report["projected_publication"]) for x in old_ev] == shared,
        "Prior 269 evidence records changed beyond snapshot rebinding",
    )
    retrieval.EVIDENCE.write_bytes(retrieval._serialize(shared).encode())
    verify_inputs(ROOT, hashes(report))


def verify_420_scoped_checks(root):
    """Independently verify all 14 direct SD p. 137 table paths x 2 endpoints x 15 book scopes = 420 checks."""
    edges = read_csv_rows(root / plan.EDGE)
    nodes = read_csv_rows(root / plan.NODES)
    reg = read_csv_rows(root / plan.REG)
    node_ids = {n["id"]: n for n in nodes}
    reg_ids = {r["id"]: r for r in reg}

    require(len(edges) == 2031 and len(nodes) == 767 and len(reg) == 1060, (len(edges), len(nodes), len(reg)))
    require(int(node_ids["item_gear"]["degree"]) == 13 and int(reg_ids["item_gear"]["degree"]) == 13, "item_gear degree")
    require(int(node_ids["item_clear_spirits"]["degree"]) == 1 and int(node_ids["item_autumn_mead"]["degree"]) == 1, "activations")
    require("item_house_ale" not in node_ids and int(reg_ids["item_house_ale"]["degree"]) == 0, "item_house_ale degree-0")

    # Confirm all 9 unsupported item_gear rows absent; 5 SD p. 34 core gear classifications & L1685 encounter link preserved
    removed_drinks = {
        "item_aged_royal_wine", "item_barnacle_grog", "item_dwarvish_gold_ale",
        "item_elvish_brandy", "item_halfling_summer_wine", "item_stale_ale",
        "item_van_dinkle_whiskey", "item_vinegary_wine", "item_watered_down_swill",
    }
    require(
        not any(e["source_id"] in removed_drinks and e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_gear" for e in edges),
        "Unsupported tavern drink item_gear row still present",
    )
    require(
        sum(
            1 for e in edges
            if e["edge_type"] == "CLASSIFIED_AS" and e["target_id"] == "item_gear"
            and e["book"] == "SD" and e["page"] == "34"
        ) == 5,
        "SD p. 34 core gear classification count drift",
    )
    require(
        any(
            e["source_id"] == "tbl_tavern_encounters"
            and e["edge_type"] == "CROSS_REFERENCES"
            and e["target_id"] == "item_van_dinkle_whiskey"
            for e in edges
        ),
        "Preserved tavern encounter link missing",
    )
    require(
        not any(e["source_id"] == "item_house_ale" or e["target_id"] == "item_house_ale" for e in edges),
        "Unauthorized item_house_ale edge present",
    )

    # All 15 non-empty subsets of (SD, CS1, CS2, CS3) x 14 paths x 2 endpoints = 420 checks
    book_codes = ("SD", "CS1", "CS2", "CS3")
    checks = 0
    for r in range(1, 5):
        for scope in itertools.combinations(book_codes, r):
            scope_set = set(scope)
            sd_on = "SD" in scope_set
            visible = [e for e in edges if e["book"] in scope_set]
            for src, etype, tgt, aspect in FOURTEEN_DEPS:
                for endpoint in (src, tgt):
                    matches = [
                        e for e in visible
                        if e["source_id"] == src and e["edge_type"] == etype
                        and e["target_id"] == tgt and e["aspect"] == aspect
                        and (e["source_id"] == endpoint or e["target_id"] == endpoint)
                    ]
                    if sd_on:
                        require(len(matches) == 1, (scope, src, etype, tgt, aspect, endpoint, len(matches)))
                    else:
                        require(len(matches) == 0, (scope, src, etype, tgt, aspect, endpoint, len(matches)))
                    checks += 1
    require(checks == 420, checks)


def verify_state(root, iid, report):
    verify_inputs(root, hashes(report))
    verify_420_scoped_checks(root)

    # Mechanical coverage check: 114 reconciled findings, 14 removal tests, 15 nonblank lines, 0 citation failures
    audit_out = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/mechanical_audit.py", "shadowdark",
         "--scope", str(SCOPE), "--check", str(AUDIT), "--summary"],
        cwd=root,
    )
    audit_summary = json.loads(audit_out)
    require(
        audit_summary == json.loads((root / AUDIT / "check.json").read_bytes())
        and audit_summary["status"] == "structural_checks_passed"
        and audit_summary["assertions"] == 2031
        and audit_summary["nonblank_lines"] == 15
        and audit_summary["review"]["reconciled_findings"] == 114
        and audit_summary["review"]["removal_tests"] == 14
        and not audit_summary["citation_failures"]
        and audit_summary["zero_hit_passages"] == 0,
        audit_summary,
    )

    # Integrator CLI invariant & schema validation
    stage_env = dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(
            str(root / p) for p in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
        ),
    )
    val = json.loads(subprocess.check_output(
        [sys.executable, "-B", "-m", "adnd1e_integrator.cli", "--ruleset-id", "shadowdark", "validate"],
        cwd=root, env=stage_env,
    ))
    require(not val["findings"] and val["edges"] == 2031 and val["nodes"] == 767, val)

    # Retrieval evidence snapshot check (269 records)
    ret = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/shadowdark/retrieval.py", "check"],
        cwd=root, env=stage_env, text=True,
    )
    require("269 evidence records" in ret, ret)

    # Importer preflight on staged/live release
    preflight = json.loads(subprocess.check_output(
        [str(ROOT / "local-rag/.venv/bin/python"), "-B", "local-rag/build_database.py", "preflight"],
        cwd=root,
    ))
    require(
        preflight["integration"] == iid
        and preflight["counts"]["Assertion"] == 2031
        and preflight["counts"]["Entity"] == 767
        and preflight["counts"]["EVIDENCE"] == 269
        and preflight["citation_defects"] == 0
        and preflight["semantic_warnings"] == 0,
        preflight,
    )

    # November 6 + DEC-2026-0139 regression & partial-state guard suite
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest", "tooling.reviewer.tests.test_november6_audit_regressions"],
        cwd=root, env=stage_env, check=True,
    )


def records(batch, iid, stamp, snapshot):
    pair, audit, report = batch
    prior = json.loads((ROOT / plan.BASE).read_bytes())
    manifest = SD / f"manifests/{iid}.json"
    validation = SD / f"reports/{iid}.validation.json"
    diff = SD / f"reports/{iid}.diff.md"
    scope = dict(
        schema_version="1.0",
        status="integrated",
        ruleset_id="shadowdark",
        constitution_version="1.11",
        revision=1,
        supersedes=None,
        integration_id=iid,
        handoff=dict(
            next_role="none",
            readiness="terminal",
            reason="Joint DEC-2026-0139 Tavern Drinks Table migration integrated atomically",
            blocking_ids=[],
        ),
    )
    bundles, terminals = [], {}
    for i, b in enumerate(pair):
        operations = (
            dict(additions=4, pending_additions=0, updates=0, registered_activations=2)
            if i == 0
            else dict(removals=9)
        )
        item = dict(
            book_id="sd",
            bundle_id=b.bundle_id,
            packet_id="cross-packet",
            review_id=b.review["id"],
            review_checksum=checksum_file(b.review_path),
            gup_id=plan.IDS[i],
            gur_id=None,
            rows_applied=4 if i == 0 else 9,
            operations=operations,
            components=b.component_records(ROOT)[:1] + b.manifest["components"],
        )
        bundles.append(item)
        path = ART / f"integrated/{iid}-{b.bundle_id}.json"
        terminals[path] = json_bytes(dict(**scope, **item, id=path.stem, integration_manifest=str(manifest)))

    counts = dict(
        before=prior["counts"]["after"],
        after=dict(edges=2031, nodes=767, registry=1060),
        edges_added=4,
        edges_updated=0,
        edges_removed=9,
        nodes_added=2,
        registered_activations=2,
        registry_added=0,
    )
    checks = [
        "signed sources, DEC-2026-0139, INT-20261225-002 and both approved companion pins",
        "standalone generic integrate() dispatch rejected for CSV, DEL, and unguarded pair",
        "verify_bundle passed 18 (CSV) + 26 (DEL) checks and Builder 6-file byte reproduction",
        "114 reconciled findings (38 Analyst + 76 blind_fresh_139), 15 nonblank lines, 14 removal tests, 420 aspect-scoped endpoint checks",
        "2031 assertions (2027 preserved byte-for-byte), 767 canonical nodes (+2 degree-0 activations), 1060 registry rows (item_gear 22->13, item_house_ale degree 0)",
        "4 book link sets (2031 links, 4 new exact_page_section, 0 entity fallback, 0 defects, 2 SD p.14 shared links preserved), 269 rebound evidence records, importer preflight, and regression partial-state guards",
    ]
    release = dict(
        authority=[plan.KEY],
        approval_checksums=PINS,
        review_checksums=REV_PINS,
        decision_inputs=[report["decision_input"]],
        joint_projection=pair[0].manifest["joint_projection"],
        registered_activations=report["registered_activations"],
        validator_release=prior["release"]["validator_release"],
        graph_version=prior["release"]["graph_version"],
        data=hashes(report),
        checks=checks,
        snapshot_before=prior["release"]["snapshot_after"],
        snapshot_after=report["projected_publication"],
        mechanical_coverage_check=audit,
        coverage=report["mechanical_coverage"],
        affected_endpoints=report["affected_endpoints"],
        known_limitations=[
            "Unfiltered abil_constitution retrieval encounters preserved SD p.14 shared hit-point citation at line 20 (e08df1b8); preserved for queued SD p.14 multi_passage_shared follow-up."
        ],
    )
    files = {
        ("registries/nodes.csv" if p == DATA[3] else p.name): dict(
            before=snapshot["files"][str(p)],
            after=release["data"][str(p)],
        )
        for p in DATA[:4]
    }
    main = dict(
        **scope,
        id=iid,
        integrated_at_utc=stamp,
        tool=dict(
            name="adnd1e-integrator.release_0139",
            version="1.0.0",
            checksum=checksum_file(ROOT / SELF),
        ),
        schema_versions=prior["schema_versions"],
        approved_bundles=bundles,
        release=release,
        architect_decisions=[plan.KEY],
        counts=counts,
        canonical_files=files,
        registry_changes=dict(
            added=0,
            registered_activations=report["registered_activations"],
            degrees=report["affected_endpoints"],
        ),
        derived_rebuild=dict(
            nodes_changed=len(report["affected_endpoints"]),
            graph_json_rebuilt=True,
        ),
        edges_added=report["operations"]["additions"],
        edges_updated=[],
        edges_removed=report["operations"]["removals"],
        rollback_snapshot=snapshot,
        branch=BRANCH,
        base_commit=BASE,
        predecessor_commit=HEAD,
        commit_hash=None,
        validation=dict(
            baseline_findings=0,
            post_batch_findings=0,
            introduced_by_this_batch=0,
            report=str(validation),
        ),
    )
    result = dict(
        integration_id=iid,
        checks=checks,
        counts=counts,
        inputs=report["inputs"],
        outputs=hashes(report),
        findings=[],
        rehearsals=2,
        rollback="injected failure after joint rebuild and record publication restored all inputs byte-for-byte",
        mechanical_audit=json.loads((ROOT / AUDIT / "check.json").read_bytes()),
        scoped_endpoint_checks=420,
    )
    summary = f"""# {iid} — DEC-2026-0139 (Tavern Drinks Table Joint Companion Release)

Applied both mandatory companion bundles atomically under sole authority `DEC-2026-0139`
(`Options 1A + 2A`, `standalone_release: false`):

- **DEL (`APPROVED-GUP-MIG-DEC-2026-0139-DEL-r01-r01`):** Removed 9 unsupported SD p. 137
  `CLASSIFIED_AS item_gear` classifications (`L291`, `L319`, `L373`, `L377`, `L397`, `L632`,
  `L673`, `L675`, `L699`) in descending original line order with full before-image verification.
- **CSV (`APPROVED-GUP-MIG-DEC-2026-0139-CSV-r01-r01`):** Appended 4 operative drink
  dependencies on `shadowdark:SD:the-game-master:taverns:tavern-drinks-table` (Barnacle grog
  Constitution resistance + lost sense on failure; Clear spirits negating another negative drink
  effect; Autumn mead doubling next drink effect) and activated 2 already-registered degree-0
  identities (`item_clear_spirits`, `item_autumn_mead`; `0` new registrations; `item_house_ale`
  remains degree `0`).

The canonical graph preserves all 2,027 surviving assertions byte-for-byte in relative order and
now contains **2,031** assertions, **767** canonical nodes, **1,060** registry rows (`item_gear`
degree `22 -> 13`), **2,031** passage links (`4` new `exact_page_section`, `0` entity fallback,
`0` citation defects, `2` SD p. 14 shared citations preserved for queued follow-up), and **269**
evidence records rebound to the new snapshot.
"""
    return {
        validation: json_bytes(result),
        diff: summary.encode("utf-8"),
        **terminals,
        manifest: json_bytes(main),
    }


class Injected(Exception):
    pass


def execute(root, batch, iid, stamp, pins, expected=None, fail=False, staged=None):
    report = batch[2]
    verify_inputs(root, pins)
    directory = root / "build/snapshots" / iid
    directory.mkdir(parents=True, exist_ok=False)
    with Transaction([root / p for p in DATA], directory, discard_snapshot_on_rollback=True) as txn:
        snap = txn.snapshot.as_dict(root)
        require(snap["files"] == json.loads((root / plan.BASE).read_bytes())["release"]["data"], "Snapshot drift")
        out = records(batch, iid, stamp, snap)
        require(expected is None or expected == out, "Record drift between rehearsals")
        require(not any((root / p).exists() for p in out), "Record conflict")
        if staged is None:
            env = dict(
                os.environ,
                PYTHONPATH=os.pathsep.join(
                    str(root / p) for p in ("tooling/common", "tooling/builder/src", "tooling/integrator/src")
                ),
            )
            subprocess.run(
                [sys.executable, "-B", "-c", "from adnd1e_integrator.release_0139 import rebuild; rebuild()"],
                cwd=root, env=env, check=True,
            )
        else:
            verify_inputs(staged, hashes(report))
            for p in DATA:
                if checksum_file(root / p) == hashes(report)[str(p)]:
                    continue
                with NamedTemporaryFile(dir=(root / p).parent, delete=False) as stream:
                    stream.write((staged / p).read_bytes())
                try:
                    shutil.copymode(root / p, stream.name)
                    os.replace(stream.name, root / p)
                finally:
                    Path(stream.name).unlink(missing_ok=True)
        post = {**pins, **hashes(report)}
        publish(root, [Output(root / p, content) for p, content in out.items()], expected_inputs=post)
        try:
            if fail:
                raise Injected()
            for p in out:
                if p.suffix == ".json" and not p.name.endswith(".validation.json"):
                    subprocess.run(
                        [sys.executable, "-B", "tooling/common/validate_artifact.py", str(p),
                         "--schema", "schemas/common/integration-record.schema.json"],
                        cwd=root, check=True,
                    )
            verify_state(root, iid, report)
            verify_inputs(root, post)
            verify_inputs(root, {str(p): checksum_bytes(content) for p, content in out.items()})
        except BaseException:
            for p, content in reversed(list(out.items())):
                if (root / p).is_file() and (root / p).read_bytes() == content:
                    (root / p).unlink()
            raise
        return out


def inventory():
    sources = set(inputs(ROOT, "dec_0123")) | set(plan.REPORTS) | set(plan.GUPS) | {plan.CSV, plan.JOINT, plan.DEC, plan.BASE}
    sources.update({
        ART / f"approved/{IDS[0]}.yaml",
        ART / f"approved/{IDS[0]}.edges.csv",
        ART / f"approved/{IDS[1]}.yaml",
        ART / f"reviews/{REV_IDS[0]}.yaml",
        ART / f"reviews/{REV_IDS[1]}.yaml",
        SELF,
        INTEGRATE_MOD,
        GUARD_TEST,
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0139.py"),
        Path("tooling/tests/test_shadowdark_0139.py"),
        Path("rulesets/shadowdark/profiles/mechanical_aliases.json"),
    })
    for p in (ROOT / AUDIT).iterdir():
        if p.is_file():
            sources.add(p.relative_to(ROOT))
    for p in (ROOT / SD / "manifests").glob("INT-*.json"):
        sources.add(p.relative_to(ROOT))
    for rel in json.loads((ROOT / plan.JOINT).read_bytes())["inputs"]:
        sources.add(Path(rel))
    # Include tooling/common, builder, integrator, reviewer test modules needed in isolated rehearsal
    for folder in (
        "tooling/common",
        "tooling/builder/src",
        "tooling/integrator/src",
        "tooling/reviewer/tests",
        "schemas",
        "contracts",
        "local-rag",
        "rulesets/shadowdark/registries",
        "rulesets/shadowdark/profiles",
        "rulesets/shadowdark/constitution",
    ):
        base = ROOT / folder
        if base.is_dir():
            for p in base.rglob("*"):
                if p.is_file() and "__pycache__" not in p.parts and ".venv" not in p.parts and "databases" not in p.parts:
                    sources.add(p.relative_to(ROOT))
    return {str(p): checksum_file(ROOT / p) for p in sorted(sources)}


def release(apply):
    pins = inventory()
    batch = admit()
    print("Admission passed", flush=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    iid = next_integration_id(ROOT / SD / "manifests", date.today().strftime("%Y%m%d"), ROOT / SD / "reports")
    expected = None
    with TemporaryDirectory(prefix="sd139-") as temp:
        for test in ("rollback", "first", "second"):
            stage = Path(temp) / test
            for p in pins:
                (stage / p).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / p, stage / p)
            try:
                expected = execute(stage, batch, iid, stamp, pins, expected, test == "rollback")
                require(test != "rollback", "Missing injected failure")
            except Injected:
                verify_inputs(stage, pins)
                require(
                    test == "rollback"
                    and {str(p.relative_to(stage)) for p in stage.rglob("*") if p.is_file()} == set(pins),
                    "Incomplete rollback",
                )
            print(test, "passed", flush=True)
        guard()
        require(inventory() == pins, "Workspace drift after rehearsals")
        if apply:
            for path in execute(ROOT, batch, iid, stamp, pins, expected, staged=stage):
                print(path, checksum_file(ROOT / path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    release(parser.parse_args().apply)
