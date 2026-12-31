"""ReefKit Tools as a real MCP server: a separate process, a real stdio session, a standard client."""

import asyncio
import json
import os
import sys

import mcp_types as types
import pytest
from mcp import Client, StdioServerParameters

from reefkit_tools import __version__
from reefkit_tools.cli import main
from reefkit_tools.core import configuration as cfg
from tests.conftest import make_config, process_alive, run


def server_params(tmp_path) -> StdioServerParameters:
    env = {"REEFKIT_TOOLS_HOME": str(tmp_path / "hub"), "REEFKIT_HOME": str(tmp_path / "launcher"),
           "LOCALAPPDATA": str(tmp_path / "local"), "PYTHONIOENCODING": "utf-8"}  # fmt: skip
    exe = os.environ.get("REEFKIT_TOOLS_EXE")  # set it to run this whole file against the compiled executable
    if exe:
        return StdioServerParameters(command=exe, args=["mcp"], env=env)
    return StdioServerParameters(command=sys.executable, args=["-m", "reefkit_tools", "mcp"], env=env)


def payload(result) -> dict:
    return json.loads(result.content[0].text)


def configure(fake_shrimpit, tmp_path, **shrimpit):
    folder = tmp_path / "pictures"
    folder.mkdir(exist_ok=True)
    cfg.save_config(make_config(shrimpit={"command": fake_shrimpit, "allowed_dirs": [str(folder)], **shrimpit}))
    return folder


def test_discovery_schemas_results_and_errors_over_a_real_stdio_session(fake_shrimpit, tmp_path):
    folder = configure(fake_shrimpit, tmp_path)

    async def scenario():
        async with Client(server_params(tmp_path)) as client:
            assert client.server_info.name == "reefkit-tools" and client.server_info.version == __version__
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert set(tools) == {
                "reefkit_status",
                "reefkit_list_connectors",
                "shrimpit_info",
                "shrimpit_compress_images",
                "shrimpit_convert_images",
                "shrimpit_resize_images",
                "shrimpit_upscale_images",
                "octotap_list_macros",
                "octotap_get_macro",
                "octotap_validate_macro",
                "octotap_save_macro",
                "octotap_duplicate_macro",
                "octotap_export_macros",
            }  # fmt: skip  -- Claminder is absent: not installed, so its tools are not offered
            compress = tools["shrimpit_compress_images"]
            assert compress.input_schema["required"] == ["inputs"]
            assert compress.input_schema["properties"]["quality"]["maximum"] == 95
            assert "title" not in compress.input_schema  # schema noise is stripped to save tokens
            assert tools["shrimpit_info"].annotations.read_only_hint is True
            assert tools["octotap_save_macro"].annotations.read_only_hint is False
            assert all(len(t.description) <= 1000 for t in tools.values())

            status = await client.call_tool("reefkit_status", {})
            assert status.structured_content["connectors"] == {
                "shrimpit": "available", "octotap": "available", "coralpick": "not_installed",
                "mantalayers": "not_installed", "sardiping": "not_installed",
                "jellytimer": "not_installed"}  # fmt: skip

            source = str(folder / "a.png")
            done = await client.call_tool("shrimpit_compress_images", {"inputs": [source], "quality": 70})
            assert not done.is_error and done.structured_content["results"][0]["output"] == source + "-min"

            refused = await client.call_tool("shrimpit_compress_images", {"inputs": [str(tmp_path / "x.png")]})
            assert refused.is_error and payload(refused)["error"]["code"] == "permission_denied"
            bad = await client.call_tool("shrimpit_compress_images", {"inputs": []})
            assert bad.is_error and payload(bad)["error"]["code"] == "invalid_input"
            absent = await client.call_tool("claminder_search_tasks", {})  # known, but the app is not installed
            assert absent.is_error and payload(absent)["error"]["code"] == "unavailable"
            unknown = await client.call_tool("no_such_tool", {})
            assert unknown.is_error and payload(unknown)["error"]["code"] == "invalid_input"

    run(scenario())


def test_cli_and_mcp_return_the_same_result(fake_shrimpit, tmp_path, capsys):
    folder = configure(fake_shrimpit, tmp_path)
    source = str(folder / "a.png")

    async def over_mcp():
        async with Client(server_params(tmp_path)) as client:
            return (
                await client.call_tool("shrimpit_convert_images", {"inputs": [source], "output_format": "webp"})
            ).structured_content

    via_mcp = run(over_mcp())
    assert main(["--json", "shrimpit", "convert", source, "--format", "webp"]) == 0
    assert json.loads(capsys.readouterr().out) == via_mcp

    async def octotap_over_mcp():
        async with Client(server_params(tmp_path)) as client:
            return (await client.call_tool("octotap_list_macros", {})).structured_content

    assert main(["--json", "octotap", "macros", "list"]) == 0
    assert json.loads(capsys.readouterr().out) == run(octotap_over_mcp())


def test_a_child_writing_garbage_on_stdout_cannot_corrupt_the_tools_stream(fake_shrimpit, tmp_path):
    folder = configure([*fake_shrimpit, "--mode", "noisy"], tmp_path)

    async def scenario():
        async with Client(server_params(tmp_path)) as client:
            result = await client.call_tool("shrimpit_compress_images", {"inputs": [str(folder / "a.png")]})
            assert not result.is_error or payload(result)["error"]["code"] == "connection_error"
            assert not (await client.call_tool("reefkit_status", {})).is_error  # ReefKit Tools itself is unharmed

    run(scenario())


@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_tools_change_when_the_configuration_changes(fake_shrimpit, tmp_path, mode):
    configure(fake_shrimpit, tmp_path)
    notifications = []

    async def handler(message):
        if isinstance(message, types.ToolListChangedNotification):
            notifications.append(message)

    async def scenario():
        async with Client(server_params(tmp_path), message_handler=handler, mode=mode) as client:
            if mode == "legacy":  # handshake-era clients are told; newer ones simply list again
                assert client.server_capabilities.tools.list_changed is True
            assert "shrimpit_compress_images" in {t.name for t in (await client.list_tools()).tools}
            configure(fake_shrimpit, tmp_path, enabled=False)
            await client.call_tool("reefkit_status", {})  # any request notices the new file
            for _ in range(50):
                if notifications or mode != "legacy":
                    break
                await asyncio.sleep(0.1)
            assert notifications or mode != "legacy", "the client was not told that the tool list changed"
            assert "shrimpit_compress_images" not in {t.name for t in (await client.list_tools()).tools}
            # a stale client calling a hidden tool is refused, not obeyed
            stale = await client.call_tool("shrimpit_compress_images", {"inputs": [str(tmp_path / "x.png")]})
            assert stale.is_error and payload(stale)["error"]["code"] == "permission_denied"
            refreshed = await client.call_tool("reefkit_status", {"refresh": True})
            assert refreshed.structured_content["connectors"]["shrimpit"] == "disabled"

    run(scenario())


def test_ending_the_session_stops_the_children(fake_shrimpit, tmp_path):
    pidfile = tmp_path / "pid.txt"
    folder = configure([*fake_shrimpit, "--pidfile", str(pidfile)], tmp_path)

    async def scenario():
        async with Client(server_params(tmp_path)) as client:
            await client.call_tool("shrimpit_compress_images", {"inputs": [str(folder / "a.png")]})
            pid = int(pidfile.read_text())
            assert process_alive(pid)
        for _ in range(100):  # ReefKit Tools sees stdin close, then stops its own children
            if not process_alive(pid):
                return
            await asyncio.sleep(0.1)
        pytest.fail("the Shrimp'It child process outlived the MCP session")

    run(scenario())
