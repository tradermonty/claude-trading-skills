"""Check evaluators A1-A5. Each returns a list of probe records."""

from __future__ import annotations

from auditor_compare import compare
from auditor_ctx import MIN_ALIGNED_DAYS
from auditor_evidence import distinct_symbols, fee_total, round_trips
from auditor_manifest import loosened_tolerances
from auditor_probe import NOT_IMPLEMENTED, B, make_probe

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
        "year is compared as the cumulative return"
    )
    loose = loosened_tolerances(t)
    if loose:
        text += "; tolerances loosened from the defaults: " + ", ".join(loose)
    return text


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
    records, blockers = [], []
    for rm in items:
        metric = rm["metric"]
        value = _recomputed_value(ctx, metric)
        short_cagr = metric == "cagr" and value is None
        if short_cagr:
            value = _recomputed_value(ctx, "total_return")
        rec, bl = compare(metric, rm, value, ctx, bound=_bound(ctx, rm["source_artifact"]))
        if short_cagr:
            rec["compared_as"] = "cumulative_return (period_under_one_year)"
        records.append(rec)
        if bl:
            blockers.append(B(bl[0], bl[1], f"{metric}: {bl[0]}", (metric,), rm["source_artifact"]))
    statuses = {r["status"] for r in records}
    status = "FAIL" if "FAIL" in statuses else "NOT_TESTED" if "NOT_TESTED" in statuses else "PASS"
    reasons = sorted({r["reason"] for r in records if r["reason"]})
    return make_probe(
        "reported_vs_recomputed",
        cls,
        status,
        "independently_calculated",
        observed=records,
        criterion=_tolerance_criterion(ctx),
        reason="; ".join(reasons),
        blockers=blockers if blockers else ("reported_metric_not_tested", "INSUFFICIENT_EVIDENCE"),
        needs="report_document",
        action="Declare the full convention for each reported metric, or correct the reported value.",
    )


def _upstream_probe(ctx):
    ids = [
        u["artifact_id"]
        for u in ctx.m["upstream_evidence"]
        if u["kind"] in ("backtest_expert_assessment", "manifoldbt_run")
    ]
    return ctx.pending(
        "A1",
        "upstream_inputs_consistency",
        "optional",
        ids=ids,
        label="upstream backtest assessment/run",
        needs="upstream_report",
        absent="upstream assessment",
        adapter=True,
    )


def _context_probe(ctx):
    ids = [
        u["artifact_id"]
        for u in ctx.m["upstream_evidence"]
        if u["kind"] in ("edge_strategy_review", "quant_research_plan")
    ]
    return ctx.pending(
        "A1",
        "upstream_context",
        "optional",
        ids=ids,
        label="design review or research plan",
        needs="upstream_report",
        absent="design review or research plan",
        adapter=True,
    )


def _replay_probe(ctx):
    ids = ctx.ids_with_role("replay_evidence")
    base = "advancement" if ctx.requested_mode == "full_audit" else "optional"
    return ctx.pending(
        "A1",
        "replay_divergence",
        base,
        ids=ids,
        label="replay evidence",
        needs="replay_evidence",
        absent="replay evidence",
    )


