"""Offline fills, binding checks, ranking inputs and cross-skill exchange tests."""

from __future__ import annotations

import math
import sys
from copy import deepcopy
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from gs_common import digest
from gs_evaluate import evaluate, handoff, make_request, make_result, score, verify


def _case(opens, entry, holding=1, bps=0):
    sessions = []
    for i, price in enumerate(opens):
        day = f"2025-01-{i + 1:02d}"
        sessions.append(
            {
                "session": day,
                "decision_at": f"{day}T16:01:00-05:00",
                "states": {"a": "TRUE" if i in entry else "FALSE", "b": "TRUE"},
                "bar": [price] * 4,
            }
        )
    plan = {
        "family_id": "example",
        "revision_id": "revision-1",
        "instrument": "FAKE",
        "calendar": "artificial",
        "price_basis": "fictional",
        "capital": 101,
        "currency": "USD",
        "annualization": 252,
        "minimum_round_trips": 1,
        "costs": {"fee_bps": bps * 0.25, "slippage_bps": bps * 0.75},
        "seeds": {"genetic": 7, "random": 13},
        "sessions": sessions,
    }
    plan["plan_sha256"] = digest(plan)
    rule = {"rule_id": "sample-1", "conditions": ["a", "b"], "holding_sessions": holding}
    fold = {"id": "test", "start": sessions[0]["session"], "end": sessions[-1]["session"]}
    return plan, rule, fold


def _run(plan, rule, fold):
    req = make_request(plan, rule, fold, "trial", 7)
    result = evaluate(plan, req, rule, fold)
    return req, result, verify(plan, req, rule, fold, result)


def test_net_round_trip_earns_gap_only_to_exit_open():
    case = _case([90, 100, 103], {0}, bps=100)
    sessions = case[0]["sessions"]
    sessions[1]["bar"] = [100, 101, 100, 101]
    sessions[2]["bar"] = [103, 110, 99, 110]
    req, res, obs = _run(*case)
    assert req["period"] == {"start": "2025-01-01", "end": "2025-01-03"}
    enter, leave = res["payload"]["rows"]
    assert enter[1:] == pytest.approx([0, 100 / 101, 1, 1 / 101])
    assert leave[1:] == pytest.approx([0.97 / 101, 103 / 101, 0, 1.03 / 101])
    assert obs["round_trips"] == 1 and obs["unknown"] == 0
    assert obs["ledger"][0]["decision_at"] == sessions[0]["decision_at"]
    assert obs["ledger"][0]["entry_open"] == 100
    assert obs["ledger"][0]["exit_open"] == 103
    assert obs["ledger"][0]["net_return"] == pytest.approx(0.97 / 101)
    assert obs["sharpe"] == pytest.approx(math.sqrt(252 / 2))
    assert obs["drawdown"] == 0


def test_holding_interval_suppresses_adds_and_purges_crossing_trades():
    case = _case([12, 10, 11, 9, 11, 12, 13], set(range(7)), holding=2)
    _, res, obs = _run(*case)
    assert obs["round_trips"] == 2
    assert obs["drawdown"] == pytest.approx(1 - 9 / 11)
    assert [row[3] for row in res["payload"]["rows"]] == [1, 1, 0, 1, 1, 0]
    assert obs["ledger"][1]["entry_open"] == 11
    fold = {**case[2], "end": "2025-01-06"}
    _, res, obs = _run(case[0], case[1], fold)
    assert obs["round_trips"] == 1 and obs["purged"] >= 1
    assert res["payload"]["rows"][-1][1:] == [0, 0, 0, 0]
    assert res["payload"]["missed_fills"] == 0


def test_three_state_and_and_warmup_exclusion():
    case = _case([999, 10, 20, 40, 60, 30, 40], set(range(7)))
    sessions = case[0]["sessions"]
    case[2]["start"] = sessions[1]["session"]
    sessions[1]["states"]["a"] = "UNKNOWN"
    sessions[2]["states"]["b"] = "FALSE"
    sessions[3]["states"]["b"] = "UNKNOWN"
    _, res, obs = _run(*case)
    assert len(res["payload"]["rows"]) == 5
    assert obs["unknown"] == 2
    assert obs["round_trips"] == 1
    assert obs["ledger"][0]["entry_open"] == 30


def test_two_mild_gains_lose_to_one_larger_gain_after_costs():
    prices = [100, 100, 101, 100, 101, 100, 101.8]

    def run(entries, bps):
        return _run(*_case(prices, entries, bps=bps))[2]["sharpe"]

    assert run({0, 2}, 0) > run({4}, 0)
    assert run({0, 2}, 50) < run({4}, 50)


