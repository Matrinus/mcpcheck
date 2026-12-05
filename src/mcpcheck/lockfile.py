"""Lockfile building and diffing. Pure logic: no file or network I/O."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from mcpcheck import __version__

LOCKFILE_VERSION = 1
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
FAIL_ON_CHOICES = ("any", "added", "removed", "changed")
_SERVER_KIND = {"server_added": "added", "server_removed": "removed"}
_MARKER = {
    "added": "+",
    "removed": "-",
    "changed": "~",
    "server_added": "+",
    "server_removed": "-",
}


class LockError(Exception):
    """A lockfile that cannot be trusted for comparison."""


def description_sha256(description: str | None) -> str:
    text = description if description is not None else ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_lock(results: list[dict[str, Any]], version: str = __version__) -> dict[str, Any]:
    """Keep only servers that answered; the lock has no timestamps."""
    servers: dict[str, Any] = {}
    for result in results:
        if result.get("status") != "ok":
            continue
        tools: dict[str, Any] = {}
        for tool in result["tools"]:
            tools[tool["name"]] = {
                "schema_sha256": tool["schema_sha256"],
                "description_sha256": description_sha256(tool.get("description")),
            }
        transport = result.get("transport", "stdio")
        servers[result["name"]] = {"transport": transport, "tools": tools}
    return {
        "lockfile_version": LOCKFILE_VERSION,
        "generated_by": f"mcpcheck {version}",
        "servers": servers,
    }


def render_lock(lock: dict[str, Any]) -> str:
    return json.dumps(lock, sort_keys=True, indent=2) + "\n"


def parse_lock(text: str) -> dict[str, Any]:
    try:
        lock = json.loads(text)
    except json.JSONDecodeError as exc:
        raise LockError("invalid lockfile: not JSON") from exc
    if not isinstance(lock, dict) or lock.get("lockfile_version") != LOCKFILE_VERSION:
        raise LockError("invalid lockfile: unsupported version")
    servers = lock.get("servers")
    if not isinstance(servers, dict):
        raise LockError("invalid lockfile: missing servers")
    for name, entry in servers.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("tools"), dict):
            raise LockError(f"invalid lockfile: bad server {name}")
    return lock


def failed_servers(results: list[dict[str, Any]]) -> list[str]:
    return sorted(
        result["name"] for result in results if result.get("status") in {"error", "timeout"}
    )


def skipped_servers(results: list[dict[str, Any]]) -> list[str]:
    return sorted(
        result["name"] for result in results if result.get("status") == "unsupported"
    )


def diff_locks(
    old: dict[str, Any],
    current: dict[str, Any],
    skip: set[str] | frozenset[str] = frozenset(),
) -> list[dict[str, Any]]:
    """Changes ordered by server then tool; server-level kinds are separate."""
    changes: list[dict[str, Any]] = []
    old_servers = {k: v for k, v in old["servers"].items() if k not in skip}
    new_servers = {k: v for k, v in current["servers"].items() if k not in skip}
    for name in sorted(set(old_servers) | set(new_servers)):
        if name not in old_servers:
            changes.append({"kind": "server_added", "server": name, "tool": None})
            continue
        if name not in new_servers:
            changes.append({"kind": "server_removed", "server": name, "tool": None})
            continue
        old_tools = old_servers[name]["tools"]
        new_tools = new_servers[name]["tools"]
        for tool in sorted(set(old_tools) | set(new_tools)):
            if tool not in old_tools:
                changes.append({"kind": "added", "server": name, "tool": tool})
            elif tool not in new_tools:
                changes.append({"kind": "removed", "server": name, "tool": tool})
            elif old_tools[tool] != new_tools[tool]:
                changes.append({"kind": "changed", "server": name, "tool": tool})
    return changes


def _effective_kind(change: dict[str, Any]) -> str:
    kind: str = change["kind"]
    return _SERVER_KIND.get(kind, kind)


def summarize(changes: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"added": 0, "removed": 0, "changed": 0}
    for change in changes:
        counts[_effective_kind(change)] += 1
    return counts


def fails_policy(changes: list[dict[str, Any]], fail_on: str) -> bool:
    if fail_on == "any":
        return bool(changes)
    return any(_effective_kind(change) == fail_on for change in changes)


def format_changes(changes: list[dict[str, Any]]) -> list[str]:
    lines = []
    for change in changes:
        target = change["server"]
        if change["tool"] is not None:
            target = f"{target}.{change['tool']}"
        lines.append(f"{_MARKER[change['kind']]} {target}")
    return lines
