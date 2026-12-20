"""Keeps the vendored OctoTap snapshot honest and proves OctoTap's own importer accepts what the Bridge writes.

Skipped when the sibling OctoTap checkout (with its virtualenv) is absent. OctoTap runs with a FakeBackend and a
temporary OCTOTAP_DATA_DIR: no real input is injected and no profile is touched.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from reefkit_bridge.connectors.octotap import macros
from reefkit_bridge.core.configuration import bridge_home
from reefkit_bridge.core.registry import Bridge
from tests.conftest import run
from tests.test_octotap import SERIES

SOURCE = Path(__file__).resolve().parents[3] / "OctoTap"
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
def test_octotap_importer_accepts_what_the_bridge_writes(tmp_path):
    async def write():
        bridge = Bridge()
        await bridge.refresh()
        await bridge.call_tool(
            "octotap_save_macro", {"macro": SERIES, "delay_between_actions_ms": 2000, "confirm": True}
        )

    run(write())
    produced = bridge_home() / "octotap" / "macros" / "open-then-save.octotap.json"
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
