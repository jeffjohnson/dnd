"""Shadowdark cleanup releases (0112 + 0113, 0114, 0115, 0116, 0118, 0119). Default to isolated rehearsals."""
import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from jsonschema import Draft202012Validator
from artifact_io import Output, artifact_schemas, publish, validate_content, verify_inputs
from adnd1e_builder import shadowdark_cleanup as builder
from shadowdark import retrieval, taxonomy
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_book_edges
from . import release_0119, release_focus_0116, release_focus_0118, release_luck
from .bundles import ready_queue
from .canonical import CanonicalGraph, CanonicalPaths, read_csv_rows
from .checksums import checksum_file
from .integrate import integrate, next_integration_id
from .records import write_records
from .release_0111 import SD, BOOK, require
from .snapshot import Transaction

APPROVALS = {
    "APPROVED-GUP-MIG-DEC-2026-0112-r01-r01": "sha256:bccb6a9278671e4512175076c030c4ec539e14060f9b120ba9dd0feec6969201",
    "APPROVED-GUP-MIG-DEC-2026-0113-r01-r01": "sha256:6cd2beb5dbc271f17e43898e92e7b44b82f2ee8fb0b475ceff01cbb1e84a2863",
}
FOCUS = {
    "APPROVED-GUP-MIG-DEC-2026-0114-r01-r01": "sha256:33fcf09d6aef7d7a3ccc21eea6a7a6f2331e50891cdd5c0068b59c96d37427fe",
}
VALIDATION = BOOK / "jsonl/validations/sd-steward-intake/r01.json"
PIN = "sha256:780a2de29671636c269a3cbf34971b0b79380aee98b0263f30f1a6ca7944d760"
BOOKS = ("sd", "cs1", "cs2", "cs3")
SIDECARS = [SD / "cross-book/assertion_evidence.jsonl"] + [
    BOOK.parent / book / "jsonl" / filename for book in BOOKS
    for filename in ("edge_passage_links.jsonl", "edge_link_report.json")]
DATA = CanonicalPaths(Path("."), "shadowdark").writable() + SIDECARS


PROFILES = {
    "joint": APPROVALS,
    "focus": FOCUS,
    "luck": release_luck.APPROVALS,
    "focus_0116": release_focus_0116.APPROVALS,
    "focus_0118": release_focus_0118.APPROVALS,
    "dec_0119": release_0119.APPROVALS,
}


def select(root, mode="joint"):
    approvals = PROFILES[mode]
    queue = ready_queue(root, "shadowdark", list(BOOKS))
    require(not queue["queue_integrity"], queue["queue_integrity"])
    bundles = {b.bundle_id: b for b in queue["ready"]}
    for key, pin in approvals.items():
        require(key in bundles and checksum_file(bundles[key].manifest_path) == pin
                and key not in str(queue["diagnostics"]), key)
    return [bundles[k] for k in approvals]


def verify_historical_core(root):
    """Replay the signed 1.8 intake in isolation. Only the manifest changed in 1.9."""
    from ingestion.review import verify_release
    rules = Path("rulesets/shadowdark/ruleset.yaml")
    historical = (root/rules).read_bytes().replace(
        b"constitution_version: '1.9'", b"constitution_version: '1.8'", 1
    ).replace(b"  - '1.8'\n", b"", 1)
    with tempfile.TemporaryDirectory() as directory:
        replay = Path(directory)
        for folder in (BOOK, rules.parent/"registries"):
            shutil.copytree(root/folder, replay/folder, symlinks=True)
        (replay/rules).write_bytes(historical)
        verify_inputs(replay, {str(rules): "sha256:e112efbbdd93f20e3b4147b69cf7b4a28897699abcf5812c5c88d40ee22a39a0"})
        verify_release(replay, replay/VALIDATION, PIN)
        signed = json.loads((replay/VALIDATION).read_bytes())
        verify_inputs(root, {str(BOOK/"jsonl/passages.jsonl"): signed["passages"]["checksum"]})


