"""Tests for the skill improvement loop orchestrator."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def loop_module():
    """Load run_skill_improvement_loop.py as a module."""
    script_path = Path(__file__).resolve().parents[1] / "run_skill_improvement_loop.py"
    spec = importlib.util.spec_from_file_location("run_skill_improvement_loop", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Failed to load run_skill_improvement_loop.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _make_skill(project_root: Path, name: str) -> None:
    """Create a minimal skill directory."""
    skill_dir = project_root / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: test\n---\n# {name}\n",
        encoding="utf-8",
    )


# ── Lock tests ──


def test_acquire_lock_creates_file(loop_module, tmp_path: Path):
    assert loop_module.acquire_lock(tmp_path) is True
    lock_path = tmp_path / loop_module.LOCK_FILE
    assert lock_path.exists()
    assert lock_path.read_text().strip() == str(os.getpid())
    loop_module.release_lock(tmp_path)
    assert not lock_path.exists()


def test_acquire_lock_rejects_running_pid(loop_module, tmp_path: Path):
    lock_path = tmp_path / loop_module.LOCK_FILE
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(str(os.getpid()))  # Current PID is alive

    assert loop_module.acquire_lock(tmp_path) is False
    lock_path.unlink()


def test_acquire_lock_removes_stale(loop_module, tmp_path: Path):
    lock_path = tmp_path / loop_module.LOCK_FILE
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text("999999999")  # Unlikely to be a real PID

    assert loop_module.acquire_lock(tmp_path) is True
    loop_module.release_lock(tmp_path)


# ── State tests ──


def test_load_state_empty(loop_module, tmp_path: Path):
    state = loop_module.load_state(tmp_path)
    assert state == {"last_skill_index": -1, "history": []}


def test_save_and_load_state(loop_module, tmp_path: Path):
    state = {"last_skill_index": 2, "history": [{"skill": "a", "score": 80}]}
    loop_module.save_state(tmp_path, state)

    loaded = loop_module.load_state(tmp_path)
    assert loaded["last_skill_index"] == 2
    assert loaded["history"][0]["skill"] == "a"


def test_save_state_trims_history(loop_module, tmp_path: Path):
    state = {
        "last_skill_index": 0,
        "history": [{"i": i} for i in range(100)],
    }
    loop_module.save_state(tmp_path, state)
    loaded = loop_module.load_state(tmp_path)
    assert len(loaded["history"]) == loop_module.HISTORY_LIMIT


# ── Skill discovery tests ──


def test_discover_skills_excludes_reviewer(loop_module, tmp_path: Path):
    _make_skill(tmp_path, "alpha-skill")
    _make_skill(tmp_path, "beta-skill")
    _make_skill(tmp_path, loop_module.SELF_SKILL_NAME)

    skills = loop_module.discover_skills(tmp_path)
    assert loop_module.SELF_SKILL_NAME not in skills
    assert "alpha-skill" in skills
    assert "beta-skill" in skills


def test_discover_skills_ignores_dirs_without_skill_md(loop_module, tmp_path: Path):
    (tmp_path / "skills" / "no-skill-md").mkdir(parents=True)
    _make_skill(tmp_path, "valid-skill")

    skills = loop_module.discover_skills(tmp_path)
    assert "valid-skill" in skills
    assert "no-skill-md" not in skills


def _write_edition(root: Path, text: str) -> None:
    (root / "directory").mkdir(parents=True, exist_ok=True)
    (root / "directory" / "edition.json").write_text(text, encoding="utf-8")


def test_discover_skills_skips_directory_edition_skills(loop_module, tmp_path: Path):
    _make_skill(tmp_path, "alpha-skill")
    _make_skill(tmp_path, "edition-skill")
    _write_edition(tmp_path, '{"skills": ["edition-skill"]}')

    skills = loop_module.discover_skills(tmp_path)
    assert skills == ["alpha-skill"]


@pytest.mark.parametrize("text", [None, "{not json", '["a"]', '{"skills": "x"}', '{"skills": [1]}'])
def test_discover_skills_skips_nothing_when_edition_manifest_is_unusable(
    loop_module, tmp_path: Path, caplog, text
):
    _make_skill(tmp_path, "alpha-skill")
    _make_skill(tmp_path, "edition-skill")
    if text is not None:
        _write_edition(tmp_path, text)

    with caplog.at_level("WARNING", logger="skill_improvement"):
        skills = loop_module.discover_skills(tmp_path)
    assert skills == ["alpha-skill", "edition-skill"]
    assert any("edition.json" in record.getMessage() for record in caplog.records)


# ── Pick next skill (round-robin) ──


def test_pick_next_skill_round_robin(loop_module):
    skills = ["a", "b", "c"]
    state = {"last_skill_index": -1, "history": []}

    picks = []
    for _ in range(5):
        pick = loop_module.pick_next_skill(skills, state)
        picks.append(pick)
    assert picks == ["a", "b", "c", "a", "b"]


def test_pick_next_skill_empty(loop_module):
    state = {"last_skill_index": 0}
    assert loop_module.pick_next_skill([], state) is None


# ── Git safe check ──


def test_git_safe_check_dirty_tree(loop_module, tmp_path: Path, monkeypatch):
    """Dirty working tree should fail."""

    def fake_run(cmd, **kwargs):
        if "status" in cmd:
            from subprocess import CompletedProcess

            return CompletedProcess(cmd, 0, " M dirty.py\n", "")
        return CompletedProcess(cmd, 0, "main\n", "")

    import subprocess as sp

    monkeypatch.setattr(sp, "run", fake_run)
    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)

    assert loop_module.git_safe_check(tmp_path) is False


def test_is_safe_dirty_tree_reports_only(loop_module):
    """Tracked changes only under reports/ and logs/ are safe."""
    assert loop_module._is_safe_dirty_tree(" M reports/summary.md\n M logs/run.log\n") is True


def test_is_safe_dirty_tree_blocks_source_files(loop_module):
    """Tracked changes to source files are blocked."""
    assert loop_module._is_safe_dirty_tree(" M scripts/run_skill_improvement_loop.py\n") is False


def test_is_safe_dirty_tree_blocks_untracked(loop_module):
    """Untracked files are always blocked, even under reports/."""
    assert loop_module._is_safe_dirty_tree("?? reports/new_report.md\n") is False


def test_is_safe_dirty_tree_mixed(loop_module):
    """Mixed safe and unsafe files should block."""
    output = " M reports/summary.md\n M skills/foo/SKILL.md\n"
    assert loop_module._is_safe_dirty_tree(output) is False


def test_is_safe_dirty_tree_allows_untracked_state(loop_module):
    """Untracked files under state/ are allowed (new thesis files)."""
    assert loop_module._is_safe_dirty_tree("?? state/theses/new.yaml\n") is True


def test_is_safe_dirty_tree_allows_untracked_state_journal(loop_module):
    """Untracked files under state/journal/ are allowed."""
    assert loop_module._is_safe_dirty_tree("?? state/journal/pm_new.md\n") is True


def test_is_safe_dirty_tree_blocks_untracked_skills(loop_module):
    """Untracked files under skills/ are still blocked."""
    assert loop_module._is_safe_dirty_tree("?? skills/new/SKILL.md\n") is False


def test_is_safe_dirty_tree_allows_tracked_state(loop_module):
    """Tracked changes under state/ are allowed."""
    assert loop_module._is_safe_dirty_tree(" M state/theses/_index.json\n") is True


def test_git_safe_check_safe_dirty_passes(loop_module, tmp_path: Path, monkeypatch):
    """Dirty tree with only reports/ changes should pass."""
    call_count = [0]

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        call_count[0] += 1
        if "status" in cmd:
            return CompletedProcess(cmd, 0, " M reports/summary.md\n", "")
        if "rev-parse" in cmd:
            return CompletedProcess(cmd, 0, "main\n", "")
        # git pull --ff-only
        return CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    assert loop_module.git_safe_check(tmp_path) is True


def test_git_safe_check_not_on_main(loop_module, tmp_path: Path, monkeypatch):
    """Not on main branch should fail."""
    call_count = [0]

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        call_count[0] += 1
        if "status" in cmd:
            return CompletedProcess(cmd, 0, "", "")
        if "rev-parse" in cmd:
            return CompletedProcess(cmd, 0, "feature-branch\n", "")
        return CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    assert loop_module.git_safe_check(tmp_path) is False


# ── Dry-run mode ──


def test_dry_run_skips_improvement(loop_module, tmp_path: Path):
    """apply_improvement in dry-run mode should return None without side effects."""
    report = {"final_review": {"score": 70, "improvement_items": ["fix X"]}}
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=True)
    assert result is None


# ── Daily summary ──


def test_write_daily_summary_creates_file(loop_module, tmp_path: Path):
    report = {
        "final_review": {
            "score": 75,
            "findings": [{"severity": "high"}, {"severity": "low"}],
        },
    }
    loop_module.write_daily_summary(tmp_path, "test-skill", report, improved=False)

    summary_dir = tmp_path / loop_module.SUMMARY_DIR
    files = list(summary_dir.glob("*_summary.md"))
    assert len(files) == 1
    content = files[0].read_text(encoding="utf-8")
    assert "test-skill" in content
    assert "Score: 75/100" in content


def test_write_daily_summary_appends(loop_module, tmp_path: Path):
    report = {"final_review": {"score": 80, "findings": []}}
    loop_module.write_daily_summary(tmp_path, "skill-a", report, improved=True)
    loop_module.write_daily_summary(tmp_path, "skill-b", report, improved=False)

    summary_dir = tmp_path / loop_module.SUMMARY_DIR
    files = list(summary_dir.glob("*_summary.md"))
    assert len(files) == 1
    content = files[0].read_text(encoding="utf-8")
    assert "skill-a" in content
    assert "skill-b" in content


# ── JSON extraction tests ──


def test_extract_json_from_claude_simple(loop_module):
    """Simple JSON with score field is extracted."""
    raw = '{"score": 85, "summary": "good", "findings": []}'
    result = loop_module._extract_json_from_claude(raw, ["score"])
    assert result is not None
    assert result["score"] == 85


def test_extract_json_from_claude_wrapped(loop_module):
    """JSON wrapped in claude --output-format json envelope."""
    wrapper = json.dumps(
        {
            "result": 'Here is the review:\n{"score": 72, "summary": "ok", "findings": []}',
        }
    )
    result = loop_module._extract_json_from_claude(wrapper, ["score"])
    assert result is not None
    assert result["score"] == 72


def test_extract_json_from_claude_greedy_fix(loop_module):
    """Trailing JSON block should not cause greedy over-match."""
    # With greedy [\s\S]*, regex would span from first { to last },
    # capturing invalid JSON. Non-greedy stops at the first valid closing }.
    text = (
        "Here is the review:\n\n"
        '{"score": 90, "summary": "x", "findings": []}\n\n'
        'Some trailing text with {"other": "data"}'
    )
    result = loop_module._extract_json_from_claude(text, ["score"])
    assert result is not None
    assert result["score"] == 90


def test_extract_json_from_claude_nested_findings(loop_module):
    """JSON with nested objects in findings array is correctly extracted."""
    text = json.dumps(
        {
            "score": 65,
            "summary": "needs work",
            "findings": [
                {"severity": "high", "message": "missing {tests}", "improvement": "add tests"},
                {"severity": "low", "message": "ok", "improvement": "none"},
            ],
        }
    )
    result = loop_module._extract_json_from_claude(text, ["score"])
    assert result is not None
    assert result["score"] == 65
    assert len(result["findings"]) == 2


def test_extract_json_from_claude_nested_in_prose(loop_module):
    """JSON embedded in prose text is correctly extracted."""
    text = (
        "Here is my review of the skill:\n\n"
        + json.dumps(
            {
                "score": 78,
                "summary": "decent",
                "findings": [
                    {"severity": "medium", "message": "refactor", "improvement": "split"},
                ],
            }
        )
        + "\n\nLet me know if you need more details."
    )
    result = loop_module._extract_json_from_claude(text, ["score"])
    assert result is not None
    assert result["score"] == 78


def test_extract_json_from_claude_braces_in_string(loop_module):
    """Braces within string values don't break parsing."""
    text = json.dumps(
        {
            "score": 55,
            "summary": "missing {tests} in code",
            "findings": [
                {
                    "severity": "high",
                    "message": "no {unit} tests found",
                    "improvement": "add {pytest} tests",
                },
            ],
        }
    )
    result = loop_module._extract_json_from_claude(text, ["score"])
    assert result is not None
    assert result["score"] == 55
    assert "{tests}" in result["summary"]


