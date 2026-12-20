import json
import os
import sys

import pytest

from reefkit_bridge.core import discovery
from reefkit_bridge.core.errors import BridgeError
from reefkit_bridge.core.permissions import resolve_inside


def test_inside_outside_relative_and_traversal(tmp_path):
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    (tmp_path / "other").mkdir()
    assert resolve_inside(str(allowed / "a.png"), [str(allowed)]) == (allowed / "a.png").resolve()
    for bad, code in [
        (str(tmp_path / "other" / "a.png"), "permission_denied"),
        (str(allowed / ".." / "other" / "a.png"), "permission_denied"),
        ("a.png", "invalid_input"),
        ("", "invalid_input"),
        ("bad\0name", "invalid_input"),
    ]:
        with pytest.raises(BridgeError) as error:
            resolve_inside(bad, [str(allowed)])
        assert error.value.code == code


def test_a_link_cannot_lead_out_of_an_allowed_folder(tmp_path):
    allowed, outside = tmp_path / "allowed", tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()
    try:
        os.symlink(outside, allowed / "link", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks need a privilege on this machine")
    with pytest.raises(BridgeError):
        resolve_inside(str(allowed / "link" / "a.png"), [str(allowed)])


def test_launcher_state_is_read_and_bad_state_is_ignored(tmp_path):
    exe = tmp_path / "ShrimpIt.exe"
    exe.write_text("x")
    home = tmp_path / "launcher"
    home.mkdir()
    (home / "state.json").write_text(json.dumps({"installs": {"shrimpit": {"executable": str(exe)}}}))
    found = discovery.launcher_install("shrimpit")
    assert found and found.path == exe and found.source == "launcher-state"
    assert discovery.launcher_install("claminder") is None
    (home / "state.json").write_text("{broken")
    assert discovery.launcher_install("shrimpit") is None
    (home / "state.json").write_text(json.dumps({"installs": {"shrimpit": {"executable": str(tmp_path / "gone.exe")}}}))
    assert discovery.launcher_install("shrimpit") is None  # a record pointing at a missing file is stale


def test_find_executable_looks_next_to_the_install_only(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "shrimpit-mcp-not-on-path.exe").write_text("x")
    assert discovery.find_executable("shrimpit-mcp-not-on-path.exe", tmp_path) is None  # never searched recursively
    assert discovery.find_executable("shrimpit-mcp-not-on-path.exe", tmp_path / "sub").source == "launcher-state"


def test_the_current_directory_is_never_searched_for_executables(tmp_path, monkeypatch):
    planted = tmp_path / "project"
    planted.mkdir()
    (planted / "planted-tool.exe").write_text("x")
    on_path = tmp_path / "bin"
    on_path.mkdir()
    (on_path / "real-tool.exe").write_text("x")
    monkeypatch.chdir(planted)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "bin", str(on_path)]))
    assert discovery.find_executable("planted-tool.exe") is None
    found = discovery.find_executable("real-tool.exe")
    assert found and found.path == on_path / "real-tool.exe" and found.source == "path"


def test_version_parsing_and_compatibility():
    assert discovery.run_version([sys.executable, "-c", "print('shrimpit-mcp 1.3.0')"]) == "1.3.0"
    assert discovery.is_compatible("1.3.0", ">=1.3,<2")
    assert not discovery.is_compatible("2.0.0", ">=1.3,<2")
    assert not discovery.is_compatible("1.2.9", ">=1.3,<2")
    assert not discovery.is_compatible(None, ">=1.3,<2")
    assert not discovery.is_compatible("garbage", ">=1.3,<2")
    assert discovery.run_version(["definitely-not-a-program"]) is None