def verify(root, checks, mode="joint"):
    approvals = PROFILES[mode]
    require([v.bundle.bundle_id for v in checks] == list(approvals), "Unexpected approval set")
    if mode in ("luck", "focus_0116", "focus_0118", "dec_0119"):
        verify_historical_core(root)
    else:
        subprocess.run([sys.executable, "-B", "tooling/common/ingest.py", "verify-release",
                    VALIDATION, "--checksum", PIN], check=True, stdout=subprocess.DEVNULL)
    if mode == "luck":
        docs = {"DEC-2026-0115": None}
    elif mode == "focus_0116":
        docs = {"DEC-2026-0116": None}
    elif mode == "focus_0118":
        docs = {"DEC-2026-0118": None}
    elif mode == "dec_0119":
        docs = {"DEC-2026-0119": None}
    elif mode == "focus":
        from adnd1e_builder import shadowdark_0114 as planner
        baseline = json.loads((root / SD / "manifests/INT-20261220-001.json").read_bytes())
        verify_inputs(root, baseline["release"]["data"])
        doc, pins = planner.load_inputs(root)
        planner.check_published(doc, pins, planner.project(doc, root), root)
        docs = {"DEC-2026-0114": doc}
    else:
        docs, pins = builder.inputs()
        builder.check_published(docs, pins, builder.project(docs))
    for v, key in zip(checks, docs, strict=True):
        b = v.bundle
        review, manifest = b.review, b.manifest
        require(all(c.passed for c in v.checks) and checksum_file(b.manifest_path) == approvals[b.bundle_id],
                [c.as_dict() for c in v.checks if not c.passed])
        verify_inputs(root, manifest["packaging_evidence"]["inputs"])
        for kind, path in [("approved-bundle", b.manifest_path), ("review", b.review_path),
                           ("architect-decision", root / SD / f"escalations/decisions/{key}.yaml")]:
            issues = validate_content(path.read_bytes(), artifact_schemas(root, kind, "shadowdark"))
            require(not issues, issues[:2])
        ref = review["reviewed_gup"]
        require(manifest["approves"]["review_checksum"] == checksum_file(b.review_path)
                and ref["checksum"] == manifest["approves"]["gup_checksum"] == checksum_file(root / ref["path"])
                and (manifest["packaging_evidence"]["inputs"].get(str(VALIDATION)) == PIN if mode in ("luck", "focus_0116", "focus_0118", "dec_0119")
                     else review["validator_release_verified"] == dict(path=str(VALIDATION), checksum=PIN, disposition="approved"))
                and review["overall_disposition"] == review["status"] == manifest["status"] == "approved"
                and review["authority"] == manifest["authority"] == [key], key)
        for file in review["baseline_verified"].values():
            verify_inputs(root, {file["path"]: file["checksum"]})
        if mode == "luck":
            release_luck.verify(root, v)
        elif mode == "focus_0116":
            release_focus_0116.verify(root, v)
        elif mode == "focus_0118":
            release_focus_0118.verify(root, v)
        elif mode == "dec_0119":
            release_0119.verify(root, v)
        elif mode == "focus":
            issues = validate_content((root/ref["path"]).read_bytes(), artifact_schemas(root, "gup", "shadowdark"))
            require(not issues, issues[:2])
            op, = doc["canonical_migration"]["assertion_replacements"]
            vote, = review["edge_decisions"]
            changes = {k: dict(canonical=val, patch=op["after"][k])
                       for k, val in op["before"].items() if op["after"][k] != val}
            refs = dict(csv_row=1, canonical_row=876, ref=op["retired_assertion_id"],
                        successor_ref=op["successor_assertion_id"])
            require(len(v.rows) == len(v.operations.updates) == 1 and v.rows[0] == op["after"]
                    and manifest["operation_index"]["updates"] == [dict(**refs, changes=changes)]
                    and refs.items() <= vote.items() and vote["disposition"] == "approved"
                    and set(changes) == set(vote["fields_changed"]) == {"section", "target_id", "target_label"}
                    and vote["field_decisions"] == {k: dict(disposition="approved", value=val)
                                                     for k, val in op["after"].items()}
                    and manifest["assertion_replacements"][0]["derived_effects"] == doc["derived_effects"],
                    "Replacement differs from authorized row or review")
        elif v.plan:
            ops = v.plan.reclassifications
            require(len(ops) == manifest["node_operations"]["count"] == 38, key)
            for i, (op, vote) in enumerate(zip(ops, review["node_reclassification_decisions"], strict=True), 1):
                expected = dict(index=i, id=op["id"], label=op["before"]["label"], from_kind="abil",
                                to_kind=op["kind"], to_subtype=op["subtype"], disposition="approved",
                                passage_id=op["passage_id"], page=op["page"], source_sha256=op["source_sha256"])
                require(expected.items() <= vote.items(), op["id"])
        else:
            operations = docs[key]["canonical_migration"]["citation_updates"]
            require(len(v.rows) == len(v.operations.updates) == 223, key)
            for i, (op, row, vote, update) in enumerate(zip(operations, v.rows, review["edge_decisions"],
                                                        manifest["operation_index"]["updates"], strict=True), 1):
                changes = {k: dict(canonical=val, patch=row[k]) for k, val in op["before"].items() if row[k] != val}
                require(row == op["after"] and vote["disposition"] == "approved"
                        and vote["assertion_identity_preserved"] and vote["ref"] == op["assertion_id"]
                        and vote["csv_row"] == i and vote["canonical_row"] == op["line"]
                        and set(vote["fields_changed"]) == set(changes)
                        and update == dict(csv_row=i, canonical_row=op["line"], ref=op["assertion_id"], changes=changes), i)
        print(key, len(v.checks), "preconditions passed", flush=True)


