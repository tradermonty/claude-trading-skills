"""The five upstream adapters (plan section 5), at unit level."""

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path

import auditor_adapters as ad
import evidence_builder as eb
import pytest

# ---------------------------------------------------------------------------
# 5.1 backtest-expert and 5.2 manifoldbt
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "decision,reasons",
    [
        ("NOT_EVALUABLE", ["small_sample"]),
        ("REJECT", ["negative_expectancy"]),
        ("RISK_LIMIT_EXCEEDED", ["risk_limit_exceeded"]),
        ("VALIDATION_REQUIRED", ["no_slippage_test", "short_test_period"]),
        ("DEPLOY", []),
        ("REFINE", []),
        ("ABANDON", []),
    ],
)
def test_backtest_expert_decision_preserved_verbatim(decision, reasons):
    data, reason, _ = ad.adapt_backtest_expert(eb.backtest_expert_doc(decision, reasons))
    assert reason is None and data["decision"] == decision and data["reasons"] == reasons


@pytest.mark.parametrize(
    "decision,reasons",
    [
        ("NOT_EVALUABLE", []),
        ("REJECT", []),
        ("DEPLOY", ["too_good"]),
        ("REFINE", ["small_sample"]),
        ("ABANDON", ["zero_expectancy"]),
        ("REFINE", ["made_up_reason"]),
        ("MADE_UP", []),
    ],
)
def test_backtest_expert_decision_reason_consistency(decision, reasons):
    assert (
        ad.adapt_backtest_expert(eb.backtest_expert_doc(decision, reasons))[1] == "schema_invalid"
    )


def test_backtest_expert_wrong_types_never_crash():
    for bad in (None, [], {}, 5, True, "x", ["REFINE"], {"a": 1}):
        for key in (
            "decision",
            "blocking_reasons",
            "verdict",
            "quality_score",
            "red_flags",
            "inputs",
        ):
            doc = eb.backtest_expert_doc()
            doc[key] = bad
            data, reason, _ = ad.adapt_backtest_expert(doc)
            assert (data is None) == (reason is not None)
        assert ad.adapt_backtest_expert(bad)[1] == "schema_invalid"


def test_backtest_expert_inputs_are_typed():
    for key in eb.EVAL_INPUT_KEYS:
        for bad in (None, "1", [], {}, float("nan"), 10**400):
            doc = eb.backtest_expert_doc()
            doc["inputs"][key] = bad
            assert ad.adapt_backtest_expert(doc)[1] == "schema_invalid"
    doc = eb.backtest_expert_doc()
    doc["inputs"]["win_rate"] = True
    assert ad.adapt_backtest_expert(doc)[1] == "schema_invalid"
    doc = eb.backtest_expert_doc()
    doc["inputs"]["slippage_tested"] = 1
    assert ad.adapt_backtest_expert(doc)[1] == "schema_invalid"


def test_manifoldbt_run_shape_and_signal_delay():
    data, reason, _ = ad.adapt_manifoldbt(eb.manifoldbt_doc(signal_delay=0))
    assert reason is None and data["signal_delay"] == 0
    for bad in (-1, True, 1.5, "1", None, [], 10**400):
        assert ad.adapt_manifoldbt(eb.manifoldbt_doc(signal_delay=bad))[1] == "schema_invalid"


def test_manifoldbt_never_supplies_a_decision():
    data, _, _ = ad.adapt_manifoldbt(eb.manifoldbt_doc())
    assert "decision" not in data and "reasons" not in data


def test_run_and_assessment_inputs_must_agree():
    run = ad.adapt_manifoldbt(eb.manifoldbt_doc())[0]["inputs"]
    be = ad.adapt_backtest_expert(eb.backtest_expert_doc())[0]["inputs"]
    assert ad.inputs_agree(run, be)
    for key, value in (
        ("total_trades", 121),
        ("max_drawdown_pct", 12.5),
        ("slippage_tested", False),
    ):
        other = dict(be, **{key: value})
        assert not ad.inputs_agree(run, other)
    near = dict(be, win_rate=be["win_rate"] + 1e-12)
    assert ad.inputs_agree(run, near)


