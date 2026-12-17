"""Covariance, risk contributions, concentration flag and risk limits.

Float rule: never use builtin ``sum`` on floats; use ``math.fsum`` or index-order loops.
"""

from __future__ import annotations

import math

import spa_series as S

HEDGE_MARGIN = 1e-12
LIMIT_TOLERANCE = 1e-12  # the auditor's RISK_LIMIT_TOLERANCE
LIMIT_NAMES = ("max_drawdown", "max_volatility", "max_single_weight", "max_risk_share")


def _mean(values):
    return math.fsum(values) / len(values)


def covariance(returns):
    """Sample covariance (n - 1) of per-sleeve return lists.

    The row and column of a zero-volatility sleeve are set to zero, so numerical noise from a
    constant series never produces a false risk contribution.
    """
    k = len(returns)
    n = len(returns[0])
    means = [_mean(r) for r in returns]
    dev = [[x - means[i] for x in returns[i]] for i in range(k)]
    sds = [S.sample_stdev(r) if n > 1 else None for r in returns]
    flat = [sd is None or S.zero_volatility(sd, means[i]) for i, sd in enumerate(sds)]
    cov = [[0.0] * k for _ in range(k)]
    for i in range(k):
        if flat[i]:
            continue
        for j in range(i, k):
            if flat[j]:
                continue
            value = math.fsum(a * b for a, b in zip(dev[i], dev[j])) / (n - 1)
            cov[i][j] = value
            cov[j][i] = value
    return cov


def risk_contributions(weights, cov, means):
    """Risk contributions to portfolio volatility at the given reference weights."""
    k = len(weights)
    marginal = [math.fsum(cov[i][j] * weights[j] for j in range(k)) for i in range(k)]
    contrib = [weights[i] * marginal[i] for i in range(k)]
    variance = math.fsum(contrib)
    port_mean = math.fsum(weights[i] * means[i] for i in range(k))
    sd = math.sqrt(variance) if variance > 0 else 0.0
    out = {
        "variance": variance,
        "volatility_per_period": sd,
        "rc": contrib,
        "rc_pct": None,
        "hedge": [False] * k,
        "undefined_reason": None,
    }
    if variance <= 0.0 or S.zero_volatility(sd, port_mean):
        out["undefined_reason"] = "zero_portfolio_volatility"
        return out
    pct = [c / variance for c in contrib]
    out["rc_pct"] = pct
    out["hedge"] = [p < -HEDGE_MARGIN for p in pct]
    return out


def concentration_flag(weights, rc_pct, gap):
    """Capital looks balanced but risk is concentrated (risk share minus weight above ``gap``)."""
    if rc_pct is None:
        return {"flag": False, "sleeve_index": None, "reason": "risk_undefined"}
    for i, (w, p) in enumerate(zip(weights, rc_pct)):
        if p - w >= gap or (p > 0.5 and w <= 0.5):
            return {"flag": True, "sleeve_index": i, "reason": None}
    return {"flag": False, "sleeve_index": None, "reason": None}


def check_limits(limits, values, predeclared):
    """One row per declared (non-null) limit. A breach is value > limit + LIMIT_TOLERANCE."""
    rows = []
    for name in LIMIT_NAMES:
        limit = (limits or {}).get(name)
        if limit is None and name not in (limits or {}):
            continue
        if limit is None:
            continue
        value = values.get(name)
        row = {
            "limit": name,
            "limit_value": limit,
            "value": value,
            "predeclared": bool(predeclared.get(name, False)),
        }
        if value is None:
            row.update(
                {"breach": None, "status": "not_evaluated", "excess_percentage_points": None}
            )
        else:
            breach = value > limit + LIMIT_TOLERANCE
            row.update(
                {
                    "breach": breach,
                    "status": "breach" if breach else "within_limit",
                    "excess_percentage_points": (value - limit) * 100.0 if breach else 0.0,
                }
            )
        rows.append(row)
    return rows
