"""Check evaluators A1-A5. Each returns a list of probe records."""

from __future__ import annotations

import auditor_checks_evidence as ce
import auditor_checks_stats as cs
from auditor_compare import compare
from auditor_ctx import MIN_ALIGNED_DAYS
from auditor_evidence import distinct_symbols, fee_total, round_trip_attribution
from auditor_manifest import loosened_tolerances
from auditor_probe import B, make_probe

DECLARED_CONSISTENCY_BASIS = "declared and internally consistent; not independently verified"
SERIES_METRICS = ("cagr", "total_return", "annualized_return", "max_drawdown", "sharpe")


# ---------------------------------------------------------------------------
# A1 Does it reproduce?
# ---------------------------------------------------------------------------


def _calendar_probe(ctx):
    if ctx.cal_state == "ok":
        return make_probe(
            "calendar_declared",
            "testability",
            "PASS",
            "independently_calculated",
            observed={"kind": ctx.cal.kind},
            criterion="a trading calendar is declared and readable",
        )
    why = {
        "missing": "no calendar declared; gap and coverage probes cannot run",
        "unusable": "calendar artifact quarantined or unreadable",
    }[ctx.cal_state]
    return make_probe(
        "calendar_declared",
        "testability",
        "NOT_TESTED",
        reason=why,
        needs="calendar_csv",
        action="Declare a calendar (weekdays, all_days or a sessions CSV).",
    )


def _strategy_verified_probe(ctx):
    s = ctx.strategy
    if s is None:
        return make_probe(
            "strategy_series_verified",
            "testability",
            "NOT_TESTED",
            reason="no strategy series supplied",
            needs="series_csv",
            action="Supply the dated strategy NAV or net_return CSV with a matching SHA-256.",
        )
    if s.usable:
        return make_probe(
            "strategy_series_verified",
            "testability",
            "PASS",
            "independently_calculated",
            observed={"series": s.id, "returns": s.metrics["return_count"]},
            criterion="hash and scope verified; no series probe failed; covers the claim period",
        )
    failed = s.own_failures
    status = "FAIL" if failed else "NOT_TESTED"
    blockers = (
        [
            B(
                f"series_probe_failed:{p}",
                "INSUFFICIENT_EVIDENCE",
                f"strategy series probe {p} failed",
            )
            for p in failed
        ]
        if failed
        else "auto"
    )
    return make_probe(
        "strategy_series_verified",
        "testability",
        status,
        "independently_calculated" if failed else None,
        reason="strategy series not verified: " + s.why_unusable(),
        blockers=blockers,
        needs="series_csv",
        action="Fix the strategy series so every validation probe passes.",
    )


def _metrics_probe(ctx):
    s = ctx.strategy
    if s is None or not s.usable:
        return make_probe(
            "metrics_recomputed",
            "testability",
            "NOT_TESTED",
            reason="strategy series not verified",
            needs="series_csv",
            action="Supply a verified strategy series.",
        )
    m = s.metrics
    note = "" if m["cagr"] is not None else "CAGR not tested: period_under_one_year"
    observed = {
        k: m[k]
        for k in (
            "start_anchor",
            "end_date",
            "return_count",
            "total_return",
            "cagr",
            "max_drawdown",
            "peak_date",
            "trough_date",
            "recovery_date",
        )
    }
    observed["rows_excluded_after_as_of"] = s.window.get("rows_after_as_of", 0)
    return make_probe(
        "metrics_recomputed",
        "testability",
        "PASS",
        "independently_calculated",
        observed=observed,
        criterion="total return = NAV_T/NAV_0 - 1; CAGR = (NAV_T/NAV_0)^(365.25/D) - 1 with D in "
        "calendar days (NOT_TESTED under 365 days); max drawdown = max(1 - NAV_t/peak_t), "
        "peak includes NAV_0",
        reason=note,
    )


def _recomputed_value(ctx, metric):
    m = ctx.strategy.metrics
    return m.get(metric)


def _bound(ctx, source_id):
    art = ctx.artifacts.get(source_id) if source_id else None
    if art is None or art["status"] == "quarantined":
        return False
    return art["scope"].get("run_id") == ctx.m["run_id"]


