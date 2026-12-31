"""The JellyTimer connector against a stand-in: detection, grouped tools, permissions, folders, files and errors."""

import json
import sys
from dataclasses import asdict

import pytest
from mcp import Client

from reefkit_tools.cli import main
from reefkit_tools.connectors.base import CallContext
from reefkit_tools.core import configuration as cfg
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from tests.conftest import FAKES, make_config, run
from tests.test_mcp_session import payload, server_params

FAKE = [sys.executable, str(FAKES / "fake_jellytimer.py")]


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


def row(config):
    async def scenario():
        hub = Hub(config)
        await hub.refresh()
        return asdict(hub.status["jellytimer"])  # the summary hides it while it is not installed

    return run(scenario())


def installed(home, version=None):
    """A JellyTimer recorded by the launcher; ``version`` adds the marker of the assistant interface."""
    folder = home / "launcher" / "jellytimer"
    folder.mkdir(parents=True)
    exe = folder / "JellyTimer.exe"
    exe.write_bytes(b"not a program: the probe must not run it")
    state = {"installs": {"jellytimer": {"executable": str(exe)}}}
    (home / "launcher" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    if version:
        marker = folder / "_internal" / "jellytimer" / "assets" / "agent.json"
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({"api": 1, "version": version}), encoding="utf-8")


CONFIG = make_config(jellytimer={"command": FAKE})


# ------------------------------------------------------------------------------------------------ detection


@pytest.mark.parametrize(
    ("version", "state"), [(None, "incompatible"), ("1.0.0", "available"), ("2.0.0", "incompatible")]
)
def test_detection_never_runs_the_application_to_probe_it(isolated_home, version, state):
    installed(isolated_home, version)
    assert row(make_config())["state"] == state


def test_absent_application():
    assert row(make_config())["state"] == "not_installed"
    refused(make_config(), "jellytimer_status", {}, "unavailable")


def test_probe_of_a_development_command_asks_for_the_status_without_starting_the_app(monkeypatch):
    monkeypatch.setenv("FAKE_JELLYTIMER_CLOSED", "1")
    found = row(CONFIG)
    assert (found["state"], found["version"], found["extra"]) == ("available", "1.0.0", {"running": False})


# ------------------------------------------------------------------------------------------------ the tools


def test_every_tool_is_exposed_with_its_permission():
    async def scenario():
        hub = Hub(CONFIG)
        await hub.refresh()
        return {s.name: s.permission for s in hub.exposed_tools() if s.name.startswith("jellytimer_")}

    tools = run(scenario())
    assert {n for n, p in tools.items() if p == "read"} == {"jellytimer_status", "jellytimer_list", "jellytimer_stats"}
    assert len(tools) == 12


