"""Tests for probe.probe_server / probe_all and their CLI (Z4 tables)."""

from __future__ import annotations

import hashlib
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from mcpcheck import probe, protocol
from mcpcheck.probe import probe_all, probe_server

SERVERS = Path(__file__).parent / "fixtures" / "servers"

INLINE_SERVER = """
import json
import os
import sys

mode = sys.argv[1]


def send(payload):
    print(json.dumps(payload), flush=True)


for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message:
        continue
    method = message.get("method")
    if method == "initialize":
        send(
            {
                "jsonrpc": "2.0",
                "id": message["id"],
                "result": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "serverInfo": {
                        "name": "inline",
                        "version": os.environ.get("Z4_TOKEN", ""),
                    },
                },
            }
        )
    elif method == "tools/list":
        tools = []
        if mode == "longdesc":
            tools = [{"name": "tool", "description": "x" * 300}]
        send({"jsonrpc": "2.0", "id": message["id"], "result": {"tools": tools}})
    elif method == "resources/list":
        send(
            {
                "jsonrpc": "2.0",
                "id": message["id"],
                "error": {"code": -1, "message": "no resources here"},
            }
        )
"""


def fixture_server(name: str, fixture: str, env: dict[str, str] | None = None) -> dict:
    values = env or {}
    return {
        "name": name,
        "transport": "stdio",
        "command": sys.executable,
        "args": [str(SERVERS / f"{fixture}.py")],
        "env": values,
        "env_keys": sorted(values),
        "error": None,
    }


def inline_server(mode: str, env: dict[str, str] | None = None) -> dict:
    values = env or {}
    return {
        "name": "inline",
        "transport": "stdio",
        "command": sys.executable,
        "args": ["-c", INLINE_SERVER, mode],
        "env": values,
        "env_keys": sorted(values),
        "error": None,
    }


def group_pids(pgid: int) -> list[int]:
    listing = subprocess.run(
        ["ps", "-A", "-o", "pid=,pgid="],
        capture_output=True,
        text=True,
        check=False,
    )
    found: list[int] = []
    for line in listing.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == str(pgid):
            found.append(int(parts[0]))
    return found


@pytest.fixture(autouse=True)
def guard(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[int]]:
    """Record every spawned PID and assert no process group survives the test."""
    pids: list[int] = []
    original = protocol.Popen

    def recording_popen(*args: Any, **kwargs: Any) -> Any:
        proc = original(*args, **kwargs)
        pids.append(proc.pid)
        return proc

    monkeypatch.setattr(protocol, "Popen", recording_popen)
    yield pids
    leftover = [pid for pid in pids if group_pids(pid)]
    assert not leftover, f"process groups still alive: {leftover}"


def test_ok_reports_two_tools_and_stable_hashes() -> None:
    server = fixture_server("ok", "ok")
    result = probe_server(server)
    assert result["status"] == "ok"
    assert result["error"] is None
    assert isinstance(result["startup_ms"], int)
    assert result["startup_ms"] >= 0
    assert result["protocol_version"] == "2025-06-18"
    assert result["server_info"] == {"name": "fixture-ok", "version": "1.0.0"}
    assert [tool["name"] for tool in result["tools"]] == ["echo", "add"]
    assert result["resource_count"] == 0
    assert result["skipped_lines"] == 0
    assert result["duplicate_tools"] == []
    assert set(result) == {
        "name",
        "config_path",
        "header_keys",
        "transport",
        "status",
        "startup_ms",
        "protocol_version",
        "server_info",
        "tools",
        "resource_count",
        "skipped_lines",
        "duplicate_tools",
        "error",
    }
    assert result["tools"] == probe_server(server)["tools"]


def test_paged_tools_are_merged() -> None:
    result = probe_server(fixture_server("paged", "paged"))
    assert result["status"] == "ok"
    assert [tool["name"] for tool in result["tools"]] == ["alpha", "beta", "gamma"]


