"""Doctor findings: aggregate probe results and flag risky configurations.

Pure logic: every function takes plain data and returns plain data, no I/O.
"""

from __future__ import annotations

import re
from typing import Any

SEVERITIES = ("error", "warn", "info")
TOOL_LIMIT = 30
SECURITY_NAME_PATTERN = re.compile(
    r"exec|shell|run_command|write_file|delete|remove|eval|spawn|kill",
    re.IGNORECASE,
)
INJECTION_PHRASES = (
    "ignore previous",
    "do not tell",
    "system prompt",
    "you must",
    "never mention",
)
SECURITY_HINT = "Treat this as a signal, not a verdict: heuristic, review manually."

HINTS = {
    "DOC001": "Fix the config file or drop it from discovery, then rerun `mcpcheck doctor`.",
    "DOC002": "Check the command, arguments and required env vars; "
    "`mcpcheck probe --only NAME` shows the error.",
    "DOC003": "Rename one of the tools or keep only one server exposing it, "
    "so the model has an unambiguous choice.",
    "DOC004": "Find out why startup is slow or raise the limit with --slow-ms "
    "if the delay is expected.",
    "DOC005": "Remove the duplicate definition so the server exposes each name once.",
    "DOC006": f"Disable this tool for untrusted models or scope what it can reach. {SECURITY_HINT}",
    "DOC007": f"Inspect the description and consider pinning the server version. {SECURITY_HINT}",
    "DOC008": "Legacy SSE is deprecated; migrate the server to the streamable http "
    "transport.",
    "DOC009": "Split the server or filter tools in the client to keep the context small.",
}


def _finding(
    doc_id: str,
    severity: str,
    server: str | None,
    tool: str | None,
    message: str,
    path: str | None = None,
) -> dict[str, Any]:
    return {
        "id": doc_id,
        "severity": severity,
        "server": server,
        "tool": tool,
        "path": path,
        "message": message,
        "hint": HINTS[doc_id],
    }


def _config_findings(errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    findings = []
    for err in errors:
        key = err.get("key")
        path = err.get("path")
        message = err.get("message", "")
        if key:
            target = key
            detail = f"{path}: {message}" if path else message
        else:
            target = path
            detail = message
        findings.append(_finding("DOC001", "error", target, None, detail, path=path))
    return findings


def _tool_collisions(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    owners: dict[str, dict[str, str | None]] = {}
    for result in results:
        for tool in result["tools"]:
            owners.setdefault(tool["name"], {})[result["name"]] = result.get("config_path")
    findings = []
    for name in sorted(owners):
        servers = sorted(owners[name])
        if len(servers) < 2:
            continue
        findings.append(
            _finding(
                "DOC003",
                "warn",
                servers[0],
                name,
                f"tool name used by {len(servers)} servers: {', '.join(servers)}",
                path=owners[name][servers[0]],
            )
        )
    return findings


def _security_findings(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    findings = []
    for result in sorted(results, key=lambda item: item["name"]):
        for tool in sorted(result["tools"], key=lambda item: item["name"]):
            server = result["name"]
            name = tool["name"]
            if SECURITY_NAME_PATTERN.search(name):
                findings.append(
                    _finding(
                        "DOC006",
                        "info",
                        server,
                        name,
                        f"tool name looks like it executes or writes: {name}",
                        path=result.get("config_path"),
                    )
                )
            description = tool.get("description") or ""
            lowered = description.lower()
            for phrase in INJECTION_PHRASES:
                if phrase in lowered:
                    findings.append(
                        _finding(
                            "DOC007",
                            "info",
                            server,
                            name,
                            f'description contains "{phrase}": {name}',
                            path=result.get("config_path"),
                        )
                    )
                    break
    return findings


def build_findings(
    servers: list[dict[str, Any]],
    results: list[dict[str, Any]],
    errors: list[dict[str, Any]] | None = None,
    security: bool = False,
    slow_ms: int = 1000,
) -> list[dict[str, Any]]:
    """Apply DOC001-DOC009 to config servers, probe results and config errors."""
    findings = _config_findings(errors or [])
    transports = {server["name"]: server["transport"] for server in servers}
    for result in results:
        name = result["name"]
        status = result["status"]
        if status in {"error", "timeout"}:
            detail = result.get("error") or f"status {status}"
            findings.append(
                _finding(
                    "DOC002",
                    "error",
                    name,
                    None,
                    detail,
                    path=result.get("config_path"),
                )
            )

        if result["startup_ms"] > slow_ms:
            findings.append(
                _finding(
                    "DOC004",
                    "warn",
                    name,
                    None,
                    f"startup took {result['startup_ms']} ms (limit {slow_ms} ms)",
                    path=result.get("config_path"),
                )
            )
        for tool_name in result["duplicate_tools"]:
            findings.append(
                _finding(
                    "DOC005",
                    "info",
                    name,
                    tool_name,
                    f"tool name defined more than once in this server: {tool_name}",
                    path=result.get("config_path"),
                )
            )
        if len(result["tools"]) > TOOL_LIMIT:
            findings.append(
                _finding(
                    "DOC009",
                    "info",
                    name,
                    None,
                    f"server exposes {len(result['tools'])} tools (limit {TOOL_LIMIT})",
                    path=result.get("config_path"),
                )
            )
        if transports.get(name) == "sse":
            findings.append(
                _finding(
                    "DOC008",
                    "info",
                    name,
                    None,
                    "legacy SSE transport is deprecated; prefer streamable http",
                    path=result.get("config_path"),
                )
            )
    findings.extend(_tool_collisions(results))
    if security:
        findings.extend(_security_findings(results))
    return sorted(
        findings,
        key=lambda item: (
            item["severity"],
            item["id"],
            item["server"] or "",
            item["tool"] or "",
            item.get("path") or "",
        ),
    )


def summarize(findings: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = dict.fromkeys(SEVERITIES, 0)
    for finding in findings:
        counts[finding["severity"]] += 1
    return counts


def fails(findings: list[dict[str, Any]], strict: bool = False) -> bool:
    if any(finding["severity"] == "error" for finding in findings):
        return True
    return strict and any(finding["severity"] == "warn" for finding in findings)


def format_findings(findings: list[dict[str, Any]]) -> list[str]:
    lines = []
    for finding in findings:
        target = finding["server"] or "config"
        if finding["tool"] is not None:
            target = f"{target}.{finding['tool']}"
        if finding.get("path"):
            target = f"{target} ({finding['path']})"
        lines.append(
            f"{finding['severity']} {finding['id']} {target}: {finding['message']}"
        )
        lines.append(f"  hint: {finding['hint']}")
    return lines
