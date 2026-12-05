"""Fixture server: valid initialize handshake and one tool."""

import json
import sys

TOOLS = [
    {
        "name": "echo",
        "description": "Echo the input back",
        "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}},
    }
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
                    "serverInfo": {"name": "fixture-ok", "version": "1.0.0"},
                },
            }
        )
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": message["id"], "result": {"tools": TOOLS}})
