"""Disposition rules: first matching rule, exactly one outcome, fallback never fires."""

import itertools

import auditor_disposition as disp
import pytest
from auditor_probe import B, build_check, make_probe

EXTRA = {
    "none": [],
    "hold": ["HOLD"],
    "insufficient": ["INSUFFICIENT_EVIDENCE"],
    "invalid": ["INVALID_BACKTEST"],
    "mixed": ["HOLD", "INSUFFICIENT_EVIDENCE"],
}
STOP = ("met_predeclared", "met_retrospective", "not_met")
STATE = ("all_pass", "adv_not_tested", "adv_warn", "optional_fail_invalid", "info_only")
MODES = ("quick_review", "standard_audit", "full_audit")
DECLARED = ("both_pass", "clock_warn", "dividend_fail")


def _state_probe(state):
    if state == "adv_not_tested":
        return make_probe("p_adv", "advancement", "NOT_TESTED", reason="missing")
    if state == "adv_warn":
        return make_probe("p_adv", "advancement", "WARN", "reported", reason="weak")
    if state == "optional_fail_invalid":
        return make_probe(
            "p_opt",
            "optional",
            "FAIL",
            "imported",
            reason="leak",
            blockers=B("leak", "INVALID_BACKTEST"),
        )
    if state == "info_only":
        return make_probe("p_info", "info", "NOT_TESTED", reason="context only")
    return make_probe("p_ok", "advancement", "PASS", "independently_calculated")


def _declared_probes(declared):
    clock = (
        make_probe(
            "declared_clock",
            "advancement",
            "WARN",
            "reported",
            reason="same bar",
            blockers=("same_bar_execution_declared", "HOLD"),
        )
        if declared == "clock_warn"
        else make_probe("declared_clock", "advancement", "PASS", "reported", pass_basis="declared")
    )
    dividend = (
        make_probe(
            "dividend_treatment",
            "advancement",
            "FAIL",
            "reported",
            reason="differs",
            blockers=("total_return_mismatch", "INSUFFICIENT_EVIDENCE"),
        )
        if declared == "dividend_fail"
        else make_probe(
            "dividend_treatment", "advancement", "PASS", "reported", pass_basis="declared"
        )
    )
    return [clock, dividend]


def _expected(extra, stop, state, mode, frozen, declared):
    invalid = extra == "invalid" or state == "optional_fail_invalid"
    insufficient = (
        extra in ("insufficient", "mixed") or mode == "quick_review" or declared == "dividend_fail"
    )
    hold = (
        extra in ("hold", "mixed")
        or state in ("adv_not_tested", "adv_warn")
        or declared == "clock_warn"
        or not frozen
        or stop == "met_retrospective"
    )
    if invalid:
        return "INVALID_BACKTEST"
    if insufficient:
        return "INSUFFICIENT_EVIDENCE"
    if stop == "met_predeclared":
        return "ARCHIVE"
    if hold:
        return "HOLD"
    return "SHADOW_REVIEW_CANDIDATE"


CASES = list(itertools.product(EXTRA, STOP, STATE, MODES, (True, False), DECLARED))


@pytest.mark.parametrize("extra,stop,state,mode,frozen,declared", CASES)
def test_exactly_one_disposition_per_class(extra, stop, state, mode, frozen, declared):
    probes = _declared_probes(declared) + [_state_probe(state)]
    record, blockers, _missing = build_check("A2", "t", probes)
    for i, floor in enumerate(EXTRA[extra]):
        blockers.append(
            {
                "code": f"extra{i}",
                "check_id": None,
                "probe_id": None,
                "floor": floor,
                "message": "x",
                "artifact_id": None,
                "affected": [],
            }
        )
    stops = [
        {
            "kind": "risk_limit_breached",
            "met": stop != "not_met",
            "predeclared": stop == "met_predeclared",
            "note": "",
        }
    ]
    dctx = {
        "achieved_mode": mode,
        "rule_frozen": frozen,
        "criteria_retrospective": [],
        "stop_rules": stops,
    }
    all_blockers = blockers + disp.global_blockers(dctx)
    result, listed = disp.decide(all_blockers, [record], dctx)
    assert result in disp.DISPOSITIONS
    assert result == _expected(extra, stop, state, mode, frozen, declared)
    assert "disposition_fallback" not in [b["code"] for b in listed]
    assert len(listed) == len(all_blockers)  # every blocker stays listed


def test_fallback_keeps_output_safe_when_guarantee_is_broken():
    probe = make_probe("p", "advancement", "NOT_TESTED", reason="x", blockers=None)
    record, blockers, _ = build_check("A2", "t", [probe])
    dctx = {
        "achieved_mode": "standard_audit",
        "rule_frozen": True,
        "criteria_retrospective": [],
        "stop_rules": [],
    }
    result, listed = disp.decide(blockers, [record], dctx)
    assert result == "HOLD"
    assert [b["code"] for b in listed] == ["disposition_fallback"]


def test_criteria_retrospective_blocks_with_hold():
    dctx = {
        "achieved_mode": "standard_audit",
        "rule_frozen": True,
        "criteria_retrospective": ["primary_metric"],
        "stop_rules": [],
    }
    blockers = disp.global_blockers(dctx)
    assert [b["code"] for b in blockers] == ["criteria_retrospective"]
    result, _ = disp.decide(blockers, [], dctx)
    assert result == "HOLD"


def test_na_check_probes_are_ignored():
    from auditor_probe import not_applicable_check

    dctx = {
        "achieved_mode": "standard_audit",
        "rule_frozen": True,
        "criteria_retrospective": [],
        "stop_rules": [],
    }
    result, _ = disp.decide([], [not_applicable_check("A10", "t", "reason")], dctx)
    assert result == "SHADOW_REVIEW_CANDIDATE"
