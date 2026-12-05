from __future__ import annotations

from pathlib import Path

import pytest

from mcpcheck.config import discover_configs


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}")
    return path


@pytest.fixture
def empty_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.chdir(project)
    return project


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return home


def test_claude_macos(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    expected = _touch(
        home / "Library/Application Support/Claude/claude_desktop_config.json"
    )
    assert discover_configs(home, "darwin") == [expected]


def test_claude_linux(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    expected = _touch(home / ".config/Claude/claude_desktop_config.json")
    assert discover_configs(home, "linux") == [expected]


def test_cursor(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    expected = _touch(home / ".cursor/mcp.json")
    assert discover_configs(home, "darwin") == [expected]
    assert discover_configs(home, "linux") == [expected]


def test_vscode_macos(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    expected = _touch(home / "Library/Application Support/Code/User/mcp.json")
    assert discover_configs(home, "darwin") == [expected]


def test_vscode_linux(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    expected = _touch(home / ".config/Code/User/mcp.json")
    assert discover_configs(home, "linux") == [expected]


def test_windsurf(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    expected = _touch(home / ".codeium/windsurf/mcp_config.json")
    assert discover_configs(home, "darwin") == [expected]
    assert discover_configs(home, "linux") == [expected]


def test_codex(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    expected = _touch(home / ".codex/config.toml")
    assert discover_configs(home, "darwin") == [expected]
    assert discover_configs(home, "linux") == [expected]


def test_project_mcp_json(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    _touch(empty_project / ".mcp.json")
    assert discover_configs(home, "linux") == [Path(".mcp.json")]


def test_project_vscode_mcp_json(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    _touch(empty_project / ".vscode/mcp.json")
    assert discover_configs(home, "linux") == [Path(".vscode/mcp.json")]


def test_result_is_sorted(tmp_path: Path, empty_project: Path) -> None:
    home = _home(tmp_path)
    _touch(home / ".cursor/mcp.json")
    _touch(home / ".codex/config.toml")
    _touch(home / ".codeium/windsurf/mcp_config.json")
    result = discover_configs(home, "linux")
    assert result == sorted(result, key=str)
    assert len(result) == 3
