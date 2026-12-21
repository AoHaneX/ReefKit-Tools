"""Shrimp'It: image compression, conversion, resizing and upscaling.

ReefKit Tools does not copy the engine. It runs the ``shrimpit-mcp`` server that Shrimp'It ships, as a child process
restricted to the folders the user allowed, and forwards typed calls to it. Paths are checked here as well, so a
mistake in one layer is caught by the other.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp import StdioServerParameters
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from reefkit_tools.connectors.base import CallContext, Connector, Status, ToolSpec
from reefkit_tools.core import discovery
from reefkit_tools.core.configuration import ShrimpitConfig
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.mcp_client import McpHost
from reefkit_tools.core.permissions import resolve_inside

INNO_APP_ID = "{4EA00032-3707-4362-B2D3-699D21C4FA44}"
MCP_EXE = "shrimpit-mcp.exe"


def _format(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip().upper()
        return {"JPG": "JPEG"}.get(value, value)
    return value


Format = Annotated[Literal["JPEG", "PNG", "WEBP"], BeforeValidator(_format)]
Quality = Annotated[int, Field(ge=1, le=95)]


class _Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inputs: Annotated[list[str], Field(min_length=1, max_length=100, description="Absolute file or folder paths")]
    output_dir: str | None = Field(None, description="Absolute folder for the results (default: next to the source)")
    recursive: bool = Field(False, description="Include sub-folders of input folders")


class CompressParams(_Batch):
    output_format: Format | None = Field(None, description="Default: keep each source's format")
    quality: Quality = 80


class ConvertParams(_Batch):
    output_format: Format
    quality: Quality = 80


class ResizeParams(_Batch):
    width: int = Field(ge=1)
    height: int | None = Field(None, ge=1)
    keep_ratio: bool = True
    mode: Literal["photo", "illustration"] = "photo"
    output_format: Format | None = None
    quality: Quality = 95


class UpscaleParams(_Batch):
    scale: Literal[2, 3, 4] = 2
    mode: Literal["photo", "illustration", "pixel_art"] = "photo"
    output_format: Format | None = None
    quality: Quality = 95
    sharpen: bool = True
    sharpen_radius: float | None = Field(None, ge=0.5, le=2)
    sharpen_amount: int | None = Field(None, ge=0, le=100)
    sharpen_threshold: int | None = Field(None, ge=0, le=10)
    illustration_filter: Literal["bicubic", "lanczos"] | None = None


class InfoParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ShrimpitConnector(Connector):
    id = "shrimpit"
    name = "Shrimp'It"
    compatible = ">=1.3,<2"
    cli = "Compress, convert, resize and upscale images"

    def __init__(self, config: ShrimpitConfig):
        super().__init__(config)
        self.config: ShrimpitConfig = config
        self._hosts: dict[tuple[str, ...], McpHost] = {}
        self._version: tuple[tuple[str, ...], str | None] | None = None

    # ------------------------------------------------------------------ detection

    def command(self) -> list[str] | None:
        if self.config.command:
            return list(self.config.command)
        app = discovery.launcher_install("shrimpit", INNO_APP_ID)
        root = (app.path if app.path.is_dir() else app.path.parent) if app else None
        # Shrimp'It installed by ReefKit Launcher keeps its MCP server in a "mcp" sub-folder next to ShrimpIt.exe.
        folders = [root / "mcp", root] if root else []
        found = discovery.find_executable(MCP_EXE, *folders)
        return [str(found.path)] if found else None

    async def probe(self, deep: bool = False) -> Status:
        command = self.command()
        if command is None:
            app = discovery.launcher_install("shrimpit", INNO_APP_ID)
            detail = (
                f"Shrimp'It is installed but {MCP_EXE} was not found next to it (versions before 1.4 do not ship it)."
                if app
                else f"{MCP_EXE} not found (Shrimp'It MCP server)."
            )
            return Status("not_installed", detail=detail + " Set shrimpit.command to use another location.")
        if not self.config.allowed_dirs:
            return Status("not_configured", detail="No allowed folder. Run `reefkit-tools config add-dir <folder>`.")
        key = tuple(command)
        if self._version is None or self._version[0] != key:
            self._version = (key, await asyncio.to_thread(discovery.run_version, command))
        version = self._version[1]
        if version is None:
            return Status("incompatible", detail="The server does not answer to --version.")
        if not discovery.is_compatible(version, self.compatible):
            return Status("incompatible", version, f"Version {version} is outside {self.compatible}.")
        if deep:
            host = self._host(command, list(self.config.allowed_dirs))
            try:
                running = await host.server_version()
            except ToolsError as error:
                return Status("connection_error", version, error.message)
            if not discovery.is_compatible(running, self.compatible):
                return Status("incompatible", running, f"Server reports {running}, expected {self.compatible}.")
        return Status("available", version)

    def _host(self, command: list[str], dirs: list[str]) -> McpHost:
        key = (*command, "--allow-dir", *dirs)
        if key not in self._hosts:
            params = StdioServerParameters(command=command[0], args=[*command[1:], "--allow-dir", *dirs])
            self._hosts[key] = McpHost(self.name, params)
        return self._hosts[key]

    async def aclose(self) -> None:
        for host in self._hosts.values():
            await host.aclose()
        self._hosts.clear()

    # ------------------------------------------------------------------ tools

    def tools(self) -> list[ToolSpec]:
        def spec(name: str, description: str, params: type[BaseModel], permission="write") -> ToolSpec:
            return ToolSpec(name, description, params, permission, lambda p, c, n=name: self._call(n, p, c))

        return [
            spec(
                "shrimpit_info",
                "Allowed folders, supported formats and limits of the image engine.",
                InfoParams,
                "read",
            ),
            spec(
                "shrimpit_compress_images",
                "Make images lighter without resizing (metadata removed). Writes new <name>-min files; originals untouched.",
                CompressParams,
            ),
            spec("shrimpit_convert_images", "Convert images to JPEG, PNG or WebP. Writes new files.", ConvertParams),
            spec(
                "shrimpit_resize_images",
                "Enlarge images to a width/height (never shrinks). Writes new files.",
                ResizeParams,
            ),
            spec(
                "shrimpit_upscale_images",
                "Enlarge images 2x to 4x with a mode suited to the content. Writes new files.",
                UpscaleParams,
            ),
        ]

    async def _call(self, tool: str, params: BaseModel, context: CallContext) -> Any:
        command = self.command()
        if command is None:
            raise ToolsError("unavailable", f"{MCP_EXE} not found.")
        dirs = [*self.config.allowed_dirs, *context.extra_dirs]
        arguments = params.model_dump(exclude_unset=True, exclude_none=True)
        if "inputs" in arguments:
            arguments["inputs"] = [str(resolve_inside(p, dirs, what="input")) for p in arguments["inputs"]]
        if "output_dir" in arguments:
            arguments["output_dir"] = str(resolve_inside(arguments["output_dir"], dirs, what="output_dir"))
        if context.dry_run and tool != "shrimpit_info":
            missing = [p for p in arguments["inputs"] if not Path(p).exists()]
            plan: dict[str, Any] = {"dry_run": True, "tool": tool, "inputs": len(arguments["inputs"])}
            if missing:
                plan["missing"] = missing
            return plan
        result = await self._host(command, dirs).call(tool, arguments, self.config.timeout_s)
        return _strip_none(result)


def _strip_none(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip_none(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_strip_none(v) for v in value]
    return value
