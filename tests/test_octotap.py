import json
from pathlib import Path

import pytest

from reefkit_tools.connectors.base import CallContext
from reefkit_tools.connectors.octotap import macros
from reefkit_tools.core.configuration import tools_home
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from tests.conftest import make_config, run

SERIES = {
    "name": "Open then save",
    "actions": [
        {"kind": "key_combo", "keys": ["ctrl", "o"]},
        {"kind": "type_text", "text": "notes.txt"},
        {"kind": "key_press", "key": "enter"},
        {"kind": "wait", "duration_ms": 500},
    ],
    "target": {"mode": "app", "process": "notepad.exe"},
}


def workspace() -> Path:
    return tools_home() / "octotap" / "macros"


async def new_hub(**section):
    hub = Hub(make_config(octotap=section))
    await hub.refresh()
    return hub


def test_the_two_second_delay_request_validates_and_previews_without_writing():
    async def scenario():
        hub = await new_hub()
        checked = await hub.call_tool("octotap_validate_macro", {"macro": SERIES})
        assert checked["valid"] is True and checked["macros"][0]["actions"] == 4
        preview = await hub.call_tool("octotap_save_macro", {"macro": SERIES, "delay_between_actions_ms": 2000})
        assert preview["saved"] is False and preview["needs_confirmation"] is True
        file = preview["files"][0]
        assert file["between_actions"] == "2 s" and file["steps"][0] == "1. press ctrl+o"
        assert not workspace().exists()  # a preview creates nothing, not even the folder

    run(scenario())


def test_confirmed_save_writes_a_file_octotap_can_import():
    async def scenario():
        hub = await new_hub()
        saved = await hub.call_tool(
            "octotap_save_macro", {"macro": SERIES, "delay_between_actions_ms": 2000, "confirm": True}
        )
        assert saved["saved"] is True and saved["files"][0]["file"] == "open-then-save.octotap.json"
        document = json.loads((workspace() / "open-then-save.octotap.json").read_text(encoding="utf-8"))
        assert document["format"] == "octotap.macros" and document["version"] == 1
        macro = document["macros"][0]
        assert macro["interval"]["mode"] == "fixed" and macro["interval"]["ms"] == 2000
        assert macro["trigger"]["kind"] == "manual"
        assert [p.name for p in workspace().iterdir()] == ["open-then-save.octotap.json"]  # no temporary leftovers
        assert [f["macros"] for f in (await hub.call_tool("octotap_list_macros", {}))["files"]] == [["Open then save"]]
        got = await hub.call_tool("octotap_get_macro", {"file": "open-then-save"})
        assert got["macros"][0]["name"] == "Open then save"

    run(scenario())


def test_overwrite_needs_explicit_consent_and_dry_run_never_writes():
    async def scenario():
        hub = await new_hub()
        await hub.call_tool("octotap_save_macro", {"macro": SERIES, "confirm": True})
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("octotap_save_macro", {"macro": SERIES, "confirm": True})
        assert "overwrite" in error.value.message
        changed = {**SERIES, "description": "v2"}
        before = (workspace() / "open-then-save.octotap.json").read_text(encoding="utf-8")
        plan = await hub.call_tool(
            "octotap_save_macro", {"macro": changed, "overwrite": True, "confirm": True}, CallContext(dry_run=True)
        )
        assert plan["saved"] is False
        assert (workspace() / "open-then-save.octotap.json").read_text(encoding="utf-8") == before
        await hub.call_tool("octotap_save_macro", {"macro": changed, "overwrite": True, "confirm": True})
        assert "v2" in (workspace() / "open-then-save.octotap.json").read_text(encoding="utf-8")

    run(scenario())


