"""Probes fed by imported evidence: A1 upstream and replay, A2 perturbation, A3 panel, A4 cost."""

from __future__ import annotations

import math

import auditor_stats as st
from auditor_probe import B, make_probe

PERTURB_CAP = 1e-6
DECLARED_BASIS = "declared and internally consistent; not independently verified"
MDD_TOLERANCE = 1e-4
UNTRUSTED = "from an upstream file, not trusted"


def _first(records):
    return records[0] if records else None


# ---------------------------------------------------------------------------
# A1 upstream assessment, consistency, context and replay
# ---------------------------------------------------------------------------


def _assessment_blockers(rec):
    out = []
    for reason in rec["data"]["reasons"]:
        if reason in ("small_sample", "profit_factor_overflow"):
            out.append(
                B(
                    f"upstream_not_evaluable:{reason}",
                    "INSUFFICIENT_EVIDENCE",
                    f"backtest-expert reports NOT_EVALUABLE reason {reason}",
                    (),
                    rec["id"],
                    True,
                )
            )
        else:
            out.append(
                B(
                    f"upstream_blocker:backtest-expert:{reason}",
                    "HOLD",
                    f"backtest-expert blocking reason {reason}",
                    (),
                    rec["id"],
                    True,
                )
            )
    return out


def assessment_probes(ctx):
    """upstream_assessment (optional, blockers always kept) and the score-only note."""
    recs = ctx.imports.of("backtest_expert_assessment")
    if not recs:
        return []
    blockers = [b for r in recs for b in _assessment_blockers(r)]
    observed = [
        {
            "decision": r["data"]["decision"],
            "blocking_reasons": list(r["data"]["reasons"]),
            "label": UNTRUSTED,
        }
        for r in recs
    ]
    status = "WARN" if blockers else "PASS"
    probe = make_probe(
        "upstream_assessment",
        "optional",
        status,
        "imported",
        observed=observed,
        criterion="backtest-expert decision and blocking reasons are preserved verbatim; "
        "NOT_EVALUABLE reasons block at INSUFFICIENT_EVIDENCE, the others at HOLD",
        reason="upstream assessment lists blocking reasons" if blockers else "",
        blockers=blockers or None,
        action="Resolve the upstream blocking reasons and rerun backtest-expert.",
    )
    note = make_probe(
        "upstream_score_only",
        "info",
        "PASS",
        "imported",
        reason="the upstream quality_score, verdict and any DEPLOY decision are scores, not "
        "approval; they never change this audit's status",
    )
    return [probe, note]


def _mdd_values(ctx):
    vals = []
    for rec in ctx.imports.of("backtest_expert_assessment") + ctx.imports.of("manifoldbt_run"):
        vals.append((rec["id"], rec["data"]["inputs"]["max_drawdown_pct"] / 100.0))
    return vals


def consistency_probe(ctx):
    vals = _mdd_values(ctx)
    s = ctx.strategy
    if not vals or s is None or not s.usable:
        return make_probe(
            "upstream_inputs_consistency",
            "optional",
            "NOT_TESTED",
            reason="no upstream assessment or run, or the strategy series is not verified",
            blockers=None,
        )
    mine = s.metrics["max_drawdown"]
    bad = [(i, v) for i, v in vals if abs(v - mine) > MDD_TOLERANCE]
    crit = f"upstream inputs.max_drawdown_pct / 100 equals the recomputed max drawdown within {MDD_TOLERANCE}"
    if not bad:
        return make_probe(
            "upstream_inputs_consistency",
            "optional",
            "PASS",
            "independently_calculated",
            observed={"recomputed_max_drawdown": mine, "upstream_values": len(vals)},
            criterion=crit,
        )
    return make_probe(
        "upstream_inputs_consistency",
        "optional",
        "WARN",
        "independently_calculated",
        observed={"recomputed_max_drawdown": mine, "upstream": [v for _, v in bad][:5]},
        criterion=crit,
        reason="upstream max drawdown differs from the recomputed value",
        blockers=[
            B(
                "upstream_binding_doubt",
                "INSUFFICIENT_EVIDENCE",
                "the upstream max drawdown does not match this strategy series",
                (),
                bad[0][0],
                True,
            )
        ],
        action="Confirm the upstream file was produced from this run and series.",
    )


