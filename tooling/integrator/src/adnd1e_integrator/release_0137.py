"""Bounded DEC-2026-0137 / DEC-2026-0138 release. Run as a module, defaulting to isolated verification."""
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
from adnd1e_builder import shadowdark_0137 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .bundles import Bundle
from .canonical import CanonicalPaths, read_csv_rows
from .checksums import checksum_file, checksum_bytes
from .integrate import integrate as run_integrate, verify_bundle
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

ROOT = plan.ROOT
BASE = "9882b2cbfd115c07253139fa191ef09a39321517"
HEAD = "385942ac1820217d77b6849a2ea0e7388e1377ba"
BRANCH = "rotation/shadowdark-weapon-modes-reach"
BID = f"APPROVED-{plan.GID}-r01"
PIN = "sha256:fa6269924dab330a2bbf7cb6377a5e35afe262d4c2d24423f88cc9ad9597e73e"
REV_ID = f"REV-{plan.GID}-r01"
REV_PIN = "sha256:9dc5a9f4a6f4e8cecfeb5fbe1c45d5cfcadb8b25b5e4e881f93533f3cd9c1528"
ART = plan.ART
AUDIT = ART / f"reviews/{REV_ID}.evidence"
PRIOR_AUDIT = ART / f"reviews/{plan.REV_ID}.evidence"
SCOPE = ART / "evidence/ESC-2026-12-25T05.26.40.154Z/scope.txt"
SELF = Path(__file__).relative_to(ROOT)
GUARD_TEST = Path("tooling/reviewer/tests/test_november6_audit_regressions.py")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def guard():
    status_lines = {l.strip() for l in git("status", "--porcelain").splitlines() if l.strip()}
    allowed = {f"?? {SELF}", f"M {GUARD_TEST}"}
    require(
        git("branch", "--show-current") == BRANCH
        and git("rev-parse", "HEAD") == HEAD
        and git("rev-parse", "main") == git("merge-base", "main", "HEAD") == BASE
        and status_lines.issubset(allowed)
        and f"?? {SELF}" in status_lines,
        ("Branch or working tree drift", sorted(status_lines)),
    )
    require(max((ROOT / SD / "manifests").glob("INT-*.json")) == ROOT / plan.BASE, "Unexpected release")


