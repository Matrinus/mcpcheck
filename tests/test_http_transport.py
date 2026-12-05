"""HTTP transports in probe (Z10 table rows 1,3,4,5,6,7,8,9,10,12,14 plus SSE auth)."""

from __future__ import annotations

import importlib.util
import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from mcpcheck.cli import main
from mcpcheck.probe import probe_server

FIXTURE = Path(__file__).parent / "fixtures" / "servers" / "http_server.py"


def _fixture_module() -> Any:
    spec = importlib.util.spec_from_file_location("mcpcheck_http_fixture", FIXTURE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextmanager
def serve() -> Iterator[str]:
    """Run the fixture on an ephemeral port; zero external network."""
    server = _fixture_module().create_server()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def http_server(
    name: str, url: str, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    values = headers or {}
    return {
        "name": name,
        "transport": "http",
        "command": None,
        "url": url,
        "headers": values,
        "header_keys": sorted(values),
        "error": None,
    }


def sse_server(
    name: str, url: str, headers: dict[str, str] | None = None
) -> dict[str, Any]:
    values = headers or {}
    return {
        "name": name,
        "transport": "sse",
        "command": None,
        "url": url,
        "headers": values,
        "header_keys": sorted(values),
        "error": None,
    }


def write_config(tmp_path: Path, entries: dict[str, dict[str, Any]]) -> Path:
    path = tmp_path / "mcp.json"
    path.write_text(json.dumps({"mcpServers": entries}), encoding="utf-8")
    return path


def test_row1_streamable_json_responses() -> None:
    with serve() as base:
        result = probe_server(http_server("remote", f"{base}/mcp?mode=json"))
    assert result["status"] == "ok"
    assert result["error"] is None
    assert result["protocol_version"] == "2025-06-18"
    assert result["server_info"] == {"name": "fixture-http", "version": "1.0.0"}
    assert [tool["name"] for tool in result["tools"]] == ["echo", "add"]
    assert isinstance(result["startup_ms"], int)
    assert result["transport"] == "http"


def test_row3_paged_tools_are_merged() -> None:
    with serve() as base:
        result = probe_server(http_server("remote", f"{base}/mcp?mode=paged"))
    assert result["status"] == "ok"
    assert [tool["name"] for tool in result["tools"]] == ["echo", "beta", "gamma"]


def test_row4_session_id_is_sent_after_initialize() -> None:
    with serve() as base:
        result = probe_server(http_server("remote", f"{base}/mcp?mode=session"))
    assert result["status"] == "ok"
    assert [tool["name"] for tool in result["tools"]] == ["echo", "add"]


def test_row5_401_reports_status_without_the_secret() -> None:
    headers = {"Authorization": "Bearer supersecret"}
    with serve() as base:
        result = probe_server(
            http_server("remote", f"{base}/mcp?mode=fail401", headers), timeout=2.0
        )
    assert result["status"] == "error"
    assert "401" in (result["error"] or "")
    assert "supersecret" not in (result["error"] or "")
    assert "supersecret" not in json.dumps(result)


def test_row6_500_is_an_error_with_the_code() -> None:
    with serve() as base:
        result = probe_server(http_server("remote", f"{base}/mcp?mode=fail500"))
    assert result["status"] == "error"
    assert "500" in (result["error"] or "")


def test_row7_wrong_content_type_is_a_protocol_error() -> None:
    with serve() as base:
        result = probe_server(http_server("remote", f"{base}/mcp?mode=badtype"))
    assert result["status"] == "error"
    assert (result["error"] or "").startswith("protocol:")


def test_row8_slow_server_times_out_fast() -> None:
    started = time.monotonic()
    with serve() as base:
        result = probe_server(http_server("remote", f"{base}/mcp?mode=slow"), timeout=0.5)
    elapsed = time.monotonic() - started
    assert result["status"] == "timeout"
    assert (result["error"] or "").startswith("timeout:")
    assert elapsed < 2.0


def test_row9_307_redirect_preserves_the_request() -> None:
    with serve() as base:
        result = probe_server(http_server("remote", f"{base}/mcp?mode=redirect"))
    assert result["status"] == "ok"
    assert [tool["name"] for tool in result["tools"]] == ["echo", "add"]


def test_row12_probe_json_has_header_keys_not_headers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with serve() as base:
        config = write_config(
            tmp_path,
            {
                "remote": {
                    "url": f"{base}/mcp?mode=json",
                    "headers": {"Authorization": "Bearer supersecret"},
                }
            },
        )
        code = main(["probe", "--config", str(config), "--json"])
    out = capsys.readouterr().out
    document = json.loads(out)
    [server] = document["servers"]
    assert code == 0
    assert server["header_keys"] == ["Authorization"]
    assert "headers" not in server
    assert "supersecret" not in out


def test_row14_lock_and_verify_on_http_server(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with serve() as base:
        config = write_config(tmp_path, {"remote": {"url": f"{base}/mcp?mode=json"}})
        lock = tmp_path / "mcp.lock.json"
        assert main(["lock", "--config", str(config), "-o", str(lock)]) == 0
        written = json.loads(lock.read_text(encoding="utf-8"))
        assert written["servers"]["remote"]["transport"] == "http"
        assert set(written["servers"]["remote"]["tools"]) == {"echo", "add"}
        capsys.readouterr()
        assert main(["verify", "--config", str(config), "--lock", str(lock)]) == 0
        assert capsys.readouterr().out.strip() == "no changes"


def test_row10_legacy_sse_lists_tools() -> None:
    with serve() as base:
        result = probe_server(sse_server("legacy", f"{base}/sse?mode=legacy"))
    assert result["status"] == "ok"
    assert result["error"] is None
    assert result["transport"] == "sse"
    assert result["server_info"] == {"name": "fixture-http", "version": "1.0.0"}
    assert [tool["name"] for tool in result["tools"]] == ["echo", "add"]


def test_sse_authorization_reaches_get_and_post() -> None:
    headers = {"Authorization": "Bearer supersecret"}
    with serve() as base:
        url = f"{base}/sse?mode=auth"
        without = probe_server(sse_server("legacy", url), timeout=2.0)
        result = probe_server(sse_server("legacy", url, headers), timeout=2.0)
    assert without["status"] == "error"
    assert "401" in (without["error"] or "")
    assert "supersecret" not in json.dumps(without)
    assert result["status"] == "ok"
    assert [tool["name"] for tool in result["tools"]] == ["echo", "add"]


def test_sse_silent_server_times_out_fast() -> None:
    started = time.monotonic()
    with serve() as base:
        result = probe_server(sse_server("legacy", f"{base}/sse?mode=silent"), timeout=0.5)
    elapsed = time.monotonic() - started
    assert result["status"] == "timeout"
    assert (result["error"] or "").startswith("timeout:")
    assert elapsed < 2.0
