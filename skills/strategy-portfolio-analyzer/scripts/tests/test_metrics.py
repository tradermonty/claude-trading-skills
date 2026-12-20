"""Metric and signed-difference tests.

Acceptance mapping (PR 1):

| Checkbox item | Test |
|---|---|
| positive max drawdown with peak, trough and recovery | test_drawdown_25pct_and_unrecovered |
| unrecovered drawdowns are reported explicitly | test_drawdown_25pct_and_unrecovered, test_recovered_drawdown_dates |
| CAGR only where supported | test_cagr_null_under_one_year, test_cagr_present_over_one_year |
| signed changes are labeled (20% to 15% is -5 percentage points) | test_signed_difference_label_drawdown, test_signed_difference_units_and_tie |
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
import spa_metrics as MT
import spa_redundancy as RD


def dates(n, start=date(2024, 1, 2)):
    out, cur = [], start
    while len(out) < n:
        if cur.weekday() < 5:
            out.append(cur)
        cur += timedelta(days=1)
    return out


def test_drawdown_25pct_and_unrecovered():
    d = dates(4)
    m = MT.scenario_metrics(d, [100.0, 120.0, 90.0, 108.0], 252)
    assert m["max_drawdown"] == pytest.approx(0.25)
    assert m["total_return"] == pytest.approx(0.08)
    assert m["peak_date"] == d[1].isoformat() and m["trough_date"] == d[2].isoformat()
    assert m["recovery_date"] is None
    assert m["unrecovered_at_end"]["drawdown"] == pytest.approx(0.10)
    assert m["unrecovered_at_end"]["peak_date"] == d[1].isoformat()
    assert m["return_count"] == 3
    assert m["episodes"][0]["recovery_date"] == "unrecovered"
    assert m["episodes"][0]["depth"] == pytest.approx(0.25)


def test_recovered_drawdown_dates():
    d = dates(6)
    m = MT.scenario_metrics(d, [100.0, 110.0, 99.0, 105.0, 111.0, 112.0], 252)
    assert m["max_drawdown"] == pytest.approx(0.10)
    assert m["recovery_date"] == d[4].isoformat()
    assert m["unrecovered_at_end"] is None
    assert m["underwater_sessions"] == 2
    assert m["longest_underwater"]["sessions"] == 2
    assert m["longest_underwater"]["calendar_days"] == (d[4] - d[1]).days


def test_no_drawdown_path():
    d = dates(4)
    m = MT.scenario_metrics(d, [100.0, 101.0, 102.0, 103.0], 252)
    assert m["max_drawdown"] == 0.0 and m["peak_date"] is None and m["episodes"] == []
    assert m["underwater_sessions"] == 0


def test_cagr_null_under_one_year():
    d = dates(30)
    m = MT.scenario_metrics(d, [100.0 + i for i in range(30)], 252)
    assert m["cagr"] is None and m["cagr_note"] == "period_under_one_year"


def test_cagr_present_over_one_year():
    d = dates(300)
    navs = [100.0 * (1.0004**i) for i in range(300)]
    m = MT.scenario_metrics(d, navs, 252)
    assert m["calendar_days"] >= 365 and m["cagr"] is not None and m["cagr"] > 0.05


def test_worst_day_and_month():
    d = dates(6, start=date(2024, 1, 29))
    navs = [100.0, 99.0, 98.0, 99.5, 97.0, 98.0]
    m = MT.scenario_metrics(d, navs, 252)
    assert m["worst_day"]["value"] == pytest.approx(97.0 / 99.5 - 1.0)
    assert m["worst_day"]["date"] == d[4].isoformat()
    assert m["worst_month"]["sessions"] >= 1 and "month" in m["worst_month"]


def test_episodes_capped_at_five():
    navs = [100.0]
    for _ in range(7):
        navs += [90.0, 100.0 + len(navs)]
    m = MT.scenario_metrics(dates(len(navs)), navs, 252)
    assert len(m["episodes"]) == 5


def test_signed_difference_label_drawdown():
    diff = MT.signed_difference("max_drawdown", 0.20, 0.15, 1e-12)
    assert diff["unit"] == "percentage_points"
    assert diff["change"] == pytest.approx(-5.0)
    assert diff["label"] == (
        "max drawdown 20.0% -> 15.0%: change -5.0 percentage points (lower drawdown)"
    )


def test_signed_difference_units_and_tie():
    sharpe = MT.signed_difference("sharpe", 0.5, 0.75, 1e-12)
    assert sharpe["unit"] == "ratio" and sharpe["change"] == pytest.approx(0.25)
    cost = MT.signed_difference("total_costs", 0.0, 12.5, 1e-12)
    assert cost["unit"] == "currency" and cost["change"] == pytest.approx(12.5)
    tie = MT.signed_difference("volatility", 0.1, 0.1 + 1e-14, 1e-12)
    assert tie["tie"] is True
    none = MT.signed_difference("sharpe", None, 1.0, 1e-12)
    assert none["change"] is None and none["tie"] is False and "not defined" in none["label"]
    assert MT.signed_difference("volatility", 0.1, 0.1, 1e-12)["label"].startswith(
        "annualized volatility"
    )


def test_underwater_restarts_at_latest_equal_peak():
    d = dates(7)
    count, longest = MT._underwater(d, [100, 99, 100, 100, 98, 99, 100])
    assert count == 3
    assert longest == {"sessions": 2, "calendar_days": (d[6] - d[3]).days}


@pytest.mark.parametrize("recovered", [False, True])
def test_deeper_drawdown_starts_at_latest_equal_peak(recovered):
    navs = [100, 95, 100, 80] + ([100] if recovered else [])
    ds = dates(len(navs), start=date(2024, 1, 1))
    metrics = MT.scenario_metrics(ds, navs, 252)
    deepest = metrics["episodes"][0]
    assert RD._dd_interval(navs) == (2, 3)
    assert metrics["max_drawdown"] == deepest["depth"] == pytest.approx(0.20)
    assert metrics["peak_date"] == deepest["peak_date"] == ds[2].isoformat()
    assert metrics["trough_date"] == deepest["trough_date"] == ds[3].isoformat()
    if recovered:
        assert metrics["recovery_date"] == deepest["recovery_date"] == ds[4].isoformat()
        assert metrics["unrecovered_at_end"] is None
    else:
        assert metrics["recovery_date"] is None
        assert deepest["recovery_date"] == "unrecovered"
        assert metrics["unrecovered_at_end"]["peak_date"] == metrics["peak_date"]


@pytest.mark.parametrize("last_nav", [90, 50])
def test_equal_high_resets_active_peak(last_nav):
    ds = dates(4)
    metrics = MT.scenario_metrics(ds, [100, 50, 100, last_nav], 252)
    assert metrics["peak_date"] == metrics["episodes"][0]["peak_date"] == ds[0].isoformat()
    assert metrics["trough_date"] == ds[1].isoformat()
    assert metrics["recovery_date"] == ds[2].isoformat()
    assert metrics["unrecovered_at_end"]["peak_date"] == ds[2].isoformat()