@pytest.mark.parametrize(
    "macro, expected",
    [
        ({"name": "x", "actions": [{"kind": "launch_missiles"}]}, "unknown action kind"),
        ({"name": "x", "actions": [{"kind": "key_press", "key": "enter"}], "oops": 1}, "unknown field"),
        ({"name": "x", "actions": []}, "at least one action"),
        ({"name": "x", "actions": [{"kind": "wait", "duration_ms": 0}]}, "positive duration"),
        ({"name": "x", "actions": [{"kind": "key_combo", "keys": ["win", "r"]}]}, "Windows key"),
        ({"name": "x", "actions": [{"kind": "key_combo", "keys": ["alt", "f4"]}]}, "system shortcut"),
        ({"name": "x", "actions": [{"kind": "key_press", "key": "rwin"}]}, "Windows key"),
        ({"name": "x", "actions": [{"kind": "type_text", "text": "a" * 6000}]}, "exceeds"),
    ],
)
def test_invalid_or_dangerous_macros_are_reported_and_refused(macro, expected):
    async def scenario():
        hub = await new_hub()
        checked = await hub.call_tool("octotap_validate_macro", {"macro": macro})
        assert checked["valid"] is False and expected in " ".join(checked["macros"][0]["problems"])
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("octotap_save_macro", {"macro": macro, "confirm": True})
        assert error.value.code == "invalid_input"
        assert not workspace().exists()

    run(scenario())


def test_hotkeys_are_never_activated_by_a_generated_file():
    async def scenario():
        hub = await new_hub()
        macro = {**SERIES, "trigger": {"kind": "hotkey", "hotkey": "Ctrl+Alt+F9"}, "stop": {"until_release": True}}
        checked = await hub.call_tool("octotap_validate_macro", {"macro": macro})
        assert any("reset to manual" in w for w in checked["macros"][0]["warnings"])
        await hub.call_tool("octotap_save_macro", {"macro": macro, "confirm": True})
        saved = json.loads((workspace() / "open-then-save.octotap.json").read_text(encoding="utf-8"))["macros"][0]
        assert saved["trigger"] == {"kind": "manual", "hotkey": "", "delay_ms": 0.0}

    run(scenario())


def test_warnings_flag_active_window_targets_and_runs_without_end():
    async def scenario():
        hub = await new_hub()
        macro = {"name": "loop", "actions": [{"kind": "mouse_click"}], "stop": {}}
        warnings = (await hub.call_tool("octotap_validate_macro", {"macro": macro}))["macros"][0]["warnings"]
        assert any("active window" in w for w in warnings) and any("No stop condition" in w for w in warnings)

    run(scenario())


@pytest.mark.parametrize("name", ["../escape", "a/b", "a\\b", "", ".hidden", "x" * 200, "con:"])
def test_file_names_cannot_leave_the_workspace(name):
    async def scenario():
        hub = await new_hub()
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("octotap_get_macro", {"file": name})
        assert error.value.code == "invalid_input"
        with pytest.raises(ToolsError):
            await hub.call_tool("octotap_save_macro", {"macro": SERIES, "file": name, "confirm": True})

    run(scenario())


def test_duplicate_and_export():
    async def scenario():
        hub = await new_hub()
        await hub.call_tool("octotap_save_macro", {"macro": SERIES, "confirm": True})
        preview = await hub.call_tool("octotap_duplicate_macro", {"file": "open-then-save", "new_name": "Copy"})
        assert preview["saved"] is False
        await hub.call_tool("octotap_duplicate_macro", {"file": "open-then-save", "new_name": "Copy", "confirm": True})
        names = sorted(p.name for p in workspace().glob("*.octotap.json"))
        assert names == ["copy.octotap.json", "open-then-save.octotap.json"]
        await hub.call_tool("octotap_export_macros", {"file": "bundle", "confirm": True})
        bundle = json.loads((workspace() / "exports" / "bundle.octotap.json").read_text(encoding="utf-8"))
        assert [m["name"] for m in bundle["macros"]] == ["Copy", "Open then save"]
        assert len({m["id"] for m in bundle["macros"]}) == 2
        with pytest.raises(ToolsError):
            await hub.call_tool("octotap_export_macros", {"file": "bundle", "confirm": True})  # never overwrites

    run(scenario())


def test_a_file_with_several_macros_is_not_silently_duplicated():
    async def scenario():
        hub = await new_hub()
        export = {"format": "octotap.macros", "version": 1, "macros": [SERIES, {**SERIES, "name": "Second"}]}
        workspace().mkdir(parents=True)
        (workspace() / "multi.octotap.json").write_text(json.dumps(export), encoding="utf-8")
        with pytest.raises(ToolsError, match="2 macros"):
            await hub.call_tool("octotap_duplicate_macro", {"file": "multi", "new_name": "Copy", "confirm": True})
        assert not (workspace() / "copy.octotap.json").exists()

    run(scenario())


