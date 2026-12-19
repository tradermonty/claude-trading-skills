"""Point-in-time controls, follow-up cutoffs and overlap-aware FTD summaries."""

from datetime import date, timedelta
from math import sqrt

import pytest

from scripts.ftd_study.outcomes import estimate, match, outcome, partition


def _bar(close, low=None):
    return {"close": close, "low": close if low is None else low}


def _panel(size, *, events=(), controls=()):
    # The outcomes layer receives a session grid already validated by the detector.
    dates = [(date(2025, 1, 2) + timedelta(days=i)).isoformat() for i in range(size)]
    bars = [_bar(100.0, 95.0) for _ in dates]
    rows = [{"kind": "other", "state": "NO_SIGNAL"} for _ in dates]
    for i in controls:
        rows[i] = {"kind": "control", "stage": 4, "state": "FTD_WINDOW", "rally_low": 90}
    for i in events:
        rows[i] = {
            "kind": "event",
            "stage": 4,
            "state": "FTD_CONFIRMED",
            "ftd_date": dates[i],
            "rally_low": 90,
            "score": 80,
        }
    return dates, bars, rows


def test_nearest_prior_same_stage_without_replacement_or_hindsight():
    _, _, rows = _panel(10, controls=[0, 1, 2, 5, 7], events=[3, 4, 6, 8])
    for i in (1, 5, 8):
        rows[i]["stage"] = 5
    # Control 2 can confirm later. The event at 6 cannot use control 7 or reuse 2.
    assert match(rows, 0, 4) == [(3, 2)]
    assert match(rows, 0, 10) == [(3, 2), (4, 0), (8, 5)]
    assert match(rows, 4, 10) == [(8, 5)]


def test_return_and_drawdown_use_origin_close_and_intervening_high_water_mark():
    bars = [_bar(100), _bar(110), _bar(88, 75), _bar(120), _bar(10)]
    result = outcome(bars, 0, 3, len(bars))
    assert result == pytest.approx({"return_pct": 20, "positive_pct": 100, "drawdown_pct": -20})
    assert outcome(bars, 1, 1, len(bars))["drawdown_pct"] == pytest.approx(-20)
    assert outcome([_bar(100), _bar(100)], 0, 1, 2)["positive_pct"] == 0


@pytest.mark.parametrize(
    "close,low,warning,breach",
    [
        (95, 90, 0, 0),
        (94, 90, 100, 0),
        (96, 89, 0, 100),
        (94, 89, 100, 100),
    ],
)
def test_warning_close_and_strict_intraday_undercut_are_distinct(close, low, warning, breach):
    bars = [_bar(100, 95), _bar(close, low)]
    result = outcome(bars, 0, 1, 2, rally_low=90, ftd_low=95)
    assert result["warning_pct"] == warning
    assert result["breach_pct"] == breach


def test_later_close_cannot_warn_after_breach_but_still_affects_price_outcomes():
    bars = [_bar(100, 95), _bar(101, 89), _bar(80)]
    result = outcome(bars, 0, 2, 3, rally_low=90, ftd_low=95)
    assert result["breach_pct"] == 100
    assert result["warning_pct"] == 0
    assert result["return_pct"] == pytest.approx(-20)
    assert result["drawdown_pct"] == pytest.approx(100 * (80 / 101 - 1))


def test_unpaired_and_censored_events_do_not_supply_control_metrics():
    dates, bars, rows = _panel(14, controls=[1, 7], events=[0, 6, 13])
    groups = partition(dates, bars, rows, 0, 14)["horizons"]["5"]
    assert groups["events"]["eligible"] == 3
    assert groups["events"]["n"] == 2
    for key in ("matched_events", "controls"):
        assert groups[key]["eligible"] == 2
        assert groups[key]["n"] == 1
        assert groups[key]["right_censored"] == 1
    assert "warning_pct" not in groups["controls"]["metrics"]
    assert "breach_pct" in groups["controls"]["metrics"]


def test_missing_control_omits_pair_without_rematching_or_dropping_event():
    dates, bars, rows = _panel(20, controls=[0, 6], events=[10])
    bars[8] = None
    rows[8] = {"kind": "excluded", "reason": "missing_bar"}
    result = partition(dates, bars, rows, 0, 20)
    assert result["available"] == 19
    assert result["excluded"] == {"missing_bar": 1}
    assert result["eligible_control_days"] == 2
    assert result["events"][0]["control_date"] == dates[6]
    groups = result["horizons"]["5"]
    assert groups["events"]["n"] == 1
    assert groups["unconditional"]["eligible"] == 19
    for key in ("matched_events", "controls"):
        assert groups[key]["eligible"] == groups[key]["missing"] == 1
        assert groups[key]["n"] == 0
        assert groups[key]["metrics"] == {}


