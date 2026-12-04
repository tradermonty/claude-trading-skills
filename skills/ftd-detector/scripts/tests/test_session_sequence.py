"""Issue #921: a repeated or out-of-order bar must not count as an extra rally day."""

import copy

import pytest
from helpers import assign_session_dates, make_rally_history
from post_ftd_monitor import assess_post_ftd_health
from rally_tracker import analyze_single_index, get_market_state
from session_sequence import normalize_sessions
from test_data_gap_reports import deny_network, run_main  # noqa: F401  (autouse fixture)


def rally(ftd_day=None):
    """Correction plus a 3-day rally; Day 3 is FTD-sized when ftd_day=3 (too early to count)."""
    bars, _, day1_idx, _ = make_rally_history(rally_days=3, ftd_day=ftd_day, ftd_gain_pct=2.1)
    return assign_session_dates(bars), day1_idx


def with_duplicate(bars, idx, **changes):
    out = copy.deepcopy(bars)
    extra = copy.deepcopy(out[idx])
    extra.update(changes)
    out.insert(idx + 1, extra)
    return out


# -- normalize_sessions -------------------------------------------------------


def test_exact_duplicate_is_dropped_and_recorded():
    bars, day1 = rally()
    sessions, report = normalize_sessions(with_duplicate(bars, day1 + 1))
    assert sessions == bars
    assert report == {"dropped_duplicates": [bars[day1 + 1]["date"]], "error": None}


def test_conflicting_same_date_rows_are_an_error():
    bars, day1 = rally()
    _, report = normalize_sessions(with_duplicate(bars, day1 + 1, close=1.0))
    assert "two different bars dated " + bars[day1 + 1]["date"] in report["error"]


def test_out_of_order_row_is_an_error():
    bars, _ = rally()
    swapped = copy.deepcopy(bars)
    swapped[-1], swapped[-2] = swapped[-2], swapped[-1]
    _, report = normalize_sessions(swapped)
    assert "out of order" in report["error"]


def test_row_after_as_of_is_an_error():
    bars, _ = rally()
    _, report = normalize_sessions(bars, as_of=bars[-2]["date"])
    assert f"bar dated {bars[-1]['date']} is after the as-of date" in report["error"]
    assert normalize_sessions(bars, as_of=bars[-1]["date"])[1]["error"] is None


def test_clean_history_is_unchanged():
    bars, _ = rally()
    assert normalize_sessions(bars) == (bars, {"dropped_duplicates": [], "error": None})


# -- analyze_single_index / get_market_state ------------------------------------


def test_issue_reproduction_duplicate_day2_keeps_day_count():
    bars, day1 = rally()
    clean = analyze_single_index(bars, "S&P 500")
    dup = analyze_single_index(with_duplicate(bars, day1 + 1), "S&P 500")
    assert clean["state"] == "RALLY_ATTEMPT"
    assert dup["state"] == "RALLY_ATTEMPT"
    assert dup["rally_attempt"]["current_day_count"] == 3
    assert dup["data_quality"]["duplicate_dates_dropped"] == [bars[day1 + 1]["date"]]
    assert "duplicate_dates_dropped" not in clean["data_quality"]


def test_duplicate_cannot_make_day3_an_ftd():
    bars, day1 = rally(ftd_day=3)
    assert analyze_single_index(bars, "S&P 500")["state"] == "RALLY_ATTEMPT"
    state = get_market_state(list(reversed(with_duplicate(bars, day1 + 1))), list(reversed(bars)))
    assert state["combined_state"] != "FTD_CONFIRMED"
    assert state["sp500"]["state"] == "RALLY_ATTEMPT"


@pytest.mark.parametrize("kind", ["conflict", "out_of_order"])
def test_unresolvable_sequence_makes_index_unavailable(kind):
    bars, day1 = rally(ftd_day=3)
    if kind == "conflict":
        bad = with_duplicate(bars, day1 + 1, close=bars[day1 + 1]["close"] * 0.99)
    else:
        bad = copy.deepcopy(bars)
        bad[day1], bad[day1 + 1] = bad[day1 + 1], bad[day1]
    state = get_market_state(list(reversed(bad)), list(reversed(bars)))
    assert state["data_gap"] is True
    assert state["combined_state"] == "NO_SIGNAL"
    assert state["sp500"]["data_gap"] is True
    assert state["sp500"]["error"].startswith("Data error:")
    assert state["sp500"]["data_quality"]["sequence_error"] == state["sp500"]["error"]


def test_post_ftd_health_rejects_unresolvable_history_from_direct_callers():
    bars, day1 = rally()
    market_state = get_market_state(list(reversed(bars)), list(reversed(bars)))
    bad = with_duplicate(bars, day1 + 1, close=1.0)
    result = assess_post_ftd_health(market_state, bad, bars)
    assert result["data_gap"] is True
    assert result["combined_state"] == "NO_SIGNAL"


# -- end to end through ftd_detector.main and the report generator ---------------


def test_end_to_end_duplicate_is_named_in_report(monkeypatch, tmp_path):
    bars, day1 = rally(ftd_day=3)
    dup_date = bars[day1 + 1]["date"]
    report, markdown = run_main(monkeypatch, tmp_path, with_duplicate(bars, day1 + 1), bars)
    assert report["market_state"]["combined_state"] != "FTD_CONFIRMED"
    assert f"dropped 1 exact duplicate bar(s) (dates: {dup_date})" in markdown


def test_end_to_end_conflict_is_unavailable_and_named(monkeypatch, tmp_path):
    bars, day1 = rally(ftd_day=3)
    bad = with_duplicate(bars, day1 + 1, close=1.0)
    report, markdown = run_main(monkeypatch, tmp_path, bad, bars)
    assert report["data_gap"] is True
    assert f"two different bars dated {bars[day1 + 1]['date']}" in markdown
