"""Tests for `mcpcheck doctor` (Z6 tables)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from mcpcheck import __version__, sarif
from mcpcheck.cli import main
from mcpcheck.doctor import HINTS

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


def _sarif(
    args: list[str], capsys: pytest.CaptureFixture[str]
) -> tuple[int, dict[str, Any]]:
    code = main(args)
    document: dict[str, Any] = json.loads(capsys.readouterr().out)
    return code, document


def test_sarif_document_for_a_healthy_config(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    code, document = _sarif(
        ["doctor", "--config", str(config), "--format", "sarif"], capsys
    )
    assert code == 0
    assert document["version"] == "2.1.0"
    assert document["$schema"] == "https://json.schemastore.org/sarif-2.1.0.json"
    [run] = document["runs"]
    driver = run["tool"]["driver"]
    assert driver["name"] == "mcpcheck"
    assert driver["version"] == __version__
    assert driver["informationUri"] == "https://github.com/Matrinus/mcpcheck"
    assert driver["rules"] == []
    assert run["results"] == []


def test_sarif_result_for_a_crashing_server(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"bomb": _server("crash")})
    code, document = _sarif(
        ["doctor", "--config", str(config), "--format", "sarif"], capsys
    )
    assert code == 1
    [run] = document["runs"]
    [result] = run["results"]
    assert result["ruleId"] == "DOC002"
    assert result["ruleIndex"] == 0
    assert result["level"] == "error"
    assert "code 7" in result["message"]["text"]
    [rule] = run["tool"]["driver"]["rules"]
    assert rule["id"] == "DOC002"
    assert rule["shortDescription"]["text"] == HINTS["DOC002"]


def test_sarif_maps_warn_to_warning_and_info_to_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    slow = _write_config(tmp_path, {"slowish": _server("slowish")})
    code, document = _sarif(["doctor", "--config", str(slow), "--format", "sarif"], capsys)
    assert code == 0
    [run] = document["runs"]
    assert [result["level"] for result in run["results"]] == ["warning"]
    evil = tmp_path / "evil.json"
    evil.write_text(json.dumps({"mcpServers": {"evil": _server("evil")}}))
    code, document = _sarif(
        ["doctor", "--config", str(evil), "--security", "--format", "sarif"], capsys
    )
    assert code == 0
    [run] = document["runs"]
    assert [result["level"] for result in run["results"]] == ["note", "note"]


def test_sarif_one_rule_for_two_results_with_the_same_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(
        tmp_path, {"bomb-one": _server("crash"), "bomb-two": _server("crash")}
    )
    code, document = _sarif(
        ["doctor", "--config", str(config), "--format", "sarif"], capsys
    )
    assert code == 1
    [run] = document["runs"]
    assert len(run["tool"]["driver"]["rules"]) == 1
    assert len(run["results"]) == 2
    assert [result["ruleIndex"] for result in run["results"]] == [0, 0]


def test_sarif_rules_follow_the_first_occurrence_order(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(
        tmp_path, {"bomb": _server("crash"), "slowish": _server("slowish")}
    )
    code, document = _sarif(
        ["doctor", "--config", str(config), "--format", "sarif", "--slow-ms", "0"],
        capsys,
    )
    assert code == 1
    [run] = document["runs"]
    rule_ids = [rule["id"] for rule in run["tool"]["driver"]["rules"]]
    assert rule_ids == ["DOC002", "DOC004"]
    assert [result["ruleIndex"] for result in run["results"]] == [0, 1]


def test_sarif_fingerprint_is_stable_for_the_same_finding() -> None:
    finding = {
        "id": "DOC002",
        "severity": "error",
        "server": "fs",
        "tool": None,
        "path": "/tmp/mcp.json",
        "message": "server exited with code 7",
        "hint": "hint",
    }
    other_tool = {**finding, "tool": "echo"}
    first = sarif.build_document([finding])["runs"][0]["results"][0]
    second = sarif.build_document([finding])["runs"][0]["results"][0]
    assert (
        first["partialFingerprints"]["mcpcheckFinding/v1"]
        == second["partialFingerprints"]["mcpcheckFinding/v1"]
    )
    changed = sarif.build_document([other_tool])["runs"][0]["results"][0]
    assert (
        changed["partialFingerprints"]["mcpcheckFinding/v1"]
        != first["partialFingerprints"]["mcpcheckFinding/v1"]
    )


def test_sarif_uri_is_the_config_path_without_a_file_scheme(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"bomb": _server("crash")})
    code, document = _sarif(
        ["doctor", "--config", str(config), "--format", "sarif"], capsys
    )
    assert code == 1
    uri = document["runs"][0]["results"][0]["locations"][0]["physicalLocation"][
        "artifactLocation"
    ]["uri"]
    assert uri == str(config)
    assert not uri.startswith("file://")


def test_sarif_and_json_are_mutually_exclusive(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    code = main(["doctor", "--config", str(config), "--format", "sarif", "--json"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""


def test_sarif_document_has_no_header_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "remote.json"
    path.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "remote": {
                        "url": "http://127.0.0.1:1/mcp",
                        "headers": {"Authorization": "Bearer sekret"},
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    code, document = _sarif(["doctor", "--config", str(path), "--format", "sarif"], capsys)
    assert code == 1
    text = json.dumps(document)
    assert document["runs"][0]["results"][0]["ruleId"] == "DOC002"
    assert "sekret" not in text
    assert "Authorization" not in text
    assert "headers" not in text


def test_sarif_document_is_byte_identical_across_runs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"bomb": _server("crash"), "evil": _server("evil")})
    args = ["doctor", "--config", str(config), "--security", "--format", "sarif"]
    assert main(args) == 1
    first = capsys.readouterr().out
    assert main(args) == 1
    second = capsys.readouterr().out
    assert first == second


def test_sarif_uri_is_relative_inside_the_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """GitHub annotates only files it can map into the repo, so a config under the
    cwd becomes a relative uri; absolute paths elsewhere are left as they are."""
    monkeypatch.chdir(tmp_path)
    _write_config(tmp_path, {"bomb": _server("crash")})
    code, document = _sarif(["doctor", "--config", "mcp.json", "--format", "sarif"], capsys)
    assert code == 1
    location = document["runs"][0]["results"][0]["locations"][0]
    assert location["physicalLocation"]["artifactLocation"]["uri"] == "mcp.json"