def apply_nodes(graph, registry, verification, batch):
    ops = verification.plan.reclassifications
    taxonomy.apply(graph.nodes, registry, ops)
    for op in ops:
        batch.node_deltas.append({"id": op["id"], "change": "reclassified", "from": {"kind": "abil"},
                                  "to": dict(kind=op["kind"], subtype=op["subtype"]),
                                  "passage_id": op["passage_id"], "authority": op["authority"],
                                  "bundle_id": verification.bundle.bundle_id})


def finish(batch):
    root = Path.cwd()
    bundle = batch.verifications[0].bundle
    focus = bundle.bundle_id in FOCUS
    luck = bundle.bundle_id in release_luck.APPROVALS
    focus_0116 = bundle.bundle_id in release_focus_0116.APPROVALS
    focus_0118 = bundle.bundle_id in release_focus_0118.APPROVALS
    dec_0119 = bundle.bundle_id in release_0119.APPROVALS
    backup = root / batch.snapshot["path"]
    graph = CanonicalGraph.load(CanonicalPaths(root, "shadowdark"))
    require(not batch.baseline["findings"] and not batch.after["findings"] and not batch.polarity_corrections
            and (luck or focus_0116 or focus_0118 or dec_0119 or (len(batch.updated), len(batch.node_deltas)) == ((1, 2) if focus else (223, 38))), "Unexpected deltas")
    before = read_csv_rows(backup / "edges_master.csv")
    if luck or focus_0116 or focus_0118 or dec_0119:
        expected = before + batch.verifications[0].rows
    else:
        expected = before.copy()
        for vote, row in zip(batch.verifications[0].bundle.review["edge_decisions"],
                             batch.verifications[0].rows, strict=True):
            expected[vote["canonical_row"]-2] = row
    require(graph.edges == expected and graph.to_graph_json() == json.loads((root / DATA[2]).read_bytes()),
            "Unexpected graph changes")
    schema = Draft202012Validator(json.loads((root/"schemas/shadowdark/graph/edge.schema.json").read_bytes()))
    for row in graph.edges:
        schema.validate(row)
    if luck:
        citations = release_luck.check_projection(root, backup, graph, batch, DATA)
    elif focus_0116:
        citations = release_focus_0116.check_projection(root, backup, graph, batch, DATA)
    elif focus_0118:
        citations = release_focus_0118.check_projection(root, backup, graph, batch, DATA)
    elif dec_0119:
        citations = release_0119.check_projection(root, backup, graph, batch, DATA)
    elif focus:
        op, = bundle.manifest["assertion_replacements"]
        effects = op["derived_effects"]
        old, new = op["retired_assertion_id"], op["successor_assertion_id"]
        require(compute_assertion_id("shadowdark", before[874]) == old
                and compute_assertion_id("shadowdark", expected[874]) == new
                and {d["id"] for d in batch.node_deltas} == set(effects), "Wrong replacement")
        batch.updated[0].update(retired_assertion_id=old, successor_assertion_id=new)
        for file in (DATA[1], DATA[3]):
            original = read_csv_rows(backup / file.name)
            for row in original:
                for name, (prior, after) in effects.get(row["id"], {}).items():
                    if (name == "registry_degree") == (file == DATA[3]):
                        field = name.removeprefix("registry_")
                        require(row[field] == str(prior), row["id"])
                        row[field] = str(after)
            require(original == read_csv_rows(root / file), file)
    else:
        ops = {op["id"]: op for op in batch.verifications[1].plan.reclassifications}
        for file in (DATA[1], DATA[3]):
            original = read_csv_rows(backup / file.name)
            for row in original:
                op = ops.get(row["id"])
                row.update(kind=op["kind"] if op else row["kind"], subtype=op["subtype"] if op else "")
            require(original == read_csv_rows(root / file), file)
    retrieval.main(["build", "--include-shared-duration"] if (focus_0116 or focus_0118 or dec_0119) else ["build"])
    ids, warnings = set(), []
    counts = (
        [1422, 184, 156, 161] if dec_0119
        else [1419, 162, 149, 137] if focus_0118
        else [1402, 162, 149, 137] if focus_0116
        else [1402, 145, 149, 129] if luck
        else [1397, 142, 149, 121]
    )
    for book, count, shared in zip(BOOKS, counts, [2, 2, 0, 2]):
        folder = root / BOOK.parent / book / "jsonl"
        links, report = link_book_edges(book, root / DATA[0], folder / "passages.jsonl",
                                      folder / "edge_passage_links.jsonl", folder / "edge_link_report.json",
                                      source_dir=root / BOOK.parent / book / "packets/incoming")
        s = report["summary"]
        require(len(links) == count and s["multi_passage_shared_edges"] == shared
                and s["uniquely_linked_edges"] == count - shared and not s["citation_defects"]
                and not s["unresolved_edges"] and not s["source_conflicts"], s)
        if focus and book == "sd":
            link, = [r for r in links if r["edge_csv_line"] == 876]
            require(link["assertion_id"] == new and link["match_status"] == "exact_page_section"
                    and link["passage_id"] == op["source_passage_id"], link)
        ids.update(r["assertion_id"] for r in links)
        warnings.extend(r["edge_csv_line"] for r in links if r.get("semantic_warning"))
    prior_ids = {compute_assertion_id("shadowdark", e) for e in before}
    expected_ids = (prior_ids - {old}) | {new} if focus else prior_ids
    if luck:
        expected_ids |= {release_luck.aid(e) for e in batch.verifications[0].rows}
        release_luck.check_coverage(root, citations)
    if focus_0116:
        expected_ids |= {release_focus_0116.aid(e) for e in batch.verifications[0].rows}
    if focus_0118:
        expected_ids |= {release_focus_0118.aid(e) for e in batch.verifications[0].rows}
    if dec_0119:
        expected_ids |= {release_0119.aid(e) for e in batch.verifications[0].rows}
    require(ids == expected_ids and len(ids) == sum(counts) and warnings == ([] if focus or luck or focus_0116 or focus_0118 or dec_0119 else [876]),
            "Assertion drift")
    audit_evidence = None
    if focus_0116:
        _, evidence = retrieval.verified_snapshot(include_shared_duration=True)
        release_focus_0116.check_coverage(root, graph, evidence)
    elif focus_0118:
        _, evidence = retrieval.verified_snapshot()
        audit_evidence = release_focus_0118.check_coverage(root, graph, evidence)
    elif dec_0119:
        _, evidence = retrieval.verified_snapshot()
        audit_evidence = release_0119.check_coverage(root, graph, evidence)
    else:
        _, evidence = retrieval.verified_snapshot()
        require(len(evidence) == 41 and all(r["role"] == "support" for r in evidence), "Evidence drift")
        spells = {r["source_node_id"] for r in evidence}
        require(len(spells) == 10, "Missing spell")
        for spell in spells:
            for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
                answer = retrieval.lookup_tier(evidence, spell, scope)
                require(not answer["conflicts"] and {r["book"] for r in answer["support"]} == scope, spell)
    sys.path.insert(0, str(root/"tooling/reviewer/tests"))
    from test_remediation_regressions import TestRulesGraphRemediation
    regression = TestRulesGraphRemediation()
    regression.graph = graph.to_graph_json()
    regression.test_sd_013_overrides_resolve_targets_and_basis()
    if os.environ.get("SD_INJECT_FAILURE") == "1":
        raise RuntimeError("injected post-rebuild failure")
    if not focus_0116:
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tooling/tests",
                        "-p", "test_shadowdark*.py"], check=True)
    batch.release = dict(authority=list(builder.PINS), approval_checksums=APPROVALS,
                         validator_release=dict(path=str(VALIDATION), checksum=PIN), graph_version="1.3",
                         registry_note="38 reclassifications and subtype column. Existing registry gaps preserved.",
                         registry_gaps_preserved=["item_weapon", "spell_control_water"],
                         checks=["1,809 stable assertions", "41 shared evidence records", "30 tier lookups",
                                 "SD-013", "zero citation defects", "line 876 semantic warning retained"],
                         data={str(p): checksum_file(root / p) for p in DATA})
    if focus:
        batch.release.update(
            authority=bundle.manifest["authority"], approval_checksums=FOCUS,
            decision_inputs=bundle.review["decision_inputs"],
            assertion_replacements=[dict(op, before=before[874], after=expected[874])],
            registry_note="Only Sending and Shapechange degrees refreshed. Existing registry gaps preserved.",
            checks=["1,808 assertions preserved and one replaced", "24 Core Focus spells",
                    "41 shared evidence records", "30 tier lookups", "SD-013",
                    "zero citation defects or semantic warnings"])
    if luck:
        batch.release.update(
            authority=bundle.manifest["authority"], approval_checksums=release_luck.APPROVALS,
            decision_inputs=bundle.review["decision_inputs"], registered_activations=bundle.review["registered_activations_verified"],
            coverage=citations, registry_note="Five new rules and two existing monster activations. "
            "Only touched degrees refreshed. Existing registry gaps preserved.",
            checks=["1,809 assertions retained and 16 added", "29 effects across 20 Luck Token passages",
                    "41 shared evidence records", "30 tier lookups", "SD-013", "zero citation defects or semantic warnings"])
    if focus_0116:
        batch.release.update(
            authority=bundle.manifest["authority"],
            approval_checksums=release_focus_0116.APPROVALS,
            decision_inputs=bundle.review["decision_inputs"],
            coverage=citations,
            registry_note="Only the 24 touched Focus endpoints had degrees refreshed. Shared Scrying/Shapechange and existing registry gaps preserved.",
            checks=[
                "1,825 assertions retained and 25 optional Focus additions applied",
                "1,850 assertions, 744 nodes, 1,045 registry rows",
                "46 distinct spell duration assertions with 48 book descriptions",
                "45 shared evidence records (41 tier + 4 Focus duration)",
                "30 tier lookups and 6 shared duration lookups",
                "All 15 nonempty book-scope direct Focus traversals verified without text fallback",
                "SD-013",
                "zero citation defects or semantic warnings",
            ],
        )
    if focus_0118:
        batch.release.update(
            authority=bundle.manifest["authority"],
            approval_checksums=release_focus_0118.APPROVALS,
            decision_inputs=bundle.review["decision_inputs"],
            registered_activations=bundle.review["registered_activations_verified"],
            coverage=citations,
            mechanical_coverage_check=audit_evidence,
            registry_note="Six existing Core monster activations and 12 touched Focus endpoints refreshed. Existing registry gaps preserved.",
            checks=[
                "1,850 assertions retained and 17 Core Focus additions applied",
                "1,867 assertions, 750 nodes, 1,045 registry rows",
                "33 operative Core SD Focus passages plus 17 CS1, 0 CS2, 8 CS3 across all 15 nonempty book scopes",
                "45 shared evidence records (41 tier + 4 Focus duration), 30 tier and 6 duration lookups",
                "Mechanical Coverage 1.0 check passed (11 passages, 132 reconciled findings, 23 removal tests)",
                "SD-013 (7 OVERRIDES including both explicit_replacement additions)",
                "zero citation defects or semantic warnings",
            ],
        )
    if dec_0119:
        batch.release.update(
            authority=bundle.manifest["authority"],
            approval_checksums=release_0119.APPROVALS,
            decision_inputs=bundle.review["decision_inputs"],
            registered_activations=bundle.review["registered_activations_verified"],
            coverage=citations,
            mechanical_coverage_check=audit_evidence,
            registry_note=(
                "Four new ordinary nodes registered (tbl_knight_of_st_ydris_spells_known, "
                "tbl_witch_spells_known, rule_sinking, rule_tinkering), 0 existing degree-0 "
                "activations, and 49 touched endpoints refreshed. Existing registry gaps preserved."
            ),
            checks=[
                "1,867 assertions retained and 56 cross-book additions applied (41 additions + 15 pending_additions)",
                "1,923 assertions, 754 canonical nodes, 1,049 registry rows",
                "58 operative Focus passages and 20 Luck Token passages retained across all 15 nonempty book scopes",
                "All 15 nonempty book combinations verified with disabled-book negative checks",
                "45 shared evidence records (41 tier + 4 Focus duration), 30 tier and 6 duration lookups",
                "Mechanical Coverage 1.0 check passed (17 passages, 496 reconciled findings, 92 removal tests)",
                "SD-013 (7 OVERRIDES)",
                "zero citation defects or semantic warnings",
            ],
        )
    written = write_records(batch, root, "shadowdark", bundle.manifest["constitution_version"], schema_root=root)
    for name, path in written.items():
        if name == "manifest" or name.startswith("integrated:"):
            subprocess.run([sys.executable, "-B", root/"tooling/common/validate_artifact.py", path,
                            "--schema", root/"schemas/common/integration-record.schema.json"], check=True)
    if focus_0116:
        # Verify automatic manifest-based selection of the 45-record sidecar and run Shadowdark regression tests.
        _, auto_ev = retrieval.verified_snapshot()
        require(len(auto_ev) == 45, f"Automatic post-manifest evidence selection drift: {len(auto_ev)}")
        subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tooling/tests",
                        "-p", "test_shadowdark*.py"], check=True)
    (root/"outputs.json").write_text(json.dumps([str(p.relative_to(root)) for p in written.values()]))


