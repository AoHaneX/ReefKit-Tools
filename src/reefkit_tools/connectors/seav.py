"""SeaV: the professional library, the CVs, imports, PDF exports and quality checks of the CV maker.

ReefKit Tools holds no CV logic. Each call runs ``SeaV.exe --api`` with one JSON request. SeaV reads and writes its own
workspace (YAML files, an all-or-nothing write with a backup and a short write lock), whether or not its window is
open; an open window follows what an assistant writes. Folders are checked here against the ones the user allowed, then
sent to SeaV as ``allow_dirs`` so that it checks them again before it reads or writes a file.

The eleven tools are grouped (one per domain, an ``action`` inside): few descriptions for a model to read, and one table,
``_Rule``, that both validates a call and documents it. Reading tools are ``read``; a tool that can change anything is
``write`` (the MCP read-only hint is then honest), so a read-only setup keeps status, search and validation.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Annotated, Any, ClassVar, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from reefkit_tools.connectors.base import CallContext, Connector, Permission, Status, ToolSpec
from reefkit_tools.core import discovery
from reefkit_tools.core.configuration import SeavConfig
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.permissions import resolve_inside

INNO_APP_ID = "{4FE72B6D-DCC5-4334-8BC4-1BF720CD1821}"
EXE = "SeaV.exe"
API = 1
# Where the installed application says it offers the interface.
MARKER = Path("_internal") / "seav" / "assets" / "agent.json"

# SeaV's error codes, in ReefKit Tools' own terms.
_ERRORS = {
    "invalid_input": "invalid_input",
    "not_found": "invalid_input",
    "unsupported": "invalid_input",
    "permission_denied": "permission_denied",
    "conflict": "tool_error",
    "locked": "tool_error",
    "data_error": "tool_error",
    "io_error": "tool_error",
    "not_configured": "unavailable",
    "internal": "internal",
}
_HINTS = {
    "conflict": "Read the data again (seav_status get) and redo the change on what is there now.",
    "locked": "Another change is being written: wait a few seconds and repeat.",
    "not_configured": "Ask the user to open SeaV once: it creates its workspace on first start.",
    "permission_denied": "Allow the folder with `reefkit-tools config add-dir <folder>`.",
}

Ref = Annotated[str, Field(min_length=1, max_length=64, description="Item or CV id, as returned by SeaV")]
Code = Annotated[str, Field(min_length=1, max_length=20, description="Library (language) code: fr, en…")]
Label = Annotated[str, Field(min_length=1, max_length=60)]
Source = Annotated[str, Field(min_length=1, max_length=300, description="Where it comes from (document, link, user)")]
Query = Annotated[
    str,
    Field(
        min_length=1,
        max_length=6000,
        description="Words (find: 300 characters at most); a whole job offer with mode=ranked",
    ),
]
Revision = Annotated[
    str, Field(min_length=1, max_length=64, description="revision of seav_status: refuses a stale write")
]
Kind = Literal[
    "lien", "langue", "formation", "experience", "mission", "competence", "pastille", "projet", "certification",
    "interet", "transversale", "complement", "recommandation",
    "experience.realisations", "experience.resultats", "experience.technologies",
    "formation.acquis", "formation.competences", "formation.travaux", "formation.technologies",
    "projet.realisations", "projet.responsabilites", "projet.resultats", "projet.technologies", "projet.liens",
    "certification.competences",
]  # fmt: skip
Section = Literal[
    "profil", "competences", "experiences", "projets", "formation", "langues", "certifications", "centres_interet",
    "competences_transversales", "complements",
]  # fmt: skip
Layout = Literal["graphique", "ats"]
Trust = Literal["utilisateur", "cv_fourni", "document", "dit_a_l_ia", "reformulation", "deduit", "incertain"]
Validation = Literal["automatic", "assisted", "strict"]
Fields = Annotated[dict[str, Any], Field(description="Field names per kind: seav_status schema")]
Ids = Annotated[list[Ref], Field(min_length=1, max_length=100)]


class _P(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Rule(NamedTuple):
    """What one action of a grouped tool sends (``op``) and which parameters it takes."""

    op: str
    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    one_of: tuple[str, ...] = ()  # exactly one of these
    same_as: str = ""  # takes what this other action takes too (a shorter description)


class _Grouped(_P):
    """A tool with an ``action``: each action takes only its own parameters, so a misplaced one is refused."""

    RULES: ClassVar[dict[str, _Rule]]
    action: str  # narrowed to a Literal by every tool
    compact: bool | None = Field(None, description="Every action: a shorter answer (ids and short labels, nothing that only repeats); repeat without it for everything")  # fmt: skip

    @model_validator(mode="after")
    def _per_action(self) -> _Grouped:
        action, rule = self.action, self.RULES[self.action]
        given = {k for k in self.model_fields_set if k != "action" and getattr(self, k) is not None}
        missing = [k for k in rule.required if k not in given]
        if missing:
            raise ValueError(f"{action} needs {', '.join(missing)}")
        if rule.one_of and len(given & set(rule.one_of)) != 1:
            raise ValueError(f"{action} needs exactly one of {', '.join(rule.one_of)}")
        also = self.RULES[rule.same_as] if rule.same_as else rule
        stray = sorted(
            given - {*rule.required, *rule.optional, *rule.one_of, *also.required, *also.optional, "compact"}
        )
        if stray:
            raise ValueError(f"{action} does not take {', '.join(stray)}")
        return self


def _doc(rules: dict[str, _Rule]) -> str:
    """``action(required*, optional…)`` for each action: the description cannot drift from the validation."""
    parts = []
    for action, rule in rules.items():
        names = [f"{n}*" for n in rule.required]
        names += ["|".join(rule.one_of) + "*"] if rule.one_of else []
        names += [f"…{rule.same_as}"] if rule.same_as else []
        names += list(rule.optional)
        parts.append(f"{action}({', '.join(names)})")
    return " ".join(parts)


# ---------------------------------------------------------------------------------------------- entries


class NewItem(_P):
    kind: Kind
    fields: Fields
    parent: Ref | None = Field(None, description="mission: its experience; pastille: its skill group; formation.acquis…: its formation (the same for projects, experiences, certifications)")  # fmt: skip
    position: Annotated[int, Field(ge=0, le=10_000)] | None = None
    source: Source | None = None


class ItemChange(_P):
    id: Ref
    fields: Fields


class NewTranslation(_P):
    id: Ref = Field(description="The element of `library` that is translated")
    target: Code | None = Field(None, description="Language of the translation (default: the call's `target`)")
    fields: Fields = Field(description="The texts written in the target language")


class Reword(_P):
    id: Ref
    text: Annotated[str, Field(min_length=1, max_length=4_000)]
    field: Annotated[str, Field(min_length=1, max_length=32)] | None = Field(None, description="Default: texte")


class Unreword(_P):
    id: Ref
    field: Annotated[str, Field(min_length=1, max_length=32)] | None = Field(None, description="Default: all fields")


class ExperienceChoice(_P):
    id: Ref
    missions: Ids | Literal["all"] = "all"


class OriginalDocument(_P):
    name: Annotated[str, Field(max_length=120)] | None = None
    markdown: Annotated[str, Field(min_length=1, max_length=2_000_000)] | None = None
    path: str | None = Field(None, description="a .md, .txt, .json or .csv file inside an allowed folder")

    @model_validator(mode="after")
    def _one(self) -> OriginalDocument:
        if (self.markdown is None) == (self.path is None):
            raise ValueError("a source document is {name?, markdown} or {name?, path}")
        return self


class ProfileFields(_P):
    nom: Annotated[str, Field(max_length=200)] | None = None
    email: Annotated[str, Field(max_length=200)] | None = None
    telephone: Annotated[str, Field(max_length=100)] | None = None
    github: Annotated[str, Field(max_length=300)] | None = None
    localisation: Annotated[str, Field(max_length=200)] | None = None
    disponibilite: Annotated[str, Field(max_length=200)] | None = None
    methode: Annotated[str, Field(max_length=2000)] | None = None


# ---------------------------------------------------------------------------------------------- grouped tools

_LIB = ("library",)
_WRITE = ("library", "base_revision")
_IMPORT = (
    "validation_mode",
    "trust",
    "confirm_explicit_facts",
    "review_uncertain_facts",
    "detect_conflicts",
    "uncertain",
)
_GROUP = ("source", "lot", "origin", "kinds", "trust")  # a group of items à confirmer, to confirm or re-read at once


class StatusParams(_Grouped):
    RULES = {
        "get": _Rule("status.get"),
        "schema": _Rule("status.schema"),
        "journal": _Rule("status.journal", (), ("limit",)),
        "preferences": _Rule("prefs.get"),
    }
    action: Literal["get", "schema", "journal", "preferences"] = "get"
    limit: Annotated[int, Field(ge=1, le=200)] | None = None


class ProfileParams(_Grouped):
    RULES = {
        "get": _Rule("profile.get", (), ("library", "include_items")),
        "update": _Rule("profile.update", ("fields",), ("library", "base_revision", "confirm")),
        "set_preferences": _Rule("prefs.set", (), ("preferences", "reset", "base_revision")),
    }
    action: Literal["get", "update", "set_preferences"]
    library: Code | None = None
    include_items: bool | None = Field(None, description="get: with every item, not only the counts")
    fields: ProfileFields | None = Field(None, description="update: identity fields; replacing one needs confirm")
    preferences: dict[str, Any] | None = Field(None, description="set_preferences: the « Génération avec une IA » settings to change (a partial object, groups merge; the status action preferences reads them): language, theme, formats, preferred_pages, max_pages, target_fill, strategy, priority, detail, include, editorial, autonomy (validation: automatic|assisted|strict, …), instruction (free text, never above a permission or a security rule)")  # fmt: skip
    reset: bool | None = Field(None, description="set_preferences: back to the defaults")
    base_revision: Revision | None = None
    confirm: bool | None = None


class LibraryParams(_Grouped):
    RULES = {
        "list": _Rule("library.list"),
        "create": _Rule("library.create", ("code",), ("label", "copy_from", "base_revision")),
        "update": _Rule("library.update", (), ("code", "label", "default", "archived", "base_revision")),
        "delete": _Rule("library.delete", ("library",), ("confirm", "base_revision")),
        "export": _Rule("library.export", (), ("library", "format", "dest_dir")),
        "import": _Rule(
            "library.import", (), ("code", "label", "mode", "confirm", "base_revision"), one_of=("text", "path")
        ),
    }
    action: Literal["list", "create", "update", "delete", "export", "import"]
    code: Code | None = Field(None, description="create: new library; update: the one to change (default: the default)")
    library: Code | None = Field(None, description="delete, export: the library")
    label: Label | None = None
    copy_from: Code | None = Field(None, description="create: copies a library; the copies are marked à traduire")
    default: bool | None = None
    archived: bool | None = None
    format: Literal["yaml", "json", "markdown"] | None = None
    dest_dir: str | None = Field(None, description="export: existing folder inside an allowed folder")
    text: Annotated[str, Field(min_length=1, max_length=2_000_000)] | None = Field(None, description="import: content")
    path: str | None = Field(None, description="import: file inside an allowed folder")
    mode: Literal["new", "replace"] | None = Field(None, description="import: a new library (default) or replace one")
    base_revision: Revision | None = None
    confirm: bool | None = None


class SearchParams(_Grouped):
    RULES = {
        "find": _Rule("search.find", ("query",), ("mode", "kinds", "limit", "offset", "library")),
        "similar": _Rule("search.similar", ("kind", "fields"), ("parent", "threshold", "library")),
        "duplicates": _Rule("search.duplicates", (), ("threshold", "library")),
        "list": _Rule(
            "items.list", (), ("kinds", "parent", "status", "include_archived", "limit", "offset", "library")
        ),
        "get": _Rule("items.get", ("ids",), ("fields", "library")),
        "translations": _Rule(
            "translations.list", (), ("kinds", "target", "missing_only", "limit", "offset", "library")
        ),
        "index": _Rule("library.index", (), ("kinds", "depth", "since_revision", "library")),
        "review": _Rule("items.review", (), ("limit", "offset", "library")),
    }
    action: Literal["find", "similar", "duplicates", "list", "get", "translations", "index", "review"]
    query: Query | None = None
    kind: Kind | None = None
    kinds: Annotated[list[Kind], Field(min_length=1, max_length=30)] | None = None
    mode: Literal["all", "ranked"] | None = Field(None, description="find: all (default) every word must be there; ranked: query is a job offer or keywords, the items that answer it best first, each with its best missions, acquis, chips (a local count, you decide what to keep)")  # fmt: skip
    fields: Fields | list[Annotated[str, Field(min_length=1, max_length=40)]] | None = Field(None, description="similar: the fields of the item you are about to add; get: the names of the fields to return (default all)")  # fmt: skip
    parent: Ref | None = None
    ids: Ids | None = None
    status: Literal["any", "a_confirmer", "a_traduire", "confirmed"] | None = None
    include_archived: bool | None = None
    threshold: Annotated[float, Field(ge=0.5, le=1.0)] | None = Field(None, description="Default 0.86")
    limit: Annotated[int, Field(ge=1, le=200)] | None = None
    offset: Annotated[int, Field(ge=0, le=100_000)] | None = None
    library: Code | None = None
    target: Code | None = Field(None, description="translations: only this language (default: every other one)")
    missing_only: bool | None = Field(None, description="translations: only the elements missing in a language")
    depth: Annotated[int, Field(ge=0, le=1)] | None = Field(None, description="index: 1 adds the children of each item (missions, chips, acquis…)")  # fmt: skip
    since_revision: Revision | None = Field(None, description="index: a revision you already hold: only what was added, removed or changed since (or unchanged)")  # fmt: skip


class ItemsParams(_Grouped):
    RULES = {
        "add": _Rule(
            "items.add",
            ("entries",),
            ("source", "user_confirmed", "trust", "validation_mode", "allow_similar", *_WRITE),
        ),
        "update": _Rule("items.update", ("entries",), ("confirm", *_WRITE)),
        "set_status": _Rule("items.set_status", ("ids", "status"), ("note", *_WRITE)),
        "confirm": _Rule("items.confirm", (), ("ids", "all", *_GROUP, "confirm", *_WRITE)),
        "archive": _Rule("items.archive", ("ids",), ("restore", *_WRITE)),
        "delete": _Rule("items.delete", ("ids",), ("confirm", *_WRITE)),
        "move": _Rule("items.move", ("id", "position"), _WRITE),
        "add_translation": _Rule(
            "translations.add", ("entries",), ("target", "user_confirmed", "allow_similar", *_WRITE)
        ),
        "link": _Rule("translations.link", ("id", "with_library", "with_id"), ("confirm", *_WRITE)),
        "unlink": _Rule("translations.unlink", ("id",), _WRITE),
        "undo": _Rule("items.undo", ("lot",), ("confirm", *_WRITE)),
        "resolve": _Rule("items.resolve", ("id", "keep"), ("field", "confirm", *_WRITE)),
        "reassess": _Rule(
            "items.reassess", (), ("sources", "as_trust", "validation_mode", *_GROUP, "confirm", *_WRITE)
        ),
    }
    action: Literal["add", "update", "set_status", "confirm", "archive", "delete", "move", "add_translation", "link", "unlink", "undo", "resolve", "reassess"]  # fmt: skip
    entries: Annotated[list[NewItem], Field(min_length=1, max_length=100)] | Annotated[list[ItemChange], Field(min_length=1, max_length=100)] | Annotated[list[NewTranslation], Field(min_length=1, max_length=100)] | None = Field(None, description="add: [{kind, fields, parent?, source?}]; update: [{id, fields}]; add_translation: [{id, target?, fields}]")  # fmt: skip
    ids: Ids | None = None
    id: Ref | None = None
    position: Annotated[int, Field(ge=0, le=10_000)] | None = None
    status: Literal["a_confirmer", "a_traduire"] | None = None
    note: Annotated[str, Field(max_length=300)] | None = None
    source: Source | None = None
    user_confirmed: bool | None = Field(None, description="add: the user said these are right (trust utilisateur, usable at once)")  # fmt: skip
    trust: Trust | None = Field(None, description="add: where it comes from (default deduit: waits for the user); confirm, reassess: only the items of this level")  # fmt: skip
    validation_mode: Validation | None = Field(None, description="add, reassess: automatic (default: what the user's own CV or documents say is usable at once), assisted (only what the user gave or said), strict (everything waits)")  # fmt: skip
    lot: Annotated[str, Field(min_length=1, max_length=64)] | None = Field(None, description="confirm, reassess: the lot an import or addition returned; undo: the lot to take back (an import or addition is deleted with confirm, a grouped confirmation val-… waits again)")  # fmt: skip
    origin: Literal["utilisateur", "assistant", "import"] | None = Field(None, description="confirm, reassess: only the items made this way")  # fmt: skip
    kinds: Annotated[list[Kind], Field(min_length=1, max_length=30)] | None = Field(None, description="confirm, reassess: only these kinds")  # fmt: skip
    keep: Literal["existing", "imported"] | None = Field(None, description="resolve: the value that stays (imported needs confirm)")  # fmt: skip
    field: Annotated[str, Field(min_length=1, max_length=64)] | None = Field(None, description="resolve: one field only")  # fmt: skip
    sources: Annotated[list[OriginalDocument], Field(min_length=1, max_length=20)] | None = Field(None, description="reassess: the user's original documents ({name, markdown|path}): what they say word for word becomes usable; without any, nothing is claimed verified")  # fmt: skip
    as_trust: Literal["cv_fourni", "document", "dit_a_l_ia"] | None = Field(None, description="reassess: the level given to what a source confirms (default cv_fourni)")  # fmt: skip
    allow_similar: bool | None = Field(None, description="add: even what looks like an existing item")
    all: bool | None = Field(None, description="confirm: everything à confirmer (or name a group: source, lot, origin, kinds, trust; confirm without confirm=true shows the group first)")  # fmt: skip
    restore: bool | None = Field(None, description="archive: bring back")
    library: Code | None = Field(None, description="The library of the elements (add_translation, link, unlink: the source language)")  # fmt: skip
    target: Code | None = Field(None, description="add_translation: language of the new versions")
    with_library: Code | None = Field(None, description="link: the library of the other version")
    with_id: Ref | None = Field(None, description="link: the element of the other library")
    base_revision: Revision | None = None
    confirm: bool | None = None

    @model_validator(mode="after")
    def _entry_shape(self) -> ItemsParams:
        if self.action == "confirm" and not (self.ids or self.all or any(getattr(self, n) for n in _GROUP)):
            raise ValueError("confirm needs ids, all, or a group (source, lot, origin, kinds, trust)")
        if self.action == "confirm" and self.ids and self.all:
            raise ValueError("confirm takes ids or all, not both")
        if self.action == "add" and self.entries and not all(isinstance(e, NewItem) for e in self.entries):
            raise ValueError("add entries are {kind, fields, parent?, position?, source?}")
        if self.action == "update" and self.entries and not all(isinstance(e, ItemChange) for e in self.entries):
            raise ValueError("update entries are {id, fields}")
        if (
            self.action == "add_translation"
            and self.entries
            and not all(isinstance(e, (NewTranslation, ItemChange)) for e in self.entries)
        ):
            raise ValueError("add_translation entries are {id, target?, fields}")
        return self


class ImportParams(_Grouped):
    RULES = {
        "template": _Rule("import.template", (), ("with_library", "library")),
        "preview": _Rule(
            "import.preview",
            (),
            ("allow_similar", "user_confirmed", *_IMPORT, "source", "library"),
            one_of=("data", "markdown", "path"),
        ),
        "apply": _Rule(
            "import.apply",
            (),
            ("allow_similar", "user_confirmed", *_IMPORT, "source", *_WRITE),
            one_of=("data", "markdown", "path"),
        ),
    }
    action: Literal["template", "preview", "apply"]
    data: dict[str, Any] | None = Field(None, description="Draft as JSON (identity, experiences, competences… of the template)")  # fmt: skip
    markdown: Annotated[str, Field(min_length=1, max_length=2_000_000)] | None = None
    path: str | None = Field(None, description=".md, .txt or .json file inside an allowed folder")
    with_library: bool | None = Field(None, description="template: filled with the current library")
    allow_similar: bool | None = Field(None, description="Add even what looks like an existing item")
    user_confirmed: bool | None = Field(
        None, description="apply: the user checked the data (everything usable at once)"
    )
    validation_mode: Validation | None = Field(None, description="automatic (default): what the user's CV or document says is usable at once, doubts (no period…) and uncertain items wait; assisted: only what the user gave or said; strict: everything waits")  # fmt: skip
    trust: Literal["cv_fourni", "document", "dit_a_l_ia"] | None = Field(None, description="where the data comes from (default: document for a file or markdown, dit_a_l_ia for data)")  # fmt: skip
    confirm_explicit_facts: bool | None = Field(None, description="false: nothing is usable at once, whatever the mode")
    review_uncertain_facts: bool | None = Field(None, description="false: the doubts the engine finds are not listed either")  # fmt: skip
    detect_conflicts: bool | None = Field(None, description="false: a value that contradicts the library is not kept beside it (default true: both are kept, items.resolve settles)")  # fmt: skip
    uncertain: Annotated[list[str], Field(max_length=100)] | None = Field(None, description="texts or labels you are not sure of: they wait for the user")  # fmt: skip
    source: Source | None = None
    library: Code | None = None
    base_revision: Revision | None = None


class DocumentParams(_Grouped):
    RULES = {
        "list": _Rule("document.list", (), ("type", "provenance")),
        "get": _Rule("document.get", ("cv",)),
        "preview": _Rule("document.preview", ("cv",), ("layout", "parts")),
        "compose": _Rule(
            "document.compose",
            (),
            ("settings", "select", "reword", "look", "check", "base_revision"),
            one_of=("cv", "create"),
        ),
        "create": _Rule(
            "document.create",
            ("name",),
            (
                "library",
                "copy_from",
                "select",
                "format",
                "type",
                "title",
                "hook",
                "max_pages",
                "theme",
                "base_revision",
            ),
        ),
        "rename": _Rule("document.rename", ("cv", "name"), ("base_revision",)),
        "delete": _Rule("document.delete", ("cv",), ("confirm", "base_revision")),
        "delete_unique": _Rule("document.delete_unique", (), ("cvs", "confirm", "base_revision")),
        "set": _Rule(
            "document.set",
            ("cv",),
            ("title", "hook", "surtitre", "max_pages", "format", "type", "sections", "section_titles", "base_revision"),
        ),  # fmt: skip
        "select": _Rule(
            "document.select",
            ("cv",),
            (
                "layout",
                "mode",
                "all",
                "experiences",
                "competences",
                "pastilles",
                "details",
                "projets",
                "formations",
                "langues",
                "certifications",
                "centres_interet",
                "competences_transversales",
                "complements",
                "liens",
                "base_revision",
            ),
        ),  # fmt: skip
        "reword": _Rule("document.reword", ("cv",), ("entries", "clear", "base_revision")),
        "fill": _Rule("document.fill", ("cv",), ("formats", "verify", "advice")),
        "unused": _Rule("document.unused", ("cv",), ("format", "limit")),
        "compare": _Rule(
            "document.compare", ("cv",), ("format", "limit", "layout_diff", "measure"), ("with_cv", "with_backup")
        ),
        "diagnose": _Rule(
            "document.diagnose",
            (),
            ("formats", "measure", "detail", "target_fill", "only_issues"),
            ("cv", "cvs", "all"),
        ),
        "suggest": _Rule(
            "document.suggest",
            ("cv",),
            ("format", "offer", "limit", "measure", "confirmed_only", "include_pending", "draft_mode"),
        ),
        "improve": _Rule(
            "document.improve",
            ("cv",),
            (
                "mode",
                "goal",
                "target_fill",
                "priority",
                "formats",
                "lock",
                "offer",
                "max_iterations",
                "preserve_theme",
                "preserve_content",
                "confirmed_only",
                "include_pending",
                "draft_mode",
                "min_font_pt",
                "max_font_pt",
                "apply",
                "confirm",
                "base_revision",
            ),
        ),  # fmt: skip
        "restore": _Rule("document.restore", ("cv",), ("backup", "list_backups", "confirm", "base_revision")),
        "verify": _Rule("document.verify", ("cv",), ("formats", "file")),
        "render": _Rule("document.render", ("cv",), ("format", "pages", "width", "dest_dir")),
        "optimize": _Rule(
            "document.optimize",
            ("cv",),
            ("goal", "formats", "target_fill", "priority", "advice", "apply", "confirm", "base_revision"),
        ),
    }
    action: Literal["list", "get", "preview", "compose", "create", "rename", "delete", "delete_unique", "set", "select", "reword", "fill", "unused", "compare", "optimize", "diagnose", "suggest", "improve", "restore", "verify", "render"]  # fmt: skip
    cv: Ref | None = None
    cvs: Annotated[list[Ref], Field(min_length=1, max_length=100)] | None = Field(None, description="delete_unique: these unique CVs only (default: every unique CV); diagnose: these CVs (at most 30)")  # fmt: skip
    type: Literal["reference", "unique"] | None = Field(None, description="list: only this type; create/set: reference (a CV to keep, default) or unique (made for one application)")  # fmt: skip
    provenance: Literal["assistant", "manual"] | None = Field(None, description="list: only the CVs made by an assistant or by the user")  # fmt: skip
    name: Annotated[str, Field(min_length=1, max_length=80)] | None = None
    library: Code | None = None
    copy_from: Ref | None = Field(None, description="create: copies this CV")
    select: Literal["none", "all"] | dict[str, Any] | None = Field(None, description="create: what it shows at first (none); compose: what select takes (experiences, details, pastilles, projets… and layout, mode)")  # fmt: skip
    create: dict[str, Any] | None = Field(None, description="compose: a new CV, what create takes (name, library, format, type, title, hook, max_pages, copy_from, select)")  # fmt: skip
    settings: dict[str, Any] | None = Field(None, description="compose: what set takes (title, hook, surtitre, max_pages, format, sections, section_titles)")  # fmt: skip
    reword: dict[str, Any] | None = Field(None, description="compose: what reword takes ({entries: [{id, text}], clear: [{id}]})")  # fmt: skip
    look: Annotated[str, Field(min_length=1, max_length=40)] | None = Field(None, description="compose: a theme or retouch (id or name, seav_themes list); without it a new CV gets the user's preferred theme")  # fmt: skip
    theme: Annotated[str, Field(min_length=1, max_length=80)] | None = Field(None, description="create: a theme (id or name) instead of the user's preferred one; none for no theme")  # fmt: skip
    surtitre: Annotated[str, Field(max_length=80)] | None = Field(None, description="set: the small line above the name in the graphic header (e.g. PYTHON · BACKEND); empty removes it. Its look belongs to the theme")  # fmt: skip
    check: bool | None = Field(
        None, description="compose: add the quality checks of the CV to the answer (default true)"
    )
    parts: Annotated[list[str], Field(min_length=1, max_length=20)] | None = Field(None, description="preview: only these parts (experiences, formations, projets…)")  # fmt: skip
    formats: Annotated[list[Layout], Field(min_length=1, max_length=2)] | None = Field(None, description="fill: default the CV's own format; optimize, improve, diagnose, verify: default both, each on its own density (niveau, niveau_ats)")  # fmt: skip
    verify: bool | None = Field(None, description="fill: check that every selected text is in the printed one")  # fmt: skip
    advice: bool | None = Field(None, description="fill, optimize: list what the library could still add when there is room (offered to the user, never added by itself)")  # fmt: skip
    limit: Annotated[int, Field(ge=1, le=100)] | None = Field(None, description="unused, compare: at most this many per list (default 12)")  # fmt: skip
    with_cv: Ref | None = Field(None, description="compare: the other CV (same library)")
    goal: Literal["auto", "une_page", "deux_pages", "libre", "lisibilite", "espace", "one_page", "two_pages", "readability", "space", "fill"] | None = Field(None, description="optimize: default une_page; improve: default auto; auto takes the fewest pages that read well (one or two) and fills them")  # fmt: skip
    target_fill: Annotated[int, Field(ge=60, le=98)] | None = Field(None, description="optimize: % of the last page to fill (the CV's own, else 90; the app's presets are 80 airy, 90 balanced, 95 dense)")  # fmt: skip
    priority: Literal["equilibre", "lisibilite", "espaces", "balance", "text", "readability", "spacing"] | None = Field(None, description="optimize, improve: equilibre/balance (default) and lisibilite/text/readability grow the text first, up to a comfortable size; espaces/spacing grow the gaps first (the older way)")  # fmt: skip
    apply: bool | None = Field(None, description="optimize: false only reports (default true: the density is saved); improve: true writes (default false: a report on a copy); the verdict: improved, no_change, regression, insufficient_content, render_unavailable, timeout, measurement_failed, not_fitting (only when the content really does not fit), with retryable and available_actions; a failed print is never not_fitting")  # fmt: skip
    detail: Literal["ids", "summary", "full"] | None = Field(None, description="diagnose: how much of each issue is told (default summary); ids is the cheapest")  # fmt: skip
    measure: bool | None = Field(None, description="diagnose, suggest: print to measure (default true; false judges the settings only); compare: print both CVs and compare pages, fill, issues")  # fmt: skip
    only_issues: bool | None = Field(None, description="diagnose cvs/all: list only the CVs that need work (default true; the others are in clean)")  # fmt: skip
    offer: Annotated[str, Field(max_length=6000)] | None = Field(None, description="suggest, improve: the text of a job offer, to rank and filter what the library adds or (mode full) what stays")  # fmt: skip
    lock: Annotated[list[Literal["theme", "layout", "colors", "fonts", "banner", "content", "pages"]], Field(max_length=7)] | None = Field(None, description="improve: what must not change (layout: nothing to do in mode layout; pages: refuse a result that changes the page limit; content: no enrich/full)")  # fmt: skip
    max_iterations: Annotated[int, Field(ge=1, le=6)] | None = Field(None, description="improve: rounds of additions at most (default 3); the work also stops by itself at no progress or at a regression")  # fmt: skip
    preserve_theme: bool | None = Field(None, description="improve: always true (the look is never changed: seav_themes apply does that)")  # fmt: skip
    preserve_content: bool | None = Field(None, description="improve: true with mode layout (default); false with enrich and full")  # fmt: skip
    confirmed_only: bool | None = Field(None, description="suggest, improve: only what the user confirmed (default true); what is held back is counted in pending_relevant, never added")  # fmt: skip
    include_pending: bool | None = Field(None, description="suggest, improve: also offer the items still « à confirmer » (marked to_confirm); they are never confirmed for the user and an export stays refused until they are")  # fmt: skip
    draft_mode: bool | None = Field(None, description="suggest, improve: a draft: include_pending, the answer says it is a draft")  # fmt: skip
    min_font_pt: Annotated[float, Field(ge=5, le=14)] | None = Field(None, description="improve: the running text never goes under this size (pt)")  # fmt: skip
    max_font_pt: Annotated[float, Field(ge=6, le=16)] | None = Field(None, description="improve: the running text never goes over this size (pt)")  # fmt: skip
    backup: Annotated[str, Field(min_length=1, max_length=120)] | None = Field(None, description="restore: a folder name from list_backups, or last (default: the newest that differs); the restore of improve gives it")  # fmt: skip
    list_backups: bool | None = Field(None, description="restore: only list the backups that hold this CV")  # fmt: skip
    with_backup: Annotated[str, Field(min_length=1, max_length=120)] | None = Field(None, description="compare: the same CV in a backup (a folder name, or last)")  # fmt: skip
    layout_diff: bool | None = Field(None, description="compare: also what differs in the layout (text size, gaps, page limit, look)")  # fmt: skip
    pages: Annotated[list[Annotated[int, Field(ge=1, le=20)]], Field(min_length=1, max_length=4)] | None = Field(None, description="render: page numbers to draw (default [1])")  # fmt: skip
    width: Annotated[int, Field(ge=300, le=1200)] | None = Field(None, description="render: width of the pictures in px (default 700)")  # fmt: skip
    dest_dir: str | None = Field(None, description="render: existing folder inside an allowed folder (default: output/apercus of the workspace)")  # fmt: skip
    file: str | None = Field(None, description="verify: an exported PDF in an allowed folder (one format), instead of a print")  # fmt: skip
    format: Layout | None = None
    title: Annotated[str, Field(max_length=200)] | None = Field(None, description="The target job title of this CV")
    hook: Annotated[str, Field(max_length=1000)] | None = Field(None, description="The accroche of this CV")
    max_pages: Annotated[int, Field(ge=1, le=5)] | None = None
    sections: dict[Layout, list[Section]] | None = Field(None, description="set: the sections of each format, in order")
    section_titles: dict[Section, str | None] | None = Field(None, description="set: custom titles (null: default)")
    layout: Literal["both", "graphique", "ats"] | None = Field(None, description="select: default both; preview: graphique")  # fmt: skip
    mode: Literal["replace", "add", "remove", "layout", "enrich", "full"] | None = Field(None, description="select: replace (default), add, remove; improve: layout (default: layout only, same content), enrich (adds library items that fit), full (also removes the least useful for the offer)")  # fmt: skip
    all: bool | None = Field(None, description="select: the whole library (archived items left out); diagnose: every CV")  # fmt: skip
    experiences: Annotated[list[ExperienceChoice], Field(max_length=100)] | None = None
    competences: Annotated[list[Ref], Field(max_length=100)] | None = Field(None, description="Skill group ids")
    pastilles: dict[Ref, list[Ref]] | None = Field(None, description="{group id: [chip ids]}")
    details: dict[Ref, Ids | Literal["all"]] | None = Field(None, description="select: {experience, formation, project or certification id: [ids of its réalisations, acquis, technologies… that this CV prints] | all}; nothing else of the item is printed")  # fmt: skip
    projets: Annotated[list[Ref], Field(max_length=100)] | None = None
    formations: Annotated[list[Ref], Field(max_length=100)] | None = None
    langues: Annotated[list[Ref], Field(max_length=100)] | None = None
    certifications: Annotated[list[Ref], Field(max_length=100)] | None = None
    centres_interet: Annotated[list[Ref], Field(max_length=100)] | None = None
    competences_transversales: Annotated[list[Ref], Field(max_length=100)] | None = None
    complements: Annotated[list[Ref], Field(max_length=100)] | None = None
    liens: Annotated[list[Ref], Field(max_length=100)] | None = Field(None, description="select: link ids of the header (none given: all links)")  # fmt: skip
    entries: Annotated[list[Reword], Field(min_length=1, max_length=100)] | None = Field(None, description="reword: texts worded differently for this CV only (missions, acquis, réalisations… by id)")  # fmt: skip
    clear: Annotated[list[Unreword], Field(min_length=1, max_length=100)] | None = Field(None, description="reword: back to the library text")  # fmt: skip
    base_revision: Revision | None = None
    confirm: bool | None = None

    @model_validator(mode="after")
    def _reword(self) -> DocumentParams:
        if self.action == "reword" and not (self.entries or self.clear):
            raise ValueError("reword needs entries or clear")
        if self.action == "compose" and isinstance(self.select, str):
            raise ValueError("compose: select is an object (what document select takes)")
        if self.action == "create" and isinstance(self.select, dict):
            raise ValueError("create: select is none or all")
        return self


_PLAN = (
    "job_title", "offer", "strategy", "weights", "max_pages", "preferred_pages", "target_fill", "min_fill",
    "include_transferable_skills", "include_important_experiences", "include_relevant_projects",
    "include_certifications", "include_complements", "formats", "theme", "cv_type", "name", "hook", "library", "language",
)  # fmt: skip


class GenerateParams(_Grouped):
    RULES = {
        "plan": _Rule("document.plan", (), (*_PLAN, "explain")),
        "generate": _Rule(
            "document.generate", (), ("allow_content_enrichment", "optimize_layout", "base_revision"), same_as="plan"
        ),
    }
    action: Literal["plan", "generate"]
    job_title: Annotated[str, Field(min_length=1, max_length=200)] | None = Field(None, description="The job aimed at (this and/or offer)")  # fmt: skip
    offer: Annotated[str, Field(min_length=1, max_length=6000)] | None = Field(None, description="The text of the job offer")  # fmt: skip
    strategy: Literal["balanced", "targeted", "career", "technical", "generalist", "custom"] | None = Field(None, description="balanced (default), targeted (the offer first), career (the whole path), technical, generalist, custom (weights)")  # fmt: skip
    weights: dict[str, float] | None = Field(None, description="strategy custom: the weights of offer, transferable, structuring, complements")  # fmt: skip
    max_pages: Annotated[int, Field(ge=1, le=5)] | None = Field(None, description="The most pages (default: the preferences)")  # fmt: skip
    preferred_pages: Annotated[int, Field(ge=1, le=4)] | None = Field(None, description="The pages aimed at (default 1)")  # fmt: skip
    target_fill: Annotated[int, Field(ge=50, le=100)] | None = Field(None, description="% of the last page to fill (default 92)")  # fmt: skip
    min_fill: Annotated[int, Field(ge=40, le=100)] | None = Field(None, description="Under this fill (default 80) the CV is enriched")  # fmt: skip
    include_transferable_skills: bool | None = Field(None, description="Keep adjacent skills (the answer names them as such)")  # fmt: skip
    include_important_experiences: bool | None = None
    include_relevant_projects: bool | None = None
    include_certifications: bool | None = None
    include_complements: bool | None = None
    allow_content_enrichment: bool | None = Field(None, description="generate: may add library items to fill (never removes what the offer asks)")  # fmt: skip
    optimize_layout: bool | None = Field(None, description="generate: measure the print and fill or reduce to target_fill (without a print engine: not measured, nothing removed)")  # fmt: skip
    explain: bool | None = Field(None, description="plan: say why each item is kept or left out")
    formats: Annotated[list[Layout], Field(min_length=1, max_length=2)] | None = Field(None, description="Default: the preferences")  # fmt: skip
    theme: Annotated[str, Field(min_length=1, max_length=80)] | None = Field(None, description="A theme (id or name, seav_themes list); default: the preferred one")  # fmt: skip
    cv_type: Literal["reference", "unique"] | None = Field(None, description="generate: default unique (one application)")  # fmt: skip
    name: Annotated[str, Field(min_length=1, max_length=80)] | None = Field(None, description="generate: the name of the new CV")  # fmt: skip
    hook: Annotated[str, Field(max_length=1000)] | None = Field(None, description="generate: your hook (else a plain suggestion to reword)")  # fmt: skip
    library: Code | None = Field(None, description="The library (language) to read; default: the default one")  # fmt: skip
    language: Code | None = Field(None, description="Same as library")
    base_revision: Revision | None = None

    @model_validator(mode="after")
    def _aim(self) -> GenerateParams:
        if not (self.job_title or self.offer):
            raise ValueError("give offer (the text of the job offer) or job_title")
        return self


class AppearanceParams(_Grouped):
    RULES = {
        "get": _Rule("appearance.get", ("cv",)),
        "set": _Rule("appearance.set", ("cv", "values"), ("base_revision",)),
        "reset": _Rule("appearance.reset", ("cv",), ("parts", "base_revision")),
        "fix_contrast": _Rule("appearance.fix_contrast", ("cv",), ("apply", "base_revision")),
        "copy": _Rule("appearance.copy", ("cv", "to"), ("base_revision",)),
        "templates": _Rule("appearance.templates"),
        "apply_template": _Rule("appearance.apply_template", ("cv", "template"), ("base_revision",)),
        "save_template": _Rule("appearance.save_template", ("cv", "name")),
        "delete_template": _Rule("appearance.delete_template", ("name",)),
    }
    action: Literal[
        "get", "set", "reset", "fix_contrast", "copy", "templates", "apply_template", "save_template", "delete_template"
    ]
    cv: Ref | None = None
    apply: bool | None = Field(None, description="fix_contrast: true writes the fix (default false: only lists the changes; undo and backup are returned)")  # fmt: skip
    template: Annotated[str, Field(min_length=1, max_length=40)] | None = Field(None, description="apply_template: a ready-made look's id or a saved look's name (templates lists them)")  # fmt: skip
    name: Annotated[str, Field(min_length=1, max_length=40)] | None = Field(None, description="save_template: the name to keep this CV's look under; delete_template: the saved look")  # fmt: skip
    values: dict[str, Any] | None = Field(None, description="Parts to change (modele, banniere: type unie|degrade|modele|aucune + couleur, couleur2, angle, filet, decorations, textes; photo, couleurs, police, echelle, marges, espacement, tailles, decor, disposition, entete, densite); null resets a part. Options: get")  # fmt: skip
    parts: Annotated[list[str], Field(min_length=1, max_length=10)] | None = Field(None, description="reset: parts (default all)")  # fmt: skip
    to: Annotated[list[Ref], Field(min_length=1, max_length=50)] | None = Field(None, description="copy: target CVs")
    base_revision: Revision | None = None


class ThemesParams(_Grouped):
    RULES = {
        "list": _Rule("theme.list", (), ("scope",)),
        "get": _Rule("theme.get", ("theme",)),
        "default": _Rule("theme.default"),
        "set_default": _Rule("theme.set_default", (), ("theme", "confirm", "base_revision")),
        "create": _Rule("theme.create", ("name",), ("description", "base_revision"), one_of=("from_cv", "apparence")),
        "update": _Rule(
            "theme.update", ("theme",), ("name", "description", "apparence", "from_cv", "confirm", "base_revision")
        ),
        "rename": _Rule("theme.rename", ("theme", "name"), ("base_revision",)),
        "duplicate": _Rule("theme.duplicate", ("theme", "name"), ("description", "apparence", "base_revision")),
        "delete": _Rule("theme.delete", ("theme",), ("confirm", "base_revision")),
        "favorite": _Rule("theme.favorite", ("theme",), ("favorite", "base_revision")),
        "apply": _Rule("theme.apply", (), ("theme", "cv", "cvs", "library", "all", "confirm", "base_revision")),
        "export": _Rule("theme.export", ("theme",), ("file", "confirm")),
        "import": _Rule("theme.import", ("file",), ("name", "base_revision")),
    }
    action: Literal[
        "list", "get", "default", "set_default", "create", "update", "rename", "duplicate", "delete", "favorite",
        "apply", "export", "import",
    ]  # fmt: skip
    theme: Annotated[str, Field(min_length=1, max_length=80)] | None = Field(None, description="A theme's id (stable) or name (list gives both). apply, set_default: omitted = the user's preferred theme (set_default: none preferred any more)")  # fmt: skip
    scope: Literal["all", "builtin", "mine", "favorites"] | None = Field(None, description="list: default all")
    name: Annotated[str, Field(min_length=1, max_length=60)] | None = Field(None, description="create, rename, duplicate: the name; update: a new name; import: replaces the name in the file")  # fmt: skip
    description: Annotated[str, Field(max_length=160)] | None = None
    from_cv: Ref | None = Field(None, description="create, update: take the style of this CV (its personal parts are left out)")  # fmt: skip
    apparence: dict[str, Any] | None = Field(None, description="create: the style (the parts of seav_appearance get); duplicate, update: parts laid over the theme, a part set to null goes away")  # fmt: skip
    cv: Ref | None = None
    cvs: Annotated[list[Ref], Field(min_length=1, max_length=100)] | None = None
    library: Code | None = Field(None, description="apply: every CV of this library (language)")
    all: bool | None = Field(None, description="apply: every CV")
    favorite: bool | None = Field(None, description="favorite: true (default) adds, false removes")
    file: str | None = Field(None, description="export: a .seavtheme file in an allowed folder (default: the workspace's output folder); import: the file to read")  # fmt: skip
    base_revision: Revision | None = None
    confirm: bool | None = None


class ValidateParams(_Grouped):
    RULES = {
        "cv": _Rule("validate.cv", ("cv",), ("final", "measure")),
        "final": _Rule("validate.final", ("cv",)),
        "workspace": _Rule("validate.workspace"),
    }
    action: Literal["cv", "final", "workspace"]
    cv: Ref | None = None
    final: bool | None = Field(None, description="Check as for a final export (nothing to confirm, no example text)")
    measure: bool | None = Field(None, description="Print to measure the real page count and the layout")


class ExportParams(_Grouped):
    RULES = {
        "pdf": _Rule("export.pdf", (), ("formats", "final", "dest_dir"), one_of=("cv", "cvs")),
        "docx": _Rule("export.docx", (), ("final", "dest_dir"), one_of=("cv", "cvs")),
        "list": _Rule("export.list"),
        "data_package": _Rule("export.data_package", ("dest_dir",)),
        "backups": _Rule("export.backups", (), ("limit",)),
        "restore": _Rule("export.restore", ("backup",), ("confirm",)),
    }
    action: Literal["pdf", "docx", "list", "data_package", "backups", "restore"]
    cv: Ref | None = None
    cvs: Annotated[list[Ref], Field(min_length=1, max_length=20)] | None = None
    formats: Annotated[list[Layout], Field(min_length=1, max_length=2)] | None = Field(None, description="Default: the CV's own")  # fmt: skip
    final: bool | None = Field(None, description="Refused while something blocks a final export")
    dest_dir: str | None = Field(None, description="Existing folder inside an allowed folder (pdf: also copied there)")
    backup: Annotated[str, Field(min_length=1, max_length=120)] | None = Field(None, description="restore: backup name")
    limit: Annotated[int, Field(ge=1, le=200)] | None = None
    confirm: bool | None = None


_INTEGRITY = (
    "Rules: never invent an experience, diploma, certification, skill, date or figure: write only what the user or a "
    "document they gave says. Every item carries a trust (utilisateur, cv_fourni, document, dit_a_l_ia, reformulation, "
    "deduit, incertain): what comes from the user's own CV or documents is usable at once (mode automatic), what you "
    "deduced or are unsure of stays « à confirmer » and a CV that prints it cannot be exported as final. The library is the user's truth: to word a text differently for one CV use "
    "seav_document reword, never an update of the library."
)
_CONFIRMATION = (
    "Nothing existing is replaced or removed without the user's yes: such a call first returns needs_confirmation "
    "(nothing changed); show it to the user, unless their request already approved it, then repeat with "
    "confirm=true. Every write keeps a backup (seav_export backups, restore) and a journal line. "
    "base_revision (from seav_status) refuses a write on data that changed since you read it."
)
_PATHS = "Files are read and written only in the folders the user allowed."

_DESCRIPTIONS = {
    "status": "The state of SeaV: libraries and CVs, what waits for the user (à confirmer, à traduire), the revision, "
    "the latest changes. schema: the kinds and fields of the data (read it once before writing); journal: the changes "
    "made through the assistant interface. capabilities: what this PC can do now (html_render, pdf_render, "
    "docx_export, content_diagnosis, layout_measurement); without pdf_render nothing is printed, diagnose, suggest and "
    "improve judge the content only and say so. preferences: the user's « Génération avec une IA » settings (strategy, "
    "pages, target fill, theme, validation mode, instruction): read them before generating and follow them. Start here.",
    "profile": f"Identity and contacts of the user, and the content of a library (counts, or every item). update changes "
    f"nom, email, telephone, github, localisation, disponibilite, methode. set_preferences changes the generation "
    f"settings only when the user asks (a free `instruction` there never overrides a permission or a security rule). "
    f"{_CONFIRMATION}",
    "library": f"Libraries (one per language: independent texts of the same professional history): list, create "
    f"(copy_from copies another and marks the copies à traduire: translate with seav_items update), rename, set the "
    f"default, archive, delete, export, import. {_PATHS} {_CONFIRMATION}",
    "search": "Read the library: find items by words (mode=ranked: give a job offer, get the items that answer it best "
    "first, with their best missions, acquis and chips), check whether something already exists (similar) before adding "
    "it, list duplicates, list items by kind, parent or status (à confirmer, à traduire), or read some by id (fields: "
    "only the ones you name). Experiences, formations, projects and certifications hold sub-items of their own "
    "(kinds formation.acquis, projet.technologies, experience.realisations…). "
    "translations lists the elements of a library with their version in each other language (missing, à traduire, "
    "à confirmer): the ones with a null version still need a translation. index: the whole library as [id, label, flags] "
    "rows (compact, stable ids; depth=1 adds children; since_revision gives only what changed): read it once, then fetch "
    "details by id. review: what still waits, grouped by source, with why, and the contradictions an import kept.",
    "items": f"Add, change, move, archive, delete and confirm items (experiences and their missions, skills and chips, "
    f"projects, formations, languages, certifications, interests, complements, links, and the sub-items of an "
    f"experience, formation, project or certification: acquis, réalisations, technologies, results; one by one "
    f"with kind formation.acquis and parent, or as lists when the parent is created). Adding skips what looks like an "
    f"existing item and says which. confirm marks items as checked: only when the user said so. add_translation "
    f"stores a translation YOU wrote (fields in the target language, linked to the element of `library`, à confirmer; "
    f"it never translates by itself and never changes the other version); link/unlink tie two existing elements "
    f"(never a text change). confirm names a group (source, lot, origin, kinds, trust) instead of ids: without "
    f"confirm=true it shows the group; the answer has a lot, undo takes an import, addition or grouped confirmation "
    f"back. resolve settles a contradiction an import kept; reassess re-reads what waits against the user's original "
    f"documents (sources): only what they say word for word becomes usable. {_INTEGRITY} "
    f"{_CONFIRMATION}",
    "import": f"Bring professional data in from a CV, a LinkedIn export or a portfolio that you have read: template "
    f"(the expected shape), preview (what would be added, merged or skipped; writes nothing), apply. Give data as JSON "
    f"or a markdown/text/JSON file. Existing experiences gain missions; nothing is overwritten; a value that "
    f"contradicts the library is kept beside it. The answer: a lot (to undo), usable_now, to_review, conflicts. "
    f"The user importing their own CV needs no second validation: give the data as read, put in `uncertain` what you "
    f"doubt, and never add what the document does not say. {_PATHS} {_INTEGRITY}",
    "document": f"The CVs: compose (a whole CV in ONE call, all or nothing: prefer it), create (empty, a copy or the whole "
    f"library; unique for one application, or reference), set, select (what each format shows, in order; "
    f"details: the sub-items an item prints), reword (this CV only), preview, rename, "
    f"delete, delete_unique (the first call lists them, show it). From prints: diagnose (issues "
    f"with stable ids, pages, fill %, font_pt; cvs/all: only the CVs that need work), suggest (library items "
    f"that fit, ranked against the title and an offer: propose, never add yourself), improve (apply=false first: a "
    f"report on a copy; mode layout changes only density, text size and page limit; enrich adds library items that "
    f"fit; full also removes the least useful, with confirm; lock keeps theme, layout, colors, fonts, banner, content "
    f"or pages; apply=true returns a backup and the restore call; items "
    f"« à confirmer » stay out unless include_pending or draft_mode), restore (one CV from a backup), verify (the real "
    f"PDF; valid only if validated is true; checklist per check), "
    f"render (page PNGs), fill, unused, compare, optimize (layout search alone). {_CONFIRMATION}",
    "generate": f"The whole CV for a job offer in ONE call. generate: from the offer and/or job_title it plans, creates a "
    f"NEW unique CV (the profile and the other CVs stay untouched), selects the best of the library (direct matches, "
    f"transferable skills, structuring experiences, projects), sets the theme and the hook, then measures the print "
    f"and fills or reduces the page. plan: the same decisions without writing (explain=true says why). It never "
    f"invents anything, ranks the offer's needs apart from the CV title, and lists missing_skills honestly. Give job_title (read in the offer) and the offer alone. The "
    f"user's preferences (seav_status preferences: strategy, pages, fill, theme, mode) apply unless you pass the "
    f"argument. Without a print engine the CV is still made, checked on its content, and the layout says it is "
    f"unmeasured (status ready | ready_unmeasured | needs_attention): nothing is removed for want of a measure. After "
    f"it: seav_document diagnose / improve to refine, seav_validate final then seav_export pdf; show the user the "
    f"missing_skills and what stays à confirmer. It creates a CV only: {_CONFIRMATION}",
    "appearance": f"The look of a CV: model, banner, colours, fonts, scale, margins, spacing, title sizes, rules, bullets, "
    f"skills as chips or a list, side column (width, side, sections), header and photo, density of the page (densite: "
    f"mode, niveau, niveau_ats, cible, perso) and page breaks before sections (pagination) (options: get). Ready-made looks and "
    f"the user's own saved ones (templates, apply_template, save_template, delete_template: the same as seav_themes, "
    f"which is the better tool for whole themes). Photos and image banners are "
    f"set in SeaV itself. fix_contrast mends the colours that do not read (hue kept, the style stays): apply=false lists "
    f"the changes, apply=true writes them with an undo. A change to one CV leaves the others alone. {_CONFIRMATION}",
    "themes": f"The library of themes: a theme is the whole style of a CV (palette, fonts, banner, columns, margins, "
    f"density) under a name, never a content or personal data. Eight are built in (bubble, abyss, coral, lagoon, "
    f"minimal, corporate, developer, paper) plus short retouches; the user's own come with them. list (compact gives "
    f"[id, name, kind]), get (the style), default / set_default (the preferred theme: a CV made without a look "
    f"gets it), create (from a CV or from settings), duplicate (a copy with apparence laid over it: « Bubble with a "
    f"green palette »), update, rename, delete, favorite, apply (to one CV, several, a library or all; it replaces "
    f"the style, keeps page breaks and the photo choice; run seav_document optimize afterwards to fit the page), "
    f"export / import (a .seavtheme file: settings, picture, miniature; checked strictly). A theme that changes "
    f"never changes the CVs that already have it. {_PATHS} {_CONFIRMATION}",
    "validate": "Check a CV without printing (selection, texts, links, page count estimate, à confirmer items, example "
    "text left), or the whole data. final=true checks as for a final export; measure=true prints to measure the real "
    "page count and layout.",
    "export": f"Print CVs to PDF (graphique and/or ATS; checked and read back; final=true refuses what is not ready), "
    f"or write them as Word files (docx: one column, no decor, to edit in Word; it does not replace the PDF), "
    f"list the PDFs, export a zip of all the data, list backups, restore one (the current state is backed up first). "
    f"{_PATHS} {_CONFIRMATION}",
}

TOOLS: dict[str, tuple[type[_Grouped], Permission, bool]] = {
    "status": (StatusParams, "read", False),
    "profile": (ProfileParams, "write", False),
    "library": (LibraryParams, "write", True),
    "search": (SearchParams, "read", False),
    "items": (ItemsParams, "write", True),
    "import": (ImportParams, "write", False),
    "document": (DocumentParams, "write", True),
    "generate": (GenerateParams, "write", False),
    "appearance": (AppearanceParams, "write", False),
    "themes": (ThemesParams, "write", True),
    "validate": (ValidateParams, "read", False),
    "export": (ExportParams, "write", True),
}
GROUPED: dict[str, type[_Grouped]] = {name: params for name, (params, _, _) in TOOLS.items()}
_FILE_ARGS = ("path", "dest_dir", "file")


class SeavConnector(Connector):
    id = "seav"
    name = "SeaV"
    compatible = ">=0.2,<2"
    cli = "bibliothèque professionnelle, CV, imports, exports PDF et contrôles"
    unlisted_until_found = True  # SeaV is hidden (unlocked by a code in ReefKit): shown only on a PC that has it

    def __init__(self, config: SeavConfig):
        super().__init__(config)
        self.config: SeavConfig = config

    # ------------------------------------------------------------------ detection

    def executable(self) -> Path | None:
        app = discovery.launcher_install("seav", INNO_APP_ID)
        folders = [app.path if app.path.is_dir() else app.path.parent] if app else []
        found = discovery.find_executable(EXE, *folders)
        return found.path if found else None

    def command(self) -> list[str] | None:
        if self.config.command:
            return list(self.config.command)
        exe = self.executable()
        return [str(exe)] if exe else None

    async def probe(self, deep: bool = False) -> Status:
        """Never changes anything: the version comes from a marker file; ``deep`` reads the status of the data."""
        command = self.command()
        if command is None:
            return Status("not_installed", detail="SeaV not found. Set seav.command to use another location.")
        if self.config.command:
            try:
                info = (await self._request("status.get", {}, False, ())).get("app", {})
            except ToolsError as error:
                return Status("not_configured" if error.code == "unavailable" else "incompatible", detail=error.message)
        else:
            try:
                info = json.loads((Path(command[0]).parent / MARKER).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return Status(
                    "incompatible", detail="This SeaV has no assistant interface: update it in ReefKit Launcher."
                )
        version = str(info.get("version"))
        if info.get("api") != API or not discovery.is_compatible(version, self.compatible):
            return Status("incompatible", version, f"Version {version} is outside {self.compatible}.")
        if deep and not self.config.command:
            try:
                await self._request("status.get", {}, False, ())
            except ToolsError as error:
                return Status(
                    "not_configured" if error.code == "unavailable" else "connection_error", version, error.message
                )
        return Status("available", version)

    # ------------------------------------------------------------------ calls

    @staticmethod
    def _failure(code: str, message: str, details: Any) -> ToolsError:
        text = f"SeaV: {message}"
        if details:  # blockers, candidates, the current revision: what the assistant needs next
            text += f" {json.dumps(details, ensure_ascii=False, separators=(',', ':'))[:700]}"
        return ToolsError(_ERRORS.get(code, "tool_error"), text, hint=_HINTS.get(code))

    async def _request(self, op: str, args: dict[str, Any], dry_run: bool, folders: tuple[str, ...]) -> Any:
        command = self.command()
        if command is None:
            raise ToolsError("unavailable", "SeaV not found.")
        with tempfile.TemporaryDirectory(prefix="reefkit-seav-") as folder:
            request, response = Path(folder) / "request.json", Path(folder) / "response.json"
            message = {"api": API, "op": op, "args": args, "dry_run": dry_run, "allow_dirs": list(folders)}
            request.write_text(json.dumps(message), encoding="utf-8")
            try:
                process = await asyncio.create_subprocess_exec(  # fixed argument list, no shell
                    *command,
                    "--api",
                    str(request),
                    str(response),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,  # our own stdout carries the MCP protocol
                    stderr=subprocess.DEVNULL,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                )
            except OSError as error:
                raise ToolsError("connection_error", f"SeaV cannot be started ({error.strerror}).") from error
            try:
                await asyncio.wait_for(process.wait(), self.config.timeout_s)
            except TimeoutError:
                raise ToolsError("timeout", f"SeaV did not answer within {self.config.timeout_s:g} s.") from None
            finally:
                if process.returncode is None:
                    process.kill()  # a write is all-or-nothing in SeaV: a killed request leaves the data as it was
                    await process.wait()
            try:
                answer = json.loads(response.read_text(encoding="utf-8"))
                if answer["ok"]:
                    return answer["result"]
                problem = answer["error"]
                failure = self._failure(str(problem["code"]), str(problem["message"]), problem.get("details"))
            except (OSError, ValueError, KeyError, TypeError):
                raise ToolsError("connection_error", f"SeaV gave no answer (exit code {process.returncode}).") from None
        raise failure

    # ------------------------------------------------------------------ tools

    def _folders(self, context: CallContext) -> list[str]:
        return [*self.shared_dirs, *context.extra_dirs]

    def tools(self) -> list[ToolSpec]:
        specs = []
        for name, (params, permission, destructive) in TOOLS.items():
            description = _DESCRIPTIONS[name]
            specs.append(
                ToolSpec(
                    f"seav_{name}",
                    f"{description} Actions (* required): {_doc(params.RULES)}. Every action takes compact=true.",
                    params,
                    permission,
                    lambda p, c: self._call(p, c),
                    destructive=destructive,
                )
            )
        return specs

    async def _call(self, params: _Grouped, context: CallContext) -> Any:
        rule = params.RULES[params.action]
        args = _args(params)
        allowed = self._folders(context)
        folders: list[str] = []
        for key in _FILE_ARGS:
            if key in args:
                args[key] = str(resolve_inside(args[key], allowed, what=key))
                folders = [str(Path(folder).resolve()) for folder in allowed]  # SeaV checks the path again
        for document in args.get("sources", ()):  # reassess: the user's own documents, read by SeaV in the same folders
            if "path" in document:
                document["path"] = str(resolve_inside(document["path"], allowed, what="sources.path"))
                folders = [str(Path(folder).resolve()) for folder in allowed]
        return await self._request(rule.op, args, context.dry_run, tuple(folders))


def _args(params: _Grouped) -> dict[str, Any]:
    data = params.model_dump(exclude_none=True)
    data.pop("action", None)
    return data
