"""Command line: a thin layer over ``Hub.call_tool``, the same entry point the MCP server uses."""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import reefkit_tools
from reefkit_tools.connectors.base import CallContext
from reefkit_tools.core import configuration as cfg
from reefkit_tools.core import discovery
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.logging import setup_logging
from reefkit_tools.core.registry import Hub
from reefkit_tools.core.results import without_images

EPILOG = """codes de sortie : 0 succès · 1 échec de l'outil · 2 usage · 3 permission refusée · 4 connecteur indisponible
· 5 connexion ou délai · 6 entrée invalide · 7 configuration"""

Leaf = Callable[[argparse.Namespace], tuple[str, dict[str, Any], str | None]]  # -> (tool, arguments, connector id)


def _put(args: dict[str, Any], ns: argparse.Namespace, *names: str) -> None:
    for name in names:
        value = getattr(ns, name, None)
        if value is not None:
            args[name] = value


def _abs(paths: list[str]) -> list[str]:
    return [str(Path(p).resolve()) for p in paths]


def _json_arg(path: str) -> Any:
    try:
        text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
        return json.loads(text)
    except (OSError, ValueError) as error:
        raise ToolsError("invalid_input", f"Cannot read JSON from {path}: {error}") from error


# ---------------------------------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="sortie JSON")
    common.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="simule sans rien modifier")

    parser = argparse.ArgumentParser(
        prog="reefkit-tools",
        description="ReefKit Tools : une CLI et un serveur MCP local pour les applications ReefKit.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"reefkit-tools {reefkit_tools.__version__}")
    parser.add_argument("--json", action="store_true", help="sortie JSON")
    parser.add_argument("--dry-run", action="store_true", help="simule sans rien modifier")
    top = parser.add_subparsers(dest="command", metavar="commande", required=True)

    def leaf(sub: Any, name: str, help_: str, build: Leaf) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_, description=help_, parents=[common])
        p.set_defaults(handler=build)
        return p

    # --- local commands
    p = top.add_parser("doctor", help="diagnostic de l'installation", parents=[common])
    p.add_argument("--deep", action="store_true", help="démarre les applications pour tester la connexion")
    p.set_defaults(local=_doctor)
    top.add_parser("mcp", help="démarre le serveur MCP (stdio)", parents=[common]).set_defaults(local=_mcp)

    p = top.add_parser("connectors", help="état et activation des connecteurs").add_subparsers(
        dest="sub", metavar="action", required=True
    )
    leaf_local(p, "list", "liste les connecteurs", _connectors_list, common)
    leaf_local(p, "refresh", "détecte à nouveau les applications", _connectors_list, common)
    for name in ("enable", "disable"):
        q = leaf_local(p, name, f"{name} un connecteur", _connectors_toggle, common)
        q.add_argument("id")
        q.set_defaults(enable=name == "enable")
    q = leaf_local(
        p, "read-only", "passe un connecteur en lecture seule (on) ou lecture-écriture (off)", _connectors_ro, common
    )
    q.add_argument("id")
    q.add_argument("state", choices=["on", "off"])

    p = top.add_parser("config", help="configuration utilisateur").add_subparsers(
        dest="sub", metavar="action", required=True
    )
    leaf_local(p, "show", "affiche la configuration", _config_show, common)
    leaf_local(p, "path", "affiche l'emplacement du fichier", _config_path, common)
    q = leaf_local(p, "set", "modifie un réglage (connecteur.clé valeur)", _config_set, common)
    q.add_argument("key")
    q.add_argument("value")
    leaf_local(p, "unset", "remet un réglage à sa valeur par défaut", _config_unset, common).add_argument("key")
    for name, help_, func in (
        ("add-dir", "autorise un dossier pour toutes les applications", _config_add_dir),
        ("remove-dir", "retire un dossier autorisé", _config_remove_dir),
    ):
        q = leaf_local(p, name, help_, func, common)
        q.add_argument("folder")
        # Kept so that existing commands still run: the folders are the same for every application.
        q.add_argument("--connector", choices=["shrimpit", "mantalayers"], help="sans effet")
    leaf_local(p, "revoke", "désactive un connecteur et efface ses accès", _config_revoke, common).add_argument(
        "connector"
    )
    leaf_local(p, "reset", "efface toute la configuration", _config_reset, common)

    q = leaf(top, "call", "appelle un outil par son nom (équivalent d'un appel MCP)", _call)
    q.add_argument("tool")
    q.add_argument("--args", default="{}", help="arguments JSON")

    _shrimpit(top, leaf)
    _claminder(top, leaf)
    _octotap(top, leaf)
    _coralpick(top, leaf)
    _mantalayers(top, leaf)
    _sardiping(top, leaf)
    _jellytimer(top, leaf)
    _seav(top, leaf)
    return parser


def leaf_local(
    sub: Any, name: str, help_: str, func: Callable, common: argparse.ArgumentParser
) -> argparse.ArgumentParser:
    p = sub.add_parser(name, help=help_, description=help_, parents=[common])
    p.set_defaults(local=func)
    return p


