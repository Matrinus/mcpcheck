# Progress log

Task | files | measurement | numbers | commit
---- | ----- | ----------- | ------- | ------
Z1 (done) | pyproject.toml, Makefile, src/mcpcheck/{__init__,cli}.py, tests/, .github/workflows/ci.yml | `make check`, `pip install -e ".[dev]"`, `mcpcheck --version` | ruff clean, pyright 0 errors, 16 tests, 79% coverage | d00871d
Z2 (partial) | src/mcpcheck/config.py, tests/test_config*.py | `make check` + ręczne odtworzenie tabeli `${VAR}` i discovery | open: `${MISSING:-}` rzuca KeyError, `${home}` nie rzuca, złe ścieżki discovery, `validate_config` no-op, brak `mcpcheck config` | d00871d
Z2.1 (todo) | config.py, cli.py, tests | — | — | —

Uwaga: historia do commita `d00871d` została skonsolidowana (20 commitów z sesji agenta
→ jeden), bo zawierała commit opisujący nieistniejący `SpectrumConfig` i plik
`requirements.txt` z `sqlalchemy`. Drzewo plików bez zmian.