# ---------------------------------------------------------------------------
# 5.3 research panel
# ---------------------------------------------------------------------------


def test_panel_hash_matches_the_producer_function():
    here = Path(__file__).resolve()
    path = here.parents[3] / "data-quality-checker" / "scripts" / "check_research_panel.py"
    if not path.exists():
        pytest.skip("data-quality-checker not present in this checkout")
    sys.path.insert(0, str(path.parent))
    try:
        spec = importlib.util.spec_from_file_location("producer_panel", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(path.parent))
    thresholds = {"a": 1, "b": 0.25, "c": 30}
    for flags in ([], ["look_ahead_unchecked"], ["look_ahead_unchecked", "survivorship_unchecked"]):
        want = mod.compute_check_hash("f" * 64, thresholds, flags)
        assert ad.panel_check_hash(mod.CHECKER_VERSION, flags, "f" * 64, thresholds) == want


def test_panel_valid_pass_report_parses():
    data, reason, _ = ad.parse_panel(eb.panel_doc())
    assert reason is None and data["status"] == "PASS" and data["gate_flags"] == []


def test_panel_tampered_check_hash_or_input_hash_is_schema_invalid():
    doc = eb.panel_doc()
    doc["check_hash"] = "0" * 64
    assert ad.parse_panel(doc)[1] == "schema_invalid"
    doc = eb.panel_doc()
    doc["inputs"]["input_hash"] = "0" * 64
    assert ad.parse_panel(doc)[1] == "schema_invalid"
    doc = eb.panel_doc()
    doc["thresholds"]["min_rows_per_symbol"] = 61
    assert ad.parse_panel(doc)[1] == "schema_invalid"


@pytest.mark.parametrize("version", ["1.1.0", "1.2.1", "", "2.0.0", 1.2, None, [], {}, True])
def test_panel_checker_version_allowlist(version):
    doc = eb.panel_doc()
    doc["checker_version"] = version
    assert ad.parse_panel(doc)[1] == "schema_invalid"


@pytest.mark.parametrize("flag", ["unknown_flag", "", 5, None, [], {}, True])
def test_panel_unknown_gate_flag_is_schema_invalid(flag):
    doc = eb.panel_doc()
    doc["gate_flags"] = [flag]
    assert ad.parse_panel(doc)[1] == "schema_invalid"


def test_panel_status_and_severity_enums():
    for bad in ("FAIL", "pass", "", 5, None, [], {}, True):
        doc = eb.panel_doc()
        doc["status"] = bad
        assert ad.parse_panel(doc)[1] == "schema_invalid"
    finding = {"code": "x", "severity": "fatal", "message": "m", "count": 1}
    assert ad.parse_panel(eb.panel_doc(findings=[finding]))[1] == "schema_invalid"


def test_panel_wrong_types_never_crash():
    for bad in (None, {}, 5, True, "x"):
        for key in list(eb.panel_doc()):
            doc = eb.panel_doc()
            doc[key] = bad
            data, reason, _ = ad.parse_panel(doc)
            assert (data is None) == (reason is not None)
        assert ad.parse_panel(bad)[1] == "schema_invalid"


def test_panel_warn_report_keeps_warning_findings():
    warn = {"code": "stale_rows", "severity": "warning", "message": "some rows stale", "count": 4}
    data, reason, _ = ad.parse_panel(eb.panel_doc(status="WARN", findings=[warn]))
    assert reason is None and data["findings"][0]["severity"] == "warning"


def test_panel_identity_pins():
    data = ad.parse_panel(eb.panel_doc())[0]
    assert ad.panel_identity(data, {"check_hash": data["check_hash"]}, set())[0] == "pinned"
    assert ad.panel_identity(data, {"input_hash": data["input_hash"]}, set())[0] == "pinned"
    assert ad.panel_identity(data, {"check_hash": "0" * 64}, set())[0] == "stale"
    assert ad.panel_identity(data, {"input_hash": "0" * 64}, set())[0] == "stale"
    assert ad.panel_identity(data, {}, set())[0] == "unpinned"