def _call(ns: argparse.Namespace) -> tuple[str, dict[str, Any], str | None]:
    try:
        arguments = json.loads(ns.args)
    except ValueError as error:
        raise ToolsError("invalid_input", f"--args is not valid JSON: {error}") from error
    return ns.tool, arguments, None


def _shrimpit(top: Any, leaf: Callable) -> None:
    group = top.add_parser("shrimpit", help="images : compression, conversion, redimensionnement, agrandissement")
    sub = group.add_subparsers(dest="sub", metavar="action", required=True)

    def batch(
        name: str, help_: str, tool: str, extra: Callable[[argparse.ArgumentParser], None], names: tuple[str, ...]
    ):
        def build(ns: argparse.Namespace):
            arguments: dict[str, Any] = {"inputs": _abs(ns.inputs)}
            if ns.output_dir:
                arguments["output_dir"] = str(Path(ns.output_dir).resolve())
            if ns.recursive:
                arguments["recursive"] = True
            _put(arguments, ns, *names)
            return tool, arguments, "shrimpit"

        p = leaf(sub, name, help_, build)
        p.add_argument("inputs", nargs="+", metavar="fichier", help="fichiers ou dossiers")
        p.add_argument("-o", "--output-dir", help="dossier des résultats")
        p.add_argument("-r", "--recursive", action="store_true", help="inclut les sous-dossiers")
        p.add_argument(
            "--allow-dir", action="append", default=[], help="dossier autorisé pour cette commande seulement"
        )
        extra(p)

    def fmt(p, required=False):
        p.add_argument("--format", dest="output_format", required=required, help="jpeg, png ou webp")

    batch("compress", "allège des images", "shrimpit_compress_images",
          lambda p: (fmt(p), p.add_argument("--quality", type=int)), ("output_format", "quality"))  # fmt: skip
    batch("convert", "convertit des images", "shrimpit_convert_images",
          lambda p: (fmt(p, True), p.add_argument("--quality", type=int)), ("output_format", "quality"))  # fmt: skip

    def resize_opts(p):
        p.add_argument("--width", type=int, required=True)
        p.add_argument("--height", type=int)
        p.add_argument("--no-keep-ratio", dest="keep_ratio", action="store_false", default=None)
        p.add_argument("--mode", choices=["photo", "illustration"])
        p.add_argument("--quality", type=int)
        fmt(p)

    batch("resize", "agrandit à une largeur/hauteur", "shrimpit_resize_images", resize_opts,
          ("width", "height", "keep_ratio", "mode", "quality", "output_format"))  # fmt: skip

    def upscale_opts(p):
        p.add_argument("--scale", type=int, choices=[2, 3, 4])
        p.add_argument("--mode", choices=["photo", "illustration", "pixel_art"])
        p.add_argument("--quality", type=int)
        p.add_argument("--no-sharpen", dest="sharpen", action="store_false", default=None)
        fmt(p)

    batch("upscale", "agrandit 2x à 4x", "shrimpit_upscale_images", upscale_opts,
          ("scale", "mode", "quality", "sharpen", "output_format"))  # fmt: skip
    leaf(sub, "info", "dossiers autorisés, formats et limites", lambda ns: ("shrimpit_info", {}, "shrimpit"))


