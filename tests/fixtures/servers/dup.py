"""Fixture server: the same tool name appears twice."""

import json
import sys

TOOLS = [
    {"name": "echo", "description": "First copy", "inputSchema": {"type": "object"}},
    {
        "name": "echo",
        "description": "Second copy",
        "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}},
    },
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
                    "serverInfo": {"name": "fixture-dup", "version": "1.0.0"},
                },
            }
        )
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {"tools": TOOLS}})
    elif method == "resources/list":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {"resources": []}})
