"""Probes built on the bootstrap, trial ledger and sensitivity evidence: A5-A8 and A10."""

from __future__ import annotations

import math
from statistics import median

import auditor_checks_evidence as ce
import auditor_stats as st
from auditor_compare import tolerances
from auditor_probe import B, make_probe
from auditor_series import window_returns

DISTORTED_NOTE = "distorted: resampled paths break drawdown sequencing; indicative only"
L0_NOTE = "L0 = ceil(n ** (1/3)), a rule of thumb and not an optimum"


def _claim_metric(ctx):
    pm = ctx.claim["primary_metric"]
    return pm["name"], pm["direction"]


def _minimum(ctx):
    return ctx.claim["decision_criteria"]["min_worthwhile_improvement"]


# ---------------------------------------------------------------------------
# A5 paired interval
# ---------------------------------------------------------------------------


def interval_for(ctx, rs, rc, metric, direction):
    crit = ctx.claim["decision_criteria"]
    result = st.paired_interval(
        rs, rc, metric, direction, ctx.P, crit["confidence_level"], crit["resamples"], crit["seed"]
    )
    distorted = metric in st.DISTORTED_METRICS
    outcome = st.interval_outcome(result, crit["min_worthwhile_improvement"], distorted)
    return {"result": result, "outcome": outcome, "distorted": distorted}


def _interval_observed(ctx, rec, metric, direction):
    r, crit = rec["result"], ctx.claim["decision_criteria"]
    n = r["n"]
    observed = {
        "metric": metric,
        "direction": direction,
        "aligned_days": n,
        "point_estimate": r["point"],
        "minimum_worthwhile_improvement": crit["min_worthwhile_improvement"],
        "confidence_level": crit["confidence_level"],
        "resamples": crit["resamples"],
        "seed": crit["seed"],
        "base_block_length": r["l0"],
        "block_length_rule": L0_NOTE,
        "approx_independent_blocks": round(n / r["l0"], 2),
        "intervals": r["lengths"],
        "outcome": rec["outcome"],
    }
    if rec["distorted"]:
        observed["distorted"] = DISTORTED_NOTE
    return observed


def primary_interval(ctx):
    """Cached A5 bootstrap for the declared comparison, or None when not computable."""
    if "primary" in ctx.cache:
        return ctx.cache["primary"]
    aligned = ctx.aligned(ctx.strategy, ctx.comparator)
    metric, direction = _claim_metric(ctx)
    rec = None
    if aligned is not None and len(aligned[1]) >= 126:
        rec = interval_for(ctx, aligned[1], aligned[2], metric, direction)
    ctx.cache["primary"] = rec
    return rec


_OUTCOME_WARN = {
    "ruled_out": (
        "improvement_ruled_out",
        "the interval lies below the minimum worthwhile improvement",
    ),
    "unlikely_indicative": (
        "improvement_unlikely_indicative",
        "the distorted drawdown interval lies below the minimum; indicative only",
    ),
    "inconclusive": (
        "interval_inconclusive",
        "the interval spans the minimum worthwhile improvement",
    ),
}


def interval_probe(ctx, inputs_ok):
    crit = (
        "stationary bootstrap (Politis-Romano), same indices for both series, circular wrap; PASS "
        "when the lower bound exceeds the minimum worthwhile improvement for every block length"
    )
    rec = primary_interval(ctx) if inputs_ok else None
    if rec is None:
        return make_probe(
            "paired_interval",
            "advancement",
            "NOT_TESTED",
            criterion=crit,
            reason="paired inputs are not verified, so no interval was computed",
            needs="series_csv",
            action="Supply verified, aligned strategy and comparator series.",
        )
    metric, direction = _claim_metric(ctx)
    observed = _interval_observed(ctx, rec, metric, direction)
    outcome = rec["outcome"]
    if outcome == "supported":
        return make_probe(
            "paired_interval",
            "advancement",
            "PASS",
            "independently_calculated",
            observed=observed,
            criterion=crit,
        )
    if outcome == "undefined":
        return make_probe(
            "paired_interval",
            "advancement",
            "NOT_TESTED",
            "independently_calculated",
            observed=observed,
            criterion=crit,
            reason="the metric is undefined on the series or on every resample",
        )
    code, why = _OUTCOME_WARN[outcome]
    if outcome == "ruled_out":
        ctx.improvement_ruled_out = True
    return make_probe(
        "paired_interval",
        "advancement",
        "WARN",
        "independently_calculated",
        observed=observed,
        criterion=crit,
        reason=why + "; a span over zero is not established, never proof of no effect",
        blockers=(code, "HOLD"),
        action="Extend the sample or reconsider the rule; do not tune on this period.",
    )


