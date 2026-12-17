"""PR 2 acceptance tests: issue #1066 checkboxes 3 to 7 (1, 2, 8 and 9 are covered in PR 1).

Each checkbox below is copied verbatim from the issue, followed by the tests that cover it.

- [ ] A screenshot with exceptional results yields `INSUFFICIENT_EVIDENCE`. The report lists
  exactly which files would enable independent checks.
  test_acceptance.py::test_screenshot_only_insufficient_evidence,
  test_acceptance.py::test_screenshot_only_lists_exact_missing_files
- [ ] Known NAV 100 → 120 → 90 → 108 gives a 25% peak-to-trough loss and 8% cumulative gain.
  Missing fills leave trade reconciliation untested. Duplicate dates, unexplained gaps and
  mismatched runs cannot silently pass.
  test_series.py::test_known_nav_path_drawdown_and_cumulative,
  test_acceptance.py::test_missing_fills_leaves_reconciliation_not_tested,
  test_acceptance.py::test_duplicate_dates_block,
  test_acceptance.py::test_unexplained_gap_blocks_and_explained_gap_is_note,
  test_acceptance.py::test_mismatched_run_id_quarantined
- [ ] A future-row perturbation that changes an earlier decision yields `INVALID_BACKTEST`
  despite an excellent upstream score. An unchanged control only passes for the tested inputs.
  test_perturbation_change_invalid_despite_deploy,
  test_unchanged_perturbation_passes_only_tested_inputs, test_untested_decision_input_holds
- [ ] Returns identical to the exposure-matched control do not support a timing claim. Unknown
  trials yield no fabricated adjustment. Reused holdouts are disclosed.
  test_identical_to_control_not_supported, test_illustrative_timing_case_holds,
  test_hindsight_control_is_diagnostic_only, test_unknown_trials_no_dsr,
  test_unknown_trials_selection_adjusted_insufficient,
  test_reused_holdout_disclosed_never_fresh
- [ ] A stale panel hash, an unapproved gate flag, an upstream blocker or `REVIEW_REQUIRED`
  prevents advancement. All reasons survive rendering.
  test_stale_panel_input_hash_blocks, test_unpinned_panel_not_tested,
  test_check_hash_recompute_mismatch_blocks, test_unknown_checker_version_quarantined,
  test_panel_warn_status_retains_findings, test_unapproved_gate_flag_holds,
  test_retrospective_gate_flag_opt_in_rejected, test_backtest_expert_blockers_all_preserved,
  test_not_evaluable_floor_insufficient,
  test_residual_review_required_blocks_even_with_residual_edge,
  test_all_reasons_survive_rendering, test_render.py::test_all_blocking_reasons_in_md_and_html
- [ ] A costly hedge is assessed on funded stress benefit and normal-period drag. Removing the
  base portfolio leaves that contribution unverified.
  test_acceptance.py::test_hedge_funded_stress_benefit_and_drag_computed,
  test_acceptance.py::test_hedge_without_base_portfolio_unverified
- [ ] Include positive, inconclusive and stopping-rule fixtures reaching
  `SHADOW_REVIEW_CANDIDATE`, `HOLD` and `ARCHIVE` respectively. JSON, Markdown and HTML agree.
  Escape untrusted text and verify submissions cannot execute code.
  test_positive_shadow_review_candidate, test_inconclusive_hold,
  test_improvement_ruled_out_archives_when_predeclared,
  test_retrospective_stop_rule_cannot_archive, test_render.py::test_json_md_html_agree,
  test_render.py::test_injection_strings_escaped,
  test_no_code_execution.py::test_audit_never_spawns_or_imports
- [ ] Add `skills/trading-strategy-auditor/` with English instructions, references, sample
  inputs/outputs, scripts, tests and `requirements.txt`. Register as a research-only beta under
  `strategy-research`. Document the optional workflow handoff.
  test_skill_contract.py (PR 1 and PR 2 examples)
- [ ] Update EN/JA docs, indexes, catalogs, API matrices and READMEs. Refresh generated metadata
  and Navigator, package the skill, sync the backtesting plugin and pass repository validation,
  docs, packaging and offline tests.
  repository gates (plan 10.2)
"""

import copy
import json

import evidence_builder as eb
import fixture_builder as fb
import pytest
import shadow_builder as sb

HEX = "a" * 64
FIXED_LIST = {"kind": "fixed_list", "name": "SYNTH", "justification": None}


def run(case, tmp_path, name="out"):
    code, report, out = fb.run_cli(case.write(), tmp_path / name)
    assert code == 0 and report is not None
    return report, out


def codes(report):
    return fb.blocker_codes(report)


def floor_of(report, code):
    return next(b["floor"] for b in report["blocking_reasons"] if b["code"] == code)


