"""Bookset XML. Render corrected text only, pair it with self-contained client metadata."""
from collections import Counter
import json
import re
import unicodedata

from artifact_io import digest
from validate_passages import ReplayBlock
from .adapters import Proposal, require


def clean(text):
    return " ".join((text or "").split())


def slug(title):
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]+", "-", ascii_title.lower()).strip("-") or "section"


def inline(node, *, cell=False):
    parts = [node.text or ""]
    for child in node:
        if cell and child.tag in ("ul", "ol", "li", "p"):
            # Keep a table row on one line without flattening the hierarchy.
            tag = child.tag
            parts.append(f"<{tag}>" + inline(child, cell=True) + f"</{tag}>")
        elif child.tag == "break":
            parts.append("" if child.get("type") == "column" else " / ")
        elif child.tag in ("i", "b"):
            mark = "*" if child.tag == "i" else "**"
            parts.append(mark + inline(child) + mark)
        else:
            parts.append(" " + render(child) + " ")
        parts.append(child.tail or "")
    return clean("".join(parts))


def plain(node):
    return clean("".join(node.itertext()))


def caption_text(node):
    """Read an entire caption including inline emphasis, line breaks and tails."""
    caption = node.find("caption")
    if caption is None:
        return ""
    return clean((caption.text or "") + "".join(
        (" " if c.tag=="break" else "".join(c.itertext()))+(c.tail or "") for c in caption))


def render(node):
    tag = node.tag
    if tag == "break":
        return ""
    if tag in ("p", "caption", "image", "li", "td", "th", "entry", "name", "ref",
               "h1", "h2", "h3", "h4", "h5"):
        return inline(node, cell=tag in ("td", "th"))
    if tag in ("ul", "ol"):
        n = int(node.get("start", 1))
        lines = []
        for li in node:
            n = int(li.get("value", n))
            prefix = f"{n}. " if tag == "ol" else "- "
            if node.get("type") in ("a","A"):
                prefix = chr(ord(node.get("type"))+n-1)+". "
            if node.get("prefix"):
                prefix = node.get("prefix")+" "+prefix
            if li.get("overflow") == "fromPrev":
                prefix = ""
            # Preserve nesting and paragraphs after a sublist, with hanging indents.
            if any(c.tag in ("p","ul","ol") for c in li):
                segments = [li.text or ""]
                for c in li:
                    if c.tag in ("ul","ol","p"):
                        segments.extend(["\n", render(c), "\n"])
                    elif c.tag == "break":
                        if c.get("type")=="line":
                            segments.append("\n")
                    else:
                        mark = "**" if c.tag=="b" else "*"
                        segments.append(mark + inline(c) + mark)
                    segments.append(c.tail or "")
                body = "\n".join(line.rstrip() for line in "".join(segments).strip().splitlines() if line.strip())
                indent = " " * max(2,len(prefix))
                lines.append(prefix + ("\n"+indent).join(body.splitlines()))
            else:
                lines.append(prefix + render(li))
            n += 1
        return "\n".join(lines)
    if tag == "toc":
        return "\n".join("  " * (int(e.get("level")) - 1) + render(e)
                         + (" ... " + e.get("page") if e.get("page") else "") for e in node if e.tag=="entry")
    if tag == "tr":
        return "| " + " | ".join(render(c).replace("|", r"\|") for c in node) + " |"
    if tag == "xp":
        return node.attrib["hitDice"] + " HD: " + node.attrib["value"] + " XP"
    if tag in ("box", "table", "thead", "tbody", "tfoot", "description", "xpByHitDice"):
        return "\n".join(filter(None, map(render, node)))
    if tag == "monsterReference":
        return render(node.find("name")) + " — see " + render(node.find("ref"))
    if tag == "monster":
        return "\n".join(filter(None, map(render, node)))
    label = re.sub(r"([a-z])([A-Z])", r"\1 \2", tag)
    label = label[0].upper() + label[1:]
    if node.get("type"):
        label += " (" + node.get("type") + ")"
    return label + ": " + inline(node)


