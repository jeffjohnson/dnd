import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import unittest

from source_rag import APPROVALS, ROOT, Sources, approved

KEY = "shadowdark:SD:gameplay:luck-tokens"


def collect(search, **args):
    rows = []
    cursor = None
    while True:
        batch = search(**args, cursor=cursor)
        assert batch["offset"] == len(rows)
        rows.extend(batch["results"])
        cursor = batch["next_cursor"]
        if cursor is None:
            assert batch["total"] == len(rows)
            return rows


class SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = Sources()
        cls.addClassCleanup(cls.db.close)
        cls.rows = {}
        for book in APPROVALS:
            path = ROOT / f"books/shadowdark/{book}/jsonl/passages.jsonl"
            for line in path.read_bytes().splitlines():
                r = json.loads(line)
                cls.rows[r["passage_id"]] = r

    def test_all_ids_and_every_character(self):
        keys = [r["id"] for r in collect(self.db.search, limit=25)]
        self.assertEqual(len(keys), 1162)
        self.assertEqual(keys, list(self.rows))
        self.assertTrue(self.db.audit(keys)["complete"])
        for key in keys:
            row = self.rows[key]
            offset = 0
            chunks = []
            while offset is not None:
                result = self.db.get(key, offset, 257)
                self.assertEqual(result["first_line"], row["text"][:offset].count("\n") + 1)
                self.assertEqual(result["text_sha256"], hashlib.sha256(row["text"].encode()).hexdigest())
                self.assertEqual(result["pages"], [row["page_start"], row["page_end"]])
                chunks.append(result["text"])
                offset = result["next_start"]
            self.assertEqual("".join(chunks), row["text"])

    def test_literal_vs_independent_scan(self):
        for term in ("luck token", "FOCUS", "carousing", "1d6", "DC 12", "’", "**", "⚔", 'x" OR *'):
            actual = [r["id"] for r in collect(self.db.search, query=term, limit=17)]
            self.assertEqual(actual, [k for k, r in self.rows.items()
                                     if term.lower() in r["text"].lower()])

    def test_full_text(self):
        for mode in ("any", "all", "phrase"):
            keys = [r["id"] for r in collect(self.db.search, query="luck token", mode=mode, limit=2)]
            expected = []
            for k, r in self.rows.items():
                words = re.findall(r"[^\W_]+", r["text"].lower())
                if mode == "phrase":
                    match = any(pair == ("luck", "token") for pair in zip(words, words[1:]))
                else:
                    match = (all if mode == "all" else any)(w in words for w in ("luck", "token"))
                if match:
                    expected.append(k)
            self.assertCountEqual(keys, expected)
        self.assertIn(KEY, [r["id"] for r in collect(self.db.search, query="luck", field="header", mode="all")])
        with self.assertRaises(ValueError):
            self.db.search("***", mode="phrase")

    def test_page_and_scope(self):
        for code, page in (("CS1", 14), ("CS2", 17), ("CS3", 12), ("SD", 86)):
            expected = [k for k, r in self.rows.items() if r["citation_code"] == code
                        and r["page_start"] <= page <= r["page_end"]]
            self.assertTrue(expected)
            self.assertTrue(self.db.audit(expected, book=code, page=page)["complete"])
            self.assertFalse(self.db.audit(expected[:-1], book=code, page=page)["complete"])
        self.assertFalse(self.db.audit([], page=99999)["complete"])
        report = self.db.audit([KEY, KEY, "invalid"])
        self.assertEqual(report["duplicates"], [KEY])
        self.assertEqual(report["unexpected"], ["invalid"])
        hits = collect(self.db.search, book="sd", unit="monster", limit=25)
        self.assertEqual(len(hits), 243)

    def test_neighbors_and_all_children(self):
        key = max(self.rows, key=lambda k: sum(r["parent_passage_id"] == k for r in self.rows.values()))
        seen = collect(self.db.context, key=key, limit=2)
        self.assertEqual([r["id"] for r in seen if r["relation"] == "child"],
                         [k for k, r in self.rows.items() if r["parent_passage_id"] == key])
        for r in seen:
            if r["relation"] != "child":
                self.assertEqual(r["id"], self.rows[key][r["relation"] + "_passage_id"])

    def test_boundaries_and_cursor(self):
        cursor = self.db.search("luck", limit=1)["next_cursor"]
        for op in (lambda: self.db.search("coin", cursor=cursor),
                   lambda: self.db.search("luck", book="SD", cursor=cursor),
                   lambda: self.db.get("bad"), lambda: self.db.get(KEY, -1),
                   lambda: self.db.search(limit=26), lambda: self.db.search(book="rc")):
            with self.assertRaises(ValueError):
                op()
        with self.assertRaises(sqlite3.OperationalError):
            self.db.db.execute("DELETE FROM idx")

    def test_modified_source_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for p in self.db.files:
                out = root / p.relative_to(ROOT)
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, out)
            reader = Sources(root)
            self.addCleanup(reader.close)
            export = root / "books/shadowdark/sd/jsonl/passages.jsonl"
            export.write_bytes(b"{}")
            with self.assertRaises(ValueError):
                reader.get(KEY)
            with self.assertRaises(ValueError):
                approved(root, "sd")
            approval = next(export.parent.glob("validations/*/r01.json"))
            approval.write_text("{}")
            with self.assertRaisesRegex(ValueError, "approval changed"):
                approved(root, "sd")


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        from source_mcp import support_restricted_loop, sources
        self.addCleanup(sources.close)
        support_restricted_loop()
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        params = StdioServerParameters(command=sys.executable,
            args=["-B", str(Path(__file__).with_name("source_mcp.py").resolve())])
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            self.assertEqual(len(tools), 4)
            self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
            for name, args, field in [
                    ("source_status", {}, "passages"),
                    ("source_search", {"query": "luck token", "limit": 2}, "next_cursor"),
                    ("source_get", {"passage_id": KEY}, "text"),
                    ("source_context", {"passage_id": KEY}, "results")]:
                reply = await session.call_tool(name, args)
                self.assertFalse(reply.isError)
                self.assertEqual(len(reply.content), 1)
                self.assertTrue(json.loads(reply.content[0].text)[field])
            self.assertTrue((await session.call_tool("source_get", {"passage_id": "missing"})).isError)

            # Use the approved export as the reference, independent of the index.
            async def read(tool, **kwargs):
                response = await session.call_tool(tool, kwargs)
                self.assertFalse(response.isError)
                return json.loads(response.content[0].text)

            source = ROOT / "books/shadowdark/sd/jsonl/passages.jsonl"
            raw = source.read_bytes()
            rows = {row["passage_id"]: row for row in map(json.loads, raw.splitlines())}
            status = await read("source_status")
            self.assertEqual(status["books"]["sd"]["sha256"], hashlib.sha256(raw).hexdigest())

            async def pages(tool, **kwargs):
                page = await read(tool, limit=1, **kwargs)
                total = page["total"]
                self.assertGreater(total, 1)
                ids = []
                for offset in range(total):
                    self.assertEqual(page["snapshot"], status["snapshot"])
                    self.assertEqual(page["offset"], offset)
                    ids.append(page["results"][0]["id"])
                    if offset + 1 < total:
                        self.assertTrue(page["next_cursor"])
                        page = await read(tool, limit=1, cursor=page["next_cursor"], **kwargs)
                self.assertIsNone(page["next_cursor"])
                return ids

            expected = [key for key, row in rows.items() if "luck token" in row["text"].lower()]
            self.assertEqual(await pages("source_search", book="SD", query="luck token"), expected)
            self.assertEqual(await pages("source_context", passage_id=KEY),
                             [rows[KEY]["prev_passage_id"], rows[KEY]["next_passage_id"]])
            offset = 0
            chunks = []
            text = rows[KEY]["text"]
            while offset is not None:
                chunk = await read("source_get", passage_id=KEY, start=offset, length=200)
                self.assertEqual(chunk["snapshot"], status["snapshot"])
                self.assertEqual(chunk["start"], offset)
                self.assertEqual(chunk["text_sha256"], hashlib.sha256(text.encode()).hexdigest())
                chunks.append(chunk["text"])
                offset = chunk["next_start"]
                if offset is not None:
                    self.assertEqual(offset, len(chunks) * 200)
            self.assertEqual("".join(chunks), text)
