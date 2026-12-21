# Vendored snapshot of OctoTap 1.0.0 (MIT) src/octotap/models.py -- do not edit; run scripts/sync-octotap.ps1.
"""Domain models: macros, actions, cadence, stop conditions, targets and triggers.

Everything here is plain data with explicit validation and a strict JSON codec. A macro file can only describe
data (never code): unknown fields and unknown action kinds are rejected.
"""

from __future__ import annotations

import dataclasses
import types
import typing
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from . import octotap_keys as keys

UNIT_MS = {"ms": 1.0, "s": 1000.0, "min": 60_000.0, "h": 3_600_000.0}
BUTTONS = ("left", "right", "middle", "x1", "x2")
ACTION_KINDS = (
    "mouse_click", "mouse_down", "mouse_up", "scroll", "mouse_move", "mouse_drag",
    "key_press", "key_down", "key_up", "key_combo", "key_sequence", "type_text", "wait",
)  # fmt: skip
TARGET_MODES = ("window", "app", "active")
TRIGGER_KINDS = ("manual", "hotkey", "toggle", "hold", "delayed")
POSITION_MODES = ("current", "points", "area")
INTERVAL_MODES = ("fixed", "rate", "random")
MACRO_KINDS = ("macro", "autotap")
END_TIME_FORMAT = "%Y-%m-%dT%H:%M"


class ValidationError(ValueError):
    """Invalid data. ``problems`` lists every issue found, in English."""

    def __init__(self, problems: list[str] | str):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True)
class Limits:
    """Execution limits. Defaults are deliberately conservative; the user can change them in the settings."""

    min_interval_ms: float = 1.0  # floor of any wait inserted between actions (prevents a busy loop)
    max_rate_per_second: float = 1000.0
    max_actions_per_macro: int = 5000
    max_text_length: int = 5000
    max_count: int = 10_000_000  # clicks, actions, cycles and key repeats
    max_run_hours: float = 12.0  # hard cap of a run, also when no stop condition is set
    max_countdown_s: float = 3600.0
    max_delay_ms: float = 24 * 3_600_000.0
    max_macros_per_import: int = 500


DEFAULT_LIMITS = Limits()


def to_ms(value: float, unit: str) -> float:
    return float(value) * UNIT_MS[unit]


def from_ms(ms: float) -> tuple[float, str]:
    """Pick the largest unit that shows ``ms`` as a whole-looking number (for display)."""
    for unit in ("h", "min", "s"):
        value = ms / UNIT_MS[unit]
        if ms >= UNIT_MS[unit] and abs(value - round(value, 3)) < 1e-9:
            return round(value, 3), unit
    return ms, "ms"


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class Position:
    """Where a mouse action happens.

    current: under the pointer (nothing moves). points: one or several points used one after the other, in a
    cycle. area: a random point of the rectangle (x, y, width, height). ``relative``: coordinates are physical
    pixels from the top-left of the target window's client area instead of the virtual screen.
    """

    mode: str = "current"
    points: list[tuple[int, int]] = field(default_factory=list)
    area: tuple[int, int, int, int] | None = None
    relative: bool = False


@dataclass
class Interval:
    """Time between two actions: fixed, as a rate (actions per second) or random between two bounds."""

    mode: str = "fixed"
    ms: float = 100.0
    per_second: float = 10.0
    min_ms: float = 50.0
    max_ms: float = 150.0

    def pick_ms(self, rng: Any) -> float:
        if self.mode == "rate":
            return 1000.0 / self.per_second
        if self.mode == "random":
            return float(rng.uniform(self.min_ms, self.max_ms))
        return self.ms

    @property
    def mean_ms(self) -> float:
        if self.mode == "rate":
            return 1000.0 / self.per_second
        if self.mode == "random":
            return (self.min_ms + self.max_ms) / 2
        return self.ms


