"""Local, source-only retrieval over pinned Shadowdark JSONL. No graph or model."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
# Pin the validator records themselves, including the historical Core 1.8 release.
APPROVALS = {
    "sd": "780a2de29671636c269a3cbf34971b0b79380aee98b0263f30f1a6ca7944d760",
    "cs1": "b550a894b31d6ac57549814fd17f4300a824f985c46d58360588955daa95a79d",
    "cs2": "9f904377ca2d9f5c74da93982c6929fac7f83a9ac5cff2ad578eae9bbf17bfd3",
    "cs3": "8eedf99e9f09a3dd8722c92dc00ea651c2f451f104552aa96ab3adb3afe7613d",
}
MODES = ("literal", "all", "any", "phrase")
FIELDS = ("text", "header", "both")


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def approved(root, book):
    folder = root / "books/shadowdark" / book / "jsonl"
    source = f"{book}-steward-intake"
    approval = folder / "validations" / source / "r01.json"
    candidate = folder / "candidates" / source / "r01/passages.jsonl"
    export = folder / "passages.jsonl"
    stamps = {path: stamp(path) for path in (approval, candidate, export)}
    raw = approval.read_bytes()
    require(digest(raw) == APPROVALS[book], f"{book} approval changed")
    doc = json.loads(raw)
    require((doc["ruleset_id"], doc["book_id"], doc["source_id"], doc["revision"],
             doc["review"]["disposition"]) == ("shadowdark", book, source, 1, "approved"),
            f"{book} approval scope mismatch")
    data = export.read_bytes()
    require(doc["passages"]["path"] == candidate.relative_to(root).as_posix()
            and doc["passages"]["checksum"] == "sha256:" + digest(data)
            and candidate.read_bytes() == data, f"{book} export or candidate differs from approval")
    rows = [json.loads(line) for line in data.splitlines()]
    require(len(rows) == doc["counts"]["passages"] and all(
        (r["ruleset_id"], r["book_id"], r["source_id"], r["citation_code"]) ==
        ("shadowdark", book, source, book.upper()) for r in rows), f"{book} invalid scope")
    return rows, doc["passages"]["checksum"], stamps


def citation(row):
    return {"id": row["passage_id"], "book": row["citation_code"],
            "pages": [row["page_start"], row["page_end"]], "header": row["context_header"],
            "type": row["unit_type"], "optional": row["is_optional"]}


def stamp(path):
    info = path.stat()
    return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class Sources:
    def __init__(self, root=ROOT):
        self.rows = {}
        self.books = {}
        self.files = {}
        self.ids = []
        for book in APPROVALS:
            rows, checksum, paths = approved(root, book)
            self.books[book] = {"count": len(rows), "sha256": checksum[7:]}
            self.files.update(paths)
            for row in rows:
                key = row["passage_id"]
                require(key not in self.rows, f"Duplicate {key}")
                self.rows[key] = row
                self.ids.append(key)
        self._index()

    def _index(self):
        for key, row in self.rows.items():
            for field in ("parent_passage_id", "prev_passage_id", "next_passage_id"):
                link = row[field]
                require(not link or self.rows.get(link, {}).get("book_id") == row["book_id"],
                        f"Broken {field} on {key}")
        self.snapshot = digest(encode(self.books).encode())
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE VIRTUAL TABLE idx USING fts5(body, header, tokenize='unicode61 remove_diacritics 0')")
        self.db.executemany("INSERT INTO idx(body,header) VALUES(?,?)",
                            ((r["text"], r["context_header"]) for r in self.rows.values()))
        self.db.execute("INSERT INTO idx(idx) VALUES('integrity-check')")
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        self.check()

    def close(self):
        self.db.close()

    def check(self):
        require(all(stamp(p) == s for p, s in self.files.items()), "Source changed. Restart and reverify.")

    def status(self):
        self.check()
        return {"snapshot": self.snapshot, "books": self.books, "passages": len(self.rows)}

    def lookup(self, key):
        self.check()
        require(key in self.rows, f"Unknown passage ID: {key[:140]}")
        return self.rows[key]

    def get(self, key, start=0, length=2400):
        r = self.lookup(key)
        text = r["text"]
        require(0 <= start < len(text) and 1 <= length <= 8000, "Invalid character window")
        end = min(start + length, len(text))
        return {**citation(r), "snapshot": self.snapshot, "source_file": r["source_file"],
                "source_sha256": r["source_sha256"], "text_sha256": digest(text.encode()),
                "start": start, "first_line": text.count("\n", 0, start) + 1,
                "next_start": end if end < len(text) else None, "characters": len(text),
                "text": text[start:end]}

    def _page(self, matches, spec, limit, cursor):
        require(1 <= limit <= 25, "limit must be 1..25")
        tag = digest(encode([self.snapshot, spec]).encode())[:24]
        offset = 0
        if cursor is not None:
            prefix, _, number = cursor.partition(":")
            require(prefix == tag and number.isdecimal(), "Cursor does not match this query and release")
            offset = int(number)
            require(0 < offset < len(matches), "Cursor outside result set")
        end = offset + limit
        return {"snapshot": self.snapshot, "total": len(matches), "offset": offset,
                "next_cursor": f"{tag}:{end}" if end < len(matches) else None,
                "results": matches[offset:end]}

    def context(self, key, limit=8, cursor=None):
        r = self.lookup(key)
        neighbors = [(name, r[name + "_passage_id"]) for name in ("parent", "prev", "next")]
        neighbors += [("child", k) for k, v in self.rows.items() if v["parent_passage_id"] == key]
        results = [dict(relation=name, **citation(self.rows[k])) for name, k in neighbors if k]
        return self._page(results, ["context", key], limit, cursor)

    def _matches(self, query, mode, field, book, page, unit):
        self.check()
        require(mode in MODES and field in FIELDS, "Invalid search mode or field")
        require(book is None or book.lower() in self.books, "Unknown book")
        require(page is None or page >= 1, "Invalid page")
        require(len(query) <= 256 and (not query or query.strip()), "Invalid query")
        require(unit is None or any(r["unit_type"] == unit for r in self.rows.values()),
                "Unknown unit type")
        if query and mode != "literal":
            words = re.findall(r"[^\W_]+", query, re.UNICODE)
            require(0 < len(words) <= 32, "Use 1..32 words or literal mode")
            if mode == "phrase":
                words = [" ".join(words)]
            expr = (" OR " if mode == "any" else " AND ").join(f'"{w}"' for w in words)
            column = {"text": "body", "header": "header", "both": ""}[field]
            if column:
                expr = f"{column} : ({expr})"
            sql = """SELECT rowid, snippet(idx,-1,'','','…',20)
                     FROM idx WHERE idx MATCH ? ORDER BY rank, rowid"""
            candidates = ((self.ids[i-1], snippet[:240]) for i, snippet in self.db.execute(sql, (expr,)))
        else:
            candidates = ((k, None) for k in self.ids)
        literal = re.compile(re.escape(query), re.IGNORECASE) if query and mode == "literal" else None
        for key, snippet in candidates:
            r = self.rows[key]
            if book and r["book_id"] != book.lower():
                continue
            if page and not r["page_start"] <= page <= r["page_end"]:
                continue
            if unit and unit != r["unit_type"]:
                continue
            hit = citation(r)
            if literal:
                fields = {"text": ("text",), "header": ("context_header",),
                          "both": ("text", "context_header")}[field]
                for name in fields:
                    match = literal.search(r[name])
                    if match:
                        hit.update(matched_in=name, match_start=match.start(),
                                   excerpt=r[name][max(0, match.start()-65):match.end()+90])
                        break
                else:
                    continue
            elif snippet is not None:
                hit["excerpt"] = snippet
            yield hit

    def search(self, query="", mode="literal", field="text", book=None, page=None, unit=None,
               limit=6, cursor=None):
        spec = [query, mode, field, book, page, unit]
        return self._page(list(self._matches(*spec)), ["search", *spec], limit, cursor)

    def audit(self, seen, book=None, page=None, unit=None):
        """Compare an explicit inventory with the whole selected scope, independent of search."""
        expected = {r["id"] for r in self._matches("", "literal", "text", book, page, unit)}
        counts = Counter(seen)
        missing = expected - counts.keys()
        extra = counts.keys() - expected
        duplicates = {key for key, n in counts.items() if n > 1}
        return {"snapshot": self.snapshot, "expected": len(expected), "supplied": len(seen),
                "complete": bool(expected) and not (missing or extra or duplicates),
                "missing": sorted(missing), "unexpected": sorted(extra), "duplicates": sorted(duplicates)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    commands.add_parser("status")
    search = commands.add_parser("search")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--mode", choices=MODES, default="literal")
    search.add_argument("--field", choices=FIELDS, default="text")
    audit = commands.add_parser("audit")
    audit.add_argument("inventory", type=Path, help="One passage ID per line")
    for sub in (search, audit):
        sub.add_argument("--book")
        sub.add_argument("--page", type=int)
        sub.add_argument("--unit")
    get = commands.add_parser("get")
    get.add_argument("--start", type=int, default=0)
    get.add_argument("--length", type=int, default=2400)
    context = commands.add_parser("context")
    for sub in (get, context):
        sub.add_argument("key")
    for sub in (search, context):
        sub.add_argument("--limit", type=int, default=6)
        sub.add_argument("--cursor")
    args = vars(parser.parse_args())
    cmd = args.pop("cmd")
    try:
        db = Sources()
        if cmd == "audit":
            args["seen"] = args.pop("inventory").read_text(encoding="utf8").splitlines()
        try:
            result = getattr(db, cmd)(**args)
        finally:
            db.close()
        if cmd == "audit":
            for k in ("missing", "unexpected", "duplicates"):
                result[k + "_count"] = len(result[k])
                result[k] = result[k][:5]
        print(encode(result))
        if cmd == "audit" and not result["complete"]:
            raise SystemExit(1)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