def test_panel_identity_from_supplied_panel_files():
    data = ad.parse_panel(eb.panel_doc())[0]
    shas = {data["manifest_sha"], *data["file_shas"]}
    assert ad.panel_identity(data, {}, shas)[0] == "files"
    assert ad.panel_identity(data, {}, {data["manifest_sha"]})[0] == "unpinned"


def test_panel_scope_binding():
    data = ad.parse_panel(eb.panel_doc())[0]
    claim = {
        "period": {"start": date(2024, 1, 2), "end": date(2024, 12, 31)},
        "universe": {"name": "SYNTH"},
    }
    assert ad.panel_scope_problem(data, claim) is None
    wrong_name = dict(claim, universe={"name": "OTHER"})
    assert ad.panel_scope_problem(data, wrong_name) == "universe"
    late = dict(claim, period={"start": date(2022, 1, 3), "end": date(2024, 12, 31)})
    assert ad.panel_scope_problem(data, late) == "period"


# ---------------------------------------------------------------------------
# 5.4 residual-edge
# ---------------------------------------------------------------------------


def test_residual_valid_report_parses_models_and_regimes():
    data, reason, _ = ad.adapt_residual(eb.residual_doc())
    assert reason is None
    assert [m["status"] for m in data["models"]] == ["RESIDUAL_EDGE", "BASELINE_EXPLAINED"]
    assert data["regimes"][0]["evidence"] == "ADEQUATE"


@pytest.mark.parametrize(
    "status", ["RESIDUAL_EDGE", "BASELINE_EXPLAINED", "RESIDUAL_FRAGILE", "INSUFFICIENT_EVIDENCE"]
)
def test_residual_status_allowlist_accepts_the_four(status):
    assert ad.adapt_residual(eb.residual_doc(status=status))[1] is None


def test_residual_enums_reject_non_strings_and_unknowns():
    for bad in ("MAYBE", "", 5, None, [], {}, True):
        doc = eb.residual_doc()
        doc["verdict"]["status"] = bad
        assert ad.adapt_residual(doc)[1] == "schema_invalid"
        doc = eb.residual_doc()
        doc["verdict"]["decision_eligibility"] = bad
        assert ad.adapt_residual(doc)[1] == "schema_invalid"
        doc = eb.residual_doc()
        doc["models"][0]["diagnostic_status"] = bad
        assert ad.adapt_residual(doc)[1] == "schema_invalid"


def test_residual_trade_authorization_must_be_not_authorized():
    for bad in ("AUTHORIZED", "", None, True, []):
        doc = eb.residual_doc()
        doc["verdict"]["trade_authorization"] = bad
        assert ad.adapt_residual(doc)[1] == "schema_invalid"


def test_residual_wrong_types_never_crash():
    for bad in (None, {}, 5, True, "x"):
        for key in (
            "schema_version",
            "analysis_type",
            "data",
            "verdict",
            "warnings",
            "models",
            "regime_analysis",
        ):
            doc = eb.residual_doc()
            doc[key] = bad
            data, reason, _ = ad.adapt_residual(doc)
            assert (data is None) == (reason is not None)
        assert ad.adapt_residual(bad)[1] == "schema_invalid"


def test_residual_return_date_binding():
    data = ad.adapt_residual(eb.residual_doc(start="2024-01-03", end="2024-12-31", n=3))[0]
    dates = [date(2024, 1, 3), date(2024, 6, 3), date(2024, 12, 31)]
    assert ad.residual_binding_problem(data, dates) is None
    assert ad.residual_binding_problem(data, [date(2024, 1, 2)] + dates[1:])
    assert ad.residual_binding_problem(data, dates + [date(2025, 1, 2)])
    assert ad.residual_binding_problem(data, [])


# ---------------------------------------------------------------------------
# 5.5 edge-strategy-reviewer
# ---------------------------------------------------------------------------


