"""Fixture MCP server over streamable HTTP, for tests only (127.0.0.1, port 0).

Endpoints are selected with the query string:
`/mcp?mode=json|paged|session|fail401|fail500|badtype|slow|redirect`.
"""

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

SESSION_ID = "fixture-session-1234"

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


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args: object) -> None:
        pass

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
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
        result = _result(message, mode)
        if result is None:
            body = {
                "jsonrpc": "2.0",
                "id": message["id"],
                "error": {"code": -32601, "message": "method not found"},
            }
        else:
            body = {"jsonrpc": "2.0", "id": message["id"], "result": result}
        content_type = "text/plain" if mode == "badtype" else "application/json"
        self._send(200, json.dumps(body).encode("utf-8"), content_type)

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


def create_server(port: int = 0) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
