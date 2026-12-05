"""Tests for `mcpcheck doctor` (Z6 tables)."""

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


def test_healthy_config_is_silent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    code = main(["doctor", "--config", str(config), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert document["findings"] == []
    assert document["summary"] == {"error": 0, "warn": 0, "info": 0}


def test_healthy_config_prints_no_findings(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    assert main(["doctor", "--config", str(config)]) == 0
    assert capsys.readouterr().out.strip() == "no findings"


def test_doc003_when_two_servers_expose_the_same_tool(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(
        tmp_path, {"fs": _server("ok"), "other": _server("paged", "echo")}
    )
    code = main(["doctor", "--config", str(config), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [
        (item["id"], item["server"], item["tool"]) for item in document["findings"]
    ] == [("DOC003", "fs", "echo")]


def test_doc002_for_crashing_server(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"bomb": _server("crash")})
    code = main(["doctor", "--config", str(config), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 1
    [finding] = document["findings"]
    assert finding["id"] == "DOC002"
    assert finding["severity"] == "error"
    assert finding["server"] == "bomb"
    assert document["summary"]["error"] == 1


def test_doc004_for_slow_startup(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"slowish": _server("slowish")})
    code = main(["doctor", "--config", str(config), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    [finding] = document["findings"]
    assert finding["id"] == "DOC004"
    assert finding["severity"] == "warn"
    assert finding["server"] == "slowish"


def test_slow_ms_flag_raises_the_threshold(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"slowish": _server("slowish")})
    code = main(["doctor", "--config", str(config), "--slow-ms", "5000", "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert document["findings"] == []


def test_strict_fails_on_doc004(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = _write_config(tmp_path, {"slowish": _server("slowish")})
    code = main(["doctor", "--config", str(config), "--strict", "--json"])
    capsys.readouterr()
    assert code == 1


def test_evil_fixture_without_security_is_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"evil": _server("evil")})
    code = main(["doctor", "--config", str(config), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert document["findings"] == []


def test_evil_fixture_with_security_reports_doc006_and_doc007(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"evil": _server("evil")})
    code = main(["doctor", "--config", str(config), "--security", "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [item["id"] for item in document["findings"]] == ["DOC006", "DOC007"]
    assert all(item["tool"] == "exec_shell" for item in document["findings"])
    assert all(
        "heuristic, review manually" in item["hint"] for item in document["findings"]
    )
    assert document["summary"] == {"error": 0, "warn": 0, "info": 2}


def test_security_findings_never_change_the_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"evil": _server("evil")})
    assert main(["doctor", "--config", str(config), "--security", "--strict"]) == 0
    capsys.readouterr()


def test_doc001_for_invalid_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    code = main(["doctor", "--config", str(broken), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 1
    [finding] = document["findings"]
    assert finding["id"] == "DOC001"
    assert finding["severity"] == "error"


def test_json_output_is_identical_across_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok"), "evil": _server("evil")})
    assert main(["doctor", "--config", str(config), "--security", "--json"]) == 0
    first = capsys.readouterr().out
    assert main(["doctor", "--config", str(config), "--security", "--json"]) == 0
    second = capsys.readouterr().out
    assert first == second


def test_same_server_name_in_two_configs_keeps_both_paths(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Two files with a broken server called the same must not collapse into one finding."""
    one = tmp_path / "one.json"
    two = tmp_path / "two.json"
    one.write_text(json.dumps({"mcpServers": {"bomb": _server("crash")}}), encoding="utf-8")
    two.write_text(json.dumps({"mcpServers": {"bomb": _server("crash")}}), encoding="utf-8")
    code = main(["doctor", "--config", str(one), "--config", str(two), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 1
    paths = {
        finding["path"] for finding in document["findings"] if finding["id"] == "DOC002"
    }
    assert paths == {str(one), str(two)}