def plain(path):
    """Rendered Markdown with its backslash escapes removed."""
    return path.read_text().replace("\\", "")


def shadow(tmp_path, name="c", **kw):
    return sb.shadow_case(tmp_path / name, **kw)


# ---------------------------------------------------------------------------
# Row 7: positive, inconclusive and stopping-rule fixtures
# ---------------------------------------------------------------------------


def test_positive_shadow_review_candidate(tmp_path):
    report, out = run(shadow(tmp_path), tmp_path)
    assert report["disposition"] == "SHADOW_REVIEW_CANDIDATE"
    assert report["blocking_reasons"] == []
    assert report["achieved_mode"] == "standard_audit"
    assert report["trade_authorization"] == "NOT_AUTHORIZED"
    action = report["next_actions"][0]
    assert action["action"] == "human_review" and "not approval to trade" in action["detail"]
    for a in fb.probe_of(report, "A5", "paired_interval")["observed"]["intervals"]:
        assert a["lower"] > 0.01
    assert "SHADOW_REVIEW_CANDIDATE" in plain(out / "audit.md")
    assert "SHADOW_REVIEW_CANDIDATE" in (out / "audit.html").read_text()


def test_positive_full_audit_reaches_full_mode_and_shadow(tmp_path):
    report, _ = run(shadow(tmp_path, full=True), tmp_path)
    assert report["requested_mode"] == "full_audit" and report["achieved_mode"] == "full_audit"
    assert report["disposition"] == "SHADOW_REVIEW_CANDIDATE" and report["mode_notes"] == []
    probe = fb.probe_of(report, "A1", "replay_divergence")
    assert probe["class"] == "advancement" and probe["status"] == "PASS"
    assert probe["evidence_origin"] == "replayed"


def test_inconclusive_hold(tmp_path):
    report, _ = run(shadow(tmp_path, edge=0.00012), tmp_path)
    probe = fb.probe_of(report, "A5", "paired_interval")
    assert probe["status"] == "WARN"
    assert "interval_inconclusive" in codes(report)
    assert report["disposition"] == "HOLD"
    assert "never proof of no effect" in probe["reason"]


def _stop_case(tmp_path, name, predeclared, edge=-0.0006):
    claim_over = {}
    case = shadow(tmp_path, name, edge=edge, claim_over=claim_over)
    claim = case.manifest["claim"]
    claim["decision_criteria"]["stop_rules"] = [{"kind": "improvement_ruled_out"}]
    claim["provenance"]["stop_rules"] = {"fixed_before_testing": predeclared}
    return case


def test_improvement_ruled_out_archives_when_predeclared(tmp_path):
    report, _ = run(_stop_case(tmp_path, "c", True), tmp_path)
    assert report["stop_rules"][0]["met"] and report["stop_rules"][0]["predeclared"]
    assert report["disposition"] == "ARCHIVE"
    assert "improvement_ruled_out" in codes(report)
    assert all(b["floor"] == "HOLD" for b in report["blocking_reasons"])


def test_retrospective_stop_rule_cannot_archive(tmp_path):
    report, _ = run(_stop_case(tmp_path, "c", False), tmp_path)
    assert report["stop_rules"][0]["met"] and not report["stop_rules"][0]["predeclared"]
    assert "stop_rule_met_retrospective" in codes(report)
    assert report["disposition"] == "HOLD"


def test_distorted_drawdown_interval_never_archives(tmp_path):
    case = shadow(tmp_path)
    claim = case.manifest["claim"]
    claim["primary_metric"] = {"name": "max_drawdown", "direction": "lower_is_better"}
    claim["decision_criteria"]["stop_rules"] = [{"kind": "improvement_ruled_out"}]
    dates, rs, rb, _ = sb.make_returns(edge=-0.002, noise=0.0005)
    case.add_series("strategy", "strategy", dates, sb._nav(rs), turnover=[0.05] * len(dates))
    report, _ = run(case, tmp_path)
    probe = fb.probe_of(report, "A5", "paired_interval")
    assert "distorted" in probe["observed"] and probe["status"] == "WARN"
    assert "improvement_unlikely_indicative" in codes(report)
    assert report["stop_rules"][0]["met"] is False
    assert report["disposition"] != "ARCHIVE"


def test_ruled_out_improvement_needs_every_block_length(tmp_path):
    report, _ = run(shadow(tmp_path, edge=-0.0006), tmp_path)
    rows = fb.probe_of(report, "A5", "paired_interval")["observed"]["intervals"]
    assert len({r["block_length"] for r in rows}) == 3
    assert all(r["upper"] < 0.01 for r in rows)
    assert fb.probe_of(report, "A5", "paired_interval")["observed"]["block_length_rule"].startswith(
        "L0"
    )


