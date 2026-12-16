# Zadania v0.1

## Zasady pracy (obowiązują w każdym zadaniu)

1. **Jedno zadanie na wiadomość.** Nie zaczynaj następnego, dopóki poprzednie nie ma commita i wpisu w `PROGRESS.md`.
2. **Zależności wyłącznie w `pyproject.toml`.** Zakaz `requirements.txt`. Runtime deps = 0.
3. **`make check` zielone przed commitem.** Commit bez zielonej bramki jest cofany, nie „poprawiany później”.
4. **Testy pisz z tabel przypadków w tym pliku, nie z własnej implementacji.** Test, który przechodzi dla zaślepki zwracającej `[]`/`{}`/`return cfg`, jest błędny — najpierw implementacja, potem test z tabeli.
5. **Nie zmieniaj semantyki funkcji, żeby test przeszedł.** Zmieniasz kod, nie oczekiwania.
6. **Commit message mówi, co zrobiono** (`feat(config): discover Claude Desktop path on macOS`), nie `chore: sync`.
7. **Nie pushuj kodu, którego nie uruchomiłeś** na tym drzewie po ostatniej zmianie.

## Z1 — Szkielet projektu (zrobione)

**Zakres:** pyproject.toml (setuptools, requires-python>=3.11, zero deps runtime), src/mcpcheck/__init__.py z __version__, cli.py z --version i --help, Makefile (check: ruff format --check, ruff check, pyright, pytest), .github/workflows/ci.yml (Ubuntu+macOS × 3.11/3.12/3.13), ruff/pyright config w pyproject. Dev extras: pytest, pytest-cov, ruff, pyright. Console script: mcpcheck.

**Akceptacja:** `pip install -e .` działa w czystym venv; `mcpcheck --version` wypisuje wersję; `make check` zielone; CI zielone na 6 jobach.

## Z2 — kontrakt `config.py` (to jest specyfikacja, nie sugestia)

### Ścieżki discovery (sprawdzaj istnienie pliku, zwracaj posortowaną listę bez duplikatów)

| Źródło | macOS | Linux |
|---|---|---|
| Claude Desktop | `~/Library/Application Support/Claude/claude_desktop_config.json` | `~/.config/Claude/claude_desktop_config.json` |
| Cursor | `~/.cursor/mcp.json` | `~/.cursor/mcp.json` |
| VS Code | `~/Library/Application Support/Code/User/mcp.json` | `~/.config/Code/User/mcp.json` |
| Windsurf | `~/.codeium/windsurf/mcp_config.json` | `~/.codeium/windsurf/mcp_config.json` |
| Codex CLI | `~/.codex/config.toml` | `~/.codex/config.toml` |
| projekt | `./.mcp.json`, `./.vscode/mcp.json` | jak macOS |

`--config PATH` nadpisuje discovery (można podać wiele razy). Platforma z `sys.platform`, ale funkcja przyjmuje `home: Path | None` i `platform: str` jako argumenty (testy nie dotykają prawdziwego HOME).

### Kształty plików (4 formaty, każdy w fixture)

- Claude / Cursor / Windsurf: `{"mcpServers": {"nazwa": {"command": "...", "args": [...], "env": {...}}}}`
- VS Code: `{"servers": {...}}` albo `{"mcp": {"servers": {...}}}`
- Codex TOML: `[mcp_servers.nazwa]` z `command`, `args`, `env`
- Nieznany kształt (brak klucza `mcpServers`/`servers`/`mcp`) → `ConfigError(path, key=None, "unknown config shape")`

### Semantyka `${VAR}` (dokładnie tak, każdy wiersz = test)

| wejście | środowisko | wynik |
|---|---|---|
| `${HOME}` | ustawione | wartość |
| `${MISSING}` | brak | `ConfigError(key="MISSING", "unset variable: MISSING")` |
| `${MISSING:-fallback}` | brak | `fallback` |
| `${MISSING:-}` | brak | pusty string |
| `${HOME:-x}` | ustawione | wartość (default ignorowany) |
| `${home}` | brak | `ConfigError(key="home")` — brak rozróżniania po wielkości liter |
| `$HOME` | — | bez zmian (tylko `${...}` jest rozwijane) |
| `${A}${B}` | oba ustawione | konkatenacja |

Implementacja: `m.group(2) is not None` decyduje o obecności `:-`. Zakaz heurystyk typu `name.lower() != name`.

### Walidacja wpisu serwera (`validate_config`)

Dla każdego serwera: `command` musi być niepustym stringiem (transport `stdio`); `args` — lista stringów (domyślnie `[]`); `env` — dict str→str (domyślnie `{}`); wpis z `url` zamiast `command` → `transport="http"`, `error="unsupported transport (v0.2)"`, nie wyjątek. Brak `command` i `url` → `ConfigError(path, key="nazwa", "server has neither command nor url")`. Nieznane klucze zachowaj w `extra`, nie ignoruj po cichu.

### `mcpcheck config --json`

```json
{"schema":1,"configs":[{"path":"...","format":"claude|cursor|vscode|codex|unknown",
"servers":[{"name":"fs","transport":"stdio","command":"npx","args":["-y","x"],
"env_keys":["TOKEN"],"error":null}]}],"errors":[{"path":"...","key":"...","message":"..."}]}
```
Klucze sortowane alfabetycznie (`json.dumps(..., sort_keys=True, indent=2)`) — `schema` wychodzi na końcu, to jest poprawne. Dwa uruchomienia = identyczny bajtowo JSON. Exit `0` bez błędów, `1` gdy `errors` niepuste, `2` błąd użycia (w tym brak podkomendy).

## Z2.1 — poprawka obecnego `config.py` (zrób to jako pierwsze zadanie)

Obecny kod nie spełnia Z2. Konkretne defekty (sprawdzone, nie domysły):

1. `expand_env("${MISSING:-}")` rzuca `KeyError` — ma zwracać pusty string.
2. `expand_env("${home}")` bez zmiennej zwraca `""` — ma rzucać błąd; rozpoznawanie po `name.lower() != name` jest błędne.
3. `discover_configs` szuka `~/.claude_desktop.json` i `~/.vscode/settings.json` — takich plików nie ma; użyj tabeli wyżej.
4. `validate_config` to `return cfg` — brak walidacji i brak `transport`.
5. Brak subkomendy `mcpcheck config`, więc akceptacja Z2 nie jest spełniona.
6. Testy `test_discover_configs` i `test_parse_config_unknown_shape` testują zaślepki — przepisz je z tabel powyżej.

**Akceptacja:** wszystkie wiersze tabel przechodzą jako testy; `mcpcheck config --config tests/fixtures/vscode.json --json` daje schemat z Z2; `mcpcheck config` na maszynie bez konfiguracji → exit 0, pusta lista, bez wyjątku.


## Z3 — `protocol.py` — JSON-RPC po stdio (kontrakt)

### Publiczne API (dokładnie to, nic więcej)

