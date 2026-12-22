"""End to end against the real CoralPick (sibling checkout), with a temporary profile and a generated image.

``CORALPICK_SOURCE`` and ``CORALPICK_PYTHON`` point to another checkout or interpreter.
"""

from __future__ import annotations

import json
import os
import struct
import zlib
from pathlib import Path

import pytest
from mcp import Client

from reefkit_tools.cli import main
from reefkit_tools.core import configuration as cfg
from tests.conftest import make_config, run
from tests.test_mcp_session import server_params

ROOT = Path(os.environ.get("CORALPICK_SOURCE") or Path(__file__).resolve().parents[3] / "apps" / "CoralPick")
PYTHON = Path(os.environ.get("CORALPICK_PYTHON") or ROOT / ".venv" / "Scripts" / "python.exe")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (PYTHON.exists() and (ROOT / "src" / "coralpick" / "bridge.py").exists()),
        reason="CoralPick checkout with its assistant interface not found",
    ),
]

# Twelve clearly different colors, the widest band first: the ten first ones must be kept, in that order.
BANDS = ["#08406E", "#F2674A", "#E8D4A0", "#1B998B", "#111111", "#FFFFFF", "#7B2D8E", "#C1121F", "#FFD000",
         "#2D6A2E", "#FF8FB1", "#8D8D8D"]  # fmt: skip


def illustration(path: Path) -> None:
    """Vertical bands of decreasing width, written with the standard library only."""
    widths = [30 - 2 * i for i in range(len(BANDS))]
    row = b"".join(bytes.fromhex(color[1:]) * width for color, width in zip(BANDS, widths, strict=True))
    rows = (b"\x00" + row) * 100
    chunk = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))  # noqa: E731
    header = struct.pack(">IIBBBBB", sum(widths), 100, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    )


@pytest.fixture
def studio(tmp_path, monkeypatch):
    """A temporary CoralPick profile already opened once, an allowed folder and the illustration in it."""
    profile = tmp_path / "local" / "BlueShrimp" / "CoralPick"
    profile.mkdir(parents=True)
    (profile / "settings.json").write_text("{}", encoding="utf-8")
    folder = tmp_path / "art"
    folder.mkdir()
    illustration(folder / "illustration.png")
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
    cfg.save_config(
        make_config(
            coralpick={"command": [str(PYTHON), "-m", "coralpick"]},
            shrimpit={"allowed_dirs": [str(folder)]},
        )
    )
    return profile, folder


def test_extract_save_and_export_through_a_real_mcp_session(studio, tmp_path):
    profile, folder = studio
    params = server_params(tmp_path)
    params.env["PYTHONPATH"] = str(ROOT / "src")

    async def scenario():
        async with Client(params) as client:

            async def call(tool, arguments):
                result = await client.call_tool(tool, arguments)
                assert not result.is_error, result.content[0].text
                return result.structured_content

            names = {t.name for t in (await client.list_tools()).tools}
            assert {"coralpick_extract_colors", "coralpick_save_palette", "coralpick_export_palette"} <= names

            # "Extract the ten main colors of this illustration and save them as Illustration marine."
            found = await call(
                "coralpick_extract_colors",
                {"image": str(folder / "illustration.png"), "save_as": "Illustration marine"},
            )
            assert [c["hex"] for c in found["colors"]] == BANDS[:10]
            assert found["colors"][0]["proportion"] > found["colors"][9]["proportion"]
            assert found["palette"]["saved"] is True

            # "Use the Illustration marine palette for my application's theme and export it as CSS."
            palette = await call("coralpick_get_palette", {"name": "Illustration marine"})
            assert [c["hex"] for c in palette["colors"]] == BANDS[:10]
            written = await call(
                "coralpick_export_palette",
                {"name": "Illustration marine", "format": "css", "output_path": str(folder / "theme.css")},
            )
            assert written["written"] is True
            again = await call(
                "coralpick_export_palette",
                {"name": "Illustration marine", "format": "css", "output_path": str(folder / "theme.css")},
            )
            assert again["needs_confirmation"] is True and again["written"] is False

            outside = await client.call_tool("coralpick_extract_colors", {"image": str(tmp_path / "else.png")})
            assert outside.is_error and "permission_denied" in outside.content[0].text

    run(scenario())
    css = (folder / "theme.css").read_text(encoding="utf-8")
    assert "--illustration-marine-1: #08406E;" in css and css.count("--illustration-marine-") == 10
    saved = json.loads((profile / "settings.json").read_text(encoding="utf-8"))
    assert saved["palettes"]["Illustration marine"] == BANDS[:10]


def test_the_same_scenario_from_the_command_line(studio, capsys):
    _profile, folder = studio

    def cli(*argv):
        code = main([*argv, "--json"])
        out = capsys.readouterr().out
        assert code == 0, out
        return json.loads(out)

    image = str(folder / "illustration.png")
    found = cli("coralpick", "extract", image, "--save-as", "Illustration marine")
    assert [c["hex"] for c in found["colors"]] == BANDS[:10]
    assert cli("coralpick", "state")["palettes"] == ["Illustration marine"]
    for fmt, suffix in (("css", "css"), ("qss", "qss"), ("json", "json"), ("txt", "txt"), ("png", "png")):
        target = folder / f"{fmt}.{suffix}"
        assert cli("coralpick", "export", fmt, "--name", "Illustration marine", "-o", str(target))["written"]
        assert target.stat().st_size > 0
    assert cli("coralpick", "export", "tailwind", "--name", "Illustration marine")["content"].count("--color-") == 10
    assert cli("coralpick", "contrast", "#FFFFFF", "#08406E")["wcag"]["aaa_normal"] is True
    assert cli("coralpick", "compare", "#08406E", "#08406E")["delta_e_2000"] == 0
    assert len(cli("coralpick", "harmonies", "#F2674A")["harmonies"]) == 10
    assert cli("coralpick", "favorite", "add", "#F2674A")["slot"] == 1
    assert cli("coralpick", "palette", "load", "Illustration marine")["needs_confirmation"] is True
    assert cli("coralpick", "palette", "load", "Illustration marine", "--confirm")["loaded"] is True
