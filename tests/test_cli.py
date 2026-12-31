import json

import pytest

from reefkit_tools import __version__
from reefkit_tools.cli import main
from reefkit_tools.core import configuration as cfg
from tests.conftest import make_config
from tests.test_octotap import SERIES

TOKEN = "clm_FICTITIOUS-token-0123456789"


def cli(capsys, *argv):
    code = main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_version_and_help(capsys):
    with pytest.raises(SystemExit) as exit_:
        main(["--version"])
    assert exit_.value.code == 0 and f"reefkit-tools {__version__}" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exit_:
        main(["shrimpit", "--help"])
    assert exit_.value.code == 0 and "compress" in capsys.readouterr().out


def test_usage_errors_exit_2(capsys):
    for argv in (["nope"], ["shrimpit", "convert", "a.png"], ["config", "set", "only-a-key"]):
        with pytest.raises(SystemExit) as exit_:
            main(argv)
        assert exit_.value.code == 2


def test_doctor_with_no_application_installed(capsys):
    code, out, _ = cli(capsys, "doctor", "--json")
    report = json.loads(out)
    assert code == 0 and report["config"]["valid"] is True and report["version"] == __version__
    assert {c["id"]: c["state"] for c in report["connectors"]} == {
        "shrimpit": "not_installed", "octotap": "available", "coralpick": "not_installed",
        "mantalayers": "not_installed", "sardiping": "not_installed",
        "jellytimer": "not_installed"}  # fmt: skip


def test_doctor_reports_a_broken_config_with_exit_code_0_but_clear_state(capsys):
    cfg.config_path().parent.mkdir(parents=True)
    cfg.config_path().write_text("{broken", encoding="utf-8")
    code, out, _ = cli(capsys, "doctor", "--json")
    report = json.loads(out)
    assert report["config"]["valid"] is False and "config.json" in report["config"]["error"]
    code, _, err = cli(capsys, "config", "set", "shrimpit.timeout_s", "5")
    assert code == 7 and "Invalid configuration file" in err


def test_config_commands_round_trip(capsys, tmp_path):
    folder = tmp_path / "pics"
    folder.mkdir()
    assert cli(capsys, "config", "add-dir", str(folder))[0] == 0
    code, out, _ = cli(capsys, "--json", "config", "show")
    assert json.loads(out)["connectors"]["shrimpit"]["allowed_dirs"] == [str(folder.resolve())]
    assert cli(capsys, "connectors", "read-only", "shrimpit", "on")[0] == 0
    assert cli(capsys, "connectors", "disable", "octotap")[0] == 0
    code, out, _ = cli(capsys, "--json", "connectors", "list")
    rows = {r["id"]: r for r in json.loads(out)}
    assert rows["octotap"]["state"] == "disabled" and rows["shrimpit"]["read_only"] is True
    assert cli(capsys, "config", "revoke", "shrimpit")[0] == 0
    assert json.loads(cli(capsys, "--json", "config", "show")[1])["connectors"]["shrimpit"]["allowed_dirs"] == []
    code, _, err = cli(capsys, "config", "set", "claminder.token", "x")
    assert code == 6 and "Unknown setting" in err
    assert cli(capsys, "config", "reset")[0] == 0


def test_error_exit_codes_and_json_errors(capsys, fake_shrimpit, tmp_path):
    cfg.save_config(make_config(shrimpit={"command": fake_shrimpit, "allowed_dirs": [str(tmp_path / "ok")]}))
    (tmp_path / "ok").mkdir()
    code, out, _ = cli(capsys, "--json", "shrimpit", "compress", str(tmp_path / "elsewhere.png"))
    assert code == 3 and json.loads(out)["error"]["code"] == "permission_denied"
    code, plain_out, err = cli(capsys, "shrimpit", "compress", str(tmp_path / "elsewhere.png"))
    assert code == 3 and "Hint: Allow its folder" in err and plain_out == ""  # errors go to stderr without --json
    assert cli(capsys, "call", "shrimpit_info", "--args", "{bad")[0] == 6
    assert cli(capsys, "claminder", "context")[0] == 4  # not installed / configured
    assert cli(capsys, "claminder", "apply", "B1")[0] == 2  # no terminal: refuses without --yes