# ---------------------------------------------------------------------------
# A5 goal measure
# ---------------------------------------------------------------------------


def _upside_forgone(rs, rc):
    up = [i for i, c in enumerate(rc) if c > 0]
    denom = math.fsum([rc[i] for i in up])
    if not up or denom == 0:
        return None
    return math.fsum([rs[i] for i in up]) / denom


def _months_back(day, months):
    """The same calendar day ``months`` earlier, clamped to the month length."""
    total = day.year * 12 + (day.month - 1) - months
    year, month = divmod(total, 12)
    month += 1
    last = [
        31,
        29 if year % 4 == 0 and (year % 100 or year % 400 == 0) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ][month - 1]
    return day.replace(year=year, month=month, day=min(day.day, last))


WINDOW_START_SLACK_DAYS = 7
INCOME_WINDOWS_REASON = (
    "fewer than two full trailing 12-month windows of strategy history are available "
    "to compare distributions"
)


class Unmeasured:
    """A goal measure that cannot be computed, with the reason to show the reader."""

    def __init__(self, reason):
        self.reason = reason


def _trailing_windows(dists, first_day, last_day):
    """Full trailing 12-month windows ending at ``last_day``, oldest first.

    Window k covers (last_day - 12(k+1) months, last_day - 12k months]. A window counts as full
    when its start is no more than ``WINDOW_START_SLACK_DAYS`` calendar days before the first
    return date, so a window that opens on a weekend or holiday is not dropped. Older windows
    are partial and dropped, so a part-year never looks like a cut.
    """
    out, k = [], 0
    while True:
        end = _months_back(last_day, 12 * k)
        start = _months_back(last_day, 12 * (k + 1))
        if (first_day - start).days > WINDOW_START_SLACK_DAYS:
            break
        out.append(math.fsum([a for d, a in dists if start < d <= end]))
        k += 1
    out.reverse()
    return out


def _income_measure(ctx):
    s = ctx.strategy
    if not ctx.distributions or s is None or not s.usable:
        return None
    dates = s.window["dates"]
    totals = _trailing_windows(ctx.distributions, dates[0], dates[-1])
    if len(totals) < 2:
        return Unmeasured(INCOME_WINDOWS_REASON)
    cuts = len([1 for a, b in zip(totals, totals[1:]) if b < a])
    growth = None
    if totals[-2] != 0:
        growth = totals[-1] / totals[-2] - 1.0
    return {
        "window_basis": "trailing 12 months ending at the last strategy date",
        "window_start_slack_days": WINDOW_START_SLACK_DAYS,
        "full_windows": len(totals),
        "trailing_12m_totals": totals,
        "distribution_growth_last_window": growth,
        "cut_count": cuts,
        "total_return": s.metrics["total_return"],
    }


def _rebound_measure(ctx):
    if not ctx.episodes:
        return None
    kept, last_exit = [], None
    for entry, exit_ in sorted(ctx.episodes):
        if last_exit is None or entry > last_exit:
            kept.append((entry, exit_))
            last_exit = exit_
    return {
        "non_overlapping_episodes": len(kept),
        "median_recovery_days": median([(b - a).days for a, b in kept]),
    }


def _risk_measure(ctx):
    aligned = ctx.aligned(ctx.strategy, ctx.comparator)
    if aligned is None:
        return None
    _, rs, rc = aligned
    return {
        "drawdown_reduction": ctx.comparator.metrics["max_drawdown"]
        - ctx.strategy.metrics["max_drawdown"],
        "upside_forgone_ratio": _upside_forgone(rs, rc),
    }


