"""Project the approved CS2 bout alternatives on INT-20261222-002."""
from collections import Counter
import itertools
import json
from pathlib import Path

import yaml
from artifact_io import digest, verify_inputs
from ingestion.review import verify_release
import mechanical_audit as ma
from adnd1e_integrator.canonical import CanonicalGraph, CanonicalPaths, Registry
from adnd1e_integrator.derive import rebuild_nodes
from adnd1e_integrator.operations import read_operations
from shadowdark import retrieval
from .shadowdark_0122 import (
    ROOT, SD, BOOKS, IDENTITY_REDIRECTS, IDENTITY_REDIRECTS_PIN, aid, require,
    _verify_heading_and_loc, validate_exports, validate_projection, additive_outputs, run_additive,
)

KEY = "DEC-2026-0123"
DEC = SD / f"escalations/decisions/{KEY}.yaml"
PIN = "sha256:2ca4074ad6defd16c5242179a414d9d62240b488b19c0662b44b00cf093aa02e"
BASE = SD / "manifests/INT-20261222-002.json"
PRIOR = f"GUP-MIG-{KEY}-r01"
RID = f"REV-{PRIOR}-r01"
REVIEW = BOOKS / f"cs2/artifacts/reviews/{RID}.yaml"
REVIEW_PIN = "sha256:4e98889048e813fe475f671b054526172899beec791c2752c44a3bdd12eebf8c"
GID = f"GUP-MIG-{KEY}-r02"
GUP = BOOKS / f"cs2/artifacts/gup/{GID}.yaml"
REPORT = Path(f"build/reports/{GID}.validation.json")
PID = "shadowdark:CS2:gameplay:pit-fighting"
RETAIN = {
    "a_downtime": [814], "a_reward": [960, 1631, 1632, 1633, 1634],
    "a_venue": [962], "a_stakes": [960], "a_apl": [265],
    "a_low_routing": [956, 957], "a_mid_routing": [958, 959],
    "a_high_routing": [954, 955], "a_twist": [961],
    "a_carousing": [1603], "a_treasure": [1947],
}
EXCLUDE = {
    "a_layout": "Headings and separators only. APL has its own assertion.",
    "a_none": "No twist supplies no new effect.",
    "a_gold": "Coin quantity is a value of the low prize, without a separate procedure.",
    "a_fame": "Fame is motivation without a defined award.",
    "a_relationships": "No relationship creation or rating procedure.",
    "a_rivalries": "No rivalry creation or rating procedure.",
}


def decision():
    raw = (ROOT / DEC).read_bytes()
    require(digest(raw) == PIN, "Decision drift")
    return yaml.safe_load(raw)


def inputs():
    doc = decision()
    pins = {e["path"]: e["checksum"] for e in doc["evidence"]}
    pins.update({str(DEC): PIN, str(IDENTITY_REDIRECTS): IDENTITY_REDIRECTS_PIN})
    verify_inputs(ROOT, pins)
    pins[str(REVIEW)] = REVIEW_PIN
    verify_inputs(ROOT, pins)
    review = yaml.safe_load((ROOT / REVIEW).read_bytes())
    previous = review["reviewed_gup"]
    require(review["id"] == RID and review["status"] == "revision_required"
            and previous["id"] == PRIOR and review["required_builder_revision"]["successor_gup_id"] == GID,
            "Wrong correction lineage")
    for prefix in ("", "edge_csv_", "validation_report_"):
        pins[previous[prefix + "path"]] = previous[prefix + "checksum"]
    verify_inputs(ROOT, pins)
    files = {e["role"]: ROOT / e["path"] for e in doc["evidence"]}
    esc = yaml.safe_load(files["originating_escalation"].read_bytes())
    require(esc["id"] == doc["escalation_id"] and all(
        pins[e["path"]] == e["checksum"] for e in esc["evidence"]), "Escalation drift")
    release = json.loads((ROOT / BASE).read_bytes())["release"]
    require(set(release["data"]) == set(doc["affected_release_files"]), "Release scope")
    pins.update(release["data"])
    validator = release["validator_release"]
    pins[validator["path"]] = validator["checksum"]
    for path in ("tooling/tests/test_shadowdark_remediation.py", "tooling/common/shadowdark/retrieval.py",
                 "tooling/builder/src/adnd1e_builder/shadowdark_0122.py", str(Path(__file__).relative_to(ROOT))):
        pins[path] = digest((ROOT / path).read_bytes())
    verify_inputs(ROOT, pins)
    path = files["cs2_validator_release"]
    signed = verify_release(ROOT, path, pins[str(path.relative_to(ROOT))])
    require(signed["passages"]["checksum"] == digest(files["legacy_export"].read_bytes()), "Adoption mismatch")
    original = doc["mechanical_coverage"]["original"]
    require(files["scope"].read_text().strip() == PID, "Scope")
    audit, _ = ma.scan(ROOT, "shadowdark", only={PID}, blind=False)
    inv = json.loads(files["analyst_inventory"].read_bytes())
    require(inv["role"] == "analyst" and inv["actor"] == original["actor"] and
            inv["source_snapshot"] == audit["source_snapshot"] == original["source_snapshot"] and
            audit["snapshot"] == original["audit_snapshot"] and not audit["citation_failures"], "Audit drift")
    findings = {f["id"]: f for f in inv["units"][PID]}
    require(len(findings) == len(inv["units"][PID]) == 42 and
            {n for f in findings.values() for n in f["lines"]} == set(audit["units"][PID]["source_lines"]),
            "Analyst coverage")
    inherited = {fid: n for e in release["deferred_to_analyst"] for fid, n in zip(
        e.get("analyst_finding_ids", [e.get("analyst_finding_id")]),
        e.get("lines", [e.get("line")]), strict=True)}
    require(len(inherited) == 8 and all(n in findings[fid]["lines"] for fid, n in inherited.items()),
            "Lost inherited finding")
    return doc, pins, findings, signed


