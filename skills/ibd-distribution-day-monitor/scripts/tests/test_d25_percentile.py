"""Per-symbol d25 context uses only complete, earlier observations (#676)."""

from datetime import date, timedelta
from functools import lru_cache

import _market_calendar
import ibd_monitor
import pytest
from distribution_day_tracker import (
    count_active_in_window,
    detect_distribution_days,
    enrich_records,
)
from helpers import make_bar
from models import DistributionDayRule, RiskThresholds
from test_ibd_monitor_coverage import read_report, run_main


@pytest.fixture(scope="module", autouse=True)
def _cache_fixture_calendar():
    # Replaying 50 cutoffs otherwise queries the same early-close dates repeatedly.
    with pytest.MonkeyPatch.context() as patch:
        cached = lru_cache(maxsize=128)(_market_calendar.session_for_date)
        patch.setattr(_market_calendar, "session_for_date", cached)
        yield


def _bars():
    # Explicit XNYS closures in the fixture, including the day before Black Friday.
    holidays = {"2025-11-27", "2025-12-25", "2026-01-01", "2026-01-19", "2026-02-16"}
    day = date(2025, 11, 25)
    bars = []
    while len(bars) < 86:
        if day.weekday() < 5 and day.isoformat() not in holidays:
            bars.append(make_bar(day.isoformat(), 100))
        day += timedelta(days=1)
    return bars[::-1]


def _analyze(bars, rule=None, as_of=None):
    return ibd_monitor.analyze_index(
        "QQQ", "test", bars, {}, rule or DistributionDayRule(), RiskThresholds(), as_of
    )[0]


def _selloff(bars, age):
    bars[age] = make_bar(bars[age]["date"], 99, volume=1_500_000)


def test_cli_prior_only_midrank_no_extra_calls_or_exposure_effect(monkeypatch, tmp_path):
    qqq, spy = _bars(), _bars()
    _selloff(qqq, 0)
    rc, client, out = run_main(monkeypatch, tmp_path, {"QQQ": qqq, "SPY": spy})
    assert rc == 0
    assert client.requested == [("QQQ", 85), ("SPY", 85)]
    report, _ = read_report(out)
    state = report["market_distribution_state"]
    assert state["overall_risk_level"] == "NORMAL"
    assert report["portfolio_action"]["target_exposure_pct"] == 100
    first, second = state["index_results"]
    assert first["d25_count"] == 1
    assert first["d25_percentile"] == {
        "value": 100,
        "sample_size": 50,
        "tie_method": "midrank",
        "first_date": qqq[50]["date"],
        "last_date": qqq[1]["date"],
    }
    assert second["d25_count"] == 0
    assert second["d25_percentile"]["value"] == 50
    markdown = next(out.glob("*.md")).read_text()
    assert "d25 percentile = 100 (50 prior sessions, midrank)" in markdown
    assert "d25 percentile = 50 (50 prior sessions, midrank)" in markdown


@pytest.mark.parametrize("source,expiry", [("high", 25), ("close", 25), ("high", 10)])
def test_prior_counts_match_independent_as_of_replays(source, expiry):
    bars = _bars()
    for age in (3, 13, 26, 50, 75):
        _selloff(bars, age)
    bars[10]["high"] = 106  # Removes the age-13 DD only from this date onward.
    rule = DistributionDayRule(expiration_sessions=expiry, invalidation_price_source=source)
    result = _analyze(bars, rule)
    counts = []
    for age in range(1, 51):
        history = bars[age:]
        records, skipped = detect_distribution_days(history, rule)
        assert not skipped
        counts.append(count_active_in_window(enrich_records(records, history, rule), 25))
    below = sum(c < result.d25_count for c in counts)
    equal = counts.count(result.d25_count)
    assert result.d25_percentile["value"] == (below + equal / 2) * 100 / 50


def test_expired_record_still_counts_on_all_26_prior_dates():
    bars = _bars()
    _selloff(bars, 26)
    result = _analyze(bars)
    assert result.d25_count == 0
    # 26 dates with a higher count, 24 ties.
    assert result.d25_percentile["value"] == 24


def test_invalidation_today_does_not_erase_previous_observations():
    bars = _bars()
    _selloff(bars, 12)
    bars[0]["high"] = 106
    assert _analyze(bars).d25_percentile["value"] == 38
    earlier = _analyze(bars, as_of=bars[1]["date"])
    assert earlier.d25_percentile["value"] == 89
    assert earlier.d25_percentile == _analyze(bars[1:]).d25_percentile


def test_early_close_at_oldest_volume_reference_needs_the_last_full_session():
    bars = _bars()[7:]
    assert bars[76]["date"] == "2025-11-28"
    _selloff(bars, 75)
    assert _analyze(bars[:77]).d25_percentile is None
    assert _analyze(bars[:78]).d25_percentile["value"] == 49
    bars[77]["volume"] = 2_000_000
    assert _analyze(bars).d25_percentile["value"] == 50


@pytest.mark.parametrize(
    "field,value",
    [("close", None), ("volume", 0), ("high", float("nan")), ("high", 90), ("high", "bad")],
)
def test_bad_input_withholds_rank_instead_of_using_zero(field, value):
    bars = _bars()
    bars[61][field] = value
    assert _analyze(bars).d25_percentile is None


def test_current_dd_with_nonfinite_invalidation_price_withholds_rank():
    bars = _bars()
    bars[0] = make_bar(bars[0]["date"], 1.73e308, volume=1_500_000)
    bars[1] = make_bar(bars[1]["date"], 1.75e308)
    assert _analyze(bars).d25_percentile is None


def test_close_based_invalidation_can_still_rank_without_highs():
    bars = _bars()
    for row in bars:
        row.pop("high")
    result = _analyze(bars, DistributionDayRule(invalidation_price_source="close"))
    assert result.d25_percentile["value"] == 50


def test_missing_session_cannot_be_patched_with_an_older_bar():
    bars = _bars()
    bars.pop(34)
    assert _analyze(bars).d25_percentile is None


def test_short_history_reports_unavailable(monkeypatch, tmp_path):
    rc, _, out = run_main(monkeypatch, tmp_path, {"QQQ": _bars()[:76]}, ["--symbols", "QQQ"])
    assert rc == 0
    report, _ = read_report(out)
    first = report["market_distribution_state"]["index_results"][0]
    assert first["d25_percentile"] is None
    assert "d25 percentile unavailable" in next(out.glob("*.md")).read_text()
