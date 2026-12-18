"""README stays in the Z7 contract: section order, demo transcript, runnable commands."""

from __future__ import annotations

import re
from pathlib import Path

import mcpcheck

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
DEMO = (ROOT / "docs" / "demo.txt").read_text(encoding="utf-8")
DEMO_SH = (ROOT / "demo.sh").read_text(encoding="utf-8")

SECTIONS = [
    "## Demo",
    "## Install",
    "## Quickstart",
    "## What it does",
    "## How it works",
    "## What it does not do",
    "## Exit codes",
    "## Roadmap",
    "## Contributing",
    "## License",
]


def _headings() -> list[str]:
    return [line for line in README.splitlines() if line.startswith("#")]


def _fenced_blocks() -> list[str]:
    blocks: list[str] = []
    current: list[str] | None = None
    for line in README.splitlines():
        if line.startswith("```"):
            if current is None:
                current = []
            else:
                blocks.append("\n".join(current))
                current = None
        elif current is not None:
            current.append(line)
    return blocks


def test_sections_are_in_the_required_order() -> None:
    headings = _headings()
    assert headings[0] == "# mcpcheck"
    positions = [headings.index(section) for section in SECTIONS]
    assert positions == sorted(positions)


def test_title_status_and_three_badges() -> None:
    head = README.split("## Demo")[0]
    assert f"**Status: v{mcpcheck.__version__}**" in head
    assert "workflows/ci.yml/badge.svg" in head
    assert "license-MIT-blue" in head
    assert "python-3.11" in head
    assert "in development" not in README.lower()


def _without_timings(text: str) -> str:
    """Startup time is measured, so it differs on every run; nothing else may."""
    return re.sub(r"\b\d+ms\b", "<n>ms", text)


def test_demo_block_is_the_real_transcript() -> None:
    after_demo = README.split("## Demo", 1)[1]
    block = after_demo.split("```text", 1)[1].split("```", 1)[0]
    assert _without_timings(block.strip("\n")) == _without_timings(DEMO.strip("\n"))


def test_every_readme_command_is_in_demo_sh() -> None:
    commands = []
    for block in _fenced_blocks():
        for line in block.splitlines():
            line = re.sub(r"\s+#.*$", "", line.removeprefix("$ ")).rstrip()
            if re.match(r"^(mcpcheck|pipx|pip) ", line):
                commands.append(line)
    assert len(commands) >= 7
    missing = [command for command in commands if command not in DEMO_SH]
    assert missing == []


def test_demo_sh_covers_all_six_subcommands() -> None:
    for subcommand in ("config", "probe", "lock", "verify", "doctor", "compare"):
        assert f"mcpcheck {subcommand} " in DEMO_SH


def test_pre_commit_rev_matches_the_package_version() -> None:
    """`rev:` must name a tag that actually contains the hook file."""
    readme = (ROOT / "README.md").read_text()
    rev = re.search(r"rev: v(\d+\.\d+\.\d+)", readme)
    assert rev is not None
    assert rev.group(1) == mcpcheck.__version__


def test_action_snippet_pins_the_package_version() -> None:
    """The `uses:` example must point at a tag that exists, like the hook rev."""
    readme = (ROOT / "README.md").read_text()
    uses = re.search(r"uses: Matrinus/mcpcheck@v(\d+\.\d+\.\d+)", readme)
    assert uses is not None
    assert uses.group(1) == mcpcheck.__version__
