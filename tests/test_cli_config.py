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


def test_config_json_omits_env_values(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "mcp.json"
    path.write_text(
        json.dumps({"mcpServers": {"fs": {"command": "npx", "env": {"TOKEN": "secret"}}}}),
        encoding="utf-8",
    )
    code = main(["config", "--config", str(path), "--json"])
    out = capsys.readouterr().out
    assert code == 0
    assert '"env"' not in out
    assert "secret" not in out
    [config] = json.loads(out)["configs"]
    assert config["servers"][0]["env_keys"] == ["TOKEN"]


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


def test_duplicate_config_paths_are_read_once(capsys: pytest.CaptureFixture[str]) -> None:
    path = str(FIXTURES / "vscode.json")
    code, document = _run(capsys, ["config", "--config", path, "--config", path, "--json"])
    assert code == 0
    assert len(document["configs"]) == 1


def test_config_path_expands_tilde(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "mcp.json").write_text('{"mcpServers": {}}', encoding="utf-8")
    code, document = _run(capsys, ["config", "--config", "~/mcp.json", "--json"])
    assert code == 0
    assert document["configs"][0]["path"].startswith(str(tmp_path))


def test_bare_invocation_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2
    assert "usage:" in capsys.readouterr().out
