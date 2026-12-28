"""A7 paired exclusions of declared stress windows and ranked, disjoint episodes."""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right

from auditor_ctx import MIN_ALIGNED_DAYS, MIN_STRESS_DAYS
from auditor_probe import make_probe
from auditor_sensitivity import (
    LEAD_MEASURES,
    SENSITIVITY_LABEL,
    THRESHOLDS,
    figures,
    has_lead,
    masked_row,
    observation,
)


def _verdict(full, rows, tolerance):
    leads = [key for key in LEAD_MEASURES if has_lead(full[key], tolerance)]
    warnings = untested = 0
    for row in rows:
        if not row["tested"]:
            untested += 1
            continue
        if any(not has_lead(row[key], tolerance) for key in leads) or any(
            None not in (full[key], row[key]) and full[key] != row[key] for key in THRESHOLDS
        ):
            warnings += 1
        if row["primary_improvement"] is None:
            untested += 1
    if warnings:
        return "WARN", (
            f"{warnings} of {len(rows)} exclusions remove a lead or change a threshold result; "
            f"{untested} exclusions lack a complete comparison"
        )
    if untested or full["primary_improvement"] is None:
        return "NOT_TESTED", "one or more exclusions or primary comparisons are unavailable"
    if not leads:
        return "NOT_TESTED", "no full-sample return lead to test"
    return "PASS", "all tested leads survive and the defined threshold results are unchanged"


def _probe(ctx, probe_id, method, exploratory, collection, build_rows):
    criterion = (
        f"{method} Compare return leads and declared point thresholds with at least "
        f"{MIN_ALIGNED_DAYS} sessions left; {SENSITIVITY_LABEL}; never changes the disposition"
    )
    aligned = ctx.aligned(ctx.strategy, ctx.comparator)
    full = figures(ctx, *aligned[1:]) if aligned is not None else None
    if full is None:
        return make_probe(
            probe_id,
            "info",
            "NOT_TESTED",
            criterion=criterion,
            reason="strategy and comparator series are not verified and aligned, or a figure is undefined",
        )
    dates, rs, rc = aligned
    ranked = collection == "prefixes"
    obs = observation(ctx, full, len(dates), method, exploratory, episodes=ranked)
    if ranked:
        obs["top_episode_k"] = ctx.m["top_episode_k"]
        obs["episodes_excluded"] = ctx.rows_excluded.get("episodes", 0)
        obs["zero_duration_episodes"] = len([1 for a, b in ctx.episodes or [] if a == b])
    rows, problem = build_rows(ctx, full, dates, rs, rc)
    obs[collection] = rows
    status, reason = (
        ("NOT_TESTED", problem) if problem else _verdict(full, rows, ctx.tol["metric_abs"])
    )
    return make_probe(
        probe_id,
        "info",
        status,
        "independently_calculated",
        observed=obs,
        criterion=criterion,
        reason=reason,
    )


def _window_rows(ctx, full, dates, rs, rc):
    rows = []
    for window in ctx.m["stress_windows"]:
        start, end = window["start"], window["end"]
        removed = range(bisect_left(dates, start), bisect_right(dates, end))
        reason = None
        if start < ctx.claim["period"]["start"] or end > ctx.cutoff_end:
            reason = "window extends outside the claim period or past as_of"
        elif len(removed) < MIN_STRESS_DAYS:
            reason = f"fewer than {MIN_STRESS_DAYS} observed sessions in the window"
        rows.append(
            {
                "window": window["id"],
                "start": start.isoformat(),
                "end": end.isoformat(),
                **masked_row(ctx, full, rs, rc, removed, reason),
            }
        )
    return rows, None if rows else "no stress windows declared"


def stress_window_probe(ctx):
    fixed = ctx.claim["provenance"].get("stress_windows", {}).get("fixed_before_testing")
    return _probe(
        ctx,
        "leave_one_stress_window_out",
        f"Remove each declared window separately, inclusive of both dates (at least {MIN_STRESS_DAYS} sessions).",
        not fixed,
        "windows",
        _window_rows,
    )


def _rank(ctx, dates, rs, rc):
    # Each span is (entry, exit]. Two spans can share a close but never a return.
    boundaries = set(dates)
    anchor = ctx.strategy.window["anchor_date"]
    if anchor == ctx.comparator.window["anchor_date"]:
        boundaries.add(anchor)
    ranked = []
    previous_exit = None
    for entry, exit_date in sorted(ctx.episodes or []):
        if entry == exit_date:
            continue
        if entry not in boundaries or exit_date not in boundaries:
            return [], "episode boundaries must be observed closes in both series"
        if previous_exit is not None and entry < previous_exit:
            return [], "overlapping episodes prevent an independent ranking"
        previous_exit = exit_date
        indices = range(bisect_right(dates, entry), bisect_right(dates, exit_date))
        score = math.fsum(rs[i] - rc[i] for i in indices)
        ranked.append((score, entry, exit_date, indices))
    ranked.sort(key=lambda item: (-round(item[0], 12), item[1], item[2]))
    return ranked, None if ranked else "no verified episodes with a return in the audit period"


def _episode_rows(ctx, full, dates, rs, rc):
    ranked, problem = _rank(ctx, dates, rs, rc)
    if problem:
        return [], problem
    removed = set()
    rows = []
    for k in range(1, ctx.m["top_episode_k"] + 1):
        if k > len(ranked):
            row = masked_row(ctx, full, rs, rc, None, "too few independent episodes for this rank")
            rows.append({"k": k, "start": None, "end": None, "episode_excess": None, **row})
            continue
        score, entry, exit_date, indices = ranked[k - 1]
        removed.update(indices)
        rows.append(
            {
                "k": k,
                "start": entry.isoformat(),
                "end": exit_date.isoformat(),
                "episode_excess": score,
                **masked_row(ctx, full, rs, rc, removed),
            }
        )
    return rows, None


def top_episodes_probe(ctx):
    return _probe(
        ctx,
        "leave_top_episodes_out",
        "Rank disjoint episodes once by descending signed daily excess summed after entry through exit. "
        "Break ties at 12 decimal places by earlier entry, then earlier exit.",
        True,
        "prefixes",
        _episode_rows,
    )
