"""Fixture server: tools/list split over two pages with nextCursor."""

import json
import sys

PAGES = {
    None: (
        [
            {
                "name": "alpha",
                "description": "First tool",
                "inputSchema": {"type": "object"},
            },
            {
                "name": "beta",
                "description": "Second tool",
                "inputSchema": {"type": "object"},
            },
        ],
        "page-2",
    ),
    "page-2": (
        [{"name": "gamma", "description": "Third tool", "inputSchema": {"type": "object"}}],
        None,
    ),
}


if "echo" in sys.argv[1:]:
    PAGES[None] = (
        [
            *PAGES[None][0],
            {
                "name": "echo",
                "description": "Echo the input back",
                "inputSchema": {"type": "object"},
            },
        ],
        PAGES[None][1],
    )


def send(payload):
    print(json.dumps(payload), flush=True)


for line in sys.stdin:
    message = json.loads(line)
    method = message.get("method")
    if method == "initialize":
        send(
            {
                "jsonrpc": "2.0",
                "id": message["id"],
                "result": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "fixture-paged", "version": "1.0.0"},
                },
            }
        )
    elif method == "tools/list":
        cursor = (message.get("params") or {}).get("cursor")
        tools, next_cursor = PAGES.get(cursor, ([], None))
        result = {"tools": tools}
        if next_cursor is not None:
            result["nextCursor"] = next_cursor
        send({"jsonrpc": "2.0", "id": message["id"], "result": result})
    elif method == "resources/list":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {"resources": []}})