def _return_measure(ctx):
    aligned = ctx.aligned(ctx.strategy, ctx.comparator)
    if aligned is None:
        return None
    _, rs, rc = aligned
    return {
        "net_annualized_excess": st.improvement(
            rs, rc, "annualized_return", "higher_is_better", ctx.P
        )
    }


GOAL_MEASURES = {
    "return": _return_measure,
    "income": _income_measure,
    "rebound": _rebound_measure,
    "risk_control": _risk_measure,
}


def goal_measure_probe(ctx):
    goal = ctx.claim["goal"]
    if goal in ("hedge", "diversifier"):
        return make_probe(
            "goal_measure",
            "info",
            "PASS",
            reason=f"the {goal} goal is measured in A9 and A10",
        )
    cls = "testability" if goal in ("income", "rebound") else "advancement"
    value = GOAL_MEASURES[goal](ctx)
    if isinstance(value, Unmeasured):
        return make_probe(
            "goal_measure",
            cls,
            "NOT_TESTED",
            reason=value.reason,
            needs="series_csv",
            action="Supply at least two full trailing 12-month windows of strategy history.",
        )
    if value is None:
        return make_probe(
            "goal_measure",
            cls,
            "NOT_TESTED",
            reason=f"inputs for the {goal} goal measure are missing or not verified",
            needs="series_csv",
            action=f"Supply the verified series and evidence the {goal} goal needs.",
        )
    return make_probe(
        "goal_measure",
        cls,
        "PASS",
        "independently_calculated",
        observed=value,
        criterion=f"goal measure for {goal}, recomputed from the verified files",
    )


# ---------------------------------------------------------------------------
# A6 trials, holdout, deflated Sharpe
# ---------------------------------------------------------------------------

HOLDOUT_GUIDANCE = (
    "The holdout was reused or opened more than once, so it is no longer fresh evidence. "
    "Further tuning consumes the remaining validation data: freeze the rule or stop."
)


def _plan_incomplete(ctx):
    return any(not r["data"]["history_complete"] for r in ctx.imports.of("quant_research_plan"))


def trial_count_probe(ctx):
    cls = "testability" if ctx.claim["selection_adjusted"] else "advancement"
    led = ctx.imports.ledger
    base = dict(needs="trial_ledger", action="Supply a complete trial ledger (every trial tried).")
    if led is None:
        return make_probe(
            "trial_count",
            cls,
            "NOT_TESTED",
            reason="no trial ledger supplied; trials are unknown",
            **base,
        )
    d = led["data"]
    obs = {"history_completeness": d["history_completeness"], "raw_trial_count": len(d["trials"])}
    if d["history_completeness"] != "complete":
        return make_probe(
            "trial_count",
            cls,
            "NOT_TESTED",
            "imported",
            observed=obs,
            reason=f"the ledger history is {d['history_completeness']}; trials are unknown",
            **base,
        )
    if _plan_incomplete(ctx):
        obs["conflict"] = "the research plan says history_completeness is not complete"
        return make_probe(
            "trial_count",
            cls,
            "NOT_TESTED",
            "imported",
            observed=obs,
            reason="the ledger claims a complete history but the research plan does not; trials are unknown",
            **base,
        )
    return make_probe(
        "trial_count",
        cls,
        "PASS",
        "imported",
        observed=obs,
        criterion="history_completeness is complete (exact), a count is reported",
    )


def holdout_probe(ctx):
    led = ctx.imports.ledger
    if led is None:
        return make_probe(
            "holdout_reuse",
            "advancement",
            "NOT_TESTED",
            reason="no trial ledger with a holdout history supplied",
            needs="trial_ledger",
        )
    h = led["data"]["holdout"]
    obs = {"access_count": h["access_count"], "reused": h["reused"]}
    if h["reused"] or h["access_count"] > 1:
        ctx.stopping_guidance = HOLDOUT_GUIDANCE
        return make_probe(
            "holdout_reuse",
            "advancement",
            "WARN",
            "imported",
            observed=obs,
            criterion="the holdout is disclosed as reused or opened more than once",
            reason="the holdout was reused; the period is not fresh",
            blockers=("holdout_reused", "HOLD"),
            action=HOLDOUT_GUIDANCE,
        )
    return make_probe("holdout_reuse", "advancement", "PASS", "imported", observed=obs)


