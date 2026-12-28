"""Plan, publish and replay one book-scoped passage submission."""
from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator
import validate_passages as vp
from artifact_io import Output, digest, json_bytes, load_mapping, publish, verify_inputs
from . import adapters
from .adapters import require

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = ROOT/"schemas/common"
SCOPE = ("schema_version", "constitution_version", "ruleset_id", "book_id", "source_id", "revision")
VERSION = "1.0"


def subset(doc, keys):
    return {k: doc[k] for k in keys}


def decode(data):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "Duplicate JSON key")
        return obj
    return json.loads(data, object_pairs_hook=unique)


@cache
def validator(kind):
    schema = decode((SCHEMAS/f"{kind}.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate(kind, doc):
    error = next(validator(kind).iter_errors(doc), None)
    if error:
        raise ValueError(f"{kind} {error.json_path}: {error.message[:240]}")


def actor(name, session):
    require(session and session.strip(), "Provide a real session ID")
    return dict(actor=name, session_sha256=digest(session.encode()))


def pin(path, data):
    return dict(path=path.as_posix(), checksum=digest(data))


def independent(producer, reviewer):
    require(producer["actor"] != reviewer["actor"] and
            producer["session_sha256"] != reviewer["session_sha256"],
            "Independent Validator required: actor and session must both differ")


@dataclass(frozen=True)
class Job:
    root: Path
    ruleset: str
    book: str
    source: str
    revision: int

    def __post_init__(self):
        for value in (self.ruleset, self.book, self.source):
            require(re.fullmatch("[a-z0-9]+(?:-[a-z0-9]+)*", value), "Invalid scope identifier")
        require(type(self.revision) is int and self.revision > 0, "Invalid revision")

    @classmethod
    def from_doc(cls, root, doc):
        return cls(root, doc["ruleset_id"], doc["book_id"], doc["source_id"], doc["revision"])

    @property
    def home(self):
        return Path("books")/self.ruleset/self.book

    @property
    def registry(self):
        return Path("rulesets")/self.ruleset/"registries"

    @property
    def candidate(self):
        return self.home/"jsonl/candidates"/self.source/f"r{self.revision:02d}"

    @property
    def validation(self):
        return self.home/"jsonl/validations"/self.source/f"r{self.revision:02d}.json"

    def safe(self, rel):
        p = self.root/rel
        require(not Path(rel).is_absolute() and ".." not in Path(rel).parts and
                p.resolve() == p and p.is_relative_to(self.root), f"Unsafe path: {rel}")
        return p

    def read(self, rel):
        return self.safe(rel).read_bytes()

    def history(self):
        """Verify immutable links without replaying superseded source bytes."""
        previous = None
        for revision in range(1, self.revision):
            prior = Job(self.root, self.ruleset, self.book, self.source, revision)
            record = prior.read(prior.validation)
            signed = decode(record)
            validate("passage-validation", signed)
            require(Job.from_doc(self.root, signed) == prior, "Foreign predecessor")
            independent(signed["producer"], signed["validator"])
            components = {}
            for key, name in [("structure", "structure.json"), ("conversion", "conversion.json"),
                              ("passages", "passages.jsonl")]:
                rel = prior.candidate/name
                data = prior.read(rel)
                require(signed[key] == pin(rel, data), f"Predecessor {key} changed")
                if key != "passages":
                    components[key] = decode(data)
            structure, report = components["structure"], components["conversion"]
            validate("document-structure", structure)
            validate("passage-conversion", report)
            shared = SCOPE + ("producer", "coverage")
            require(subset(signed, shared) == subset(report, shared) == subset(structure, shared),
                    "Predecessor scope or producer mismatch")
            require(signed["review"]["conversion_checksum"] == signed["conversion"]["checksum"]
                    and all(report[k] == signed[k] for k in ("structure", "passages", "counts")),
                    "Predecessor review does not match conversion")
            require(structure["predecessor"] == previous, "Broken predecessor chain")
            previous = pin(prior.validation, record)
        return previous

    def inventory(self, source_dir, xsd, adopt):
        require(source_dir in (f"source/{self.source}", "packets/completed", "packets/incoming"),
                "Use source/<source-id> or a book packet input directory")
        directory = self.safe(self.home/source_dir)
        require(directory.is_dir(), "Missing source directory")
        inputs = [self.home/"book.yaml", self.registry.parent/"ruleset.yaml",
                  self.registry/"books.yaml", self.registry/"sources.yaml"]
        if xsd is not None:
            require(source_dir == f"source/{self.source}" and xsd.endswith(".xsd") and
                    Path(xsd).name == xsd, "Use a standalone XSD next to the XML")
            inputs.append(self.home/source_dir/xsd)
        if adopt:
            inputs.append(self.home/"jsonl/passages.jsonl")
        files = []
        for path in sorted(directory.rglob("*")):
            require(not path.is_symlink(), f"Symlink in inventory: {path}")
            if path.is_dir():
                continue
            suffix = path.suffix.lower()
            if suffix in (".xml", ".md", ".markdown"):
                require(path.suffix == (".xml" if xsd else ".md"), "Mixed or unsupported inventory")
                files.append(path)
                inputs.append(path.relative_to(self.root))
            elif path.name == "packet.yaml":
                require(path.with_name("source.md").is_file(), "Packet metadata without source")
        require(files, f"No supported sources in {directory}")
        if any(f.parent != directory for f in files):
            require(not xsd and files == sorted(directory.glob("PKT-*/source.md")),
                    "Mixed flat and nested input or unsupported nesting")
            inputs.extend(p.with_name("packet.yaml").relative_to(self.root) for p in files)
        else:
            require(not (directory/"packet.yaml").exists(), "Ambiguous flat packet metadata")
        return directory, files, {str(p): digest(self.read(p)) for p in inputs}

    def plan(self, producer, source_dir, coverage, *, xsd=None, adopt=False, adjustments=None):
        directory, files, inputs = self.inventory(source_dir, xsd, adopt)
        book = load_mapping(self.safe(self.home/"book.yaml"))
        rules = load_mapping(self.safe(self.registry.parent/"ruleset.yaml"))
        books = load_mapping(self.safe(self.registry/"books.yaml"))
        sources = load_mapping(self.safe(self.registry/"sources.yaml"))
        require(all(doc["ruleset_id"] == self.ruleset for doc in (book, rules, books, sources))
                and book["book_id"] == self.book, "Book or registry scope mismatch")
        meta, = [b for b in books["books"] if b["book_id"] == self.book]
        registered, = [s for s in sources["sources"] if s["source_id"] == self.source]
        require(registered["book_id"] == self.book and registered["citation_code"] == meta["citation_code"],
                "Source registration mismatch")
        identity = dict(ruleset_id=self.ruleset, book_id=self.book, citation_code=meta["citation_code"],
                        source_id=self.source, book_title=meta["title"])
        schema = self.home/source_dir/xsd if xsd else None
        if schema:
            proposal = adapters.xml(files, self.safe(schema), identity)
        else:
            unique = (book.get("default_source_id") == self.source and
                      sum(s["book_id"] == self.book for s in sources["sources"]) == 1)
            proposal = adapters.markdown(directory, files, identity, unique)
        changes = adjustments if adjustments is not None else []
        proposal.adjust(changes, self.book)
        existing = self.home/"jsonl/passages.jsonl"
        doc = dict(schema_version="1.0", constitution_version=str(rules["constitution_version"]),
                   **identity, revision=self.revision, predecessor=self.history(), producer=producer,
                   coverage=coverage, source_dir=source_dir, format="xml" if xsd else "markdown",
                   adapter=("bookset-xml" if proposal.metadata else "section-xml") if xsd else f"{self.ruleset}-markdown",
                   adapter_version="1.1" if proposal.metadata else VERSION,
                   passage_schema_version="1.0", inputs=inputs,
                   schema_file=pin(schema, self.read(schema)) if schema else None,
                   adopt=pin(existing, self.read(existing)) if adopt else None,
                   files=proposal.files, exclusions=proposal.exclusions, adjustments=changes,
                   sections=proposal.sections)
        validate("document-structure", doc)
        verify_inputs(self.root, inputs)
        return doc, proposal

    def reproduce(self, doc, *, with_metadata=False):
        validate("document-structure", doc)
        schema = doc["schema_file"]
        expected, source = self.plan(doc["producer"], doc["source_dir"], doc["coverage"],
                                     xsd=Path(schema["path"]).name if schema else None,
                                     adopt=bool(doc["adopt"]), adjustments=doc["adjustments"])
        for key in expected:
            require(doc[key] == expected[key], f"Structure replay mismatch: {key}")
        rows = render(doc, source)
        data = b"".join((json.dumps(r, ensure_ascii=False)+"\n").encode() for r in rows)
        if doc["adopt"]:
            require(digest(data) == doc["adopt"]["checksum"], "Existing JSONL differs from source replay")
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp)/"passages.jsonl"
            staged.write_bytes(data)
            # XML has already been XSD-checked and rebuilt from every element.
            errors = vp.validate_jsonl(staged, registries_dir=self.safe(self.registry),
                                      structured=True,
                                      source_dir=None if schema else self.safe(self.home/doc["source_dir"]))
            require(not errors, f"Passage validation: {errors[:4]}")
        return (data, rows, source.metadata) if with_metadata else (data, rows)

    def report(self, structure, data, rows):
        doc = decode(structure)
        previous = {}
        if doc["predecessor"]:
            prior = Job(self.root, self.ruleset, self.book, self.source, self.revision - 1)
            old = prior.read(prior.candidate/"passages.jsonl")
            previous = {r["passage_id"]: r for r in map(decode, old.splitlines())}
        current = {r["passage_id"]: r for r in rows}
        delta = dict(added=sorted(current.keys()-previous.keys()), removed=sorted(previous.keys()-current.keys()),
                     changed=sorted(i for i in previous.keys() & current.keys() if previous[i] != current[i]))
        counts = dict(files=len(doc["files"]), blocks=sum(f["blocks"] for f in doc["files"]),
                      excluded_spans=len(doc["exclusions"]), passages=len(rows),
                      by_type=dict(sorted(Counter(r["unit_type"] for r in rows).items())),
                      page_start=min(r["page_start"] for r in rows), page_end=max(r["page_end"] for r in rows),
                      optional=sum(r["is_optional"] for r in rows))
        report = dict(**subset(doc, SCOPE+("producer","coverage","adapter","adapter_version")),
                      structure=pin(self.candidate/"structure.json", structure),
                      passages=pin(self.candidate/"passages.jsonl", data),
                      command=f"ingest.py build {self.candidate}/structure.json --actor {doc['producer']['actor']}",
                      counts=counts,
                      source_replay="passed", status="pending_validation", changes=delta, findings=[])
        validate("passage-conversion", report)
        return report

    def build(self, doc, producer):
        require(doc["producer"] == producer, "Only the planning actor and session can submit this candidate")
        data, rows, metadata = self.reproduce(doc, with_metadata=True)
        structure = json_bytes(doc)
        report = self.report(structure, data, rows)
        paths = [self.safe(self.candidate/f) for f in ("structure.json","passages.jsonl","conversion.json")]
        outputs = [Output(p, b) for p,b in zip(paths, (structure, data, json_bytes(report)), strict=True)]
        if metadata is not None:
            outputs.insert(-1, Output(self.safe(self.candidate/"passage_metadata.jsonl"), metadata))
        expected = dict(doc["inputs"])
        if doc["predecessor"]:
            expected[doc["predecessor"]["path"]] = doc["predecessor"]["checksum"]
        return publish(self.root, outputs, expected_inputs=expected, companions=[self.safe(self.validation)])


def render(doc, proposal):
    """Materialize the manifest from immutable blocks, never from generated prose."""
    identity = subset(doc, ("ruleset_id","book_id","citation_code","source_id","book_title"))
    shas = {f["source_file"]: f["checksum"].split(":")[1] for f in doc["files"]}
    ids = [s["passage_id"] for s in doc["sections"]]
    rows = []
    for i, s in enumerate(doc["sections"]):
        blocks = proposal.selected(s)
        text = proposal.text(blocks)
        if proposal.metadata is not None:
            bold = proposal.paths[ids[i]]
        elif proposal.converter:
            bold = proposal.converter.extract_bold_terms(text, s["unit_type"])
        else:
            bold = list(dict.fromkeys(re.findall(r"^\*\*([^*]+?)[.:]\*\*", text, re.M)))
        rows.append(dict(schema_version=doc["passage_schema_version"], passage_id=ids[i], **identity,
                         is_optional=s["is_optional"], packet_id=s["packet_id"], source_file=s["source_file"],
                         source_sha256=shas[s["source_file"]], page_start=s["page_start"], page_end=s["page_end"],
                         section=s["heading_path"][-1], heading_path=s["heading_path"],
                         context_header=" > ".join([doc["book_title"], *s["heading_path"]]),
                         unit_type=s["unit_type"], bold_terms=bold, has_table=any(b.kind=="table" for b in blocks),
                         parent_passage_id=s["parent_passage_id"], prev_passage_id=ids[i-1] if i else None,
                         next_passage_id=ids[i+1] if i+1 < len(ids) else None, block_ids=s["block_ids"],
                         approx_tokens=max(1,len(text)//4), text=text))
    return rows
