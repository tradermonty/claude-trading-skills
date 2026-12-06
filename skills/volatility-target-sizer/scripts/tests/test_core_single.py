"""Golden (G1-G3, G8-G10) and parity tests for the single-asset arithmetic.

All inputs are synthetic. The numbers below are arithmetic expectations from
tests/fixtures/golden_cases.json, not evidence about any strategy.
"""

from __future__ import annotations

import csv
import json
import math
import os

import pytest
import vol_target_core as core

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
REL = 1e-9


def _golden():
    with open(os.path.join(FIX, "golden_cases.json"), encoding="utf-8") as fh:
        return json.load(fh)["cases"]


def _close(a, b, rel=REL):
    return math.isclose(a, b, rel_tol=rel, abs_tol=1e-12)


def _vol_of(case, periods=252, lookback=20):
    rets = core.simple_returns(case["closes"])
    return core.annualized_volatility(rets[-lookback:], periods)


def test_g1_alternating_one_percent():
    case = _golden()["G1_alt_1pct"]
    vol = _vol_of(case)
    assert _close(vol, 0.01 * math.sqrt(20 / 19) * math.sqrt(252))
    assert _close(vol, case["hand_formula_annual_vol"])
    raw = core.raw_target(0.20, vol)
    assert _close(raw, case["reference_raw_target_last"])
    assert core.apply_cap(raw, 1.5) == raw


def test_g2_cap_binds():
    case = _golden()["G2_alt_0p5pct_cap"]
    vol = _vol_of(case)
    assert _close(vol, case["hand_formula_annual_vol"])
    raw = core.raw_target(0.20, vol)
    assert raw > 1.5
    assert core.apply_cap(raw, 1.5) == 1.5
    assert _close(core.apply_cap(raw, 1.5), case["reference_raw_target_last"])


def test_g3_high_vol_not_capped():
    case = _golden()["G3_alt_2pct"]
    vol = _vol_of(case)
    assert _close(vol, case["hand_formula_annual_vol"])
    raw = core.raw_target(0.20, vol)
    assert _close(raw, case["reference_raw_target_last"])


def test_g8_cap_one_does_not_bind_for_g3():
    case = _golden()["G8_cap_1p0_single"]
    vol = _vol_of(_golden()["G3_alt_2pct"])
    raw = core.raw_target(case["target_vol"], vol)
    assert _close(core.apply_cap(raw, case["cap"]), case["target_capped"])
    assert core.apply_cap(raw, case["cap"]) < case["cap"]


def test_g9_cap_one_binds_for_tiny_vol():
    case = _golden()["G9_cap_binds_1p0"]
    raw = core.raw_target(case["target_vol"], case["vol"])
    assert _close(raw, case["raw_uncapped"])
    assert core.apply_cap(raw, case["cap"]) == case["target_capped"] == 1.0


def test_g10_crypto_365():
    case = _golden()["G10_crypto_365"]
    g1 = _golden()["G1_alt_1pct"]
    vol = _vol_of(g1, periods=365)
    assert _close(vol, 0.01 * math.sqrt(20 / 19) * math.sqrt(365))
    assert _close(vol, case["vol"])
    raw = core.raw_target(0.40, vol)
    assert core.apply_cap(raw, 1.0) == 1.0


def test_zero_volatility_is_an_error():
    with pytest.raises(core.SizingError) as exc:
        core.raw_target(0.20, 0.0)
    assert exc.value.code == "ZERO_VOLATILITY"
    flat = [0.0] * 20
    assert core.annualized_volatility(flat, 252) == 0.0
    constant = [0.01] * 20
    assert core.annualized_volatility(constant, 252) == 0.0


def test_stdev_needs_two_points():
    with pytest.raises(core.SizingError):
        core.sample_stdev([0.01])


def test_simple_returns_basic():
    assert core.simple_returns([100.0, 110.0, 99.0]) == pytest.approx([0.1, -0.1])


def test_sma_and_weak_flags():
    closes = [1.0, 2.0, 3.0, 4.0]
    sma = core.simple_moving_average(closes, 2)
    assert sma[0] is None
    assert sma[1:] == [1.5, 2.5, 3.5]
    weak = core.weak_flags(closes, sma)
    assert weak == [False, False, False, False]
    closes2 = [3.0, 2.0, 1.0]
    sma2 = core.simple_moving_average(closes2, 2)
    assert core.weak_flags(closes2, sma2) == [False, True, True]
    # equality counts as weak (close <= SMA)
    assert core.weak_flags([2.0, 2.0], core.simple_moving_average([2.0, 2.0], 2)) == [False, True]


def test_parity_with_reference_series():
    """Same formulas as the research reference (parameters 20/252/0.20/1.5/0.10/200/0.5).

    This confirms the arithmetic was implemented as specified; it is not evidence
    that these parameter values are appropriate.
    """
    with open(os.path.join(FIX, "parity_expected.csv"), encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 401
    closes = [float(r["close"]) for r in rows]
    series = core.compute_series(
        closes,
        lookback=20,
        periods_per_year=252,
        target_vol=0.20,
        cap=1.5,
        band=0.10,
        sma_window=200,
        trend_multiplier=0.5,
    )

    def exp(row, key):
        text = row[key]
        if text == "" or text.lower() == "nan":
            return None
        return float(text)

    for i, row in enumerate(rows):
        for key, got in (
            ("vol20", series["vol"][i]),
            ("raw_target_cap1.5", series["capped"][i]),
            ("posted_band0.10", series["posted"][i]),
            ("sma200", series["sma"][i]),
            ("trend_x0.5_target", series["trend_target"][i]),
        ):
            want = exp(row, key)
            if want is None:
                assert got is None, (row["date"], key)
            else:
                assert got is not None and _close(got, want), (row["date"], key, got, want)
        assert int(series["weak"][i]) == int(row["weak"]), row["date"]


def test_compute_series_zero_vol_window_raises_with_date():
    closes = [100.0] * 30
    dates = [f"2024-01-{i + 1:02d}" for i in range(30)]
    with pytest.raises(core.SizingError) as exc:
        core.compute_series(
            closes,
            lookback=5,
            periods_per_year=252,
            target_vol=0.2,
            cap=1.5,
            band=0.1,
            dates=dates,
        )
    assert exc.value.code == "ZERO_VOLATILITY"
    assert "2024-01-06" in str(exc.value)