def admit():
    guard()
    q = ready_queue(ROOT, "shadowdark", list(BOOKS))
    require(not q["queue_integrity"] and BID not in str(q["diagnostics"]), "Queue integrity")
    b, = q["ready"]
    require(b.bundle_id == BID and checksum_file(b.manifest_path) == PIN, "Approval drift")
    v = verify_bundle(b, ROOT)
    require(
        not v.blocking_failures
        and len(v.checks) == 16
        and all(c.passed for c in v.checks)
        and len(v.operations.registrations) == 1
        and v.operations.registrations[0].node_id == plan.NEW_NODE_ID
        and v.operations.additions == list(range(1, 38))
        and v.operations.pending_additions == [38]
        and v.operations.added_rows == list(range(1, 39)),
        (v.blocking_failures, len(v.checks), v.operations.summary()),
    )

    a = b.manifest
    r = load_mapping(b.review_path)
    approvals = a["approves"]
    require(
        approvals["review_id"] == REV_ID
        and approvals["review_checksum"] == REV_PIN
        and approvals["gup_id"] == plan.GID
        and a["authority"] == [plan.KEY, plan.KEY_SUPP]
        and a["lineage_id"] == f"MIG-{plan.KEY}"
        and a["constitution_version"] == "1.11"
        and a["node_operations"]["count"] == 1
        and a["node_operations"]["registrations"] == [plan.NEW_NODE_ID]
        and r["overall_disposition"] == "approved"
        and r["approval_ready"] is True
        and r["id"] == REV_ID
        and r["review_baseline"]["predecessor"] == git("rev-parse", "HEAD^")
        and r["review_baseline"]["base"] == BASE
        and r["review_baseline"]["branch"] == BRANCH,
        "Approval/Review metadata drift",
    )

    pins = dict(a["packaging_evidence"]["inputs"])
    pins.update({x["path"]: x["checksum"] for x in a["components"]})
    pins.update({x["path"]: x["checksum"] for x in r["independent_validation"]["evidence"]})
    pins.update(plan.R01_PINS)
    pins.update({
        str(b.manifest_path.relative_to(ROOT)): PIN,
        str(b.review_path.relative_to(ROOT)): REV_PIN,
        str(plan.DEC): plan.PIN,
        str(plan.DEC_SUPP): plan.PIN_SUPP,
        str(plan.REV_PATH): plan.REV_PIN,
    })
    verify_inputs(ROOT, pins)
    plan.verify_constitution_1_11(ROOT)
    plan.verify_historical_releases(ROOT)

    for file, kind in (
        (b.manifest_path, "approved-bundle"),
        (b.review_path, "review"),
        (ROOT / plan.DEC, "architect-decision"),
        (ROOT / plan.DEC_SUPP, "architect-decision"),
    ):
        errors = validate_content(file.read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
        require(not errors, errors)

    # Verify DEC-2026-0138 Q3 carried-forward blind_fresh_137 seal & independence
    seal = json.loads((ROOT / AUDIT / "seal.json").read_bytes())
    prior_seal = json.loads((ROOT / PRIOR_AUDIT / "seal.json").read_bytes())
    analyst_inv = json.loads((ROOT / AUDIT / "analyst.json").read_bytes())
    require(
        seal == prior_seal
        and seal["actor"] == "blind_fresh_137"
        and seal["actor"] != analyst_inv["actor"]
        and seal["inventory_sha256"] == checksum_file(ROOT / AUDIT / "reviewer.json")[7:]
        and r["independent_validation"]["blind_seal"] == seal,
        "Blind seal independence/carry-forward drift",
    )

    projection = plan.project()
    report = json.loads((ROOT / plan.REPORT).read_bytes())
    files = plan.outputs(projection, report["test_result"])
    require(
        not validate_outputs(ROOT, files) and all(f.path.read_bytes() == f.content for f in files),
        "Builder r02 reproduction drift",
    )
    require(
        b.edges_path.read_bytes() == (ROOT / plan.CSV).read_bytes()
        and projection["operations"]["index"] == a["operation_index"]
        and r["independent_validation"]["projected_snapshot"] == projection["candidate_review"]["snapshot"],
        "Operation or snapshot drift",
    )
    require(len(r["row_decisions"]) == 38, len(r["row_decisions"]))
    for vote, op in zip(r["row_decisions"], projection["operations"]["additions"]):
        require(
            vote["disposition"] == "approved"
            and vote["csv_row"] == op["csv_row"]
            and vote["ref"] == op["ref"]
            and vote["source_ref"] == op["target_passage_id"]
            and vote["source_line"] == op["source_line"]
            and vote["page"] == op["row"]["page"]
            and vote["section"] == op["row"]["section"],
            (vote, op["csv_row"]),
        )
    require(
        len(r["node_registry_decisions"]) == 1
        and r["node_registry_decisions"][0]["proposed_id"] == plan.NEW_NODE_ID
        and r["node_registry_decisions"][0]["submitted_label"] == plan.NEW_NODE_LABEL
        and r["node_registry_decisions"][0]["kind"] == "tbl"
        and r["node_registry_decisions"][0]["subtype"] == ""
        and r["node_registry_decisions"][0]["disposition"] == "approved"
        and r["node_registry_decisions"][0]["edges_depending_on_it"] == [plan.PENDING_AID],
        r["node_registry_decisions"],
    )
    return b, r, projection


def hashes(projection):
    return projection["projected_files"]


def rebuild():
    """Apply tbl_new_gear_weapons registration + 37 ordinary + 1 pending additions via unchanged integrate.integrate(), then rebuild links & evidence."""
    require(ROOT.parent.name.startswith("sd137-"), "Expected isolated rehearsal checkout")
    projection = json.loads((ROOT / plan.PROJECTION).read_bytes())
    manifest_path = ROOT / ART / f"approved/{BID}.yaml"
    edges_path = ROOT / ART / f"approved/{BID}.edges.csv"
    review_path = ROOT / ART / f"reviews/{REV_ID}.yaml"
    manifest = load_mapping(manifest_path)
    review = load_mapping(review_path)
    bundle = Bundle(
        bundle_id=BID,
        book_id="sd",
        manifest_path=manifest_path,
        edges_path=edges_path,
        review_id=REV_ID,
        review_path=review_path,
        gup_id=plan.GID,
        gur_id=None,
        packet_id="cross-packet",
        constitution_version="1.11",
        manifest=manifest,
        review=review,
    )
    paths = CanonicalPaths(ROOT, "shadowdark")
    original_edges = paths.edges.read_bytes()
    _, old_ev = retrieval.verified_snapshot()

    # Execute unchanged adnd1e_integrator.integrate.integrate() in a clean sub-sandbox to apply registration + 38 additions
    with TemporaryDirectory(prefix="sd137-apply-") as td:
        sub = Path(td)
        shutil.copytree(ROOT / SD, sub / SD)
        shutil.copytree(ROOT / "schemas", sub / "schemas")
        shutil.copytree(ROOT / ART, sub / ART)
        (sub / "build/reports").mkdir(parents=True)
        shutil.copy2(ROOT / plan.REPORT, sub / plan.REPORT)
        (sub / "build/snapshots").mkdir(parents=True)
        sub_bundle = Bundle(
            bundle_id=BID,
            book_id="sd",
            manifest_path=sub / ART / f"approved/{BID}.yaml",
            edges_path=sub / ART / f"approved/{BID}.edges.csv",
            review_id=REV_ID,
            review_path=sub / ART / f"reviews/{REV_ID}.yaml",
            gup_id=plan.GID,
            gur_id=None,
            packet_id="cross-packet",
            constitution_version="1.11",
            manifest=manifest,
            review=review,
        )
        batch = run_integrate(sub, "shadowdark", [sub_bundle], integration_id="INT-APPLY-0137", dry_run=False)
        require(
            len(batch.registrations) == 1
            and batch.registrations[0]["id"] == plan.NEW_NODE_ID
            and len(batch.added) == 38
            and batch.added[-1]["pending_on_registration"] is True
            and all(not x["pending_on_registration"] for x in batch.added[:-1])
            and batch.after["findings"] == 0,
            (batch.registrations, batch.after),
        )
        sub_paths = CanonicalPaths(sub, "shadowdark")
        for src_p, dst_p in (
            (sub_paths.edges, paths.edges),
            (sub_paths.nodes, paths.nodes),
            (sub_paths.graph_json, paths.graph_json),
            (sub_paths.registry, paths.registry),
        ):
            dst_p.write_bytes(src_p.read_bytes())

    require(paths.edges.read_bytes().startswith(original_edges), "Baseline edges_master.csv prefix mutated")

    for book in BOOKS:
        folder = ROOT / "books/shadowdark" / book
        dest = folder / "jsonl"
        link_book_edges(
            book, paths.edges, dest / "passages.jsonl", dest / "edge_passage_links.jsonl",
            dest / "edge_link_report.json", source_dir=folder / "packets/incoming",
        )
    edges, shared = retrieval._snapshot(
        include_shared_duration=True,
        require_post_split=True,
        include_supplement_spell_lists=True,
    )
    require(
        len(edges) == 2036
        and len(shared) == 269
        and [dict(r, snapshot_sha256=projection["projected_publication"]) for r in old_ev] == shared,
        "Prior 269 evidence records changed beyond snapshot rebinding",
    )
    retrieval.EVIDENCE.write_bytes(retrieval._serialize(shared).encode())
    verify_inputs(ROOT, hashes(projection))


def _verify_4140_endpoint_checks(root, edges, removal_tests):
    """Repeat scoped visibility checks at BOTH endpoints across all 15 book sets for all 138 paths (4,140 checks)."""
    active_by_id = {plan.aid(e): e for e in edges}
    combos = []
    for k in range(1, len(retrieval.BOOKS) + 1):
        combos.extend(itertools.combinations(retrieval.BOOKS, k))
    require(len(combos) == 15 and len(removal_tests) == 138, (len(combos), len(removal_tests)))

    endpoint_checks = 0
    for combo in combos:
        enabled = set(combo)
        vis_edges = {k: e for k, e in active_by_id.items() if e["book"] in enabled}
        vis_nodes = set()
        for e in vis_edges.values():
            vis_nodes.add(e["source_id"])
            vis_nodes.add(e["target_id"])
        for test in removal_tests:
            refs = test["references"]
            path_visible = all(active_by_id[ref]["book"] in enabled for ref in refs)
            src_ep = active_by_id[refs[0]]["source_id"]
            tgt_ep = active_by_id[refs[-1]]["target_id"]
            if path_visible:
                require(
                    all(ref in vis_edges for ref in refs)
                    and src_ep in vis_nodes
                    and tgt_ep in vis_nodes,
                    (combo, test["finding_id"], refs),
                )
            else:
                require(not all(ref in vis_edges for ref in refs), (combo, test["finding_id"], refs))
            endpoint_checks += 2
    require(endpoint_checks == 4140, endpoint_checks)
    return endpoint_checks


def verify_state(root, iid, projection):
    verify_inputs(root, hashes(projection))
    ev_out = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/shadowdark/retrieval.py", "check"],
        cwd=root, text=True,
    ).strip()
    require(ev_out.startswith("OK: 269 evidence records"), f"Unexpected live retrieval check: {ev_out}")

    edges = read_csv_rows(root / SD / "canonical/edges_master.csv")
    evidence = [
        json.loads(l)
        for l in (root / SD / "cross-book/assertion_evidence.jsonl").read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    require(len(edges) == 2036 and len(evidence) == 269, (len(edges), len(evidence)))

    # Repeat 15-scope semantics + 138 paths (including 39 prior CS2 paths) + 4,140 both-endpoint checks
    prior_res = json.loads((root / projection["analyst_evidence"]["prior_resolution"]).read_bytes())
    prior_cs2_paths = sorted(d["references"] for d in prior_res["decisions"] if d["disposition"] == "represented")
    scope_res = plan._verify_15_scopes_and_semantics(root, edges, evidence, projection["expected_removal_tests"], prior_cs2_paths)
    require(scope_res["book_combinations_verified"] == 15 and scope_res["carried_forward_cs2_paths"] == 39, scope_res)
    ep_checks = _verify_4140_endpoint_checks(root, edges, projection["expected_removal_tests"])
    require(ep_checks == 4140, ep_checks)

    # Repeat mechanical_audit.py --check on REV-GUP-MIG-DEC-2026-0137-r02-r01.evidence (324 findings, 138 removal tests)
    audit = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/mechanical_audit.py", "shadowdark",
         "--scope", str(SCOPE), "--check", str(AUDIT), "--summary"],
        cwd=root,
    )
    audit_obj = json.loads(audit)
    require(
        audit_obj == json.loads((root / AUDIT / "check.json").read_bytes())
        and audit_obj["review"]["reconciled_findings"] == 324
        and audit_obj["review"]["removal_tests"] == 138
        and not audit_obj["citation_failures"],
        audit_obj,
    )

    # Global Integrator graph validator
    result = json.loads(subprocess.check_output(
        [sys.executable, "-B", "-m", "adnd1e_integrator.cli", "--ruleset-id", "shadowdark", "validate"],
        cwd=root,
    ))
    require(not result["findings"] and result["edges"] == 2036 and result["nodes"] == 765, result)

    # local-rag importer preflight against integrated manifest
    preflight = json.loads(subprocess.check_output(
        [ROOT / "local-rag/.venv/bin/python", "-B", "local-rag/build_database.py", "preflight"],
        cwd=root,
    ))
    require(
        preflight["integration"] == iid
        and preflight["counts"]["Assertion"] == 2036
        and preflight["counts"]["Entity"] == 765
        and preflight["counts"]["EVIDENCE"] == 269
        and not preflight["citation_defects"]
        and not preflight["semantic_warnings"],
        preflight,
    )

    # Post-integration regression checks including release-aware partial-state guard
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest",
         "tooling.tests.test_shadowdark_0126",
         "tooling.tests.test_shadowdark_0133",
         "tooling.tests.test_shadowdark_0135",
         "tooling.tests.test_shadowdark_0136",
         "tooling.tests.test_shadowdark_0137",
         "tooling.tests.test_shadowdark_remediation",
         "tooling.reviewer.tests.test_november6_audit_regressions"],
        cwd=root, check=True,
    )


