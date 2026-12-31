"""Fictional forward reviews across days, from the CLI to the journal handoff."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from scripts import research_shadow as shadow

DEMO = (
    Path(__file__).resolve().parents[2]
    / "examples/workflows/research-shadow-monitoring/replay-inputs/manifest.json"
)


@pytest.fixture
def data():
    return shadow.load(DEMO)


def execute(data, root):
    return shadow.load(shadow.run(data, root) / "summary.json")


def advance(data, summary, index):
    source = data["registration"]["calendar"][index]
    data["as_of"] = source["date"] + "T23:59:59Z"
    data["previous_summary_sha256"] = summary["summary_sha256"]
    data["correction_reason"] = None


def test_cli_and_note(data, tmp_path, capsys):
    args = ["--manifest", str(DEMO), "--output-dir", str(tmp_path)]
    assert shadow.main(args) == 0
    out = Path(capsys.readouterr().out.strip())
    summary = shadow.load(out / "summary.json")
    assert summary["complete_sessions"] == summary["expected_sessions"] == 3
    assert summary["eligible_signals"] == 2 and summary["independent_events"] == 1
    assert summary["research_state"] == "KEEP_COLLECTING"
    assert summary["operating_state"] == "UNMET"
    assert summary["trade_authorization"] == "NOT_AUTHORIZED"
    assert summary["review"]["test"] is None
    assert "No test performed" in (out / "summary.md").read_text()
    note = shadow.load(out / "journal-note.json")["payload"]
    assert note["target_id"] == data["plan"]["design"]["revision_id"]
    assert note["extra"]["summary_sha256"] == summary["summary_sha256"]
    assert shadow.main(args) == 0
    assert list(tmp_path.iterdir()) == [out]


def test_rehearsal_then_gap_then_no_signal(data, tmp_path):
    rehearsal, _, quiet, _ = data["observations"]
    data.update(observations=[rehearsal], as_of="2026-01-12T23:59:59Z")
    missing = execute(data, tmp_path)
    assert missing["actual_start"] is None and missing["complete_sessions"] == 0
    assert missing["expected_sessions"] == 1
    assert missing["research_state"] == "REPAIR_DATA"
    advance(data, missing, 1)
    data["observations"].extend([quiet, deepcopy(quiet)])
    later = execute(data, tmp_path)
    assert later["actual_start"] == "2026-01-13" and later["intended_start"] == "2026-01-12"
    assert later["complete_sessions"] == 1 and later["expected_sessions"] == 2
    assert later["eligible_signals"] == later["independent_events"] == 0
    assert later["first_discrepancy"]["date"] == "2026-01-12"
    assert later["incident_count"] == 1


def test_repair_preserves_previous_reports(data, tmp_path):
    out = tmp_path / "000001"
    row = data["observations"][1]["observed"]
    row["balance"] += 1
    prev = execute(data, tmp_path)
    first = prev["first_discrepancy"]
    assert first["field"] == "balance" and first["observed"] == first["expected"] + 1
    assert first["next_check"]
    original = {p: p.read_bytes() for p in out.iterdir()}
    row["balance"] -= 1
    with pytest.raises(ValueError, match="stale review"):
        execute(data, tmp_path)
    data["previous_summary_sha256"] = prev["summary_sha256"]
    with pytest.raises(ValueError, match="correction reason"):
        execute(data, tmp_path)
    data["correction_reason"] = "Corrected a fictional transcription error."
    result = execute(data, tmp_path)
    assert (
        result["incident_count"] == 0
        and result["previous_summary_sha256"] == prev["summary_sha256"]
    )
    assert all(p.read_bytes() == content for p, content in original.items())
    assert shadow.load(tmp_path / "000002/journal-note.json")["payload"]["extra"][
        "correction_reason"
    ]


def at_look(data):
    row = data["observations"][1]
    n = data["plan"]["looks"][0]["independent_events"]
    for side in ("expected", "observed"):
        row[side]["records"] = [
            [f"s{i}", row["date"], f"event-{i}", "closed", 0.25 + (1 if i % 2 else -1)]
            for i in range(n)
        ]


def test_single_look_then_new_outcome(data, tmp_path):
    at_look(data)
    first = execute(data, tmp_path)
    assert first["research_state"] == "KEEP_COLLECTING" and first["looks_tested"] == 1
    assert first["review"]["test"]["look"] == 1
    assert execute(data, tmp_path) == first
    advance(data, first, 3)
    for side in ("expected", "observed"):
        data["observations"][-1][side]["records"][0][3:] = ["closed", 0.2]
    second = execute(data, tmp_path)
    assert second["independent_events"] == first["independent_events"] + 1
    assert second["looks_tested"] == 1 and second["review"]["test"] is None
    advance(data, second, 4)
    data["correction_reason"] = "Changed a historical value."
    data["observations"][1]["observed"]["records"][0][4] = 0.5
    with pytest.raises(ValueError, match="cannot revise"):
        execute(data, tmp_path)


@pytest.mark.parametrize("status,outcome", [("open", None), ("closed", 0.2)])
def test_no_reopening_assessed_event(data, tmp_path, status, outcome):
    at_look(data)
    first = execute(data, tmp_path)
    advance(data, first, 3)
    when = data["as_of"][:10]
    row = deepcopy(data["observations"][-1])
    row.update(date=when, recorded_at=when + "T22:00:00Z")
    for side in ("expected", "observed"):
        row[side]["records"] = [["another", when, "event-0", status, outcome]]
    data["observations"].append(row)
    with pytest.raises(ValueError, match="cannot reopen"):
        execute(data, tmp_path)


def test_gap_blocks_look_and_risk_stop_is_terminal(data, tmp_path):
    at_look(data)
    del data["observations"][2]
    gap = execute(data, tmp_path)
    assert gap["research_state"] == "REPAIR_DATA" and not gap["looks_tested"]
    advance(data, gap, 3)
    data["metrics"]["drawdown_percent"] = 90
    stop = execute(data, tmp_path)
    assert stop["research_state"] == "STOP_RISK_LIMIT"
    assert stop["review"]["test"] is None and stop["incident_count"] == 2
    assert execute(data, tmp_path) == stop
    advance(data, stop, 4)
    with pytest.raises(ValueError, match="test stopped"):
        execute(data, tmp_path)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema", "other"),
        ("registration.approval.decision", "live"),
        ("registration.approval.reviewer", " "),
        ("registration.note.capture", "retrospective_import"),
        ("registration.note.payload.target_id", "wrong-revision"),
        ("registration.note.recorded_at", "2026-01-13T00:00:00Z"),
        ("registration.approval.recorded_at", "2026-01-12T00:00:00Z"),
        ("registration.approval.audit_sha256", "a" * 64),
        ("registration.approval.plan_sha256", "a" * 64),
        ("registration.approval.calendar_sha256", "a" * 64),
        ("audit.claims.strategy.version", "other"),
        ("audit.claims.rule_frozen", False),
        ("audit.disposition", "HOLD"),
        ("audit.blocking_reasons", ["unresolved"]),
        ("audit.trade_authorization", "AUTHORIZED"),
        ("plan.plan_sha256", "a" * 64),
        ("plan.design.data_version", "new"),
        ("registration.calendar", []),
        ("previous_summary_sha256", "b" * 64),
        ("as_of", "2026-01-14T09:01:00Z"),
        ("correction_reason", " "),
        ("metrics", {"undeclared": -1}),
    ],
)
def test_invalid_inputs_do_not_publish(data, tmp_path, field, value):
    obj = data
    *keys, key = field.split(".")
    for k in keys:
        obj = obj[k]
    obj[key] = value
    with pytest.raises(ValueError):
        execute(data, tmp_path)
    assert not list(tmp_path.iterdir())


def test_audit_cannot_run_after_human_decision(data, tmp_path):
    data["audit"]["claims"]["period"]["end"] = "2026-01-09"
    data["registration"]["approval"]["audit_sha256"] = shadow.digest(data["audit"])
    with pytest.raises(ValueError, match="out-of-order"):
        execute(data, tmp_path)


def test_cli_rejects_late_calendar_and_damaged_history(data, tmp_path, capsys):
    manifest = tmp_path / "input.json"
    root = tmp_path / "history"
    data["registration"]["calendar"][-1]["date"] = "2026-01-26"
    manifest.write_text(json.dumps(data))
    assert shadow.main(["--manifest", str(manifest), "--output-dir", str(root)]) == 2
    assert "window" in capsys.readouterr().err
    assert not root.exists()
    original = shadow.load(DEMO)
    execute(original, root)
    (root / "000001/exceptions.json").write_text("[{}]")
    with pytest.raises(ValueError, match="damaged"):
        execute(original, root)


def test_wait_for_next_day_deadline_before_using_a_look(data, tmp_path):
    at_look(data)
    registration = data["registration"]
    registration["calendar"][2]["due_at"] = "2026-01-15T01:00:00Z"
    registration["approval"]["calendar_sha256"] = shadow.digest(registration["calendar"])
    row = data["observations"].pop()
    waiting = execute(data, tmp_path)
    assert waiting["pending_sessions"] == ["2026-01-14"]
    assert waiting["looks_tested"] == waiting["incident_count"] == 0
    assert waiting["research_state"] == "KEEP_COLLECTING"
    advance(data, waiting, 3)
    row["recorded_at"] = "2026-01-15T00:30:00Z"
    data["observations"].append(row)
    quiet = deepcopy(data["observations"][2])
    quiet.update(date="2026-01-15", recorded_at="2026-01-15T22:00:00Z")
    data["observations"].append(quiet)
    result = execute(data, tmp_path)
    assert result["looks_tested"] == 1 and result["complete_sessions"] == 4


def test_open_signal_can_settle_in_two_snapshots(data, tmp_path):
    at_look(data)
    first = execute(data, tmp_path)
    advance(data, first, 3)
    data["observations"][-1]["observed"]["records"][0][3:] = ["closed", 0.3]
    next_day = execute(data, tmp_path)
    assert next_day["first_discrepancy"]["field"] == "status"
    assert next_day["research_state"] == "REPAIR_DATA" and next_day["looks_tested"] == 1
    advance(data, next_day, 4)
    data["observations"][-1]["expected"]["records"][0][3:] = ["closed", 0.3]
    last = execute(data, tmp_path)
    assert last["first_discrepancy"]["field"] == "session"
    assert (
        last["independent_events"] == first["independent_events"] + 1 and last["looks_tested"] == 1
    )


def _add_quiet_session(data, summary, index):
    advance(data, summary, index)
    quiet = deepcopy(data["observations"][2])
    when = data["as_of"][:10]
    quiet.update(date=when, recorded_at=when + "T22:00:00Z")
    data["observations"].append(quiet)


def _disputed_close(data, root):
    at_look(data)
    row = data["observations"][-1]
    # Include a tested signal and two pending signals in the same session.
    for side in ("expected", "observed"):
        tested = data["observations"][1][side]["records"].pop()
        tested[1] = row["date"]
        row[side]["records"].extend([tested, ["other", row["date"], "e3", "open", None]])
    first = execute(data, root)
    assert first["looks_tested"] == 1 and "e2" not in first["tested_events"]
    _add_quiet_session(data, first, 3)
    row["expected"]["records"][0][3:] = ["closed", 0.3]
    row["observed"]["records"][0][3:] = ["closed", 0.2]
    second = execute(data, root)
    assert second["research_state"] == "REPAIR_DATA"
    assert second["first_discrepancy"]["field"] == "outcome"
    assert second["looks_tested"] == 1
    return row, second


@pytest.mark.parametrize("side,value", [("observed", 0.3), ("expected", 0.2)])
def test_repair_untested_outcome_after_look(data, tmp_path, side, value):
    row, previous = _disputed_close(data, tmp_path)
    _add_quiet_session(data, previous, 4)
    row[side]["records"][0][4] = value
    with pytest.raises(ValueError, match="correction reason"):
        execute(data, tmp_path)
    data["correction_reason"] = "Corrected a transcription error in the closing value."
    result = execute(data, tmp_path)
    assert result["research_state"] == "KEEP_COLLECTING"
    assert result["incident_count"] == 0 and result["looks_tested"] == 1
    assert result["tested_events"] == previous["tested_events"]
    assert result["correction_reason"] == data["correction_reason"]
    assert execute(data, tmp_path) == result
    assert shadow.load(tmp_path / "000002/summary.json") == previous
    # A resolved exception cannot authorize a further rewrite.
    _add_quiet_session(data, result, 5)
    data["correction_reason"] = "Changed an agreed value."
    row[side]["records"][0][4] = 0.5
    with pytest.raises(ValueError, match="cannot revise"):
        execute(data, tmp_path)


@pytest.mark.parametrize("change", ["tested", "event", "balance", "reopen", "timestamp"])
def test_outcome_repair_cannot_rewrite_frozen_session(data, tmp_path, change):
    row, previous = _disputed_close(data, tmp_path)
    _add_quiet_session(data, previous, 4)
    data["correction_reason"] = "Rechecked the closing value."
    row["observed"]["records"][0][4] = 0.3
    for side in ("expected", "observed"):
        records = row[side]["records"]
        if change == "tested":
            records[1][4] += 1
        elif change == "event":
            records[0][2] = "replacement"
        elif change == "balance":
            row[side]["balance"] += 1
        elif change == "reopen":
            records[0][3:] = ["open", None]
        else:
            row["recorded_at"] = row["date"] + "T21:00:00Z"
    with pytest.raises(ValueError, match="cannot revise"):
        execute(data, tmp_path)
    assert not (tmp_path / "000003").exists()


def test_repair_does_not_allow_a_same_cutoff_settlement(data, tmp_path):
    row, previous = _disputed_close(data, tmp_path)
    data["previous_summary_sha256"] = previous["summary_sha256"]
    data["correction_reason"] = "Verified the closing value."
    row["observed"]["records"][0][4] = 0.3
    for side in ("expected", "observed"):
        row[side]["records"][2][3:] = ["closed", 0.1]
    with pytest.raises(ValueError, match="later cutoff"):
        execute(data, tmp_path)
    _add_quiet_session(data, previous, 4)
    data["correction_reason"] = "Verified the closing value."
    assert execute(data, tmp_path)["research_state"] == "KEEP_COLLECTING"


def test_outside_deadline_and_reordered_or_duplicate_days(data, tmp_path):
    calendar = data["registration"]["calendar"]
    calendar[1], calendar[2] = calendar[2], calendar[1]
    with pytest.raises(ValueError, match="unique and ordered"):
        execute(data, tmp_path)
    calendar[1] = calendar[0]
    with pytest.raises(ValueError, match="unique and ordered"):
        execute(data, tmp_path)


def test_reject_rewriting_history_even_with_a_new_approval(data, tmp_path):
    first = execute(data, tmp_path)
    advance(data, first, 3)
    data["registration"]["approval"]["reviewer"] = "another-reviewer"
    with pytest.raises(ValueError, match="registration changed"):
        execute(data, tmp_path)


def test_staging_failure_does_not_replace_prior_run(data, tmp_path, monkeypatch):
    first = execute(data, tmp_path)
    advance(data, first, 3)

    def fail(*args):
        raise OSError("simulated write failure")

    monkeypatch.setattr(Path, "rename", fail)
    with pytest.raises(OSError, match="simulated"):
        execute(data, tmp_path)
    assert list(tmp_path.iterdir()) == [tmp_path / "000001"]
    assert shadow.load(tmp_path / "000001/summary.json") == first


def test_complete_final_calendar_without_signals_does_not_extend(data, tmp_path):
    quiet = data["observations"][2]
    data["observations"] = []
    for day in data["registration"]["calendar"]:
        row = deepcopy(quiet)
        row.update(date=day["date"], recorded_at=day["date"] + "T22:00:00Z")
        data["observations"].append(row)
    data["as_of"] = "2026-02-13T23:59:59Z"
    result = execute(data, tmp_path)
    assert result["expected_sessions"] == 10 and result["eligible_signals"] == 0
    assert result["deadline_exclusive"] == "2026-01-26"
    assert result["research_state"] == "TOO_FEW_OBSERVATIONS"


def test_finder_metadata_does_not_interrupt_history(data, tmp_path):
    previous = execute(data, tmp_path)
    for name in (".DS_Store", "._000001"):
        (tmp_path / name).write_bytes(b"metadata")
    assert execute(data, tmp_path) == previous
    advance(data, previous, 3)
    following = execute(data, tmp_path)
    assert following["previous_summary_sha256"] == previous["summary_sha256"]
    assert (tmp_path / "000002/summary.json").is_file()
    assert (tmp_path / ".DS_Store").read_bytes() == b"metadata"


@pytest.mark.parametrize("entry", ["notes.md", "000003", "._unexpected", ".DS_Store"])
def test_unexpected_history_entries_identify_the_path(data, tmp_path, entry):
    execute(data, tmp_path)
    stray = tmp_path / entry
    if entry == "notes.md":
        stray.touch()
    else:
        stray.mkdir()
    with pytest.raises(ValueError, match="unbroken") as exc:
        execute(data, tmp_path)
    assert entry in str(exc.value)
    assert not (tmp_path / "000002").exists()