def _tolerance_criterion(ctx):
    t = ctx.tol
    text = (
        f"tolerance max({t['metric_abs']}, half a unit of the last reported decimal) for percent "
        f"metrics, max({t['ratio_abs']}, half a unit) for Sharpe; materiality "
        f"{t['material_abs_pct']} absolute for percent metrics and {t['material_abs_ratio']} for "
        "Sharpe; the effective tolerance is capped at the materiality threshold, so a deviation "
        "beyond materiality always fails; conventions must be declared in full; a CAGR under one "
        "year is not compared (NOT_TESTED, period under one year)"
    )
    loose = loosened_tolerances(t)
    if loose:
        text += "; tolerances loosened from the defaults: " + ", ".join(loose)
    return text


SHORT_CAGR_REASON = "period under one year; CAGR not compared"


def _short_cagr_record(rm):
    """A reported CAGR on a period under one year: no comparison, no blocker."""
    return {
        "metric": "cagr",
        "reported": rm["value"],
        "recomputed": None,
        "evidence_origin_reported": "reported",
        "status": "NOT_TESTED",
        "reason": SHORT_CAGR_REASON,
    }


def _reported_probe(ctx):
    items = [rm for rm in ctx.claim["reported_metrics"] if rm["metric"] in SERIES_METRICS]
    cls = "testability" if items else "optional"
    if not items:
        return make_probe(
            "reported_vs_recomputed",
            cls,
            "NOT_TESTED",
            reason="no reported series metric to compare",
            blockers=None,
        )
    if ctx.strategy is None or not ctx.strategy.usable:
        return make_probe(
            "reported_vs_recomputed",
            cls,
            "NOT_TESTED",
            reason="strategy series not verified; reported metrics stay reported-only",
            needs="series_csv",
            action="Supply a verified strategy series so reported metrics can be recomputed.",
        )
    records, blockers, short = [], [], []
    for rm in items:
        metric = rm["metric"]
        value = _recomputed_value(ctx, metric)
        if metric == "cagr" and value is None:
            short.append(_short_cagr_record(rm))
            continue
        rec, bl = compare(metric, rm, value, ctx, bound=_bound(ctx, rm["source_artifact"]))
        if metric == "sharpe" and value is None and rec["reason"] == "recomputed value unavailable":
            rec["reason"] = "sharpe undefined: return volatility is zero or too few returns"
        records.append(rec)
        if bl:
            blockers.append(B(bl[0], bl[1], f"{metric}: {bl[0]}", (metric,), rm["source_artifact"]))
    if not records:
        return make_probe(
            "reported_vs_recomputed",
            "optional",
            "NOT_TESTED",
            reason=SHORT_CAGR_REASON,
            observed=short,
            criterion=_tolerance_criterion(ctx),
            blockers=None,
        )
    statuses = {r["status"] for r in records}
    status = "FAIL" if "FAIL" in statuses else "NOT_TESTED" if "NOT_TESTED" in statuses else "PASS"
    reasons = sorted({r["reason"] for r in records if r["reason"]})
    if short:
        reasons.append(SHORT_CAGR_REASON)
    return make_probe(
        "reported_vs_recomputed",
        cls,
        status,
        "independently_calculated",
        observed=records + short,
        criterion=_tolerance_criterion(ctx),
        reason="; ".join(reasons),
        blockers=blockers if blockers else ("reported_metric_not_tested", "INSUFFICIENT_EVIDENCE"),
        needs="report_document",
        action="Declare the full convention for each reported metric, or correct the reported value.",
    )


def check_a1(ctx):
    assessment = ce.assessment_probes(ctx)
    return [
        _calendar_probe(ctx),
        _strategy_verified_probe(ctx),
        _metrics_probe(ctx),
        _reported_probe(ctx),
        *assessment[:1],
        ce.consistency_probe(ctx),
        ce.context_probe(ctx),
        ce.replay_probe(ctx),
        *assessment[1:],
    ]


# ---------------------------------------------------------------------------
# A2 Was the decision possible then?
# ---------------------------------------------------------------------------


NEXT_SESSION = ("next_session_open", "next_session_close")


