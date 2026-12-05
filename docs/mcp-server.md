# mcpcheck as an MCP server

`mcpcheck serve` runs mcpcheck as an MCP server over stdio, so an agent can check
its own MCP environment instead of shelling out. It exposes exactly two read-only
tools, `verify` and `doctor`, built from the same code as the CLI commands.

## Start it

Add the server to any MCP client configuration:

```json
{"mcpServers":{"mcpcheck":{"command":"mcpcheck","args":["serve"]}}}
```

| option        | default       | meaning                                                     |
| ------------- | ------------- | ----------------------------------------------------------- |
| `--config`    | discovery     | config file to read instead of discovery (repeatable)        |
| `--timeout`   | `5.0`         | default per-request timeout, clamped to 0.5–30 s             |
| `--max-items` | `20`          | changes/findings returned per call, clamped to 1–100         |

Without `--config`, discovery works exactly like `mcpcheck config`.

## Protocol

JSON-RPC 2.0, one message per line (`\n`), UTF-8, no `Content-Length` framing.
stdout carries protocol messages only; every log line goes to stderr. Requests
are handled one at a time, and a failed tool leaves the server running.

`initialize` echoes `2024-11-05`, `2025-03-26` or `2025-06-18` when the client
asks for one of them; any other version (or none) answers `2025-06-18`.

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"agent","version":"1.0"}}}
{"jsonrpc":"2.0","id":1,"result":{"protocolVersion":"2025-06-18","capabilities":{"tools":{"listChanged":false}},"serverInfo":{"name":"mcpcheck","version":"0.2.0"}}}
```

| method                      | answer                                              |
| --------------------------- | --------------------------------------------------- |
| `initialize`                | protocol version, capabilities, `serverInfo`        |
| `notifications/initialized` | nothing (notification)                              |
| `ping`                      | `{}`                                                |
| `tools/list`                | `{"tools":[doctor, verify]}`                        |
| `tools/call`                | one tool result                                     |

| error code | when                                                                    |
| ---------- | ----------------------------------------------------------------------- |
| `-32700`   | the line is not JSON                                                    |
| `-32601`   | unknown method                                                          |
| `-32602`   | unknown tool, wrong argument type, unknown argument, non-`.json`/`.toml` path, bad `fail_on` |
| `-32603`   | the tool itself raised unexpectedly                                      |

## Tools

| name     | input                                                         | result (`content[0].text`, JSON)                                                                 | `isError`          |
| -------- | ------------------------------------------------------------- | ------------------------------------------------------------------------------------------------ | ------------------ |
| `verify` | `config?: string[]`, `lock?: string`, `fail_on?: any\|added\|removed\|changed`, `timeout?: number` | `{"ok":bool,"summary":{"added":n,"removed":n,"changed":n,"unreachable":n},"changes":[…],"errors":[…],"truncated":bool}` | `not ok`           |
| `doctor` | `config?: string[]`, `security?: boolean`                     | `{"findings":[…],"summary":{"error":n,"warn":n,"info":n},"truncated":bool}`                        | `summary.error > 0` |

Both schemas are `{"type":"object","additionalProperties":false}`. `config` is a
list of `.json`/`.toml` paths; without it the server uses discovery, or the
`--config` files it was started with. `lock` defaults to `mcp.lock.json` in the
server's working directory.

`verify` returns `ok: false` (and `isError: true`) when the lockfile is missing,
a config cannot be read, a server did not answer (`summary.unreachable`), or a
change is inside the `fail_on` policy. `changes` follows the CLI:
`added`/`removed`/`changed` for tools and `server_added`/`server_removed` for
servers.

### Example: verify

```json
{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"verify","arguments":{"config":["mcp.json"],"lock":"mcp.lock.json","fail_on":"any"}}}
```

```json
{"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"{\"changes\":[{\"kind\":\"changed\",\"server\":\"fs\",\"tool\":\"echo\"}],\"errors\":[],\"ok\":false,\"summary\":{\"added\":0,\"changed\":1,\"removed\":0,\"unreachable\":0},\"truncated\":false}"}],"isError":true}}
```

### Example: doctor

```json
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"doctor","arguments":{"config":["mcp.json"],"security":true}}}
```

`doctor` runs the same `DOC001`–`DOC009` rules as `mcpcheck doctor`, including
`path` on every finding, and accepts no `--strict`/`--slow-ms` overrides: the
result is a report, `isError` only reflects errors.

## Limits

- `--max-items` (default 20) and `timeout` (default from `--timeout`, 5 s) are
  clamped: 1–100 items, 0.5–30 seconds. `timeout` does not accept booleans.
- A tool's text is at most 8192 bytes. When changes/findings are cut, the
  response says `"truncated": true`; the lists shrink further if their text
  would still be too long.

## Safety

- No `command`, `args` or `env` argument exists, and unknown arguments are
  rejected with `-32602`: nothing from the client is ever executed.
- Probed servers are only asked for `tools/list`, never called.
- `env` values never appear in a result (only `env_keys` exists in the config
  layer, and these payloads do not carry it), so secrets do not reach the model
  or the client's logs.
- A path that does not exist is reported inside the tool result (`errors`,
  `isError: true`) so the agent learns which file is missing; a wrong extension
  or type is a `-32602` protocol error.
