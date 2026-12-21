"""OctoTap: design macro definitions as JSON files that OctoTap's own importer accepts.

OctoTap has no headless interface yet, so this connector never talks to the application: it validates macros with
OctoTap's own rules and writes ``*.octotap.json`` files into a Hub workspace folder. The user imports them from
OctoTap. Nothing is ever executed, no shortcut is activated, OctoTap's data folder and active profile are never
touched, and every write needs ``confirm=true`` after the preview has been shown.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from reefkit_tools.connectors.base import CallContext, Connector, Status, ToolSpec
from reefkit_tools.connectors.octotap import macros, profile
from reefkit_tools.connectors.octotap.vendor import octotap_models as models
from reefkit_tools.core import discovery
from reefkit_tools.core.configuration import OctotapConfig, tools_home
from reefkit_tools.core.errors import ToolsError

_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,100}$")

SAVE_HELP = (
    "Create or replace a macro file from a macro object: {name, description?, actions:[{kind,...}], interval?, stop?, target?}. "
    "kinds: mouse_click(button,clicks,position) mouse_move mouse_drag scroll(dx,dy) key_press(key,count) key_combo(keys) "
    "key_sequence(keys) type_text(text) wait(duration_ms); any action takes delay_before_ms/delay_after_ms; "
    "position:{mode:current|points|area,points:[[x,y]],area:[x,y,w,h]}; interval:{mode:fixed,ms}; stop:{max_cycles,max_duration_ms}; "
    "target:{mode:active|window|app,title,process}. Use delay_between_actions_ms for a fixed pause between actions. "
    "Not saved until confirm=true: show the preview to the user first. Never runs the macro."
)


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoParams(_P):
    pass


class FileParams(_P):
    file: str = Field(description="Macro file name in the workspace")


class ValidateParams(_P):
    macro: dict[str, Any] | None = Field(None, description="Macro object or OctoTap export document")
    file: str | None = Field(None, description="Or the name of a file in the workspace")


class ProfileMacroParams(_P):
    macro: str = Field(description="Id or exact name of a macro in the OctoTap profile")


class SaveParams(_P):
    macro: dict[str, Any]
    file: str | None = Field(None, description="File name (default: from the macro name)")
    delay_between_actions_ms: float | None = Field(None, ge=0, le=86_400_000)
    overwrite: bool = False
    confirm: bool = False


class DuplicateParams(FileParams):
    new_name: str = Field(min_length=1, max_length=100)
    confirm: bool = False


class ExportParams(_P):
    files: list[str] | None = Field(None, description="Workspace files to bundle (default: all)")
    file: str = Field("export", description="Name of the bundle written in the exports sub-folder")
    confirm: bool = False


class OctotapConnector(Connector):
    id = "octotap"
    name = "OctoTap"
    compatible = ">=1.0,<2"  # application versions whose macro export schema (octotap.macros v1) is supported
    cli = "Design and validate macro files for OctoTap"

    def __init__(self, config: OctotapConfig):
        super().__init__(config)
        self.config: OctotapConfig = config

    @property
    def workspace(self) -> Path:
        return Path(self.config.workspace) if self.config.workspace else tools_home() / "octotap" / "macros"

    async def probe(self, deep: bool = False) -> Status:
        if self.config.workspace and not Path(self.config.workspace).is_absolute():
            return Status("not_configured", detail="octotap.workspace must be an absolute path.")
        app = discovery.launcher_install("octotap")
        return Status(
            "available",
            detail=f"Writes macro files to {self.workspace}; import them from OctoTap.",
            extra={
                "octotap_installed": app is not None,
                "schema": f"{macros.EXPORT_FORMAT} v{macros.SCHEMA_VERSION}",
                "profile_read": self.config.profile_read,
            },
        )

    def tools(self) -> list[ToolSpec]:
        return [*self._workspace_tools(), *(self._profile_tools() if self.config.profile_read else [])]

    def _profile_tools(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                "octotap_list_profile_macros",
                "Macros of the user's real OctoTap profile (read only): id, name, number of actions.",
                NoParams,
                "read",
                self._profile_list,
            ),
            ToolSpec(
                "octotap_get_profile_macro",
                "One macro of the real OctoTap profile by id or name, with a readable preview. To change it, pass a "
                "modified copy to octotap_save_macro: the profile itself is never written.",
                ProfileMacroParams,
                "read",
                self._profile_get,
            ),
        ]

    def _workspace_tools(self) -> list[ToolSpec]:
        return [
            ToolSpec("octotap_list_macros", "Macro files in the workspace.", NoParams, "read", self._list),
            ToolSpec("octotap_get_macro", "Read a macro file with a readable preview.", FileParams, "read", self._get),
            ToolSpec(
                "octotap_validate_macro",
                "Check a macro (object or workspace file) with OctoTap's rules; returns problems, warnings and a preview.",
                ValidateParams,
                "read",
                self._validate,
            ),
            ToolSpec("octotap_save_macro", SAVE_HELP, SaveParams, "write", self._save),
            ToolSpec(
                "octotap_duplicate_macro",
                "Copy a macro file under a new name (hotkey cleared). Needs confirm=true.",
                DuplicateParams,
                "write",
                self._duplicate,
            ),
            ToolSpec(
                "octotap_export_macros",
                "Bundle workspace macros into one OctoTap export file. Needs confirm=true.",
                ExportParams,
                "write",
                self._export,
            ),
        ]

    # ------------------------------------------------------------------ real profile (read only, opt-in)

    def _profile_macros(self) -> list[dict[str, Any]]:
        return profile.read_profile_macros(profile.profile_directory(self.config.profile_dir))

    async def _profile_list(self, params: NoParams, context: CallContext) -> dict[str, Any]:
        rows = [
            {"id": m.get("id", "?"), "name": m.get("name", "?"),
             "actions": len(m["actions"]) if isinstance(m.get("actions"), list) else 0}
            for m in self._profile_macros()
        ]  # fmt: skip
        return {"count": len(rows), "macros": rows[:200]}

    async def _profile_get(self, params: ProfileMacroParams, context: CallContext) -> dict[str, Any]:
        wanted = params.macro.strip().casefold()
        found = [
            m
            for m in self._profile_macros()
            if wanted in (str(m.get("id", "")).casefold(), str(m.get("name", "")).casefold())
        ]
        if not found:
            raise ToolsError("invalid_input", f"No macro with that id or name in the OctoTap profile: {params.macro}")
        if len(found) > 1:
            raise ToolsError("invalid_input", "Several macros have that name: use the id.")
        macro, problems, _ = macros.build(found[0])
        return {"macro": found[0], **({"problems": problems} if problems else macros.describe(macro))}

    # ------------------------------------------------------------------ files

    def _path(self, name: str, folder: Path | None = None) -> Path:
        folder = folder or self.workspace
        if not _NAME.match(name) or ".." in name:
            raise ToolsError("invalid_input", f"Invalid file name {name!r}: letters, digits, space, . _ - only.")
        return folder / (name if name.endswith(macros.SUFFIX) else name + macros.SUFFIX)

    def _read(self, name: str) -> list[dict[str, Any]]:
        path = self._path(name)
        if not path.is_file():
            raise ToolsError("invalid_input", f"No such macro file in the workspace: {name}")
        if path.stat().st_size > macros.MAX_BYTES:
            raise ToolsError("invalid_input", f"{name} is too large to be a macro file.")
        return macros.read_text(path.read_text(encoding="utf-8"))

    @staticmethod
    def _write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)

    @staticmethod
    def _slug(name: str) -> str:
        ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60] or "macro"

    # ------------------------------------------------------------------ tools

    async def _list(self, params: NoParams, context: CallContext) -> dict[str, Any]:
        files = []
        for path in sorted(self.workspace.glob(f"*{macros.SUFFIX}"))[:200] if self.workspace.is_dir() else []:
            try:
                names = [m.get("name", "?") if isinstance(m, dict) else "?" for m in self._read(path.name)]
                files.append({"file": path.name, "macros": names})
            except ToolsError as error:
                files.append({"file": path.name, "error": error.message})
        return {"workspace": str(self.workspace), "files": files}

    async def _get(self, params: FileParams, context: CallContext) -> dict[str, Any]:
        out = []
        for raw in self._read(params.file):
            macro, problems, warnings = macros.build(raw)
            out.append({"macro": raw, **({"problems": problems} if problems else macros.describe(macro))})
        return {"file": params.file, "macros": out}

    async def _validate(self, params: ValidateParams, context: CallContext) -> dict[str, Any]:
        if (params.macro is None) == (params.file is None):
            raise ToolsError("invalid_input", "Give exactly one of macro or file.")
        raws = macros.parse_document(params.macro) if params.macro is not None else self._read(params.file or "")
        results = []
        for raw in raws:
            macro, problems, warnings = macros.build(raw)
            results.append(
                {"valid": not problems, **({"problems": problems} if problems else macros.describe(macro)),
                 **({"warnings": warnings} if warnings else {})}
            )  # fmt: skip
        return {"valid": all(r["valid"] for r in results), "macros": results}

    def _prepare(
        self, raws: list[dict[str, Any]], delay: float | None = None
    ) -> list[tuple[models.Macro, dict[str, Any]]]:
        prepared = []
        for raw in raws:
            macro, problems, warnings = macros.build(raw, delay_between_ms=delay)
            if problems:
                shown = "; ".join(problems[:8]) + (f" (+{len(problems) - 8} more)" if len(problems) > 8 else "")
                raise ToolsError(
                    "invalid_input", f"Invalid macro {raw.get('name', '?') if isinstance(raw, dict) else '?'}: {shown}"
                )
            prepared.append((macro, {**macros.describe(macro), **({"warnings": warnings} if warnings else {})}))
        return prepared

    def _commit(
        self,
        plan: list[tuple[Path, models.Macro, dict[str, Any]]],
        confirm: bool,
        context: CallContext,
        written_text: dict[Path, str],
    ) -> dict[str, Any]:
        files = [{"file": path.name, **preview} for path, _, preview in plan]
        if not confirm or context.dry_run:
            return {"saved": False, "needs_confirmation": True, "workspace": str(self.workspace), "files": files,
                    "next": "Show this preview to the user; call again with confirm=true once they agree."}  # fmt: skip
        for path, _, _ in plan:
            self._write(path, written_text[path])
        return {"saved": True, "workspace": str(self.workspace), "files": files,
                "next": "Import the file(s) from OctoTap. Nothing was run."}  # fmt: skip

    async def _save(self, params: SaveParams, context: CallContext) -> dict[str, Any]:
        raws = macros.parse_document(params.macro)
        if params.file and len(raws) > 1:
            raise ToolsError("invalid_input", "file can only be set when saving a single macro.")
        prepared = self._prepare(raws, params.delay_between_actions_ms)
        plan, texts = [], {}
        for macro, preview in prepared:
            path = self._path(params.file if params.file is not None else self._slug(macro.name))
            if path.exists() and not params.overwrite:
                raise ToolsError("invalid_input", f"{path.name} already exists: pass overwrite=true to replace it.")
            plan.append((path, macro, preview))
            texts[path] = macros.to_export([macro])
        return self._commit(plan, params.confirm, context, texts)

    async def _duplicate(self, params: DuplicateParams, context: CallContext) -> dict[str, Any]:
        raws = self._read(params.file)
        if len(raws) != 1:
            raise ToolsError(
                "invalid_input", f"{params.file} holds {len(raws)} macros: only a single-macro file can be duplicated."
            )
        macro, _ = self._prepare(raws)[0]
        macro.name = params.new_name
        macro.id, macro.created, macro.updated = models.new_id(), models.now_iso(), models.now_iso()
        path = self._path(self._slug(params.new_name))
        if path.exists():
            raise ToolsError("invalid_input", f"{path.name} already exists.")
        return self._commit([(path, macro, macros.describe(macro))], params.confirm, context,
                            {path: macros.to_export([macro])})  # fmt: skip

    async def _export(self, params: ExportParams, context: CallContext) -> dict[str, Any]:
        names = params.files or [p.name for p in sorted(self.workspace.glob(f"*{macros.SUFFIX}"))]
        if not names:
            raise ToolsError("invalid_input", "No macro file to export.")
        raws = [raw for name in names for raw in self._read(name)]
        prepared = self._prepare(raws)
        path = self._path(params.file, self.workspace / "exports")
        if path.exists():
            raise ToolsError("invalid_input", f"{path.name} already exists in exports.")
        text = macros.to_export([m for m, _ in prepared])
        plan = [(path, prepared[0][0], {"macros": len(prepared), "names": [m.name for m, _ in prepared]})]
        return self._commit(plan, params.confirm, context, {path: text})