# ---------------------------------------------------------------------------
# Row 3: perturbation
# ---------------------------------------------------------------------------


def _with_perturbation(case, doc):
    case.add_file("per", "perturbation_evidence", "per.json", eb.dumps(doc))
    return case


def _deploy_assessment(case, tmp_path):
    case.add_file(
        "be",
        "upstream_report",
        "be.json",
        eb.dumps(eb.backtest_expert_doc("DEPLOY", (), quality_score=99, mdd_pct=_mdd_pct(case))),
    )


def _mdd_pct(case):
    dates, rs, _, _ = sb.make_returns(3, 0.0006)
    return sb._mdd(sb._nav(rs)) * 100.0


def test_perturbation_change_invalid_despite_deploy(tmp_path):
    case = shadow(tmp_path)
    leak = eb.perturbation_doc()
    leak["result"].update(
        decisions_changed=3,
        weights_changed=3,
        first_changed_date="2024-03-04",
        max_abs_weight_diff=0.4,
    )
    _with_perturbation(case, leak)
    _deploy_assessment(case, tmp_path)
    report, _ = run(case, tmp_path)
    assert report["disposition"] == "INVALID_BACKTEST"
    assert floor_of(report, "future_information_changed_decisions") == "INVALID_BACKTEST"
    probe = fb.probe_of(report, "A2", "future_perturbation")
    assert probe["status"] == "FAIL" and "2024-03-04" in json.dumps(report["blocking_reasons"])
    assert fb.probe_of(report, "A1", "upstream_assessment")["observed"][0]["decision"] == "DEPLOY"


def test_unchanged_perturbation_passes_only_tested_inputs(tmp_path):
    case = shadow(tmp_path)
    doc = eb.perturbation_doc(untested_inputs=["volume"])
    _with_perturbation(case, doc)
    report, out = run(case, tmp_path)
    probe = fb.probe_of(report, "A2", "future_perturbation")
    assert probe["status"] == "PASS" and probe["evidence_origin"] == "imported"
    assert probe["scope"] == {"tested_inputs": ["close_price"], "untested_inputs": ["volume"]}
    md = plain(out / "audit.md")
    assert "close_price" in md and "volume" in md
    assert "volume" in (out / "audit.html").read_text()


def test_untested_decision_input_holds(tmp_path):
    case = shadow(tmp_path, claim_over={"decision_inputs": ["close_price", "volume"]})
    report, _ = run(case, tmp_path)
    probe = fb.probe_of(report, "A2", "perturbation_coverage")
    assert probe["status"] == "WARN" and "volume" in probe["reason"]
    assert "perturbation_inputs_untested" in codes(report)
    assert report["disposition"] == "HOLD"


def test_no_declared_decision_inputs_holds(tmp_path):
    report, _ = run(shadow(tmp_path, claim_over={"decision_inputs": []}), tmp_path)
    assert fb.probe_of(report, "A2", "perturbation_coverage")["status"] == "WARN"
    assert report["disposition"] == "HOLD"


def test_loose_perturbation_tolerance_holds(tmp_path):
    case = shadow(tmp_path)
    _with_perturbation(case, eb.perturbation_doc(tolerance={"weight_abs": 0.01, "nav_rel": 1e-9}))
    report, _ = run(case, tmp_path)
    assert "perturbation_tolerance_too_loose" in codes(report)
    assert report["disposition"] == "HOLD"
    assert "1e-06" in fb.probe_of(report, "A2", "future_perturbation")["criterion"]


def test_missing_perturbation_is_not_tested_hold(tmp_path):
    report, _ = run(shadow(tmp_path, perturbation=False), tmp_path)
    probe = fb.probe_of(report, "A2", "future_perturbation")
    assert probe["status"] == "NOT_TESTED" and report["disposition"] == "HOLD"


def test_perturbation_lag_mismatch_is_quarantined(tmp_path):
    case = shadow(tmp_path)
    _with_perturbation(case, eb.perturbation_doc(execution_lag_sessions=0))
    report, _ = run(case, tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "per")
    assert art["status"] == "quarantined" and art["reasons"] == ["schema_invalid"]
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_manifoldbt_signal_delay_contradicting_the_clock(tmp_path):
    case = shadow(tmp_path)
    doc = eb.manifoldbt_doc(signal_delay=0)
    doc["evaluation_inputs"]["max_drawdown_pct"] = _mdd_pct(case)
    case.add_file("run", "upstream_report", "run.json", eb.dumps(doc))
    case.manifest["upstream_evidence"].append(
        {"artifact_id": "run", "kind": "manifoldbt_run", "expected": {}, "accepted_gate_flags": []}
    )
    report, _ = run(case, tmp_path)
    assert fb.probe_of(report, "A2", "declared_clock")["status"] == "FAIL"
    assert floor_of(report, "clock_contradiction") == "INSUFFICIENT_EVIDENCE"


