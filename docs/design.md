# Design notes

## Decisions

**Own JSON-RPC client instead of an MCP SDK.** The SDK versions move quickly and
drag in a runtime we do not need. A stdio JSON-RPC client is ~200 lines, has no
dependencies, and works with every server that can be started as a process.

**Never call tools.** `tools/list` returns schemas; schemas are what we hash and
diff. Calling tools would make the checker side-effectful and unsafe in CI.

**Canonical hash of the schema, not of the server version.** Servers bump versions
without changing behaviour and change behaviour without bumping versions. The schema
is the contract that matters to the agent.

**`--fail-on any` by default.** A new tool is a new capability; removing one breaks
prompts. Both deserve a human decision, so the default is the strict one.

**No daemon, no cache.** Every command re-reads the config and probes on demand.
Caching would make `verify` lie.

## Rejected alternatives

- *Parse configs only, no probing* — misses the most common failure (unset env var,
  missing binary) and cannot hash schemas.
- *Reuse the official inspector* — a GUI, not composable in CI.
- *Store full schemas in the lockfile* — diffs become unreadable; hashes plus a
  human-readable diff on mismatch are enough.
- *Hash the whole tool list* — you would not know which tool changed.

## Known limits

- stdio transport only in v0.1; HTTP/SSE servers report `unsupported`.
- Auth flows (OAuth) are out of scope; a server that needs a browser cannot be probed.
- Startup time is measured once; variance is reported but not smoothed.