def test_importing_an_export_document_and_rejecting_foreign_ones():
    async def scenario():
        hub = await new_hub()
        export = {"format": "octotap.macros", "version": 1, "macros": [SERIES, {**SERIES, "name": "Second"}]}
        saved = await hub.call_tool("octotap_save_macro", {"macro": export, "confirm": True})
        assert [f["file"] for f in saved["files"]] == ["open-then-save.octotap.json", "second.octotap.json"]
        for bad in (
            {"format": "other", "version": 1, "macros": [SERIES]},
            {"format": "octotap.macros", "version": 2, "macros": [SERIES]},
        ):
            with pytest.raises(ToolsError):
                await hub.call_tool("octotap_save_macro", {"macro": bad, "confirm": True})

    run(scenario())


def test_read_only_hides_every_write_tool():
    async def scenario():
        hub = await new_hub(read_only=True)
        names = [n for n in hub.tool_names() if n.startswith("octotap")]
        assert names == ["octotap_list_macros", "octotap_get_macro", "octotap_validate_macro"]
        with pytest.raises(ToolsError) as error:
            await hub.call_tool("octotap_save_macro", {"macro": SERIES, "confirm": True})
        assert error.value.code == "permission_denied"

    run(scenario())


def test_the_workspace_can_be_moved(tmp_path):
    async def scenario():
        target = tmp_path / "my macros"
        hub = await new_hub(workspace=str(target))
        await hub.call_tool("octotap_save_macro", {"macro": SERIES, "confirm": True})
        assert (target / "open-then-save.octotap.json").exists()
        relative = await new_hub(workspace="relative/path")
        assert next(r for r in relative.summary() if r["id"] == "octotap")["state"] == "not_configured"

    run(scenario())


def test_document_parsing_edge_cases():
    with pytest.raises(ToolsError):
        macros.read_text("not json")
    with pytest.raises(ToolsError):
        macros.read_text("[1, 2]")
    with pytest.raises(ToolsError):
        macros.read_text(" " * (macros.MAX_BYTES + 1))
    assert macros.read_text(json.dumps(SERIES)) == [SERIES]


def test_accented_names_round_trip_and_make_a_clean_file_name():
    async def scenario():
        hub = await new_hub()
        macro = {**SERIES, "name": "Éteindre l'écran à 22 h"}
        await hub.call_tool("octotap_save_macro", {"macro": macro, "confirm": True})
        listing = await hub.call_tool("octotap_list_macros", {})
        assert listing["files"] == [
            {"file": "eteindre-l-ecran-a-22-h.octotap.json", "macros": ["Éteindre l'écran à 22 h"]}
        ]

    run(scenario())


def test_profile_tools_are_opt_in_and_read_only(tmp_path):
    import hashlib

    profile = tmp_path / "profile"
    profile.mkdir()
    macro = {**SERIES, "id": "m1"}
    document = {"format": "octotap.macros", "version": 1, "items": [macro, {"name": "broken"}]}
    path = profile / "macros.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()

    async def scenario():
        off = await new_hub()
        assert "octotap_list_profile_macros" not in off.tool_names()
        hub = await new_hub(profile_read=True, profile_dir=str(profile))
        assert {"octotap_list_profile_macros", "octotap_get_profile_macro"} <= set(hub.tool_names())
        listed = await hub.call_tool("octotap_list_profile_macros", {})
        assert [m["id"] for m in listed["macros"]][0] == "m1" and listed["count"] == 2
        one = await hub.call_tool("octotap_get_profile_macro", {"macro": "m1"})
        assert one["actions"] == 4 and one["macro"]["id"] == "m1"
        with pytest.raises(ToolsError, match="No macro"):
            await hub.call_tool("octotap_get_profile_macro", {"macro": "nope"})
        path.write_text(json.dumps({**document, "version": 2}), encoding="utf-8")
        with pytest.raises(ToolsError, match="newer OctoTap"):
            await hub.call_tool("octotap_list_profile_macros", {})
        path.write_text("{broken", encoding="utf-8")
        with pytest.raises(ToolsError, match="cannot be read"):
            await hub.call_tool("octotap_list_profile_macros", {})
        assert sorted(p.name for p in profile.iterdir()) == ["macros.json"]  # nothing quarantined, nothing written

    run(scenario())
    assert digest != hashlib.sha256(path.read_bytes()).hexdigest()  # only the test itself edited the file
