"""SardiPing: the state of the Internet connection, what it carried, speed tests and the network cards.

ReefKit Tools holds no measurement. Each call runs ``SardiPing.exe --api`` with one JSON request: SardiPing answers
from the instance that is running (one monitoring, one history, one test queue) and, when none runs and the
configuration allows it, starts itself in the background first, so closing the assistant's connection never stops the
monitoring. Nothing here touches Windows: the only operation that does (restarting network cards) is refused by
SardiPing itself until its user allows it in Settings, and Windows then asks the user to confirm on their screen.

One tool per operation: the parameters are small, so a model reads a short description for each.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Annotated, Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from reefkit_tools.connectors.base import CallContext, Connector, Permission, Status, ToolSpec
from reefkit_tools.core import discovery
from reefkit_tools.core.configuration import SardipingConfig
from reefkit_tools.core.errors import ToolsError

INNO_APP_ID = "{6CF2534F-AE91-4B01-86B8-D05B77311BB1}"
EXE = "SardiPing.exe"
API = 1
# Where the installed application says it offers the interface.
MARKER = Path("_internal") / "sardiping" / "assets" / "agent.json"
COLD_START_S = 30.0  # what a request leaves for starting a closed SardiPing before it is answered
DAY = 86400

# SardiPing's error codes, in ReefKit Tools' own terms.
_ERRORS = {
    "invalid_input": "invalid_input",
    "budget": "invalid_input",  # over the volume an assistant may use: ask for less
    "disabled": "permission_denied",
    "forbidden": "permission_denied",
    "busy": "tool_error",
    "unavailable": "unavailable",
    "not_running": "unavailable",
    "incompatible": "unavailable",
    "unknown_operation": "invalid_input",  # an operation id that does not exist (a SardiPing too old: see _failure)
    "app_unavailable": "connection_error",
    "connection_error": "connection_error",
}
_HINTS = {
    "connection_error": "A slow reading (programs: about 20 s the first time) can time out when Windows is busy. Ask again.",
    "disabled": "The user can switch assistants on in SardiPing: Settings, Assistants IA.",
    "forbidden": "Only the user can allow it, in SardiPing: Settings, Assistants IA. Ask them; do not retry.",
    "not_running": "Ask the user to open SardiPing, or allow it with `reefkit-tools config set sardiping.start_app true`.",
}


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoParams(_P):
    pass


class UsageParams(_P):
    seconds: Annotated[int, Field(ge=10, le=3600)] | None = Field(None, description="Window in seconds (60)")


class VolumeParams(_P):
    seconds: Annotated[int, Field(ge=60, le=60 * DAY)] | None = Field(None, description="Period before until (one day)")
    since: Annotated[float, Field(ge=0)] | None = Field(None, description="Start, epoch seconds; instead of seconds")
    until: Annotated[float, Field(ge=0)] | None = Field(None, description="End, epoch seconds (now)")

    @model_validator(mode="after")
    def _either(self) -> VolumeParams:
        if self.since is not None and self.seconds is not None:
            raise ValueError("give since or seconds, not both")
        return self


class AppsParams(_P):
    seconds: Annotated[int, Field(ge=3600, le=30 * DAY)] | None = Field(None, description="Period in seconds (one day)")
    limit: Annotated[int, Field(ge=1, le=100)] | None = Field(None, description="Programs listed (20)")


class LatencyParams(_P):
    seconds: Annotated[int, Field(ge=10, le=30 * DAY)] | None = Field(None, description="Window in seconds (600)")


class OutagesParams(_P):
    days: Annotated[int, Field(ge=1, le=365)] | None = Field(None, description="Last N days (7)")
    limit: Annotated[int, Field(ge=1, le=200)] | None = Field(None, description="Most recent outages listed (50)")


class SpeedHistoryParams(_P):
    days: Annotated[int, Field(ge=1, le=365)] | None = Field(None, description="Last N days (30)")
    limit: Annotated[int, Field(ge=1, le=100)] | None = Field(None, description="Results listed (20)")
    kind: Literal["quick", "full", "down", "up", "download"] | None = None


class StatisticsParams(_P):
    days: Annotated[int, Field(ge=1, le=365)] | None = Field(None, description="Last N days; 1 is today (1)")


class SpeedtestParams(_P):
    kind: Literal["quick", "full", "down", "up"] | None = Field(None, description="Default: full")


class DownloadParams(_P):
    size_mb: Annotated[float, Field(ge=1, le=10_000)] = Field(description="Size of the real download, in MB")


class ResultParams(_P):
    operation: Annotated[str, Field(min_length=1, max_length=64)] | None = Field(
        None, description="Id; default: latest"
    )


class CancelParams(_P):
    operation: Annotated[str, Field(min_length=1, max_length=64)] | None = Field(
        None, description="Id; default: running"
    )


class RestartParams(_P):
    scope: Literal["wired", "wifi", "all"] | None = Field(None, description="Which real cards to restart")
    name: Annotated[str, Field(min_length=1, max_length=256, pattern=r"^[^\x00-\x1f]+$")] | None = Field(
        None, description="Exact name of one card, as sardiping_adapters lists it"
    )

    @model_validator(mode="after")
    def _one(self) -> RestartParams:
        if (self.scope is None) == (self.name is None):
            raise ValueError("give scope or name, exactly one")
        return self


class RestartResultParams(_P):
    id: Annotated[str, Field(min_length=1, max_length=64)] | None = Field(None, description="Id; default: latest")


class _Tool(NamedTuple):
    name: str
    description: str
    params: type[BaseModel]
    permission: Permission
    op: str
    slow: bool = False  # Windows PowerShell behind it: seconds, and about 20 s the first time
    starts: bool = True  # may start a closed SardiPing (not for the follow-up of something that was running)
    destructive: bool = False


_TESTS = "Uses data and loads the line, inside the user's limits; poll sardiping_test_result."
TOOLS = [
    _Tool(
        "sardiping_status",
        "Is SardiPing running, its version, monitoring state, test in progress and the limits the user set for "
        "assistants (tests, restart). Never starts SardiPing: a closed one answers running=false.",
        NoParams,
        "read",
        "app.status",
        starts=False,
    ),
    _Tool(
        "sardiping_network",
        "The connection now: state (stable, degraded, down…), reasons, interface, latency, jitter, loss, DNS, HTTPS, "
        "and the rate USED by the machine next to the last rate MEASURED by a test (never mixed).",
        NoParams,
        "read",
        "network.status",
    ),
    _Tool(
        "sardiping_usage",
        "Average and peak rate USED by the machine over the last seconds (up to an hour): what it transfers, not what "
        "the line can carry.",
        UsageParams,
        "read",
        "network.usage",
    ),
    _Tool(
        "sardiping_volume",
        "Bytes received and sent by the whole connection over a period (up to 60 days) from Windows' data counter: "
        "seconds before now, or since/until in epoch seconds. Windows updates it each minute. Slow the first time.",
        VolumeParams,
        "read",
        "network.volume",
        slow=True,
    ),
    _Tool(
        "sardiping_apps",
        "Bytes received and sent per program (name only) over the last hours or days (up to 30), biggest first, with "
        "its share of the total and its open connections. The first reading takes about 20 seconds (more when Windows is busy); ask again if it times out.",
        AppsParams,
        "read",
        "apps.usage",
        slow=True,
    ),
    _Tool(
        "sardiping_latency",
        "Latency statistics over a window (10 s to 30 days): average, min, max, jitter, loss. Live up to an hour, "
        "recorded history beyond.",
        LatencyParams,
        "read",
        "latency.stats",
    ),
    _Tool(
        "sardiping_outages",
        "Dated outages with their durations (one may be ongoing); count and total cover the whole period.",
        OutagesParams,
        "read",
        "outages.history",
    ),
    _Tool(
        "sardiping_speed_history",
        "Past speed-test and download results (rates MEASURED), newest first.",
        SpeedHistoryParams,
        "read",
        "speedtest.history",
    ),
    _Tool(
        "sardiping_statistics",
        "Availability, outages, slowdowns, events and the averages of the measured tests over a period (1 = today).",
        StatisticsParams,
        "read",
        "connection.statistics",
    ),
    _Tool(
        "sardiping_adapters",
        "The network cards Windows knows: name, status, medium, real card or virtual. No address. "
        "Use a name from here with sardiping_restart.",
        NoParams,
        "read",
        "adapters.list",
        slow=True,
    ),
    _Tool(
        "sardiping_diagnose",
        "Runs the connection diagnostic (a few seconds, light): card, router, DNS, HTTPS, loss; the verdict is only "
        "'probable'. Poll sardiping_test_result.",
        NoParams,
        "write",
        "diagnose",
    ),
    _Tool(
        "sardiping_speedtest",
        f"Runs a speed test (kind: quick, full, down, up) against the server the user chose. {_TESTS}",
        SpeedtestParams,
        "write",
        "speedtest.run",
    ),
    _Tool(
        "sardiping_download",
        f"Runs a real download of size_mb from the user's configured server (no address can be given). {_TESTS}",
        DownloadParams,
        "write",
        "download.run",
    ),
    _Tool(
        "sardiping_test_result",
        "Progress and result of a diagnostic, speed test or download started by sardiping_diagnose, "
        "sardiping_speedtest or sardiping_download (operation id, else the latest).",
        ResultParams,
        "read",
        "test.result",
        starts=False,
    ),
    _Tool(
        "sardiping_test_cancel",
        "Cancels a test an assistant started (never one the user started).",
        CancelParams,
        "write",
        "test.cancel",
        starts=False,
    ),
    _Tool(
        "sardiping_restart",
        "Restarts the real network cards of a scope (wired, wifi, all) or one card by exact name. It CUTS THE "
        "CONNECTION for seconds: do it only when the user asked. Refused until the user allows it in SardiPing "
        "(Settings, Assistants IA); Windows then asks them to accept on their screen, which you cannot do. Returns "
        "an id: poll sardiping_restart_result.",
        RestartParams,
        "write",
        "adapters.restart",
        slow=True,
        destructive=True,
    ),
    _Tool(
        "sardiping_restart_result",
        "Outcome of a restart: running, then done with ok, down (not back up after 30 s), denied (the user refused "
        "Windows' prompt), timeout, busy, none or failed.",
        RestartResultParams,
        "read",
        "adapters.result",
        starts=False,
    ),
]


class SardipingConnector(Connector):
    id = "sardiping"
    name = "SardiPing"
    compatible = ">=1.0,<2"
    cli = "connexion Internet : état, latence, volumes, programmes, tests de débit et cartes réseau"

    def __init__(self, config: SardipingConfig):
        super().__init__(config)
        self.config: SardipingConfig = config

    # ------------------------------------------------------------------ detection

    def executable(self) -> Path | None:
        app = discovery.launcher_install("sardiping", INNO_APP_ID)
        folders = [app.path if app.path.is_dir() else app.path.parent] if app else []
        found = discovery.find_executable(EXE, *folders)
        return found.path if found else None

    def command(self) -> list[str] | None:
        if self.config.command:
            return list(self.config.command)
        exe = self.executable()
        return [str(exe)] if exe else None

    async def probe(self, deep: bool = False) -> Status:
        """Never starts SardiPing: its version comes from a marker file, or from ``app.status`` (not running is fine)."""
        command = self.command()
        if command is None:
            return Status("not_installed", detail="SardiPing not found. Set sardiping.command to use another location.")
        if self.config.command:
            try:
                info = await self._request("app.status", {}, False, 20)
            except ToolsError as error:
                return Status("incompatible", detail=error.message)
        else:
            # An application without the marker must not be started with arguments it does not know.
            try:
                info = json.loads((Path(command[0]).parent / MARKER).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return Status("incompatible", detail="This SardiPing has no assistant interface: update it.")
        version = str(info.get("version"))
        if info.get("api") != API or not discovery.is_compatible(version, self.compatible):
            return Status("incompatible", version, f"Version {version} is outside {self.compatible}.")
        if deep and not self.config.command:
            try:
                info = await self._request("app.status", {}, False, 20)
            except ToolsError as error:
                return Status("connection_error", version, error.message)
        return Status("available", version, extra={"running": info.get("running")} if "running" in info else {})

    # ------------------------------------------------------------------ calls

    @staticmethod
    def _failure(code: str, message: str, data: Any) -> ToolsError:
        text = f"SardiPing: {message}"
        if data:  # e.g. the limit an assistant went over
            text += f" {json.dumps(data, ensure_ascii=False, separators=(',', ':'))[:300]}"
        if code == "unknown_operation" and message.startswith("Unknown operation: "):  # the operation itself, not an id
            return ToolsError("unavailable", text, hint="Update SardiPing in ReefKit Launcher.")
        return ToolsError(_ERRORS.get(code, "tool_error"), text, hint=_HINTS.get(code))

    async def _request(self, op: str, args: dict[str, Any], start_app: bool, wait_s: float) -> Any:
        """One ``SardiPing.exe --api`` process. ``wait_s``: how long SardiPing may take to answer once it runs."""
        command = self.command()
        if command is None:
            raise ToolsError("unavailable", "SardiPing not found.")
        with tempfile.TemporaryDirectory(prefix="reefkit-sardiping-") as folder:
            request, response = Path(folder) / "request.json", Path(folder) / "response.json"
            message = {"api": API, "op": op, "args": args, "start_app": start_app, "timeout_s": wait_s}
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
                raise ToolsError("connection_error", f"SardiPing cannot be started ({error.strerror}).") from error
            try:
                await asyncio.wait_for(process.wait(), self.config.timeout_s)
            except TimeoutError:
                raise ToolsError("timeout", f"SardiPing did not answer within {self.config.timeout_s:g} s.") from None
            finally:
                if process.returncode is None:
                    process.kill()  # only the short-lived request: a SardiPing it started keeps running
                    await process.wait()
            try:
                answer = json.loads(response.read_text(encoding="utf-8"))
                if answer["ok"]:
                    result = answer["result"]
                    if answer.get("started_app") and isinstance(result, dict):
                        result = {**result, "app_started": True}
                    return result
                problem = answer["error"]
                failure = self._failure(str(problem["code"]), str(problem["message"]), problem.get("data"))
            except (OSError, ValueError, KeyError, TypeError):
                raise ToolsError(
                    "connection_error", f"SardiPing gave no answer (exit code {process.returncode})."
                ) from None
        raise failure

    def _start_app(self) -> bool:
        """An assistant may start a closed SardiPing only when allowed, and never from a read-only setup."""
        return self.config.start_app and not self.config.read_only

    def _wait(self, slow: bool) -> float:
        """How long SardiPing may take to answer: the budget minus a cold start; slow readings get the most."""
        room = max(5.0, self.config.timeout_s - COLD_START_S)
        return room if slow else min(20.0, room)

    # ------------------------------------------------------------------ tools

    def tools(self) -> list[ToolSpec]:
        return [
            ToolSpec(
                t.name,
                t.description,
                t.params,
                t.permission,
                lambda p, c, t=t: self._call(t, p, c),
                destructive=t.destructive,
            )
            for t in TOOLS
        ]

    async def _call(self, tool: _Tool, params: BaseModel, context: CallContext) -> Any:
        args = params.model_dump(exclude_none=True)
        if tool.permission == "write" and context.dry_run:
            return {"dry_run": True, "would_call": tool.op, "arguments": args}
        start = tool.starts and self._start_app()
        result = await self._request(tool.op, args, start, self._wait(tool.slow))
        if tool.op == "app.status" and isinstance(result, dict) and result.get("running") is False:
            result["can_start_app"] = self._start_app()
        return result
