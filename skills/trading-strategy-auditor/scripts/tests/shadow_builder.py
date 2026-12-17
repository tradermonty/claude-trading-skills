"""A synthetic run whose evidence is complete enough to reach SHADOW_REVIEW_CANDIDATE.

Every ingredient can be switched off so tests can show which one gates the disposition.
"""

from __future__ import annotations

import math
import random

import auditor_stats as st
import evidence_builder as eb
import fixture_builder as fb

P = 252


def _normal(rng, mu, sigma):
    """Approximately normal draw built only from rng.random(), + and *.

    random.gauss calls libm log/cos, whose last bit differs across platforms, so
    the committed example inputs would not regenerate byte-identically on CI.
    """
    return mu + sigma * (math.fsum(rng.random() for _ in range(12)) - 6.0)


def _nav(returns, start=100.0):
    navs, nav = [start], start
    for r in returns:
        nav = nav * (1.0 + r)
        navs.append(nav)
    return navs


def _mdd(navs):
    peak, worst = navs[0], 0.0
    for n in navs:
        peak = max(peak, n)
        worst = max(worst, 1.0 - n / peak)
    return worst


def make_returns(seed=3, edge=0.0006, noise=0.002, n=None):
    dates = fb.weekdays()
    n = len(dates) - 1 if n is None else n
    rng = random.Random(seed)
    bench = [_normal(rng, 0.0003, 0.008) for _ in range(n)]
    strategy_r = [b + edge + _normal(rng, 0.0, noise) for b in bench]
    control = [0.9 * b for b in bench]
    return dates, strategy_r, bench, control


def shadow_case(
    root,
    *,
    mode="standard_audit",
    edge=0.0006,
    seed=3,
    ledger=True,
    perturbation=True,
    sensitivity=True,
    control=True,
    turnover=True,
    upstream=True,
    window=True,
    full=False,
    claim_over=None,
):
    dates, rs, rb, rctl = make_returns(seed, edge)
    claim = fb.base_claim()
    if claim_over:
        claim.update(claim_over)
    claim["provenance"]["sensitivity_grid"] = {"fixed_before_testing": True}
    case = fb.Case(root, claim, "full_audit" if full else mode)
    case.manifest["claim"]["decision_criteria"]["resamples"] = 500
    s_nav, b_nav, c_nav = _nav(rs), _nav(rb), _nav(rctl)
    n = len(rs)
    t_strat = [0.05] * (n + 1) if turnover else None
    t_zero = [0.0] * (n + 1) if turnover else None
    case.add_series("strategy", "strategy", dates, s_nav, turnover=t_strat)
    case.add_series("benchmark", "benchmark", dates, b_nav, turnover=t_zero)
    if control:
        case.add_series(
            "control",
            "exposure_matched_control",
            dates,
            c_nav,
            turnover=t_zero,
            fitted_with_hindsight=False,
        )
    if window:
        case.manifest["stress_windows"] = [
            {"id": "w1", "start": "2024-03-01", "end": "2024-03-29", "label": "synthetic stress"}
        ]
    point = st.improvement(rs, rb, "annualized_return", "higher_is_better", P)
    if ledger:
        case.add_file("ledger", "trial_ledger", "ledger.json", eb.dumps(eb.ledger_doc()))
        case.manifest["trial_history"] = {"artifact_id": "ledger"}
    if perturbation:
        case.add_file("per", "perturbation_evidence", "per.json", eb.dumps(eb.perturbation_doc()))
    if sensitivity:
        case.add_file(
            "sen", "sensitivity_evidence", "sen.json", eb.dumps(eb.sensitivity_doc(base=point))
        )
    if upstream:
        _add_upstream(case, dates, s_nav, n)
    if full:
        _add_full(case, dates, s_nav)
    return case


def _entry(art_id, kind, expected=None):
    return {
        "artifact_id": art_id,
        "kind": kind,
        "expected": expected or {},
        "accepted_gate_flags": [],
    }


def _add_upstream(case, dates, s_nav, n):
    be = eb.backtest_expert_doc("REFINE", (), mdd_pct=_mdd(s_nav) * 100.0)
    case.add_file("be", "upstream_report", "be.json", eb.dumps(be))
    res = eb.residual_doc(start=dates[1].isoformat(), end=dates[-1].isoformat(), n=n)
    case.add_file("res", "upstream_report", "res.json", eb.dumps(res))
    case.manifest["upstream_evidence"] = [
        _entry("be", "backtest_expert_assessment"),
        _entry("res", "residual_edge_report"),
    ]


def _add_full(case, dates, s_nav):
    case.add_series("replayed", "replayed_strategy", dates, list(s_nav))
    case.add_file("rep", "replay_evidence", "rep.json", eb.dumps(eb.replay_doc()))
    case.add_file("rules", "frozen_rules", "rules.txt", "rule text\n")
    case.add_file("code", "code_snapshot", "code.txt", "code text\n")
    case.add_file("env", "environment_record", "env.txt", "python 3.12\n")
    case.add_file("dat", "other", "dat.txt", "data note\n")
    case.manifest["full_audit_evidence"] = {
        "frozen_rules_artifact": "rules",
        "code_artifact": "code",
        "code_ref": None,
        "environment_artifact": "env",
        "data_artifacts": ["dat"],
        "seeds": [7],
        "replay": ["rep"],
        "perturbation": ["per"],
        "sensitivity": ["sen"],
    }


def timing_case(root, seed=21):
    """Issue illustration: a timing model against full equity and a 70% exposure control.

    The benchmark is full equity with a deep drawdown, the control holds 70% of it, and the
    strategy holds slightly less than 70% through the stress block. The strategy beats the
    benchmark by a wide margin but barely differs from the control.
    """
    dates = fb.weekdays()
    n = len(dates) - 1
    rng = random.Random(seed)
    crash = range(100, 135)
    bench = [_normal(rng, 0.0006, 0.007) - (0.008 if i in crash else 0.0) for i in range(n)]
    control = [0.7 * b for b in bench]
    strategy_r = [(0.62 if i in crash else 0.7) * b for i, b in enumerate(bench)]
    claim = fb.base_claim(
        primary_metric={"name": "max_drawdown", "direction": "lower_is_better"},
        comparator_series_id="benchmark",
    )
    case = fb.Case(root, claim, "standard_audit")
    case.manifest["claim"]["decision_criteria"]["resamples"] = 500
    for sid, role, rets, extra in (
        ("strategy", "strategy", strategy_r, {}),
        ("benchmark", "benchmark", bench, {}),
        ("control", "exposure_matched_control", control, {"fitted_with_hindsight": False}),
    ):
        case.add_series(sid, role, dates, _nav(rets), **extra)
    return case
