"""CoralPick: colors, palettes, harmonies, image colors, contrast and palette exports.

ReefKit Tools holds no color logic. Each call runs ``CoralPick --api`` with one JSON request: CoralPick applies it
to its open window when there is one, to its saved preferences otherwise. Paths are checked here, against the
folders the user allowed, before CoralPick sees them.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from reefkit_tools.connectors.base import CallContext, Connector, Permission, Status, ToolSpec
from reefkit_tools.core import discovery
from reefkit_tools.core.configuration import CoralpickConfig
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.permissions import resolve_inside

INNO_APP_ID = "{E2EF4EFE-3639-4EBC-84D7-753BD385D9AF}"
EXE = "CoralPick.exe"
API = 1
# Where the installed application says it offers the interface (version 1.1 and later).
MARKER = Path("_internal") / "coralpick" / "assets" / "agent.json"

# CoralPick's error codes, in ReefKit Tools' own terms.
_ERRORS = {
    "invalid_input": "invalid_input",
    "not_found": "invalid_input",
    "not_configured": "unavailable",
    "incompatible": "unavailable",
    "unavailable": "connection_error",
    "unreadable": "config_error",
}

Color = Annotated[str, Field(pattern=r"^#?[0-9A-Fa-f]{6}$", description="#RRGGBB")]
Name = Annotated[str, Field(min_length=1, max_length=40, description="Palette name")]
Colors = Annotated[list[Color], Field(min_length=1, max_length=10)]
Format = Literal["json", "css", "qss", "tailwind", "txt", "png"]


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoParams(_P):
    pass


class NameParams(_P):
    name: Name


class ColorParams(_P):
    color: Color | None = Field(None, description="Default: the color currently selected in CoralPick")


class ExtractParams(_P):
    image: str = Field(description="Absolute path of a PNG, JPEG, WebP, BMP or GIF file in an allowed folder")
    count: Annotated[int, Field(ge=1, le=10)] = 10
    save_as: Name | None = Field(None, description="Also save the colors as this palette in CoralPick")
    confirm: bool = Field(False, description="Replace an existing palette, once the user agreed")


class CompareParams(_P):
    first: Color
    second: Color


class ContrastParams(_P):
    foreground: Color
    background: Color


class SaveParams(_P):
    name: Name
    colors: Colors
    confirm: bool = Field(False, description="Replace an existing palette, once the user agreed")


class LoadParams(_P):
    name: Name
    confirm: bool = Field(False, description="Discard unsaved colors on screen, once the user agreed")


class ExportParams(_P):
    format: Format
    name: Name | None = Field(None, description="Saved palette to export, or the title of `colors`")
    colors: Colors | None = Field(None, description="Colors to export instead of a saved palette")
    output_path: str | None = Field(
        None,
        description="Absolute file in an allowed folder (.json, .css, .qss, .txt, .png; tailwind: .css). "
        "Omit to get the text back.",
    )
    confirm: bool = Field(False, description="Replace an existing file, once the user agreed")

    @model_validator(mode="after")
    def _source(self) -> ExportParams:
        if self.name is None and self.colors is None:
            raise ValueError("name or colors is required")
        return self


class CoralpickConnector(Connector):
    id = "coralpick"
    name = "CoralPick"
    compatible = ">=1.1,<2"
    cli = "couleurs, palettes, harmonies, extraction et export"

    def __init__(self, config: CoralpickConfig):
        super().__init__(config)
        self.config: CoralpickConfig = config

    # ------------------------------------------------------------------ detection

    def executable(self) -> Path | None:
        app = discovery.launcher_install("coralpick", INNO_APP_ID)
        folders = [app.path if app.path.is_dir() else app.path.parent] if app else []
        found = discovery.find_executable(EXE, *folders)
        return found.path if found else None

    def command(self) -> list[str] | None:
        if self.config.command:
            return list(self.config.command)
        exe = self.executable()
        return [str(exe)] if exe else None

    async def probe(self, deep: bool = False) -> Status:
        command = self.command()
        if command is None:
            return Status("not_installed", detail="CoralPick not found. Set coralpick.command to use another location.")
        if self.config.command:
            try:
                info = await self._request("info", {}, False)
            except ToolsError as error:
                return Status("incompatible", detail=error.message)
        else:
            # An older CoralPick has no marker: it must not be started with arguments it does not know.
            try:
                info = json.loads((Path(command[0]).parent / MARKER).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return Status(
                    "incompatible",
                    detail="This CoralPick has no assistant interface: update it to 1.1 or later in ReefKit Launcher.",
                )
        version = str(info.get("version"))
        if info.get("api") != API or not discovery.is_compatible(version, self.compatible):
            return Status("incompatible", version, f"Version {version} is outside {self.compatible}.")
        if deep and not self.config.command:
            try:
                await self._request("info", {}, False)
            except ToolsError as error:
                return Status("connection_error", version, error.message)
        return Status("available", version)

    # ------------------------------------------------------------------ calls

    async def _request(self, op: str, args: dict[str, Any], dry_run: bool) -> Any:
        command = self.command()
        if command is None:
            raise ToolsError("unavailable", "CoralPick not found.")
        with tempfile.TemporaryDirectory(prefix="reefkit-coralpick-") as folder:
            request, response = Path(folder) / "request.json", Path(folder) / "response.json"
            message = {"api": API, "op": op, "args": args, "dry_run": dry_run}
            request.write_text(json.dumps(message), encoding="utf-8")
            try:
                process = await asyncio.create_subprocess_exec(  # fixed argument list, no shell
                    *command,
                    "--api",
                    str(request),
                    str(response),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,  # our own stdout carries the MCP protocol
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                )
            except OSError as error:
                raise ToolsError("connection_error", f"CoralPick cannot be started ({error.strerror}).") from error
            try:
                await asyncio.wait_for(process.wait(), self.config.timeout_s)
            except TimeoutError:
                raise ToolsError("timeout", f"CoralPick did not answer within {self.config.timeout_s:g} s.") from None
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            try:
                answer = json.loads(response.read_text(encoding="utf-8"))
                if answer["ok"]:
                    return answer["result"]
                code, text = answer["error"]["code"], answer["error"]["message"]
            except (OSError, ValueError, KeyError, TypeError):
                raise ToolsError(
                    "connection_error", f"CoralPick gave no answer (exit code {process.returncode})."
                ) from None
        raise ToolsError(_ERRORS.get(code, "tool_error"), f"CoralPick: {text}")

    # ------------------------------------------------------------------ tools

    def _inside(self, value: str, context: CallContext, what: str) -> str:
        return str(resolve_inside(value, [*self.shared_dirs, *context.extra_dirs], what=what))

    def tools(self) -> list[ToolSpec]:
        def spec(tool: str, op: str, permission: Permission, description: str, params: type[BaseModel]) -> ToolSpec:
            return ToolSpec(tool, description, params, permission, lambda p, c, op=op: self._call(op, p, c))

        return [
            spec(
                "coralpick_get_state",
                "state",
                "read",
                "CoralPick's current color, favorites, picking history and saved palette names.",
                NoParams,
            ),
            spec("coralpick_get_palette", "get_palette", "read", "Colors of a saved palette.", NameParams),
            spec(
                "coralpick_harmonies",
                "harmonies",
                "read",
                "Color harmonies (complementary, analogous, triadic…) of a color.",
                ColorParams,
            ),
            spec(
                "coralpick_extract_colors",
                "extract",
                "read",
                "Dominant colors of a local image with their proportion; transparent pixels ignored, look-alikes "
                "merged. save_as also stores them as a palette.",
                ExtractParams,
            ),
            spec(
                "coralpick_compare_colors",
                "compare",
                "read",
                "Visual difference (Delta E 2000) of two colors.",
                CompareParams,
            ),
            spec(
                "coralpick_check_contrast",
                "contrast",
                "read",
                "WCAG contrast ratio and AA/AAA verdicts for a text color on a background.",
                ContrastParams,
            ),
            spec(
                "coralpick_save_palette",
                "save_palette",
                "write",
                "Save a named palette of 1 to 10 colors. Changing an existing one needs confirm=true: show the "
                "preview to the user first.",
                SaveParams,
            ),
            spec(
                "coralpick_add_favorite",
                "add_favorite",
                "write",
                "Put a color in the first free favorite slot of CoralPick.",
                ColorParams,
            ),
            spec(
                "coralpick_load_palette",
                "load_palette",
                "write",
                "Show a saved palette in CoralPick. Unsaved colors on screen are kept unless confirm=true.",
                LoadParams,
            ),
            spec(
                "coralpick_export_palette",
                "export",
                "write",
                "Export a palette as JSON, CSS variables, Qt style sheet, Tailwind theme, HEX list or PNG swatch. "
                "An existing file is replaced only with confirm=true.",
                ExportParams,
            ),
        ]

    async def _call(self, op: str, params: BaseModel, context: CallContext) -> Any:
        args = params.model_dump(exclude_none=True)
        if op == "extract":
            if "save_as" in args and self.config.read_only:
                raise ToolsError("permission_denied", "CoralPick is read-only in the configuration.")
            args["image"] = self._inside(args["image"], context, "image")
        if "output_path" in args:
            args["output_path"] = self._inside(args["output_path"], context, "output_path")
        return await self._request(op, args, context.dry_run)
