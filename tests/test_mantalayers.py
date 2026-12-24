import base64
import json

import pytest

from reefkit_tools.connectors import mantalayers_catalog as catalog
from reefkit_tools.connectors.base import CallContext
from reefkit_tools.connectors.mantalayers import READ_KEYS, WRITE_KEYS
from reefkit_tools.core import discovery
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from reefkit_tools.core.results import WithImages
from tests.conftest import make_config, process_alive, run


def hub_for(command, folder, **extra):
    settings = {"command": command, "allowed_dirs": [str(folder)], "read_only": False, **extra}
    return Hub(make_config(mantalayers=settings))


def test_catalogue_matches_the_naming_and_permission_rules():
    names = [t["name"] for t in catalog.TOOLS]
    assert len(names) == len(set(names)) and all(n.startswith("mantalayers_") for n in names)
    assert {t["permission"] for t in catalog.TOOLS} == {"read", "write"}
    assert all(len(t["description"]) <= 1000 for t in catalog.TOOLS)


def test_every_path_field_of_the_schemas_is_checked_by_the_hub():
    """A path argument the hub does not know would reach the server unchecked: the lists must cover every x-path."""
    found: dict[str, set[str]] = {"read": set(), "write": set()}

    def walk(node, name=None):
        if isinstance(node, dict):
            if "x-path" in node and name:
                found[node["x-path"]].add(name)
            for key, value in node.items():
                walk(value, key if key not in ("properties", "items", "anyOf", "allOf", "$defs") else name)
        elif isinstance(node, list):
            for item in node:
                walk(item, name)

    for tool in catalog.TOOLS:
        for key, schema in tool["input_schema"].get("properties", {}).items():
            walk(schema, key)
    assert found["read"] <= READ_KEYS and found["write"] <= WRITE_KEYS
    assert found["read"] and found["write"]


def test_states_follow_installation_and_configuration(fake_mantalayers, tmp_path):
    async def scenario():
        hub = Hub(make_config())
        await hub.refresh()
        assert hub.status["mantalayers"].state == "not_installed" and "mantalayers_info" not in hub.tool_names()
        hub = Hub(make_config(mantalayers={"command": fake_mantalayers}))
        await hub.refresh()
        assert hub.status["mantalayers"].state == "not_configured"
        hub = hub_for([*fake_mantalayers, "--fake-version", "2.0.0"], tmp_path)
        await hub.refresh()
        assert hub.status["mantalayers"].state == "incompatible"
        hub = hub_for(fake_mantalayers, tmp_path)
        await hub.refresh()
        assert hub.status["mantalayers"].state == "available"
        assert "mantalayers_plan_changes" in hub.tool_names()
        hub = Hub(make_config(mantalayers={"enabled": False}))
        await hub.refresh()
        assert hub.status["mantalayers"].state == "disabled"

    run(scenario())


def test_deep_probe_checks_the_contract(fake_mantalayers, tmp_path):
    async def scenario():
        hub = hub_for(fake_mantalayers, tmp_path)
        await hub.refresh(deep=True)
        assert hub.status["mantalayers"].state == "available"
        await hub.aclose()
        hub = hub_for([*fake_mantalayers, "--fake-contract", "99"], tmp_path)
        await hub.refresh(deep=True)
        assert hub.status["mantalayers"].state == "incompatible"
        await hub.aclose()

    run(scenario())


def test_read_only_is_the_default_and_hides_every_write_tool(fake_mantalayers, tmp_path):
    async def scenario():
        hub = Hub(make_config(mantalayers={"command": fake_mantalayers, "allowed_dirs": [str(tmp_path)]}))
        await hub.refresh()
        exposed = set(hub.tool_names())
        writes = {t["name"] for t in catalog.TOOLS if t["permission"] == "write"}
        assert hub.config.connectors.mantalayers.read_only is True
        assert not exposed & writes and "mantalayers_plan_changes" in exposed
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("mantalayers_create_project", {"output": str(tmp_path / "a.manta"), "confirm": True})
        assert error.value.code == "permission_denied"
        result = await hub.call_tool("mantalayers_info", {})
        assert result["read_only"] is True  # the server itself was started read-only
        await hub.aclose()

    run(scenario())


def test_calls_forward_resolved_paths_at_any_depth(fake_mantalayers, tmp_path):
    async def scenario():
        hub = hub_for(fake_mantalayers, tmp_path)
        await hub.refresh()
        source = tmp_path / "p.manta"
        operations = [{"op": "add_image", "path": str(tmp_path / "a.png")}, {"op": "add_animation",
                      "paths": [str(tmp_path / "1.png"), str(tmp_path / "2.png")], "durations_ms": [50]}]  # fmt: skip
        result = await hub.call_tool("mantalayers_plan_changes", {"source": str(source), "operations": operations})
        assert result["allowed"] == [str(tmp_path)] and result["read_only"] is False
        assert result["arguments"]["operations"][1]["durations_ms"] == [50]
        await hub.aclose()

    run(scenario())


