from __future__ import annotations

from pathlib import Path

import pytest

from mcpcheck.config import (
    ConfigError,
    load_config,
    parse_config,
    public_server,
    validate_config,
)

FIXTURES = Path(__file__).parent / "fixtures"


def test_claude_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TOKEN", raising=False)
    config = load_config(FIXTURES / "claude_desktop.json")
    assert config["format"] == "claude"
    [server] = config["servers"]
    assert server == {
        "name": "fs",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-filesystem", "/tmp"],
        "env": {"TOKEN": ""},
        "env_keys": ["TOKEN"],
        "error": None,
    }


def test_server_keeps_expanded_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("Z4_TOKEN", "secret-value")
    [server] = validate_config(
        {"mcpServers": {"fs": {"command": "npx", "env": {"TOKEN": "${Z4_TOKEN}"}}}},
        Path("x.json"),
    )
    assert server["env"] == {"TOKEN": "secret-value"}
    assert server["env_keys"] == ["TOKEN"]


def test_public_server_drops_env() -> None:
    [server] = validate_config(
        {"mcpServers": {"fs": {"command": "npx", "env": {"TOKEN": "x"}}}},
        Path("x.json"),
    )
    public = public_server(server)
    assert "env" not in public
    assert public["env_keys"] == ["TOKEN"]
    assert public["name"] == "fs"


def test_cursor_shape() -> None:
    config = load_config(FIXTURES / "cursor" / "mcp.json")
    assert config["format"] == "cursor"
    assert {server["name"] for server in config["servers"]} == {"fs", "remote"}


def test_windsurf_shape() -> None:
    config = load_config(FIXTURES / "windsurf" / "mcp_config.json")
    assert config["format"] == "claude"


def test_vscode_servers_shape() -> None:
    config = load_config(FIXTURES / "vscode.json")
    assert config["format"] == "vscode"
    [server] = config["servers"]
    assert server["command"] == "npx"


def test_vscode_mcp_servers_shape() -> None:
    config = load_config(FIXTURES / "vscode_mcp.json")
    assert config["format"] == "vscode"
    [server] = config["servers"]
    assert server["name"] == "fs"


def test_codex_toml_shape() -> None:
    config = load_config(FIXTURES / "codex.toml")
    assert config["format"] == "codex"
    [server] = config["servers"]
    assert server["command"] == "npx"
    assert server["env_keys"] == ["TOKEN"]


def test_unknown_shape_raises_config_error() -> None:
    with pytest.raises(ConfigError) as excinfo:
        load_config(FIXTURES / "unknown_shape.json")
    assert excinfo.value.key is None
    assert excinfo.value.message == "unknown config shape"


def test_malformed_json_raises_config_error() -> None:
    with pytest.raises(ConfigError) as excinfo:
        parse_config(FIXTURES / "malformed.json")
    assert excinfo.value.message == "invalid json"


def test_stdio_defaults_for_args_and_env() -> None:
    [server] = validate_config({"mcpServers": {"fs": {"command": "npx"}}}, Path("x.json"))
    assert server["transport"] == "stdio"
    assert server["args"] == []
    assert server["env_keys"] == []
    assert server["error"] is None


def test_command_must_be_non_empty_string() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_config({"mcpServers": {"fs": {"command": ""}}}, Path("x.json"))
    assert excinfo.value.key == "fs"
    assert excinfo.value.message == "command must be a non-empty string"


def test_args_must_be_list_of_strings() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_config(
            {"mcpServers": {"fs": {"command": "npx", "args": [1]}}}, Path("x.json")
        )
    assert excinfo.value.message == "args must be a list of strings"


def test_env_must_be_dict_of_strings() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_config(
            {"mcpServers": {"fs": {"command": "npx", "env": {"TOKEN": 1}}}}, Path("x.json")
        )
    assert excinfo.value.message == "env must be a dict of strings"


def test_url_without_type_is_http() -> None:
    [server] = validate_config(
        {"mcpServers": {"remote": {"url": "https://example.com/mcp"}}}, Path("x.json")
    )
    assert server["transport"] == "http"
    assert server["command"] is None
    assert server["url"] == "https://example.com/mcp"
    assert server["header_keys"] == []
    assert server["error"] is None


@pytest.mark.parametrize("declared", ["http", "streamable-http"])
def test_streamable_http_type_is_http(declared: str) -> None:
    [server] = validate_config(
        {"mcpServers": {"remote": {"url": "http://localhost:9000/mcp", "type": declared}}},
        Path("x.json"),
    )
    assert server["transport"] == "http"


def test_sse_type_is_recognized() -> None:
    [server] = validate_config(
        {"mcpServers": {"remote": {"url": "http://localhost:9000/sse", "type": "sse"}}},
        Path("x.json"),
    )
    assert server["transport"] == "sse"


def test_url_scheme_must_be_http_or_https() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_config(
            {"mcpServers": {"remote": {"url": "ftp://example.com/mcp"}}}, Path("x.json")
        )
    assert excinfo.value.key == "remote"
    assert "url scheme must be http or https" in excinfo.value.message


def test_headers_are_expanded_and_listed_as_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("Z10_TOKEN", "secret-value")
    [server] = validate_config(
        {
            "mcpServers": {
                "remote": {
                    "url": "https://example.com/mcp",
                    "headers": {"Authorization": "Bearer ${Z10_TOKEN}"},
                }
            }
        },
        Path("x.json"),
    )
    assert server["headers"] == {"Authorization": "Bearer secret-value"}
    assert server["header_keys"] == ["Authorization"]
    assert "headers" not in public_server(server)


def test_headers_must_be_dict_of_strings() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_config(
            {
                "mcpServers": {
                    "remote": {"url": "https://example.com/mcp", "headers": {"X": 1}}
                }
            },
            Path("x.json"),
        )
    assert excinfo.value.message == "headers must be a dict of strings"


def test_server_without_command_or_url_raises() -> None:
    with pytest.raises(ConfigError) as excinfo:
        validate_config({"mcpServers": {"fs": {"args": []}}}, Path("x.json"))
    assert excinfo.value.key == "fs"
    assert excinfo.value.message == "server has neither command nor url"


def test_unknown_keys_are_preserved_in_extra() -> None:
    [server] = validate_config(
        {"mcpServers": {"fs": {"command": "npx", "timeout": 30}}}, Path("x.json")
    )
    assert server["extra"] == {"timeout": 30}


def test_sse_endpoint_is_detected_without_an_explicit_type() -> None:
    """Legacy servers often omit `type`; the `/sse` endpoint is the only hint."""
    config = {
        "mcpServers": {
            "plain": {"url": "https://example.test/sse"},
            "query": {"url": "https://example.test/sse?key=1"},
            "nested": {"url": "https://example.test/api/sse/"},
            "streamable": {"url": "https://example.test/mcp"},
            "lookalike": {"url": "https://example.test/ssefoo"},
        }
    }
    transports = {server["name"]: server["transport"] for server in validate_config(config)}
    assert transports == {
        "plain": "sse",
        "query": "sse",
        "nested": "sse",
        "streamable": "http",
        "lookalike": "http",
    }