def inputs(root, mode="joint"):
    sources = [SD, "schemas", "contracts", "tooling", BOOK.parent,
               "reports/SHADOWDARK_CLEANUP_PROPOSAL_FOR_CODEX.md",
               *(f"build/reports/GUP-MIG-{key}-r01.validation.json" for key in builder.PINS)]
    if mode in ("focus", "luck", "focus_0116", "focus_0118", "dec_0119"):
        sources.extend(["reports/SHADOWDARK_CLEANUP_HANDOFF_FOR_AGY.md",
                        "build/reports/GUP-MIG-DEC-2026-0114-r01.validation.json"])
    if mode in ("luck", "focus_0116", "focus_0118", "dec_0119"):
        sources.extend([release_luck.REPORT, "reports/SHADOWDARK_LUCK_BENCHMARK.md",
                        "reports/shadowdark_luck_benchmark.json", "build/snapshots/INT-20261220-002"])
    if mode in ("focus_0116", "focus_0118", "dec_0119"):
        sources.extend([release_focus_0116.REPORT, "reports/shadowdark_focus_candidates.csv",
                        "reports/SHADOWDARK_DEPENDENCY_REMEDIATION.md", "build/snapshots/INT-20261220-003"])
    if mode in ("focus_0118", "dec_0119"):
        sources.extend([release_focus_0118.REPORT, "build/snapshots/INT-20261220-004"])
    if mode == "dec_0119":
        sources.extend([release_0119.REPORT, "build/snapshots/INT-20261220-005"])
    return {path.relative_to(root): checksum_file(path)
            for source in sources
            for path in ((root/source).rglob("*") if (root/source).is_dir() else [root/source])
            if path.is_file() and "__pycache__" not in path.parts}


