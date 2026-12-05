from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ENV_PATTERN = re.compile(r"\$\{([^}:]+)(?::-([^}]*))?\}")
KNOWN_SERVER_KEYS = frozenset({"command", "args", "env", "url", "type", "headers"})
URL_SCHEMES = frozenset({"http", "https"})
HTTP_TYPES = frozenset({"http", "streamable-http"})


class ConfigError(Exception):
    """A configuration problem tied to a file and optionally a server key."""

    def __init__(self, path: Path | None, key: str | None, message: str) -> None:
        self.path = path
        self.key = key
        self.message = message
        where = f"{path}: " if path is not None else ""
        named = f"[{key}] " if key is not None else ""
        super().__init__(f"{where}{named}{message}")


def expand_env(value: str) -> str:
    def repl(m: re.Match[str]) -> str:
        name = m.group(1)
        default = m.group(2)
        found = os.environ.get(name)
        if found is not None:
            return found
        if default is not None:
            return default
        raise ConfigError(None, name, f"unset variable: {name}")

    return ENV_PATTERN.sub(repl, value)


def _discovery_paths(home: Path, platform: str) -> list[Path]:
    if platform == "darwin":
        claude = home / "Library/Application Support/Claude/claude_desktop_config.json"
        vscode = home / "Library/Application Support/Code/User/mcp.json"
    else:
        claude = home / ".config/Claude/claude_desktop_config.json"
        vscode = home / ".config/Code/User/mcp.json"
    return [
        claude,
        home / ".cursor" / "mcp.json",
        vscode,
        home / ".codeium" / "windsurf" / "mcp_config.json",
        home / ".codex" / "config.toml",
        Path(".mcp.json"),
        Path(".vscode") / "mcp.json",
    ]


def discover_configs(home: Path | None = None, platform: str | None = None) -> list[Path]:
    base = home if home is not None else Path.home()
    system = platform if platform is not None else sys.platform
    found = [path for path in _discovery_paths(base, system) if path.is_file()]
    unique = dict.fromkeys(found)
    return sorted(unique, key=str)


def detect_format(path: Path, data: dict[str, Any]) -> str:
    if path.suffix == ".toml":
        return "codex"
    parts = path.parts
    if any(part in {".cursor", "cursor"} for part in parts):
        return "cursor"
    if any("windsurf" in part for part in parts):
        # Windsurf shares the Claude/Cursor mcpServers shape; no separate enum value.
        return "claude"
    if "Code" in parts and "User" in parts:
        return "vscode"
    if path.name == "claude_desktop_config.json":
        return "claude"
    if "servers" in data or isinstance(data.get("mcp"), dict):
        return "vscode"
    if "mcpServers" in data:
        return "claude"
    return "unknown"


def _servers_section(data: dict[str, Any], path: Path | None) -> dict[str, Any]:
    if isinstance(data.get("mcp_servers"), dict):
        return data["mcp_servers"]
    for key in ("mcpServers", "servers"):
        section = data.get(key)
        if isinstance(section, dict):
            return section
    mcp = data.get("mcp")
    if isinstance(mcp, dict) and isinstance(mcp.get("servers"), dict):
        return mcp["servers"]
    raise ConfigError(path, None, "unknown config shape")