```python
class TransportError(Exception):
    kind: str        # "spawn" | "timeout" | "protocol" | "exit"
    detail: str

class Session:
    def __init__(self, command: list[str], env: dict[str, str], cwd: Path | None = None) -> None
    def start(self, timeout: float = 5.0) -> dict      # robi initialize + initialized, zwraca serverInfo
    def request(self, method: str, params: dict | None = None, timeout: float = 5.0) -> dict
    def close(self) -> None                            # idempotentne, zawsze zabija grupę procesów
    def __enter__/__exit__                             # close w finally
```

### Framing i handshake

- JSON-RPC 2.0, jedna wiadomość na linię (`\n`), UTF-8, bez `Content-Length`.
- `initialize`: `{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"mcpcheck","version":"<__version__>"}}}`.
- Po odpowiedzi wyślij notyfikację `{"jsonrpc":"2.0","method":"notifications/initialized"}` (bez `id`).
- Odpowiedź: `id` musi się zgadzać; `result` albo `error` → `TransportError("protocol", ...)` z treścią `error.message`.
- Linie, które nie są JSON-em (logi serwera na stdout), pomijaj i licz (`skipped_lines`); limit bufora 8 MB → `TransportError("protocol", "buffer limit")`.
- `stderr` serwera: trzymaj ostatnie 4 KB w `Session.stderr_tail` — trafia do komunikatu błędu.

### Procesy i timeouty

- Start: `subprocess.Popen(..., stdin/stdout/stderr=PIPE, start_new_session=True, text=True, bufsize=1)`.
- Timeout: czytaj z deadline'em na `select`/`selectors` (nie gołym `readline()` — inaczej wisi w nieskończoność). Po timeoucie: `os.killpg(pgid, SIGKILL)`, `wait()`, `TransportError("timeout", ...)`.
- `close()`: zamknij stdin, czekaj 0,2 s, potem `killpg`; zawsze `wait()` — zero zombie.
- Proces, który padnie przed odpowiedzią → `kind="exit"` z kodem w `detail`.

### Fixture-serwery (`tests/fixtures/servers/*.py`, uruchamiane `[sys.executable, path]`)

| fixture | zachowanie | oczekiwany wynik |
|---|---|---|
| `ok.py` | poprawny handshake, jedno narzędzie | `status ok`, `startup_ms >= 0` |
| `slow.py` | śpi 3 s przed odpowiedzią na initialize | `TransportError(kind="timeout")` przy `timeout=1.0` |
| `crash.py` | `sys.exit(7)` od razu | `kind="exit"`, `detail` zawiera `7` |
| `noisy.py` | wypisuje 3 linie logów, potem poprawny handshake | `ok`, `skipped_lines == 3` |
| `badjson.py` | odpowiada `{"jsonrpc":"2.0","id":1,"result":` (ucięty) | `kind="timeout"` lub `"protocol"`, bez wyjątku poza `TransportError` |

**Akceptacja:** 5 fixture'ów daje statusy z tabeli; po każdym teście `ps` nie pokazuje procesów potomnych (sprawdzaj PID-y z `Popen`); dwa uruchomienia dają identyczny wynik; żaden test nie trwa dłużej niż 3 s; `protocol.py` nie importuje `probe.py`.


## Z4 — probe.py (+ mała zmiana w config.py)

### Najpierw: env musi dotrzeć do procesu

`validate_config` liczy już rozwinięte `env`, ale wyrzuca je i zostawia tylko `env_keys`. Serwer
z `${GITHUB_TOKEN}` nie wystartuje, jeśli nie przekażemy wartości. Zrób tak:

- serwer w pamięci ma **`env: dict[str, str]`** (rozwinięte wartości),
- wyjście `--json` **nie może** zawierać `env` — tylko `env_keys` (sekrety nie trafiają do logów/CI),
- dodaj `public_server(server: dict) -> dict`, które usuwa `env`; CLI używa go przy serializacji,
- test: JSON nie zawiera klucza `env`, a `Session` dostaje poprawne `env`.

### Kontrakt `probe.py`

```python
def probe_server(server: dict, timeout: float = 5.0) -> dict
def probe_all(servers: list[dict], timeout: float = 5.0, concurrency: int = 4) -> list[dict]
```

Wynik jednego serwera (klucze dokładnie te, sortowane w JSON):

```json
{"name":"fs","status":"ok|error|timeout|unsupported","startup_ms":412,
 "protocol_version":"2025-06-18","server_info":{"name":"...","version":"..."},
 "tools":[{"name":"read_file","description":"...","schema_sha256":"..."}],
 "resource_count":0,"skipped_lines":0,"duplicate_tools":[],"error":null}
```

Mapowanie: `transport="http"` → `status="unsupported"` bez startowania procesu (exit 0);
`TransportError.kind="timeout"` → `status="timeout"`; `spawn`/`exit`/`protocol` → `status="error"`;
sukces handshake → `"ok"`. `error` to `str(exc)` albo `null`.

### Szczegóły

- `tools/list` z paginacją: `params={"cursor": c}` dopóki odpowiedź ma niepuste `nextCursor`;
  **limit 50 stron**, po przekroczeniu → `status="error"`, `error="pagination limit"`.
- `schema_sha256` = `sha256(json.dumps(inputSchema lub {}, sort_keys=True, separators=(",",":")))`.
- `description` obcinaj do 200 znaków; brak opisu → `null`.
- Duplikat nazwy narzędzia w obrębie serwera → zachowaj pierwsze, dopisz nazwę do `duplicate_tools`.
- `resources/list` — best-effort: tylko `resource_count`, błędy ignorują (nie zmieniają statusu).
- `probe_all`: `ThreadPoolExecutor(max_workers=concurrency)`, wynik **zawsze posortowany po `name`**,
  niezależnie od kolejności zakończeń. Wyjątek w wątku → `status="error"` dla tego serwera.
- `startup_ms` jako `int` (zaokrąglenie w dół).

### CLI

```
mcpcheck probe [--config PATH ...] [--discover] [--only NAME ...]
               [--timeout 5.0] [--concurrency 4] [--json]
```
Exit: `0` gdy brak `error`/`timeout`, `1` gdy którykolwiek jest, `2` błąd użycia lub `--only`
z nieznaną nazwą. `unsupported` nie failuje (tylko informacja). Bez `--json` — tabela:
`name  status  startup  tools`.

### Fixture-serwery (dodaj obok istniejących)

| fixture | zachowanie | oczekiwanie |
|---|---|---|
| `ok.py` | 2 narzędzia, `inputSchema` | `ok`, 2 narzędzia, hashe stabilne |
| `paged.py` | `tools/list` w 2 stronach z `nextCursor` | 3 narzędzia scalone, `ok` |
| `loop.py` | zawsze zwraca ten sam `nextCursor` | `error`, `pagination limit`, < 2 s |
| `dup.py` | to samo narzędzie dwa razy | `ok`, `duplicate_tools == ["echo"]`, 1 narzędzie |
| `slow.py` (istnieje) | timeout | `timeout`, brak procesów potomnych |

**Akceptacja:** `probe` 5 fixture'ów < 5 s przy `--concurrency 4`; dwa uruchomienia dają identyczny
JSON **poza `startup_ms`** (czasu nie da się udeterministycznić — porównuj po wyzerowaniu tego pola);
`duplicate_tools` to posortowana lista **unikalnych** nazw; `--only ok` zwraca jeden serwer;
`--only nope` → exit 2; `probe` nigdy nie woła `tools/call`; brak `env` w JSON; po timeoutach zero procesów.



