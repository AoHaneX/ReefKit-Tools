"""Keeps the vendored OctoTap snapshot honest and proves OctoTap's own importer accepts what ReefKit Tools writes.

Skipped when the sibling OctoTap checkout (with its virtualenv) is absent. OctoTap runs with a FakeBackend and a
temporary OCTOTAP_DATA_DIR: no real input is injected and no profile is touched.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from reefkit_tools.connectors.octotap import macros
from reefkit_tools.core.configuration import tools_home
from reefkit_tools.core.registry import Hub
from tests.conftest import run
from tests.test_octotap import SERIES

SOURCE = Path(__file__).resolve().parents[3] / "apps" / "OctoTap"
PYTHON = SOURCE / ".venv" / "Scripts" / "python.exe"
VENDOR = Path(macros.__file__).parent / "vendor"
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not (SOURCE / "src" / "octotap").is_dir(), reason="OctoTap checkout not found"),
]

IMPORT = """
import json, sys
from pathlib import Path
from octotap.backend import FakeBackend
from octotap.service import AppService
service = AppService(FakeBackend(), Path(sys.argv[2]))
report = service.import_macros(Path(sys.argv[1]).read_text(encoding="utf-8"))
print(json.dumps({"imported": [m.name for m in report.imported], "rejected": report.rejected,
                  "triggers": [m.trigger.kind for m in report.imported]}))
"""


def test_vendored_snapshot_matches_octotap_sources():
    package = SOURCE / "src" / "octotap"
    keys = (package / "keys.py").read_text(encoding="utf-8")
    models = (
        (package / "models.py")
        .read_text(encoding="utf-8")
        .replace("from . import keys\n", "from . import octotap_keys as keys\n")
    )
    assert (VENDOR / "octotap_keys.py").read_text(encoding="utf-8").split("\n", 1)[1] == keys, (
        "run scripts/sync-octotap.ps1"
    )
    assert (VENDOR / "octotap_models.py").read_text(encoding="utf-8").split("\n", 1)[1] == models, (
        "run scripts/sync-octotap.ps1"
    )


@pytest.mark.skipif(not PYTHON.exists(), reason="OctoTap virtualenv not found")
def test_octotap_importer_accepts_what_reefkit_tools_writes(tmp_path):
    async def write():
        hub = Hub()
        await hub.refresh()
        await hub.call_tool("octotap_save_macro", {"macro": SERIES, "delay_between_actions_ms": 2000, "confirm": True})

    run(write())
    produced = tools_home() / "octotap" / "macros" / "open-then-save.octotap.json"
    env = {"SYSTEMROOT": "C:/Windows", "PYTHONPATH": str(SOURCE / "src"), "PYTHONDONTWRITEBYTECODE": "1",
           "OCTOTAP_DATA_DIR": str(tmp_path / "octotap-data"), "QT_QPA_PLATFORM": "offscreen"}  # fmt: skip
    done = subprocess.run(
        [str(PYTHON), "-c", IMPORT, str(produced), str(tmp_path / "data")],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    report = json.loads(done.stdout)
    assert report == {"imported": ["Open then save"], "rejected": [], "triggers": ["manual"]}


@pytest.mark.skipif(not PYTHON.exists(), reason="OctoTap virtualenv not found")
def test_a_real_octotap_profile_is_read_without_being_touched(tmp_path):
    import hashlib

    produced = tmp_path / "in.octotap.json"
    produced.write_text(macros.to_export([macros.build(SERIES)[0]]), encoding="utf-8")
    data = tmp_path / "profile"
    env = {"SYSTEMROOT": "C:/Windows", "PYTHONPATH": str(SOURCE / "src"), "PYTHONDONTWRITEBYTECODE": "1",
           "OCTOTAP_DATA_DIR": str(data), "QT_QPA_PLATFORM": "offscreen"}  # fmt: skip
    done = subprocess.run(
        [str(PYTHON), "-c", IMPORT, str(produced), str(data)], env=env, capture_output=True, text=True, timeout=120
    )
    assert done.returncode == 0, done.stderr
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in data.iterdir() if p.is_file()}
    assert "macros.json" in before

    async def read():
        from reefkit_tools.core.configuration import Config

        hub = Hub(Config.model_validate({"connectors": {"octotap": {"profile_read": True, "profile_dir": str(data)}}}))
        await hub.refresh()
        listed = await hub.call_tool("octotap_list_profile_macros", {})
        one = await hub.call_tool("octotap_get_profile_macro", {"macro": "open then SAVE"})
        return listed, one

    listed, one = run(read())
    assert [m["name"] for m in listed["macros"]] == ["Open then save"] and one["actions"] == 4
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in data.iterdir() if p.is_file()} == before
