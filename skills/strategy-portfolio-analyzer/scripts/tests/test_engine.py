"""Engine tests: NAV simulation, fees, schedule and reconciliation.

Acceptance mapping (issue checkbox 1, PR 1):

| Checkbox item | Test |
|---|---|
| buy-and-hold ends at 99.50 | test_buy_and_hold_ends_99_50 |
| daily rebalancing ends at 99.75 | test_daily_reset_ends_99_75 |
| a nonzero fee is applied once | test_fee_applied_once_daily, test_fee_buy_and_hold_no_cost, test_initial_funding_charged_once_from_parent |
| changing future returns leaves earlier weights and NAV unchanged | test_future_returns_do_not_change_past_rows, test_month_end_uses_calendar_not_data |
| reconcile weights, cash, costs and NAV on every date | test_reconciliation_every_date, test_reconciliation_failure_raises |
"""

from __future__ import annotations

import json
import math
from datetime import date

import pytest
import spa_engine as E
from spa_series import Calendar

A = [0.1, -0.1]
B = [0.0, 0.0]


def run(returns, weights, fees=(0.0, 0.0), schedule=(), parent=None, record=False, capital=100.0):
    return E.simulate(
        weights, returns, list(fees), set(schedule), capital, parent_weights=parent, record=record
    )


def test_buy_and_hold_ends_99_50():
    res = run([A, B], [0.5, 0.5])
    assert res["nav"][0] == 100.0
    assert res["nav"][1] == pytest.approx(105.0, abs=1e-12)
    assert res["nav"][2] == pytest.approx(99.5, abs=1e-12)


def test_daily_reset_ends_99_75():
    res = run([A, B], [0.5, 0.5], schedule={1})
    assert res["nav"][1] == pytest.approx(105.0, abs=1e-12)
    assert res["nav"][2] == pytest.approx(99.75, abs=1e-12)


def test_fee_applied_once_daily():
    res = run([A, B], [0.5, 0.5], fees=(0.001, 0.001), schedule={1})
    assert res["ledger"] == [(1, pytest.approx(0.005, abs=1e-12))]
    assert res["nav"][1] == pytest.approx(104.995, abs=1e-12)
    assert res["nav"][2] == pytest.approx(99.74525, abs=1e-12)
    assert math.fsum(res["costs"]) == pytest.approx(0.005, abs=1e-12)


def test_observed_nav_drift_restarts_from_post_fee_sleeves_after_trades():
    result = E.run_scenario(
        [0.5, 0.5],
        None,
        [[0.20, -0.25, 0.0], [0.0] * 3],
        [0.001, 0.001],
        {1, 2},
        100,
        "none",
        E.RECON_REL,
        nav_paths={0: [100, 120, 90, 90]},
    )
    # Day 1 trades 10 notional. On day 2 the first sleeve falls 25% from its
    # new allocation, generating trades equal to 12.5% of day 1 net NAV.
    final = 109.99 * (0.875 - 0.001 * 0.125)
    assert result["nav"] == pytest.approx([100, 109.99, final, final])
    assert result["nav_before_costs"] == pytest.approx([100, 110, 96.25, 96.25])


def test_no_trade_after_the_last_return():
    res = run([A, B], [0.5, 0.5], fees=(0.001, 0.001), schedule={1, 2})
    assert [t for t, _k in res["ledger"]] == [1]


def test_fee_buy_and_hold_no_cost():
    res = run([A, B], [0.5, 0.5], fees=(0.001, 0.001))
    assert res["ledger"] == []
    assert res["nav"][2] == pytest.approx(99.5, abs=1e-12)


def test_initial_funding_charged_once_from_parent():
    res = run([A, B], [0.5, 0.5], fees=(0.001, 0.001), parent=[1.0, 0.0])
    assert res["costs"][0] == pytest.approx(0.1, abs=1e-12)
    assert res["nav"][0] == 100.0
    assert res["n0_post"] == pytest.approx(99.9, abs=1e-12)
    assert res["ledger"] == [(0, pytest.approx(0.1, abs=1e-12))]
    assert res["nav"][2] == pytest.approx(99.9 * 0.995, abs=1e-10)


def _long_returns(n):
    return [
        [0.001 * ((i * 7) % 5 - 2) for i in range(n)],
        [0.0005 * ((i * 3) % 7 - 3) for i in range(n)],
    ]


