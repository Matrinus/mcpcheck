"""Tests for `mcpcheck lock` and `mcpcheck verify` (Z5 tables)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from mcpcheck.cli import main

SERVERS = Path(__file__).parent / "fixtures" / "servers"
GOLDEN = Path(__file__).parent / "golden" / "mcp.lock.json"


def _server(fixture: str, *modes: str) -> dict[str, Any]:
    return {
        "command": sys.executable,
        "args": [str(SERVERS / f"{fixture}.py"), *modes],
    }


def _write_config(tmp_path: Path, entries: dict[str, dict[str, Any]]) -> Path:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": entries}), encoding="utf-8")
    return path


def _lock(
    tmp_path: Path,
    config: Path,
    *extra: str,
    name: str = "mcp.lock.json",
) -> Path:
    output = tmp_path / name
    code = main(["lock", "--config", str(config), "-o", str(output), *extra])
    assert code == 0
    return output


def test_lock_matches_golden(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    output = _lock(tmp_path, config)
    assert output.read_bytes() == GOLDEN.read_bytes()
    assert "wrote" in capsys.readouterr().out


def test_lock_is_byte_identical_across_runs(tmp_path: Path) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok"), "paged": _server("paged")})
    first = _lock(tmp_path, config, "--concurrency", "4", name="one.json")
    second = _lock(tmp_path, config, "--concurrency", "4", name="two.json")
    assert first.read_bytes() == second.read_bytes()


def test_lock_does_not_write_when_a_server_failed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok"), "bomb": _server("crash")})
    output = tmp_path / "mcp.lock.json"
    code = main(["lock", "--config", str(config), "-o", str(output)])
    assert code == 3
    assert not output.exists()
    assert "failed servers: bomb" in capsys.readouterr().err


def test_lock_allow_partial_writes_working_servers(tmp_path: Path) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok"), "bomb": _server("crash")})
    output = _lock(tmp_path, config, "--allow-partial")
    [server] = json.loads(output.read_text(encoding="utf-8"))["servers"]
    assert server == "fs"


def test_lock_skips_unsupported_transport(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"remote": {"url": "https://example.com/mcp"}})
    output = _lock(tmp_path, config)
    assert json.loads(output.read_text(encoding="utf-8"))["servers"] == {}
    assert "skipped remote" in capsys.readouterr().err


def test_verify_without_changes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    lock = _lock(tmp_path, config)
    capsys.readouterr()
    code = main(["verify", "--config", str(config), "--lock", str(lock)])
    assert code == 0
    assert capsys.readouterr().out.strip() == "no changes"


def test_verify_detects_changed_schema(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    lock = _lock(tmp_path, config)
    changed = _write_config(tmp_path, {"fs": _server("ok", "schema-v2")})
    code = main(["verify", "--config", str(changed), "--lock", str(lock)])
    out = capsys.readouterr().out
    assert code == 1
    assert "~ fs.echo" in out
    assert "0 added, 0 removed, 1 changed" in out


def test_verify_detects_description_only_change(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    lock = _lock(tmp_path, config)
    changed = _write_config(tmp_path, {"fs": _server("ok", "desc-v2")})
    code = main(["verify", "--config", str(changed), "--lock", str(lock)])
    out = capsys.readouterr().out
    assert code == 1
    assert "~ fs.echo" in out


def test_verify_reports_added_tool(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok", "single")})
    lock = _lock(tmp_path, config)
    grown = _write_config(tmp_path, {"fs": _server("ok")})
    code = main(["verify", "--config", str(grown), "--lock", str(lock)])
    out = capsys.readouterr().out
    assert code == 1
    assert "+ fs.add" in out


def test_fail_on_added_ignores_removed_tool(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    lock = _lock(tmp_path, config)
    shrunk = _write_config(tmp_path, {"fs": _server("ok", "single")})
    code = main(
        [
            "verify",
            "--config",
            str(shrunk),
            "--lock",
            str(lock),
            "--fail-on",
            "added",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "- fs.add" in out
    assert "1 removed" in out


def test_verify_missing_lock_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    code = main(
        ["verify", "--config", str(config), "--lock", str(tmp_path / "absent.json")]
    )
    assert code == 2
    assert 'run "mcpcheck lock" first' in capsys.readouterr().err


def test_verify_invalid_lock_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("ok")})
    broken = tmp_path / "broken.json"
    broken.write_text("{}", encoding="utf-8")
    code = main(["verify", "--config", str(config), "--lock", str(broken)])
    assert code == 2
    assert "invalid lockfile" in capsys.readouterr().err


def test_verify_timed_out_server_is_exit_3_with_empty_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path, {"fs": _server("slow")})
    code = main(["verify", "--config", str(config), "--lock", str(GOLDEN), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 3
    assert document["changes"] == []
    assert document["summary"] == {"added": 0, "removed": 0, "changed": 0}
    assert document["errors"]


def test_verify_reports_server_added_and_removed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = _write_config(tmp_path, {"fs": _server("ok")})
    base_lock = _lock(tmp_path, base, name="base.json")
    capsys.readouterr()
    grown = _write_config(tmp_path, {"fs": _server("ok"), "dup": _server("dup")})
    code = main(["verify", "--config", str(grown), "--lock", str(base_lock), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 1
    assert document["changes"] == [{"kind": "server_added", "server": "dup", "tool": None}]
    assert document["summary"] == {"added": 1, "removed": 0, "changed": 0}
    assert document["errors"] == []

    grown_lock = _lock(tmp_path, grown, name="grown.json")
    capsys.readouterr()
    shrunk = _write_config(tmp_path, {"fs": _server("ok")})
    code = main(["verify", "--config", str(shrunk), "--lock", str(grown_lock), "--json"])
    document = json.loads(capsys.readouterr().out)
    assert code == 1
    assert document["changes"] == [
        {"kind": "server_removed", "server": "dup", "tool": None}
    ]
    assert document["summary"] == {"added": 0, "removed": 1, "changed": 0}


def test_lock_and_verify_accept_timeout_flag(tmp_path: Path) -> None:
    """--timeout must be accepted by lock and verify, not only by probe."""
    config = _write_config(tmp_path, {"fs": _server("ok")})
    lock = _lock(tmp_path, config, "--timeout", "2.0")
    assert (
        main(["verify", "--config", str(config), "--lock", str(lock), "--timeout", "2.0"])
        == 0
    )


def test_verify_times_out_with_short_timeout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A server that answers after 3 s must fail with exit 3 when --timeout is 1 s."""
    config = _write_config(tmp_path, {"slow": _server("slow")})
    lock = tmp_path / "mcp.lock.json"
    lock.write_text(json.dumps({"lockfile_version": 1, "servers": {}}), encoding="utf-8")
    code = main(
        [
            "verify",
            "--config",
            str(config),
            "--lock",
            str(lock),
            "--timeout",
            "1.0",
            "--json",
        ]
    )
    document = json.loads(capsys.readouterr().out)
    assert code == 3
    assert document["summary"] == {"added": 0, "removed": 0, "changed": 0}
    assert document["errors"] == ["server did not respond: slow"]
