"""Tests for the read-only sensitive-path summary (issue #1226)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import report_sensitive_paths as rsp  # noqa: E402

CODEOWNERS = ROOT / ".github" / "CODEOWNERS"
RULES = rsp.parse_codeowners(CODEOWNERS.read_text(encoding="utf-8"))


def _run(files: list[dict]) -> str:
    return rsp.render(rsp.classify(files, RULES))


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("**/requirements*.txt", "requirements.txt", True),
        ("**/requirements*.txt", "skills/x/scripts/requirements-dev.txt", True),
        ("**/requirements*.txt", "skills/x/requirements.md", False),
        ("/scripts/hooks/", "scripts/hooks/a.py", True),
        ("/scripts/hooks/", "scripts/hooks/sub/a.py", True),
        ("/scripts/hooks/", "scripts/hooks_extra.py", False),
        ("/uv.lock", "uv.lock", True),
        ("/uv.lock", "docs/uv.lock", False),
        ("/.github/workflows/", "docs/en/index.md", False),
    ],
)
def test_pattern_matching(pattern: str, path: str, expected: bool) -> None:
    (rule,) = rsp.parse_codeowners(f"{pattern} @tradermonty\n")
    assert rsp.matches(rule, path) is expected


def test_star_does_not_cross_slash() -> None:
    (rule,) = rsp.parse_codeowners("**/requirements*.txt @tradermonty\n")
    assert not rsp.matches(rule, "skills/requirements/x.txt")


@pytest.mark.parametrize(
    "line",
    ["!/uv.lock @tradermonty", "/docs/[ab].md @tradermonty", "docs/ @tradermonty", "/uv.lock"],
)
def test_unsupported_lines_are_rejected(line: str) -> None:
    with pytest.raises(ValueError):
        rsp.parse_codeowners(line + "\n")


@pytest.mark.parametrize(
    ("change", "flagged"),
    [
        (
            {"filename": ".github/workflows/ci.yml", "status": "modified"},
            ".github/workflows/ci.yml",
        ),
        (
            {"filename": "config/security-exceptions.json", "status": "modified"},
            "config/security-exceptions.json",
        ),
        (
            {"filename": "scripts/build_directory_edition.py", "status": "modified"},
            "scripts/build_directory_edition.py",
        ),
        ({"filename": "uv.lock", "status": "modified"}, "uv.lock"),
        ({"filename": "scripts/hooks/check_x.py", "status": "removed"}, "scripts/hooks/check_x.py"),
        (
            {
                "filename": "docs/check_x.py",
                "status": "renamed",
                "previous_filename": "scripts/hooks/check_x.py",
            },
            "scripts/hooks/check_x.py",
        ),
        (
            {
                "filename": ".github/workflows/new.yml",
                "status": "renamed",
                "previous_filename": "docs/new.yml",
            },
            ".github/workflows/new.yml",
        ),
        (
            {"filename": "skills/position-sizer/requirements.txt", "status": "modified"},
            "skills/position-sizer/requirements.txt",
        ),
        ({"filename": "scripts/hooks/check_x.py", "status": "changed"}, "`changed`"),
        (
            {"filename": "AGENTS.md", "status": "copied", "previous_filename": "CLAUDE.md"},
            "`copied`",
        ),
        ({"filename": "CLAUDE.md", "status": "something-new"}, "`something-new`"),
    ],
)
def test_representative_sensitive_changes(change: dict, flagged: str) -> None:
    out = _run([change])
    assert "No sensitive paths changed" not in out
    assert flagged in out


def test_unrelated_docs_change_is_not_flagged() -> None:
    out = _run([{"filename": "docs/en/index.md", "status": "modified", "previous_filename": None}])
    assert "No sensitive paths changed." in out


@pytest.mark.parametrize(
    "name", [".github/workflows/a`|b\n| injected | row |\r.yml", ".github/workflows/a\\|b.yml"]
)
def test_hostile_filename_cannot_break_the_table(name: str) -> None:
    out = _run([{"filename": name, "status": "added"}])
    rows = [line for line in out.splitlines() if line.startswith("|")]
    assert len(rows) == 3  # header, separator, one data row
    assert ".github/workflows/a" in rows[2]
    assert rows[2].count("`") == 6  # three code spans, none closed early
    # GFM splits cells on every unescaped pipe, even inside code spans.
    assert len(re.split(r"(?<!\\)\|", rows[2].strip().strip("|"))) == 3
    assert "\\|" in rows[2]
    assert "\r" not in out


def test_committed_codeowners_is_valid_and_matches_tracked_files() -> None:
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    assert RULES
    for rule in RULES:
        assert rule.owners == ("@tradermonty",)
        assert any(rsp.matches(rule, path) for path in tracked), rule.pattern


def test_cli_reads_json_lines(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    files = tmp_path / "files.jsonl"
    files.write_text(
        json.dumps({"filename": "uv.lock", "status": "modified", "previous_filename": None}) + "\n",
        encoding="utf-8",
    )
    assert rsp.main(["--codeowners", str(CODEOWNERS), "--files", str(files)]) == 0
    assert "`uv.lock`" in capsys.readouterr().out


def test_cli_rejects_bad_codeowners(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    owners = tmp_path / "CODEOWNERS"
    owners.write_text("docs/ @tradermonty\n", encoding="utf-8")
    files = tmp_path / "files.jsonl"
    files.write_text("", encoding="utf-8")
    assert rsp.main(["--codeowners", str(owners), "--files", str(files)]) == 1
    assert "unsupported" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("count", "before_head", "after_base", "duplicate", "complete"),
    [
        (3000, "head", "base", False, True),
        (3001, "head", "base", False, False),
        (3000, "stale", "base", False, False),
        (3000, "head", "new", False, False),
        (3000, "head", "base", True, False),
    ],
)
def test_pr_snapshot(tmp_path, capsys, count, before_head, after_base, duplicate, complete):
    files = tmp_path / "files.jsonl"
    names = [f"docs/{i}.md" for i in range(3000)]
    if duplicate:
        names[-1] = names[0]
    files.write_text(
        "".join(json.dumps({"filename": name}) + "\n" for name in names), encoding="utf-8"
    )
    before, after = tmp_path / "before", tmp_path / "after"
    for path, base, head in [(before, "base", before_head), (after, after_base, "head")]:
        path.write_text(json.dumps(dict(base=base, head=head, count=count)), encoding="utf-8")
    args = ["--codeowners", str(CODEOWNERS), "--files", str(files)]
    assert rsp.main(args + ["--snapshot", "base", "head", str(before), str(after)]) == 0
    output = capsys.readouterr().out
    assert ("No sensitive paths changed" in output) == complete
    assert ("Review incomplete" in output) != complete