def test_future_returns_do_not_change_past_rows():
    base = _long_returns(30)
    changed = [r[:20] + [-0.3] * 10 for r in base]
    for schedule in (set(range(1, 30)), {5, 10, 15, 20, 25}):
        a = run(base, [0.5, 0.5], fees=(0.001, 0.002), schedule=schedule, record=True)
        b = run(changed, [0.5, 0.5], fees=(0.001, 0.002), schedule=schedule, record=True)
        pa = [r for r in a["rows"] if r["t"] <= 19]
        pb = [r for r in b["rows"] if r["t"] <= 19]
        assert json.dumps(pa) == json.dumps(pb)
        assert a["nav"][:20] == b["nav"][:20]


def test_month_end_uses_calendar_not_data():
    cal = Calendar("weekdays")
    dates = [date(2024, 1, 29), date(2024, 1, 30), date(2024, 1, 31), date(2024, 2, 1)]
    dates = [date(2024, 1, 26)] + dates  # t=1 is Jan 29
    sched = E.rebalance_schedule(
        {"policy": "calendar", "frequency": "month_end"}, dates, cal, set()
    )
    assert sched == {3}  # Jan 31 is the last Jan session; t=3
    # Truncating the data right after Jan 30 must not make Jan 30 a month end.
    short = E.rebalance_schedule(
        {"policy": "calendar", "frequency": "month_end"}, dates[:4], cal, set()
    )
    assert short == set()
    # An explained gap on Jan 31 moves the boundary to Jan 30 (the last data date).
    gap = E.rebalance_schedule(
        {"policy": "calendar", "frequency": "month_end"},
        [d for d in dates if d != date(2024, 1, 31)],
        cal,
        {date(2024, 1, 31)},
    )
    assert gap == {2}


def test_week_and_quarter_ends():
    cal = Calendar("weekdays")
    dates = [date(2024, 3, 27), date(2024, 3, 28), date(2024, 3, 29), date(2024, 4, 1)]
    dates.append(date(2024, 4, 2))
    week = E.rebalance_schedule({"policy": "calendar", "frequency": "week_end"}, dates, cal, set())
    assert week == {2}  # Friday Mar 29, t=2
    quarter = E.rebalance_schedule(
        {"policy": "calendar", "frequency": "quarter_end"}, dates, cal, set()
    )
    assert quarter == {2}
    assert E.rebalance_schedule({"policy": "buy_and_hold"}, dates, cal, set()) == set()
    assert E.rebalance_schedule({"policy": "daily"}, dates, cal, set()) == {1, 2, 3}


def test_reconciliation_every_date():
    returns = _long_returns(40)
    res = run(
        returns,
        [0.5, 0.5],
        fees=(0.001, 0.002),
        schedule=set(range(3, 39, 3)),
        parent=[0.7, 0.3],
        record=True,
    )
    rows = res["rows"]
    assert rows[0]["phase"] == "funding"
    post_w, post_n = rows[0]["weights"], rows[0]["nav_post"]
    for t in range(1, 41):
        day = [r for r in rows if r["t"] == t]
        drift = day[0]
        expect = post_n * (1.0 + math.fsum(w * returns[i][t - 1] for i, w in enumerate(post_w)))
        assert drift["nav_pre"] == pytest.approx(expect, rel=1e-9)
        assert math.fsum(drift["weights"]) == pytest.approx(1.0, abs=1e-12)
        last = day[-1]
        assert last["nav_post"] == pytest.approx(last["nav_pre"] - last["cost"], abs=1e-12)
        post_w, post_n = last["weights"], last["nav_post"]
        assert math.fsum(post_w) == pytest.approx(1.0, abs=1e-12)
    assert math.fsum(res["costs"]) == pytest.approx(math.fsum(k for _t, k in res["ledger"]))


def test_reconciliation_failure_raises():
    with pytest.raises(E.ReconciliationError):
        E.assert_reconciled(
            sleeves_post=[50.0, 49.0], nav_post=100.0, weights=[0.5, 0.5], rel_tol=1e-9, t=3
        )
    E.assert_reconciled(
        sleeves_post=[50.0, 50.0], nav_post=100.0, weights=[0.5, 0.5], rel_tol=1e-9, t=3
    )
    with pytest.raises(E.ReconciliationError):
        E.assert_reconciled(
            sleeves_post=[50.0, 50.0], nav_post=100.0, weights=[0.5, 0.6], rel_tol=1e-9, t=3
        )


def test_realized_weight_stats_and_turnover():
    res = run([A, B], [0.5, 0.5], schedule={1})
    stats = res["realized"]
    assert stats["max"][0] == pytest.approx(55.0 / 105.0, abs=1e-12)
    assert stats["min"][0] > 0.0
    # Rebalance on day 1: trades are 2.5 each way on 105, one-way turnover = 0.5 * 5 / 105.
    assert res["turnover"][1] == pytest.approx(0.5 * 5.0 / 105.0, abs=1e-12)
    assert res["turnover"][2] == 0.0