def append(graph, registry, rows):
    old = {n["id"]: n for n in graph.nodes}
    require((len(graph.edges), len(old), len(registry.rows)) == (1950, 762, 1056), "Baseline counts")
    require(set(old) - registry.ids == {"item_weapon", "spell_control_water"}, "Registry gaps")
    graph.edges.extend(rows)
    require(len(set(map(aid, graph.edges))) == len(graph.edges) == 1967, "Assertion collision")
    rebuilt = rebuild_nodes(graph.edges, {i: n["label"] for i, n in old.items()},
                            {i: n["kind"] for i, n in old.items()}, {}, tier2_enabled=False)
    nodes = {n["id"]: dict(n, subtype=old[n["id"]]["subtype"]) for n in rebuilt}
    graph.nodes = [nodes[i] for i in old]
    incoming = Counter(r["target_id"] for r in rows)
    outgoing = Counter(r["source_id"] for r in rows)
    changes = {}
    for i, before in old.items():
        delta = incoming[i] + outgoing[i]
        expected = dict(before)
        for k, d in (("degree", delta), ("in_degree", incoming[i]), ("out_degree", outgoing[i])):
            expected[k] = str(int(before[k]) + d)
        require(nodes[i] == expected, (i, nodes[i], expected))
        if delta:
            changes[i] = dict(before=before, after=nodes[i], degree_delta=delta)
    for rec in registry.rows:
        i = rec.values["id"]
        if i in changes:
            # The registry has independent historical drift. Preserve that offset.
            before = int(rec.values["degree"])
            after = before + changes[i]["degree_delta"]
            rec.values["degree"] = str(after)
            changes[i].update(registry_before=before, registry_after=after)
    return changes


def project():
    doc, pins, findings, signed = inputs()
    sources, passages, lookup, focus, luck = validate_exports(pins)
    p = lookup[PID]
    paths = CanonicalPaths(ROOT, "shadowdark")
    graph, registry = CanonicalGraph.load(paths), Registry.load(paths.registry)
    records = [dict(e, csv_row=i, source_passage_id=PID)
               for i, e in enumerate(doc["canonical_migration"]["additions"], 1)]
    rows = [e["row"] for e in records]
    index = dict(additions=[], pending_additions=[], updates=[])
    for e in records:
        r = e["row"]
        _verify_heading_and_loc(p, r["book"], r["page"], r["section"], r["status"])
        require(e["passage_id"] == PID and e["line"] in findings[e["finding_id"]]["lines"]
                and p["text"].splitlines()[e["line"]-1].split() == e["source_text"].split()
                and aid(r) == e["assertion_id"], e)
        index["additions"].append(dict(csv_row=e["csv_row"], ref=aid(r)))
    ops = read_operations({"operation_index": index}, {}, len(rows))
    require(ops.added_rows == list(range(1, 18)), "Addition order")
    changes = append(graph, registry, rows)
    _, live = retrieval.verified_snapshot()
    stats, _, links, hashes, shared, _, audit, linked = validate_projection(
        graph, registry, [PID], live, passages, focus, luck, cs2_links=191, total=1967)
    review = yaml.safe_load((ROOT / REVIEW).read_bytes())
    old = json.loads((ROOT / review["reviewed_gup"]["validation_report_path"]).read_bytes())
    expected = dict(old["projected_snapshots"]["files"])
    expected["registries/nodes.csv"] = review["projection_defect"]["expected"]
    require(hashes == expected, "Projection differs beyond approved registry correction")
    return reconcile(doc, pins, findings, signed, sources, p, records, rows, index, changes, graph,
                     stats, links, hashes, shared, audit, linked, passages)