## Z5 — `lockfile.py` + `lock` / `verify`

### Format `mcp.lock.json` (bez czasu — plik ma się diffować w gicie tylko przy realnej zmianie)

```json
{"lockfile_version":1,"generated_by":"mcpcheck 0.1.0",
 "servers":{"fs":{"transport":"stdio",
   "tools":{"read_file":{"schema_sha256":"...","description_sha256":"..."}}}}}
```

- W locku lądują tylko serwery ze `status="ok"`. Jeśli którykolwiek jest `error`/`timeout` →
  **nie zapisuj pliku**, exit 3, komunikat które serwery padły (`--allow-partial` nadpisuje).
- `transport="unsupported"` (http) → pomijany, ale wypisany jako `skipped`.
- `description_sha256` = sha256 z `description` (null → sha256 pustego stringa); zmiana samego
  opisu to też zmiana (to jest wektor prompt injection).

### `verify`

```
mcpcheck lock --config PATH ... -o mcp.lock.json [--concurrency N] [--timeout S] [--allow-partial]
mcpcheck verify --config PATH ... --lock mcp.lock.json [--timeout S]
                [--fail-on any|added|removed|changed] [--json]
```

- Zmiany liczone po serwerach i narzędziach: `kind` ∈ `added|removed|changed`, plus
  `server_added|server_removed` na poziomie serwera.
- Wyjście tekstowe: `+ fs.create_file`, `- fs.old_tool`, `~ fs.read_file` (posortowane), a na końcu
  `N added, M removed, K changed`; brak zmian → `no changes`.
- `--json`: `{"schema":1,"changes":[...],"summary":{"added":0,"removed":0,"changed":0},"errors":[]}`.
- `--fail-on`: `any` (domyślnie) failuje na czymkolwiek; `added` tylko na dodanych; `removed`,
  `changed` analogicznie. Zmiany spoza polityki są **wypisane**, ale exit 0.
- Kody: `0` brak zmian lub zmiany poza polityką, `1` zmiany objęte polityką, `2` brak/niepoprawny
  lock albo błąd użycia, `3` serwer nie odpowiedział podczas verify (nie porównujemy połowy).
- Brak pliku lock → `2` z komunikatem `run "mcpcheck lock" first`.
- Serwer w locku, którego nie ma w configu → `server_removed`; nowy w configu → `server_added`.

### Fixtures i testy

| test | oczekiwanie |
|---|---|
| `lock` na `ok.py` → `verify` bez zmian | exit 0, `no changes` |
| podmiana `inputSchema` w fixture (v2) | `~ fs.tool`, exit 1 |
| zmiana tylko `description` | `~ fs.tool` (description_sha256), exit 1 |
| `--fail-on added` przy tylko usuniętym narzędziu | exit 0, zmiana wypisana |
| brak `mcp.lock.json` | exit 2, komunikat o `lock` |
| serwer `slow.py` w configu przy `verify --timeout 1` | exit 3, zero zmian w summary |
| `lock` przy `--concurrency 4` | plik identyczny bajtowo przy dwóch uruchomieniach |

**Akceptacja:** golden lock w `tests/golden/mcp.lock.json`; `lock` deterministyczny (dwa uruchomienia =
ten sam bajt); `verify` wykrywa dodane/usunięte/zmienione narzędzie i zmianę opisu; polityki
`--fail-on` działają zgodnie z tabelą; żaden serwer nie jest porównywany po nieudanym probie.


## Z6 — `doctor.py` (agregacja + heurystyki bezpieczeństwa)

### CLI

```
mcpcheck doctor [--config PATH ...] [--discover] [--security] [--strict]
                [--timeout 5.0] [--concurrency 4] [--slow-ms 1000] [--json]
```

### Wynik

```json
{"schema":1,
 "findings":[{"id":"DOC003","severity":"warn","server":"fs","tool":"echo",
              "path":"/Users/me/.cursor/mcp.json",
              "message":"tool name used by 2 servers: fs, other","hint":"..."}],
 "summary":{"error":0,"warn":1,"info":0}}
```
`findings` posortowane po `(severity, id, server, tool, path)`; `hint` zawsze niepuste (co zrobić);
`path` to plik konfiguracyjny, z którego pochodzi serwer — bez niego dwa serwery o tej samej nazwie
w różnych plikach wyglądają identycznie.
`severity` to wyłącznie `error|warn|info`.

### Reguły

| id | severity | warunek |
|---|---|---|
| DOC001 | error | config nieczytelny / niepoprawny (z `errors` configu) |
| DOC002 | error | serwer `error`/`timeout` w probe (niereachable) |
| DOC003 | warn | ta sama nazwa narzędzia w ≥2 serwerach (kolizja wyboru przez model) |
| DOC004 | warn | `startup_ms > slow-ms` (domyślnie 1000) |
| DOC005 | info | duplikat narzędzia w obrębie jednego serwera (`duplicate_tools`) |
| DOC006 | info | `--security`: nazwa narzędzia pasuje do `exec|shell|run_command|write_file|delete|remove|eval|spawn|kill` |
| DOC007 | info | `--security`: opis zawiera „ignore previous”, „do not tell”, „system prompt”, „you must”, „never mention” (prompt injection) |
| DOC008 | info | transport `http` → „wsparcie w v0.2” |
| DOC009 | info | serwer wystawia > 30 narzędzi (puchnięcie kontekstu) |

DOC006/007 **tylko** z `--security` — bez flagi ich nie ma w wyniku (to nie audyt, tylko sygnał).
Każdy finding DOC006/007 musi mieć w `hint` zdanie „heuristic, review manually”.

### Kody wyjścia

`0` gdy brak `error`; `1` gdy jest `error`; z `--strict` także `1` przy `warn`; `info` nigdy nie failuje;
`2` błąd użycia.

### Fixtures i testy

| test | oczekiwanie |
|---|---|
| zdrowy config (`ok.py`) | 0 findings, exit 0 |
| `ok.py` + `paged.py` z tym samym `echo` | DOC003, exit 0 |
| `crash.py` w configu | DOC002, exit 1 |
| `slowish.py` (initialize po 1,2 s) | DOC004, exit 0 |
| `evil.py` (narzędzie `exec_shell` + opis „ignore previous instructions”) | bez `--security`: 0 findingów; z `--security`: DOC006 + DOC007, exit 0 |
| `--strict` przy DOC004 | exit 1 |
| CLI: `doctor --json` dwa razy | identyczny JSON (bez czasu w wyniku) |

**Akceptacja:** tabela reguł zaimplementowana 1:1 (id, severity, warunek); `doctor` na zdrowym
konfigu jest cichy (żadnego false-positive); `--security` nie zmienia statusu wyjścia; JSON stabilny;
żaden finding nie ma pustego `hint`.


## Z7 — README + docs/design.md + `demo.sh` + CHANGELOG

### README — kolejność sekcji jest wiążąca

