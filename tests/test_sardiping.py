"""The SardiPing connector against a stand-in: detection, tools, permissions, starting the application and errors."""

import json
import sys
from dataclasses import asdict

import pytest
from mcp import Client

from reefkit_tools.cli import main
from reefkit_tools.connectors.base import CallContext
from reefkit_tools.connectors.sardiping import TOOLS
from reefkit_tools.core import configuration as cfg
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from tests.conftest import FAKES, make_config, run
from tests.test_mcp_session import payload, server_params

FAKE = [sys.executable, str(FAKES / "fake_sardiping.py")]
CONFIG = make_config(sardiping={"command": FAKE})


def call(config, tool, arguments, context=None):
    async def scenario():
        hub = Hub(config)
        await hub.refresh()
        return await hub.call_tool(tool, arguments, context)

    return run(scenario())


def refused(config, tool, arguments, code, context=None):
    with pytest.raises(ToolsError) as error:
        call(config, tool, arguments, context)
    assert error.value.code == code, error.value.message
    return error.value


def status(config):
    async def scenario():
        hub = Hub(config)
        await hub.refresh()
        return asdict(hub.status["sardiping"])

    return run(scenario())


def installed(home, version=None):
    """A SardiPing recorded by the launcher; ``version`` adds the marker of the assistant interface."""
    folder = home / "launcher" / "sardiping"
    folder.mkdir(parents=True)
    exe = folder / "SardiPing.exe"
    exe.write_bytes(b"not a program: the probe must not run it")
    state = {"installs": {"sardiping": {"executable": str(exe)}}}
    (home / "launcher" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    if version:
        marker = folder / "_internal" / "sardiping" / "assets" / "agent.json"
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({"api": 1, "version": version}), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ detection


@pytest.mark.parametrize(
    ("version", "state"), [(None, "incompatible"), ("1.0.0", "available"), ("2.0.0", "incompatible")]
)
def test_detection_never_runs_the_application_to_probe_it(isolated_home, version, state):
    installed(isolated_home, version)
    assert status(make_config())["state"] == state


def test_absent_application():
    assert status(make_config())["state"] == "not_installed"
    refused(make_config(), "sardiping_network", {}, "unavailable")


def test_probe_of_a_development_command_asks_for_the_status_without_starting_the_app(monkeypatch):
    monkeypatch.setenv("FAKE_SARDIPING_CLOSED", "1")
    found = status(CONFIG)
    assert (found["state"], found["version"], found["extra"]) == ("available", "1.1.0", {"running": False})


# ------------------------------------------------------------------------------------------------ the tools


@pytest.mark.parametrize(
    ("tool", "arguments", "op", "sent"),
    [
        ("sardiping_network", {}, "network.status", {}),
        ("sardiping_usage", {"seconds": 120}, "network.usage", {"seconds": 120}),
        ("sardiping_volume", {"since": 1_800_000_000.5, "until": 1_800_003_600}, "network.volume",
         {"since": 1_800_000_000.5, "until": 1_800_003_600}),
        ("sardiping_apps", {"seconds": 7200, "limit": 5}, "apps.usage", {"seconds": 7200, "limit": 5}),
        ("sardiping_latency", {"seconds": 86_400}, "latency.stats", {"seconds": 86_400}),
        ("sardiping_outages", {"days": 30, "limit": 10}, "outages.history", {"days": 30, "limit": 10}),
        ("sardiping_speed_history", {"kind": "download"}, "speedtest.history", {"kind": "download"}),
        ("sardiping_statistics", {"days": 7}, "connection.statistics", {"days": 7}),
        ("sardiping_adapters", {}, "adapters.list", {}),
        ("sardiping_diagnose", {}, "diagnose", {}),
        ("sardiping_speedtest", {"kind": "quick"}, "speedtest.run", {"kind": "quick"}),
        ("sardiping_download", {"size_mb": 50}, "download.run", {"size_mb": 50.0}),
        ("sardiping_test_result", {"operation": "abc"}, "test.result", {"operation": "abc"}),
        ("sardiping_test_cancel", {}, "test.cancel", {}),
        ("sardiping_restart", {"scope": "wifi"}, "adapters.restart", {"scope": "wifi"}),
        ("sardiping_restart", {"name": "Wi-Fi"}, "adapters.restart", {"name": "Wi-Fi"}),
        ("sardiping_restart_result", {"id": "r1"}, "adapters.result", {"id": "r1"}),
    ],
)  # fmt: skip
def test_each_tool_reaches_sardiping_with_the_right_operation(tool, arguments, op, sent):
    result = call(CONFIG, tool, arguments)
    assert (result["op"], result["args"]) == (op, sent)


def test_every_tool_is_exposed_and_only_the_active_ones_may_write():
    async def scenario():
        hub = Hub(CONFIG)
        await hub.refresh()
        return {s.name: (s.permission, s.destructive) for s in hub.exposed_tools() if s.name.startswith("sardiping_")}

    tools = run(scenario())
    assert set(tools) == {t.name for t in TOOLS} and len(tools) == 17
    writes = {n for n, (p, _) in tools.items() if p == "write"}
    assert writes == {"sardiping_diagnose", "sardiping_speedtest", "sardiping_download", "sardiping_test_cancel",
                      "sardiping_restart"}  # fmt: skip
    assert [n for n, (_, d) in tools.items() if d] == ["sardiping_restart"]  # the one that cuts the connection


def test_a_slow_reading_gets_the_budget_and_a_quick_one_does_not(tmp_path, monkeypatch):
    log = tmp_path / "requests.log"
    monkeypatch.setenv("FAKE_SARDIPING_LOG", str(log))
    for tool, arguments in (("sardiping_network", {}), ("sardiping_apps", {}), ("sardiping_restart", {"scope": "all"})):
        call(CONFIG, tool, arguments)
    asked = [line for line in log.read_text(encoding="utf-8").splitlines() if not line.startswith("app.status")]
    assert asked == ["network.status wait=20", "apps.usage wait=90", "adapters.restart wait=90"]  # not the probes


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("sardiping_restart", {}),  # neither a scope nor a card
        ("sardiping_restart", {"scope": "all", "name": "Wi-Fi"}),
        ("sardiping_restart", {"scope": "lan"}),
        ("sardiping_restart", {"name": "Wi-Fi\nStop-Computer"}),  # a control character in a name
        ("sardiping_download", {}),
        ("sardiping_download", {"size_mb": 0}),
        ("sardiping_download", {"size_mb": 50, "url": "https://example.org/big.bin"}),  # no address from an assistant
        ("sardiping_speedtest", {"kind": "everything"}),
        ("sardiping_volume", {"since": 100, "seconds": 600}),
        ("sardiping_volume", {"seconds": 10}),
        ("sardiping_apps", {"limit": 0}),
        ("sardiping_apps", {"seconds": 60}),
        ("sardiping_outages", {"days": 0}),
        ("sardiping_network", {"extra": 1}),
    ],
)
def test_invalid_arguments_are_refused_before_sardiping(tool, arguments, tmp_path, monkeypatch):
    log = tmp_path / "requests.log"
    monkeypatch.setenv("FAKE_SARDIPING_LOG", str(log))
    refused(CONFIG, tool, arguments, "invalid_input")
    assert "adapters.restart" not in log.read_text(encoding="utf-8") and "download.run" not in log.read_text("utf-8")


