"""Read-only dependency screening and reconciliation. See contracts/MECHANICAL_COVERAGE.md."""
import argparse
from collections import defaultdict, Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
CUES = re.compile(
    r"\b(?:if|when|whenever|while|unless|until|after|before|must|requires?|only|cannot|"
    r"can['ʼ’]t|may|can|increases?|reduces?|doubles?|replaces?|modif(?:y|ies)|adds?|"
    r"spends?|expends?|loses?|consumes?|sacrifices?|instead|except|immune|unaffected|"
    r"dies?|becomes?|gains?|regains?|suffers?|triggers?|ends?|grants?|deals?|"
    r"restores?|takes?|rerolls?|bonus|penalty|advantage|disadvantage)\b", re.I)
WORDS = re.compile(r"\w+(?:['ʼ’]\w+)*")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def words(s):
    return WORDS.findall(s.casefold().replace("ʼ", "'").replace("’", "'"))


def lexicon(labels, aliases):
    # Traverse all matching prefixes, retaining shorter and ambiguous identities.
    tree = {}
    require(set(aliases) <= labels.keys(), "Alias references an unknown node")
    for node, label in labels.items():
        names = aliases.get(node, [])
        require(isinstance(names, list), node)
        for name in [label, *names]:
            branch = tree
            for word in words(name):
                branch = branch.setdefault(word, {})
            branch.setdefault(None, set()).add(node)
    return tree


