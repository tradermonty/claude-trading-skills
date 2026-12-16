"""Check evaluators A6-A10 and the goal/scope applicability table."""

from __future__ import annotations

import math

from auditor_probe import NOT_IMPLEMENTED, B, make_probe
from auditor_series import compound, mean, product, window_returns

GOAL_A9_ADVANCEMENT = ("hedge", "rebound", "risk_control")
A10_GOALS = ("hedge", "diversifier")


def a10_not_applicable(ctx):
    claim = ctx.claim
    if claim["claim_scope"] == "portfolio" or claim["goal"] in A10_GOALS:
        return None
    return "standalone research claim; portfolio contribution out of scope"


# ---------------------------------------------------------------------------
# A6 How much was searched?
# ---------------------------------------------------------------------------


def check_a6(ctx):
    ledger = ctx.ids_with_role("trial_ledger")
    cls = "testability" if ctx.claim["selection_adjusted"] else "advancement"
    min_dsr = ctx.claim["decision_criteria"]["min_dsr"]
    probes = [
        ctx.pending(
            "A6",
            "trial_count",
            cls,
            ids=ledger,
            label="trial ledger",
            needs="trial_ledger",
            absent="trial ledger",
        ),
        ctx.pending(
            "A6",
            "holdout_reuse",
            "advancement",
            ids=ledger,
            label="trial ledger",
            needs="trial_ledger",
            absent="trial ledger with holdout history",
        ),
        ctx.pending(
            "A6",
            "deflated_sharpe",
            "advancement" if min_dsr is not None else "optional",
            ids=[],
            label="Deflated Sharpe",
            needs="trial_ledger",
            absent="complete trial ledger for Deflated Sharpe",
        ),
    ]
    return probes


# ---------------------------------------------------------------------------
# A7 / A8
# ---------------------------------------------------------------------------


def check_a7(ctx):
    sens = ctx.ids_with_role("sensitivity_evidence")
    ml_cls = "advancement" if ctx.claim["has_ml_component"] else "optional"
    return [
        ctx.pending(
            "A7",
            "sensitivity_variants",
            "advancement",
            ids=sens,
            label="sensitivity evidence",
            needs="sensitivity_evidence",
            absent="sensitivity evidence",
        ),
        make_probe(
            "concentration",
            "advancement",
            "NOT_TESTED",
            reason=f"concentration of paired excess {NOT_IMPLEMENTED}",
        ),
        ctx.pending(
            "A7",
            "ml_ablation",
            ml_cls,
            ids=sens,
            label="sensitivity evidence",
            needs="sensitivity_evidence",
            absent="ablation evidence",
        ),
        make_probe(
            "residual_sensitivity",
            "info",
            "NOT_TESTED",
            reason=f"residual-edge sensitivity echo {NOT_IMPLEMENTED}",
        ),
    ]


def check_a8(ctx):
    residual = [
        u["artifact_id"] for u in ctx.m["upstream_evidence"] if u["kind"] == "residual_edge_report"
    ]
    return [
        make_probe(
            "exposure_matched_control",
            "advancement",
            "NOT_TESTED",
            reason=f"comparison with an exposure-matched control {NOT_IMPLEMENTED}",
            needs="series_csv",
            action="Supply an exposure_matched_control series; the paired comparison arrives with the evidence release.",
        ),
        make_probe(
            "hindsight_controls",
            "info",
            "NOT_TESTED",
            reason=f"diagnostic comparison with hindsight controls {NOT_IMPLEMENTED}",
        ),
        ctx.pending(
            "A8",
            "factor_tilts",
            "optional",
            ids=residual,
            label="residual-edge report",
            needs="upstream_report",
            absent="residual-edge report",
            adapter=True,
        ),
    ]


# ---------------------------------------------------------------------------
# A9 When does it work?
# ---------------------------------------------------------------------------


def _predeclared(ctx, key):
    return bool(ctx.claim["provenance"].get(key, {}).get("fixed_before_testing"))


