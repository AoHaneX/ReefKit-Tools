"""Find installed ReefKit applications the way ReefKit Launcher records them.

The launcher keeps ``state.json`` (``installs.<app id>.executable``) and Inno Setup installs leave an Uninstall key
in the registry. Discovery only ever returns a path to an executable that ReefKit Tools will run as a separate process:
it never imports or executes code from a folder it merely found.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from packaging.version import InvalidVersion, Version

_VERSION = re.compile(r"\d+\.\d+\.\d+(?:\.\d+)?")


@dataclass(frozen=True)
class Install:
    path: Path
    source: str  # launcher-state | registry | path | config


def launcher_home() -> Path | None:
    override = os.environ.get("REEFKIT_HOME")
    if override:
        return Path(override)
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "ReefKit" if local else None


def launcher_install(app_id: str, inno_app_id: str | None = None) -> Install | None:
    """The launcher's record of ``app_id`` (its main executable), else the Inno Setup uninstall key."""
    home = launcher_home()
    if home is not None:
        try:
            state = json.loads((home / "state.json").read_text(encoding="utf-8"))
            exe = Path(state["installs"][app_id]["executable"])
            if exe.is_file():
                return Install(exe, "launcher-state")
        except (OSError, ValueError, KeyError, TypeError):
            pass  # no launcher, or a record this version does not understand: fall through
    if inno_app_id and sys.platform == "win32":
        location = _registry_location(inno_app_id)
        if location:
            return Install(Path(location), "registry")
    return None


def _registry_location(inno_app_id: str) -> str | None:
    import winreg

    subkey = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{inno_app_id}_is1"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, subkey) as key:
                for value in ("InstallLocation", "Inno Setup: App Path"):
                    try:
                        found = winreg.QueryValueEx(key, value)[0]
                    except OSError:
                        continue
                    if found and Path(found).is_dir():
                        return found
        except OSError:
            continue
    return None


def find_executable(name: str, *folders: Path) -> Install | None:
    """``name`` next to a known install (never searched recursively), then on PATH."""
    for folder in folders:
        candidate = folder / name
        if candidate.is_file():
            return Install(candidate, "launcher-state")
    # Not shutil.which: on Windows it also searches the current directory, i.e. whatever project the client opened.
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if entry and Path(entry).is_absolute() and (Path(entry) / name).is_file():
            return Install(Path(entry) / name, "path")
    return None


def run_version(command: list[str], timeout: float = 20) -> str | None:
    """Run ``<command> --version`` and parse the first X.Y.Z; None if it does not answer like that."""
    try:
        done = subprocess.run(  # noqa: S603 - fixed argument list, no shell
            [*command, "--version"], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = _VERSION.search(done.stdout + done.stderr) if done.returncode == 0 else None
    return match.group(0) if match else None


def is_compatible(version: str | None, specifier: str) -> bool:
    from packaging.specifiers import SpecifierSet

    try:
        return version is not None and Version(version) in SpecifierSet(specifier)
    except InvalidVersion:
        return False
