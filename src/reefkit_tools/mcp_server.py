"""ReefKit Tools as an MCP server on stdio. stdout carries the protocol only; logs go to stderr."""

from __future__ import annotations

import json
import logging
from typing import Any

import mcp_types as types
from mcp.server.lowlevel.server import NotificationOptions, Server
from mcp.server.stdio import stdio_server

import reefkit_tools
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from reefkit_tools.core.results import WithImages

LOG = logging.getLogger(__name__)

INSTRUCTIONS = (
    "Tools for the user's local ReefKit applications. Only tools that are installed, configured and allowed are listed. "
    "Changes are proposed first and confirmed only with the user's explicit agreement: show the proposal or preview and "
    'wait for it, unless the user already gave it, for these very operations, in their request ("I pre-approve", '
    '"apply directly"). Never ask again for an agreement already given; never extend it to later requests. '
)


def compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def build_server(hub: Hub) -> Server:
    async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        await hub.maybe_reload()
        tools = [
            types.Tool(
                name=spec.name,
                description=spec.description,
                input_schema=spec.input_schema(),
                annotations=types.ToolAnnotations(read_only_hint=spec.permission == "read", open_world_hint=False),
            )
            for spec in hub.exposed_tools()
        ]
        return types.ListToolsResult(tools=tools)

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        # A config change on disk may add or remove tools: tell the client so it can list them again.
        if await hub.maybe_reload():
            try:
                await ctx.session.send_tool_list_changed()
            except Exception:  # noqa: BLE001 - optional courtesy; clients that cannot receive it just list again
                LOG.debug("tool list change not delivered", exc_info=True)
        try:
            result = await hub.call_tool(params.name, params.arguments or {})
        except ToolsError as error:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=compact({"error": error.to_dict()}))], is_error=True
            )
        images: list[Any] = []
        if isinstance(result, WithImages):
            images = [types.ImageContent(type="image", data=data, mime_type=mime) for mime, data in result.images]
            result = result.data
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=compact(result)), *images],
            structured_content=result if isinstance(result, dict) else {"result": result},
        )

    def input_schema(name: str) -> dict[str, Any] | None:
        return next((s.input_schema() for s in hub.exposed_tools() if s.name == name), None)

    return Server(
        "reefkit-tools",
        version=reefkit_tools.__version__,
        title="ReefKit Tools",
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        get_tool_input_schema=input_schema,
    )


async def serve(hub: Hub | None = None) -> None:
    hub = hub or Hub()
    await hub.refresh()
    server = build_server(hub)
    try:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options(NotificationOptions(tools_changed=True)))
    finally:
        await hub.aclose()  # ends every child process
