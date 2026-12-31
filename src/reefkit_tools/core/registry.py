"""ReefKit Tools: owns the configuration, the connectors and their tools, and is the only place a tool is called.

CLI and MCP both go through ``Hub.call_tool``: same validation, same permissions, same result.
"""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

import reefkit_tools
from reefkit_tools.connectors.base import CallContext, Connector, Status, ToolSpec
from reefkit_tools.core.configuration import Config, config_path, load_config
from reefkit_tools.core.errors import ToolsError

LOG = logging.getLogger(__name__)


def connector_classes() -> list[type[Connector]]:
    """The connectors this build ships. Static on purpose: nothing is ever loaded from a discovered folder."""
    from reefkit_tools.connectors.claminder import ClaminderConnector
    from reefkit_tools.connectors.coralpick import CoralpickConnector
    from reefkit_tools.connectors.jellytimer import JellytimerConnector
    from reefkit_tools.connectors.mantalayers import MantalayersConnector
    from reefkit_tools.connectors.octotap import OctotapConnector
    from reefkit_tools.connectors.sardiping import SardipingConnector
    from reefkit_tools.connectors.seav import SeavConnector
    from reefkit_tools.connectors.shrimpit import ShrimpitConnector

    return [
        ShrimpitConnector,
        ClaminderConnector,
        OctotapConnector,
        CoralpickConnector,
        MantalayersConnector,
        SardipingConnector,
        JellytimerConnector,
        SeavConnector,
    ]


class _NoParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _StatusParams(_NoParams):
    refresh: bool = False


