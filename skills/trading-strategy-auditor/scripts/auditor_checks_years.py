"""A7 leave-one-year-out sensitivity, computed only when the manifest asks for it.

Each calendar year is dropped in turn, on the same dates for both series, and the returns
that remain are compounded as if they were consecutive. That is a sensitivity on masked
returns, not a rerun: positions, capital and signals that would have carried across the gap
are not rebuilt. The probe has class ``info``, so it never moves a status or a disposition.
"""

from __future__ import annotations

import math

import auditor_stats as st
from auditor_compare import NOISE
from auditor_ctx import MIN_ALIGNED_DAYS
from auditor_probe import make_probe
from auditor_series import pct

PROBE_ID = "leave_one_year_out"
SENSITIVITY_LABEL = (
    "sensitivity on masked returns, not a rerun: the sessions around the gap are joined and "
    "compounded as if consecutive"
)
LEAD_MEASURES = ("paired_excess", "return_difference")
FIGURES = (
    "strategy_return",
    "comparator_return",
    "return_difference",
    "annualized_difference",
    "strategy_max_drawdown",
    "comparator_max_drawdown",
    "paired_excess",
)


def _metric(returns, metric, periods):
    value = st.series_metric([1.0 + r for r in returns], returns, metric, periods)
    return value if value is not None and math.isfinite(value) else None


def _figures(rs, rc, periods):
    """Paired figures on one set of sessions, or None when any of them is undefined."""
    total_s, total_c = (_metric(r, "total_return", periods) for r in (rs, rc))
    annual_s, annual_c = (_metric(r, "annualized_return", periods) for r in (rs, rc))
    drawdown_s, drawdown_c = (_metric(r, "max_drawdown", periods) for r in (rs, rc))
    if None in (total_s, total_c, annual_s, annual_c, drawdown_s, drawdown_c):
        return None
    return {
        "strategy_return": total_s,
        "comparator_return": total_c,
        "return_difference": total_s - total_c,
        "annualized_difference": annual_s - annual_c,
        "strategy_max_drawdown": drawdown_s,
        "comparator_max_drawdown": drawdown_c,
        "paired_excess": math.fsum(a - b for a, b in zip(rs, rc)),
    }


def _year_row(year, dates, rs, rc, total, periods):
    kept = [i for i, d in enumerate(dates) if d.year != year]
    excess = math.fsum(rs[i] - rc[i] for i, d in enumerate(dates) if d.year == year)
    figures = None
    if len(kept) >= MIN_ALIGNED_DAYS:
        figures = _figures([rs[i] for i in kept], [rc[i] for i in kept], periods)
    return {
        "year": year,
        "sessions_removed": len(dates) - len(kept),
        "sessions_left": len(kept),
        "tested": figures is not None,
        "share_of_total_excess": excess / total if total > 1e-12 else None,
        **(figures or dict.fromkeys(FIGURES)),
    }


def _has_lead(value, tolerance):
    """A lead of exactly the tolerance is none, whatever the last bits of the float say."""
    return value > tolerance + NOISE


def _loses_lead(full, row, tolerance):
    """True when a lead of the full sample is gone, on either measure, without this year."""
    return row["tested"] and any(
        _has_lead(full[key], tolerance) and not _has_lead(row[key], tolerance)
        for key in LEAD_MEASURES
    )


def _verdict(full, rows, lost, tolerance):
    """Return (status, reason). A year that could not be left out never counts as passed."""
    if not any(_has_lead(full[key], tolerance) for key in LEAD_MEASURES):
        return "NOT_TESTED", (
            "the strategy has no return lead over the comparator in the full sample, so there is "
            "no lead whose dependence on a year could be tested"
        )
    untested = [str(r["year"]) for r in rows if not r["tested"]]
    gap = (
        f"not tested without {', '.join(untested)}: fewer than {MIN_ALIGNED_DAYS} sessions left "
        "or an undefined figure"
        if untested
        else ""
    )
    if lost:
        parts = [
            f"without {r['year']} the return difference is {pct(r['return_difference'])} "
            f"(full sample {pct(full['return_difference'])}) and the summed daily excess "
            f"{pct(r['paired_excess'])} ({pct(full['paired_excess'])})"
            for r in lost
        ]
        reason = "the lead over the comparator is gone when one year is left out: " + "; ".join(
            parts
        )
        return "WARN", reason + (f"; {gap}" if gap else "")
    if gap:
        return "NOT_TESTED", gap
    low = min(rows, key=lambda r: r["return_difference"])
    return "PASS", (
        "some lead remains whichever year is left out; the smallest return difference is "
        f"{pct(low['return_difference'])}, without {low['year']}"
    )


def leave_one_year_out_probe(ctx):
    tolerance = ctx.tol["metric_abs"]
    crit = (
        "each calendar year left out of both series in turn; a lead (sum of paired daily excess, or "
        f"compounded return difference) at or below {tolerance:g} counts as gone; at least "
        f"{MIN_ALIGNED_DAYS} sessions must be left; {SENSITIVITY_LABEL}; never changes the disposition"
    )
    aligned = ctx.aligned(ctx.strategy, ctx.comparator)
    full = _figures(aligned[1], aligned[2], ctx.P) if aligned is not None else None
    if full is None:
        return make_probe(
            PROBE_ID,
            "info",
            "NOT_TESTED",
            criterion=crit,
            reason="strategy and comparator series are not verified and aligned, or a figure is undefined",
        )
    dates, rs, rc = aligned
    rows = [
        _year_row(year, dates, rs, rc, full["paired_excess"], ctx.P)
        for year in sorted({d.year for d in dates})
    ]
    lost = [r for r in rows if _loses_lead(full, r, tolerance)]
    status, reason = _verdict(full, rows, lost, tolerance)
    return make_probe(
        PROBE_ID,
        "info",
        status,
        "independently_calculated",
        observed={
            "label": SENSITIVITY_LABEL,
            "pair": [ctx.strategy.id, ctx.comparator.id],
            "minimum_sessions_left": MIN_ALIGNED_DAYS,
            "full_sample": {"sessions": len(dates), **full},
            "years": rows,
            "years_the_lead_depends_on": [r["year"] for r in lost],
        },
        criterion=crit,
        reason=reason,
    )
