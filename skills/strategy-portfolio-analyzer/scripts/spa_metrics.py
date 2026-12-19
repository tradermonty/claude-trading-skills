"""Scenario metrics, drawdown episodes and signed differences.

Float rule: never use builtin ``sum`` on floats; use ``math.fsum`` or index-order loops.
Formulas follow the auditor's conventions (spa_series.compute_metrics).
"""

from __future__ import annotations

import math

import spa_series as S

MAX_EPISODES = 5
PEAK_REL_TOL = 1e-14  # round-off from reconstructing NAV via returns

# metric name -> (display label, unit, higher_is_better or None, decimal share)
METRIC_INFO = {
    "total_return": ("cumulative net return", "percentage_points", True),
    "cagr": ("CAGR", "percentage_points", True),
    "annualized_return": ("annualized return", "percentage_points", True),
    "volatility": ("annualized volatility", "percentage_points", False),
    "max_drawdown": ("max drawdown", "percentage_points", False),
    "sharpe": ("Sharpe ratio", "ratio", True),
    "total_costs": ("incremental costs", "currency", False),
    "turnover_annualized": ("annualized one-way turnover", "percentage_points", None),
}


def window_from(dates, navs):
    """Build the auditor-style window dict from d_0..d_T and NAV_0..NAV_T."""
    return {
        "anchor_date": dates[0],
        "nav0": navs[0],
        "dates": list(dates[1:]),
        "navs": list(navs[1:]),
        "rets": [None] * (len(navs) - 1),
    }


def drawdown_depths(navs):
    """Yield the loss from the running high, counting a recovery within round-off as zero."""
    peak = navs[0]
    for nav in navs:
        # A near tie restarts the episode clock without ratcheting the high downward.
        peak = max(peak, nav)
        yield 0.0 if math.isclose(nav, peak, rel_tol=PEAK_REL_TOL) else 1.0 - nav / peak


def deepest_interval(depths: list[float]):
    """Pick the first trough within NAV round-off of the actual maximum loss."""
    # Depth is a fraction of the high. Compare to a fixed maximum, since pairwise
    # approximate equality is not transitive and cannot define a stable sort order.
    worst = max(depths)
    if worst == 0.0:
        return None
    peak_i = 0
    for i, depth in enumerate(depths):
        if depth == 0.0:
            peak_i = i
        elif worst - depth <= PEAK_REL_TOL:
            return peak_i, i


def _episodes(dates, navs):
    """Return the deepest episodes and any open drawdown, even outside the top five."""
    depths = list(drawdown_depths(navs))
    unrecovered = None
    if depths[-1]:
        peak_i = max(i for i, depth in enumerate(depths) if depth == 0.0)
        unrecovered = {"drawdown": depths[-1], "peak_date": dates[peak_i].isoformat()}
    out = []
    # Each pass removes a whole episode. The fixed cap keeps ranking linear.
    for _ in range(MAX_EPISODES):
        interval = deepest_interval(depths)
        if interval is None:
            break
        peak_i, trough_i = interval
        recovery_i = next((i for i in range(trough_i + 1, len(depths)) if not depths[i]), None)
        out.append(_episode(dates, depths[trough_i], peak_i, trough_i, recovery_i))
        for i in range(peak_i + 1, recovery_i or len(depths)):
            depths[i] = 0.0
    return out, unrecovered


def _episode(dates, depth, peak_i, trough_i, recovery_i):
    return {
        "depth": depth,
        "peak_date": dates[peak_i].isoformat(),
        "trough_date": dates[trough_i].isoformat(),
        "recovery_date": dates[recovery_i].isoformat() if recovery_i is not None else "unrecovered",
    }


def _underwater(dates, navs):
    peak_i = 0
    under = 0
    best_sessions, best_days = 0, 0
    run, run_start = 0, None
    for i, depth in enumerate(drawdown_depths(navs)):
        if depth == 0.0:
            peak_i = i
            if run:
                best_sessions, best_days = _longer(
                    best_sessions, best_days, run, dates, run_start, i
                )
            run, run_start = 0, None
            continue
        under += 1
        if run == 0:
            run_start = peak_i
        run += 1
    if run:
        best_sessions, best_days = _longer(
            best_sessions, best_days, run, dates, run_start, len(navs) - 1
        )
    return under, {"sessions": best_sessions, "calendar_days": best_days}


def _longer(best_sessions, best_days, run, dates, start_i, end_i):
    if run > best_sessions:
        return run, (dates[end_i] - dates[start_i]).days
    return best_sessions, best_days


def _worst_day(dates, rets):
    i = min(range(len(rets)), key=lambda k: (rets[k], k))
    return {"date": dates[i + 1].isoformat(), "value": rets[i]}