def effective_lag(clock):
    """Sessions between decision and fill implied by the declared clock."""
    lag = clock["execution_lag_sessions"]
    return max(lag, 1) if clock["execution"] in NEXT_SESSION else lag


def _clock_probe(ctx):
    clock = ctx.claim["trading_clock"]
    lag, execution = clock["execution_lag_sessions"], clock["execution"]
    observed = dict(clock)
    criterion = (
        "execution_lag_sessions >= 1; next_session_open/next_session_close need a lag of 1; same_session_close needs a lag of 0; a "
        "supplied manifoldbt run's spec.signal_delay equals the declared lag"
    )
    finding, delay = ce.run_delay_finding(ctx)
    if finding == "contradiction":
        observed["run_signal_delay"] = delay
        return make_probe(
            "declared_clock",
            "advancement",
            "FAIL",
            "imported",
            observed=observed,
            criterion=criterion,
            reason="the manifoldbt run's signal_delay differs from the declared execution lag",
            blockers=("clock_contradiction", "INSUFFICIENT_EVIDENCE"),
            action="Declare the lag the run actually used, or rerun with the declared lag.",
        )
    if execution in NEXT_SESSION and lag < 1:
        return make_probe(
            "declared_clock",
            "advancement",
            "WARN",
            "reported",
            observed=observed,
            criterion=criterion,
            reason="execution is a next-session fill but execution_lag_sessions is 0; "
            "the declaration contradicts itself",
            blockers=("clock_contradiction", "HOLD"),
            action="Declare execution_lag_sessions of at least 1 or correct the execution field.",
        )
    if execution == "same_session_close" and lag >= 1:
        return make_probe(
            "declared_clock",
            "advancement",
            "WARN",
            "reported",
            observed=observed,
            criterion=criterion,
            reason="execution is a same-session close but execution_lag_sessions is at least 1; "
            "the declaration contradicts itself",
            blockers=("clock_contradiction", "HOLD"),
            action="Declare execution_lag_sessions 0 for a same-session close, or a next-session execution.",
        )
    if lag >= 1:
        return make_probe(
            "declared_clock",
            "advancement",
            "PASS",
            "reported",
            observed=observed,
            criterion=criterion,
            pass_basis=DECLARED_CONSISTENCY_BASIS,
        )
    if execution == "other":
        code, why = "clock_unspecified", "execution is declared as other; the clock is unspecified"
    else:
        code, why = (
            "same_bar_execution_declared",
            "orders execute in the same session as the signal",
        )
    return make_probe(
        "declared_clock",
        "advancement",
        "WARN",
        "reported",
        observed=observed,
        criterion=criterion,
        reason=why,
        blockers=(code, "HOLD"),
        action="Document why the fill price is knowable at signal time, or add an execution lag.",
    )


def check_a2(ctx):
    return [
        _clock_probe(ctx),
        ce.perturbation_probe(ctx),
        ce.coverage_probe(ctx),
        make_probe(
            "timestamp_trace",
            ctx.cls("A2", "optional"),
            "NOT_TESTED",
            reason="no source for a timestamp trace in this version",
            blockers="auto" if ctx.cls("A2", "optional") != "optional" else None,
        ),
        *ce.panel_flag_probes(ctx, "look_ahead_unchecked"),
    ]


# ---------------------------------------------------------------------------
# A3 Was the universe knowable?
# ---------------------------------------------------------------------------


def a3_not_applicable(ctx):
    u = ctx.claim["universe"]
    if u["kind"] == "single_instrument" and u["justification"]:
        return "single instrument universe with a stated justification"
    return None