@pytest.mark.parametrize(
    ("tool", "arguments", "op", "sent"),
    [
        ("jellytimer_timer", {"action": "create", "seconds": 300, "name": "Thé"}, "timer.create",
         {"seconds": 300, "name": "Thé"}),
        ("jellytimer_timer", {"action": "add_time", "id": "Thé", "seconds": -60}, "timer.add_time",
         {"id": "Thé", "seconds": -60}),
        ("jellytimer_alarm", {"action": "create", "time": "07:30", "days": ["lundi", 2]}, "alarm.create",
         {"time": "07:30", "days": ["lundi", 2]}),
        ("jellytimer_alarm", {"action": "create_many", "alarms": [{"time": "7:00", "date": "2027-01-04"}]},
         "alarm.create_many", {"alarms": [{"time": "7:00", "date": "2027-01-04"}]}),
        ("jellytimer_stopwatch", {"action": "lap"}, "stopwatch.lap", {}),
        ("jellytimer_session", {"action": "start_pomodoro", "focus_min": 50, "goal": "thèse"}, "session.start_pomodoro",
         {"focus_min": 50, "goal": "thèse"}),
        ("jellytimer_session", {"action": "start_program", "phases": [{"seconds": 60, "focus": True}], "repeat": 2},
         "session.start_program", {"phases": [{"seconds": 60, "focus": True}], "repeat": 2}),
        ("jellytimer_program", {"action": "create", "name": "Étirements", "type": "sequence"}, "program.create",
         {"name": "Étirements", "type": "sequence"}),
        ("jellytimer_ring", {"action": "stop", "all": True}, "ring.stop", {"all": True}),
        ("jellytimer_settings", {"master_volume": 40, "auto_popups": False}, "settings.update",
         {"master_volume": 40, "auto_popups": False}),
        ("jellytimer_list", {"kind": "alarms", "enabled": True, "limit": 5}, "alarm.list",
         {"enabled": True, "limit": 5}),
        ("jellytimer_list", {"kind": "timers", "id": "t1"}, "timer.get", {"id": "t1"}),
        ("jellytimer_list", {"kind": "history", "status": "completed", "since": "2026-12-01"}, "history.list",
         {"status": "completed", "since": "2026-12-01"}),
        ("jellytimer_stats", {"days": 30}, "history.stats", {"days": 30}),
        ("jellytimer_stats", {"compare": True, "against_since": "2026-11-01"}, "history.compare",
         {"against_since": "2026-11-01"}),
    ],
)  # fmt: skip
def test_grouped_tools_reach_jellytimer_with_the_right_operation(tool, arguments, op, sent):
    result = call(CONFIG, tool, arguments)
    assert (result["op"], result["args"], result["start_app"]) == (op, sent, True)


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("jellytimer_timer", {"action": "create"}),  # no duration
        ("jellytimer_timer", {"action": "pause", "id": "t", "seconds": 5}),  # a parameter of another action
        ("jellytimer_timer", {"action": "create", "seconds": 10, "bogus": 1}),
        ("jellytimer_timer", {"action": "explode", "id": "t"}),
        ("jellytimer_timer", {"action": "create", "seconds": 90000}),
        ("jellytimer_alarm", {"action": "delete"}),  # neither id nor ids
        ("jellytimer_alarm", {"action": "create", "time": "7h30"}),
        ("jellytimer_alarm", {"action": "create_many", "alarms": [{"name": "sans heure"}]}),
        ("jellytimer_session", {"action": "start_program"}),  # neither a program nor phases
        ("jellytimer_program", {"action": "create", "type": "yoga", "name": "x"}),
        ("jellytimer_sound", {"action": "import"}),
        ("jellytimer_list", {"kind": "rings", "id": "r1"}),  # no detail view
        ("jellytimer_list", {"kind": "stopwatch", "limit": 3}),
        ("jellytimer_list", {"kind": "alarms", "state": "running"}),  # a filter of timers
        ("jellytimer_stats", {"against_since": "2026-11-01"}),  # without compare
        ("jellytimer_settings", {}),
        ("jellytimer_settings", {"autostart": True}),  # not a setting an assistant may change
        ("jellytimer_export", {"source": "history"}),  # no file
        ("jellytimer_status", {"refresh": True}),
    ],
)
def test_invalid_arguments_are_refused_before_jellytimer(tool, arguments):
    refused(CONFIG, tool, arguments, "invalid_input")  # the stand-in would have echoed a call that got through


def test_a_write_in_dry_run_never_reaches_jellytimer(tmp_path, monkeypatch):
    log = tmp_path / "requests.log"
    monkeypatch.setenv("FAKE_JELLYTIMER_LOG", str(log))
    sent = call(CONFIG, "jellytimer_timer", {"action": "create", "seconds": 60}, CallContext(dry_run=True))
    assert sent == {"dry_run": True, "would_call": "timer.create", "arguments": {"seconds": 60}}
    assert "timer.create" not in log.read_text(encoding="utf-8")  # only the probe's app.status got through


# ------------------------------------------------------------------------------------------------ permissions


def test_read_only_blocks_every_write_and_never_starts_the_application(monkeypatch):
    config = make_config(jellytimer={"command": FAKE, "read_only": True})
    for tool, arguments in (
        ("jellytimer_timer", {"action": "create", "seconds": 60}),
        ("jellytimer_alarm", {"action": "delete", "id": "a1", "confirm": True}),
        ("jellytimer_settings", {"master_volume": 10}),
        ("jellytimer_export", {"source": "stopwatch"}),
    ):
        refused(config, tool, arguments, "permission_denied")
    assert call(config, "jellytimer_list", {"kind": "timers"})["start_app"] is False
    monkeypatch.setenv("FAKE_JELLYTIMER_CLOSED", "1")
    refused(config, "jellytimer_list", {"kind": "timers"}, "unavailable")  # closed, and not allowed to open it


