"""Hand-worked daily indicator vectors with explicit input clocks."""

from __future__ import annotations

import math
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sig_indicators import evaluate_feature


def _grid(closes, volumes=None):
    bars, sessions = [], []
    for t, close in enumerate(closes):
        day = (date(2025, 1, 6) + timedelta(days=t)).isoformat()
        sessions.append(
            {
                "session": day,
                "observed_at": day + "T16:00:00-05:00",
                "decision_at": day + "T16:01:00-05:00",
            }
        )
        if close is None:
            bars.append(None)
            continue
        release = day + "T16:01:00-05:00"
        bars.append(
            {
                "open": close,
                "high": close + 1,
                "low": close - 1,
                "close": close,
                "volume": volumes[t] if volumes else 120,
                "available_at": release,
                "available_dt": datetime.fromisoformat(release),
            }
        )
    return bars, sessions


def _feature(card, n, output=None, lag=0, **parameters):
    return {
        "id": "sample",
        "card_id": card,
        "lookback_bars": n,
        "lag_bars": lag,
        "output": output,
        "parameters": {"bar": "session", **parameters},
    }


RETURN = _feature("I-RETURN", 2, "holding_period_return")
SMA = _feature("I-SMA", 3, "sma")
HIGH = _feature("I-DONCHIAN", 3, "prior_high")
LOW = _feature("I-DONCHIAN", 3, "prior_low")
RATIO = _feature("I-VOLUME-RATIO", 3, "volume_ratio")
RSI = _feature("I-RSI", 2, "rsi", burn_in_bars=0)
RV = _feature("I-RV", 2, "return_std_per_bar", annualization_observations=252, ddof=1)
ANNUAL = _feature("I-RV", 2, "realized_vol_annual", annualization_observations=252, ddof=1)
CLOSE = _feature("CLOSE", 1, "close")


@pytest.mark.parametrize(
    ("feature", "first", "values"),
    [
        (RETURN, 2, [-0.01, -0.1]),
        (SMA, 2, [103, 308 / 3]),
        (CLOSE, 0, [100, 110, 99, 99]),
        # The simple returns are +0.1, -0.1 and 0. Their two-point sample
        # standard deviations are the absolute pair differences divided by sqrt(2).
        (RV, 2, [0.2 / math.sqrt(2), 0.1 / math.sqrt(2)]),
        (ANNUAL, 2, [0.2 * math.sqrt(126), 0.1 * math.sqrt(126)]),
    ],
)
def test_price_windows(feature, first, values):
    rows = evaluate_feature(feature, *_grid([100, 110, 99, 99]))
    assert [r["reason"] for r in rows[:first]] == ["WARM_UP"] * first
    assert [r["value"] for r in rows[first:]] == pytest.approx(values)
    assert (rows[first]["start"], rows[first]["end"]) == (0, first)


def test_breakout_and_volume_use_prior_bars():
    bars, sessions = _grid([9, 11, 10, 13], [100, 120, 140, 240])
    bars[-1]["high"] = 15
    for feature, expected in ((HIGH, 12), (LOW, 8), (RATIO, 2)):
        row = evaluate_feature(feature, bars, sessions)[-1]
        end = 3 if feature == RATIO else 2
        assert row == {
            "value": expected,
            "start": 0,
            "end": end,
            "reason": "OK",
            "latest_input_available_at": bars[end]["available_at"],
        }


@pytest.mark.parametrize("price", [100.03, 100.09])
def test_flat_window_preserves_exact_comparison_boundaries(price):
    # A rounded three-term total divided by three can be one ulp above
    # or below the repeated input. Neither direction represents a move.
    bars, sessions = _grid([price] * 4, [price, price, price, 2 * price])
    mean = evaluate_feature(SMA, bars, sessions)[-1]["value"]
    ratio = evaluate_feature(RATIO, bars, sessions)[-1]["value"]
    assert (mean, ratio) == (price, 2.0)


@pytest.mark.parametrize(
    ("v", "value", "reason"), [([0, 0, 0, 10], None, "ZERO_DENOMINATOR"), ([5, 5, 5, 0], 0, "OK")]
)
def test_zero_volume(v, value, reason):
    row = evaluate_feature(RATIO, *_grid([100] * 4, v))[-1]
    assert (row["value"], row["reason"]) == (value, reason)


@pytest.mark.parametrize(
    ("prices", "expected"),
    [
        ([10, 10, 10, 10], [50, 50]),
        ([10, 11, 12, 14], [100, 100]),
        ([14, 12, 11, 10], [0, 0]),
        # Wilder gain / loss pairs: (1, .5), (2, .25), (1, 1.125).
        ([10, 12, 11, 14, 12], [200 / 3, 800 / 9, 800 / 17]),
    ],
)
def test_wilder_seed_and_recursion(prices, expected):
    rows = evaluate_feature(RSI, *_grid(prices))
    assert [r["value"] for r in rows[2:]] == pytest.approx(expected)
    assert rows[-1]["start"] == 0


@pytest.mark.parametrize(
    ("n", "prices", "expected"),
    [
        (2, [10, 13, 11], 60),
        (2, [1, 1.04, 1.09, 1.09], 100),
        (2, [1, 1.04, 1.11, 1.11], 100),
        (2, [1, 1.04, 1.04, 1.13], 100),
        (5, [10, 13] + [6] * 6, 30),
        (14, [10, 13] + [6] * 16, 30),
        (14, [10, 17] + [14] * 16, 70),
        (3, [100, 130, 60, 60, 60], 30),
        (2, [10, 12] + [11] * 1081, 200 / 3),
        (3, [10, 1e308, 10, 1e308], 100.0 / 1.5),
        (2, [10, 1e307, 10], 50),
    ],
)
def test_wilder_exact_boundary_does_not_drift_on_flat_closes(n, prices, expected):
    rows = evaluate_feature(_feature("I-RSI", n, "rsi", burn_in_bars=0), *_grid(prices))
    # Strict comparisons can turn even a one-ulp drift into a false crossing.
    assert all(row["value"] == expected for row in rows[n:])