def test_loop_hits_pagination_limit_quickly() -> None:
    started = time.monotonic()
    result = probe_server(fixture_server("loop", "loop"))
    elapsed = time.monotonic() - started
    assert result["status"] == "error"
    assert result["error"] == "pagination limit"
    assert elapsed < 2.0
    # 50 identycznych stron nie może produkować 50 wpisów w raporcie
    assert result["duplicate_tools"] == ["echo"]


def test_duplicate_tool_keeps_first_and_is_reported() -> None:
    result = probe_server(fixture_server("dup", "dup"))
    assert result["status"] == "ok"
    assert result["duplicate_tools"] == ["echo"]
    assert [tool["name"] for tool in result["tools"]] == ["echo"]
    assert result["tools"][0]["description"] == "First copy"


def test_slow_server_times_out() -> None:
    result = probe_server(fixture_server("slow", "slow"), timeout=1.0)
    assert result["status"] == "timeout"
    assert result["error"] is not None
    assert result["startup_ms"] == 0


def test_crash_server_is_an_error_with_exit_code() -> None:
    result = probe_server(fixture_server("crash", "crash"))
    assert result["status"] == "error"
    assert "7" in (result["error"] or "")


def test_spawn_failure_is_an_error() -> None:
    server = fixture_server("missing", "ok")
    server["command"] = "/nonexistent/mcpcheck-server"
    result = probe_server(server)
    assert result["status"] == "error"
    assert (result["error"] or "").startswith("spawn:")


def test_http_transport_is_no_longer_unsupported() -> None:
    """Z10: the unsupported branch is gone; a bad URL is a normal error."""
    result = probe_server(
        {
            "name": "remote",
            "transport": "http",
            "command": None,
            "url": "http://127.0.0.1:1/mcp",
            "headers": {},
            "header_keys": [],
            "error": None,
        },
        timeout=0.5,
    )
    assert result["status"] == "error"
    assert result["status"] != "unsupported"


def test_session_receives_expanded_env() -> None:
    result = probe_server(inline_server("longdesc", env={"Z4_TOKEN": "sentinel"}))
    assert result["status"] == "ok"
    assert result["server_info"]["version"] == "sentinel"


def test_description_is_truncated_and_missing_schema_hashes_empty_object() -> None:
    result = probe_server(inline_server("longdesc"))
    [tool] = result["tools"]
    assert len(tool["description"]) == 200
    assert tool["schema_sha256"] == hashlib.sha256(b"{}").hexdigest()


def test_resources_failure_is_ignored() -> None:
    result = probe_server(inline_server("longdesc"))
    assert result["status"] == "ok"
    assert result["resource_count"] == 0


def test_probe_all_sorted_by_name() -> None:
    results = probe_all(
        [fixture_server("zeta", "ok"), fixture_server("alpha", "ok")],
        concurrency=2,
    )
    assert [result["name"] for result in results] == ["alpha", "zeta"]


def test_probe_all_turns_thread_exception_into_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(server: dict, timeout: float = 5.0) -> dict:
        if server["name"] == "boom":
            raise RuntimeError("kaboom")
        return {"name": server["name"], "status": "ok"}

    monkeypatch.setattr(probe, "probe_server", broken)
    results = probe_all([fixture_server("boom", "ok"), fixture_server("fine", "ok")])
    assert [result["status"] for result in results] == ["error", "ok"]
    assert results[0]["error"] == "kaboom"


def test_five_fixtures_under_five_seconds() -> None:
    servers = [
        fixture_server("ok", "ok"),
        fixture_server("paged", "paged"),
        fixture_server("loop", "loop"),
        fixture_server("dup", "dup"),
        fixture_server("slow", "slow"),
    ]
    started = time.monotonic()
    results = probe_all(servers, timeout=1.0, concurrency=4)
    elapsed = time.monotonic() - started
    assert elapsed < 5.0
    statuses = {result["name"]: result["status"] for result in results}
    assert statuses == {
        "dup": "ok",
        "loop": "error",
        "ok": "ok",
        "paged": "ok",
        "slow": "timeout",
    }


def test_probe_never_calls_tools() -> None:
    assert probe.__file__ is not None
    assert "tools/call" not in Path(probe.__file__).read_text()
