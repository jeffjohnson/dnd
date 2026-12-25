import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from blind_source_mcp import load_bundle
from source_mcp import support_restricted_loop, sources
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

KEY = "shadowdark:SD:gameplay:luck-tokens"
OTHER = "shadowdark:CS1:characters:witch"
HERE = Path(__file__).parent.resolve()


class BlindTest(unittest.IsolatedAsyncioTestCase):
    async def test_scoped_server_and_integrity(self):
        support_restricted_loop()
        with tempfile.TemporaryDirectory() as folder:
            scope = Path(folder) / "scope.txt"
            bundle = Path(folder) / "bundle.json"
            scope.write_text(KEY + "\n")
            cmd = [sys.executable, str(HERE / "prepare_blind_source.py"), str(scope), str(bundle)]
            result = json.loads(subprocess.check_output(cmd))
            pin = result["bundle_sha256"]
            sys.path.insert(0, str(HERE.parent / "tooling/common"))
            from mechanical_audit import scan
            expected, _ = scan(HERE.parent, "shadowdark", only={KEY}, blind=True)
            self.assertEqual(result["coverage_source_snapshot"], expected["source_snapshot"])
            self.assertEqual(pin, hashlib.sha256(bundle.read_bytes()).hexdigest())
            with self.assertRaises(subprocess.CalledProcessError):
                subprocess.run(cmd, check=True, capture_output=True)
            with self.assertRaises(ValueError):
                load_bundle(bundle, "0" * 64)
            params = StdioServerParameters(command=sys.executable,
                args=["-B", str(HERE / "blind_source_mcp.py"), str(bundle), pin])
            async with stdio_client(params) as streams, ClientSession(*streams) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                self.assertEqual({t.name for t in tools}, {"assigned_passages", "get_assigned_passage"})
                self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
                result = await session.call_tool("assigned_passages", {})
                self.assertEqual(json.loads(result.content[0].text), [KEY])
                denied = await session.call_tool("get_assigned_passage", {"passage_id": OTHER})
                self.assertTrue(denied.isError)
                text, offset = "", 0
                while offset is not None:
                    result = await session.call_tool("get_assigned_passage",
                                                     {"passage_id": KEY, "start": offset, "length": 73})
                    self.assertFalse(result.isError)
                    chunk = json.loads(result.content[0].text)
                    text += chunk["text"]
                    offset = chunk["next_start"]
                self.assertEqual(text, sources.rows[KEY]["text"])


if __name__ == "__main__":
    unittest.main()
