"""Shared fixtures. No test may touch the real profile: every path is redirected to a temporary folder."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

FAKES = Path(__file__).parent / "fakes"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("REEFKIT_TOOLS_HOME", str(tmp_path / "hub"))
    monkeypatch.setenv("REEFKIT_HOME", str(tmp_path / "launcher"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("CLAMINDER_MCP_TOKEN", raising=False)
    return tmp_path


@pytest.fixture
def fake_shrimpit() -> list[str]:
    """Launch command of a stand-in for shrimpit-mcp (same CLI contract: --version, --allow-dir)."""
    return [sys.executable, str(FAKES / "fake_shrimpit.py")]


@pytest.fixture
def fake_mantalayers() -> list[str]:
    """Launch command of a stand-in for mantalayers-mcp (--version, --allow-dir, --read-only)."""
    return [sys.executable, str(FAKES / "fake_mantalayers.py")]


@pytest.fixture
def fake_claminder() -> list[str]:
    return [sys.executable, str(FAKES / "fake_claminder.py")]


def run(coro):
    return asyncio.run(coro)


def make_config(**sections):
    """``make_config(shrimpit={...}, claminder={...})`` -> Config, other connectors at their defaults."""
    from reefkit_tools.core.configuration import Config

    return Config.model_validate({"connectors": sections})


def process_alive(pid: int) -> bool:
    if sys.platform == "win32":
        # No subprocess (tasklist can be blocked or slow in restricted environments) and no os.kill(pid, 0),
        # which would terminate the process on Windows.
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = ctypes.c_void_p
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5  # access denied: it exists, we may not look
        try:
            code = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))) and code.value == 259
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
    import os

    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True