def test_an_active_operation_in_dry_run_never_reaches_sardiping(tmp_path, monkeypatch):
    log = tmp_path / "requests.log"
    monkeypatch.setenv("FAKE_SARDIPING_LOG", str(log))
    sent = call(CONFIG, "sardiping_restart", {"scope": "all"}, CallContext(dry_run=True))
    assert sent == {"dry_run": True, "would_call": "adapters.restart", "arguments": {"scope": "all"}}
    assert "adapters.restart" not in log.read_text(encoding="utf-8")  # only the probe's app.status got through


# ------------------------------------------------------------------------------------------------ permissions


def test_read_only_hides_every_active_operation_and_never_starts_the_application(monkeypatch):
    config = make_config(sardiping={"command": FAKE, "read_only": True})
    for tool, arguments in (
        ("sardiping_diagnose", {}),
        ("sardiping_speedtest", {}),
        ("sardiping_download", {"size_mb": 5}),
        ("sardiping_test_cancel", {}),
        ("sardiping_restart", {"scope": "all"}),
    ):
        refused(config, tool, arguments, "permission_denied")
    assert call(config, "sardiping_network", {})["start_app"] is False
    monkeypatch.setenv("FAKE_SARDIPING_CLOSED", "1")
    refused(config, "sardiping_network", {}, "unavailable")  # closed, and not allowed to open it