def _worst_month(dates, navs):
    """Use the NAV just before the month's first return as its starting value."""
    best = None
    start = 0
    for i in range(1, len(dates)):
        d = dates[i]
        if i + 1 < len(dates) and (d.year, d.month) == (dates[i + 1].year, dates[i + 1].month):
            continue
        change = navs[i] / navs[start] - 1.0
        if best is None or change < best["value"]:
            best = {"month": f"{d.year:04d}-{d.month:02d}", "value": change, "sessions": i - start}
        start = i
    return best


def annualized_nav_return(navs, periods):
    return S._finite_or_none(lambda: (navs[-1] / navs[0]) ** (periods / (len(navs) - 1)) - 1.0)


def scenario_metrics(dates, navs, periods):
    """Metrics for NAV_0..NAV_T on d_0..d_T. Absent or undefined values are None."""
    win = window_from(dates, navs)
    rets = S.window_returns(win)
    base = S.compute_metrics(win, periods)
    sd = S._finite_or_none(lambda: S.sample_stdev(rets))
    vol = None if sd is None else S._finite_or_none(lambda: sd * math.sqrt(periods))
    under, longest = _underwater(dates, navs)
    episodes, unrecovered = _episodes(dates, navs)
    # Keep the headline and the episode list on the same recovery and equal-peak rules.
    deepest = episodes[0] if episodes else {}
    recovery = deepest.get("recovery_date")
    out = {
        "start_anchor": base["start_anchor"],
        "end_date": base["end_date"],
        "return_count": base["return_count"],
        "calendar_days": base["calendar_days"],
        "periods_per_year": periods,
        "total_return": base["total_return"],
        "cagr": base["cagr"],
        "cagr_note": None if base["cagr"] is not None else "period_under_one_year",
        "annualized_return": annualized_nav_return(navs, periods),
        "volatility": vol,
        "sharpe": base["sharpe"],
        "sharpe_note": "risk-free rate zero",
        "max_drawdown": deepest.get("depth", 0.0),
        "peak_date": deepest.get("peak_date"),
        "trough_date": deepest.get("trough_date"),
        "recovery_date": None if recovery == "unrecovered" else recovery,
        "underwater_sessions": under,
        "longest_underwater": longest,
        "episodes": episodes,
        "unrecovered_at_end": unrecovered,
        "worst_day": _worst_day(dates, rets),
        "worst_month": _worst_month(dates, navs),
    }
    if base["cagr"] is None and base["calendar_days"] >= 365:
        out["cagr_note"] = "not_finite"
    return out


def _fmt_value(metric, value):
    _label, unit, _better = METRIC_INFO[metric]
    if unit == "percentage_points":
        return "%.1f%%" % (value * 100.0 + 0.0)
    if unit == "currency":
        return f"{value:.2f}"
    return f"{value:.2f}"


def signed_difference(metric, frm, to, tie_abs):
    """A signed change with unit and a generated label. ``change`` is None when undefined.

    ``tie_abs`` is the manifest's ``tolerances.tie_abs``, applied to the raw difference ``to -
    frm`` in the metric's own unit (a fraction for returns and volatility, currency units for
    costs, a ratio for Sharpe). It has no default so no caller can fall back to a fixed value.
    """
    label_name, unit, higher_better = METRIC_INFO[metric]
    if frm is None or to is None:
        return {
            "metric": metric,
            "from": frm,
            "to": to,
            "change": None,
            "unit": unit,
            "label": label_name + ": not defined on one side",
            "tie": False,
        }
    raw = to - frm
    tie = abs(raw) <= tie_abs
    change = raw * 100.0 if unit == "percentage_points" else raw
    change = change + 0.0
    if tie:
        word = "no change"
    elif unit == "percentage_points":
        word = f"{change:+.1f} percentage points"
    elif unit == "currency":
        word = f"{change:+.2f}"
    else:
        word = f"{change:+.2f}"
    verdict = ""
    if not tie and higher_better is not None:
        if metric == "max_drawdown":
            verdict = " (lower drawdown)" if raw < 0 else " (higher drawdown)"
        elif metric == "volatility":
            verdict = " (lower volatility)" if raw < 0 else " (higher volatility)"
        elif metric == "total_costs":
            verdict = " (lower costs)" if raw < 0 else " (higher costs)"
        else:
            verdict = " (higher)" if raw > 0 else " (lower)"
    label = f"{label_name} {_fmt_value(metric, frm)} -> {_fmt_value(metric, to)}: change {word}{verdict}"
    return {
        "metric": metric,
        "from": frm,
        "to": to,
        "change": change,
        "unit": unit,
        "label": label,
        "tie": tie,
    }


def difference_set(base_values, scenario_values, tie_abs):
    """Signed differences for every compared metric, as a dict keyed by metric."""
    return {
        m: signed_difference(m, base_values.get(m), scenario_values.get(m), tie_abs)
        for m in METRIC_INFO
    }