def _dsr_inputs(ctx):
    """(per_period_returns, trial_sharpes, n_trials, label) or (None, reason)."""
    led = ctx.imports.ledger
    s = ctx.strategy
    if led is None or led["data"]["history_completeness"] != "complete" or _plan_incomplete(ctx):
        return None, "a complete trial ledger is needed"
    if s is None or not s.usable:
        return None, "the strategy series is not verified"
    d = led["data"]
    sharpes = [t["sharpe"] for t in d["trials"]]
    if any(x is None for x in sharpes):
        return None, "every trial needs a finite Sharpe"
    n, label, reason = st.resolve_trials(len(sharpes), d["effective_trials"])
    if reason:
        return None, reason
    if d["sharpe_unit"] == "annualized":
        scale = math.sqrt(d["periods_per_year"])
        sharpes = [x / scale for x in sharpes]

    return (window_returns(s.window), [float(x) for x in sharpes], n, label), None


def dsr_probe(ctx):
    min_dsr = ctx.claim["decision_criteria"]["min_dsr"]
    cls = ctx.cls("A6", "advancement" if min_dsr is not None else "optional")
    crit = (
        "Bailey and Lopez de Prado Deflated Sharpe: complete ledger, 2 <= effective trials <= raw "
        "count, finite trial Sharpes, at least 30 returns; annualized trial Sharpes divided by "
        "sqrt(periods_per_year)"
    )
    inputs, reason = _dsr_inputs(ctx)
    result = None
    if inputs is not None:
        returns, sharpes, n, label = inputs
        result, reason = st.deflated_sharpe(returns, sharpes, n)
    if result is None:
        return make_probe(
            "deflated_sharpe",
            cls,
            "NOT_TESTED",
            criterion=crit,
            reason=f"Deflated Sharpe not tested: {reason}",
            needs="trial_ledger",
            blockers="auto" if cls != "optional" else None,
        )
    obs = dict(result, trials_basis=label, min_dsr=min_dsr)
    if min_dsr is not None and result["dsr"] < min_dsr:
        return make_probe(
            "deflated_sharpe",
            cls,
            "WARN",
            "independently_calculated",
            observed=obs,
            criterion=crit,
            reason="the Deflated Sharpe is below the declared minimum",
            blockers=("dsr_below_minimum", "HOLD"),
            action="The Sharpe does not survive the search size; do not advance.",
        )
    return make_probe(
        "deflated_sharpe",
        cls,
        "PASS",
        "independently_calculated",
        observed=obs,
        criterion=crit,
        reason="" if min_dsr is not None else "no min_dsr declared; the value is reported only",
    )


# ---------------------------------------------------------------------------
# A7 sensitivity, concentration, ablation
# ---------------------------------------------------------------------------


def _metric_tolerance(ctx, metric, point):
    key = "annualized_return" if metric == "mean_excess_return" else metric
    return tolerances(key, point, None, ctx.tol)[0]


def _grid_predeclared(ctx, rec):
    prov = ctx.claim["provenance"].get("sensitivity_grid", {})
    return rec["data"]["predeclared_grid"] and bool(prov.get("fixed_before_testing"))


