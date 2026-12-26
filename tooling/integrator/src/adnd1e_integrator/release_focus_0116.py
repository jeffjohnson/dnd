"""Admission and postconditions for the bounded DEC-2026-0116 supplement Focus migration."""
import itertools
import json
from pathlib import Path

from artifact_io import validate_outputs, verify_inputs
from shadowdark import retrieval
from shadowdark.assertions import compute_assertion_id
from .canonical import read_csv_rows
from .release_0111 import BOOK, require

APPROVALS = {
    "APPROVED-GUP-MIG-DEC-2026-0116-r01-r01": "sha256:6fe40299606fd28059bf2d1678a09f8e2e50eaa2ad01eb864f6929448a45abc0",
}
REPORT = Path("build/reports/GUP-MIG-DEC-2026-0116-r01.validation.json")
FOCUS = "rule_focus"
SHARED_SPELLS = {
    "spell_scrying": {
        "assertion_id": "909ffe3a3a400b74549f1b254d2ce1781d4bb964ef4fffc9a8c8938747d919e5",
        "sd_passage_id": "shadowdark:SD:magic:spells:scrying",
        "cs1_passage_id": "shadowdark:CS1:magic:spells:scrying",
    },
    "spell_shapechange": {
        "assertion_id": "2d6a3289d2be8f3bd41a75c77ae895b85c71258da449120727fbbfa74e6d4fce",
        "sd_passage_id": "shadowdark:SD:magic:spells:shapechange",
        "cs1_passage_id": "shadowdark:CS1:magic:spells:shapechange",
    },
}


def aid(row):
    return compute_assertion_id("shadowdark", row)


def verify(root, verification):
    from adnd1e_builder import shadowdark_0116 as planner

    bundle = verification.bundle
    m, rev = bundle.manifest, bundle.review
    report = json.loads((root / REPORT).read_bytes())
    rows, index, coverage, summary = projection = planner.project()
    outputs = planner.outputs(projection, report["test_result"])
    require(not validate_outputs(root, outputs), "Invalid Builder component")
    for item in outputs:
        require((root / item.path.relative_to(planner.ROOT)).read_bytes() == item.content, item.path)
    verify_inputs(root, summary["inputs"])
    require(
        len(verification.checks) == 20
        and rev["approval_ready"]
        and m["constitution_version"] == rev["constitution_version"] == "1.9"
        and rev["decision_inputs"] == [dict(id=planner.KEY, path=str(planner.DEC), checksum=planner.PIN)]
        and len(rows) == 25
        and rows == verification.rows
        and index == m["operation_index"]
        and verification.operations.added_rows == list(range(1, 26))
        and not index["pending_additions"]
        and m["operation_index_checksum"] == rev["reviewed_gup"]["operation_index_checksum"]
        and not verification.operations.updates
        and not verification.plan,
        "Unexpected approval scope",
    )
    for i, (row, vote) in enumerate(zip(rows, rev["edge_decisions"], strict=True), 1):
        require(
            vote["csv_row"] == i
            and vote["ref"] == aid(row)
            and vote["disposition"] == "approved"
            and vote["operation"] == "addition"
            and all(
                row[k] == vote[k]
                for k in (
                    "source_id",
                    "target_id",
                    "edge_type",
                    "aspect",
                    "condition",
                    "polarity",
                    "polarity_basis",
                    "status",
                )
            ),
            f"Vote mismatch on csv_row {i}",
        )
    operations = m["node_operations"]
    require(
        operations["count"] == 0
        and not operations["registrations"]
        and not operations["registered_activations"]
        and not verification.operations.registrations,
        "Unexpected node operations in DEC-2026-0116",
    )
    require(len(coverage) == 29, "Incomplete mechanical_coverage")