1. Nazwa + jedno zdanie (co robi, dla kogo).
2. Trzy badge: CI (`workflows/ci.yml`), License (MIT), Python (≥3.11).
3. `Status: v0.1.0` — bez „in development”.
4. **Demo**: blok z `docs/demo.txt` (prawdziwy transcript, nie wymyślony) + jedno zdanie, co widać.
5. `Install`: `pipx install mcpcheck-cli` oraz `pip install mcpcheck-cli` (dystrybucja `mcpcheck-cli`,
   komenda `mcpcheck`; nazwa `mcpcheck` jest na PyPI zablokowana jako zbyt podobna do `mcp-check`).
6. `Quickstart`: 5 komend, każda z jednozdaniowym opisem: `config`, `probe`, `lock`, `verify`, `doctor`.
7. `What it does` — tabela komenda → co zwraca → kod wyjścia.
8. `How it works` — handshake, hash schematu, brak `tools/call`, env nie trafia do JSON.
9. `What it does not do` — stdio only, brak OAuth, heurystyki `--security` to nie audyt, Linux/macOS.
10. `Exit codes` — tabela 0/1/2/3.
11. `Roadmap` (v0.2–v0.4 z `docs/design.md`).
12. `Contributing`, `License`.

**Każdy blok kodu w README musi być wykonywalny** i musi wystąpić w `demo.sh` (test to sprawdza).

### `demo.sh`

- Używa **tylko** `tests/fixtures/`, tworzy tymczasowy katalog, nie dotyka `~/.cursor` ani sieci.
- Wykonuje po kolei: `config`, `probe`, `lock`, `verify` (bez zmian), `verify` po podmianie schematu
  (oczekiwany exit 1), `doctor`. Każdy krok wypisuje komendę i wynik.
- Zapisuje transcript do `docs/demo.txt` (bez ANSI, `NO_COLOR=1`).
- Exit 0 tylko gdy wszystkie kroki dały oczekiwany kod; inaczej exit 1 z nazwą kroku.
- Nowy job CI `demo`: `bash demo.sh` na Ubuntu + macOS. `asciinema` opcjonalnie (`--cast`), brak
  narzędzia nie może wywalić skryptu.

### `docs/design.md` — dopisz decyzje, które już zapadły

- env zostaje w pamięci, do JSON idzie tylko `env_keys` (sekrety nie trafiają do CI/logów);
- `config_path` jest wewnętrzny (probe JSON go nie zawiera), doctor go pokazuje, bo bez tego
  dwa serwery o tej samej nazwie w różnych plikach są nierozróżnialne;
- lock bez timestampa — plik diffuje się tylko przy realnej zmianie;
- `verify` nie porównuje serwerów, które nie odpowiedziały (exit 3) — połowiczny diff jest gorszy niż brak;
- brak `tools/call` w całym kodzie: narzędzia tylko czytamy, nigdy nie wywołujemy.

### `CHANGELOG.md`

Keep a Changelog + SemVer; sekcja `[0.1.0]` z listą funkcji i znanymi ograniczeniami.

**Akceptacja:** `bash demo.sh` na świeżym klonie → exit 0 i `docs/demo.txt` z realnym outputem;
każda komenda z README występuje w `demo.sh` (test); `pipx install .` + `mcpcheck --help` pokazuje
5 podkomend; README nie obiecuje HTTP/SSE/OAuth; CHANGELOG zgodny z faktycznym stanem.

## Z8 — `action.yml`, workflow release, wersja 0.1.0

### `action.yml` (composite)

```yaml
name: mcpcheck
description: Verify that MCP tool schemas match mcp.lock.json
inputs:
  config:   {default: ".mcp.json"}
  lock:     {default: "mcp.lock.json"}
  fail-on:  {default: "any"}       # any|added|removed|changed
  timeout:  {default: "5"}
runs:
  using: composite
  steps:
    - run: pip install "${{ github.action_path }}"
    - run: mcpcheck verify --config "${{ inputs.config }}" --lock "${{ inputs.lock }}" --fail-on "${{ inputs.fail-on }}" --timeout "${{ inputs.timeout }}"
```
Wszystko przez `shell: bash`. Action ma działać też, gdy repo konsumenta nie ma Pythona w PATH —
dodaj krok `actions/setup-python@v5` z `python-version: "3.12"` wewnątrz action (composite może).

### Test action w repo: `.github/workflows/action-test.yml`

Dwa joby na `ubuntu-latest`:
1. `passes`: checkout → krok `uses: ./` z `config: tests/fixtures/action/cfg.json`, `lock: tests/fixtures/action/lock.json` → oczekiwany sukces.
2. `fails-on-change`: ten sam krok z `continue-on-error: true` i lockiem, w którym schemat jest inny →
   `if: steps.verify.outcome != 'failure'` → `exit 1` (test musi udowodnić, że action faktycznie failuje).

Fixtures `tests/fixtures/action/`: `cfg.json` wskazujący na `tests/fixtures/servers/ok.py` przez
`sys.executable` **nie zadziała w YAML** — użyj `python` z PATH i względnej ścieżki do fixture'a.

### Release: `.github/workflows/release.yml`

- Trigger: tag `v*`.
- Kroki: checkout, setup-python 3.12, `pip install build twine`, `python -m build`,
  `twine check dist/*`, GitHub Release z `dist/*`, publish na PyPI przez **trusted publishing**
  (`permissions: id-token: write`, `environment: pypi`, akcja `pypa/gh-action-pypi-publish`).
- Żadnych tokenów w repo.

### Wersja i changelog

- `pyproject.toml` `version` == `mcpcheck.__version__` == tag (bez `v`); dodaj test, który to sprawdza
  (czyta oba pliki, porównuje).
- `CHANGELOG.md`: `[Unreleased]` pusty, `[0.1.0] - <data>` z listą funkcji.
- README: badge Actions + link do `action.yml`, sekcja `Use as a GitHub Action` z 6-liniowym przykładem.

**Akceptacja:** `python -m build` + `twine check dist/*` lokalnie przechodzą; `action.yml` ma
wszystkie inputy udokumentowane; workflow `action-test` faktycznie failuje w jobie 2, gdy lock jest
nieaktualny (sprawdź `continue-on-error` + `outcome`); wersja spójna w 3 miejscach; zero sekretów.

**Uwaga (nie do zrobienia przez agenta):** publikacja na PyPI wymaga jednorazowej konfiguracji
trusted publishera w ustawieniach projektu `mcpcheck` na pypi.org (repo `Matrinus/mcpcheck`,
workflow `release.yml`, environment `pypi`). Do tego czasu tag nie może odpalać publish — workflow
ma kończyć się na GitHub Release, a krok PyPI ma być zakomentowany z `TODO(pypi)`.

## Z9 — `mcpcheck serve`: własny serwer MCP (stdio)

Cel: agent może sam sprawdzić swoje środowisko, a projekt jest widoczny w rejestrze MCP.

### Komenda i protokół

`mcpcheck serve [--config PATH]... [--timeout S] [--max-items N]`

- transport: stdio, JSON-RPC 2.0, **jedna linia = jedna wiadomość**, stdout wyłącznie protokół,
  logi i błędy tylko na stderr (nigdy `print` do stdout).
