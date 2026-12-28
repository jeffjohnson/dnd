"""Build a source inventory and section proposal. Only block locators enter the plan."""
from __future__ import annotations

import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import validate_passages as vp
from artifact_io import digest, load_mapping
from . import pandoc


def require(ok, message):
    if not ok:
        raise ValueError(message)


@dataclass
class Proposal:
    files: list = field(default_factory=list)
    exclusions: list = field(default_factory=list)
    sections: list = field(default_factory=list)
    blocks: dict = field(default_factory=dict)
    converter: object = None
    metadata: bytes | None = None
    paths: dict = field(default_factory=dict)

    def add(self, path, name, blocks):
        self.files.append(dict(source_file=name, checksum=digest(path.read_bytes()), blocks=len(blocks), provenance="registered source"))
        self.blocks[name] = {b.block_id: b for b in blocks}
        require(len(self.blocks[name]) == len(blocks), f"Duplicate block ID in {name}")

    def exclude(self, name, locator, reason):
        self.exclusions.append(dict(source_file=name, locator=locator, reason=reason))

    def selected(self, section):
        lookup = self.blocks[section["source_file"]]
        return [lookup[key] for key in section["block_ids"]]

    def text(self, blocks):
        text = vp.join_replay_blocks(blocks)
        return vp.strip_page_markers_from_text(text) if self.converter else text

    def adjust(self, changes, book_id):
        """Only re-partition emitted blocks. Source replay checks heading and table integrity."""
        require(self.converter or not changes, "XML boundaries must follow section elements")
        original = self.order()
        for edit in changes:
            ids = [s["passage_id"] for s in self.sections]
            i = ids.index(edit["passage_id"])
            s = self.sections[i]
            if edit["op"] == "split":
                n = s["block_ids"].index(edit["first_block"])
                require(n and edit["new_id"] not in ids, "Empty split or duplicate ID")
                other = dict(s, passage_id=edit["new_id"], parent_passage_id=s["passage_id"],
                             block_ids=s["block_ids"][n:])
                s["block_ids"] = s["block_ids"][:n]
                self.sections.insert(i + 1, other)
            elif edit["op"] == "join":
                require(i + 1 < len(ids) and ids[i+1] == edit["next_id"], "Join must be adjacent")
                other = self.sections[i+1]
                require(other["source_file"] == s["source_file"] and
                        other["is_optional"] == s["is_optional"], "File or optionality boundary")
                s["block_ids"].extend(other["block_ids"])
                self.sections.pop(i + 1)
                for child in self.sections:
                    if child["parent_passage_id"] == other["passage_id"]:
                        child["parent_passage_id"] = s["passage_id"]
            else:
                raise ValueError("Unknown boundary operation")
        require(original == self.order(), "Block order changed")
        for s in self.sections:
            blocks = self.selected(s)
            require(blocks[0].kind != "table" or blocks[0].sep_before != "\n", "Split inside a grid table")
            require(any(b.kind != "heading" for b in blocks), "Heading without content")
            require(all(b.page_start is not None and b.page_end is not None for b in blocks),
                    f"Missing page evidence for {s['passage_id']}")
            s["page_start"] = min(b.page_start for b in blocks)
            s["page_end"] = max(b.page_end for b in blocks)
            if self.converter:
                s["heading_path"] = self.paths[s["source_file"], leading_block(blocks).block_id]
                s["unit_type"] = self.converter.classify_unit_type(
                    s["source_file"], s["heading_path"], s["heading_path"][-1],
                    any(b.kind == "table" for b in blocks), s["is_optional"],
                    text=self.text(blocks), book_id=book_id)

    def order(self):
        return [(s["source_file"], bid) for s in self.sections for bid in s["block_ids"]]


def leading_block(blocks):
    first = blocks[0]
    for block in blocks:
        if block.kind != "heading":
            break
        first = block
    return first


