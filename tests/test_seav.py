"""The SeaV connector against a stand-in: detection, grouped tools, permissions, folders and errors."""

import json
import sys
from dataclasses import asdict

import pytest
from mcp import Client

from reefkit_tools.cli import main
from reefkit_tools.connectors.base import CallContext
from reefkit_tools.core import configuration as cfg
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.registry import Hub
from tests.conftest import FAKES, make_config, run
from tests.test_mcp_session import payload, server_params

FAKE = [sys.executable, str(FAKES / "fake_seav.py")]
CONFIG = make_config(seav={"command": FAKE})
READ_TOOLS = {"seav_status", "seav_search", "seav_validate"}


def call(config, tool, arguments, context=None):
    async def scenario():
        hub = Hub(config)
        await hub.refresh()
        return await hub.call_tool(tool, arguments, context)

    return run(scenario())


def refused(config, tool, arguments, code, context=None):
    with pytest.raises(ToolsError) as error:
        call(config, tool, arguments, context)
    assert error.value.code == code, error.value.message
    return error.value


def row(config):
    async def scenario():
        hub = Hub(config)
        await hub.refresh()
        return asdict(hub.status["seav"])  # the summary hides it while it is not installed

    return run(scenario())


def installed(home, version=None):
    """A SeaV recorded by the launcher; ``version`` adds the marker of the assistant interface."""
    folder = home / "launcher" / "seav"
    folder.mkdir(parents=True)
    exe = folder / "SeaV.exe"
    exe.write_bytes(b"not a program: the probe must not run it")
    (home / "launcher" / "state.json").write_text(
        json.dumps({"installs": {"seav": {"executable": str(exe)}}}), encoding="utf-8"
    )
    if version:
        marker = folder / "_internal" / "seav" / "assets" / "agent.json"
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({"api": 1, "version": version}), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ detection


@pytest.mark.parametrize(
    ("version", "state"), [(None, "incompatible"), ("0.2.0", "available"), ("2.0.0", "incompatible")]
)
def test_detection_never_runs_the_application_to_probe_it(isolated_home, version, state):
    installed(isolated_home, version)
    assert row(make_config())["state"] == state


def test_absent_application():
    assert row(make_config())["state"] == "not_installed"
    refused(make_config(), "seav_status", {}, "unavailable")


def test_a_development_command_is_probed_by_the_status():
    found = row(CONFIG)
    assert (found["state"], found["version"]) == ("available", "0.2.0")


# ------------------------------------------------------------------------------------------------ the tools


def test_twelve_tools_and_only_the_reading_ones_are_read():
    async def scenario():
        hub = Hub(CONFIG)
        await hub.refresh()
        return {s.name: s.permission for s in hub.exposed_tools() if s.name.startswith("seav_")}

    tools = run(scenario())
    assert len(tools) == 12 and {n for n, p in tools.items() if p == "read"} == READ_TOOLS


