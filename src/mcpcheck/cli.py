from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from mcpcheck import __version__
from mcpcheck.config import (
    ConfigError,
    discover_configs,
    load_config,
    public_server,
)
from mcpcheck.probe import probe_all


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcpcheck",
        description="MCP server configuration probe",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"mcpcheck {__version__}",
    )
    commands = parser.add_subparsers(dest="command")
    config = commands.add_parser(
        "config", help="discover and validate MCP server configuration"
    )
    config.add_argument(
        "--config",
        action="append",
        dest="configs",
        type=Path,
        metavar="PATH",
        help="config file to read instead of discovery (repeatable)",
    )
    config.add_argument(
        "--json", action="store_true", dest="as_json", help="machine-readable output"
    )
    probe = commands.add_parser("probe", help="start servers and list their tools")
    probe.add_argument(
        "--config",
        action="append",
        dest="configs",
        type=Path,
        metavar="PATH",
        help="config file to read instead of discovery (repeatable)",
    )
    probe.add_argument(
        "--discover",
        action="store_true",
        help="use config discovery (the default when --config is absent)",
    )
    probe.add_argument(
        "--only",
        action="append",
        dest="only",
        metavar="NAME",
        help="probe only this server name (repeatable)",
    )
    probe.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        metavar="SECONDS",
        help="per-request timeout (default 5.0)",
    )
    probe.add_argument(
        "--concurrency",
        type=int,
        default=4,
        metavar="N",
        help="servers probed in parallel (default 4)",
    )
    probe.add_argument(
        "--json", action="store_true", dest="as_json", help="machine-readable output"
    )
    return parser


def _error_entry(exc: ConfigError, path: Path) -> dict[str, Any]:
    return {
        "path": str(exc.path if exc.path is not None else path),
        "key": exc.key,
        "message": exc.message,
    }


def _load_documents(
    paths: list[Path],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    seen: set[Path] = set()
    documents: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for path in paths:
        path = path.expanduser()
        identity = path.resolve()
        if identity in seen:
            continue
        seen.add(identity)
        try:
            documents.append(load_config(path))
        except ConfigError as exc:
            errors.append(_error_entry(exc, path))
    return documents, errors


def _print_human(document: dict[str, Any]) -> None:
    for cfg in document["configs"]:
        print(f"{cfg['path']} ({cfg['format']})")
        for server in cfg["servers"]:
            status = server["error"] or server["transport"]
            print(f"  {server['name']}: {status}")
    for err in document["errors"]:
        print(f"{err['path']}: {err['message']}", file=sys.stderr)


def _cmd_config(configs: list[Path] | None, as_json: bool) -> int:
    paths = configs if configs is not None else discover_configs()
    documents, errors = _load_documents(paths)
    public = [
        {**cfg, "servers": [public_server(server) for server in cfg["servers"]]}
        for cfg in documents
    ]
    output: dict[str, Any] = {"schema": 1, "configs": public, "errors": errors}
    if as_json:
        print(json.dumps(output, sort_keys=True, indent=2))
    else:
        _print_human(output)
    return 1 if errors else 0


def _print_probe_table(results: list[dict[str, Any]]) -> None:
    print(f"{'name':<20} {'status':<12} {'startup':>8} {'tools':>6}")
    for result in results:
        print(
            f"{result['name']:<20} {result['status']:<12} "
            f"{result['startup_ms']:>6}ms {len(result['tools']):>6}"
        )


def _cmd_probe(args: argparse.Namespace) -> int:
    paths = args.configs if args.configs is not None else discover_configs()
    documents, errors = _load_documents(paths)
    for err in errors:
        print(f"{err['path']}: {err['message']}", file=sys.stderr)
    servers = [server for cfg in documents for server in cfg["servers"]]
    if args.only:
        known = {server["name"] for server in servers}
        unknown = [name for name in args.only if name not in known]
        if unknown:
            print(f"unknown server: {', '.join(unknown)}", file=sys.stderr)
            return 2
        wanted = set(args.only)
        servers = [server for server in servers if server["name"] in wanted]
    results = probe_all(servers, timeout=args.timeout, concurrency=args.concurrency)
    if args.as_json:
        print(json.dumps({"schema": 1, "servers": results}, sort_keys=True, indent=2))
    else:
        _print_probe_table(results)
    failed = any(result["status"] in {"error", "timeout"} for result in results)
    return 1 if failed or errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "config":
        return _cmd_config(args.configs, args.as_json)
    if args.command == "probe":
        return _cmd_probe(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