def test_manifoldbt_run_disagreeing_with_the_assessment_is_quarantined(tmp_path):
    case = shadow(tmp_path)
    doc = eb.manifoldbt_doc(signal_delay=1)
    doc["evaluation_inputs"]["max_drawdown_pct"] = _mdd_pct(case)
    doc["evaluation_inputs"]["total_trades"] = 999
    case.add_file("run", "upstream_report", "run.json", eb.dumps(doc))
    case.manifest["upstream_evidence"].append(
        {"artifact_id": "run", "kind": "manifoldbt_run", "expected": {}, "accepted_gate_flags": []}
    )
    report, _ = run(case, tmp_path)
    for art_id in ("run", "be"):
        art = next(a for a in report["artifacts"] if a["id"] == art_id)
        assert art["status"] == "quarantined" and "binding_mismatch" in art["reasons"]
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


# ---------------------------------------------------------------------------
# Row 4: controls, trials, holdouts
# ---------------------------------------------------------------------------


def _control_from_strategy(case, factor=1.0):
    dates, rs, _, _ = sb.make_returns(3, 0.0006)
    case.add_series(
        "control",
        "exposure_matched_control",
        dates,
        sb._nav([factor * r for r in rs]),
        turnover=[0.0] * len(dates),
        fitted_with_hindsight=False,
    )


def test_identical_to_control_not_supported(tmp_path):
    case = shadow(tmp_path)
    _control_from_strategy(case, 1.0)
    report, _ = run(case, tmp_path)
    probe = fb.probe_of(report, "A8", "exposure_matched_control")
    assert probe["status"] == "WARN" and probe["observed"][0]["outcome"] == "identical_to_control"
    assert "explained_by_simpler_control" in codes(report)
    assert report["disposition"] == "HOLD"


def test_hindsight_control_is_diagnostic_only(tmp_path):
    case = shadow(tmp_path, control=False)
    dates, rs, rb, rctl = sb.make_returns(3, 0.0006)
    case.add_series(
        "hind",
        "exposure_matched_control",
        dates,
        sb._nav(rctl),
        turnover=[0.0] * len(dates),
        fitted_with_hindsight=True,
    )
    report, _ = run(case, tmp_path)
    assert fb.probe_of(report, "A8", "exposure_matched_control")["status"] == "NOT_TESTED"
    info = fb.probe_of(report, "A8", "hindsight_controls")
    assert info["class"] == "info" and "not a pass criterion" in info["reason"]
    assert "hindsight_controls" not in " ".join(
        b["probe_id"] or "" for b in report["blocking_reasons"]
    )


def test_illustrative_timing_case_holds(tmp_path):
    report, _ = run(sb.timing_case(tmp_path / "c"), tmp_path)
    assert report["disposition"] == "HOLD"
    assert "explained_by_simpler_control" in codes(report)
    a5 = fb.probe_of(report, "A5", "paired_interval")
    assert a5["observed"]["metric"] == "max_drawdown" and "distorted" in a5["observed"]
    assert a5["status"] == "PASS"
    drawdowns = {
        s["series"]: s["metrics"]["max_drawdown"]
        for s in report["series_validation"]
        if s.get("metrics")
    }
    assert drawdowns["benchmark"] > drawdowns["control"] > drawdowns["strategy"] - 0.02
    assert not [b for b in report["blocking_reasons"] if b["floor"] != "HOLD"]


def test_unknown_trials_no_dsr(tmp_path):
    report, _ = run(shadow(tmp_path, ledger=False), tmp_path)
    dsr = fb.probe_of(report, "A6", "deflated_sharpe")
    assert dsr["status"] == "NOT_TESTED" and dsr["observed"] is None
    assert "complete trial ledger" in dsr["reason"]
    assert fb.probe_of(report, "A6", "trial_count")["status"] == "NOT_TESTED"
    assert report["disposition"] == "HOLD"


def test_partial_ledger_is_unknown_trials(tmp_path):
    case = shadow(tmp_path)
    case.add_file(
        "ledger",
        "trial_ledger",
        "ledger.json",
        eb.dumps(eb.ledger_doc(history_completeness="partial")),
    )
    report, _ = run(case, tmp_path)
    assert fb.probe_of(report, "A6", "trial_count")["status"] == "NOT_TESTED"
    assert fb.probe_of(report, "A6", "deflated_sharpe")["observed"] is None


