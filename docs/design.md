# Design notes

## Decisions

**Remote transports get no server-initiated stream.** MCP allows a GET stream (streamable HTTP)
and resumability via `Last-Event-ID`; `mcpcheck` opens neither. Probing only needs request/response,
and a long-lived stream would keep sockets open in CI for no benefit.

**Header values never leave the process.** Configs may carry `Authorization`; JSON output exposes
`header_keys` only, and error messages redact anything that looks like a token. A checker that
prints secrets is worse than no checker.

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

**Env values stay in memory, only `env_keys` is serialized.** The child process
needs the expanded `${VAR}` values to start, but configs routinely hold tokens.
Anything printed by `config`/`probe`/`doctor --json` is copied into CI logs, so the
public form of a server drops `env`; only its key names survive.

**`config_path` is internal, but `doctor` shows it.** The probe JSON omits the file
a server came from — it is not part of a probe result. Findings cannot: two servers
with the same name in different config files are otherwise indistinguishable, and
the user cannot tell which file to fix. `doctor` therefore carries `path` per finding.

**The lockfile has no timestamp.** A timestamp would make `mcp.lock.json` differ on
every regeneration, turning a real schema change into noise in review. The file
changes only when a tool, its schema or its description changes.

**`verify` does not diff servers that failed to answer (exit 3).** A half diff is
worse than no diff: it reports tools removed simply because a server timed out, and
a red CI run points at the wrong thing. Nothing is compared, and the command says so.

**Errors are not silenceable.** A `policy.toml` lets a team accept known drift and
noise: `verify` changes and `doctor` `warn`/`info` findings listed there are
counted as `ignored` and leave the exit code alone. `error` findings — an
unreachable server, a broken config — are different: a policy entry that targets
one is ignored, the finding stays, and the command prints
`policy: DOC002 is an error and cannot be silenced` on stderr. The point of the
gate is that a red build means something is broken, so the policy must not be able
to turn that off. A typo in the policy is exit 2 rather than a silent no-op, for
the same reason: a misspelled key must not weaken the gate.

**No `tools/call` anywhere in the codebase.** Tools are read (`tools/list`), hashed
and diffed; they are never invoked. That keeps the checker side-effect free and safe
to run on every push, and it is the reason `mcpcheck` cannot tell whether a tool works.

## Rejected alternatives

- *Parse configs only, no probing* — misses the most common failure (unset env var,
  missing binary) and cannot hash schemas.
- *Reuse the official inspector* — a GUI, not composable in CI.
- *Store full schemas in the lockfile* — diffs become unreadable; hashes plus a
  human-readable diff on mismatch are enough.
- *Hash the whole tool list* — you would not know which tool changed.

## Known limits

- stdio transport only in v0.1; streamable HTTP added in 0.3, legacy SSE still `unsupported`.
- Auth flows (OAuth) are out of scope; a server that needs a browser cannot be probed.
- Startup time is measured once; variance is reported but not smoothed.
