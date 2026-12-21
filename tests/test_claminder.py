import socket
import threading
import time

import pytest
import uvicorn
from mcp.server import MCPServer

from reefkit_bridge.connectors.base import CallContext
from reefkit_bridge.core.errors import BridgeError
from reefkit_bridge.core.registry import Bridge
from tests.conftest import make_config, run

TOKEN = "clm_FICTITIOUS-token-0123456789"


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setenv("CLAMINDER_MCP_TOKEN", TOKEN)


def stdio(command, **extra):
    return make_config(claminder={"command": command, **extra})


async def start(config):
    bridge = Bridge(config)
    await bridge.refresh()
    return bridge


def state(bridge):
    return next(r for r in bridge.summary() if r["id"] == "claminder")


def test_not_configured_until_a_token_variable_exists(fake_claminder):
    async def scenario():
        bridge = await start(stdio(fake_claminder))
        assert state(bridge)["state"] == "not_configured" and "CLAMINDER_MCP_TOKEN" in state(bridge)["detail"]
        assert not [n for n in bridge.tool_names() if n.startswith("claminder")]

    run(scenario())


def test_http_mode_needs_a_url_and_refuses_clear_text_remote_urls(token):
    async def probe(**section):
        return state(await start(make_config(claminder={"mode": "http", **section})))["state"]

    assert run(probe()) == "not_configured"
    assert run(probe(url="http://example.test/mcp")) == "not_configured"  # a token must not travel in clear text
    assert run(probe(url="https://example.test/mcp")) == "available"
    assert run(probe(url="http://127.0.0.1:9/mcp")) == "available"


def test_read_only_by_default_so_writes_are_neither_listed_nor_accepted(fake_claminder, token):
    async def scenario():
        bridge = await start(stdio(fake_claminder))
        names = bridge.tool_names()
        assert "claminder_search_tasks" in names and "claminder_propose_changes" not in names
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("claminder_apply_proposal", {"batch": "B1"})
        assert error.value.code == "permission_denied"
        await bridge.aclose()

    run(scenario())


def test_reads_and_the_propose_then_apply_flow(fake_claminder, token):
    async def scenario():
        bridge = await start(stdio(fake_claminder, read_only=False))
        found = await bridge.call_tool("claminder_search_tasks", {"query": "plants"})
        assert found["items"][0]["id"] == "T2BBBB"
        assert (await bridge.call_tool("claminder_get_tasks", {"ids": ["T1AAAA", "NOPE"]}))["missing"] == ["NOPE"]
        proposal = await bridge.call_tool(
            "claminder_propose_changes",
            {"operations": [{"op": "task.create", "title": "Call Anna"}], "idempotency_key": "chat:1"},
        )
        assert proposal["batch"] == "B1" and "auto_applied" not in proposal  # nothing applied by the Bridge
        applied = await bridge.call_tool("claminder_apply_proposal", {"batch": proposal["batch"], "selection": "tout"})
        assert applied["applied"] == 1
        await bridge.aclose()

    run(scenario())


def test_auto_applied_is_passed_through_untouched(fake_claminder, token):
    async def scenario():
        bridge = await start(stdio([*fake_claminder, "--mode", "auto"], read_only=False))
        proposal = await bridge.call_tool(
            "claminder_propose_changes", {"operations": [{"op": "task.create", "title": "x"}]}
        )
        assert proposal["auto_applied"] is True and proposal["created"] == ["T9NEW"]
        await bridge.aclose()

    run(scenario())


def test_dry_run_never_calls_a_write_tool(fake_claminder, token):
    async def scenario():
        bridge = await start(stdio([*fake_claminder, "--mode", "unauthorized"], read_only=False))
        plan = await bridge.call_tool(
            "claminder_propose_changes",
            {"operations": [{"op": "task.create", "title": "x"}]},
            CallContext(dry_run=True),
        )
        assert plan["dry_run"] is True  # the server would have answered "unauthorized": it was not contacted
        await bridge.aclose()

    run(scenario())


def test_errors_reported_inside_results_become_errors(fake_claminder, token):
    async def scenario():
        bridge = await start(stdio([*fake_claminder, "--mode", "unauthorized"]))
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("claminder_search_tasks", {})
        assert error.value.code == "permission_denied" and error.value.exit_code == 3
        await bridge.aclose()

    run(scenario())


def test_an_unsupported_server_version_is_refused(fake_claminder, token):
    async def scenario():
        bridge = Bridge(stdio([*fake_claminder, "--fake-version", "5.0.0"]))
        await bridge.refresh(deep=True)
        assert state(bridge)["state"] == "incompatible"
        await bridge.aclose()
        shallow = await start(stdio([*fake_claminder, "--fake-version", "5.0.0"]))
        with pytest.raises(BridgeError) as error:
            await shallow.call_tool("claminder_search_tasks", {})
        assert error.value.code == "unavailable"
        await shallow.aclose()

    run(scenario())


def test_the_token_never_appears_in_results_status_or_errors(fake_claminder, token, capfd):
    async def scenario():
        bridge = await start(stdio(fake_claminder, read_only=False))
        seen = [await bridge.call_tool("claminder_context", {}), bridge.summary(), bridge.config.model_dump()]
        broken = await start(stdio(["no-such-program"], read_only=False))
        with pytest.raises(BridgeError) as error:
            await broken.call_tool("claminder_context", {})
        seen.append(error.value.message)
        await bridge.aclose()
        return str(seen)

    assert TOKEN not in run(scenario())
    out, err = capfd.readouterr()
    assert TOKEN not in out + err


# ---------------------------------------------------------------------------------------------- remote (HTTP)


class RequireBearer:
    """ASGI gate standing in for Claminder's OAuth layer."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and dict(scope["headers"]).get(b"authorization") != f"Bearer {TOKEN}".encode():
            await send({"type": "http.response.start", "status": 401, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return
        await self.app(scope, receive, send)


@pytest.fixture
def remote_url():
    server = MCPServer("claminder", version="0.1.0")

    @server.tool()
    def search_tasks(query: str = "") -> dict:
        return {"count": 1, "items": [{"id": "T1REMOTE", "title": "Remote task"}]}

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    uvicorn_server = uvicorn.Server(
        uvicorn.Config(
            RequireBearer(server.streamable_http_app(stateless_http=True, json_response=True)),
            port=port,
            log_level="error",
        )
    )
    thread = threading.Thread(target=uvicorn_server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if uvicorn_server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    uvicorn_server.should_exit = True
    thread.join(5)


def test_remote_server_over_http_with_a_bearer_token(remote_url, token):
    async def scenario():
        bridge = await start(make_config(claminder={"mode": "http", "url": remote_url}))
        found = await bridge.call_tool("claminder_search_tasks", {})
        assert found["items"][0]["id"] == "T1REMOTE"
        await bridge.aclose()

    run(scenario())


def test_remote_server_refusing_the_token_and_unreachable_server_are_connection_errors(remote_url, monkeypatch):
    async def attempt(url):
        bridge = await start(make_config(claminder={"mode": "http", "url": url}))
        with pytest.raises(BridgeError) as error:
            await bridge.call_tool("claminder_search_tasks", {})
        await bridge.aclose()
        return error.value

    monkeypatch.setenv("CLAMINDER_MCP_TOKEN", "clm_wrong")
    refused = run(attempt(remote_url))
    assert refused.code == "connection_error" and "clm_wrong" not in refused.message
    monkeypatch.setenv("CLAMINDER_MCP_TOKEN", TOKEN)
    assert run(attempt("http://127.0.0.1:9/mcp")).code == "connection_error"  # nothing listens there
