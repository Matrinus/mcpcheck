#!/usr/bin/env bash
# End-to-end demo on the fixture servers: no network, no ~/.cursor, no user data.
# Every command shown in README.md appears here literally.
#
# Install (not run here — this checkout is used directly):
#   pipx install git+https://github.com/Matrinus/mcpcheck
#   pip install git+https://github.com/Matrinus/mcpcheck
#   pipx install mcpcheck-cli
#   pip install mcpcheck-cli
#
# Commands are displayed as `mcpcheck ...`. If the console script is not on
# PATH, the checkout's module is run instead.
#
# Usage: bash demo.sh [--cast]
#   --cast  also record docs/demo.cast with asciinema when it is installed

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOG="$ROOT/docs/demo.txt"
export NO_COLOR=1

if [ "${1:-}" = "--cast" ]; then
    if [ -z "${MCPCHECK_DEMO_CAST:-}" ] && command -v asciinema >/dev/null 2>&1; then
        MCPCHECK_DEMO_CAST=1 asciinema rec "$ROOT/docs/demo.cast" --overwrite \
            -c "bash '$ROOT/demo.sh'"
        exit $?
    fi
    echo "asciinema not installed (or already recording) — continuing without a cast" >&2
fi

if command -v mcpcheck >/dev/null 2>&1; then
    MCPCHECK=(mcpcheck)
else
    if ! python3 -c 'import tomllib' >/dev/null 2>&1; then
        echo "mcpcheck needs Python 3.11+; run 'pip install -e .' first" >&2
        exit 1
    fi
    MCPCHECK=(python3 -m mcpcheck.cli)
    export PYTHONPATH="$ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cp -R "$ROOT/tests/fixtures/servers" "$TMP/servers"

cat >"$TMP/mcp.json" <<'JSON'
{
  "mcpServers": {
    "fs": {"command": "python3", "args": ["servers/ok.py"]},
    "risky": {"command": "python3", "args": ["servers/evil.py"]}
  }
}
JSON

# Same servers, but fs answers with a changed tool schema (ok.py schema-v2).
cat >"$TMP/mcp-v2.json" <<'JSON'
{
  "mcpServers": {
    "fs": {"command": "python3", "args": ["servers/ok.py", "schema-v2"]},
    "risky": {"command": "python3", "args": ["servers/evil.py"]}
  }
}
JSON

: >"$LOG"
failed=0

say() {
    printf '%s\n' "$*" | tee -a "$LOG"
}

# run_step LABEL EXPECTED_CODE "shown command" argv...
run_step() {
    local label="$1" expected="$2" shown="$3" output code
    shift 3
    say "\$ $shown"
    output=$("$@" 2>&1)
    code=$?
    if [ -n "$output" ]; then
        printf '%s\n' "$output" | tee -a "$LOG"
    fi
    say ""
    if [ "$code" -ne "$expected" ]; then
        say "FAIL $label: expected exit $expected, got $code"
        failed=1
    fi
}

cd "$TMP" || exit 1
say "# demo: two fixture servers (ok.py, evil.py) in a temporary directory"
say ""

run_step config 0 "mcpcheck config --config mcp.json" \
    "${MCPCHECK[@]}" config --config mcp.json
run_step probe 0 "mcpcheck probe --config mcp.json" \
    "${MCPCHECK[@]}" probe --config mcp.json
run_step lock 0 "mcpcheck lock --config mcp.json -o mcp.lock.json" \
    "${MCPCHECK[@]}" lock --config mcp.json -o mcp.lock.json
run_step verify 0 "mcpcheck verify --config mcp.json --lock mcp.lock.json" \
    "${MCPCHECK[@]}" verify --config mcp.json --lock mcp.lock.json
run_step "verify-changed" 1 "mcpcheck verify --config mcp-v2.json --lock mcp.lock.json" \
    "${MCPCHECK[@]}" verify --config mcp-v2.json --lock mcp.lock.json
run_step lock-v2 0 "mcpcheck lock --config mcp-v2.json -o mcp-v2.lock.json" \
    "${MCPCHECK[@]}" lock --config mcp-v2.json -o mcp-v2.lock.json
run_step compare 1 "mcpcheck compare mcp.lock.json mcp-v2.lock.json" \
    "${MCPCHECK[@]}" compare mcp.lock.json mcp-v2.lock.json
run_step doctor 0 "mcpcheck doctor --config mcp.json --security" \
    "${MCPCHECK[@]}" doctor --config mcp.json --security

if [ "$failed" -ne 0 ]; then
    say "demo failed: a step returned an unexpected exit code"
    exit 1
fi
say "all 8 steps behaved as expected"