def _claminder(top: Any, leaf: Callable) -> None:
    group = top.add_parser("claminder")  # no help=: not advertised until Claminder is published
    sub = group.add_subparsers(dest="sub", metavar="action", required=True)
    cid = "claminder"
    leaf(sub, "context", "date, fuseau, étiquettes, mode d'écriture", lambda ns: ("claminder_context", {}, cid))
    tasks = sub.add_parser("tasks", help="consulter les tâches").add_subparsers(
        dest="action", metavar="action", required=True
    )

    def search(ns: argparse.Namespace):
        arguments: dict[str, Any] = {"limit": ns.limit, "offset": ns.offset}
        if getattr(ns, "query", ""):
            arguments["query"] = ns.query
        for name in ("tags", "priorities", "statuses"):
            if getattr(ns, name):
                arguments[name] = getattr(ns, name)
        _put(arguments, ns, "view", "fields")
        if ns.include_archived:
            arguments["include_archived"] = True
        return "claminder_search_tasks", arguments, cid

    def filters(p):
        p.add_argument("--tag", dest="tags", action="append")
        p.add_argument("--priority", dest="priorities", action="append")
        p.add_argument("--status", dest="statuses", action="append")
        p.add_argument("--view")
        p.add_argument("--fields", type=lambda s: s.split(","))
        p.add_argument("--include-archived", action="store_true")
        p.add_argument("--limit", type=int, default=20)
        p.add_argument("--offset", type=int, default=0)

    filters(leaf(tasks, "list", "liste les tâches", search))
    q = leaf(tasks, "search", "cherche des tâches", search)
    q.add_argument("query")
    filters(q)
    q = leaf(tasks, "get", "détail de tâches par identifiant",
             lambda ns: ("claminder_get_tasks", {"ids": ns.ids, **({"fields": ns.fields} if ns.fields else {})}, cid))  # fmt: skip
    q.add_argument("ids", nargs="+")
    q.add_argument("--fields", type=lambda s: s.split(","))
    q = leaf(sub, "plan", "planning d'une journée", lambda ns: ("claminder_get_day_plan", {"date": ns.date or ""}, cid))
    q.add_argument("date", nargs="?", help="AAAA-MM-JJ, par défaut aujourd'hui")
    q = leaf(sub, "birthdays", "anniversaires",
             lambda ns: ("claminder_list_birthdays", {k: v for k, v in (("query", ns.query), ("start", ns.start), ("end", ns.end)) if v}, cid))  # fmt: skip
    q.add_argument("--query", default="")
    q.add_argument("--start")
    q.add_argument("--end")
    q = leaf(sub, "checklists", "checklists",
             lambda ns: ("claminder_list_checklists", {"checklist": ns.checklist} if ns.checklist else {}, cid))  # fmt: skip
    q.add_argument("checklist", nargs="?", default="")
    leaf(sub, "trash", "corbeille", lambda ns: ("claminder_list_trash", {}, cid))
    leaf(sub, "proposals", "propositions en attente",
         lambda ns: ("claminder_list_proposals", {"status": ns.status}, cid)).add_argument("--status", default="pending")  # fmt: skip

    def propose(ns: argparse.Namespace):
        data = _json_arg(ns.file)
        arguments = {"operations": data["operations"] if isinstance(data, dict) else data, "source": "other"}
        if isinstance(data, dict) and data.get("summary") and not ns.summary:
            ns.summary = data["summary"]
        _put(arguments, ns, "summary", "idempotency_key")
        if ns.preapproved:
            arguments["preapproved"] = True
        return "claminder_propose_changes", arguments, cid

    q = leaf(sub, "propose", "prépare un lot de modifications (rien n'est appliqué)", propose)
    q.add_argument("file", help="JSON : liste d'opérations ou {operations, summary} ('-' = stdin)")
    q.add_argument("--summary")
    q.add_argument("--idempotency-key")
    q.add_argument("--preapproved", action="store_true", help="vous prévalidez ce lot : créé et appliqué d'un coup (exige --idempotency-key)")  # fmt: skip

    def apply(ns: argparse.Namespace):
        if not ns.yes:
            if not sys.stdin.isatty():
                raise ToolsError("usage", "Applying a batch needs --yes (no terminal to ask you).")
            if input(f"Apply batch {ns.batch} ({ns.selection})? [y/N] ").strip().lower() not in (
                "y",
                "yes",
                "o",
                "oui",
            ):
                raise ToolsError("usage", "Cancelled.")
        return "claminder_apply_proposal", {"batch": ns.batch, "selection": ns.selection}, cid

    q = leaf(sub, "apply", "applique un lot proposé, après votre accord", apply)
    q.add_argument("batch")
    q.add_argument("--selection", default="tout", help="'tout', 'tout sauf 2', '1 et 3'…")
    q.add_argument("--yes", action="store_true", help="ne demande pas de confirmation")


def _octotap(top: Any, leaf: Callable) -> None:
    group = top.add_parser("octotap", help="macros : concevoir et valider des fichiers pour OctoTap")
    macros = group.add_subparsers(dest="sub", metavar="groupe", required=True).add_parser(
        "macros", help="fichiers de macros"
    )
    sub = macros.add_subparsers(dest="action", metavar="action", required=True)
    cid = "octotap"
    leaf(sub, "list", "macros de l'espace de travail", lambda ns: ("octotap_list_macros", {}, cid))
    leaf(sub, "get", "lit une macro", lambda ns: ("octotap_get_macro", {"file": ns.file}, cid)).add_argument("file")
    q = leaf(sub, "validate", "valide un fichier JSON avec les règles d'OctoTap",
             lambda ns: ("octotap_validate_macro", {"macro": _json_arg(ns.path)}, cid))  # fmt: skip
    q.add_argument("path", help="fichier JSON ('-' = stdin)")

    def save(ns: argparse.Namespace):
        arguments: dict[str, Any] = {"macro": _json_arg(ns.path), "overwrite": ns.overwrite, "confirm": ns.confirm}
        _put(arguments, ns, "file")
        if ns.delay_ms is not None:
            arguments["delay_between_actions_ms"] = ns.delay_ms
        return "octotap_save_macro", arguments, cid

    q = leaf(sub, "save", "enregistre la macro dans l'espace de travail (aperçu sans --confirm)", save)
    q.add_argument("path", help="fichier JSON ('-' = stdin)")
    q.add_argument("--file", help="nom du fichier de sortie")
    q.add_argument("--delay-ms", type=float, help="pause fixe entre les actions")
    q.add_argument("--overwrite", action="store_true")
    q.add_argument("--confirm", "--yes", action="store_true", help="écrit réellement le fichier")
    q = leaf(sub, "duplicate", "duplique une macro",
             lambda ns: ("octotap_duplicate_macro", {"file": ns.file, "new_name": ns.new_name, "confirm": ns.confirm}, cid))  # fmt: skip
    q.add_argument("file")
    q.add_argument("new_name")
    q.add_argument("--confirm", "--yes", action="store_true")
    q = leaf(sub, "export", "regroupe des macros dans un fichier d'export OctoTap",
             lambda ns: ("octotap_export_macros", {"file": ns.out, "confirm": ns.confirm, **({"files": ns.files} if ns.files else {})}, cid))  # fmt: skip
    q.add_argument("files", nargs="*")
    q.add_argument("--out", default="export")
    q.add_argument("--confirm", "--yes", action="store_true")