@pytest.mark.parametrize("where", [0, 1, 2, 3])
def test_any_missing_price_fails_whole_fold_including_idle_rows(where):
    case = _case([10, 10, 11, 12], {0})
    case[0]["sessions"][where]["bar"] = None
    _, res, obs = _run(*case)
    assert res["status"] == "failed"
    assert res["payload"] == {"error": "missing_price"}
    assert score([obs], 1) is None
    with pytest.raises(ValueError):
        handoff(*case, res)


@pytest.mark.parametrize(
    "prices,entries",
    [
        ([10, 10, 10], {0}),
        ([10, 12, 15], set()),
        ([1, 1, 2], {0}),
    ],
)
def test_constant_return_or_minimum_round_trips(prices, entries):
    obs = _run(*_case(prices, entries))[2]
    assert score([obs], 2) is None
    if prices[-1] != 2:
        assert obs["sharpe"] is None and score([obs], 1) is None


def test_median_worst_drawdown_and_invalid_folds():
    a = {"sharpe": 2.0, "drawdown": 0.2, "round_trips": 3}
    b = {"sharpe": -0.5, "drawdown": 0.3, "round_trips": 2}
    assert score([a, b], 2) == {"median_sharpe": 0.75, "worst_drawdown": 0.3}
    assert score([a, b, a], 1) == {"median_sharpe": 2, "worst_drawdown": 0.3}
    assert score([], 1) is None
    for bad in ({"round_trips": 0}, {"sharpe": None}, {"sharpe": math.inf}, {"drawdown": math.nan}):
        assert score([a, {**b, **bad}], 1) is None


@pytest.mark.parametrize(
    "field,value",
    [
        ("seed", 1),
        ("capital", 124),
        ("rule_sha256", "x"),
        ("plan_sha256", "x"),
        ("run_id", "x"),
        ("data_cutoff", "2025-01-01"),
    ],
)
def test_changed_request_rejected_even_if_rehashed(field, value):
    plan, rule, fold = _case([1, 1, 2], {0})
    req = make_request(plan, rule, fold, "trial", 7)
    req[field] = value
    del req["request_sha256"]
    req["request_sha256"] = digest(req)
    with pytest.raises(ValueError):
        evaluate(plan, req, rule, fold)


@pytest.mark.parametrize(
    "field,value",
    [
        ("states", {"a": "TRUE", "b": "FALSE"}),
        ("decision_at", "2025-01-01T16:02:00-05:00"),
        ("annualization", 365),
        ("minimum_round_trips", 2),
    ],
)
def test_request_rejects_mutated_plan_inputs_with_stale_hash(field, value):
    plan, rule, fold = _case([10, 10, 11], {0})
    req, result, _ = _run(plan, rule, fold)
    target = plan if field in plan else plan["sessions"][0]
    target[field] = value
    changed = make_request(plan, rule, fold, "trial", 7)
    assert changed["data_sha256"] == req["data_sha256"]
    assert changed["request_sha256"] != req["request_sha256"]
    with pytest.raises(ValueError, match="request mismatch"):
        evaluate(plan, req, rule, fold)
    with pytest.raises(ValueError, match="request mismatch"):
        verify(plan, req, rule, fold, result)
    with pytest.raises(ValueError, match="does not match"):
        handoff(plan, rule, fold, result)


def test_request_only_reads_decisions_for_this_rule_and_fold():
    plan, rule, fold = _case([10, 10, 11, 12], {0})
    fold["end"] = plan["sessions"][2]["session"]
    req, result, _ = _run(plan, rule, fold)
    plan["sessions"][0]["states"]["unused"] = "UNKNOWN"
    for session in plan["sessions"][2:]:
        del session["states"], session["decision_at"]
    assert evaluate(plan, req, rule, fold) == result


@pytest.mark.parametrize(
    "column,value",
    [
        (0, "2026-01-01"),
        (1, 0.9),
        (2, 0.99),
        (3, False),
        (4, 1),
    ],
)
def test_rehashed_result_needs_every_dated_field_to_match(column, value):
    plan, rule, fold = _case([1, 1, 2], {0})
    req, result, _ = _run(plan, rule, fold)
    payload = deepcopy(result["payload"])
    payload["rows"][0][column] = value
    with pytest.raises(ValueError):
        verify(plan, req, rule, fold, make_result(req, payload))