def stress_numbers(ctx, strat_v, other, windows, p):
    """Per-window cumulative returns, outside-window annualized difference, excess shares."""
    aligned = ctx.aligned(strat_v, other)
    if aligned is None:
        return None
    dates, rs, rc = aligned
    diffs = [a - b for a, b in zip(rs, rc)]
    total = math.fsum(diffs)
    rows, covered = [], set()
    for w in windows:
        idx = [i for i, d in enumerate(dates) if w["start"] <= d <= w["end"]]
        covered.update(idx)
        s_cum = compound([rs[i] for i in idx]) if idx else None
        c_cum = compound([rc[i] for i in idx]) if idx else None
        excess = math.fsum(diffs[i] for i in idx) if idx else 0.0
        rows.append(
            {
                "window": w["id"],
                "days": len(idx),
                "strategy_return": s_cum,
                "other_return": c_cum,
                "difference": None if s_cum is None else s_cum - c_cum,
                "share_of_total_excess": excess / total if total > 1e-12 and idx else None,
            }
        )
    out = [i for i in range(len(dates)) if i not in covered]
    outside = None
    if out:
        n = len(out)
        a = product([1.0 + rs[i] for i in out]) ** (p / n) - 1.0
        b = product([1.0 + rc[i] for i in out]) ** (p / n) - 1.0
        outside = a - b
    shares = [r["share_of_total_excess"] for r in rows if r["share_of_total_excess"] is not None]
    return {
        "windows": rows,
        "window_count": len(windows),
        "outside_annualized_difference": outside,
        "largest_window_share": max(shares) if shares else None,
    }


def check_a9(ctx):
    goal = ctx.claim["goal"]
    cls = ctx.cls("A9", "advancement" if goal in GOAL_A9_ADVANCEMENT else "optional")
    windows = ctx.m["stress_windows"]
    crit = "predeclared windows; no single window above the share limit of total excess"
    if not windows:
        return [
            make_probe(
                "stress_windows",
                cls,
                "NOT_TESTED",
                reason="no stress windows declared",
                needs="other",
                blockers="auto" if cls != "optional" else None,
                action="Declare stress windows before testing.",
            ),
            make_probe(
                "residual_regimes", "info", "NOT_TESTED", reason=f"regime echo {NOT_IMPLEMENTED}"
            ),
        ]
    nums = stress_numbers(ctx, ctx.strategy, ctx.comparator, windows, ctx.P)
    if nums is None:
        probe = make_probe(
            "stress_windows",
            cls,
            "NOT_TESTED",
            reason="strategy and comparator series not verified and aligned",
            criterion=crit,
            needs="series_csv",
            blockers="auto" if cls != "optional" else None,
        )
    else:
        limit = ctx.tol["single_window_share_max"]
        share = nums["largest_window_share"]
        retro = not _predeclared(ctx, "stress_windows")
        if share is not None and share > limit:
            status, why, code = "WARN", "single_crisis_dependence", "single_crisis_dependence"
        elif retro:
            status, why, code = (
                "WARN",
                "stress windows were not fixed before testing",
                "stress_windows_retrospective",
            )
        else:
            status, why, code = "PASS", "", ""
        probe = make_probe(
            "stress_windows",
            cls,
            status,
            "independently_calculated",
            observed=nums,
            criterion=crit + f" (limit {limit})",
            reason=why,
            blockers=[B(code, "HOLD", "", (), None, True)] if code else None,
            action="Check performance outside the largest stress window.",
        )
    return [
        probe,
        make_probe(
            "residual_regimes", "info", "NOT_TESTED", reason=f"regime echo {NOT_IMPLEMENTED}"
        ),
    ]


# ---------------------------------------------------------------------------
# A10 Does it improve the portfolio?
# ---------------------------------------------------------------------------


def portfolio_pair(ctx):
    base = next((s for s in ctx.series.values() if s.meta["role"] == "base_portfolio"), None)
    with_c = next(
        (s for s in ctx.series.values() if s.meta["role"] == "portfolio_with_candidate"), None
    )
    return base, with_c