def records(batch, iid, stamp, snapshot):
    b, review, projection = batch
    prior = json.loads((ROOT / plan.BASE).read_bytes())
    manifest = SD / f"manifests/{iid}.json"
    terminal = ART / f"integrated/{iid}-{BID}.json"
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
            reason="DEC-2026-0137 and DEC-2026-0138 integrated",
            blocking_ids=[],
        ),
    )
    bundle = dict(
        book_id="sd",
        bundle_id=BID,
        packet_id="cross-packet",
        review_id=review["id"],
        review_checksum=checksum_file(b.review_path),
        gup_id=plan.GID,
        gur_id=None,
        rows_applied=38,
        operations=dict(additions=37, updates=0, pending_additions=1, node_registrations=1),
        components=b.component_records(ROOT) + [b.manifest["components"][1]],
    )
    counts = dict(
        before=prior["counts"]["after"],
        after=dict(edges=2036, nodes=765, registry=1060),
        edges_added=38,
        edges_updated=0,
        nodes_added=1,
        registry_added=1,
        assertion_evidence_before=269,
        assertion_evidence_after=269,
    )
    checks = [
        "Constitution 1.11, both 1.11 graph schemas, and isolated historical replay of SD 1.8 and CS1-CS3 1.9 (1,162 passages)",
        "Unchanged Integrator verify_bundle 16/16 and isolated integrate.integrate() applying 1 node registration (tbl_new_gear_weapons) + 37 ordinary additions (1..37) + 1 pending addition (38)",
        "Preserved all 1,998 baseline rows byte-for-byte in exact relative order; reproduced exact edges_master.csv sha256:85133f7f... and all 4/4 canonical/registry files",
        "Exact 33 derived endpoint degree deltas (764 -> 765 canonical nodes, 1,059 -> 1,060 registry rows) and 269 assertion_evidence.jsonl records snapshot-rebound only",
        "All 38 new links exact_page_section (0 corpus exact_page_entity_match, 0 defects, 2 SD multi_passage_shared preserved, CS1 links byte-identical)",
        "324 findings reconciled (88 Analyst + 236 carried-forward blind_fresh_137 per DEC-2026-0138 Q3), 138 removal paths (incl. 39 prior CS2 paths) across 15 scopes (4,140 endpoint checks), release-aware partial-state guard, and importer preflight 2,036/765/269",
    ]
    release = dict(
        authority=[plan.KEY, plan.KEY_SUPP],
        approval_checksums={BID: PIN},
        decision_inputs=projection["decision_inputs"],
        validator_release=prior["release"]["validator_release"],
        graph_version=prior["release"]["graph_version"],
        data=hashes(projection),
        checks=checks,
        snapshot_before=prior["release"]["snapshot_after"],
        snapshot_after=projection["projected_publication"],
        book_scope_and_semantics_verification=dict(
            projection["book_scope_and_semantics_verification"],
            endpoint_checks_verified=4140,
        ),
        deferred_follow_up=projection["deferred_follow_up"],
        coverage=projection["analyst_evidence"],
        affected_endpoints=projection["affected_endpoints"],
    )
    files = {
        ("registries/nodes.csv" if p == DATA[3] else p.name): dict(
            before=snapshot["files"][str(p)], after=release["data"][str(p)]
        )
        for p in DATA[:4]
    }
    edges_added_records = [
        dict(
            csv_row=op["csv_row"],
            canonical_row=1999 + op["csv_row"],
            assertion_id=op["ref"],
            source_id=op["row"]["source_id"],
            edge_type=op["row"]["edge_type"],
            target_id=op["row"]["target_id"],
            aspect=op["row"]["aspect"],
            book=op["row"]["book"],
            page=op["row"]["page"],
            section=op["row"]["section"],
            pending_on_registration=op["pending_on_registration"],
            target_passage_id=op["target_passage_id"],
            projected_link_status=op["projected_link_status"],
        )
        for op in projection["operations"]["additions"]
    ]
    main = dict(
        **scope,
        id=iid,
        integrated_at_utc=stamp,
        tool=dict(name="adnd1e-integrator.release_0137", version="1.0.0", checksum=checksum_file(ROOT / SELF)),
        schema_versions=prior["schema_versions"],
        approved_bundles=[bundle],
        release=release,
        architect_decisions=[plan.KEY, plan.KEY_SUPP],
        counts=counts,
        canonical_files=files,
        registry_changes=dict(
            nodes_added=projection["new_nodes"],
            derived_columns_resynced=len(projection["affected_endpoints"]),
        ),
        derived_rebuild=dict(
            nodes_changed=len(projection["affected_endpoints"]),
            graph_json_rebuilt=True,
            assertion_evidence_records=269,
        ),
        edges_added=edges_added_records,
        edges_updated=[],
        rollback_snapshot=snapshot,
        branch=BRANCH,
        base_commit=BASE,
        predecessor_commit=HEAD,
        commit_hash=None,
        validation=dict(baseline_findings=0, post_batch_findings=0, introduced_by_this_batch=0, report=str(validation)),
    )
    result = dict(
        integration_id=iid,
        checks=checks,
        counts=counts,
        new_nodes=projection["new_nodes"],
        affected_endpoints=projection["affected_endpoints"],
        inputs=projection["inputs"],
        outputs=hashes(projection),
        findings=[],
        rehearsals=2,
        rollback="failure after rebuild and record publication restored all inputs",
        mechanical_audit=json.loads((ROOT / AUDIT / "check.json").read_bytes()),
        removal_tests=projection["expected_removal_tests"],
        book_scope_and_semantics_verification=release["book_scope_and_semantics_verification"],
    )
    summary = f"""# {iid} — DEC-2026-0137 + DEC-2026-0138

Applied the cross-book weapon attack-modes, extended pike reach, distance linkage, CS3 weapons table,
and Core 2-slot gear capacity migration (`GUP-MIG-DEC-2026-0137-r02`, Option A1) using the unchanged
Integrator registration and append pipeline.

- **Node registration:** Registered `tbl_new_gear_weapons` (`New Gear Weapons Table`, kind `tbl`, blank subtype) → `764 → 765` canonical nodes, `1,059 → 1,060` registry rows, `33` exact derived endpoint degree deltas.
- **Additive assertions (`1,998 → 2,036`):** Preserved all `1,998` baseline rows byte-for-byte in exact relative order and appended `37` ordinary additions (`1..37`: `32` per-weapon `GATES` attack modes across `26` weapons [SD `12`M/`6`R, CS2 `5`M/`6`R, CS3 `2`M/`1`R, CS1 `0`/`0`, `6` dual-mode M/R], `weapon_pike MODIFIES cbt_melee_attack`, `rule_distance FEEDS_INTO tbl_weapons`, and `3` Core 2-slot `FEEDS_INTO rule_gear_capacity` resolving `sd07`/`sd17`/`sd20`) followed by `1` pending addition (`38`: `tbl_new_gear_weapons CONSTRAINS cbt_attack_roll`), reproducing exact `edges_master.csv` (`sha256:85133f7f…`).
- **Links & evidence:** All `38` new links resolved `exact_page_section` (`0` corpus `exact_page_entity_match`, `0` defects, `2` SD `multi_passage_shared` preserved, CS1 links byte-identical); `269` `assertion_evidence.jsonl` records preserved with snapshot-only rebinding.
- **Coverage & guard:** `324` findings reconciled (`88` Analyst + `236` verified `blind_fresh_137` per `DEC-2026-0138` Q3), `138` removal paths (including `39` carried-forward CS2 paths) across all `15` book selections (`4,140` endpoint checks), and release-aware partial-state guard added to `test_november6_audit_regressions.py`.
"""
    return {
        validation: json_bytes(result),
        diff: summary.encode(),
        terminal: json_bytes(dict(**scope, **bundle, id=terminal.stem, integration_manifest=str(manifest))),
        manifest: json_bytes(main),
    }


