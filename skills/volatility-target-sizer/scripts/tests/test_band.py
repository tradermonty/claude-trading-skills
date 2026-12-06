"""Band hysteresis, trend/post-band multipliers, posted-target origin, holdings mode.

Parameter values are illustrative arithmetic inputs, not recommendations.
"""

from __future__ import annotations

import json
import math
import os

import pytest
import vol_target_core as core
from helpers import alt_closes, iso_dates

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def _cases():
    with open(os.path.join(FIX, "golden_cases.json"), encoding="utf-8") as fh:
        return json.load(fh)["cases"]


def test_g4_band_sequence():
    case = _cases()["G4_band_sequence"]
    assert core.replay_band(case["raw"], case["band"]) == case["posted_expected"]


def test_g5_boundary_differs_from_reference_by_design():
    """1.10 - 1.00 is 0.10000000000000009 in binary floats.

    The research reference (no tolerance) updates here; this skill applies a 1e-9
    tolerance and does not. The difference exists only at the exact boundary.
    """
    case = _cases()["G5_band_float_boundary"]
    assert abs(1.1 - 1.0) > 0.1  # plain float comparison would update
    assert case["reference_posted_no_epsilon"] == [1.0, 1.1]
    assert core.replay_band(case["raw"], case["band"]) == case["decimal_intended"] == [1.0, 1.0]


def test_band_inside_and_outside_threshold():
    assert core.band_step(1.0, 1.099, 0.10) == (1.0, False)
    assert core.band_step(1.0, 1.101, 0.10) == (1.101, True)
    assert core.band_step(1.0, 1.10, 0.10) == (1.0, False)


def test_band_is_symmetric_downward():
    assert core.band_step(1.0, 0.901, 0.10) == (1.0, False)
    assert core.band_step(1.0, 0.899, 0.10) == (0.899, True)
    assert core.band_step(1.0, 0.91, 0.10) == (1.0, False)


def test_updated_posted_becomes_new_reference():
    posted = core.replay_band([1.0, 1.2, 1.25, 1.31, 1.09], 0.10)
    assert posted == [1.0, 1.2, 1.2, 1.31, 1.09]


def test_first_finite_value_initializes_and_warmup_is_none():
    posted = core.replay_band([None, None, 0.9, 0.95], 0.10)
    assert posted == [None, None, 0.9, 0.9]


def test_capped_constant_raw_never_updates():
    capped = [core.apply_cap(r, 1.0) for r in (1.5, 2.0, 3.0, 5.0)]
    assert core.replay_band(capped, 0.10) == [1.0, 1.0, 1.0, 1.0]


def test_g6_multipliers_after_band():
    case = _cases()["G6_trend_multiplier"]
    assert core.apply_multipliers(case["posted"], True, case["multiplier"], None) == pytest.approx(
        case["target"]
    )
    assert core.apply_multipliers(
        case["posted"], False, case["multiplier"], case["post_band_multiplier_0p9"] / case["posted"]
    ) == pytest.approx(case["post_band_multiplier_0p9"])
    assert core.apply_multipliers(1.2, True, 0.5, 0.9) == pytest.approx(0.54)
    assert core.apply_multipliers(1.2, False, 0.5, None) == 1.2


def test_delayed_index_fills_with_first_judgement():
    assert core.delayed_index(10, 0, 4) == 10
    assert core.delayed_index(10, 3, 4) == 7
    assert core.delayed_index(5, 3, 4) == 4


def _params(**kw):
    base = dict(
        target_vol=0.20,
        cap=1.5,
        band=0.10,
        lookback=20,
        periods_per_year=252,
        band_mode="posted-target",
    )
    base.update(kw)
    return core.SingleParams(**base)


def _regime_closes():
    # 30 low-vol returns then 30 higher-vol returns, so the capped target moves.
    return alt_closes([(0.01, 30), (0.02, 30)])