def test_unknown_trials_selection_adjusted_insufficient(tmp_path):
    case = shadow(tmp_path, ledger=False, claim_over={"selection_adjusted": True})
    report, _ = run(case, tmp_path)
    assert fb.probe_of(report, "A6", "trial_count")["class"] == "testability"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"
    assert floor_of(report, "trial_count_not_tested") == "INSUFFICIENT_EVIDENCE"


def test_reused_holdout_disclosed_never_fresh(tmp_path):
    case = shadow(tmp_path)
    doc = eb.ledger_doc()
    doc["holdout"].update(access_count=3, reused=True)
    case.add_file("ledger", "trial_ledger", "ledger.json", eb.dumps(doc))
    report, out = run(case, tmp_path)
    assert fb.probe_of(report, "A6", "holdout_reuse")["status"] == "WARN"
    assert "holdout_reused" in codes(report) and report["disposition"] == "HOLD"
    assert "freeze the rule or stop" in report["stopping_guidance"]
    assert any(a["action"] == "freeze_or_stop" for a in report["next_actions"])
    assert "freeze the rule or stop" in plain(out / "audit.md")


def test_dsr_computed_with_a_complete_ledger_and_effective_trials(tmp_path):
    case = shadow(tmp_path, claim_over=None)
    case.manifest["claim"]["decision_criteria"]["min_dsr"] = 0.0
    doc = eb.ledger_doc(effective_trials=3, effective_trials_method="clustered by parameter")
    case.add_file("ledger", "trial_ledger", "ledger.json", eb.dumps(doc))
    report, _ = run(case, tmp_path)
    dsr = fb.probe_of(report, "A6", "deflated_sharpe")
    assert dsr["status"] == "PASS" and dsr["class"] == "advancement"
    assert dsr["observed"]["trials_used"] == 3
    assert "declared effective independent trials" in dsr["observed"]["trials_basis"]


def test_dsr_effective_trials_out_of_range_not_tested(tmp_path):
    case = shadow(tmp_path)
    doc = eb.ledger_doc(effective_trials=12, effective_trials_method="manual")
    case.add_file("ledger", "trial_ledger", "ledger.json", eb.dumps(doc))
    report, _ = run(case, tmp_path)
    assert "effective_trials_out_of_range" in fb.probe_of(report, "A6", "deflated_sharpe")["reason"]


def test_dsr_below_minimum_holds_and_raw_count_is_labelled(tmp_path):
    case = shadow(tmp_path)
    case.manifest["claim"]["decision_criteria"]["min_dsr"] = 1.0
    report, _ = run(case, tmp_path)
    dsr = fb.probe_of(report, "A6", "deflated_sharpe")
    assert dsr["status"] == "WARN" and "dsr_below_minimum" in codes(report)
    assert "conservative" in dsr["observed"]["trials_basis"]


def test_annualized_trial_sharpes_are_converted(tmp_path):
    case = shadow(tmp_path)
    per = eb.ledger_doc()
    ann = eb.ledger_doc(sharpe_unit="annualized", periods_per_year=252)
    for t in ann["trials"]:
        t["sharpe"] = t["sharpe"] * (252**0.5)
    case.manifest["claim"]["decision_criteria"]["min_dsr"] = 0.0
    case.add_file("ledger", "trial_ledger", "ledger.json", eb.dumps(per))
    a, _ = run(case, tmp_path, "o1")
    case.add_file("ledger", "trial_ledger", "ledger.json", eb.dumps(ann))
    b, _ = run(case, tmp_path, "o2")
    da = fb.probe_of(a, "A6", "deflated_sharpe")["observed"]["dsr"]
    db = fb.probe_of(b, "A6", "deflated_sharpe")["observed"]["dsr"]
    assert da == pytest.approx(db, rel=1e-9)


# ---------------------------------------------------------------------------
# Row 5: upstream adapters through the CLI
# ---------------------------------------------------------------------------


def panel_case(tmp_path, doc=None, pins=None, accepted=(), fixed=False, name="c"):
    case = shadow(tmp_path, name, claim_over={"universe": copy.deepcopy(FIXED_LIST)})
    doc = doc or eb.panel_doc()
    case.add_file("pan", "upstream_report", "pan.json", eb.dumps(doc))
    case.manifest["upstream_evidence"].append(
        {
            "artifact_id": "pan",
            "kind": "research_panel_check",
            "expected": pins if pins is not None else {"check_hash": doc["check_hash"]},
            "accepted_gate_flags": list(accepted),
        }
    )
    if fixed:
        case.manifest["claim"]["provenance"]["accepted_gate_flags"] = {"fixed_before_testing": True}
    return case


