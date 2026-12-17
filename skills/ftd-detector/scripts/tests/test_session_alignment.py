"""A stale confirmation cannot outweigh a newer invalidation (#1098)."""

import pytest
from ftd_lifecycle import select_ftd_source
from helpers import assign_session_dates, make_bar
from post_ftd_monitor import assess_post_ftd_health, calculate_ftd_quality_score
from rally_tracker import get_market_state
from test_data_gap_reports import deny_network, run_main  # noqa: F401


def history():
    closes = [100] * 61 + [99, 97, 95, 92, 90, 91, 91.2, 91.6, 94, 88]
    return assign_session_dates(
        [make_bar(c, high=c + 1, low=c - 0.5, volume=2000 if c == 94 else 1000) for c in closes]
    )


@pytest.mark.parametrize("lagging", ["sp500", "nasdaq"])
@pytest.mark.parametrize("label", ["NASDAQ", "QQQ (Nasdaq-100 ETF proxy)"])
def test_mismatched_sessions_preserve_evidence_without_selecting_an_ftd(lagging, label):
    bars = history()
    # A duplicate at the stale end makes the raw lengths identical.
    stale = bars[:-1] + [dict(bars[-2])]
    sp, nq = (stale, bars) if lagging == "sp500" else (bars, stale)
    state = get_market_state(sp[::-1], nq[::-1], nasdaq_label=label, as_of=bars[-1]["date"])
    assert state["data_gap"] is True and state["combined_state"] == "NO_SIGNAL"
    mismatch = state["session_mismatch"]
    assert mismatch["lagging_index"] == lagging
    assert mismatch["sp500"] == sp[-1]["date"]
    assert mismatch["nasdaq"] == nq[-1]["date"]
    assert label in mismatch["reason"]
    assert select_ftd_source(state) is None
    assert calculate_ftd_quality_score(state)["reason"] == mismatch["reason"]

    result = assess_post_ftd_health(state, sp, nq)
    assert result[lagging]["state"] == "FTD_CONFIRMED"
    assert result[lagging]["data_quality"]["duplicate_dates_dropped"] == [bars[-2]["date"]]
    other = "sp500" if lagging == "nasdaq" else "nasdaq"
    assert result[other]["state"] == "FTD_INVALIDATED"
    assert result["market_status"] is result["ftd_index"] is None
    assert result["dual_confirmation"] is False
    assert "ftd_invalidation" not in result and "post_ftd_distribution" not in result
    score = result["quality_score"]
    assert score["signal"] == "Unavailable: data gap"
    assert score["total_score"] == 0 and "ftd_source" not in score
    assert score["reason"] == mismatch["reason"]


def test_reports_name_both_sessions_and_lagging_instrument(monkeypatch, tmp_path):
    bars = history()
    report, md = run_main(monkeypatch, tmp_path, bars, bars[:-1])
    assert report["data_gap"] is report["market_state"]["data_gap"] is True
    mismatch = report["market_state"]["session_mismatch"]
    assert mismatch["lagging_index"] == "nasdaq"
    assert mismatch["reason"] in md
    for key, bar in (("sp500", bars[-1]), ("nasdaq", bars[-2])):
        assert report[key]["last_session_date"] == bar["date"]
        assert bar["date"] in md
    assert "State unavailable (data gap)" in md
    assert "Strong FTD" not in md


@pytest.mark.parametrize("failed", [True, False])
def test_aligned_last_session_can_precede_as_of(failed):
    bars = history()
    series = bars if failed else bars[:-1]
    dup = series + [dict(series[-1])]
    state = get_market_state(dup[::-1], series[::-1], as_of=bars[-1]["date"])
    result = assess_post_ftd_health(state, dup, series)
    assert result["data_gap"] is False
    assert result["combined_state"] == ("FTD_INVALIDATED" if failed else "FTD_CONFIRMED")
    assert result["quality_score"]["total_score"] == (0 if failed else 100)


def test_post_ftd_rechecks_direct_callers_histories():
    bars = history()
    state = get_market_state(bars[-2::-1], bars[-2::-1])
    assert state["dual_confirmation"] is True
    result = assess_post_ftd_health(state, bars, bars[:-1])
    assert result["combined_state"] == "NO_SIGNAL" and result["data_gap"]
    assert result["market_status"] is result["ftd_index"] is None
    assert result["quality_score"]["signal"] == "Unavailable: data gap"
