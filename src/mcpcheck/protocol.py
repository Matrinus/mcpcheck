"""Stdio JSON-RPC client for MCP servers (v0.1 transport contract)."""

from __future__ import annotations

import json
import os
import selectors
import signal
import time
from pathlib import Path
from subprocess import PIPE, Popen, TimeoutExpired
from typing import Any, NoReturn, Self

from mcpcheck import __version__

BUFFER_LIMIT = 8 * 1024 * 1024
STDERR_TAIL = 4 * 1024
PROTOCOL_VERSION = "2025-06-18"
READ_CHUNK = 65536
CLOSE_GRACE = 0.2


class TransportError(Exception):
    """Transport failure with a machine-readable kind."""

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


class Session:
    """One MCP server process speaking line-delimited JSON-RPC over stdio."""

    def __init__(
        self, command: list[str], env: dict[str, str], cwd: Path | None = None
    ) -> None:
        self.command = list(command)
        self.env = dict(env)
        self.cwd = cwd
        self.server_info: dict[str, Any] = {}
        self.protocol_version: str | None = None
        self.startup_ms: float = 0.0
        self.skipped_lines = 0
        self.stderr_tail = ""
        self._proc: Popen[str] | None = None
        self._selector: selectors.BaseSelector | None = None
        self._buffer = b""
        self._stderr = b""
        self._next_id = 1

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def start(self, timeout: float = 5.0) -> dict[str, Any]:
        if self._proc is not None:
            raise TransportError("protocol", "session already started")
        begun = time.monotonic()
        try:
            proc = Popen(
                self.command,
                stdin=PIPE,
                stdout=PIPE,
                stderr=PIPE,
                cwd=self.cwd,
                env={**os.environ, **self.env},
                start_new_session=True,
                text=True,
                bufsize=1,
            )
        except (OSError, ValueError) as exc:
            raise TransportError("spawn", str(exc)) from exc
        self._proc = proc
        assert proc.stdout is not None and proc.stderr is not None
        selector = selectors.DefaultSelector()
        selector.register(proc.stdout, selectors.EVENT_READ)
        selector.register(proc.stderr, selectors.EVENT_READ)
        self._selector = selector

        request_id = self._take_id()
        self._send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": "initialize",
                "params": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "mcpcheck", "version": __version__},
                },
            }
        )
        result = self._read_response(request_id, timeout, "initialize")
        self.startup_ms = (time.monotonic() - begun) * 1000.0
        info = result.get("serverInfo")
        self.server_info = info if isinstance(info, dict) else {}
        version = result.get("protocolVersion")
        self.protocol_version = version if isinstance(version, str) else None
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self.server_info

    def request(
        self, method: str, params: dict[str, Any] | None = None, timeout: float = 5.0
    ) -> dict[str, Any]:
        if self._proc is None:
            raise TransportError("protocol", "session not started")
        request_id = self._take_id()
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }
        if params is not None:
            payload["params"] = params
        self._send(payload)
        return self._read_response(request_id, timeout, method)

    def close(self) -> None:
        self._terminate()

    def _take_id(self) -> int:
        request_id = self._next_id
        self._next_id += 1
        return request_id

    def _send(self, payload: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None:
            raise TransportError("protocol", "session not started")
        line = json.dumps(payload, separators=(",", ":"))
        try:
            proc.stdin.write(line + "\n")
            proc.stdin.flush()
        except OSError as exc:
            self._write_failure(exc)

    def _write_failure(self, exc: OSError) -> NoReturn:
        detail = self._exit_detail()
        if not detail.startswith("server exited with code"):
            detail = f"cannot write to server: {exc}"
        self._fail("exit", detail)

    def _read_response(
        self, request_id: int, timeout: float, waiting_for: str
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            message = self._read_message(deadline, waiting_for)
            if "id" not in message:
                continue
            if message["id"] != request_id:
                self._fail(
                    "protocol",
                    f"unexpected id {message['id']!r} while waiting for {waiting_for}",
                )
            if "error" in message:
                error = message["error"]
                text = error.get("message") if isinstance(error, dict) else None
                self._fail("protocol", f"{waiting_for} failed: {text or error}")
            if "result" not in message:
                self._fail("protocol", f"{waiting_for} response has no result")
            result = message["result"]
            if not isinstance(result, dict):
                self._fail("protocol", f"{waiting_for} returned non-object result")
            return result

    def _read_message(self, deadline: float, waiting_for: str) -> dict[str, Any]:
        while True:
            message = self._take_line()
            if message is not None:
                return message
            if len(self._buffer) > BUFFER_LIMIT:
                self._fail("protocol", "buffer limit")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._fail("timeout", f"timeout waiting for {waiting_for}")
            selector = self._selector
            proc = self._proc
            if selector is None or proc is None or proc.stdout is None:
                raise TransportError("protocol", "session not started")
            stdout_fd = proc.stdout.fileno()
            for key, _ in selector.select(remaining):
                if key.fd == stdout_fd:
                    self._read_stdout(stdout_fd)
                else:
                    self._read_stderr(key.fd)

    def _take_line(self) -> dict[str, Any] | None:
        while True:
            newline = self._buffer.find(b"\n")
            if newline < 0:
                return None
            raw = self._buffer[:newline]
            self._buffer = self._buffer[newline + 1 :]
            text = raw.decode("utf-8", errors="replace").strip()
            if not text:
                continue
            try:
                message = json.loads(text)
            except json.JSONDecodeError:
                self.skipped_lines += 1
                continue
            if not isinstance(message, dict):
                self.skipped_lines += 1
                continue
            return message

    def _read_stdout(self, fd: int) -> None:
        chunk = os.read(fd, READ_CHUNK)
        if not chunk:
            self._fail("exit", self._exit_detail())
        self._buffer += chunk

    def _read_stderr(self, fd: int) -> None:
        chunk = os.read(fd, READ_CHUNK)
        if not chunk:
            self._unregister_stderr()
            return
        self._stderr = (self._stderr + chunk)[-STDERR_TAIL:]
        self.stderr_tail = self._stderr.decode("utf-8", errors="replace")

    def _unregister_stderr(self) -> None:
        proc = self._proc
        selector = self._selector
        if proc is None or proc.stderr is None or selector is None:
            return
        try:
            selector.unregister(proc.stderr)
        except (KeyError, ValueError):
            pass

    def _exit_detail(self) -> str:
        proc = self._proc
        if proc is None:
            return "server closed stdout"
        try:
            code = proc.wait(timeout=2.0)
        except TimeoutExpired:
            return "server closed stdout"
        return f"server exited with code {code}"

    def _fail(self, kind: str, detail: str) -> NoReturn:
        self._terminate()
        raise self._error(kind, detail)

    def _error(self, kind: str, detail: str) -> TransportError:
        tail = self.stderr_tail.strip()
        if tail:
            detail = f"{detail} (stderr: {tail})"
        return TransportError(kind, detail)

    def _terminate(self) -> None:
        proc = self._proc
        if proc is None:
            return
        self._proc = None
        selector, self._selector = self._selector, None
        if proc.stdin is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
        try:
            proc.wait(timeout=CLOSE_GRACE)
        except TimeoutExpired:
            pass
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
        proc.wait()
        self._collect_stderr(proc)
        if selector is not None:
            selector.close()
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass

    def _collect_stderr(self, proc: Popen[str]) -> None:
        if proc.stderr is None:
            return
        fd = proc.stderr.fileno()
        try:
            os.set_blocking(fd, False)
        except OSError:
            return
        while True:
            try:
                chunk = os.read(fd, READ_CHUNK)
            except BlockingIOError:
                break
            except OSError:
                break
            if not chunk:
                break
            self._stderr = (self._stderr + chunk)[-STDERR_TAIL:]
        self.stderr_tail = self._stderr.decode("utf-8", errors="replace")
