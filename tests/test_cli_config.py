from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcpcheck.cli import main

FIXTURES = Path(__file__).parent / "fixtures"


def _run(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict]:
    code = main(argv)
    out = capsys.readouterr().out
    return code, json.loads(out)


def test_config_json_schema(capsys: pytest.CaptureFixture[str]) -> None:
    code, document = _run(
        capsys, ["config", "--config", str(FIXTURES / "vscode.json"), "--json"]
    )
    assert code == 0
    assert document["schema"] == 1
    assert document["errors"] == []
    [config] = document["configs"]
    assert config["format"] == "vscode"
    [server] = config["servers"]
    assert server["name"] == "fs"
    assert server["transport"] == "stdio"
    assert server["command"] == "npx"
    assert server["env_keys"] == ["TOKEN"]
    assert server["error"] is None


def test_config_json_is_deterministic(capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["config", "--config", str(FIXTURES / "cursor.json"), "--json"]
    main(argv)
    first = capsys.readouterr().out
    main(argv)
    second = capsys.readouterr().out
    assert first == second


def test_config_exits_1_on_errors(capsys: pytest.CaptureFixture[str]) -> None:
    code, document = _run(
        capsys, ["config", "--config", str(FIXTURES / "unknown_shape.json"), "--json"]
    )
    assert code == 1
    [error] = document["errors"]
    assert error["message"] == "unknown config shape"


def test_config_without_configs_exits_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "empty"
    project.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    code, document = _run(capsys, ["config", "--json"])
    assert code == 0
    assert document == {"schema": 1, "configs": [], "errors": []}


def test_config_usage_error_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["config", "--nope"])
    assert excinfo.value.code == 2
