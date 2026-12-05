"""Session identity tests for distribution-day detection (issue #921)."""

from __future__ import annotations

import copy
import json
from datetime import date

import ibd_monitor
import pytest
from helpers import make_history
from session_sequence import SessionSequenceError, normalize_sessions
from test_ibd_monitor_coverage import distribution_history, run_main


def _analyze(history, as_of=None):
    config = ibd_monitor.load_config(None)
    return ibd_monitor.analyze_index(
        symbol="QQQ",
        benchmark_name="Nasdaq Proxy",
        history=history,
        config=config,
        rule=ibd_monitor._build_rule(config),
        thresholds=ibd_monitor._build_thresholds(config),
        as_of=as_of,
    )


def _with_duplicate(history, at):
    result = copy.deepcopy(history)
    result.insert(at + 1, copy.deepcopy(result[at]))
    return result


def test_exact_duplicate_is_dropped_and_counts_match_clean_history():
    clean = distribution_history(90)
    dup = _with_duplicate(clean, 1)
    clean_result, _ = _analyze(clean)
    assert clean_result.d5_count == 3
    result, flags = _analyze(dup)
    assert (result.d5_count, result.d15_count, result.d25_count) == (
        clean_result.d5_count,
        clean_result.d15_count,
        clean_result.d25_count,
    )
    assert [r["date"] for r in result.active_distribution_days] == [
        r["date"] for r in clean_result.active_distribution_days
    ]
    assert "duplicate_sessions_dropped" in flags
    dropped = [s for s in result.skipped_sessions if s["reason"] == "duplicate_session_dropped"]
    assert dropped == [{"date": clean[1]["date"], "reason": "duplicate_session_dropped"}]
    assert "invalid_close_data" not in flags


def test_duplicate_outside_as_of_slice_is_not_judged():
    clean = distribution_history(90)
    as_of = clean[5]["date"]
    dup = _with_duplicate(clean, 1)
    dup[2]["close"] += 1.0  # conflicting row before the as-of session
    _, flags = _analyze(dup, as_of=as_of)
    assert "duplicate_sessions_dropped" not in flags


def test_conflicting_same_date_row_raises_naming_date():
    history = distribution_history(90)
    conflict = copy.deepcopy(history[2])
    conflict["close"] += 1.0
    history.insert(3, conflict)
    with pytest.raises(SessionSequenceError, match=r"^Data error:.*" + history[2]["date"]):
        _analyze(history)


def test_out_of_order_row_raises_naming_date():
    history = distribution_history(90)
    history[5], history[6] = history[6], history[5]
    with pytest.raises(SessionSequenceError, match=r"^Data error:.*" + history[5]["date"]):
        _analyze(history)


def test_future_dated_row_raises():
    history = make_history([100.0 - i for i in range(30)], start="2999-01-02")
    with pytest.raises(SessionSequenceError, match=r"^Data error:.*2999-01-02"):
        _analyze(history)


@pytest.mark.parametrize("bad_date", ["not-a-date", "2026-13-40", "", None])
def test_invalid_date_raises(bad_date):
    history = distribution_history(90)
    history[4]["date"] = bad_date
    with pytest.raises(SessionSequenceError, match="^Data error:"):
        _analyze(history)


def test_normalize_sessions_reports_without_raising():
    sessions, report = normalize_sessions(
        [{"date": "2026-04-30", "close": 1}, {"date": "2026-04-30", "close": 1}],
        today=date(2026, 5, 1),
    )
    assert len(sessions) == 1
    assert report == {"dropped_duplicates": ["2026-04-30"], "error": None}


def test_main_reports_dropped_duplicate_without_blocking_adds(monkeypatch, tmp_path):
    clean = distribution_history(90)
    rc, _, out = run_main(
        monkeypatch,
        tmp_path,
        {"QQQ": _with_duplicate(clean, 1), "SPY": clean},
        ["--symbols", "QQQ,SPY"],
    )
    assert rc == 0
    payload = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))
    audit = payload["audit"]
    assert "duplicate_sessions_dropped" in audit["audit_flags"]
    assert "incomplete_price_evidence_no_adds" not in audit["audit_flags"]
    assert audit["symbols_unavailable"] == []
    assert {
        "date": clean[1]["date"],
        "reason": "duplicate_session_dropped",
    } in audit["skipped_sessions"]


