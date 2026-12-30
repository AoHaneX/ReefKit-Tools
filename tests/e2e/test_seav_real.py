"""End to end against the real SeaV (sibling checkout), with a temporary workspace and no window.

SeaV runs headless (``QT_QPA_PLATFORM=offscreen``) on a temporary workspace seeded with its demonstration data.
``SEAV_SOURCE`` and ``SEAV_PYTHON`` point to another checkout or interpreter.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from mcp import Client

from reefkit_tools.cli import main
from reefkit_tools.core import configuration as cfg
from tests.conftest import make_config, run
from tests.test_mcp_session import server_params

ROOT = Path(os.environ.get("SEAV_SOURCE") or Path(__file__).resolve().parents[3] / "apps" / "SeaV")
PYTHON = Path(os.environ.get("SEAV_PYTHON") or ROOT / ".venv" / "Scripts" / "python.exe")
pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(
        not (PYTHON.exists() and (ROOT / "src" / "seav" / "api" / "agent.py").exists()),
        reason="SeaV checkout with its assistant interface not found",
    ),
]

IMPORTED = {
    "nom": "Camille Test",
    "email": "camille@example.org",
    "experiences": [
        {
            "poste": "Développeuse Rust",
            "entreprise": "Atelier Océan",
            "periode": "2024 – 2026",
            "missions": [
                "Écriture d'un service de traitement de fichiers en Rust.",
                "Organisation de la fête annuelle.",
            ],
        }
    ],
    "competences": [{"titre": "Langages", "elements": ["Rust", "Python"]}],
}


def seav_env(home: Path) -> dict[str, str]:
    return {"SEAV_HOME": str(home), "QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8"}


@pytest.fixture
def studio(tmp_path, monkeypatch):
    """A temporary SeaV workspace (blank profile), an allowed folder for imports and PDFs."""
    home, shared = tmp_path / "seav-home", tmp_path / "shared"
    shared.mkdir()
    code = "import sys; from pathlib import Path; from seav import workspace; workspace.ensure_workspace(Path(sys.argv[1]), workspace.BLANK)"  # noqa: E501
    subprocess.run([str(PYTHON), "-c", code, str(home)], env={**os.environ, **seav_env(home)}, check=True, timeout=120)  # noqa: S603
    for name, value in seav_env(home).items():
        monkeypatch.setenv(name, value)
    cfg.save_config(
        make_config(seav={"command": [str(PYTHON), "-m", "seav"]}, shrimpit={"allowed_dirs": [str(shared)]})
    )
    return home, shared


def session(tmp_path, home):
    params = server_params(tmp_path)
    params.env.update(seav_env(home))
    return Client(params)


async def tool(client, name, arguments, error=None):
    result = await client.call_tool(name, arguments)
    if error:
        assert result.is_error, result.content[0].text
        body = json.loads(result.content[0].text)["error"]
        assert body["code"] == error, body
        return body["message"]
    assert not result.is_error, result.content[0].text
    return result.structured_content


def test_from_professional_data_to_a_personalised_pdf_through_a_real_mcp_session(studio, tmp_path):
    home, shared = studio

    async def scenario():
        async with session(tmp_path, home) as client:

            async def call(name, arguments, error=None):
                return await tool(client, name, arguments, error)

            tools = {t.name for t in (await client.list_tools()).tools if t.name.startswith("seav_")}
            assert len(tools) == 11

            status = await call("seav_status", {})
            assert status["app"]["name"] == "SeaV" and status["window_open"] is False
            assert (await call("seav_search", {"action": "list"}))["total"] == 0

            # profile enrichment: a preview first, then the import; the same file twice adds nothing
            preview = await call("seav_import", {"action": "preview", "data": IMPORTED})
            assert preview["added"] > 0 and (await call("seav_search", {"action": "list"}))["total"] == 0
            applied = await call("seav_import", {"action": "apply", "data": IMPORTED, "source": "CV de test"})
            assert applied["changed"] is True
            again = await call("seav_import", {"action": "apply", "data": IMPORTED})
            assert again["changed"] is False
            pending = await call("seav_search", {"action": "list", "status": "a_confirmer"})
            assert pending["total"] >= 2  # what an assistant brings in waits for the user

            # a CV for an offer: select, reword for this CV only, check
            experience = (await call("seav_search", {"action": "list", "kinds": ["experience"]}))["items"][0]
            kept, dropped = (m["id"] for m in experience["missions"])
            skill = (await call("seav_search", {"action": "list", "kinds": ["competence"]}))["items"][0]["id"]
            await call("seav_document", {"action": "create", "name": "Offre Rust", "title": "Développeuse Rust",
                                         "hook": "Je construis des outils fiables."})  # fmt: skip
            await call("seav_document", {"action": "select", "cv": "offre-rust", "competences": [skill],
                                         "experiences": [{"id": experience["id"], "missions": [kept]}]})  # fmt: skip
            await call("seav_document", {"action": "reword", "cv": "offre-rust",
                                         "entries": [{"id": kept, "text": "Conception d'un service Rust."}]})  # fmt: skip
            text = await call("seav_document", {"action": "preview", "cv": "offre-rust"})
            assert "Conception d'un service Rust." in json.dumps(text, ensure_ascii=False)
            assert dropped not in json.dumps(text) and (await call("seav_validate", {"action": "workspace"}))["ok"]

            # the final PDF waits for the user's check, a draft does not
            blocked = await call("seav_export", {"action": "pdf", "cv": "offre-rust", "final": True}, "invalid_input")
            assert "n’est pas prêt" in blocked
            denied = await call("seav_export", {"action": "pdf", "cv": "offre-rust", "dest_dir": str(tmp_path)}, "permission_denied")  # fmt: skip
            assert "allowed" in denied
            printed = await call("seav_export", {"action": "pdf", "cv": "offre-rust", "formats": ["ats"],
                                                 "dest_dir": str(shared)})  # fmt: skip
            assert printed["files"] and list(shared.glob("*.pdf"))

            # nothing existing is replaced without a yes
            asked = await call("seav_document", {"action": "delete", "cv": "offre-rust"})
            assert asked["needs_confirmation"] is True
            assert (await call("seav_document", {"action": "list"}))["cvs"][-1]["id"] == "offre-rust"

            # themes: the preferred one goes to a new CV, and a theme travels as a .seavtheme file
            builtin = await call("seav_themes", {"action": "list", "scope": "builtin"})
            assert {"bubble", "abyss"} <= {row["id"] for row in builtin["themes"]}
            await call("seav_themes", {"action": "set_default", "theme": "bubble"})
            themed = await call("seav_document", {"action": "create", "name": "Avec thème", "title": "Dév"})
            assert themed["theme"] == "bubble"
            package = shared / "bubble.seavtheme"
            await call("seav_themes", {"action": "export", "theme": "bubble", "file": str(package)})
            assert package.is_file()
            await call("seav_themes", {"action": "import", "file": str(package)}, "invalid_input")  # "Bubble" is taken
            imported = await call("seav_themes", {"action": "import", "file": str(package), "name": "Bubble copie"})
            assert imported["changed"] is True and imported["builtin"] is False

            # an assistant improves a CV alone: diagnose, improve on a copy, apply, verify, look at it, put it back
            seen = await call("seav_document", {"action": "diagnose", "cv": "offre-rust", "detail": "ids", "compact": True})  # fmt: skip
            assert seen["cv"] == "offre-rust" and seen["pages"] and all(isinstance(i, str) for i in seen["issues"])
            before = (await call("seav_appearance", {"action": "get", "cv": "offre-rust"}))["set"]
            plan = await call("seav_document", {"action": "improve", "cv": "offre-rust", "mode": "enrich", "compact": True})  # fmt: skip
            assert plan["applied"] is False and plan["invariants"] == "kept" and plan["before"]["pages"]
            assert (await call("seav_appearance", {"action": "get", "cv": "offre-rust"}))["set"] == before
            done = await call("seav_document", {"action": "improve", "cv": "offre-rust", "apply": True, "confirm": True, "compact": True})  # fmt: skip
            assert done["verdict"] in ("improved", "no_change")
            verified = await call("seav_document", {"action": "verify", "cv": "offre-rust", "formats": ["ats"]})
            assert verified["validated"] is True and verified["not_checked"], verified["failed"]
            shots = await call("seav_document", {"action": "render", "cv": "offre-rust", "dest_dir": str(shared), "width": 500})  # fmt: skip
            assert Path(shots["images"][0]["file"]).is_file()
            if done["applied"]:
                assert done["restore"]["op"] == "document.restore"
                restored = await call("seav_document", {"action": "restore", **done["restore"]["args"]})
                assert restored["restored"] is True
                assert (await call("seav_appearance", {"action": "get", "cv": "offre-rust"}))["set"] == before

    run(scenario())


def test_the_cli_sees_what_mcp_did(studio, capsys):
    home, shared = studio
    assert main(["seav", "status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["app"]["name"] == "SeaV"
    assert main(["seav", "import", "preview", "--set", f"data={json.dumps(IMPORTED)}", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["added"] > 0
    assert main(["seav", "document", "create", "--set", "name=Autre CV", "--json"]) == 0
    capsys.readouterr()
    assert main(["seav", "document", "delete", "--cv", "autre-cv", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["needs_confirmation"] is True
    assert main(["seav", "export", "data_package", "--set", f"dest_dir={shared}", "--json"]) == 0
    assert list(shared.glob("*.zip"))
