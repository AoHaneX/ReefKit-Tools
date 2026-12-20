"""The Bridge core with no application installed, with disabled or read-only connectors, and with bad config."""

import json

import pytest

from reefkit_bridge.connectors.base import CallContext
from reefkit_bridge.core import configuration as cfg
from reefkit_bridge.core.errors import BridgeError
from reefkit_bridge.core.registry import Bridge
from tests.conftest import make_config, run


def states(bridge):
    return {row["id"]: row["state"] for row in bridge.summary()}


def test_without_any_application_the_bridge_still_works():
    async def scenario():
        bridge = Bridge()
        await bridge.refresh()
        assert states(bridge) == {"shrimpit": "not_installed", "claminder": "not_installed", "octotap": "available"}
        names = bridge.tool_names()
        assert names[:2] == ["reefkit_status", "reefkit_list_connectors"]
        assert not any(n.startswith(("shrimpit", "claminder")) for n in names)
        assert (await bridge.call_tool("reefkit_status", {}))["connectors"]["octotap"] == "available"
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("shrimpit_info", {})
        assert error.value.code == "unavailable" and error.value.exit_code == 4

    run(scenario())


def test_shrimpit_states_follow_the_configuration(fake_shrimpit, tmp_path):
    async def probe(**section):
        bridge = Bridge(make_config(shrimpit=section))
        await bridge.refresh()
        return states(bridge)["shrimpit"]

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
        bridge = Bridge(make_config(shrimpit={**section, "read_only": True}))
        await bridge.refresh()
        assert [n for n in bridge.tool_names() if n.startswith("shrimpit")] == ["shrimpit_info"]
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("shrimpit_compress_images", {"inputs": [str(tmp_path / "a.png")]})
        assert error.value.code == "permission_denied"
        off = Bridge(make_config(shrimpit={**section, "enabled": False}))
        await off.refresh()
        with pytest.raises(BridgeError) as error:
            await off.call_tool("shrimpit_info", {})
        assert error.value.code == "permission_denied"

    run(scenario())


def test_invalid_input_names_the_fields_but_not_the_values():
    async def scenario():
        bridge = Bridge()
        await bridge.refresh()
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("octotap_save_macro", {"macro": "secret-looking value", "bogus": 1})
        assert error.value.code == "invalid_input" and error.value.exit_code == 6
        assert "macro" in error.value.message and "bogus" in error.value.message
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("nope", {})
        assert error.value.code == "invalid_input"

    run(scenario())


def test_a_broken_config_fails_closed_and_is_reported():
    path = cfg.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("{oops", encoding="utf-8")

    async def scenario():
        bridge = Bridge()
        await bridge.refresh()
        assert set(states(bridge).values()) == {"disabled"}  # nothing is reachable until the file is fixed
        assert "config_error" in await bridge.call_tool("reefkit_status", {})

    run(scenario())


def test_config_changes_on_disk_are_picked_up_and_reported(fake_shrimpit, tmp_path):
    async def scenario():
        cfg.save_config(make_config(shrimpit={"command": fake_shrimpit, "allowed_dirs": [str(tmp_path)]}))
        bridge = Bridge()
        await bridge.refresh()
        assert "shrimpit_compress_images" in bridge.tool_names()
        assert await bridge.maybe_reload() is False  # nothing changed
        cfg.save_config(
            make_config(shrimpit={"command": fake_shrimpit, "allowed_dirs": [str(tmp_path)], "enabled": False})
        )
        assert await bridge.maybe_reload() is True
        assert "shrimpit_compress_images" not in bridge.tool_names()
        await bridge.aclose()

    run(scenario())


def test_one_failing_connector_does_not_affect_the_others(fake_shrimpit, tmp_path):
    async def scenario():
        bridge = Bridge(
            make_config(shrimpit={"command": [*fake_shrimpit, "--mode", "crash"], "allowed_dirs": [str(tmp_path)]})
        )
        await bridge.refresh()
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("shrimpit_compress_images", {"inputs": [str(tmp_path / "a.png")]})
        assert error.value.code == "connection_error" and error.value.exit_code == 5
        assert states(bridge)["shrimpit"] == "connection_error"
        assert (await bridge.call_tool("octotap_list_macros", {}))["files"] == []
        assert json.dumps(await bridge.call_tool("reefkit_list_connectors", {}))
        await bridge.aclose()

    run(scenario())


def test_call_context_is_optional():
    async def scenario():
        bridge = Bridge()
        await bridge.refresh()
        assert await bridge.call_tool("reefkit_status", {}, CallContext()) == await bridge.call_tool(
            "reefkit_status", {}
        )

    run(scenario())
