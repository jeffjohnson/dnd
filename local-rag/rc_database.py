"""Disposable approved Rules Cyclopedia source database. No rules assertions."""
import argparse
from hashlib import sha256
import json
import re
import subprocess

from build_database import HERE, ROOT, Plan, Table, build, encode, require, verify

BASE = ROOT / "books/basicdnd/rc"
SOURCE = "rc-steward-intake"
XML = BASE / "source" / SOURCE / "RC.xml"
TABLES = {
    "Release": Table("pins"),
    "Passage": Table("section unit_type context_header text page_start:INT64 page_end:INT64 "
                     "is_optional:BOOL tradition level:INT64 reversible:BOOL family passage_json metadata_json"),
    "Erratum": Table("kind original rationale"),
    "Page": Table("number:INT64"),
    "CITES": Table("", ("Passage", "Page")),
    "CHANGE": Table("block_id position:INT64 element corrected", ("Passage", "Erratum")),
    "PARENT_OF": Table("", ("Passage", "Passage")),
    "NEXT": Table("", ("Passage", "Passage")),
}


def checksum(path):
    return "sha256:" + sha256(path.read_bytes()).hexdigest()


def inputs(revision, validation_sha):
    require(re.fullmatch(r"r\d{2,}", revision), "Invalid revision")
    folder = BASE / "jsonl/candidates" / SOURCE / revision
    validation = BASE / "jsonl/validations" / SOURCE / (revision + ".json")
    require(validation.is_file() and checksum(validation) == validation_sha, "Missing or changed validation")
    require(json.loads(validation.read_bytes())["review"]["disposition"] == "approved", "Revision unapproved")
    # Use the ingestion environment to replay the approved release before opening Ladybug.
    subprocess.run([ROOT / ".venv/bin/python", ROOT / "tooling/common/ingest.py", "verify-release",
                    validation, "--checksum", validation_sha], check=True, stdout=subprocess.DEVNULL)
    structure = json.loads((folder / "structure.json").read_bytes())
    require(structure["coverage"] == "whole_book" and structure["adapter"] == "bookset-xml",
            "Expected the whole XML book")
    require(checksum(ROOT/"RC.xml") == checksum(XML), "Root RC.xml has changed since release")
    paths = [validation, XML, XML.with_name("bookset.xsd"), folder/"structure.json",
             folder/"conversion.json", folder/"passages.jsonl", folder/"passage_metadata.jsonl"]
    pins = {str(p.relative_to(ROOT)): checksum(p) for p in paths}
    return folder, pins


def project(folder, pins):
    rows = {name: [] for name in TABLES}
    rows["Release"].append(dict(id=folder.name, pins=encode(pins)))
    definitions, pages = {}, set()
    with (folder/"passages.jsonl").open() as passages, (folder/"passage_metadata.jsonl").open() as metadata:
        for primary, auxiliary in zip(passages, metadata, strict=True):
            p, m = json.loads(primary), json.loads(auxiliary)
            key = p["passage_id"]
            require(key == m["passage_id"] and sha256(p["text"].encode()).hexdigest() == m["text_sha256"],
                    f"Incorrect metadata for {key}")
            spell = m.get("spell", {})
            row = {k:p[k] for k in ("section","unit_type","context_header","text","page_start","page_end","is_optional")}
            rows["Passage"].append(dict(row, id=key, tradition=spell.get("tradition",""),
                level=spell.get("level",0), reversible=spell.get("reversible",False),
                family=m.get("monster_group") or "", passage_json=primary.rstrip("\n"),
                metadata_json=auxiliary.rstrip("\n")))
            if p["parent_passage_id"]:
                rows["PARENT_OF"].append(dict(src=p["parent_passage_id"], dst=key))
            if p["next_passage_id"]:
                rows["NEXT"].append(dict(src=key, dst=p["next_passage_id"]))
            for page in m["pages"]:
                pages.add(page)
                rows["CITES"].append(dict(src=key, dst=str(page)))
            for block in m["blocks"]:
                for change in block["changes"]:
                    ref = change["id"]
                    definition = m["errata"][ref]
                    require(definitions.setdefault(ref, definition) == definition, f"Conflicting {ref}")
                    rows["CHANGE"].append(dict(src=key, dst=ref, block_id=block["block_id"],
                        **{k: change[k] for k in ("position", "element", "corrected")}))
    rows["Page"] = [dict(id=str(n), number=n) for n in sorted(pages)]
    rows["Erratum"] = [dict(id=k, **d) for k,d in definitions.items()]
    return Plan(rows, pins, TABLES)


def arguments(parser):
    parser.add_argument("revision")
    parser.add_argument("--checksum", required=True, help="SHA-256 pin of approved Validator record")


def database(args):
    return HERE / "databases" / f"basicdnd-rc-{args.revision}.lbug"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["build","verify"])
    arguments(parser)
    args = parser.parse_args()
    def load():
        return inputs(args.revision, args.checksum)
    plan = project(*load())
    if args.action == "build":
        build(database(args), plan, lambda: load()[1])
    verify(database(args), plan)
    print(encode({k:len(v) for k,v in plan.rows.items()}))