def _sens_findings(ctx, rec, point):
    """(reason, blockers) for one sensitivity record."""
    d = rec["data"]
    vals = [v["improvement"] for v in d["variants"]]
    minimum = _minimum(ctx)
    share = len([v for v in vals if v >= minimum]) / len(vals)
    flip = any((v < 0) != (d["base_improvement"] < 0) and v != 0 for v in vals)
    blockers, reasons = [], []
    metric = _claim_metric(ctx)[0]
    if abs(d["base_improvement"] - point) > _metric_tolerance(ctx, metric, point):
        blockers.append(
            B(
                "sensitivity_base_mismatch",
                "INSUFFICIENT_EVIDENCE",
                "the variants were not run on this series",
                (),
                rec["id"],
                True,
            )
        )
        reasons.append("base improvement differs from the auditor's A5 point estimate")
    if not _grid_predeclared(ctx, rec):
        blockers.append(
            B(
                "sensitivity_grid_retrospective",
                "HOLD",
                "the variant grid may have been chosen after seeing results",
                (),
                rec["id"],
                True,
            )
        )
        reasons.append("the variant grid was not fixed before testing")
    if flip or share < ctx.tol["fragility_share_min"]:
        blockers.append(
            B(
                "sensitivity_fragile",
                "HOLD",
                "the benefit does not survive small changes",
                (),
                rec["id"],
                True,
            )
        )
        reasons.append("sign flip or too few variants meet the minimum improvement")
    obs = {
        "base_improvement": d["base_improvement"],
        "variants": len(vals),
        "min_improvement": min(vals),
        "max_improvement": max(vals),
        "share_meeting_minimum": share,
        "sign_flip": flip,
        "predeclared_grid": _grid_predeclared(ctx, rec),
    }
    return obs, reasons, blockers


def sensitivity_probe(ctx):
    recs = ctx.imports.sensitivity
    if not recs:
        return make_probe(
            "sensitivity_variants",
            "advancement",
            "NOT_TESTED",
            reason="no sensitivity evidence supplied",
            needs="sensitivity_evidence",
            action="Supply sensitivity evidence on a predeclared grid.",
        )
    primary = primary_interval(ctx)
    if primary is None or primary["result"]["point"] is None:
        return make_probe(
            "sensitivity_variants",
            "advancement",
            "NOT_TESTED",
            reason="the A5 point estimate is unavailable, so the base improvement cannot be cross-checked",
            needs="series_csv",
        )
    obs, reasons, blockers = [], [], []
    for rec in recs:
        o, r, b = _sens_findings(ctx, rec, primary["result"]["point"])
        obs.append(o)
        reasons += r
        blockers += b
    crit = (
        "min, max and share of variants meeting the minimum improvement (at least "
        f"{ctx.tol['fragility_share_min']:g}); the grid must be predeclared; base_improvement equals "
        "the A5 point estimate within the metric tolerance; no new winner is picked"
    )
    return make_probe(
        "sensitivity_variants",
        "advancement",
        "WARN" if blockers else "PASS",
        "imported",
        observed=obs,
        criterion=crit,
        reason="; ".join(sorted(set(reasons))),
        blockers=blockers or "auto",
        needs="sensitivity_evidence",
        action="Rerun the variants on this series and predeclare the grid.",
    )


def _excess_shares(ctx):
    aligned = ctx.aligned(ctx.strategy, ctx.comparator)
    if aligned is None:
        return None
    dates, rs, rc = aligned
    diffs = [a - b for a, b in zip(rs, rc)]
    total = math.fsum(diffs)
    top5 = math.fsum(sorted(diffs, reverse=True)[:5])
    months = {}
    for d, x in zip(dates, diffs):
        months.setdefault((d.year, d.month), []).append(x)
    top_month = max(math.fsum(v) for v in months.values())
    return total, top5, top_month


def concentration_probe(ctx):
    limit = ctx.tol["concentration_max"]
    crit = f"share of total paired excess from the top 5 days and the top calendar month, each at most {limit:g}"
    shares = _excess_shares(ctx)
    if shares is None:
        return make_probe(
            "concentration",
            "advancement",
            "NOT_TESTED",
            criterion=crit,
            reason="strategy and comparator series are not verified and aligned",
            needs="series_csv",
        )
    total, top5, top_month = shares
    if total <= 1e-12:
        return make_probe(
            "concentration",
            "advancement",
            "WARN",
            "independently_calculated",
            criterion=crit,
            observed={"total_excess": total},
            reason="the total paired excess is not positive, so no share can be stated",
            blockers=("no_positive_excess", "HOLD"),
        )
    obs = {"top5_days_share": top5 / total, "top_month_share": top_month / total, "limit": limit}
    if obs["top5_days_share"] > limit or obs["top_month_share"] > limit:
        return make_probe(
            "concentration",
            "advancement",
            "WARN",
            "independently_calculated",
            observed=obs,
            criterion=crit,
            reason="the excess is concentrated in a few days or one month",
            blockers=("excess_concentrated", "HOLD"),
            action="Check that the edge does not come from a handful of days.",
        )
    return make_probe(
        "concentration",
        "advancement",
        "PASS",
        "independently_calculated",
        observed=obs,
        criterion=crit,
    )