def test_starting_a_closed_application_follows_the_configuration(monkeypatch):
    monkeypatch.setenv("FAKE_SARDIPING_CLOSED", "1")
    started = call(CONFIG, "sardiping_network", {})
    assert started["app_started"] is True and started["start_app"] is True

    off = make_config(sardiping={"command": FAKE, "start_app": False})
    error = refused(off, "sardiping_network", {}, "unavailable")
    assert "not running" in error.message and "start_app" in (error.hint or "")

    # « is it open? » is a question, and the follow-up of a test is about one that was running: neither starts it.
    assert call(CONFIG, "sardiping_status", {}) == {
        "running": False, "version": "1.1.0", "api": 1, "can_start_app": True}  # fmt: skip
    assert call(off, "sardiping_status", {})["can_start_app"] is False
    refused(CONFIG, "sardiping_test_result", {}, "unavailable")
    refused(CONFIG, "sardiping_restart_result", {}, "unavailable")


# ------------------------------------------------------------------------------------------------ errors


@pytest.mark.parametrize(
    ("target", "code", "text"),
    [
        ("off", "permission_denied", "not allowed"),
        ("no", "permission_denied", "restart"),  # the user's own setting: the message and hint say who may change it
        ("busy", "tool_error", "test is running"),
        ("budget", "invalid_input", "max_mb"),  # the limit reaches the assistant
        ("old", "unavailable", "Unknown operation"),
        ("gone", "invalid_input", "Unknown operation"),  # an id, not an old SardiPing: no advice to update
        ("boom", "tool_error", "sardiping.log"),
        ("silent", "connection_error", "no answer"),
    ],
)
def test_errors_keep_a_stable_code_and_what_an_assistant_needs(target, code, text):
    error = refused(CONFIG, "sardiping_test_result", {"operation": target}, code)
    assert text in error.message
    if target == "no":
        assert "Ask them" in (error.hint or "")
    if target == "old":
        assert "Update SardiPing" in (error.hint or "")
    if target == "gone":
        assert error.hint is None


def test_no_answer_in_time_is_a_timeout():
    config = make_config(sardiping={"command": FAKE, "timeout_s": 1})
    refused(config, "sardiping_test_result", {"operation": "slow"}, "timeout")


# ------------------------------------------------------------------------------------------------ CLI and MCP


def test_cli_builds_the_same_calls(capsys):
    cfg.save_config(CONFIG)

    def run_cli(*argv):
        assert main([*argv, "--json"]) == 0
        return json.loads(capsys.readouterr().out)

    assert run_cli("sardiping", "apps", "--seconds", "7200", "--limit", "5")["args"] == {"seconds": 7200, "limit": 5}
    assert run_cli("sardiping", "volume", "--since", "1800000000")["args"] == {"since": 1_800_000_000.0}
    assert run_cli("sardiping", "restart-result", "--id", "r1")["op"] == "adapters.result"
    assert run_cli("sardiping", "restart", "--name", "Wi-Fi")["args"] == {"name": "Wi-Fi"}
    assert main(["sardiping", "restart", "--json"]) == 6  # the validation is the MCP one
    assert main(["sardiping", "download", "--json"]) == 6


def test_the_mcp_server_offers_the_tools_and_warns_about_the_restart(tmp_path):
    cfg.save_config(CONFIG)

    async def scenario():
        async with Client(server_params(tmp_path)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools if t.name.startswith("sardiping_")}
            assert len(tools) == 17 and all(len(t.description) <= 1000 for t in tools.values())
            assert tools["sardiping_network"].annotations.read_only_hint is True
            assert tools["sardiping_speedtest"].annotations.read_only_hint is False
            assert "CUTS THE CONNECTION" in tools["sardiping_restart"].description
            overview = await client.call_tool("reefkit_status", {})
            assert overview.structured_content["connectors"]["sardiping"] == "available"

            read = await client.call_tool("sardiping_outages", {"days": 3})
            assert not read.is_error and read.structured_content["op"] == "outages.history"
            forwarded = await client.call_tool("sardiping_restart", {"scope": "all"})
            assert not forwarded.is_error and forwarded.structured_content["op"] == "adapters.restart"
            bad = await client.call_tool("sardiping_restart", {})
            assert bad.is_error and payload(bad)["error"]["code"] == "invalid_input"

    run(scenario())
