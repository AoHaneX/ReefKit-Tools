"""Stand-in for Claminder's MCP connector, with fictitious data only."""

import argparse
from typing import Any

from mcp.server import MCPServer

parser = argparse.ArgumentParser()
parser.add_argument("--fake-version", default="0.1.0")
parser.add_argument("--mode", default="ok", choices=["ok", "unauthorized", "auto"])
args, _ = parser.parse_known_args()

server = MCPServer("claminder", version=args.fake_version)
TASKS = [{"id": "T1AAAA", "title": "Write the report"}, {"id": "T2BBBB", "title": "Water the plants"}]


def guard() -> dict[str, Any] | None:
    return {"error": {"code": "unauthorized", "message": "token revoked"}} if args.mode == "unauthorized" else None


@server.tool()
def claminder_context(known_context_version: str | int | None = None) -> dict[str, Any]:
    return guard() or {"today": "2026-01-01", "context_version": 3, "write_mode": "confirmation"}


@server.tool()
def search_tasks(
    query: str = "",
    limit: int = 20,
    offset: int = 0,
    fields: list[str] | None = None,
    view: str = "all",
    include_archived: bool = False,
) -> dict[str, Any]:
    found = [t for t in TASKS if query.lower() in t["title"].lower()]
    return guard() or {"count": len(found), "items": found[offset : offset + limit]}


@server.tool()
def get_tasks(ids: list[str]) -> dict[str, Any]:
    return guard() or {
        "items": [t for t in TASKS if t["id"] in ids],
        "missing": [i for i in ids if i not in {t["id"] for t in TASKS}],
    }


@server.tool()
def propose_changes(
    operations: list[dict[str, Any]],
    summary: str = "",
    idempotency_key: str = "",
    source: str = "other",
    detail: bool = False,
    preapproved: bool = False,
) -> dict[str, Any]:
    if preapproved and not guard():
        return {"batch": "B1", "status": "accepted", "preapproved": True, "created": ["T9NEW"]}
    if args.mode == "auto":
        return {"batch": "B1", "auto_applied": True, "created": ["T9NEW"]}
    return guard() or {"batch": "B1", "text": f"1. {operations[0].get('title', '?')}", "next": "apply_proposal"}


@server.tool()
def apply_proposal(batch: str, selection: str = "tout") -> dict[str, Any]:
    return guard() or {"batch": batch, "status": "accepted", "applied": 1}


if __name__ == "__main__":
    server.run("stdio")
