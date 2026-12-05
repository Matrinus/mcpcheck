"""Tests for protocol.Session against the fixture servers (Z3 table)."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from mcpcheck import protocol
from mcpcheck.protocol import Session, TransportError

SERVERS = Path(__file__).parent / "fixtures" / "servers"

INLINE_SERVER = """
import json
import sys

mode = sys.argv[1]
for line in sys.stdin:
    message = json.loads(line)
    if "id" not in message:
        continue
    if mode == "error":
        out = {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -1, "message": "nope"}}
    elif mode == "wrongid":
        out = {"jsonrpc": "2.0", "id": message["id"] + 1, "result": {}}
    elif mode == "noresult":
        out = {"jsonrpc": "2.0", "id": message["id"]}
    elif mode == "listresult":
        out = {"jsonrpc": "2.0", "id": message["id"], "result": []}
    elif mode == "listjson":
        print("[1, 2]", flush=True)
        out = {
            "jsonrpc": "2.0",
            "id": message["id"],
            "result": {"serverInfo": {"name": "inline", "version": "0"}},
        }
    else:
        raise SystemExit(f"unknown mode: {mode}")
    print(json.dumps(out), flush=True)
"""


def server(name: str) -> list[str]:
    return [sys.executable, str(SERVERS / f"{name}.py")]


def inline(mode: str) -> list[str]:
    return [sys.executable, "-c", INLINE_SERVER, mode]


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
    """Record every spawned PID, then assert the group is gone and the test was fast."""
    started = time.monotonic()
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
    elapsed = time.monotonic() - started
    assert elapsed < 3.0, f"test took {elapsed:.2f}s"


def test_ok_start_returns_server_info() -> None:
    with Session(server("ok"), {}) as session:
        info = session.start()
        assert info["name"] == "fixture-ok"
        assert info["version"] == "1.0.0"
        assert session.startup_ms >= 0
        assert session.skipped_lines == 0


def test_ok_request_returns_result() -> None:
    with Session(server("ok"), {}) as session:
        session.start()
        result = session.request("tools/list")
    assert result["tools"][0]["name"] == "echo"


def test_slow_times_out() -> None:
    session = Session(server("slow"), {})
    try:
        started = time.monotonic()
        with pytest.raises(TransportError) as caught:
            session.start(timeout=1.0)
        elapsed = time.monotonic() - started
    finally:
        session.close()
    assert caught.value.kind == "timeout"
    assert elapsed >= 1.0


def test_crash_reports_exit_code() -> None:
    with Session(server("crash"), {}) as session, pytest.raises(TransportError) as caught:
        session.start()
    assert caught.value.kind == "exit"
    assert "7" in caught.value.detail


def test_noisy_logs_are_skipped() -> None:
    with Session(server("noisy"), {}) as session:
        info = session.start()
        assert info["name"] == "fixture-noisy"
        assert session.skipped_lines == 3


def test_badjson_raises_transport_error() -> None:
    with Session(server("badjson"), {}) as session, pytest.raises(TransportError) as caught:
        session.start(timeout=1.0)
    assert caught.value.kind in {"timeout", "protocol"}


def test_buffer_limit_is_protocol_error() -> None:
    with Session(server("ok"), {}) as session:
        session.start()
        session._buffer = b"x" * (protocol.BUFFER_LIMIT + 1)
        with pytest.raises(TransportError) as caught:
            session.request("tools/list")
    assert caught.value.kind == "protocol"
    assert "buffer limit" in caught.value.detail


def test_spawn_error_is_reported() -> None:
    session = Session(["/nonexistent/mcpcheck-server"], {})
    with pytest.raises(TransportError) as caught:
        session.start()
    assert caught.value.kind == "spawn"


def test_close_is_idempotent_and_safe_before_start() -> None:
    session = Session(server("ok"), {})
    session.close()
    session.start()
    session.close()
    session.close()


def test_second_start_is_rejected() -> None:
    with Session(server("ok"), {}) as session:
        session.start()
        with pytest.raises(TransportError) as caught:
            session.start()
    assert caught.value.kind == "protocol"


def test_request_before_start_is_rejected() -> None:
    with Session(server("ok"), {}) as session, pytest.raises(TransportError) as caught:
        session.request("tools/list")
    assert caught.value.kind == "protocol"


def test_context_manager_closes_process() -> None:
    session = Session(server("ok"), {})
    with session:
        session.start()
        proc = session._proc
        assert proc is not None
        pid = proc.pid
    assert group_pids(pid) == []


def test_two_runs_are_identical() -> None:
    def snapshot() -> dict[str, Any]:
        with Session(server("ok"), {}) as session:
            info = session.start()
            tools = session.request("tools/list")
            return {"info": info, "tools": tools, "skipped": session.skipped_lines}

    assert snapshot() == snapshot()


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("error", "nope"),
        ("wrongid", "unexpected id"),
        ("noresult", "no result"),
        ("listresult", "non-object result"),
    ],
)
def test_jsonrpc_violations_are_protocol_errors(mode: str, expected: str) -> None:
    with Session(inline(mode), {}) as session, pytest.raises(TransportError) as caught:
        session.start()
    assert caught.value.kind == "protocol"
    assert expected in caught.value.detail


def test_non_object_json_line_is_skipped() -> None:
    with Session(inline("listjson"), {}) as session:
        info = session.start()
        assert info["name"] == "inline"
        assert session.skipped_lines == 1


def test_protocol_does_not_import_probe() -> None:
    assert protocol.__file__ is not None
    source = Path(protocol.__file__).read_text()
    assert "probe" not in source