@pytest.mark.parametrize(
    ("tool", "arguments", "op", "sent"),
    [
        ("seav_status", {"action": "journal", "limit": 5}, "status.journal", {"limit": 5}),
        ("seav_profile", {"action": "update", "fields": {"email": "a@b.fr"}, "confirm": True}, "profile.update",
         {"fields": {"email": "a@b.fr"}, "confirm": True}),
        ("seav_library", {"action": "create", "code": "en", "label": "English", "copy_from": "fr"}, "library.create",
         {"code": "en", "label": "English", "copy_from": "fr"}),
        ("seav_search", {"action": "find", "query": "python", "kinds": ["competence"]}, "search.find",
         {"query": "python", "kinds": ["competence"]}),
        ("seav_search", {"action": "list", "status": "a_confirmer", "limit": 10}, "items.list",
         {"status": "a_confirmer", "limit": 10}),
        ("seav_items", {"action": "add", "entries": [{"kind": "interet", "fields": {"texte": "Voile"}}],
                        "source": "CV", "base_revision": "abc"}, "items.add",
         {"entries": [{"kind": "interet", "fields": {"texte": "Voile"}}], "source": "CV", "base_revision": "abc"}),
        ("seav_items", {"action": "update", "entries": [{"id": "m1", "fields": {"texte": "x"}}]}, "items.update",
         {"entries": [{"id": "m1", "fields": {"texte": "x"}}]}),
        ("seav_items", {"action": "confirm", "all": True, "confirm": True}, "items.confirm",
         {"all": True, "confirm": True}),
        ("seav_search", {"action": "translations", "target": "en", "missing_only": True, "kinds": ["experience"]},
         "translations.list", {"target": "en", "missing_only": True, "kinds": ["experience"]}),
        ("seav_items", {"action": "add_translation", "target": "en", "user_confirmed": False,
                        "entries": [{"id": "e1", "fields": {"poste": "Developer"}},
                                    {"id": "e2", "target": "de", "fields": {"poste": "Entwickler"}}]},
         "translations.add", {"target": "en", "user_confirmed": False,
                              "entries": [{"id": "e1", "fields": {"poste": "Developer"}},
                                          {"id": "e2", "target": "de", "fields": {"poste": "Entwickler"}}]}),
        ("seav_items", {"action": "link", "id": "e1", "with_library": "en", "with_id": "e9", "confirm": True},
         "translations.link", {"id": "e1", "with_library": "en", "with_id": "e9", "confirm": True}),
        ("seav_items", {"action": "unlink", "id": "e9", "library": "en"}, "translations.unlink",
         {"id": "e9", "library": "en"}),
        ("seav_import", {"action": "apply", "data": {"nom": "C"}, "source": "CV"}, "import.apply",
         {"data": {"nom": "C"}, "source": "CV"}),
        ("seav_document", {"action": "create", "name": "Offre", "select": "none", "title": "Dev"}, "document.create",
         {"name": "Offre", "select": "none", "title": "Dev"}),
        ("seav_document", {"action": "fill", "cv": "offre", "formats": ["ats"], "verify": True, "advice": True,
                           "compact": True}, "document.fill",
         {"cv": "offre", "formats": ["ats"], "verify": True, "advice": True, "compact": True}),
        ("seav_document", {"action": "unused", "cv": "offre", "format": "ats", "limit": 5}, "document.unused",
         {"cv": "offre", "format": "ats", "limit": 5}),
        ("seav_document", {"action": "compare", "cv": "a", "with_cv": "b"}, "document.compare",
         {"cv": "a", "with_cv": "b"}),
        ("seav_document", {"action": "compare", "cv": "a", "with_backup": "last", "layout_diff": True, "measure": True},
         "document.compare", {"cv": "a", "with_backup": "last", "layout_diff": True, "measure": True}),
        ("seav_document", {"action": "diagnose", "all": True, "detail": "ids", "compact": True}, "document.diagnose",
         {"all": True, "detail": "ids", "compact": True}),
        ("seav_document", {"action": "diagnose", "cvs": ["a", "b"], "measure": False, "formats": ["ats"]},
         "document.diagnose", {"cvs": ["a", "b"], "measure": False, "formats": ["ats"]}),
        ("seav_document", {"action": "suggest", "cv": "a", "offer": "Python Django", "limit": 4}, "document.suggest",
         {"cv": "a", "offer": "Python Django", "limit": 4}),
        ("seav_document", {"action": "improve", "cv": "a", "mode": "enrich", "goal": "one_page", "target_fill": 92,
                           "priority": "readability", "lock": ["theme", "pages"], "offer": "Python",
                           "max_iterations": 5, "preserve_theme": True, "preserve_content": False, "apply": False,
                           "compact": True},
         "document.improve", {"cv": "a", "mode": "enrich", "goal": "one_page", "target_fill": 92,
                              "priority": "readability", "lock": ["theme", "pages"], "offer": "Python",
                              "max_iterations": 5, "preserve_theme": True, "preserve_content": False, "apply": False,
                              "compact": True}),
        ("seav_document", {"action": "suggest", "cv": "a", "offer": "Java", "confirmed_only": False,
                           "include_pending": True, "draft_mode": True}, "document.suggest",
         {"cv": "a", "offer": "Java", "confirmed_only": False, "include_pending": True, "draft_mode": True}),
        ("seav_document", {"action": "improve", "cv": "a", "include_pending": True, "min_font_pt": 8.5,
                           "max_font_pt": 10.5, "apply": False}, "document.improve",
         {"cv": "a", "include_pending": True, "min_font_pt": 8.5, "max_font_pt": 10.5, "apply": False}),
        ("seav_appearance", {"action": "fix_contrast", "cv": "a", "apply": True}, "appearance.fix_contrast",
         {"cv": "a", "apply": True}),
        ("seav_appearance", {"action": "fix_contrast", "cv": "a"}, "appearance.fix_contrast", {"cv": "a"}),
        ("seav_document", {"action": "restore", "cv": "a", "list_backups": True}, "document.restore",
         {"cv": "a", "list_backups": True}),
        ("seav_document", {"action": "verify", "cv": "a", "formats": ["ats"]}, "document.verify",
         {"cv": "a", "formats": ["ats"]}),
        ("seav_document", {"action": "render", "cv": "a", "format": "ats", "pages": [1, 2], "width": 600},
         "document.render", {"cv": "a", "format": "ats", "pages": [1, 2], "width": 600}),
        ("seav_document", {"action": "optimize", "cv": "offre", "goal": "deux_pages", "apply": False},
         "document.optimize", {"cv": "offre", "goal": "deux_pages", "apply": False}),
        ("seav_document", {"action": "optimize", "cv": "offre", "goal": "auto", "target_fill": 92,
                           "priority": "lisibilite", "advice": True},
         "document.optimize", {"cv": "offre", "goal": "auto", "target_fill": 92, "priority": "lisibilite", "advice": True}),
        ("seav_appearance", {"action": "set", "cv": "offre", "values": {"densite": {"mode": "compact"}}},
         "appearance.set", {"cv": "offre", "values": {"densite": {"mode": "compact"}}}),
        ("seav_document", {"action": "select", "cv": "offre", "mode": "add",
                           "experiences": [{"id": "e1", "missions": ["m1"]}, {"id": "e2"}]}, "document.select",
         {"cv": "offre", "mode": "add", "experiences": [{"id": "e1", "missions": ["m1"]}, {"id": "e2", "missions": "all"}]}),
        ("seav_document", {"action": "select", "cv": "offre", "liens": ["l1"]}, "document.select",
         {"cv": "offre", "liens": ["l1"]}),
        ("seav_document", {"action": "reword", "cv": "offre", "entries": [{"id": "m1", "text": "autrement"}]},
         "document.reword", {"cv": "offre", "entries": [{"id": "m1", "text": "autrement"}]}),
        ("seav_document", {"action": "create", "name": "Offre", "type": "unique"}, "document.create",
         {"name": "Offre", "type": "unique"}),
        ("seav_document", {"action": "list", "type": "unique", "provenance": "assistant"}, "document.list",
         {"type": "unique", "provenance": "assistant"}),
        ("seav_document", {"action": "set", "cv": "offre", "type": "reference"}, "document.set",
         {"cv": "offre", "type": "reference"}),
        ("seav_document", {"action": "delete_unique", "cvs": ["a", "b"], "confirm": True}, "document.delete_unique",
         {"cvs": ["a", "b"], "confirm": True}),
        ("seav_appearance", {"action": "set", "cv": "offre", "values": {"couleurs": {"navy": "#112233"}}},
         "appearance.set", {"cv": "offre", "values": {"couleurs": {"navy": "#112233"}}}),
        ("seav_appearance", {"action": "templates"}, "appearance.templates", {}),
        ("seav_appearance", {"action": "apply_template", "cv": "offre", "template": "compact"},
         "appearance.apply_template", {"cv": "offre", "template": "compact"}),
        ("seav_appearance", {"action": "save_template", "cv": "offre", "name": "Mon style"},
         "appearance.save_template", {"cv": "offre", "name": "Mon style"}),
        ("seav_appearance", {"action": "delete_template", "name": "Mon style"}, "appearance.delete_template",
         {"name": "Mon style"}),
        ("seav_appearance", {"action": "set", "cv": "offre", "values": {"decor": {"competences": "pastilles"}}},
         "appearance.set", {"cv": "offre", "values": {"decor": {"competences": "pastilles"}}}),
        ("seav_export", {"action": "docx", "cv": "offre", "final": True}, "export.docx", {"cv": "offre", "final": True}),
        ("seav_validate", {"action": "cv", "cv": "offre", "final": True}, "validate.cv", {"cv": "offre", "final": True}),
        ("seav_export", {"action": "pdf", "cvs": ["a", "b"], "formats": ["ats"], "final": True}, "export.pdf",
         {"cvs": ["a", "b"], "formats": ["ats"], "final": True}),
        ("seav_search", {"action": "find", "query": "backend python API", "mode": "ranked", "kinds": ["experience"],
                         "limit": 5, "offset": 5, "compact": True}, "search.find",
         {"query": "backend python API", "mode": "ranked", "kinds": ["experience"], "limit": 5, "offset": 5,
          "compact": True}),
        ("seav_search", {"action": "list", "kinds": ["formation.acquis"], "parent": "f1", "compact": True},
         "items.list", {"kinds": ["formation.acquis"], "parent": "f1", "compact": True}),
        ("seav_search", {"action": "get", "ids": ["f1"], "fields": ["titre"]}, "items.get",
         {"ids": ["f1"], "fields": ["titre"]}),
        ("seav_items", {"action": "add", "entries": [{"kind": "formation.acquis", "parent": "f1",
                                                      "fields": {"texte": "Modéliser des données"}}]}, "items.add",
         {"entries": [{"kind": "formation.acquis", "parent": "f1", "fields": {"texte": "Modéliser des données"}}]}),
        ("seav_document", {"action": "select", "cv": "offre", "details": {"f1": ["s1", "s2"], "p1": "all"}},
         "document.select", {"cv": "offre", "details": {"f1": ["s1", "s2"], "p1": "all"}}),
        ("seav_document", {"action": "preview", "cv": "offre", "parts": ["formations"], "compact": True},
         "document.preview", {"cv": "offre", "parts": ["formations"], "compact": True}),
        ("seav_document", {"action": "compose", "create": {"name": "Offre", "type": "unique", "select": "none"},
                           "settings": {"title": "Dev"}, "select": {"formations": ["f1"], "details": {"f1": ["s1"]}},
                           "reword": {"entries": [{"id": "m1", "text": "autrement"}]}, "look": "compact",
                           "check": False}, "document.compose",
         {"create": {"name": "Offre", "type": "unique", "select": "none"}, "settings": {"title": "Dev"},
          "select": {"formations": ["f1"], "details": {"f1": ["s1"]}},
          "reword": {"entries": [{"id": "m1", "text": "autrement"}]}, "look": "compact", "check": False}),
        ("seav_document", {"action": "compose", "cv": "offre", "select": {"projets": ["p1"]}}, "document.compose",
         {"cv": "offre", "select": {"projets": ["p1"]}}),
        ("seav_document", {"action": "create", "name": "Java", "theme": "bubble"}, "document.create",
         {"name": "Java", "theme": "bubble"}),
        ("seav_document", {"action": "set", "cv": "offre", "surtitre": "PYTHON · BACKEND"}, "document.set",
         {"cv": "offre", "surtitre": "PYTHON · BACKEND"}),
        ("seav_themes", {"action": "list", "scope": "builtin", "compact": True}, "theme.list",
         {"scope": "builtin", "compact": True}),
        ("seav_themes", {"action": "get", "theme": "bubble"}, "theme.get", {"theme": "bubble"}),
        ("seav_themes", {"action": "default"}, "theme.default", {}),
        ("seav_themes", {"action": "set_default", "theme": "bubble", "confirm": True}, "theme.set_default",
         {"theme": "bubble", "confirm": True}),
        ("seav_themes", {"action": "set_default"}, "theme.set_default", {}),
        ("seav_themes", {"action": "create", "name": "Vert", "from_cv": "offre", "description": "d"}, "theme.create",
         {"name": "Vert", "from_cv": "offre", "description": "d"}),
        ("seav_themes", {"action": "create", "name": "Vert", "apparence": {"couleurs": {"navy": "#112233"}}},
         "theme.create", {"name": "Vert", "apparence": {"couleurs": {"navy": "#112233"}}}),
        ("seav_themes", {"action": "update", "theme": "vert", "apparence": {"entete": {"alignement": "centre"}},
                         "confirm": True}, "theme.update",
         {"theme": "vert", "apparence": {"entete": {"alignement": "centre"}}, "confirm": True}),
        ("seav_themes", {"action": "rename", "theme": "vert", "name": "Vert 2"}, "theme.rename",
         {"theme": "vert", "name": "Vert 2"}),
        ("seav_themes", {"action": "duplicate", "theme": "bubble", "name": "Bubble Green",
                         "apparence": {"couleurs": {"turquoise": "#1bc56b"}}}, "theme.duplicate",
         {"theme": "bubble", "name": "Bubble Green", "apparence": {"couleurs": {"turquoise": "#1bc56b"}}}),
        ("seav_themes", {"action": "favorite", "theme": "paper", "favorite": False}, "theme.favorite",
         {"theme": "paper", "favorite": False}),
        ("seav_themes", {"action": "apply", "library": "fr", "confirm": True}, "theme.apply",
         {"library": "fr", "confirm": True}),
        ("seav_themes", {"action": "apply", "theme": "bubble", "cvs": ["a", "b"]}, "theme.apply",
         {"theme": "bubble", "cvs": ["a", "b"]}),
        ("seav_themes", {"action": "export", "theme": "bubble"}, "theme.export", {"theme": "bubble"}),
        ("seav_status", {"action": "preferences", "compact": True}, "prefs.get", {"compact": True}),
        ("seav_profile", {"action": "set_preferences", "preferences": {"target_fill": 88}, "base_revision": "abc"},
         "prefs.set", {"preferences": {"target_fill": 88}, "base_revision": "abc"}),
        ("seav_profile", {"action": "set_preferences", "reset": True}, "prefs.set", {"reset": True}),
        ("seav_search", {"action": "index", "depth": 1, "since_revision": "abc", "kinds": ["experience"]},
         "library.index", {"depth": 1, "since_revision": "abc", "kinds": ["experience"]}),
        ("seav_search", {"action": "review", "limit": 5, "offset": 5}, "items.review", {"limit": 5, "offset": 5}),
        ("seav_items", {"action": "add", "entries": [{"kind": "interet", "fields": {"texte": "Voile"}}],
                        "trust": "dit_a_l_ia", "validation_mode": "assisted"}, "items.add",
         {"entries": [{"kind": "interet", "fields": {"texte": "Voile"}}], "trust": "dit_a_l_ia",
          "validation_mode": "assisted"}),
        ("seav_items", {"action": "confirm", "source": "CV", "trust": "document", "kinds": ["mission"]},
         "items.confirm", {"source": "CV", "trust": "document", "kinds": ["mission"]}),
        ("seav_items", {"action": "confirm", "lot": "lot-20261231-abc123", "confirm": True}, "items.confirm",
         {"lot": "lot-20261231-abc123", "confirm": True}),
        ("seav_items", {"action": "undo", "lot": "val-20261231-abc123"}, "items.undo", {"lot": "val-20261231-abc123"}),
        ("seav_items", {"action": "resolve", "id": "e1", "keep": "imported", "field": "periode", "confirm": True},
         "items.resolve", {"id": "e1", "keep": "imported", "field": "periode", "confirm": True}),
        ("seav_items", {"action": "reassess", "sources": [{"name": "cv.md", "markdown": "Rust"}],
                        "as_trust": "document", "origin": "import"}, "items.reassess",
         {"sources": [{"name": "cv.md", "markdown": "Rust"}], "as_trust": "document", "origin": "import"}),
        ("seav_import", {"action": "apply", "data": {"nom": "C"}, "validation_mode": "automatic", "trust": "cv_fourni",
                         "uncertain": ["Chef de projet"], "detect_conflicts": True}, "import.apply",
         {"data": {"nom": "C"}, "validation_mode": "automatic", "trust": "cv_fourni", "uncertain": ["Chef de projet"],
          "detect_conflicts": True}),
        ("seav_generate", {"action": "plan", "offer": "Développeur FastAPI", "explain": True, "strategy": "targeted"},
         "document.plan", {"offer": "Développeur FastAPI", "explain": True, "strategy": "targeted"}),
        ("seav_generate", {"action": "generate", "job_title": "Dev Python", "theme": "bubble", "max_pages": 2,
                           "optimize_layout": False, "base_revision": "abc", "compact": True}, "document.generate",
         {"job_title": "Dev Python", "theme": "bubble", "max_pages": 2, "optimize_layout": False,
          "base_revision": "abc", "compact": True}),
    ],
)  # fmt: skip
def test_grouped_tools_reach_seav_with_the_right_operation(tool, arguments, op, sent):
    result = call(CONFIG, tool, arguments)
    assert (result["op"], result["args"], result["dry_run"], result["allow_dirs"]) == (op, sent, False, [])


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("seav_status", {"action": "explode"}),
        ("seav_status", {"limit": 5}),  # journal only
        ("seav_profile", {"action": "update"}),  # nothing to change
        ("seav_profile", {"action": "update", "fields": {"salaire": "x"}}),  # not an identity field
        ("seav_profile", {"action": "get", "confirm": True}),  # a parameter of another action
        ("seav_library", {"action": "delete"}),  # never the default library by omission
        ("seav_library", {"action": "import", "text": "x", "path": "C:/x.md"}),  # one source only
        ("seav_search", {"action": "find"}),
        ("seav_search", {"action": "find", "query": "x", "kinds": ["voiture"]}),
        ("seav_search", {"action": "duplicates", "kinds": ["competence"]}),
        ("seav_items", {"action": "add", "entries": [{"id": "m1", "fields": {}}]}),  # an update shape
        ("seav_items", {"action": "update", "entries": [{"kind": "interet", "fields": {}}]}),  # an add shape
        ("seav_items", {"action": "add_translation", "entries": [{"kind": "interet", "fields": {}}]}),  # an add shape
        ("seav_items", {"action": "add_translation", "entries": [{"id": "e1", "fields": {}, "bogus": 1}]}),
        ("seav_items", {"action": "link", "id": "e1", "with_library": "en"}),  # the other element is missing
        ("seav_items", {"action": "unlink", "id": "e1", "with_id": "e2"}),  # a parameter of link
        ("seav_search", {"action": "translations", "target": "en", "ids": ["a"]}),
        ("seav_items", {"action": "confirm"}),  # neither ids nor all
        ("seav_items", {"action": "confirm", "ids": ["a"], "all": True}),
        ("seav_items", {"action": "delete", "ids": []}),
        ("seav_items", {"action": "add", "entries": [{"kind": "interet", "fields": {}, "bogus": 1}]}),
        ("seav_import", {"action": "apply"}),
        ("seav_import", {"action": "apply", "data": {}, "markdown": "x"}),
        ("seav_import", {"action": "template", "data": {}}),
        ("seav_document", {"action": "get"}),
        ("seav_document", {"action": "compose", "settings": {"title": "x"}}),  # neither cv nor create
        ("seav_document", {"action": "compose", "cv": "a", "create": {"name": "b"}}),  # both
        ("seav_document", {"action": "compose", "cv": "a", "select": "all"}),  # select is an object here
        ("seav_document", {"action": "create", "name": "x", "select": {"formations": []}}),  # none or all here
        ("seav_document", {"action": "get", "cv": "a", "parts": ["formations"]}),  # a parameter of preview
        ("seav_document", {"action": "list", "compact": "oui"}),
        ("seav_search", {"action": "find", "query": "x", "mode": "fuzzy"}),
        ("seav_items", {"action": "add", "entries": [{"kind": "formation.diplome", "fields": {}}]}),
        ("seav_document", {"action": "reword", "cv": "a"}),  # nothing to word differently
        ("seav_document", {"action": "set", "cv": "a", "sections": {"web": ["profil"]}}),  # unknown format
        ("seav_document", {"action": "set", "cv": "a", "sections": {"ats": ["gossip"]}}),  # unknown section
        ("seav_document", {"action": "create", "name": "x", "select": "copy"}),
        ("seav_document", {"action": "create", "name": "x", "type": "draft"}),  # neither reference nor unique
        ("seav_document", {"action": "list", "provenance": "robot"}),
        ("seav_document", {"action": "compare", "cv": "a"}),  # the other CV is missing
        ("seav_document", {"action": "compare", "cv": "a", "with_cv": "b", "with_backup": "last"}),  # one or the other
        ("seav_document", {"action": "diagnose"}),  # which CV? (cv, cvs or all)
        ("seav_document", {"action": "diagnose", "cv": "a", "all": True}),
        ("seav_document", {"action": "diagnose", "all": True, "detail": "everything"}),
        ("seav_document", {"action": "improve", "cv": "a", "lock": ["font"]}),  # not a lock
        ("seav_document", {"action": "improve", "cv": "a", "max_iterations": 9}),
        ("seav_document", {"action": "improve", "cv": "a", "min_font_pt": 4}),  # under the smallest size SeaV allows
        ("seav_document", {"action": "improve", "cv": "a", "max_font_pt": 20}),
        ("seav_document", {"action": "diagnose", "cv": "a", "include_pending": True}),  # suggest and improve only
        ("seav_appearance", {"action": "get", "cv": "a", "apply": True}),  # a parameter of fix_contrast
        ("seav_document", {"action": "improve", "cv": "a", "mode": "rewrite"}),  # rewording is a separate choice
        ("seav_document", {"action": "improve", "cv": "a", "with_cv": "b"}),  # a parameter of compare
        ("seav_document", {"action": "restore", "backup": "last"}),  # which CV?
        ("seav_document", {"action": "render", "cv": "a", "pages": [0]}),
        ("seav_document", {"action": "render", "cv": "a", "pages": [1, 2, 3, 4, 5]}),  # four pictures at most
        ("seav_document", {"action": "verify", "cv": "a", "pages": [1]}),  # a parameter of render
        ("seav_document", {"action": "optimize", "cv": "a", "goal": "tout_effacer"}),  # not a goal
        ("seav_document", {"action": "optimize", "cv": "a", "target_fill": 120}),  # beyond a page
        ("seav_document", {"action": "optimize", "cv": "a", "priority": "vitesse"}),
        ("seav_document", {"action": "fill", "cv": "a", "goal": "une_page"}),  # a parameter of optimize
        ("seav_document", {"action": "delete_unique", "cv": "a"}),  # a batch: `cvs`, not one CV
        ("seav_document", {"action": "delete_unique", "cvs": []}),  # none given means every unique CV: leave it out
        ("seav_document", {"action": "delete", "cv": "a", "cvs": ["b"]}),
        ("seav_themes", {"action": "get"}),  # which theme?
        ("seav_themes", {"action": "create", "name": "x"}),  # a CV or settings
        ("seav_themes", {"action": "create", "name": "x", "from_cv": "a", "apparence": {}}),  # not both
        ("seav_themes", {"action": "list", "scope": "everything"}),
        ("seav_themes", {"action": "list", "cv": "a"}),  # a parameter of apply
        ("seav_themes", {"action": "apply", "cvs": []}),
        ("seav_themes", {"action": "import"}),  # which file?
        ("seav_themes", {"action": "rename", "theme": "a"}),  # to what?
        ("seav_themes", {"action": "delete", "theme": "a", "file": "x"}),
        ("seav_document", {"action": "list", "theme": "bubble"}),  # a parameter of create
        ("seav_document", {"action": "create", "name": "x", "surtitre": "y"}),  # a parameter of set
        ("seav_document", {"action": "set", "cv": "a", "surtitre": "y" * 81}),
        ("seav_appearance", {"action": "set", "cv": "a"}),
        ("seav_validate", {"action": "cv"}),
        ("seav_export", {"action": "pdf"}),
        ("seav_export", {"action": "docx"}),  # no CV
        ("seav_export", {"action": "docx", "cv": "a", "formats": ["ats"]}),  # a Word file has no format
        ("seav_appearance", {"action": "apply_template", "cv": "a"}),  # no template
        ("seav_appearance", {"action": "templates", "cv": "a"}),  # takes nothing
        ("seav_export", {"action": "pdf", "cv": "a", "cvs": ["b"]}),
        ("seav_export", {"action": "restore"}),
        ("seav_export", {"action": "data_package"}),  # no destination
        ("seav_generate", {"action": "generate"}),  # for which job?
        ("seav_generate", {"action": "plan", "offer": "x", "strategy": "random"}),
        ("seav_generate", {"action": "plan", "offer": "x", "allow_content_enrichment": True}),  # generate only
        ("seav_generate", {"action": "generate", "offer": "x", "target_fill": 20}),
        ("seav_items", {"action": "confirm"}),  # nothing named
        ("seav_items", {"action": "confirm", "trust": "certain"}),  # not a level
        ("seav_items", {"action": "undo"}),  # which lot?
        ("seav_items", {"action": "resolve", "id": "e1"}),  # which value stays?
        ("seav_items", {"action": "reassess", "sources": [{"name": "x"}]}),  # a document is text or a file
        ("seav_items", {"action": "reassess", "sources": [{"markdown": "x", "path": "y"}]}),
        ("seav_items", {"action": "delete", "ids": ["a"], "lot": "lot-1"}),  # a parameter of the group actions
        ("seav_import", {"action": "apply", "data": {}, "validation_mode": "lax"}),
        ("seav_import", {"action": "template", "trust": "document"}),
        ("seav_search", {"action": "index", "depth": 3}),
        ("seav_profile", {"action": "get", "preferences": {}}),  # a parameter of set_preferences
    ],
)
def test_invalid_arguments_are_refused_before_seav(tool, arguments):
    refused(CONFIG, tool, arguments, "invalid_input")  # the stand-in would have echoed a call that got through


