# Progress log

Task | files | measurement | numbers | commit
---- | ----- | ----------- | ------- | ------
Z1 | pyproject.toml, Makefile, src/mcpcheck/__init__.py, src/mcpcheck/cli.py, src/mcpcheck/config.py, tests/test_config.py, tests/test_config_io.py, tests/fixtures/*.json, .github/workflows/ci.yml, PROGRESS.md | make check (ruff + pyright + pytest) + git push + pip install -e ".[dev]" + mcpcheck --version + pytest --cov | 0 errors, 17 tests passed (incl. __version__), 79% coverage, mcpcheck 0.1.0, 6-job CI | 2230d7d
