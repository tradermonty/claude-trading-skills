"""Scenario metrics, drawdown episodes and signed differences.

Float rule: never use builtin ``sum`` on floats; use ``math.fsum`` or index-order loops.
Formulas follow the auditor's conventions (spa_series.compute_metrics).
"""

from __future__ import annotations

import math

import spa_series as S

MAX_EPISODES = 5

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


def _episodes(dates, navs):
    """Drawdown episodes (peak to recovery), deepest first, at most MAX_EPISODES."""
    out = []
    peak_i, peak = 0, navs[0]
    trough_i, trough = 0, navs[0]
    open_ep = False
    for i in range(1, len(navs)):
        nav = navs[i]
        if nav >= peak:
            if open_ep:
                out.append(_episode(dates, navs, peak_i, trough_i, i))
                open_ep = False
            peak_i, peak = i, nav
            trough_i, trough = i, nav
            continue
        if not open_ep:
            open_ep = True
            trough_i, trough = i, nav
        if nav < trough:
            trough_i, trough = i, nav
    if open_ep:
        out.append(_episode(dates, navs, peak_i, trough_i, None))
    out.sort(key=lambda e: (-e["depth"], e["peak_date"]))
    return out


def _episode(dates, navs, peak_i, trough_i, recovery_i):
    return {
        "depth": 1.0 - navs[trough_i] / navs[peak_i],
        "peak_date": dates[peak_i].isoformat(),
        "trough_date": dates[trough_i].isoformat(),
        "recovery_date": dates[recovery_i].isoformat() if recovery_i is not None else "unrecovered",
        "_peak_i": peak_i,
        "_end_i": recovery_i,
    }


def _underwater(dates, navs):
    peak = navs[0]
    under = 0
    best_sessions, best_days = 0, 0
    run, run_start = 0, None
    for i in range(1, len(navs)):
        if navs[i] >= peak:
            peak = navs[i]
            if run:
                best_sessions, best_days = _longer(
                    best_sessions, best_days, run, dates, run_start, i
                )
            run, run_start = 0, None
            continue
        under += 1
        if run == 0:
            run_start = _last_peak_index(navs, i)
        run += 1
    if run:
        best_sessions, best_days = _longer(
            best_sessions, best_days, run, dates, run_start, len(navs) - 1
        )
    return under, {"sessions": best_sessions, "calendar_days": best_days}


def _last_peak_index(navs, i):
    """Index of the running peak that the underwater run starting at ``i`` is measured from."""
    peak_i = 0
    for j in range(i):
        if navs[j] >= navs[peak_i]:
            peak_i = j
    return peak_i


def _longer(best_sessions, best_days, run, dates, start_i, end_i):
    if run > best_sessions:
        return run, (dates[end_i] - dates[start_i]).days
    return best_sessions, best_days


def _worst_day(dates, rets):
    i = min(range(len(rets)), key=lambda k: (rets[k], k))
    return {"date": dates[i + 1].isoformat(), "value": rets[i]}


def _worst_month(dates, rets):
    months = {}
    order = []
    for i, r in enumerate(rets):
        d = dates[i + 1]
        key = f"{d.year:04d}-{d.month:02d}"
        if key not in months:
            months[key] = []
            order.append(key)
        months[key].append(1.0 + r)
    best_key, best_val = None, None
    for key in order:
        val = S.product(months[key]) - 1.0
        if best_val is None or val < best_val:
            best_key, best_val = key, val
    return {"month": best_key, "value": best_val, "sessions": len(months[best_key])}


def scenario_metrics(dates, navs, periods):
    """Metrics for NAV_0..NAV_T on d_0..d_T. Absent or undefined values are None."""
    win = window_from(dates, navs)
    rets = S.window_returns(win)
    base = S.compute_metrics(win, periods)
    sd = S._finite_or_none(lambda: S.sample_stdev(rets))
    vol = None if sd is None else S._finite_or_none(lambda: sd * math.sqrt(periods))
    under, longest = _underwater(dates, navs)
    episodes = _episodes(dates, navs)
    final_peak_i = max(range(len(navs)), key=lambda k: (navs[k], -k))
    unrecovered = None
    if navs[-1] < navs[final_peak_i]:
        unrecovered = {
            "drawdown": 1.0 - navs[-1] / navs[final_peak_i],
            "peak_date": dates[final_peak_i].isoformat(),
        }
    kept = []
    for e in episodes[:MAX_EPISODES]:
        kept.append({k: v for k, v in e.items() if not k.startswith("_")})
    out = {
        "start_anchor": base["start_anchor"],
        "end_date": base["end_date"],
        "return_count": base["return_count"],
        "calendar_days": base["calendar_days"],
        "periods_per_year": periods,
        "total_return": base["total_return"],
        "cagr": base["cagr"],
        "cagr_note": None if base["cagr"] is not None else "period_under_one_year",
        "annualized_return": base["annualized_return"],
        "volatility": vol,
        "sharpe": base["sharpe"],
        "sharpe_note": "risk-free rate zero",
        "max_drawdown": base["max_drawdown"],
        "peak_date": base["peak_date"],
        "trough_date": base["trough_date"],
        "recovery_date": base["recovery_date"],
        "underwater_sessions": under,
        "longest_underwater": longest,
        "episodes": kept,
        "unrecovered_at_end": unrecovered,
        "worst_day": _worst_day(dates, rets),
        "worst_month": _worst_month(dates, rets),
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