def _coralpick(top: Any, leaf: Callable) -> None:
    group = top.add_parser("coralpick", help="couleurs, palettes, harmonies, extraction et export")
    sub = group.add_subparsers(dest="sub", metavar="action", required=True)
    cid = "coralpick"

    def tool(parent: Any, name: str, help_: str, tool_name: str, *fields: str) -> argparse.ArgumentParser:
        def build(ns: argparse.Namespace):
            arguments: dict[str, Any] = {}
            _put(arguments, ns, *fields)
            for path in ("image", "output_path"):
                if path in arguments:
                    arguments[path] = _abs([arguments[path]])[0]
            return tool_name, arguments, cid

        return leaf(parent, name, help_, build)

    def confirm(p: argparse.ArgumentParser, help_: str) -> None:
        p.add_argument("--confirm", "--yes", action="store_true", default=None, help=help_)

    def allow(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--allow-dir", action="append", default=[], help="dossier autorisé pour cette commande seulement"
        )

    tool(sub, "state", "couleur active, favoris, historique et palettes", "coralpick_get_state")
    palette = sub.add_parser("palette", help="palettes enregistrées").add_subparsers(
        dest="action", metavar="action", required=True
    )
    tool(palette, "show", "couleurs d'une palette", "coralpick_get_palette", "name").add_argument("name")
    q = tool(palette, "save", "crée ou modifie une palette", "coralpick_save_palette", "name", "colors", "confirm")
    q.add_argument("name")
    q.add_argument("colors", nargs="+", metavar="#RRGGBB")
    confirm(q, "remplace une palette existante")
    q = tool(palette, "load", "affiche une palette dans CoralPick", "coralpick_load_palette", "name", "confirm")
    q.add_argument("name")
    confirm(q, "abandonne les couleurs non enregistrées")
    favorite = sub.add_parser("favorite", help="favoris").add_subparsers(dest="action", metavar="action", required=True)
    tool(favorite, "add", "ajoute une couleur aux favoris", "coralpick_add_favorite", "color").add_argument(
        "color", nargs="?"
    )
    tool(sub, "harmonies", "harmonies d'une couleur", "coralpick_harmonies", "color").add_argument("color", nargs="?")
    q = tool(sub, "extract", "couleurs dominantes d'une image", "coralpick_extract_colors",
             "image", "count", "save_as", "confirm")  # fmt: skip
    q.add_argument("image")
    q.add_argument("--count", type=int)
    q.add_argument("--save-as", help="enregistre aussi la palette sous ce nom")
    confirm(q, "remplace une palette existante")
    allow(q)
    q = tool(sub, "compare", "écart entre deux couleurs (Delta E)", "coralpick_compare_colors", "first", "second")
    q.add_argument("first")
    q.add_argument("second")
    q = tool(sub, "contrast", "contraste WCAG d'un texte sur un fond", "coralpick_check_contrast",
             "foreground", "background")  # fmt: skip
    q.add_argument("foreground")
    q.add_argument("background")
    q = tool(sub, "export", "exporte une palette", "coralpick_export_palette",
             "format", "name", "colors", "output_path", "confirm")  # fmt: skip
    q.add_argument("format", choices=["json", "css", "qss", "tailwind", "txt", "png"])
    q.add_argument("--name", help="palette enregistrée (ou titre des couleurs données)")
    q.add_argument("--color", dest="colors", action="append", metavar="#RRGGBB")
    q.add_argument("-o", "--output", dest="output_path", help="fichier à écrire (sinon le texte est affiché)")
    confirm(q, "remplace un fichier existant")
    allow(q)


def _pairs(items: list[str]) -> dict[str, Any]:
    """``--set cle=valeur`` : la valeur est du JSON (300, true, ["lun"]) ou, à défaut, du texte."""
    found: dict[str, Any] = {}
    for item in items:
        key, sep, raw = item.partition("=")
        if not sep or not key:
            raise ToolsError("invalid_input", f"--set attend CLÉ=VALEUR, reçu : {item}")
        try:
            found[key] = json.loads(raw)
        except ValueError:
            found[key] = raw
    return found


