"""mcpcheck as an MCP server: `verify` and `doctor` tools over stdio JSON-RPC.

The protocol layer is plain data in, plain data out. Only the two tool backends
start processes, and they reuse the same config/probe/lockfile/doctor code as the
CLI. stdout carries protocol messages only; every log line goes to stderr.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from mcpcheck import __version__, doctor
from mcpcheck.config import servers_from
from mcpcheck.lockfile import (
    FAIL_ON_CHOICES,
    LockError,
    build_lock,
    diff_locks,
    failed_servers,
    fails_policy,
    parse_lock,
    skipped_servers,
    summarize,
)
from mcpcheck.probe import probe_all

PROTOCOL_VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18")
DEFAULT_PROTOCOL_VERSION = "2025-06-18"
MAX_TEXT_BYTES = 8192
DEFAULT_MAX_ITEMS = 20
MAX_ITEMS = 100
MIN_TIMEOUT = 0.5
MAX_TIMEOUT = 30.0
DEFAULT_TIMEOUT = 5.0
DEFAULT_LOCK = "mcp.lock.json"
CONFIG_SUFFIXES = (".json", ".toml")

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

_CONFIG_PROPERTY = {
    "type": "array",
    "items": {"type": "string"},
    "description": "config files to read; discovery when omitted",
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "doctor",
        "description": (
            "Aggregate MCP findings (DOC001-DOC009) for the configured servers, "
            "optionally with name/description security heuristics."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "config": _CONFIG_PROPERTY,
                "security": {
                    "type": "boolean",
                    "description": "add DOC006/DOC007 heuristics (default false)",
                },
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "verify",
        "description": (
            "Compare live MCP tool schemas with a lockfile and report added, "
            "removed and changed tools."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "config": _CONFIG_PROPERTY,
                "lock": {
                    "type": "string",
                    "description": "lockfile to verify against (default mcp.lock.json)",
                },
                "fail_on": {
                    "type": "string",
                    "enum": list(FAIL_ON_CHOICES),
                    "description": "which changes count as a failure (default any)",
                },
                "timeout": {
                    "type": "number",
                    "description": (
                        "per-request timeout in seconds, clamped to 0.5-30 "
                        "(--timeout when omitted)"
                    ),
                },
            },
            "additionalProperties": False,
        },
    },
]


class JsonRpcError(Exception):
    """A protocol-level failure that becomes an `error` response."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def clamp_timeout(value: float) -> float:
    return min(MAX_TIMEOUT, max(MIN_TIMEOUT, float(value)))


def clamp_max_items(value: int) -> int:
    return min(MAX_ITEMS, max(1, int(value)))


