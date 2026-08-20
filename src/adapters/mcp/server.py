"""FastMCP stdio adapter with an explicitly read-only tool allow-list."""

from __future__ import annotations

from typing import Any

from adapters.read_tools import ReadOnlyPolarTools
from polar_core.bootstrap import create_local_service
from polar_core.service import PolarService


def create_mcp_server(service: PolarService) -> Any:
    """Create the optional FastMCP server without making MCP a core dependency."""

    try:
        from mcp.server.fastmcp import FastMCP
        from mcp.types import ToolAnnotations
    except ImportError as exc:  # pragma: no cover - depends on optional install
        raise RuntimeError("Install the MCP adapter with: pip install -e '.[mcp]'") from exc

    tools = ReadOnlyPolarTools(service)
    server = FastMCP(
        "polar-read-only",
        instructions=(
            "Read-only, date-bounded Polar health data. End dates are exclusive. "
            "Precise location and credentials are never returned."
        ),
    )
    annotations = ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )

    @server.tool(annotations=annotations)
    async def polar_get_activity(start_date: str, end_date: str) -> dict[str, Any]:
        """Get bounded daily activity data; end_date is exclusive (YYYY-MM-DD)."""

        return await tools.get_activity(start_date, end_date)

    @server.tool(annotations=annotations)
    async def polar_get_sleep(start_date: str, end_date: str) -> dict[str, Any]:
        """Get bounded sleep results and scores; end_date is exclusive (YYYY-MM-DD)."""

        return await tools.get_sleep(start_date, end_date)

    @server.tool(annotations=annotations)
    async def polar_get_recovery(start_date: str, end_date: str) -> dict[str, Any]:
        """Get bounded Nightly Recharge results; end_date is exclusive (YYYY-MM-DD)."""

        return await tools.get_recovery(start_date, end_date)

    @server.tool(annotations=annotations)
    async def polar_get_training_sessions(start_date: str, end_date: str) -> dict[str, Any]:
        """Get training summaries without routes or raw samples; end_date is exclusive."""

        return await tools.get_training_sessions(start_date, end_date)

    @server.tool(annotations=annotations)
    async def polar_get_heart_rate(start_date: str, end_date: str) -> dict[str, Any]:
        """Get daily continuous-heart-rate statistics; end_date is exclusive (YYYY-MM-DD)."""

        return await tools.get_heart_rate(start_date, end_date)

    return server


def main() -> None:
    server = create_mcp_server(create_local_service())
    server.run(transport="stdio")


if __name__ == "__main__":  # pragma: no cover
    main()

