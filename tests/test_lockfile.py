"""Tests for pure lockfile logic (Z5 tables)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest

from mcpcheck.lockfile import (
    LockError,
    build_lock,
    description_sha256,
    diff_locks,
    fails_policy,
    format_changes,
    parse_lock,
    render_lock,
    summarize,
)


def make_tool(
    name: str, schema: str = "schema", description: str | None = "desc"
) -> dict[str, Any]:
    return {"name": name, "description": description, "schema_sha256": schema}


def make_result(
    name: str,
    tools: list[dict[str, Any]] | None = None,
    status: str = "ok",
) -> dict[str, Any]:
    return {"name": name, "status": status, "tools": tools or []}


def test_description_hash_of_null_is_hash_of_empty_string() -> None:
    assert description_sha256(None) == hashlib.sha256(b"").hexdigest()
    assert (
        description_sha256("see the readme")
        == hashlib.sha256(b"see the readme").hexdigest()
    )
    assert description_sha256(None) == description_sha256("")


def test_build_lock_keeps_only_ok_servers() -> None:
    lock = build_lock(
        [
            make_result("ok", [make_tool("read")]),
            make_result("boom", [make_tool("lost")], status="error"),
            make_result("slow", [make_tool("lost")], status="timeout"),
            make_result("remote", [], status="unsupported"),
        ],
        version="0.1.0",
    )
    assert set(lock["servers"]) == {"ok"}
    assert lock["servers"]["ok"]["transport"] == "stdio"
    assert lock["servers"]["ok"]["tools"]["read"] == {
        "schema_sha256": "schema",
        "description_sha256": description_sha256("desc"),
    }
    assert lock["lockfile_version"] == 1
    assert lock["generated_by"] == "mcpcheck 0.1.0"


def test_render_lock_is_sorted_and_has_no_timestamp() -> None:
    lock = build_lock([make_result("ok", [make_tool("read")])])
    text = render_lock(lock)
    assert text == json.dumps(lock, sort_keys=True, indent=2) + "\n"
    assert "generated_at" not in text
    assert "timestamp" not in text
    assert render_lock(lock) == text


def test_parse_lock_accepts_built_lock() -> None:
    lock = build_lock([make_result("ok", [make_tool("read")])])
    assert parse_lock(render_lock(lock)) == lock


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not json", "not JSON"),
        ('{"lockfile_version": 2, "servers": {}}', "unsupported version"),
        ('{"lockfile_version": 1}', "missing servers"),
        ('{"lockfile_version": 1, "servers": {"fs": {}}}', "bad server fs"),
    ],
)
def test_parse_lock_rejects_invalid_locks(text: str, message: str) -> None:
    with pytest.raises(LockError) as caught:
        parse_lock(text)
    assert message in str(caught.value)


def test_diff_reports_added_removed_and_changed_tools() -> None:
    old = build_lock(
        [make_result("fs", [make_tool("read"), make_tool("old"), make_tool("edit")])]
    )
    current = build_lock(
        [
            make_result(
                "fs",
                [make_tool("read"), make_tool("edit", schema="other"), make_tool("new")],
            )
        ]
    )
    assert diff_locks(old, current) == [
        {"kind": "changed", "server": "fs", "tool": "edit"},
        {"kind": "added", "server": "fs", "tool": "new"},
        {"kind": "removed", "server": "fs", "tool": "old"},
    ]


def test_diff_reports_server_added_and_removed() -> None:
    old = build_lock([make_result("gone", [make_tool("a")])])
    current = build_lock([make_result("fresh", [make_tool("b")])])
    assert diff_locks(old, current) == [
        {"kind": "server_added", "server": "fresh", "tool": None},
        {"kind": "server_removed", "server": "gone", "tool": None},
    ]


def test_diff_detects_description_only_change() -> None:
    old = build_lock([make_result("fs", [make_tool("read", description="old")])])
    current = build_lock([make_result("fs", [make_tool("read", description="new")])])
    assert diff_locks(old, current) == [{"kind": "changed", "server": "fs", "tool": "read"}]


def test_diff_ignores_skipped_servers() -> None:
    old = build_lock([make_result("remote", [make_tool("a")])])
    current = build_lock([])
    assert diff_locks(old, current, skip=frozenset({"remote"})) == []


def test_summary_counts_tools_and_servers() -> None:
    changes = [
        {"kind": "added", "server": "fs", "tool": "new"},
        {"kind": "removed", "server": "fs", "tool": "old"},
        {"kind": "changed", "server": "fs", "tool": "edit"},
        {"kind": "server_added", "server": "extra", "tool": None},
        {"kind": "server_removed", "server": "gone", "tool": None},
    ]
    assert summarize(changes) == {"added": 2, "removed": 2, "changed": 1}


def test_fail_on_policies() -> None:
    added = [{"kind": "added", "server": "fs", "tool": "new"}]
    removed = [{"kind": "removed", "server": "fs", "tool": "old"}]
    changed = [{"kind": "changed", "server": "fs", "tool": "edit"}]
    assert fails_policy([], "any") is False
    assert fails_policy(added, "any") is True
    assert fails_policy(added, "added") is True
    assert fails_policy(removed, "added") is False
    assert fails_policy(removed, "removed") is True
    assert fails_policy(changed, "changed") is True
    assert fails_policy(changed, "removed") is False


def test_format_changes() -> None:
    changes = [
        {"kind": "added", "server": "fs", "tool": "create_file"},
        {"kind": "removed", "server": "fs", "tool": "old_tool"},
        {"kind": "changed", "server": "fs", "tool": "read_file"},
        {"kind": "server_added", "server": "extra", "tool": None},
    ]
    assert format_changes(changes) == [
        "+ fs.create_file",
        "- fs.old_tool",
        "~ fs.read_file",
        "+ extra",
    ]
