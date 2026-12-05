"""The hook users copy from the README must declare and run exactly Z11's contract."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

from mcpcheck.cli import main

ROOT = Path(__file__).resolve().parent.parent
HOOK = (ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
SERVERS = ROOT / "tests" / "fixtures" / "servers"

ENTRY = "mcpcheck verify --config .mcp.json --lock mcp.lock.json"


def test_hook_declares_the_required_fields() -> None:
    # YAML is read as text: no runtime dependency, and the fields are all we promise.
    lines = [line.strip().removeprefix("- ") for line in HOOK.splitlines()]
    for line in (
        "id: mcpcheck-verify",
        "name: mcpcheck verify",
        "description: Fail when MCP tool schemas drift from mcp.lock.json",
        f"entry: {ENTRY}",
        "language: python",
        "pass_filenames: false",
        "always_run: true",
    ):
        assert line in lines
    assert HOOK.count("- id:") == 1


def test_hook_entry_is_the_command_documented_in_readme() -> None:
    [entry] = re.findall(r"^\s*entry:\s*(\S.*)$", HOOK, re.MULTILINE)
    assert entry == ENTRY
    assert f"`{ENTRY}`" in README


def _write_config(directory: Path, *modes: str) -> None:
    entry = {"command": sys.executable, "args": [str(SERVERS / "ok.py"), *modes]}
    (directory / ".mcp.json").write_text(
        json.dumps({"mcpServers": {"fs": entry}}), encoding="utf-8"
    )


def test_hook_command_passes_with_a_fresh_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path)
    assert main(["lock", "--config", ".mcp.json", "-o", "mcp.lock.json"]) == 0
    capsys.readouterr()
    assert main(["verify", "--config", ".mcp.json", "--lock", "mcp.lock.json"]) == 0
    assert capsys.readouterr().out.strip() == "no changes"


def test_hook_command_fails_when_the_lock_is_stale(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path, "schema-v2")
    assert main(["lock", "--config", ".mcp.json", "-o", "mcp.lock.json"]) == 0
    capsys.readouterr()
    _write_config(tmp_path)
    assert main(["verify", "--config", ".mcp.json", "--lock", "mcp.lock.json"]) == 1
    assert "~ fs.echo" in capsys.readouterr().out