@dataclass
class Action:
    """One step of a macro. Which fields matter depends on ``kind`` (see ``validate_action``).

    Vocabulary: a *click* is one press and release of a button; a *double-click* is an action made of two
    clicks; an *action* is one step of the macro completed successfully; a *cycle* is one pass over all actions.
    """

    kind: str
    button: str = "left"
    clicks: int = 1  # mouse_click: 1 or 2 (double-click)
    position: Position = field(default_factory=Position)
    to_position: Position | None = None  # mouse_drag: where the button is released
    dx: int = 0  # scroll: horizontal notches (+ right); mouse_move relative: pixels
    dy: int = 0  # scroll: vertical notches (+ up, as the wheel reports it); mouse_move relative: pixels
    relative: bool = False  # mouse_move: move from the current pointer by (dx, dy)
    key: str = ""
    keys: list[str] = field(default_factory=list)  # key_combo: pressed together; key_sequence: one after another
    text: str = ""
    count: int = 1  # key_press: how many times
    hold_ms: float = 0.0  # time between press and release (mouse_click, key_press)
    gap_ms: float = 0.0  # time between repeats, sequence keys and typed characters
    duration_ms: float = 0.0  # wait: its length; mouse_drag: time spent moving
    delay_before_ms: float = 0.0
    delay_after_ms: float = 0.0

    @property
    def summary(self) -> str:
        """Short technical label; the interface builds its own localized description."""
        return {
            "mouse_click": f"{self.button} x{self.clicks}",
            "key_press": self.key,
            "key_combo": "+".join(self.keys),
            "key_sequence": " ".join(self.keys),
            "type_text": f"{len(self.text)} chars",
        }.get(self.kind, self.key or self.kind)


@dataclass
class StopConditions:
    """The first condition reached ends the run. All None and ``until_release`` False means "until stopped"."""

    max_clicks: int | None = None
    max_actions: int | None = None
    max_cycles: int | None = None
    max_duration_ms: float | None = None  # active time: pauses are not counted
    end_time: str | None = None  # local wall clock, "YYYY-MM-DDTHH:MM"
    until_release: bool = False  # stop when the trigger key is released (hold trigger)

    @property
    def is_continuous(self) -> bool:
        return not any((self.max_clicks, self.max_actions, self.max_cycles, self.max_duration_ms, self.end_time))


@dataclass
class Target:
    """Which window the automation may act in. ``active`` is resolved when the run starts."""

    mode: str = "active"
    title: str = ""  # window mode: the window title contains this text (case-insensitive)
    process: str = ""  # executable name, e.g. "notepad.exe"


@dataclass
class Trigger:
    kind: str = "manual"
    hotkey: str = ""
    delay_ms: float = 0.0  # delayed: wait this long after the hotkey (shown as a countdown)


@dataclass
class Macro:
    id: str = field(default_factory=new_id)
    name: str = ""
    description: str = ""
    kind: str = "macro"  # "autotap": a profile of the AutoTap page, always one action
    actions: list[Action] = field(default_factory=list)
    interval: Interval = field(default_factory=lambda: Interval(mode="fixed", ms=0.0))
    cycle_delay_ms: float = 0.0  # added after the last action of a cycle
    countdown_ms: float = 0.0
    stop: StopConditions = field(default_factory=lambda: StopConditions(max_cycles=1))
    target: Target = field(default_factory=Target)
    trigger: Trigger = field(default_factory=Trigger)
    created: str = field(default_factory=now_iso)
    updated: str = field(default_factory=now_iso)


# ---------------------------------------------------------------------------------------------- validation


def _num(problems: list[str], where: str, value: float, low: float, high: float) -> None:
    if not (low <= value <= high):
        problems.append(f"{where} must be between {low:g} and {high:g} (got {value:g})")


def validate_position(pos: Position, where: str, problems: list[str], *, allow_current: bool = True) -> None:
    if pos.mode not in POSITION_MODES:
        problems.append(f"{where}: unknown position mode {pos.mode!r}")
        return
    if pos.mode == "current" and not allow_current:
        problems.append(f"{where}: a position is required")
    if pos.mode == "points":
        if not pos.points:
            problems.append(f"{where}: at least one point is required")
        if len(pos.points) > 1000:
            problems.append(f"{where}: at most 1000 points")
        for x, y in pos.points:
            if abs(x) > 100_000 or abs(y) > 100_000:
                problems.append(f"{where}: coordinates out of range")
                break
    if pos.mode == "area":
        if pos.area is None or pos.area[2] < 1 or pos.area[3] < 1:
            problems.append(f"{where}: the area needs a positive width and height")