def dividend_probe(ctx):
    """declared_consistency probe: total_return declared and equal across compared series."""
    strat_v = ctx.strategy.meta["total_return"] if ctx.strategy else None
    others = [
        s
        for s in ctx.series.values()
        if s is not ctx.strategy and s.meta["role"] != "replayed_strategy"
    ]
    values = [s.meta["total_return"] for s in others]
    observed = {"total_return_declared": {s.id: s.meta["total_return"] for s in others}}
    if ctx.strategy is not None:
        observed["total_return_declared"][ctx.strategy.id] = strat_v
    criterion = "total_return declared on the strategy and every compared series, all equal"
    declared = [v for v in [strat_v] + values if v is not None]
    if ctx.strategy is None:
        return make_probe(
            "dividend_treatment",
            "advancement",
            "NOT_TESTED",
            observed=observed,
            criterion=criterion,
            reason="no strategy series supplied; total_return treatment cannot be compared",
        )
    if len(set(declared)) > 1:
        return make_probe(
            "dividend_treatment",
            "advancement",
            "FAIL",
            "reported",
            observed=observed,
            criterion=criterion,
            reason="total_return differs between compared series; not a like-for-like comparison",
            blockers=("total_return_mismatch", "INSUFFICIENT_EVIDENCE"),
            action="Compare price-return with price-return or total-return with total-return.",
        )
    if strat_v is None or any(v is None for v in values):
        return make_probe(
            "dividend_treatment",
            "advancement",
            "WARN",
            "reported",
            observed=observed,
            criterion=criterion,
            reason="total_return is not declared on every compared series",
            blockers=("total_return_undeclared", "HOLD"),
            action="Declare total_return (dividends included) for the strategy and each comparator.",
        )
    return make_probe(
        "dividend_treatment",
        "advancement",
        "PASS",
        "reported",
        observed=observed,
        criterion=criterion,
        pass_basis=DECLARED_CONSISTENCY_BASIS,
    )


def check_a3(ctx):
    return [
        ce.panel_probe(ctx),
        ce.provider_limits_probe(ctx),
        dividend_probe(ctx),
        *ce.panel_note_probes(ctx),
        *ce.panel_flag_probes(ctx, "survivorship_unchecked"),
    ]


# ---------------------------------------------------------------------------
# A4 Could orders have filled?
# ---------------------------------------------------------------------------


def _fills_sanity(ctx):
    fills = ctx.fills
    if fills is None:
        return make_probe(
            "fills_sanity",
            "optional",
            "NOT_TESTED",
            reason="no usable fills supplied",
            needs="fills_csv",
            blockers=None,
        )
    lag = effective_lag(ctx.claim["trading_clock"])
    bad, uncountable = [], 0
    for f in fills:
        problem = None
        if f.price <= 0 or f.quantity <= 0:
            problem = "price or quantity not positive"
        elif ctx.cal is not None and not ctx.cal.is_session(f.date):
            problem = "fill on a non-session"
        elif ctx.cal is not None and f.date >= f.decision_date:
            between = ctx.cal.sessions_between(f.decision_date, f.date)
            if between is None:
                problem = "fill span exceeds the supported calendar span"
                bad.append((f.date.isoformat(), problem))
                continue
            count = len([s for s in between if s > f.decision_date])
            if count < lag:
                problem = "fill earlier than the execution lag allows"
        elif f.date < f.decision_date:
            problem = "fill dated before its decision"
        elif ctx.cal is None:
            gap = (f.date - f.decision_date).days
            if lag >= 1 and gap < lag:
                problem = "fill earlier than the execution lag allows"
            elif lag >= 2:
                uncountable += 1
        if problem:
            bad.append((f.date.isoformat(), problem))
    criterion = (
        "fill on a session; price and quantity positive; fill not before decision date plus execution "
        "lag; only fills inside the claim period and on or before as_of; without a calendar a "
        "same-day or too-early fill still fails"
    )
    if bad:
        return make_probe(
            "fills_sanity",
            "optional",
            "FAIL",
            "independently_calculated",
            observed={
                "impossible_fills": len(bad),
                "first_dates": [d for d, _ in bad[:20]],
                "fills_excluded_outside_period": ctx.fills_excluded,
            },
            criterion=criterion,
            reason="impossible fill: " + bad[0][1],
            blockers=[
                B("impossible_fill", "INVALID_BACKTEST", bad[0][1], tuple(d for d, _ in bad[:20]))
            ],
            action="Produce a corrected run; the fills cannot have occurred as recorded.",
        )
    shown = {
        "fills": len(fills),
        "distinct_symbols": distinct_symbols(fills),
        "fills_excluded_outside_period": ctx.fills_excluded,
    }
    if uncountable:
        return make_probe(
            "fills_sanity",
            "optional",
            "NOT_TESTED",
            "independently_calculated",
            observed=dict(shown, fills_with_uncountable_spacing=uncountable),
            criterion=criterion,
            reason="fill spacing in sessions cannot be counted without a calendar",
            blockers=None,
        )
    return make_probe(
        "fills_sanity",
        "optional",
        "PASS",
        "independently_calculated",
        observed=shown,
        criterion=criterion,
    )


