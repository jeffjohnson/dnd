"""Bounded DEC-2026-0136 release. Run as a module, defaulting to isolated verification."""
import argparse
from datetime import date, datetime, timezone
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
from adnd1e_builder import shadowdark_0136 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .canonical import CanonicalGraph, CanonicalPaths, Registry, read_csv_rows
from .checksums import checksum_file, checksum_bytes
from .integrate import verify_bundle
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

ROOT = plan.ROOT
BASE = "4f1df5a257c5cb84bc188e314541632c232fc38e"
HEAD = "ce8c2987f36bd015f43a4591cbecd07d835f9502"
BRANCH = "rotation/shadowdark-cs2-shuriken-speed"
BID = f"APPROVED-{plan.GID}-r01"
PIN = "sha256:8b7bf3fddb79a80ce3a953943fb7ea4889fa1cfdc44da18570e1ae84d6981c6c"
REV_ID = f"REV-{plan.GID}-r01"
REV_PIN = "sha256:ab4806743a84390388cd9970159b416e8dca560c5b7d5c0213ee8cb4624cfbb3"
ART = plan.ART
AUDIT = ART / f"reviews/{REV_ID}.evidence"
SCOPE = ART / "evidence/ESC-2026-12-25T04.39.06.225Z/scope.txt"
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
    require(not v.blocking_failures and len(v.checks) == 16, (v.blocking_failures, len(v.checks)))
    a = b.manifest
    r = load_mapping(b.review_path)
    approvals = a["approves"]
    require(
        approvals["review_id"] == REV_ID
        and approvals["review_checksum"] == REV_PIN
        and approvals["gup_id"] == plan.GID
        and a["authority"] == [plan.KEY]
        and a["constitution_version"] == "1.11"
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
    pins.update({
        str(b.manifest_path.relative_to(ROOT)): PIN,
        str(b.review_path.relative_to(ROOT)): REV_PIN,
        str(plan.DEC): plan.PIN,
    })
    verify_inputs(ROOT, pins)
    plan.verify_constitution_1_11(ROOT)
    plan.verify_historical_releases(ROOT)

    for file, kind in (
        (b.manifest_path, "approved-bundle"),
        (b.review_path, "review"),
        (ROOT / plan.DEC, "architect-decision"),
    ):
        errors = validate_content(file.read_bytes(), artifact_schemas(ROOT, kind, "shadowdark"))
        require(not errors, errors)

    seal = json.loads((ROOT / AUDIT / "seal.json").read_bytes())
    analyst_inv = json.loads((ROOT / AUDIT / "analyst.json").read_bytes())
    require(
        seal["inventory_sha256"] == checksum_file(ROOT / AUDIT / "reviewer.json")[7:]
        and seal["actor"] != analyst_inv["actor"]
        and seal["actor"] != "blind_scope135"
        and r["independent_validation"]["blind_seal"] == seal,
        "Blind seal independence drift",
    )

    projection = plan.project()
    report = json.loads((ROOT / plan.REPORT).read_bytes())
    files = plan.outputs(projection, report["test_result"])
    require(
        not validate_outputs(ROOT, files) and all(f.path.read_bytes() == f.content for f in files),
        "Builder r01 reproduction drift",
    )
    require(
        b.edges_path.read_bytes() == (ROOT / plan.CSV).read_bytes()
        and projection["operations"]["index"] == a["operation_index"]
        and r["independent_validation"]["projected_snapshot"] == projection["candidate_review"]["snapshot"],
        "Operation or snapshot drift",
    )
    require(len(r["row_decisions"]) == 1, "Expected 1 approved row decision")
    vote = r["row_decisions"][0]
    require(
        vote["disposition"] == "approved"
        and vote["csv_row"] == 1
        and vote["canonical_row"] == 1789
        and vote["ref"] == plan.OLD_AID
        and vote["successor_ref"] == plan.NEW_AID
        and vote["source_ref"] == plan.TARGET_PID
        and vote["page"] == "17"
        and vote["section"] == "NEW WEAPONS",
        vote,
    )
    return b, r, projection


def hashes(projection):
    return projection["projected_files"]


def rebuild():
    """Apply the single condition-only CAS update at CSV line 1789 and rebuild derived artifacts in a disposable checkout."""
    require(ROOT.parent.name.startswith("sd136-"), "Expected isolated rehearsal checkout")
    projection = json.loads((ROOT / plan.PROJECTION).read_bytes())
    approved = load_mapping(ROOT / ART / f"approved/{BID}.yaml")
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    _, old_ev = retrieval.verified_snapshot()
    rows = read_csv_rows(ROOT / ART / f"approved/{BID}.edges.csv")
    graph.edges = plan.replay(graph.edges, projection["operations"], approved["operation_index"], rows)
    deltas = plan.rebuild(graph, registry)
    require(deltas == {}, "Unexpected endpoint degree delta")
    registry.save(paths.registry)
    graph.save(paths)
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
        edges == graph.edges
        and len(shared) == 269
        and [dict(r, snapshot_sha256=projection["projected_publication"]) for r in old_ev] == shared,
        "Prior 269 evidence records changed beyond snapshot rebinding",
    )
    retrieval.EVIDENCE.write_bytes(retrieval._serialize(shared).encode())
    verify_inputs(ROOT, hashes(projection))


