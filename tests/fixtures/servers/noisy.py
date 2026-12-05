"""Fixture server: three log lines on stdout, then a valid handshake."""

import json
import sys

for line in ("starting up", "loading tools", "ready"):
    print(line, flush=True)

for line in sys.stdin:
    message = json.loads(line)
    if message.get("method") == "initialize":
        print(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": message["id"],
                    "result": {
                        "protocolVersion": "2025-06-18",
                        "capabilities": {},
                        "serverInfo": {"name": "fixture-noisy", "version": "1.0.0"},
                    },
                }
            ),
            flush=True,
        )