def test_pinned_pass_panel_reaches_shadow(tmp_path):
    report, _ = run(panel_case(tmp_path), tmp_path)
    probe = fb.probe_of(report, "A3", "panel_check")
    assert probe["status"] == "PASS" and probe["evidence_origin"] == "imported"
    assert report["disposition"] == "SHADOW_REVIEW_CANDIDATE"
    assert "provider accuracy" in fb.probe_of(report, "A3", "provider_limits")["reason"]


def test_stale_panel_input_hash_blocks(tmp_path):
    case = panel_case(tmp_path, pins={"input_hash": "0" * 64})
    report, _ = run(case, tmp_path)
    assert "stale_panel_hash" in codes(report)
    art = next(a for a in report["artifacts"] if a["id"] == "pan")
    assert art["status"] == "quarantined" and "binding_mismatch" in art["reasons"]
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_stale_panel_check_hash_blocks(tmp_path):
    report, _ = run(panel_case(tmp_path, pins={"check_hash": "0" * 64}), tmp_path)
    assert "stale_panel_hash" in codes(report) and report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_unpinned_panel_not_tested(tmp_path):
    report, _ = run(panel_case(tmp_path, pins={}), tmp_path)
    probe = fb.probe_of(report, "A3", "panel_check")
    assert probe["status"] == "NOT_TESTED" and "panel_identity_unpinned" in codes(report)
    assert report["disposition"] == "HOLD"


def test_check_hash_recompute_mismatch_blocks(tmp_path):
    doc = eb.panel_doc()
    doc["thresholds"]["min_rows_per_symbol"] = 999
    report, _ = run(panel_case(tmp_path, doc, pins={}), tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "pan")
    assert art["status"] == "quarantined" and art["reasons"] == ["schema_invalid"]
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


@pytest.mark.parametrize("version", ["1.1.0", "9.9.9", 1.2, None, ["1.2.0"]])
def test_unknown_checker_version_quarantined(tmp_path, version):
    doc = eb.panel_doc()
    doc["checker_version"] = version
    report, _ = run(panel_case(tmp_path, doc, pins={}), tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "pan")
    assert art["status"] == "quarantined" and art["reasons"] == ["schema_invalid"]


def test_panel_warn_status_retains_findings(tmp_path):
    warn = {
        "code": "stale_rows",
        "severity": "warning",
        "message": "some rows are stale",
        "count": 4,
    }
    doc = eb.panel_doc(status="WARN", findings=[warn])
    report, out = run(panel_case(tmp_path, doc), tmp_path)
    assert fb.probe_of(report, "A3", "panel_check")["status"] == "PASS"
    note = fb.probe_of(report, "A3", "panel_warnings")
    assert "stale_rows" in note["reason"] and "not trusted" in note["reason"]
    assert "stale_rows" in plain(out / "audit.md")


def test_panel_insufficient_data_keeps_every_reason(tmp_path):
    doc = eb.panel_doc(status="INSUFFICIENT_DATA")
    report, out = run(panel_case(tmp_path, doc), tmp_path)
    assert fb.probe_of(report, "A3", "panel_check")["status"] == "FAIL"
    assert floor_of(report, "panel_insufficient_data") == "INSUFFICIENT_EVIDENCE"
    assert "count=3" in json.dumps(fb.probe_of(report, "A3", "panel_check")["observed"])


def test_panel_scope_mismatch_quarantined(tmp_path):
    report, _ = run(panel_case(tmp_path, eb.panel_doc(universe="OTHER")), tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "pan")
    assert art["status"] == "quarantined" and "scope_mismatch" in art["reasons"]


def test_panel_checks_skipped_holds(tmp_path):
    doc = eb.panel_doc(skipped=[{"check": "terminal_outcomes", "reason": "master unavailable"}])
    report, _ = run(panel_case(tmp_path, doc), tmp_path)
    assert "panel_checks_skipped" in codes(report) and report["disposition"] == "HOLD"


def test_unapproved_gate_flag_holds(tmp_path):
    doc = eb.panel_doc(flags=["look_ahead_unchecked", "survivorship_unchecked"])
    report, _ = run(panel_case(tmp_path, doc), tmp_path)
    assert "unapproved_gate_flag:look_ahead_unchecked" in codes(report)
    assert "unapproved_gate_flag:survivorship_unchecked" in codes(report)
    check_ids = {
        b["code"]: b["check_id"]
        for b in report["blocking_reasons"]
        if b["code"].startswith("unapproved")
    }
    assert check_ids["unapproved_gate_flag:look_ahead_unchecked"] == "A2"
    assert check_ids["unapproved_gate_flag:survivorship_unchecked"] == "A3"
    assert report["disposition"] == "HOLD"