def test_extract_json_from_claude_no_score(loop_module):
    """JSON without 'score' key returns None."""
    text = '{"summary": "review", "findings": []}'
    result = loop_module._extract_json_from_claude(text, ["score"])
    assert result is None


def test_extract_json_from_claude_empty_input(loop_module):
    """Empty input returns None."""
    result = loop_module._extract_json_from_claude("", ["score"])
    assert result is None


# ── LLM review fallback tests ──


def test_run_llm_review_falls_back_to_plain_json(loop_module, tmp_path, monkeypatch):
    """When --json-schema fails, run_llm_review falls back to plain-json mode."""
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("Review this skill", encoding="utf-8")

    call_count = [0]

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        call_count[0] += 1
        # First strategy (json-schema): all attempts fail
        if "--json-schema" in cmd:
            return CompletedProcess(cmd, 1, "", "schema error")
        # Second strategy (plain-json): succeeds
        response = json.dumps(
            {"result": json.dumps({"score": 78, "summary": "decent", "findings": []})}
        )
        return CompletedProcess(cmd, 0, response, "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")

    result = loop_module.run_llm_review(tmp_path, "test-skill", str(prompt_file))
    assert result is not None
    assert result["score"] == 78
    # json-schema attempts (CLAUDE_RETRIES + 1) + plain-json attempt(s)
    assert call_count[0] >= loop_module.CLAUDE_RETRIES + 2


def test_run_llm_review_plain_json_appends_schema_instruction(loop_module, tmp_path, monkeypatch):
    """Plain-json fallback appends schema instructions to prompt."""
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("Review this", encoding="utf-8")

    captured_inputs = []

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        captured_inputs.append(kwargs.get("input", ""))
        if "--json-schema" in cmd:
            return CompletedProcess(cmd, 1, "", "fail")
        # Plain-json mode: succeed on first attempt
        response = json.dumps(
            {"result": json.dumps({"score": 80, "summary": "ok", "findings": []})}
        )
        return CompletedProcess(cmd, 0, response, "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")

    loop_module.run_llm_review(tmp_path, "test-skill", str(prompt_file))

    # The last captured input should have the appended instructions
    plain_json_inputs = [i for i in captured_inputs if "IMPORTANT: Respond with" in i]
    assert len(plain_json_inputs) >= 1


# ── Log rotation tests ──


def test_rotate_logs_removes_old(loop_module, tmp_path: Path):
    """Log files older than retention period should be removed."""
    import time

    log_dir = tmp_path / loop_module.LOG_DIR
    log_dir.mkdir(parents=True)

    # Create an "old" log file with mtime in the past
    old_log = log_dir / "old.log"
    old_log.write_text("old log content")
    old_time = time.time() - (60 * 86400)
    os.utime(old_log, (old_time, old_time))

    # Create a "new" log file
    new_log = log_dir / "new.log"
    new_log.write_text("new log content")

    loop_module.rotate_logs(tmp_path)

    assert not old_log.exists(), "Old log should have been removed"
    assert new_log.exists(), "New log should still exist"


# ── Improvement result tests ──


def test_apply_improvement_returns_report(loop_module, tmp_path: Path, monkeypatch):
    """Successful improvement returns the post-improvement report dict."""
    re_report = {
        "auto_review": {"score": 85},
        "final_review": {"score": 85, "findings": [], "improvement_items": []},
    }

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        return CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(loop_module, "run_auto_score", lambda *a, **kw: re_report)

    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 70, "improvement_items": ["fix X"], "findings": []},
    }
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    assert isinstance(result, dict)
    assert result["final_review"]["score"] == 85


