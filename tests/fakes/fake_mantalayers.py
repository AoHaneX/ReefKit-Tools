"""Stand-in for mantalayers-mcp: same command line and tool names (from the catalogue), no project work.

Every tool answers with the arguments it received, so tests can see what the hub really forwarded.
"""

import argparse
import asyncio
import base64
import json
import os
import sys
import time

import mcp_types as types
from mcp.server.lowlevel.server import Server
from mcp.server.stdio import stdio_server

from reefkit_tools.connectors import mantalayers_catalog as catalog

parser = argparse.ArgumentParser()
parser.add_argument("--version", action="store_true")
parser.add_argument("--fake-version", default=catalog.SERVER_VERSION)
parser.add_argument("--fake-contract", type=int, default=catalog.CONTRACT)
parser.add_argument("--mode", default="ok", choices=["ok", "crash", "slow", "noisy"])
parser.add_argument("--allow-dir", action="append", default=[])
parser.add_argument("--read-only", action="store_true")
parser.add_argument("--pidfile")
args, _ = parser.parse_known_args()
if args.version:
    print(f"mantalayers-mcp {args.fake_version}")
    sys.exit(0)
if args.pidfile:
    with open(args.pidfile, "w") as handle:
        handle.write(str(os.getpid()))

PIXEL = base64.b64encode(
    base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==")
).decode()


async def main() -> None:
    async def list_tools(ctx, params):
        return types.ListToolsResult(
            tools=[types.Tool(name=t["name"], description=t["description"], input_schema=t["input_schema"])
                   for t in catalog.TOOLS if not (t["permission"] == "write" and args.read_only)])  # fmt: skip

    async def call_tool(ctx, params):
        if args.mode == "crash":
            os._exit(3)
        if args.mode == "slow":
            time.sleep(30)  # noqa: ASYNC251 - blocking on purpose: a stuck server
        if args.mode == "noisy":
            print("garbage on stdout from a misbehaving child")
        data = {"tool": params.name, "arguments": params.arguments or {}, "allowed": args.allow_dir,
                "read_only": args.read_only, "contract": args.fake_contract}  # fmt: skip
        content = [types.TextContent(type="text", text=json.dumps(data))]
        if params.name == "mantalayers_render_preview":
            content.append(types.ImageContent(type="image", data=PIXEL, mime_type="image/png"))
        return types.CallToolResult(content=content, structured_content=data)

    server = Server("mantalayers", version=args.fake_version, on_list_tools=list_tools, on_call_tool=call_tool,
                    get_tool_input_schema=lambda name: next((t["input_schema"] for t in catalog.TOOLS if t["name"] == name), None))  # fmt: skip
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


asyncio.run(main())