def _context_findings(ctx):
    obs, blockers = [], []
    for rec in ctx.imports.of("edge_strategy_review"):
        d = rec["data"]
        obs.append(
            {"kind": "edge_strategy_review", "verdict": d["verdict"], "decision": d["decision"]}
        )
        if d["verdict"] != "PASS" or d["decision"] != "ready_for_backtest":
            blockers.append(
                B(
                    "upstream_design_review_not_passed",
                    "HOLD",
                    "the design review did not pass or did not reach ready_for_backtest",
                    (),
                    rec["id"],
                    True,
                )
            )
    for rec in ctx.imports.of("quant_research_plan"):
        d = rec["data"]
        obs.append(
            {
                "kind": "quant_research_plan",
                "readiness": d["readiness"],
                "evidence_status": d["evidence_status"],
                "history_complete": d["history_complete"],
            }
        )
    return obs, blockers


def context_probe(ctx):
    obs, blockers = _context_findings(ctx)
    if not obs:
        return make_probe(
            "upstream_context",
            "optional",
            "NOT_TESTED",
            reason="no design review or research plan supplied",
            blockers=None,
        )
    return make_probe(
        "upstream_context",
        "optional",
        "WARN" if blockers else "PASS",
        "imported",
        observed=obs,
        criterion="a design review is context only: ready_for_backtest qualifies the draft for "
        "testing and satisfies no A-check",
        reason="the design review did not pass" if blockers else "",
        blockers=blockers or None,
        action="Resolve the design review findings.",
    )


def _replay_status(rec, tol):
    """(status, code, floor, reason, observed) for one replay record."""
    data, got = rec["data"], rec.get("recomputed")
    kind = data["replay_kind"]
    if got is None:
        return "NOT_TESTED", None, None, rec["unverifiable"], None
    obs = {
        "replay_kind": kind,
        "max_nav_rel_diff": got["max_rel"],
        "first_divergence_date": (
            got["first_divergence"].isoformat() if got["first_divergence"] else None
        ),
        "final_cumulative_diff": got["final_cumulative_diff"],
    }
    if kind == "same_code_replay":
        if got["max_rel"] > 1e-9:
            return (
                "FAIL",
                "replay_divergence_same_code",
                "INVALID_BACKTEST",
                "same code and data disagree with the frozen run",
                obs,
            )
        return "PASS", None, None, "", obs
    return _independent_status(got, obs, tol)


def _independent_status(got, obs, tol):
    inside = got["max_rel"] <= 1e-4 and got["final_cumulative_diff"] <= tol["metric_abs"]
    if inside:
        return "PASS", None, None, "", obs
    if got["final_cumulative_diff"] <= tol["material_abs_pct"]:
        return (
            "WARN",
            "independent_replay_differs",
            "HOLD",
            "independent replay differs beyond tolerance",
            obs,
        )
    return (
        "FAIL",
        "independent_replay_disagrees",
        "INSUFFICIENT_EVIDENCE",
        "independent replay disagrees beyond materiality",
        obs,
    )


def replay_probe(ctx):
    recs = ctx.imports.replay
    cls = "advancement" if ctx.requested_mode == "full_audit" else "optional"
    cls = ctx.cls("A1", cls)
    if not recs:
        return make_probe(
            "replay_divergence",
            cls,
            "NOT_TESTED",
            reason="no replay evidence supplied",
            needs="replay_evidence",
            action="Supply replay evidence and the replayed series.",
        )
    results, blockers, observed = [], [], []
    for rec in recs:
        status, code, floor, why, obs = _replay_status(rec, ctx.tol)
        results.append((status, why))
        observed.append(obs if obs else {"unverifiable": why})
        if code:
            blockers.append(B(code, floor, why, (), rec["id"], True))
        if rec.get("claim_mismatch"):
            results.append(("WARN", "producer claim differs from the recomputation"))
            blockers.append(
                B(
                    "replay_claim_mismatch",
                    "INSUFFICIENT_EVIDENCE",
                    "the replay producer's claimed divergence differs from the auditor's recomputation",
                    (),
                    rec["id"],
                    True,
                )
            )
    worst = max((s for s, _ in results), key=lambda s: st_rank(s))
    why = next((w for s, w in results if s == worst and w), "")
    return make_probe(
        "replay_divergence",
        cls,
        worst,
        "replayed",
        observed=observed,
        criterion="same_code_replay nav_rel <= 1e-9; independent_implementation daily nav_rel <= "
        "1e-4 and the final cumulative return within metric_abs, WARN up to material_abs_pct, "
        "else FAIL; only a same_code_replay divergence is INVALID_BACKTEST",
        reason=why,
        blockers=blockers or "auto",
        needs="replay_evidence",
        action="Investigate the first divergence date of the replay.",
    )


