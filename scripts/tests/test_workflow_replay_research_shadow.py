"""Offline handoffs and human gates for the research shadow monitoring replay."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import workflow_replay as replay

SPEC = ROOT / "examples/workflows/research-shadow-monitoring/replay.yaml"
INPUTS = SPEC.parent / "replay-inputs"


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _snapshot(tmp_path, data):
    path = tmp_path / "inputs" / "snapshot.json"
    path.parent.mkdir()
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "variant,golden", [("required-only", "replay-run"), ("full-path", "replay-run-full-path")]
)
def test_shadow_replay_runs_monitor_and_disposable_journal(tmp_path, monkeypatch, variant, golden):
    calls = []
    run = replay._run_cli

    def track(command, *args, **kwargs):
        calls.append(command)
        return run(command, *args, **kwargs)

    monkeypatch.setattr(replay, "_run_cli", track)
    output = tmp_path / "published"
    report = replay.execute_replay(ROOT, SPEC, variant, output)
    assert replay.compare_trees(output, SPEC.parent / golden) == []
    assert report["status"] == "completed"
    assert [step["executor_mode"] for step in report["steps"]] == [
        "manual_contract",
        "composite",
        "native_cli",
        "composite",
    ]
    assert Path(calls[0][1]).name == "research_shadow.py"
    assert [c[2] for c in calls if Path(c[1]).name == "journal.py"] == [
        "init",
        "import",
        "append",
        "validate",
    ]
    assert not Path(calls[-1][calls[-1].index("--journal") + 1]).exists()
    summary = _read(output / "03_summary.json")
    assert summary["expected_sessions"] == summary["complete_sessions"] == 3
    assert summary["intended_start"] == summary["actual_start"] == "2026-01-12"
    assert summary["eligible_signals"] == 2
    assert summary["independent_events"] == 1
    assert summary["operating_state"] == "UNMET"
    assert summary["research_state"] == "KEEP_COLLECTING"
    assert summary["looks_tested"] == 0
    assert summary["review"]["test"] is None
    assert _read(output / "03_exceptions.json") == []
    sessions = _read(output / "03_sessions.json")
    assert [row["signal_count"] for row in sessions] == [1, 0, 1]
    note = _read(output / "03_journal-note.json")["payload"]
    record = _read(output / "04_review_record.json")
    assert note["extra"]["summary_sha256"] == summary["summary_sha256"]
    assert record["receipt"]["note_id"] == note["note_id"]
    assert record["receipt"]["revision_id"] == summary["revision_id"]
    assert record["trade_authorization"] == "NOT_AUTHORIZED"


@pytest.mark.parametrize(
    "case,state,complete", [("incomplete", "REPAIR_DATA", 2), ("stopped", "STOP_RISK_LIMIT", 3)]
)
def test_shadow_review_records_incomplete_and_stopped_paths(tmp_path, case, state, complete):
    data = _read(INPUTS / "manifest.json")
    if case == "incomplete":
        data["observations"].pop()
    else:
        data["metrics"]["drawdown_percent"] = 100
    overrides = {
        "shadow_manifest": _snapshot(tmp_path, data),
        "human_review": INPUTS / f"human-review-{case}.json",
    }
    output = tmp_path / "published"
    report = replay.execute_replay(ROOT, SPEC, "full-path", output, input_overrides=overrides)
    # Recording a stop completes the workflow without resuming observation.
    assert report["status"] == "completed"
    summary = _read(output / "03_summary.json")
    assert summary["expected_sessions"] == 3
    assert summary["complete_sessions"] == complete
    assert summary["research_state"] == state
    assert summary["looks_tested"] == 0
    assert summary["review"]["test"] is None
    record = _read(output / "04_review_record.json")
    assert record["human_review"]["research_state"] == state
    assert record["trade_authorization"] == "NOT_AUTHORIZED"
    incidents = _read(output / "03_exceptions.json")
    if case == "incomplete":
        assert len(incidents) == 1
        assert record["first_discrepancy"] == incidents[0]
        assert incidents[0]["date"] == "2026-01-14"
        assert incidents[0]["observed"] is None
        sessions = _read(output / "03_sessions.json")
        assert sessions[-1]["status"] == "missing"
        assert sessions[-1]["signal_count"] is None
    else:
        assert incidents == []


@pytest.mark.parametrize(
    "case,completed", [("blocked", [1]), ("withheld", [1]), ("stale-review", [1, 2, 3])]
)
def test_shadow_human_gates_fail_before_publication(tmp_path, case, completed):
    data = _read(INPUTS / "manifest.json")
    if case == "blocked":
        data["audit"]["blocking_reasons"] = ["unresolved"]
    elif case == "withheld":
        data["registration"]["approval"]["decision"] = "withheld"
    else:
        # Same research and operating states. The previous review must still be rejected.
        data["metrics"]["drawdown_percent"] = 3
    output = tmp_path / "published"
    output.mkdir()
    (output / "previous").write_text("untouched")
    with pytest.raises(replay.ReplayError) as error:
        replay.execute_replay(
            ROOT,
            SPEC,
            "required-only",
            output,
            input_overrides={"shadow_manifest": _snapshot(tmp_path, data)},
        )
    assert error.value.completed_steps == completed
    assert list(output.iterdir()) == [output / "previous"]
    assert (output / "previous").read_text() == "untouched"
