"""End to end against the real SardiPing (sibling checkout), with a temporary data folder and no window.

SardiPing runs headless (``QT_QPA_PLATFORM=offscreen``) in a temporary data folder and is started by the requests
themselves, like a closed application would be. Nothing is changed on the PC: no network card is restarted (the
setting that allows it is off in a fresh profile, which is exactly what is checked) and no speed test is run.
``SARDIPING_SOURCE`` and ``SARDIPING_PYTHON`` point to another checkout or interpreter.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import time
from pathlib import Path

import pytest
from mcp import Client

from reefkit_tools.cli import main
from reefkit_tools.core import configuration as cfg
from tests.conftest import make_config, process_alive, run
from tests.test_mcp_session import server_params

ROOT = Path(os.environ.get("SARDIPING_SOURCE") or Path(__file__).resolve().parents[3] / "apps" / "SardiPing")
PYTHON = Path(os.environ.get("SARDIPING_PYTHON") or ROOT / ".venv" / "Scripts" / "python.exe")


def _has_the_full_interface() -> bool:
    try:
        return "adapters.restart" in (ROOT / "src" / "sardiping" / "services" / "api.py").read_text(encoding="utf-8")
    except OSError:
        return False


pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (PYTHON.exists() and _has_the_full_interface()),
        reason="SardiPing checkout with the program, card and restart operations not found",
    ),
]


def sardiping_env(data: Path) -> dict[str, str]:
    return {"PYTHONPATH": str(ROOT / "src"), "SARDIPING_DATA_DIR": str(data), "QT_QPA_PLATFORM": "offscreen"}


def app_pid(data: Path) -> int | None:
    """The pid of the SardiPing that serves ``data``, asked the way the connector asks (never starting it)."""
    request, response = data.parent / "pid-request.json", data.parent / "pid-response.json"
    request.write_text(json.dumps({"api": 1, "op": "app.status", "args": {}, "start_app": False}), encoding="utf-8")
    env = {**os.environ, **sardiping_env(data)}
    subprocess.run(
        [str(PYTHON), "-m", "sardiping", "--api", str(request), str(response)], env=env, timeout=60, check=True
    )  # noqa: S603
    return json.loads(response.read_text(encoding="utf-8"))["result"].get("pid")


@pytest.fixture
def profile(tmp_path, monkeypatch):
    """A temporary SardiPing profile (the application is closed)."""
    data = tmp_path / "sardiping-data"
    for name, value in sardiping_env(data).items():
        monkeypatch.setenv(name, value)
    cfg.save_config(make_config(sardiping={"command": [str(PYTHON), "-m", "sardiping"]}))
    yield data
    pid = app_pid(data)
    if pid:
        os.kill(pid, signal.SIGTERM)  # the application outlives the requests: this test ends it


def session(tmp_path, data):
    params = server_params(tmp_path)
    params.env.update(sardiping_env(data))
    return Client(params)


async def tool(client, name, arguments, error=None):
    result = await client.call_tool(name, arguments)
    if error:
        assert result.is_error, result.content[0].text
        body = json.loads(result.content[0].text)["error"]
        assert body["code"] == error, body
        return body
    assert not result.is_error, result.content[0].text
    return result.structured_content


def test_a_request_starts_the_closed_application_which_outlives_the_connection(profile, tmp_path, capsys):
    async def first_connection():
        async with session(tmp_path, profile) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            assert {"sardiping_network", "sardiping_restart", "sardiping_apps"} <= tools
            closed = await tool(client, "sardiping_status", {})
            assert closed["running"] is False and closed["can_start_app"] is True
            assert (await tool(client, "sardiping_status", {}))["running"] is False  # asking never starts it
            await tool(client, "sardiping_test_result", {}, "unavailable")  # nor does the follow-up of a test

            network = await tool(client, "sardiping_network", {})
            assert network["app_started"] is True and network["state"] and "latency" in network

    run(first_connection())
    assert process_alive(app_pid(profile))  # the assistant is gone, the monitoring goes on

    assert main(["sardiping", "status", "--json"]) == 0  # the CLI sees the same application
    status = json.loads(capsys.readouterr().out)
    assert status["running"] is True and status["assistant_restart"] is False and status["assistant_tests"] is True


def test_the_readings_the_restart_guard_and_the_diagnostic_through_a_real_mcp_session(profile, tmp_path):
    async def scenario():
        async with session(tmp_path, profile) as client:

            async def call(name, arguments, error=None):
                return await tool(client, name, arguments, error)

            await call("sardiping_network", {})  # starts it
            assert (await call("sardiping_outages", {"days": 1}))["count"] == 0
            assert (await call("sardiping_statistics", {}))["period"] == "today"
            assert (await call("sardiping_usage", {"seconds": 60}))["rate_kind"] == "used"

            cards = await call("sardiping_adapters", {})
            assert cards["count"] == len(cards["adapters"]) > 0
            assert all(set(card) == {"name", "status", "media", "hardware"} for card in cards["adapters"])

            # the user's setting is off in a fresh profile: nothing is restarted, whatever the assistant asks
            refused = await call("sardiping_restart", {"scope": "all"}, "permission_denied")
            assert "Settings" in refused["message"] and "Ask them" in refused["hint"]
            await call("sardiping_restart", {"name": cards["adapters"][0]["name"]}, "permission_denied")
            await call("sardiping_restart_result", {}, "invalid_input")  # no restart was ever started

            # Windows' per-program counter: names only, never a path (a path carries the user's name)
            apps = await call("sardiping_apps", {"limit": 3})
            assert apps["source"] == "windows" and len(apps["apps"]) <= 3
            assert "\\" not in json.dumps(apps)

            started = await call("sardiping_diagnose", {})
            assert started["state"] == "running" and started["poll_with"]["op"] == "test.result"
            end = time.monotonic() + 60
            while time.monotonic() < end:
                result = await call("sardiping_test_result", {"operation": started["id"]})
                if result["state"] != "running":
                    break
                await asyncio.sleep(0.5)
            assert result["state"] == "done" and result["diagnostic"]["cause"]

    run(scenario())
