"""Run an existing MCP server (a child process or a remote URL) and call its tools.

The client connection is owned by one background task: anyio scopes must be exited by the task that entered
them, while tool calls arrive from many tasks. A dead or stuck connection is dropped and re-opened on the next call.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

import httpx2
from mcp import Client, ConnectionClosedError, MCPError, RequestTimeoutError, StdioServerParameters
from mcp.client.stdio import stdio_client

from reefkit_tools.core.configuration import tools_home
from reefkit_tools.core.errors import ToolsError
from reefkit_tools.core.results import WithImages

LOG = logging.getLogger(__name__)
CONNECT_TIMEOUT_S = 60


class BearerAuth(httpx2.Auth):
    def __init__(self, token: str):
        self._token = token

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self._token}"
        yield request


class McpHost:
    """Lazy, reusable connection to one MCP server."""

    def __init__(self, label: str, target: StdioServerParameters | str, auth: httpx2.Auth | None = None):
        self.label = label
        self._target = target
        self._auth = auth
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._client: Client | None = None
        self._stop = asyncio.Event()

    @property
    def log_path(self):
        return tools_home() / "logs" / f"{self.label.lower().replace(' ', '-').replace(chr(39), '')}.log"

    def _open_log(self):
        """A child's stderr goes to a bounded log file, never to our stdout and not as noise on the terminal."""
        try:
            path = self.log_path
            path.parent.mkdir(parents=True, exist_ok=True)
            mode = "w" if path.exists() and path.stat().st_size > 512_000 else "a"
            return open(path, mode, encoding="utf-8", errors="replace")  # noqa: SIM115 - closed in _run
        except OSError:
            return open(os.devnull, "w")  # noqa: SIM115

    async def _run(self, ready: asyncio.Future) -> None:
        errlog = self._open_log() if isinstance(self._target, StdioServerParameters) else None
        try:
            target = stdio_client(self._target, errlog=errlog) if errlog else self._target
            async with Client(target, auth=self._auth) as client:
                self._client = client
                ready.set_result(client)
                await self._stop.wait()
        except BaseException as error:  # noqa: BLE001 - reported to the caller waiting on ``ready``
            if not ready.done():
                ready.set_exception(error)
            elif not isinstance(error, asyncio.CancelledError):
                LOG.warning("%s: connection ended: %s", self.label, _leaf(error))
        finally:
            self._client = None
            if errlog:
                errlog.close()

    async def _connect(self) -> Client:
        async with self._lock:
            if self._client is not None and self._task is not None and not self._task.done():
                return self._client
            await self._drop()
            self._stop = asyncio.Event()
            ready: asyncio.Future = asyncio.get_running_loop().create_future()
            self._task = asyncio.create_task(self._run(ready))
            try:
                return await asyncio.wait_for(asyncio.shield(ready), CONNECT_TIMEOUT_S)
            except TimeoutError:
                await self._drop()
                raise ToolsError("timeout", f"{self.label}: no answer while connecting.") from None
            except BaseException as error:
                await self._drop()
                raise ToolsError(
                    "connection_error", f"{self.label}: cannot connect ({_leaf(error)}). Details: {self.log_path}"
                ) from error

    async def _drop(self) -> None:
        task, self._task = self._task, None
        self._stop.set()
        if task is not None:
            done, _ = await asyncio.wait({task}, timeout=5)  # graceful: the owner task closes the child itself
            if not done:
                task.cancel()
                await asyncio.wait({task}, timeout=5)
        self._client = None

    async def server_version(self) -> str | None:
        client = await self._connect()
        info = client.server_info
        return info.version if info else None

    async def call(self, tool: str, arguments: dict[str, Any], timeout: float, images: bool = False) -> Any:
        """Call ``tool`` and return its structured result; a tool-level failure raises ``tool_error``.

        With ``images=True`` the image content of the answer is kept (``WithImages``); other callers never see it.
        """
        client = await self._connect()
        try:
            async with asyncio.timeout(timeout):
                result = await client.call_tool(tool, arguments)
        except TimeoutError:
            await self._drop()  # a stuck server must not keep a half-finished request alive
            raise ToolsError("timeout", f"{self.label}: {tool} did not finish within {timeout:g} s.") from None
        except (ConnectionClosedError, RequestTimeoutError) as error:
            await self._drop()
            raise ToolsError("connection_error", f"{self.label}: the connection was lost ({_leaf(error)}).") from error
        except MCPError as error:
            raise ToolsError("tool_error", f"{self.label}: {error.message}") from error
        except Exception as error:
            await self._drop()
            raise ToolsError("connection_error", f"{self.label}: {_leaf(error)}") from error
        data = unwrap(self.label, result)
        found = [(c.mime_type, c.data) for c in result.content if getattr(c, "type", "") == "image"]
        return WithImages(data, found) if images and found else data

    async def aclose(self) -> None:
        async with self._lock:
            await self._drop()


def unwrap(label: str, result: Any) -> Any:
    text = " ".join(c.text for c in result.content if getattr(c, "type", "") == "text")
    if result.is_error:
        raise ToolsError("tool_error", f"{label}: {text or 'the tool failed'}")
    data = result.structured_content
    if data is None:
        try:
            return json.loads(text)
        except ValueError:
            return {"text": text}
    if isinstance(data, dict) and list(data) == ["result"]:
        return data["result"]  # MCP wraps non-object returns as {"result": ...}
    return data


def _leaf(error: BaseException) -> str:
    while isinstance(error, BaseExceptionGroup) and error.exceptions:
        error = error.exceptions[0]
    return f"{type(error).__name__}: {error}"[:300]
