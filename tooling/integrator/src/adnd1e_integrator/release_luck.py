"""Admission and postconditions for the bounded DEC-2026-0115 migration."""
import json
from pathlib import Path

from artifact_io import validate_outputs, verify_inputs
from shadowdark.assertions import compute_assertion_id
from .canonical import read_csv_rows
from .release_0111 import require, BOOK

APPROVALS = {
    "APPROVED-GUP-MIG-DEC-2026-0115-r01-r01": "sha256:935755cc0a6e4fb6766e0f836954b13ec81e82f98aae12e9580a02f37810726a",
}
REPORT = Path("build/reports/GUP-MIG-DEC-2026-0115-r01.validation.json")
TOKEN = "rule_luck_token"


def aid(row):
    return compute_assertion_id("shadowdark", row)


def verify(root, verification):
    from adnd1e_builder import shadowdark_0115 as planner
    bundle = verification.bundle
    m, rev = bundle.manifest, bundle.review
    report = json.loads((root / REPORT).read_bytes())
    rows, index, coverage, summary = projection = planner.project()
    outputs = planner.outputs(projection, report["test_result"])
    require(not validate_outputs(root, outputs), "Invalid Builder component")
    for item in outputs:
        require(item.path.read_bytes() == item.content, item.path)
    verify_inputs(root, summary["inputs"])
    require(len(verification.checks) == 18 and rev["approval_ready"]
            and m["constitution_version"] == rev["constitution_version"] == "1.9"
            and rev["decision_inputs"] == [dict(id=planner.KEY, path=str(planner.DEC), checksum=planner.PIN)]
            and len(rows) == 16 and rows == verification.rows
            and index == m["operation_index"] and verification.operations.added_rows == list(range(1,17))
            and m["operation_index_checksum"] == rev["reviewed_gup"]["operation_index_checksum"]
            and not verification.operations.updates and not verification.plan, "Unexpected approval scope")
    for i,(row, vote) in enumerate(zip(rows, rev["edge_decisions"], strict=True),1):
        require(vote["csv_row"] == i and vote["ref"] == aid(row) and vote["disposition"] == "approved"
                and vote["operation"] == ("addition" if i <= 10 else "pending_addition")
                and all(row[k] == vote[k] for k in ("source_id","target_id","edge_type","aspect",
                                                   "condition","polarity","polarity_basis","status")), i)
    operations = m["node_operations"]
    require(operations["count"] == len(verification.operations.registrations) == 5
            and set(operations["registrations"]) == set(planner.NEW)
            and set(operations["registered_activations"]) == planner.ACTIVATE, "Node approval mismatch")
    for reg in verification.operations.registrations:
        require(reg.kind == "rule" and reg.label == planner.NEW[reg.node_id]
                and reg.depends == [aid(r) for r in rows if reg.node_id in (r["source_id"],r["target_id"])],
                reg.node_id)
    require({r.node_id for r in verification.operations.registrations} == set(planner.NEW), "Missing registration")
    require({a["id"] for a in rev["registered_activations_verified"]} == planner.ACTIVATE, "Activation mismatch")
    require(len(coverage) == 29 and len({r["source_ref"] for r in coverage}) == 20, "Incomplete coverage")


def check_projection(root, backup, graph, batch, data):
    report = json.loads((root/REPORT).read_bytes())
    touched = report["touched_nodes"]
    before = read_csv_rows(backup/"nodes_master.csv")
    expected = {r["id"]: r for r in before}
    require(len(before) == 737 and len(batch.registrations) == 5 and len(batch.added) == 16
            and not batch.updated and {d["id"] for d in batch.node_deltas} == set(touched), "Unexpected delta")
    for nid, delta in sorted(touched.items()):
        prior = expected.get(nid)
        require((dict(prior, roles="") if prior else None) == delta["before"], nid)
        expected[nid] = {k:v for k,v in delta["after"].items() if k != "roles"}
    require(len(expected) == 744 and list(expected.values()) == read_csv_rows(root/data[1]), "Node projection")
    reg = {r["id"]: r for r in read_csv_rows(backup/"nodes.csv")}
    for r in batch.registrations:
        require(r["id"] not in reg, r)
        reg[r["id"]] = dict(id=r["id"], label=r["label"], kind=r["kind"], roles="", subtype="", degree="0")
    for nid in touched:
        reg[nid]["degree"] = expected[nid]["degree"]
    require(len(reg) == 1045 and [reg[i] for i in sorted(reg)] == read_csv_rows(root/data[3]), "Registry drift")
    for new, row in zip(batch.added, graph.edges[1809:], strict=True):
        new["assertion_id"] = aid(row)
    citations = {r["references"][0]:r["source_ref"] for r in report["coverage"]}
    incident = {aid(r) for r in graph.edges if TOKEN in (r["source_id"],r["target_id"])}
    require(len(incident) == 29 and incident == citations.keys(), "Wrong Luck Token effects")
    return citations


def check_coverage(root, citations):
    for book, count in (("sd",12),("cs1",3),("cs2",0),("cs3",5)):
        folder = root/BOOK.parent/book/"jsonl"
        reached = {r["assertion_id"]:r["passage_id"] for r in map(json.loads,
                   (folder/"edge_passage_links.jsonl").read_bytes().splitlines())
                   if r["assertion_id"] in citations}
        mentions = {p["passage_id"] for p in map(json.loads, (folder/"passages.jsonl").read_bytes().splitlines())
                    if "luck token" in p["text"].lower() and p["unit_type"] != "front_matter"}
        expected = {k:v for k,v in citations.items() if v.startswith("shadowdark:"+book.upper()+":")}
        require(reached == expected and set(reached.values()) == mentions and len(mentions) == count, book)