def test_failure_codes_responses_and_seed_boundaries():
    plan, rule, fold = _case([1, 1, 2], {0})
    req, res, _ = _run(plan, rule, fold)
    second = make_request(plan, rule, fold, "other", 13)
    assert req["run_id"] != second["run_id"]
    assert req["request_sha256"] != second["request_sha256"]
    with pytest.raises(ValueError):
        verify(plan, second, rule, fold, res)
    fail = make_result(req, {"error": "service_down"})
    obs = verify(plan, req, rule, fold, fail)
    assert obs["reason"] == "service_down" and obs["sharpe"] is None
    for payload in [{"error": "bad code"}, {"error": "disconnected", "rows": []}, {"rows": []}]:
        with pytest.raises(ValueError):
            verify(plan, req, rule, fold, make_result(req, payload))


def test_nonzero_constant_returns_with_roundoff_are_unscored():
    plan, rule, fold = _case([1, 1, 1.21], {0})
    plan["sessions"][1]["bar"] = [1, 1.1, 1, 1.1]
    _, _, summary = _run(plan, rule, fold)
    assert summary["round_trips"] == 1
    assert summary["reason"] == "undefined_sharpe"
    assert score([summary], 1) is None


def test_breaching_evaluation_return_bound_is_an_explicit_failure():
    case = _case([10, 1, 12], {0})
    _, result, summary = _run(*case)
    assert result["payload"] == {"error": "invalid_net_path"}
    assert summary["sharpe"] is None


def test_unknown_state_string_rejected():
    case = _case([10, 10, 11], {0})
    case[0]["sessions"][0]["states"]["a"] = "MAYBE"
    with pytest.raises(ValueError, match="state"):
        _run(*case)


@pytest.mark.parametrize(
    "variant",
    [
        {"kind": "execution_delay"},
        {"kind": "baseline", "extra": True},
        {"kind": "adjacent_parameter", "parameter": "holding_sessions", "value": 0},
        {"kind": "adjacent_parameter", "parameter": "holding_sessions", "value": True},
        {"kind": "adjacent_parameter", "parameter": "holding_sessions", "value": 4},
    ],
)
def test_handoff_refuses_unrepresented_variants(variant):
    from gs_evaluate import sensitivity_payload

    with pytest.raises(ValueError, match="variant"):
        sensitivity_payload(*_case([1, 2, 3], {0}), variant)


@pytest.mark.parametrize("holding,expected", [(1, 2), (2, 3)])
def test_frozen_study_matches_sibling_exchange_and_reruns(monkeypatch, holding, expected):
    monkeypatch.syspath_prepend(str(HERE.parents[1] / "strategy-robustness-tester" / "scripts"))
    import srt_evaluate
    import srt_plan
    from gs_evaluate import sensitivity_payload

    case = _case([11, 10, 12, 14, 13, 12], {0, 3}, holding=holding, bps=2)
    request, result, _ = _run(*case)
    assert srt_plan.make_result(request, result["payload"]) == result
    study = handoff(*case, result)["study"]
    prepared = srt_plan.prepare(study)
    assert prepared["counts"]["requested"] == expected
    base = prepared["cells"][0]["request"]
    assert set(base) == set(request)
    for field in (
        "rule_sha256",
        "comparator_sha256",
        "calendar_sha256",
        "data_sha256",
        "costs",
        "runner_version",
    ):
        assert base[field] == request[field]
    results = []
    for cell in prepared["cells"]:
        if cell["request"]:
            payload = sensitivity_payload(*case, cell["variant"])
            results.append(srt_plan.make_result(cell["request"], payload))
    report = srt_evaluate.evaluate(prepared, results)
    assert report["status"] == "COMPLETE" and report["baseline_match"] is True
    assert report["counts"]["completed"] == expected


def test_frozen_net_path_matches_portfolio_analyzer(monkeypatch):
    monkeypatch.syspath_prepend(str(HERE.parents[1] / "strategy-portfolio-analyzer" / "scripts"))
    import spa_series

    case = _case([11, 10, 12, 14, 13, 12], {0, 3}, bps=2)
    _, result, _ = _run(*case)
    data = handoff(*case, result)
    csv = spa_series.parse_series_csv(data["series_csv"].encode("utf-8"))
    meta = {
        "value_column": "net_return",
        "basis": "net",
        "flow_treatment": "none",
        "initial_capital": 101,
        "start_date": case[2]["start"],
    }
    probes, rows = spa_series.validate_series(
        meta, csv, spa_series.Calendar("all_days"), None, set()
    )
    assert not [p for p in probes if p["status"] == "FAIL"]
    assert [[d.isoformat(), rate] for d, rate, _ in rows] == data["study"]["baseline"]


def test_foreign_result_refused_for_handoff():
    plan, rule, fold = _case([10, 10, 11], {0})
    _, result, _ = _run(plan, rule, fold)
    with pytest.raises(ValueError, match="match"):
        handoff(plan, {**rule, "holding_sessions": 2}, fold, result)
