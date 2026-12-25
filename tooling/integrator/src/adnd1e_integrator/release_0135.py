"""Bounded DEC-2026-0135 release. Run as a module, defaulting to isolated verification."""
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
from adnd1e_builder import shadowdark_0135 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .canonical import CanonicalGraph, CanonicalPaths, Registry, read_csv_rows
from .checksums import checksum_file, checksum_bytes
from .integrate import verify_bundle
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

ROOT = plan.ROOT
BASE = "b7e1baac1ae98b7da11c5fe7643710ae2a367dca"
HEAD = "6ab8b3b76cdbd643337ce4278787b157f8f3f8ca"
BRANCH = "rotation/shadowdark-d06-cs2-weapons"
BID = f"APPROVED-{plan.GID}-r01"
PIN = "sha256:832ca6d1c16ceae7b2650c1f41fe0928c5db6bd0586f643dee3f3f1123e3e9c5"
REV_ID = f"REV-{plan.GID}-r01"
REV_PIN = "sha256:a0f098ff1bf821893ba0021e0dc6f78cdc3a62f3cfbf88aeb88b49e52df749be"
ART = plan.ART
AUDIT = ART / f"reviews/{REV_ID}.evidence"
SCOPE = ART / "evidence/ESC-2026-12-25T03.39.08.883Z/scope.txt"
SELF = Path(__file__).relative_to(ROOT)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def guard():
    require(
        git("branch", "--show-current") == BRANCH
        and git("rev-parse", "HEAD") == HEAD
        and git("rev-parse", "main") == git("merge-base", "main", "HEAD") == BASE
        and git("status", "--porcelain") == f"?? {SELF}",
        "Branch or working tree drift",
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
    require(len(r["row_decisions"]) == 16, "Expected 16 approved row decisions")
    expected_refs = [u["ref"] for u in projection["operations"]["updates"]] + [
        x["ref"] for x in projection["operations"]["additions"]
    ]
    for idx, (ref, vote) in enumerate(zip(expected_refs, r["row_decisions"], strict=True), 1):
        require(
            vote["disposition"] == "approved"
            and vote["csv_row"] == idx
            and vote["ref"] == ref
            and vote["source_ref"] == plan.TARGET_PID
            and vote["page"] == "17"
            and vote["section"] == "NEW WEAPONS TABLE",
            vote,
        )
    return b, r, projection


def hashes(projection):
    return projection["projected_files"]


def rebuild():
    """Apply the 9 reviewed CS2 heading CAS updates and 7 additions and rebuild derived artifacts in a disposable checkout."""
    require(ROOT.parent.name.startswith("sd135-"), "Expected isolated rehearsal checkout")
    projection = json.loads((ROOT / plan.PROJECTION).read_bytes())
    approved = load_mapping(ROOT / ART / f"approved/{BID}.yaml")
    doc = load_mapping(ROOT / plan.DEC)
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    _, old_ev = retrieval.verified_snapshot()
    rows = read_csv_rows(ROOT / ART / f"approved/{BID}.edges.csv")
    graph.edges = plan.replay(graph.edges, projection["operations"], approved["operation_index"], rows)
    deltas = plan.rebuild(graph, registry, doc)
    require(deltas == projection["affected_endpoints"], "Endpoint degree delta drift")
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

    # Verify all 15 nonempty book combinations & 5 reprint paths on live state
    doc = load_mapping(root / plan.DEC)
    edges = read_csv_rows(root / SD / "canonical/edges_master.csv")
    evidence = [
        json.loads(l)
        for l in (root / SD / "cross-book/assertion_evidence.jsonl").read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    require(len(edges) == 1998 and len(evidence) == 269, (len(edges), len(evidence)))
    plan._verify_book_scopes_and_reprints(root, edges, evidence, doc)

    # Repeat mechanical_audit.py --check on REV-GUP-MIG-DEC-2026-0135-r01-r01.evidence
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

    # Post-integration regression checks (including non-git 1.10 historical replay in test_shadowdark_0133!)
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest",
         "tooling.tests.test_shadowdark_0126",
         "tooling.tests.test_shadowdark_0133",
         "tooling.tests.test_shadowdark_0135",
         "tooling.tests.test_shadowdark_remediation"],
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
            reason="DEC-2026-0135 integrated",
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
        rows_applied=16,
        operations=dict(additions=7, updates=9, pending_additions=0, node_registrations=0),
        components=b.component_records(ROOT) + [b.manifest["components"][1]],
    )
    counts = dict(
        before=prior["counts"]["after"],
        after=dict(edges=1998, nodes=764, registry=1059),
        edges_added=7,
        edges_updated=9,
        nodes_added=0,
        registry_added=0,
        assertion_evidence_before=269,
        assertion_evidence_after=269,
    )
    checks = [
        "Constitution 1.11, both 1.11 graph schemas, and isolated historical replay of SD 1.8 and CS1-CS3 1.9 (1,162 passages)",
        "9 CS2 p. 17 section-only CAS updates preserving all 1,991 prior assertion IDs and eliminating final 9 corpus exact_page_entity_match links",
        "7 CS2 p. 17 direct mechanical dependency additions (1,991 -> 1,998 assertions, 0 new nodes, exact 12 endpoint degree deltas)",
        "269 assertion_evidence.jsonl records preserved byte-for-byte except snapshot_sha256 rebinding",
        "124 findings reconciled, 39 removal paths, 5 Core reprint paths verified across all 15 nonempty book selections",
        "CS2 136 exact_page_section + 83 exact_page_embedded = 219 (0 defects), importer preflight 1,998/764/269, and regressions",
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
        book_scope_and_reprint_verification=projection["book_scope_and_reprint_verification"],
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
    main = dict(
        **scope,
        id=iid,
        integrated_at_utc=stamp,
        tool=dict(name="adnd1e-integrator.release_0135", version="1.0.0", checksum=checksum_file(ROOT / SELF)),
        schema_versions=prior["schema_versions"],
        approved_bundles=[bundle],
        release=release,
        architect_decisions=[plan.KEY],
        counts=counts,
        canonical_files=files,
        registry_changes=dict(
            nodes_added=[],
            derived_columns_resynced=len(projection["affected_endpoints"]),
        ),
        derived_rebuild=dict(
            nodes_changed=len(projection["affected_endpoints"]),
            graph_json_rebuilt=True,
            assertion_evidence_records=269,
        ),
        edges_added=[
            dict(
                assertion_id=x["ref"],
                source_line=x["source_line"],
                source_id=x["row"]["source_id"],
                edge_type=x["row"]["edge_type"],
                target_id=x["row"]["target_id"],
                aspect=x["row"]["aspect"],
                condition=x["row"]["condition"],
                polarity=x["row"]["polarity"],
                polarity_basis=x["row"]["polarity_basis"],
            )
            for x in projection["operations"]["additions"]
        ],
        edges_updated=[
            dict(
                canonical_row=u["canonical_row"],
                assertion_id=u["ref"],
                source_id=u["after"]["source_id"],
                target_id=u["after"]["target_id"],
                page=u["after"]["page"],
                section_before=u["before"]["section"],
                section_after=u["after"]["section"],
                target_passage_id=u["target_passage_id"],
                projected_link_status=u["projected_link_status"],
            )
            for u in projection["operations"]["updates"]
        ],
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
        inputs=projection["inputs"],
        outputs=hashes(projection),
        findings=[],
        rehearsals=2,
        rollback="failure after rebuild and record publication restored all inputs",
        mechanical_audit=json.loads((ROOT / AUDIT / "check.json").read_bytes()),
        removal_tests=projection["expected_removal_tests"],
        book_scope_and_reprint_verification=projection["book_scope_and_reprint_verification"],
    )
    summary = f"""# {iid} — DEC-2026-0135

Adopted Constitution 1.11 closed equipment-category classifications (`item_weapon`, `item_armor`,
`item_gear`, `item_magic_item`), applied 9 CS2 p. 17 section-only compare-and-swap citation repairs
(`WEAPONS` -> `NEW WEAPONS TABLE`), and added 7 direct mechanical dependencies on CS2 p. 17
(`NEW WEAPONS TABLE`) using existing canonical nodes.

- **Canonical assertions:** 1,991 -> 1,998 (1,982 untouched byte-for-byte; 9 CS2 section CAS updates preserving all 1,991 prior IDs; 7 new CS2 direct additions).
- **Nodes & registry:** 764 canonical nodes and 1,059 registry rows (0 added/retired; exact 12 endpoint degree updates).
- **CS2 links:** `exact_page_entity_match` 9 -> 0 (`exact_page_section` 120 -> 136, `exact_page_embedded` 83 unchanged; corpus `exact_page_entity_match` = **0**, 0 defects across all 4 books).
- **Assertion evidence:** 269 records preserved with only `snapshot_sha256` rebound.
- **Mechanical coverage:** 124 findings reconciled, 39 removal paths, and all 5 Core reprint paths verified across all 15 nonempty book selections.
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
                [sys.executable, "-B", "-c", "from adnd1e_integrator.release_0135 import rebuild; rebuild()"],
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
        Path("local-rag/build_database.py"),
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0133.py"),
        Path("tooling/builder/src/adnd1e_builder/shadowdark_0135.py"),
        Path("tooling/tests/test_shadowdark_0126.py"),
        Path("tooling/tests/test_shadowdark_0133.py"),
        Path("tooling/tests/test_shadowdark_0135.py"),
        Path("tooling/tests/test_shadowdark_remediation.py"),
        Path("build/reports/GUP-MIG-DEC-2026-0126-r01.validation.json"),
    })
    sources.update(p.relative_to(ROOT) for p in (ROOT / AUDIT).iterdir() if p.is_file())
    sources.update(map(Path, json.loads((ROOT / plan.PROJECTION).read_bytes())["inputs"]))
    sources.update(p.relative_to(ROOT) for p in (ROOT / SD / "manifests").glob("INT-*.json"))
    sources.update(p.relative_to(ROOT) for p in (ROOT / "schemas").rglob("*.json"))
    sources.update(p.relative_to(ROOT) for p in (ROOT / "tooling/reviewer/tests").glob("*.py"))
    # Include all 4 book book.yaml & jsonl/candidates & jsonl/validations for historical release replay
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
    with TemporaryDirectory(prefix="sd135-") as temp:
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