def ablation_probe(ctx):
    cls = "advancement" if ctx.claim["has_ml_component"] else "optional"
    cls = ctx.cls("A7", cls)
    has = any(
        v["kind"] == "ablation" for r in ctx.imports.sensitivity for v in r["data"]["variants"]
    )
    if has:
        return make_probe(
            "ml_ablation",
            cls,
            "PASS",
            "imported",
            criterion="a sensitivity variant of kind ablation is present; the auditor does not judge it",
            reason="an ablation variant was supplied; its result is shown in sensitivity_variants",
        )
    return make_probe(
        "ml_ablation",
        cls,
        "NOT_TESTED",
        reason="no ablation variant supplied",
        needs="sensitivity_evidence",
        blockers="auto" if cls != "optional" else None,
    )


def residual_sensitivity_probe(ctx):
    recs = [r for r in ctx.imports.of("residual_edge_report") if r.get("bound")]
    items = [f"{m['name']}: {m['status']}" for r in recs for m in r["data"]["models"][1:]]
    if not items:
        return make_probe(
            "residual_sensitivity",
            "info",
            "NOT_TESTED",
            reason="no residual-edge model variants supplied",
        )
    return make_probe(
        "residual_sensitivity",
        "info",
        "PASS",
        "imported",
        reason="residual-edge model variants (from an upstream file, not trusted): "
        + "; ".join(items[:10]),
    )


# ---------------------------------------------------------------------------
# A8 controls and factor tilts
# ---------------------------------------------------------------------------


def controls(ctx, hindsight):
    return [
        s
        for s in ctx.series.values()
        if s.meta["role"] == "exposure_matched_control"
        and s.meta["fitted_with_hindsight"] == hindsight
    ]


def _control_outcome(ctx, ctl):
    aligned = ctx.aligned(ctx.strategy, ctl)
    if aligned is None:
        return None
    _, rs, rc = aligned
    if max(abs(a - b) for a, b in zip(rs, rc)) <= 1e-12:
        return {"control": ctl.id, "outcome": "identical_to_control", "metric": None}
    metric, direction = _claim_metric(ctx)
    rec = interval_for(ctx, rs, rc, metric, direction)
    return {"control": ctl.id, "outcome": rec["outcome"], "record": rec, "metric": metric}


def control_probe(ctx):
    ctls = controls(ctx, False)
    crit = "paired improvement over a non-hindsight exposure-matched control, A5 bootstrap, lower bound above the minimum"
    if not ctls:
        return make_probe(
            "exposure_matched_control",
            "advancement",
            "NOT_TESTED",
            criterion=crit,
            reason="no exposure_matched_control series supplied",
            needs="series_csv",
            action="Supply an exposure-matched control series without hindsight fitting.",
        )
    rows = [_control_outcome(ctx, c) for c in ctls]
    if any(r is None for r in rows):
        return make_probe(
            "exposure_matched_control",
            "advancement",
            "NOT_TESTED",
            criterion=crit,
            reason="a control series is not verified and aligned with the strategy",
            needs="series_csv",
        )
    obs = [
        {
            "control": r["control"],
            "outcome": r["outcome"],
            "intervals": r["record"]["result"]["lengths"] if "record" in r else None,
        }
        for r in rows
    ]
    if all(r["outcome"] == "supported" for r in rows):
        return make_probe(
            "exposure_matched_control",
            "advancement",
            "PASS",
            "independently_calculated",
            observed=obs,
            criterion=crit,
        )
    return make_probe(
        "exposure_matched_control",
        "advancement",
        "WARN",
        "independently_calculated",
        observed=obs,
        criterion=crit,
        reason="the gain is not shown to exceed what the simpler exposure-matched control gives",
        blockers=("explained_by_simpler_control", "HOLD"),
        action="Explain what the strategy adds beyond the exposure-matched control.",
    )


