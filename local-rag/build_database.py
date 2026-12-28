"""Build a disposable local Shadowdark graph. No writes without the build command."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import tempfile

import ladybug
import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tooling/common"))
import validate_passages
from shadowdark import retrieval
from shadowdark.assertions import compute_assertion_id
from shadowdark.jsonl.link_edges import link_book_edges

TARGET = HERE / "databases/shadowdark.lbug"


def database_path(integration=None):
    """Keep the original local database when building a named release."""
    if integration is None:
        return TARGET
    if not re.fullmatch(r"INT-[0-9]{8}-[0-9]{3}", integration):
        raise ValueError(f"Invalid integration ID: {integration!r}")
    return TARGET.with_name(f"shadowdark-{integration}.lbug")


OPTIONS = dict(buffer_pool_size=256 * 1024**2, max_num_threads=2)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def json_lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def release_files():
    rules = retrieval.RULESET
    paths = [rules / "canonical" / name for name in ("nodes_master.csv", "edges_master.csv", "graph.json")]
    paths.extend([retrieval.EVIDENCE, rules / "registries/nodes.csv"])
    for code in retrieval.BOOKS:
        folder = ROOT / "books/shadowdark" / code.lower() / "jsonl"
        paths.extend([folder / "edge_passage_links.jsonl", folder / "edge_link_report.json"])
    return paths


def fingerprints():
    rules = retrieval.RULESET
    manifest = max((rules / "manifests").glob("INT-????????-???.json"), default=None)
    require(manifest, "No Shadowdark integration manifest")
    raw = manifest.read_bytes()
    doc = json.loads(raw)
    require(doc["ruleset_id"] == "shadowdark" and doc["status"] == "integrated"
            and doc["integration_id"] == manifest.stem, f"Invalid integration: {manifest}")
    release = doc["release"]
    paths = release_files()
    require(set(release["data"]) == {str(p.relative_to(ROOT)) for p in paths},
            "Integration does not cover the expected Shadowdark graph and sidecars")
    validator = release["validator_release"]
    approval = ROOT / validator["path"]
    require(approval.resolve().is_relative_to(ROOT / "books/shadowdark/sd/jsonl/validations"),
            "Unexpected Core approval path")
    approval_bytes = approval.read_bytes()
    require("sha256:" + hashlib.sha256(approval_bytes).hexdigest() == validator["checksum"],
            "Core approval checksum mismatch")
    record = json.loads(approval_bytes)
    require(record["review"]["disposition"] == "approved", "Core passages are not approved")
    paths.extend([rules / "registries/books.yaml", rules / "registries/sources.yaml"])
    for code in retrieval.BOOKS:
        base = ROOT / "books/shadowdark" / code.lower()
        paths.append(base / "jsonl/passages.jsonl")
        paths.extend(sorted((base / "packets/incoming").rglob("*.md")))
    pins = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    for name, digest in release["data"].items():
        require("sha256:" + pins[name] == digest, f"{manifest.stem} checksum mismatch: {name}")
    require("sha256:" + pins["books/shadowdark/sd/jsonl/passages.jsonl"] == record["passages"]["checksum"],
            "Core export differs from approved passages")
    pins[str(manifest.relative_to(ROOT))] = hashlib.sha256(raw).hexdigest()
    pins[validator["path"]] = validator["checksum"].removeprefix("sha256:")
    return pins


def read_repository():
    """Verify the canonical export, evidence snapshot and every book before opening Ladybug."""
    pins = fingerprints()
    edges, evidence = retrieval.verified_snapshot()
    rules = retrieval.RULESET
    nodes = json.loads((rules / "canonical/graph.json").read_bytes())["nodes"]
    registry = yaml.safe_load((rules / "registries/books.yaml").read_bytes())
    require(registry["ruleset_id"] == "shadowdark", "Unexpected book registry")
    books = [b for b in registry["books"] if b["citation_code"] in retrieval.BOOKS]
    require(Counter(b["citation_code"] for b in books) == Counter(retrieval.BOOKS),
            "Missing or duplicate registered book")
    passages = []
    for code in retrieval.BOOKS:
        base = ROOT / "books/shadowdark" / code.lower()
        path = base / "jsonl/passages.jsonl"
        if code not in retrieval.SHARED_BOOKS:  # verified_snapshot already replayed the shared books
            errors = validate_passages.validate_jsonl(path, source_dir=base / "packets/incoming")
            require(not errors, f"{code} source replay failed: {errors[:3]}")
        rows = json_lines(path)
        require(rows and all((r["ruleset_id"], r["book_id"], r["citation_code"]) ==
                             ("shadowdark", code.lower(), code) for r in rows), f"Wrong scope: {path}")
        passages.extend(rows)
    links = []
    for code in retrieval.BOOKS:
        base = ROOT / "books/shadowdark" / code.lower()
        folder = base / "jsonl"
        with tempfile.TemporaryDirectory() as tmp:
            rows, report = link_book_edges(code.lower(), rules / "canonical/edges_master.csv",
                                           folder / "passages.jsonl", Path(tmp) / "links.jsonl",
                                           Path(tmp) / "report.json", source_dir=base / "packets/incoming")
        require(rows == json_lines(folder / "edge_passage_links.jsonl")
                and report == json.loads((folder / "edge_link_report.json").read_bytes()),
                f"Stale {code} links or report")
        links.extend(rows)
    require(fingerprints() == pins, "Repository changed during source checks")
    return project(nodes, edges, books, passages, links, evidence, pins)


# Only static schema identifiers enter Cypher. All source values are parameters.
@dataclass(frozen=True)
class Table:
    fields: str = ""
    endpoints: tuple[str, str] | None = None

    @property
    def columns(self):
        names = ["src", "dst"] if self.endpoints else ["id"]
        return names + [field.split(":")[0] for field in self.fields.split()]

    def ddl(self, name):
        if self.endpoints:
            kind = "REL"
            parts = [f"FROM {self.endpoints[0]} TO {self.endpoints[1]}"]
        else:
            kind = "NODE"
            parts = ["id STRING PRIMARY KEY"]
        for spec in self.fields.split():
            col, _, dtype = spec.partition(":")
            parts.append(f"`{col}` {dtype or 'STRING'}")
        return f"CREATE {kind} TABLE {name}({', '.join(parts)})"


TABLES = {
    "Snapshot": Table("inputs"),
    "Book": Table("book_id title source_authority"),
    "Entity": Table("label kind subtype degree:INT64 core_degree:INT64 in_degree:INT64 out_degree:INT64"),
    "Assertion": Table("edge_type book page section status aspect condition polarity match_status "
                       "citation_defect:BOOL semantic_warning edge_json link_json"),
    "Passage": Table("book section context_header text unit_type page_start:INT64 page_end:INT64 "
                     "is_optional:BOOL has_table:BOOL source_id source_file passage_json"),
    "MECHANIC": Table("assertion_id edge_type book status", ("Entity", "Entity")),
    "SUBJECT_OF": Table("", ("Entity", "Assertion")),
    "OBJECT_OF": Table("", ("Entity", "Assertion")),
    "IN_BOOK": Table("", ("Passage", "Book")),
    "NEXT_PASSAGE": Table("", ("Passage", "Passage")),
    "PARENT_OF": Table("", ("Passage", "Passage")),
    "SUPPORTING": Table("", ("Assertion", "Passage")),
    "CITATION": Table("match_status selected:BOOL", ("Assertion", "Passage")),
    "EVIDENCE": Table("role is_primary:BOOL evidence_json", ("Assertion", "Passage")),
}


@dataclass
class Plan:
    rows: dict
    pins: dict
    tables: dict | None = None


def project(nodes, edges, books, passages, links, evidence, pins):
    rows = {name: [] for name in TABLES}

    def add(name, **values):
        rows[name].append({k: values[k] for k in TABLES[name].columns})

    def connect(name, src, dst, **props):
        add(name, src=src, dst=dst, **props)

    add("Snapshot", id="shadowdark", inputs=encode(pins))
    for b in books:
        add("Book", id=b["citation_code"], **b)
    for n in nodes:
        add("Entity", **{"subtype": "", **n})
    for p in passages:
        pid = p["passage_id"]
        add("Passage", id=pid, book=p["citation_code"], passage_json=encode(p), **p)
        connect("IN_BOOK", pid, p["citation_code"])
        if p["next_passage_id"]:
            connect("NEXT_PASSAGE", pid, p["next_passage_id"])
        if p["parent_passage_id"]:
            connect("PARENT_OF", p["parent_passage_id"], pid)

    by_id = {link["assertion_id"]: link for link in links}
    require(len(by_id) == len(links), "Duplicate passage link")
    codes = {book["citation_code"] for book in books}
    for edge in edges:
        aid = compute_assertion_id("shadowdark", edge)
        src, dst = edge["source_id"], edge["target_id"]
        require(edge["book"] in codes, f"Unknown assertion book: {aid}")
        link = by_id.pop(aid, None)
        require(link is not None and link.get("citation_code") == edge["book"], f"Link scope mismatch: {aid}")
        add("Assertion", id=aid, edge_json=encode(edge), link_json=encode(link),
            match_status=link["match_status"], semantic_warning=link.get("semantic_warning", ""),
            citation_defect=link["citation_defect"], **edge)
        connect("MECHANIC", src, dst, assertion_id=aid, **edge)
        connect("SUBJECT_OF", src, aid)
        connect("OBJECT_OF", dst, aid)
        candidates = link["candidate_passage_ids"]
        require(not link["passage_id"] or link["passage_id"] in candidates, "Missing selected citation")
        for pid in candidates:
            connect("CITATION", aid, pid, match_status=link["match_status"],
                    selected=pid == link["passage_id"] and len(candidates) == 1
                    and not link["citation_defect"] and not link.get("semantic_warning"))
        for pid in link.get("supporting_passage_ids", []):
            connect("SUPPORTING", aid, pid)
    require(not by_id, "Orphan passage links")
    for record in evidence:
        connect("EVIDENCE", record["assertion_id"], record["passage_id"],
                role=record["role"], is_primary=record["primary"], evidence_json=encode(record))

    ids = {}
    for name, table in TABLES.items():
        if not table.endpoints:
            ids[name] = {row["id"] for row in rows[name]}
            require(len(ids[name]) == len(rows[name]), f"Duplicate {name} identity")
        else:
            left, right = table.endpoints
            for row in rows[name]:
                require(row["src"] in ids[left] and row["dst"] in ids[right],
                        f"Dangling {name} endpoint: {row['src']} -> {row['dst']}")
    return Plan(rows, pins)


def write_graph(path, plan):
    with ladybug.Database(path, **OPTIONS) as db, ladybug.Connection(db) as conn:
        for name, table in (plan.tables or TABLES).items():
            conn.execute(table.ddl(name))
            props = table.columns[2:] if table.endpoints else table.columns
            values = ", ".join(f"`{k}`: row.`{k}`" for k in props)
            attributes = " {" + values + "}" if props else ""
            query = "UNWIND $batch AS row "
            if table.endpoints:
                left, right = table.endpoints
                query += (f"MATCH (a:{left} {{id: row.src}}), (b:{right} {{id: row.dst}}) "
                          f"CREATE (a)-[:{name}{attributes}]->(b)")
            else:
                query += f"CREATE (:{name}{attributes})"
            rows = plan.rows[name]
            for start in range(0, len(rows), 128):
                conn.execute(query, {"batch": rows[start:start + 128]})


def verify(path, plan):
    """Compare every stored property and relationship, including multiplicities."""
    require(path.is_file(), f"Database does not exist: {path}")
    with ladybug.Database(path, read_only=True, **OPTIONS) as db, ladybug.Connection(db) as conn:
        for name, table in (plan.tables or TABLES).items():
            if table.endpoints:
                left, right = table.endpoints
                pattern = f"(a:{left})-[r:{name}]->(b:{right})"
                fields = ["a.id", "b.id"] + [f"r.`{k}`" for k in table.columns[2:]]
            else:
                pattern = f"(r:{name})"
                fields = [f"r.`{k}`" for k in table.columns]
            result = conn.execute(f"MATCH {pattern} RETURN " + ", ".join(fields))
            actual = Counter(map(tuple, result.get_all()))
            expected = Counter(tuple(row[k] for k in table.columns) for row in plan.rows[name])
            require(actual == expected, f"Database parity failed for {name}")


def build(path, plan, current_inputs):
    """Publish a closed, verified database without replacing any existing file."""
    require(not path.exists(), f"Destination exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / path.name
        write_graph(staged, plan)
        verify(staged, plan)
        require(current_inputs() == plan.pins, "Inputs changed before publication")
        os.link(staged, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["preflight", "build", "verify"],
                        help="preflight validates inputs without opening or creating a database")
    parser.add_argument("--integration", help="Require this live integration and use its own database file")
    args = parser.parse_args(argv)
    try:
        target = database_path(args.integration)
    except ValueError as error:
        parser.error(str(error))
    if args.command == "build" and target.exists():
        parser.error(f"{target} already exists. Use verify to check it.")
    plan = read_repository()
    manifest = next(k for k in plan.pins if k.startswith("rulesets/shadowdark/manifests/"))
    if args.integration is not None and args.integration != Path(manifest).stem:
        parser.error(f"Live integration is {Path(manifest).stem}, requested {args.integration}")
    if args.command == "build":
        build(target, plan, fingerprints)
    elif args.command == "verify":
        verify(target, plan)
        require(fingerprints() == plan.pins, "Inputs changed during verification")
    print(json.dumps({
        "command": args.command, "integration": Path(manifest).stem,
        "manifest_sha256": plan.pins[manifest],
        "verified_database": None if args.command == "preflight" else str(target),
        "counts": {k: len(v) for k, v in plan.rows.items()},
        "selected_citations": sum(r["selected"] for r in plan.rows["CITATION"]),
        "citation_defects": sum(r["citation_defect"] for r in plan.rows["Assertion"]),
        "semantic_warnings": sum(bool(r["semantic_warning"]) for r in plan.rows["Assertion"]),
    }, indent=2))


if __name__ == "__main__":
    main()