def test_a_dry_run_is_sent_to_seav_which_answers_without_writing(tmp_path, monkeypatch):
    log = tmp_path / "requests.log"
    monkeypatch.setenv("FAKE_SEAV_LOG", str(log))
    sent = call(CONFIG, "seav_items", {"action": "archive", "ids": ["a"]}, CallContext(dry_run=True))
    assert sent["dry_run"] is True and sent["op"] == "items.archive"  # SeaV itself decides: it checks, never writes


# ------------------------------------------------------------------------------------------------ permissions


def test_read_only_keeps_status_search_and_validation_and_blocks_the_rest():
    config = make_config(seav={"command": FAKE, "read_only": True})
    for tool, arguments in (
        ("seav_profile", {"action": "get"}),
        ("seav_items", {"action": "delete", "ids": ["a"], "confirm": True}),
        ("seav_document", {"action": "list"}),
        ("seav_export", {"action": "pdf", "cv": "a"}),
        ("seav_import", {"action": "preview", "data": {}}),
    ):
        refused(config, tool, arguments, "permission_denied")
    assert call(config, "seav_status", {})["revision"] == "abc"
    assert call(config, "seav_search", {"action": "list"})["op"] == "items.list"
    assert call(config, "seav_validate", {"action": "workspace"})["op"] == "validate.workspace"