def check_alternatives(edges, linked, shared, passages, records):
    ids = {e["assertion_id"] for e in records}
    xp = aid(edges[722])
    require(edges[722]["source_id"] == "rule_awarding_xp" and edges[722]["target_id"] == "exp_xp", "XP onward")
    for size in range(1, 5):
        for combo in itertools.combinations(retrieval.BOOKS, size):
            seen = set()
            for node in ("rule_pit_fighting", "tbl_pit_fight_twist", "rule_awarding_xp"):
                result = retrieval.scoped_node_evidence(edges, linked, shared, passages, node, combo,
                                                        require_shared_duration_evidence=True)
                require(all(item["book"] in combo for item in result["items"]), combo)
                seen.update(result["assertions"])
            require(seen & ids == (ids if "CS2" in combo else set()), combo)
            require((xp in seen) == ("SD" in combo), combo)
    removals = []
    for e in records:
        r = e["row"]
        drop = e["assertion_id"]
        reduced = [row for row in edges if aid(row) != drop]
        require(len(reduced) == len(edges)-1 and set(map(aid, reduced)) & ids == ids - {drop}, drop)
        removals.append(dict(analyst_finding="analyst/"+e["finding_id"], references=[drop],
                             remove_assertion=drop, source_ref=PID, line=e["line"],
                             source_id=r["source_id"], edge_type=r["edge_type"], target_id=r["target_id"],
                             aspect=r["aspect"], condition=r["condition"], retained_alternatives=16,
                             impact=f"Lose {r['aspect']} only under {r['condition']}."))
    return removals


def reconcile(doc, pins, findings, signed, sources, p, records, rows, index, changes, graph,
              stats, links, hashes, shared, audit, linked, passages):
    removals = check_alternatives(graph.edges, linked, shared, passages, records)
    proposed = {e["finding_id"]: e for e in records}
    deferred = {e["analyst_finding_id"]: e["summary"] for e in doc["deferred_to_analyst"]}
    require(set(findings) == proposed.keys() | RETAIN.keys() | EXCLUDE.keys() | deferred.keys(), "Unaccounted finding")
    coverage, retained = [], []
    for fid, f in findings.items():
        entry = dict(source_ref=PID, source_id=p["source_id"], page=str(p["page_start"]), effect=f["effect"])
        if fid in proposed:
            e = proposed[fid]
            ref = e["assertion_id"]
            require(ref in audit["units"][PID]["selected"] and links[ref]["passage_id"] == PID
                    and links[ref]["match_status"] == e["projected_link_status"], fid)
            entry.update(page=e["row"]["page"], disposition="proposed", references=[ref],
                         basis=f"{KEY} addition {e['csv_row']} at line {e['line']}. {e['source_text'].strip()}")
        elif fid in RETAIN:
            refs = []
            for n in RETAIN[fid]:
                ref = aid(graph.edges[n-2])
                refs.append(ref)
                retained.append(dict(canonical_row=n, assertion_id=ref, passage_id=links[ref]["passage_id"],
                                     analyst_finding="analyst/"+fid))
            entry.update(disposition="represented", references=refs, basis=f"Existing rows {RETAIN[fid]}. {f['effect']}")
        else:
            basis = "out_of_scope: "+deferred[fid] if fid in deferred else "mention_only: "+EXCLUDE[fid]
            entry.update(disposition="excluded", basis=basis)
        entry["basis"] = fid+" — "+entry["basis"]
        coverage.append(entry)
    original = doc["mechanical_coverage"]["original"]
    verify_inputs(ROOT, pins)
    return records, rows, index, coverage, dict(
        inputs=pins, book_sources=sources, links=stats, shared_evidence=len(shared),
        affected_endpoints=changes, deferred_to_analyst=doc["deferred_to_analyst"],
        tooling_changes=[dict(e, checksum=pins[e["path"]]) if e["owner"] == "builder"
                         else dict(e, status="deferred_to_reviewer_step_2") for e in doc["tooling_changes"]],
        analyst_evidence=original,
        projected_snapshots=dict(audit_snapshot=audit["snapshot"], source_snapshot=audit["source_snapshot"], files=hashes),
        candidate_review=dict(projected_snapshot=audit["snapshot"], units=audit["units"],
                              **{k: audit[k] for k in ("source_snapshot", "passages", "nonblank_lines",
                                                       "candidate_lines", "citation_failures", "assertions")}),
        expected_removal_tests=removals, retained_scoped_assertions=retained, preserved_assertions=1950,
        repaired_assertions=0, added_assertions=17, projected_assertions=len(graph.edges),
        projected_nodes=len(graph.nodes), projected_registry=1056, cs2_links_projected=191,
        enabled_book_sets=15, validator_release=signed["passages"],
        provenance_exception="Historical packet manifest mismatch preserved. Signed CS2 r01 matches audited export.")


def outputs(projection, tests):
    files = additive_outputs(
        projection, tests, key=KEY, dec_path=DEC, dec_pin=PIN, base_path=BASE,
        csv_path=GUP.with_suffix(".edges.csv"), gid=GID, report_path=REPORT, gup_path=GUP,
        review_id=RID, revision=2, supersedes=PRIOR,
        reason="Verify corrected registry delta and unchanged assertions against the sealed reconciliation.")
    previous = yaml.safe_load((ROOT / REVIEW).read_bytes())["reviewed_gup"]
    require(digest(files[0].content) == previous["edge_csv_checksum"] and
            yaml.safe_load(files[2].content)["operation_index_checksum"] == previous["operation_index_checksum"],
            "Reviewed rows or operation order changed")
    return files


if __name__ == "__main__":
    run_additive(project, outputs, GUP, REPORT, GID, __doc__)
