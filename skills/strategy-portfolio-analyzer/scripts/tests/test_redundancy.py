"""Returns-based redundancy and stress tests.

Acceptance mapping (PR 1):

| Checkbox item | Test |
|---|---|
| clone gets no diversification credit | test_clone_flagged_identical_no_diversification_credit |
| costly hedge shows crisis benefit and ordinary-period cost | test_costly_hedge_crisis_benefit_and_normal_drag |
| zero observations on either side leave the split unverified | test_stress_zero_inside_unverified, test_stress_zero_outside_unverified, test_stress_short_window_unverified |
| concentration in one episode flagged | test_single_episode_concentration_flag, test_total_excess_not_positive_is_undefined |
"""

from __future__ import annotations

import math
from datetime import date

import pytest
import spa_manifest as M
import spa_redundancy as X
import spa_report as R
from spa_fixtures import funded, make_workspace, synthetic_returns, weekday_dates

DATES = weekday_dates(date(2024, 1, 2), 60)


def window(start_i, end_i, wid="w1"):
    return {"id": wid, "label": wid, "start": DATES[start_i], "end": DATES[end_i]}


def hedge_series():
    base = [0.0] * 60
    with_h = [-0.0005] * 60
    for i in range(20, 28):
        base[i] = -0.03
        with_h[i] = -0.01
    return with_h, base


def test_pearson_basic_and_zero_volatility():
    a = [0.01, -0.02, 0.03, 0.0, 0.01]
    assert X.pearson(a, a)[0] == pytest.approx(1.0)
    assert X.pearson(a, [-x for x in a])[0] == pytest.approx(-1.0)
    corr, reason = X.pearson(a, [0.001] * 5)
    assert corr is None and reason == "zero_volatility"


def test_identical_near_identical_and_scaled():
    a = synthetic_returns(1, 120, 0.0004, 0.01)
    tol = {"identical_abs": 1e-12, "near_identical_corr": 0.995, "near_identical_te": 0.01}
    assert X.classify_pair(a, list(a), tol, 252) == "identical"
    near = [x + 1e-6 * ((i % 3) - 1) for i, x in enumerate(a)]
    assert X.classify_pair(a, near, tol, 252) == "near_identical"
    scaled = [2.0 * x for x in a]
    assert X.classify_pair(a, scaled, tol, 252) == "scaled_clone_suspect"
    other = synthetic_returns(2, 120, 0.0004, 0.01)
    assert X.classify_pair(a, other, tol, 252) is None


def test_rolling_correlation_edges():
    a = synthetic_returns(1, 70, 0.0, 0.01)
    b = synthetic_returns(2, 70, 0.0, 0.01)
    roll = X.rolling_correlation(a, b, 63)
    assert len(roll) == 70 - 63 + 1
    summary = X.rolling_summary(roll, 63, 70)
    assert summary["windows"] == 8 and summary["undefined_windows"] == 0
    assert summary["min"] <= summary["median"] <= summary["max"]
    assert X.rolling_summary([], 63, 40) == {"status": "insufficient_sample", "windows": 0}
    flat = X.rolling_correlation([0.0] * 70, b, 63)
    assert all(v is None for v in flat)
    assert X.rolling_summary(flat, 63, 70)["undefined_windows"] == 8


def test_simultaneous_losses_and_joint_drawdowns():
    a = [-0.01, -0.01, 0.02, -0.01, 0.0, 0.01, -0.02, 0.01, 0.0, -0.01]
    b = [-0.01, 0.01, 0.02, -0.02, 0.01, 0.01, -0.01, -0.01, 0.0, 0.0]
    stats = X.joint_losses(a, b)
    assert stats["a_negative_days"] == 5 and stats["b_negative_days"] == 4
    assert stats["both_negative_days"] == 3
    assert stats["p_b_neg_given_a_neg"]["value"] == pytest.approx(3 / 5)
    assert stats["a_worst_tail"]["days"] == math.ceil(0.05 * 10)
    dd = X.joint_drawdown(a, b)
    assert dd["joint_drawdown_days"] >= 1
    assert "max_drawdown_interval_overlap_days" in dd


def test_stress_split_verified():
    rs, ro = hedge_series()
    out = X.stress_split(rs, ro, DATES, [window(20, 27)], 252, tie_abs=1e-12)
    assert out["status"] == "verified"
    diff = out["windows"][0]["difference"]
    assert diff > 0.1
    assert out["windows"][0]["days"] == 8
    assert out["normal_days"] == 52
    assert out["normal_period_drag"] < 0


