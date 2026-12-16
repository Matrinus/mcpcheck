from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from mcpcheck import __version__, doctor, sarif
from mcpcheck.config import (
    discover_configs,
    load_documents,
    public_server,
    servers_from,
)
from mcpcheck.lockfile import (
    FAIL_ON_CHOICES,
    LockError,
    build_lock,
    diff_locks,
    failed_servers,
    fails_policy,
    format_changes,
    parse_lock,
    render_lock,
    skipped_servers,
    summarize,
)
from mcpcheck.policy import (
    PolicyError,
    filter_changes,
    filter_findings,
    load_policy,
)
from mcpcheck.probe import probe_all, public_result
from mcpcheck.serve import Server, run_stdio

WATCH_MIN_INTERVAL = 0.05


def _add_timeout(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        metavar="SECONDS",
        help="per-request timeout (default 5.0)",
    )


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
    _add_timeout(probe)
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
    lock = commands.add_parser("lock", help="probe servers and write mcp.lock.json")
    lock.add_argument(
        "--config",
        action="append",
        dest="configs",
        type=Path,
        metavar="PATH",
        help="config file to read instead of discovery (repeatable)",
    )
    lock.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("mcp.lock.json"),
        metavar="PATH",
        help="lockfile to write (default mcp.lock.json)",
    )
    lock.add_argument(
        "--concurrency",
        type=int,
        default=4,
        metavar="N",
        help="servers probed in parallel (default 4)",
    )
    lock.add_argument(
        "--allow-partial",
        action="store_true",
        help="write the lock even when some servers failed",
    )
    _add_timeout(lock)
    verify = commands.add_parser("verify", help="compare live tools with the lockfile")
    verify.add_argument(
        "--config",
        action="append",
        dest="configs",
        type=Path,
        metavar="PATH",
        help="config file to read instead of discovery (repeatable)",
    )
    verify.add_argument(
        "--lock",
        type=Path,
        default=Path("mcp.lock.json"),
        metavar="PATH",
        help="lockfile to verify against (default mcp.lock.json)",
    )
    verify.add_argument(
        "--fail-on",
        choices=FAIL_ON_CHOICES,
        default="any",
        help="which changes make the command fail (default any)",
    )
    verify.add_argument(
        "--policy",
        type=Path,
        metavar="PATH",
        help="policy.toml with changes the team accepts",
    )
    verify.add_argument(
        "--watch",
        action="store_true",
        help="re-verify whenever the config or the lockfile changes",
    )
    verify.add_argument(
        "--interval",
        type=float,
        default=1.0,
        metavar="SECONDS",
        help=f"watch poll interval (default 1.0, minimum {WATCH_MIN_INTERVAL})",
    )
    verify.add_argument(
        "--runs",
        type=int,
        default=None,
        metavar="N",
        help="with --watch, verify N times and exit",
    )
    verify.add_argument(
        "--json", action="store_true", dest="as_json", help="machine-readable output"
    )
    _add_timeout(verify)
    doctor = commands.add_parser("doctor", help="aggregate findings and security hints")
    doctor.add_argument(
        "--config",
        action="append",
        dest="configs",
        type=Path,
        metavar="PATH",
        help="config file to read instead of discovery (repeatable)",
    )
    doctor.add_argument(
        "--discover",
        action="store_true",
        help="use config discovery (the default when --config is absent)",
    )
    doctor.add_argument(
        "--security",
        action="store_true",
        help="add heuristic DOC006/DOC007 findings",
    )
    doctor.add_argument(
        "--strict", action="store_true", help="exit 1 on warnings as well as errors"
    )
    doctor.add_argument(
        "--slow-ms",
        type=int,
        default=1000,
        metavar="MS",
        help="startup slower than this is a DOC004 warning (default 1000)",
    )
    doctor.add_argument(
        "--concurrency",
        type=int,
        default=4,
        metavar="N",
        help="servers probed in parallel (default 4)",
    )
    _add_timeout(doctor)
    doctor.add_argument(
        "--policy",
        type=Path,
        metavar="PATH",
        help="policy.toml with findings the team accepts",
    )
    doctor.add_argument(
        "--format",
        choices=("text", "sarif"),
        default="text",
        help="output format (default text)",
    )
    doctor.add_argument(
        "--json", action="store_true", dest="as_json", help="machine-readable output"
    )
    serve = commands.add_parser("serve", help="run mcpcheck as an MCP server over stdio")
    serve.add_argument(
        "--config",
        action="append",
        dest="configs",
        type=Path,
        metavar="PATH",
        help="config file to read instead of discovery (repeatable)",
    )
    _add_timeout(serve)
    serve.add_argument(
        "--max-items",
        type=int,
        default=20,
        metavar="N",
        help="changes/findings per tool response, clamped to 1-100 (default 20)",
    )
    compare = commands.add_parser("compare", help="diff two lockfiles from two machines")
    compare.add_argument(
        "left",
        type=Path,
        metavar="LEFT",
        help="lockfile of the first machine (the baseline)",
    )
    compare.add_argument(
        "right",
        type=Path,
        metavar="RIGHT",
        help="lockfile of the second machine (compared against LEFT)",
    )
    compare.add_argument(
        "--json", action="store_true", dest="as_json", help="machine-readable output"
    )
    return parser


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
    documents, errors = load_documents(paths)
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
    servers, errors = servers_from(args.configs)
    for err in errors:
        print(f"{err['path']}: {err['message']}", file=sys.stderr)
    if args.only:
        known = {server["name"] for server in servers}
        unknown = [name for name in args.only if name not in known]
        if unknown:
            print(f"unknown server: {', '.join(unknown)}", file=sys.stderr)
            return 2
        wanted = set(args.only)
        servers = [server for server in servers if server["name"] in wanted]
    results = probe_all(servers, timeout=args.timeout, concurrency=args.concurrency)
    public = [public_result(result) for result in results]
    if args.as_json:
        print(json.dumps({"schema": 1, "servers": public}, sort_keys=True, indent=2))
    else:
        _print_probe_table(public)
    failed = any(result["status"] in {"error", "timeout"} for result in results)
    return 1 if failed or errors else 0


