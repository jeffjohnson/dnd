"""Compare approved Ladybug source retrieval with direct XML searches and JSONL."""
import argparse
from collections import Counter
from contextlib import contextmanager
import json
from statistics import median
from time import perf_counter
import xml.etree.ElementTree as ET

import ladybug
from build_database import OPTIONS, require, verify
from rc_database import XML, arguments, database, inputs, project

# Answers consist of comparable facts from the actual source, not just row counts.
# The XML arm uses no converter, JSONL, passage IDs or generated metadata.
CASES = [
    ("spell", "Wish"), ("spell", "Fireball"), ("spell", "Prismatic Wall"),
    ("spell", "Dispel Magic"), ("spell", "Cure Light Wounds"),
    ("monster", "Huge Red Dragon"), ("monster", "Manticore"),
    ("table", "Fighter Saving Throws Table"), ("table", "Tactics Table (Optional)"),
    ("table", "Clerics and the Create Food Spell Table"),
    ("errata", "r031"), ("errata", "r043"), ("errata", "r251"),
    *(("phrase", term) for term in ("saving throw vs. spells", "weapon mastery", "morale check",
        "death ray or poison", "turn undead", "magical research", "holy symbol", "reverse gravity",
        "cure light wounds")),
    ("spell", "Nonexistent Spell Negative Control"),
]


def read_xml():
    return ET.parse(XML).getroot()[0]


def stream_xml():
    """Yield one book child at a time and release it before reading the next."""
    stack = []
    for event, node in ET.iterparse(XML, events=("start", "end")):
        if event == "start":
            stack.append(node)
        else:
            if len(stack) == 3:
                yield node
                stack[-2].remove(node)
                node.clear()
            stack.pop()


def plain(e):
    return " ".join("".join(e.itertext()).split())


def search_xml(tree, kind, term):
    if kind == "errata":
        return sorted((x.findtext("{*}text"), x.findtext("{*}rationale"))
                      for parent in tree if parent.tag.endswith("}refs")
                      for x in parent.findall("{*}ref") if x.get("id") == term)
    if kind == "phrase":
        return sum(plain(x).lower().count(term) for x in tree if not x.tag.endswith("}refs"))
    hits = []
    for top in tree:
        page = int(top.get("page") or top.get("startPage") or 0)
        if kind == "monster":
            targets = [top] if top.tag.endswith("}monster") else top.findall("{*}monster")
        else:
            targets = top.findall("{*}"+kind)
        for x in targets:
            key = x.find("{*}caption" if kind == "table" else "{*}name")
            if key is None or plain(key) != term:
                continue
            if kind == "spell":
                hits.append((page, x.get("type"), int(x.get("level")), plain(x.find("{*}range")),
                             plain(x.find("{*}duration")), plain(x.find("{*}effect"))))
            elif kind == "monster":
                hits.append((page, plain(x.find("{*}armorClass")), plain(x.find("{*}hitDice")),
                             plain(x.find("{*}saveAs"))))
            else:
                hits.append((page, tuple(tuple(plain(c) for c in tr)
                                         for tr in x.findall("{*}*/{*}tr"))))
    return sorted(hits)


def extract(kind, row):
    page, tradition, level, text = row
    if kind == "table":
        return (page, tuple(tuple(c.strip().replace("*","") for c in line[1:-1].split("|"))
                            for line in text.splitlines() if line.startswith("|")))
    fields = dict(line.split(": ",1) for line in text.splitlines() if ": " in line)
    if kind == "spell":
        return (page, tradition, level, *(fields[k].replace("*","") for k in ("Range","Duration","Effect")))
    return (page, fields["Armor Class"], fields["Hit Dice"], fields["Save As"])


def search_db(conn, kind, term):
    if kind == "phrase":
        rows = conn.execute("MATCH (p:Passage) WHERE lower(p.text) CONTAINS $term RETURN p.text",
                            {"term": term}).get_all()
        return sum(text.lower().count(term) for text, in rows)
    if kind == "errata":
        return sorted(map(tuple, conn.execute("MATCH (e:Erratum {id:$term}) RETURN e.original,e.rationale",
                                              {"term":term}).get_all()))
    rows = conn.execute("MATCH (p:Passage) WHERE p.section=$term AND p.unit_type=$kind "
                        "RETURN p.page_start,p.tradition,p.level,p.text",
                        {"term":term, "kind":kind}).get_all()
    return sorted(extract(kind, r) for r in rows)