AMBIGUOUS_TRIPS = "a closing fill has no matching opening fill on record; the carried position cannot be attributed"


def _trade_probe(ctx):
    claim_items = [
        rm for rm in ctx.claim["reported_metrics"] if rm["metric"] in ("trade_count", "total_costs")
    ]
    fills = ctx.fills
    cls = "advancement" if (fills is not None or claim_items) else "optional"
    if fills is None:
        return make_probe(
            "trade_reconciliation",
            cls,
            "NOT_TESTED",
            reason="missing fills leave trade reconciliation untested"
            if claim_items
            else "no fills and no trade-level claim",
            needs="fills_csv",
            blockers="auto" if claim_items else None,
            action="Supply the fills CSV (date,symbol,side,quantity,price,fees,decision_date).",
        )
    trips, ambiguous = round_trip_attribution(
        ctx.fills_all or fills, ctx.claim["period"]["start"], ctx.cutoff_end
    )
    derived = {
        "fills": len(fills),
        "round_trips": None if ambiguous else trips,
        "total_fees": fee_total(fills),
        "distinct_symbols": distinct_symbols(fills),
        "fills_excluded_outside_period": ctx.fills_excluded,
    }
    if ambiguous:
        derived["round_trips_note"] = AMBIGUOUS_TRIPS
    t = ctx.tol
    criterion = (
        f"trade_count compared exactly ({t['material_count_rel']} relative materiality, minimum 1); "
        f"total_costs fees only, {t['costs_rel']} relative tolerance and "
        f"{t['material_costs_rel']} materiality"
    )
    if not claim_items and ambiguous:
        return make_probe(
            "trade_reconciliation",
            "optional",
            "NOT_TESTED",
            "independently_calculated",
            observed=derived,
            criterion=criterion,
            reason=AMBIGUOUS_TRIPS,
            blockers=None,
        )
    if not claim_items:
        return make_probe(
            "trade_reconciliation",
            cls,
            "PASS",
            "independently_calculated",
            observed=derived,
            criterion=criterion,
            reason="derived from fills; nothing reported to contradict",
        )
    records, blockers = [], []
    for rm in claim_items:
        unit = (rm["convention"] or {}).get("unit") if rm["metric"] == "trade_count" else None
        recomputed = derived["fills"] if unit == "fills" else derived["round_trips"]
        if rm["metric"] == "total_costs":
            recomputed = derived["total_fees"]
        rec, bl = compare(
            rm["metric"], rm, recomputed, ctx, bound=_bound(ctx, rm["source_artifact"]), unit=unit
        )
        if recomputed is None and rec["reason"] == "recomputed value unavailable":
            rec["reason"] = AMBIGUOUS_TRIPS
        records.append(rec)
        if bl:
            blockers.append(
                B(bl[0], bl[1], f"{rm['metric']}: {bl[0]}", (rm["metric"],), rm["source_artifact"])
            )
    statuses = {r["status"] for r in records}
    status = "FAIL" if "FAIL" in statuses else "NOT_TESTED" if "NOT_TESTED" in statuses else "PASS"
    return make_probe(
        "trade_reconciliation",
        cls,
        status,
        "independently_calculated",
        observed=records,
        criterion=criterion,
        reason="; ".join(sorted({r["reason"] for r in records if r["reason"]})),
        blockers=blockers if blockers else ("trade_convention_not_tested", "HOLD"),
        action="Declare the convention (unit, includes) for each reported trade-level metric.",
    )


