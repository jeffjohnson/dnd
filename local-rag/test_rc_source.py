import json
from pathlib import Path
import sys
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_loop import support_restricted_loop
from rc_source import RCSources, digest, DATABASE


@unittest.skipUnless(DATABASE.is_file(), "Build approved RC database for MCP tests")
class RCSourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        support_restricted_loop()
        params = StdioServerParameters(command=sys.executable,
            args=["-B", str(Path(__file__).resolve().with_name("rc_source_mcp.py"))])
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            self.assertEqual(len(tools), 5)
            self.assertTrue(all(t.annotations.readOnlyHint for t in tools))

            async def call(name, **args):
                result = await session.call_tool(name, args)
                self.assertFalse(result.isError, str(result.content)[:350])
                return json.loads(result.content[0].text)

            status = await call("source_status")
            self.assertEqual(status["passages"], 2217)
            result = await call("source_search", section="Wish", tradition="magical", level=9, erratum="r043")
            self.assertEqual(result["total"], 1)
            key = result["results"][0]["id"]
            self.assertEqual(result["results"][0]["pages"], [61])
            context = await call("source_context", passage_id=key)
            self.assertEqual([r["relation"] for r in context["results"]], ["prev", "next"])
            fighter = await call("source_search", section="Fighter Saving Throws Table")
            context = await call("source_context", passage_id=fighter["results"][0]["id"])
            self.assertIn("parent", [r["relation"] for r in context["results"]])
            meta = await call("source_metadata", passage_id=key)
            self.assertIn("r043", meta["errata"])
            for name, prop, extra in (("source_get", "text", {}), ("source_metadata","json", {"full": True})):
                offset, complete = 0, ""
                while offset is not None:
                    part = await call(name, passage_id=key, start=offset, length=999, **extra)
                    self.assertEqual(part["snapshot"], status["snapshot"])
                    complete += part[prop]
                    offset = part["next_start"]
                if prop == "text":
                    self.assertEqual(digest(complete.encode()), meta["text_sha256"])
                    self.assertNotIn(meta["errata"]["r043"]["original"], complete)
                else:
                    self.assertEqual(json.loads(complete)["errata"], meta["errata"])
            self.assertTrue((await session.call_tool("source_get", {"passage_id":"shadowdark:SD"})).isError)

    def test_scope(self):
        s = RCSources()
        self.addCleanup(s.close)
        self.assertEqual(s.search(optional=False)["total"], 1918)
        self.assertEqual(s.search(optional=True)["total"], 299)
        self.assertEqual(s.search(unit="monster")["total"], 314)
        self.assertEqual(s.search(unit="spell")["total"], 201)
        self.assertGreater(s.search("saving throw", mode="phrase")["total"], 0)
        first = s.search(erratum="r043", limit=1)
        self.assertEqual(first["total"], 2)
        self.assertEqual(s.search(erratum="r043", cursor=first["next_cursor"])["offset"], 1)
        with self.assertRaises(ValueError):
            s.search(cursor=first["next_cursor"])
        key = next(k for k,d in s.details.items() if d["pages"] == [96, 98])
        self.assertNotIn(key, [r["id"] for r in s.search(page=97, limit=25)["results"]])
        s.files[DATABASE] = ()
        with self.assertRaises(ValueError):
            s.get(key)
