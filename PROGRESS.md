# Progress log

Task | files | measurement | numbers | commit
---- | ----- | ----------- | ------- | ------
Z1 (done) | pyproject.toml, Makefile, src/mcpcheck/{__init__,cli}.py, tests/, .github/workflows/ci.yml | `make check`, `pip install -e ".[dev]"`, `mcpcheck --version` | ruff clean, pyright 0 errors, 16 tests, 79% coverage | d00871d
Z2 (partial) | src/mcpcheck/config.py, tests/test_config*.py | `make check` + ręczne odtworzenie tabeli `${VAR}` i discovery | open: `${MISSING:-}` rzuca KeyError, `${home}` nie rzuca, złe ścieżki discovery, `validate_config` no-op, brak `mcpcheck config` | d00871d
Z2.1 (done) | src/mcpcheck/{config,cli}.py, tests/{test_expand_env,test_discover,test_validate,test_cli_config}.py, tests/fixtures/ | `make check`, `mcpcheck config --config tests/fixtures/vscode.json --json`, `mcpcheck config --json` (empty HOME/cwd) | ruff clean, pyright 0 errors, 38 tests, exit 0/1/2 as specced | f478e66
Z2.2 (done, Hermes) | src/mcpcheck/cli.py, tests/test_cli_config.py | te same 8 wierszy tabeli `${VAR}` + sondy: duplikat `--config`, `~`, brak podkomendy | 41 tests; poprawki: dedupe po `resolve()`, `expanduser()`, exit 2 bez podkomendy | 8f3ccc4
Z3 (done, zweryfikowane) | src/mcpcheck/protocol.py, tests/test_protocol.py, tests/fixtures/servers/{ok,slow,crash,noisy,badjson}.py | 5 fixture'ów przez własną sondę + `ps` po każdym; `pytest tests/test_protocol.py -q` | 19 testów protocol w 3,3 s (60 w całym repo); ok/noisy(3 skipped)/crash(exit 7)/timeout/timeout zgodnie z tabelą; 0 procesów potomnych; `protocol.py` nie importuje `probe` | b243896
Z4 (done, zweryfikowane) | src/mcpcheck/{probe,config,cli}.py, tests/test_{probe,cli_probe}.py, fixtures servers/{ok,paged,loop,dup,slow}.py | własna sonda CLI: 5 serwerów, 3 przebiegi, `ps` po każdym, porównanie JSON po wyzerowaniu `startup_ms` | 86 testów; 1,3 s na przebieg; ok 2 tools, paged 3 scalone, loop `pagination limit`, dup 1 tool + duplicate_tools, slow timeout; `--only nope` → 2; brak `env` i `tools/call`; 0 procesów; poprawka: `duplicate_tools` jako unikalny zbiór (loop dawał 48 wpisów) | b03aaa9
Z5 (done, zweryfikowane) | src/mcpcheck/{lockfile,cli}.py, tests/test_{lockfile,cli_lock}.py, tests/golden/mcp.lock.json | własna sonda: lock ×2 (bajty), verify bez zmian / zmiana schematu+opisu / --fail-on / brak locka / padający serwer / lock z padniętym | 117 testów w 17 s; lock bajtowo identyczny i bez timestampa; zmiana → `~ ok.echo` exit 1; `--fail-on added` przy usunięciu → 0; brak locka → 2; slow/timeout → 3 i zero zmian; lock z padniętym → 3, plik nie zapisany | c4fec34
Z5.1 (Hermes) | src/mcpcheck/cli.py, tests/test_cli_lock.py | `lock/verify --timeout` (wcześniej tylko probe miał flagę; verify nie dało się przetestować na timeoutcie) | 2 nowe testy, 115 → 117; wspólny helper `_add_timeout` | commit po Z5

Uwaga: historia do commita `d00871d` została skonsolidowana (20 commitów z sesji agenta
→ jeden), bo zawierała commit opisujący nieistniejący `SpectrumConfig` i plik
`requirements.txt` z `sqlalchemy`. Drzewo plików bez zmian.
