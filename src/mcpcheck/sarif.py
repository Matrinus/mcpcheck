"""SARIF 2.1.0 export for `doctor` findings.

Pure logic: findings in, a plain document out, no I/O.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from mcpcheck import __version__
from mcpcheck.doctor import HINTS

SARIF_VERSION = "2.1.0"
SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
INFORMATION_URI = "https://github.com/Matrinus/mcpcheck"
FINGERPRINT_KEY = "mcpcheckFinding/v1"
LEVELS = {"error": "error", "warn": "warning", "info": "note"}


def artifact_uri(path: str | None) -> str:
    """Repo-relative path when the config lives under the cwd, else the path as given.

    GitHub code scanning only annotates files it can map into the repository, so an
    absolute path outside the checkout is kept as-is rather than mangled.
    """
    if not path:
        return ""
    try:
        return Path(path).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (OSError, ValueError):
        return Path(path).as_posix()


def fingerprint(finding: dict[str, Any]) -> str:
    """Stable hash of (id, server, tool): the same finding keeps its identity."""
    key = "|".join([finding["id"], finding["server"] or "", finding["tool"] or ""])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def build_document(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Turn doctor findings into one SARIF run, one rule per id seen."""
    rules: list[dict[str, Any]] = []
    rule_index: dict[str, int] = {}
    results: list[dict[str, Any]] = []
    for finding in findings:
        rule_id = finding["id"]
        if rule_id not in rule_index:
            rule_index[rule_id] = len(rules)
            rules.append({"id": rule_id, "shortDescription": {"text": HINTS[rule_id]}})
        results.append(
            {
                "ruleId": rule_id,
                "ruleIndex": rule_index[rule_id],
                "level": LEVELS[finding["severity"]],
                "message": {"text": finding["message"]},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": artifact_uri(finding["path"])}
                        }
                    }
                ],
                "partialFingerprints": {FINGERPRINT_KEY: fingerprint(finding)},
            }
        )
    return {
        "version": SARIF_VERSION,
        "$schema": SARIF_SCHEMA,
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "mcpcheck",
                        "version": __version__,
                        "informationUri": INFORMATION_URI,
                        "rules": rules,
                    }
                },
                "results": results,
            }
        ],
    }