STATUS_ORDER = ("PASS", "WARN", "NOT_TESTED", "FAIL")


def st_rank(status):
    return STATUS_ORDER.index(status)


# ---------------------------------------------------------------------------
# A2 declared clock cross-check, perturbation
# ---------------------------------------------------------------------------


def run_delay_finding(ctx):
    """('contradiction'|'same_bar'|None, signal_delay) from verified manifoldbt runs."""
    lag = ctx.claim["trading_clock"]["execution_lag_sessions"]
    for rec in ctx.imports.of("manifoldbt_run"):
        delay = rec["data"]["signal_delay"]
        if delay != lag:
            return "contradiction", delay
        if delay == 0:
            return "same_bar", delay
    return None, None


def _perturb_status(rec):
    d = rec["data"]
    counts = d["result"]["counts"]
    tol = d["tolerance"]
    if any(counts.values()):
        first = d["result"]["first_changed_date"]
        return (
            "FAIL",
            "future_information_changed_decisions",
            "INVALID_BACKTEST",
            ("decisions, weights or NAV changed when only future rows changed"),
            (first.isoformat() if first else "",),
        )
    if tol["weight_abs"] > PERTURB_CAP or tol["nav_rel"] > PERTURB_CAP:
        return (
            "WARN",
            "perturbation_tolerance_too_loose",
            "HOLD",
            (
                f"the producer tolerance exceeds the auditor cap of {PERTURB_CAP:g}; a real change could be hidden"
            ),
            (),
        )
    return "PASS", None, None, "", ()


def perturbation_probe(ctx):
    recs = ctx.imports.perturbation
    if not recs:
        return make_probe(
            "future_perturbation",
            "advancement",
            "NOT_TESTED",
            reason="no perturbation evidence supplied",
            needs="perturbation_evidence",
            action="Supply perturbation evidence: rerun with only future rows changed.",
        )
    worst, why, blockers, observed, tested, untested = "PASS", "", [], [], set(), set()
    for rec in recs:
        status, code, floor, reason, affected = _perturb_status(rec)
        d = rec["data"]
        observed.append(
            {
                "execution_kind": d["execution_kind"],
                "method": d["method"],
                "changed_counts": d["result"]["counts"],
                "tolerance": d["tolerance"],
            }
        )
        tested.update(d["perturbed_inputs"])
        untested.update(d["untested_inputs"])
        if code:
            blockers.append(B(code, floor, reason, affected, rec["id"], True))
        if st_rank(status) > st_rank(worst):
            worst, why = status, reason
    scope = {"tested_inputs": sorted(tested), "untested_inputs": sorted(untested)}
    return make_probe(
        "future_perturbation",
        "advancement",
        worst,
        "imported",
        observed=observed,
        criterion=f"no decision, weight or NAV changes inside the comparison window; producer "
        f"tolerance at most {PERTURB_CAP:g} for weight_abs and nav_rel",
        reason=why,
        scope=scope,
        blockers=blockers or "auto",
        needs="perturbation_evidence",
        action="Remove the dependence on future rows and rerun.",
    )


def coverage_probe(ctx):
    recs = ctx.imports.perturbation
    inputs = ctx.claim["decision_inputs"]
    if not recs:
        return make_probe(
            "perturbation_coverage",
            "advancement",
            "NOT_TESTED",
            reason="no perturbation evidence supplied",
            needs="perturbation_evidence",
        )
    tested = {i for r in recs for i in r["data"]["perturbed_inputs"]}
    missing = sorted(set(inputs) - tested)
    crit = "every claim.decision_inputs entry is among the perturbed inputs"
    if not inputs:
        return make_probe(
            "perturbation_coverage",
            "advancement",
            "WARN",
            "imported",
            criterion=crit,
            reason="no decision_inputs are declared, so coverage cannot be judged",
            blockers=("perturbation_inputs_undeclared", "HOLD"),
            action="Declare claim.decision_inputs.",
        )
    if missing:
        return make_probe(
            "perturbation_coverage",
            "advancement",
            "WARN",
            "imported",
            observed={"untested_inputs": missing},
            criterion=crit,
            reason="decision inputs not covered by the perturbation: " + ", ".join(missing[:10]),
            blockers=B("perturbation_inputs_untested", "HOLD", "", tuple(missing[:20])),
            action="Perturb every decision input.",
        )
    return make_probe(
        "perturbation_coverage",
        "advancement",
        "PASS",
        "imported",
        observed={"tested_inputs": sorted(tested)},
        criterion=crit,
    )


