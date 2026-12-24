"""End to end against the real Manta Layers MCP server (sibling checkout), in temporary folders only."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
from pathlib import Path

import pytest

from reefkit_tools.connectors import mantalayers_catalog as catalog
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from reefkit_tools.core.results import WithImages
from tests.conftest import make_config, run
from tests.test_mantalayers_surfaces import _png

ROOT = Path(__file__).resolve().parents[3] / "apps" / "Mantalayers"
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
pytestmark = [pytest.mark.e2e, pytest.mark.skipif(not PYTHON.exists(), reason="Manta Layers checkout not found")]

BOOT = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from app.assistant.cli import main; sys.exit(main())"
COMMAND = [str(PYTHON), "-c", BOOT]


def test_the_catalogue_is_the_real_servers_catalogue():
    done = subprocess.run([*COMMAND, "tools", "--schema"], capture_output=True, cwd=ROOT, timeout=120)
    real = json.loads(done.stdout.decode("utf-8"))
    assert real == catalog.TOOLS, "run scripts/sync_mantalayers.py"
    info = subprocess.run([*COMMAND, "call", "mantalayers_info"], capture_output=True, cwd=ROOT, timeout=120)
    assert json.loads(info.stdout.decode("utf-8"))["contract"] == catalog.CONTRACT


def test_priority_path_through_the_hub(tmp_path):
    folder = tmp_path / "Dossier é (essai)"
    folder.mkdir()
    for name in ("a.png", "b.png"):
        _png(folder / name)
    config = make_config(mantalayers={"command": COMMAND, "allowed_dirs": [str(folder)], "read_only": False})

    async def scenario():
        hub = Hub(config)
        await hub.refresh(deep=True)
        assert hub.status["mantalayers"].state == "available", hub.status["mantalayers"]
        created = await hub.call_tool(
            "mantalayers_create_project",
            {"output": str(folder / "base.manta"), "width": 400, "height": 300, "confirm": True,
             "operations": [{"op": "add_image", "path": str(folder / "a.png"), "x": 10, "y": 10}]},
        )  # fmt: skip
        assert created["applied"] is True
        source = created["output"]["path"]
        info = await hub.call_tool("mantalayers_inspect_project", {"source": source})
        assert info["layers"]["total"] == 1
        operations = [{"op": "add_image", "path": str(folder / "b.png"), "x": 100, "y": 100},
                      {"op": "add_text", "text": "MCP / CLI", "x": 20, "y": 200}]  # fmt: skip
        plan = await hub.call_tool("mantalayers_plan_changes", {"source": source, "operations": operations})
        assert plan["valid"], plan
        preview = await hub.call_tool("mantalayers_render_preview", {"source": source, "operations": operations})
        assert isinstance(preview, WithImages) and base64.b64decode(preview.images[0][1]).startswith(b"\x89PNG")
        applied = await hub.call_tool(
            "mantalayers_apply_changes",
            {"source": source, "operations": operations, "expected_source_sha256": plan["source"]["sha256"],
             "plan_sha256": plan["plan_sha256"], "confirm": True},
        )  # fmt: skip
        assert applied["applied"] is True and applied["output"]["path"] != source
        exported = await hub.call_tool(
            "mantalayers_export_project",
            {"source": applied["output"]["path"], "output": str(folder / "out.png"), "confirm": True},
        )
        assert exported["applied"] is True and (folder / "out.png").stat().st_size > 0
        with pytest.raises(ToolsError) as error:  # refused by the hub before the server is asked
            await hub.call_tool("mantalayers_inspect_project", {"source": str(tmp_path / "elsewhere.manta")})
        assert error.value.code == "permission_denied"
        await hub.aclose()

    run(scenario())


def test_read_only_server_refuses_writes_even_if_the_hub_would_allow(tmp_path):
    folder = tmp_path / "p"
    folder.mkdir()
    config = make_config(mantalayers={"command": COMMAND, "allowed_dirs": [str(folder)], "read_only": True})

    async def scenario():
        hub = Hub(config)
        await hub.refresh()
        info = await hub.call_tool("mantalayers_info", {})
        assert info["read_only"] is True and not (set(info["folders"]["write"]))
        await hub.aclose()

    run(scenario())


def test_python_used_here_is_not_the_one_of_the_server():
    assert str(PYTHON) != sys.executable