def _dump(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def render_payload(payload: dict[str, Any], items_key: str, max_items: int) -> str:
    """Serialize a tool payload, cutting its list until the text is <= 8192 bytes."""
    items = payload[items_key]
    truncated = len(items) > max_items
    data = {**payload, items_key: items[:max_items], "truncated": truncated}
    while len(_dump(data).encode("utf-8")) > MAX_TEXT_BYTES:
        truncated = True
        if data[items_key]:
            data[items_key] = data[items_key][: -max(1, len(data[items_key]) // 2)]
        elif data.get("errors"):
            data["errors"] = []
        else:
            return _dump({"truncated": True})
        data["truncated"] = truncated
    return _dump(data)


def verify_payload(
    configs: list[Path] | None,
    lock_path: Path,
    fail_on: str,
    timeout: float,
) -> dict[str, Any]:
    """The `verify` tool result body; `ok` is false for any reason it would fail."""

    def payload(
        ok: bool,
        changes: list[dict[str, Any]] | None = None,
        errors: list[str] | None = None,
        unreachable: int = 0,
        counts: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        summary = {"added": 0, "removed": 0, "changed": 0, "unreachable": unreachable}
        if counts is not None:
            summary.update(counts)
        return {
            "ok": ok,
            "summary": summary,
            "changes": changes or [],
            "errors": errors or [],
        }

    if not lock_path.is_file():
        return payload(False, errors=['run "mcpcheck lock" first'])
    try:
        lock = parse_lock(lock_path.read_text(encoding="utf-8"))
    except (OSError, LockError) as exc:
        return payload(False, errors=[f"{lock_path}: {exc}"])
    servers, config_errors = servers_from(configs)
    if config_errors:
        return payload(
            False,
            errors=[f"{err['path']}: {err['message']}" for err in config_errors],
        )
    results = probe_all(servers, timeout=timeout)
    failed = failed_servers(results)
    if failed:
        return payload(
            False,
            errors=[f"server did not respond: {name}" for name in failed],
            unreachable=len(failed),
        )
    changes = diff_locks(
        lock,
        build_lock(results),
        skip=frozenset(skipped_servers(results)),
    )
    return payload(
        not fails_policy(changes, fail_on),
        changes=changes,
        counts=summarize(changes),
    )


def doctor_payload(
    configs: list[Path] | None,
    security: bool,
    timeout: float,
) -> dict[str, Any]:
    servers, config_errors = servers_from(configs)
    results = probe_all(servers, timeout=timeout)
    findings = doctor.build_findings(
        servers, results, config_errors, security=security, slow_ms=1000
    )
    return {"findings": findings, "summary": doctor.summarize(findings)}


class Server:
    """Sequential JSON-RPC dispatcher; one request is handled at a time."""

    def __init__(
        self,
        configs: list[Path] | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_items: int = DEFAULT_MAX_ITEMS,
    ) -> None:
        self.configs = list(configs) if configs else None
        self.timeout = clamp_timeout(timeout)
        self.max_items = clamp_max_items(max_items)

    def handle(self, line: str) -> dict[str, Any] | None:
        """One input line in, one response (or None for a notification) out."""
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            return _error_response(None, PARSE_ERROR, "parse error")
        if not isinstance(message, dict):
            return _error_response(None, INVALID_REQUEST, "invalid request")
        request_id = message.get("id")
        notification = "id" not in message
        method = message.get("method")
        if not isinstance(method, str):
            if notification:
                return None
            return _error_response(request_id, INVALID_REQUEST, "invalid request")
        try:
            result = self.dispatch(method, message.get("params"))
        except JsonRpcError as exc:
            if notification:
                return None
            return _error_response(request_id, exc.code, exc.message)
        except Exception as exc:  # noqa: BLE001 - a broken tool must not stop the server
            if notification:
                return None
            return _error_response(request_id, INTERNAL_ERROR, f"internal error: {exc}")
        if notification or result is None:
            return None
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def dispatch(self, method: str, params: Any) -> dict[str, Any] | None:
        if method == "initialize":
            return self._initialize(params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            return self._call_tool(params)
        if method.startswith("notifications/"):
            return None
        raise JsonRpcError(METHOD_NOT_FOUND, f"method not found: {method}")

    @staticmethod
    def _initialize(params: Any) -> dict[str, Any]:
        requested = params.get("protocolVersion") if isinstance(params, dict) else None
        version = requested if requested in PROTOCOL_VERSIONS else DEFAULT_PROTOCOL_VERSION
        return {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "mcpcheck", "version": __version__},
        }

    def _call_tool(self, params: Any) -> dict[str, Any]:
        if not isinstance(params, dict):
            raise JsonRpcError(INVALID_PARAMS, "params must be an object")
        unexpected = set(params) - {"name", "arguments"}
        if unexpected:
            raise JsonRpcError(
                INVALID_PARAMS, f"unexpected params: {', '.join(sorted(unexpected))}"
            )
        name = params.get("name")
        arguments = params.get("arguments")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise JsonRpcError(INVALID_PARAMS, "arguments must be an object")
        if name == "verify":
            return self._verify(arguments)
        if name == "doctor":
            return self._doctor(arguments)
        raise JsonRpcError(INVALID_PARAMS, f"unknown tool: {name}")

    def _verify(self, arguments: dict[str, Any]) -> dict[str, Any]:
        _reject_unknown(arguments, {"config", "lock", "fail_on", "timeout"})
        fail_on = arguments.get("fail_on", "any")
        if fail_on not in FAIL_ON_CHOICES:
            raise JsonRpcError(
                INVALID_PARAMS, "fail_on must be any, added, removed or changed"
            )
        lock_value = arguments.get("lock", DEFAULT_LOCK)
        if not isinstance(lock_value, str):
            raise JsonRpcError(INVALID_PARAMS, "lock must be a string")
        lock_path = Path(lock_value).expanduser()
        if lock_path.suffix != ".json":
            raise JsonRpcError(INVALID_PARAMS, "lock must be a .json file")
        payload = verify_payload(
            self._configs(arguments), lock_path, fail_on, self._timeout(arguments)
        )
        return self._result(payload, "changes", is_error=not payload["ok"])

    def _doctor(self, arguments: dict[str, Any]) -> dict[str, Any]:
        _reject_unknown(arguments, {"config", "security"})
        security = arguments.get("security", False)
        if not isinstance(security, bool):
            raise JsonRpcError(INVALID_PARAMS, "security must be a boolean")
        payload = doctor_payload(self._configs(arguments), security, self.timeout)
        return self._result(payload, "findings", is_error=payload["summary"]["error"] > 0)

    def _configs(self, arguments: dict[str, Any]) -> list[Path] | None:
        value = arguments.get("config")
        if value is None:
            return self.configs
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise JsonRpcError(INVALID_PARAMS, "config must be an array of strings")
        paths = [Path(item).expanduser() for item in value]
        for path in paths:
            if path.suffix not in CONFIG_SUFFIXES:
                raise JsonRpcError(
                    INVALID_PARAMS, f"config path must end in .json or .toml: {path}"
                )
        return paths

    def _timeout(self, arguments: dict[str, Any]) -> float:
        value = arguments.get("timeout", self.timeout)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise JsonRpcError(INVALID_PARAMS, "timeout must be a number")
        return clamp_timeout(float(value))

    def _result(
        self, payload: dict[str, Any], items_key: str, is_error: bool
    ) -> dict[str, Any]:
        text = render_payload(payload, items_key, self.max_items)
        return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _reject_unknown(arguments: dict[str, Any], allowed: set[str]) -> None:
    unexpected = set(arguments) - allowed
    if unexpected:
        raise JsonRpcError(
            INVALID_PARAMS, f"unexpected argument: {', '.join(sorted(unexpected))}"
        )


def _error_response(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def run_stdio(
    server: Server,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    source = stdin if stdin is not None else sys.stdin
    sink = stdout if stdout is not None else sys.stdout
    log = stderr if stderr is not None else sys.stderr
    print(
        f"mcpcheck serve {__version__}: stdio, {len(TOOLS)} tools",
        file=log,
        flush=True,
    )
    for line in source:
        if not line.strip():
            continue
        response = server.handle(line)
        if response is None:
            continue
        sink.write(_dump(response) + "\n")
        sink.flush()
    return 0