def check_a1(ctx):
    return [
        _calendar_probe(ctx),
        _strategy_verified_probe(ctx),
        _metrics_probe(ctx),
        _reported_probe(ctx),
        _upstream_probe(ctx),
        _context_probe(ctx),
        _replay_probe(ctx),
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
    criterion = "execution_lag_sessions >= 1; next_session_open/next_session_close need a lag of 1"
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
    pert = ctx.ids_with_role("perturbation_evidence")
    return [
        _clock_probe(ctx),
        ctx.pending(
            "A2",
            "future_perturbation",
            "advancement",
            ids=pert,
            label="perturbation evidence",
            needs="perturbation_evidence",
            absent="perturbation evidence",
        ),
        ctx.pending(
            "A2",
            "perturbation_coverage",
            "advancement",
            ids=pert,
            label="perturbation evidence",
            needs="perturbation_evidence",
            absent="perturbation evidence",
        ),
        make_probe(
            "timestamp_trace",
            ctx.cls("A2", "optional"),
            "NOT_TESTED",
            reason="no source for a timestamp trace in this version",
            blockers=None,
        ),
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
    panel_ids = [
        u["artifact_id"] for u in ctx.m["upstream_evidence"] if u["kind"] == "research_panel_check"
    ]
    return [
        ctx.pending(
            "A3",
            "panel_check",
            "advancement",
            ids=panel_ids,
            label="research panel check",
            needs="upstream_report",
            absent="research panel check",
            adapter=True,
        ),
        make_probe(
            "provider_limits",
            "info",
            "NOT_TESTED",
            reason="provider data accuracy is not verified by this auditor",
        ),
        dividend_probe(ctx),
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
    bad = []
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
        if problem:
            bad.append((f.date.isoformat(), problem))
    criterion = "fill on a session; price and quantity positive; fill not before decision date plus execution lag"
    if bad:
        return make_probe(
            "fills_sanity",
            "optional",
            "FAIL",
            "independently_calculated",
            observed={"impossible_fills": len(bad), "first_dates": [d for d, _ in bad[:20]]},
            criterion=criterion,
            reason="impossible fill: " + bad[0][1],
            blockers=[
                B("impossible_fill", "INVALID_BACKTEST", bad[0][1], tuple(d for d, _ in bad[:20]))
            ],
            action="Produce a corrected run; the fills cannot have occurred as recorded.",
        )
    return make_probe(
        "fills_sanity",
        "optional",
        "PASS",
        "independently_calculated",
        observed={"fills": len(fills), "distinct_symbols": distinct_symbols(fills)},
        criterion=criterion,
    )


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
    derived = {
        "fills": len(fills),
        "round_trips": round_trips(fills),
        "total_fees": fee_total(fills),
        "distinct_symbols": distinct_symbols(fills),
    }
    t = ctx.tol
    criterion = (
        f"trade_count compared exactly ({t['material_count_rel']} relative materiality, minimum 1); "
        f"total_costs fees only, {t['costs_rel']} relative tolerance and "
        f"{t['material_costs_rel']} materiality"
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
            blockers=None,
        )
        for pid in ("price_availability", "capacity", "borrow", "financing")
    ]
    return [
        _fills_sanity(ctx),
        _trade_probe(ctx),
        make_probe(
            "cost_stress",
            "advancement",
            "NOT_TESTED",
            reason=f"cost stress {NOT_IMPLEMENTED}",
            action="Cost stress against the same control arrives with the evidence release.",
        ),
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
    if data:
        return make_probe(
            "goal_inputs",
            "testability",
            "PASS",
            "independently_calculated",
            observed={"rows": len(data)},
            criterion=f"{role} supplied and parseable",
        )
    return make_probe(
        "goal_inputs",
        "testability",
        "NOT_TESTED",
        reason=f"the {goal} goal needs a {role} file",
        needs=role,
        action=f"Supply the {role} evidence for the {goal} claim.",
    )


def check_a5(ctx):
    goal = ctx.claim["goal"]
    probes = [
        _paired_inputs(ctx),
        make_probe(
            "paired_interval",
            "advancement",
            "NOT_TESTED",
            reason=f"paired bootstrap interval {NOT_IMPLEMENTED}",
            action="The stationary bootstrap interval arrives with the evidence release.",
        ),
    ]
    gi = _goal_inputs(ctx)
    if gi is not None:
        probes.append(gi)
    probes.append(
        make_probe(
            "goal_measure",
            "advancement",
            "NOT_TESTED",
            reason=f"goal measure for {goal} {NOT_IMPLEMENTED}",
        )
    )
    return probes
