"""Fixture server: exposes more than 30 tools (DOC009)."""

import json
import sys

PREFIX = sys.argv[1] if len(sys.argv) > 1 else "tool"

TOOLS = [
    {
        "name": f"{PREFIX}_{index:02d}",
        "description": f"Tool number {index}",
        "inputSchema": {"type": "object", "properties": {}},
    }
    for index in range(31)
]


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
                    "serverInfo": {"name": "fixture-many", "version": "1.0.0"},
                },
            }
        )
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {"tools": TOOLS}})
    elif method == "resources/list":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {"resources": []}})