def _jellytimer(top: Any, leaf: Callable) -> None:
    from reefkit_tools.connectors.jellytimer import GROUPED

    group = top.add_parser("jellytimer", help="minuteurs, chronomètre, alarmes, sessions et sons de JellyTimer")
    sub = group.add_subparsers(dest="sub", metavar="action", required=True)
    cid = "jellytimer"

    def build(tool: str, ns: argparse.Namespace, **fixed: Any) -> tuple[str, dict[str, Any], str | None]:
        arguments: dict[str, Any] = {k: v for k, v in fixed.items() if v is not None}
        if getattr(ns, "args", None):
            try:
                arguments.update(json.loads(ns.args))
            except (ValueError, TypeError) as error:
                raise ToolsError("invalid_input", f"--args n'est pas un objet JSON : {error}") from error
        arguments.update(_pairs(getattr(ns, "set", [])))
        _put(arguments, ns, "id", "confirm")
        for path in ("path", "output_path"):
            if path in arguments:
                arguments[path] = _abs([arguments[path]])[0]
        return tool, arguments, cid

    def common(p: argparse.ArgumentParser) -> argparse.ArgumentParser:
        p.add_argument(
            "--set", "-s", action="append", default=[], metavar="CLÉ=VALEUR", help="paramètre de l'outil (répétable)"
        )
        p.add_argument("--args", help="paramètres en JSON")
        p.add_argument(
            "--allow-dir", action="append", default=[], help="dossier autorisé pour cette commande seulement"
        )
        return p

    leaf(sub, "status", "état de JellyTimer (ne le démarre pas)", lambda ns: ("jellytimer_status", {}, cid))
    q = common(leaf(sub, "list", "liste ou détaille minuteurs, alarmes, sessions, programmes, sons, historique",
                    lambda ns: build("jellytimer_list", ns, kind=ns.kind, limit=ns.limit, offset=ns.offset)))  # fmt: skip
    q.add_argument("kind", choices=["timers", "alarms", "occurrences", "rings", "sessions", "programs", "sounds", "history", "stopwatch"])  # fmt: skip
    q.add_argument("--id", help="détail d'un élément")
    q.add_argument("--limit", type=int)
    q.add_argument("--offset", type=int)
    q = common(leaf(sub, "stats", "temps de concentration et comparaison de périodes",
                    lambda ns: build("jellytimer_stats", ns, days=ns.days, compare=ns.compare or None)))  # fmt: skip
    q.add_argument("--days", type=int)
    q.add_argument("--compare", action="store_true")
    q = common(leaf(sub, "settings", "volume, son par défaut, fenêtres et notifications",
                    lambda ns: build("jellytimer_settings", ns)))  # fmt: skip
    q = common(leaf(sub, "export", "écrit l'historique ou les tours du chronomètre dans un fichier",
                    lambda ns: build("jellytimer_export", ns, source=ns.source, format=ns.format,
                                     output_path=ns.output)))  # fmt: skip
    q.add_argument("source", choices=["history", "stopwatch"])
    q.add_argument("--format", choices=["csv", "json", "text"])
    q.add_argument("-o", "--output", help="fichier à écrire (.csv, .json ou .txt)")
    q.add_argument("--confirm", "--yes", action="store_true", default=None, help="remplace un fichier existant")
    for name, params in GROUPED.items():
        q = common(leaf(sub, name, f"{name} : {', '.join(params.RULES)}",
                        lambda ns, name=name: build(f"jellytimer_{name}", ns, action=ns.verb)))  # fmt: skip
        q.add_argument("verb", metavar="action", choices=list(params.RULES))
        q.add_argument("--id", help="identifiant ou nom")
        q.add_argument("--confirm", "--yes", action="store_true", default=None,
                       help="suppression : vous avez donné votre accord")  # fmt: skip


def _seav(top: Any, leaf: Callable) -> None:
    from reefkit_tools.connectors.seav import GROUPED

    group = top.add_parser("seav")  # no help=: SeaV is a hidden application, not advertised
    sub = group.add_subparsers(dest="sub", metavar="outil", required=True)
    cid = "seav"

    def build(tool: str, ns: argparse.Namespace) -> tuple[str, dict[str, Any], str | None]:
        arguments: dict[str, Any] = {"action": ns.verb}
        if ns.args:
            try:
                arguments.update(json.loads(ns.args))
            except (ValueError, TypeError) as error:
                raise ToolsError("invalid_input", f"--args n'est pas un objet JSON : {error}") from error
        arguments.update(_pairs(ns.set))
        _put(arguments, ns, "cv", "library", "confirm")
        for path in ("path", "dest_dir"):
            if path in arguments:
                arguments[path] = _abs([arguments[path]])[0]
        return f"seav_{tool}", arguments, cid

    for name, params in GROUPED.items():
        q = leaf(sub, name, f"{name} : {', '.join(params.RULES)}", lambda ns, name=name: build(name, ns))
        q.add_argument("verb", metavar="action", choices=list(params.RULES), nargs="?" if name == "status" else None,
                       default="get" if name == "status" else None)  # fmt: skip
        q.add_argument("--set", "-s", action="append", default=[], metavar="CLÉ=VALEUR", help="paramètre (répétable)")
        q.add_argument("--args", help="paramètres en JSON")
        q.add_argument("--cv", help="identifiant du CV")
        q.add_argument("--library", help="code de la bibliothèque (fr, en…)")
        q.add_argument("--confirm", "--yes", action="store_true", default=None, help="vous avez donné votre accord")
        q.add_argument(
            "--allow-dir", action="append", default=[], help="dossier autorisé pour cette commande seulement"
        )


