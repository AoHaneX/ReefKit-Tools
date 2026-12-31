"""End to end against the real JellyTimer (sibling checkout), with a temporary profile and no sound at all.

JellyTimer runs headless (``QT_QPA_PLATFORM=offscreen``, ``JELLYTIMER_NO_AUDIO=1``) in a temporary data folder and
is started by the requests themselves, like a closed application would be. ``JELLYTIMER_SOURCE`` and
``JELLYTIMER_PYTHON`` point to another checkout or interpreter.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import wave
from pathlib import Path

import pytest
from mcp import Client

from reefkit_tools.cli import main
from reefkit_tools.core import configuration as cfg
from tests.conftest import make_config, process_alive, run
from tests.test_mcp_session import server_params

ROOT = Path(os.environ.get("JELLYTIMER_SOURCE") or Path(__file__).resolve().parents[3] / "apps" / "JellyTimer")
PYTHON = Path(os.environ.get("JELLYTIMER_PYTHON") or ROOT / ".venv" / "Scripts" / "python.exe")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (PYTHON.exists() and (ROOT / "src" / "jellytimer" / "agent.py").exists()),
        reason="JellyTimer checkout with its assistant interface not found",
    ),
]


def jellytimer_env(data: Path) -> dict[str, str]:
    return {
        "PYTHONPATH": str(ROOT / "src"),
        "JELLYTIMER_DATA_DIR": str(data),
        "QT_QPA_PLATFORM": "offscreen",
        "JELLYTIMER_NO_AUDIO": "1",
    }


def app_pid(data: Path) -> int | None:
    """The pid of the JellyTimer that serves ``data``, asked the way the connector asks (never starting it)."""
    request, response = data.parent / "pid-request.json", data.parent / "pid-response.json"
    request.write_text(json.dumps({"api": 1, "op": "app.status", "args": {}, "start_app": False}), encoding="utf-8")
    env = {**os.environ, **jellytimer_env(data)}
    subprocess.run(
        [str(PYTHON), "-m", "jellytimer", "--api", str(request), str(response)], env=env, timeout=60, check=True
    )  # noqa: S603
    return json.loads(response.read_text(encoding="utf-8"))["result"].get("pid")


def tone(path: Path) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(22050)
        out.writeframes(b"\x00\x10" * 6000)


@pytest.fixture
def studio(tmp_path, monkeypatch):
    """A temporary JellyTimer profile (the application is closed), an allowed audio folder and an output folder."""
    data = tmp_path / "jellytimer-data"
    audio, out = tmp_path / "audio", tmp_path / "out"
    for folder in (audio, out):
        folder.mkdir()
    tone(audio / "ding.wav")
    for name, value in jellytimer_env(data).items():
        monkeypatch.setenv(name, value)
    cfg.save_config(
        make_config(
            jellytimer={"command": [str(PYTHON), "-m", "jellytimer"]},
            shrimpit={"allowed_dirs": [str(audio), str(out)]},
        )
    )
    yield data, audio, out
    pid = app_pid(data)
    if pid:
        os.kill(pid, signal.SIGTERM)  # the application outlives the requests: this test ends it


def session(tmp_path, data):
    params = server_params(tmp_path)
    params.env.update(jellytimer_env(data))
    return Client(params)


async def tool(client, name, arguments, error=None):
    result = await client.call_tool(name, arguments)
    if error:
        assert result.is_error, result.content[0].text
        body = json.loads(result.content[0].text)["error"]
        assert body["code"] == error, body
        return body["message"]
    assert not result.is_error, result.content[0].text
    return result.structured_content


def test_a_closed_application_is_started_by_a_request_and_outlives_the_connection(studio, tmp_path, capsys):
    data, _, _ = studio

    async def first_connection():
        async with session(tmp_path, data) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            assert {"jellytimer_timer", "jellytimer_list", "jellytimer_status"} <= tools

            closed = await tool(client, "jellytimer_status", {})
            assert closed["running"] is False and closed["can_start_app"] is True
            assert (await tool(client, "jellytimer_status", {}))["running"] is False  # asking never starts it

            made = await tool(client, "jellytimer_timer", {"action": "create", "seconds": 120, "name": "Thé"})
            assert made["app_started"] is True and made["created"] is True
            assert made["timer"]["state"] == "running" and made["timer"]["popup"]["open"] is True
            assert made["timer"]["remaining_s"] <= 120 and made["timer"]["ends_at"]
            return made["timer"]["id"]

    timer_id = run(first_connection())
    assert process_alive(app_pid(data))  # the assistant is gone, the timer is still counting down

    async def second_connection():
        async with session(tmp_path, data) as client:
            found = await tool(client, "jellytimer_list", {"kind": "timers", "id": "Thé"})
            assert found["timer"]["id"] == timer_id and found["timer"]["state"] == "running"
            assert "app_started" not in found  # nothing was started again
            paused = await tool(client, "jellytimer_timer", {"action": "pause", "id": timer_id})
            assert paused["timer"]["state"] == "paused"

    run(second_connection())

    assert main(["jellytimer", "list", "timers", "--json"]) == 0  # the CLI sees what MCP did
    listed = json.loads(capsys.readouterr().out)
    assert [(t["id"], t["state"]) for t in listed["timers"]] == [(timer_id, "paused")]


def test_the_whole_surface_through_a_real_mcp_session(studio, tmp_path):
    data, audio, out = studio

    async def scenario():
        async with session(tmp_path, data) as client:

            async def call(name, arguments, error=None):
                return await tool(client, name, arguments, error)

            # sounds: a personal one, from an allowed folder only
            outside = tmp_path / "elsewhere.wav"
            tone(outside)
            await call("jellytimer_sound", {"action": "import", "path": str(outside)}, "permission_denied")
            await call("jellytimer_sound", {"action": "import", "path": "ding.wav"}, "invalid_input")
            imported = await call(
                "jellytimer_sound",
                {"action": "import", "path": str(audio / "ding.wav"), "name": "Ding perso", "category": "Perso"},
            )
            assert imported["sound"]["name"] == "Ding perso" and imported["sound"]["builtin"] is False
            assert (await call("jellytimer_list", {"kind": "sounds", "query": "perso"}))["total"] == 1

            made = await call(
                "jellytimer_timer", {"action": "create", "seconds": 90, "sound": "Ding perso", "start": False}
            )
            assert made["timer"]["state"] == "idle" and made["timer"]["sound"]["name"] == "Ding perso"
            assert made["timer"]["popup"]["open"] is True  # a start window is opened by default, even for a new timer
            unknown = await call(
                "jellytimer_timer", {"action": "create", "seconds": 10, "sound": "zzz"}, "invalid_input"
            )
            assert "available" in unknown  # the sounds that exist, to propose them
            ambiguous = await call(
                "jellytimer_timer", {"action": "create", "seconds": 10, "sound": "e"}, "invalid_input"
            )
            assert "candidates" in ambiguous

            # timers: control, with and without a window
            tid = made["timer"]["id"]
            started = await call("jellytimer_timer", {"action": "start", "id": tid, "show_popup": False})
            assert started["timer"]["state"] == "running" and started["timer"]["popup"]["open"] is True
            await call("jellytimer_timer", {"action": "popup", "id": tid, "show": False})
            hidden = await call("jellytimer_list", {"kind": "timers", "id": tid})
            assert hidden["timer"]["popup"]["open"] is False
            more = await call("jellytimer_timer", {"action": "add_time", "id": tid, "seconds": 30})
            assert more["timer"]["remaining_s"] > 100
            await call("jellytimer_timer", {"action": "pause", "id": tid})
            await call("jellytimer_timer", {"action": "pause", "id": "nope"}, "invalid_input")

            # alarms: created, changed, batched and deleted, asking only for the deletion
            alarm = await call(
                "jellytimer_alarm",
                {"action": "create", "name": "Réveil", "time": "07:30", "days": ["lundi", "mercredi"]},
            )
            assert alarm["alarm"]["repeat"] == "days" and alarm["alarm"]["next_occurrence"]
            aid = alarm["alarm"]["id"]
            moved = await call("jellytimer_alarm", {"action": "update", "id": aid, "time": "08:00"})  # no confirmation
            assert moved["alarm"]["time"] == "08:00"
            many = await call("jellytimer_alarm", {"action": "create_many", "alarms": [
                {"name": "A", "time": "06:00", "days": [0]}, {"name": "B", "time": "06:10", "days": [1]}]})  # fmt: skip
            assert many["created"] == 2
            assert (await call("jellytimer_list", {"kind": "occurrences", "days": 8}))["total"] >= 3
            asked = await call("jellytimer_alarm", {"action": "delete", "id": aid})
            assert asked["needs_confirmation"] is True
            assert (await call("jellytimer_list", {"kind": "alarms"}))["total"] == 3  # nothing was deleted
            assert (await call("jellytimer_alarm", {"action": "delete", "id": aid, "confirm": True}))["done"] is True
            assert (await call("jellytimer_list", {"kind": "alarms"}))["total"] == 2

            # stopwatch, Pomodoro, program
            await call("jellytimer_stopwatch", {"action": "start"})
            lap = await call("jellytimer_stopwatch", {"action": "lap"})
            assert lap["stopwatch"]["lap_count"] == 1
            await call("jellytimer_stopwatch", {"action": "stop"})
            saved = await call("jellytimer_export", {"source": "stopwatch", "output_path": str(out / "laps.csv")})
            assert saved["saved"] is True and (out / "laps.csv").read_text("utf-8-sig").strip()

            pomodoro = await call(
                "jellytimer_session",
                {"action": "start_pomodoro", "focus_min": 25, "short_min": 5, "cycles": 2, "goal": "thèse"},
            )
            sid = pomodoro["session"]["id"]
            assert pomodoro["session"]["type"] == "pomodoro" and pomodoro["session"]["goal"] == "thèse"
            assert pomodoro["session"]["phase"]["seconds"] == 25 * 60 and pomodoro["session"]["popup"]["open"] is True
            await call("jellytimer_session", {"action": "pause"})  # the only one running: no id needed
            assert (await call("jellytimer_list", {"kind": "sessions"}))["sessions"][0]["state"] == "paused"
            await call("jellytimer_session", {"action": "stop", "id": sid})

            program = await call("jellytimer_program", {"action": "create", "name": "Étirements", "phases": [
                {"label": "Haut", "seconds": 60}, {"label": "Bas", "seconds": 90}], "repeat": 2})  # fmt: skip
            assert program["program"]["total_s"] == 300
            asked = await call("jellytimer_program", {"action": "delete", "id": "Étirements"})
            assert asked["needs_confirmation"] is True
            temporary = await call(
                "jellytimer_session", {"action": "start_program", "phases": [{"seconds": 30}, {"seconds": 30}]}
            )
            assert temporary["type"] == "sequence"
            await call("jellytimer_session", {"action": "stop"})
            programs = await call("jellytimer_list", {"kind": "programs", "query": "temp"})
            assert programs["total"] == 0  # a temporary program never pollutes the library

            # settings and history
            await call("jellytimer_settings", {"master_volume": 33})
            assert (await call("jellytimer_status", {}))["settings"]["master_volume"] == 33
            await call("jellytimer_settings", {"assistant_api": False}, "invalid_input")
            stats = await call("jellytimer_stats", {"days": 7})
            assert "focus_s" in stats
            exported = await call(
                "jellytimer_export", {"source": "history", "format": "json", "output_path": str(out / "history.json")}
            )
            assert isinstance(json.loads((out / "history.json").read_text("utf-8")), list) and exported["saved"] is True

            # sound deletion asks, then deletes
            sound_id = imported["sound"]["id"]
            asked = await call("jellytimer_sound", {"action": "delete", "id": sound_id})
            assert asked["needs_confirmation"] is True and "Ding perso" in asked["message"]
            gone = await call("jellytimer_sound", {"action": "delete", "id": sound_id, "confirm": True})
            assert gone["done"] is True
            assert (await call("jellytimer_list", {"kind": "sounds", "query": "perso"}))["total"] == 0
            return await call("jellytimer_status", {})

    status = run(scenario())
    assert status["running"] is True and status["engine"] == {"running": True, "audio": "ok"}
