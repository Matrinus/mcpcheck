# Progress log

Task | files | measurement | numbers | commit
---- | ----- | ----------- | ------- | ------
Z1 (done) | pyproject.toml, Makefile, src/mcpcheck/{__init__,cli}.py, tests/, .github/workflows/ci.yml | `make check`, `pip install -e ".[dev]"`, `mcpcheck --version` | ruff clean, pyright 0 errors, 16 tests, 79% coverage | d00871d
Z2 (partial) | src/mcpcheck/config.py, tests/test_config*.py | `make check` + ręczne odtworzenie tabeli `${VAR}` i discovery | open: `${MISSING:-}` rzuca KeyError, `${home}` nie rzuca, złe ścieżki discovery, `validate_config` no-op, brak `mcpcheck config` | d00871d
Z2.1 (done) | src/mcpcheck/{config,cli}.py, tests/{test_expand_env,test_discover,test_validate,test_cli_config}.py, tests/fixtures/ | `make check`, `mcpcheck config --config tests/fixtures/vscode.json --json`, `mcpcheck config --json` (empty HOME/cwd) | ruff clean, pyright 0 errors, 38 tests, exit 0/1/2 as specced | f478e66
Z2.2 (done, Hermes) | src/mcpcheck/cli.py, tests/test_cli_config.py | te same 8 wierszy tabeli `${VAR}` + sondy: duplikat `--config`, `~`, brak podkomendy | 41 tests; poprawki: dedupe po `resolve()`, `expanduser()`, exit 2 bez podkomendy | (commit po Z2.1)
Z3 (done) | src/mcpcheck/protocol.py, tests/test_protocol.py, tests/fixtures/servers/{ok,slow,crash,noisy,badjson}.py | `make check`, `pytest tests/test_protocol.py -q` | ruff clean, pyright 0 errors, 60 tests (19 protocol) w 2,9 s; timeout 1 s dla `slow`, `crash` → `exit` z 7, `noisy` → `skipped_lines=3`, brak żywych grup PID po każdym teście | b243896

Uwaga: historia do commita `d00871d` została skonsolidowana (20 commitów z sesji agenta
→ jeden), bo zawierała commit opisujący nieistniejący `SpectrumConfig` i plik
`requirements.txt` z `sqlalchemy`. Drzewo plików bez zmian.
