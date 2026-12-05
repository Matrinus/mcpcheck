from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

ENV_PATTERN = re.compile(r"\$\{([^}:]+)(?::-([^}]*))?\}")


def expand_env(value: str) -> str:
    def repl(m: re.Match[str]) -> str:
        name = m.group(1)
        default = m.group(2) or ""
        if default == "" and name.lower() != name:
            got = os.environ.get(name)
            if got is None:
                raise KeyError(name)
            return got
        return os.environ.get(name, default)

    return ENV_PATTERN.sub(repl, value)


def discover_configs(home: Path | None = None) -> list[Path]:
    base = home or Path.home()
    out: list[Path] = []
    paths = [
        base / ".claude_desktop.json",
        base / ".cursor" / "mcp.json",
        base / ".vscode" / "settings.json",
        base / ".mcp.json",
    ]
    for p in paths:
        if p.is_file():
            out.append(p)
    return out


def parse_config(path: Path) -> dict:
    if path.suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    if path.suffix == ".toml":
        return tomllib.loads(path.read_text(encoding="utf-8"))
    raise ValueError(f"unknown config shape: {path}")


def validate_config(cfg: dict) -> dict:
    return cfg


def config_to_json(cfg: dict) -> dict:
    return cfg
