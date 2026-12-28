"""Shared A7 diagnostics on paired return dates, without replaying strategy state."""

from __future__ import annotations

import math

import auditor_stats as st
from auditor_compare import NOISE
from auditor_ctx import MIN_ALIGNED_DAYS

SENSITIVITY_LABEL = (
    "sensitivity on masked returns, not a rerun: the sessions around the gap are joined and "
    "compounded as if consecutive"
)
LEAD_MEASURES = ("paired_excess", "return_difference")
THRESHOLDS = ("meets_minimum", "within_drawdown_limit")


def has_lead(value, tolerance):
    """An advantage exactly at the tolerance does not count as a lead."""
    return value > tolerance + NOISE


def _finite(value):
    return value if value is not None and math.isfinite(value) else None


def figures(ctx, rs, rc):
    """Use the A5 point-estimate conventions, including P/n annualization for CAGR."""
    if not rs:
        return None

    def metrics(returns):
        growth = [1.0 + r for r in returns]
        return [
            _finite(st.series_metric(growth, returns, name, ctx.P))
            for name in ("total_return", "annualized_return", "max_drawdown", "sharpe")
        ]

    total_s, annual_s, dd_s, sharpe_s = metrics(rs)
    total_c, annual_c, dd_c, sharpe_c = metrics(rc)
    if None in (total_s, total_c, annual_s, annual_c, dd_s, dd_c):
        return None
    pm = ctx.claim["primary_metric"]
    improvement = _finite(st.improvement(rs, rc, pm["name"], pm["direction"], ctx.P))
    minimum = ctx.claim["decision_criteria"]["min_worthwhile_improvement"]
    limit = ctx.claim["risk_limits"]["max_drawdown"]
    result = {
        "strategy_return": total_s,
        "comparator_return": total_c,
        "return_difference": total_s - total_c,
        "annualized_difference": annual_s - annual_c,
        "strategy_max_drawdown": dd_s,
        "comparator_max_drawdown": dd_c,
        "paired_excess": math.fsum(a - b for a, b in zip(rs, rc)),
        "strategy_sharpe": sharpe_s,
        "comparator_sharpe": sharpe_c,
        "primary_improvement": improvement,
        "meets_minimum": improvement + NOISE >= minimum if improvement is not None else None,
        "within_drawdown_limit": dd_s <= limit + NOISE if limit is not None else None,
    }
    result["undefined"] = [
        key
        for key in ("strategy_sharpe", "comparator_sharpe", "primary_improvement")
        if result[key] is None
    ]
    return result


def _changes(full, row, tolerance):
    for key in LEAD_MEASURES:
        before, after = (has_lead(sample[key], tolerance) for sample in (full, row))
        if before != after:
            yield key.replace("_", " ") + (" lead gained" if after else " lead lost")
    for key, positive, negative in (
        ("meets_minimum", "minimum reached", "minimum no longer met"),
        ("within_drawdown_limit", "back within drawdown limit", "drawdown limit breached"),
    ):
        if None not in (full[key], row[key]) and full[key] != row[key]:
            yield positive if row[key] else negative


def masked_row(ctx, full, rs, rc, removed, reason=None):
    """Remove one set of return indices from both paths, preserving chronological order."""
    count = len(removed) if removed is not None else None
    left = len(rs) - count if count is not None else None
    share = reduced = None
    if reason is None:
        if full["paired_excess"] > NOISE:
            numerator = math.fsum(rs[i] - rc[i] for i in removed)
            share = _finite(numerator / full["paired_excess"])
        if left < MIN_ALIGNED_DAYS:
            reason = f"fewer than {MIN_ALIGNED_DAYS} sessions left"
        else:
            kept = [i for i in range(len(rs)) if i not in removed]
            reduced = figures(ctx, [rs[i] for i in kept], [rc[i] for i in kept])
            if reduced is None:
                reason = "a return or drawdown is undefined"
    return {
        "sessions_removed": count,
        "sessions_left": left,
        "tested": reduced is not None,
        "reason": reason,
        "share_of_total_excess": share,
        "changes": list(_changes(full, reduced, ctx.tol["metric_abs"])) if reduced else [],
        **(reduced or {**dict.fromkeys(full), "undefined": []}),
    }


def observation(ctx, full, sessions, method, exploratory, *, episodes=False):
    ids = [ctx.strategy.meta["artifact_id"], ctx.comparator.meta["artifact_id"]]
    if ctx.m["calendar"]:
        ids.append(ctx.m["calendar"].get("artifact_id"))
    if episodes:
        ids.append(ctx.m["episodes"])
    refs = [
        {"artifact_id": aid, "sha256": ctx.artifacts[aid]["sha256_actual"]}
        for aid in dict.fromkeys(ids)
        if aid in ctx.artifacts and ctx.artifacts[aid]["status"] != "quarantined"
    ]
    pm = ctx.claim["primary_metric"]
    return {
        "label": SENSITIVITY_LABEL,
        "pair": [ctx.strategy.id, ctx.comparator.id],
        "run_id": ctx.m["run_id"],
        "evidence_refs": refs,
        "method": method,
        "exploratory": exploratory,
        "minimum_sessions_left": MIN_ALIGNED_DAYS,
        "periods_per_year": ctx.P,
        "metric_abs": ctx.tol["metric_abs"],
        "primary_metric": pm["name"],
        "direction": pm["direction"],
        "min_worthwhile_improvement": ctx.claim["decision_criteria"]["min_worthwhile_improvement"],
        "max_drawdown_limit": ctx.claim["risk_limits"]["max_drawdown"],
        "full_sample": {"sessions": sessions, **full},
    }