def _sardiping(top: Any, leaf: Callable) -> None:
    from reefkit_tools.connectors.sardiping import TOOLS

    group = top.add_parser("sardiping", help="connexion Internet : état, latence, volumes, programmes, tests, cartes")
    sub = group.add_subparsers(dest="sub", metavar="action", required=True)
    cid = "sardiping"
    # name, tool, help, then (parameter, type, help) for each option: the validation is the tool's own
    commands = (
        ("status", "sardiping_status", "SardiPing tourne-t-il ? (ne le démarre pas)", ()),
        ("network", "sardiping_network", "état de la connexion maintenant", ()),
        ("usage", "sardiping_usage", "débit utilisé, moyenne et pic", (("seconds", int, "fenêtre (10 à 3600 s)"),)),
        ("volume", "sardiping_volume", "octets reçus et envoyés par toute la connexion",
         (("seconds", int, "durée avant maintenant ou avant --until"), ("since", float, "début (secondes epoch)"),
          ("until", float, "fin (secondes epoch)"))),
        ("apps", "sardiping_apps", "octets reçus et envoyés par programme",
         (("seconds", int, "période (3600 s à 30 jours)"), ("limit", int, "programmes listés (1 à 100)"))),
        ("latency", "sardiping_latency", "latence, gigue, pertes", (("seconds", int, "fenêtre (10 s à 30 jours)"),)),
        ("outages", "sardiping_outages", "pannes datées",
         (("days", int, "derniers jours (1 à 365)"), ("limit", int, "pannes listées (1 à 200)"))),
        ("speeds", "sardiping_speed_history", "résultats de tests de débit passés",
         (("days", int, "derniers jours"), ("limit", int, "résultats listés"),
          ("kind", str, "quick, full, down, up ou download"))),
        ("stats", "sardiping_statistics", "disponibilité et moyennes sur une période",
         (("days", int, "derniers jours (1 = aujourd'hui)"),)),
        ("adapters", "sardiping_adapters", "cartes réseau que Windows connaît", ()),
        ("diagnose", "sardiping_diagnose", "lance le diagnostic de la connexion", ()),
        ("speedtest", "sardiping_speedtest", "lance un test de débit (utilise des données)",
         (("kind", str, "quick, full, down ou up"),)),
        ("download", "sardiping_download", "lance un téléchargement réel (utilise des données)",
         (("size_mb", float, "taille en Mo (obligatoire)"),)),
        ("result", "sardiping_test_result", "avancement et résultat d'un test",
         (("operation", str, "identifiant (sinon le dernier)"),)),
        ("cancel", "sardiping_test_cancel", "annule un test lancé par un assistant",
         (("operation", str, "identifiant (sinon celui en cours)"),)),
        ("restart", "sardiping_restart", "redémarre des cartes réseau (coupe la connexion ; Windows demande l'accord)",
         (("scope", str, "wired, wifi ou all"), ("name", str, "nom exact d'une carte"))),
        ("restart-result", "sardiping_restart_result", "résultat d'un redémarrage",
         (("id", str, "identifiant (sinon le dernier)"),)),
    )  # fmt: skip
    assert {c[1] for c in commands} == {t.name for t in TOOLS}  # every tool has its command

    for name, tool_name, help_, options in commands:

        def build(ns: argparse.Namespace, tool_name: str = tool_name, options: tuple = options):
            arguments: dict[str, Any] = {}
            _put(arguments, ns, *(o[0] for o in options))
            return tool_name, arguments, cid

        p = leaf(sub, name, help_, build)
        for parameter, kind, text in options:
            p.add_argument("--" + parameter.replace("_", "-"), dest=parameter, type=kind, help=text)


