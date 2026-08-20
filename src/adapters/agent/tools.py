"""Claude Agent SDK custom tools backed directly by the Python core."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from adapters.read_tools import ReadOnlyPolarTools
from polar_core.service import PolarService


def create_agent_sdk_server(service: PolarService) -> Any:
    """Return an in-process SDK MCP server without launching the stdio adapter."""

    try:
        from claude_agent_sdk import create_sdk_mcp_server, tool
        from mcp.types import ToolAnnotations
    except ImportError as exc:  # pragma: no cover - depends on optional install
        raise RuntimeError("Install the agent adapter with: pip install -e '.[agent]'") from exc

    tools = ReadOnlyPolarTools(service)
    input_schema = {
        "type": "object",
        "properties": {
            "start_date": {"type": "string", "description": "Inclusive date, YYYY-MM-DD"},
            "end_date": {"type": "string", "description": "Exclusive date, YYYY-MM-DD"},
        },
        "required": ["start_date", "end_date"],
        "additionalProperties": False,
    }
    annotations = ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )

    def wrap(
        name: str,
        description: str,
        operation: Callable[[str, str], Awaitable[dict[str, Any]]],
    ) -> Any:
        @tool(name, description, input_schema, annotations=annotations)
        async def sdk_tool(arguments: dict[str, Any]) -> dict[str, Any]:
            result = await operation(str(arguments["start_date"]), str(arguments["end_date"]))
            return {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(result, separators=(",", ":")),
                    }
                ]
            }

        return sdk_tool

    sdk_tools = [
        wrap("polar_get_activity", "Read bounded Polar activity data.", tools.get_activity),
        wrap("polar_get_sleep", "Read bounded Polar sleep data.", tools.get_sleep),
        wrap("polar_get_recovery", "Read bounded Polar recovery data.", tools.get_recovery),
        wrap(
            "polar_get_training_sessions",
            "Read bounded Polar training summaries without routes or raw samples.",
            tools.get_training_sessions,
        ),
        wrap(
            "polar_get_heart_rate",
            "Read bounded daily Polar heart-rate statistics.",
            tools.get_heart_rate,
        ),
    ]
    return create_sdk_mcp_server(name="polar", version="0.1.0", tools=sdk_tools)
