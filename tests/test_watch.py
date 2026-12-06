"""Tests for `mcpcheck verify --watch` (Z14 table)."""

from __future__ import annotations

import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Self

import pytest

from mcpcheck.cli import main

SERVERS = Path(__file__).parent / "fixtures" / "servers"
VERIFYING = re.compile(r"^\[\d{2}:\d{2}:\d{2}\] verifying \.\.\.$")


def _server(fixture: str, *modes: str) -> dict[str, Any]:
    return {
        "command": sys.executable,
        "args": [str(SERVERS / f"{fixture}.py"), *modes],
    }


def _config_text(entries: dict[str, dict[str, Any]]) -> str:
    return json.dumps({"mcpServers": entries}, indent=2)


def _atomic_write(path: Path, text: str) -> None:
    """Replace the file in one rename so the watcher never sees a partial write."""
    replacement = path.with_name(path.name + ".tmp")
    replacement.write_text(text, encoding="utf-8")
    os.replace(replacement, path)


def _write_config(path: Path, entries: dict[str, dict[str, Any]]) -> Path:
    _atomic_write(path, _config_text(entries))
    return path


def _make_lock(config: Path, output: Path) -> Path:
    assert main(["lock", "--config", str(config), "-o", str(output)]) == 0
    return output


class _Process:
    """Run the CLI as a subprocess and read its stdout lines as they appear."""

    def __init__(self, *args: str, cwd: Path) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "mcpcheck.cli", *args],
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )
        self.lines: list[str] = []
        self.stderr_lines: list[str] = []
        self._queue: queue.Queue[str | None] = queue.Queue()
        threading.Thread(target=self._pump_stdout, daemon=True).start()
        threading.Thread(target=self._pump_stderr, daemon=True).start()

    def _pump_stdout(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.append(line.rstrip("\n"))
            self._queue.put(line.rstrip("\n"))
        self._queue.put(None)

    def _pump_stderr(self) -> None:
        assert self.proc.stderr is not None
        for line in self.proc.stderr:
            self.stderr_lines.append(line)

    def read_until(self, needle: str, timeout: float = 10.0) -> str:
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(
                    f"timed out waiting for {needle!r}; got {self.lines!r}"
                )
            try:
                line = self._queue.get(timeout=remaining)
            except queue.Empty:
                raise AssertionError(
                    f"timed out waiting for {needle!r}; got {self.lines!r}"
                ) from None
            if line is None:
                raise AssertionError(
                    f"process exited before {needle!r}; got {self.lines!r}"
                )
            if needle in line:
                return line

    def finish(self, timeout: float = 15.0) -> int:
        code = self.proc.wait(timeout=timeout)
        time.sleep(0.05)  # let the stderr pump drain before the assertions
        return code

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=10)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def test_runs_1_verifies_once_and_exits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path / "mcp.json", {"fs": _server("ok")})
    lock = _make_lock(config, tmp_path / "mcp.lock.json")
    capsys.readouterr()
    code = main(
        [
            "verify",
            "--config",
            str(config),
            "--lock",
            str(lock),
            "--watch",
            "--runs",
            "1",
            "--interval",
            "0.05",
        ]
    )
    out = capsys.readouterr().out.splitlines()
    assert code == 0
    assert VERIFYING.match(out[0])
    assert out[1:] == ["no changes"]


def test_second_run_after_config_change(tmp_path: Path) -> None:
    config = _write_config(tmp_path / "mcp.json", {"fs": _server("ok")})
    lock = _make_lock(config, tmp_path / "mcp.lock.json")
    with _Process(
        "verify",
        "--config",
        str(config),
        "--lock",
        str(lock),
        "--watch",
        "--runs",
        "2",
        "--interval",
        "0.05",
        cwd=tmp_path,
    ) as run:
        run.read_until("verifying")
        run.read_until("no changes")
        _write_config(config, {"fs": _server("ok", "schema-v2")})
        run.read_until("verifying")
        run.read_until("~ fs.echo")
        run.read_until("1 changed")
        assert run.finish() == 1


def test_lockfile_change_triggers_a_run(tmp_path: Path) -> None:
    config = _write_config(tmp_path / "mcp.json", {"fs": _server("ok")})
    lock = _make_lock(config, tmp_path / "mcp.lock.json")
    with _Process(
        "verify",
        "--config",
        str(config),
        "--lock",
        str(lock),
        "--watch",
        "--runs",
        "2",
        "--interval",
        "0.05",
        cwd=tmp_path,
    ) as run:
        run.read_until("verifying")
        run.read_until("no changes")
        _atomic_write(lock, lock.read_text(encoding="utf-8"))
        run.read_until("verifying")
        run.read_until("no changes")
        assert run.finish() == 0
    assert sum(line == "no changes" for line in run.lines) == 2


def test_disappeared_config_is_reported_then_watched(tmp_path: Path) -> None:
    config = _write_config(tmp_path / "mcp.json", {"fs": _server("ok")})
    lock = _make_lock(config, tmp_path / "mcp.lock.json")
    text = config.read_text(encoding="utf-8")
    with _Process(
        "verify",
        "--config",
        str(config),
        "--lock",
        str(lock),
        "--watch",
        "--runs",
        "2",
        "--interval",
        "0.05",
        cwd=tmp_path,
    ) as run:
        run.read_until("verifying")
        run.read_until("no changes")
        config.unlink()
        run.read_until(f"config disappeared: {config}")
        _atomic_write(config, text)
        run.read_until("verifying")
        run.read_until("no changes")
        assert run.finish() == 0


def test_runs_0_is_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    config = _write_config(tmp_path / "mcp.json", {"fs": _server("ok")})
    code = main(["verify", "--config", str(config), "--watch", "--runs", "0"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "--runs" in captured.err


def test_interval_below_minimum_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path / "mcp.json", {"fs": _server("ok")})
    code = main(["verify", "--config", str(config), "--watch", "--interval", "0.01"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "--interval" in captured.err


def test_watch_with_json_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = _write_config(tmp_path / "mcp.json", {"fs": _server("ok")})
    code = main(["verify", "--config", str(config), "--watch", "--json"])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""


def test_sigint_exits_zero_without_traceback(tmp_path: Path) -> None:
    config = _write_config(tmp_path / "mcp.json", {"fs": _server("ok")})
    lock = _make_lock(config, tmp_path / "mcp.lock.json")
    with _Process(
        "verify",
        "--config",
        str(config),
        "--lock",
        str(lock),
        "--watch",
        "--interval",
        "0.05",
        cwd=tmp_path,
    ) as run:
        run.read_until("verifying")
        run.read_until("no changes")
        run.proc.send_signal(signal.SIGINT)
        assert run.finish() == 0
    assert not any("Traceback" in line for line in run.stderr_lines)


def test_runs_without_watch_is_rejected(tmp_path: Path) -> None:
    """`--runs` only means something inside the watch loop."""
    config = _write_config(tmp_path / "mcp.json", {"fs": _server("ok")})
    lock = _make_lock(config, tmp_path / "mcp.lock.json")
    code = main(["verify", "--config", str(config), "--lock", str(lock), "--runs", "2"])
    assert code == 2
