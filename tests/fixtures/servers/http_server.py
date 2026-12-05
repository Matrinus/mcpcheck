"""Fixture MCP server over streamable HTTP and legacy SSE, for tests only.

Streamable endpoints are selected with the query string:
`/mcp?mode=json|paged|session|fail401|fail500|badtype|slow|redirect`.

Legacy SSE: `GET /sse?mode=legacy|auth|silent` streams an `endpoint` event that
points at `/messages?session_id=...`; POSTing JSON-RPC there queues the response
onto the same GET stream as an `event: message`.
"""

import json
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import count
from typing import Any
from urllib.parse import SplitResult, parse_qs, urlsplit

SESSION_ID = "fixture-session-1234"
STREAM_LIFETIME = 10.0

TOOLS = [
    {
        "name": "echo",
        "description": "Echo the input back",
        "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}},
    },
    {
        "name": "add",
        "description": "Add two numbers",
        "inputSchema": {
            "type": "object",
            "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
            "required": ["a", "b"],
        },
    },
]

OTHERS = [
    {
        "name": "beta",
        "description": "Second page",
        "inputSchema": {"type": "object"},
    },
    {
        "name": "gamma",
        "description": "Second page too",
        "inputSchema": {"type": "object"},
    },
]

_LEGACY_IDS = count(1)


def _result(message: dict[str, Any], mode: str) -> dict[str, Any] | None:
    method = message.get("method")
    if method == "initialize":
        return {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "fixture-http", "version": "1.0.0"},
        }
    if method == "tools/list":
        cursor = (message.get("params") or {}).get("cursor")
        if mode == "paged":
            if cursor == "page-2":
                return {"tools": OTHERS}
            return {"tools": TOOLS[:1], "nextCursor": "page-2"}
        return {"tools": TOOLS}
    if method == "resources/list":
        return {"resources": []}
    return None


class LegacyState:
    """Per-server registry of open SSE streams keyed by session id."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queues: dict[str, queue.Queue[str | None]] = {}

    def new_session(self) -> str:
        session_id = f"legacy-{next(_LEGACY_IDS)}"
        with self._lock:
            self._queues[session_id] = queue.Queue()
        return session_id

    def stream(self, session_id: str) -> queue.Queue[str | None] | None:
        with self._lock:
            return self._queues.get(session_id)

    def drop(self, session_id: str) -> None:
        with self._lock:
            self._queues.pop(session_id, None)


class LegacyHTTPServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler]):
        super().__init__(address, handler)
        self.legacy = LegacyState()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    @property
    def legacy(self) -> LegacyState:
        server = self.server
        assert isinstance(server, LegacyHTTPServer)
        return server.legacy

    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path != "/sse":
            self._send(404, b'{"error": "not found"}')
            return
        mode = parse_qs(parsed.query).get("mode", ["legacy"])[0]
        if mode == "auth" and not self.headers.get("Authorization"):
            self._send(401, b'{"error": "unauthorized"}')
            return
        session_id = self.legacy.new_session()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        if mode == "silent":
            self._stay_silent()
            self.legacy.drop(session_id)
            return
        endpoint = f"/messages?session_id={session_id}&mode={mode}"
        self.wfile.write(f"event: endpoint\ndata: {endpoint}\n\n".encode())
        self.wfile.flush()
        self._stream_events(session_id)

    def _stay_silent(self) -> None:
        for _ in range(100):
            time.sleep(0.05)

    def _stream_events(self, session_id: str) -> None:
        events = self.legacy.stream(session_id)
        if events is None:
            return
        deadline = time.monotonic() + STREAM_LIFETIME
        try:
            while time.monotonic() < deadline:
                try:
                    payload = events.get(timeout=0.1)
                except queue.Empty:
                    continue
                if payload is None:
                    break
                frame = f"event: message\ndata: {payload}\n\n"
                self.wfile.write(frame.encode("utf-8"))
                self.wfile.flush()
        except OSError:
            pass
        finally:
            self.legacy.drop(session_id)

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
        if parsed.path == "/messages":
            self._handle_legacy_post(parsed)
            return
        self._handle_streamable_post(parsed)

    def _handle_streamable_post(self, parsed: SplitResult) -> None:
        mode = parse_qs(parsed.query).get("mode", ["json"])[0]
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        if mode == "redirect":
            self.send_response(307)
            self.send_header("Location", "/mcp?mode=json")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if mode == "fail401":
            self._send(401, b'{"error": "unauthorized"}')
            return
        if mode == "fail500":
            self._send(500, b'{"error": "boom"}')
            return
        if mode == "slow":
            time.sleep(3)
        message = json.loads(raw.decode("utf-8"))
        if "id" not in message:
            self._send(202, b"")
            return
        if (
            mode == "session"
            and message.get("method") != "initialize"
            and self.headers.get("Mcp-Session-Id") != SESSION_ID
        ):
            self._send(400, b'{"error": "missing session id"}')
            return
        body = self._response_body(message, mode)
        content_type = "text/plain" if mode == "badtype" else "application/json"
        self._send(200, json.dumps(body).encode("utf-8"), content_type)

    def _handle_legacy_post(self, parsed: SplitResult) -> None:
        query = parse_qs(parsed.query)
        session_id = query.get("session_id", [""])[0]
        mode = query.get("mode", ["legacy"])[0]
        if mode == "auth" and not self.headers.get("Authorization"):
            self._send(401, b'{"error": "unauthorized"}')
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        message = json.loads(raw.decode("utf-8"))
        if "id" in message:
            events = self.legacy.stream(session_id)
            if events is not None:
                events.put(json.dumps(self._response_body(message, mode)))
        self._send(202, b"")

    def _response_body(self, message: dict[str, Any], mode: str) -> dict[str, Any]:
        result = _result(message, mode)
        if result is None:
            return {
                "jsonrpc": "2.0",
                "id": message["id"],
                "error": {"code": -32601, "message": "method not found"},
            }
        return {"jsonrpc": "2.0", "id": message["id"], "result": result}

    def _send(
        self, status: int, body: bytes, content_type: str = "application/json"
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if self.path.startswith("/mcp"):
            self.send_header("Mcp-Session-Id", SESSION_ID)
        self.end_headers()
        self.wfile.write(body)


def create_server(port: int = 0) -> LegacyHTTPServer:
    return LegacyHTTPServer(("127.0.0.1", port), Handler)