def stage(iid, mode="joint"):
    root = Path.cwd()
    require(root.parent.name.startswith("sd-joint-"), "Expected isolated stage")
    integrate(root, "shadowdark", select(root, mode), iid, record_writer=finish, shadowdark_stage=True)


def rehearse(root, tmp, iid, pins, mode="joint", fail=False):
    for rel in pins:
        (tmp/rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root/rel, tmp/rel)
    verify_inputs(tmp, pins)
    env = dict(os.environ, SD_INJECT_FAILURE="1" if fail else "0",
               PYTHONPATH=os.pathsep.join(str(tmp/"tooling"/p) for p in ("common","integrator/src","builder/src")))
    result = subprocess.run([sys.executable, "-B", "-c",
        "from adnd1e_integrator.release_cleanup import stage; import sys; stage(sys.argv[1], sys.argv[2])", iid, mode],
        cwd=tmp, env=env, stderr=subprocess.PIPE, text=True)
    if fail:
        require(result.returncode and result.stderr.rstrip().endswith("RuntimeError: injected post-rebuild failure"),
                result.stderr)
        verify_inputs(tmp, pins)
        require(not (tmp/"outputs.json").exists() and inputs(tmp, mode) == pins, "Incomplete rollback")
        print("Post-rebuild failure restored every input", flush=True)
    else:
        require(result.returncode == 0, result.stderr)
        print(result.stderr, flush=True)
    return {str(path): checksum_file(tmp/path) for path in DATA}


