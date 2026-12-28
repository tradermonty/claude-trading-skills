"""Check evaluators A6-A10 and the goal/scope applicability table."""

from __future__ import annotations

import math

import auditor_checks_periods as periods
import auditor_checks_stats as cs
import auditor_checks_years as cy
from auditor_ctx import MIN_STRESS_DAYS
from auditor_probe import B, make_probe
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
    return [cs.trial_count_probe(ctx), cs.holdout_probe(ctx), cs.dsr_probe(ctx)]


# ---------------------------------------------------------------------------
# A7 / A8
# ---------------------------------------------------------------------------


def check_a7(ctx):
    probes = [
        cs.sensitivity_probe(ctx),
        cs.concentration_probe(ctx),
        cs.ablation_probe(ctx),
        cs.residual_sensitivity_probe(ctx),
    ]
    if "calendar_year" in ctx.m["leave_one_out"]:
        probes.append(cy.leave_one_year_out_probe(ctx))
    if "stress_window" in ctx.m["leave_one_out"]:
        probes.append(periods.stress_window_probe(ctx))
    if "top_episodes" in ctx.m["leave_one_out"]:
        probes.append(periods.top_episodes_probe(ctx))
    return probes


def check_a8(ctx):
    return [
        cs.control_probe(ctx),
        cs.hindsight_probe(ctx),
        cs.tilts_probe(ctx),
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
        "normal_days": len(out),
        "outside_annualized_difference": outside,
        "largest_window_share": max(shares) if shares else None,
    }


def stress_problem(nums):
    """Why the stress comparison cannot be made, or None when both samples are usable."""
    if nums is None:
        return None
    short = len([1 for r in nums["windows"] if r["days"] < MIN_STRESS_DAYS])
    if short:
        return (
            f"{short} of {nums['window_count']} stress windows have fewer than {MIN_STRESS_DAYS} "
            "observed sessions in the series"
        )
    if nums["normal_days"] < MIN_STRESS_DAYS or nums["outside_annualized_difference"] is None:
        return (
            f"fewer than {MIN_STRESS_DAYS} sessions fall outside the stress windows, "
            "so there is no normal-period sample"
        )
    return None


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
            cs.regimes_probe(ctx),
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
        problem = stress_problem(nums)
        if problem:
            floor = "INSUFFICIENT_EVIDENCE" if goal == "hedge" else "HOLD"
            return [
                make_probe(
                    "stress_windows",
                    cls,
                    "NOT_TESTED",
                    "independently_calculated",
                    observed=nums,
                    criterion=crit + f" (limit {limit}); each window and the normal period need "
                    f"at least {MIN_STRESS_DAYS} observed sessions",
                    reason=problem,
                    blockers=[B("stress_window_unobserved", floor, problem, (), None, True)],
                    needs="series_csv",
                    action="Declare stress windows that the series observes, with normal sessions left over.",
                ),
                cs.regimes_probe(ctx),
            ]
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
        cs.regimes_probe(ctx),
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
    crit = (
        "base and with-candidate portfolios aligned, with the same declared initial capital, currency, "
        "rebalance and cost model; each must be declared on both series, never inferred from NAV levels"
    )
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
    diffs, undeclared = [], []
    if base.meta["currency"] != with_c.meta["currency"]:
        diffs.append("currency")
    for key in ("rebalance", "cost_model", "initial_capital"):
        a, b = base.meta[key], with_c.meta[key]
        if a is None or b is None:
            undeclared.append(key)
        elif key == "initial_capital":
            if abs(a / b - 1.0) > 1e-9:
                diffs.append(key)
        elif a != b:
            diffs.append(key)
    ok, dates = ctx.pairs[(base.id, with_c.id)]
    if not ok:
        diffs.append("alignment")
    if not diffs and undeclared:
        return make_probe(
            "funded_identity",
            "testability",
            "NOT_TESTED",
            "independently_calculated",
            observed={"not_declared": undeclared},
            criterion=crit,
            reason="not declared on both portfolios: " + ", ".join(undeclared),
            needs="series_csv",
            action="Declare initial_capital, rebalance and cost_model on both portfolio series.",
        )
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


def _incremental_probe(ctx, base, with_c, ready):
    crit = (
        "incremental annualized return of the portfolio with the candidate over the base, "
        "stationary bootstrap as in A5, lower bound above the minimum worthwhile improvement"
    )
    if not ready:
        return make_probe(
            "incremental",
            "advancement",
            "NOT_TESTED",
            criterion=crit,
            reason="the funded base and with-candidate portfolios are not verified",
            needs="series_csv",
            action="Supply both portfolios with identical capital, currency, rebalance and costs.",
        )
    numbers = _incremental_numbers(base, with_c, ctx.P)
    rec = cs.incremental_interval(ctx, base, with_c)
    if rec is None:
        return make_probe(
            "incremental",
            "advancement",
            "NOT_TESTED",
            "independently_calculated",
            observed=numbers,
            criterion=crit,
            reason="fewer than 126 aligned return days; no interval was computed",
            needs="series_csv",
        )
    numbers.update(
        {
            "interval_metric": "annualized_return",
            "intervals": rec["result"]["lengths"],
            "base_block_length": rec["result"]["l0"],
            "outcome": rec["outcome"],
        }
    )
    if rec["outcome"] == "supported":
        return make_probe(
            "incremental",
            "advancement",
            "PASS",
            "independently_calculated",
            observed=numbers,
            criterion=crit,
        )
    why = {
        "ruled_out": "the incremental interval lies below the minimum worthwhile improvement",
        "inconclusive": "the incremental interval spans the minimum worthwhile improvement",
        "undefined": "the incremental statistic is undefined",
    }[rec["outcome"]]
    return make_probe(
        "incremental",
        "advancement",
        "WARN" if rec["outcome"] != "undefined" else "NOT_TESTED",
        "independently_calculated",
        observed=numbers,
        criterion=crit,
        reason=why,
        blockers=("incremental_not_established", "HOLD"),
        action="Show a portfolio-level improvement that survives resampling.",
    )


def check_a10(ctx):
    base, with_c = portfolio_pair(ctx)
    ident = _identity_probe(ctx, base, with_c)
    probes = [ident]
    ready = ident["status"] == "PASS"
    probes.append(_incremental_probe(ctx, base, with_c, ready))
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
    problem = stress_problem(nums)
    if problem:
        return make_probe(
            "hedge_split",
            "testability",
            "NOT_TESTED",
            "independently_calculated",
            observed={"stress_windows": nums["windows"], "normal_days": nums["normal_days"]},
            criterion=crit
            + f"; each window and the normal period need at least {MIN_STRESS_DAYS} sessions",
            reason=problem,
            blockers=[B("stress_window_unobserved", "INSUFFICIENT_EVIDENCE", problem)],
            needs="series_csv",
            action="Declare stress windows that the portfolios observe, with normal sessions left over.",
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