def test_apply_improvement_skips_empty_improvement_items(loop_module, tmp_path: Path, monkeypatch):
    """When improvement_items is empty, skip improvement to avoid unguided changes."""
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)

    rollback_called = []
    monkeypatch.setattr(
        loop_module.subprocess,
        "run",
        lambda cmd, **kw: __import__("subprocess").CompletedProcess(cmd, 0, "", ""),
    )
    monkeypatch.setattr(loop_module, "_rollback", lambda *a, **kw: rollback_called.append(True))

    report = {
        "auto_review": {"score": 88},
        "final_review": {"score": 88, "improvement_items": [], "findings": []},
    }
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    assert result == "no_improvement_items", "Empty improvement_items is a distinct skip"
    assert rollback_called, "Should call _rollback when skipping"


def test_apply_improvement_uses_auto_score_for_comparison(loop_module, tmp_path: Path, monkeypatch):
    """Quality gate compares auto_review scores, not final_review (LLM-merged)."""
    # post-improvement report: auto=78
    re_report = {
        "auto_review": {"score": 78},
        "final_review": {"score": 78, "findings": [], "improvement_items": []},
    }

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        return CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(loop_module, "run_auto_score", lambda *a, **kw: re_report)

    # pre: auto=70, final=80 (LLM merged higher)
    # Before fix: pre_score=80 (final), re_score=78 → 78<=80 → rollback → None
    # After fix:  pre_score=70 (auto),  re_score=78 → 78>70  → success → re_report
    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 80, "improvement_items": ["fix Y"], "findings": []},
    }
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    assert result is not None, "Should succeed: auto 78 > auto 70"
    assert result["auto_review"]["score"] == 78


def test_run_uses_auto_score_for_improvement_trigger(loop_module, tmp_path: Path, monkeypatch):
    """run() uses auto_review score for improvement trigger, not final_review.

    Scenario: auto=92 (>= 90), final=81 (< 90).
    Should skip improvement because auto score meets threshold.
    """
    _make_skill(tmp_path, "high-auto-skill")

    report = {
        "auto_review": {"score": 92},
        "final_review": {"score": 81, "findings": [], "improvement_items": ["fix Z"]},
    }

    monkeypatch.setattr(loop_module, "acquire_lock", lambda *a: True)
    monkeypatch.setattr(loop_module, "release_lock", lambda *a: None)
    monkeypatch.setattr(loop_module, "git_safe_check", lambda *a: True)
    monkeypatch.setattr(loop_module, "discover_skills", lambda *a: ["high-auto-skill"])
    monkeypatch.setattr(loop_module, "pick_next_skill", lambda *a: "high-auto-skill")
    monkeypatch.setattr(loop_module, "run_auto_score", lambda *a, **kw: report)
    monkeypatch.setattr(loop_module, "write_daily_summary", lambda *a, **kw: None)
    monkeypatch.setattr(loop_module, "save_state", lambda *a, **kw: None)
    monkeypatch.setattr(
        loop_module, "load_state", lambda *a: {"last_skill_index": -1, "history": []}
    )

    apply_called = []
    monkeypatch.setattr(
        loop_module,
        "apply_improvement",
        lambda *a, **kw: apply_called.append(1) or None,
    )

    rc = loop_module.run(tmp_path, dry_run=True)

    assert rc == 0
    assert len(apply_called) == 0, "apply_improvement should NOT be called when auto >= 90"


def test_dry_run_does_not_record_improved(loop_module, tmp_path: Path, monkeypatch):
    """In dry-run mode, history should record improved=False (not True)."""
    _make_skill(tmp_path, "low-score-skill")

    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 70, "findings": [], "improvement_items": ["fix A"]},
    }

    saved_states = []

    monkeypatch.setattr(loop_module, "acquire_lock", lambda *a: True)
    monkeypatch.setattr(loop_module, "release_lock", lambda *a: None)
    monkeypatch.setattr(loop_module, "git_safe_check", lambda *a: True)
    monkeypatch.setattr(loop_module, "discover_skills", lambda *a: ["low-score-skill"])
    monkeypatch.setattr(loop_module, "pick_next_skill", lambda *a: "low-score-skill")
    monkeypatch.setattr(loop_module, "run_auto_score", lambda *a, **kw: report)
    monkeypatch.setattr(loop_module, "write_daily_summary", lambda *a, **kw: None)
    monkeypatch.setattr(loop_module, "save_state", lambda root, state: saved_states.append(state))
    monkeypatch.setattr(
        loop_module, "load_state", lambda *a: {"last_skill_index": -1, "history": []}
    )

    rc = loop_module.run(tmp_path, dry_run=True)

    assert rc == 0
    assert len(saved_states) == 1
    history_entry = saved_states[0]["history"][-1]
    assert history_entry["improved"] is False, "dry-run should not record improved=True"


def test_run_auto_score_fallback_on_uv_failure(loop_module, tmp_path: Path, monkeypatch):
    """When uv run fails, run_auto_score retries with sys.executable."""
    call_log = []

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        call_log.append(list(cmd))
        # First call (uv) fails; second call (python) succeeds
        if cmd[0] == "uv":
            return CompletedProcess(cmd, 1, "", "uv error")
        return CompletedProcess(cmd, 0, "", "")

    # Ensure _build_reviewer_cmd picks uv
    monkeypatch.setattr(
        loop_module.shutil, "which", lambda name: "/usr/bin/uv" if name == "uv" else None
    )
    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)

    # Create a fake report file for the function to find
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    fake_report = {"auto_review": {"score": 75}, "final_review": {"score": 75}}
    (reports_dir / "skill_review_test-skill_2026.json").write_text(
        json.dumps(fake_report),
        encoding="utf-8",
    )

    result = loop_module.run_auto_score(tmp_path, "test-skill")

    assert result is not None
    assert result["auto_review"]["score"] == 75
    # Verify two calls: first uv (failed), then sys.executable (succeeded)
    assert len(call_log) == 2
    assert call_log[0][0] == "uv"
    assert call_log[1][0] == sys.executable


@pytest.mark.parametrize("timeout_on_fallback", [False, True], ids=["primary", "fallback"])
def test_run_auto_score_handles_timeout(
    loop_module, tmp_path: Path, monkeypatch, caplog, timeout_on_fallback
):
    from subprocess import CompletedProcess, TimeoutExpired

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd[0])
        if timeout_on_fallback and len(calls) == 1:
            return CompletedProcess(cmd, 1, "", "uv error")
        raise TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(loop_module, "_build_reviewer_cmd", lambda root: ["uv", "reviewer.py"])
    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)

    assert loop_module.run_auto_score(tmp_path, "test-skill") is None
    assert calls == (["uv", sys.executable] if timeout_on_fallback else ["uv"])
    assert "Auto score timed out for test-skill" in caplog.text


# ── CalledProcessError and pre-commit integration tests ──


def test_apply_improvement_logs_stderr_on_commit_failure(
    loop_module,
    tmp_path: Path,
    monkeypatch,
    caplog,
):
    """CalledProcessError with stderr is logged and triggers rollback."""
    import logging
    import subprocess as sp

    re_report = {
        "auto_review": {"score": 85},
        "final_review": {"score": 85, "findings": [], "improvement_items": []},
    }

    def fake_run(cmd, **kwargs):
        cmd_list = list(cmd)
        check = kwargs.get("check", False)
        # Raise CalledProcessError on git add with check=True (staging step)
        if cmd_list[:2] == ["git", "add"] and check:
            raise sp.CalledProcessError(
                1,
                cmd,
                output=b"",
                stderr=b"fatal: pathspec error",
            )
        return sp.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(loop_module, "run_auto_score", lambda *a, **kw: re_report)

    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 70, "improvement_items": ["fix X"], "findings": []},
    }
    with caplog.at_level(logging.ERROR, logger="skill_improvement"):
        result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    assert result is None
    assert any("fatal: pathspec error" in rec.message for rec in caplog.records)


