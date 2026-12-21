import pytest

from reefkit_tools.connectors.base import CallContext
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from tests.conftest import make_config, process_alive, run


def hub_for(command, tmp_path, **extra):
    return Hub(make_config(shrimpit={"command": command, "allowed_dirs": [str(tmp_path)], **extra}))


def test_calls_are_forwarded_typed_validated_and_compacted(fake_shrimpit, tmp_path):
    async def scenario():
        hub = hub_for(fake_shrimpit, tmp_path)
        await hub.refresh()
        source = str(tmp_path / "a.png")
        result = await hub.call_tool("shrimpit_compress_images", {"inputs": [source], "quality": 70})
        assert result["succeeded"] == 1 and result["allowed"] == [str(tmp_path)]  # the child got the allowed folders
        assert "error" not in result["results"][0]  # null fields are dropped to save tokens
        converted = await hub.call_tool("shrimpit_convert_images", {"inputs": [source], "output_format": "jpg"})
        assert converted["results"][0]["format"] == "JPEG"  # aliases and case are normalised
        for bad in ({"inputs": []}, {"inputs": [source], "quality": 200}, {"inputs": [source], "nope": 1}):
            with pytest.raises(ToolsError) as error:
                await hub.call_tool("shrimpit_compress_images", bad)
            assert error.value.code == "invalid_input"
        await hub.aclose()

    run(scenario())


def test_paths_outside_the_allowed_folders_never_reach_the_child(fake_shrimpit, tmp_path):
    async def scenario():
        allowed = tmp_path / "allowed"
        allowed.mkdir()
        hub = hub_for([*fake_shrimpit, "--mode", "crash"], allowed)  # a call that reached the child would crash it
        await hub.refresh()
        for arguments in (
            {"inputs": [str(tmp_path / "secret.png")]},
            {"inputs": [str(allowed / ".." / "secret.png")]},
            {"inputs": [str(allowed / "a.png")], "output_dir": str(tmp_path)},
        ):
            with pytest.raises(ToolsError) as error:
                await hub.call_tool("shrimpit_compress_images", arguments)
            assert error.value.code == "permission_denied", arguments
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("shrimpit_compress_images", {"inputs": ["relative.png"]})
        assert error.value.code == "invalid_input"
        await hub.aclose()

    run(scenario())


def test_dry_run_checks_paths_but_calls_nothing(fake_shrimpit, tmp_path):
    async def scenario():
        hub = hub_for([*fake_shrimpit, "--mode", "crash"], tmp_path)
        await hub.refresh()
        (tmp_path / "real.png").write_bytes(b"x")
        plan = await hub.call_tool(
            "shrimpit_compress_images",
            {"inputs": [str(tmp_path / "real.png"), str(tmp_path / "ghost.png")]},
            CallContext(dry_run=True),
        )
        assert plan == {
            "dry_run": True,
            "tool": "shrimpit_compress_images",
            "inputs": 2,
            "missing": [str(tmp_path / "ghost.png")],
        }
        await hub.aclose()

    run(scenario())


def test_a_folder_allowed_for_one_command_only(fake_shrimpit, tmp_path):
    async def scenario():
        allowed, extra = tmp_path / "allowed", tmp_path / "extra"
        allowed.mkdir()
        extra.mkdir()
        hub = hub_for(fake_shrimpit, allowed)
        await hub.refresh()
        target = {"inputs": [str(extra / "a.png")]}
        with pytest.raises(ToolsError):
            await hub.call_tool("shrimpit_compress_images", target)
        result = await hub.call_tool("shrimpit_compress_images", target, CallContext(extra_dirs=(str(extra),)))
        assert str(extra) in result["allowed"]
        await hub.aclose()

    run(scenario())


def test_a_crashing_child_is_an_error_and_the_next_call_reconnects(fake_shrimpit, tmp_path):
    async def scenario():
        hub = hub_for(fake_shrimpit, tmp_path)
        await hub.refresh()
        source = {"inputs": [str(tmp_path / "a.png")]}
        assert (await hub.call_tool("shrimpit_compress_images", source))["succeeded"] == 1
        host = next(iter(hub.connectors["shrimpit"]._hosts.values()))
        await host._drop()  # same effect as the child dying between two calls
        assert (await hub.call_tool("shrimpit_compress_images", source))["succeeded"] == 1
        await hub.aclose()

    run(scenario())


def test_a_stuck_child_times_out_and_is_stopped(fake_shrimpit, tmp_path):
    async def scenario():
        pidfile = tmp_path / "pid.txt"
        hub = hub_for([*fake_shrimpit, "--mode", "slow", "--pidfile", str(pidfile)], tmp_path, timeout_s=1)
        await hub.refresh()
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("shrimpit_compress_images", {"inputs": [str(tmp_path / "a.png")]})
        assert error.value.code == "timeout"
        assert not process_alive(int(pidfile.read_text()))  # no orphan left behind

    run(scenario())


def test_closing_the_bridge_ends_the_child_process(fake_shrimpit, tmp_path):
    async def scenario():
        pidfile = tmp_path / "pid.txt"
        hub = hub_for([*fake_shrimpit, "--pidfile", str(pidfile)], tmp_path)
        await hub.refresh()
        await hub.call_tool("shrimpit_info", {})
        pid = int(pidfile.read_text())
        assert process_alive(pid)
        await hub.aclose()
        assert not process_alive(pid)

    run(scenario())


def test_deep_probe_checks_the_running_server_version(fake_shrimpit, tmp_path):
    async def scenario():
        hub = hub_for(fake_shrimpit, tmp_path)
        await hub.refresh(deep=True)
        row = next(r for r in hub.summary() if r["id"] == "shrimpit")
        assert row["state"] == "available" and row["version"] == "1.3.0"
        await hub.aclose()

    run(scenario())


def test_the_mcp_server_is_found_in_the_mcp_folder_of_a_launcher_install(tmp_path):
    import json

    from reefkit_tools.connectors.shrimpit import ShrimpitConnector
    from reefkit_tools.core.configuration import ShrimpitConfig

    app = tmp_path / "Apps" / "shrimpit" / "versions" / "1.4.0"
    (app / "mcp").mkdir(parents=True)
    (app / "ShrimpIt.exe").write_text("x")
    (app / "mcp" / "shrimpit-mcp.exe").write_text("x")
    launcher = tmp_path / "launcher"
    launcher.mkdir()
    (launcher / "state.json").write_text(
        json.dumps({"installs": {"shrimpit": {"executable": str(app / "ShrimpIt.exe")}}})
    )
    assert ShrimpitConnector(ShrimpitConfig()).command() == [str(app / "mcp" / "shrimpit-mcp.exe")]
    (app / "mcp" / "shrimpit-mcp.exe").unlink()
    assert ShrimpitConnector(ShrimpitConfig()).command() is None  # installed, but without the MCP server