class Injected(Exception):
    pass


def execute(root, batch, iid, stamp, pins, expected=None, fail=False, staged=None):
    projection = batch[2]
    verify_inputs(root, pins)
    directory = root / "build/snapshots" / iid
    directory.mkdir(parents=True, exist_ok=False)
    with Transaction([root / p for p in DATA], directory, discard_snapshot_on_rollback=True) as txn:
        snap = txn.snapshot.as_dict(root)
        require(snap["files"] == json.loads((root / plan.BASE).read_bytes())["release"]["data"], "Snapshot drift")
        out = records(batch, iid, stamp, snap)
        require(expected is None or expected == out, "Record drift")
        require(not any((root / p).exists() for p in out), "Record conflict")
        if staged is None:
            subprocess.run(
                [sys.executable, "-B", "-c", "from adnd1e_integrator.release_0137 import rebuild; rebuild()"],
                cwd=root, check=True,
            )
        else:
            verify_inputs(staged, hashes(projection))
            for p in DATA:
                if checksum_file(root / p) == hashes(projection)[str(p)]:
                    continue
                with NamedTemporaryFile(dir=(root / p).parent, delete=False) as stream:
                    stream.write((staged / p).read_bytes())
                try:
                    shutil.copymode(root / p, stream.name)
                    os.replace(stream.name, root / p)
                finally:
                    Path(stream.name).unlink(missing_ok=True)
        post = {**pins, **hashes(projection)}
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
            verify_state(root, iid, projection)
            verify_inputs(root, post)
            verify_inputs(root, {str(p): checksum_bytes(content) for p, content in out.items()})
        except BaseException:
            for p, content in reversed(list(out.items())):
                if (root / p).is_file() and (root / p).read_bytes() == content:
                    (root / p).unlink()
            raise
        return out


