# Zadania v0.1

Kolejka dla agenta kodującego. Po **każdym** zadaniu: `git add -A && git commit -m "feat(<obszar>): ..." && git push`
oraz wpis w `PROGRESS.md` (zadanie, pliki, komenda pomiaru, liczby, hash commita).

Bramka po każdym zadaniu: `make check` (ruff + pyright + pytest).

## Z1 — Szkielet projektu

**Zakres:** pyproject.toml (setuptools, requires-python>=3.11, zero deps runtime), src/mcpcheck/__init__.py z __version__, cli.py z --version i --help, Makefile (check: ruff format --check, ruff check, pyright, pytest), .github/workflows/ci.yml (Ubuntu+macOS × 3.11/3.12/3.13), ruff/pyright config w pyproject. Dev extras: pytest, pytest-cov, ruff, pyright. Console script: mcpcheck.

**Akceptacja:** `pip install -e .` działa w czystym venv; `mcpcheck --version` wypisuje wersję; `make check` zielone; CI zielone na 6 jobach.

## Z2 — config.py — odkrywanie i walidacja

**Zakres:** Discovery: Claude Desktop, Cursor, VS Code, Codex TOML, projektowe .mcp.json. Ekspansja ${VAR} i ${VAR:-default}. Błędy z nazwą pliku i klucza. `mcpcheck config --json`.

**Akceptacja:** 5 fixture'ów (4 formaty + zepsuty) parsuje się zgodnie z oczekiwaniem; nieustawiona ${VAR} daje błąd z nazwą zmiennej; brak wyjątku na nieznanym kształcie JSON.

## Z3 — protocol.py — JSON-RPC po stdio

**Zakres:** Framing newline-delimited, initialize (protocolVersion 2025-06-18), notifications/initialized, id, timeout, zabijanie grupy procesów, pomijanie nie-JSON linii na stdout, limit bufora 8 MB.

**Akceptacja:** 5 fixture-serwerów (ok, slow, crash, v2, badjson) → statusy poprawne; po timeoucie zero procesów potomnych (test sprawdza PID-y); brak zombie.

## Z4 — probe.py

**Zakres:** tools/list z paginacją (limit 50 stron), resources/list (błędy ignorowane), pomiar startup_ms, --concurrency, --only, --json stabilny (klucze sortowane).

**Akceptacja:** probe 5 fixture'ów < 5 s; dwa uruchomienia dają identyczny JSON; --only fs zwraca tylko jeden serwer.

## Z5 — lockfile.py + verify

**Zakres:** mcp.lock.json (hash sha256 kanonicznego JSON schema), `lock`, `verify --fail-on any|added|removed|changed`, czytelny diff, exit 1.

**Akceptacja:** Golden: verify na fixture v2 wypisuje dokładnie dodane/zmienione narzędzia; brak zmian → exit 0; --fail-on added ignoruje usunięcia.

## Z6 — doctor.py

**Zakres:** Agregacja: zepsute configi, nieosiągalne serwery, kolizje nazw narzędzi, wolne starty, heurystyki --security (exec/write/delete + opisy z próbą instrukcji) jako severity=info.

**Akceptacja:** doctor --strict exit 1 przy błędach; --security na fixture z exec_shell daje info z uzasadnieniem i exit 0 bez --strict.

## Z7 — README + design + demo

**Zakres:** README wg docs/design.md (pitch, 20 s asciinema, install, quickstart, jak działa, ograniczenia, roadmap), docs/design.md, demo.sh generujący asciinema.

**Akceptacja:** Każda komenda z README działa po `pipx install .`; README nie obiecuje HTTP/SSE; demo.sh kończy się kodem 0.

## Z8 — Action + release

**Zakres:** action.yml (composite: pip install, `mcpcheck verify`), workflow release na tag v*, CHANGELOG, tag v0.1.0.

**Akceptacja:** Action przechodzi na repo-testowym z lockiem i failuje po zmianie schematu; wheel+sdist budują się lokalnie.