def _mantalayers(top: Any, leaf: Callable) -> None:
    group = top.add_parser("mantalayers", help="projets .manta : inspecter, modifier par lot, aperçu, export")
    sub = group.add_subparsers(dest="sub", metavar="action", required=True)
    cid = "mantalayers"

    def project(p: argparse.ArgumentParser, ops: str = "none") -> None:
        p.add_argument("project", help="fichier .manta")
        if ops != "none":
            p.add_argument("--ops", required=ops == "required", help="JSON : liste d'opérations ('-' = stdin)")
        p.add_argument(
            "--allow-dir", action="append", default=[], help="dossier autorisé pour cette commande seulement"
        )

    def source(ns: argparse.Namespace) -> dict[str, Any]:
        arguments: dict[str, Any] = {"source": str(Path(ns.project).resolve())}
        if getattr(ns, "ops", None):
            data = _json_arg(ns.ops)
            arguments["operations"] = data["operations"] if isinstance(data, dict) else data
        return arguments

    leaf(sub, "info", "version, dossiers, limites et opérations", lambda ns: ("mantalayers_info", {}, cid))
    for name, help_, tool in (
        ("inspect", "résumé du projet (canevas, calques, ressources)", "mantalayers_inspect_project"),
        ("validate", "contrôle d'intégrité et avertissements", "mantalayers_validate_project"),
        ("layout", "limites visuelles, débordements, chevauchements", "mantalayers_analyze_layout"),
        ("animation", "calques animés et durées", "mantalayers_inspect_animation"),
    ):
        project(
            leaf(sub, name, help_, lambda ns, t=tool: (t, source(ns), cid)), "optional" if name == "layout" else "none"
        )

    def layers(ns: argparse.Namespace):
        arguments = {**source(ns), "offset": ns.offset, "limit": ns.limit}
        _put(arguments, ns, "kind", "name_contains")
        return "mantalayers_list_layers", arguments, cid

    q = leaf(sub, "layers", "liste paginée des calques", layers)
    project(q)
    q.add_argument("--offset", type=int, default=0)
    q.add_argument("--limit", type=int, default=50)
    q.add_argument("--kind", choices=["image", "text", "shape"])
    q.add_argument("--name-contains", dest="name_contains")

    project(
        leaf(
            sub,
            "plan",
            "vérifie un lot d'opérations sans rien écrire",
            lambda ns: ("mantalayers_plan_changes", source(ns), cid),
        ),
        "required",
    )

    def apply(ns: argparse.Namespace):
        arguments = {**source(ns), "expected_source_sha256": ns.sha256, "confirm": ns.yes}
        _put(arguments, ns, "output", "plan_sha256")
        return "mantalayers_apply_changes", arguments, cid

    q = leaf(sub, "apply", "écrit le lot dans une NOUVELLE version (aperçu sans --yes)", apply)
    project(q, "required")
    q.add_argument("--sha256", required=True, help="empreinte du projet source (donnée par `plan`)")
    q.add_argument("--plan-sha256", dest="plan_sha256", help="empreinte du plan présenté")
    q.add_argument("--output", help="fichier .manta à créer (sinon <nom>-vN.manta à côté)")
    q.add_argument("--yes", action="store_true", help="écrit réellement le fichier")

    def create(ns: argparse.Namespace):
        arguments: dict[str, Any] = {"output": str(Path(ns.output).resolve()), "confirm": ns.yes}
        _put(arguments, ns, "width", "height", "background")
        if ns.ops:
            data = _json_arg(ns.ops)
            arguments["operations"] = data["operations"] if isinstance(data, dict) else data
        return "mantalayers_create_project", arguments, cid

    q = leaf(sub, "create", "crée un nouveau projet (aperçu sans --yes)", create)
    q.add_argument("output", help="fichier .manta à créer")
    q.add_argument("--width", type=int)
    q.add_argument("--height", type=int)
    q.add_argument("--background", help="#RRGGBB, transparent, white ou black")
    q.add_argument("--ops", help="JSON : opérations initiales ('-' = stdin)")
    q.add_argument("--yes", action="store_true", help="écrit réellement le fichier")
    q.add_argument("--allow-dir", action="append", default=[], help="dossier autorisé pour cette commande seulement")

    def preview(ns: argparse.Namespace):
        arguments = {**source(ns), "max_side": ns.max_side}
        if ns.output:
            arguments.update(output=str(Path(ns.output).resolve()), confirm=True)
            return "mantalayers_save_preview", arguments, cid
        return "mantalayers_render_preview", arguments, cid

    q = leaf(sub, "preview", "aperçu (PNG écrit avec --output, sinon seulement décrit)", preview)
    project(q, "optional")
    q.add_argument("--max-side", dest="max_side", type=int, default=1024)
    q.add_argument("--output", "-o", help="PNG à écrire (nouveau fichier)")

    def export(ns: argparse.Namespace):
        arguments = {**source(ns), "output": str(Path(ns.output).resolve()), "confirm": ns.yes}
        _put(arguments, ns, "format")
        return "mantalayers_export_project", arguments, cid

    q = leaf(sub, "export", "exporte en PNG, JPEG, WebP, GIF ou APNG (aperçu sans --yes)", export)
    project(q, "optional")
    q.add_argument("output", help="fichier image à créer")
    q.add_argument("--format", choices=["png", "jpeg", "webp", "gif", "apng"])
    q.add_argument("--yes", action="store_true", help="écrit réellement le fichier")


# ---------------------------------------------------------------------------------------------- local commands


def _save(ns: argparse.Namespace, update: Callable[[cfg.Config], cfg.Config]) -> dict[str, Any]:
    new = update(cfg.load_config())
    cfg.save_config(new)
    return new.model_dump()


def _config_show(ns: argparse.Namespace) -> Any:
    return {"path": str(cfg.config_path()), "exists": cfg.config_path().exists(), **cfg.load_config().model_dump()}


def _config_path(ns: argparse.Namespace) -> Any:
    return {"path": str(cfg.config_path())}


