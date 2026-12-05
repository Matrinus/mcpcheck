"""Streamable HTTP JSON-RPC client for remote MCP servers.

Same surface as `protocol.Session` (start/request/close plus the measured
attributes), but the transport is one POST per JSON-RPC message. Only the
standard library is used: http.client, urllib.parse and json.

Deliberate limits: no server-initiated GET stream, no resumability, no OAuth.
Header values from the config never reach JSON output or error messages.
"""

from __future__ import annotations

import json
import re
import time
from http.client import HTTPConnection, HTTPResponse, HTTPSConnection
from typing import Any, NoReturn, Self
from urllib.parse import urljoin, urlsplit

from mcpcheck import __version__
from mcpcheck.protocol import PROTOCOL_VERSION, TransportError

REDIRECTS = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 3
ERROR_BODY_LIMIT = 4096
SENSITIVE_HEADER = re.compile(r"(authorization|cookie|token|key)", re.IGNORECASE)
JSON_TYPES = frozenset({"application/json", "application/json-rpc"})


class HttpSession:
    """One MCP server speaking streamable HTTP (POST + JSON or SSE response)."""

    def __init__(self, url: str, headers: dict[str, str] | None = None) -> None:
        self.url = url
        self.headers = dict(headers or {})
        self.server_info: dict[str, Any] = {}
        self.protocol_version: str | None = None
        self.startup_ms: float = 0.0
        self.skipped_lines = 0
        self._session_id: str | None = None
        self._initialized = False
        self._next_id = 1
        self._default_timeout = 5.0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def start(self, timeout: float = 5.0) -> dict[str, Any]:
        if self._initialized:
            raise TransportError("protocol", "session already started")
        self._default_timeout = timeout
        begun = time.monotonic()
        message, response_headers = self._call(
            {
                "jsonrpc": "2.0",
                "id": self._take_id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "mcpcheck", "version": __version__},
                },
            },
            timeout,
            "initialize",
        )
        self.startup_ms = (time.monotonic() - begun) * 1000.0
        self._session_id = response_headers.get("Mcp-Session-Id") or None
        result = self._result(message, "initialize")
        info = result.get("serverInfo")
        self.server_info = info if isinstance(info, dict) else {}
        version = result.get("protocolVersion")
        self.protocol_version = version if isinstance(version, str) else None
        self._initialized = True
        self._notify("notifications/initialized", timeout)
        return self.server_info

    def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        if not self._initialized:
            raise TransportError("protocol", "session not started")
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._take_id(),
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        message, _ = self._call(payload, timeout or self._default_timeout, method)
        return self._result(message, method)

    def close(self) -> None:
        self._initialized = False

    def _take_id(self) -> int:
        request_id = self._next_id
        self._next_id += 1
        return request_id

    def _result(self, message: dict[str, Any], waiting_for: str) -> dict[str, Any]:
        if "error" in message:
            error = message["error"]
            text = error.get("message") if isinstance(error, dict) else None
            self._fail("protocol", f"{waiting_for} failed: {text or error}")
        result = message.get("result")
        if not isinstance(result, dict):
            self._fail("protocol", f"{waiting_for} response has no result")
        return result

    def _call(
        self, payload: dict[str, Any], timeout: float, waiting_for: str
    ) -> tuple[dict[str, Any], Any]:
        conn, response, status = self._post(payload, timeout)
        try:
            if status == 404 and self._initialized:
                self._fail("http", "session expired (HTTP 404)")
            if not 200 <= status < 300:
                self._http_failure(status, response)
            content_type = (response.getheader("Content-Type") or "").split(";")[0].strip()
            media_type = content_type.lower()
            if media_type in JSON_TYPES:
                message = self._read_json(response, waiting_for)
            elif media_type == "text/event-stream":
                message = self._read_event(response, payload["id"], waiting_for)
            else:
                self._fail(
                    "protocol", f"unexpected content type: {content_type or '(none)'}"
                )
            if message.get("id") != payload["id"]:
                self._fail(
                    "protocol",
                    f"unexpected id {message.get('id')!r} while waiting for {waiting_for}",
                )
            return message, response.headers
        finally:
            response.close()
            conn.close()

    def _read_json(self, response: HTTPResponse, waiting_for: str) -> dict[str, Any]:
        body = response.read()
        if not body:
            self._fail("protocol", f"{waiting_for} returned an empty body")
        try:
            message = json.loads(body.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            self._fail("protocol", f"{waiting_for} returned invalid JSON")
        if not isinstance(message, dict):
            self._fail("protocol", f"{waiting_for} returned non-object JSON")
        return message

    def _read_event(
        self, response: HTTPResponse, request_id: int, waiting_for: str
    ) -> dict[str, Any]:
        """Read events until one carries our id; other events are counted."""
        data: list[str] = []
        while True:
            raw = response.readline()
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if not line:
                if not data:
                    continue
                text = "\n".join(data)
                data = []
                try:
                    message = json.loads(text)
                except json.JSONDecodeError:
                    self.skipped_lines += 1
                    continue
                if isinstance(message, dict) and message.get("id") == request_id:
                    return message
                self.skipped_lines += 1
                continue
            if line.startswith(":"):
                continue
            if line.startswith("data:"):
                data.append(line[5:].lstrip())
        self._fail("protocol", f"no response for {waiting_for} in event stream")

    def _notify(self, method: str, timeout: float) -> None:
        conn, response, status = self._post({"jsonrpc": "2.0", "method": method}, timeout)
        try:
            if not 200 <= status < 300:
                self._http_failure(status, response)
            response.read()
        finally:
            response.close()
            conn.close()

    def _post(
        self, payload: dict[str, Any], timeout: float
    ) -> tuple[HTTPConnection, HTTPResponse, int]:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        target = self.url
        for _ in range(MAX_REDIRECTS + 1):
            conn = self._connection(target, timeout)
            try:
                conn.request("POST", self._path(target), body=body, headers=self._headers())
                response = conn.getresponse()
            except TimeoutError as exc:
                conn.close()
                self._fail("timeout", f"timeout after {timeout:g}s: {exc}")
            except OSError as exc:
                conn.close()
                self._fail("connect", self._redact(str(exc)))
            if response.status not in REDIRECTS:
                return conn, response, response.status
            location = response.getheader("Location")
            response.read()
            response.close()
            conn.close()
            if not location:
                self._fail("http", f"HTTP {response.status} redirect without Location")
            target = urljoin(target, location)
        self._fail("http", f"more than {MAX_REDIRECTS} redirects")

    def _connection(self, url: str, timeout: float) -> HTTPConnection:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme not in {"http", "https"}:
            self._fail("protocol", f"unsupported url scheme: {scheme or '(none)'}")
        if not parts.hostname:
            self._fail("protocol", "url has no host")
        if scheme == "https":
            return HTTPSConnection(parts.hostname, parts.port, timeout=timeout)
        return HTTPConnection(parts.hostname, parts.port, timeout=timeout)

    def _path(self, url: str) -> str:
        parts = urlsplit(url)
        path = parts.path or "/"
        return f"{path}?{parts.query}" if parts.query else path

    def _headers(self) -> dict[str, str]:
        headers = dict(self.headers)
        headers["Content-Type"] = "application/json"
        headers["Accept"] = "application/json, text/event-stream"
        headers["User-Agent"] = f"mcpcheck/{__version__}"
        if self._session_id is not None:
            headers["Mcp-Session-Id"] = self._session_id
        if self._initialized and self.protocol_version is not None:
            headers["MCP-Protocol-Version"] = self.protocol_version
        return headers

    def _http_failure(self, status: int, response: HTTPResponse) -> NoReturn:
        response.read(ERROR_BODY_LIMIT)
        if status in {401, 403}:
            self._fail(
                "http",
                f"HTTP {status}: server requires auth: set headers",
            )
        self._fail("http", f"HTTP {status}")

    def _redact(self, text: str) -> str:
        for name, value in self.headers.items():
            if value and SENSITIVE_HEADER.search(name):
                text = text.replace(value, "<redacted>")
        return text

    def _fail(self, kind: str, detail: str) -> NoReturn:
        raise TransportError(kind, self._redact(detail))


class SseSession(HttpSession):
    """One MCP server speaking the deprecated HTTP+SSE transport.

    The client opens a single GET stream, waits for the ``endpoint`` event and
    then POSTs JSON-RPC messages to that endpoint. Responses arrive on the GET
    stream as ``message`` events, matched by JSON-RPC id.
    """

    def __init__(self, url: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(url, headers)
        self._endpoint: str | None = None
        self._stream_conn: HTTPConnection | None = None
        self._stream: HTTPResponse | None = None

    def start(self, timeout: float = 5.0) -> dict[str, Any]:
        if self._initialized:
            raise TransportError("protocol", "session already started")
        self._default_timeout = timeout
        begun = time.monotonic()
        self._open_stream(timeout)
        while True:
            event, data = self._next_event(timeout)
            if event == "endpoint":
                self._endpoint = urljoin(self.url, data.strip())
                break
            self.skipped_lines += 1
        request_id = self._take_id()
        self._post(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "mcpcheck", "version": __version__},
                },
            },
            timeout,
        )
        result = self._read_response(request_id, timeout, "initialize")
        self.startup_ms = (time.monotonic() - begun) * 1000.0
        info = result.get("serverInfo")
        self.server_info = info if isinstance(info, dict) else {}
        version = result.get("protocolVersion")
        self.protocol_version = version if isinstance(version, str) else None
        self._initialized = True
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, timeout)
        return self.server_info

    def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        if not self._initialized:
            raise TransportError("protocol", "session not started")
        request_id = self._take_id()
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        self._post(payload, timeout or self._default_timeout)
        return self._read_response(request_id, timeout or self._default_timeout, method)

    def close(self) -> None:
        self._initialized = False
        response, self._stream = self._stream, None
        conn, self._stream_conn = self._stream_conn, None
        if response is not None:
            try:
                response.close()
            except OSError:
                pass
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass

    def _open_stream(self, timeout: float) -> None:
        conn = self._connection(self.url, timeout)
        headers = dict(self.headers)
        headers["Accept"] = "text/event-stream"
        headers["User-Agent"] = f"mcpcheck/{__version__}"
        try:
            conn.request("GET", self._path(self.url), headers=headers)
            response = conn.getresponse()
        except TimeoutError as exc:
            conn.close()
            self._fail("timeout", f"timeout after {timeout:g}s: {exc}")
        except OSError as exc:
            conn.close()
            self._fail("connect", self._redact(str(exc)))
        if not 200 <= response.status < 300:
            try:
                self._http_failure(response.status, response)
            finally:
                response.close()
                conn.close()
        content_type = (response.getheader("Content-Type") or "").split(";")[0]
        media_type = content_type.strip().lower()
        if media_type != "text/event-stream":
            response.close()
            conn.close()
            self._fail("protocol", f"unexpected content type: {content_type or '(none)'}")
        self._stream_conn = conn
        self._stream = response

    def _next_event(self, timeout: float) -> tuple[str, str]:
        """Read one complete SSE event; an empty line dispatches it."""
        stream = self._stream
        conn = self._stream_conn
        if stream is None or conn is None:
            self._fail("protocol", "event stream is not open")
        deadline = time.monotonic() + timeout
        event: str | None = None
        data: list[str] = []
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._fail("timeout", "timeout waiting for event stream")
            if conn.sock is not None:
                try:
                    conn.sock.settimeout(max(0.001, remaining))
                except OSError:
                    pass
            try:
                raw = stream.readline()
            except TimeoutError:
                self._fail("timeout", "timeout waiting for event stream")
            except OSError as exc:
                self._fail("connect", self._redact(str(exc)))
            if not raw:
                self._fail("protocol", "event stream closed")
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if not line:
                if event is None and not data:
                    continue
                return event or "message", "\n".join(data)
            if line.startswith(":"):
                continue
            field, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if field == "event":
                event = value
            elif field == "data":
                data.append(value)

    def _read_response(
        self, request_id: int, timeout: float, waiting_for: str
    ) -> dict[str, Any]:
        while True:
            event, data = self._next_event(timeout)
            if event != "message":
                self.skipped_lines += 1
                continue
            try:
                message = json.loads(data)
            except json.JSONDecodeError:
                self.skipped_lines += 1
                continue
            if not isinstance(message, dict):
                self.skipped_lines += 1
                continue
            if message.get("id") != request_id:
                self.skipped_lines += 1
                continue
            return self._result(message, waiting_for)

    def _post(self, payload: dict[str, Any], timeout: float) -> None:
        endpoint = self._endpoint
        if endpoint is None:
            self._fail("protocol", "no endpoint event received")
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = dict(self.headers)
        headers["Content-Type"] = "application/json"
        headers["Accept"] = "application/json"
        headers["User-Agent"] = f"mcpcheck/{__version__}"
        conn = self._connection(endpoint, timeout)
        try:
            conn.request("POST", self._path(endpoint), body=body, headers=headers)
            response = conn.getresponse()
        except TimeoutError as exc:
            conn.close()
            self._fail("timeout", f"timeout after {timeout:g}s: {exc}")
        except OSError as exc:
            conn.close()
            self._fail("connect", self._redact(str(exc)))
        try:
            if not 200 <= response.status < 300:
                self._http_failure(response.status, response)
            response.read()
        finally:
            response.close()
            conn.close()