def validate_interval(iv: Interval, where: str, problems: list[str], limits: Limits) -> None:
    if iv.mode not in INTERVAL_MODES:
        problems.append(f"{where}: unknown interval mode {iv.mode!r}")
    elif iv.mode == "fixed":
        _num(problems, f"{where} interval", iv.ms, 0, limits.max_delay_ms)
    elif iv.mode == "rate":
        _num(problems, f"{where} rate", iv.per_second, 1e-6, limits.max_rate_per_second)
    else:
        _num(problems, f"{where} minimum interval", iv.min_ms, 0, limits.max_delay_ms)
        _num(problems, f"{where} maximum interval", iv.max_ms, 0, limits.max_delay_ms)
        if iv.min_ms > iv.max_ms:
            problems.append(f"{where}: the minimum interval exceeds the maximum")


def validate_action(a: Action, where: str, limits: Limits = DEFAULT_LIMITS) -> list[str]:
    problems: list[str] = []
    if a.kind not in ACTION_KINDS:
        return [f"{where}: unknown action kind {a.kind!r}"]
    if a.button not in BUTTONS:
        problems.append(f"{where}: unknown mouse button {a.button!r}")
    for name in ("delay_before_ms", "delay_after_ms", "hold_ms", "gap_ms", "duration_ms"):
        _num(problems, f"{where} {name}", getattr(a, name), 0, limits.max_delay_ms)
    kind = a.kind
    if kind == "mouse_click":
        if a.clicks not in (1, 2):
            problems.append(f"{where}: clicks must be 1 or 2")
        validate_position(a.position, where, problems)
    elif kind in ("mouse_down", "mouse_up"):
        validate_position(a.position, where, problems)
    elif kind == "scroll":
        if a.dx == 0 and a.dy == 0:
            problems.append(f"{where}: scroll needs a non-zero amount")
        _num(problems, f"{where} scroll", max(abs(a.dx), abs(a.dy)), 0, 1000)
        validate_position(a.position, where, problems)
    elif kind == "mouse_move":
        if a.relative:
            _num(problems, f"{where} offset", max(abs(a.dx), abs(a.dy)), 0, 100_000)
        else:
            validate_position(a.position, where, problems, allow_current=False)
    elif kind == "mouse_drag":
        validate_position(a.position, f"{where} start", problems)
        if a.to_position is None:
            problems.append(f"{where}: a drop position is required")
        else:
            validate_position(a.to_position, f"{where} drop", problems, allow_current=False)
    elif kind in ("key_press", "key_down", "key_up"):
        if not keys.is_valid_key(a.key):
            problems.append(f"{where}: unknown key {a.key!r}")
        if kind == "key_press":
            _num(problems, f"{where} count", a.count, 1, limits.max_count)
    elif kind in ("key_combo", "key_sequence"):
        if not a.keys:
            problems.append(f"{where}: at least one key is required")
        if len(a.keys) > (8 if kind == "key_combo" else limits.max_actions_per_macro):
            problems.append(f"{where}: too many keys")
        problems += [f"{where}: unknown key {k!r}" for k in a.keys if not keys.is_valid_key(k)]
    elif kind == "type_text":
        if not a.text:
            problems.append(f"{where}: the text is empty")
        if len(a.text) > limits.max_text_length:
            problems.append(f"{where}: the text exceeds {limits.max_text_length} characters")
        if any(ord(c) < 32 and c not in "\n\t" for c in a.text):
            problems.append(f"{where}: the text contains control characters")
    elif kind == "wait" and a.duration_ms <= 0:
        problems.append(f"{where}: a wait needs a positive duration")
    return problems


