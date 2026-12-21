"""Persistent per-user configuration: one JSON file, validated, written atomically, never holding a secret."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from reefkit_bridge.core.errors import BridgeError

SCHEMA_VERSION = 1


def bridge_home() -> Path:
    """``REEFKIT_BRIDGE_HOME``, else ``%LOCALAPPDATA%\\ReefKit\\Bridge`` (the launcher's own data folder)."""
    override = os.environ.get("REEFKIT_BRIDGE_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "ReefKit" / "Bridge"
    return Path.home() / ".reefkit-bridge"


def config_path() -> Path:
    return bridge_home() / "config.json"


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
    workspace: str | None = None  # folder of generated macro files; default: <bridge home>/octotap/macros


class ConnectorsConfig(_Base):
    shrimpit: ShrimpitConfig = ShrimpitConfig()
    claminder: ClaminderConfig = ClaminderConfig()
    octotap: OctotapConfig = OctotapConfig()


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
            raise BridgeError("config_error", f"{path.name} was written by a newer ReefKit Bridge")
        return Config.model_validate(data)
    except BridgeError:
        raise
    except (OSError, ValueError, ValidationError) as error:
        raise BridgeError(
            "config_error",
            f"Invalid configuration file {path}: {_short(error)}",
            hint="Fix the file or run `reefkit-bridge config reset`.",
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
        raise BridgeError("invalid_input", f"Unknown setting {key!r}", hint="See `reefkit-bridge config show`.")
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
        raise BridgeError("invalid_input", f"Unknown setting {key!r}")
    default = getattr(ConnectorsConfig(), connector).model_dump()[name]
    data["connectors"][connector][name] = default
    return _validated(data)


def revoke(config: Config, connector: str) -> Config:
    """Back to the safe defaults, with the connector switched off: no folder, no remote, no read-write."""
    data = config.model_dump()
    if connector not in data["connectors"]:
        raise BridgeError("invalid_input", f"Unknown connector {connector!r}")
    data["connectors"][connector] = {
        **getattr(ConnectorsConfig(), connector).model_dump(),
        "enabled": False,
    }
    return _validated(data)


def add_allowed_dir(config: Config, folder: str) -> Config:
    path = Path(folder).expanduser().resolve()
    if not path.is_dir():
        raise BridgeError("invalid_input", f"Not an existing folder: {folder}")
    if path == Path(path.anchor):
        raise BridgeError("invalid_input", "A drive root cannot be allowed; choose a folder.")
    dirs = [d for d in config.connectors.shrimpit.allowed_dirs if d != str(path)]
    return set_value(config, "shrimpit.allowed_dirs", json.dumps([*dirs, str(path)]))


def remove_allowed_dir(config: Config, folder: str) -> Config:
    path = str(Path(folder).expanduser().resolve())
    dirs = config.connectors.shrimpit.allowed_dirs
    if path not in dirs:
        raise BridgeError("invalid_input", f"Not in the allowed folders: {folder}")
    return set_value(config, "shrimpit.allowed_dirs", json.dumps([d for d in dirs if d != path]))


def _validated(data: dict[str, Any]) -> Config:
    try:
        return Config.model_validate(data)
    except ValidationError as error:
        raise BridgeError("config_error", f"Invalid value: {_short(error)}") from error


def _short(error: Exception) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors())
    return str(error)
