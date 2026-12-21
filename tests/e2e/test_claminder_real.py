"""End to end against Claminder's real MCP connector, with a throw-away account in a temporary home.

Skipped when the sibling Claminder checkout (with its virtualenv) is absent. Nothing here touches a real account:
the database, the user and the token are created in ``tmp_path`` and thrown away.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from reefkit_tools.core.configuration import Config
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from tests.conftest import run

ROOT = Path(__file__).resolve().parents[3] / "apps" / "Claminder"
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
sys.stdout.write(ApiToken.issue(get_user_model().objects.get(username="demo"), "Hub test", "connector")[1])
"""


@pytest.fixture
def hub(tmp_path, monkeypatch):
    home = tmp_path / "claminder home"
    home.mkdir()
    env = {"PATH": "", "SYSTEMROOT": "C:/Windows", "CLAMINDER_HOME": str(home), "PYTHONPATH": str(ROOT / "src"),
           "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}  # fmt: skip
    done = subprocess.run([str(PYTHON), "-c", SETUP], env=env, capture_output=True, text=True, cwd=ROOT, timeout=240)
    token = done.stdout.strip()
    assert token.startswith("clm_"), f"cannot create the throw-away account: {done.stderr[-800:]}"
    monkeypatch.setenv("CLAMINDER_MCP_TOKEN", token)
    config = Config.model_validate({"connectors": {"claminder": {
        "read_only": False, "home": str(home), "local_db": "essai",
        "command": [str(PYTHON), "-m", "claminder.mcp_server", "--transport", "stdio"]}}})  # fmt: skip
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    return Hub(config)


def test_propose_then_apply_follows_claminders_flow(hub):
    async def scenario():
        await hub.refresh(deep=True)
        row = next(r for r in hub.summary() if r["id"] == "claminder")
        assert row["state"] == "available" and row["version"], row
        assert "context_version" in await hub.call_tool("claminder_context", {})
        proposal = await hub.call_tool(
            "claminder_propose_changes",
            {"operations": [{"op": "task.create", "title": "Depuis le Hub"}], "idempotency_key": "hub-test:1"},
        )
        assert proposal["batch"] and not proposal.get("auto_applied")
        before = await hub.call_tool("claminder_search_tasks", {"query": "Hub", "fields": ["title"]})
        assert before["count"] == 0  # proposed, nothing created yet
        missing = await hub.call_tool("claminder_get_tasks", {"ids": ["ZZZZZZ"]})
        assert missing["missing"] == ["ZZZZZZ"]
        applied = await hub.call_tool("claminder_apply_proposal", {"batch": proposal["batch"]})
        assert applied["applied"] == 1
        after = await hub.call_tool("claminder_search_tasks", {"query": "Hub", "fields": ["title"]})
        assert after["items"][0]["title"] == "Depuis le Hub"
        await hub.aclose()

    run(scenario())


def test_invalid_token_is_a_connection_error_without_leaking_it(hub, monkeypatch):
    async def scenario():
        monkeypatch.setenv("CLAMINDER_MCP_TOKEN", "clm_not-a-valid-token")
        await hub.refresh()
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("claminder_context", {})
        assert error.value.code == "connection_error"  # the connector refuses to start
        assert "clm_" not in error.value.message
        await hub.aclose()

    run(scenario())