def parse_config(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(path, None, "cannot read config") from exc
    try:
        if path.suffix == ".json":
            data = json.loads(text)
        elif path.suffix == ".toml":
            data = tomllib.loads(text)
        else:
            raise ConfigError(path, None, "unknown config shape")
    except json.JSONDecodeError as exc:
        raise ConfigError(path, None, "invalid json") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(path, None, "invalid toml") from exc
    if not isinstance(data, dict):
        raise ConfigError(path, None, "unknown config shape")
    return data


def _string_list(value: Any, path: Path | None, name: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigError(path, name, "args must be a list of strings")
    return [expand_env(item) for item in value]


def _string_env(value: Any, path: Path | None, name: str) -> dict[str, str]:
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise ConfigError(path, name, "env must be a dict of strings")
    return {key: expand_env(item) for key, item in sorted(value.items())}


def _string_headers(value: Any, path: Path | None, name: str) -> dict[str, str]:
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise ConfigError(path, name, "headers must be a dict of strings")
    return {key: expand_env(item) for key, item in sorted(value.items())}


def _url_transport(entry: dict[str, Any], url: str, path: Path | None, name: str) -> str:
    declared = entry.get("type")
    if declared is not None:
        if not isinstance(declared, str):
            raise ConfigError(path, name, "type must be a string")
        normalized = declared.lower()
        if normalized in HTTP_TYPES:
            return "http"
        if normalized == "sse":
            return "sse"
        raise ConfigError(path, name, f"unknown transport type: {declared}")
    # Legacy servers are told apart by their endpoint: `/sse` (with or without a query).
    return "sse" if urlsplit(url).path.rstrip("/").endswith("/sse") else "http"


def _validated_url(value: Any, path: Path | None, name: str) -> str:
    if not isinstance(value, str) or value == "":
        raise ConfigError(path, name, "url must be a non-empty string")
    scheme = urlsplit(value).scheme.lower()
    if scheme not in URL_SCHEMES:
        raise ConfigError(
            path, name, f"url scheme must be http or https: {scheme or '(none)'}"
        )
    return value


def validate_config(cfg: dict[str, Any], path: Path | None = None) -> list[dict[str, Any]]:
    section = _servers_section(cfg, path)
    servers: list[dict[str, Any]] = []
    for name in sorted(section):
        entry = section[name]
        if not isinstance(entry, dict):
            raise ConfigError(path, name, "server entry is not an object")
        command = entry.get("command")
        url = entry.get("url")
        if command is None and url is None:
            raise ConfigError(path, name, "server has neither command nor url")
        args = _string_list(entry.get("args", []), path, name)
        env = _string_env(entry.get("env", {}), path, name)
        extra = {key: value for key, value in entry.items() if key not in KNOWN_SERVER_KEYS}
        server: dict[str, Any] = {
            "name": name,
            "args": args,
            "env": env,
            "env_keys": sorted(env),
            "error": None,
        }
        if command is not None:
            if not isinstance(command, str) or command == "":
                raise ConfigError(path, name, "command must be a non-empty string")
            server["transport"] = "stdio"
            server["command"] = expand_env(command)
        else:
            headers = _string_headers(entry.get("headers", {}), path, name)
            validated_url = _validated_url(url, path, name)
            server["transport"] = _url_transport(entry, validated_url, path, name)
            server["command"] = None
            server["url"] = validated_url
            server["headers"] = headers
            server["header_keys"] = sorted(headers)
        if extra:
            server["extra"] = extra
        servers.append(server)
    return servers


def public_server(server: dict[str, Any]) -> dict[str, Any]:
    """Copy a server entry without expanded env/header values (secrets stay out)."""
    return {key: value for key, value in server.items() if key not in {"env", "headers"}}


def load_config(path: Path) -> dict[str, Any]:
    data = parse_config(path)
    return {
        "path": str(path),
        "format": detect_format(path, data),
        "servers": validate_config(data, path),
    }


def error_entry(exc: ConfigError, path: Path) -> dict[str, Any]:
    return {
        "path": str(exc.path if exc.path is not None else path),
        "key": exc.key,
        "message": exc.message,
    }


def load_documents(
    paths: list[Path],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load each config once (deduplicated by resolved path) and collect errors."""
    seen: set[Path] = set()
    documents: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for path in paths:
        path = path.expanduser()
        identity = path.resolve()
        if identity in seen:
            continue
        seen.add(identity)
        try:
            documents.append(load_config(path))
        except ConfigError as exc:
            errors.append(error_entry(exc, path))
    return documents, errors


def servers_from(
    configs: list[Path] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """All servers with their config path; discovery when no config was given."""
    paths = configs if configs is not None else discover_configs()
    documents, errors = load_documents(paths)
    servers = [
        {**server, "config_path": cfg["path"]}
        for cfg in documents
        for server in cfg["servers"]
    ]
    return servers, errors