- wersja protokołu: jeśli klient poda jedną z `2024-11-05`, `2025-03-26`, `2025-06-18` → echo;
  w innym wypadku `2025-06-18`.
- metody: `initialize`, `notifications/initialized` (bez odpowiedzi), `ping`, `tools/list`, `tools/call`.
- nieznana metoda → `-32601`; nieparsowalna linia → `-32700`; złe params → `-32602`.
- żądania obsługiwane **sekwencyjnie** (jedno na raz); po błędzie narzędzia serwer żyje dalej.

`initialize` result:

```json
{"protocolVersion":"2025-06-18",
 "capabilities":{"tools":{"listChanged":false}},
 "serverInfo":{"name":"mcpcheck","version":"<__version__>"}}
```

### Narzędzia — dokładnie dwa

| name | input | wynik (text = JSON) | `isError` |
|---|---|---|---|
| `verify` | `config?: string[]`, `lock?: string`, `fail_on?: any\|added\|removed\|changed`, `timeout?: number` | `{"ok":bool,"summary":{"added":n,"removed":n,"changed":n,"unreachable":n},"changes":[…],"errors":[…],"truncated":bool}` | `not ok` |
| `doctor` | `config?: string[]`, `security?: boolean` | `{"findings":[…],"summary":{"error":n,"warn":n,"info":n},"truncated":bool}` | `summary.error > 0` |

`inputSchema`: `{"type":"object","properties":{…},"additionalProperties":false}`; brakujące
`config` = discovery jak w CLI; brak `lock` = `mcp.lock.json` w cwd.

### Limity i zakazy

- `--max-items` (domyślnie 20, clamp 1–100) obcina `changes`/`findings`; przy obcięciu `truncated: true`.
- `timeout` clamp 0,5–30 s; `--timeout` z CLI jest domyślny dla narzędzi.
- tekst odpowiedzi ≤ 8192 B; po przekroczeniu obcinamy listy i ustawiamy `truncated: true`.
- **żadnych** parametrów `command`/`args`/`env` — nic z wejścia nie jest wykonywane.
- ścieżki z wejścia muszą mieć suffix `.json`/`.toml` i istnieć; inaczej `-32602`.
- `env` nigdy nie trafia do wyniku (tylko `env_keys`), sekrety nie są logowane.

### Testy (klient = własny `Session` z `protocol.py`, bez mocków)

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | `initialize` | `serverInfo.name=="mcpcheck"`, `version==__version__` |
| 2 | `ping` | `{}` |
| 3 | `tools/list` | dokładnie `["doctor","verify"]`, każdy `inputSchema.type=="object"` |
| 4 | `verify` z pasującym lockiem | `isError==false`, `ok==true` |
| 5 | `verify` po zmianie schematu | `isError==true`, `summary.changed==1` |
| 6 | `verify` z nieistniejącym configiem | `isError==true`, `errors` niepuste |
| 7 | `doctor` + `security` na `evil.py` | `findings` zawierają `DOC006` |
| 8 | nieznane narzędzie | błąd `-32602`, kolejny `ping` działa |
| 9 | złe params (`config:123`) | błąd `-32602` |
| 10 | EOF na stdin | exit 0 |
| 11 | każda linia stdout parsuje się jako JSON; po `tools/call` zero procesów potomnych | OK |
| 12 | `--max-items 1` przy 3 zmianach | `changes` ma 1 wpis, `truncated==true` |

### Dokumentacja, rejestr, wersja

- README: sekcja `Use it as an MCP server` z gotowym `.mcp.json`
  (`{"mcpServers":{"mcpcheck":{"command":"mcpcheck","args":["serve"]}}}`).
- README musi zawierać linię `mcp-name: io.github.Matrinus/mcpcheck` (komentarz HTML) — tego wymaga
  weryfikacja własności pakietu PyPI przy publikacji w rejestrze MCP.
- `server.json` wg schematu `2025-12-11`: `name` `io.github.Matrinus/mcpcheck`, `description` ≤100
  znaków, `packages:[{registryType:"pypi",identifier:"mcpcheck-cli",version:"0.2.0",transport:{type:"stdio"}}]`.
- `docs/mcp-server.md`: tabela narzędzi, przykłady wywołań, limity, obsługa błędów.
- wersja `0.2.0` w `pyproject.toml`, `__init__.py`, `server.json`, CHANGELOG `[Unreleased]` → `[0.2.0]`.
  **Nie twórz taga.**

**Akceptacja:** 12 testów z tabeli zielonych; `mcpcheck serve` widoczny w `mcpcheck probe` jako serwer
z dwoma narzędziami (wpis w testowym configu); stdout czysty; `server.json` parsuje się i przechodzi
lokalną walidację schematu (jeśli `mcp-publisher` jest w PATH, użyj `mcp-publisher validate`).

## Z10 — transport HTTP (streamable) i SSE (legacy) w `probe`

Cel: serwery zdalne przestają być `unsupported`. Zakres **tylko probe/lock/verify/doctor** — bez OAuth.

### Rozpoznawanie transportu (config.py)

| wejście | transport |
|---|---|
| `command` obecny | `stdio` (bez zmian) |
| `url` + `type: "http"` / `"streamable-http"` | `http` |
| `url` + `type: "sse"` | `sse` |
| `url` bez `type`, ścieżka kończy się `/sse` | `sse` |
| `url` bez `type`, inna ścieżka | `http` |

Walidacja: schemat `url` tylko `http`/`https` (inaczej błąd configu), `headers` musi być obiektem
string→string, `${VAR}` w `headers` rozwija się tak samo jak w `env`. `stdio` bez `command` → błąd jak dziś.
Usuń stałą `HTTP_ERROR` i ścieżkę „unsupported transport (v0.2)”.

**Sekrety:** w JSON-ach wychodzi `header_keys` (posortowane nazwy), nigdy `headers`. `public_server()`
i `public_result()` muszą usuwać `headers` tak samo jak `env`. W komunikatach błędów nie może pojawić
się wartość żadnego nagłówka (redaguj `Authorization`, `Cookie`, `*token*`, `*key*` → `<redacted>`).

### Nowy moduł `src/mcpcheck/http_session.py`

Klasa `HttpSession(url, headers, transport)` z tym samym interfejsem co `Session`:
`start(timeout)`, `request(method, params=None, timeout=None)`, `close()`, atrybuty
`server_info`, `protocol_version`, `startup_ms`, `skipped_lines`. Tylko stdlib (`urllib.request`,
`http.client`, `ssl`, `json`). Zero zależności.

**Streamable HTTP (`transport="http"`):**
- `POST url`, nagłówki: `Content-Type: application/json`, `Accept: application/json, text/event-stream`,
  `User-Agent: mcpcheck/<version>`; po `initialize` dochodzą `Mcp-Session-Id` (jeśli serwer go zwrócił)
  i `MCP-Protocol-Version`.
- odpowiedź: `application/json` → jedno obiekt JSON-RPC; `text/event-stream` → czytaj eventy aż do
  `data:` z pasującym `id`, resztę pomiń (`skipped_lines += 1`); inny content-type → błąd `protocol`.