# ------------------------------------------------------------------------------------------------ results and errors


def test_what_waits_for_confirmation_is_a_result_not_an_error():
    asked = call(CONFIG, "seav_items", {"action": "delete", "ids": ["a"]})
    assert asked["needs_confirmation"] is True and asked["done"] is False
    assert call(CONFIG, "seav_items", {"action": "delete", "ids": ["a"], "confirm": True})["args"]["confirm"] is True
    assert call(CONFIG, "seav_export", {"action": "restore", "backup": "b1"})["needs_confirmation"] is True
    assert call(CONFIG, "seav_document", {"action": "restore", "cv": "a"})["needs_confirmation"] is True
    assert call(CONFIG, "seav_document", {"action": "restore", "cv": "a", "confirm": True})["args"]["confirm"] is True


@pytest.mark.parametrize(
    ("target", "code", "text"),
    [
        ("conflict", "tool_error", "def"),  # the current revision reaches the assistant
        ("locked", "tool_error", "en cours"),
        ("nodata", "unavailable", "pas encore de données"),
        ("denied", "permission_denied", "dossier autorisé"),
        ("boom", "internal", "KeyError"),
        ("silent", "connection_error", "no answer"),
    ],
)
def test_errors_keep_a_stable_code_and_the_details_an_assistant_needs(target, code, text):
    error = refused(CONFIG, "seav_document", {"action": "get", "cv": target}, code)
    assert text in error.message
    if target == "conflict":
        assert "seav_status" in (error.hint or "")


