"""Macro documents for OctoTap's importer: parse, validate, make safe, describe.

Validation is OctoTap's own (a vendored snapshot of its pure ``models`` and ``keys`` modules, see
``vendor/``), so a file accepted here is accepted by OctoTap's importer. The Bridge only ever *describes* actions: it
never runs them, never activates a hotkey and never injects input.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from reefkit_bridge.connectors.octotap.vendor import octotap_keys as keys
from reefkit_bridge.connectors.octotap.vendor import octotap_models as models
from reefkit_bridge.core.errors import BridgeError

EXPORT_FORMAT = "octotap.macros"
SCHEMA_VERSION = 1
MAX_BYTES = 5_000_000  # OctoTap's own import limit
SUFFIX = ".octotap.json"


def parse_document(data: Any) -> list[dict[str, Any]]:
    """A single macro object, or an export document ``{"format": "octotap.macros", "version": 1, "macros": [...]}``."""
    if not isinstance(data, dict):
        raise BridgeError("invalid_input", "Expected a macro object or an OctoTap macro export.")
    if "macros" in data:
        if data.get("format") != EXPORT_FORMAT:
            raise BridgeError("invalid_input", f'Not an OctoTap macro export (format must be "{EXPORT_FORMAT}").')
        version = data.get("version")
        if not isinstance(version, int) or version > SCHEMA_VERSION:
            raise BridgeError("invalid_input", f"Unsupported export version {version!r} (supported: {SCHEMA_VERSION}).")
        macros = data["macros"]
        if not isinstance(macros, list) or not 1 <= len(macros) <= models.DEFAULT_LIMITS.max_macros_per_import:
            raise BridgeError("invalid_input", "The export must hold between 1 and 500 macros.")
        return macros
    return [data]


def read_text(text: str) -> list[dict[str, Any]]:
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise BridgeError("invalid_input", "The file is too large to be a macro export.")
    try:
        return parse_document(json.loads(text))
    except ValueError as error:
        raise BridgeError("invalid_input", f"Not valid JSON: {error}") from error


def build(raw: Any, *, delay_between_ms: float | None = None) -> tuple[models.Macro, list[str], list[str]]:
    """Return ``(macro, problems, warnings)``. The macro is made safe: manual trigger, new identity left to OctoTap."""
    warnings: list[str] = []
    try:
        macro = models.load(models.Macro, raw)
    except models.ValidationError as error:
        return models.Macro(), error.problems, warnings
    if delay_between_ms is not None:
        macro.interval = models.Interval(mode="fixed", ms=float(delay_between_ms))
    if macro.trigger.kind != "manual" or macro.trigger.hotkey:
        warnings.append("The trigger was reset to manual: a hotkey is never activated from a generated file.")
        macro.trigger = models.Trigger()
    macro.stop = replace(macro.stop, until_release=False)
    problems = models.validate_macro(macro) + _unsafe_keys(macro)
    if not problems:
        warnings += _warnings(macro)
    return macro, problems, warnings


def _unsafe_keys(macro: models.Macro) -> list[str]:
    """Refuse the Windows key and the shortcuts Windows keeps for itself (OctoTap only checks them for hotkeys)."""
    problems = []
    for number, action in enumerate(macro.actions, 1):
        used = [action.key] if action.kind.startswith("key_") and action.key else []
        used += action.keys
        if any(keys.canonical(k) in ("win", "rwin") for k in used):
            problems.append(f"action {number}: the Windows key is not allowed in generated macros")
        if action.kind == "key_combo":
            try:
                combo = keys.parse_combo("+".join(action.keys)).text
            except keys.ComboError:
                continue
            if combo in keys.RESERVED:
                problems.append(f"action {number}: {combo} is a system shortcut and is not allowed")
    return problems


def _warnings(macro: models.Macro) -> list[str]:
    found = []
    if macro.target.mode == "active":
        found.append("Target is the active window: the macro acts in whichever window has focus when it starts.")
    if macro.stop.is_continuous and not macro.stop.until_release:
        found.append("No stop condition: it runs until stopped (12 h at most).")
    if any(a.kind == "type_text" for a in macro.actions):
        found.append("Types text into the target window.")
    return found


def describe(macro: models.Macro, *, max_steps: int = 40) -> dict[str, Any]:
    steps = [f"{i}. {_step(a)}" for i, a in enumerate(macro.actions[:max_steps], 1)]
    if len(macro.actions) > max_steps:
        steps.append(f"... {len(macro.actions) - max_steps} more")
    return {
        "name": macro.name,
        "actions": len(macro.actions),
        "steps": steps,
        "between_actions": _interval(macro.interval),
        "stop": _stop(macro.stop),
        "target": macro.target.mode
        + (f" {macro.target.title or macro.target.process}".rstrip() if macro.target.mode != "active" else ""),
        "approx_cycle_s": round(_cycle_ms(macro) / 1000, 2),
    }


def _ms(value: float) -> str:
    amount, unit = models.from_ms(value)
    return f"{amount:g} {unit}"


def _interval(iv: models.Interval) -> str:
    if iv.mode == "fixed":
        return _ms(iv.ms) if iv.ms else "none"
    if iv.mode == "rate":
        return f"{iv.per_second:g}/s"
    return f"{_ms(iv.min_ms)} to {_ms(iv.max_ms)} (random)"


def _stop(stop: models.StopConditions) -> str:
    parts = [
        f"{value} {label}"
        for value, label in (
            (stop.max_cycles, "cycle(s)"),
            (stop.max_actions, "action(s)"),
            (stop.max_clicks, "click(s)"),
            (stop.max_duration_ms and _ms(stop.max_duration_ms), "of activity"),
            (stop.end_time and f"until {stop.end_time}", ""),
        )
        if value
    ]
    return ", ".join(p.strip() for p in parts) or "until stopped"


def _where(pos: models.Position) -> str:
    if pos.mode == "points" and pos.points:
        return f" at {tuple(pos.points[0])}" + (f" (+{len(pos.points) - 1} points)" if len(pos.points) > 1 else "")
    return " in an area" if pos.mode == "area" else ""


def _step(a: models.Action) -> str:
    text = {
        "mouse_click": f"click {a.button}{' twice' if a.clicks == 2 else ''}{_where(a.position)}",
        "mouse_down": f"hold {a.button}{_where(a.position)}",
        "mouse_up": f"release {a.button}{_where(a.position)}",
        "scroll": f"scroll ({a.dx}, {a.dy})",
        "mouse_move": "move by" + f" ({a.dx}, {a.dy})" if a.relative else f"move{_where(a.position)}",
        "mouse_drag": f"drag {a.button}{_where(a.position)} to{_where(a.to_position or models.Position())}",
        "key_press": f"press {a.key}" + (f" x{a.count}" if a.count > 1 else ""),
        "key_down": f"hold {a.key}",
        "key_up": f"release {a.key}",
        "key_combo": "press " + "+".join(a.keys),
        "key_sequence": "keys " + " ".join(a.keys),
        "type_text": f"type {a.text[:30]!r}" + ("..." if len(a.text) > 30 else "") + f" ({len(a.text)} chars)",
        "wait": f"wait {_ms(a.duration_ms)}",
    }[a.kind]
    if a.delay_before_ms:
        text += f" (after {_ms(a.delay_before_ms)})"
    if a.delay_after_ms:
        text += f" (then {_ms(a.delay_after_ms)})"
    return text


def _cycle_ms(macro: models.Macro) -> float:
    own = sum(
        a.delay_before_ms + a.delay_after_ms + a.hold_ms + (a.duration_ms if a.kind in ("wait", "mouse_drag") else 0)
        for a in macro.actions
    )
    return own + max(len(macro.actions) - 1, 0) * macro.interval.mean_ms + macro.cycle_delay_ms


def to_export(macros: list[models.Macro]) -> str:
    return json.dumps(
        {"format": EXPORT_FORMAT, "version": SCHEMA_VERSION, "exported_at": models.now_iso(),
         "macros": [models.dump(m) for m in macros]},
        ensure_ascii=False, indent=2,
    )  # fmt: skip
