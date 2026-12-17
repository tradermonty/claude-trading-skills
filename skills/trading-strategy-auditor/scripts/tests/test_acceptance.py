"""Acceptance rows from issue #1066 that this version can satisfy (rows 1, 2, 7 part, 8)."""

import evidence_builder as eb
import fixture_builder as fb
import pytest

CONV = {
    "total_return": {"basis": "nav_end_over_anchor", "period": "claim_period"},
    "cagr": {"day_count": "act_365_25", "period": "claim_period"},
    "max_drawdown": {"basis": "nav_peak_to_trough", "peak_includes_anchor": True},
}
FILLS_HEADER = "date,symbol,side,quantity,price,fees,decision_date\n"
THREE_ROUND_TRIPS = FILLS_HEADER + "".join(
    f"{buy},ABC,buy,10,100,1.5,{dbuy}\n{sell},ABC,sell,10,101,1.5,{dsell}\n"
    for buy, dbuy, sell, dsell in (
        ("2024-01-03", "2024-01-02", "2024-01-05", "2024-01-04"),
        ("2024-01-08", "2024-01-05", "2024-01-10", "2024-01-09"),
        ("2024-01-11", "2024-01-10", "2024-01-16", "2024-01-12"),
    )
)


def _run(case, tmp_path, name="out"):
    code, report, out = fb.run_cli(case.write(), tmp_path / name)
    assert code == 0
    return report, out


def _recomputed(tmp_path):
    case = fb.standard_case(tmp_path / "probe")
    report, _ = _run(case, tmp_path, "probe-out")
    return fb.probe_of(report, "A1", "metrics_recomputed")["observed"]


# ---------------------------------------------------------------------------
# Row 1: screenshot only
# ---------------------------------------------------------------------------


def _screenshot_case(tmp_path):
    claim = fb.base_claim()
    claim["reported_metrics"] = [
        {
            "metric": "cagr",
            "value": 0.85,
            "decimals": 2,
            "source_artifact": "shot",
            "convention": None,
        }
    ]
    case = fb.Case(tmp_path / "shot", claim, mode="quick_review")
    case.manifest["calendar"] = None
    case.add_file("shot", "screenshot", "result.png", b"\x89PNG not really an image")
    return case


def test_screenshot_only_insufficient_evidence(tmp_path):
    report, _ = _run(_screenshot_case(tmp_path), tmp_path)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert report["achieved_mode"] == "quick_review"
    assert "quick_review_only" in fb.blocker_codes(report)
    assert report["trade_authorization"] == "NOT_AUTHORIZED"
    assert report["artifacts"][0]["status"] == "hash_checked_unprocessed"


def test_screenshot_only_lists_exact_missing_files(tmp_path):
    report, _ = _run(_screenshot_case(tmp_path), tmp_path)
    testability = [
        (m["check_id"], m["probe_id"], m["artifact_role"])
        for m in report["missing_evidence"]
        if m["class"] == "testability"
    ]
    assert testability == [
        ("A1", "calendar_declared", "calendar_csv"),
        ("A1", "metrics_recomputed", "series_csv"),
        ("A1", "reported_vs_recomputed", "series_csv"),
        ("A1", "strategy_series_verified", "series_csv"),
        ("A5", "paired_inputs", "series_csv"),
    ]
    advancement = {
        (m["check_id"], m["probe_id"])
        for m in report["missing_evidence"]
        if m["class"] == "advancement"
    }
    assert ("A2", "future_perturbation") in advancement and (
        "A8",
        "exposure_matched_control",
    ) in advancement


# ---------------------------------------------------------------------------
# Row 2: known path, fills, duplicates, gaps, mismatched runs
# ---------------------------------------------------------------------------