def propose(root, file, identity):
    require(all(e.tag.startswith("{urn:bookset}") for e in root.iter()), "Foreign XML namespace")
    for e in root.iter():
        e.tag = e.tag.split("}")[1]
    require(len(root) == 1 and root[0].tag == "book", "Expected one book")
    book = root[0]
    require(book.get("title") == identity["book_title"], "Book title mismatch")
    definitions = {}
    paths = {}

    def walk(e, path):
        paths[e] = path
        for i, child in enumerate(e, 1):
            walk(child, f"{path}/*[{i}]")

    walk(book, "/set/book")
    for ref in book.findall("refs/ref"):
        key = ref.attrib["id"]
        original = ref.findtext("text")
        reason = ref.findtext("rationale")
        require(key not in definitions and original is not None and clean(reason), "Invalid print reference")
        definitions[key] = dict(original=original, rationale=reason,
                                kind="correction" if clean(original) else "addition")
    proposal = Proposal()
    entries, pending, blocks = [], {}, []
    section = None
    titles = {}
    chapter = division = None
    item = None
    is_rc = identity["ruleset_id"] == "basicdnd" and identity["book_id"] == "rc"
    if is_rc:
        require(root.get("seriesId") == "RC", "Expected Rules Cyclopedia series")
        from basicdnd.jsonl.bookset import organize, separator, optional_form
    else:
        organize = None
    metadata = {}
    seen = Counter()

    def create(path, kind="rule", optional=False, basis=None, parent=None):
        nonlocal section
        section = dict(path=path, kind=kind, parts=[], optional=optional,
                       basis=basis or ("Optional heading" if optional else "Core source"), parent=parent)
        entries.append(section)
        return section

    def add(nodes, dest=None, sep="\n\n", wrapper=None):
        dest = dest or section
        bid = f"B{len(blocks)+1:04d}"
        content = "\n".join(filter(None, map(render, nodes)))
        require(content.strip(), f"Empty content at {paths[nodes[0]]}")
        elems = [e for x in nodes for e in x.iter()]
        attrs = [dict(position=i,element=e.tag, attributes=e.attrib)
                 for i,e in enumerate(elems) if e.attrib and e.tag!="break"]
        changes = []
        for i,e in enumerate(elems):
            for key in e.get("ref", "").split():
                require(key in definitions, f"Unknown reference {key}")
                changes.append(dict(id=key, position=i, element=e.tag, corrected=plain(e)))
                seen[key] += 1
        meta = dict(block_id=bid, page_start=start, page_end=end,
                    elements=[e.tag for e in nodes], attributes=attrs)
        if wrapper is not None:
            meta["container"] = dict(element=wrapper.tag, attributes=wrapper.attrib)
        meta["changes"] = changes
        metadata[bid] = (meta, [paths[x] for x in nodes], [plain(x) for x in elems if x.tag == "b"])
        kind = "table" if any(e.tag == "table" for e in elems) else "paragraph"
        blocks.append(ReplayBlock(bid, kind, content, start, end, sep_before=sep))
        dest["parts"].append(bid)

    headings = set()
    for container in book:
        require(not (container.tail or "").strip(), "Unassigned book text")
        if container.tag == "refs":
            proposal.exclude(file.name, paths[container], "Original print and rationale retained in passage_metadata.jsonl")
            continue
        start = int(container.get("page", container.get("startPage")))
        end = int(container.get("page", container.get("endPage")))
        require(start <= end, "Inverted bookset page range")
        if container.tag in ("monster", "monsterGroup", "monsterReference"):
            base = ([division] if division else []) + ["Monster List"]
            name = container.get("name") or plain(container.find("name"))
            if container.tag == "monsterGroup":
                members = []
                for child in container:
                    if child.tag == "monster":
                        members.append(create(base+[name, plain(child.find("name"))], "monster"))
                    else:
                        require(child.tag == "description", "Unknown group element")
                        family = create(base+[name])
                        for member in members:
                            member["parent"] = family
                    add([child], wrapper=container)
            else:
                create(base+[name], "monster" if container.tag == "monster" else "glossary")
                add([container])
            section = None
            continue
        require(container.tag == "section", "Unexpected book member")
        number = container.get("chapter")
        division = container.get("title", "Front cover")
        if number:
            division = f"Chapter {number}: {division}"
        if division != chapter:
            chapter, section, item, titles = division, None, None, {}
        for node in container:
            tag = node.tag
            if tag == "break" or (tag == "image" and not plain(node)):
                proposal.exclude(file.name, paths[node], f"p. {start} layout only: {node.get('type',tag)}")
                continue
            flow = node.get("overflow")
            if flow in ("fromPrev", "fromPage"):
                prev, dest = pending.pop((start, tag))
                if flow == "fromPage":
                    require(prev == int(node.get("fromPage")), "Mismatched explicit continuation")
                if tag == "spell":
                    require(dest["spell"] == (node.get("type"), node.get("level")), "Mismatched spell")
                sep = separator(prev, node) if is_rc else " "
                add(list(node) if tag == "spell" else [node], dest, sep=sep, wrapper=node if tag=="spell" else None)
                continue
            if re.fullmatch("h[1-5]", tag):
                headings.add(paths[node])
                level = int(tag[1])
                titles = {k:v for k,v in titles.items() if k < level}
                titles[level] = plain(node)
                section = item = None
            path = [division, *titles.values()]
            kind, opt, basis = "rule", False, None
            if organize:
                path, kind, opt, basis, item = organize(number, path, node, item, start)
            if tag == "spell":
                tradition, level = node.attrib["type"], node.attrib["level"]
                name = plain(node.find("name"))
                path = [division, tradition.title()+" Spells", "Level "+level, name]
                spell = create(path, "spell", opt, basis)
                spell["spell"] = (tradition, level)
                desc = node.find("description")
                split, form = optional_form(desc) if is_rc else (None, None)
                if split is None:
                    add(list(node), wrapper=node)
                else:
                    require(node[-1] is desc, "Unexpected optional form layout")
                    add(list(node)[:-1]+list(desc[:split]), wrapper=node)
                    create(path+[form], "optional_rule", True,
                           "Explicit optional spell form", spell)
                    add(list(desc[split:]), wrapper=node)
            else:
                if tag=="table" and kind!="item" and kind!="feature":
                    caption = caption_text(node)
                    if caption and path[-1]!=caption:
                        path = path+[caption]
                    kind = "table"
                if (not section or section["path"]!=path or section["kind"]!=kind
                    or tag.startswith("h") or kind=="table" or section["optional"]!=opt):
                    create(path, kind, opt, basis)
                add([node])
            if flow in ("toNext", "toPage"):
                key = (int(node.get("toPage", start+1)), tag)
                require(key not in pending, "Ambiguous continuation")
                pending[key] = (start, section)
    require(not pending, f"Unfinished continuations {list(pending)}")
    expected = Counter(key for e in book.iter() for key in e.get("ref","").split())
    require(seen == expected and set(seen)==set(definitions), "Incomplete errata coverage")
    # Retain pure container headings exactly once with the next passage.
    # They still contribute to context, but do not become empty search hits.
    for i in range(len(entries)-2, -1, -1):
        src, dest = entries[i:i+2]
        if (not src["path"][0].startswith("Appendix 3:") and src["path"][0]==dest["path"][0] and src["optional"]==dest["optional"]
                and all(metadata[k][1][0] in headings for k in src["parts"])):
            dest["parts"][:0] = src["parts"]
            entries.pop(i)
    # Every textual leaf and inline tail must be represented once, even when
    # the source spans detached paragraphs, split spells or group descriptions.
    coverage = Counter(path for value in metadata.values() for path in value[1])
    for e in book:
        if e.tag == "refs":
            continue
        for child in e.iter():
            if not (child.text or "").strip() and not (child.tail or "").strip():
                continue
            path = paths[child]
            owners = 0
            while path != "/set/book":
                owners += coverage[path]
                path = path.rsplit("/", 1)[0]
            require(owners == 1, f"Text coverage {owners} at {paths[child]}")
    require(Counter(b for e in entries for b in e["parts"]) == Counter(b.block_id for b in blocks),
            "Each source block must belong to one passage")
    proposal.add(file, file.name, blocks)
    prefix = identity["ruleset_id"]+":"+identity["citation_code"]+":"
    ids, parents = set(), {}
    for entry in entries:
        stem = prefix+":".join(map(slug, entry["path"]))
        pid = stem
        suffix = 1
        while pid in ids:
            suffix += 1
            pid = stem+"-"+str(suffix)
        ids.add(pid)
        entry["id"] = pid
        parents.setdefault(tuple(entry["path"]), pid)
    lines = []
    for entry in entries:
        if entry["kind"]=="class" and entry["id"]!=parents[tuple(entry["path"])]:
            entry["kind"]="feature"
            entry["parent"]={"id":parents[tuple(entry["path"])]}
        path, pid, bids = entry["path"], entry["id"], entry["parts"]
        parent = next((parents[tuple(path[:n])] for n in range(len(path)-1,0,-1)
                       if tuple(path[:n]) in parents), None)
        if entry["parent"]:
            parent = entry["parent"]["id"]
        locations = [loc for bid in bids for loc in metadata[bid][1]]
        proposal.sections.append(dict(source_file=file.name, block_ids=bids, element_path=" | ".join(locations),
            heading_path=path, passage_id=pid, parent_passage_id=parent, packet_id=None,
            unit_type=entry["kind"], is_optional=entry["optional"], optionality_basis=entry["basis"]))
        parts = [metadata[bid][0] for bid in bids]
        keys = dict.fromkeys(change["id"] for part in parts for change in part["changes"])
        record = dict(schema_version="1.0", passage_id=pid, **identity,
                      section=path[-1], unit_type=entry["kind"], optionality_basis=entry["basis"],
                      text_sha256=digest(proposal.text([proposal.blocks[file.name][bid] for bid in bids]).encode())[7:], source_sha256=proposal.files[0]["checksum"][7:],
                      publication={k:v for k,v in root.attrib.items() if not k.startswith("{")},
                      blocks=parts, errata={key:definitions[key] for key in keys})
        record["pages"] = sorted({page for part in parts
                                  for page in range(part["page_start"],part["page_end"]+1)})
        record["is_optional"] = entry["optional"]
        if "spell" in entry:
            attrs = next(part["container"]["attributes"] for part in parts if "container" in part)
            record["spell"] = dict(tradition=attrs["type"], level=int(attrs["level"]),
                                   reversible=attrs.get("reversible") in ("true","1"))
        if entry["kind"] == "monster":
            record["monster_group"] = next((part["container"]["attributes"]["name"]
                                             for part in parts if "container" in part), None)
        lines.append(json.dumps(record,ensure_ascii=False)+"\n")
        proposal.paths[pid] = list(dict.fromkeys(t for bid in bids for t in metadata[bid][2] if t))
    proposal.metadata = "".join(lines).encode()
    proposal.files[0]["provenance"] += " | passage_metadata.jsonl "+digest(proposal.metadata)
    return proposal
