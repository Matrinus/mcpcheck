# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.7.0] - 2026-12-16

### Added

- `mcpcheck compare LEFT.lock.json RIGHT.lock.json` diffs two lockfiles from two machines,
  oriented left → right: `+` for what only the right lock has, `-` for what only the left
  one has, `~` for a tool whose schema or description hash differs. Exit 0 when the locks
  match, 1 when they differ, 2 for a missing, unreadable or invalid lockfile.
- `compare --json` prints one byte-stable document (`schema`, `changes`, `summary`,
  `left`, `right`) with sorted keys and no timestamps, like the other reporting commands.

## [0.6.0] - 2026-12-06

### Added

- `mcpcheck verify --watch` re-runs the check whenever the config or the lockfile changes
  (`--interval`, default 1 s, minimum 0.05); `--runs N` exits after N passes. Each pass is
  announced with `[HH:MM:SS] verifying ...`, a missing config prints one
  `config disappeared: <path>` line and is watched for its return, and Ctrl-C exits 0.

## [0.5.0] - 2026-12-06

### Added

- `--policy policy.toml` for `verify` and `doctor`: accept known schema changes
  (`ignore_servers`, `ignore_tools` as `"server.tool"`) and known findings
  (`"ID"` or `"ID@server"`). Ignored items are dropped from the report and the
  exit code and counted in a new `ignored` JSON field; the text summary gains
  `N changes ignored by policy`. `error` findings cannot be silenced — the entry
  is ignored, the finding stays and a line is printed on stderr.
- `policy.toml` is validated with stdlib `tomllib`: unknown keys, a version other
  than `1`, non-string lists, `ignore_tools` entries without a dot, a missing
  file and broken TOML are exit 2 with nothing on stdout.

## [0.4.0] - 2026-12-06

### Added

- `mcpcheck doctor --format sarif` exports findings as a SARIF 2.1.0 document for
  GitHub code scanning: one rule per `DOC` id in first-occurrence order, a
  fingerprint per finding, and no header or env values in the output.

## [0.3.1] - 2026-12-05

### Added

- A `.pre-commit-hooks.yaml` so `mcpcheck-verify` can be added to `.pre-commit-config.yaml`;
  the hook runs `mcpcheck verify` against `.mcp.json` and `mcp.lock.json` in the repo root.

### Changed

- Legacy SSE servers are detected from a `/sse` URL even when the config has no `type` field.

## [0.3.0] - 2026-12-05

### Added

- Streamable HTTP transport for remote servers: JSON and `text/event-stream` responses,
  `Mcp-Session-Id` handling, `MCP-Protocol-Version` on follow-up requests, up to three redirects
  and per-request deadlines. `probe`, `lock`, `verify` and `doctor` all work with remote servers.
- Legacy SSE transport (`GET /sse` + `event: endpoint` + POST to the advertised endpoint).
- Static `headers` in configs, with `${VAR}` expansion; JSON output exposes `header_keys` only,
  and header values are redacted from error messages.

### Changed

- `doctor` DOC008 no longer claims HTTP is unsupported; it now flags legacy SSE as deprecated.

## [0.2.0] - 2026-12-05

### Added

- `mcpcheck serve` — mcpcheck is itself an MCP server over stdio (JSON-RPC 2.0,
  one message per line, stdout carries protocol only) exposing exactly two
  tools, `verify` and `doctor`. Requests are handled sequentially and a failed
  tool does not stop the server.
- Protocol versions `2024-11-05`, `2025-03-26` and `2025-06-18` are echoed when
  requested; anything else answers `2025-06-18`. Unknown methods are `-32601`,
  unparsable lines `-32700`, invalid params `-32602`.
- Limits: `--max-items` (default 20, clamped 1–100) and a per-call `timeout`
  (clamped 0.5–30 s); tool text is capped at 8192 bytes with
  `"truncated": true` when lists are cut.
- Tools accept only `config` paths (`.json`/`.toml`), `lock`, `fail_on`,
  `security` and `timeout`; `command`, `args` and `env` are rejected, so nothing
  from the client is executed, and env values never appear in a result.
- `docs/mcp-server.md` with the protocol, tools, examples, limits and errors.
- `server.json` for the MCP registry (`io.github.Matrinus/mcpcheck`).

### Changed

- Version 0.2.0; the README announces the server and carries the `mcp-name`
  line used for PyPI ownership verification.

## [0.1.0] - 2026-12-05

Published on PyPI as `mcpcheck-cli` (`mcpcheck` was rejected as too similar to the
existing `mcp-check`); the installed command is `mcpcheck`.

### Added

- `mcpcheck config` — discovery of Claude Desktop, Cursor, VS Code, Windsurf,
  Codex CLI and project configs, four config shapes, `${VAR}` / `${VAR:-default}`
  expansion, validation with per-server `transport` and `extra` keys, JSON output.
- `mcpcheck probe` — own stdio JSON-RPC client with deadline reads and
  process-group cleanup, `tools/list` pagination (50-page limit), canonical
  `schema_sha256`, description truncation, duplicate-tool detection,
  best-effort `resources/list`, measured startup time, parallel probing.
- `mcpcheck lock` — deterministic `mcp.lock.json` with schema and description
  hashes, no timestamp; refuses to write when a server failed unless
  `--allow-partial` is given.
- `mcpcheck verify` — added/removed/changed tool diff against the lockfile,
  `--fail-on any|added|removed|changed`, `--json`, exit 3 when a server did not
  respond (nothing is compared).
- `mcpcheck doctor` — findings `DOC001`–`DOC009` with severity and a hint:
  broken configs, unreachable servers, tool-name collisions, slow startup,
  duplicate tools, oversized tool lists, unsupported HTTP transport, and
  `--security` heuristics (`DOC006`/`DOC007` only with the flag).
- `demo.sh` and `docs/demo.txt`: an end-to-end demo on fixture servers, run in CI
  on Ubuntu and macOS alongside lint, type checks and tests.
- GitHub Action (`action.yml`) that runs `mcpcheck verify` on a repository's
  `mcp.lock.json`, with `config`, `lock`, `fail-on` and `timeout` inputs.
- `release.yml`: a `v*` tag builds the sdist and wheel, checks them with `twine`
  and creates a GitHub Release. PyPI publishing is wired for trusted publishing
  but disabled until the publisher is registered (`TODO(pypi)`).

### Known limitations

- stdio transport only; HTTP/SSE servers are reported as `unsupported` (v0.2).
- No OAuth or interactive auth; a server that needs a browser cannot be probed.
- Tools are never called, so tool behaviour is not verified.
- `--security` checks are heuristics on names and descriptions, not an audit.
- Startup time is measured once; variance is reported, not smoothed.
- Linux and macOS only.

[Unreleased]: https://github.com/Matrinus/mcpcheck/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/Matrinus/mcpcheck/releases/tag/v0.6.0
[0.5.0]: https://github.com/Matrinus/mcpcheck/releases/tag/v0.5.0
[0.2.0]: https://github.com/Matrinus/mcpcheck/releases/tag/v0.2.0
[0.1.0]: https://github.com/Matrinus/mcpcheck/releases/tag/v0.1.0