def test_no_answer_in_time_is_a_timeout():
    config = make_config(seav={"command": FAKE, "timeout_s": 1})
    refused(config, "seav_document", {"action": "get", "cv": "slow"}, "timeout")


# ------------------------------------------------------------------------------------------------ folders


def test_files_and_folders_must_be_in_an_allowed_folder_and_are_sent_as_allow_dirs(tmp_path):
    cvs, other = tmp_path / "cvs", tmp_path / "other"
    cvs.mkdir()
    other.mkdir()
    config = make_config(seav={"command": FAKE}, shrimpit={"allowed_dirs": [str(cvs)]})
    sent = call(config, "seav_import", {"action": "preview", "path": str(cvs / "cv.md")})
    assert sent["args"] == {"path": str((cvs / "cv.md").resolve())} and sent["allow_dirs"] == [str(cvs.resolve())]
    sent = call(config, "seav_export", {"action": "pdf", "cv": "a", "dest_dir": str(cvs)})
    assert sent["args"]["dest_dir"] == str(cvs.resolve())
    sent = call(config, "seav_themes", {"action": "export", "theme": "bubble", "file": str(cvs / "b.seavtheme")})
    assert sent["args"]["file"] == str((cvs / "b.seavtheme").resolve()) and sent["allow_dirs"] == [str(cvs.resolve())]
    refused(config, "seav_themes", {"action": "import", "file": str(other / "b.seavtheme")}, "permission_denied")
    sent = call(
        config, "seav_document", {"action": "verify", "cv": "a", "formats": ["ats"], "file": str(cvs / "a.pdf")}
    )
    assert sent["args"]["file"] == str((cvs / "a.pdf").resolve()) and sent["allow_dirs"] == [str(cvs.resolve())]
    sent = call(config, "seav_document", {"action": "render", "cv": "a", "dest_dir": str(cvs)})
    assert sent["args"]["dest_dir"] == str(cvs.resolve())
    refused(config, "seav_document", {"action": "render", "cv": "a", "dest_dir": str(other)}, "permission_denied")
    for tool, arguments in (
        ("seav_import", {"action": "apply", "path": str(other / "cv.md")}),
        ("seav_import", {"action": "apply", "path": str(cvs / ".." / "other" / "cv.md")}),
        ("seav_export", {"action": "data_package", "dest_dir": str(other)}),
        ("seav_library", {"action": "export", "dest_dir": str(tmp_path)}),
    ):
        refused(config, tool, arguments, "permission_denied")
    sent = call(
        config,
        "seav_items",
        {"action": "reassess", "sources": [{"name": "cv", "path": str(cvs / "cv.md")}, {"markdown": "Rust"}]},
    )
    assert sent["args"]["sources"][0]["path"] == str((cvs / "cv.md").resolve())
    assert sent["allow_dirs"] == [str(cvs.resolve())]  # the documents of a re-evaluation follow the same rule
    refused(
        config,
        "seav_items",
        {"action": "reassess", "sources": [{"path": str(other / "cv.md")}]},
        "permission_denied",
    )
    refused(config, "seav_import", {"action": "apply", "path": "cv.md"}, "invalid_input")  # relative
    one_off = CallContext(extra_dirs=(str(other),))  # `--allow-dir`, given by a human on the command line
    assert call(config, "seav_import", {"action": "preview", "path": str(other / "cv.md")}, one_off)["args"]["path"]
    # no file argument: no folder is handed to SeaV
    assert call(config, "seav_export", {"action": "pdf", "cv": "a"})["allow_dirs"] == []


