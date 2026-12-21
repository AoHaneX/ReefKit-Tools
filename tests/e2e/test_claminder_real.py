"""End to end against Claminder's real MCP connector, with a throw-away account in a temporary home.

Skipped when the sibling Claminder checkout (with its virtualenv) is absent. Nothing here touches a real account:
the database, the user and the token are created in ``tmp_path`` and thrown away.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from reefkit_bridge.core.configuration import Config
from reefkit_bridge.core.errors import BridgeError
from reefkit_bridge.core.registry import Bridge
from tests.conftest import run

ROOT = Path(__file__).resolve().parents[3] / "Claminder"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
pytestmark = [pytest.mark.e2e, pytest.mark.skipif(not PYTHON.exists(), reason="Claminder checkout not found")]

SETUP = """
import os, sys
from claminder.desktop.local_db import create
create("essai", "demo", "mot-de-passe-solide-42")
os.environ["CLAMINDER_LOCAL_DB"] = "essai"
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "claminder.server.settings")
import django
django.setup()
from django.contrib.auth import get_user_model
from claminder.server.core.models import ApiToken
sys.stdout.write(ApiToken.issue(get_user_model().objects.get(username="demo"), "Bridge test", "connector")[1])
"""


@pytest.fixture
def bridge(tmp_path, monkeypatch):
    home = tmp_path / "claminder home"
    home.mkdir()
    env = {"PATH": "", "SYSTEMROOT": "C:/Windows", "CLAMINDER_HOME": str(home), "PYTHONPATH": str(ROOT / "src"),
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}  # fmt: skip
    token = subprocess.run(
        [str(PYTHON), "-c", SETUP], env=env, capture_output=True, text=True, cwd=ROOT, timeout=240
    ).stdout.strip()
    assert token.startswith("clm_")
    monkeypatch.setenv("CLAMINDER_MCP_TOKEN", token)
    config = Config.model_validate({"connectors": {"claminder": {
        "read_only": False, "home": str(home), "local_db": "essai",
        "command": [str(PYTHON), "-m", "claminder.mcp_server", "--transport", "stdio"]}}})  # fmt: skip
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    return Bridge(config)


def test_propose_then_apply_follows_claminders_flow(bridge):
    async def scenario():
        await bridge.refresh(deep=True)
        row = next(r for r in bridge.summary() if r["id"] == "claminder")
        assert row["state"] == "available" and row["version"], row
        assert "context_version" in await bridge.call_tool("claminder_context", {})
        proposal = await bridge.call_tool(
            "claminder_propose_changes",
            {"operations": [{"op": "task.create", "title": "Depuis le Bridge"}], "idempotency_key": "bridge-test:1"},
        )
        assert proposal["batch"] and not proposal.get("auto_applied")
        before = await bridge.call_tool("claminder_search_tasks", {"query": "Bridge", "fields": ["title"]})
        assert before["count"] == 0  # proposed, nothing created yet
        missing = await bridge.call_tool("claminder_get_tasks", {"ids": ["ZZZZZZ"]})
        assert missing["missing"] == ["ZZZZZZ"]
        applied = await bridge.call_tool("claminder_apply_proposal", {"batch": proposal["batch"]})
        assert applied["applied"] == 1
        after = await bridge.call_tool("claminder_search_tasks", {"query": "Bridge", "fields": ["title"]})
        assert after["items"][0]["title"] == "Depuis le Bridge"
        await bridge.aclose()

    run(scenario())


def test_invalid_token_is_a_connection_error_without_leaking_it(bridge, monkeypatch):
    async def scenario():
        monkeypatch.setenv("CLAMINDER_MCP_TOKEN", "clm_not-a-valid-token")
        await bridge.refresh()
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("claminder_context", {})
        assert error.value.code == "connection_error"  # the connector refuses to start
        assert "clm_" not in error.value.message
        await bridge.aclose()

    run(scenario())