def test_retrospective_gate_flag_opt_in_rejected(tmp_path):
    doc = eb.panel_doc(flags=["look_ahead_unchecked"])
    case = panel_case(tmp_path, doc, accepted=["look_ahead_unchecked"], fixed=False)
    report, _ = run(case, tmp_path)
    assert "unapproved_gate_flag:look_ahead_unchecked" in codes(report)


def test_predeclared_gate_flag_opt_in_is_a_note(tmp_path):
    doc = eb.panel_doc(flags=["look_ahead_unchecked"])
    case = panel_case(tmp_path, doc, accepted=["look_ahead_unchecked"], fixed=True)
    report, _ = run(case, tmp_path)
    assert not [c for c in codes(report) if c.startswith("unapproved")]
    note = fb.probe_of(report, "A2", "panel_flag_look_ahead_unchecked")
    assert note["class"] == "info" and "predeclared" in note["reason"]


def _upstream_case(tmp_path, doc):
    case = shadow(tmp_path)
    case.add_file("be", "upstream_report", "be.json", eb.dumps(doc))
    return case


def test_backtest_expert_blockers_all_preserved(tmp_path):
    reasons = ("no_slippage_test", "short_test_period", "excessive_drawdown")
    doc = eb.backtest_expert_doc("VALIDATION_REQUIRED", reasons, mdd_pct=_mdd_pct(None))
    report, out = run(_upstream_case(tmp_path, doc), tmp_path)
    for r in reasons:
        assert floor_of(report, f"upstream_blocker:backtest-expert:{r}") == "HOLD"
    probe = fb.probe_of(report, "A1", "upstream_assessment")
    assert probe["observed"][0]["decision"] == "VALIDATION_REQUIRED"
    assert probe["observed"][0]["blocking_reasons"] == list(reasons)
    assert report["disposition"] == "HOLD"


def test_not_evaluable_floor_insufficient(tmp_path):
    doc = eb.backtest_expert_doc("NOT_EVALUABLE", ("small_sample",), mdd_pct=_mdd_pct(None))
    report, _ = run(_upstream_case(tmp_path, doc), tmp_path)
    assert floor_of(report, "upstream_not_evaluable:small_sample") == "INSUFFICIENT_EVIDENCE"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_upstream_drawdown_mismatch_is_binding_doubt_never_invalid(tmp_path):
    doc = eb.backtest_expert_doc("REFINE", (), mdd_pct=_mdd_pct(None) + 5.0)
    report, _ = run(_upstream_case(tmp_path, doc), tmp_path)
    assert floor_of(report, "upstream_binding_doubt") == "INSUFFICIENT_EVIDENCE"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_residual_review_required_blocks_even_with_residual_edge(tmp_path):
    case = shadow(tmp_path)
    dates = sb.fb.weekdays()
    doc = eb.residual_doc(
        "RESIDUAL_EDGE",
        "REVIEW_REQUIRED",
        dates[1].isoformat(),
        dates[-1].isoformat(),
        len(dates) - 1,
    )
    case.add_file("res", "upstream_report", "res.json", eb.dumps(doc))
    report, _ = run(case, tmp_path)
    assert fb.probe_of(report, "A8", "factor_tilts")["status"] == "WARN"
    assert floor_of(report, "residual_review_required") == "HOLD"
    assert report["disposition"] == "HOLD"


@pytest.mark.parametrize(
    "status,code",
    [
        ("BASELINE_EXPLAINED", "explained_by_declared_baselines"),
        ("RESIDUAL_FRAGILE", "residual_edge_fragile"),
    ],
)
def test_residual_non_edge_statuses_hold(tmp_path, status, code):
    case = shadow(tmp_path)
    dates = sb.fb.weekdays()
    doc = eb.residual_doc(
        status, "ELIGIBLE", dates[1].isoformat(), dates[-1].isoformat(), len(dates) - 1
    )
    case.add_file("res", "upstream_report", "res.json", eb.dumps(doc))
    report, _ = run(case, tmp_path)
    assert code in codes(report) and report["disposition"] == "HOLD"


def test_residual_return_dates_must_bind_to_the_strategy(tmp_path):
    case = shadow(tmp_path)
    doc = eb.residual_doc(start="2024-01-02", end="2024-12-31", n=262)
    case.add_file("res", "upstream_report", "res.json", eb.dumps(doc))
    report, _ = run(case, tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "res")
    assert art["status"] == "quarantined" and "binding_mismatch" in art["reasons"]


def test_residual_models_and_regimes_are_info_notes(tmp_path):
    report, _ = run(shadow(tmp_path), tmp_path)
    assert "ff3: BASELINE_EXPLAINED" in fb.probe_of(report, "A7", "residual_sensitivity")["reason"]
    assert "vol=high" in fb.probe_of(report, "A9", "residual_regimes")["reason"]
    assert report["disposition"] == "SHADOW_REVIEW_CANDIDATE"