def _identity_probe(ctx, base, with_c):
    crit = "base and with-candidate portfolios aligned with the same capital, currency, rebalance and cost model"
    if base is None or with_c is None:
        return make_probe(
            "funded_identity",
            "testability",
            "NOT_TESTED",
            reason="contribution unverified: base or with-candidate portfolio series missing",
            criterion=crit,
            needs="series_csv",
            action="Supply both the base portfolio and the portfolio with the candidate.",
        )
    if not base.usable or not with_c.usable:
        return make_probe(
            "funded_identity",
            "testability",
            "NOT_TESTED",
            reason="portfolio series not verified: "
            + (base.why_unusable() if not base.usable else with_c.why_unusable()),
            criterion=crit,
            needs="series_csv",
        )
    diffs = []
    if base.meta["currency"] != with_c.meta["currency"]:
        diffs.append("currency")
    for key in ("rebalance", "cost_model"):
        if base.meta[key] != with_c.meta[key]:
            diffs.append(key)
    if abs(base.window["nav0"] / with_c.window["nav0"] - 1.0) > 1e-9:
        diffs.append("initial_capital")
    ok, dates = ctx.pairs[(base.id, with_c.id)]
    if not ok:
        diffs.append("alignment")
    if diffs:
        return make_probe(
            "funded_identity",
            "testability",
            "FAIL",
            "independently_calculated",
            observed={"differences": diffs, "differing_dates": dates},
            criterion=crit,
            reason="portfolios differ in: " + ", ".join(diffs),
            blockers=[
                B(
                    "funded_identity_mismatch",
                    "INSUFFICIENT_EVIDENCE",
                    "portfolios are not like for like",
                    tuple(diffs),
                )
            ],
        )
    return make_probe(
        "funded_identity", "testability", "PASS", "independently_calculated", criterion=crit
    )


def _pearson(a, b):
    ma, mb = mean(a), mean(b)
    num = math.fsum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = math.sqrt(math.fsum((x - ma) ** 2 for x in a))
    db = math.sqrt(math.fsum((y - mb) ** 2 for y in b))
    return None if da == 0 or db == 0 else num / (da * db)


def _incremental_numbers(base, with_c, p):
    mb, mw = base.metrics, with_c.metrics
    a, b = window_returns(base.window), window_returns(with_c.window)
    if mb["cagr"] is not None and mw["cagr"] is not None:
        inc, unit = mw["cagr"] - mb["cagr"], "cagr"
    else:
        inc, unit = mw["annualized_return"] - mb["annualized_return"], "annualized_return"
    return {
        "incremental_return": inc,
        "incremental_return_measure": unit,
        "max_drawdown_change": mw["max_drawdown"] - mb["max_drawdown"],
        "base_recovery_date": mb["recovery_date"],
        "with_candidate_recovery_date": mw["recovery_date"],
        "return_correlation": _pearson(a, b),
    }


def check_a10(ctx):
    base, with_c = portfolio_pair(ctx)
    ident = _identity_probe(ctx, base, with_c)
    probes = [ident]
    ready = ident["status"] == "PASS"
    probes.append(
        make_probe(
            "incremental",
            "advancement",
            "NOT_TESTED",
            "independently_calculated" if ready else None,
            observed=_incremental_numbers(base, with_c, ctx.P) if ready else None,
            reason=f"bootstrap interval of the incremental return {NOT_IMPLEMENTED}; point estimates shown",
            action="The incremental interval arrives with the evidence release.",
        )
    )
    if ctx.claim["goal"] == "hedge":
        probes.append(_hedge_split(ctx, base, with_c, ready))
    return probes


def _hedge_split(ctx, base, with_c, ready):
    windows = ctx.m["stress_windows"]
    crit = "stress benefit inside predeclared windows and annualized normal-period drag outside"
    if not windows or not ready:
        return make_probe(
            "hedge_split",
            "testability",
            "NOT_TESTED",
            reason="stress windows or the funded portfolios are missing; hedge benefit unverified",
            criterion=crit,
            needs="series_csv",
            action="Declare stress windows and supply both portfolios.",
        )
    nums = stress_numbers(ctx, with_c, base, windows, ctx.P)
    if nums is None:
        return make_probe(
            "hedge_split",
            "testability",
            "NOT_TESTED",
            reason="portfolios not aligned",
            criterion=crit,
            needs="series_csv",
        )
    observed = {
        "window_benefit": [
            {"window": r["window"], "difference": r["difference"]} for r in nums["windows"]
        ],
        "normal_period_annualized_drag": nums["outside_annualized_difference"],
    }
    return make_probe(
        "hedge_split",
        "testability",
        "PASS",
        "independently_calculated",
        observed=observed,
        criterion=crit,
    )
