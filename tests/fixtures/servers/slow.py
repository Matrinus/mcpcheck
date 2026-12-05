"""Fixture server: sleeps 3 s before answering initialize."""

import json
import sys
import time

for line in sys.stdin:
    message = json.loads(line)
    if message.get("method") != "initialize":
        continue
    time.sleep(3)
    print(
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": message["id"],
                "result": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "serverInfo": {"name": "fixture-slow", "version": "1.0.0"},
                },
            }
        ),
        flush=True,
    )