def test_edge_review_yaml_is_detected_and_json_is_not():
    assert ad.looks_like_yaml(b"generated_at_utc: 2025-01-01\nreviews:\n  - draft_id: x\n")
    assert ad.looks_like_yaml(b"---\nreviews: []\n")
    assert not ad.looks_like_yaml(b'  {"reviews": []}')
    assert not ad.looks_like_yaml(b"[1]")


def test_edge_review_binding_to_draft_id_and_hash():
    doc = eb.edge_review_doc(sha="a" * 64)
    ok, reason, _ = ad.adapt_edge_review(doc, {"draft_id": "draft-1"}, "a" * 64)
    assert reason is None and ok == {"verdict": "PASS", "decision": "ready_for_backtest"}
    assert ad.adapt_edge_review(doc, {"draft_id": "draft-1"}, "b" * 64)[1] == "binding_mismatch"
    assert ad.adapt_edge_review(doc, {"draft_id": "other"}, None)[1] == "binding_mismatch"


def test_edge_review_draft_id_optional_only_for_a_single_review():
    doc = eb.edge_review_doc()
    assert ad.adapt_edge_review(doc, {}, None)[1] is None
    doc["reviews"].append(dict(doc["reviews"][0], draft_id="draft-2"))
    assert ad.adapt_edge_review(doc, {}, None)[1] == "binding_mismatch"


def test_edge_review_enums_and_types():
    for bad in ("MAYBE", "", 5, None, [], {}, True):
        doc = eb.edge_review_doc()
        doc["reviews"][0]["verdict"] = bad
        assert ad.adapt_edge_review(doc, {}, None)[1] == "schema_invalid"
        doc = eb.edge_review_doc()
        doc["reviews"][0]["empirical_review"]["decision"] = bad
        assert ad.adapt_edge_review(doc, {}, None)[1] == "schema_invalid"
    for bad in (None, {}, 5, True, "x"):
        assert ad.adapt_edge_review(bad, {}, None)[1] == "schema_invalid"
        doc = eb.edge_review_doc()
        doc["reviews"] = bad
        assert ad.adapt_edge_review(doc, {}, None)[1] == "schema_invalid"
    empty = eb.edge_review_doc()
    empty["reviews"] = []
    assert ad.adapt_edge_review(empty, {}, None)[1] == "binding_mismatch"


# ---------------------------------------------------------------------------
# 5.6 quant plan
# ---------------------------------------------------------------------------


def test_quant_plan_exact_complete_only():
    for value, complete in (
        ("complete", True),
        ("Complete", False),
        ("partial", False),
        ("unknown", False),
        ("", False),
    ):
        data, reason, _ = ad.adapt_quant_plan(eb.quant_plan_doc(history=value))
        assert reason is None and data["history_complete"] is complete


def test_quant_plan_missing_history_defaults_to_unknown():
    doc = eb.quant_plan_doc()
    del doc["search_control"]["history_completeness"]
    assert ad.adapt_quant_plan(doc)[0]["history_complete"] is False


def test_quant_plan_enum_type_checks():
    for bad in ("done", "", 5, None, [], {}, True):
        assert ad.adapt_quant_plan(eb.quant_plan_doc(readiness=bad))[1] == "schema_invalid"
        doc = eb.quant_plan_doc()
        doc["evidence_status"] = bad
        assert ad.adapt_quant_plan(doc)[1] == "schema_invalid"
    doc = eb.quant_plan_doc()
    doc["schema_version"] = "quant-research-plan/v2"
    assert ad.adapt_quant_plan(doc)[1] == "schema_invalid"


def test_load_json_rejects_nan_duplicates_and_non_utf8():
    assert ad.load_json(b'{"a": NaN}')[1] == "parse_error"
    assert ad.load_json(b'{"a": 1, "a": 2}')[1] == "parse_error"
    assert ad.load_json(b"\xff\xfe\x00bad")[1] == "parse_error"
    assert ad.load_json(b'{"a": 1e309}')[1] == "parse_error"
    assert ad.load_json(json.dumps({"a": 1}).encode())[1] is None
