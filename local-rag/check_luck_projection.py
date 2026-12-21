"""Replay the 0115 proposal in a temporary LadybugDB. Never open the live database."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import ladybug
import yaml
from build_database import OPTIONS, ROOT, build, json_lines, project, retrieval
from artifact_io import verify_inputs
from query_graph import IMPACT, MENTIONS
from shadowdark.jsonl.link_edges import link_book_edges


def preview(stage):
    package = "GUP-MIG-DEC-2026-0115-r01"
    prefix = ROOT / "books/shadowdark"
    manifest = yaml.safe_load((prefix / f"sd/artifacts/gup/{package}.yaml").read_bytes())
    pins = {manifest[k]: manifest[k+"_checksum"] for k in ("edge_csv", "validation_report")}
    verify_inputs(ROOT, pins)
    report = json.loads((ROOT/manifest["validation_report"]).read_bytes())
    pins.update(report["inputs"])
    verify_inputs(ROOT, pins)
    sd = ROOT / "rulesets/shadowdark"
    graph = json.loads((sd/"canonical/graph.json").read_bytes())
    nodes = {n["id"]: n for n in graph["nodes"]}
    for key, delta in report["touched_nodes"].items():
        nodes[key] = {k: int(v) if k.endswith("degree") else v
                      for k, v in delta["after"].items() if k != "roles"}
    edges = graph["edges"]
    with (ROOT/manifest["edge_csv"]).open(newline="") as f:
        edges.extend(csv.DictReader(f))
    with (stage/"edges.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, list(edges[0]))
        writer.writeheader()
        writer.writerows(edges)
    registry = yaml.safe_load((sd/"registries/books.yaml").read_bytes())
    books = [b for b in registry["books"] if b["citation_code"] in retrieval.BOOKS]
    links, passages = [], []
    for b in books:
        source = prefix/b["book_id"]/"jsonl/passages.jsonl"
        rows, _ = link_book_edges(b["book_id"], stage/"edges.csv", source, stage/"links", stage/"report")
        links.extend(rows)
        passages.extend(json_lines(source))
    evidence = retrieval.build_evidence(edges, {k:n["label"] for k,n in nodes.items()},
                                        [p for p in passages if p["citation_code"] in retrieval.SHARED_BOOKS])
    plan = project(list(nodes.values()), edges, books, passages, links, evidence, pins)

    def recheck():
        verify_inputs(ROOT, pins)
        return pins

    target = stage/"preview.lbug"
    build(target, plan, recheck)
    with ladybug.Database(target, read_only=True, **OPTIONS) as db, ladybug.Connection(db) as conn:
        for book, total in {"SD":12, "CS1":3, "CS2":0, "CS3":5}.items():
            direct = {r[0] for r in conn.execute(IMPACT.replace("'SD'", "$book"),
                                                 {"label":"Luck Token", "book":book}).get_all()}
            mentions = {r[0] for r in conn.execute(MENTIONS.replace("'SD'", "$book"),
                                                   {"term":"luck token", "book":book}).get_all()}
            if direct != mentions or len(direct) != total:
                raise ValueError(f"{book}: {len(direct)} reachable, mismatch {direct ^ mentions}")
            print(book, len(direct), "matching passages")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        preview(Path(folder))
