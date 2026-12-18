"""Observe the actual first-parent lifecycle in disposable offline repositories."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard_beta import beta_since


def git(root, *args, when="2026-05-01T00:00:00Z"):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when)
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True, env=env
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-b", "main")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.invalid")
    return root


def catalog(root, rows, when="2026-05-01T00:00:00Z"):
    (root / "skills-index.yaml").write_text("skills: " + rows + "\n", encoding="utf-8")
    git(root, "add", "skills-index.yaml")
    git(root, "commit", "-m", "catalog update", when=when)
    return git(root, "rev-parse", "HEAD")


def test_reentry_uses_latest_contiguous_period_and_leaves_initial_beta_unknown(repo):
    catalog(repo, "[{id: original, status: beta}, {id: a, status: beta}]")
    catalog(repo, "[{id: original, status: beta}, {id: a, status: production}]")
    catalog(
        repo, "[{id: original, status: beta}, {id: a, status: beta}]", "2026-05-02T19:00:00-07:00"
    )
    sha = catalog(
        repo,
        "[{id: original, status: beta}, {id: a, status: beta}, {id: b, status: beta}]",
        "2026-05-04T00:00:00Z",
    )
    assert beta_since(repo, sha, {"original", "a", "b", "missing"}) == {
        "a": "2026-05-03",
        "b": "2026-05-04",
    }


def test_first_parent_uses_merge_and_ignores_unpublished_branch_dates(repo):
    catalog(repo, "[{id: a, status: experimental}]")
    git(repo, "switch", "-c", "feature")
    catalog(repo, "[{id: a, status: beta}]", "2026-05-02T00:00:00Z")
    git(repo, "switch", "main")
    git(repo, "merge", "--no-ff", "--no-edit", "feature", when="2026-05-05T00:00:00Z")
    assert beta_since(repo, git(repo, "rev-parse", "HEAD"), {"a"}) == {"a": "2026-05-05"}


def test_shallow_history_or_uncommitted_catalog_cannot_prove_dates(repo):
    catalog(repo, "[]")
    sha = catalog(repo, "[{id: a, status: beta}]")
    shallow = repo.parent / "shallow"
    git(repo, "clone", "--depth=1", repo.as_uri(), str(shallow))
    assert beta_since(shallow, sha, {"a"}) == {}
    (repo / "skills-index.yaml").write_text("skills: []\n", encoding="utf-8")
    assert beta_since(repo, sha, {"a"}) == {}


@pytest.mark.parametrize(
    "invalid",
    [
        "[invalid",
        "[{id: a, status: beta, status: production}]",
        "[{id: a, status: beta}, {id: a, status: production}]",
        "[{id: a, status: unknown}]",
        "[{id: a}]",
    ],
)
def test_never_infer_a_transition_from_ambiguous_history(repo, invalid):
    catalog(repo, "[]")
    catalog(repo, invalid)
    sha = catalog(repo, "[{id: a, status: beta}]")
    assert beta_since(repo, sha, {"a"}) == {}


def test_partial_history_only_keeps_proven_transitions(repo):
    catalog(repo, "[{id: a, status: unknown}]")
    catalog(repo, "[{id: a, status: beta}]")
    sha = catalog(repo, "[{id: a, status: beta}, {id: b, status: beta}]", "2026-05-03T00:00:00Z")
    assert beta_since(repo, sha, {"a", "b"}) == {"b": "2026-05-03"}
