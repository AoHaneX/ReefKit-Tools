import json

import pytest

from reefkit_tools.core import configuration as cfg
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from tests.conftest import make_config


def test_defaults_without_a_file():
    config = cfg.load_config()
    assert config.connectors.shrimpit.allowed_dirs == []
    assert config.connectors.claminder.read_only is True  # least privilege: writing is opt-in
    assert not cfg.config_path().exists()  # loading never creates anything


def test_round_trip_is_atomic_and_leaves_no_temporary_file():
    config = cfg.set_value(cfg.Config(), "claminder.url", "https://example.test/mcp")
    cfg.save_config(config)
    assert cfg.load_config().connectors.claminder.url == "https://example.test/mcp"
    assert [p.name for p in cfg.config_path().parent.iterdir()] == ["config.json"]


def test_a_token_cannot_be_stored():
    with pytest.raises(ToolsError) as error:
        cfg.set_value(cfg.Config(), "claminder.token", "clm_secret")
    assert error.value.code == "invalid_input"
    path = cfg.config_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"connectors": {"claminder": {"token": "clm_x"}}}), encoding="utf-8")
    with pytest.raises(ToolsError) as error:
        cfg.load_config()
    assert error.value.code == "config_error" and "clm_x" not in error.value.message


@pytest.mark.parametrize("content", ["{not json", '{"version": 99}', '{"connectors": {"shrimpit": {"timeout_s": -1}}}'])
def test_bad_files_are_errors_and_are_not_overwritten(content):
    path = cfg.config_path()
    path.parent.mkdir(parents=True)
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ToolsError) as error:
        cfg.load_config()
    assert error.value.code == "config_error" and error.value.exit_code == 7
    assert path.read_text(encoding="utf-8") == content


def test_values_are_parsed_as_json_then_text_and_validated():
    config = cfg.set_value(cfg.Config(), "shrimpit.timeout_s", "90")
    assert config.connectors.shrimpit.timeout_s == 90
    config = cfg.set_value(config, "shrimpit.command", '["a.exe", "--x"]')
    assert config.connectors.shrimpit.command == ["a.exe", "--x"]
    with pytest.raises(ToolsError):
        cfg.set_value(config, "shrimpit.timeout_s", "abc")
    with pytest.raises(ToolsError):
        cfg.set_value(config, "nothing.enabled", "true")
    assert cfg.unset_value(config, "shrimpit.timeout_s").connectors.shrimpit.timeout_s == 180


def test_allowed_dirs_are_resolved_and_can_be_revoked(tmp_path):
    folder = tmp_path / "pictures"
    folder.mkdir()
    config = cfg.add_allowed_dir(cfg.Config(), str(folder))
    assert config.connectors.shrimpit.allowed_dirs == [str(folder.resolve())]
    assert (
        cfg.add_allowed_dir(config, str(folder)).connectors.shrimpit.allowed_dirs
        == config.connectors.shrimpit.allowed_dirs
    )
    assert cfg.remove_allowed_dir(config, str(folder)).connectors.shrimpit.allowed_dirs == []
    with pytest.raises(ToolsError):
        cfg.add_allowed_dir(config, str(tmp_path / "missing"))
    with pytest.raises(ToolsError):
        cfg.add_allowed_dir(config, str(folder.anchor))  # a drive root is never a folder choice


def test_revoke_switches_the_connector_off_and_forgets_its_access(tmp_path):
    config = cfg.add_allowed_dir(cfg.Config(), str(tmp_path))
    config = cfg.set_value(config, "shrimpit.command", '["x"]')
    revoked = cfg.revoke(config, "shrimpit").connectors.shrimpit
    assert revoked.enabled is False and revoked.allowed_dirs == [] and revoked.command is None


def test_every_application_shares_one_folder_list(tmp_path):
    """Folders an older version kept for Manta Layers join the common list, which every connector receives."""
    one, two = str(tmp_path / "one"), str(tmp_path / "two")
    config = make_config(shrimpit={"allowed_dirs": [one]}, mantalayers={"allowed_dirs": [one, two]})
    assert config.connectors.shrimpit.allowed_dirs == [one, two] and config.connectors.mantalayers.allowed_dirs == []
    hub = Hub(config)
    assert [c.shared_dirs for c in hub.connectors.values()] == [[one, two]] * len(hub.connectors)
    assert hub.connectors["mantalayers"]._dirs() == [one, two]