def check_projection(root, backup, graph, batch, data):
    report = json.loads((root / REPORT).read_bytes())
    touched = report["touched_nodes"]
    before = read_csv_rows(backup / "nodes_master.csv")
    expected = {r["id"]: r for r in before}
    require(
        len(before) == 744
        and not batch.registrations
        and len(batch.added) == 25
        and not batch.updated
        and {d["id"] for d in batch.node_deltas} == set(touched)
        and len(touched) == 24,
        "Unexpected DEC-2026-0116 node/edge delta",
    )
    for nid, delta in sorted(touched.items()):
        prior = expected.get(nid)
        require(prior is not None and dict(prior, roles="") == delta["before"], nid)
        expected[nid] = {k: v for k, v in delta["after"].items() if k != "roles"}
    require(len(expected) == 744 and list(expected.values()) == read_csv_rows(root / data[1]), "Node projection")
    require(int(expected[FOCUS]["degree"]) == 56, "rule_focus degree != 56")
    require(int(expected["spell_nightmare"]["degree"]) == 4, "spell_nightmare degree != 4")
    require(int(expected["spell_pin_doll"]["degree"]) == 4, "spell_pin_doll degree != 4")
    require(int(expected["monster_oracle"]["degree"]) == 3, "monster_oracle degree != 3")

    reg = {r["id"]: r for r in read_csv_rows(backup / "nodes.csv")}
    for nid in touched:
        reg[nid]["degree"] = expected[nid]["degree"]
    require(len(reg) == 1045 and [reg[i] for i in sorted(reg)] == read_csv_rows(root / data[3]), "Registry drift")

    for new, row in zip(batch.added, graph.edges[1825:], strict=True):
        new["assertion_id"] = aid(row)
    require(len(graph.edges) == 1850, "Expected 1850 edges")
    coverage_by_aid = {}
    for entry in report["coverage"]:
        coverage_by_aid.setdefault(entry["references"][0], []).append(entry["source_ref"])
    return {k: sorted(v) for k, v in sorted(coverage_by_aid.items())}