def test_known_nav_path_through_cli(tmp_path):
    claim = fb.base_claim(period={"start": "2024-01-01", "end": "2024-01-04"})
    case = fb.Case(tmp_path / "known", claim)
    dates = [fb.date(2024, 1, d) for d in (1, 2, 3, 4)]
    case.add_series("strategy", "strategy", dates, [100.0, 120.0, 90.0, 108.0])
    case.add_series("benchmark", "benchmark", dates, [100.0, 101.0, 102.0, 103.0])
    report, _ = _run(case, tmp_path)
    obs = fb.probe_of(report, "A1", "metrics_recomputed")["observed"]
    assert obs["max_drawdown"] == pytest.approx(0.25, abs=1e-12)
    assert obs["total_return"] == pytest.approx(0.08, abs=1e-12)
    assert obs["peak_date"] == "2024-01-02" and obs["trough_date"] == "2024-01-03"
    assert obs["cagr"] is None
    # three return days are below the 126-day minimum, so the comparison is untestable
    assert fb.probe_of(report, "A5", "paired_inputs")["status"] == "NOT_TESTED"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_missing_fills_leaves_reconciliation_not_tested(tmp_path):
    claim = fb.base_claim(
        reported_metrics=[
            {
                "metric": "trade_count",
                "value": 40,
                "decimals": None,
                "source_artifact": None,
                "convention": {"unit": "round_trips"},
            }
        ]
    )
    case = fb.standard_case(tmp_path / "c", claim_over=claim)
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    assert probe["status"] == "NOT_TESTED" and probe["class"] == "advancement"
    blocker = next(b for b in report["blocking_reasons"] if b["probe_id"] == "trade_reconciliation")
    assert blocker["floor"] == "HOLD"
    assert report["disposition"] == "HOLD"


def test_no_fills_no_trade_claim_not_blocking(tmp_path):
    report, _ = _run(fb.standard_case(tmp_path / "c"), tmp_path)
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    assert probe["status"] == "NOT_TESTED" and probe["class"] == "optional"
    assert not [b for b in report["blocking_reasons"] if b["probe_id"] == "trade_reconciliation"]


