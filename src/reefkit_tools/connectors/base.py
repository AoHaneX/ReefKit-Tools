"""What a connector is: an identity, a cheap availability probe, and a list of typed tools."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

from reefkit_tools.core.configuration import ConnectorConfig

State = Literal["available", "not_installed", "disabled", "not_configured", "incompatible", "connection_error"]
Permission = Literal["read", "write"]


@dataclass
class CallContext:
    """What the caller (CLI or MCP) adds to a call: simulation mode and one-off folders given by a human."""

    dry_run: bool = False
    extra_dirs: tuple[str, ...] = ()


@dataclass
class ToolSpec:
    """One tool, shared by MCP and the CLI. ``params`` validates the input and is also the published schema."""

    name: str
    description: str
    params: type[BaseModel]
    permission: Permission
    handler: Callable[[Any, CallContext], Awaitable[Any]]  # (validated params model, call context)
    destructive: bool = False

    def input_schema(self) -> dict[str, Any]:
        return _compact(self.params.model_json_schema())


@dataclass
class Status:
    state: State
    version: str | None = None
    detail: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class Connector:
    id: str = ""
    name: str = ""
    compatible: str = ""  # PEP 440 specifier of supported application versions
    cli: str = ""  # one-line description of the CLI group
    unlisted_until_found: bool = False  # application not published yet: only shown on a PC that has it

    def __init__(self, config: ConnectorConfig):
        self.config = config
        self.shared_dirs: list[str] = []  # folders the user allowed with `config add-dir`

    async def probe(self, deep: bool = False) -> Status:
        """Availability without side effects. ``deep`` may start the application to check the connection."""
        raise NotImplementedError

    def tools(self) -> list[ToolSpec]:
        raise NotImplementedError

    async def aclose(self) -> None:
        return None


def _compact(schema: Any) -> Any:
    """Drop the schema noise that costs tokens but tells a model nothing (titles)."""
    if isinstance(schema, dict):
        # "properties" maps parameter names to schemas: a parameter may legitimately be called "title".
        return {k: (_compact_map(v) if k == "properties" else _compact(v)) for k, v in schema.items() if k != "title"}
    if isinstance(schema, list):
        return [_compact(v) for v in schema]
    return schema


def _compact_map(properties: dict[str, Any]) -> dict[str, Any]:
    return {name: _compact(schema) for name, schema in properties.items()}
