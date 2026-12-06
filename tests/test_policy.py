"""Tests for `policy.toml` with `verify` and `doctor` (Z13 table)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from mcpcheck.cli import main

SERVERS = Path(__file__).parent / "fixtures" / "servers"


def _server(fixture: str, *modes: str) -> dict[str, Any]:
    return {
        "command": sys.executable,
        "args": [str(SERVERS / f"{fixture}.py"), *modes],
    }


def _write_config(tmp_path: Path, entries: dict[str, dict[str, Any]]) -> Path:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": entries}), encoding="utf-8")
    return path


def _write_policy(tmp_path: Path, text: str, name: str = "policy.toml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _lock(tmp_path: Path, config: Path, name: str = "mcp.lock.json") -> Path:
    output = tmp_path / name
    assert main(["lock", "--config", str(config), "-o", str(output)]) == 0
    return output


def test_changed_tool_ignored_by_policy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    lock = _lock(tmp_path, config)
    changed = _write_config(tmp_path, {"fs": _server("ok", "schema-v2")})
    policy = _write_policy(
        tmp_path, 'version = 1\n\n[verify]\nignore_tools = ["fs.echo"]\n'
    )
    capsys.readouterr()
    code = main(
        [
            "verify",
            "--config",
            str(changed),
            "--lock",
            str(lock),
            "--policy",
            str(policy),
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "1 changes ignored by policy" in out

    code = main(
        [
            "verify",
            "--config",
            str(changed),
            "--lock",
            str(lock),
            "--policy",
            str(policy),
            "--json",
        ]
    )
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert document["ignored"] == 1
    assert document["changes"] == []
    assert document["summary"] == {"added": 0, "removed": 0, "changed": 0}


def test_change_in_another_tool_still_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    lock = _lock(tmp_path, config)
    changed = _write_config(tmp_path, {"fs": _server("ok", "schema-v2")})
    policy = _write_policy(tmp_path, 'version = 1\n\n[verify]\nignore_tools = ["fs.add"]\n')
    capsys.readouterr()
    code = main(
        [
            "verify",
            "--config",
            str(changed),
            "--lock",
            str(lock),
            "--policy",
            str(policy),
            "--json",
        ]
    )
    document = json.loads(capsys.readouterr().out)
    assert code == 1
    assert document["ignored"] == 0
    assert document["changes"] == [{"kind": "changed", "server": "fs", "tool": "echo"}]


def test_ignore_servers_silences_the_whole_server(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    lock = _lock(tmp_path, config)
    changed = _write_config(tmp_path, {"fs": _server("ok", "schema-v2")})
    policy = _write_policy(tmp_path, 'version = 1\n\n[verify]\nignore_servers = ["fs"]\n')
    capsys.readouterr()
    code = main(
        [
            "verify",
            "--config",
            str(changed),
            "--lock",
            str(lock),
            "--policy",
            str(policy),
            "--json",
        ]
    )
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert document["ignored"] == 1
    assert document["changes"] == []


def test_doc009_ignored_for_named_server(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"computer-use": _server("many")})
    policy = _write_policy(
        tmp_path, 'version = 1\n\n[doctor]\nignore = ["DOC009@computer-use"]\n'
    )
    code = main(
        [
            "doctor",
            "--config",
            str(config),
            "--policy",
            str(policy),
            "--json",
        ]
    )
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert document["findings"] == []
    assert document["summary"] == {"error": 0, "warn": 0, "info": 0}
    assert document["ignored"] == 1


def test_same_id_on_another_server_is_kept(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(
        tmp_path,
        {"computer-use": _server("many"), "other": _server("many", "other")},
    )
    policy = _write_policy(
        tmp_path, 'version = 1\n\n[doctor]\nignore = ["DOC009@computer-use"]\n'
    )
    code = main(["doctor", "--config", str(config), "--policy", str(policy), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [(item["id"], item["server"]) for item in document["findings"]] == [
        ("DOC009", "other")
    ]
    assert document["ignored"] == 1


def test_error_finding_cannot_be_silenced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"bomb": _server("crash")})
    policy = _write_policy(tmp_path, 'version = 1\n\n[doctor]\nignore = ["DOC002@bomb"]\n')
    code = main(["doctor", "--config", str(config), "--policy", str(policy), "--json"])
    captured = capsys.readouterr()
    document = json.loads(captured.out)
    assert code == 1
    assert [item["id"] for item in document["findings"]] == ["DOC002"]
    assert document["ignored"] == 0
    assert document["summary"]["error"] == 1
    assert "policy: DOC002 is an error and cannot be silenced" in captured.err


@pytest.mark.parametrize(
    ("text", "label"),
    [
        ('version = 1\n\n[verify]\nignore_tool = ["fs.echo"]\n', "unknown key"),
        ("version = 2\n", "version 2"),
        ("version = [\n", "broken TOML"),
        ('version = 1\n\n[verify]\nignore_tools = ["echo"]\n', "no dot"),
        ("version = 1\n\n[verify]\nignore_servers = [1]\n", "non-string list"),
    ],
)
def test_invalid_policy_is_exit_2_with_empty_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, label: str
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    policy = _write_policy(tmp_path, text, name=f"{label}.toml")
    code = main(["doctor", "--config", str(config), "--policy", str(policy)])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "policy:" in captured.err


def test_missing_policy_file_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    code = main(
        [
            "doctor",
            "--config",
            str(config),
            "--policy",
            str(tmp_path / "absent.toml"),
        ]
    )
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""


def test_verify_without_policy_is_unchanged(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    lock = _lock(tmp_path, config)
    changed = _write_config(tmp_path, {"fs": _server("ok", "schema-v2")})
    capsys.readouterr()
    code = main(["verify", "--config", str(changed), "--lock", str(lock), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 1
    assert "ignored" not in document
    assert document["summary"] == {"added": 0, "removed": 0, "changed": 1}


def test_unknown_rule_id_in_doctor_ignore_is_rejected(tmp_path: Path) -> None:
    """Silently ignoring a typo would look like the noise was accepted."""
    config = _write_config(tmp_path, {"bomb": _server("crash")})
    policy = _write_policy(tmp_path, 'version = 1\n\n[doctor]\nignore = ["DOC999"]\n')
    code = main(["doctor", "--config", str(config), "--policy", str(policy)])
    assert code == 2