def hindsight_probe(ctx):
    ctls = controls(ctx, True)
    lines = []
    for c in ctls:
        aligned = ctx.aligned(ctx.strategy, c)
        if aligned is None:
            continue
        metric, direction = _claim_metric(ctx)
        point = st.improvement(aligned[1], aligned[2], metric, direction, ctx.P)
        lines.append(
            f"{c.id}: improvement {point:.4g}" if point is not None else f"{c.id}: undefined"
        )
    if not lines:
        return make_probe(
            "hindsight_controls", "info", "NOT_TESTED", reason="no hindsight control supplied"
        )
    return make_probe(
        "hindsight_controls",
        "info",
        "PASS",
        "independently_calculated",
        reason="diagnostic comparison with hindsight-fitted controls (not a pass criterion): "
        + "; ".join(lines[:5]),
    )


def _tilt_row(rec):
    d = rec["data"]
    if not rec.get("bound"):
        return (
            "NOT_TESTED",
            None,
            "the residual-edge report is not bound to a verified strategy series",
        )
    if d["eligibility"] == "REVIEW_REQUIRED":
        return "WARN", "residual_review_required", "the residual-edge analysis requires review"
    table = {
        "RESIDUAL_EDGE": ("PASS", None, ""),
        "BASELINE_EXPLAINED": (
            "WARN",
            "explained_by_declared_baselines",
            "the gain is explained by the declared baselines",
        ),
        "RESIDUAL_FRAGILE": ("WARN", "residual_edge_fragile", "the residual edge is fragile"),
        "INSUFFICIENT_EVIDENCE": (
            "NOT_TESTED",
            None,
            "the residual-edge analysis has insufficient evidence",
        ),
    }
    return table[d["status"]]


def tilts_probe(ctx):
    cls = ctx.cls("A8", "optional")
    recs = ctx.imports.of("residual_edge_report")
    if not recs:
        return make_probe(
            "factor_tilts",
            cls,
            "NOT_TESTED",
            reason="no residual-edge report supplied",
            blockers="auto" if cls != "optional" else None,
            needs="upstream_report",
        )
    rows = [_tilt_row(r) for r in recs]
    worst = max((r[0] for r in rows), key=ce.st_rank)
    blockers = [
        B(code or "residual_not_established", "HOLD", why, (), rec["id"], True)
        for rec, (status, code, why) in zip(recs, rows)
        if status != "PASS"
    ]
    obs = [
        {
            "status": r["data"]["status"],
            "eligibility": r["data"]["eligibility"],
            "label": "from an upstream file, not trusted",
        }
        for r in recs
    ]
    return make_probe(
        "factor_tilts",
        cls,
        worst,
        "imported",
        observed=obs,
        criterion="return dates bound to the verified strategy; RESIDUAL_EDGE with ELIGIBLE passes; "
        "REVIEW_REQUIRED always holds",
        reason=next((r[2] for r in rows if r[0] == worst and r[2]), ""),
        blockers=blockers or None,
        needs="upstream_report",
    )


def regimes_probe(ctx):
    recs = [r for r in ctx.imports.of("residual_edge_report") if r.get("bound")]
    rows = [
        f"{g['column']}={g['label']} n={g['observations']} {g['evidence']}"
        for r in recs
        for g in r["data"]["regimes"]
    ]
    if not rows:
        return make_probe(
            "residual_regimes",
            "info",
            "NOT_TESTED",
            reason="no residual-edge regime analysis supplied",
        )
    return make_probe(
        "residual_regimes",
        "info",
        "PASS",
        "imported",
        reason="residual-edge regimes (from an upstream file, not trusted): "
        + "; ".join(rows[:10]),
    )


# ---------------------------------------------------------------------------
# A10 incremental interval
# ---------------------------------------------------------------------------


def incremental_interval(ctx, base, with_c):
    aligned = ctx.aligned(with_c, base)
    if aligned is None or len(aligned[1]) < 126:
        return None
    return interval_for(ctx, aligned[1], aligned[2], "annualized_return", "higher_is_better")
