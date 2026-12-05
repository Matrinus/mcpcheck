"""Fixture server: answers initialize after 1.2 s, otherwise healthy."""

import json
import sys
import time

for line in sys.stdin:
    message = json.loads(line)
    method = message.get("method")
    if method == "initialize":
        time.sleep(1.2)
        print(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "result": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "fixture-slowish", "version": "1.0.0"},
                    },
                }
            ),
            flush=True,
        )
    elif method == "tools/list":
        print(
            json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": {"tools": []}}),
            flush=True,
        )
    elif method == "resources/list":
        print(
            json.dumps(
                {"jsonrpc": "2.0", "id": message["id"], "result": {"resources": []}}
            ),
            flush=True,
        )