# ---------------------------------------------------------------------------
# A3 research panel
# ---------------------------------------------------------------------------


def _panel_flag_blockers(ctx, rec, flag):
    ent_flags = rec["entry"]["accepted_gate_flags"]
    prov = ctx.claim["provenance"].get("accepted_gate_flags", {})
    accepted = flag in ent_flags and bool(prov.get("fixed_before_testing"))
    return accepted, B(
        f"unapproved_gate_flag:{flag}",
        "HOLD",
        f"the research panel carries {flag} and no predeclared accepted_gate_flags opt-in covers it",
        (),
        rec["id"],
        True,
    )


def panel_flag_probes(ctx, flag):
    """Conditional probe for one gate flag; empty when no panel carries it."""
    out = []
    for rec in ctx.imports.of("research_panel_check"):
        if rec["quarantined"] or flag not in rec["data"]["gate_flags"]:
            continue
        ok, blocker = _panel_flag_blockers(ctx, rec, flag)
        pid = f"panel_flag_{flag}"
        if ok:
            out.append(
                make_probe(
                    pid,
                    "info",
                    "PASS",
                    "imported",
                    reason=f"{flag} was accepted by a predeclared opt-in",
                )
            )
        else:
            out.append(
                make_probe(
                    pid,
                    "advancement",
                    "WARN",
                    "imported",
                    criterion="a gate flag needs a predeclared accepted_gate_flags opt-in",
                    reason=f"{flag} is set and not approved",
                    blockers=blocker,
                    action="Resolve the flag or predeclare an opt-in before testing.",
                )
            )
    return out


def _panel_probe_for(ctx, rec):
    """(status, reason, blockers, observed) for one panel record."""
    d = rec["data"]
    obs = {
        "status": d["status"],
        "check_hash": d["check_hash"],
        "input_hash": d["input_hash"],
        "identity": rec["identity"],
        "label": UNTRUSTED,
    }
    if rec["quarantined"]:
        extra = [B(c, f, m, (), rec["id"], True) for c, f, m in rec["extra"]]
        return "NOT_TESTED", "the research panel report was quarantined", extra, obs
    if d["status"] == "INSUFFICIENT_DATA":
        obs["blocking_reasons"] = d["blocking_reasons"]
        return (
            "FAIL",
            "the research panel check is INSUFFICIENT_DATA",
            [
                B(
                    "panel_insufficient_data",
                    "INSUFFICIENT_EVIDENCE",
                    "research panel check failed",
                    (),
                    rec["id"],
                    True,
                )
            ],
            obs,
        )
    if rec["identity"] == "unpinned":
        return (
            "NOT_TESTED",
            "panel_identity_unpinned: no pin or panel files bind this report",
            [
                B(
                    "panel_identity_unpinned",
                    "HOLD",
                    "pin expected.check_hash or supply the panel files",
                    (),
                    rec["id"],
                    True,
                )
            ],
            obs,
        )
    if d["skipped"]:
        obs["checks_skipped"] = [s["check"] for s in d["skipped"]]
        return (
            "WARN",
            "the checker skipped some checks",
            [
                B(
                    "panel_checks_skipped",
                    "HOLD",
                    "the research panel check skipped checks",
                    (),
                    rec["id"],
                    True,
                )
            ],
            obs,
        )
    return "PASS", "", [], obs


def panel_probe(ctx):
    recs = ctx.imports.of("research_panel_check")
    if not recs:
        return make_probe(
            "panel_check",
            "advancement",
            "NOT_TESTED",
            reason="no research panel check supplied",
            needs="upstream_report",
            action="Run data-quality-checker check_research_panel.py and add its JSON report.",
        )
    results = [(_panel_probe_for(ctx, r)) for r in recs]
    worst = max((r[0] for r in results), key=st_rank)
    blockers = [b for r in results for b in r[2]]
    why = next((r[1] for r in results if r[0] == worst and r[1]), "")
    return make_probe(
        "panel_check",
        "advancement",
        worst,
        "imported",
        observed=[r[3] for r in results],
        criterion="schema, checker_version 1.2.0 and check_hash recomputed; identity pinned; period "
        "and universe match the claim; WARN with only warning findings counts as PASS with notes",
        reason=why,
        blockers=blockers or "auto",
        needs="upstream_report",
        action="Pin the panel report and resolve its blocking reasons.",
    )