def _config_set(ns: argparse.Namespace) -> Any:
    return _save(ns, lambda c: cfg.set_value(c, ns.key, ns.value))


def _config_unset(ns: argparse.Namespace) -> Any:
    return _save(ns, lambda c: cfg.unset_value(c, ns.key))


def _config_add_dir(ns: argparse.Namespace) -> Any:
    return _save(ns, lambda c: cfg.add_allowed_dir(c, ns.folder))


def _config_remove_dir(ns: argparse.Namespace) -> Any:
    return _save(ns, lambda c: cfg.remove_allowed_dir(c, ns.folder))


def _config_revoke(ns: argparse.Namespace) -> Any:
    return _save(ns, lambda c: cfg.revoke(c, ns.connector))


def _config_reset(ns: argparse.Namespace) -> Any:
    cfg.save_config(cfg.Config())
    return cfg.Config().model_dump()


def _connectors_toggle(ns: argparse.Namespace) -> Any:
    return _save(ns, lambda c: cfg.set_value(c, f"{ns.id}.enabled", "true" if ns.enable else "false"))


def _connectors_ro(ns: argparse.Namespace) -> Any:
    return _save(ns, lambda c: cfg.set_value(c, f"{ns.id}.read_only", "true" if ns.state == "on" else "false"))


async def _connectors_list(ns: argparse.Namespace) -> Any:
    hub = Hub()
    try:
        await hub.refresh()
        return hub.summary()
    finally:
        await hub.aclose()


async def _doctor(ns: argparse.Namespace) -> Any:
    import importlib.metadata as md

    hub = Hub()
    try:
        await hub.refresh(deep=ns.deep)
        try:
            sdk = md.version("mcp")
        except md.PackageNotFoundError:
            sdk = "unknown"
        report = {
            "version": reefkit_tools.__version__,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "frozen": bool(getattr(sys, "frozen", False)),
            "mcp_sdk": sdk,
            "config": {
                "path": str(cfg.config_path()),
                "exists": cfg.config_path().exists(),
                "valid": hub.config_error is None,
                **({"error": hub.config_error.message} if hub.config_error else {}),
            },  # fmt: skip
            "launcher_home": str(discovery.launcher_home()) if discovery.launcher_home() else None,
            "connectors": hub.summary(),
        }
        return report
    finally:
        await hub.aclose()


async def _mcp(ns: argparse.Namespace) -> Any:
    from reefkit_tools.mcp_server import serve

    await serve()
    return None


# ---------------------------------------------------------------------------------------------- run and render


async def _run_tool(ns: argparse.Namespace, tool: str, arguments: dict[str, Any], connector: str | None) -> Any:
    hub = Hub()
    try:
        await hub.refresh(only=connector)
        context = CallContext(
            dry_run=getattr(ns, "dry_run", False), extra_dirs=tuple(_abs(getattr(ns, "allow_dir", [])))
        )
        return without_images(await hub.call_tool(tool, arguments, context))
    finally:
        await hub.aclose()


def render(value: Any, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(value, dict):
        lines = []
        for key, item in value.items():
            if isinstance(item, list) and item and all(not isinstance(i, dict | list) for i in item):
                lines.append(f"{pad}{key}: {', '.join(str(i) for i in item)}")
            elif isinstance(item, dict | list) and item:
                lines.append(f"{pad}{key}:\n{render(item, indent + 1)}")
            else:
                lines.append(
                    f"{pad}{key}: {json.dumps(item, ensure_ascii=False) if isinstance(item, dict | list) else item}"
                )
        return "\n".join(lines)
    if isinstance(value, list) and all(not isinstance(item, dict | list) for item in value):
        return pad + ", ".join(str(item) for item in value)
    if isinstance(value, list):
        return "\n".join(
            f"{pad}- " + render(item, indent + 1).lstrip() if isinstance(item, dict | list) else f"{pad}- {item}"
            for item in value
        )
    return f"{pad}{value}"


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    setup_logging()
    ns = build_parser().parse_args(argv)
    as_json = getattr(ns, "json", False)
    try:
        if hasattr(ns, "local"):
            result = ns.local(ns)
            if asyncio.iscoroutine(result):
                result = asyncio.run(result)
        else:
            tool, arguments, connector = ns.handler(ns)
            result = asyncio.run(_run_tool(ns, tool, arguments, connector))
    except ToolsError as error:
        if as_json:
            print(json.dumps({"error": error.to_dict()}, ensure_ascii=False))
        else:
            print(f"Error [{error.code}]: {error.message}", file=sys.stderr)
            if error.hint:
                print(f"Hint: {error.hint}", file=sys.stderr)
        return error.exit_code
    except KeyboardInterrupt:
        return 130
    if result is not None:
        print(json.dumps(result, ensure_ascii=False, indent=2) if as_json else render(result))
    failed = result.get("failed") if isinstance(result, dict) else None
    invalid = isinstance(result, dict) and result.get("valid") is False  # a validation that found problems
    return 1 if invalid or (isinstance(failed, int) and failed > 0) else 0


if __name__ == "__main__":
    sys.exit(main())
