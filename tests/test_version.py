"""The version is declared once per artifact; it must not drift."""

from __future__ import annotations

import tomllib
from pathlib import Path

import mcpcheck

ROOT = Path(__file__).resolve().parent.parent


def _version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]


def test_pyproject_version_matches_package_version() -> None:
    assert _version() == mcpcheck.__version__


def test_readme_and_changelog_announce_the_same_version() -> None:
    version = _version()
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"Status: v{version}" in readme
    assert f"## [{version}]" in changelog
