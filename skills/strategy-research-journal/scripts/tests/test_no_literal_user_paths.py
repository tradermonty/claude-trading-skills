"""Committed code, references, examples and docs never carry a literal home directory."""

import re
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
REPO = SKILL.parents[1]
# Assembled from parts so this test file does not contain a literal prefix either.
PATTERN = re.compile("(?:/" + "Users" + "/|/" + "home" + "/|[A-Za-z]:[\\\\/]+" + "Users" + ")")
SUFFIXES = (".py", ".md", ".json", ".jsonl", ".txt", ".sha256")


def _files():
    for sub in ("scripts", "references", "assets"):
        for path in (SKILL / sub).rglob("*"):
            if path.is_file() and path.suffix in SUFFIXES and "__pycache__" not in path.parts:
                yield path
    yield SKILL / "SKILL.md"
    yield SKILL / "requirements.txt"
    for lang in ("en", "ja"):
        guide = REPO / "docs" / lang / "skills" / "strategy-research-journal.md"
        if guide.exists():
            yield guide


def test_no_literal_user_paths_anywhere():
    offenders = []
    for path in _files():
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if PATTERN.search(line):
                offenders.append(f"{path.relative_to(REPO)}:{number}")
    assert offenders == []
