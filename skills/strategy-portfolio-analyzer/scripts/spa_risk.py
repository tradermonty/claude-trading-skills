"""Covariance, risk contributions, concentration flag and risk limits.

Float rule: never use builtin ``sum`` on floats; use ``math.fsum`` or index-order loops.
"""

from __future__ import annotations

import math

import spa_series as S

HEDGE_MARGIN = 1e-12
EPS = 2.220446049250313e-16  # float64 machine epsilon
ROUNDOFF_FACTOR = 1e3  # headroom over a single rounding error for the cancelling sums
BOUNDARY_TOL = 1e-9  # round-off allowance on the risk-share boundaries (50% and the weight gap)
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


def _combined_variance(weights, returns):
    """Sample variance of the portfolio's combined per-period returns at fixed weights."""
    n = len(returns[0])
    if n < 2:
        return None
    combined = [
        math.fsum(weights[i] * returns[i][t] for i in range(len(weights))) for t in range(n)
    ]
    mean = math.fsum(combined) / n
    return math.fsum((x - mean) ** 2 for x in combined) / (n - 1)


def roundoff_floor(weights, cov):
    """Largest variance that is indistinguishable from zero given the covariance terms.

    The variance is a sum of terms w_i * w_j * cov_ij. When they cancel exactly, what is left is
    round-off of the size ROUNDOFF_FACTOR * eps * sum(|term|), so a smaller variance carries no
    information. Genuinely small risk stays above the floor because the floor scales with the terms.
    """
    k = len(weights)
    scale = math.fsum(abs(weights[i] * weights[j] * cov[i][j]) for i in range(k) for j in range(k))
    return ROUNDOFF_FACTOR * EPS * scale


def risk_contributions(weights, cov, means, returns=None):
    """Risk contributions to portfolio volatility at the given reference weights.

    ``returns`` (per-sleeve return lists) adds a second, independent estimate of the variance: the
    variance of the combined daily returns at these weights. The contributions are undefined when
    either estimate is no larger than the round-off floor, so exactly offsetting sleeves never
    produce a risk share from a residual of order 1e-21.
    """
    k = len(weights)
    marginal = [math.fsum(cov[i][j] * weights[j] for j in range(k)) for i in range(k)]
    contrib = [weights[i] * marginal[i] for i in range(k)]
    variance = math.fsum(contrib)
    port_mean = math.fsum(weights[i] * means[i] for i in range(k))
    floor = roundoff_floor(weights, cov)
    series_var = None if returns is None else _combined_variance(weights, returns)
    effective = variance if series_var is None else min(variance, series_var)
    sd = math.sqrt(variance) if variance > 0 else 0.0
    out = {
        "variance": variance,
        "volatility_per_period": sd,
        "rc": contrib,
        "rc_pct": None,
        "hedge": [False] * k,
        "undefined_reason": None,
    }
    if effective <= floor or S.zero_volatility(sd, port_mean):
        out["undefined_reason"] = "zero_portfolio_volatility"
        return out
    pct = [c / variance for c in contrib]
    out["rc_pct"] = pct
    out["hedge"] = [p < -HEDGE_MARGIN for p in pct]
    return out


def concentration_flag(weights, rc_pct, gap):
    """Capital looks balanced but risk is concentrated (risk share minus weight above ``gap``).

    Both comparisons carry BOUNDARY_TOL, so a 50/50 capital split with a 50/50 risk split that
    comes out as 0.5000000000000001 is not a concentration.
    """
    if rc_pct is None:
        return {"flag": False, "sleeve_index": None, "reason": "risk_undefined"}
    for i, (w, p) in enumerate(zip(weights, rc_pct)):
        if p - w >= gap - BOUNDARY_TOL or (p > 0.5 + BOUNDARY_TOL and w <= 0.5 + BOUNDARY_TOL):
            return {"flag": True, "sleeve_index": i, "reason": None}
    return {"flag": False, "sleeve_index": None, "reason": None}


def check_limits(limits, values, predeclared, reasons=None):
    """One row per declared (non-null) limit. A breach is value > limit + LIMIT_TOLERANCE.

    A limit whose value cannot be computed is ``not_evaluated`` with a reason, never a pass.
    """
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
                {
                    "breach": None,
                    "status": "not_evaluated",
                    "excess_percentage_points": None,
                    "reason": (reasons or {}).get(name) or "value_undefined",
                }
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
