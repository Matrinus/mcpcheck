"""Probe MCP servers: handshake, tool list with schemas, resource count."""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from mcpcheck.http_session import HttpSession, SseSession
from mcpcheck.protocol import Session, TransportError

PAGINATION_LIMIT = 50
DESCRIPTION_LIMIT = 200


def _schema_hash(schema: Any) -> str:
    canonical = json.dumps(
        schema if isinstance(schema, dict) else {},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _description(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return value[:DESCRIPTION_LIMIT]


def _tool_entry(tool: dict[str, Any]) -> dict[str, Any]:
    name = tool.get("name")
    return {
        "name": name if isinstance(name, str) else "",
        "description": _description(tool.get("description")),
        "schema_sha256": _schema_hash(tool.get("inputSchema", {})),
    }


def _empty_result(
    name: str,
    config_path: str | None = None,
    header_keys: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "config_path": config_path,
        "header_keys": header_keys or [],
        "transport": "stdio",
        "status": "error",
        "startup_ms": 0,
        "protocol_version": None,
        "server_info": {},
        "tools": [],
        "resource_count": 0,
        "skipped_lines": 0,
        "duplicate_tools": [],
        "error": None,
    }


def _collect_tools(
    session: Session | HttpSession, timeout: float
) -> tuple[list[dict[str, Any]], list[str], str | None]:
    """Merge paginated tools/list pages; return tools, duplicate names, limit error."""
    tools: list[dict[str, Any]] = []
    seen: set[str] = set()
    duplicates: set[str] = set()
    cursor: str | None = None
    pages = 0
    while True:
        params = {"cursor": cursor} if cursor is not None else None
        result = session.request("tools/list", params, timeout=timeout)
        raw = result.get("tools")
        for tool in raw if isinstance(raw, list) else []:
            if not isinstance(tool, dict):
                continue
            entry = _tool_entry(tool)
            if entry["name"] in seen:
                duplicates.add(entry["name"])
                continue
            seen.add(entry["name"])
            tools.append(entry)
        pages += 1
        cursor = result.get("nextCursor")
        if not cursor:
            return tools, sorted(duplicates), None
        if pages >= PAGINATION_LIMIT:
            return tools, sorted(duplicates), "pagination limit"


def _resource_count(session: Session | HttpSession, timeout: float) -> int:
    """Best-effort resources/list: any failure just means zero resources."""
    try:
        result = session.request("resources/list", timeout=timeout)
    except TransportError:
        return 0
    resources = result.get("resources")
    return len(resources) if isinstance(resources, list) else 0


def _session_for(server: dict[str, Any]) -> Session | HttpSession:
    transport = server.get("transport")
    if transport == "http":
        url = server.get("url")
        headers = server.get("headers")
        if not isinstance(url, str) or not url:
            raise TransportError("protocol", "no url")
        return HttpSession(url, headers if isinstance(headers, dict) else {})
    if transport == "sse":
        url = server.get("url")
        headers = server.get("headers")
        if not isinstance(url, str) or not url:
            raise TransportError("protocol", "no url")
        return SseSession(url, headers if isinstance(headers, dict) else {})
    command = server.get("command")
    if not command:
        raise TransportError("protocol", "no command")
    args = server.get("args")
    env = server.get("env")
    return Session(
        [command, *(args if isinstance(args, list) else [])],
        env if isinstance(env, dict) else {},
    )


def probe_server(server: dict[str, Any], timeout: float = 5.0) -> dict[str, Any]:
    name = server.get("name")
    config_path = server.get("config_path")
    header_keys = server.get("header_keys")
    result = _empty_result(
        name if isinstance(name, str) else "",
        config_path if isinstance(config_path, str) else None,
        header_keys if isinstance(header_keys, list) else None,
    )
    transport = server.get("transport")
    result["transport"] = transport if isinstance(transport, str) else "stdio"
    try:
        session = _session_for(server)
    except TransportError as exc:
        result["error"] = str(exc)
        return result
    try:
        session.start(timeout=timeout)
        result["status"] = "ok"
        result["startup_ms"] = int(session.startup_ms)
        result["protocol_version"] = session.protocol_version
        result["server_info"] = session.server_info
        tools, duplicates, limit_error = _collect_tools(session, timeout)
        result["tools"] = tools
        result["duplicate_tools"] = duplicates
        if limit_error is not None:
            result["status"] = "error"
            result["error"] = limit_error
            return result
        result["resource_count"] = _resource_count(session, timeout)
    except TransportError as exc:
        result["status"] = "timeout" if exc.kind == "timeout" else "error"
        result["error"] = str(exc)
        result["startup_ms"] = int(session.startup_ms)
        result["protocol_version"] = session.protocol_version
        result["server_info"] = session.server_info
    finally:
        session.close()
        result["skipped_lines"] = session.skipped_lines
    return result


def public_result(result: dict[str, Any]) -> dict[str, Any]:
    """Result without internal fields (keeps the probe JSON schema stable)."""
    return {
        key: value
        for key, value in result.items()
        if key not in {"config_path", "transport", "headers"}
    }


def probe_all(
    servers: list[dict[str, Any]], timeout: float = 5.0, concurrency: int = 4
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as executor:
        futures = {
            executor.submit(probe_server, server, timeout): server for server in servers
        }
        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception as exc:  # noqa: BLE001 - one bad server must not sink the run
                server = futures[future]
                name = server.get("name")
                failed = _empty_result(
                    name if isinstance(name, str) else "",
                    server.get("config_path")
                    if isinstance(server.get("config_path"), str)
                    else None,
                    server.get("header_keys")
                    if isinstance(server.get("header_keys"), list)
                    else None,
                )
                failed["transport"] = (
                    server.get("transport")
                    if isinstance(server.get("transport"), str)
                    else "stdio"
                )
                failed["error"] = str(exc)
                results.append(failed)
    return sorted(results, key=lambda item: item["name"])
