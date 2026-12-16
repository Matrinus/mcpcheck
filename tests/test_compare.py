"""Tests for `mcpcheck compare` (Z15 tables): locks built in tmp, no servers, no network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from mcpcheck.cli import main

SHA = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
OTHER_SHA = "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210"


def _tool(schema: str = SHA, description: str = SHA) -> dict[str, str]:
    return {"schema_sha256": schema, "description_sha256": description}


def _lock(servers: dict[str, Any]) -> dict[str, Any]:
    return {
        "lockfile_version": 1,
        "generated_by": "mcpcheck test",
        "servers": servers,
    }


def _write(tmp_path: Path, name: str, servers: dict[str, Any]) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(_lock(servers), indent=2), encoding="utf-8")
    return path


FS = {"fs": {"transport": "stdio", "tools": {"echo": _tool()}}}


def test_identical_locks_report_no_changes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    left = _write(tmp_path, "left.json", FS)
    right = _write(tmp_path, "right.json", FS)
    code = main(["compare", str(left), str(right)])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.out.strip() == "no changes"


def test_tool_only_in_right_is_added(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    left = _write(tmp_path, "left.json", FS)
    right = _write(
        tmp_path,
        "right.json",
        {"fs": {"transport": "stdio", "tools": {"echo": _tool(), "add": _tool()}}},
    )
    code = main(["compare", str(left), str(right)])
    captured = capsys.readouterr()
    assert code == 1
    lines = captured.out.splitlines()
    assert "+ fs.add" in lines
    assert lines[-1] == "1 added, 0 removed, 0 changed"


def test_tool_only_in_left_is_removed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    left = _write(
        tmp_path,
        "left.json",
        {"fs": {"transport": "stdio", "tools": {"echo": _tool(), "add": _tool()}}},
    )
    right = _write(tmp_path, "right.json", FS)
    code = main(["compare", str(left), str(right)])
    captured = capsys.readouterr()
    assert code == 1
    lines = captured.out.splitlines()
    assert "- fs.add" in lines
    assert lines[-1] == "0 added, 1 removed, 0 changed"


def test_different_schema_sha256_is_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    left = _write(tmp_path, "left.json", FS)
    right = _write(
        tmp_path,
        "right.json",
        {"fs": {"transport": "stdio", "tools": {"echo": _tool(OTHER_SHA)}}},
    )
    code = main(["compare", str(left), str(right)])
    captured = capsys.readouterr()
    assert code == 1
    lines = captured.out.splitlines()
    assert "~ fs.echo" in lines
    assert lines[-1] == "0 added, 0 removed, 1 changed"


def test_only_description_sha256_differs_is_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    left = _write(tmp_path, "left.json", FS)
    right = _write(
        tmp_path,
        "right.json",
        {"fs": {"transport": "stdio", "tools": {"echo": _tool(description=OTHER_SHA)}}},
    )
    code = main(["compare", str(left), str(right)])
    captured = capsys.readouterr()
    assert code == 1
    assert "~ fs.echo" in captured.out


def test_server_added_and_removed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    left = _write(tmp_path, "left.json", FS)
    right = _write(tmp_path, "right.json", {**FS, "new": FS["fs"]})
    code = main(["compare", str(left), str(right)])
    captured = capsys.readouterr()
    assert code == 1
    assert "+ new" in captured.out
    assert "1 added, 0 removed, 0 changed" in captured.out

    left2 = _write(tmp_path, "left2.json", {**FS, "gone": FS["fs"]})
    right2 = _write(tmp_path, "right2.json", FS)
    code = main(["compare", str(left2), str(right2)])
    captured = capsys.readouterr()
    assert code == 1
    assert "- gone" in captured.out
    assert "0 added, 1 removed, 0 changed" in captured.out


def test_json_with_changes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    left = _write(tmp_path, "left.json", FS)
    right = _write(
        tmp_path,
        "right.json",
        {"fs": {"transport": "stdio", "tools": {"echo": _tool(OTHER_SHA)}}},
    )
    code = main(["compare", str(left), str(right), "--json"])
    captured = capsys.readouterr()
    assert code == 1
    output = json.loads(captured.out)
    assert output["schema"] == 1
    assert output["changes"] == [{"kind": "changed", "server": "fs", "tool": "echo"}]
    assert output["summary"] == {"added": 0, "removed": 0, "changed": 1}
    assert output["left"] == str(left)
    assert output["right"] == str(right)


def test_json_without_changes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    left = _write(tmp_path, "left.json", FS)
    right = _write(tmp_path, "right.json", FS)
    code = main(["compare", str(left), str(right), "--json"])
    captured = capsys.readouterr()
    assert code == 0
    output = json.loads(captured.out)
    assert output["changes"] == []
    assert output["summary"] == {"added": 0, "removed": 0, "changed": 0}


def test_missing_broken_or_old_lock_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = _write(tmp_path, "good.json", FS)
    missing = tmp_path / "missing.json"
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    old = tmp_path / "old.json"
    old.write_text(json.dumps({**_lock(FS), "lockfile_version": 2}), encoding="utf-8")
    for path in (missing, broken, old):
        capsys.readouterr()
        code = main(["compare", str(good), str(path)])
        captured = capsys.readouterr()
        assert code == 2
        assert captured.out == ""
        assert str(path) in captured.err


def test_json_is_byte_stable_across_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    left = _write(tmp_path, "left.json", FS)
    right = _write(
        tmp_path,
        "right.json",
        {"fs": {"transport": "stdio", "tools": {"echo": _tool(OTHER_SHA)}}},
    )
    main(["compare", str(left), str(right), "--json"])
    first = capsys.readouterr().out
    main(["compare", str(left), str(right), "--json"])
    second = capsys.readouterr().out
    assert first == second