def commit(root, staged, iid, pins, hashes, mode="joint"):
    approvals = PROFILES[mode]
    records = [Path(s) for s in json.loads((staged/"outputs.json").read_bytes())]
    require(len(records) == 3 + len(approvals) and records[0] == SD/f"manifests/{iid}.json"
            and not any((root/p).exists() for p in records), "Terminal record conflict")
    manifest = json.loads((staged/records[0]).read_bytes())
    require(manifest["release"]["data"] == hashes and
            {b["bundle_id"] for b in manifest["approved_bundles"]} == set(approvals), "Manifest mismatch")
    verify_inputs(staged, hashes)
    outputs = [Output(root/p, (staged/p).read_bytes()) for p in records[1:] + records[:1]]
    select(root, mode)
    require(inputs(root, mode) == pins, "Release input drift")
    directory = root / "build/snapshots" / iid
    directory.mkdir(parents=True, exist_ok=False)
    with Transaction([root/p for p in DATA], directory) as txn:
        require(txn.snapshot.as_dict(root) == manifest["rollback_snapshot"], "Snapshot mismatch")
        for rel in DATA:
            target = root/rel
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                stream.write((staged/rel).read_bytes())
            temp = Path(stream.name)
            try:
                shutil.copymode(target, temp)
                os.replace(temp, target)
            finally:
                temp.unlink(missing_ok=True)
        require(inputs(root, mode) == {**pins, **{Path(k): v for k, v in hashes.items()}}, "Publication drift")
        if mode == "focus_0116":
            _, staged_ev = retrieval.verified_snapshot(include_shared_duration=True)
            require(len(staged_ev) == 45, f"Pre-manifest 45-record evidence mismatch: {len(staged_ev)}")
        else:
            retrieval.verified_snapshot()
        if mode == "luck":
            release_luck.check_coverage(root, manifest["release"]["coverage"])
        publish(root, outputs, expected_inputs=hashes)
        if mode == "focus_0116":
            # Verify automatic manifest-based selection of the 45-record sidecar after INT publication.
            _, auto_ev = retrieval.verified_snapshot()
            require(len(auto_ev) == 45, f"Automatic post-commit evidence selection mismatch: {len(auto_ev)}")
            live_graph = CanonicalGraph.load(CanonicalPaths(root, "shadowdark"))
            release_focus_0116.check_coverage(root, live_graph, auto_ev)
        if mode == "focus_0118":
            _, live_ev = retrieval.verified_snapshot()
            require(len(live_ev) == 45, f"Post-commit 45-record evidence mismatch: {len(live_ev)}")
            live_graph = CanonicalGraph.load(CanonicalPaths(root, "shadowdark"))
            live_audit = release_focus_0118.check_coverage(root, live_graph, live_ev)
            require(live_audit["snapshot"] == manifest["release"]["mechanical_coverage_check"]["snapshot"],
                    "Live vs staged mechanical_coverage_check snapshot mismatch")
        if mode == "dec_0119":
            _, live_ev = retrieval.verified_snapshot()
            require(len(live_ev) == 45, f"Post-commit 45-record evidence mismatch: {len(live_ev)}")
            live_graph = CanonicalGraph.load(CanonicalPaths(root, "shadowdark"))
            live_audit = release_0119.check_coverage(root, live_graph, live_ev)
            require(live_audit["snapshot"] == manifest["release"]["mechanical_coverage_check"]["snapshot"],
                    "Live vs staged mechanical_coverage_check snapshot mismatch")


def release(root, apply=False, mode="joint"):
    select(root, mode)
    iid = next_integration_id(root/SD/"manifests", datetime.date.today().strftime("%Y%m%d"), root/SD/"reports")
    pins = inputs(root, mode)
    with tempfile.TemporaryDirectory(prefix="sd-joint-") as directory:
        tmp = Path(directory)
        first = rehearse(root, tmp/"first", iid, pins, mode)
        second = rehearse(root, tmp/"second", iid, pins, mode)
        require(first == second, "Non-deterministic release data")
        print("Identical rehearsal checksums", second, flush=True)
        rehearse(root, tmp/"rollback", iid, pins, mode, fail=True)
        if apply:
            commit(root, tmp/"second", iid, pins, second, mode)
            print("Integrated", iid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--focus", dest="mode", action="store_const", const="focus")
    group.add_argument("--luck", dest="mode", action="store_const", const="luck")
    group.add_argument("--focus-0116", dest="mode", action="store_const", const="focus_0116")
    group.add_argument("--focus-0118", dest="mode", action="store_const", const="focus_0118")
    group.add_argument("--dec-0119", dest="mode", action="store_const", const="dec_0119")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    release(Path.cwd(), args.apply, args.mode or "joint")
