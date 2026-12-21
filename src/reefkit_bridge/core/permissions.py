"""Path permissions shared by every connector: absolute, real (links resolved) and inside an allowed folder."""

from __future__ import annotations

from pathlib import Path

from reefkit_bridge.core.errors import BridgeError


def resolve_inside(value: str, allowed: list[str], *, what: str = "path") -> Path:
    """Return the real path of ``value`` if it lies inside one of ``allowed``; otherwise refuse."""
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise BridgeError("invalid_input", f"Invalid {what}.")
    candidate = Path(value)
    if not candidate.is_absolute():
        raise BridgeError("invalid_input", f"The {what} must be absolute: {value}")
    real = Path.resolve(candidate)  # follows links and junctions, so they cannot lead out of a folder
    for folder in allowed:
        if real.is_relative_to(Path(folder).resolve()):
            return real
    raise BridgeError(
        "permission_denied",
        f"The {what} is outside the allowed folders: {value}",
        hint="Allow its folder with `reefkit-bridge config add-dir <folder>`.",
    )
