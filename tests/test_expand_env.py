from __future__ import annotations

import pytest

from mcpcheck.config import ConfigError, expand_env


def test_set_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCPCHECK_TOKEN", "secret")
    assert expand_env("${MCPCHECK_TOKEN}") == "secret"


def test_missing_variable_without_default() -> None:
    with pytest.raises(ConfigError) as excinfo:
        expand_env("${MCPCHECK_MISSING}")
    assert excinfo.value.key == "MCPCHECK_MISSING"
    assert excinfo.value.message == "unset variable: MCPCHECK_MISSING"


def test_missing_variable_with_default() -> None:
    assert expand_env("${MCPCHECK_MISSING:-fallback}") == "fallback"


def test_missing_variable_with_empty_default() -> None:
    assert expand_env("${MCPCHECK_MISSING:-}") == ""


def test_default_ignored_when_variable_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCPCHECK_TOKEN", "secret")
    assert expand_env("${MCPCHECK_TOKEN:-fallback}") == "secret"


def test_lowercase_missing_variable_raises() -> None:
    with pytest.raises(ConfigError) as excinfo:
        expand_env("${mcpcheck_missing}")
    assert excinfo.value.key == "mcpcheck_missing"


def test_bare_dollar_variable_is_not_expanded() -> None:
    assert expand_env("$HOME") == "$HOME"


def test_two_variables_are_concatenated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MCPCHECK_A", "a")
    monkeypatch.setenv("MCPCHECK_B", "b")
    assert expand_env("${MCPCHECK_A}${MCPCHECK_B}") == "ab"