def validate_macro(m: Macro, limits: Limits = DEFAULT_LIMITS) -> list[str]:
    problems: list[str] = []
    if not m.id or len(m.id) > 64:
        problems.append("the macro id is missing or too long")
    if not m.name.strip() or len(m.name) > 100:
        problems.append("the name must be 1 to 100 characters")
    if len(m.description) > 2000:
        problems.append("the description exceeds 2000 characters")
    if m.kind not in MACRO_KINDS:
        problems.append(f"unknown macro kind {m.kind!r}")
    if not m.actions:
        problems.append("at least one action is required")
    if len(m.actions) > limits.max_actions_per_macro:
        problems.append(f"at most {limits.max_actions_per_macro} actions")
    if m.kind == "autotap" and len(m.actions) != 1:
        problems.append("an AutoTap profile has exactly one action")
    for index, action in enumerate(m.actions, 1):
        problems += validate_action(action, f"action {index}", limits)
    validate_interval(m.interval, "macro", problems, limits)
    _num(problems, "cycle delay", m.cycle_delay_ms, 0, limits.max_delay_ms)
    _num(problems, "countdown", m.countdown_ms, 0, limits.max_countdown_s * 1000)
    s = m.stop
    for name in ("max_clicks", "max_actions", "max_cycles"):
        value = getattr(s, name)
        if value is not None:
            _num(problems, name, value, 1, limits.max_count)
    if s.max_duration_ms is not None:
        _num(problems, "max_duration_ms", s.max_duration_ms, 1, limits.max_run_hours * 3_600_000)
    if s.end_time is not None:
        try:
            datetime.strptime(s.end_time, END_TIME_FORMAT)
        except ValueError:
            problems.append("end_time must look like 2026-12-31T18:30")
    if m.target.mode not in TARGET_MODES:
        problems.append(f"unknown target mode {m.target.mode!r}")
    if m.target.mode == "app" and not m.target.process.strip():
        problems.append("an application target needs a process name")
    if m.target.mode == "window" and not (m.target.title.strip() or m.target.process.strip()):
        problems.append("a window target needs a title or a process name")
    t = m.trigger
    if t.kind not in TRIGGER_KINDS:
        problems.append(f"unknown trigger kind {t.kind!r}")
    elif t.kind != "manual":
        try:
            keys.parse_combo(t.hotkey)
        except keys.ComboError as error:
            problems.append(f"trigger hotkey: {error}")
    _num(problems, "trigger delay", t.delay_ms, 0, limits.max_countdown_s * 1000)
    if s.until_release and t.kind != "hold":
        problems.append("'until release' needs a hold trigger")
    return problems


def check_macro(m: Macro, limits: Limits = DEFAULT_LIMITS) -> Macro:
    problems = validate_macro(m, limits)
    if problems:
        raise ValidationError(problems)
    return m


# ---------------------------------------------------------------------------------------------- JSON codec


def dump(obj: Any) -> Any:
    """Turn a model into JSON-compatible data (tuples become lists)."""
    return dataclasses.asdict(obj)


def _decode(tp: Any, value: Any, path: str) -> Any:
    origin = typing.get_origin(tp)
    if origin in (typing.Union, types.UnionType):
        options = [t for t in typing.get_args(tp) if t is not type(None)]
        return None if value is None else _decode(options[0], value, path)
    if dataclasses.is_dataclass(tp):
        return load(tp, value, path)  # type: ignore[arg-type]
    if origin is list:
        if not isinstance(value, list):
            raise ValidationError(f"{path}: expected a list")
        return [_decode(typing.get_args(tp)[0], item, f"{path}[{i}]") for i, item in enumerate(value)]
    if origin is tuple:
        args = typing.get_args(tp)
        if not isinstance(value, list | tuple) or len(value) != len(args):
            raise ValidationError(f"{path}: expected {len(args)} values")
        return tuple(_decode(a, v, f"{path}[{i}]") for i, (a, v) in enumerate(zip(args, value, strict=True)))
    if tp is bool:
        if not isinstance(value, bool):
            raise ValidationError(f"{path}: expected true or false")
        return value
    if tp is int:
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            and not (isinstance(value, float) and value.is_integer())
        ):
            raise ValidationError(f"{path}: expected an integer")
        return int(value)
    if tp is float:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValidationError(f"{path}: expected a number")
        return float(value)
    if tp is str:
        if not isinstance(value, str):
            raise ValidationError(f"{path}: expected text")
        return value
    raise ValidationError(f"{path}: unsupported type")  # pragma: no cover


def load(cls: type, data: Any, path: str = "$") -> Any:
    """Strictly build a model from JSON data: unknown or mistyped fields are errors, missing ones use defaults."""
    if not isinstance(data, dict):
        raise ValidationError(f"{path}: expected an object")
    hints = typing.get_type_hints(cls)
    names = {f.name for f in dataclasses.fields(cls)}
    unknown = sorted(set(data) - names)
    if unknown:
        raise ValidationError(f"{path}: unknown field(s) {', '.join(unknown)}")
    kwargs = {name: _decode(hints[name], value, f"{path}.{name}") for name, value in data.items()}
    return cls(**kwargs)


def macro_from_dict(data: Any, limits: Limits = DEFAULT_LIMITS) -> Macro:
    return check_macro(load(Macro, data), limits)
