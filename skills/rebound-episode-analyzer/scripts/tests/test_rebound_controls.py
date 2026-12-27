"""Historical matches are assigned in signal order without consulting outcomes."""

import math
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rebound_analysis import analyze
from rebound_controls import match_controls
from rebound_input import read_study, validate


def _study(prices):
    start = date(2025, 1, 1)
    return {
        "bars": [
            {"date": (start + timedelta(days=i)).isoformat(), "close": price}
            for i, price in enumerate(prices)
        ],
        "match": {"lookback": 2, "drawdown_tolerance": 0.15, "volatility_tolerance": 0.1},
        "execution_lag": 1,
        "exit_sessions": 1,
        "seed": 17,
    }


def test_prior_features_exclude_both_decision_closes_and_respect_exit_boundary():
    study = _study([100, 120, 108, 108, 120, 90, 45])
    row = match_controls(study, [False] * 6 + [True], [6])[6]
    # Day 4 exits exactly on the target day. Day 3 is the only eligible date.
    assert row["index"] == 3 and row["date"] == "2025-01-04" and row["reason"] is None
    assert row["candidate_count"] == 1
    assert row["prior_drawdown"] == pytest.approx(0.25)
    assert row["prior_volatility"] == pytest.approx((1 / 9 + 0.25) / math.sqrt(2))
    assert row["control_drawdown"] == pytest.approx(0.1)
    assert row["control_volatility"] == pytest.approx(0.3 / math.sqrt(2))
    diff = (row["prior_volatility"] - row["control_volatility"]) / 0.1
    assert row["distance"] == pytest.approx(math.hypot(1, diff))


def test_insufficient_history_and_no_mature_dates_are_distinct():
    study = _study([100] * 6)
    rows = match_controls(study, [False, False, True, False, False, True], [2, 5])
    assert rows[2]["reason"] == "insufficient_history"
    assert rows[2]["prior_volatility"] is None
    assert rows[5]["reason"] == "no_eligible_history"
    assert rows[5]["prior_volatility"] == 0
    for row in rows.values():
        assert row["index"] is row["date"] is row["distance"] is None
        assert row["candidate_count"] == 0
    assert match_controls(study, [False] * 6, []) == {}


@pytest.mark.parametrize("field", ["drawdown_tolerance", "volatility_tolerance"])
def test_reject_outside_either_caliper(field):
    study = _study([100, 120, 108, 108, 120, 90, 80])
    study["match"][field] = 0.01
    row = match_controls(study, [False] * 6 + [True], [6])[6]
    assert row["reason"] == "outside_tolerances"
    assert row["candidate_count"] == 0
    assert row["index"] is row["control_volatility"] is row["control_drawdown"] is None


@pytest.mark.parametrize(
    "last_close,field,limit",
    [
        (96, "drawdown_tolerance", 0.01),
        (97, "volatility_tolerance", 0.03 / math.sqrt(2)),
    ],
)
def test_inclusive_limits_allow_roundoff_but_reject_real_excess(last_close, field, limit):
    study = _study([100, 100, 97, 97, 97, last_close, 90])
    flags = [False] * 6 + [True]
    study["match"][field] = limit
    assert match_controls(study, flags, [6])[6]["index"] == 3
    study["match"][field] = limit - 1e-12
    assert match_controls(study, flags, [6])[6]["reason"] == "outside_tolerances"


def test_mathematically_tied_controls_do_not_depend_on_binary_roundoff():
    # With zero volatility, 2% and 4% drawdowns are equidistant from 3%.
    study = _study([100, 98, 98, 98, 96, 96, 96, 97, 97, 97, 85])
    study["match"].update(drawdown_tolerance=0.01, volatility_tolerance=0.001)
    rows = [match_controls(dict(study, seed=s), [False] * 10 + [True], [10])[10] for s in range(10)]
    assert {r["index"] for r in rows} == {4, 7}
    for row in rows:
        assert row["candidate_count"] == 2
        assert row["distance"] == pytest.approx(1.0)


@pytest.mark.parametrize(
    "cents,indices",
    [
        # Two flat windows with 3.00% and 2.98% drawdowns around 2.99%.
        (
            [
                10000,
                9700,
                9700,
                9700,
                9500,
                9900,
                9100,
                9702,
                9702,
                9702,
                9500,
                9100,
                9900,
                9701,
                9701,
                9701,
                8500,
                9000,
                9400,
            ],
            {4, 10},
        ),
        # Zero drawdown, sample volatilities proportional to 6, 10 and 8 bp.
        (
            [10000, 10000, 10006, 20000, 20000, 20020, 30000, 30000, 30024, 26000, 27000, 28000],
            {3, 6},
        ),
    ],
)
def test_seeded_matches_and_control_effect_are_invariant_to_price_units(cents, indices):
    study = read_study(Path(__file__).resolve().parents[2] / "assets" / "example.json")
    study.update(cost_bps=0, exit_sessions=1, resamples=100)
    study["match"].update(lookback=2, drawdown_tolerance=0.01, volatility_tolerance=0.001)
    dates = [bar["date"] for bar in study["bars"]]

    def episode(prices, seed):
        bars = [{"date": d, "close": p} for d, p in zip(dates, prices)]
        return analyze(validate(dict(study, bars=bars, seed=seed)))["episodes"][0]

    selected = set()
    for seed in (42, 0):
        dollars = episode([p / 100 for p in cents], seed)
        pennies = episode(cents, seed)
        assert dollars["control_date"] == pennies["control_date"]
        assert dollars["match"] == pennies["match"]
        assert dollars["control_delta"] == pennies["control_delta"]
        selected.add(dollars["match"]["index"])
    assert selected == indices


def test_closest_candidate_wins_and_future_edits_cannot_move_it():
    prices = [100, 110, 100, 90, 90, 100, 90, 90, 25]
    flags = [False] * 8 + [True]
    row = match_controls(_study(prices), flags, [8])[8]
    assert row["candidate_count"] == 3 and row["index"] == 5 and row["distance"] == 0
    # Change the target close and append another event. The earlier match stays fixed.
    edited = _study(prices[:-1] + [1000, 1, 1000, 1])
    later = match_controls(edited, flags + [False, False, True], [8, 11])
    assert later[8] == row


def test_normalized_distance_and_running_peak_outside_volatility_window():
    study = _study([100, 100, 90, 90, 90, 100, 100, 100, 100, 85])
    row = match_controls(study, [False] * 9 + [True], [9])[9]
    # Day 6 has the smallest raw gap (0.0786 in volatility). In tolerance units,
    # day 5 wins (0.1 / 0.15 in drawdown versus 0.0786 / 0.1 in volatility).
    assert row["index"] == 5 and row["candidate_count"] == 4
    assert row["control_drawdown"] == pytest.approx(0.1)
    assert row["distance"] == pytest.approx(2 / 3)


def test_seeded_ties_exclude_signal_dates_and_never_reuse_a_control():
    study = _study([100] * 10)
    flags = [False] * 5 + [True] * 5
    indices = [7, 8, 9]
    rows = match_controls(study, flags, indices)
    assert rows == match_controls(study, flags, indices)
    assert [rows[t]["candidate_count"] for t in indices] == [2, 1, 0]
    assert {rows[7]["index"], rows[8]["index"]} == {3, 4}
    assert rows[9]["index"] is None and rows[9]["reason"] == "controls_exhausted"
    assert {
        match_controls(dict(study, seed=seed), flags, indices)[7]["index"] for seed in range(10)
    } == {3, 4}