def test_apply_improvement_runs_precommit_before_commit(
    loop_module,
    tmp_path: Path,
    monkeypatch,
):
    """pre-commit runs before commit; auto-fixed files are re-staged."""
    re_report = {
        "auto_review": {"score": 85},
        "final_review": {"score": 85, "findings": [], "improvement_items": []},
    }

    call_log = []
    pre_commit_count = [0]

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        cmd_list = list(cmd)
        call_log.append(cmd_list)

        # git diff --cached --name-only returns staged files
        if cmd_list[:3] == ["git", "diff", "--cached"]:
            return CompletedProcess(cmd, 0, "skills/test-skill/SKILL.md\n", "")
        # pre-commit: first run fails (auto-fix), second run succeeds
        if cmd_list[0] == "pre-commit":
            pre_commit_count[0] += 1
            if pre_commit_count[0] == 1:
                return CompletedProcess(cmd, 1, "Fixing trailing whitespace...Fixed\n", "")
            return CompletedProcess(cmd, 0, "all passed\n", "")
        return CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(loop_module, "run_auto_score", lambda *a, **kw: re_report)

    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 70, "improvement_items": ["fix X"], "findings": []},
    }
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    assert result is not None
    # Verify pre-commit was called twice (auto-fix + verify)
    pre_commit_calls = [c for c in call_log if c[0] == "pre-commit"]
    assert len(pre_commit_calls) == 2
    # Verify git add was called at least twice (initial + re-stage after pre-commit)
    git_add_calls = [c for c in call_log if c[:2] == ["git", "add"]]
    assert len(git_add_calls) >= 2


def test_apply_improvement_precommit_not_installed(
    loop_module,
    tmp_path: Path,
    monkeypatch,
):
    """When pre-commit is not installed, commit proceeds without it."""
    re_report = {
        "auto_review": {"score": 85},
        "final_review": {"score": 85, "findings": [], "improvement_items": []},
    }

    call_log = []

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        call_log.append(list(cmd))
        return CompletedProcess(cmd, 0, "", "")

    def fake_which(name):
        if name == "pre-commit":
            return None
        return f"/usr/bin/{name}"

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", fake_which)
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(loop_module, "run_auto_score", lambda *a, **kw: re_report)

    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 70, "improvement_items": ["fix X"], "findings": []},
    }
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    assert result is not None
    # Verify pre-commit was never called
    pre_commit_calls = [c for c in call_log if c[0] == "pre-commit"]
    assert len(pre_commit_calls) == 0
    # Verify git commit was still called
    commit_calls = [c for c in call_log if c[:2] == ["git", "commit"]]
    assert len(commit_calls) == 1


def test_apply_improvement_noop_commit_rolls_back_without_error(
    loop_module,
    tmp_path: Path,
    monkeypatch,
):
    """No-op commit output (nothing to commit) should not be treated as hard failure."""
    from subprocess import CompletedProcess

    re_report = {
        "auto_review": {"score": 85},
        "final_review": {"score": 85, "findings": [], "improvement_items": []},
    }

    call_log = []

    def fake_run(cmd, **kwargs):
        cmd_list = list(cmd)
        call_log.append(cmd_list)
        if cmd_list[:2] == ["git", "commit"]:
            return CompletedProcess(
                cmd,
                1,
                "trim trailing whitespace...(no files to check)Skipped\n"
                "On branch skill-improvement/test\n"
                "nothing to commit, working tree clean\n",
                "",
            )
        return CompletedProcess(cmd, 0, "", "")

    def fake_which(name):
        if name == "pre-commit":
            return None
        return f"/usr/bin/{name}"

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", fake_which)
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(loop_module, "run_auto_score", lambda *a, **kw: re_report)

    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 70, "improvement_items": ["fix X"], "findings": []},
    }
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    assert result is None
    push_calls = [c for c in call_log if c[:2] == ["git", "push"]]
    assert len(push_calls) == 0


def test_apply_improvement_precommit_unfixable_failure(
    loop_module,
    tmp_path: Path,
    monkeypatch,
):
    """When pre-commit fails on 2nd pass, rollback occurs."""
    re_report = {
        "auto_review": {"score": 85},
        "final_review": {"score": 85, "findings": [], "improvement_items": []},
    }

    call_log = []

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        cmd_list = list(cmd)
        call_log.append(cmd_list)

        # git diff --cached returns staged files
        if cmd_list[:3] == ["git", "diff", "--cached"]:
            return CompletedProcess(cmd, 0, "skills/test-skill/SKILL.md\n", "")
        # pre-commit always fails
        if cmd_list[0] == "pre-commit":
            return CompletedProcess(cmd, 1, "ERROR: unfixable\n", "")
        return CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(loop_module, "run_auto_score", lambda *a, **kw: re_report)

    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 70, "improvement_items": ["fix X"], "findings": []},
    }
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    # Should return None due to rollback
    assert result is None
    # Verify no commit was made
    commit_calls = [c for c in call_log if c[:2] == ["git", "commit"]]
    assert len(commit_calls) == 0


# ── Code-faithfulness gate tests ──


def _setup_faithfulness_project(
    tmp_path: Path,
    skill_name: str,
    prereq_body: str,
    script_src: str = "",
    requires_python: str = ">=3.10",
    heading: str = "Prerequisites",
) -> Path:
    """Build a temp project: pyproject + one skill with a Prerequisites section."""
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "x"\nrequires-python = "{requires_python}"\n',
        encoding="utf-8",
    )
    config_dir = tmp_path / "config"
    config_dir.mkdir(exist_ok=True)
    (config_dir / "python-support.json").write_text(
        '{"schema_version": 1, "root_project": ">=3.10,<3.14", '
        '"standalone_skills_minimum": "3.9"}\n',
        encoding="utf-8",
    )
    skill_dir = tmp_path / "skills" / skill_name
    (skill_dir / "scripts").mkdir(parents=True, exist_ok=True)
    skill_md = (
        f"---\nname: {skill_name}\ndescription: test\n---\n\n"
        f"# {skill_name}\n\n"
        f"## {heading}\n\n{prereq_body}\n\n"
        f"## Workflow\n\nDo the thing.\n"
    )
    (skill_dir / "SKILL.md").write_text(skill_md, encoding="utf-8")
    if script_src:
        (skill_dir / "scripts" / "run.py").write_text(script_src, encoding="utf-8")
    return tmp_path


def test_faithfulness_flags_unimported_library(loop_module, tmp_path: Path):
    """PR #164 case: `pandas` listed but no script imports it."""
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- **Python 3.9+** with `pandas` and `requests` libraries",
        script_src="import requests\nimport csv\n",
    )
    violations = loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend")
    assert any("pandas" in v for v in violations)
    assert not any("requests" in v for v in violations)  # requests IS imported


def test_faithfulness_passes_when_library_imported(loop_module, tmp_path: Path):
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- **Python 3.9+** with the `requests` library (stdlib `csv`/`io` used)",
        script_src="import requests\nimport csv\nimport io\n",
    )
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend") == []


def test_faithfulness_flags_python_floor_below_standalone(loop_module, tmp_path: Path):
    """PR #164 case: `Python 3.8+` while standalone skills require >=3.9."""
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- **Python 3.8+** with `requests`",
        script_src="import requests\n",
        requires_python=">=3.10",
    )
    violations = loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend")
    assert any("3.8" in v and "3.9" in v for v in violations)


def test_faithfulness_allows_standalone_floor_below_root(loop_module, tmp_path: Path):
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- **Python 3.9+** with `requests`",
        script_src="import requests\n",
    )
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend") == []


def test_faithfulness_passes_python_floor_above_standalone(loop_module, tmp_path: Path):
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- **Python 3.10+** with `requests`",
        script_src="import requests\n",
    )
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend") == []


def test_faithfulness_skips_negated_library_mention(loop_module, tmp_path: Path):
    """A negated line such as "No `pandas` required" must not be flagged."""
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- **Python 3.9+** with `requests`\n- No `pandas` dependency required",
        script_src="import requests\n",
    )
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend") == []


def test_faithfulness_handles_version_pin(loop_module, tmp_path: Path):
    """`pandas>=2.0` strips the pin and still flags the unimported lib."""
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- `pandas>=2.0`",
        script_src="import requests\n",
    )
    violations = loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend")
    assert any("pandas" in v for v in violations)


def test_faithfulness_pyyaml_maps_to_yaml_import(loop_module, tmp_path: Path):
    """`PyYAML` is faithful when a script imports `yaml`."""
    _setup_faithfulness_project(
        tmp_path,
        "edge",
        "- **Python 3.9+** with `PyYAML` installed",
        script_src="import yaml\n",
    )
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "edge") == []