def markdown(directory, files, identity, unique_default):
    ruleset, book = identity["ruleset_id"], identity["book_id"]
    require((ruleset, book) == ("basicdnd", "rc") or ruleset == "shadowdark",
            f"No registered Markdown adapter for {ruleset}/{book}")
    converter = vp._load_ruleset_converter_module(ruleset)
    kwargs = dict(identity)
    if ruleset == "shadowdark":
        require(book in converter.SHADOWDARK_BOOKS, f"No Shadowdark profile for {book}")
        kwargs["default_is_optional"] = converter.SHADOWDARK_BOOKS[book]["default_is_optional"]
    bodies = [converter.extract_primary_body(f.read_text(encoding="utf-8-sig")) for f in files]
    asts = pandoc.parse(bodies)
    rows = converter.plan_passages(directory, **kwargs)
    proposal = Proposal(converter=converter)
    used = set()
    for row in rows:
        name = row["source_file"]
        used.update((name, bid) for bid in row["block_ids"])
        basis = "book default"
        if row["is_optional"] and not kwargs.get("default_is_optional"):
            basis = "optional file profile" if name in getattr(converter, "SD_OPTIONAL_FILES", ()) else "heading"
        keys = ("passage_id", "source_file", "block_ids", "heading_path", "unit_type", "page_start",
                "page_end", "is_optional", "packet_id", "parent_passage_id")
        proposal.sections.append(dict({k: row[k] for k in keys}, optionality_basis=basis, element_path=None))

    page = chapter = None
    stack = []
    for path, ast, body in zip(files, asts, bodies, strict=True):
        name = path.relative_to(directory).as_posix()
        provenance = "registered source"
        if path.parent != directory:
            packet = load_mapping(path.with_name("packet.yaml"))
            for field in ("ruleset_id", "book_id", "source_id", "citation_code"):
                if field in ("source_id","citation_code") and field not in packet:
                    require(unique_default, f"{name}: ambiguous legacy source")
                    provenance = "legacy packet, unique registered default"
                else:
                    require(packet[field] == identity[field], f"{name}: wrong packet {field}")
            raw_bytes = path.read_bytes()
            expected = packet.get("source_checksum") or packet.get("source_sha256")
            require(expected, f"{name}: no packet checksum")
            expected = expected.removeprefix("sha256:")
            if expected != digest(raw_bytes)[7:]:
                crlf = raw_bytes.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                require(digest(crlf)[7:] == expected, f"{name}: packet checksum mismatch")
                provenance += ", historical CRLF checksum"
            require(packet["packet_id"] == path.parent.name, f"{name}: wrong packet ID")
        raw = path.read_text(encoding="utf-8-sig")
        if raw.startswith("---\n"):
            proposal.exclude(name, "frontmatter", "steward metadata")
        if "## Primary Source Material" in raw:
            proposal.exclude(name, "before primary material", "packet wrapper")
        if "## Supporting Source Context" in raw:
            proposal.exclude(name, "supporting context", "outside primary material")
        blocks, page = converter.extract_replay_blocks(path, page)
        blocks = vp.preserve_grid_tables(blocks, body)
        expected = pandoc.structure(ast, converter)
        actual = []
        for b in blocks:
            if b.kind == "heading":
                actual.append(("heading", b.heading_level))
            elif b.kind == "table" and b.sep_before != "\n":
                actual.append(("table", None))
            elif marker := converter.DIV_START_RE.match(b.text.split("\n", 1)[0]):
                actual.append(("page", "p" + marker.group(1) + ("-cont" if "-cont" in marker[0] else "")))
        require(actual == expected, f"{name}: heading, page Div or table boundaries disagree with Pandoc")
        proposal.add(path, name, blocks)
        proposal.files[-1]["provenance"] = provenance
        stack = converter.carry_heading_stack(stack)
        for b in blocks:
            if b.kind == "heading":
                level = converter.normalize_heading_level(b.heading_level, b.heading_title, chapter, stack)
                if level == 1:
                    chapter = b.heading_title
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, b.heading_title))
            proposal.paths[name, b.block_id] = [title for _, title in stack]
            if (name, b.block_id) not in used:
                require(b.kind in {"heading", "artwork", "ignored"}, f"Unassigned body {name}:{b.block_id}")
                reason = {"heading": "container heading in heading_path",
                          "ignored": "empty page marker " + b.text.splitlines()[0],
                          "artwork": "non-text artwork"}[b.kind]
                proposal.exclude(name, b.block_id, reason)
    return proposal