def test_partition_does_not_borrow_controls_or_outcomes_across_split():
    dates, bars, rows = _panel(24, controls=[0, 8], events=[9, 11])
    development = partition(dates, bars, rows, 0, 11)
    holdout = partition(dates, bars, rows, 11, 24)
    assert development["last"] == dates[10]
    assert development["events"][0]["day_five_status"] == "right_censored"
    assert development["events"][0]["day_five_date"] is None
    for key in ("events", "matched_events", "controls"):
        assert development["horizons"]["5"][key]["right_censored"] == 1
    assert holdout["first"] == dates[11]
    assert holdout["matched"] == 0
    assert holdout["events"][0]["control_date"] is None
    assert holdout["horizons"]["5"]["events"]["n"] == 1
    bars[14] = _bar(1)
    rows[14] = {**rows[9], "kind": "other", "score": 0}
    assert partition(dates, bars, rows, 0, 11) == development


def test_day_five_is_a_fresh_origin_with_its_own_censoring():
    dates, bars, rows = _panel(11, events=[0])
    bars[1], bars[5], bars[10] = _bar(94), _bar(120), _bar(132)
    rows[5] = {**rows[0], "kind": "other", "score": 59}
    result = partition(dates, bars, rows, 0, 11)
    event = result["events"][0]
    assert event["event_score"] == 80
    assert event["day_five_score"] == 59
    assert event["day_five_date"] == dates[5]
    groups = result["horizons"]["5"]
    initial = groups["events"]["metrics"]
    later = groups["day_five"]["metrics"]
    assert initial["return_pct"]["mean"] == pytest.approx(20)
    assert initial["warning_pct"]["mean"] == 100
    assert later["return_pct"]["mean"] == pytest.approx(10)
    assert later["drawdown_pct"]["mean"] == pytest.approx(-100 / 6)
    assert later["warning_pct"]["mean"] == 0
    truncated = partition(dates, bars, rows, 0, 10)
    assert truncated["day_five"] == {"scored": 1}
    assert truncated["horizons"]["5"]["day_five"]["right_censored"] == 1
    assert truncated["horizons"]["5"]["events"]["n"] == 1


@pytest.mark.parametrize(
    "change,status",
    [
        ({"kind": "excluded", "reason": "missing_bar"}, "missing_evidence"),
        ({"state": "FTD_INVALIDATED"}, "no_longer_active"),
        ({"ftd_date": "2025-01-06"}, "no_longer_active"),
        ({"score": None}, "other_score_source"),
    ],
)
def test_recheck_requires_same_active_event_and_attributable_score(change, status):
    dates, bars, rows = _panel(11, events=[0])
    rows[5] = {**rows[0], "kind": "other", **change}
    result = partition(dates, bars, rows, 0, 11)
    assert result["day_five"] == {status: 1}
    assert result["events"][0]["day_five_score"] is None
    assert result["horizons"]["5"]["day_five"]["eligible"] == 0


def test_sparse_hac_uses_actual_session_lags():
    independent = estimate({5 * i: (-1) ** i for i in range(10)}, 5)
    assert independent["disjoint_windows"] == 10
    assert independent["status"] == "descriptive"
    half = 1.96 * sqrt(10 / 90)
    assert independent["ci95"] == pytest.approx([-half, half])

    # Five adjacent pairs, separated by gaps. Only lag one contributes.
    adjacent = estimate({10 * (i // 2) + i % 2: (-1) ** i for i in range(10)}, 5)
    assert adjacent["disjoint_windows"] == 5
    half = 1.96 * sqrt((10 - 2 * 0.8 * 5) / 90)
    assert adjacent["ci95"] == pytest.approx([-half, half])


def test_no_confidence_claim_from_small_overlapping_or_constant_samples():
    for values in ({}, {i * 5: i for i in range(9)}, {i: i for i in range(10)}):
        result = estimate(values, 5)
        assert result["status"] == "insufficient_sample"
        assert result["ci95"] is None
    constant = estimate({i * 5: 100 for i in range(10)}, 5)
    assert constant["status"] == "no_variation"
    assert constant["ci95"] is None
