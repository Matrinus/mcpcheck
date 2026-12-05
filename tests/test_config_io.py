from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from mcpcheck.config import (
    config_to_json,
    discover_configs,
    expand_env,
    parse_config,
    validate_config,
)


def _write(tmp: Path, name: str, body: str) -> Path:
    p = tmp / name
    p.write_text(body)
    return p


def test_discover_configs_empty() -> None:
    assert discover_configs(Path("/no/such/home")) == []


def test_expand_env_missing_no_default() -> None:
    import pytest as _pytest

    with _pytest.raises(KeyError, match="MISSING"):
        expand_env("${MISSING}")


def test_expand_env_default() -> None:
    assert expand_env("${MISSING:-fallback}") == "fallback"


def test_expand_env_literal() -> None:
    assert expand_env("no vars here") == "no vars here"


def test_expand_env_known_env() -> None:
    assert expand_env("${HOME}") == os.environ["HOME"]


def test_parse_config_toml(tmp_path: Path) -> None:
    p = _write(tmp_path, "x.toml", '[tool.mcp]\ncommand = "node"\n')
    cfg = parse_config(p)
    assert cfg["tool"]["mcp"]["command"] == "node"


def test_parse_config_json(tmp_path: Path) -> None:
    p = _write(tmp_path, "x.json", '{"command": "node", "args": ["a.js"]}')
    cfg = parse_config(p)
    assert cfg["command"] == "node"
    assert cfg.get("args") == ["a.js"]


def test_parse_config_malformed(tmp_path: Path) -> None:
    p = _write(tmp_path, "bad.json", '{"command": "node"\n')
    with pytest.raises(json.JSONDecodeError):
        parse_config(p)


def test_validate_config_accepts_known_keys() -> None:
    cfg = {"mcpServers": {"local": {"command": "node"}}}
    assert validate_config(cfg) == cfg


def test_config_to_json_stable_keys() -> None:
    assert config_to_json({"z": 1, "a": 2}) == {"a": 2, "z": 1}
