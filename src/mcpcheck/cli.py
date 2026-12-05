from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from mcpcheck import __version__
from mcpcheck.config import ConfigError, discover_configs, load_config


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
    return parser


def _error_entry(exc: ConfigError, path: Path) -> dict[str, Any]:
    return {
        "path": str(exc.path if exc.path is not None else path),
        "key": exc.key,
        "message": exc.message,
    }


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
    output: dict[str, Any] = {"schema": 1, "configs": documents, "errors": errors}
    if as_json:
        print(json.dumps(output, sort_keys=True, indent=2))
    else:
        _print_human(output)
    return 1 if errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "config":
        return _cmd_config(args.configs, args.as_json)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
