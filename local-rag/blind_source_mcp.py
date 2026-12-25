"""Read-only MCP server for a preverified, immutable blind-reader bundle."""
import argparse
import asyncio
import hashlib
import json
import socket
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations


def load_bundle(path, expected):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Blind bundle checksum mismatch")
    bundle = json.loads(raw)
    if set(bundle) != {"scope", "passages"}:
        raise ValueError("Invalid blind bundle")
    scope = bundle["scope"]
    rows = bundle["passages"]
    if not isinstance(scope, list) or not scope or len(scope) != len(set(scope)):
        raise ValueError("Invalid scope")
    if not isinstance(rows, list) or [r.get("passage_id") for r in rows] != scope:
        raise ValueError("Passages do not match scope")
    return {r["passage_id"]: r for r in rows}


def make_server(rows):
    server = FastMCP("blind-source", log_level="WARNING")
    readonly = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)

    @server.tool(annotations=readonly, structured_output=False)
    async def assigned_passages() -> str:
        """List the assigned passage IDs in scope order."""
        return json.dumps(list(rows), ensure_ascii=False)

    @server.tool(annotations=readonly, structured_output=False)
    async def get_assigned_passage(passage_id: str, start: int = 0, length: int = 2400) -> str:
        """Read assigned text in consecutive character windows."""
        if passage_id not in rows:
            raise ValueError("Passage is outside assigned scope")
        row = rows[passage_id]
        text = row["text"]
        if not 0 <= start < len(text) or not 1 <= length <= 8000:
            raise ValueError("Invalid character window")
        end = min(start + length, len(text))
        return json.dumps({"passage_id": passage_id, "start": start,
                           "next_start": end if end < len(text) else None,
                           "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                           "text": text[start:end]}, ensure_ascii=False)

    return server


async def serve(server):
    try:
        a, b = socket.socketpair()
        with a, b:
            a.send(b"x")
    except PermissionError:
        loop = asyncio.get_running_loop()

        def tick():
            loop.call_later(0.05, tick)

        tick()
    await server.run_stdio_async()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle")
    parser.add_argument("sha256")
    args = parser.parse_args()
    server = make_server(load_bundle(args.bundle, args.sha256))
    asyncio.run(serve(server))
