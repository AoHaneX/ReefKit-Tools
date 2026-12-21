"""Read-only access to the macros of the user's real OctoTap profile (opt-in: ``octotap.profile_read``).

Nothing is ever written there. OctoTap's own loader quarantines files it cannot read; this reader just refuses them,
so looking at a profile can never alter it. A newer file format than the one supported is refused, not guessed.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from reefkit_tools.core.errors import ToolsError

MACROS_FILE = "macros.json"
FORMAT = "octotap.macros"
SUPPORTED_VERSION = 1
MAX_BYTES = 20_000_000


def profile_directory(configured: str | None) -> Path:
    """The configured folder, else what OctoTap itself uses (``OCTOTAP_DATA_DIR`` or the LocalAppData folder)."""
    if configured:
        return Path(configured)
    override = os.environ.get("OCTOTAP_DATA_DIR")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "BlueShrimp" / "OctoTap"


def read_profile_macros(directory: Path) -> list[dict[str, Any]]:
    path = directory / MACROS_FILE
    if not path.is_file():
        raise ToolsError("unavailable", f"No OctoTap profile found at {directory} (no {MACROS_FILE}).")
    if path.stat().st_size > MAX_BYTES:
        raise ToolsError("invalid_input", f"{MACROS_FILE} is too large to be read safely.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise ToolsError("tool_error", f"{MACROS_FILE} cannot be read: {type(error).__name__}.") from error
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("version"), int):
        raise ToolsError("tool_error", f"{MACROS_FILE} is not an OctoTap macro file.")
    if data["version"] > SUPPORTED_VERSION:
        raise ToolsError("tool_error", f"{MACROS_FILE} was written by a newer OctoTap (version {data['version']}).")
    items = data.get("items")
    if not isinstance(items, list):
        raise ToolsError("tool_error", f"{MACROS_FILE} has an unexpected layout.")
    return [item for item in items if isinstance(item, dict)]