def test_replay_vs_user_supplied_posted_target_differ():
    closes = _regime_closes()
    dates = iso_dates(len(closes))
    replay = core.compute_single(dates, closes, _params())
    given = core.compute_single(dates, closes, _params(posted_target=0.9))
    assert replay["target"]["band_state"]["origin"] == "replayed_from_csv"
    assert replay["target"]["band_state"]["replay_start_date"] == dates[20]
    assert given["target"]["band_state"]["origin"] == "user_supplied"
    assert given["target"]["band_state"]["replay_start_date"] is None
    assert given["target"]["posted_before"] == 0.9
    # same signal date and capped target, different posted-target history
    assert given["target"]["capped"] == replay["target"]["capped"]
    capped = replay["target"]["capped"]
    # path dependence: the replayed state kept an earlier posted value inside the band,
    # while the user-supplied 0.9 is more than one band away and updates to the capped value
    assert replay["target"]["band_triggered"] is False
    assert abs(replay["target"]["posted_after"] - capped) <= 0.10
    assert replay["target"]["posted_after"] != pytest.approx(capped)
    assert given["target"]["band_triggered"] is True
    assert given["target"]["posted_after"] == pytest.approx(capped)
    # a record inside the band is kept
    inside = core.compute_single(dates, closes, _params(posted_target=capped + 0.05))
    assert inside["target"]["band_triggered"] is False
    assert inside["target"]["posted_after"] == pytest.approx(capped + 0.05)
    assert inside["rebalance"]["needed"] is False
    assert inside["rebalance"]["rule"] == "none"


def test_trend_multiplier_applied_after_band_and_flags_change():
    # rising then falling closes so the last close is below its SMA
    rising = alt_closes([(0.01, 60)])
    drift = [c * (1.0 + 0.002 * i) for i, c in enumerate(rising)]
    falling = [drift[-1] * (1.0 - 0.003 * (i + 1)) for i in range(15)]
    closes = drift + falling
    dates = iso_dates(len(closes))
    res = core.compute_single(
        dates, closes, _params(trend_sma=30, trend_multiplier=0.5, post_band_multiplier=0.9)
    )
    t = res["target"]
    assert t["trend"]["enabled"] and t["trend"]["weak"] is True
    assert t["trend"]["multiplier_applied"] == 0.5
    assert t["final_target_weight"] == pytest.approx(t["posted_after"] * 0.5 * 0.9)
    # the band state itself was not scaled
    assert t["posted_after"] == pytest.approx(t["capped"]) or t["band_triggered"] is False


def test_trend_delay_changes_evaluated_row():
    closes = alt_closes([(0.01, 60)])
    closes = [c * (1.0 + 0.002 * i) for i, c in enumerate(closes)]
    closes += [closes[-1] * (1.0 - 0.01 * (i + 1)) for i in range(5)]
    dates = iso_dates(len(closes))
    now = core.compute_single(dates, closes, _params(trend_sma=20, trend_multiplier=0.5))
    delayed = core.compute_single(
        dates, closes, _params(trend_sma=20, trend_multiplier=0.5, trend_delay_sessions=40)
    )
    assert now["target"]["trend"]["weak"] is True
    assert delayed["target"]["trend"]["weak"] is False


def test_holdings_mode_uses_gap_to_current_weight():
    closes = alt_closes([(0.01, 40)])
    dates = iso_dates(len(closes))
    far = core.compute_single(
        dates, closes, _params(band_mode="holdings", current_weight=0.5, account_equity=100000.0)
    )
    near = core.compute_single(
        dates, closes, _params(band_mode="holdings", current_weight=1.2, account_equity=100000.0)
    )
    assert far["rebalance"]["needed"] is True and far["rebalance"]["rule"] == "holdings_gap"
    assert far["rebalance"]["side"] == "BUY"
    assert near["rebalance"]["needed"] is False and near["rebalance"]["side"] == "NONE"
    assert far["target"]["band_state"]["origin"] == "not_used"
    assert far["target"]["posted_after"] is None
    assert math.isclose(far["target"]["final_target_weight"], far["target"]["capped"])


def test_holdings_mode_boundary_is_strict():
    closes = alt_closes([(0.01, 40)])
    dates = iso_dates(len(closes))
    base = core.compute_single(dates, closes, _params(band_mode="holdings", current_weight=1.0))
    target = base["target"]["final_target_weight"]
    inside = core.compute_single(
        dates, closes, _params(band_mode="holdings", current_weight=target - 0.1)
    )
    assert inside["rebalance"]["needed"] is False  # exactly at the band edge
