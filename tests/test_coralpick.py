"""The CoralPick connector against a stand-in: detection, permissions, folders and errors."""

import json
import sys

import pytest

from reefkit_tools.cli import main
from reefkit_tools.connectors.base import CallContext
from reefkit_tools.core import configuration as cfg
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from tests.conftest import FAKES, make_config, run

FAKE = [sys.executable, str(FAKES / "fake_coralpick.py")]


def call(config, tool, arguments, context=None):
    async def scenario():
        hub = Hub(config)
        await hub.refresh()
        return await hub.call_tool(tool, arguments, context)

    return run(scenario())


def row(config):
    async def scenario():
        hub = Hub(config)
        await hub.refresh()
        return next(r for r in hub.summary() if r["id"] == "coralpick")

    return run(scenario())


def installed(home, version=None):
    """A CoralPick recorded by the launcher; ``version`` adds the marker of the assistant interface."""
    folder = home / "launcher" / "coralpick"
    folder.mkdir(parents=True)
    exe = folder / "CoralPick.exe"
    exe.write_bytes(b"not a program: the probe must not run it")
    state = {"installs": {"coralpick": {"executable": str(exe)}}}
    (home / "launcher" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    if version:
        marker = folder / "_internal" / "coralpick" / "assets" / "agent.json"
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({"api": 1, "version": version}), encoding="utf-8")


@pytest.mark.parametrize(
    ("version", "state"), [(None, "incompatible"), ("1.1.0", "available"), ("2.0.0", "incompatible")]
)
def test_detection_never_runs_an_application_to_probe_it(isolated_home, version, state):
    installed(isolated_home, version)
    assert row(make_config())["state"] == state


def test_absent_application():
    assert row(make_config())["state"] == "not_installed"
    with pytest.raises(ToolsError) as error:
        call(make_config(), "coralpick_get_state", {})
    assert error.value.code == "unavailable"


def test_arguments_reach_coralpick_and_dry_run_is_passed_on():
    config = make_config(coralpick={"command": FAKE})
    sent = call(config, "coralpick_save_palette", {"name": "Mer", "colors": ["#000000"]}, CallContext(dry_run=True))
    assert sent == {"api": 1, "op": "save_palette", "dry_run": True,
                    "args": {"name": "Mer", "colors": ["#000000"], "confirm": False}}  # fmt: skip


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("coralpick_save_palette", {"name": "x", "colors": ["#000000"] * 11}),
        ("coralpick_save_palette", {"name": "x", "colors": ["red"]}),
        ("coralpick_extract_colors", {"image": "C:/a.png", "count": 11}),
        ("coralpick_export_palette", {"format": "css"}),
        ("coralpick_get_state", {"extra": 1}),
    ],
)
def test_invalid_arguments_are_refused_before_coralpick(tool, arguments):
    with pytest.raises(ToolsError) as error:
        call(make_config(coralpick={"command": FAKE}), tool, arguments)
    assert error.value.code == "invalid_input"


def test_paths_must_be_in_an_allowed_folder(tmp_path):
    allowed, other = tmp_path / "art", tmp_path / "other"
    allowed.mkdir()
    other.mkdir()
    config = make_config(coralpick={"command": FAKE}, shrimpit={"allowed_dirs": [str(allowed)]})
    sent = call(config, "coralpick_extract_colors", {"image": str(allowed / "a.png")})
    assert sent["args"]["image"] == str((allowed / "a.png").resolve())
    for tool, arguments in (
        ("coralpick_extract_colors", {"image": str(other / "a.png")}),
        ("coralpick_extract_colors", {"image": str(allowed / ".." / "other" / "a.png")}),
        ("coralpick_export_palette", {"format": "css", "name": "Mer", "output_path": str(other / "a.css")}),
    ):
        with pytest.raises(ToolsError) as error:
            call(config, tool, arguments)
        assert error.value.code == "permission_denied"
    one_off = CallContext(extra_dirs=(str(other),))  # `--allow-dir`, given by a human on the command line
    assert call(config, "coralpick_extract_colors", {"image": str(other / "a.png")}, one_off)["op"] == "extract"


def test_read_only_blocks_every_write(tmp_path):
    config = make_config(coralpick={"command": FAKE, "read_only": True}, shrimpit={"allowed_dirs": [str(tmp_path)]})
    for tool, arguments in (
        ("coralpick_save_palette", {"name": "Mer", "colors": ["#000000"]}),
        ("coralpick_add_favorite", {}),
        ("coralpick_load_palette", {"name": "Mer"}),
        ("coralpick_export_palette", {"format": "txt", "name": "Mer"}),
        ("coralpick_extract_colors", {"image": str(tmp_path / "a.png"), "save_as": "Mer"}),
    ):
        with pytest.raises(ToolsError) as error:
            call(config, tool, arguments)
        assert error.value.code == "permission_denied", tool
    assert call(config, "coralpick_get_state", {})["op"] == "state"


@pytest.mark.parametrize(("name", "code"), [("missing", "invalid_input"), ("silent", "connection_error")])
def test_errors_keep_a_stable_code(name, code):
    with pytest.raises(ToolsError) as error:
        call(make_config(coralpick={"command": FAKE}), "coralpick_get_palette", {"name": name})
    assert error.value.code == code


def test_cli_builds_the_same_calls(tmp_path, capsys):
    cfg.save_config(make_config(coralpick={"command": FAKE}))
    assert main(["coralpick", "export", "css", "--name", "Mer", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["args"] == {"format": "css", "name": "Mer", "confirm": False}
    assert main(["coralpick", "palette", "save", "Mer", "#000000", "#FFFFFF", "--confirm", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["args"]["confirm"] is True


def test_claminder_is_only_listed_where_it_is_installed(capsys):
    assert main(["connectors", "list", "--json"]) == 0
    assert "claminder" not in [r["id"] for r in json.loads(capsys.readouterr().out)]
    with pytest.raises(SystemExit):
        main(["--help"])
    listed = [
        line.split()[0] for line in capsys.readouterr().out.splitlines() if line.startswith("    ") and line.strip()
    ]
    assert "coralpick" in listed and "claminder" not in listed