def _cmd_lock(args: argparse.Namespace) -> int:
    servers, errors = servers_from(args.configs)
    for err in errors:
        print(f"{err['path']}: {err['message']}", file=sys.stderr)
    if errors:
        return 2
    results = probe_all(servers, timeout=args.timeout, concurrency=args.concurrency)
    for name in skipped_servers(results):
        print(f"skipped {name}", file=sys.stderr)
    failed = failed_servers(results)
    if failed and not args.allow_partial:
        print(f"failed servers: {', '.join(failed)}", file=sys.stderr)
        return 3
    args.output.write_text(render_lock(build_lock(results)), encoding="utf-8")
    print(f"wrote {args.output}")
    return 0


def _signature(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def _watch_poll(
    watched: list[Path],
    signatures: dict[Path, tuple[int, int] | None],
    configs: list[Path],
    interval: float,
) -> bool:
    """Sleep once and report whether any watched file changed; update signatures."""
    time.sleep(interval)
    changed = False
    for path in watched:
        signature = _signature(path)
        previous = signatures[path]
        if signature == previous:
            continue
        signatures[path] = signature
        if signature is None:
            # A missing file is not something to verify; wait for it to come back.
            if previous is not None and path in configs:
                print(f"config disappeared: {path}", flush=True)
            continue
        changed = True
    return changed


def _watch(args: argparse.Namespace) -> int:
    configs = [
        path.expanduser()
        for path in (args.configs if args.configs is not None else discover_configs())
    ]
    locked = args.lock.expanduser()
    watched = list(dict.fromkeys([*configs, locked]))
    signatures = {path: _signature(path) for path in watched}
    remaining = args.runs
    try:
        while True:
            print(f"[{time.strftime('%H:%M:%S')}] verifying ...", flush=True)
            code = _verify_once(args)
            sys.stdout.flush()
            if remaining is not None:
                remaining -= 1
                if remaining <= 0:
                    return code
            while not _watch_poll(watched, signatures, configs, args.interval):
                pass
    except KeyboardInterrupt:
        return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    if args.watch and args.as_json:
        print("--watch and --json are mutually exclusive", file=sys.stderr)
        return 2
    if args.interval < WATCH_MIN_INTERVAL:
        print(f"--interval must be at least {WATCH_MIN_INTERVAL}", file=sys.stderr)
        return 2
    if args.runs is not None and not args.watch:
        print("--runs requires --watch", file=sys.stderr)
        return 2
    if args.runs is not None and args.runs < 1:
        print("--runs must be at least 1", file=sys.stderr)
        return 2
    if not args.watch:
        return _verify_once(args)
    return _watch(args)


def _verify_once(args: argparse.Namespace) -> int:
    policy = None
    if args.policy is not None:
        try:
            policy = load_policy(args.policy)
        except PolicyError as exc:
            print(f"policy: {exc}", file=sys.stderr)
            return 2
    if not args.lock.is_file():
        print('run "mcpcheck lock" first', file=sys.stderr)
        return 2
    try:
        lock = parse_lock(args.lock.read_text(encoding="utf-8"))
    except (OSError, LockError) as exc:
        print(f"{args.lock}: {exc}", file=sys.stderr)
        return 2
    servers, errors = servers_from(args.configs)
    for err in errors:
        print(f"{err['path']}: {err['message']}", file=sys.stderr)
    if errors:
        return 2
    results = probe_all(servers, timeout=args.timeout)
    for name in skipped_servers(results):
        print(f"skipped {name}", file=sys.stderr)
    failed = failed_servers(results)
    if failed:
        print(f"failed servers: {', '.join(failed)}", file=sys.stderr)
        if args.as_json:
            output = {
                "schema": 1,
                "changes": [],
                "summary": {"added": 0, "removed": 0, "changed": 0},
                "errors": [f"server did not respond: {name}" for name in failed],
            }
            print(json.dumps(output, sort_keys=True, indent=2))
        return 3
    changes = diff_locks(
        lock,
        build_lock(results),
        skip=frozenset(skipped_servers(results)),
    )
    ignored = 0
    if policy is not None:
        changes, ignored = filter_changes(changes, policy)
    summary = summarize(changes)
    if args.as_json:
        output: dict[str, Any] = {
            "schema": 1,
            "changes": changes,
            "summary": summary,
            "errors": [],
        }
        if policy is not None:
            output["ignored"] = ignored
        print(json.dumps(output, sort_keys=True, indent=2))
    else:
        for line in format_changes(changes):
            print(line)
        if changes:
            print(
                f"{summary['added']} added, {summary['removed']} removed, "
                f"{summary['changed']} changed"
            )
        else:
            print("no changes")
        if ignored:
            print(f"{ignored} changes ignored by policy")
    return 1 if fails_policy(changes, args.fail_on) else 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    if args.format == "sarif" and args.as_json:
        print("--format sarif and --json are mutually exclusive", file=sys.stderr)
        return 2
    policy = None
    if args.policy is not None:
        try:
            policy = load_policy(args.policy)
        except PolicyError as exc:
            print(f"policy: {exc}", file=sys.stderr)
            return 2
    servers, errors = servers_from(args.configs)
    for err in errors:
        print(f"{err['path']}: {err['message']}", file=sys.stderr)
    results = probe_all(servers, timeout=args.timeout, concurrency=args.concurrency)
    findings = doctor.build_findings(
        servers, results, errors, security=args.security, slow_ms=args.slow_ms
    )
    ignored = 0
    if policy is not None:
        findings, ignored, messages = filter_findings(findings, policy)
        for message in messages:
            print(message, file=sys.stderr)
    summary = doctor.summarize(findings)
    if args.format == "sarif":
        document = sarif.build_document(findings)
        print(json.dumps(document, sort_keys=True, indent=2))
    elif args.as_json:
        output: dict[str, Any] = {
            "schema": 1,
            "findings": findings,
            "summary": summary,
        }
        if policy is not None:
            output["ignored"] = ignored
        print(json.dumps(output, sort_keys=True, indent=2))
    elif findings:
        for line in doctor.format_findings(findings):
            print(line)
        print(
            f"{summary['error']} errors, {summary['warn']} warnings, {summary['info']} info"
        )
    else:
        print("no findings")
    return 1 if doctor.fails(findings, strict=args.strict) else 0


def _cmd_compare(args: argparse.Namespace) -> int:
    locks: dict[str, dict[str, Any]] = {}
    for side, path in (("left", args.left), ("right", args.right)):
        try:
            locks[side] = parse_lock(path.read_text(encoding="utf-8"))
        except (OSError, LockError) as exc:
            print(f"{path}: {exc}", file=sys.stderr)
            return 2
    changes = diff_locks(locks["left"], locks["right"])
    summary = summarize(changes)
    if args.as_json:
        output: dict[str, Any] = {
            "schema": 1,
            "changes": changes,
            "summary": summary,
            "left": str(args.left),
            "right": str(args.right),
        }
        print(json.dumps(output, sort_keys=True, indent=2))
    else:
        for line in format_changes(changes):
            print(line)
        if changes:
            print(
                f"{summary['added']} added, {summary['removed']} removed, "
                f"{summary['changed']} changed"
            )
        else:
            print("no changes")
    return 1 if changes else 0


def _cmd_serve(args: argparse.Namespace) -> int:
    server = Server(args.configs, timeout=args.timeout, max_items=args.max_items)
    return run_stdio(server)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "config":
        return _cmd_config(args.configs, args.as_json)
    if args.command == "probe":
        return _cmd_probe(args)
    if args.command == "lock":
        return _cmd_lock(args)
    if args.command == "verify":
        return _cmd_verify(args)
    if args.command == "doctor":
        return _cmd_doctor(args)
    if args.command == "compare":
        return _cmd_compare(args)
    if args.command == "serve":
        return _cmd_serve(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
