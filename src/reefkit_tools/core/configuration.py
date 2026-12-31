"""Persistent per-user configuration: one JSON file, validated, written atomically, never holding a secret."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from reefkit_tools.core.errors import ToolsError

SCHEMA_VERSION = 1


def tools_home() -> Path:
    """``REEFKIT_TOOLS_HOME``, else ``%LOCALAPPDATA%\\ReefKit\\Tools`` (the launcher's own data folder)."""
    override = os.environ.get("REEFKIT_TOOLS_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "ReefKit" / "Tools"
    return Path.home() / ".reefkit-tools"


def config_path() -> Path:
    return tools_home() / "config.json"


class _Base(BaseModel):
    # Unknown keys are refused: a token pasted in the file would be an error, not silently stored.
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ConnectorConfig(_Base):
    enabled: bool = True
    read_only: bool = False
    timeout_s: float = Field(60, gt=0, le=3600)


class ShrimpitConfig(ConnectorConfig):
    timeout_s: float = Field(180, gt=0, le=3600)
    allowed_dirs: list[str] = []
    command: list[str] | None = None  # explicit launch command (development); default: auto-detected exe


class MantalayersConfig(ConnectorConfig):
    read_only: bool = True  # writing needs an explicit opt-in
    timeout_s: float = Field(120, gt=0, le=3600)
    allowed_dirs: list[str] = []  # read and, unless read_only, write
    command: list[str] | None = None  # explicit launch command (development); default: auto-detected exe


class ClaminderConfig(ConnectorConfig):
    read_only: bool = True  # writing needs an explicit opt-in
    timeout_s: float = Field(30, gt=0, le=3600)
    mode: Literal["stdio", "http"] = "stdio"
    command: list[str] | None = None  # stdio: explicit command; default: auto-detected Claminder.exe --mcp-stdio
    url: str | None = None  # http: https://host/mcp (or http://127.0.0.1:PORT/mcp)
    token_env: str = "CLAMINDER_MCP_TOKEN"  # NAME of the environment variable holding the token, never the token
    home: str | None = None  # forwarded as CLAMINDER_HOME
    local_db: str | None = None  # forwarded as CLAMINDER_LOCAL_DB


class OctotapConfig(ConnectorConfig):
    workspace: str | None = None  # folder of generated macro files; default: <tools home>/octotap/macros
    profile_read: bool = False  # opt-in: let assistants READ the macros of the real OctoTap profile (never written)
    profile_dir: str | None = None  # OctoTap data folder; default: the one OctoTap uses


class CoralpickConfig(ConnectorConfig):
    timeout_s: float = Field(60, gt=0, le=3600)
    command: list[str] | None = None  # explicit launch command (development); default: auto-detected CoralPick.exe


class SardipingConfig(ConnectorConfig):
    timeout_s: float = Field(120, gt=0, le=3600)  # a first per-program reading takes about 30 s, a cold start 25 s
    command: list[str] | None = None  # explicit launch command (development); default: auto-detected SardiPing.exe
    start_app: bool = True  # may an assistant's request start SardiPing in the background when it is closed?


class JellytimerConfig(ConnectorConfig):
    command: list[str] | None = None  # explicit launch command (development); default: auto-detected JellyTimer.exe
    start_app: bool = True  # may an assistant's request start JellyTimer in the background when it is closed?


class SeavConfig(ConnectorConfig):
    timeout_s: float = Field(120, gt=0, le=3600)  # printing a PDF starts a headless browser engine
    command: list[str] | None = None  # explicit launch command (development); default: auto-detected SeaV.exe


class ConnectorsConfig(_Base):
    shrimpit: ShrimpitConfig = ShrimpitConfig()
    claminder: ClaminderConfig = ClaminderConfig()
    octotap: OctotapConfig = OctotapConfig()
    coralpick: CoralpickConfig = CoralpickConfig()
    mantalayers: MantalayersConfig = MantalayersConfig()
    sardiping: SardipingConfig = SardipingConfig()
    jellytimer: JellytimerConfig = JellytimerConfig()
    seav: SeavConfig = SeavConfig()

    @model_validator(mode="after")
    def _one_folder_list(self) -> ConnectorsConfig:
        """Allowed folders are the same for every application. The list stays stored under ``shrimpit``, where
        launchers read and write it; folders kept for another connector by an older version are merged into it."""
        older = self.mantalayers.allowed_dirs
        self.shrimpit.allowed_dirs.extend(d for d in older if d not in self.shrimpit.allowed_dirs)
        older.clear()
        return self


class Config(_Base):
    version: int = SCHEMA_VERSION
    connectors: ConnectorsConfig = ConnectorsConfig()


def load_config(path: Path | None = None) -> Config:
    """Missing file = defaults. A corrupt or newer file is an error: it is never overwritten silently."""
    path = path or config_path()
    if not path.exists():
        return Config()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("version"), int) and data["version"] > SCHEMA_VERSION:
            raise ToolsError("config_error", f"{path.name} was written by a newer ReefKit Tools")
        return Config.model_validate(data)
    except ToolsError:
        raise
    except (OSError, ValueError, ValidationError) as error:
        raise ToolsError(
            "config_error",
            f"Invalid configuration file {path}: {_short(error)}",
            hint="Fix the file or run `reefkit-tools config reset`.",
        ) from error


def save_config(config: Config, path: Path | None = None) -> None:
    path = path or config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(config.model_dump_json(indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def set_value(config: Config, key: str, raw: str) -> Config:
    """``key`` is ``connector.field`` (e.g. ``claminder.url``); ``raw`` is JSON, else a plain string."""
    connector, _, name = key.partition(".")
    data = config.model_dump()
    if connector not in data["connectors"] or name not in data["connectors"][connector]:
        raise ToolsError("invalid_input", f"Unknown setting {key!r}", hint="See `reefkit-tools config show`.")
    try:
        value: Any = json.loads(raw)
    except ValueError:
        value = raw
    data["connectors"][connector][name] = value
    return _validated(data)


def unset_value(config: Config, key: str) -> Config:
    connector, _, name = key.partition(".")
    data = config.model_dump()
    if connector not in data["connectors"] or name not in data["connectors"][connector]:
        raise ToolsError("invalid_input", f"Unknown setting {key!r}")
    default = getattr(ConnectorsConfig(), connector).model_dump()[name]
    data["connectors"][connector][name] = default
    return _validated(data)


def revoke(config: Config, connector: str) -> Config:
    """Back to the safe defaults, with the connector switched off: no folder, no remote, no read-write."""
    data = config.model_dump()
    if connector not in data["connectors"]:
        raise ToolsError("invalid_input", f"Unknown connector {connector!r}")
    data["connectors"][connector] = {
        **getattr(ConnectorsConfig(), connector).model_dump(),
        "enabled": False,
    }
    return _validated(data)


def add_allowed_dir(config: Config, folder: str) -> Config:
    """Allow a folder to every application (see :meth:`ConnectorsConfig._one_folder_list`)."""
    path = Path(folder).expanduser().resolve()
    if not path.is_dir():
        raise ToolsError("invalid_input", f"Not an existing folder: {folder}")
    if path == Path(path.anchor):
        raise ToolsError("invalid_input", "A drive root cannot be allowed; choose a folder.")
    dirs = [d for d in config.connectors.shrimpit.allowed_dirs if d != str(path)]
    return set_value(config, "shrimpit.allowed_dirs", json.dumps([*dirs, str(path)]))


def remove_allowed_dir(config: Config, folder: str) -> Config:
    path = str(Path(folder).expanduser().resolve())
    dirs = config.connectors.shrimpit.allowed_dirs
    if path not in dirs:
        raise ToolsError("invalid_input", f"Not in the allowed folders: {folder}")
    return set_value(config, "shrimpit.allowed_dirs", json.dumps([d for d in dirs if d != path]))


def _validated(data: dict[str, Any]) -> Config:
    try:
        return Config.model_validate(data)
    except ValidationError as error:
        raise ToolsError("config_error", f"Invalid value: {_short(error)}") from error


def _short(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
    return str(error)
