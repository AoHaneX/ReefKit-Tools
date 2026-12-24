"""Manta Layers: inspect, edit, preview and export layered ``.manta`` projects.

ReefKit Tools does not read or write ``.manta`` files. It runs the ``mantalayers-mcp`` server that Manta Layers ships
(the editor's own model and renderer, headless) as a child process limited to the folders the user allowed, and
forwards calls to it. The tool list is a generated catalogue (``mantalayers_catalog``) so it is known without starting
anything; a contract test keeps it identical to the real server. Paths are checked here as well as in the server.
"""

from __future__ import annotations

import asyncio
import copy
from typing import Any

from mcp import StdioServerParameters
from pydantic import BaseModel, ConfigDict, model_validator

from reefkit_tools.connectors import mantalayers_catalog as catalog
from reefkit_tools.connectors.base import CallContext, Connector, Status, ToolSpec
from reefkit_tools.core import discovery
from reefkit_tools.core.configuration import MantalayersConfig
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.mcp_client import McpHost
from reefkit_tools.core.permissions import resolve_inside

INNO_APP_ID = "{A45B9C86-92FC-4E16-816E-068F492BA26A}"
MCP_EXE = "mantalayers-mcp.exe"

# Argument names that hold a path, wherever they sit in a call (operations are nested): what the server may read,
# and what it may write. Every ``x-path`` field of the catalogue must be listed here (checked by a test).
READ_KEYS = frozenset({"source", "template", "path", "paths"})
WRITE_KEYS = frozenset({"output", "output_dir"})


def _params_model(tool: dict[str, Any]) -> type[BaseModel]:
    """Validates the call against the server's own schema (required and known top-level fields) and publishes it."""
    schema = tool["input_schema"]
    properties = set(schema.get("properties", {}))
    required = set(schema.get("required", []))

    class Params(BaseModel):
        model_config = ConfigDict(extra="allow")

        @model_validator(mode="before")
        @classmethod
        def _known_fields(cls, data: Any) -> Any:
            if not isinstance(data, dict):
                raise ValueError("arguments must be an object")
            unknown = sorted(set(data) - properties)
            if unknown:
                raise ValueError(f"unknown properties: {', '.join(unknown)}")
            missing = sorted(required - set(data))
            if missing:
                raise ValueError(f"missing properties: {', '.join(missing)}")
            return data

        @classmethod
        def model_json_schema(cls, *args: Any, **kwargs: Any) -> dict[str, Any]:
            return copy.deepcopy(schema)

    Params.__name__ = Params.__qualname__ = tool["name"]
    return Params


class MantalayersConnector(Connector):
    id = "mantalayers"
    name = "Manta Layers"
    compatible = ">=1.3,<2"
    cli = "Inspect, edit, preview and export layered .manta projects"

    def __init__(self, config: MantalayersConfig):
        super().__init__(config)
        self.config: MantalayersConfig = config
        self._hosts: dict[tuple[str, ...], McpHost] = {}
        self._version: tuple[tuple[str, ...], str | None] | None = None
        self._tools = [self._spec(entry) for entry in catalog.TOOLS]

    # ------------------------------------------------------------------ detection

    def command(self) -> list[str] | None:
        if self.config.command:
            return list(self.config.command)
        app = discovery.launcher_install("manta-layers", INNO_APP_ID)
        root = (app.path if app.path.is_dir() else app.path.parent) if app else None
        # Manta Layers keeps its MCP server in a "mcp" sub-folder next to MantaLayers.exe.
        folders = [root / "mcp", root] if root else []
        found = discovery.find_executable(MCP_EXE, *folders)
        return [str(found.path)] if found else None

    async def probe(self, deep: bool = False) -> Status:
        command = self.command()
        if command is None:
            app = discovery.launcher_install("manta-layers", INNO_APP_ID)
            detail = (
                f"Manta Layers is installed but {MCP_EXE} was not found next to it (versions before 1.3 do not ship it)."
                if app
                else f"{MCP_EXE} not found (Manta Layers MCP server)."
            )
            return Status("not_installed", detail=detail + " Set mantalayers.command to use another location.")
        if not self.config.allowed_dirs:
            return Status(
                "not_configured",
                detail="No allowed folder. Run `reefkit-tools config add-dir <folder> --connector mantalayers`.",
            )
        key = tuple(command)
        if self._version is None or self._version[0] != key:
            self._version = (key, await asyncio.to_thread(discovery.run_version, command))
        version = self._version[1]
        if version is None:
            return Status("incompatible", detail="The server does not answer to --version.")
        if not discovery.is_compatible(version, self.compatible):
            return Status("incompatible", version, f"Version {version} is outside {self.compatible}.")
        if deep:
            host = self._host(command, self._dirs())
            try:
                running = await host.server_version()
                info = await host.call("mantalayers_info", {}, self.config.timeout_s)
            except ToolsError as error:
                return Status("connection_error", version, error.message)
            if not discovery.is_compatible(running, self.compatible):
                return Status("incompatible", running, f"Server reports {running}, expected {self.compatible}.")
            if isinstance(info, dict) and info.get("contract") != catalog.CONTRACT:
                return Status(
                    "incompatible", running, f"Tool contract {info.get('contract')} differs from {catalog.CONTRACT}."
                )
        return Status("available", version)

    def _dirs(self, extra: tuple[str, ...] = ()) -> list[str]:
        return [*self.config.allowed_dirs, *extra]

    def _host(self, command: list[str], dirs: list[str]) -> McpHost:
        flags = [item for d in dirs for item in ("--allow-dir", d)]
        if self.config.read_only:
            flags.append("--read-only")  # the server refuses writes too, whatever the hub lets through
        key = (*command, *flags)
        if key not in self._hosts:
            self._hosts[key] = McpHost(
                self.name, StdioServerParameters(command=command[0], args=[*command[1:], *flags])
            )
        return self._hosts[key]

    async def aclose(self) -> None:
        for host in self._hosts.values():
            await host.aclose()
        self._hosts.clear()

    # ------------------------------------------------------------------ tools

    def _spec(self, entry: dict[str, Any]) -> ToolSpec:
        name, permission = entry["name"], entry["permission"]
        takes_confirm = "confirm" in entry["input_schema"].get("properties", {})
        return ToolSpec(
            name,
            entry["description"],
            _params_model(entry),
            permission,
            lambda p, c, n=name, w=takes_confirm: self._call(n, p, c, w),
        )

    def tools(self) -> list[ToolSpec]:
        return self._tools

    async def _call(self, tool: str, params: BaseModel, context: CallContext, takes_confirm: bool) -> Any:
        command = self.command()
        if command is None:
            raise ToolsError("unavailable", f"{MCP_EXE} not found.")
        dirs = self._dirs(context.extra_dirs)
        arguments = {k: v for k, v in params.model_dump().items() if v is not None}
        arguments = _resolve_paths(arguments, dirs)
        if context.dry_run and takes_confirm:
            arguments["confirm"] = False  # the server then only describes what it would write
        result = await self._host(command, dirs).call(tool, arguments, self.config.timeout_s, images=True)
        if context.dry_run and isinstance(result, dict):
            result["dry_run"] = True
        return result


def _resolve_paths(value: Any, dirs: list[str], key: str | None = None) -> Any:
    """Real, absolute, inside an allowed folder: every path argument, at any depth, before the server sees it."""
    if isinstance(value, dict):
        return {k: _resolve_paths(v, dirs, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve_paths(v, dirs, key) for v in value]
    if isinstance(value, str) and key in (READ_KEYS | WRITE_KEYS):
        return str(resolve_inside(value, dirs, what=key))
    return value
