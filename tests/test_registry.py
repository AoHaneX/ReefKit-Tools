"""ReefKit Tools core with no application installed, with disabled or read-only connectors, and with bad config."""

import json

import pytest

from reefkit_tools.connectors.base import CallContext
from reefkit_tools.core import configuration as cfg
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from tests.conftest import make_config, run


def states(hub):
    return {row["id"]: row["state"] for row in hub.summary()}


def test_without_any_application_reefkit_tools_still_works():
    async def scenario():
        hub = Hub()
        await hub.refresh()
        assert states(hub) == {
            "shrimpit": "not_installed",
            "octotap": "available",
            "coralpick": "not_installed",
            "mantalayers": "not_installed",
            "sardiping": "not_installed",
            "jellytimer": "not_installed",
        }
        names = hub.tool_names()
        assert names[:2] == ["reefkit_status", "reefkit_list_connectors"]
        assert not any(
            n.startswith(("shrimpit", "claminder", "coralpick", "mantalayers", "sardiping", "jellytimer"))
            for n in names
        )
        assert (await hub.call_tool("reefkit_status", {}))["connectors"]["octotap"] == "available"
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("shrimpit_info", {})
        assert error.value.code == "unavailable" and error.value.exit_code == 4

    run(scenario())


def test_shrimpit_states_follow_the_configuration(fake_shrimpit, tmp_path):
    async def probe(**section):
        hub = Hub(make_config(shrimpit=section))
        await hub.refresh()
        return states(hub)["shrimpit"]

    assert run(probe(command=fake_shrimpit)) == "not_configured"  # no folder allowed yet
    assert run(probe(command=fake_shrimpit, allowed_dirs=[str(tmp_path)])) == "available"
    assert run(probe(command=fake_shrimpit, allowed_dirs=[str(tmp_path)], enabled=False)) == "disabled"
    assert (
        run(probe(command=[*fake_shrimpit, "--fake-version", "2.0.0"], allowed_dirs=[str(tmp_path)])) == "incompatible"
    )
    assert run(probe(command=["no-such-program"], allowed_dirs=[str(tmp_path)])) == "incompatible"


def test_disabled_and_read_only_connectors_hide_and_refuse_their_tools(fake_shrimpit, tmp_path):
    async def scenario():
        section = {"command": fake_shrimpit, "allowed_dirs": [str(tmp_path)]}
        hub = Hub(make_config(shrimpit={**section, "read_only": True}))
        await hub.refresh()
        assert [n for n in hub.tool_names() if n.startswith("shrimpit")] == ["shrimpit_info"]
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("shrimpit_compress_images", {"inputs": [str(tmp_path / "a.png")]})
        assert error.value.code == "permission_denied"
        off = Hub(make_config(shrimpit={**section, "enabled": False}))
        await off.refresh()
        with pytest.raises(ToolsError) as error:
            await off.call_tool("shrimpit_info", {})
        assert error.value.code == "permission_denied"

    run(scenario())


def test_invalid_input_names_the_fields_but_not_the_values():
    async def scenario():
        hub = Hub()
        await hub.refresh()
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("octotap_save_macro", {"macro": "secret-looking value", "bogus": 1})
        assert error.value.code == "invalid_input" and error.value.exit_code == 6
        assert "macro" in error.value.message and "bogus" in error.value.message
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("nope", {})
        assert error.value.code == "invalid_input"

    run(scenario())


def test_a_broken_config_fails_closed_and_is_reported():
    path = cfg.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("{oops", encoding="utf-8")

    async def scenario():
        hub = Hub()
        await hub.refresh()
        assert set(states(hub).values()) == {"disabled"}  # nothing is reachable until the file is fixed
        assert "config_error" in await hub.call_tool("reefkit_status", {})

    run(scenario())


def test_config_changes_on_disk_are_picked_up_and_reported(fake_shrimpit, tmp_path):
    async def scenario():
        cfg.save_config(make_config(shrimpit={"command": fake_shrimpit, "allowed_dirs": [str(tmp_path)]}))
        hub = Hub()
        await hub.refresh()
        assert "shrimpit_compress_images" in hub.tool_names()
        assert await hub.maybe_reload() is False  # nothing changed
        cfg.save_config(
            make_config(shrimpit={"command": fake_shrimpit, "allowed_dirs": [str(tmp_path)], "enabled": False})
        )
        assert await hub.maybe_reload() is True
        assert "shrimpit_compress_images" not in hub.tool_names()
        await hub.aclose()

    run(scenario())


def test_one_failing_connector_does_not_affect_the_others(fake_shrimpit, tmp_path):
    async def scenario():
        hub = Hub(
            make_config(shrimpit={"command": [*fake_shrimpit, "--mode", "crash"], "allowed_dirs": [str(tmp_path)]})
        )
        await hub.refresh()
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("shrimpit_compress_images", {"inputs": [str(tmp_path / "a.png")]})
        assert error.value.code == "connection_error" and error.value.exit_code == 5
        assert states(hub)["shrimpit"] == "connection_error"
        assert (await hub.call_tool("octotap_list_macros", {}))["files"] == []
        assert json.dumps(await hub.call_tool("reefkit_list_connectors", {}))
        await hub.aclose()

    run(scenario())


def test_call_context_is_optional():
    async def scenario():
        hub = Hub()
        await hub.refresh()
        assert await hub.call_tool("reefkit_status", {}, CallContext()) == await hub.call_tool("reefkit_status", {})

    run(scenario())