def check_coverage(root, graph, evidence):
    # Only the historical spell subset has the original tier and Focus counts.
    # Keep the complete, verified input for every scoped traversal below.
    spell_records = [r for r in evidence if not retrieval._is_local_support(r)]
    core = [r for r in evidence if retrieval._is_core_support(r)]
    if retrieval.has_core_support(graph.edges):
        path = root / BOOK / "jsonl/passages.jsonl"
        expected = list(retrieval._core_support(graph.edges, map(json.loads, path.read_bytes().splitlines())))
        observed = [{k: v for k, v in r.items() if k not in ("schema_version", "snapshot_sha256")}
                    for r in core]
        require(len(expected) == 56 and observed == expected, "Changed Core support evidence")
        require(bool(spell_records) and all(r["schema_version"] == 1 and r["snapshot_sha256"] == spell_records[0]["snapshot_sha256"]
                    for r in core), "Core support snapshot mismatch")
    else:
        require(not core, "Unexpected Core support evidence")
    supplement = [r for r in evidence if retrieval._is_supplement_support(r)]
    if retrieval.has_supplement_support(graph.edges):
        passages = (json.loads(line) for book in ("cs1", "cs2", "cs3")
                    for line in (root / BOOK.parent / book / "jsonl/passages.jsonl").read_bytes().splitlines())
        expected = list(retrieval._supplement_support(graph.edges, passages))
        observed = [{k: v for k, v in r.items() if k not in ("schema_version", "snapshot_sha256")}
                    for r in supplement]
        require(len(expected) == 14 and observed == expected, "Changed supplement support evidence")
        require(bool(spell_records) and all(r["schema_version"] == 1 and r["snapshot_sha256"] == spell_records[0]["snapshot_sha256"]
                    for r in supplement), "Supplement support snapshot mismatch")
    else:
        require(not supplement, "Unexpected supplement support evidence")
    tier_ev = [
        r for r in spell_records
        if r["edge_type"] == "CLASSIFIED_AS" and r["target_node_id"].startswith("rule_spell_tier_")
    ]
    dur_ev = [r for r in spell_records if r["edge_type"] == "FEEDS_INTO"]
    if retrieval.has_integrated_supplement_spell_lists():
        require(
            len(spell_records) == 269 and len(dur_ev) == 4
            and all(r["role"] == "support" for r in spell_records),
            f"Expected 269 support evidence rows (with 4 duration), got {len(spell_records)}",
        )
        tier_spells = {
            r["source_node_id"] for r in tier_ev
            if any(x["source_node_id"] == r["source_node_id"] and x["book"] == "SD" for x in tier_ev)
            and any(x["source_node_id"] == r["source_node_id"] and x["book"] == "CS1" for x in tier_ev)
        }
        require(len(tier_spells) == 10, "Missing shared tier spell")
    else:
        require(
            len(spell_records) == 45 and len(tier_ev) == 41 and len(dur_ev) == 4
            and all(r["role"] == "support" for r in spell_records),
            f"Expected 45 support evidence rows (41 tier + 4 duration), got {len(spell_records)}",
        )
        tier_spells = {r["source_node_id"] for r in tier_ev}
        require(len(tier_spells) == 10, "Missing shared tier spell")
    for spell in sorted(tier_spells):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_tier(spell_records, spell, scope)
            require(not ans["conflicts"] and {r["book"] for r in ans["support"]} == scope, spell)
    for spell in sorted(SHARED_SPELLS):
        for scope in ({"SD"}, {"CS1"}, {"SD", "CS1"}):
            ans = retrieval.lookup_duration(spell_records, spell, scope)
            require(ans is not None and {r["book"] for r in ans["support"]} == scope, spell)

    links = []
    passages = []
    mentions_by_book = {}
    for code in retrieval.BOOKS:
        folder = root / BOOK.parent / code.lower() / "jsonl"
        book_links = [json.loads(line) for line in (folder / "edge_passage_links.jsonl").read_bytes().splitlines()]
        book_passages = [json.loads(line) for line in (folder / "passages.jsonl").read_bytes().splitlines()]
        links.extend(book_links)
        passages.extend(book_passages)
        if code in ("CS1", "CS2", "CS3"):
            mentions_by_book[code] = {
                p["passage_id"]
                for p in book_passages
                if p["unit_type"] != "front_matter" and "focus" in p["text"].lower()
            }
    require(len(mentions_by_book["CS1"]) == 17 and len(mentions_by_book["CS2"]) == 0 and len(mentions_by_book["CS3"]) == 8,
            "Supplement source Focus passage counts drifted")

    # Verify all 15 nonempty book combinations via direct Focus traversal without text fallback.
    for size in range(1, len(retrieval.BOOKS) + 1):
        for combo in itertools.combinations(retrieval.BOOKS, size):
            res = retrieval.scoped_node_evidence(
                graph.edges, links, evidence, passages, FOCUS, combo, require_shared_duration_evidence=True
            )
            require(all(x["book"] in combo for x in res["items"]), f"Disabled book leaked in {combo}")
            expected_supp = set().union(*(mentions_by_book[b] for b in combo if b in mentions_by_book))
            actual_supp = {pid for pid in res["passages"] if not pid.startswith("shadowdark:SD:")}
            require(actual_supp == expected_supp, f"Supplement Focus mismatch for {combo}")
            for spell, spec in SHARED_SPELLS.items():
                shared_aid = spec["assertion_id"]
                expected_shared = []
                if "SD" in combo:
                    expected_shared.append(spec["sd_passage_id"])
                if "CS1" in combo:
                    expected_shared.append(spec["cs1_passage_id"])
                require(res["by_assertion"].get(shared_aid, []) == sorted(expected_shared), f"Shared mismatch {spell} {combo}")

    all_dur = retrieval.scoped_node_evidence(
        graph.edges,
        links,
        evidence,
        passages,
        FOCUS,
        retrieval.BOOKS,
        edge_types={"FEEDS_INTO"},
        aspect="sustained duration",
        require_shared_duration_evidence=True,
    )
    spell_dur_items = [x for x in all_dur["items"] if x["edge"]["target_id"].startswith("spell_")]
    spell_dur_aids = {x["assertion_id"] for x in spell_dur_items}
    core_dur_aids = {x["assertion_id"] for x in spell_dur_items if x["edge"]["book"] == "SD" and x["primary"]}
    require(len(core_dur_aids) == 24 and len(spell_dur_aids) == 46 and len(spell_dur_items) == 48,
            "Spell duration assertion/description counts mismatch")

    cs1 = retrieval.scoped_node_evidence(
        graph.edges, links, evidence, passages, FOCUS, ["CS1"], require_shared_duration_evidence=True
    )
    for target_id, expected_effects in (
        ("spell_nightmare", {("FEEDS_INTO", "sustained duration"), ("GATES", "lethal fright")}),
        ("spell_pin_doll", {("FEEDS_INTO", "sustained duration"), ("GATES", "repeatable pin action")}),
    ):
        found = {(x["edge"]["edge_type"], x["edge"]["aspect"]) for x in cs1["items"] if x["edge"]["target_id"] == target_id}
        require(found == expected_effects, f"Missing distinct effects on {target_id}: {found}")
