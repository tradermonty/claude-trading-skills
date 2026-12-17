"""Probe classes and applicability for every goal x scope combination (plan 4.2)."""

import itertools

import auditor_manifest as am
import fixture_builder as fb
import pytest

GOALS = am.GOALS
SCOPES = am.SCOPES


def _run(tmp_path, goal, scope, universe=None):
    over = {"goal": goal, "claim_scope": scope}
    if universe:
        over["universe"] = universe
    case = fb.standard_case(tmp_path / "c", claim_over=over)
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert code == 0
    return report


@pytest.mark.parametrize("goal,scope", list(itertools.product(GOALS, SCOPES)))
def test_goal_scope_matrix(tmp_path, goal, scope):
    report = _run(tmp_path, goal, scope)
    checks = {c["id"]: c for c in report["checks"]}
    a10_applies = scope == "portfolio" or goal in ("hedge", "diversifier")
    assert (checks["A10"]["applicability"] == "applicable") == a10_applies
    if not a10_applies:
        assert checks["A10"]["status"] == "NOT_APPLICABLE"
        assert checks["A10"]["applicability_reason"]
    a9 = fb.probe_of(report, "A9", "stress_windows")
    expected = "advancement" if goal in ("hedge", "rebound", "risk_control") else "optional"
    assert a9["class"] == expected
    a5_ids = {p["id"] for p in checks["A5"]["probes"]}
    assert ("goal_inputs" in a5_ids) == (goal in ("income", "rebound"))
    if a10_applies:
        funded = fb.probe_of(report, "A10", "funded_identity")
        assert funded["class"] == "testability" and funded["status"] == "NOT_TESTED"
        assert ("hedge_split" in {p["id"] for p in checks["A10"]["probes"]}) == (goal == "hedge")
    assert report["disposition"] in ("HOLD", "INSUFFICIENT_EVIDENCE")


def test_a3_not_applicable_only_for_justified_single_instrument(tmp_path):
    base = {"kind": "single_instrument", "name": "SYNTH", "justification": "one listed ETF"}
    na = _run(tmp_path / "a", "return", "standalone", base)
    assert next(c for c in na["checks"] if c["id"] == "A3")["applicability"] == "not_applicable"
    no_just = _run(tmp_path / "b", "return", "standalone", dict(base, justification=None))
    assert next(c for c in no_just["checks"] if c["id"] == "A3")["applicability"] == "applicable"
    panel = _run(
        tmp_path / "c",
        "return",
        "standalone",
        {"kind": "point_in_time_panel", "name": "P", "justification": None},
    )
    assert next(c for c in panel["checks"] if c["id"] == "A3")["applicability"] == "applicable"


def test_selection_adjusted_makes_trial_count_testability(tmp_path):
    case = fb.standard_case(tmp_path / "c", claim_over={"selection_adjusted": True})
    code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    probe = fb.probe_of(report, "A6", "trial_count")
    assert probe["class"] == "testability" and probe["status"] == "NOT_TESTED"
    assert report["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_unknown_trial_count_without_selection_adjustment_is_advancement(tmp_path):
    case = fb.standard_case(tmp_path / "c")
    _code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert fb.probe_of(report, "A6", "trial_count")["class"] == "advancement"
    assert fb.probe_of(report, "A6", "deflated_sharpe")["class"] == "optional"


def test_ml_component_makes_ablation_advancement(tmp_path):
    case = fb.standard_case(tmp_path / "c", claim_over={"has_ml_component": True})
    _code, report, _ = fb.run_cli(case.write(), tmp_path / "out")
    assert fb.probe_of(report, "A7", "ml_ablation")["class"] == "advancement"


def test_every_probe_has_class_status_and_valid_origin(tmp_path):
    report = _run(tmp_path, "return", "standalone")
    for check in report["checks"]:
        for probe in check["probes"]:
            assert probe["class"] in ("testability", "advancement", "optional", "info")
            assert probe["status"] in ("PASS", "WARN", "FAIL", "NOT_TESTED")
            assert probe["evidence_origin"] in (
                None,
                "reported",
                "imported",
                "independently_calculated",
                "replayed",
            )
            if probe["status"] == "PASS" and probe["evidence_origin"] == "reported":
                assert probe["id"] in ("declared_clock", "dividend_treatment")
