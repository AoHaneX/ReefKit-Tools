"""JellyTimer: timers, alarms, stopwatch, Pomodoro, naps, programs, sounds, history and statistics.

ReefKit Tools holds no time logic and no clock. Each call runs ``JellyTimer.exe --api`` with one JSON request:
JellyTimer answers from the instance that is running (the only clock, so its mini windows and the assistant stay in
step) and, when none runs and the configuration allows it, starts itself in the background first. Closing the
assistant's connection therefore never stops a timer or an alarm. Paths are checked here, against the folders the
user allowed, before JellyTimer sees them; files are written here too.

The tools are grouped (one tool per domain, an ``action`` inside): few descriptions for a model to read, and one
table, ``_Rule``, that both validates a call and documents it.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from reefkit_tools.connectors.base import CallContext, Connector, Permission, Status, ToolSpec
from reefkit_tools.core import discovery
from reefkit_tools.core.configuration import JellytimerConfig
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.permissions import resolve_inside

INNO_APP_ID = "{6CBE0493-0B43-4F21-8BD2-0EA1B35FBF4D}"
EXE = "JellyTimer.exe"
API = 1
# Where the installed application says it offers the interface (version 1.0 and later).
MARKER = Path("_internal") / "jellytimer" / "assets" / "agent.json"

# JellyTimer's error codes, in ReefKit Tools' own terms.
_ERRORS = {
    "invalid_input": "invalid_input",
    "not_found": "invalid_input",
    "ambiguous": "invalid_input",
    "invalid_state": "invalid_input",
    "never_rings": "invalid_input",
    "not_snoozable": "invalid_input",
    "read_only": "invalid_input",
    "sound_unavailable": "invalid_input",
    "disabled": "permission_denied",
    "not_running": "unavailable",
    "engine_unavailable": "unavailable",
    "audio_unavailable": "unavailable",
    "incompatible": "unavailable",
    "app_unavailable": "connection_error",
    "connection_error": "connection_error",
}
_HINTS = {
    "disabled": "The user can switch assistants on in JellyTimer: Settings, Assistants IA.",
    "not_running": "Ask the user to open JellyTimer, or allow it with `reefkit-tools config set jellytimer.start_app true`.",
}

Ref = Annotated[str, Field(min_length=1, max_length=120, description="Id, or exact name when it is unique")]
Text = Annotated[str, Field(min_length=1, max_length=120)]
Day = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$", description="YYYY-MM-DD")]
When = Annotated[str, Field(min_length=8, max_length=40, description="ISO date (whole day) or date-time")]
Minutes = Annotated[int, Field(ge=1, le=240)]


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Rule(NamedTuple):
    """What one action of a grouped tool sends (``op``) and which parameters it takes."""

    op: str
    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    one_of: tuple[str, ...] = ()  # at least one of these
    same_as: str = ""  # documentation only: "takes what <action> takes" instead of listing it again


class _Grouped(_P):
    """A tool with an ``action``: each action takes only its own parameters, so a misplaced one is refused."""

    RULES: ClassVar[dict[str, _Rule]]
    action: str  # narrowed to a Literal by every tool

    @model_validator(mode="after")
    def _per_action(self) -> _Grouped:
        action = self.action
        rule = self.RULES[action]
        given = {k for k in self.model_fields_set if k != "action" and getattr(self, k) is not None}
        missing = [k for k in rule.required if k not in given]
        if missing:
            raise ValueError(f"{action} needs {', '.join(missing)}")
        if rule.one_of and not given & set(rule.one_of):
            raise ValueError(f"{action} needs {' or '.join(rule.one_of)}")
        stray = sorted(given - {*rule.required, *rule.optional, *rule.one_of})
        if stray:
            raise ValueError(f"{action} does not take {', '.join(stray)}")
        return self


def _doc(rules: dict[str, _Rule]) -> str:
    """``action(required*, optional…)`` for each action: the description cannot drift from the validation."""
    parts = []
    for action, rule in rules.items():
        names = [f"{n}*" for n in rule.required]
        names += ["|".join(rule.one_of) + "*"] if rule.one_of else []
        names += [f"as {rule.same_as}"] if rule.same_as else list(rule.optional)
        parts.append(f"{action}({', '.join(names)})")
    return " ".join(parts)


# ---------------------------------------------------------------------------------------------- shared fields


class _Sound(_P):
    sound: Text | None = Field(None, description="Library sound id or name, 'default' or 'none'")
    volume: Annotated[int, Field(ge=0, le=100)] | None = None
    loop: bool | None = None
    max_seconds: Annotated[int, Field(ge=1, le=3600)] | None = Field(None, description="Longest ring")
    fade_in_s: Annotated[int, Field(ge=0, le=600)] | None = Field(None, description="Fade-in")


SOUND = ("sound", "volume", "loop", "max_seconds", "fade_in_s")


class _Pomodoro(_P):
    focus_min: Minutes | None = None
    short_min: Minutes | None = Field(None, description="Short break")
    long_min: Minutes | None = Field(None, description="Long break")
    long_every: Minutes | None = Field(None, description="Focus periods before a long break")
    cycles: Minutes | None = Field(None, description="Focus periods in all")
    goal: Annotated[str, Field(max_length=120)] | None = Field(None, description="What the focus is for")
    start_sound: Text | None = Field(None, description="Sound that starts a focus period")
    end_sound: Text | None = Field(None, description="Sound that ends one")


POMODORO = ("focus_min", "short_min", "long_min", "long_every", "cycles", "goal", "start_sound", "end_sound")


class _Nap(_P):
    rest_min: Annotated[int, Field(ge=1, le=600)] | None = Field(None, description="Sleep length")
    margin_min: Annotated[int, Field(ge=0, le=120)] | None = Field(None, description="Time to fall asleep")
    ramp_s: Annotated[int, Field(ge=0, le=600)] | None = Field(None, description="Wake-up sound fade-in")
    snooze_min: Annotated[int, Field(ge=0, le=60)] | None = None


NAP = ("rest_min", "margin_min", "ramp_s", "snooze_min", "sound", "volume", "loop", "max_seconds")


class Phase(_Sound):
    label: Text | None = None
    seconds: Annotated[int, Field(ge=1, le=86400)]
    focus: bool | None = Field(None, description="Counts as focus time in the statistics")
    silent_end: bool | None = Field(None, description="No sound at the end of this phase")


Phases = Annotated[list[Phase], Field(min_length=1, max_length=100)]


class _AlarmFields(_Sound):
    name: Text | None = None
    time: Annotated[str, Field(pattern=r"^\d{1,2}:\d{2}$", description="HH:MM")] | None = None
    date: Day | None = Field(None, description="One-off date")
    dates: Annotated[list[Day], Field(min_length=1, max_length=366)] | None = Field(None, description="Several dates")
    days: Annotated[list[int | str], Field(min_length=1, max_length=7)] | None = Field(
        None, description="Weekdays: 0 (Monday) to 6, or names (lundi, mon…)"
    )
    repeat: Literal["once", "dates", "daily", "days", "workdays", "weekend"] | None = Field(
        None, description="Inferred from date, dates or days when omitted"
    )
    description: Annotated[str, Field(max_length=1000)] | None = None
    ring_seconds: Annotated[int, Field(ge=5, le=3600)] | None = None
    snooze_minutes: Annotated[int, Field(ge=1, le=180)] | None = None
    enabled: bool | None = None


ALARM = ("name", "time", "date", "dates", "days", "repeat", "description", "ring_seconds", "snooze_minutes", "enabled")


class AlarmSpec(_AlarmFields):
    time: Annotated[str, Field(pattern=r"^\d{1,2}:\d{2}$", description="HH:MM")]


# ---------------------------------------------------------------------------------------------- grouped tools

_ID = ("id",)


class TimerParams(_Grouped, _Sound):
    RULES = {
        "create": _Rule("timer.create", ("seconds",), ("name", "start", "show_popup", *SOUND)),
        "start": _Rule("timer.start", ("id",), ("show_popup",)),
        "resume": _Rule("timer.resume", ("id",), ("show_popup",)),
        "restart": _Rule("timer.restart", ("id",), ("show_popup",)),
        "pause": _Rule("timer.pause", ("id",)),
        "stop": _Rule("timer.stop", ("id",)),
        "reset": _Rule("timer.reset", ("id",)),
        "add_time": _Rule("timer.add_time", ("id", "seconds")),
        "update": _Rule("timer.update", ("id",), ("name", "seconds", *SOUND)),
        "delete": _Rule("timer.delete", ("id",), ("confirm",)),
        "popup": _Rule("timer.popup", ("id",), ("show",)),
    }
    action: Literal["create", "start", "resume", "restart", "pause", "stop", "reset", "add_time", "update", "delete", "popup"]  # fmt: skip
    id: Ref | None = None
    name: Text | None = None
    seconds: Annotated[int, Field(ge=-86400, le=86400)] | None = Field(
        None, description="Duration; for add_time the change (negative removes time)"
    )
    start: bool | None = Field(None, description="create: start it now (default true)")
    show_popup: bool | None = Field(None, description="Open the mini window (default true on start)")
    show: bool | None = Field(None, description="popup: show (default) or hide the mini window")
    confirm: bool | None = None


class AlarmParams(_Grouped, _AlarmFields):
    RULES = {
        "create": _Rule("alarm.create", ("time",), tuple(n for n in (*ALARM, *SOUND) if n != "time")),
        "create_many": _Rule("alarm.create_many", ("alarms",)),
        "update": _Rule("alarm.update", ("id",), (*ALARM, *SOUND), same_as="create"),
        "duplicate": _Rule("alarm.duplicate", ("id",), ("name",)),
        "enable": _Rule("alarm.enable", ("id",)),
        "disable": _Rule("alarm.disable", ("id",)),
        "delete": _Rule("alarm.delete", (), ("confirm",), one_of=("id", "ids")),
    }
    action: Literal["create", "create_many", "update", "duplicate", "enable", "disable", "delete"]
    id: Ref | None = None
    ids: Annotated[list[Ref], Field(min_length=1, max_length=50)] | None = None
    alarms: Annotated[list[AlarmSpec], Field(min_length=1, max_length=50)] | None = Field(
        None, description="create_many: all or none are created"
    )
    confirm: bool | None = None


class StopwatchParams(_Grouped):
    RULES = {
        "start": _Rule("stopwatch.start", (), ("show_popup",)),
        "resume": _Rule("stopwatch.resume", (), ("show_popup",)),
        "pause": _Rule("stopwatch.pause"),
        "stop": _Rule("stopwatch.stop"),
        "reset": _Rule("stopwatch.reset"),
        "lap": _Rule("stopwatch.lap"),
        "delete_lap": _Rule("stopwatch.delete_lap", ("index",)),
        "popup": _Rule("stopwatch.popup", (), ("show",)),
    }
    action: Literal["start", "resume", "pause", "stop", "reset", "lap", "delete_lap", "popup"]
    index: Annotated[int, Field(ge=1, le=1_000_000)] | None = Field(None, description="Lap number")
    show_popup: bool | None = None
    show: bool | None = None


class SessionParams(_Grouped, _Pomodoro, _Nap, _Sound):
    RULES = {
        "start_pomodoro": _Rule(
            "session.start_pomodoro", (), ("program", "name", "auto_advance", "show_popup", *POMODORO)
        ),
        "start_nap": _Rule("session.start_nap", (), ("program", "name", "show_popup", *NAP)),
        "start_program": _Rule(
            "session.start_program", (), ("repeat", "auto_advance", "goal", "show_popup"), one_of=("program", "phases")
        ),
        "pause": _Rule("session.pause", (), _ID),
        "resume": _Rule("session.resume", (), ("id", "show_popup")),
        "next": _Rule("session.next", (), _ID),
        "stop": _Rule("session.stop", (), _ID),
        "popup": _Rule("session.popup", (), ("id", "show")),
    }
    action: Literal["start_pomodoro", "start_nap", "start_program", "pause", "resume", "next", "stop", "popup"]
    id: Ref | None = Field(None, description="Session id or name; omit when only one is running")
    program: Ref | None = Field(None, description="Saved program or profile to use")
    name: Text | None = None
    phases: Phases | None = Field(None, description="start_program: a temporary program (never saved)")
    repeat: Annotated[int, Field(ge=1, le=99)] | None = None
    auto_advance: bool | None = Field(None, description="Chain the phases without waiting")
    show_popup: bool | None = None
    show: bool | None = None


_PROGRAM = (
    "name", "type", "phases", "repeat", "auto_advance", "category", "description", "color", "icon", "favorite",
    *POMODORO, *NAP,
)  # fmt: skip


class ProgramParams(_Grouped, _Pomodoro, _Nap, _Sound):
    RULES = {
        "create": _Rule("program.create", ("name",), tuple(n for n in _PROGRAM if n != "name")),
        "update": _Rule("program.update", ("id",), _PROGRAM, same_as="create"),
        "duplicate": _Rule("program.duplicate", ("id",), ("name",)),
        "favorite": _Rule("program.favorite", ("id",), ("favorite",)),
        "delete": _Rule("program.delete", ("id",), ("confirm",)),
    }
    action: Literal["create", "update", "duplicate", "favorite", "delete"]
    id: Ref | None = None
    name: Text | None = None
    type: Literal["sequence", "timer", "pomodoro", "nap"] | None = Field(None, description="Default: sequence")
    phases: Phases | None = None
    repeat: Annotated[int, Field(ge=1, le=99)] | None = None
    auto_advance: bool | None = None
    category: Annotated[str, Field(max_length=60)] | None = None
    description: Annotated[str, Field(max_length=1000)] | None = None
    color: Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")] | None = None
    icon: Annotated[str, Field(max_length=8)] | None = None
    favorite: bool | None = None
    confirm: bool | None = None


class SoundParams(_Grouped):
    RULES = {
        "import": _Rule("sound.import", ("path",), ("name", "category")),
        "update": _Rule("sound.update", ("id",), ("name", "category", "volume", "clip_start_ms", "clip_end_ms")),
        "set_default": _Rule("sound.set_default", ("id",)),
        "preview": _Rule("sound.preview", ("id",), ("volume",)),
        "stop_preview": _Rule("sound.stop_preview"),
        "delete": _Rule("sound.delete", ("id",), ("confirm",)),
    }
    action: Literal["import", "update", "set_default", "preview", "stop_preview", "delete"]
    id: Ref | None = None
    path: str | None = Field(None, description="Absolute audio file (wav, mp3, wma…) in an allowed folder")
    name: Text | None = None
    category: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    volume: Annotated[int, Field(ge=0, le=200)] | None = Field(None, description="Gain of the sound (preview: 0-100)")
    clip_start_ms: Annotated[int, Field(ge=0)] | None = None
    clip_end_ms: Annotated[int, Field(ge=0)] | None = Field(None, description="0 plays to the end")
    confirm: bool | None = None


class RingParams(_Grouped):
    RULES = {
        "stop": _Rule("ring.stop", (), ("id", "all")),
        "snooze": _Rule("ring.snooze", (), ("id", "minutes", "seconds")),
    }
    action: Literal["stop", "snooze"]
    id: Ref | None = Field(None, description="Ring id or title; omit when only one rings")
    all: bool | None = Field(None, description="stop: every ring")
    minutes: Annotated[int, Field(ge=1, le=600)] | None = Field(None, description="Default: the ring's own snooze")
    seconds: Annotated[int, Field(ge=1, le=86400)] | None = Field(None, description="Timers only, instead of minutes")


_KINDS = {  # kind -> (list op, detail op, filters)
    "timers": ("timer.list", "timer.get", ("state",)),
    "alarms": ("alarm.list", "alarm.get", ("enabled", "query")),
    "occurrences": ("alarm.upcoming", None, ("days",)),
    "rings": ("ring.list", None, ()),
    "sessions": ("session.list", "session.get", ()),
    "programs": ("program.list", "program.get", ("query", "type", "category", "favorite")),
    "sounds": ("sound.list", "sound.get", ("query", "category", "builtin")),
    "history": ("history.list", None, ("type", "status", "since", "until", "text", "goal")),
    "stopwatch": ("stopwatch.get", None, ()),
}


class ListParams(_P):
    kind: Literal["timers", "alarms", "occurrences", "rings", "sessions", "programs", "sounds", "history", "stopwatch"]
    id: Ref | None = Field(None, description="One item in detail (not for occurrences, rings, history, stopwatch)")
    limit: Annotated[int, Field(ge=1, le=200)] | None = None
    offset: Annotated[int, Field(ge=0)] | None = None
    state: Literal["all", "active", "idle", "running", "paused", "finished"] | None = None
    enabled: bool | None = None
    query: Annotated[str, Field(max_length=120)] | None = Field(None, description="Words of the name or description")
    type: Literal["sequence", "timer", "pomodoro", "program", "nap", "alarm", "stopwatch"] | None = None
    category: Annotated[str, Field(max_length=60)] | None = None
    favorite: bool | None = None
    builtin: bool | None = None
    days: Annotated[int, Field(ge=1, le=366)] | None = Field(None, description="occurrences: how far ahead")
    status: Literal["completed", "cancelled", "interrupted"] | None = None
    since: When | None = None
    until: When | None = None
    text: Annotated[str, Field(max_length=120)] | None = Field(None, description="history: words of the name")
    goal: Annotated[str, Field(max_length=120)] | None = None

    @model_validator(mode="after")
    def _filters(self) -> ListParams:
        _, detail, filters = _KINDS[self.kind]
        given = {k for k in self.model_fields_set if k != "kind" and getattr(self, k) is not None}
        if self.id is not None:
            if detail is None:
                raise ValueError(f"{self.kind} has no detail view: drop id")
            allowed = {"id"}
        else:
            allowed = {*filters, *(() if self.kind == "stopwatch" else ("limit", "offset"))}
        stray = sorted(given - allowed)
        if stray:
            raise ValueError(f"{self.kind} does not take {', '.join(stray)}")
        return self


class StatsParams(_P):
    days: Annotated[int, Field(ge=1, le=3650)] | None = Field(None, description="Last N days, today included (7)")
    since: When | None = None
    until: When | None = None
    compare: bool | None = Field(None, description="Compare with the period before it, or with against_*")
    against_since: When | None = None
    against_until: When | None = None

    @model_validator(mode="after")
    def _against(self) -> StatsParams:
        if (self.against_since or self.against_until) and not self.compare:
            raise ValueError("against_since and against_until need compare=true")
        return self


class SettingsParams(_P):
    master_volume: Annotated[int, Field(ge=0, le=100)] | None = None
    default_sound: Text | None = Field(None, description="Library sound id or name")
    default_snooze_minutes: Annotated[int, Field(ge=1, le=180)] | None = None
    stopwatch_precision: Literal["centi", "milli"] | None = None
    quick_add_minutes: (
        Annotated[list[Annotated[int, Field(ge=1, le=600)]], Field(min_length=1, max_length=6)] | None
    ) = None
    auto_popups: bool | None = Field(None, description="Mini windows open by themselves")
    compact_on_top: bool | None = None
    show_end_time: bool | None = None
    system_notifications: bool | None = None
    own_notifications: bool | None = None

    @model_validator(mode="after")
    def _something(self) -> SettingsParams:
        if not any(getattr(self, k) is not None for k in self.model_fields_set):
            raise ValueError("give at least one setting")
        return self


class ExportParams(_P):
    source: Literal["history", "stopwatch"]
    format: Literal["csv", "json", "text"] = "csv"
    output_path: str | None = Field(
        None,
        description="Absolute .csv, .json or .txt file in an allowed folder (required for history; "
        "stopwatch laps come back as text without it)",
    )
    confirm: bool | None = Field(None, description="Replace an existing file, once the user agreed")
    type: Literal["sequence", "timer", "pomodoro", "program", "nap", "alarm", "stopwatch"] | None = None
    status: Literal["completed", "cancelled", "interrupted"] | None = None
    since: When | None = None
    until: When | None = None
    text: Annotated[str, Field(max_length=120)] | None = None
    goal: Annotated[str, Field(max_length=120)] | None = None

    @model_validator(mode="after")
    def _source(self) -> ExportParams:
        filters = [k for k in ("type", "status", "since", "until", "text", "goal") if getattr(self, k) is not None]
        if self.source == "stopwatch" and filters:
            raise ValueError(f"stopwatch does not take {', '.join(filters)}")
        if self.source == "history" and (self.format == "text" or self.output_path is None):
            raise ValueError("history needs output_path and the csv or json format")
        return self


class NoParams(_P):
    pass


_EXTENSIONS = {"csv": ".csv", "json": ".json", "text": ".txt"}

_CONFIRMATION = (
    "No confirmation is needed to start, pause, resume, stop or change, nor to create or change an item when the "
    "request is explicit. A deletion first returns needs_confirmation (nothing is changed): ask the user once, unless "
    'their request already approved it ("je valide", "directement"), then repeat with confirm=true; never twice. '
    "Ambiguous name or unknown sound: ask which."
)
_WINDOWS = "What starts opens JellyTimer's own mini window (show_popup=false keeps it closed)."


def _grouped(intro: str, params: type[_Grouped]) -> str:
    return f"{intro} Actions (* required): {_doc(params.RULES)}."


GROUPED: dict[str, type[_Grouped]] = {
    "timer": TimerParams,
    "alarm": AlarmParams,
    "stopwatch": StopwatchParams,
    "session": SessionParams,
    "program": ProgramParams,
    "sound": SoundParams,
    "ring": RingParams,
}


class JellytimerConnector(Connector):
    id = "jellytimer"
    name = "JellyTimer"
    compatible = ">=1.0,<2"
    cli = "minuteurs, alarmes, chronomètre, Pomodoro, siestes, programmes, sons et historique"

    def __init__(self, config: JellytimerConfig):
        super().__init__(config)
        self.config: JellytimerConfig = config

    # ------------------------------------------------------------------ detection

    def executable(self) -> Path | None:
        app = discovery.launcher_install("jellytimer", INNO_APP_ID)
        folders = [app.path if app.path.is_dir() else app.path.parent] if app else []
        found = discovery.find_executable(EXE, *folders)
        return found.path if found else None

    def command(self) -> list[str] | None:
        if self.config.command:
            return list(self.config.command)
        exe = self.executable()
        return [str(exe)] if exe else None

    async def probe(self, deep: bool = False) -> Status:
        """Never starts JellyTimer: its version comes from a marker file, or from ``app.status`` (not-running is fine)."""
        command = self.command()
        if command is None:
            return Status(
                "not_installed", detail="JellyTimer not found. Set jellytimer.command to use another location."
            )
        if self.config.command:
            try:
                info = await self._request("app.status", {}, False)
            except ToolsError as error:
                return Status("incompatible", detail=error.message)
        else:
            # An older JellyTimer has no marker: it must not be started with arguments it does not know.
            try:
                info = json.loads((Path(command[0]).parent / MARKER).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return Status(
                    "incompatible",
                    detail="This JellyTimer has no assistant interface: update it in ReefKit Launcher.",
                )
        version = str(info.get("version"))
        if info.get("api") != API or not discovery.is_compatible(version, self.compatible):
            return Status("incompatible", version, f"Version {version} is outside {self.compatible}.")
        if deep and not self.config.command:
            try:
                info = await self._request("app.status", {}, False)
            except ToolsError as error:
                return Status("connection_error", version, error.message)
        return Status("available", version, extra={"running": info.get("running")} if "running" in info else {})

    # ------------------------------------------------------------------ calls

    def _failure(self, code: str, message: str, data: Any) -> ToolsError:
        text = f"JellyTimer: {message}"
        if data:  # candidates of an ambiguous name, sounds that exist: what the assistant needs to ask the user
            text += f" {json.dumps(data, ensure_ascii=False, separators=(',', ':'))[:700]}"
        return ToolsError(_ERRORS.get(code, "tool_error"), text, hint=_HINTS.get(code))

    async def _request(self, op: str, args: dict[str, Any], start_app: bool) -> Any:
        command = self.command()
        if command is None:
            raise ToolsError("unavailable", "JellyTimer not found.")
        with tempfile.TemporaryDirectory(prefix="reefkit-jellytimer-") as folder:
            request, response = Path(folder) / "request.json", Path(folder) / "response.json"
            message = {
                "api": API,
                "op": op,
                "args": args,
                "start_app": start_app,
                "timeout_s": max(5.0, self.config.timeout_s / 2),  # the rest of the budget is for a cold start
            }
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
                raise ToolsError("connection_error", f"JellyTimer cannot be started ({error.strerror}).") from error
            try:
                await asyncio.wait_for(process.wait(), self.config.timeout_s)
            except TimeoutError:
                raise ToolsError("timeout", f"JellyTimer did not answer within {self.config.timeout_s:g} s.") from None
            finally:
                if process.returncode is None:
                    process.kill()  # only the short-lived request: a JellyTimer it started keeps running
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
                    "connection_error", f"JellyTimer gave no answer (exit code {process.returncode})."
                ) from None
        raise failure

    def _start_app(self) -> bool:
        """An assistant may start a closed JellyTimer only when allowed, and never from a read-only setup."""
        return self.config.start_app and not self.config.read_only

    # ------------------------------------------------------------------ tools

    def _inside(self, value: str, context: CallContext, what: str) -> Path:
        return resolve_inside(value, [*self.shared_dirs, *context.extra_dirs], what=what)

    def tools(self) -> list[ToolSpec]:
        def spec(name: str, description: str, params: type[BaseModel], permission: Permission, plan: Any) -> ToolSpec:
            return ToolSpec(
                name, description, params, permission, lambda p, c, plan=plan: self._call(plan, p, c, permission)
            )

        specs = [
            spec(
                "jellytimer_status",
                "Is JellyTimer running, its clock and audio, running timers, stopwatch, sessions, rings, next alarms "
                "and settings. Never starts JellyTimer: a closed one answers running=false.",
                NoParams,
                "read",
                lambda p: ("app.status", {}),
            ),
            spec(
                "jellytimer_list",
                "List or inspect (id) timers, alarms, upcoming alarm occurrences, rings (what rings now), running "
                "sessions (Pomodoro, nap, program), saved programs, library sounds (with where each is used), the "
                "history, or the stopwatch (laps, best and worst). Paged (limit, offset, has_more). Starts JellyTimer "
                "in the background when it is closed. Filters: timers state; alarms enabled, query; occurrences days; "
                "programs query, type, category, favorite; sounds query, category, builtin; history type, status, "
                "since, until, text, goal.",
                ListParams,
                "read",
                self._plan_list,
            ),
            spec(
                "jellytimer_stats",
                "Focus time per day, per program, completed sessions and averages over a period; compare=true sets "
                "it against the period before or against_since/against_until.",
                StatsParams,
                "read",
                lambda p: ("history.compare" if p.compare else "history.stats", _args(p, drop=("compare",))),
            ),
        ]
        for name, params in GROUPED.items():
            specs.append(
                spec(
                    f"jellytimer_{name}",
                    _grouped(_DESCRIPTIONS[name], params),
                    params,
                    "write",
                    lambda p: (p.RULES[p.action].op, _args(p, drop=("action",))),
                )
            )
        specs += [
            spec(
                "jellytimer_settings",
                "Change volume, default sound, default snooze, stopwatch precision, quick-add buttons, mini windows "
                "and notifications. Assistant access, autostart and shortcuts cannot be changed from here. Read "
                "the current values with jellytimer_status.",
                SettingsParams,
                "write",
                lambda p: ("settings.update", _args(p)),
            ),
            spec(
                "jellytimer_export",
                "Write the history (with the same filters as jellytimer_list) or the stopwatch laps to a .csv, .json "
                "or .txt file in an allowed folder. An existing file is replaced only with confirm=true.",
                ExportParams,
                "write",
                self._plan_export,
            ),
        ]
        return specs

    def _plan_list(self, params: ListParams) -> tuple[str, dict[str, Any]]:
        list_op, detail_op, _ = _KINDS[params.kind]
        args = _args(params, drop=("kind",))
        return (detail_op, args) if params.id and detail_op else (list_op, args)

    def _plan_export(self, params: ExportParams) -> tuple[str, dict[str, Any]]:
        return f"{params.source}.export", _args(params, drop=("source", "output_path", "confirm"))

    async def _call(self, plan: Any, params: BaseModel, context: CallContext, permission: Permission) -> Any:
        op, args = plan(params)
        if isinstance(params, ExportParams):
            return await self._export(op, args, params, context)
        if isinstance(params, SoundParams) and params.action == "import":
            args["path"] = str(self._inside(params.path or "", context, "path"))
        if permission == "write" and context.dry_run:
            return {"dry_run": True, "would_call": op, "arguments": args}
        result = await self._request(op, args, self._start_app() and op != "app.status")
        if op == "app.status" and isinstance(result, dict) and result.get("running") is False:
            result["can_start_app"] = self._start_app()
        return result

    async def _export(self, op: str, args: dict[str, Any], params: ExportParams, context: CallContext) -> Any:
        target: Path | None = None
        if params.output_path:
            target = self._inside(params.output_path, context, "output_path")
            if target.suffix.lower() != _EXTENSIONS[params.format]:
                raise ToolsError(
                    "invalid_input", f"The {params.format} format is written to a {_EXTENSIONS[params.format]} file."
                )
            if not target.parent.is_dir():
                raise ToolsError("invalid_input", f"The folder does not exist: {target.parent}")
            if target.exists() and not params.confirm:
                return {
                    "done": False,
                    "needs_confirmation": True,
                    "action": "replace_file",
                    "preview": {"path": str(target)},
                    "message": "This file exists and would be replaced. Ask the user once, unless they already agreed, "
                    "then repeat the call with confirm=true.",
                }
        if context.dry_run:
            return {
                "dry_run": True,
                "would_call": op,
                "arguments": args,
                "would_write": str(target) if target else None,
            }
        result = await self._request(op, args, self._start_app())
        content = result.pop("content", "")
        if target is None:
            return {**result, "content": content}
        # Spreadsheets want the byte-order mark that JellyTimer's own CSV export writes.
        target.write_text(content, encoding="utf-8-sig" if params.format == "csv" else "utf-8", newline="")
        return {**result, "saved": True, "path": str(target)}


def _args(params: BaseModel, drop: tuple[str, ...] = ()) -> dict[str, Any]:
    return {k: v for k, v in params.model_dump(exclude_none=True).items() if k not in drop}


_DESCRIPTIONS = {
    "timer": f"Countdown timers: create and start, pause, resume, restart, add or remove time, rename, change length "
    f"or sound, delete, show or hide the mini window. {_WINDOWS} {_CONFIRMATION}",
    "alarm": f"Alarms (one-off, several dates, weekdays, daily): create, batch-create, change, duplicate, switch on "
    f"or off, delete. time is HH:MM; repeat is inferred from date, dates or days. {_CONFIRMATION}",
    "stopwatch": f"The stopwatch: start, pause, resume, stop, reset, record or delete a lap, show or hide the mini "
    f"window. {_WINDOWS}",
    "session": f"Pomodoro, naps and programs that run: start one (saved profile or the parameters given, or a "
    f"temporary program from phases), pause, resume, next phase, stop, show or hide the mini window. {_WINDOWS} "
    f"Several sessions running: give an id.",
    "program": f"The saved program library (sequences of phases, Pomodoro and nap profiles): create, change, "
    f"duplicate, favorite, delete. To run one use jellytimer_session. {_CONFIRMATION}",
    "sound": f"The sound library: import a local audio file (allowed folders only, nothing is downloaded), rename, "
    f"categorize, clip, set the gain, make it the default, preview, delete. Every other tool picks a sound by id or "
    f"name. {_CONFIRMATION}",
    "ring": "What rings now: stop one or all rings, or snooze one (alarm: 1-180 minutes). No confirmation needed.",
}