def test_shrimpit_commands_and_dry_run(capsys, fake_shrimpit, tmp_path):
    cfg.save_config(make_config(shrimpit={"command": fake_shrimpit, "allowed_dirs": [str(tmp_path)]}))
    code, out, _ = cli(capsys, "--json", "shrimpit", "convert", str(tmp_path / "a.png"), "--format", "webp")
    assert code == 0 and json.loads(out)["results"][0]["output"].endswith("a.png.webp")
    code, out, _ = cli(capsys, "shrimpit", "compress", str(tmp_path / "a.png"), "--dry-run", "--json")
    assert code == 0 and json.loads(out)["dry_run"] is True
    code, out, _ = cli(capsys, "shrimpit", "compress", str(tmp_path / "a.png"), "--quality", "70")
    assert code == 0 and "succeeded: 1" in out  # human output


def test_octotap_commands_validate_preview_then_save(capsys, tmp_path):
    macro = tmp_path / "macro.json"
    macro.write_text(json.dumps(SERIES), encoding="utf-8")
    code, out, _ = cli(capsys, "octotap", "macros", "validate", str(macro), "--json")
    assert code == 0 and json.loads(out)["valid"] is True
    code, out, _ = cli(capsys, "octotap", "macros", "save", str(macro), "--delay-ms", "2000", "--json")
    assert code == 0 and json.loads(out)["saved"] is False
    code, out, _ = cli(capsys, "octotap", "macros", "save", str(macro), "--delay-ms", "2000", "--confirm", "--json")
    assert json.loads(out)["saved"] is True
    code, out, _ = cli(capsys, "octotap", "macros", "list", "--json")
    assert json.loads(out)["files"][0]["file"] == "open-then-save.octotap.json"
    macro.write_text('{"name": "x", "actions": []}', encoding="utf-8")
    assert cli(capsys, "octotap", "macros", "validate", str(macro))[0] == 1  # problems found: shown, exit 1
    code, _, err = cli(capsys, "octotap", "macros", "save", str(macro), "--confirm")
    assert code == 6 and "at least one action" in err
    assert cli(capsys, "octotap", "macros", "validate", str(tmp_path / "missing.json"))[0] == 6


def test_claminder_commands_and_no_secret_in_any_output(capsys, fake_claminder, monkeypatch, tmp_path):
    monkeypatch.setenv("CLAMINDER_MCP_TOKEN", TOKEN)
    cfg.save_config(make_config(claminder={"command": fake_claminder, "read_only": False}))
    outputs = []
    for argv in (
        ["claminder", "tasks", "search", "report", "--json"],
        ["claminder", "tasks", "get", "T1AAAA", "NOPE", "--json"],
        ["claminder", "context", "--json"],
        ["doctor", "--json", "--deep"],
        ["config", "show", "--json"],
    ):
        code, out, err = cli(capsys, *argv)
        assert code == 0, (argv, err)
        outputs.append(out + err)
    operations = tmp_path / "ops.json"
    operations.write_text(json.dumps([{"op": "task.create", "title": "Call Anna"}]), encoding="utf-8")
    code, out, err = cli(capsys, "claminder", "propose", str(operations), "--json")
    assert code == 0 and json.loads(out)["batch"] == "B1"
    code, out, err = cli(capsys, "claminder", "propose", str(operations), "--preapproved", "--json")
    assert code == 0 and json.loads(out)["status"] == "accepted"  # the flag reached the connector
    code, out, err = cli(capsys, "claminder", "apply", "B1", "--yes", "--json")
    assert code == 0 and json.loads(out)["applied"] == 1
    assert TOKEN not in "".join(outputs) + out + err
