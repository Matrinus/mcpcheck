# mcpcheck

**Diagnose and lock your MCP setup.** Validate configs, probe servers, and diff
tool schemas in CI so your agent does not silently gain or lose abilities.

> **Status: v0.1 in development.** The CLI contract below is the specification
> being implemented (see [`docs/zadania.md`](docs/zadania.md)). Watch the repo
> to follow the first release.

## Why

Model Context Protocol configs fail quietly. A server does not start because
`npx` is missing or `${GITHUB_TOKEN}` is unset — the agent simply "has no tools"
and nobody sees an error. A server updates and changes its tool list, so your
agent gains `write_file` overnight. Two servers expose the same tool name and the
model picks one at random. Startup takes eight seconds and nobody measured it.

`mcpcheck` answers one question: **what can my agent do right now, and what
changed since yesterday?**

## What it does

```bash
mcpcheck config   # discover and validate configs, resolve ${VAR}, show errors
mcpcheck probe    # start each server (stdio), list tools + resources, measure startup
mcpcheck lock     # write mcp.lock.json with canonical schema hashes
mcpcheck verify   # fail (exit 1) when a server's tools changed vs the lockfile
mcpcheck doctor   # aggregate: broken configs, collisions, slow starts, risky tools
```

Example CI step:

```yaml
- uses: Matrinus/mcpcheck@v1
  with:
    config: .mcp.json
    lock: mcp.lock.json
    fail-on: any
```

## Design in one paragraph

`mcpcheck` speaks JSON-RPC over stdio itself — it does not depend on an MCP SDK,
so it does not break when the SDK moves, and it can talk to any server that can be
started as a process. It **never calls tools**; it only asks for their schemas.
The lockfile stores a SHA-256 of each tool's canonical JSON schema, so a release
that adds a parameter is visible in a diff, not in production behaviour.

## What it does not do

- HTTP/SSE and OAuth servers: detected and reported as `unsupported` (v0.2).
- It does not execute tools, so it cannot tell you whether a tool *works*.
- The `--security` checks are heuristics (names, descriptions), not an audit.

## Roadmap

- **v0.1** — config validation, stdio probing, lockfile + verify, doctor, Action.
- **v0.2** — HTTP/SSE transports, `--watch`, pre-commit hook.
- **v0.3** — per-project policy (`policy.yaml`), SARIF export for code scanning.
- **v0.4** — compare two machines: what one has that the other does not.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). `good first issue` marks self-contained
work — new config formats and new doctor rules are designed to be small.

## License

MIT.
