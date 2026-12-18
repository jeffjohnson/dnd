"""Read each primary Markdown document with Pandoc before assigning source block IDs."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import tempfile

import pypandoc


def parse(documents):
    # Isolate file references and metadata. Tag each input's end so a file cannot
    # absorb another's headings, even when both have the same page identifiers.
    with tempfile.TemporaryDirectory() as tmp:
        names = []
        for index, body in enumerate(documents):
            name = f"input{index}.md"
            names.append(name)
            # Keep image syntax in the AST without feeding megabytes of binary
            # data to Pandoc. Replay and input hashes always use original bytes.
            body = re.sub(r"(data:image/[\w.+-]+;base64,)[A-Za-z0-9+/=]+", r"\1AA==", body)
            Path(tmp, name).write_text(body + f"\n\n```{{=ingestion-end}}\n{index}\n```\n", encoding="utf-8")
        reader = ("markdown-blank_before_header-blank_before_blockquote"
                  "+lists_without_preceding_blankline-auto_identifiers")
        proc = subprocess.run([pypandoc.get_pandoc_path(), "--sandbox", "--file-scope",
                               "-f", reader, "-t", "json", *names],
                              cwd=tmp, capture_output=True, timeout=120)
        if proc.returncode:
            raise ValueError(f"Pandoc failed: {proc.stderr.decode(errors='replace')[:500]}")
    result, current = [], []
    for block in json.loads(proc.stdout)["blocks"]:
        if block["t"] == "RawBlock" and block["c"] == ["ingestion-end", str(len(result))]:
            result.append(current)
            current = []
        else:
            current.append(block)
    if len(result) != len(names) or current:
        raise ValueError("Pandoc could not resolve all document boundaries")
    return result


def structure(ast, converter):
    """Identify section, table and page boundaries independently of the verbatim replay adapter."""
    events = []
    for node in ast:
        kind, content = node["t"], node.get("c")
        if kind in {"Header", "Div"}:
            is_header = kind == "Header"
            ident, classes, _ = content[1 if is_header else 0]
            ident = ident.rsplit("__", 1)[-1]  # Pandoc --file-scope prefix
            if not is_header and not ident and classes == ["boxed"]:
                events.extend(structure(content[1], converter))
                continue
            if classes and (not ident.startswith("p") or
                            {"." + c for c in classes} - converter.NON_CONTENT_PAGE_CLASSES - {".continued"}):
                raise ValueError(f"Unsupported page attributes on {ident}: {classes}")
            if is_header:
                events.append(("heading", content[0]))
            elif content[1]:
                raise ValueError(f"Nonempty page Div {ident} requires a dedicated adapter")
            else:
                events.append(("page", ident))
        elif kind == "Table":
            events.append(("table", None))
        elif kind not in {"Para", "Plain", "BulletList", "OrderedList", "BlockQuote", "Figure"}:
            raise ValueError(f"Unsupported Pandoc block {kind}")
    return events