def test_starting_a_closed_application_follows_the_configuration(monkeypatch):
    monkeypatch.setenv("FAKE_JELLYTIMER_CLOSED", "1")
    started = call(CONFIG, "jellytimer_timer", {"action": "create", "seconds": 60})
    assert started["app_started"] is True and started["start_app"] is True

    off = make_config(jellytimer={"command": FAKE, "start_app": False})
    error = refused(off, "jellytimer_timer", {"action": "create", "seconds": 60}, "unavailable")
    assert "not running" in error.message and "start_app" in (error.hint or "")

    # « is it open? » is a question: it never starts anything, and says whether a request could.
    assert call(CONFIG, "jellytimer_status", {}) == {
        "running": False, "version": "1.0.0", "api": 1, "can_start_app": True}  # fmt: skip
    assert call(off, "jellytimer_status", {})["can_start_app"] is False


# ------------------------------------------------------------------------------------------------ results and errors


def test_a_deletion_that_waits_for_confirmation_is_a_result_not_an_error():
    asked = call(CONFIG, "jellytimer_alarm", {"action": "delete", "id": "a1"})
    assert asked["needs_confirmation"] is True and asked["done"] is False
    assert call(CONFIG, "jellytimer_alarm", {"action": "delete", "id": "a1", "confirm": True})["args"]["confirm"]


@pytest.mark.parametrize(
    ("target", "code", "text"),
    [
        ("missing", "invalid_input", "Thé"),  # the sounds or items that exist reach the assistant
        ("twin", "invalid_input", "a2"),  # the candidates to ask the user about
        ("off", "permission_denied", "not allowed"),
        ("boom", "tool_error", "jellytimer.log"),
        ("silent", "connection_error", "no answer"),
    ],
)
def test_errors_keep_a_stable_code_and_the_details_an_assistant_needs(target, code, text):
    error = refused(CONFIG, "jellytimer_timer", {"action": "pause", "id": target}, code)
    assert text in error.message


def test_no_answer_in_time_is_a_timeout():
    config = make_config(jellytimer={"command": FAKE, "timeout_s": 1})
    refused(config, "jellytimer_timer", {"action": "pause", "id": "slow"}, "timeout")


# ------------------------------------------------------------------------------------------------ folders and files


def test_sound_files_must_come_from_an_allowed_folder(tmp_path):
    music, other = tmp_path / "music", tmp_path / "other"
    music.mkdir()
    other.mkdir()
    config = make_config(jellytimer={"command": FAKE}, shrimpit={"allowed_dirs": [str(music)]})
    sent = call(config, "jellytimer_sound", {"action": "import", "path": str(music / "ding.wav"), "name": "Ding"})
    assert sent["args"] == {"path": str((music / "ding.wav").resolve()), "name": "Ding"}
    for path in (other / "x.wav", music / ".." / "other" / "x.wav"):
        refused(config, "jellytimer_sound", {"action": "import", "path": str(path)}, "permission_denied")
    refused(config, "jellytimer_sound", {"action": "import", "path": "ding.wav"}, "invalid_input")  # relative
    one_off = CallContext(extra_dirs=(str(other),))  # `--allow-dir`, given by a human on the command line
    assert call(config, "jellytimer_sound", {"action": "import", "path": str(other / "x.wav")}, one_off)["args"]["path"]