def verify_state(root, iid, projection):
    verify_inputs(root, hashes(projection))
    ev_out = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/shadowdark/retrieval.py", "check"],
        cwd=root, text=True,
    ).strip()
    require(ev_out.startswith("OK: 269 evidence records"), f"Unexpected live retrieval check: {ev_out}")

    # Verify all 39 mapped paths across all 15 nonempty book selections + living/nonliving shuriken applicability
    doc = load_mapping(root / plan.DEC)
    edges = read_csv_rows(root / SD / "canonical/edges_master.csv")
    evidence = [
        json.loads(l)
        for l in (root / SD / "cross-book/assertion_evidence.jsonl").read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    require(len(edges) == 1998 and len(evidence) == 269, (len(edges), len(evidence)))
    plan._verify_book_scopes_reprints_and_shuriken(
        root, edges, evidence, doc, projection["expected_removal_tests"]
    )

    # Repeat mechanical_audit.py --check on REV-GUP-MIG-DEC-2026-0136-r01-r01.evidence
    audit = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/mechanical_audit.py", "shadowdark",
         "--scope", str(SCOPE), "--check", str(AUDIT), "--summary"],
        cwd=root,
    )
    require(json.loads(audit) == json.loads((root / AUDIT / "check.json").read_bytes()), "Mechanical audit check drift")

    # Global Integrator graph validator
    result = json.loads(subprocess.check_output(
        [sys.executable, "-B", "-m", "adnd1e_integrator.cli", "--ruleset-id", "shadowdark", "validate"],
        cwd=root,
    ))
    require(not result["findings"] and result["edges"] == 1998 and result["nodes"] == 764, result)

    # local-rag importer preflight against integrated manifest
    preflight = json.loads(subprocess.check_output(
        [ROOT / "local-rag/.venv/bin/python", "-B", "local-rag/build_database.py", "preflight"],
        cwd=root,
    ))
    require(
        preflight["integration"] == iid
        and preflight["counts"]["Assertion"] == 1998
        and preflight["counts"]["Entity"] == 764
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
            reason="DEC-2026-0136 integrated",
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
        rows_applied=1,
        operations=dict(additions=0, updates=1, pending_additions=0, node_registrations=0),
        components=b.component_records(ROOT) + [b.manifest["components"][1]],
    )
    counts = dict(
        before=prior["counts"]["after"],
        after=dict(edges=1998, nodes=764, registry=1059),
        edges_added=0,
        edges_updated=1,
        edges_retired=1,
        edges_replaced=1,
        nodes_added=0,
        registry_added=0,
        assertion_evidence_before=269,
        assertion_evidence_after=269,
    )
    checks = [
        "Constitution 1.11, both 1.11 graph schemas, and isolated historical replay of SD 1.8 and CS1-CS3 1.9 (1,162 passages)",
        "Single condition-only CAS identity replacement at CSV line 1789 (f4a1688c... -> d01c7d07...), reproducing expected_edges_checksum sha256:6606c136...",
        "Preserved CSV line 1999 contact damage sibling (52259be4...), section NEW WEAPONS, and all other 1,997 canonical rows byte-for-byte",
        "Zero node/registry/degree deltas (nodes_master.csv and registries/nodes.csv byte-identical) and 269 assertion_evidence.jsonl records snapshot-rebound only",
        "All 1,998 passage selections preserved with only CS2 movement link changing ID/condition (CS2 136 exact_page_section + 83 exact_page_embedded = 219, 0 corpus exact_page_entity_match)",
        "126 findings reconciled, 39 mapped removal paths across 15 scopes (585 checks), living/nonliving shuriken applicability, release-aware partial-state guard, and importer preflight 1,998/764/269",
    ]
    release = dict(
        authority=[plan.KEY],
        approval_checksums={BID: PIN},
        decision_inputs=[projection["decision_input"]],
        validator_release=prior["release"]["validator_release"],
        graph_version=prior["release"]["graph_version"],
        data=hashes(projection),
        checks=checks,
        snapshot_before=prior["release"]["snapshot_after"],
        snapshot_after=projection["projected_publication"],
        before_after_id_map={plan.OLD_AID: plan.NEW_AID},
        preserve_contact_damage_id=plan.CONTACT_AID,
        book_scope_and_reprint_verification=projection["book_scope_and_reprint_verification"],
        deferred_follow_up=projection["deferred_follow_up"],
        coverage=projection["analyst_evidence"],
        affected_endpoints={},
    )
    files = {
        ("registries/nodes.csv" if p == DATA[3] else p.name): dict(
            before=snapshot["files"][str(p)], after=release["data"][str(p)]
        )
        for p in DATA[:4]
    }
    u = projection["operations"]["updates"][0]
    main = dict(
        **scope,
        id=iid,
        integrated_at_utc=stamp,
        tool=dict(name="adnd1e-integrator.release_0136", version="1.0.0", checksum=checksum_file(ROOT / SELF)),
        schema_versions=prior["schema_versions"],
        approved_bundles=[bundle],
        release=release,
        architect_decisions=[plan.KEY],
        counts=counts,
        canonical_files=files,
        registry_changes=dict(
            nodes_added=[],
            derived_columns_resynced=0,
        ),
        derived_rebuild=dict(
            nodes_changed=0,
            graph_json_rebuilt=True,
            assertion_evidence_records=269,
        ),
        edges_added=[],
        edges_updated=[
            dict(
                canonical_row=u["canonical_row"],
                retired_assertion_id=plan.OLD_AID,
                replacement_assertion_id=plan.NEW_AID,
                assertion_id=plan.OLD_AID,
                successor_assertion_id=plan.NEW_AID,
                source_id=u["after"]["source_id"],
                target_id=u["after"]["target_id"],
                page=u["after"]["page"],
                section=u["after"]["section"],
                condition_before=u["before"]["condition"],
                condition_after=u["after"]["condition"],
                target_passage_id=u["target_passage_id"],
                projected_link_status=u["projected_link_status"],
            )
        ],
        before_after_id_map={plan.OLD_AID: plan.NEW_AID},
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
        before_after_id_map={plan.OLD_AID: plan.NEW_AID},
        preserve_contact_damage_id=plan.CONTACT_AID,
        inputs=projection["inputs"],
        outputs=hashes(projection),
        findings=[],
        rehearsals=2,
        rollback="failure after rebuild and record publication restored all inputs",
        mechanical_audit=json.loads((ROOT / AUDIT / "check.json").read_bytes()),
        removal_tests=projection["expected_removal_tests"],
        book_scope_and_reprint_verification=projection["book_scope_and_reprint_verification"],
    )
    summary = f"""# {iid} — DEC-2026-0136

Applied Option A single condition-only compare-and-swap assertion identity replacement at CS2 p. 17
canonical CSV line 1789 (`weapon_shuriken MODIFIES ex_movement`), adding the missing living-creature
applicability restriction verbatim from CS2 p. 17 line 27.

- **Assertion identity replacement:** Retired `{plan.OLD_AID}` (`when stepped on in ground`) and replaced in-place with `{plan.NEW_AID}` (`when a living creature steps on it in the ground`), reproducing exact `expected_edges_checksum` (`{plan.EXPECTED_EDGES_SHA}`).
- **Preserved state:** All other 1,997 canonical rows byte-for-byte unchanged in relative order (including sibling CSV line 1999 `weapon_shuriken TRIGGERS rule_damage` `{plan.CONTACT_AID}` and `section: NEW WEAPONS`); `nodes_master.csv` (`764`) and `registries/nodes.csv` (`1,059`) byte-identical (`0` degree deltas).
- **Links & evidence:** All 1,998 passage selections preserved with only the CS2 movement link changing ID/condition (`CS2`: `136` `exact_page_section` + `83` `exact_page_embedded` = `219`, `0` corpus `exact_page_entity_match`, `0` defects); `269` `assertion_evidence.jsonl` records preserved with snapshot-only rebinding.
- **Coverage & guard:** `126` findings reconciled, `39` mapped removal paths across all `15` book selections (`585` checks), living/nonliving/no-step/ordinary-attack/CS2-disabled shuriken checks, and release-aware partial-state guard added to `test_november6_audit_regressions.py`.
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
                [sys.executable, "-B", "-c", "from adnd1e_integrator.release_0136 import rebuild; rebuild()"],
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
        Path("tooling/tests/test_shadowdark_0126.py"),
        Path("tooling/tests/test_shadowdark_0133.py"),
        Path("tooling/tests/test_shadowdark_0135.py"),
        Path("tooling/tests/test_shadowdark_0136.py"),
        Path("tooling/tests/test_shadowdark_remediation.py"),
        Path("build/reports/GUP-MIG-DEC-2026-0126-r01.validation.json"),
    })
    sources.update(p.relative_to(ROOT) for p in (ROOT / AUDIT).iterdir() if p.is_file())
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
    with TemporaryDirectory(prefix="sd136-") as temp:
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