def _xml(data):
    # Both xmllint and ElementTree must read exactly the same self-contained UTF-8.
    text = data.decode("utf-8-sig")
    require("\x00" not in text and "<!DOCTYPE" not in text and "<!ENTITY" not in text,
            "XML declarations of DTDs and entities are unsupported")
    decl = re.match(r"<\?xml\s+.*?\?>", text, re.S)
    if decl and "encoding" in decl[0]:
        require(re.search(r"""encoding\s*=\s*["']utf-8["']""", decl[0], re.I), "XML must be UTF-8")
    return ET.fromstring(data)


def xml(files, xsd, identity):
    """Section XML v1, validated against the source's own standalone XSD."""
    schema = xsd.read_bytes()
    spec = _xml(schema)
    xs = "{http://www.w3.org/2001/XMLSchema}"
    require(spec.tag == xs+"schema", "Expected an XSD")
    require(not any(e.tag in {xs+"include", xs+"import", xs+"redefine", xs+"override"}
                    for e in spec.iter()), "External XSD references are unsupported")
    ns = spec.get("targetNamespace", "")
    q = "{"+ns+"}" if ns else ""
    proposal = Proposal()
    prefix = identity["ruleset_id"] + ":" + identity["citation_code"] + ":"

    def visit(node, heading, parent, locator, inherited_optional):
        require(node.tag == q+"section" and not (node.text or "").strip(), f"Unknown XML structure {locator}")
        require(set(node.attrib) <= {"id", "title", "unit", "optional", "page", "end"},
                f"Unsupported section attributes at {locator}")
        title = node.attrib["title"]
        opt = node.get("optional", inherited_optional)
        require(opt in ("true", "false"), f"Missing or invalid optionality at {locator}")
        pid = prefix + node.attrib["id"]
        path = heading + [title]
        bids, children = [], []
        for child in node:
            require(not (child.tail or "").strip(), f"Mixed XML content at {locator}")
            if child.tag == q+"section":
                children.append(child)
                continue
            require(not children and child.tag in (q+"p", q+"table") and not len(child)
                    and not child.attrib and (child.text or "").strip(), f"Unsupported block at {locator}")
            bid = f"B{len(blocks)+1:04d}"
            bids.append(bid)
            start = int(node.attrib["page"])
            kind = "table" if child.tag == q+"table" else "paragraph"
            blocks.append(vp.ReplayBlock(bid, kind, child.text, start, int(node.get("end", start))))
        if bids:
            proposal.sections.append(dict(source_file=file.name, block_ids=bids, element_path=locator,
                heading_path=path, passage_id=pid, parent_passage_id=parent, packet_id=None,
                unit_type=node.attrib["unit"], is_optional=opt=="true", optionality_basis="XML optional attribute"))
            parent = pid
        else:
            require(children, f"Empty section at {locator}")
            proposal.exclude(file.name, locator, "container heading in heading_path")
        for i, child in enumerate(children, 1):
            visit(child, path, parent, f"{locator}/section[{i}]", opt)

    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "source.xsd").write_bytes(schema)
        for file in files:
            data = file.read_bytes()
            doc = _xml(data)
            Path(tmp, "source.xml").write_bytes(data)
            check = subprocess.run(["xmllint", "--nonet", "--noout", "--schema", "source.xsd", "source.xml"],
                                   cwd=tmp, capture_output=True, text=True, timeout=60)
            require(check.returncode == 0, f"{file.name}: XSD validation failed: {check.stderr[:500]}")
            if ns == "urn:bookset" and doc.tag == q+"set":
                from .bookset import propose
                require(len(files) == 1, "Bookset adapter expects a single XML document")
                return propose(doc, file, identity)
            require(doc.tag == q+"book" and not doc.attrib and len(doc) and not (doc.text or "").strip(),
                    "Expected a book containing sections")
            blocks = []
            for index, node in enumerate(doc, 1):
                require(not (node.tail or "").strip(), "Unassigned XML text")
                visit(node, [], None, f"/book/section[{index}]", None)
            proposal.add(file, file.name, blocks)
    return proposal