def test_faithfulness_recognizes_input_requirements_alias(loop_module, tmp_path: Path):
    """The reviewer accepts `## Input Requirements` as the Prerequisites section."""
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- **Python 3.9+** with `pandas`",
        script_src="import requests\n",
        heading="Input Requirements",
    )
    violations = loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend")
    assert any("pandas" in v for v in violations)


def test_faithfulness_no_section_returns_empty(loop_module, tmp_path: Path):
    skill_dir = tmp_path / "skills" / "noprereq"
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: noprereq\ndescription: t\n---\n# noprereq\n## Workflow\nx\n",
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text('requires-python = ">=3.9"\n', encoding="utf-8")
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "noprereq") == []


def test_faithfulness_missing_skill_returns_empty(loop_module, tmp_path: Path):
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "ghost") == []


def test_faithfulness_section_stops_at_next_h2(loop_module, tmp_path: Path):
    """A library named in a LATER section must not be attributed to Prerequisites."""
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- **Python 3.9+** with `requests`",
        script_src="import requests\n",
    )
    skill_md = tmp_path / "skills" / "uptrend" / "SKILL.md"
    skill_md.write_text(
        skill_md.read_text(encoding="utf-8") + "\n## Notes\n\nWe avoid `pandas` here.\n",
        encoding="utf-8",
    )
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend") == []


def test_faithfulness_import_from_form_counts(loop_module, tmp_path: Path):
    """`from pandas import ...` also counts as importing pandas."""
    _setup_faithfulness_project(
        tmp_path,
        "uptrend",
        "- **Python 3.9+** with `pandas`",
        script_src="from pandas import DataFrame\n",
    )
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "uptrend") == []


def test_faithfulness_lib_referenced_as_string_literal_is_faithful(loop_module, tmp_path: Path):
    """A lib used by name (lxml as a BeautifulSoup parser) is not flagged as unused."""
    _setup_faithfulness_project(
        tmp_path,
        "canslim",
        "- **Python 3.9+** with `beautifulsoup4` and `lxml`",
        script_src='from bs4 import BeautifulSoup\n\nsoup = BeautifulSoup("<p/>", "lxml")\n',
    )
    assert loop_module.check_prerequisites_faithfulness(tmp_path, "canslim") == []


def test_standalone_python_floor_parses_support_config(loop_module, tmp_path: Path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config/python-support.json").write_text(
        '{"standalone_skills_minimum": "3.9"}\n', encoding="utf-8"
    )
    assert loop_module._standalone_python_floor(tmp_path) == (3, 9)


def test_standalone_python_floor_missing_returns_none(loop_module, tmp_path: Path):
    assert loop_module._standalone_python_floor(tmp_path) is None


def test_apply_improvement_blocks_newly_introduced_unfaithful_prereqs(
    loop_module, tmp_path: Path, monkeypatch
):
    """The gate rolls back an improvement that ADDS an unfaithful Prerequisites
    section (PR #164 scenario), even when the structural score improved."""
    # Pre-state: faithful Prerequisites (requests is imported, 3.9 floor).
    _setup_faithfulness_project(
        tmp_path,
        "test-skill",
        "- **Python 3.9+** with `requests`",
        script_src="import requests\n",
    )
    bad_md = (
        "---\nname: test-skill\ndescription: t\n---\n\n# test-skill\n\n"
        "## Prerequisites\n\n- **Python 3.8+** with `pandas` and `requests` libraries\n\n"
        "## Workflow\n\nx\n"
    )

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        if cmd and cmd[0] == "claude":  # simulate the LLM writing a bad section
            (tmp_path / "skills" / "test-skill" / "SKILL.md").write_text(bad_md, encoding="utf-8")
        return CompletedProcess(cmd, 0, "", "")

    rollback_called = []
    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(
        loop_module,
        "run_auto_score",
        lambda *a, **kw: {
            "auto_review": {"score": 98},
            "final_review": {"score": 98, "findings": [], "improvement_items": []},
        },
    )
    monkeypatch.setattr(loop_module, "_rollback", lambda *a, **kw: rollback_called.append(True))

    report = {
        "auto_review": {"score": 81},
        "final_review": {"score": 81, "improvement_items": ["Add Prerequisites"], "findings": []},
    }
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    assert result is None, "Improvement introducing unfaithful Prereqs must be rolled back"
    assert rollback_called, "Gate must roll back on a new faithfulness violation"


def test_apply_improvement_allows_preexisting_unfaithful_prereqs(
    loop_module, tmp_path: Path, monkeypatch
):
    """A pre-existing unfaithful Prerequisites section must NOT block an unrelated
    improvement — the gate only fires on NEWLY introduced violations."""
    # Pre-state already has the debt (pandas listed, 3.8 floor); claude leaves it
    # untouched while addressing an unrelated finding.
    _setup_faithfulness_project(
        tmp_path,
        "test-skill",
        "- **Python 3.8+** with `pandas`",
        script_src="import requests\n",
    )

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        return CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(
        loop_module,
        "run_auto_score",
        lambda *a, **kw: {
            "auto_review": {"score": 85},
            "final_review": {"score": 85, "findings": [], "improvement_items": []},
        },
    )

    report = {
        "auto_review": {"score": 70},
        "final_review": {"score": 70, "improvement_items": ["fix something else"], "findings": []},
    }
    result = loop_module.apply_improvement(tmp_path, "test-skill", report, dry_run=False)

    assert isinstance(result, dict), "Pre-existing debt must not block an unrelated improvement"
    assert result["auto_review"]["score"] == 85


@pytest.mark.parametrize(
    "outcome,dry_run,expected",
    [(None, False, 1), ({"auto_review": {"score": 95}}, False, 0), (None, True, 0)],
)
def test_heartbeat_only_for_completed_improvement(
    loop_module, tmp_path, monkeypatch, outcome, dry_run, expected
):
    for name in ("git_safe_check", "acquire_lock"):
        monkeypatch.setattr(loop_module, name, lambda *a: True)
    for name in ("release_lock", "write_daily_summary", "cleanup_merged_branches", "rotate_logs"):
        monkeypatch.setattr(loop_module, name, lambda *a: None)
    monkeypatch.setattr(loop_module, "discover_skills", lambda *a: ["test"])
    monkeypatch.setattr(
        loop_module, "run_auto_score", lambda *a, **kw: {"auto_review": {"score": 70}}
    )
    monkeypatch.setattr(loop_module, "apply_improvement", lambda *a, **kw: outcome)
    assert loop_module.run(tmp_path, dry_run=dry_run) == expected
    state = loop_module.load_state(tmp_path)
    assert ("last_success_at" in state) == (not dry_run and expected == 0)


def test_existing_improvement_pr_is_healthy(loop_module, tmp_path, monkeypatch):
    monkeypatch.setattr(loop_module.shutil, "which", lambda *a: "fake")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a: True)
    for name in ("git_safe_check", "acquire_lock"):
        monkeypatch.setattr(loop_module, name, lambda *a: True)
    for name in ("release_lock", "write_daily_summary", "cleanup_merged_branches", "rotate_logs"):
        monkeypatch.setattr(loop_module, name, lambda *a: None)
    monkeypatch.setattr(loop_module, "discover_skills", lambda *a: ["test"])
    monkeypatch.setattr(
        loop_module, "run_auto_score", lambda *a, **kw: {"auto_review": {"score": 70}}
    )
    assert loop_module.run(tmp_path) == 0
    state = loop_module.load_state(tmp_path)
    assert "last_success_at" in state
    assert state["history"][-1]["improved"] is False


# ── Issue #652: LLM review envelope, budget and healthy no-item skips ──


def _envelope(**fields):
    base = {"type": "result", "subtype": "success", "is_error": False, "result": ""}
    base.update(fields)
    return json.dumps(base)


def _prompt(tmp_path):
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text("Review this skill", encoding="utf-8")
    return str(prompt_file)


def test_llm_review_reads_structured_output(loop_module, tmp_path, monkeypatch):
    review = {"score": 81, "summary": "ok", "findings": []}

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        decoy = json.dumps({"score": 1, "summary": "decoy", "findings": []})
        return CompletedProcess(cmd, 0, _envelope(structured_output=review, result=decoy), "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")
    assert loop_module.run_llm_review(tmp_path, "s", _prompt(tmp_path)) == review


