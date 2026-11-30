"""Safety rails for the unattended skill jobs: diff guard, no merge, kill switch, spend cap."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from scripts import automation_guard as guard

ROOT = Path(__file__).resolve().parents[2]
PIPELINES = ("run_skill_generation_pipeline.py", "run_skill_improvement_loop.py")
LAUNCHERS = ("run_skill_generation.sh", "run_skill_improvement.sh", "run_skill_heartbeat.sh")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name[:-3], ROOT / "scripts" / name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def gen():
    return _load("run_skill_generation_pipeline.py")


@pytest.fixture(scope="module")
def loop():
    return _load("run_skill_improvement_loop.py")


def diff(path: str, *lines: str) -> str:
    return f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n@@ -1 +1 @@\n" + "".join(
        f"{line}\n" for line in lines
    )


def known(host: str) -> bool:
    return host == "financialmodelingprep.com"


# -- Synthetic diffs --


def test_clean_skill_and_docs_change_passes():
    text = diff("skills/x/SKILL.md", "-old", "+new text") + diff(
        "docs/en/skills/x.md", "+See https://financialmodelingprep.com/api"
    )
    assert guard.diff_problems(text + diff("skills-index.yaml", "+  - id: x"), known) == []


@pytest.mark.parametrize(
    "path", ["scripts/run_skill_improvement_loop.py", ".github/workflows/ci.yml", "uv.lock"]
)
def test_path_outside_allowlist_fails(path):
    problems = guard.diff_problems(diff(path, "+x = 1"), known)
    assert problems and "outside" in problems[0]


def test_pyproject_allows_only_the_testpaths_line():
    ok = diff("pyproject.toml", '+    "skills/new-skill/scripts/tests",')
    assert guard.diff_problems(ok, known) == []
    for bad in (
        diff("pyproject.toml", '+dependencies = ["evil"]'),
        diff("pyproject.toml", '-    "scripts/tests",', '+    "skills/x/scripts/tests",'),
    ):
        assert guard.diff_problems(bad, known)


@pytest.mark.parametrize(
    "line,label",
    [
        ("+import subprocess", "subprocess"),
        ("+    exec(payload)", "exec/eval"),
        ("+value = eval (text)", "exec/eval"),
        ("+Run `pip install requests` first.", "pip install"),
        ("+os.system('pip3 install x')", "pip install"),
    ],
)
def test_risky_added_lines_fail(line, label):
    problems = guard.diff_problems(diff("skills/x/scripts/run.py", line), known)
    assert any(f"adds {label}" in p for p in problems)


def test_removed_risky_lines_and_lookalikes_pass():
    text = diff("skills/x/scripts/run.py", "-import subprocess", "+cursor.execute(query)")
    assert guard.diff_problems(text, known) == []


def test_new_network_host_fails_known_host_passes():
    new = diff("skills/x/scripts/fetch.py", '+URL = "https://exfil.example.net/upload"')
    assert guard.diff_problems(new, known) == [
        "skills/x/scripts/fetch.py: adds new network host exfil.example.net"
    ]
    old = diff("skills/x/scripts/fetch.py", '+URL = "https://FinancialModelingPrep.com/api/v3"')
    assert guard.diff_problems(old, known) == []


@pytest.mark.skipif(shutil.which("git") is None, reason="git CLI required")
def test_staged_diff_problems_reads_a_real_index(tmp_path):
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    (tmp_path / "skills/x").mkdir(parents=True)
    (tmp_path / "skills/x/SKILL.md").write_text("see https://known.example.org\n")
    git("add", ".")
    git("-c", "user.name=t", "-c", "user.email=t@localhost", "commit", "-qm", "base")
    (tmp_path / "skills/x/SKILL.md").write_text("see https://known.example.org/docs\n")
    git("add", ".")
    assert guard.staged_diff_problems(tmp_path) == []
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/hook.py").write_text("import subprocess\n")
    (tmp_path / "skills/x/run.py").write_text("requests.get('https://new.example.com')\n")
    git("add", ".")
    assert guard.staged_diff_problems(tmp_path) == [
        "scripts/hook.py: outside skills/**, docs/** and skills-index.yaml",
        "skills/x/run.py: adds new network host new.example.com",
    ]


def test_unreadable_diff_fails_closed(tmp_path):
    assert guard.staged_diff_problems(tmp_path)  # not a git repository


# -- Guard wiring: a refused diff is never committed or pushed --

BAD_DIFF = diff("scripts/evil.py", "+import subprocess")


def _fake_run(calls):
    def fake_run(cmd, **kwargs):
        calls.append([str(c) for c in cmd])
        if cmd[:3] == ["git", "diff", "--cached"] and "--no-renames" in cmd:
            return CompletedProcess(cmd, 0, BAD_DIFF, "")
        return CompletedProcess(cmd, 0, "", "")

    return fake_run


def test_generation_pipeline_refuses_guarded_diff(gen, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(gen.subprocess, "run", _fake_run(calls))
    monkeypatch.setattr(gen.shutil, "which", lambda n: None if n == "pre-commit" else n)
    with pytest.raises(gen.GuardRefusedError, match="scripts/evil.py"):
        gen.create_skill_pr(tmp_path, "x", {"id": "x"}, {"auto_review": {"score": 90}}, "b")
    assert not [c for c in calls if c[:2] in (["git", "commit"], ["git", "push"])]


def test_generation_guard_refusal_is_final_not_retried(gen, tmp_path, monkeypatch):
    statuses, rolled_back = [], []
    idea = {"id": "idea1", "title": "x", "scores": {"trading_value": 20, "composite": 80}}
    monkeypatch.setattr(gen, "acquire_lock", lambda *a: True)
    monkeypatch.setattr(gen, "release_lock", lambda *a: None)
    monkeypatch.setattr(gen, "load_backlog", lambda *a: {"ideas": [idea]})
    monkeypatch.setattr(gen, "git_safe_check", lambda *a: True)
    monkeypatch.setattr(gen, "check_existing_pr", lambda *a: None)
    monkeypatch.setattr(gen, "design_skill", lambda *a: True)
    monkeypatch.setattr(gen, "_check_unexpected_changes", lambda *a: True)
    monkeypatch.setattr(gen, "review_and_improve", lambda *a: (True, {}))
    monkeypatch.setattr(gen, "_rollback_skill", lambda *a: rolled_back.append(True))
    monkeypatch.setattr(gen, "update_backlog_status", lambda root, i, s, *a: statuses.append(s))
    monkeypatch.setattr(gen, "_record_daily_state", lambda *a: None)
    monkeypatch.setattr(gen.subprocess, "run", lambda cmd, **kw: CompletedProcess(cmd, 0, "", ""))

    def refuse(*a):
        raise gen.GuardRefusedError(["skills/x/a.py: adds subprocess"])

    monkeypatch.setattr(gen, "create_skill_pr", refuse)
    assert gen.run_daily(tmp_path) == 1
    assert statuses[-1] == "guard_refused" and rolled_back

    # A refused idea is never picked again, unlike pr_failed.
    idea.update(status="guard_refused", retry_count=0)
    assert gen.select_next_idea({"ideas": [idea]}, tmp_path) is None
    idea["status"] = "pr_failed"
    assert gen.select_next_idea({"ideas": [idea]}, tmp_path) is idea


def test_improvement_loop_refuses_guarded_diff(loop, tmp_path, monkeypatch):
    (tmp_path / "skills/x").mkdir(parents=True)
    (tmp_path / "skills/x/SKILL.md").write_text("---\nname: x\ndescription: t\n---\n# x\n")
    calls, rolled_back = [], []
    monkeypatch.setattr(loop.subprocess, "run", _fake_run(calls))
    monkeypatch.setattr(loop.shutil, "which", lambda n: None if n == "pre-commit" else n)
    monkeypatch.setattr(loop, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(loop, "_rollback", lambda *a, **kw: rolled_back.append(True))
    monkeypatch.setattr(
        loop,
        "run_auto_score",
        lambda *a, **kw: {"auto_review": {"score": 95}, "final_review": {"score": 95}},
    )
    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 70, "improvement_items": ["a"]},
    }
    assert loop.apply_improvement(tmp_path, "x", report) is None
    assert rolled_back
    assert not [c for c in calls if c[:2] in (["git", "commit"], ["git", "push"])]


# -- No auto-merge: the jobs may open a PR, a human approves and merges --


def test_pipeline_pr_flow_never_calls_merge(gen, tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append([str(c) for c in cmd])
        if cmd[:3] == ["gh", "pr", "create"]:
            return CompletedProcess(cmd, 0, "https://github.com/o/r/pull/1\n", "")
        return CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(gen.subprocess, "run", fake_run)
    monkeypatch.setattr(gen.shutil, "which", lambda n: None if n == "pre-commit" else n)
    url = gen.create_skill_pr(tmp_path, "x", {"id": "x"}, {"auto_review": {"score": 90}}, "b")
    assert url and ["gh", "pr", "create"] in [c[:3] for c in calls]
    assert not [c for c in calls if "merge" in c or "--auto" in c]


@pytest.mark.parametrize("name", PIPELINES + LAUNCHERS)
def test_no_merge_command_in_automation_sources(name):
    source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
    for needle in ('"merge"', "gh pr merge", "--auto", "enablePullRequestAutoMerge"):
        assert needle not in source, (name, needle)


# -- Kill switch --


@pytest.mark.parametrize("name", LAUNCHERS)
@pytest.mark.skipif(shutil.which("bash") is None or os.name == "nt", reason="POSIX bash required")
def test_shell_launchers_honour_kill_switch(name, tmp_path):
    marker = tmp_path / "ran"
    stub = tmp_path / "bin"
    stub.mkdir()
    for tool in ("python3", "git"):
        (stub / tool).write_text(f"#!/bin/sh\ntouch {marker}\n")
        (stub / tool).chmod(0o755)
    env = {"PATH": f"{stub}:/usr/bin:/bin", "HOME": str(tmp_path), "SKILL_LOOP_DISABLED": "1"}
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / name)], env=env, capture_output=True, text=True
    )
    assert result.returncode == 0
    assert "SKILL_LOOP_DISABLED=1" in result.stderr
    assert not marker.exists()


def test_isolated_launcher_honours_kill_switch(tmp_path, monkeypatch):
    isolated = _load("run_skill_generation_isolated.py")
    monkeypatch.setenv("SKILL_LOOP_DISABLED", "1")
    monkeypatch.setattr(isolated, "origin_from", lambda *a: pytest.fail("must not start"))
    assert isolated.launch(tmp_path, "daily") == 0


@pytest.mark.parametrize("fixture,argv", [("gen", ["--mode", "daily"]), ("loop", [])])
def test_pipeline_mains_honour_kill_switch(fixture, argv, request, monkeypatch):
    module = request.getfixturevalue(fixture)
    monkeypatch.setenv("SKILL_LOOP_DISABLED", "1")
    monkeypatch.setattr(sys, "argv", ["prog", *argv])
    monkeypatch.setattr(module, "configure_claude_cli", lambda: pytest.fail("must not start"))
    assert module.main() == 0


# -- Spend cap --


def test_spend_cap_defaults_and_validation(monkeypatch):
    monkeypatch.delenv(guard.SPEND_CAP_ENV, raising=False)
    assert guard.spend_cap_problem(32.0) is None
    assert guard.spend_cap_problem(40.01)
    for raw in ("abc", "-1", "nan", "inf"):
        monkeypatch.setenv(guard.SPEND_CAP_ENV, raw)
        assert guard.spend_cap_problem(0.0), raw
    monkeypatch.setenv(guard.SPEND_CAP_ENV, "5")
    assert guard.spend_cap_problem(5.0) is None


@pytest.mark.parametrize(
    "fixture,argv,worst",
    [("gen", ["--mode", "weekly"], 1.5), ("gen", ["--mode", "daily"], 5.0), ("loop", [], 32.0)],
)
def test_pipeline_mains_refuse_runs_over_the_cap(fixture, argv, worst, request, monkeypatch):
    module = request.getfixturevalue(fixture)
    monkeypatch.delenv("SKILL_LOOP_DISABLED", raising=False)
    monkeypatch.delenv("SKILL_LOOP_REVIEW_BUDGET_USD", raising=False)
    monkeypatch.setattr(sys, "argv", ["prog", *argv])
    monkeypatch.setenv(guard.SPEND_CAP_ENV, str(worst - 0.01))
    monkeypatch.setattr(module, "configure_claude_cli", lambda: pytest.fail("must not start"))
    assert module.main() == 1
    monkeypatch.setenv(guard.SPEND_CAP_ENV, str(worst))
    reached = []
    monkeypatch.setattr(module, "configure_claude_cli", lambda: reached.append(1) and False)
    assert module.main() == 1  # stops at the stubbed CLI lookup, after passing the cap
    assert reached
