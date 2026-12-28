"""Read-only Rules Cyclopedia MCP over local stdio."""
import asyncio
from typing import Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from mcp_loop import support_restricted_loop
from rc_source import RCSources, encode

server = FastMCP("becmi-source", log_level="WARNING")
readonly = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
sources = RCSources()


@server.tool(annotations=readonly, structured_output=False)
async def source_status() -> str:
    """Return approved BECMI Rules Cyclopedia release, snapshot, checksums and passage count."""
    return encode(sources.status())


@server.tool(annotations=readonly, structured_output=False)
async def source_search(query: str = "", mode: Literal["literal", "all", "any", "phrase"] = "literal",
                        field: Literal["text", "header", "both"] = "text", page: int | None = None,
                        unit: str | None = None, optional: bool | None = None,
                        tradition: Literal["clerical", "druidic", "magical"] | None = None,
                        level: int | None = None, section: str | None = None, erratum: str | None = None,
                        limit: int = 6, cursor: str | None = None) -> str:
    """Search corrected RC passages. Literal ignores case, other modes use whole tokens.
    Empty query lists scope. Section is an exact title, unit e.g. spell, monster, table, rule.
    Page matches actual pages. Set optional=false to exclude optional passages. Level is spell level.
    Filter by erratum ID e.g. r043. Repeat filters with next_cursor until null. Use source_get for evidence."""
    return encode(sources.search(query, mode, field, page, unit, optional, tradition, level,
                                 section, erratum, limit, cursor))


@server.tool(annotations=readonly, structured_output=False)
async def source_get(passage_id: str, start: int = 0, length: int = 2400) -> str:
    """Read corrected authoritative RC text by ID. Follow next_start until null. Max 8000 characters."""
    return encode(sources.get(passage_id, start, length))


@server.tool(annotations=readonly, structured_output=False)
async def source_context(passage_id: str, limit: int = 8, cursor: str | None = None) -> str:
    """List RC parent, previous, next and child references. Follow next_cursor until null."""
    return encode(sources.context(passage_id, limit, cursor))


@server.tool(annotations=readonly, structured_output=False)
async def source_metadata(passage_id: str, full: bool = False, start: int = 0, length: int = 4000) -> str:
    """Client reference only. Returns original print text, reasons and changes, never rules evidence.
    For full metadata concatenate json windows via next_start until null and parse once. Max window 8000."""
    return encode(sources.metadata(passage_id, full, start, length))


async def main():
    support_restricted_loop()
    try:
        await server.run_stdio_async()
    finally:
        sources.close()


if __name__ == "__main__":
    asyncio.run(main())