def test_fills_without_reported_counts_derived(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    case.add_file("fills", "fills_csv", "fills.csv", THREE_ROUND_TRIPS)
    case.manifest["fills"] = {"artifact_id": "fills"}
    report, out = _run(case, tmp_path)
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    assert probe["status"] == "PASS" and probe["evidence_origin"] == "independently_calculated"
    assert probe["observed"]["round_trips"] == 3 and probe["observed"]["fills"] == 6
    assert probe["observed"]["total_fees"] == pytest.approx(9.0)
    assert fb.probe_of(report, "A4", "fills_sanity")["status"] == "PASS"
    assert "ABC" not in (out / "audit.json").read_text()


def _fills_case(tmp_path, reported, source="fills"):
    claim = fb.base_claim(reported_metrics=reported)
    case = fb.standard_case(tmp_path / "c", claim_over=claim)
    case.add_file("fills", "fills_csv", "fills.csv", THREE_ROUND_TRIPS)
    case.manifest["fills"] = {"artifact_id": "fills"}
    return case


def test_trade_count_round_trips_vs_fills(tmp_path):
    ok = [
        {
            "metric": "trade_count",
            "value": 3,
            "decimals": None,
            "source_artifact": "fills",
            "convention": {"unit": "round_trips"},
        }
    ]
    report, _ = _run(_fills_case(tmp_path, ok), tmp_path)
    assert fb.probe_of(report, "A4", "trade_reconciliation")["status"] == "PASS"
    as_fills = [dict(ok[0], value=6, convention={"unit": "fills"})]
    report, _ = _run(_fills_case(tmp_path / "b", as_fills), tmp_path, "out-b")
    assert fb.probe_of(report, "A4", "trade_reconciliation")["status"] == "PASS"


def test_trade_count_material_bound_contradiction_is_invalid(tmp_path):
    bad = [
        {
            "metric": "trade_count",
            "value": 9,
            "decimals": None,
            "source_artifact": "fills",
            "convention": {"unit": "round_trips"},
        }
    ]
    report, _ = _run(_fills_case(tmp_path, bad), tmp_path)
    assert report["disposition"] == "INVALID_BACKTEST"
    assert "reproduction_contradiction" in fb.blocker_codes(report)


def test_trade_count_unbound_source_is_unresolved_not_invalid(tmp_path):
    bad = [
        {
            "metric": "trade_count",
            "value": 9,
            "decimals": None,
            "source_artifact": None,
            "convention": {"unit": "round_trips"},
        }
    ]
    report, _ = _run(_fills_case(tmp_path, bad), tmp_path)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert "reproduction_unresolved" in fb.blocker_codes(report)


def test_convention_missing_not_tested(tmp_path):
    no_conv = [
        {
            "metric": "trade_count",
            "value": 3,
            "decimals": None,
            "source_artifact": "fills",
            "convention": None,
        }
    ]
    report, _ = _run(_fills_case(tmp_path, no_conv), tmp_path)
    probe = fb.probe_of(report, "A4", "trade_reconciliation")
    assert probe["status"] == "NOT_TESTED"
    assert probe["observed"][0]["reason"] == "convention_undeclared"
    wrong = [dict(no_conv[0], convention={"unit": "lots"})]
    report, _ = _run(_fills_case(tmp_path / "b", wrong), tmp_path, "out-b")
    assert (
        fb.probe_of(report, "A4", "trade_reconciliation")["observed"][0]["reason"]
        == "convention_mismatch"
    )


def test_impossible_fill_is_invalid(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    bad = FILLS_HEADER + "2024-01-06,ABC,buy,10,100,1,2024-01-05\n"  # a Saturday
    case.add_file("fills", "fills_csv", "fills.csv", bad)
    case.manifest["fills"] = {"artifact_id": "fills"}
    report, _ = _run(case, tmp_path)
    assert fb.probe_of(report, "A4", "fills_sanity")["status"] == "FAIL"
    assert report["disposition"] == "INVALID_BACKTEST"


def test_fill_before_execution_lag_is_invalid(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    same_day = FILLS_HEADER + "2024-01-03,ABC,buy,10,100,1,2024-01-03\n"
    case.add_file("fills", "fills_csv", "fills.csv", same_day)
    case.manifest["fills"] = {"artifact_id": "fills"}
    report, _ = _run(case, tmp_path)
    assert fb.probe_of(report, "A4", "fills_sanity")["status"] == "FAIL"


def test_duplicate_dates_block(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    dates = fb.weekdays()
    dates[10] = dates[9]
    case.add_series("strategy", "strategy", dates, fb.nav_path(dates, 1))
    report, _ = _run(case, tmp_path)
    sv = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    assert next(p for p in sv["probes"] if p["id"] == "duplicates")["status"] == "FAIL"
    assert report["achieved_mode"] == "quick_review"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert any(c.startswith("series_probe_failed:duplicates") for c in fb.blocker_codes(report))


def test_unexplained_gap_blocks_and_explained_gap_is_note(tmp_path):
    dates = fb.weekdays()
    hole = dates[50]
    kept = [d for d in dates if d != hole]
    case = fb.standard_case(tmp_path / "c")
    case.add_series("strategy", "strategy", kept, fb.nav_path(kept, 1))
    report, _ = _run(case, tmp_path)
    sv = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    gaps = next(p for p in sv["probes"] if p["id"] == "gaps")
    assert gaps["status"] == "FAIL" and gaps["observed"] == [hole.isoformat()]
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    case.manifest["calendar"]["explained_gaps"] = [
        {"date": hole.isoformat(), "reason": "exchange outage"}
    ]
    report, _ = _run(case, tmp_path, "out2")
    sv = next(s for s in report["series_validation"] if s.get("series") == "strategy")
    assert next(p for p in sv["probes"] if p["id"] == "gaps")["status"] == "PASS"
    assert "1 explained gap" in sv["notes"][0]


def _first_artifact_scope(tmp_path, scope, claim_over=None):
    case = fb.standard_case(tmp_path / "c", claim_over=claim_over)
    case.manifest["artifacts"][0]["scope"] = scope
    return _run(case, tmp_path)[0]


def test_mismatched_run_id_quarantined(tmp_path):
    report = _first_artifact_scope(tmp_path, {"run_id": "another-run"})
    art = report["artifacts"][0]
    assert art["status"] == "quarantined" and "scope_mismatch" in art["reasons"]
    assert art["scope_mismatch_keys"] == ["run_id"]
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert report["achieved_mode"] == "quick_review"


def test_mismatched_period_quarantined(tmp_path):
    scope = {"run_id": fb.RUN_ID, "period": {"start": "2024-03-01", "end": "2024-12-31"}}
    report = _first_artifact_scope(tmp_path, scope)
    assert report["artifacts"][0]["reasons"] == ["scope_mismatch"]
    assert report["artifacts"][0]["scope_mismatch_keys"] == ["period"]


def test_mismatched_ticket_quarantined(tmp_path):
    report = _first_artifact_scope(tmp_path, {"run_id": fb.RUN_ID, "ticket_id": "TKT-1"})
    assert report["artifacts"][0]["scope_mismatch_keys"] == ["ticket_id"]
    claim = {"ticket_id": "TKT-1"}
    report = _first_artifact_scope(
        tmp_path / "ok", {"run_id": fb.RUN_ID, "ticket_id": "TKT-1"}, claim
    )
    assert report["artifacts"][0]["status"] == "verified"


# ---------------------------------------------------------------------------
# Reported vs recomputed
# ---------------------------------------------------------------------------


def _reported(tmp_path, metric, delta, convention, source="art-strategy", decimals=4):
    obs = _recomputed(tmp_path)
    item = {
        "metric": metric,
        "value": obs[metric] + delta,
        "decimals": decimals,
        "source_artifact": source,
        "convention": convention,
    }
    claim = fb.base_claim(reported_metrics=[item])
    return fb.standard_case(tmp_path / "c", claim_over=claim)


def test_reported_within_tolerance_passes(tmp_path):
    case = _reported(tmp_path, "max_drawdown", 0.00004, CONV["max_drawdown"])
    report, _ = _run(case, tmp_path)
    assert fb.probe_of(report, "A1", "reported_vs_recomputed")["status"] == "PASS"


def test_reported_material_bound_contradiction_invalid(tmp_path):
    case = _reported(tmp_path, "max_drawdown", 0.05, CONV["max_drawdown"])
    report, _ = _run(case, tmp_path)
    assert report["disposition"] == "INVALID_BACKTEST"
    blocker = next(
        b for b in report["blocking_reasons"] if b["code"] == "reproduction_contradiction"
    )
    assert blocker["affected"] == ["max_drawdown"]


def test_reported_between_tolerance_and_materiality_unresolved(tmp_path):
    case = _reported(tmp_path, "max_drawdown", 0.004, CONV["max_drawdown"])
    report, _ = _run(case, tmp_path)
    assert "reproduction_unresolved" in fb.blocker_codes(report)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_reported_unbound_source_never_invalid(tmp_path):
    case = _reported(tmp_path, "max_drawdown", 0.05, CONV["max_drawdown"], source=None)
    report, _ = _run(case, tmp_path)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert "reproduction_contradiction" not in fb.blocker_codes(report)


def test_reported_without_convention_is_not_tested_never_fail(tmp_path):
    case = _reported(tmp_path, "max_drawdown", 0.05, None)
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A1", "reported_vs_recomputed")
    assert probe["status"] == "NOT_TESTED"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


# ---------------------------------------------------------------------------
# Row 7 (risk-limit ARCHIVE) and stop rules
# ---------------------------------------------------------------------------


def _stop_case(tmp_path, *, comparator=True, predeclared=True, limit=0.01):
    claim = fb.base_claim(
        risk_limits={"max_drawdown": limit},
        decision_criteria={
            "min_worthwhile_improvement": 0.01,
            "stop_rules": [{"kind": "risk_limit_breached"}],
        },
    )
    if not predeclared:
        claim["provenance"]["risk_limits"] = {"fixed_before_testing": False}
    if not comparator:
        claim["comparator_series_id"] = None
    case = fb.standard_case(tmp_path / "c", claim_over=claim)
    if not comparator:
        case.manifest["series"] = [s for s in case.manifest["series"] if s["role"] == "strategy"]
    return case


def test_stopping_rule_archive_without_advancement_imports(tmp_path):
    report, _ = _run(_stop_case(tmp_path), tmp_path)
    assert report["disposition"] == "ARCHIVE"
    assert report["stop_rules"][0]["met"] and report["stop_rules"][0]["predeclared"]
    hold = [b for b in report["blocking_reasons"] if b["floor"] == "HOLD"]
    assert hold  # the missing advancement evidence stays listed
    assert not [b for b in report["blocking_reasons"] if b["floor"] == "INSUFFICIENT_EVIDENCE"]


def test_stopping_rule_without_comparator_insufficient(tmp_path):
    report, _ = _run(_stop_case(tmp_path, comparator=False), tmp_path)
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_stop_rule_requires_predeclared_inputs(tmp_path):
    report, _ = _run(_stop_case(tmp_path, predeclared=False), tmp_path)
    assert report["disposition"] == "HOLD"
    assert "stop_rule_met_retrospective" in fb.blocker_codes(report)


def test_stop_rule_not_met_does_not_archive(tmp_path):
    report, _ = _run(_stop_case(tmp_path, limit=0.99), tmp_path)
    assert report["disposition"] == "HOLD"
    assert not report["stop_rules"][0]["met"]


# ---------------------------------------------------------------------------
# Disposition behaviour on a well-formed Standard run
# ---------------------------------------------------------------------------


def test_well_formed_standard_run_ends_hold_not_insufficient(tmp_path):
    report, _ = _run(fb.standard_case(tmp_path / "c"), tmp_path)
    assert report["achieved_mode"] == "standard_audit"
    assert report["disposition"] == "HOLD"
    assert not [b for b in report["blocking_reasons"] if b["floor"] != "HOLD"]


def test_full_audit_requested_without_its_evidence_stays_standard(tmp_path):
    case = fb.standard_case(tmp_path / "c", mode="full_audit")
    report, _ = _run(case, tmp_path)
    assert report["requested_mode"] == "full_audit" and report["achieved_mode"] == "standard_audit"
    assert any("missing" in n for n in report["mode_notes"])
    assert report["disposition"] != "SHADOW_REVIEW_CANDIDATE"


def test_rule_not_frozen_and_retrospective_criteria_hold(tmp_path):
    claim = fb.base_claim(rule_frozen=False)
    claim["provenance"]["primary_metric"] = {"fixed_before_testing": False}
    report, _ = _run(fb.standard_case(tmp_path / "c", claim_over=claim), tmp_path)
    codes = fb.blocker_codes(report)
    assert "rule_not_frozen" in codes and "criteria_retrospective" in codes


def test_disposition_invariant_to_upstream_score_and_deploy(tmp_path):
    base = fb.standard_case(tmp_path / "probe")
    report, _ = _run(base, tmp_path, "out-probe")
    mdd_pct = (
        next(
            s["metrics"]["max_drawdown"]
            for s in report["series_validation"]
            if s.get("series") == "strategy"
        )
        * 100.0
    )

    def run_with(decision, score, name):
        case = fb.standard_case(tmp_path / name)
        doc = eb.backtest_expert_doc(decision, (), mdd_pct=mdd_pct, quality_score=score)
        case.add_file("be", "upstream_report", "be.json", eb.dumps(doc))
        case.manifest["upstream_evidence"] = [
            {
                "artifact_id": "be",
                "kind": "backtest_expert_assessment",
                "expected": {},
                "accepted_gate_flags": [],
            }
        ]
        return _run(case, tmp_path, "out-" + name)[0]

    low = run_with("REFINE", 12, "low")
    high = run_with("DEPLOY", 99, "high")
    assert low["disposition"] == high["disposition"] == "HOLD"
    assert fb.blocker_codes(low) == fb.blocker_codes(high) == fb.blocker_codes(report)
    note = fb.probe_of(high, "A1", "upstream_score_only")
    assert "not approval" in note["reason"] and note["class"] == "info"
    assert fb.probe_of(high, "A1", "upstream_assessment")["observed"][0]["decision"] == "DEPLOY"


def test_info_notes_do_not_degrade_status(tmp_path):
    claim = fb.base_claim(universe={"kind": "fixed_list", "name": "LIST", "justification": None})
    report, _ = _run(fb.standard_case(tmp_path / "c", claim_over=claim), tmp_path)
    a3 = next(c for c in report["checks"] if c["id"] == "A3")
    assert fb.probe_of(report, "A3", "provider_limits")["class"] == "info"
    assert a3["status"] == "NOT_TESTED"  # panel_check, not the info probe, drives the status
    assert a3["notes"]


# ---------------------------------------------------------------------------
# Declared-consistency probes
# ---------------------------------------------------------------------------


def test_same_bar_execution_warns_hold(tmp_path):
    claim = fb.base_claim()
    claim["trading_clock"].update(execution="same_session_close", execution_lag_sessions=0)
    report, _ = _run(fb.standard_case(tmp_path / "c", claim_over=claim), tmp_path)
    probe = fb.probe_of(report, "A2", "declared_clock")
    assert probe["status"] == "WARN"
    assert "same_bar_execution_declared" in fb.blocker_codes(report)


def test_declared_clock_pass_is_labelled_not_verified(tmp_path):
    report, out = _run(fb.standard_case(tmp_path / "c"), tmp_path)
    probe = fb.probe_of(report, "A2", "declared_clock")
    assert probe["status"] == "PASS" and probe["evidence_origin"] == "reported"
    assert "not independently verified" in probe["pass_basis"]
    assert "not independently verified" in (out / "audit.md").read_text()
    assert "not independently verified" in (out / "audit.html").read_text()


def test_dividend_mismatch_blocks_even_when_a3_not_applicable(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    case.manifest["series"][1]["total_return"] = False
    report, _ = _run(case, tmp_path)
    a3 = next(c for c in report["checks"] if c["id"] == "A3")
    assert a3["status"] == "NOT_APPLICABLE"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert "total_return_mismatch" in fb.blocker_codes(report)
    assert any(p.get("pair") for p in report["series_validation"])


def test_dividend_undeclared_warns_hold(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    del case.manifest["series"][1]["total_return"]
    report, _ = _run(case, tmp_path)
    assert "total_return_undeclared" in fb.blocker_codes(report)
    assert report["disposition"] == "HOLD"


# ---------------------------------------------------------------------------
# Goal inputs, portfolio and stress windows computed from supplied series
# ---------------------------------------------------------------------------


def test_income_goal_without_distributions_is_insufficient(tmp_path):
    claim = fb.base_claim(goal="income")
    report, _ = _run(fb.standard_case(tmp_path / "c", claim_over=claim), tmp_path)
    assert fb.probe_of(report, "A5", "goal_inputs")["status"] == "NOT_TESTED"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_rebound_goal_with_episodes_passes_inputs(tmp_path):
    claim = fb.base_claim(goal="rebound")
    case = fb.standard_case(tmp_path / "c", claim_over=claim)
    case.add_file("eps", "episodes_csv", "eps.csv", "entry_date,exit_date\n2024-02-01,2024-02-20\n")
    case.manifest["episodes"] = {"artifact_id": "eps"}
    report, _ = _run(case, tmp_path)
    assert fb.probe_of(report, "A5", "goal_inputs")["status"] == "PASS"


def _hedge_case(tmp_path, with_base=True):
    claim = fb.base_claim(goal="hedge", claim_scope="portfolio")
    case = fb.standard_case(tmp_path / "c", claim_over=claim)
    dates = fb.weekdays()
    if with_base:
        case.add_series(
            "base",
            "base_portfolio",
            dates,
            fb.nav_path(dates, 21),
            rebalance="monthly",
            cost_model="bps10",
            initial_capital=100000.0,
        )
    case.add_series(
        "withc",
        "portfolio_with_candidate",
        dates,
        fb.nav_path(dates, 22),
        rebalance="monthly",
        cost_model="bps10",
        initial_capital=100000.0,
    )
    case.manifest["stress_windows"] = [
        {"id": "w1", "label": "Spring drawdown", "start": "2024-03-01", "end": "2024-04-15"}
    ]
    return case


def test_hedge_funded_stress_benefit_and_drag_computed(tmp_path):
    report, _ = _run(_hedge_case(tmp_path), tmp_path)
    assert fb.probe_of(report, "A10", "funded_identity")["status"] == "PASS"
    split = fb.probe_of(report, "A10", "hedge_split")
    assert split["status"] == "PASS"
    assert split["observed"]["window_benefit"][0]["window"] == "w1"
    assert split["observed"]["normal_period_annualized_drag"] is not None
    inc = fb.probe_of(report, "A10", "incremental")
    assert inc["status"] in ("PASS", "WARN") and "return_correlation" in inc["observed"]
    assert inc["observed"]["intervals"]


def test_hedge_without_base_portfolio_unverified(tmp_path):
    report, _ = _run(_hedge_case(tmp_path, with_base=False), tmp_path)
    ident = fb.probe_of(report, "A10", "funded_identity")
    assert ident["status"] == "NOT_TESTED" and "contribution unverified" in ident["reason"]
    assert fb.probe_of(report, "A10", "hedge_split")["status"] == "NOT_TESTED"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_funded_identity_differences_fail(tmp_path):
    case = _hedge_case(tmp_path)
    case.manifest["series"][-1]["cost_model"] = "bps25"
    report, _ = _run(case, tmp_path)
    assert fb.probe_of(report, "A10", "funded_identity")["status"] == "FAIL"
    assert "funded_identity_mismatch" in fb.blocker_codes(report)


def test_standalone_a10_not_applicable_with_reason(tmp_path):
    report, _ = _run(fb.standard_case(tmp_path / "c"), tmp_path)
    a10 = next(c for c in report["checks"] if c["id"] == "A10")
    assert a10["applicability"] == "not_applicable"
    assert (
        a10["applicability_reason"]
        == "standalone research claim; portfolio contribution out of scope"
    )


def test_retrospective_stress_windows_warn(tmp_path):
    claim = fb.base_claim(goal="risk_control", tolerances={"single_window_share_max": 50.0})
    claim["provenance"]["stress_windows"] = {"fixed_before_testing": False}
    case = fb.standard_case(tmp_path / "c", claim_over=claim)
    case.manifest["stress_windows"] = [
        {"id": "w1", "label": "x", "start": "2024-03-01", "end": "2024-03-29"}
    ]
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A9", "stress_windows")
    assert probe["status"] == "WARN" and probe["class"] == "advancement"
    assert "stress_windows_retrospective" in fb.blocker_codes(report)


def test_stress_windows_optional_for_return_goal_never_blocks(tmp_path):
    case = fb.standard_case(
        tmp_path / "c", claim_over={"tolerances": {"single_window_share_max": 50.0}}
    )
    case.manifest["stress_windows"] = [
        {"id": "w1", "label": "x", "start": "2024-03-01", "end": "2024-03-29"}
    ]
    report, _ = _run(case, tmp_path)
    probe = fb.probe_of(report, "A9", "stress_windows")
    assert probe["class"] == "optional" and probe["status"] == "PASS"
    assert "single_crisis_dependence" not in fb.blocker_codes(report)


def test_required_checks_promote_optional_probes(tmp_path):
    claim = fb.base_claim(required_checks=["A9"])
    report, _ = _run(fb.standard_case(tmp_path / "c", claim_over=claim), tmp_path)
    assert fb.probe_of(report, "A9", "stress_windows")["class"] == "advancement"


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


def test_outputs_are_byte_identical_across_runs(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    path = case.write()
    _code, _r, out1 = fb.run_cli(path, tmp_path / "o1")
    _code, _r, out2 = fb.run_cli(path, tmp_path / "o2")
    for name in ("audit.json", "audit.md", "audit.html"):
        assert (out1 / name).read_bytes() == (out2 / name).read_bytes()
    assert out1.name == out2.name