def test_paths_outside_the_allowed_folders_never_reach_the_child(fake_mantalayers, tmp_path):
    async def scenario():
        allowed = tmp_path / "allowed"
        allowed.mkdir()
        hub = hub_for([*fake_mantalayers, "--mode", "crash"], allowed)  # reaching the child would crash it
        await hub.refresh()
        outside = str(tmp_path / "secret.manta")
        escape = str(allowed / ".." / "secret.manta")
        cases = [
            ("mantalayers_inspect_project", {"source": outside}),
            ("mantalayers_inspect_project", {"source": escape}),
            ("mantalayers_plan_changes", {"source": str(allowed / "a.manta"),
                                          "operations": [{"op": "add_image", "path": str(tmp_path / "x.png")}]}),
            ("mantalayers_plan_changes", {"source": str(allowed / "a.manta"),
                                          "operations": [{"op": "add_animation", "paths": [str(tmp_path / "x.png")]}]}),
            ("mantalayers_create_project", {"output": outside, "confirm": True}),
            ("mantalayers_create_project", {"output": str(allowed / "ok.manta"), "template": outside}),
            ("mantalayers_export_layers", {"source": str(allowed / "a.manta"), "layers": ["x"], "output_dir": str(tmp_path)}),
        ]  # fmt: skip
        for tool, arguments in cases:
            with pytest.raises(ToolsError) as error:
                await hub.call_tool(tool, arguments)
            assert error.value.code == "permission_denied", (tool, arguments)
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("mantalayers_inspect_project", {"source": "relative.manta"})
        assert error.value.code == "invalid_input"
        await hub.aclose()

    run(scenario())


def test_unknown_and_missing_properties_are_refused_by_the_hub(fake_mantalayers, tmp_path):
    async def scenario():
        hub = hub_for([*fake_mantalayers, "--mode", "crash"], tmp_path)
        await hub.refresh()
        for arguments in ({}, {"source": str(tmp_path / "a.manta"), "surprise": 1}):
            with pytest.raises(ToolsError) as error:
                await hub.call_tool("mantalayers_inspect_project", arguments)
            assert error.value.code == "invalid_input"
        await hub.aclose()

    run(scenario())


def test_dry_run_never_confirms(fake_mantalayers, tmp_path):
    async def scenario():
        hub = hub_for(fake_mantalayers, tmp_path)
        await hub.refresh()
        arguments = {"output": str(tmp_path / "a.manta"), "confirm": True}
        result = await hub.call_tool("mantalayers_create_project", arguments, CallContext(dry_run=True))
        assert result["arguments"]["confirm"] is False and result["dry_run"] is True
        real = await hub.call_tool("mantalayers_create_project", arguments)
        assert real["arguments"]["confirm"] is True
        await hub.aclose()

    run(scenario())


def test_previews_keep_their_image_for_mcp_and_not_for_others(fake_mantalayers, tmp_path):
    async def scenario():
        hub = hub_for(fake_mantalayers, tmp_path)
        await hub.refresh()
        result = await hub.call_tool("mantalayers_render_preview", {"source": str(tmp_path / "a.manta")})
        assert isinstance(result, WithImages) and result.images[0][0] == "image/png"
        assert base64.b64decode(result.images[0][1]).startswith(b"\x89PNG")
        plain = await hub.call_tool("mantalayers_inspect_project", {"source": str(tmp_path / "a.manta")})
        assert isinstance(plain, dict)
        await hub.aclose()

    run(scenario())


def test_a_crashing_child_is_isolated_and_the_next_call_reconnects(fake_mantalayers, tmp_path):
    async def scenario():
        hub = hub_for(fake_mantalayers, tmp_path)
        await hub.refresh()
        request = {"source": str(tmp_path / "a.manta")}
        await hub.call_tool("mantalayers_inspect_project", request)
        host = next(iter(hub.connectors["mantalayers"]._hosts.values()))
        await host._drop()
        assert (await hub.call_tool("mantalayers_inspect_project", request))["tool"] == "mantalayers_inspect_project"
        crashing = hub_for([*fake_mantalayers, "--mode", "crash"], tmp_path)
        await crashing.refresh()
        with pytest.raises(ToolsError) as error:
            await crashing.call_tool("mantalayers_inspect_project", request)
        assert error.value.code in {"connection_error", "tool_error"}
        assert (await crashing.call_tool("reefkit_status", {}))["version"]  # the hub itself is fine
        await hub.aclose()
        await crashing.aclose()

    run(scenario())


def test_a_stuck_child_times_out_and_is_stopped(fake_mantalayers, tmp_path):
    async def scenario():
        pidfile = tmp_path / "pid.txt"
        hub = hub_for([*fake_mantalayers, "--mode", "slow", "--pidfile", str(pidfile)], tmp_path, timeout_s=1)
        await hub.refresh()
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("mantalayers_inspect_project", {"source": str(tmp_path / "a.manta")})
        assert error.value.code == "timeout"
        assert not process_alive(int(pidfile.read_text()))

    run(scenario())


def test_a_noisy_child_cannot_pollute_the_protocol(fake_mantalayers, tmp_path):
    async def scenario():
        hub = hub_for([*fake_mantalayers, "--mode", "noisy"], tmp_path)
        await hub.refresh()
        result = await hub.call_tool("mantalayers_inspect_project", {"source": str(tmp_path / "a.manta")})
        assert result["tool"] == "mantalayers_inspect_project"
        await hub.aclose()

    run(scenario())


def test_launcher_install_is_found_in_the_mcp_subfolder(tmp_path, monkeypatch):
    app = tmp_path / "launcher" / "apps" / "MantaLayers"
    (app / "mcp").mkdir(parents=True)
    (app / "MantaLayers.exe").write_bytes(b"")
    (app / "mcp" / "mantalayers-mcp.exe").write_bytes(b"")
    state = {"installs": {"manta-layers": {"executable": str(app / "MantaLayers.exe")}}}
    (tmp_path / "launcher").mkdir(exist_ok=True)
    (tmp_path / "launcher" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    assert discovery.launcher_install("manta-layers") is not None
    connector = Hub(make_config()).connectors["mantalayers"]
    assert connector.command() == [str(app / "mcp" / "mantalayers-mcp.exe")]