def inventory():
    sources = set(inputs(ROOT, "dec_0123"))
    sources.update({
        plan.BASE,
        plan.DEC,
        plan.DEC_SUPP,
        plan.REV_PATH,
        plan.GUP,
        plan.CSV,
        plan.REPORT,
        plan.PROJECTION,
        ART / f"approved/{BID}.yaml",
        ART / f"approved/{BID}.edges.csv",
        ART / f"reviews/{REV_ID}.yaml",
        SCOPE,
        SELF,
        GUARD_TEST,
        Path("local-rag/build_database.py"),
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0133.py"),
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0135.py"),
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0136.py"),
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0137.py"),
        Path("tooling/tests/test_shadowdark_0126.py"),
        Path("tooling/tests/test_shadowdark_0133.py"),
        Path("tooling/tests/test_shadowdark_0135.py"),
        Path("tooling/tests/test_shadowdark_0136.py"),
        Path("tooling/tests/test_shadowdark_0137.py"),
        Path("tooling/tests/test_shadowdark_remediation.py"),
        Path("build/reports/GUP-MIG-DEC-2026-0126-r01.validation.json"),
    })
    sources.update(map(Path, plan.R01_PINS))
    sources.update(p.relative_to(ROOT) for p in (ROOT / AUDIT).iterdir() if p.is_file())
    sources.update(p.relative_to(ROOT) for p in (ROOT / PRIOR_AUDIT).iterdir() if p.is_file())
    sources.update(map(Path, json.loads((ROOT / plan.PROJECTION).read_bytes())["inputs"]))
    sources.update(p.relative_to(ROOT) for p in (ROOT / SD / "manifests").glob("INT-*.json"))
    sources.update(p.relative_to(ROOT) for p in (ROOT / "schemas").rglob("*.json"))
    sources.update(p.relative_to(ROOT) for p in (ROOT / "tooling/reviewer/tests").glob("*.py"))
    for book in BOOKS:
        bdir = ROOT / plan.BOOKS / book
        if (bdir / "book.yaml").exists():
            sources.add((bdir / "book.yaml").relative_to(ROOT))
        for sub in ("jsonl/candidates", "jsonl/validations"):
            if (bdir / sub).exists():
                sources.update(p.relative_to(ROOT) for p in (bdir / sub).rglob("*") if p.is_file())
    return {str(p): checksum_file(ROOT / p) for p in sources}


def release(apply):
    pins = inventory()
    batch = admit()
    print("Admission passed", flush=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    iid = next_integration_id(ROOT / SD / "manifests", date.today().strftime("%Y%m%d"), ROOT / SD / "reports")
    expected = None
    with TemporaryDirectory(prefix="sd137-") as temp:
        for test in ("rollback", "first", "second"):
            stage = Path(temp) / test
            for p in pins:
                (stage / p).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / p, stage / p)
            try:
                expected = execute(stage, batch, iid, stamp, pins, expected, test == "rollback")
                require(test != "rollback", "Missing failure")
            except Injected:
                verify_inputs(stage, pins)
                require(
                    test == "rollback"
                    and {str(p.relative_to(stage)) for p in stage.rglob("*") if p.is_file()} == set(pins),
                    "Incomplete rollback",
                )
            print(test, "passed", flush=True)
        guard()
        require(inventory() == pins, "Drift")
        if apply:
            for path in execute(ROOT, batch, iid, stamp, pins, expected, staged=stage):
                print(path, checksum_file(ROOT / path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    release(parser.parse_args().apply)