def check_a4(ctx):
    optional = [
        make_probe(
            pid,
            ctx.cls("A4", "optional"),
            "NOT_TESTED",
            reason="no source in this version",
            blockers="auto" if ctx.cls("A4", "optional") != "optional" else None,
        )
        for pid in ("price_availability", "capacity", "borrow", "financing")
    ]
    return [
        _fills_sanity(ctx),
        _trade_probe(ctx),
        ce.cost_probe(ctx),
    ] + optional


# ---------------------------------------------------------------------------
# A5 How uncertain is the benefit?
# ---------------------------------------------------------------------------


def _paired_inputs(ctx):
    cmp_ = ctx.comparator
    declared = ctx.claim["comparator_series_id"]
    crit = (
        f"declared comparator verified and aligned; at least {MIN_ALIGNED_DAYS} aligned return days"
    )
    if cmp_ is None or ctx.strategy is None:
        return make_probe(
            "paired_inputs",
            "testability",
            "NOT_TESTED",
            reason="declared comparator series not supplied"
            if declared
            else "no comparator_series_id declared",
            criterion=crit,
            needs="series_csv",
            action="Declare comparator_series_id and supply that series CSV.",
        )
    if not cmp_.usable or not ctx.strategy.usable:
        return make_probe(
            "paired_inputs",
            "testability",
            "NOT_TESTED",
            reason="comparator or strategy series not verified: "
            + (cmp_.why_unusable() if not cmp_.usable else ctx.strategy.why_unusable()),
            criterion=crit,
            needs="series_csv",
            action="Fix the comparator series.",
        )
    ok, diffs = ctx.pairs[(ctx.strategy.id, cmp_.id)]
    if not ok:
        return make_probe(
            "paired_inputs",
            "testability",
            "FAIL",
            "independently_calculated",
            observed={"differing_dates": diffs},
            criterion=crit,
            reason="strategy and comparator return dates differ",
            blockers=[
                B(
                    "alignment_failed",
                    "INSUFFICIENT_EVIDENCE",
                    "strategy and comparator are misaligned",
                    tuple(diffs),
                )
            ],
            action="Supply series covering identical return dates; nothing is filled or reindexed.",
        )
    n = len(ctx.strategy.window["dates"])
    if n < MIN_ALIGNED_DAYS:
        return make_probe(
            "paired_inputs",
            "testability",
            "NOT_TESTED",
            "independently_calculated",
            observed={"aligned_days": n},
            criterion=crit,
            reason=f"sample_below_minimum: {n} aligned days",
            blockers=[
                B("sample_below_minimum", "INSUFFICIENT_EVIDENCE", f"only {n} aligned return days")
            ],
            needs="series_csv",
            action="Extend the period to at least 126 aligned return days.",
        )
    return make_probe(
        "paired_inputs",
        "testability",
        "PASS",
        "independently_calculated",
        observed={"aligned_days": n, "comparator": cmp_.id},
        criterion=crit,
    )


def _goal_inputs(ctx):
    goal = ctx.claim["goal"]
    if goal not in ("income", "rebound"):
        return None
    data = ctx.distributions if goal == "income" else ctx.episodes
    role = "distributions_csv" if goal == "income" else "episodes_csv"
    left_out = ctx.rows_excluded.get("distributions" if goal == "income" else "episodes", 0)
    if data:
        return make_probe(
            "goal_inputs",
            "testability",
            "PASS",
            "independently_calculated",
            observed={"rows": len(data), "rows_outside_period_or_after_as_of": left_out},
            criterion=f"{role} supplied and parseable; only rows inside the claim period and on or "
            "before as_of are used",
        )
    why = f"the {goal} goal needs a {role} file with rows inside the claim period"
    if left_out:
        why += f" ({left_out} rows outside the period or after as_of were not used)"
    return make_probe(
        "goal_inputs",
        "testability",
        "NOT_TESTED",
        reason=why,
        needs=role,
        action=f"Supply the {role} evidence for the {goal} claim.",
    )


def check_a5(ctx):
    paired = _paired_inputs(ctx)
    probes = [paired, cs.interval_probe(ctx, paired["status"] == "PASS")]
    gi = _goal_inputs(ctx)
    if gi is not None:
        probes.append(gi)
    probes.append(cs.goal_measure_probe(ctx))
    return probes
