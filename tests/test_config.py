import os
from pathlib import Path

import pytest

from mcpcheck.config import (
    discover_configs,
    expand_env,
    parse_config,
)


def test_expand_env() -> None:
    assert expand_env("${HOME}") == os.environ["HOME"]


def test_expand_env_default() -> None:
    assert expand_env("${MISSING:-fallback}") == "fallback"


def test_expand_env_missing_no_default() -> None:
    with pytest.raises(KeyError, match="MISSING"):
        expand_env("${MISSING}")


def test_expand_env_literal() -> None:
    assert expand_env("no vars here") == "no vars here"


def test_discover_configs(tmp_path: Path) -> None:
    assert discover_configs(tmp_path) == []
    (tmp_path / ".claude_desktop.json").write_text("{}")
    cursor_dir = tmp_path / ".cursor"
    cursor_dir.mkdir()
    (cursor_dir / "mcp.json").write_text("{}")
    assert discover_configs(tmp_path) == [
        tmp_path / ".claude_desktop.json",
        cursor_dir / "mcp.json",
    ]


def test_parse_config_unknown_shape(tmp_path: Path) -> None:
    p = tmp_path / "x.ini"
    p.write_text("[section]\nkey=val")
    with pytest.raises(ValueError, match="unknown config shape"):
        parse_config(p)