def test_exports_are_written_here_in_an_allowed_folder_and_never_over_a_file_unasked(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    config = make_config(jellytimer={"command": FAKE}, shrimpit={"allowed_dirs": [str(out)]})
    target = out / "history.csv"
    done = call(config, "jellytimer_export", {"source": "history", "output_path": str(target), "type": "pomodoro"})
    assert done["saved"] is True and done["count"] == 2 and "content" not in done
    assert target.read_bytes().startswith(b"\xef\xbb\xbf") and "é" in target.read_text("utf-8-sig")  # opens in Excel

    asked = call(config, "jellytimer_export", {"source": "history", "output_path": str(target)})
    assert asked["needs_confirmation"] is True and "1;é" in target.read_text("utf-8-sig")  # untouched
    target.write_text("old", encoding="utf-8")
    call(config, "jellytimer_export", {"source": "history", "output_path": str(target), "confirm": True})
    assert target.read_text("utf-8-sig") == "a;b\n1;é\n"

    json_file = out / "history.json"
    call(config, "jellytimer_export", {"source": "history", "format": "json", "output_path": str(json_file)})
    assert not json_file.read_bytes().startswith(b"\xef\xbb\xbf")
    for path, fmt in ((out / "history.exe", "csv"), (out / "missing" / "h.csv", "csv"), (out / "h.csv", "json")):
        refused(
            config, "jellytimer_export", {"source": "history", "format": fmt, "output_path": str(path)}, "invalid_input"
        )
    refused(
        config, "jellytimer_export", {"source": "history", "output_path": str(tmp_path / "h.csv")}, "permission_denied"
    )

    before = {p.name for p in out.iterdir()}
    sent = call(
        config,
        "jellytimer_export",
        {"source": "history", "output_path": str(out / "new.csv")},
        CallContext(dry_run=True),
    )
    assert sent["would_write"] == str((out / "new.csv").resolve()) and {p.name for p in out.iterdir()} == before

    laps = call(config, "jellytimer_export", {"source": "stopwatch", "format": "text"})  # small: comes back as text
    assert laps["laps"] == 2 and "00:02.00" in laps["content"]


# ------------------------------------------------------------------------------------------------ CLI and MCP


def test_cli_builds_the_same_calls(capsys):
    cfg.save_config(CONFIG)

    def run_cli(*argv):
        assert main([*argv, "--json"]) == 0
        return json.loads(capsys.readouterr().out)

    sent = run_cli("jellytimer", "timer", "create", "--set", "seconds=300", "--set", "name=Thé du soir")
    assert (sent["op"], sent["args"]) == ("timer.create", {"seconds": 300, "name": "Thé du soir"})
    sent = run_cli("jellytimer", "alarm", "delete", "--id", "a1", "--confirm")
    assert (sent["op"], sent["args"]) == ("alarm.delete", {"id": "a1", "confirm": True})
    sent = run_cli("jellytimer", "list", "history", "--limit", "10", "--set", "status=completed")
    assert (sent["op"], sent["args"]) == ("history.list", {"status": "completed", "limit": 10})
    sent = run_cli("jellytimer", "session", "start_pomodoro", "--args", '{"focus_min": 25}')
    assert sent["args"] == {"focus_min": 25}
    assert main(["jellytimer", "timer", "create", "--set", "seconds"]) == 6  # not KEY=VALUE
    assert main(["jellytimer", "timer", "create", "--json"]) == 6  # the validation is the MCP one


def test_the_mcp_server_offers_the_tools_and_forwards_the_policy(tmp_path):
    cfg.save_config(CONFIG)

    async def scenario():
        async with Client(server_params(tmp_path)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools if t.name.startswith("jellytimer_")}
            assert len(tools) == 12 and all(len(t.description) <= 1000 for t in tools.values())
            assert tools["jellytimer_list"].annotations.read_only_hint is True
            assert tools["jellytimer_timer"].annotations.read_only_hint is False
            assert "confirm=true" in tools["jellytimer_alarm"].description
            status = await client.call_tool("reefkit_status", {})
            assert status.structured_content["connectors"]["jellytimer"] == "available"

            started = await client.call_tool("jellytimer_timer", {"action": "start", "id": "t1"})
            assert not started.is_error and started.structured_content["op"] == "timer.start"
            asked = await client.call_tool("jellytimer_program", {"action": "delete", "id": "p1"})
            assert not asked.is_error and asked.structured_content["needs_confirmation"] is True
            bad = await client.call_tool("jellytimer_timer", {"action": "create"})
            assert bad.is_error and payload(bad)["error"]["code"] == "invalid_input"

    run(scenario())