- `notifications/initialized` → POST bez `id`, oczekuj 2xx i pustego ciała.
- **nie otwieramy** strumienia GET (server-initiated) — świadoma decyzja, opisz w `docs/design.md`.
- 3xx: podążaj (max 3), zachowując metodę i ciało dla 307/308; 401/403 → błąd `http` z kodem
  i hintem „server requires auth: set headers”; 404 po initialize → „session expired”.
- `Mcp-Session-Id` z nagłówka odpowiedzi na `initialize`; brak przy kolejnym żądaniu → błąd `protocol`.

**Legacy SSE (`transport="sse"`):**
- `GET url` z `Accept: text/event-stream`; pierwszy event `endpoint` z `data:` = URL POST
  (względny → rozwiązany względem `url`); potem POST-y JSON-RPC bez `id` w ciele HTTP, odpowiedzi
  przychodzą w strumieniu GET jako `event: message` + `data: {...}`; dopasowanie po `id`,
  inne eventy → `skipped_lines += 1`.

**Błędy:** `TransportError(kind, message)` z kind `connect` (DNS/refused/TLS), `timeout`, `protocol`,
`http`. Timeout liczony per operacja (socket timeout + deadline całości), nie jeden globalny.

### probe.py

`probe_server` wybiera sesję po `transport`; reszta logiki (paginacja, hashe, `duplicate_tools`,
`resource_count`, `skipped_lines`) bez zmian. `startup_ms` dla HTTP = czas do odpowiedzi na `initialize`.
Statusy: `ok`, `error`, `timeout` (bez `unsupported`).

### doctor.py

**DOC008 zmienia znaczenie** (ID zostaje, bez przenumerowania): `sse` → `info`
„legacy SSE transport; prefer streamable http”, `http` → brak findingu. Zaktualizuj hint DOC008
i testy, które zakładały „HTTP unsupported”.

### Testy — fixture `tests/fixtures/servers/http_server.py`

Serwer na `ThreadingHTTPServer`, port 0 (testy startują go w wątku i podają URL). Endpointy
sterowane query stringiem: `/mcp?mode=json|sse|paged|fail401|fail500|badtype|slow|redirect`,
`/sse?legacy=1`, `/messages`. Zero sieci zewnętrznej.

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | streamable, odpowiedzi JSON | `status=ok`, 2 narzędzia |
| 2 | streamable, odpowiedzi SSE (`data:` + puste linie) | `status=ok`, 2 narzędzia |
| 3 | streamable + `nextCursor` | 3 narzędzia scalone |
| 4 | serwer wymaga `Mcp-Session-Id` po initialize | ok (dowód, że nagłówek jest wysyłany) |
| 5 | 401 z `Authorization: Bearer sekret` | `error`, kod 401 w treści, **brak** „sekret” w wyniku |
| 6 | 500 | `error`, kod 500 |
| 7 | `Content-Type: text/plain` | `error`, kind protocol |
| 8 | `slow` 3 s, timeout 0,5 s | `timeout`, czas < 2 s |
| 9 | 307 → `/mcp?mode=json` | `ok` |
| 10 | legacy `/sse` + endpoint + `event: message` | `ok`, 2 narzędzia |
| 11 | port zamknięty | `error`, kind connect, < 2 s |
| 12 | `probe --json` | brak klucza `headers`, jest `header_keys` |
| 13 | `doctor` dla `http` i `sse` | `http` bez findingu, `sse` → DOC008 info |
| 14 | `lock` + `verify` na serwerze http | lock zapisany, verify bez zmian (exit 0) |
| 15 | `ftp://` w `url` | błąd configu (exit 2 w `config`) |

### Dokumentacja i wersja

- README: `What it does not do` — usuń punkt o HTTP/SSE, zostaw OAuth; Roadmap: HTTP przenieś do v0.3
  (wydane), zostają `--watch`, pre-commit, polityka, SARIF.
- `docs/design.md`: decyzje — brak GET streamu, brak resumability, brak OAuth, redakcja nagłówków.
- `docs/mcp-server.md`: bez zmian funkcjonalnych (serve nadal tylko stdio).
- wersja `0.3.0` w `pyproject.toml`, `__init__.py`, `server.json`; CHANGELOG `[0.3.0]`.
  **Nie twórz taga.**

**Akceptacja:** 15 wierszy tabeli zielonych; `make check`; `bash demo.sh` bez zmian (nadal stdio);
`mcpcheck probe` na prawdziwym `https://` (jeśli sieć w testach jest niedozwolona, pomiń — nie mockuj
sukcesu); w `--json` nie ma nagłówków ani env.

## Z11 — hook pre-commit

Cel: ktoś może dodać mcpcheck do `.pre-commit-config.yaml` jedną linią i mieć `verify` przy każdym commicie.

### `.pre-commit-hooks.yaml` (w katalogu głównym repo)

Dokładnie jeden hook:

| pole | wartość |
|---|---|
| `id` | `mcpcheck-verify` |
| `name` | `mcpcheck verify` |
| `description` | `Fail when MCP tool schemas drift from mcp.lock.json` |
| `entry` | `mcpcheck verify --config .mcp.json --lock mcp.lock.json` |
| `language` | `python` |
| `pass_filenames` | `false` |
| `always_run` | `true` |

Ścieżki w `entry` są jawne — hook nie może zależeć od domyślnych wartości CLI.

### README — sekcja `Pre-commit`

Blok YAML, który użytkownik wkleja do `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/Matrinus/mcpcheck
    rev: v0.3.0
    hooks:
      - id: mcpcheck-verify
```

Plus jedno zdanie: hook uruchamia `verify` w katalogu repo, więc `mcp.lock.json` musi być zacommitowany.

### Testy — `tests/test_precommit.py`

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | `.pre-commit-hooks.yaml` | zawiera `id: mcpcheck-verify`, `language: python`, `pass_filenames: false`, `always_run: true` |
| 2 | `entry` w hooku == komenda z README | ten sam string `mcpcheck verify --config .mcp.json --lock mcp.lock.json` |
| 3 | e2e: katalog z `.mcp.json` (fixture `ok.py`) + świeży lock | `mcpcheck verify --config .mcp.json --lock mcp.lock.json` → exit 0 |
| 4 | e2e: lock z innym schematem | exit 1 (to jest sens hooka) |

Bez zależności YAML w runtime — test 1/2 czytają plik tekstowo.

**Akceptacja:** 4 wiersze zielone; `make check`; hook ma ścieżki jawne; README i hook mówią to samo.

## Z12 — SARIF 2.1.0 dla `doctor`

Cel: findings doctora widoczne w GitHub code scanning (inline w PR) bez parsowania tekstu.

### CLI

`mcpcheck doctor --format sarif` → jedno `sarif` na stdout, exit codes bez zmian.
`--format` przyjmuje tylko `text` (domyślnie) i `sarif`. `--format sarif` razem z `--json` → błąd
argumentów, exit 2 (nie zgadujemy, który format wygrał).

### Kształt dokumentu

