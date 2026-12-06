"""`policy.toml`: accepted noise for `verify` and `doctor`.

Parsing and filtering are pure; only `load_policy` touches the filesystem.
An `error` finding is never silenceable: the policy may accept warnings, info
and schema changes, but a broken server keeps failing the gate.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcpcheck.doctor import HINTS

POLICY_VERSION = 1
_TOP_KEYS = {"version", "verify", "doctor"}
_VERIFY_KEYS = {"ignore_servers", "ignore_tools"}
_DOCTOR_KEYS = {"ignore"}


class PolicyError(Exception):
    """A policy file that cannot be trusted for the gate."""


@dataclass(frozen=True)
class Policy:
    ignore_servers: frozenset[str] = frozenset()
    ignore_tools: frozenset[str] = frozenset()
    doctor_ignore: tuple[str, ...] = ()


def _table(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, dict):
        raise PolicyError(f"{name} must be a table")
    return value


def _unknown_keys(section: str, table: dict[str, Any], allowed: set[str]) -> None:
    for key in table:
        if key not in allowed:
            raise PolicyError(f"unknown key: {section}.{key}")


def _string_list(section: str, key: str, value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise PolicyError(f"{section}.{key} must be a list of strings")
    return value


def parse_policy(text: str) -> Policy:
    """Validate the whole document; any typo is an error, never a silent pass."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise PolicyError(f"invalid TOML: {exc}") from exc
    for key in data:
        if key not in _TOP_KEYS:
            raise PolicyError(f"unknown key: {key}")
    version = data.get("version")
    if isinstance(version, bool) or version != POLICY_VERSION:
        raise PolicyError(f"version must be {POLICY_VERSION}, got {version!r}")
    verify = _table(data, "verify")
    doctor = _table(data, "doctor")
    _unknown_keys("verify", verify, _VERIFY_KEYS)
    _unknown_keys("doctor", doctor, _DOCTOR_KEYS)
    servers = _string_list("verify", "ignore_servers", verify.get("ignore_servers", []))
    tools = _string_list("verify", "ignore_tools", verify.get("ignore_tools", []))
    for entry in tools:
        server, dot, tool = entry.partition(".")
        if not dot or not server or not tool:
            raise PolicyError(
                f'verify.ignore_tools entry must be "server.tool", got {entry!r}'
            )
    ignored = _string_list("doctor", "ignore", doctor.get("ignore", []))
    for entry in ignored:
        rule = entry.split("@", 1)[0]
        if rule not in HINTS:
            # A typo would silence nothing while looking like it did.
            raise PolicyError(f"doctor.ignore names an unknown rule: {rule}")
    return Policy(
        ignore_servers=frozenset(servers),
        ignore_tools=frozenset(tools),
        doctor_ignore=tuple(ignored),
    )


def load_policy(path: Path) -> Policy:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PolicyError(f"cannot read {path}: {exc.strerror or exc}") from exc
    return parse_policy(text)


def _tool_key(server: str | None, tool: str | None) -> str | None:
    if server is None or tool is None:
        return None
    return f"{server}.{tool}"


def change_ignored(change: dict[str, Any], policy: Policy) -> bool:
    if change["server"] in policy.ignore_servers:
        return True
    tool = _tool_key(change["server"], change.get("tool"))
    return tool is not None and tool in policy.ignore_tools


def filter_changes(
    changes: list[dict[str, Any]], policy: Policy
) -> tuple[list[dict[str, Any]], int]:
    """Split verify changes into those still enforced and those accepted."""
    kept: list[dict[str, Any]] = []
    ignored = 0
    for change in changes:
        if change_ignored(change, policy):
            ignored += 1
        else:
            kept.append(change)
    return kept, ignored


def _doctor_matches(entry: str, finding: dict[str, Any]) -> bool:
    target, _, server = entry.partition("@")
    if target != finding["id"]:
        return False
    return not server or server == finding["server"]


def filter_findings(
    findings: list[dict[str, Any]], policy: Policy
) -> tuple[list[dict[str, Any]], int, list[str]]:
    """Drop silenced non-error findings; report each attempt to silence an error."""
    kept: list[dict[str, Any]] = []
    ignored = 0
    messages: list[str] = []
    warned: set[str] = set()
    for finding in findings:
        hits = [entry for entry in policy.doctor_ignore if _doctor_matches(entry, finding)]
        if not hits:
            kept.append(finding)
            continue
        if finding["severity"] == "error":
            kept.append(finding)
            target = hits[0].partition("@")[0]
            if target not in warned:
                warned.add(target)
                messages.append(f"policy: {target} is an error and cannot be silenced")
            continue
        ignored += 1
    return kept, ignored, messages
