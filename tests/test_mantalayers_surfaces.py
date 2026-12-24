"""Manta Layers through the CLI and through ReefKit Tools' own MCP server (fake Manta server underneath)."""

import json
import struct
import zlib

import pytest
from mcp import Client

from reefkit_tools.cli import main
from reefkit_tools.core import configuration as cfg
from tests.conftest import make_config, run
from tests.test_mcp_session import payload, server_params


def configure(fake, folder, **extra):
    settings = {"command": fake, "allowed_dirs": [str(folder)], "read_only": False, **extra}
    cfg.save_config(make_config(mantalayers=settings))


def cli(capsys, *argv):
    code = main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_config_add_dir_for_manta_layers(capsys, tmp_path):
    folder = tmp_path / "projects"
    folder.mkdir()
    assert cli(capsys, "config", "add-dir", str(folder), "--connector", "mantalayers")[0] == 0
    config = cfg.load_config()
    assert config.connectors.mantalayers.allowed_dirs == [str(folder.resolve())]
    assert config.connectors.shrimpit.allowed_dirs == [] and config.connectors.mantalayers.read_only is True
    assert cli(capsys, "config", "remove-dir", str(folder), "--connector", "mantalayers")[0] == 0
    assert cfg.load_config().connectors.mantalayers.allowed_dirs == []
    with pytest.raises(SystemExit) as exit_:  # only connectors with folders are a choice
        main(["config", "add-dir", str(folder), "--connector", "claminder"])
    assert exit_.value.code == 2


def test_cli_commands_reach_the_same_tools(capsys, fake_mantalayers, tmp_path):
    configure(fake_mantalayers, tmp_path)
    project = str(tmp_path / "p.manta")
    ops = tmp_path / "ops.json"
    ops.write_text(json.dumps([{"op": "add_shape", "fill": "#FF0000"}]), encoding="utf-8")

    code, out, _ = cli(capsys, "--json", "mantalayers", "inspect", project)
    assert code == 0 and json.loads(out)["tool"] == "mantalayers_inspect_project"
    code, out, _ = cli(capsys, "--json", "mantalayers", "plan", project, "--ops", str(ops))
    answer = json.loads(out)
    assert code == 0 and answer["tool"] == "mantalayers_plan_changes" and answer["arguments"]["operations"][0]["op"]
    code, out, _ = cli(capsys, "--json", "mantalayers", "layers", project, "--limit", "5", "--kind", "text")
    assert json.loads(out)["arguments"]["limit"] == 5
    code, out, _ = cli(capsys, "--json", "mantalayers", "apply", project, "--ops", str(ops), "--sha256", "ab" * 32)
    assert json.loads(out)["arguments"]["confirm"] is False  # no --yes: only described
    code, out, _ = cli(
        capsys, "--json", "mantalayers", "apply", project, "--ops", str(ops), "--sha256", "ab" * 32, "--yes"
    )
    assert json.loads(out)["arguments"]["confirm"] is True
    code, out, _ = cli(capsys, "--json", "mantalayers", "export", project, str(tmp_path / "o.png"), "--dry-run")
    assert json.loads(out)["dry_run"] is True


def test_cli_refuses_paths_and_unknown_projects_outside_the_folders(capsys, fake_mantalayers, tmp_path):
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    configure(fake_mantalayers, allowed)
    code, out, _ = cli(capsys, "--json", "mantalayers", "inspect", str(tmp_path / "other.manta"))
    assert code == 3 and json.loads(out)["error"]["code"] == "permission_denied"
    code, out, _ = cli(
        capsys, "--json", "mantalayers", "inspect", str(tmp_path / "other.manta"), "--allow-dir", str(tmp_path)
    )
    assert code == 0  # a folder given by the human for this command only


def test_cli_preview_describes_the_image_without_dumping_it(capsys, fake_mantalayers, tmp_path):
    configure(fake_mantalayers, tmp_path)
    code, out, _ = cli(capsys, "--json", "mantalayers", "preview", str(tmp_path / "p.manta"))
    answer = json.loads(out)
    assert code == 0 and answer["images_omitted"][0]["mime"] == "image/png" and "iVBOR" not in out


def test_mcp_session_lists_tools_and_returns_image_content(fake_mantalayers, tmp_path):
    configure(fake_mantalayers, tmp_path)

    async def scenario():
        async with Client(server_params(tmp_path)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            assert {n for n in tools if n.startswith("mantalayers_")} >= {
                "mantalayers_inspect_project", "mantalayers_render_preview", "mantalayers_apply_changes"}  # fmt: skip
            assert tools["mantalayers_inspect_project"].annotations.read_only_hint is True
            assert tools["mantalayers_apply_changes"].annotations.read_only_hint is False
            assert "title" not in tools["mantalayers_apply_changes"].input_schema
            preview = await client.call_tool("mantalayers_render_preview", {"source": str(tmp_path / "p.manta")})
            kinds = [c.type for c in preview.content]
            assert kinds == ["text", "image"] and preview.content[1].mime_type == "image/png"
            assert payload(preview)["tool"] == "mantalayers_render_preview"
            plain = await client.call_tool("mantalayers_inspect_project", {"source": str(tmp_path / "p.manta")})
            assert [c.type for c in plain.content] == ["text"]
            refused = await client.call_tool(
                "mantalayers_inspect_project", {"source": str(tmp_path.parent / "x.manta")}
            )
            assert refused.is_error and payload(refused)["error"]["code"] == "permission_denied"

    run(scenario())


def test_cli_and_mcp_return_the_same_result(fake_mantalayers, tmp_path, capsys):
    configure(fake_mantalayers, tmp_path)
    source = str(tmp_path / "p.manta")

    async def over_mcp():
        async with Client(server_params(tmp_path)) as client:
            return (await client.call_tool("mantalayers_inspect_project", {"source": source})).structured_content

    via_mcp = run(over_mcp())
    assert main(["--json", "mantalayers", "inspect", source]) == 0
    assert json.loads(capsys.readouterr().out) == via_mcp


@pytest.mark.parametrize("flag", [True, False])
def test_read_only_switch_changes_the_published_tools(fake_mantalayers, tmp_path, flag):
    configure(fake_mantalayers, tmp_path, read_only=flag)

    async def scenario():
        async with Client(server_params(tmp_path)) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            assert ("mantalayers_apply_changes" in names) is (not flag)

    run(scenario())


def _png(path):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = b"".join(b"\x00" + bytes((200, 40, 40)) * 20 for _ in range(20))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 20, 20, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))  # fmt: skip