@pytest.mark.parametrize("returncode", [0, 1])
def test_llm_review_stops_after_budget_exhaustion(
    loop_module, tmp_path, monkeypatch, caplog, returncode
):
    calls = []

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        calls.append(cmd)
        body = _envelope(
            subtype="error_max_budget_usd",
            is_error=True,
            errors=["Reached maximum budget ($1)"],
            total_cost_usd=1.2,
        )
        return CompletedProcess(cmd, returncode, body, "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")
    caplog.set_level("WARNING")
    assert loop_module.run_llm_review(tmp_path, "s", _prompt(tmp_path)) is None
    assert len(calls) == 1, "a budget stop is deterministic; retrying only spends more"
    assert "SKILL_LOOP_REVIEW_BUDGET_USD" in caplog.text


def test_llm_review_logs_cli_error_subtype(loop_module, tmp_path, monkeypatch, caplog):
    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        return CompletedProcess(
            cmd, 0, _envelope(subtype="error_during_execution", is_error=True), ""
        )

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")
    caplog.set_level("WARNING")
    assert loop_module.run_llm_review(tmp_path, "s", _prompt(tmp_path)) is None
    assert "error_during_execution" in caplog.text


@pytest.mark.parametrize(
    "env_value,expected",
    [
        (None, "5.00"),
        ("2.5", "2.50"),
        (" 2 ", "2.00"),
        ("bad", "5.00"),
        ("-1", "5.00"),
        ("nan", "5.00"),
        ("inf", "5.00"),
        ("0", "5.00"),
        ("", "5.00"),
        ("1e-9", "5.00"),
        ("0.004", "5.00"),
        ("1e308", "5.00"),
        ("10", "10.00"),
        ("10.01", "5.00"),
    ],
)
def test_review_budget_comes_from_environment(
    loop_module, tmp_path, monkeypatch, env_value, expected
):
    seen = []

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        seen.append(cmd)
        return CompletedProcess(
            cmd, 0, _envelope(structured_output={"score": 70, "summary": "", "findings": []}), ""
        )

    if env_value is None:
        monkeypatch.delenv("SKILL_LOOP_REVIEW_BUDGET_USD", raising=False)
    else:
        monkeypatch.setenv("SKILL_LOOP_REVIEW_BUDGET_USD", env_value)
    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")
    loop_module.run_llm_review(tmp_path, "s", _prompt(tmp_path))
    assert f"--max-budget-usd={expected}" in seen[0]


def _ok_run(seen):
    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        seen.append(cmd)
        return CompletedProcess(
            cmd, 0, _envelope(structured_output={"score": 70, "summary": "", "findings": []}), ""
        )

    return fake_run


def test_llm_review_command_is_read_only_with_enough_turns(loop_module, tmp_path, monkeypatch):
    seen = []
    monkeypatch.delenv("SKILL_LOOP_REVIEW_MAX_TURNS", raising=False)
    monkeypatch.setattr(loop_module.subprocess, "run", _ok_run(seen))
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")
    loop_module.run_llm_review(tmp_path, "s", _prompt(tmp_path))
    cmd = seen[0]
    assert cmd[cmd.index("--tools") + 1] == "Read,Grep,Glob"
    assert cmd[cmd.index("--allowedTools") + 1] == "Read,Grep,Glob"
    assert cmd[cmd.index("--max-turns") + 1] == "12"


@pytest.mark.parametrize(
    "env_value,expected",
    [
        (None, "12"),
        ("20", "20"),
        (" 5 ", "5"),
        ("1", "1"),
        ("40", "40"),
        ("0", "12"),
        ("41", "12"),
        ("-3", "12"),
        ("2.5", "12"),
        ("bad", "12"),
        ("", "12"),
        ("nan", "12"),
    ],
)
def test_review_max_turns_comes_from_environment(
    loop_module, tmp_path, monkeypatch, env_value, expected
):
    seen = []
    if env_value is None:
        monkeypatch.delenv("SKILL_LOOP_REVIEW_MAX_TURNS", raising=False)
    else:
        monkeypatch.setenv("SKILL_LOOP_REVIEW_MAX_TURNS", env_value)
    monkeypatch.setattr(loop_module.subprocess, "run", _ok_run(seen))
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")
    loop_module.run_llm_review(tmp_path, "s", _prompt(tmp_path))
    assert seen[0][seen[0].index("--max-turns") + 1] == expected


@pytest.mark.parametrize("returncode", [0, 1])
def test_llm_review_stops_after_max_turns(loop_module, tmp_path, monkeypatch, caplog, returncode):
    calls = []

    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        calls.append(cmd)
        body = _envelope(
            subtype="error_max_turns",
            is_error=True,
            errors=["Reached maximum number of turns (1)"],
            total_cost_usd=0.55,
        )
        return CompletedProcess(cmd, returncode, body, "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")
    caplog.set_level("WARNING")
    assert loop_module.run_llm_review(tmp_path, "s", _prompt(tmp_path)) is None
    assert len(calls) == 1, "a turn-limit stop is deterministic; retrying only spends more"
    assert "SKILL_LOOP_REVIEW_MAX_TURNS" in caplog.text


def _stub_run(loop_module, monkeypatch, *, llm_result, outcome):
    for name in ("git_safe_check", "acquire_lock"):
        monkeypatch.setattr(loop_module, name, lambda *a: True)
    for name in ("release_lock", "write_daily_summary", "cleanup_merged_branches", "rotate_logs"):
        monkeypatch.setattr(loop_module, name, lambda *a: None)
    monkeypatch.setattr(loop_module, "discover_skills", lambda *a: ["test"])
    monkeypatch.setattr(
        loop_module,
        "run_auto_score",
        lambda *a, **kw: {"auto_review": {"score": 70}, "llm_prompt_file": "p.md"},
    )
    monkeypatch.setattr(loop_module, "run_llm_review", lambda *a, **kw: llm_result)
    monkeypatch.setattr(loop_module, "apply_improvement", lambda *a, **kw: outcome)


def test_reviewed_skill_without_improvement_items_is_healthy(loop_module, tmp_path, monkeypatch):
    (tmp_path / "reports").mkdir()
    _stub_run(
        loop_module,
        monkeypatch,
        llm_result={"score": 70, "summary": "", "findings": []},
        outcome="no_improvement_items",
    )
    assert loop_module.run(tmp_path) == 0
    assert "last_success_at" in loop_module.load_state(tmp_path)


def test_no_items_after_failed_llm_review_is_still_a_failure(loop_module, tmp_path, monkeypatch):
    _stub_run(loop_module, monkeypatch, llm_result=None, outcome="no_improvement_items")
    assert loop_module.run(tmp_path) == 1
    assert "last_success_at" not in loop_module.load_state(tmp_path)


def test_apply_improvement_reports_no_items_as_a_distinct_skip(loop_module, tmp_path, monkeypatch):
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(
        loop_module.subprocess,
        "run",
        lambda cmd, **kw: __import__("subprocess").CompletedProcess(cmd, 0, "", ""),
    )
    monkeypatch.setattr(loop_module, "_rollback", lambda *a, **kw: None)
    report = {
        "auto_review": {"score": 88},
        "final_review": {"score": 88, "improvement_items": [], "findings": []},
    }
    assert (
        loop_module.apply_improvement(tmp_path, "s", report, dry_run=False)
        == "no_improvement_items"
    )


def test_structured_output_without_an_integer_score_is_ignored(loop_module):
    raw = json.dumps({"is_error": False, "structured_output": {"score": "high"}, "result": ""})
    assert loop_module._extract_json_from_claude(raw, ["score"]) is None


def test_cli_error_log_includes_the_error_detail(loop_module, tmp_path, monkeypatch, caplog):
    def fake_run(cmd, **kwargs):
        from subprocess import CompletedProcess

        body = _envelope(subtype="success", is_error=True, result="Credit balance is too low")
        return CompletedProcess(cmd, 0, body, "")

    monkeypatch.setattr(loop_module.subprocess, "run", fake_run)
    monkeypatch.setattr(loop_module.shutil, "which", lambda x: "/usr/bin/claude")
    caplog.set_level("WARNING")
    assert loop_module.run_llm_review(tmp_path, "s", _prompt(tmp_path)) is None
    assert "Credit balance is too low" in caplog.text