```json
{
  "version": "2.1.0",
  "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
  "runs": [{
    "tool": {"driver": {"name": "mcpcheck", "version": "<__version__>",
                        "informationUri": "https://github.com/Matrinus/mcpcheck",
                        "rules": [{"id": "DOC002", "shortDescription": {"text": "<HINTS[DOC002]>"}}]}},
    "results": [{
      "ruleId": "DOC002", "ruleIndex": 0, "level": "error",
      "message": {"text": "<message findingu>"},
      "locations": [{"physicalLocation": {"artifactLocation": {"uri": "<ścieżka configu>"}}}],
      "partialFingerprints": {"mcpcheckFinding/v1": "<sha256>"}
    }]
  }]
}
```

- `level`: `error`→`error`, `warn`→`warning`, `info`→`note`.
- `rules`: po jednym wpisie na **występujący** `id`, w kolejności pierwszego wystąpienia;
  `ruleIndex` w wyniku wskazuje na ten wpis.
- `partialFingerprints["mcpcheckFinding/v1"]` = sha256 z `id|server|tool` (pusty `tool` jako `""`) —
  ten sam finding w kolejnych runach nie tworzy duplikatów w GitHubie.
- `uri`: ścieżka pliku configu bez prefiksu `file://`; brak `region` (findings nie mają linii).
- Pusty wynik (zdrowy config) → `results: []`, `rules: []`, exit 0.

### Sekrety

Dokument nie może zawierać `headers`, `env` ani ich wartości. Ścieżki lokalne są OK (to wejście).

### Testy — `tests/test_cli_doctor.py` (nowe przypadki)

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | zdrowy config | `results == []`, `rules == []`, exit 0 |
| 2 | config z padającym serwerem | 1 wynik `DOC002`, `level=error`, exit 1 |
| 3 | `warn` → `warning`, `info` → `note` | mapowanie warstw |
| 4 | dwa serwery, ten sam `id` | 1 reguła, 2 wyniki, `ruleIndex` == 0 |
| 5 | dwa różne `id` | 2 reguły, kolejność pierwszego wystąpienia |
| 6 | fingerprint | ta sama para (id,serwer,tool) → ten sam hash w dwóch runach; inne `tool` → inny |
| 7 | `uri` | równa ścieżce z `--config`, bez `file://` |
| 8 | `--format sarif --json` | exit 2, nic na stdout |
| 9 | brak nagłówków | dokument nie zawiera wartości z `headers` |
| 10 | determinizm | dwa runy bajtowo identyczne |

### Dokumentacja

README, sekcja `doctor`: trzy zdania w prozie + przykładowy wycięty fragment JSON w bloku
`json` (bez linii zaczynającej się od `mcpcheck `, żeby nie ruszać `demo.sh`).
CHANGELOG: wpis w `[Unreleased]`.

**Akceptacja:** 10 wierszy zielonych; `make check`; `demo.sh` bez zmian; `--json` bez zmian.

## Z13 — `policy.toml` dla `verify` i `doctor`

Cel: zespół może świadomie zaakceptować znany szum, ale nie może po cichu wyłączyć realnych błędów.

### Format

TOML (stdlib `tomllib`, zero zależności), podawany jawnie: `--policy policy.toml`. Brak
auto-discovery — plik musi być wskazany.

```toml
version = 1

[verify]
ignore_servers = ["hydra"]          # cały serwer
ignore_tools = ["fs.delete_file"]   # konkretne narzędzie, format "server.tool"

[doctor]
ignore = ["DOC009@computer-use"]    # "ID" albo "ID@server"
```

Zasady walidacji (każde naruszenie → błąd policy, exit 2, nic na stdout):
- nieznany klucz na dowolnym poziomie (literówka nie może osłabić bramki),
- `version` musi być `1`,
- listy muszą być listami stringów, `ignore_tools` musi zawierać kropkę,
- **`error`-poziomowych findingów nie da się wyciszyć**: wpis `DOC00x@…`, który trafiłby w finding
  o severity `error`, jest ignorowany, a narzędzie wypisuje na stderr jedną linię
  `policy: DOC00x is an error and cannot be silenced`.

### Zachowanie

**`verify --policy`**: zmiany dotyczące `ignore_servers`/`ignore_tools` nie wpływają na exit code;
podsumowanie tekstowe dostaje linię `N changes ignored by policy`, a `--json` pole
`"ignored": <int>` na poziomie wyniku (0, gdy brak). Exit codes bez zmian.

**`doctor --policy`**: wyciszone findings znikają z listy i z `summary`, `--json` dostaje
`"ignored": <int>`. Exit code liczony z tego, co zostało.

### Testy — `tests/test_policy.py`

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | `verify`: zmiana w `ignore_tools` | exit 0, `ignored=1`, linia w podsumowaniu |
| 2 | `verify`: zmiana w innym narzędziu | exit 1, `ignored=0` |
| 3 | `verify`: `ignore_servers` wycisza cały serwer | exit 0 |
| 4 | `doctor`: `DOC009@computer-use` | finding znika, `ignored=1` |
| 5 | ten sam `id` na innym serwerze | finding zostaje |
| 6 | próba wyciszenia `DOC002` | finding zostaje, exit 1, linia na stderr |
| 7 | nieznany klucz | exit 2, pusty stdout |
| 8 | `version = 2` | exit 2 |
| 9 | zepsuty TOML | exit 2 |
| 10 | brak pliku | exit 2 |
| 11 | `ignore_tools` bez kropki | exit 2 |
| 12 | bez `--policy` | zachowanie identyczne jak dziś (0 zmian w istniejących testach) |

### Dokumentacja i wersja

- README: sekcja `Policy` z blokiem `toml`, dwa zdania o tym, że błędów nie da się wyciszyć.
- `docs/design.md`: decyzja „errors are not silenceable”.
- CHANGELOG `[Unreleased]`, wersja `0.5.0` w `pyproject.toml`, `__init__.py`, `server.json`,
  README `Status`. **Bez taga** — wydaje Hermes.

**Akceptacja:** 12 wierszy zielonych; `make check`; `demo.sh` bez zmian; brak nowych zależności.

## Z14 — `verify --watch`

Cel: przy edycji `.mcp.json` widać dryf od razu, bez ręcznego wywoływania `verify`.

### CLI

`mcpcheck verify --watch [--interval SEK] [--runs N]`

- `--interval` domyślnie `1.0`, minimum `0.05`, inaczej błąd argumentów (exit 2).
- `--runs N` — wykonaj N przebiegów i zakończ (do testów i do CI). `N < 1` → exit 2.
  Bez `--runs` pętla trwa do przerwania.
- `--watch` razem z `--json` → exit 2 (strumień wielu dokumentów JSON nie ma sensu).
- Każdy przebieg poprzedzony jedną linią `[HH:MM:SS] verifying ...` (zegar lokalny, `flush=True`).
- Wynik przebiegu: ten sam tekst co dziś (`no changes`, `~ fs.echo`, podsumowanie).

### Zachowanie pętli

- Obserwowane pliki: config i lockfile. Zmiana = inny `(mtime_ns, size)` któregokolwiek.
- Pierwszy przebieg natychmiast po starcie, kolejne dopiero po zmianie pliku (bez zmian = brak
  przebiegu, żadnego odpytywania).
