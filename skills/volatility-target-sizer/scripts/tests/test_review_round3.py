"""Regression tests for Codex review round 3 (findings 1-2)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
import vol_target_core as core
from helpers import iso_dates, lcg_closes


def _alt(n):
    return [100.0 if i % 2 == 0 else 100.2 for i in range(n)]


def _params(**kw):
    base = dict(
        target_vol=0.2, cap=1.0, band=0.1, lookback=2, periods_per_year=252,
        band_mode="posted-target", posted_target=0.1, trend_sma=30, trend_multiplier=0.5,
        current_weight=0.05, account_equity=10000.0,
    )  # fmt: skip
    base.update(kw)
    return core.SingleParams(**base)


# 1. trend needs history for the previous evaluation too
def test_full_history_buys_and_dropping_oldest_close_fails_closed():
    closes = _alt(29) + [90.0, 110.0]  # 31 closes
    dates = iso_dates(31)
    res = core.compute_single(dates, closes, _params())
    assert res["rebalance"]["side"] == "BUY" and res["rebalance"]["trade_quantity"] == 4
    with pytest.raises(core.SizingError) as exc:
        core.compute_single(dates[1:], closes[1:], _params())
    assert exc.value.code == "INSUFFICIENT_DATA"
    assert "31" in str(exc.value)


def test_minimum_history_includes_delay():
    closes = lcg_closes(34)
    with pytest.raises(core.SizingError, match="36"):
        core.compute_single(
            iso_dates(34), closes, _params(trend_delay_sessions=5, posted_target=0.5)
        )


def test_trend_transition_from_first_judgement_row_is_detected():
    # 22 closes, SMA 21: the previous row (index 20) is strong, the last row is weak.
    closes = [100.0 + (i % 2) * 0.5 for i in range(20)] + [110.0, 90.0]
    params = _params(trend_sma=21, cap=1.0, current_weight=1.0, posted_target=None)
    res = core.compute_single(iso_dates(22), closes, params)
    assert res["target"]["trend"]["weak"] is True
    params.posted_target = res["target"]["capped"]
    res = core.compute_single(iso_dates(22), closes, params)
    assert res["target"]["band_triggered"] is False
    assert res["rebalance"]["rule"] == "trend_state_changed"
    assert res["rebalance"]["side"] == "SELL" and res["rebalance"]["trade_quantity"] > 0


def test_trend_with_one_row_too_few_is_insufficient():
    closes = [100.0 + (i % 2) * 0.5 for i in range(20)] + [90.0]  # 21 rows, SMA 21
    with pytest.raises(core.SizingError) as exc:
        core.compute_single(iso_dates(21), closes, _params(trend_sma=21, posted_target=None))
    assert exc.value.code == "INSUFFICIENT_DATA" and "22" in str(exc.value)


# 2. gap validation covers the delayed SMA windows
def _gapped_dates():
    first = date(2024, 1, 1)
    days = [first + timedelta(days=i) for i in range(19)]  # Jan 1 .. Jan 19
    days += [date(2024, 1, 30) + timedelta(days=i) for i in range(31)]
    return [d.isoformat() for d in days]


def test_crypto_gap_inside_delayed_sma_window_errors():
    dates = _gapped_dates()
    assert len(dates) == 50
    closes = lcg_closes(50)
    params = _params(trend_sma=30, trend_delay_sessions=5, asset_class="crypto", posted_target=0.5)
    with pytest.raises(core.SizingError) as exc:
        core.compute_single(dates, closes, params)
    assert exc.value.code == "DATE_GAP"


def test_equity_gap_inside_delayed_sma_window_warns():
    dates = _gapped_dates()
    params = _params(trend_sma=30, trend_delay_sessions=5, posted_target=0.5)
    res = core.compute_single(dates, lcg_closes(50), params)
    assert any("date gap" in w for w in res["gap_warnings"])


def test_gap_before_every_consumed_window_is_ignored():
    dates = _gapped_dates()
    params = _params(trend_sma=10, trend_delay_sessions=0, asset_class="crypto", posted_target=0.5)
    core.compute_single(dates, lcg_closes(50), params)  # needs only the last 11 rows
