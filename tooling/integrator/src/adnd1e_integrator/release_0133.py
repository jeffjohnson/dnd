"""Bounded DEC-2026-0133 + DEC-2026-0134 release. Run as a module, defaulting to isolated verification."""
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
from adnd1e_builder import shadowdark_0133 as plan
from shadowdark import retrieval
from shadowdark.jsonl.link_edges import link_book_edges
from .canonical import CanonicalGraph, CanonicalPaths, Registry, read_csv_rows
from .checksums import checksum_file, checksum_bytes
from .integrate import verify_bundle
from .release_cleanup import DATA, BOOKS, SD, inputs, next_integration_id, ready_queue, require
from .snapshot import Transaction

ROOT = plan.ROOT
BASE = "7ed07d3053e2929d8e7ed5707c277cd2fb67f6f7"
HEAD = "38cd7b671c61aeb5f29e45a72fc21622789d886d"
BRANCH = "rotation/shadowdark-d05-cs1-headings"
BID = f"APPROVED-{plan.GID}-r02"
PIN = "sha256:5dec8896ef18f3c3a64323cd1e946d3e6281559a2889ead87e1e21833b338d4b"
REV_ID = f"REV-{plan.GID}-r02"
REV_PIN = "sha256:dab42fbb7d1512e00f5dd1d206ce34859fb594e265e76840190c87406ac84983"
REJECTION = SD / "reports/INT-20261224-003.rejected.json"
REJECTION_PIN = "sha256:162e3970fcd8ebdb6a133b8228aa37854f15e898515822a3a4ad07d6cbe90c26"
ART = plan.ART
AUDIT = ART / f"reviews/REV-{plan.GID}-r01.evidence"
SCOPE = ART / "evidence/ESC-2026-12-25T00.16.20.347Z/scope.txt"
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
    require(not v.blocking_failures, v.blocking_failures)
    a = b.manifest
    r = load_mapping(b.review_path)
    approvals = a["approves"]
    require(
        approvals["review_id"] == REV_ID
        and approvals["review_checksum"] == REV_PIN
        and approvals["gup_id"] == plan.GID
        and a["authority"] == [plan.KEY, plan.KEY_SUPP]
        and a["constitution_version"] == "1.10"
        and a["supersedes"] == f"APPROVED-{plan.GID}-r01"
        and r["overall_disposition"] == "approved"
        and r["approval_ready"] is True
        and r["id"] == REV_ID
        and r["supersedes"] == f"REV-{plan.GID}-r01"
        and r["integration_rejection"] == dict(id="INT-20261224-003", path=str(REJECTION), checksum=REJECTION_PIN)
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
        str(REJECTION): REJECTION_PIN,
        str(plan.DEC): plan.PIN,
        str(plan.DEC_SUPP): plan.PIN_SUPP,
    })
    verify_inputs(ROOT, pins)
    plan.verify_historical_releases(ROOT)

    for file, kind in (
        (b.manifest_path, "approved-bundle"),
        (b.review_path, "review"),
        (ROOT / plan.DEC, "architect-decision"),
        (ROOT / plan.DEC_SUPP, "architect-decision"),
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

    projection = plan.project(revision=2)
    report = json.loads((ROOT / plan.REPORT).read_bytes())
    files = plan.outputs(projection, report["test_result"], revision=2)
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
    require(len(r["row_decisions"]) == 46, "Expected 46 approved row decisions")
    for op, vote in zip(projection["operations"]["updates"], r["row_decisions"], strict=True):
        require(
            vote["disposition"] == "approved"
            and vote["ref"] == op["ref"]
            and vote["source_ref"] == op["target_passage_id"]
            and vote["page"] == op["after"]["page"]
            and vote["section"] == op["after"]["section"],
            vote,
        )
    return b, r, projection


def hashes(projection):
    return projection["projected_files"]


def rebuild():
    """Apply the 46 reviewed CS1 Witch heading CAS updates and rebuild links + 269 evidence in a disposable checkout."""
    require(ROOT.parent.name.startswith("sd133-"), "Expected isolated rehearsal checkout")
    projection = json.loads((ROOT / plan.PROJECTION).read_bytes())
    approved = load_mapping(ROOT / ART / f"approved/{BID}.yaml")
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    rows = read_csv_rows(ROOT / ART / f"approved/{BID}.edges.csv")
    graph.edges = plan.replay(graph.edges, projection["operations"], approved["operation_index"], rows)
    plan.rebuild(graph, registry)
    registry.save(paths.registry)
    graph.save(paths)
    for book in BOOKS:
        folder = ROOT / "books/shadowdark" / book
        dest = folder / "jsonl"
        link_book_edges(
            book, paths.edges, dest / "passages.jsonl", dest / "edge_passage_links.jsonl",
            dest / "edge_link_report.json", source_dir=folder / "packets/incoming",
        )
    # Prospective mode during isolated staged rebuild prior to manifest publication.
    edges, shared = retrieval._snapshot(
        include_shared_duration=True,
        require_post_split=True,
        include_supplement_spell_lists=True,
    )
    require(edges == graph.edges and len(shared) == 269, f"Expected 269 staged evidence records, got {len(shared)}")
    require(shared[0]["snapshot_sha256"] == projection["projected_publication"], "Evidence snapshot mismatch")
    retrieval.EVIDENCE.write_bytes(retrieval._serialize(shared).encode())
    verify_inputs(ROOT, hashes(projection))


def _verify_live_book_scopes(root, edges, evidence):
    """Verify enabled/disabled book behavior across all 15 nonempty combinations on live integrated state."""
    all_passages = []
    links_list = []
    for code in retrieval.BOOKS:
        folder = root / "books/shadowdark" / code.lower() / "jsonl"
        all_passages.extend(json.loads(l) for l in (folder / "passages.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
        links_list.extend(json.loads(l) for l in (folder / "edge_passage_links.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())
    support_only = [r for r in evidence if r["role"] == "support"]
    combos = [
        combo
        for size in range(1, len(retrieval.BOOKS) + 1)
        for combo in itertools.combinations(retrieval.BOOKS, size)
    ]
    require(len(combos) == 15, "Expected 15 book combinations")
    for combo in combos:
        enabled = set(combo)
        ca = retrieval.lookup_tier(evidence, "spell_cauldron", combo)
        ch = retrieval.lookup_tier(evidence, "spell_chant", combo)
        sh = retrieval.lookup_tier(evidence, "spell_shapechange", combo)
        dur = retrieval.lookup_duration(evidence, "spell_scrying", combo)
        require((ca is not None and ca["tier"] == 1) == ("CS1" in enabled), combo)
        require((ch is not None and ch["tier"] == 1) == ("CS3" in enabled), combo)
        require((sh is not None and sh["tier"] == 5) == bool(enabled & {"SD", "CS1"}), combo)
        require((dur is not None) == bool(enabled & {"SD", "CS1"}), combo)
        sc_ca = retrieval.scoped_node_evidence(edges, links_list, support_only, all_passages, "spell_cauldron", combo, edge_types=("CLASSIFIED_AS",))
        sc_ch = retrieval.scoped_node_evidence(edges, links_list, support_only, all_passages, "spell_chant", combo, edge_types=("CLASSIFIED_AS",))
        require(("shadowdark:CS1:magic:witch-spell-list:tier-1" in sc_ca["passages"]) == ("CS1" in enabled), combo)
        require(("shadowdark:CS3:magic:seer-spell-list:tier-1" in sc_ch["passages"]) == ("CS3" in enabled), combo)


def verify_state(root, iid, projection):
    verify_inputs(root, hashes(projection))
    # Default live retrieval check (no prospective override — must auto-activate via DEC-2026-0134 in manifest!).
    ev_out = subprocess.check_output(
        [sys.executable, "-B", "tooling/common/shadowdark/retrieval.py", "check"],
        cwd=root, text=True,
    ).strip()
    require(ev_out.startswith("OK: 269 evidence records"), f"Unexpected live retrieval check: {ev_out}")

    # Verify all 15 nonempty book scopes in-process against root's live files
    edges = read_csv_rows(root / SD / "canonical/edges_master.csv")
    evidence = [json.loads(l) for l in (root / SD / "cross-book/assertion_evidence.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    require(len(edges) == 1991 and len(evidence) == 269, (len(edges), len(evidence)))
    _verify_live_book_scopes(root, edges, evidence)

    # Repeat mechanical_audit.py --check on all 132 direct removal paths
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
    require(not result["findings"] and result["edges"] == 1991 and result["nodes"] == 764, result)

    # local-rag importer preflight against integrated manifest (must show 269 EVIDENCE, 0 defects/warnings)
    preflight = json.loads(subprocess.check_output(
        [ROOT / "local-rag/.venv/bin/python", "-B", "local-rag/build_database.py", "preflight"],
        cwd=root,
    ))
    require(
        preflight["integration"] == iid
        and preflight["counts"]["Assertion"] == 1991
        and preflight["counts"]["Entity"] == 764
        and preflight["counts"]["EVIDENCE"] == 269
        and not preflight["citation_defects"]
        and not preflight["semantic_warnings"],
        preflight,
    )

    # Post-integration regression checks
    subprocess.run(
        [sys.executable, "-B", "-m", "unittest",
         "tooling.tests.test_shadowdark_0126",
         "tooling.tests.test_shadowdark_0133",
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
        constitution_version="1.10",
        revision=1,
        supersedes=None,
        integration_id=iid,
        handoff=dict(
            next_role="none",
            readiness="terminal",
            reason="DEC-2026-0133 and DEC-2026-0134 integrated",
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
        rows_applied=46,
        operations=dict(additions=0, updates=46, pending_additions=0, node_registrations=0),
        components=b.component_records(ROOT) + [b.manifest["components"][1]],
    )
    counts = dict(
        before=prior["counts"]["after"],
        after=dict(edges=1991, nodes=764, registry=1059),
        edges_added=0,
        edges_updated=46,
        nodes_added=0,
        registry_added=0,
        assertion_evidence_before=45,
        assertion_evidence_after=269,
    )
    checks = [
        "Constitution 1.10, schemas, and isolated historical replay of SD 1.8 and CS1-CS3 1.9 (1,162 passages)",
        "46 CS1 Witch section-only CAS updates preserving all 1,991 assertion IDs and 1,945 unchanged rows byte-for-byte",
        "269 paired assertion_evidence records (45 prior + 224 CS1/CS3 description+list pairs matching missing_support.json 112/112)",
        "132 direct removal paths, 208 reconciled findings across 10 spell-list passages, zero citation failures",
        "15 nonempty book combinations verified for lookup_tier, lookup_duration, and scoped_node_evidence",
        "live retrieval auto-activation via DEC-2026-0134, 4-book links (CS1 exact_page_entity_match 46 -> 0), importer preflight, and regressions",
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
        mechanical_coverage_check=projection["mechanical_audit_reconciliation"],
        supplement_spell_list_verification=projection["supplement_spell_list_verification"],
        deferred_to_analyst=[],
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
        tool=dict(name="adnd1e-integrator.release_0133", version="1.0.0", checksum=checksum_file(ROOT / SELF)),
        schema_versions=prior["schema_versions"],
        approved_bundles=[bundle],
        release=release,
        architect_decisions=[plan.KEY, plan.KEY_SUPP],
        counts=counts,
        canonical_files=files,
        registry_changes=dict(nodes_added=[]),
        derived_rebuild=dict(nodes_changed=0, graph_json_rebuilt=True, assertion_evidence_records=269),
        edges_added=[],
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
        supplement_spell_list_verification=projection["supplement_spell_list_verification"],
    )
    summary = f"""# {iid} — DEC-2026-0133 & DEC-2026-0134

Adopted Constitution 1.10 closed spellcasting-class classifications (`class_wizard`, `class_priest`,
`class_witch`, `class_seer`), applied 46 CS1 Witch section-only compare-and-swap citation repairs
(`WITCH SPELLS` -> `WITCH SPELL LIST` on pp. 24-25 and exact spell headings on pp. 26-38), and
rebuilt `assertion_evidence.jsonl` from 45 to 269 paired records under `DEC-2026-0134`.

- **Canonical assertions:** 1,991 unchanged (1,945 untouched byte-for-byte; 46 CS1 section-only updates preserving all 1,991 assertion IDs; 20 CS3 Seer rows untouched).
- **Nodes & registry:** 764 canonical nodes and 1,059 registry rows unchanged byte-for-byte.
- **CS1 links:** `exact_page_entity_match` 46 -> 0 (`exact_page_section` 113 -> 151, `exact_page_embedded` 25 -> 33, 0 defects across all 4 books).
- **Assertion evidence:** 45 -> 269 records (all 45 prior SD+CS1 records preserved + 224 paired CS1/CS3 description+list records matching all 112 `missing_support.json` pairs).
- **Mechanical coverage:** 132/132 direct removal paths and 208 findings reconciled across all 10 Witch & Seer spell-list passages.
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
                [sys.executable, "-B", "-c", "from adnd1e_integrator.release_0133 import rebuild; rebuild()"],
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
        plan.GUP,
        plan.CSV,
        plan.REPORT,
        plan.PROJECTION,
        plan.GUP_R01,
        plan.CSV_R01,
        plan.REPORT_R01,
        plan.PROJECTION_R01,
        plan.REV_PATH,
        REJECTION,
        ART / f"approved/{BID}.yaml",
        ART / f"approved/{BID}.edges.csv",
        ART / f"reviews/{REV_ID}.yaml",
        SCOPE,
        SELF,
        Path("local-rag/build_database.py"),
        Path("tooling/tests/test_shadowdark_0126.py"),
        Path("tooling/tests/test_shadowdark_0133.py"),
        Path("build/reports/GUP-MIG-DEC-2026-0126-r01.validation.json"),
    })
    sources.update(p.relative_to(ROOT) for p in (ROOT / AUDIT).iterdir() if p.is_file())
    sources.update(p.relative_to(ROOT) for p in (ROOT / plan.REV_EV_DIR).iterdir() if p.is_file())
    sources.update(map(Path, json.loads((ROOT / plan.PROJECTION).read_bytes())["inputs"]))
    # Include all existing integrated manifests so _has_integrated_decision sees full history
    sources.update(p.relative_to(ROOT) for p in (ROOT / SD / "manifests").glob("INT-*.json"))
    # Include schemas & reviewer tests needed inside isolated checkout
    sources.update(p.relative_to(ROOT) for p in (ROOT / "schemas").rglob("*.json"))
    sources.update(p.relative_to(ROOT) for p in (ROOT / "tooling/reviewer/tests").glob("*.py"))
    return {str(p): checksum_file(ROOT / p) for p in sources}


def release(apply):
    pins = inventory()
    batch = admit()
    print("Admission passed", flush=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    iid = next_integration_id(ROOT / SD / "manifests", date.today().strftime("%Y%m%d"), ROOT / SD / "reports")
    expected = None
    with TemporaryDirectory(prefix="sd133-") as temp:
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
