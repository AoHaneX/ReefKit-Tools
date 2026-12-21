"""Shared fixtures. No test may touch the real profile: every path is redirected to a temporary folder."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

FAKES = Path(__file__).parent / "fakes"


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("REEFKIT_BRIDGE_HOME", str(tmp_path / "bridge"))
    monkeypatch.setenv("REEFKIT_HOME", str(tmp_path / "launcher"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.delenv("CLAMINDER_MCP_TOKEN", raising=False)
    return tmp_path


@pytest.fixture
def fake_shrimpit() -> list[str]:
    """Launch command of a stand-in for shrimpit-mcp (same CLI contract: --version, --allow-dir)."""
    return [sys.executable, str(FAKES / "fake_shrimpit.py")]


@pytest.fixture
def fake_claminder() -> list[str]:
    return [sys.executable, str(FAKES / "fake_claminder.py")]


def run(coro):
    return asyncio.run(coro)


def make_config(**sections):
    """``make_config(shrimpit={...}, claminder={...})`` -> Config, other connectors at their defaults."""
    from reefkit_bridge.core.configuration import Config

    return Config.model_validate({"connectors": sections})


def process_alive(pid: int) -> bool:
    import subprocess

    if sys.platform == "win32":  # os.kill(pid, 0) would terminate the process on Windows
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    import os

    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True
