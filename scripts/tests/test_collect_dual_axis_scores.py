"""Tests for the deterministic dual-axis score collector and its workflow."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
ROOT = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import collect_dual_axis_scores as collector  # noqa: E402
import generate_quality_dashboard as dashboard  # noqa: E402


def _write_skill(root: Path, skill_id: str) -> None:
    skill_dir = root / "skills" / skill_id
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"""---
name: {skill_id}
description: Test skill {skill_id}.
---

# {skill_id}

## When to Use

Use it for testing.

## Prerequisites

None.

## Workflow

1. Run it.

## Output

A report.

## Resources

None.
""",
        encoding="utf-8",
    )


def _write_index(root: Path, ids: list[str]) -> None:
    (root / "skills-index.yaml").write_text(
        yaml.safe_dump({"schema_version": 1, "skills": [{"id": i, "status": "beta"} for i in ids]}),
        encoding="utf-8",
    )


def make_project(
    root: Path, ids: tuple[str, ...] = ("alpha", "beta"), *, with_reviewer: bool = True
) -> Path:
    _write_index(root, list(ids))
    for skill_id in ids:
        _write_skill(root, skill_id)
    if with_reviewer:
        source = ROOT / collector.REVIEWER_RELATIVE
        target = root / collector.REVIEWER_RELATIVE
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    return root


class FakeReviewer:
    def __init__(self, results: dict[str, object]) -> None:
        self.results = results

    def score_skill(self, *, project_root: Path, skill_file: Path, skip_tests: bool):
        assert skip_tests is True
        assert skill_file.is_absolute()
        assert project_root.is_absolute()
        result = self.results[skill_file.parent.name]
        if isinstance(result, Exception):
            raise result
        return result


def test_report_uses_real_reviewer_and_sorted_scores(tmp_path: Path, monkeypatch) -> None:
    root = make_project(tmp_path)
    monkeypatch.setattr(collector, "_commit", lambda _root: None)
    report = collector.build_report(root, generated_at="2026-12-20T00:00:00Z")
    assert report["schema_version"] == 1
    assert report["generated_at"] == "2026-12-20T00:00:00Z"
    assert report["method"] == collector.DUAL_AXIS_METHOD
    assert report["commit"] is None
    assert [row["id"] for row in report["scores"]] == ["alpha", "beta"]
    assert all(
        isinstance(row["score"], int) and 0 <= row["score"] <= 100 for row in report["scores"]
    )


def test_cli_writes_report_and_creates_output_parent(tmp_path: Path, capsys, monkeypatch) -> None:
    root = make_project(tmp_path)
    monkeypatch.setattr(collector, "_commit", lambda _root: None)
    assert collector.main(["--project-root", str(root), "--output", "reports/out.json"]) == 0
    output = root / "reports/out.json"
    assert output.is_file()
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["method"] == collector.DUAL_AXIS_METHOD
    assert len(report["scores"]) == 2
    assert "wrote:" in capsys.readouterr().out


def test_empty_skills_directory_fails_without_writing(tmp_path: Path, capsys) -> None:
    _write_index(tmp_path, ["alpha"])
    output = tmp_path / "reports/out.json"
    assert collector.main(["--project-root", str(tmp_path), "--output", str(output)]) == 1
    assert not output.exists()
    assert "Error:" in capsys.readouterr().err


def test_catalog_directory_mismatch_is_rejected(tmp_path: Path) -> None:
    root = make_project(tmp_path, ids=("alpha", "beta"))
    shutil.rmtree(root / "skills" / "beta")
    with pytest.raises(ValueError, match="skills-index.yaml disagree"):
        collector.collect_scores(root)


def test_missing_reviewer_fails_cleanly_and_preserves_prior_output(tmp_path: Path, capsys) -> None:
    root = make_project(tmp_path, with_reviewer=False)
    output = root / "reports/out.json"
    output.parent.mkdir(parents=True)
    output.write_text("sentinel", encoding="utf-8")
    assert collector.main(["--project-root", str(root), "--output", str(output)]) == 1
    assert output.read_text(encoding="utf-8") == "sentinel"
    assert "reviewer script not found" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("result", "message"),
    [
        ("not-a-dict", "no report"),
        ({"skill_name": "wrong", "score": 80}, "returned 'wrong'"),
        ({"skill_name": "alpha", "score": True}, "invalid score"),
        ({"skill_name": "alpha", "score": 80.5}, "invalid score"),
        ({"skill_name": "alpha", "score": -1}, "invalid score"),
        ({"skill_name": "alpha", "score": 101}, "invalid score"),
        ({"skill_name": "alpha"}, "invalid score"),
        (RuntimeError("scoring failed"), "scoring failed"),
    ],
)
def test_invalid_reviewer_results_are_rejected(tmp_path: Path, result, message) -> None:
    root = make_project(tmp_path, ids=("alpha",))
    reviewer = FakeReviewer({"alpha": result})
    with pytest.raises((ValueError, RuntimeError), match=message):
        collector.collect_scores(root, reviewer=reviewer)


def test_method_constant_matches_generator() -> None:
    assert collector.DUAL_AXIS_METHOD == dashboard.DUAL_AXIS_METHOD
    assert dashboard.DUAL_AXIS_BANDS == ("90-100", "80-89", "70-79", "below-70")


def test_commit_requires_absolute_git_path(tmp_path, monkeypatch):
    for path in (None, "bin/git"):
        monkeypatch.setattr(collector.shutil, "which", lambda _name, path=path: path)
        assert collector._commit(tmp_path) is None


def test_commit_resolves_from_a_git_repository(tmp_path: Path, monkeypatch) -> None:
    # A pre-push hook exports GIT_DIR. Never let fixture writes target the caller.
    for key in tuple(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    root = make_project(tmp_path)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-q",
            "-m",
            "init",
        ],
        cwd=root,
        check=True,
    )
    assert (root / ".git" / "HEAD").is_file()
    commit = collector._commit(root)
    assert isinstance(commit, str) and len(commit) == 40


def test_require_commit_fails_when_commit_is_unavailable(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    root = make_project(tmp_path)
    monkeypatch.setattr(collector, "_commit", lambda _root: None)
    output = root / "reports/out.json"
    assert (
        collector.main(["--project-root", str(root), "--output", str(output), "--require-commit"])
        == 1
    )
    assert not output.exists()
    assert "repository commit is required" in capsys.readouterr().err


def test_workflow_is_pinned_and_uploads_the_report() -> None:
    config = yaml.load(
        (ROOT / ".github/workflows/dual-axis-score-report.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    assert config["permissions"] == {"contents": "read"}
    assert "schedule" in config["on"] and "workflow_dispatch" in config["on"]
    assert config["on"]["schedule"] == [{"cron": "17 6 * * 0"}]
    assert config["concurrency"] == {
        "group": "dual-axis-score-report",
        "cancel-in-progress": "false",
    }
    job = config["jobs"]["report"]
    assert job["if"] == "github.ref == 'refs/heads/main'"
    assert job["runs-on"] == "ubuntu-latest"
    assert job["timeout-minutes"] == "15"
    steps = job["steps"]
    checkout = next(step for step in steps if "actions/checkout@" in step.get("uses", ""))
    assert checkout["uses"].startswith("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1")
    assert checkout["with"] == {"persist-credentials": "false"}
    setup_python = next(step for step in steps if "actions/setup-python@" in step.get("uses", ""))
    assert setup_python["uses"].startswith(
        "actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0"
    )
    assert setup_python["with"]["python-version"] == "3.11"
    setup_uv = next(step for step in steps if "astral-sh/setup-uv@" in step.get("uses", ""))
    assert setup_uv["uses"].startswith(
        "astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951"
    )
    assert setup_uv["with"]["version"] == "0.12.10"
    runs = [step.get("run", "") for step in steps]
    assert "uv sync --locked --no-install-project --extra dev" in runs
    assert any("test_collect_dual_axis_scores.py" in run for run in runs)
    assert any(
        "scripts/collect_dual_axis_scores.py" in run and "--require-commit" in run for run in runs
    )
    upload = next(step for step in steps if "actions/upload-artifact@" in step.get("uses", ""))
    assert upload["uses"].startswith(
        "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9"
    )
    assert upload["with"] == {
        "name": "dual-axis-score-report",
        "path": "reports/dual-axis-score-report.json",
        "if-no-files-found": "error",
        "retention-days": "30",
    }