def panel_note_probes(ctx):
    """Info probes: provider limits and warning findings."""
    recs = [r for r in ctx.imports.of("research_panel_check") if not r["quarantined"]]
    notes = []
    for rec in recs:
        for f in rec["data"]["findings"]:
            if f["severity"] == "warning":
                notes.append(f"{f['code']}: {f['message']} (count {f['count']})")
    out = []
    if notes:
        out.append(
            make_probe(
                "panel_warnings",
                "info",
                "PASS",
                "imported",
                reason="research panel warnings (" + UNTRUSTED + "): " + "; ".join(notes[:10]),
            )
        )
    return out


def provider_limits_probe(ctx):
    recs = [r for r in ctx.imports.of("research_panel_check") if not r["quarantined"]]
    if recs:
        items = [x for r in recs for x in r["data"]["not_checked"]]
        why = "provider data accuracy is not verified: " + "; ".join(items[:10])
        return make_probe("provider_limits", "info", "PASS", "imported", reason=why)
    return make_probe(
        "provider_limits",
        "info",
        "NOT_TESTED",
        reason="provider data accuracy is not verified by this auditor",
    )


# ---------------------------------------------------------------------------
# A4 cost stress
# ---------------------------------------------------------------------------


def _turnover(sr):
    t = sr.window.get("turnover") if sr is not None and sr.window else None
    if not t or any(x is None or not math.isfinite(x) or x < 0 for x in t):
        return None
    return t


def cost_probe(ctx):
    s, c = ctx.strategy, ctx.comparator
    aligned = ctx.aligned(s, c)
    minimum = ctx.tol["cost_stress_min_bps"]
    crit = (
        "break-even extra one-way cost c* (bps per unit turnover) where the primary improvement "
        f"reaches zero, bisection on [0, 1000] bps, 40 iterations; PASS if c* >= {minimum:g} bps"
    )
    if aligned is None:
        return make_probe(
            "cost_stress",
            "advancement",
            "NOT_TESTED",
            criterion=crit,
            reason="strategy and comparator series are not verified and aligned",
            needs="series_csv",
            action="Supply verified, aligned strategy and comparator series.",
        )
    ts, tc = _turnover(s), _turnover(c)
    if ts is None or tc is None:
        return make_probe(
            "cost_stress",
            "advancement",
            "NOT_TESTED",
            criterion=crit,
            reason="a non-negative turnover column is needed on both the strategy and the comparator",
            needs="series_csv",
            action="Add a turnover column to the strategy and comparator CSVs.",
        )
    _, rs, rc = aligned
    metric, direction = (
        ctx.claim["primary_metric"]["name"],
        ctx.claim["primary_metric"]["direction"],
    )
    c_star, note = st.breakeven_cost(rs, rc, ts, tc, metric, direction, ctx.P)
    if c_star is None:
        return make_probe(
            "cost_stress",
            "advancement",
            "NOT_TESTED",
            criterion=crit,
            observed={"note": note},
            reason=note,
            needs="series_csv",
            action="Check the turnover column: the cost drives a period return to -100% or below.",
        )
    shown = None if math.isinf(c_star) else c_star
    obs = {"break_even_bps": shown, "note": note, "minimum_bps": minimum}
    if math.isinf(c_star):
        obs["break_even"] = "not reached within 1000 bps"
    if c_star >= minimum:
        return make_probe(
            "cost_stress",
            "advancement",
            "PASS",
            "independently_calculated",
            observed=obs,
            criterion=crit,
        )
    return make_probe(
        "cost_stress",
        "advancement",
        "WARN",
        "independently_calculated",
        observed=obs,
        criterion=crit,
        reason=f"the improvement disappears at {c_star:.3g} bps of extra cost, below {minimum:g} bps",
        blockers=("cost_stress_fragile", "HOLD"),
        action="Reduce turnover or show the edge survives higher costs.",
    )
