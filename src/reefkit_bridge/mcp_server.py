"""The Bridge as an MCP server on stdio. stdout carries the protocol only; logs go to stderr."""

from __future__ import annotations

import json
import logging
from typing import Any

import mcp_types as types
from mcp.server.lowlevel.server import NotificationOptions, Server
from mcp.server.stdio import stdio_server

import reefkit_bridge
from reefkit_bridge.core.errors import BridgeError
from reefkit_bridge.core.registry import Bridge

LOG = logging.getLogger(__name__)

INSTRUCTIONS = (
    "Tools for the user's local ReefKit applications. Only tools that are installed, configured and allowed are listed. "
    "Changes are proposed first: show the proposal or preview to the user and wait for their agreement before confirming."
)


def compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def build_server(bridge: Bridge) -> Server:
    async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        await bridge.maybe_reload()
        tools = [
            types.Tool(
                name=spec.name,
                description=spec.description,
                input_schema=spec.input_schema(),
                annotations=types.ToolAnnotations(read_only_hint=spec.permission == "read", open_world_hint=False),
            )
            for spec in bridge.exposed_tools()
        ]
        return types.ListToolsResult(tools=tools)

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        # A config change on disk may add or remove tools: tell the client so it can list them again.
        if await bridge.maybe_reload():
            try:
                await ctx.session.send_tool_list_changed()
            except Exception:  # noqa: BLE001 - optional courtesy; clients that cannot receive it just list again
                LOG.debug("tool list change not delivered", exc_info=True)
        try:
            result = await bridge.call_tool(params.name, params.arguments or {})
        except BridgeError as error:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text=compact({"error": error.to_dict()}))], is_error=True
            )
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=compact(result))],
            structured_content=result if isinstance(result, dict) else {"result": result},
        )

    def input_schema(name: str) -> dict[str, Any] | None:
        return next((s.input_schema() for s in bridge.exposed_tools() if s.name == name), None)

    return Server(
        "reefkit-bridge",
        version=reefkit_bridge.__version__,
        title="ReefKit Bridge",
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        get_tool_input_schema=input_schema,
    )


async def serve(bridge: Bridge | None = None) -> None:
    bridge = bridge or Bridge()
    await bridge.refresh()
    server = build_server(bridge)
    try:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options(NotificationOptions(tools_changed=True)))
    finally:
        await bridge.aclose()  # ends every child process