def test_costly_hedge_crisis_benefit_and_normal_drag(tmp_path):
    n = 80
    eq = synthetic_returns(1, n, 0.0008, 0.006)
    crash = list(range(30, 40))
    eq = [(-0.02 if i in crash else x) for i, x in enumerate(eq)]
    hedge = [(0.015 if i in crash else -0.0008) for i in range(n)]
    ws = make_workspace(
        tmp_path,
        {"equity": eq, "hedge": hedge},
        {"equity": 1.0, "hedge": 0.0, "cash": 0.0},
        cash={"mode": "declared_zero", "note": "zero"},
        scenarios=[funded("f", "hedge", [{"from": "equity", "to": "hedge", "weight": 0.2}])],
        rebalance={"policy": "daily"},
    )
    dates = ws.dates
    ws.manifest["stress_windows"] = [
        {
            "id": "crash",
            "label": "crash",
            "start": dates[30].isoformat(),
            "end": dates[39].isoformat(),
        }
    ]
    ws.save()
    model, errors = M.load(str(ws.path))
    assert errors == []
    rows = {s["id"]: s for s in R.build_analysis(model).report["scenarios"]}
    stress = rows["f"]["comparisons"]["base"]["stress"]
    assert stress["status"] == "verified"
    assert stress["windows"][0]["difference"] > 0
    assert stress["normal_period_drag"] < 0
    assert stress["windows"][0]["days"] == 10 and stress["normal_days"] == 70


def test_stress_zero_inside_unverified():
    rs, ro = hedge_series()
    far = {"id": "far", "label": "far", "start": date(2030, 1, 1), "end": date(2030, 2, 1)}
    out = X.stress_split(rs, ro, DATES, [far], 252, tie_abs=1e-12)
    assert out["status"] == "unverified"
    assert out["windows"][0]["days"] == 0
    assert "fewer than 5" in out["reason"]
    assert out["crisis_benefit"] is None


def test_stress_zero_outside_unverified():
    rs, ro = hedge_series()
    out = X.stress_split(rs, ro, DATES, [window(0, 59)], 252, tie_abs=1e-12)
    assert out["status"] == "unverified"
    assert out["normal_days"] == 0
    assert out["normal_period_drag"] is None


def test_stress_short_window_unverified():
    rs, ro = hedge_series()
    out = X.stress_split(rs, ro, DATES, [window(20, 23)], 252, tie_abs=1e-12)
    assert out["status"] == "unverified"
    assert out["windows"][0]["days"] == 4


def test_stress_no_windows_declared():
    rs, ro = hedge_series()
    out = X.stress_split(rs, ro, DATES, [], 252, tie_abs=1e-12)
    assert out["status"] == "unverified" and "no stress windows" in out["reason"]


def test_single_episode_concentration_flag():
    rs, ro = hedge_series()
    out = X.stress_split(rs, ro, DATES, [window(20, 27)], 252, share_max=0.5, tie_abs=1e-12)
    assert out["single_episode_concentration"]["status"] == "defined"
    assert out["single_episode_concentration"]["flag"] is True
    assert out["largest_window_share"] > 0.5


def test_total_excess_not_positive_is_undefined():
    rs = [0.0] * 60
    ro = [0.001] * 60
    out = X.stress_split(rs, ro, DATES, [window(20, 27)], 252, tie_abs=1e-12)
    conc = out["single_episode_concentration"]
    assert conc["status"] == "undefined" and conc["reason"] == "total_excess_not_positive"
    assert conc["flag"] is False


def test_clone_flagged_identical_no_diversification_credit(tmp_path):
    eq = synthetic_returns(1, 70, 0.0006, 0.010)
    ws = make_workspace(
        tmp_path,
        {"equity": eq, "clone": list(eq), "div": synthetic_returns(2, 70, 0.0002, 0.004)},
        {"equity": 0.6, "clone": 0.0, "div": 0.3, "cash": 0.1},
        cash={"mode": "declared_zero", "note": "zero"},
        scenarios=[funded("f", "clone", [{"from": "equity", "to": "clone", "weight": 0.1}])],
    )
    model, errors = M.load(str(ws.path))
    assert errors == []
    analysis = R.build_analysis(model)
    rows = {s["id"]: s for s in analysis.report["scenarios"]}
    assert rows["f"]["diversification"] == "none: candidate duplicates equity"
    diffs = rows["f"]["comparisons"]["base"]["differences"]
    assert diffs["volatility"]["tie"] and diffs["sharpe"]["tie"]
    pairs = analysis.report["redundancy"]["returns"]["pairs"]
    pair = [p for p in pairs if {p["a"], p["b"]} == {"equity", "clone"}][0]
    assert pair["class"] == "identical"
    assert pair["correlation"]["value"] == pytest.approx(1.0)
    assert pair["correlation"]["n"] == 70
