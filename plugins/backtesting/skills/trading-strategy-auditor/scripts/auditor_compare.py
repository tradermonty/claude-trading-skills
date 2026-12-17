"""Reported-versus-recomputed metric comparison (plan section 3.4 and A1)."""

from __future__ import annotations

NOISE = 1e-12
PERCENT_METRICS = ("cagr", "total_return", "annualized_return", "max_drawdown")


def expected_convention(metric, ctx, unit=None):
    """Required convention keys and the auditor's value for each."""
    p = ctx.P
    table = {
        "total_return": {"basis": "nav_end_over_anchor", "period": "claim_period"},
        "cagr": {"day_count": "act_365_25", "period": "claim_period"},
        "annualized_return": {"periods_per_year": p, "compounding": "geometric"},
        "sharpe": {"periods_per_year": p, "risk_free": "zero", "stdev": "sample"},
        "max_drawdown": {"basis": "nav_peak_to_trough", "peak_includes_anchor": True},
        "trade_count": {"unit": unit},
        "total_costs": {"currency": ctx.currency, "includes": "fees_only"},
    }
    return table[metric]


def convention_status(metric, reported_convention, ctx, unit=None):
    """Return None when it matches, else 'convention_undeclared' / 'convention_mismatch'."""
    want = expected_convention(metric, ctx, unit)
    if not isinstance(reported_convention, dict) or not reported_convention:
        return "convention_undeclared"
    if metric == "trade_count" and unit not in ("round_trips", "fills"):
        return "convention_mismatch"
    for key, value in want.items():
        if key not in reported_convention or reported_convention[key] is None:
            return "convention_undeclared"
        got = reported_convention[key]
        if isinstance(value, bool) != isinstance(got, bool) or got != value:
            return "convention_mismatch"
    return None


def tolerances(metric, reported, decimals, tol):
    """Return (tolerance, materiality, unit)."""
    if metric in PERCENT_METRICS:
        t = tol["metric_abs"]
        if decimals is not None:
            t = max(t, 0.5 * 10 ** -(decimals + 2))
        return min(t, tol["material_abs_pct"]), tol["material_abs_pct"], "percent"
    if metric == "sharpe":
        t = tol["ratio_abs"]
        if decimals is not None:
            t = max(t, 0.5 * 10**-decimals)
        return min(t, tol["material_abs_ratio"]), tol["material_abs_ratio"], "ratio"
    if metric == "trade_count":
        return 0.0, max(1.0, tol["material_count_rel"] * abs(reported)), "count"
    material = tol["material_costs_rel"] * abs(reported)
    return min(tol["costs_rel"] * abs(reported), material), material, "currency"


def compare(metric, reported_metric, recomputed, ctx, *, bound, unit=None):
    """Compare one reported metric. Returns (record, blockers_spec).

    blockers_spec is None or (code, floor).
    """
    reported = reported_metric["value"]
    record = {
        "metric": metric,
        "reported": reported,
        "recomputed": recomputed,
        "evidence_origin_reported": "reported",
        "status": "NOT_TESTED",
        "reason": "",
    }
    if reported_metric.get("convention_fields_dropped"):
        record["reason"] = "convention_mismatch: unknown or invalid convention fields"
        return record, None
    conv = convention_status(metric, reported_metric["convention"], ctx, unit)
    if conv is not None:
        record["reason"] = conv
        return record, None
    if recomputed is None:
        record["reason"] = "recomputed value unavailable"
        return record, None
    tol, material, _unit = tolerances(metric, reported, reported_metric["decimals"], ctx.tol)
    dev = abs(reported - recomputed)
    record.update({"deviation": dev, "tolerance": tol, "materiality": material})
    if dev <= tol + NOISE:
        record["status"] = "PASS"
        return record, None
    record["status"] = "FAIL"
    if bound and dev > material + NOISE:
        record["reason"] = "reproduction_contradiction"
        return record, ("reproduction_contradiction", "INVALID_BACKTEST")
    record["reason"] = "reproduction_unresolved"
    return record, ("reproduction_unresolved", "INSUFFICIENT_EVIDENCE")