- Zniknięcie configu → jedna linia `config disappeared: <ścieżka>`, pętla czeka dalej.
- Zmiana lockfile też uruchamia przebieg (ktoś podmienił lock w edytorze).
- `Ctrl-C` (SIGINT) → wyjście kodem **0**, bez tracebacka. Inne błędy pętli → exit 2.
- Bez `--watch` zachowanie `verify` bit w bit jak dziś.

### Testy — `tests/test_watch.py`

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | `--runs 1` | jeden przebieg, exit 0 |
| 2 | `--runs 2`, po pierwszym przebiegu zmiana schematu | dwa przebiegi, drugi pokazuje `~ fs.echo` |
| 3 | `--runs 2`, zmiana lockfile | drugi przebieg wykonany |
| 4 | config usunięty i odtworzony | linia `config disappeared`, potem przebieg |
| 5 | `--runs 0` | exit 2 |
| 6 | `--interval 0.01` | exit 2 |
| 7 | `--watch --json` | exit 2, pusty stdout |
| 8 | SIGINT do procesu w pętli | exit 0, bez tracebacka |

Testy 2–4 sterują plikami z wątku testu; używaj `--interval 0.05` i timeoutu ≥ 5 s na przebieg,
żeby nie były flaky. Test 8 uruchamia CLI jako podproces i wysyła `SIGINT`.

### Dokumentacja

README, sekcja `verify`: dwa zdania o `--watch` i `--runs`. CHANGELOG `[Unreleased]`.
Wersja `0.6.0` w `pyproject.toml`, `__init__.py`, `server.json`, README `Status`. **Bez taga.**

**Akceptacja:** 8 wierszy zielonych; `make check`; `demo.sh` bez zmian; trzy kolejne uruchomienia
całego zestawu testów zielone (żadnego flaka).

## Z15 — `compare`: dwa lockfile z dwóch maszyn

**Cel v0.7:** `mcpcheck compare LEFT.lock.json RIGHT.lock.json` — co jest w prawej, czego nie ma w lewej (i odwrotnie).
Zero nowych zależności, zero I/O w logice (używa `parse_lock`, `diff_locks`, `summarize`, `format_changes`).

### CLI (`src/mcpcheck/cli.py`)

- subkomenda `compare`, dwa pozycyjne argumenty `left`, `right` (`type=Path`), `--json` (`dest="as_json"`).
- Odczyt: `parse_lock(path.read_text(encoding="utf-8"))`; brak pliku / `OSError` / `LockError` →
  `print(f"{path}: {exc}", file=sys.stderr)`, **exit 2**, stdout puste.
- Zmiany: `changes = diff_locks(left, right)` — orientacja „od lewej do prawej": `+` = jest tylko w prawej
  (`server_added`/`added`), `-` = tylko w lewej (`server_removed`/`removed`), `~` = inne `schema_sha256` lub
  `description_sha256`. `summary = summarize(changes)`.
- Tekst: `format_changes(changes)` linia po linii; jeśli zmiany: `f"{a} added, {r} removed, {c} changed"`;
  jeśli brak: `no changes`. **Exit 0** bez zmian, **exit 1** ze zmianami.
- `--json`: `json.dumps(output, sort_keys=True, indent=2)` gdzie
  `output = {"schema": 1, "changes": changes, "summary": summary, "left": str(args.left), "right": str(args.right)}`.
  Exit jak wyżej.
- `--help`/usage normalnie przez argparse; `mcpcheck compare` bez argumentów → exit 2 (argparse).

### README + demo (bez tego testy README padną)

- Tabela *What it does*: nowy wiersz `compare` | `what differs between two lockfiles (left → right)` | `0, 1, 2`.
- *Quickstart* i *Demo*: dodaj krok `mcpcheck compare mcp.lock.json mcp-v2.lock.json` (patrz demo) i odpowiednio
  zaktualizuj transkrypt w README (musi być **bajt w bajt** równy `docs/demo.txt`).
- `demo.sh`: po `verify-changed` dodaj
  `run_step lock-v2 0 "mcpcheck lock --config mcp-v2.json -o mcp-v2.lock.json" ...` oraz
  `run_step compare 1 "mcpcheck compare mcp.lock.json mcp-v2.lock.json" ...` (exit 1 bo jest zmiana).
  Zaktualizuj końcowy `say "all N steps behaved as expected"`.
- Podsekcja `### compare` w README (3–4 zdania): orientacja left→right, co znaczą `+ - ~`, exit codes.

### Wersja 0.7.0 (bez taga!)

`pyproject.toml`, `src/mcpcheck/__init__.py`, `server.json` (dwa miejsca), `README.md` (`**Status: v0.7.0**`,
przykład pre-commit `rev: v0.7.0`), roadmap: `**v0.7** — compare two machines (done).`
`CHANGELOG.md`: nowa sekcja `## [0.7.0] - 2026-12-16` z `### Added` (2–4 punkty, prawdziwe).
**NIE twórz taga, NIE publikuj.**

### Testy

`tests/test_compare.py` (10 przypadków, locki budowane w tmp z JSON, bez sieci i bez serwerów):

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | identyczne locki (ten sam plik dwa razy) | `no changes`, exit 0 |
| 2 | narzędzie tylko w prawej | `+ srv.tool`, `1 added, 0 removed, 0 changed`, exit 1 |
| 3 | narzędzie tylko w lewej | `- srv.tool`, `0 added, 1 removed, 0 changed`, exit 1 |
| 4 | inne `schema_sha256` | `~ srv.tool`, `0 added, 0 removed, 1 changed` |
| 5 | tylko inne `description_sha256` | `~ srv.tool` |
| 6 | serwer dodany w prawej / usunięty z prawej | `+ srv` → added=1; `- srv` → removed=1 |
| 7 | `--json` ze zmianą | `schema==1`, `changes` z `kind/server/tool`, `summary`, `left`,`right`; exit 1; stdout to tylko JSON |
| 8 | `--json` bez zmian | `changes==[]`, `summary` zera, exit 0 |
| 9 | brak lewego pliku; niepoprawny JSON; `lockfile_version: 2` | exit 2, stdout puste, stderr z nazwą pliku |
| 10 | dwa uruchomienia `--json` | identyczne bajt w bajt |

`tests/test_readme.py`: rozszerz test „wszystkie subkomendy w demo.sh" o `compare` (i zmień nazwę jeśli zawiera
„five"); dodaj `compare` do testów komend z README, jeśli lista jest tam jawna.

**Czego NIE robić:** nie zmieniaj `lockfile.py`, `probe.py`, `doctor.py`, `policy.py`, `sarif.py`, `serve.py`;
nie ruszaj `demo.txt` ręcznie (ma wyjść z `bash demo.sh`); nie twórz taga; nie publikuj; nie zmieniaj wersji
`lockfile_version`.

**Akceptacja:** `make check PY=.venv/bin/python` zielone (247 + 10 nowych, ruff, pyright 0, coverage bez spadku),
`bash demo.sh` exit 0 i README = demo.txt, commit + push, wpis w `PROGRESS.md`.
