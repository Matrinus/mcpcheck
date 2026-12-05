"""Tests for `mcpcheck probe` (Z4 CLI contract)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from mcpcheck.cli import main
from mcpcheck.probe import probe_server

SERVERS = Path(__file__).parent / "fixtures" / "servers"


def _write_config(tmp_path: Path, entries: dict[str, dict[str, Any]]) -> Path:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": entries}), encoding="utf-8")
    return path


def _stdio(fixture: str, env: dict[str, str] | None = None) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "command": sys.executable,
        "args": [str(SERVERS / f"{fixture}.py")],
    }
    if env is not None:
        entry["env"] = env
    return entry


def _run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict]:
    code = main(argv)
    return code, json.loads(capsys.readouterr().out)


def test_probe_json_shape_and_exit_1_on_timeout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write_config(tmp_path, {"ok": _stdio("ok"), "slow": _stdio("slow")})
    code = main(["probe", "--config", str(path), "--timeout", "1.0", "--json"])
    out = capsys.readouterr().out
    document = json.loads(out)
    assert code == 1
    assert document["schema"] == 1
    assert [server["name"] for server in document["servers"]] == ["ok", "slow"]
    assert {server["name"]: server["status"] for server in document["servers"]} == {
        "ok": "ok",
        "slow": "timeout",
    }


def test_probe_json_has_no_env_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write_config(tmp_path, {"ok": _stdio("ok", {"Z4_TOKEN": "supersecret"})})
    code = main(["probe", "--config", str(path), "--json"])
    out = capsys.readouterr().out
    assert code == 0
    assert '"env"' not in out
    assert "supersecret" not in out


def test_probe_json_has_header_keys_for_remote_servers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write_config(
        tmp_path,
        {
            "remote": {
                "url": "http://127.0.0.1:1/mcp",
                "headers": {"Authorization": "Bearer sekret"},
            }
        },
    )
    code = main(["probe", "--config", str(path), "--timeout", "0.5", "--json"])
    out = capsys.readouterr().out
    [server] = json.loads(out)["servers"]
    assert code == 1
    assert server["header_keys"] == ["Authorization"]
    assert "headers" not in server
    assert "sekret" not in out


def test_probe_two_runs_are_identical(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write_config(tmp_path, {"ok": _stdio("ok"), "paged": _stdio("paged")})
    argv = ["probe", "--config", str(path), "--json"]

    def stable() -> str:
        main(argv)
        document = json.loads(capsys.readouterr().out)
        for server in document["servers"]:
            # Startup time is measured, not smoothed; it is the only varying field.
            server["startup_ms"] = 0
        return json.dumps(document, sort_keys=True)

    assert stable() == stable()


def test_only_filters_to_one_server(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write_config(tmp_path, {"ok": _stdio("ok"), "paged": _stdio("paged")})
    code, document = _run(
        capsys, ["probe", "--config", str(path), "--only", "ok", "--json"]
    )
    assert code == 0
    assert [server["name"] for server in document["servers"]] == ["ok"]


def test_unknown_only_name_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _write_config(tmp_path, {"ok": _stdio("ok")})
    assert main(["probe", "--config", str(path), "--only", "nope"]) == 2
    assert "unknown server: nope" in capsys.readouterr().err


def test_probe_table_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _write_config(tmp_path, {"ok": _stdio("ok")})
    assert main(["probe", "--config", str(path)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["name", "status", "startup", "tools"]
    assert lines[1].split()[:2] == ["ok", "ok"]


def test_config_env_reaches_probe_but_stays_out_of_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The in-memory server carries env, but the probe result never serialises it."""
    path = _write_config(tmp_path, {"ok": _stdio("ok", {"Z4_TOKEN": "sentinel"})})
    from mcpcheck.config import load_config

    [server] = load_config(path)["servers"]
    assert server["env"] == {"Z4_TOKEN": "sentinel"}
    result = probe_server(server)
    assert result["status"] == "ok"
    assert "env" not in json.dumps(result)


def test_probe_json_hides_internal_config_path(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = tmp_path / "mcp.json"
    config.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "fs": {"command": sys.executable, "args": [str(SERVERS / "ok.py")]}
                }
            }
        ),
        encoding="utf-8",
    )
    assert main(["probe", "--config", str(config), "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert "config_path" not in document["servers"][0]