class Hub:
    def __init__(self, config: Config | None = None):
        self._explicit = config is not None
        self.config_error: ToolsError | None = None
        self.config = config or self._load()
        self._signature = self._file_signature()
        self.connectors: dict[str, Connector] = {}
        self.status: dict[str, Status] = {}
        self._core = self._core_tools()
        self._build()

    # ------------------------------------------------------------------ configuration and connectors

    def _load(self) -> Config:
        try:
            self.config_error = None
            return load_config()
        except ToolsError as error:
            # Fail closed: a broken file must not widen access. Everything is off until it is fixed.
            self.config_error = error
            data = Config().model_dump()
            for section in data["connectors"].values():
                section["enabled"] = False
            return Config.model_validate(data)

    @staticmethod
    def _file_signature() -> tuple[int, int] | None:
        try:
            stat = config_path().stat()
        except OSError:
            return None
        return stat.st_mtime_ns, stat.st_size

    def _build(self) -> None:
        for cls in connector_classes():
            section = getattr(self.config.connectors, cls.id)
            old = self.connectors.get(cls.id)
            if old is None or old.config != section:
                self.connectors[cls.id] = cls(section)
            self.connectors[cls.id].shared_dirs = list(self.config.connectors.shrimpit.allowed_dirs)

    async def refresh(self, deep: bool = False, only: str | None = None) -> bool:
        """Reload the configuration and re-probe the connectors (one with ``only``); True if the tool list changed."""
        before = self.tool_names()
        if not self._explicit:
            self.config = self._load()
            self._signature = self._file_signature()
        stale = {i: c for i, c in self.connectors.items() if c.config != getattr(self.config.connectors, i)}
        for connector in stale.values():
            await connector.aclose()
        self._build()
        for connector in self.connectors.values():
            if only is None or connector.id == only:
                await self._probe(connector, deep)
        return self.tool_names() != before

    async def maybe_reload(self) -> bool:
        """Cheap check used before each MCP request: refresh only when the config file changed on disk."""
        if self._explicit or self._file_signature() == self._signature:
            return False
        return await self.refresh()

    async def _probe(self, connector: Connector, deep: bool) -> None:
        if not connector.config.enabled:
            self.status[connector.id] = Status("disabled", detail="Disabled in the configuration.")
            return
        try:
            self.status[connector.id] = await connector.probe(deep)
        except ToolsError as error:
            self.status[connector.id] = Status(_state_of(error), detail=error.message)
        except Exception as error:
            LOG.exception("probe of %s failed", connector.id)
            self.status[connector.id] = Status("connection_error", detail=f"{type(error).__name__}")

    # ------------------------------------------------------------------ tools

    def _core_tools(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                "reefkit_status",
                "ReefKit Tools version and how many connectors are usable. refresh=true re-detects applications.",
                _StatusParams,
                "read",
                self._tool_status,
            ),
            ToolSpec(
                "reefkit_list_connectors",
                "Each connector with its state, version, detail and tools.",
                _NoParams,
                "read",
                self._tool_list,
            ),
        ]

    def _all_tools(self) -> list[tuple[str, ToolSpec]]:
        found = [("core", spec) for spec in self._core]
        for connector in self.connectors.values():
            found += [(connector.id, spec) for spec in connector.tools()]
        return found

    def _usable(self, connector_id: str, spec: ToolSpec) -> ToolsError | None:
        """None if the tool may be called now, else the reason it may not."""
        if connector_id == "core":
            return None
        connector = self.connectors[connector_id]
        status = self.status.get(connector_id)
        if not connector.config.enabled:
            return ToolsError("permission_denied", f"The {connector.name} connector is disabled.")
        if status is None or status.state not in ("available", "connection_error"):
            state = status.state if status else "not probed"
            return ToolsError("unavailable", f"{connector.name} is {state}: {status.detail if status else ''}".strip())
        if spec.permission == "write" and connector.config.read_only:
            return ToolsError("permission_denied", f"{connector.name} is read-only in the configuration.")
        return None

    def exposed_tools(self) -> list[ToolSpec]:
        return [spec for cid, spec in self._all_tools() if self._usable(cid, spec) is None]

    def tool_names(self) -> list[str]:
        return [spec.name for spec in self.exposed_tools()]

    async def call_tool(self, name: str, arguments: dict[str, Any] | None, context: CallContext | None = None) -> Any:
        found = next(((cid, spec) for cid, spec in self._all_tools() if spec.name == name), None)
        if found is None:
            raise ToolsError("invalid_input", f"Unknown tool: {name}")
        connector_id, spec = found
        denied = self._usable(connector_id, spec)
        if denied:
            raise denied
        try:
            params = spec.params.model_validate(arguments or {})
        except ValidationError as error:
            fields = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'input'}: {e['msg']}" for e in error.errors())
            raise ToolsError("invalid_input", f"{name}: {fields}") from None
        try:
            result = await spec.handler(params, context or CallContext())
        except ToolsError as error:
            if error.code in ("connection_error", "timeout") and connector_id in self.status:
                self.status[connector_id] = Status("connection_error", self.status[connector_id].version, error.message)
            raise
        except Exception as error:
            LOG.exception("tool %s failed", name)
            raise ToolsError("internal", f"{name}: unexpected {type(error).__name__}; see the log.") from error
        if connector_id in self.status and self.status[connector_id].state == "connection_error":
            self.status[connector_id] = Status("available", self.status[connector_id].version)
        return result

    # ------------------------------------------------------------------ core tools

    def summary(self) -> list[dict[str, Any]]:
        names: dict[str, list[str]] = {}
        for cid, spec in self._all_tools():
            if cid != "core" and self._usable(cid, spec) is None:
                names.setdefault(cid, []).append(spec.name)
        rows = []
        for connector in self.connectors.values():
            status = self.status.get(connector.id) or Status("not_configured", detail="Not probed yet.")
            if connector.unlisted_until_found and status.state == "not_installed":
                continue
            row = {"id": connector.id, "name": connector.name, **{k: v for k, v in asdict(status).items() if v}}
            row["read_only"] = connector.config.read_only
            row["tools"] = names.get(connector.id, [])
            rows.append(row)
        return rows

    async def _tool_status(self, params: _StatusParams, context: CallContext) -> dict[str, Any]:
        if params.refresh:
            await self.refresh()
        rows = self.summary()
        result: dict[str, Any] = {
            "version": reefkit_tools.__version__,
            "connectors": {r["id"]: r["state"] for r in rows},
            "tools": len(self.exposed_tools()),
        }
        if self.config_error:
            result["config_error"] = self.config_error.message
        return result

    async def _tool_list(self, params: _NoParams, context: CallContext) -> list[dict[str, Any]]:
        return self.summary()

    async def aclose(self) -> None:
        for connector in self.connectors.values():
            await connector.aclose()


def _state_of(error: ToolsError) -> str:
    return {"unavailable": "not_installed", "config_error": "not_configured"}.get(error.code, "connection_error")
