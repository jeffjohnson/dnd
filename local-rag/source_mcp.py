"""Shadowdark source tools. Local stdio only, no file or SQL arguments."""
import asyncio
import socket
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from source_rag import Sources, encode

server = FastMCP("shadowdark-source", log_level="WARNING")
readonly = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
sources = Sources()


@server.tool(annotations=readonly, structured_output=False)
async def source_status() -> str:
    """Get pinned Shadowdark source snapshot, release hashes and counts."""
    return encode(sources.status())


@server.tool(annotations=readonly, structured_output=False)
async def source_search(query: str = "", mode: Literal["literal", "all", "any", "phrase"] = "literal",
                        field: Literal["text", "header", "both"] = "text",
                        book: str | None = None, page: int | None = None, unit: str | None = None,
                        limit: int = 6, cursor: str | None = None) -> str:
    """Find passages. Empty query enumerates scope. Literal ignores case. Other modes use whole tokens.
    Books SD, CS1, CS2, CS3. Page includes spanning passages. Repeat filters with next_cursor until null.
    Search excerpts aid discovery only. Use source_get for evidence."""
    return encode(sources.search(query, mode, field, book, page, unit, limit, cursor))


@server.tool(annotations=readonly, structured_output=False)
async def source_get(passage_id: str, start: int = 0, length: int = 2400) -> str:
    """Read verbatim approved text by ID and character offset. Follow next_start until null. Max length 8000."""
    return encode(sources.get(passage_id, start, length))


@server.tool(annotations=readonly, structured_output=False)
async def source_context(passage_id: str, limit: int = 8, cursor: str | None = None) -> str:
    """List parent, previous, next and child passage references. Follow next_cursor until null."""
    return encode(sources.context(passage_id, limit, cursor))


def support_restricted_loop():
    """Bound selector sleeps if the sandbox blocks asyncio's thread wakeup socket."""
    try:
        a, b = socket.socketpair()
        with a, b:
            a.send(b"x")
    except PermissionError:
        loop = asyncio.get_running_loop()

        def tick():
            loop.call_later(0.05, tick)

        tick()


async def main():
    support_restricted_loop()
    try:
        await server.run_stdio_async()
    finally:
        sources.close()


if __name__ == "__main__":
    asyncio.run(main())