def mentions(tree, line):
    tokens = words(line)
    for start in range(len(tokens)):
        branch = tree
        for i in range(start, len(tokens)):
            branch = branch.get(tokens[i])
            if branch is None:
                break
            yield from branch.get(None, ())


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def records(path):
    with path.open(encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def scan(root, ruleset, only=None, blind=False):
    require(re.fullmatch(r"[a-z0-9_-]+", ruleset), "Invalid ruleset")
    base = root / "rulesets" / ruleset
    pins = {}

    def pin(path):
        pins[str(path.relative_to(root))] = sha(path)
        return path

    def csv_rows(name):
        with pin(base / "canonical" / name).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    labels, names, edges = {}, {}, []
    if not blind:
        for node in csv_rows("nodes_master.csv"):
            require(node["id"] not in labels, "Duplicate node")
            labels[node["id"]] = node["label"]
        edges = csv_rows("edges_master.csv")
        aliases = base / "profiles/mechanical_aliases.json"
        if aliases.exists():
            profile = json.loads(pin(aliases).read_bytes())
            require(profile["ruleset_id"] == ruleset and profile["version"] == "1.0", "Alias scope")
            names = profile["aliases"]
    tree = lexicon(labels, names)
    folders = sorted((root / "books" / ruleset).glob("*/jsonl/passages.jsonl"))
    passages, units, books = {}, {}, Counter()
    for path in folders:
        book = path.parents[1].name
        for p in records(pin(path)):
            pid = p["passage_id"]
            code = p["citation_code"]
            require(p["ruleset_id"] == ruleset and p["book_id"] == book and pid not in passages, pid)
            passages[pid] = (book, code, p["source_id"], p["source_sha256"])
            books[code] += 1
            if only is not None and pid not in only:
                continue
            hits, numbered = {}, []
            for n, line in enumerate(p["text"].splitlines(), 1):
                if line.strip():
                    numbered.append(n)
                names = sorted(set(mentions(tree, line)))
                cues = sorted({m[0].casefold() for m in CUES.finditer(line)})
                if names or cues:
                    hits[str(n)] = dict(nodes=names, cues=cues)
            units[pid] = dict(page=p["page_start"], book=code, lines=hits, source_lines=numbered)
    require(units and (only is None or set(units) == only), "Empty or unknown passage scope")
    sources = {str(p.relative_to(root)): pins[str(p.relative_to(root))] for p in folders}
    identity = [ruleset, sources, sorted(units)]
    source_hash = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    if blind:
        return dict(ruleset=ruleset, source_snapshot=source_hash, units=units), {}
    links, cites, failures = {}, defaultdict(set), []
    for path in folders:
        sidecar = path.with_name("edge_passage_links.jsonl")
        if not sidecar.exists():
            continue
        for link in records(pin(sidecar)):
            n = link["edge_csv_line"]
            require(2 <= n <= len(edges) + 1, f"Unknown CSV line {n}")
            row = edges[n-2]
            aid = link["assertion_id"]
            require(aid and n not in links and link["ruleset_id"] == ruleset
                    and link["book_id"] == path.parents[1].name
                    and link["citation_code"] == row["book"], f"Invalid link {n}")
            for field in ("source_id", "target_id", "edge_type", "aspect", "condition"):
                key = {"source_id":"source_node_id", "target_id":"target_node_id"}.get(field, field)
                require(link[key] == row[field], f"Stale {field} at {n}")
            if ruleset == "shadowdark":
                from shadowdark.assertions import compute_assertion_id
                require(aid == compute_assertion_id(ruleset, row), f"Stale ID at {n}")
            links[n] = aid
            ids = link["candidate_passage_ids"]
            for pid in ids:
                require(passages[pid][:3] == (link["book_id"], row["book"], link["source_id"]), pid)
            if (link.get("citation_defect") or link.get("semantic_warning") or not ids
                    or str(link["cited_page"]) != row["page"] or link["cited_section"] != row["section"]
                    or link["edge_status"] != row["status"]):
                failures.append(n)
            elif len(ids) == 1 and ids[0] == link["passage_id"]:
                cites[ids[0]].add(aid)
            elif link["match_status"] != "multi_passage_shared" or link["passage_id"] is not None:
                failures.append(n)
    graph = {}
    for n, row in enumerate(edges, 2):
        src, dst = row["source_id"], row["target_id"]
        require(src in labels and dst in labels, f"Unknown endpoint at {n}")
        if n not in links:
            failures.append(n)
            continue
        aid = links[n]
        require(aid not in graph, f"Duplicate assertion {aid}")
        graph[aid] = (src, row["edge_type"], dst)
    evidence = base / "cross-book/assertion_evidence.jsonl"
    if evidence.exists():
        for ev in records(pin(evidence)):
            pid, aid = ev["passage_id"], ev["assertion_id"]
            require(ev["ruleset_id"] == ruleset and passages[pid][1:] ==
                    (ev["book"], ev["source_id"], ev["source_sha256"]) and
                    graph[aid] == (ev["source_node_id"], ev["edge_type"], ev["target_node_id"]), pid)
            if ev["role"] == "support":
                cites[pid].add(aid)
    for pid, unit in units.items():
        unit["selected"] = sorted(cites[pid])
        local = {node for aid in cites[pid] for node in graph[aid][::2]}
        matched = {node for line in unit["lines"].values() for node in line["nodes"]}
        unit["unlinked_mentions"] = sorted(matched - local)
    require(all(sha(root / k) == h for k, h in pins.items()), "Inputs changed during scan")
    metrics = defaultdict(Counter)
    for unit in units.values():
        for node in {n for hit in unit["lines"].values() for n in hit["nodes"]}:
            metrics[node]["mentions"] += 1
            if node in unit["unlinked_mentions"]:
                metrics[node]["without_local_link"] += 1
    scope = dict(ruleset=ruleset, inputs=pins, passages=sorted(units), tool=sha(Path(__file__)))
    snapshot = hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    return dict(version=1, source_snapshot=source_hash, ruleset=ruleset, snapshot=snapshot, inputs=pins, corpus=books,
                passages=len(units), candidate_lines=sum(len(u["lines"]) for u in units.values()),
                nonblank_lines=sum(len(u["source_lines"]) for u in units.values()),
                zero_hit_passages=sum(not u["lines"] for u in units.values()),
                node_screen=metrics, assertions=len(edges), citation_failures=failures, units=units), graph


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def reconcile(report, graph, inventories, resolution):
    """Match two separately captured source inventories by explicit adjudication."""
    units = report["units"]
    require(not report["citation_failures"], "Missing or defective citation links")
    require(resolution["snapshot"] == report["snapshot"], "Stale resolution")
    require(set(inventories) == {"analyst", "reviewer"}, "Two inventories required")
    actors, effects = set(), {}
    for role, inv in inventories.items():
        require(inv["role"] == role and nonblank(inv["actor"]), role)
        actors.add(inv["actor"].strip().casefold())
        require(inv["source_snapshot"] == report["source_snapshot"] and set(inv["units"]) == set(units),
                f"Stale or incomplete {role} inventory")
        for pid, unit in units.items():
            lines = set()
            entries = inv["units"][pid]
            require(isinstance(entries, list) and entries, f"Unexamined {pid}")
            for row in entries:
                require(nonblank(row["effect"]) and nonblank(row["id"]), pid)
                ref = role + "/" + row["id"]
                require(ref not in effects, ref)
                effects[ref] = pid
                require(isinstance(row["lines"], list) and all(type(n) is int for n in row["lines"]), ref)
                require(row["lines"] or not unit["source_lines"], ref)
                lines.update(row["lines"])
            require(set(unit["source_lines"]) == lines, f"Unexamined candidates in {pid}")
    require(len(actors) == 2, "Independent actors required")
    dispositions = Counter()
    reconciled = set()
    tests = set()
    for row in resolution["decisions"]:
        pid = row["source_ref"]
        require(nonblank(row["basis"]) and nonblank(row["effect"]) and row["findings"], pid)
        for ref in row["findings"]:
            require(ref not in reconciled and effects[ref] == pid, ref)
            reconciled.add(ref)
        kind = row["disposition"]
        dispositions[kind] += 1
        if kind == "excluded":
            require(not row.get("references") and row["reason"] in
                    {"nonmechanical", "numeric", "out_of_scope", "mention_only"}, pid)
            continue
        require(kind == "represented" and nonblank(row["impact"]), f"Unresolved {pid}")
        refs = row["references"]
        require(isinstance(refs, list) and refs and len(set(refs)) == len(refs), pid)
        node = row["remove"]
        require(refs[0] in units[pid]["selected"], f"No direct support at {pid}")
        visited = {node}
        for aid in refs:
            src, rel, dst = graph[aid]
            require(rel != "CROSS_REFERENCES" and node in (src, dst), f"Broken path {aid}")
            node = dst if node == src else src
            require(node not in visited, f"Cyclic path {aid}")
            visited.add(node)
        require(node == row["affected"] and node != row["remove"], f"Wrong impact at {pid}")
        key = (pid, row["remove"], tuple(refs))
        require(key not in tests, f"Duplicate removal test at {pid}")
        tests.add(key)
    require(reconciled == effects.keys(), "Unreconciled independent findings")
    return dict(accounted_passages=len(units), reconciled_findings=len(reconciled),
                dispositions=dispositions, removal_tests=len(tests))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ruleset")
    parser.add_argument("--scope", type=Path, help="One in-scope passage ID per line")
    parser.add_argument("--blind", action="store_true", help="Source inventory without graph access")
    parser.add_argument("--check", type=Path, help="Directory with independent inventories and resolution")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    only = set(args.scope.read_text().splitlines()) if args.scope else None
    require(not (args.blind and args.check), "Choose blind extraction or reconciliation")
    report, graph = scan(ROOT, args.ruleset, only, args.blind)
    report["status"] = "unreviewed"
    if args.check:
        paths = {name: args.check / (name + ".json") for name in ("analyst", "reviewer", "resolution")}
        files = {name: path.read_bytes() for name, path in paths.items()}
        docs = {name: json.loads(raw) for name, raw in files.items()}
        resolution = docs.pop("resolution")
        hashes = {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}
        require(resolution["inventories"] == {name: hashes[name] for name in docs}, "Inventory drift")
        report["review_files"] = hashes
        report["review"] = reconcile(report, graph, docs, resolution)
        report["status"] = "structural_checks_passed"
    if args.summary:
        del report["units"]
        report.pop("node_screen", None)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, AttributeError, csv.Error) as error:
        sys.exit(f"Mechanical audit blocked: {error}")