def test_flat_closes_still_decay_the_wilder_means():
    rows = evaluate_feature(RSI, *_grid([10, 12, 11, 11, 12]))
    # G and L halve on the unchanged close before the next move.
    assert rows[-1]["value"] == pytest.approx(100 * 0.75 / (0.75 + 0.125))
    one = _feature("I-RSI", 1, "rsi", burn_in_bars=0)
    assert [r["value"] for r in evaluate_feature(one, *_grid([10, 12, 12]))] == [None, 100, 50]


def test_rsi_burn_in_restarts_after_a_gap():
    feature = _feature("I-RSI", 2, "rsi", burn_in_bars=1)
    rows = evaluate_feature(feature, *_grid([10, 12, 11, 14, None, 15, 14, 13, 12]))
    assert [r["reason"] for r in rows] == (
        ["WARM_UP"] * 3 + ["OK"] + ["MISSING_SESSION"] * 4 + ["OK"]
    )
    assert rows[3]["value"] == pytest.approx(800 / 9)
    assert (rows[-1]["value"], rows[-1]["start"]) == (0, 5)


def test_lag_counts_scheduled_sessions_including_gaps():
    feature = _feature("I-RETURN", 2, "holding_period_return", lag=1)
    rows = evaluate_feature(feature, *_grid([10, None, 10, 11, 12, 15]))
    assert [r["reason"] for r in rows] == ["WARM_UP"] * 3 + ["MISSING_SESSION"] * 2 + ["OK"]
    assert rows[-1]["value"] == pytest.approx(0.2)
    assert (rows[-1]["start"], rows[-1]["end"]) == (2, 4)


def test_late_history_recovers_at_publication_without_rewriting_past():
    bars, sessions = _grid([10, 12, 11, 14, 12])
    late = "2025-01-10T21:00:59+00:00"
    bars[0].update(available_at=late, available_dt=datetime.fromisoformat(late))
    rows = evaluate_feature(RSI, bars, sessions)
    assert (rows[2]["reason"], rows[2]["value"]) == ("LATE_INPUT", None)
    assert rows[2]["latest_input_available_at"] == late
    # At the fourth cutoff the visible closes 12, 11, 14 already seed RSI.
    # Removing the as-yet unpublished bar must leave that decision unchanged.
    truncated = evaluate_feature(RSI, [None, *bars[1:4]], sessions[:4])
    assert rows[3] == truncated[-1]
    assert (rows[3]["reason"], rows[3]["start"], rows[3]["value"]) == ("OK", 1, 75)
    assert rows[-1]["start"] == 0
    assert rows[-1]["value"] == pytest.approx(800 / 17)
    assert evaluate_feature(SMA, bars, sessions)[3]["reason"] == "OK"


def test_lagged_rsi_restarts_burn_in_until_a_late_interior_bar_arrives():
    feature = _feature("I-RSI", 2, "rsi", lag=1, burn_in_bars=1)
    bars, sessions = _grid([40, 9, 11, 10, 13, 12, 15, 19])
    complete = evaluate_feature(feature, bars, sessions)
    late = sessions[7]["decision_at"]
    bars[1].update(available_at=late, available_dt=datetime.fromisoformat(late))
    rows = evaluate_feature(feature, bars, sessions)

    # The lagged suffix 11, 10, 13 has a seed but lacks the burn-in update.
    assert (rows[5]["reason"], rows[5]["value"]) == ("LATE_INPUT", None)
    assert (rows[6]["start"], rows[6]["end"], rows[6]["value"]) == (2, 5, 50)
    assert rows[6]["latest_input_available_at"] == bars[5]["available_at"]
    # Publication exactly at decision 7 rejoins both runs through bar 6.
    assert rows[7] == {**complete[7], "latest_input_available_at": late}
    assert rows[7]["start"] == 0


def test_channel_does_not_read_late_current_bar():
    bars, sessions = _grid([9, 11, 10, 13])
    late = "2025-01-09T21:01:01+00:00"
    bars[-1].update(available_at=late, available_dt=datetime.fromisoformat(late))
    assert evaluate_feature(HIGH, bars, sessions)[-1]["reason"] == "OK"
    for feature in (CLOSE, SMA, RETURN, RSI, RATIO, RV):
        row = evaluate_feature(feature, bars, sessions)[-1]
        assert (row["reason"], row["value"]) == ("LATE_INPUT", None)


@pytest.mark.parametrize("feature", [RETURN, SMA, HIGH, LOW, RATIO, RSI, RV, ANNUAL, CLOSE])
def test_prefix_is_invariant_under_truncation_and_replacement(feature):
    bars, sessions = _grid([10, 12, 11, 14, 12, 13])
    prefix = evaluate_feature(feature, bars[:4], sessions[:4])
    assert evaluate_feature(feature, bars, sessions)[:4] == prefix
    bars[4:] = [None, None]
    assert evaluate_feature(feature, bars, sessions)[:4] == prefix


def test_nonfinite_output_is_unavailable():
    row = evaluate_feature(RETURN, *_grid([1e-200, 2, 1e200]))[-1]
    assert (row["reason"], row["value"]) == ("NONFINITE_RESULT", None)