@contextmanager
def connect(path):
    with ladybug.Database(path, read_only=True, **OPTIONS) as db, ladybug.Connection(db) as conn:
        yield conn


def exhaustive(conn, tree):
    names = Counter()
    spells = Counter()
    for x in tree.findall(".//{*}monster"):
        names[plain(x.find("{*}name"))] += 1
    for x in tree.findall(".//{*}spell"):
        if x.find("{*}name") is not None:
            spells[plain(x.find("{*}name")), x.get("type"), int(x.get("level")),
                   x.get("reversible") == "true"] += 1
    require(names == Counter(v[0] for v in conn.execute(
        "MATCH (p:Passage) WHERE p.unit_type='monster' RETURN p.section").get_all()), "Monster drift")
    require(spells == Counter(map(tuple,conn.execute(
        "MATCH (p:Passage) WHERE p.unit_type='spell' RETURN p.section,p.tradition,p.level,p.reversible").get_all())),
        "Spell drift")
    defs = Counter((x.get("id"),x.findtext("{*}text"),x.findtext("{*}rationale"))
                   for x in tree.findall("{*}refs/{*}ref"))
    require(defs == Counter(map(tuple,conn.execute(
        "MATCH (e:Erratum) RETURN e.id,e.original,e.rationale").get_all())), "Errata definition drift")
    uses = Counter((k,e.tag.split("}")[-1],plain(e)) for e in tree.iter() for k in e.get("ref","").split())
    require(uses == Counter(map(tuple,conn.execute(
        "MATCH (:Passage)-[c:CHANGE]->(e:Erratum) RETURN e.id,c.element,c.corrected").get_all())),
        "Errata use drift")
    return dict(monsters=names.total(), spells=spells.total(), definitions=defs.total(), uses=uses.total())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    arguments(parser)
    parser.add_argument("--repeats", type=int, default=10)
    args = parser.parse_args()
    require(args.repeats>0, "Positive repeat count required")
    folder, pins = inputs(args.revision, args.checksum)
    plan = project(folder, pins)
    path = database(args)
    verify(path, plan)
    tree = read_xml()
    report = dict(revision=args.revision, pins=pins, repeats=args.repeats,
                  rows={k:len(v) for k,v in plan.rows.items()}, cases=[])
    for kind, term in CASES:
        result = search_xml(tree, kind, term)
        require(bool(result) == ("Negative Control" not in term), f"Unexpected XML result: {term}")
        report["cases"].append(dict(kind=kind, term=term, hits=result if kind=="phrase" else len(result), median_ms={}))
    for mode in ("ladybug_open","ladybug_reopen","xml_cached","xml_fresh","xml_stream"):
        samples = []
        def run(conn=None):
            for case in report["cases"]:
                kind, term = case["kind"], case["term"]
                expected = search_xml(tree,kind,term)
                times = []
                for i in range(args.repeats+1):
                    start = perf_counter()
                    if mode=="xml_stream":
                        actual = search_xml(stream_xml(),kind,term)
                    elif mode.startswith("xml"):
                        actual = search_xml(tree if mode=="xml_cached" else read_xml(), kind, term)
                    elif mode=="ladybug_open":
                        actual = search_db(conn,kind,term)
                    else:
                        with connect(path) as fresh:
                            actual = search_db(fresh,kind,term)
                    elapsed = (perf_counter()-start)*1000
                    require(actual==expected, f"{mode}: {term}: {str(actual)[:350]} != {str(expected)[:350]}")
                    if i:
                        times.append(elapsed)
                case["median_ms"][mode] = round(median(times),4)
                samples.append(median(times))
        if mode=="ladybug_open":
            with connect(path) as conn:
                report["xml_parity"] = exhaustive(conn, tree)
                run(conn)
        else:
            run()
        report.setdefault("median_of_case_medians_ms",{})[mode] = round(median(samples),4)
    require(inputs(args.revision,args.checksum)[1]==pins, "Release changed during timing")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
