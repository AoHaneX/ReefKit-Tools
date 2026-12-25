"""Claminder: tasks, day plan, birthdays and checklists through Claminder's own MCP connector.

ReefKit Tools never touches Claminder's database or services. It talks to the official MCP server, locally (the
``Claminder.exe --mcp-stdio`` connector) or remotely (streamable HTTP). The token is read from an environment
variable whose NAME is configured; it is never stored, logged or returned. Writes follow Claminder's own flow:
``propose_changes`` prepares a numbered batch, ``apply_proposal`` applies it after the user's agreement. That agreement
may have been given beforehand, in the request itself: ``propose_changes(preapproved=true)`` then creates and applies
the batch in one call. Claminder cannot check the agreement, and ReefKit Tools never sets ``preapproved`` itself.
"""

from __future__ import annotations

import os
from typing import Annotated, Any
from urllib.parse import urlparse

from mcp import StdioServerParameters
from pydantic import BaseModel, ConfigDict, Field

from reefkit_tools.connectors.base import CallContext, Connector, Status, ToolSpec
from reefkit_tools.core import discovery
from reefkit_tools.core.configuration import ClaminderConfig
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.mcp_client import BearerAuth, McpHost

EXE = "Claminder.exe"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

Version = str | int | None


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ContextParams(_P):
    known_context_version: Version = None
    known_tag_version: Version = None


class SearchParams(_P):
    query: str = ""
    tags: list[str] | None = None
    priorities: list[str] | None = None
    statuses: list[str] | None = None
    view: str = "all"
    sort: str = "date"
    include_archived: bool = False
    since_revision: int | None = None
    fields: list[str] | None = Field(None, description="Subset of task fields, to keep answers short")
    limit: Annotated[int, Field(ge=1, le=100)] = 20
    offset: Annotated[int, Field(ge=0)] = 0


class GetTasksParams(_P):
    ids: Annotated[list[str], Field(min_length=1, max_length=50)]
    fields: list[str] | None = None


class DayPlanParams(_P):
    date: str = Field("", description="YYYY-MM-DD, default today")


class BirthdaysParams(_P):
    query: str = ""
    start: str | None = Field(None, description="YYYY-MM-DD")
    end: str | None = Field(None, description="YYYY-MM-DD, at most 366 days after start")


class ChecklistsParams(_P):
    checklist: str = ""
    limit: Annotated[int, Field(ge=1, le=500)] = 100
    offset: Annotated[int, Field(ge=0)] = 0
    done: bool | None = None


class NoParams(_P):
    pass


class ListProposalsParams(_P):
    status: str = "pending"
    limit: Annotated[int, Field(ge=1, le=50)] = 10
    summary: bool = False
    fields: list[str] | None = None
    since: str | None = None


class ProposeParams(_P):
    operations: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=100)]
    summary: str = ""
    idempotency_key: str = Field("", description="Stable per user message, e.g. '<conversation>:<message number>'")
    source: str = "other"
    chat_url: str = ""
    detail: bool = False
    preapproved: bool = Field(
        False,
        description="Only if the user explicitly pre-approved these operations in their request. Needs idempotency_key.",
    )


class ApplyParams(_P):
    batch: str
    selection: str = Field("tout", description="'tout', 'tout sauf 2', '1 et 3' or 'aucun'")