def test_dropped_review_merge_does_not_count_as_a_healthy_skip(loop_module, tmp_path, monkeypatch):
    (tmp_path / "reports").mkdir()
    _stub_run(
        loop_module,
        monkeypatch,
        llm_result={"score": 70, "summary": "", "findings": []},
        outcome="no_improvement_items",
    )
    calls = []

    def score(*a, **kw):
        calls.append(kw)
        if kw.get("llm_review_json"):
            return None  # the merge re-score failed; review output is lost
        return {"auto_review": {"score": 70}, "llm_prompt_file": "p.md"}

    monkeypatch.setattr(loop_module, "run_auto_score", score)
    assert loop_module.run(tmp_path) == 1
    assert "last_success_at" not in loop_module.load_state(tmp_path)


def test_review_failure_message_only_when_the_review_failed(
    loop_module, tmp_path, monkeypatch, caplog
):
    (tmp_path / "reports").mkdir()
    _stub_run(
        loop_module,
        monkeypatch,
        llm_result={"score": 70, "summary": "", "findings": []},
        outcome=None,
    )
    caplog.set_level("ERROR")
    assert loop_module.run(tmp_path) == 1
    assert "LLM review unavailable" not in caplog.text


@pytest.mark.parametrize("score", [85, 85.0, 85.5])
def test_numeric_scores_are_accepted_like_the_reviewer(loop_module, score):
    raw = json.dumps({"is_error": False, "structured_output": {"score": score}, "result": ""})
    assert loop_module._extract_json_from_claude(raw, ["score"]) == {"score": score}


@pytest.mark.parametrize("score", ["85", True, None])
def test_non_numeric_scores_are_rejected_in_text(loop_module, score):
    text = "Review: " + json.dumps({"score": score, "summary": "", "findings": []})
    assert loop_module._extract_json_from_claude(text, ["score"]) is None


def test_failed_review_with_auto_score_at_threshold_stays_healthy(
    loop_module, tmp_path, monkeypatch
):
    _stub_run(loop_module, monkeypatch, llm_result=None, outcome=None)
    monkeypatch.setattr(
        loop_module,
        "run_auto_score",
        lambda *a, **kw: {"auto_review": {"score": 95}, "llm_prompt_file": "p.md"},
    )
    assert loop_module.run(tmp_path) == 0
    assert "last_success_at" in loop_module.load_state(tmp_path)


def test_review_failure_message_names_the_no_item_case_only(
    loop_module, tmp_path, monkeypatch, caplog
):
    _stub_run(loop_module, monkeypatch, llm_result=None, outcome=None)
    caplog.set_level("ERROR")
    assert loop_module.run(tmp_path) == 1
    assert "LLM review unavailable" not in caplog.text


def test_missing_review_prompt_is_not_a_healthy_skip(loop_module, tmp_path, monkeypatch):
    """Without llm_prompt_file the review never ran; a no-item skip must not look healthy."""
    _stub_run(loop_module, monkeypatch, llm_result=None, outcome="no_improvement_items")
    monkeypatch.setattr(
        loop_module, "run_auto_score", lambda *a, **kw: {"auto_review": {"score": 88}}
    )
    assert loop_module.run(tmp_path) == 1
    assert "last_success_at" not in loop_module.load_state(tmp_path)


# ── Issue #652: $5 review budget and 72h paid-run cadence ──


def test_default_review_budget_is_five_dollars(loop_module, monkeypatch):
    monkeypatch.delenv("SKILL_LOOP_REVIEW_BUDGET_USD", raising=False)
    assert loop_module.review_budget_usd() == 5.0
    monkeypatch.setenv("SKILL_LOOP_REVIEW_BUDGET_USD", "10")
    assert loop_module.review_budget_usd() == 10.0
    monkeypatch.setenv("SKILL_LOOP_REVIEW_BUDGET_USD", "10.01")
    assert loop_module.review_budget_usd() == 5.0


@pytest.mark.parametrize(
    "env_value,expected",
    [
        (None, 72),
        ("1", 1),
        ("24", 24),
        (" 48 ", 48),
        ("720", 720),
        ("0", 72),
        ("721", 72),
        ("-5", 72),
        ("1.5", 72),
        ("bad", 72),
        ("", 72),
    ],
)
def test_min_interval_hours_from_environment(loop_module, monkeypatch, env_value, expected):
    if env_value is None:
        monkeypatch.delenv("SKILL_LOOP_MIN_INTERVAL_HOURS", raising=False)
    else:
        monkeypatch.setenv("SKILL_LOOP_MIN_INTERVAL_HOURS", env_value)
    assert loop_module.min_interval_hours() == expected


def _write_state(loop_module, root, **fields):
    state = {"last_skill_index": -1, "history": []}
    state.update(fields)
    loop_module.save_state(root, state)


def _forbid_work(loop_module, monkeypatch):
    def boom(*a, **kw):
        raise AssertionError("a skipped run must not score or call claude")

    for name in ("run_auto_score", "run_llm_review", "apply_improvement", "discover_skills"):
        monkeypatch.setattr(loop_module, name, boom)


def test_recent_attempt_skips_run_without_success_stamp(loop_module, tmp_path, monkeypatch, caplog):
    from datetime import datetime, timedelta, timezone

    _stub_run(loop_module, monkeypatch, llm_result=None, outcome=None)
    _forbid_work(loop_module, monkeypatch)
    monkeypatch.delenv("SKILL_LOOP_MIN_INTERVAL_HOURS", raising=False)
    attempt = (datetime.now(timezone.utc) - timedelta(hours=10)).isoformat()
    _write_state(loop_module, tmp_path, last_attempt_at=attempt)
    caplog.set_level("INFO")
    assert loop_module.run(tmp_path) == 0
    state = loop_module.load_state(tmp_path)
    assert "last_success_at" not in state
    assert state["last_attempt_at"] == attempt
    assert "skipping" in caplog.text and "next due" in caplog.text