def _review_case(tmp_path, body, expected, draft=None):
    case = shadow(tmp_path)
    case.add_file("rev", "upstream_report", "rev.json", body)
    if draft is not None:
        case.add_file("drf", "strategy_draft", "drf.yaml", draft)
    case.manifest["upstream_evidence"].append(
        {
            "artifact_id": "rev",
            "kind": "edge_strategy_review",
            "expected": expected,
            "accepted_gate_flags": [],
        }
    )
    return case


def test_edge_review_yaml_is_unsupported_with_a_hint(tmp_path):
    case = _review_case(tmp_path, "reviews:\n  - draft_id: draft-1\n", {"draft_id": "draft-1"})
    report, _ = run(case, tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "rev")
    assert art["status"] == "quarantined" and art["reasons"] == ["unsupported_format"]
    assert "--format json" in json.dumps(report)


def test_edge_review_passes_with_draft_hash_binding(tmp_path):
    draft = "draft: text\n"
    body = eb.dumps(eb.edge_review_doc(sha=eb.sha256_hex(draft)))
    case = _review_case(tmp_path, body, {"draft_id": "draft-1", "draft_artifact_id": "drf"}, draft)
    report, _ = run(case, tmp_path)
    probe = fb.probe_of(report, "A1", "upstream_context")
    assert probe["status"] == "PASS" and "satisfies no A-check" in probe["criterion"]


def test_edge_review_hash_mismatch_is_quarantined(tmp_path):
    body = eb.dumps(eb.edge_review_doc(sha="b" * 64))
    case = _review_case(
        tmp_path, body, {"draft_id": "draft-1", "draft_artifact_id": "drf"}, "draft: text\n"
    )
    report, _ = run(case, tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "rev")
    assert art["status"] == "quarantined" and "binding_mismatch" in art["reasons"]


def test_edge_review_not_passed_holds(tmp_path):
    body = eb.dumps(eb.edge_review_doc(verdict="REVISE", decision="no_predictive_edge"))
    report, _ = run(_review_case(tmp_path, body, {"draft_id": "draft-1"}), tmp_path)
    assert floor_of(report, "upstream_design_review_not_passed") == "HOLD"
    assert report["disposition"] == "HOLD"


def test_quant_plan_incomplete_history_makes_trials_unknown(tmp_path):
    case = shadow(tmp_path)
    case.add_file(
        "plan", "research_plan", "plan.json", eb.dumps(eb.quant_plan_doc(history="partial"))
    )
    case.manifest["upstream_evidence"].append(
        {
            "artifact_id": "plan",
            "kind": "quant_research_plan",
            "expected": {},
            "accepted_gate_flags": [],
        }
    )
    report, _ = run(case, tmp_path)
    tc = fb.probe_of(report, "A6", "trial_count")
    assert tc["status"] == "NOT_TESTED" and "conflict" in json.dumps(tc["observed"])
    assert report["disposition"] == "HOLD"


def test_all_reasons_survive_rendering(tmp_path):
    doc = eb.backtest_expert_doc(
        "VALIDATION_REQUIRED", ("no_slippage_test", "short_test_period"), mdd_pct=_mdd_pct(None)
    )
    case = _upstream_case(tmp_path, doc)
    case.add_file(
        "pan", "upstream_report", "pan.json", eb.dumps(eb.panel_doc(flags=["look_ahead_unchecked"]))
    )
    case.manifest["upstream_evidence"].append(
        {
            "artifact_id": "pan",
            "kind": "research_panel_check",
            "expected": {"check_hash": eb.panel_doc(flags=["look_ahead_unchecked"])["check_hash"]},
            "accepted_gate_flags": [],
        }
    )
    report, out = run(case, tmp_path)
    md, html = plain(out / "audit.md"), (out / "audit.html").read_text()
    assert report["blocking_reasons"]
    for b in report["blocking_reasons"]:
        assert b["code"] in md and b["code"] in html


# ---------------------------------------------------------------------------
# Quarantine echoes untrusted upstream reasons
# ---------------------------------------------------------------------------


def test_quarantined_upstream_reasons_are_echoed_as_untrusted(tmp_path):
    case = shadow(tmp_path)
    junk = {"decision": "MADE_UP", "blocking_reasons": ["unverified note text"]}
    case.add_file("be", "upstream_report", "be.json", eb.dumps(junk))
    report, out = run(case, tmp_path)
    art = next(a for a in report["artifacts"] if a["id"] == "be")
    assert art["status"] == "quarantined"
    echo = art["unverified_upstream_reasons"]
    assert "not trusted" in echo["label"] and echo["items"] == ["unverified note text"]
    assert "unverified note text" in plain(out / "audit.md")
