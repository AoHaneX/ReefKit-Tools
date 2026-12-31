"""End to end against the real SeaV (sibling checkout), with a temporary workspace and no window.

SeaV runs headless (``QT_QPA_PLATFORM=offscreen``) on a temporary workspace seeded with its demonstration data.
``SEAV_SOURCE`` and ``SEAV_PYTHON`` point to another checkout or interpreter.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import zipfile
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


def pdf_available(home: Path) -> bool:
    """Whether this PC can print a PDF right now (SeaV's own answer): the scenarios that print are skipped otherwise."""
    with tempfile.TemporaryDirectory() as folder:
        request, response = Path(folder) / "request.json", Path(folder) / "response.json"
        request.write_text(json.dumps({"api": 1, "op": "status.get", "args": {}}), encoding="utf-8")
        subprocess.run(  # noqa: S603
            [str(PYTHON), "-m", "seav", "--api", str(request), str(response)],
            env={**os.environ, **seav_env(home)},
            check=True,
            timeout=120,
        )
        return bool(json.loads(response.read_text(encoding="utf-8"))["result"]["capabilities"]["pdf_render"])


async def seed(call):
    """Import the sample profile and make the CV « offre-rust » from it; returns the experience, kept mission, skill."""
    await call("seav_import", {"action": "apply", "data": IMPORTED, "source": "CV de test"})
    experience = (await call("seav_search", {"action": "list", "kinds": ["experience"]}))["items"][0]
    kept, _dropped = (m["id"] for m in experience["missions"])
    skill = (await call("seav_search", {"action": "list", "kinds": ["competence"]}))["items"][0]["id"]
    await call("seav_document", {"action": "create", "name": "Offre Rust", "title": "Développeuse Rust",
                                 "hook": "Je construis des outils fiables."})  # fmt: skip
    await call("seav_document", {"action": "select", "cv": "offre-rust", "competences": [skill],
                                 "experiences": [{"id": experience["id"], "missions": [kept]}]})  # fmt: skip
    return experience, kept, skill


def test_everything_that_needs_no_pdf_works_through_a_real_mcp_session(studio, tmp_path):
    """Import, select, reword, look, themes, content diagnosis, suggestions, contrast: no print involved."""
    home, shared = studio

    async def scenario():
        async with session(tmp_path, home) as client:

            async def call(name, arguments, error=None):
                return await tool(client, name, arguments, error)

            tools = {t.name for t in (await client.list_tools()).tools if t.name.startswith("seav_")}
            assert len(tools) == 12

            status = await call("seav_status", {})
            assert status["app"]["name"] == "SeaV" and status["window_open"] is False
            assert {"html_render", "pdf_render", "docx_export", "content_diagnosis"} <= set(status["capabilities"])
            assert (await call("seav_search", {"action": "list"}))["total"] == 0

            # profile enrichment: a preview first, then the import; the same file twice adds nothing
            preview = await call("seav_import", {"action": "preview", "data": IMPORTED})
            assert preview["added"] > 0 and (await call("seav_search", {"action": "list"}))["total"] == 0
            strict = {"validation_mode": "strict"}  # the default mode settles what comes from the person's own CV
            applied = await call("seav_import", {"action": "apply", "data": IMPORTED, "source": "CV de test", **strict})
            assert applied["changed"] is True
            again = await call("seav_import", {"action": "apply", "data": IMPORTED, **strict})
            assert again["changed"] is False
            pending = await call("seav_search", {"action": "list", "status": "a_confirmer"})
            assert pending["total"] >= 2  # strict: everything an assistant brings in waits for the user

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

            # the final PDF waits for the user's check, whatever the print engine
            blocked = await call("seav_export", {"action": "pdf", "cv": "offre-rust", "final": True}, "invalid_input")
            assert "n’est pas prêt" in blocked
            denied = await call("seav_export", {"action": "pdf", "cv": "offre-rust", "dest_dir": str(tmp_path)}, "permission_denied")  # fmt: skip
            assert "allowed" in denied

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

            # the content is judged without a print; what waits for the user is held back, never confirmed for them
            seen = await call("seav_document", {"action": "diagnose", "cv": "offre-rust", "measure": False})
            assert seen["measurement_status"] == "not_requested" and seen["fill"] is None and seen["pages"] is None
            held = await call("seav_document", {"action": "suggest", "cv": "offre-rust", "offer": "Python", "measure": False})  # fmt: skip
            assert all(row["confirmed"] for row in held["items"])  # what waits for the user is held back
            drafted = await call("seav_document", {"action": "suggest", "cv": "offre-rust", "offer": "Python", "measure": False, "draft_mode": True})  # fmt: skip
            assert drafted["draft"] is True
            assert (await call("seav_search", {"action": "list", "status": "a_confirmer"}))["total"] >= 2

            # the contrast of the colours is mended on request, and put back
            await call("seav_appearance", {"action": "set", "cv": "offre-rust", "values": {"couleurs": {"ink": "#c0c0c0"}}})  # fmt: skip
            plan = await call("seav_appearance", {"action": "fix_contrast", "cv": "offre-rust"})
            assert plan["applied"] is False and plan["changes"][0]["key"] == "ink"
            assert (await call("seav_appearance", {"action": "get", "cv": "offre-rust"}))["set"]["couleurs"]["ink"] == "#c0c0c0"  # fmt: skip
            fixed = await call("seav_appearance", {"action": "fix_contrast", "cv": "offre-rust", "apply": True})
            assert fixed["applied"] is True and fixed["remaining"] == []

    run(scenario())


def test_the_pdf_scenario_prints_improves_verifies_and_restores_a_cv_through_a_real_mcp_session(studio, tmp_path):
    """What needs the print engine: PDF export, measured diagnosis, improvement, verification, pictures, restore."""
    home, shared = studio
    if not pdf_available(home):
        pytest.skip("the print engine is unavailable on this PC (see the blocked-engine scenario)")

    async def scenario():
        async with session(tmp_path, home) as client:

            async def call(name, arguments, error=None):
                return await tool(client, name, arguments, error)

            assert (await call("seav_status", {}))["capabilities"]["pdf_render"] is True
            await seed(call)
            printed = await call("seav_export", {"action": "pdf", "cv": "offre-rust", "formats": ["ats"],
                                                 "dest_dir": str(shared)})  # fmt: skip
            assert printed["files"] and list(shared.glob("*.pdf"))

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
            assert verified["formats"]["ats"]["checklist"]["overlap"] == "passed"
            shots = await call("seav_document", {"action": "render", "cv": "offre-rust", "dest_dir": str(shared), "width": 500})  # fmt: skip
            assert Path(shots["images"][0]["file"]).is_file()
            if done["applied"]:
                assert done["restore"]["op"] == "document.restore"
                restored = await call("seav_document", {"action": "restore", **done["restore"]["args"]})
                assert restored["restored"] is True
                assert (await call("seav_appearance", {"action": "get", "cv": "offre-rust"}))["set"] == before

    run(scenario())


@pytest.mark.skipif(sys.platform != "win32", reason="the blocked print engine is reproduced with a Windows Job")
def test_a_print_engine_that_cannot_run_stops_only_what_prints(studio, tmp_path):
    """The PDF engine is unavailable (a sandbox that forbids desktops): the content tools go on, the print-based ones say
    why with a retry hint, nothing is lost, and a CV is never called « not fitting » because a print failed."""
    home, shared = studio
    cfg.save_config(
        make_config(
            seav={"command": [str(PYTHON), str(Path(__file__).with_name("blocked_seav.py"))]},
            shrimpit={"allowed_dirs": [str(shared)]},
        )
    )

    async def scenario():
        async with session(tmp_path, home) as client:

            async def call(name, arguments, error=None):
                return await tool(client, name, arguments, error)

            capabilities = (await call("seav_status", {}))["capabilities"]
            assert capabilities["pdf_render"] is False and capabilities["content_diagnosis"] is True
            assert capabilities["pdf_render_reason"] == "render_engine_unavailable"
            await seed(call)

            # what needs no print still answers
            assert (await call("seav_validate", {"action": "workspace"}))["ok"]
            seen = await call("seav_document", {"action": "diagnose", "cv": "offre-rust"})
            assert seen["measurement_status"] == "unavailable"
            assert not any(seen[key] and any(seen[key].values()) for key in ("fill", "pages"))  # no figure, not 0 %
            assert any(issue["id"] == "measure.unavailable" for issue in seen["issues"])
            guessed = {
                "layout.over_pages",
                "layout.tight",
                "layout.underfilled",
                "layout.last_page_empty",
                "layout.unbalanced_columns",
            }  # noqa: E501
            assert not guessed & {issue["id"] for issue in seen["issues"]}  # nothing that needs a measure is guessed
            await call("seav_document", {"action": "suggest", "cv": "offre-rust", "offer": "Rust", "measure": False})
            await call("seav_appearance", {"action": "set", "cv": "offre-rust", "values": {"couleurs": {"ink": "#c0c0c0"}}})  # fmt: skip
            assert (await call("seav_appearance", {"action": "fix_contrast", "cv": "offre-rust"}))["changes"]

            # what needs one says why, offers a retry, and changes nothing
            before = await call("seav_document", {"action": "get", "cv": "offre-rust"})
            plan = await call(
                "seav_document", {"action": "improve", "cv": "offre-rust", "apply": True, "confirm": True}
            )
            assert plan["verdict"] == "render_unavailable" and plan["retryable"] is True and plan["applied"] is False
            assert plan["content_modified"] is False and plan["layout_modified"] is False
            assert plan["available_actions"]
            assert await call("seav_document", {"action": "get", "cv": "offre-rust"}) == before
            checked = await call("seav_document", {"action": "verify", "cv": "offre-rust"})
            assert checked["validated"] is False  # never an export validated without its print

    run(scenario())


def test_an_offer_gives_a_whole_cv_in_one_call_and_the_library_stays_as_it_was(studio, tmp_path):
    """The autonomous path through a real MCP session: import, read the preferences and the compact index, plan, make the
    CV in ONE call (measured only when this PC can print), undo the import. Nothing of the library moves."""
    home, _shared = studio
    offer = "Développeuse Rust : services de traitement de fichiers, Python, tests, revue de code."

    async def scenario():
        async with session(tmp_path, home) as client:

            async def call(name, arguments, error=None):
                return await tool(client, name, arguments, error)

            tools = {t.name for t in (await client.list_tools()).tools}
            assert "seav_generate" in tools and "seav://guide/generate-cv" in {
                str(r.uri) for r in (await client.list_resources()).resources
            }
            applied = await call("seav_import", {"action": "apply", "data": IMPORTED, "source": "CV de test"})
            assert applied["usable_now"] == len(applied["new_ids"]) and applied["lot"]  # no second validation
            assert (await call("seav_status", {"action": "preferences"}))["preferences"]["target_fill"] == 92
            index = await call("seav_search", {"action": "index", "compact": True})
            assert index["counts"]["experience"] == 1 and "?" not in str(index["items"]["experience"])
            planned = await call("seav_generate", {"action": "plan", "offer": offer, "explain": True})
            assert planned["selected"]["experiences"] == 1
            made = await call(
                "seav_generate",
                {
                    "action": "generate",
                    "job_title": "Développeuse Rust",
                    "offer": offer,
                    "optimize_layout": pdf_available(home),
                    "compact": True,
                },
            )
            thin = ("layout.underfilled", "check.rubrique-vide", "check.telephone-vide", "check.accroche-courte")
            assert not [i for i in made["issues"] if not i.startswith(thin)], made[
                "issues"
            ]  # only what a one-job profile explains
            assert made["status"] in ("ready", "ready_unmeasured", "needs_attention")
            assert made["cv"] and made["selected"]["experiences"] == 1
            after = await call("seav_search", {"action": "index", "since_revision": index["revision"]})
            assert not (after.get("added") or after.get("removed") or after.get("changed")), after
            undone = await call("seav_items", {"action": "undo", "lot": applied["lot"], "confirm": True})
            assert undone["removed"]
            await call("seav_generate", {"action": "generate"}, "invalid_input")  # for which job?

    run(scenario())


PROFILE = """# Profil

## Identité et contacts

Nom : Camille Test
Localisation : Lyon
E-mail : camille@example.org
Téléphone : 06 00 00 00 00
GitHub : https://github.com/exemple

## Expériences

### Développeuse back-end
Entreprise : Atelier Océan
Période : 2023 – 2026
Missions :
- Conception d'API REST en Python pour la facturation.
- Mise en place de tests automatisés avec pytest et d'une intégration continue GitLab CI.
- Optimisation de requêtes PostgreSQL.
- Revue de code et encadrement de deux alternants.

### Ingénieure logiciel
Entreprise : Studio Marée
Période : 2020 – 2023
Missions :
- Développement de services Kotlin sur la JVM avec Gradle.
- Migration d'un monolithe vers des services Docker.
- Écriture de tests unitaires avec JUnit.

### Développeuse junior
Entreprise : Atelier Corail
Période : 2018 – 2020
Missions :
- Scripts d'automatisation en Bash et Python.
- Support applicatif de niveau 2.

## Formations

### Master Informatique
Organisme : Université Exemple
Période : 2016 – 2018

## Compétences

### Langages
Éléments :
- Python
- Kotlin
- SQL
- Bash

### Outils
Éléments :
- Docker
- Git
- Gradle
- PostgreSQL
- pytest
- JUnit

## Langues

- Français : langue maternelle
- Anglais : C1
"""
JAVA_OFFER = (
    "Développeur Java back-end : conception d'API REST avec Spring Boot, tests JUnit, PostgreSQL, Docker, "
    "intégration continue, revue de code."
)


def test_one_offer_makes_a_themed_measured_cv_exported_as_pdf_and_word_and_the_profile_stays_as_it_was(
    studio, tmp_path
):
    """The whole autonomous path through a real MCP session: import (default mode), plan, a Bubble CV for a Java offer
    measured and fitted to the page, final checks, PDF in both formats and Word, and the library untouched."""
    home, shared = studio
    if not pdf_available(home):
        pytest.skip("this PC cannot print a PDF right now")

    async def scenario():
        async with session(tmp_path, home) as client:

            async def call(name, arguments, error=None):
                return await tool(client, name, arguments, error)

            applied = await call("seav_import", {"action": "apply", "markdown": PROFILE, "source": "CV de Camille"})
            assert applied["usable_now"] == len(applied["new_ids"])  # her own CV: nothing to validate twice
            before = await call("seav_search", {"action": "index", "compact": True})

            planned = await call(
                "seav_generate", {"action": "plan", "job_title": "Développeur Java", "offer": JAVA_OFFER}
            )
            assert planned["selected"]["experiences"] >= 2 and "Spring" in planned["missing_skills"]  # never invented

            made = await call(
                "seav_generate",
                {"action": "generate", "job_title": "Développeur Java", "offer": JAVA_OFFER, "name": "Java Bubble",
                 "theme": "bubble", "optimize_layout": True, "compact": True},
            )  # fmt: skip
            cv = made["cv"]
            assert made["layout"]["measurement_status"] == "measured", made["layout"]
            assert set(made["layout"]["pages"].values()) == {1}, made["layout"]
            assert (await call("seav_appearance", {"action": "get", "cv": cv}))["set"]["banniere"], "the Bubble banner"

            checked = await call("seav_validate", {"action": "final", "cv": cv})
            assert checked["ready"] is True, checked["blockers"]
            pdfs = await call("seav_export", {"action": "pdf", "cv": cv, "final": True, "formats": ["graphique", "ats"], "dest_dir": str(shared)})  # fmt: skip
            word = await call("seav_export", {"action": "docx", "cv": cv, "final": True, "dest_dir": str(shared)})
            assert len(list(shared.glob("*.pdf"))) == 2 and len(list(shared.glob("*.docx"))) == 1, (pdfs, word)
            assert all(f.read_bytes()[:4] == b"%PDF" for f in shared.glob("*.pdf"))
            with zipfile.ZipFile(next(shared.glob("*.docx"))) as archive:
                assert "Camille Test" in archive.read("word/document.xml").decode("utf-8")

            after = await call("seav_search", {"action": "index", "since_revision": before["revision"]})
            assert not (after.get("added") or after.get("removed") or after.get("changed")), (
                after
            )  # the profile is as it was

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
