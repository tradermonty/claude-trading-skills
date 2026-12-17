"""Scripts must parse as Python 3.9 and avoid newer runtime features."""

import ast
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]


def _sources():
    return sorted(SCRIPTS.glob("*.py")) + sorted(Path(__file__).parent.glob("*.py"))


def test_parses_as_python_39():
    for path in _sources():
        ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 9))


def test_no_match_statement_or_strict_zip_or_utc_constant():
    for path in SCRIPTS.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            assert type(node).__name__ != "Match", path.name
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "zip":
                assert not any(k.arg == "strict" for k in node.keywords), path.name
            if isinstance(node, ast.Attribute) and node.attr == "UTC":
                raise AssertionError(path.name + " uses datetime.UTC")


def test_future_annotations_in_every_script():
    for path in SCRIPTS.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "from __future__ import annotations" in text, path.name


def test_no_fromisoformat_on_datetimes():
    for path in SCRIPTS.glob("*.py"):
        assert "datetime.fromisoformat" not in path.read_text(encoding="utf-8"), path.name
