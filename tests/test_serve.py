"""Tests for `mcpcheck serve` (Z9 table).

The MCP client is the project's own `Session` from `protocol.py`, against a real
`mcpcheck serve` process. Rows 8, 9 and 11 need the raw JSON-RPC error object and
raw stdout lines, which `Session` deliberately turns into `TransportError`; those
three use a minimal line client over the same real subprocess (no mocks).
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

import mcpcheck
from mcpcheck.probe import probe_server
from mcpcheck.protocol import Session

SERVERS = Path(__file__).parent / "fixtures" / "servers"
SERVE = [sys.executable, "-m", "mcpcheck.cli", "serve"]


def ok_server(mode: str = "") -> dict[str, Any]:
    args = [str(SERVERS / "ok.py")]
    if mode:
        args.append(mode)
    return {"command": sys.executable, "args": args}


def config_file(directory: Path, servers: dict[str, Any], name: str = "cfg.json") -> Path:
    path = directory / name
    path.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    return path


def write_lock(config: Path, lock: Path) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "mcpcheck.cli",
            "lock",
            "--config",
            str(config),
            "-o",
            str(lock),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr


def empty_lock() -> dict[str, Any]:
    return {"lockfile_version": 1, "generated_by": "mcpcheck test", "servers": {}}


def fake_lock(names: tuple[str, ...]) -> dict[str, Any]:
    empty = hashlib.sha256(b"").hexdigest()
    return {
        "lockfile_version": 1,
        "generated_by": "mcpcheck test",
        "servers": {
            "fixture": {
                "transport": "stdio",
                "tools": {
                    name: {"schema_sha256": "0" * 64, "description_sha256": empty}
                    for name in names
                },
            }
        },
    }


def call_tool(
    session: Session, name: str, arguments: dict[str, Any] | None = None
) -> tuple[dict[str, Any], dict[str, Any]]:
    result = session.request("tools/call", {"name": name, "arguments": arguments or {}})
    return result, json.loads(result["content"][0]["text"])


class RawClient:
    """Minimal line-delimited JSON-RPC client over a real server subprocess."""

    def __init__(self, *args: str) -> None:
        self.proc = subprocess.Popen(
            [*SERVE, *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            start_new_session=True,
        )

    def send(self, payload: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()

    def read(self) -> dict[str, Any]:
        assert self.proc.stdout is not None
        line = self.proc.stdout.readline()
        assert line, "server closed stdout"
        return json.loads(line)

    def call(
        self, request_id: int, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        self.send(payload)
        return self.read()

    def initialize(self) -> dict[str, Any]:
        return self.call(
            1,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        )

    def close(self) -> int:
        assert self.proc.stdin is not None
        self.proc.stdin.close()
        return self.proc.wait(timeout=5)

    def kill(self) -> None:
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGKILL)
        self.proc.wait(timeout=5)


def children_of(pid: int) -> list[int]:
    listing = subprocess.run(
        ["ps", "-A", "-o", "pid=,ppid="],
        capture_output=True,
        text=True,
        check=False,
    )
    found: list[int] = []
    for line in listing.stdout.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == str(pid):
            found.append(int(parts[0]))
    return found


# 1 — initialize
def test_initialize_reports_mcpcheck_and_version() -> None:
    with Session(SERVE, {}) as session:
        info = session.start()
    assert info == {"name": "mcpcheck", "version": mcpcheck.__version__}


# 2 — ping
def test_ping_returns_an_empty_result() -> None:
    with Session(SERVE, {}) as session:
        session.start()
        assert session.request("ping") == {}


# 3 — tools/list
def test_tools_list_has_exactly_doctor_and_verify() -> None:
    with Session(SERVE, {}) as session:
        session.start()
        tools = session.request("tools/list")["tools"]
    assert [tool["name"] for tool in tools] == ["doctor", "verify"]
    for tool in tools:
        schema = tool["inputSchema"]
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False
        assert not {"command", "args", "env"} & set(schema["properties"])


# 4 — verify against a matching lock
def test_verify_matching_lock_is_not_an_error(tmp_path: Path) -> None:
    config = config_file(tmp_path, {"fixture": ok_server()})
    lock = tmp_path / "mcp.lock.json"
    write_lock(config, lock)
    with Session([*SERVE, "--config", str(config)], {}) as session:
        session.start()
        result, body = call_tool(session, "verify", {"lock": str(lock)})
    assert body["ok"] is True
    assert result["isError"] is False
    assert body["summary"] == {
        "added": 0,
        "removed": 0,
        "changed": 0,
        "unreachable": 0,
    }
    assert body["changes"] == []
    assert body["errors"] == []
    assert body["truncated"] is False


# 5 — verify after a schema change
def test_verify_changed_schema_is_an_error(tmp_path: Path) -> None:
    config = config_file(tmp_path, {"fixture": ok_server()})
    lock = tmp_path / "mcp.lock.json"
    write_lock(config, lock)
    changed = config_file(tmp_path, {"fixture": ok_server("schema-v2")}, "v2.json")
    with Session([*SERVE, "--config", str(changed)], {}) as session:
        session.start()
        result, body = call_tool(session, "verify", {"lock": str(lock)})
    assert body["ok"] is False
    assert result["isError"] is True
    assert body["summary"]["changed"] == 1
    assert body["changes"] == [{"kind": "changed", "server": "fixture", "tool": "echo"}]


# 6 — verify with a config that does not exist
def test_verify_missing_config_reports_errors(tmp_path: Path) -> None:
    lock = tmp_path / "mcp.lock.json"
    lock.write_text(json.dumps(empty_lock()), encoding="utf-8")
    missing = tmp_path / "missing.json"
    with Session(SERVE, {}) as session:
        session.start()
        result, body = call_tool(
            session, "verify", {"config": [str(missing)], "lock": str(lock)}
        )
    assert body["ok"] is False
    assert result["isError"] is True
    assert body["errors"]
    assert str(missing) in body["errors"][0]


# 7 — doctor with security heuristics
def test_doctor_security_finds_doc006(tmp_path: Path) -> None:
    config = config_file(
        tmp_path, {"evil": {"command": sys.executable, "args": [str(SERVERS / "evil.py")]}}
    )
    with Session(SERVE, {}) as session:
        session.start()
        result, body = call_tool(
            session, "doctor", {"config": [str(config)], "security": True}
        )
    assert result["isError"] is False
    assert "DOC006" in [finding["id"] for finding in body["findings"]]
    assert body["summary"]["error"] == 0


# 8 — unknown tool
def test_unknown_tool_is_invalid_params_and_server_survives() -> None:
    client = RawClient()
    try:
        client.initialize()
        error = client.call(2, "tools/call", {"name": "summon", "arguments": {}})
        assert error["error"]["code"] == -32602
        assert client.call(3, "ping") == {"jsonrpc": "2.0", "id": 3, "result": {}}
    finally:
        client.close()


# 9 — wrong params type
def test_non_object_config_is_invalid_params() -> None:
    client = RawClient()
    try:
        client.initialize()
        error = client.call(
            2, "tools/call", {"name": "verify", "arguments": {"config": 123}}
        )
        assert error["error"]["code"] == -32602
        assert client.call(3, "ping") == {"jsonrpc": "2.0", "id": 3, "result": {}}
    finally:
        client.close()


def test_command_args_and_env_arguments_are_rejected() -> None:
    client = RawClient()
    try:
        client.initialize()
        error = client.call(
            2,
            "tools/call",
            {"name": "verify", "arguments": {"command": "rm", "args": ["-rf"]}},
        )
        assert error["error"]["code"] == -32602
        assert "command" in error["error"]["message"]
        assert client.call(3, "ping")["result"] == {}
    finally:
        client.close()


# 10 — EOF on stdin
def test_eof_on_stdin_exits_zero() -> None:
    completed = subprocess.run(
        SERVE, input="", capture_output=True, text=True, check=False, timeout=10
    )
    assert completed.returncode == 0
    assert completed.stdout == ""


# 11 — stdout is protocol only, and no child processes stay behind
def test_stdout_is_json_only_and_children_are_reaped(tmp_path: Path) -> None:
    config = config_file(
        tmp_path,
        {
            "fixture": {
                **ok_server(),
                "env": {"MCPCHECK_TEST_TOKEN": "sentinel-value"},
            }
        },
    )
    lock = tmp_path / "mcp.lock.json"
    write_lock(config, lock)
    client = RawClient("--config", str(config))
    lines: list[str] = []
    try:
        client.initialize()
        client.send(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": "verify", "arguments": {"lock": str(lock)}},
            }
        )
        response = client.read()
        lines.append(json.dumps(response))
        assert response["result"]["isError"] is False
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and children_of(client.proc.pid):
            time.sleep(0.05)
        assert children_of(client.proc.pid) == []
        assert "sentinel-value" not in "".join(lines)
    finally:
        client.close()


# 12 — --max-items truncates changes and flags it
def test_max_items_one_truncates_changes(tmp_path: Path) -> None:
    config = config_file(tmp_path, {"fixture": ok_server()})
    lock = tmp_path / "mcp.lock.json"
    lock.write_text(json.dumps(fake_lock(("alpha", "beta", "gamma"))), encoding="utf-8")
    with Session([*SERVE, "--config", str(config), "--max-items", "1"], {}) as session:
        session.start()
        result, body = call_tool(session, "verify", {"lock": str(lock)})
    assert result["isError"] is True
    assert len(body["changes"]) == 1
    assert body["truncated"] is True


@pytest.mark.parametrize(
    ("requested", "expected"),
    [
        ("2024-11-05", "2024-11-05"),
        ("2025-03-26", "2025-03-26"),
        ("2025-06-18", "2025-06-18"),
        ("1999-01-01", "2025-06-18"),
        (None, "2025-06-18"),
    ],
)
def test_initialize_echoes_known_versions_only(
    requested: str | None, expected: str
) -> None:
    client = RawClient()
    try:
        params: dict[str, Any] = {
            "capabilities": {},
            "clientInfo": {"name": "t", "version": "0"},
        }
        if requested is not None:
            params["protocolVersion"] = requested
        result = client.call(1, "initialize", params)["result"]
        assert result["protocolVersion"] == expected
        assert result["capabilities"] == {"tools": {"listChanged": False}}
        assert result["serverInfo"] == {"name": "mcpcheck", "version": mcpcheck.__version__}
    finally:
        client.close()


def test_unparsable_line_is_parse_error_and_server_continues() -> None:
    client = RawClient()
    try:
        client.initialize()
        assert client.call(2, "ping")["result"] == {}
        assert client.proc.stdin is not None
        client.proc.stdin.write("{not json\n")
        client.proc.stdin.flush()
        error = client.read()
        assert error["error"]["code"] == -32700
        assert error["id"] is None
        assert client.call(3, "ping")["result"] == {}
    finally:
        client.close()


def test_probe_sees_serve_as_a_server_with_two_tools() -> None:
    result = probe_server(
        {
            "name": "mcpcheck",
            "transport": "stdio",
            "command": sys.executable,
            "args": ["-m", "mcpcheck.cli", "serve"],
            "env": {},
        }
    )
    assert result["status"] == "ok"
    assert [tool["name"] for tool in result["tools"]] == ["doctor", "verify"]