# ------------------------------------------------------------------------------------------------ CLI and MCP


def test_cli_builds_the_same_calls(capsys):
    cfg.save_config(CONFIG)

    def run_cli(*argv):
        assert main([*argv, "--json"]) == 0
        return json.loads(capsys.readouterr().out)

    assert run_cli("seav", "status")["revision"] == "abc"  # the default action is get
    sent = run_cli("seav", "items", "delete", "--set", 'ids=["a"]', "--confirm")
    assert (sent["op"], sent["args"]) == ("items.delete", {"ids": ["a"], "confirm": True})
    sent = run_cli("seav", "document", "get", "--cv", "offre")
    assert (sent["op"], sent["args"]) == ("document.get", {"cv": "offre"})
    sent = run_cli("seav", "search", "find", "--args", '{"query": "rust"}', "--library", "fr")
    assert sent["args"] == {"query": "rust", "library": "fr"}
    assert main(["seav", "document", "get", "--json"]) == 6  # the validation is the MCP one: no cv
    assert main(["seav", "items", "add", "--set", "entries"]) == 6  # not KEY=VALUE


def test_the_mcp_server_offers_the_tools_and_forwards_the_policy(tmp_path):
    cfg.save_config(CONFIG)

    async def scenario():
        async with Client(server_params(tmp_path)) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools if t.name.startswith("seav_")}
            assert len(tools) == 12 and all(len(t.description) <= 3000 for t in tools.values())
            assert {n for n, t in tools.items() if t.annotations.read_only_hint} == READ_TOOLS
            assert (
                "never invent" in tools["seav_items"].description and "confirm=true" in tools["seav_items"].description
            )
            assert "seav_generate" in client.instructions and "Never invent" in client.instructions
            guides = {r.uri: r for r in (await client.list_resources()).resources}
            assert set(guides) == {f"seav://guide/{n}" for n in ("generate-cv", "confidence", "saving-calls")}
            text = (await client.read_resource("seav://guide/generate-cv")).contents[0].text
            assert "seav_generate" in text and "missing_skills" in text
            prompts = {p.name: p for p in (await client.list_prompts()).prompts}
            assert set(prompts) == {"seav_generate_cv", "seav_import_my_cv", "seav_review_pending"}
            made = await client.get_prompt("seav_generate_cv", {"offer": "Dev Python {x}", "theme": "bubble"})
            assert (
                "Dev Python {x}" in made.messages[0].content.text and "(theme: bubble)" in made.messages[0].content.text
            )
            with pytest.raises(Exception, match="offer"):
                await client.get_prompt("seav_generate_cv", {})
            with pytest.raises(Exception, match="Unknown resource"):
                await client.read_resource("seav://guide/other")
            status = await client.call_tool("reefkit_status", {})
            assert status.structured_content["connectors"]["seav"] == "available"
            started = await client.call_tool("seav_validate", {"action": "final", "cv": "offre"})
            assert not started.is_error and started.structured_content["op"] == "validate.final"
            asked = await client.call_tool("seav_document", {"action": "delete", "cv": "offre"})
            assert not asked.is_error and asked.structured_content["needs_confirmation"] is True
            asked = await client.call_tool("seav_themes", {"action": "delete", "theme": "mon-theme"})
            assert not asked.is_error and asked.structured_content["needs_confirmation"] is True
            asked = await client.call_tool("seav_document", {"action": "delete_unique"})
            assert not asked.is_error and asked.structured_content["needs_confirmation"] is True
            bad = await client.call_tool("seav_document", {"action": "get"})
            assert bad.is_error and payload(bad)["error"]["code"] == "invalid_input"

    run(scenario())