def test_main_marks_symbol_unavailable_on_sequence_error(monkeypatch, tmp_path, capsys):
    clean = distribution_history(90)
    broken = copy.deepcopy(clean)
    broken[5], broken[6] = broken[6], broken[5]
    rc, _, out = run_main(
        monkeypatch, tmp_path, {"QQQ": broken, "SPY": clean}, ["--symbols", "QQQ,SPY"]
    )
    assert rc == 0
    payload = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))
    audit = payload["audit"]
    assert audit["symbols_loaded"] == ["SPY"]
    [entry] = audit["symbols_unavailable"]
    assert entry["symbol"] == "QQQ"
    assert entry["reason"] == "session_sequence_error"
    assert entry["detail"].startswith("Data error:")
    assert broken[5]["date"] in entry["detail"]
    assert "session_sequence_error" in audit["audit_flags"]
    assert "incomplete_price_evidence_no_adds" in audit["audit_flags"]
    md = next(out.glob("*.md")).read_text(encoding="utf-8")
    assert "QQQ (session_sequence_error)" in md
    assert "Data error: bar dated" in md and broken[5]["date"] in md
    assert "WARNING: QQQ cannot be evaluated" in capsys.readouterr().err


def test_main_exits_when_every_symbol_has_sequence_error(monkeypatch, tmp_path, capsys):
    broken = distribution_history(90)
    broken[5], broken[6] = broken[6], broken[5]
    rc, _, _ = run_main(monkeypatch, tmp_path, {"QQQ": broken}, ["--symbols", "QQQ"])
    assert rc == 1
    assert "no symbols loaded" in capsys.readouterr().err


def test_time_suffixed_dates_are_accepted_and_compared_by_day():
    rows = [
        {"date": "2026-11-20 00:00:00", "close": 2.0},
        {"date": "2026-11-19 00:00:00", "close": 1.0},
        {"date": "2026-11-19 00:00:00", "close": 1.0},
    ]
    sessions, report = normalize_sessions(rows, today=date(2026, 11, 20))
    assert report == {"dropped_duplicates": ["2026-11-19 00:00:00"], "error": None}
    assert len(sessions) == 2


def test_differently_formatted_label_with_same_values_is_a_duplicate():
    rows = [
        {"date": "2026-11-20", "close": 2.0},
        {"date": "2026-11-20 00:00:00", "close": 2.0},
        {"date": "2026-11-19", "close": 1.0},
    ]
    sessions, report = normalize_sessions(rows, today=date(2026, 11, 20))
    assert report == {"dropped_duplicates": ["2026-11-20 00:00:00"], "error": None}
    assert [s["date"] for s in sessions] == ["2026-11-20", "2026-11-19"]


def test_as_of_slice_keeps_a_conflicting_same_day_row_in_another_format():
    # Codex review round 3: slicing must use the session day, like validation.
    clean = distribution_history(90)
    as_of = clean[0]["date"]
    conflicting = copy.deepcopy(clean)
    first = copy.deepcopy(conflicting[0])
    first["date"] = as_of + " 00:00:00"
    first["close"] += 1.0
    conflicting.insert(0, first)
    with pytest.raises(SessionSequenceError, match=as_of):
        _analyze(conflicting, as_of=as_of)


def test_missing_newest_date_is_unavailable_not_a_crash(monkeypatch, tmp_path):
    # Codex review round 3: no KeyError before session validation runs.
    clean = distribution_history(90)
    broken = copy.deepcopy(clean)
    del broken[0]["date"]
    rc, _, out = run_main(
        monkeypatch, tmp_path, {"QQQ": broken, "SPY": clean}, ["--symbols", "QQQ,SPY"]
    )
    assert rc == 0
    payload = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))
    [entry] = payload["audit"]["symbols_unavailable"]
    assert entry["symbol"] == "QQQ"
    assert entry["reason"] == "session_sequence_error"
    assert payload["audit"]["symbols_loaded"] == ["SPY"]


def test_lookback_minimum_is_rechecked_after_dropping_duplicates():
    # Codex review: 79 distinct sessions plus one duplicate are still below 80.
    short = distribution_history(79)
    _, clean_flags = _analyze(short)
    assert "insufficient_lookback" in clean_flags
    _, flags = _analyze(_with_duplicate(short, 10))
    assert "duplicate_sessions_dropped" in flags
    assert "insufficient_lookback" in flags
