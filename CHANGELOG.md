# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-05

Distribution name on PyPI is `mcpcheck-cli` (`mcpcheck` is rejected as too similar to
the existing `mcp-check`); the installed command is `mcpcheck`.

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

[Unreleased]: https://github.com/Matrinus/mcpcheck/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/Matrinus/mcpcheck/releases/tag/v0.1.0
