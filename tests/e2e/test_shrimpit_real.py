"""End to end against the real Shrimp'It MCP server (sibling checkout), on a generated image in a temporary folder."""

from __future__ import annotations

import hashlib
import struct
import zlib
from pathlib import Path

import pytest

from reefkit_bridge.core.errors import BridgeError
from reefkit_bridge.core.registry import Bridge
from tests.conftest import make_config, run

ROOT = Path(__file__).resolve().parents[3] / "Shrimpit"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
pytestmark = [pytest.mark.e2e, pytest.mark.skipif(not PYTHON.exists(), reason="Shrimp'It checkout not found")]


def png(path: Path, size: int = 64) -> None:
    """A valid PNG written with the standard library only."""
    rows = b"".join(
        b"\x00" + bytes(v for x in range(size) for v in (x * 4 % 256, y * 4 % 256, 128)) for y in range(size)
    )
    chunk = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))  # noqa: E731
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    )


def test_every_image_tool_through_the_real_server(tmp_path):
    folder = tmp_path / "pictures"
    folder.mkdir()
    source = folder / "photo.png"
    png(source)
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    config = make_config(
        shrimpit={"command": [str(PYTHON), "-m", "shrimpit.mcp_server"], "allowed_dirs": [str(folder)]}
    )

    async def scenario():
        bridge = Bridge(config)
        await bridge.refresh(deep=True)
        row = next(r for r in bridge.summary() if r["id"] == "shrimpit")
        assert row["state"] == "available", row
        info = await bridge.call_tool("shrimpit_info", {})
        assert info["input_folders"] == [str(folder.resolve())]
        inputs = [str(source)]
        results = [
            await bridge.call_tool("shrimpit_compress_images", {"inputs": inputs}),
            await bridge.call_tool("shrimpit_convert_images", {"inputs": inputs, "output_format": "webp"}),
            await bridge.call_tool("shrimpit_resize_images", {"inputs": inputs, "width": 128}),
            await bridge.call_tool("shrimpit_upscale_images", {"inputs": inputs, "scale": 2, "mode": "pixel_art"}),
        ]
        assert [r["succeeded"] for r in results] == [1, 1, 1, 1], results
        for result in results:
            assert Path(result["results"][0]["output"]).is_file()
        assert hashlib.sha256(source.read_bytes()).hexdigest() == original  # originals are never modified
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("shrimpit_compress_images", {"inputs": [str(tmp_path / "outside.png")]})
        assert error.value.code == "permission_denied"
        await bridge.aclose()

    run(scenario())