class ClaminderConnector(Connector):
    id = "claminder"
    name = "Claminder"
    compatible = ">=0.1,<1"
    cli = "Tasks, day plan, birthdays, checklists and proposals"
    unlisted_until_found = True

    def __init__(self, config: ClaminderConfig):
        super().__init__(config)
        self.config: ClaminderConfig = config
        self._host: McpHost | None = None
        self._checked = False

    # ------------------------------------------------------------------ detection

    def _stdio_command(self) -> list[str] | None:
        if self.config.command:
            return list(self.config.command)
        app = discovery.launcher_install("claminder")
        return [str(app.path), "--mcp-stdio"] if app and app.path.name.lower() == EXE.lower() else None

    def _token(self) -> str | None:
        return os.environ.get(self.config.token_env) or None

    async def probe(self, deep: bool = False) -> Status:
        cfg = self.config
        if cfg.mode == "http":
            if not cfg.url:
                return Status(
                    "not_configured", detail="No server URL. Run `reefkit-tools config set claminder.url <url>`."
                )
            parsed = urlparse(cfg.url)
            if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in LOCAL_HOSTS):
                return Status("not_configured", detail="The URL must be https (http is accepted for localhost only).")
        elif self._stdio_command() is None:
            return Status("not_installed", detail=f"{EXE} not found. Set claminder.command or switch to http mode.")
        if self._token() is None:
            return Status("not_configured", detail=f"Environment variable {cfg.token_env} is not set.")
        if deep:
            try:
                version = await self._connect().server_version()
            except ToolsError as error:
                return Status("connection_error", detail=error.message)
            if version and not discovery.is_compatible(version, self.compatible):
                return Status("incompatible", version, f"Server reports {version}, expected {self.compatible}.")
            return Status("available", version)
        return Status("available", detail="Version is checked on first connection.")

    def _connect(self) -> McpHost:
        if self._host is None:
            token = self._token()
            if token is None:
                raise ToolsError("unavailable", f"Environment variable {self.config.token_env} is not set.")
            cfg = self.config
            if cfg.mode == "http":
                self._host = McpHost(self.name, cfg.url or "", BearerAuth(token))
            else:
                command = self._stdio_command()
                if command is None:
                    raise ToolsError("unavailable", f"{EXE} not found.")
                env = {"CLAMINDER_MCP_TOKEN": token}
                if cfg.home:
                    env["CLAMINDER_HOME"] = cfg.home
                if cfg.local_db:
                    env["CLAMINDER_LOCAL_DB"] = cfg.local_db
                self._host = McpHost(self.name, StdioServerParameters(command=command[0], args=command[1:], env=env))
        return self._host

    async def aclose(self) -> None:
        if self._host is not None:
            await self._host.aclose()
            self._host = None

    # ------------------------------------------------------------------ tools

    def tools(self) -> list[ToolSpec]:
        def spec(tool: str, description: str, params: type[BaseModel], permission="read", name: str | None = None):
            return ToolSpec(
                name or f"claminder_{tool}", description, params, permission, lambda p, c, t=tool: self._call(t, p, c)
            )

        return [
            spec(
                "claminder_context",
                "Start here: today's date, timezone, tags and write mode. Pass back the versions to skip unchanged parts.",
                ContextParams,
                name="claminder_context",
            ),
            spec("search_tasks", "Search tasks (filters, paging). Use `fields` to keep answers short.", SearchParams),
            spec("get_tasks", "Full details of tasks by id (max 50).", GetTasksParams),
            spec("get_day_plan", "The plan of one day: tasks and time slots.", DayPlanParams),
            spec("list_birthdays", "Birthdays, optionally within a date range.", BirthdaysParams),
            spec("list_checklists", "Checklists and their items.", ChecklistsParams),
            spec("list_trash", "Recently deleted items, restorable for 7 days.", NoParams),
            spec("list_proposals", "Change proposals by status (default pending).", ListProposalsParams),
            spec(
                "propose_changes",
                "Prepare a numbered batch of changes (max 100). Applying needs the user's explicit agreement, which they "
                'may have given up front in their request ("I pre-approve", "add them directly"): then pass '
                "preapproved=true with an idempotency_key to create and apply in one call, for that request only. "
                "Otherwise show the batch text and wait for their agreement before apply_proposal. Already applied "
                "(status accepted, auto_applied or preapproved): do not call apply_proposal. confirmation_reason: not applied, ask.",
                ProposeParams,
                "write",
            ),
            spec(
                "apply_proposal",
                "Apply a proposed batch the user explicitly agreed to (after seeing it, or up front in their request). "
                "Do not ask again for an agreement already given; do not call it for an applied batch.",
                ApplyParams,
                "write",
            ),
        ]

    async def _call(self, tool: str, params: BaseModel, context: CallContext) -> Any:
        arguments = params.model_dump(exclude_unset=True, exclude_none=True)
        if context.dry_run and tool in ("propose_changes", "apply_proposal"):
            return {"dry_run": True, "tool": f"claminder_{tool}", "operations": len(arguments.get("operations", []))}
        host = self._connect()
        if not self._checked:
            version = await host.server_version()
            if version and not discovery.is_compatible(version, self.compatible):
                raise ToolsError("unavailable", f"Claminder {version} is not supported (expected {self.compatible}).")
            self._checked = True
        result = await host.call(tool, arguments, self.config.timeout_s)
        # Claminder reports business and auth errors inside a normal result.
        if isinstance(result, dict) and isinstance(result.get("error"), dict):
            error = result["error"]
            code = str(error.get("code", "error"))
            kind = "permission_denied" if code in ("unauthorized", "forbidden") else "tool_error"
            raise ToolsError(kind, f"Claminder: {code}: {error.get('message', '')}".rstrip(": "))
        return result