def test_old_attempt_runs(loop_module, tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone

    (tmp_path / "reports").mkdir()
    _stub_run(
        loop_module,
        monkeypatch,
        llm_result={"score": 70, "summary": "", "findings": []},
        outcome="no_improvement_items",
    )
    monkeypatch.delenv("SKILL_LOOP_MIN_INTERVAL_HOURS", raising=False)
    old = (datetime.now(timezone.utc) - timedelta(hours=73)).isoformat()
    _write_state(loop_module, tmp_path, last_attempt_at=old)
    assert loop_module.run(tmp_path) == 0
    state = loop_module.load_state(tmp_path)
    assert state["last_attempt_at"] > old
    assert "last_success_at" in state


@pytest.mark.parametrize("bad", ["garbage", None, 5, "2026-01-01T00:00:00"])
def test_unreadable_attempt_stamp_does_not_block_run(loop_module, tmp_path, monkeypatch, bad):
    _stub_run(loop_module, monkeypatch, llm_result=None, outcome="no_improvement_items")
    _write_state(loop_module, tmp_path, last_attempt_at=bad)
    assert loop_module.run(tmp_path) == 1  # ran (review failed), was not skipped


def test_attempt_is_recorded_before_review_even_when_it_fails(loop_module, tmp_path, monkeypatch):
    _stub_run(loop_module, monkeypatch, llm_result=None, outcome="no_improvement_items")
    seen = {}

    def review(root, *a, **kw):
        seen["state"] = loop_module.load_state(root)
        return None

    monkeypatch.setattr(loop_module, "run_llm_review", review)
    assert loop_module.run(tmp_path) == 1
    assert "last_attempt_at" in seen["state"], "must be persisted before the paid call"
    assert "last_success_at" not in loop_module.load_state(tmp_path)


def test_force_and_dry_run_bypass_interval(loop_module, tmp_path, monkeypatch):
    from datetime import datetime, timezone

    _stub_run(loop_module, monkeypatch, llm_result=None, outcome="no_improvement_items")
    fresh = datetime.now(timezone.utc).isoformat()
    _write_state(loop_module, tmp_path, last_attempt_at=fresh)
    assert loop_module.run(tmp_path, force=True) == 1
    _write_state(loop_module, tmp_path, last_attempt_at=fresh)
    assert loop_module.run(tmp_path, dry_run=True) == 0
    assert loop_module.load_state(tmp_path)["last_attempt_at"] == fresh


def test_cli_exposes_force_flag(loop_module, monkeypatch):
    monkeypatch.setattr(loop_module.sys, "argv", ["x", "--force"])
    assert loop_module.parse_args().force is True
    monkeypatch.setattr(loop_module.sys, "argv", ["x"])
    assert loop_module.parse_args().force is False


# Issue #1010: daily trigger jitter must not postpone a due paid run by a full day.
@pytest.mark.parametrize(
    "hours,now,expected",
    [
        (72, "2026-12-09T13:00:09+00:00", 1),
        (72, "2026-12-08T13:00:23+00:00", 0),
        (72, "2026-12-09T12:55:23+00:00", 1),
        (72, "2026-12-09T12:55:22+00:00", 0),
        (24, "2026-12-07T13:00:09+00:00", 1),
        (1, "2026-12-06T14:00:09+00:00", 0),
        (1, "2026-12-06T14:00:23+00:00", 1),
    ],
)
def test_issue1010_cadence_grace(loop_module, tmp_path, monkeypatch, hours, now, expected):
    from datetime import datetime

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromisoformat(now).astimezone(tz)

    monkeypatch.setattr(loop_module, "datetime", Clock)
    monkeypatch.setenv("SKILL_LOOP_MIN_INTERVAL_HOURS", str(hours))
    _stub_run(loop_module, monkeypatch, llm_result=None, outcome=None)
    old = "2026-12-06T13:00:23+00:00"
    _write_state(loop_module, tmp_path, last_attempt_at=old)
    # A due run reaches the stubbed failed review (exit 1); a gated run skips (exit 0).
    assert loop_module.run(tmp_path) == expected
    state = loop_module.load_state(tmp_path)
    assert state["last_attempt_at"] == (now if expected else old)
    assert "last_success_at" not in state


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_issue1010_precommit_failure_details_are_bounded(loop_module, caplog, stream):
    caplog.set_level("ERROR")
    payload = (
        "Passing hook................................................................Passed\n" * 200
        + "\x1b[31m- hook id: late-check\x1b[0m\n"
        + "specific late failure\n"
        + "- hook id: other-check\n"
        + "x" * 4000
        + "\nlast useful diagnostic\n"
    )
    loop_module._log_precommit_failure(**{stream: payload})
    assert "late-check" in caplog.text
    assert "other-check" in caplog.text
    assert "last useful diagnostic" in caplog.text
    assert "\x1b" not in caplog.text
    assert len(caplog.text) < 5000


def test_issue1010_precommit_failure_without_hook_ids(loop_module, caplog):
    caplog.set_level("ERROR")
    loop_module._log_precommit_failure(stdout="", stderr="unable to start pre-commit")
    assert "unknown" in caplog.text.lower()
    assert "unable to start pre-commit" in caplog.text


def test_issue1010_precommit_rollback_advances_next_run(loop_module, tmp_path, monkeypatch, caplog):
    """Exercise real apply/rollback with fake external commands and real saved state."""
    from subprocess import CompletedProcess

    original_apply = loop_module.apply_improvement
    _stub_run(loop_module, monkeypatch, llm_result=None, outcome=None)
    monkeypatch.setattr(loop_module, "apply_improvement", original_apply)
    monkeypatch.setattr(loop_module, "discover_skills", lambda root: ["alpha", "beta"])
    monkeypatch.setattr(loop_module, "check_existing_pr", lambda *a, **kw: False)
    monkeypatch.setattr(loop_module.shutil, "which", lambda name: f"/usr/bin/{name}")
    for name in ("alpha", "beta"):
        _make_skill(tmp_path, name)

    selected = []

    def score(root, name, **kwargs):
        if kwargs.get("emit_prompt"):
            selected.append(name)
        value = 70 if kwargs.get("emit_prompt") else 85
        return {
            "auto_review": {"score": value},
            "llm_prompt_file": "p.md",
            "final_review": {"score": value, "improvement_items": ["fix X"], "findings": []},
        }

    calls = []

    def command(cmd, **kwargs):
        calls.append(list(cmd))
        if list(cmd)[:3] == ["git", "diff", "--cached"]:
            return CompletedProcess(cmd, 0, f"skills/{selected[-1]}/SKILL.md\n", "")
        if cmd[0] == "pre-commit":
            output = "passed hook\n" * 100 + "- hook id: failing-check\nroot cause after prefix\n"
            return CompletedProcess(cmd, 1, output, "")
        return CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(loop_module, "run_auto_score", score)
    monkeypatch.setattr(loop_module.subprocess, "run", command)
    caplog.set_level("ERROR")
    assert loop_module.run(tmp_path, force=True) == 1
    state = loop_module.load_state(tmp_path)
    assert state["last_skill_index"] == 0
    assert state["history"][-1]["skill"] == "alpha"
    assert "last_attempt_at" in state
    assert "last_success_at" not in state
    # Daily generation may insert an earlier-sorting skill between paid attempts.
    _make_skill(tmp_path, "aardvark")
    monkeypatch.setattr(loop_module, "discover_skills", lambda root: ["aardvark", "alpha", "beta"])
    assert loop_module.run(tmp_path, force=True) == 1
    assert selected == ["alpha", "beta"]
    assert loop_module.load_state(tmp_path)["last_skill_index"] == 2
    assert "failing-check" in caplog.text
    assert "root cause after prefix" in caplog.text
    assert any(c[:2] == ["git", "clean"] for c in calls), "must exercise rollback"
    assert not any(c[:2] == ["git", "commit"] for c in calls)


def test_issue1010_daily_triggers_stay_on_third_day(loop_module, tmp_path, monkeypatch):
    from datetime import datetime

    current = ["2026-12-06T13:00:23+00:00"]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromisoformat(current[0]).astimezone(tz)

    monkeypatch.setattr(loop_module, "datetime", Clock)
    monkeypatch.delenv("SKILL_LOOP_MIN_INTERVAL_HOURS", raising=False)
    _stub_run(loop_module, monkeypatch, llm_result=None, outcome=None)
    _write_state(loop_module, tmp_path, last_attempt_at=current[0])
    outcomes = []
    for day in range(7, 13):
        current[0] = f"2026-12-{day:02d}T13:00:09+00:00"
        outcomes.append(loop_module.run(tmp_path))
    assert outcomes == [0, 0, 1, 0, 0, 1]
    assert loop_module.load_state(tmp_path)["last_attempt_at"] == current[0]


def test_issue1010_empty_precommit_output_has_explicit_unknown(loop_module, caplog):
    caplog.set_level("ERROR")
    loop_module._log_precommit_failure()
    assert "unknown" in caplog.text.lower()
    assert "(empty)" in caplog.text


def test_issue1010_selection_survives_catalog_insertion(loop_module):
    state = {"last_skill_index": 0, "last_skill_name": "alpha", "history": []}
    assert loop_module.pick_next_skill(["aardvark", "alpha", "beta"], state) == "beta"
    assert state["last_skill_index"] == 2
    assert state["last_skill_name"] == "beta"


def test_issue1010_removed_skill_retains_legacy_index_fallback(loop_module):
    state = {"last_skill_index": 1, "last_skill_name": "removed", "history": []}
    assert loop_module.pick_next_skill(["alpha", "beta"], state) == "alpha"


@pytest.mark.parametrize(
    "skills,index,history_name,expected",
    [
        (["alpha", "beta", "gamma"], 1, "alpha", "gamma"),
        (["aardvark", "alpha", "beta"], 0, "alpha", "alpha"),
        (["alpha", "beta"], 0, "removed", "beta"),
    ],
)
def test_issue1010_legacy_cursor_does_not_rewind_from_history(
    loop_module, skills, index, history_name, expected
):
    state = {"last_skill_index": index, "history": [{"skill": history_name}]}
    assert loop_module.pick_next_skill(skills, state) == expected
