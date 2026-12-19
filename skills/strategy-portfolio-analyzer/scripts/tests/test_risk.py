"""Risk contribution, risk limit and constant-return tests.

Acceptance mapping (PR 1):

| Checkbox item | Test |
|---|---|
| constant returns never give an infinite Sharpe or a false risk contribution | test_constant_returns_sharpe_null_rc_null |
| signed risk limit breach with round-off tolerance at equality | test_risk_limit_equality_is_not_a_breach |
| capital balanced but risk concentrated | test_capital_balanced_risk_concentrated_flag |
"""

from __future__ import annotations

import json
import math

import pytest
import spa_manifest as M
import spa_report as R
import spa_risk as K
from spa_fixtures import make_workspace, synthetic_returns


def test_covariance_matches_hand_value():
    a = [0.01, 0.03, -0.01, 0.02]
    b = [0.02, -0.01, 0.0, 0.01]
    cov = K.covariance([a, b])
    ma, mb = math.fsum(a) / 4, math.fsum(b) / 4
    want = math.fsum((x - ma) * (y - mb) for x, y in zip(a, b)) / 3
    assert cov[0][1] == pytest.approx(want, rel=1e-12)
    assert cov[0][1] == cov[1][0]


def test_zero_volatility_sleeve_has_zero_row_and_column():
    a = synthetic_returns(1, 50, 0.0005, 0.01)
    cov = K.covariance([a, [0.001] * 50, [0.0] * 50])
    assert cov[1] == [0.0, 0.0, 0.0] and [row[1] for row in cov] == [0.0, 0.0, 0.0]
    assert cov[0][0] > 0


def test_risk_contributions_sum_to_one_with_hedge():
    a = synthetic_returns(1, 200, 0.0005, 0.01)
    b = [-0.5 * x + 0.0002 * (i % 3) for i, x in enumerate(a)]
    cov = K.covariance([a, b])
    means = [math.fsum(a) / 200, math.fsum(b) / 200]
    out = K.risk_contributions([0.7, 0.3], cov, means)
    assert out["undefined_reason"] is None
    assert math.fsum(out["rc_pct"]) == pytest.approx(1.0, abs=1e-12)
    assert out["rc_pct"][1] < 0 and out["hedge"] == [False, True]
    assert out["variance"] > 0


def test_hedge_label_needs_a_margin():
    cov = [[1.0, 0.0], [0.0, 1.0]]
    out = K.risk_contributions([1.0, 0.0], cov, [0.1, 0.1])
    assert out["hedge"] == [False, False]
    assert out["rc_pct"] == [1.0, 0.0]


def test_zero_portfolio_variance_is_undefined():
    out = K.risk_contributions([0.5, 0.5], [[0.0, 0.0], [0.0, 0.0]], [0.001, 0.001])
    assert out["rc_pct"] is None and out["undefined_reason"] == "zero_portfolio_volatility"


def test_capital_balanced_risk_concentrated_flag():
    flag = K.concentration_flag([0.5, 0.5], [0.85, 0.15], gap=0.2)
    assert flag["flag"] is True and flag["sleeve_index"] == 0
    assert K.concentration_flag([0.5, 0.5], [0.5, 0.5], gap=0.2)["flag"] is False
    assert (
        K.concentration_flag([0.5, 0.5], [0.52, 0.48], gap=0.2)["flag"] is True
    )  # >50% risk, <=50% capital
    assert K.concentration_flag([0.5, 0.5], None, gap=0.2)["flag"] is False


def test_risk_limit_equality_is_not_a_breach():
    limits = {"max_drawdown": 0.15, "max_volatility": None}
    pre = {"max_drawdown": True}
    rows = K.check_limits(limits, {"max_drawdown": 0.15}, pre)
    assert rows[0]["breach"] is False
    rows = K.check_limits(limits, {"max_drawdown": 0.15 + 1e-13}, pre)
    assert rows[0]["breach"] is False
    rows = K.check_limits(limits, {"max_drawdown": 0.15 + 1e-11}, pre)
    assert rows[0]["breach"] is True
    assert rows[0]["excess_percentage_points"] == pytest.approx(1e-9, abs=1e-12)
    assert rows[0]["predeclared"] is True
    assert [r["limit"] for r in rows] == ["max_drawdown"]  # null limits are not rows
    lim = K.check_limits({"max_drawdown": 0.15}, {"max_drawdown": None}, {})
    assert lim[0]["breach"] is None and lim[0]["status"] == "not_evaluated"


def test_constant_returns_sharpe_null_rc_null(tmp_path):
    n = 40
    ws = make_workspace(
        tmp_path,
        {"a": [0.001] * n, "b": [0.0005] * n},
        {"a": 0.5, "b": 0.5},
        rebalance={"policy": "daily"},
    )
    model, errors = M.load(str(ws.path))
    assert errors == []
    report = R.build_analysis(model).report
    text = json.dumps(report, allow_nan=False)  # raises on inf or NaN
    assert "Infinity" not in text and "NaN" not in text
    base = [s for s in report["scenarios"] if s["id"] == "base"][0]
    assert base["metrics"]["sharpe"] is None
    assert base["metrics"]["volatility"] is not None  # a computed zero-ish number, not an error
    risk = base["risk"]["target"]
    assert risk["rc_pct"] is None
    assert risk["undefined_reason"] == "zero_portfolio_volatility"
    assert base["risk"]["flag"]["flag"] is False


def test_limit_breach_in_report(tmp_path):
    n = 60
    returns = {"a": synthetic_returns(1, n, 0.0, 0.02), "b": synthetic_returns(2, n, 0.0, 0.01)}
    ws = make_workspace(tmp_path, returns, {"a": 0.5, "b": 0.5})
    ws.manifest["risk_limits"] = {
        "max_drawdown": 0.0001,
        "max_volatility": None,
        "max_single_weight": 0.4,
        "max_risk_share": None,
    }
    ws.manifest["provenance"] = {"risk_limits": {"fixed_before_outcomes": True, "note": None}}
    ws.save()
    model, errors = M.load(str(ws.path))
    assert errors == []
    base = [s for s in R.build_analysis(model).report["scenarios"] if s["id"] == "base"][0]
    rows = {r["limit"]: r for r in base["limit_checks"]}
    assert rows["max_single_weight"]["breach"] is True and rows["max_single_weight"]["predeclared"]
    assert rows["max_drawdown"]["breach"] is True


def test_constant_sleeves_buy_and_hold_stay_finite(tmp_path):
    ws = make_workspace(tmp_path, {"a": [0.001] * 40, "b": [0.0005] * 40}, {"a": 0.5, "b": 0.5})
    model, errors = M.load(str(ws.path))
    assert errors == []
    report = R.build_analysis(model).report
    json.dumps(report, allow_nan=False)
    base = [s for s in report["scenarios"] if s["id"] == "base"][0]
    assert base["metrics"]["sharpe"] is None or abs(base["metrics"]["sharpe"]) < 1e12
    assert base["risk"]["target"]["rc_pct"] is None  # sleeve covariance is zero
