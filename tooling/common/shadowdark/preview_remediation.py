"""Preview eleven row repairs and a separate table identity proposal. No apply mode."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _path in (ROOT / "tooling/common", ROOT / "tooling/integrator/src"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from adnd1e_integrator import invariants, vocabulary
from adnd1e_integrator.derive import Degrees
from shadowdark import retrieval
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_sd_edges
import validate_passages

BASELINE = "b6d6781a73acd70dafd0c5190f5d41b468ac63cd555ea0a14057922b53f3860c"
OVERRIDES = {729, 854, 903, 1043, 1077}
SHARED_TIERS = {1136, 1148, 1175, 1212, 1222}
SHIELD = 568


def candidates(edges, evidence, armor):
    """The pinned CSV makes audit line references unambiguous."""
    projected = [dict(e) for e in edges]
    changes = []
    for line in sorted(OVERRIDES | SHARED_TIERS | {SHIELD}):
        before, after = edges[line - 2], projected[line - 2]
        ident = compute_assertion_id("shadowdark", before)
        if line in SHARED_TIERS:
            if before["book"] != "CS1" or before["status"] != "optional":
                raise ValueError(f"Unexpected tier source on line {line}")
            passage, = [r for r in evidence if r["assertion_id"] == ident and r["book"] == "SD"
                        and r["role"] == "support" and r["list_class_id"] is None]
            after.update(book="SD", page=str(passage["page_start"]), section=passage["section"], status="core")
            reason = "G01"
            support = [r["passage_id"] for r in evidence if r["assertion_id"] == ident]
        elif line == SHIELD:
            if before["source_id"] != "item_round_shield" or "Round shield" not in armor["text"]:
                raise ValueError("Round Shield evidence mismatch")
            after.update(book="CS3", page=str(armor["page_start"]), section=armor["section"], status="optional")
            reason, support = "C02", [armor["passage_id"]]
        else:
            if (before["edge_type"], before["pass"], before["general_rule_id"]) != (
                    "OVERRIDES", "1", before["target_id"]):
                raise ValueError(f"Unexpected override on line {line}")
            after["general_rule_id"] = ""
            reason, support = "D01", []
        if compute_assertion_id("shadowdark", after) != ident:
            raise ValueError(f"Identity change on line {line}")
        changes.append({
            "line": line, "finding": reason, "assertion_id": ident, "passage_ids": support,
            "before": before, "after": after,
        })
    return projected, changes


def table_split_proposal(edges, nodes):
    """Check proposed table IDs separately from the identity-preserving repairs."""
    mapping = {("tbl_wind", "CS2"): "tbl_desert_wind", ("tbl_wind", "CS3"): "tbl_sea_wind"}
    for level in ("low", "mid", "high", "epic"):
        for book, activity in (("SD", "gambling"), ("CS2", "pit_fight")):
            mapping[f"tbl_{level}_stakes", book] = f"tbl_{activity}_{level}_stakes"
    new_ids = set(mapping.values())
    registry = retrieval.RULESET / "registries/nodes.csv"
    with registry.open() as f:
        taken = {r["id"] for r in csv.DictReader(f)} | {n["id"] for n in nodes}
    if len(new_ids) != len(mapping) or new_ids & taken:
        raise ValueError("Proposed table IDs collide with existing identities")

    projected, redirects = [], []
    for line, edge in enumerate(edges, 2):
        row = dict(edge)
        for field in ("source_id", "target_id"):
            key = edge[field], edge["book"]
            if key in mapping:
                row[field] = mapping[key]
        projected.append(row)
        if row != edge:
            redirects.append({"line": line, "book": edge["book"],
                              "old_assertion_id": compute_assertion_id("shadowdark", edge),
                              "new_assertion_id": compute_assertion_id("shadowdark", row)})
    reached = {r[f] for r in projected for f in ("source_id", "target_id")}
    if not new_ids <= reached or reached.intersection(retrieval.TABLE_BOOKS):
        raise ValueError("Incomplete table mapping")
    if len({compute_assertion_id("shadowdark", e) for e in projected}) != len(edges):
        raise ValueError("Proposed table split would merge assertions")

    # Compare a plain two-hop join after the split with the scoped traversal today.
    lines = {id(e): i for i, e in enumerate(edges, 2)}
    for start in ("rule_sea_travel", "rule_travel_in_the_sands", "rule_wizards_and_thieves", "tbl_pit_fight_stakes"):
        scoped = {(lines[id(a)], lines[id(b)]) for a, b in retrieval.table_paths(edges, start, retrieval.BOOKS)
                  if a["target_id"] in retrieval.TABLE_BOOKS}
        joined = {(i, j) for i, a in enumerate(projected, 2)
                  if a["source_id"] == start and a["target_id"] in new_ids
                  for j, b in enumerate(projected, 2) if a["target_id"] == b["source_id"]}
        if joined != scoped:
            raise ValueError(f"Proposed table paths disagree for {start}")
    return {
        "mode": "separate_architect_proposal",
        "registry_sha256": hashlib.sha256(registry.read_bytes()).hexdigest(),
        "tables": [{"old_id": old, "book": book, "proposed_id": new}
                   for (old, book), new in sorted(mapping.items())],
        "assertion_redirects": redirects,
    }


def preview():
    base = retrieval.RULESET / "canonical"
    edges, evidence = retrieval.verified_snapshot()
    digest = hashlib.sha256((base / "edges_master.csv").read_bytes()).hexdigest()
    if digest != BASELINE:
        raise ValueError("The audited CSV changed. Reconcile the review candidates with the new snapshot.")
    book = ROOT / "books/shadowdark/cs3"
    path = book / "jsonl/passages.jsonl"
    errors = validate_passages.validate_jsonl(path, source_dir=book / "packets/incoming")
    if errors:
        raise ValueError(errors[:3])
    armor, = [p for p in map(json.loads, path.read_text().splitlines())
              if p["citation_code"] == "CS3" and p["section"] == "ARMOR TABLE" and p["page_start"] == 20]
    projected, changes = candidates(edges, evidence, armor)

    with (base / "nodes_master.csv").open() as f:
        nodes = list(csv.DictReader(f))
    vocab = vocabulary.load_vocabulary(ROOT, "shadowdark")
    general = json.loads((retrieval.RULESET / "registries/general_rules.json").read_text())

    def check(rows):
        return invariants.check(rows, nodes, vocab.prefixes, set(general), list(rows[0]), vocab)

    previous, current = check(edges), check(projected)
    if {f.row for f in previous.findings} != OVERRIDES or previous.by_invariant() != {19: 5} or current.findings:
        raise ValueError(f"Unexpected invariant results: {previous.findings} -> {current.findings}")
    old, new = Degrees(edges, tier2_enabled=False), Degrees(projected, tier2_enabled=False)
    core_deltas = {n["id"]: new.core[n["id"]] - old.core[n["id"]] for n in nodes
                   if new.core[n["id"]] != old.core[n["id"]]}
    # Re-run the actual linker on temporary inputs, never the production output paths.
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        csv_path = tmp / "preview.csv"
        with csv_path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(edges[0]))
            writer.writeheader()
            writer.writerows(projected)
        links, report = link_sd_edges(csv_path, ROOT / "books/shadowdark/sd/jsonl/passages.jsonl",
                                      tmp / "links.jsonl", tmp / "report.json")
    by_line = {r["edge_csv_line"]: r for r in links}
    if SHIELD in by_line or any(by_line[i]["citation_defect"] for i in SHARED_TIERS):
        raise ValueError("Projected Core citation check failed")
    if any(r["book"] != "CS3" or r["status"] != "optional" for r in projected
           if r["source_id"] == "item_round_shield"):
        raise ValueError("Inconsistent Round Shield scope")
    return {
        "mode": "review_only", "ruleset_id": "shadowdark", "edges_sha256": digest,
        "evidence_snapshot": evidence[0]["snapshot_sha256"],
        "cs3_passages_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "edge_count": len(projected), "projected_status": dict(Counter(e["status"] for e in projected)),
        "projected_core_degree_deltas": core_deltas, "projected_core_link_summary": report["summary"],
        "invariants_before": previous.by_invariant(), "invariants_projected": current.by_invariant(),
        "changes": changes,
        "table_split_proposal": table_split_proposal(edges, nodes),
    }


if __name__ == "__main__":
    print(json.dumps(preview(), indent=2, ensure_ascii=False))
