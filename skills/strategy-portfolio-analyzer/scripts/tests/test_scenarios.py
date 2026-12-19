"""Scenario expansion and comparison tests.

Acceptance mapping (PR 1):

| Checkbox item | Test |
|---|---|
| exact clone funded by reducing the original: same net portfolio before incremental costs | test_exact_clone_same_nav_before_costs |
| candidate identical to cash ties the cash alternative | test_cash_identical_candidate_ties_cash_alternative |
| multi-weight example preserves all alternatives, losers included | test_grid_retains_every_cell_including_losers |
| hindsight-selected scenarios are diagnostic and flagged | test_hindsight_scenarios_diagnostic_flagged |
"""

from __future__ import annotations

import math

import pytest
import spa_manifest as M
import spa_report as R
from spa_fixtures import DEFAULT_COSTS, funded, issue_workspace, make_workspace, synthetic_returns


def build(ws):
    model, errors = M.load(str(ws.path))
    assert errors == [], errors
    return model, R.build_analysis(model)


def by_id(analysis):
    return {s["id"]: s for s in analysis.report["scenarios"]}


@pytest.mark.parametrize("amount", [5e-7, 5e-14])
def test_a_positive_move_is_visible_in_both_reports(tmp_path, amount):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["moves"][0]["weight"] = amount
    ws.save()
    _, analysis = build(ws)
    row = by_id(analysis)["funded"]
    assert row["weights"]["cand"] == row["moves"][0]["weight"] == amount
    text = analysis.files["analysis.md"].decode()
    assert f"{amount * 100:.3g}% from equity to cand" in text
    assert f"cand {amount * 100:.3g}%" in text


def clone_workspace(tmp_path, bps=0.0, rebalance=None):
    eq = synthetic_returns(1, 60, 0.0006, 0.010)
    costs = {
        "incremental_turnover_bps": {"default": bps, "by_strategy": {}},
        "turnover_convention": "sum_abs_traded_notional",
        "initial_funding": "from_parent",
        "internal_strategy_costs": "included_in_net_returns",
    }
    return make_workspace(
        tmp_path,
        {"equity": eq, "clone": list(eq), "div": synthetic_returns(2, 60, 0.0002, 0.004)},
        {"equity": 0.6, "clone": 0.0, "div": 0.3, "cash": 0.1},
        cash={"mode": "declared_zero", "note": "zero"},
        costs=costs,
        rebalance=rebalance,
        scenarios=[funded("f", "clone", [{"from": "equity", "to": "clone", "weight": 0.1}])],
    )


def test_exact_clone_same_nav_before_costs(tmp_path):
    model, analysis = build(clone_workspace(tmp_path, bps=10.0))
    base, with_c = analysis.sims["base"], analysis.sims["f"]
    k0 = with_c["costs"][0]
    assert k0 == pytest.approx(0.001 * 10.0 * 2, rel=1e-9)  # 10 bps on both legs of 10.0
    for nb, nw in zip(with_c["nav_before_costs"], base["nav"]):
        assert nb == pytest.approx(nw, abs=1e-9)
    capital = model.capital
    assert base["nav"][0] == with_c["nav"][0] == capital  # the anchor row reports C (t=0 exception)
    for nb, nw in zip(base["nav"][1:], with_c["nav"][1:]):
        assert nw / nb == pytest.approx((capital - k0) / capital, abs=1e-12)


def test_exact_clone_daily_rebalance_before_costs_equal(tmp_path):
    model, analysis = build(clone_workspace(tmp_path, bps=0.0, rebalance={"policy": "daily"}))
    base, with_c = analysis.sims["base"], analysis.sims["f"]
    for a, b in zip(base["nav"], with_c["nav"]):
        assert a == pytest.approx(b, abs=1e-12)


def test_cash_identical_candidate_ties_cash_alternative(tmp_path):
    n = 50
    eq = synthetic_returns(5, n, 0.0005, 0.01)
    ws = make_workspace(
        tmp_path,
        {"equity": eq, "zero": [0.0] * n},
        {"equity": 0.9, "zero": 0.0, "cash": 0.1},
        cash={"mode": "declared_zero", "note": "zero"},
        scenarios=[funded("f", "zero", [{"from": "equity", "to": "zero", "weight": 0.1}])],
    )
    _model, analysis = build(ws)
    rows = by_id(analysis)
    diffs = rows["f"]["comparisons"]["cash_alternative"]["differences"]
    assert diffs, "comparison against the cash alternative is present"
    assert all(d["tie"] for d in diffs.values() if d["change"] is not None)
    # With fees only on the candidate leg, the difference equals that leg's fee.
    ws.manifest["costs"] = {
        "incremental_turnover_bps": {"default": 0.0, "by_strategy": {"zero": 10.0}},
        "turnover_convention": "sum_abs_traded_notional",
        "initial_funding": "from_parent",
        "internal_strategy_costs": "included_in_net_returns",
    }
    ws.save()
    _model, analysis = build(ws)
    f_cost = analysis.sims["f"]["costs"][0]
    alt_cost = analysis.sims["alt-cash-f"]["costs"][0]
    assert f_cost - alt_cost == pytest.approx(0.001 * 10.0, abs=1e-12)


def test_grid_retains_every_cell_including_losers(tmp_path):
    n = 60
    ws = make_workspace(
        tmp_path,
        {
            "equity": synthetic_returns(1, n, 0.0008, 0.010),
            "loser": synthetic_returns(2, n, -0.0010, 0.008),
        },
        {"equity": 1.0, "loser": 0.0, "cash": 0.0},
        cash={"mode": "declared_zero", "note": "zero"},
        extra={
            "grids": [
                {
                    "id": "lg",
                    "parent": "base",
                    "to": "loser",
                    "from": ["equity"],
                    "split": "pro_rata",
                    "amounts": [0.05, 0.10, 0.15, 0.20],
                    "selection": "predeclared",
                }
            ]
        },
    )
    _model, analysis = build(ws)
    rows = by_id(analysis)
    cells = [rows[f"g-lg-{k}"] for k in (1, 2, 3, 4)]
    assert [c["kind"] for c in cells] == ["grid_cell"] * 4
    base_ret = rows["base"]["metrics"]["total_return"]
    assert any(c["metrics"]["total_return"] < base_ret for c in cells)
    for k in (1, 2, 3, 4):
        assert f"alt-cash-g-lg-{k}" in rows
    order = [s["id"] for s in analysis.report["scenarios"]]
    assert order.index("g-lg-4") < order.index("alt-cash-g-lg-1")


def test_hindsight_scenarios_diagnostic_flagged(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["selection"] = "chosen_after_outcomes"
    ws.save()
    _model, analysis = build(ws)
    rows = by_id(analysis)
    assert rows["funded"]["selection_status"] == "chosen_after_outcomes"
    assert rows["funded"]["diagnostic"] is True
    findings = [f for f in analysis.report["findings"] if f["code"] == "selection_bias"]
    assert findings and "funded" in findings[0]["scenario_ids"]
    assert "funded" not in analysis.report["summary"]["scenario_ids"]
    assert "base" in analysis.report["summary"]["scenario_ids"]


def test_missing_selection_defaults_to_hindsight(tmp_path):
    ws = issue_workspace(tmp_path)
    del ws.manifest["scenarios"][1]["selection"]
    ws.save()
    model, _analysis = build(ws)
    row = [s for s in model.scenarios if s["id"] == "funded"][0]
    assert row["selection_status"] == "chosen_after_outcomes"


def test_generated_controls_and_stable_ids(tmp_path):
    ws = issue_workspace(tmp_path)
    model, _a = build(ws)
    first = [s["id"] for s in model.scenarios]
    ws.manifest["scenarios"] = [ws.manifest["scenarios"][1], ws.manifest["scenarios"][0]]
    # Parents must be defined first, so swap by keeping base first but add a second funded scenario.
    ws.manifest["scenarios"] = [
        ws.manifest["scenarios"][1],
        funded("second", "cand", [{"from": "equity", "to": "cand", "weight": 0.05}]),
        ws.manifest["scenarios"][0],
    ]
    ws.save()
    model2, _a2 = build(ws)
    assert "alt-cash-funded" in first
    ids2 = [s["id"] for s in model2.scenarios]
    assert "alt-cash-funded" in ids2 and "alt-cash-second" in ids2


def test_generated_id_collision_is_duplicate_id(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"].append(
        {
            "id": "alt-cash-funded",
            "label": "clash",
            "kind": "user_alternative",
            "parent": "base",
            "moves": [{"from": "equity", "to": "cash", "weight": 0.1}],
            "selection": "predeclared",
        }
    )
    ws.save()
    _model, errors = M.load(str(ws.path))
    assert "duplicate_id" in [e["code"] for e in errors]


def test_long_source_id_gets_hashed_control_id(tmp_path):
    ws = issue_workspace(tmp_path)
    long_id = "x" * 38
    ws.manifest["scenarios"][1]["id"] = long_id
    ws.save()
    model, errors = M.load(str(ws.path))
    assert errors == []
    gen = [s for s in model.scenarios if s["kind"] == "cash_alternative"][0]
    assert len(gen["id"]) <= 40 and gen["derived_for"] == long_id


def test_passive_alternative_generated(tmp_path):
    n = 40
    ws = make_workspace(
        tmp_path,
        {
            "equity": synthetic_returns(1, n, 0.0005, 0.01),
            "cand": synthetic_returns(2, n, 0.0003, 0.006),
            "spy": synthetic_returns(3, n, 0.0004, 0.009),
        },
        {"equity": 0.9, "cand": 0.0, "spy": 0.0, "cash": 0.1},
        roles={"spy": "passive_control"},
        cash={"mode": "declared_zero", "note": "zero"},
        passive={"strategy_id": "spy"},
        scenarios=[funded("f", "cand", [{"from": "equity", "to": "cand", "weight": 0.1}])],
    )
    model, analysis = build(ws)
    ids = [s["id"] for s in model.scenarios]
    assert "alt-passive-f" in ids
    passive = [s for s in model.scenarios if s["id"] == "alt-passive-f"][0]
    assert passive["weights"]["spy"] == pytest.approx(0.1)
    assert "passive_alternative" in by_id(analysis)["f"]["comparisons"]


@pytest.mark.parametrize("rule", ["pro_rata", "to_cash", "to_passive"])
def test_leave_one_out_funding_rules(tmp_path, rule):
    n = 40
    ws = make_workspace(
        tmp_path,
        {
            "a": synthetic_returns(1, n, 0.0005, 0.01),
            "b": synthetic_returns(2, n, 0.0003, 0.006),
            "c": synthetic_returns(3, n, 0.0002, 0.004),
            "spy": synthetic_returns(4, n, 0.0004, 0.009),
        },
        {"a": 0.5, "b": 0.3, "c": 0.1, "spy": 0.0, "cash": 0.1},
        roles={"spy": "passive_control"},
        cash={"mode": "declared_zero", "note": "zero"},
        passive={"strategy_id": "spy"},
        extra={"leave_one_out": {"funding_rule": rule, "selection": "predeclared"}},
    )
    model, _analysis = build(ws)
    loo = {s["removed"]: s for s in model.scenarios if s["kind"] == "leave_one_out"}
    assert set(loo) == {"a", "b", "c", "spy"} - {"spy"}
    a = loo["a"]["weights"]
    assert a["a"] == pytest.approx(0.0)
    assert math.fsum(a.values()) == pytest.approx(1.0, abs=1e-12)
    if rule == "pro_rata":
        assert a["b"] == pytest.approx(0.3 + 0.5 * 0.3 / 0.4)
        assert a["cash"] == pytest.approx(0.1)
    elif rule == "to_cash":
        assert a["cash"] == pytest.approx(0.6)
    else:
        assert a["spy"] == pytest.approx(0.5)


def test_grid_pro_rata_and_equal_splits(tmp_path):
    n = 40
    base = {
        "a": synthetic_returns(1, n, 0.0005, 0.01),
        "b": synthetic_returns(2, n, 0.0003, 0.006),
        "cand": synthetic_returns(3, n, 0.0002, 0.004),
    }
    grids = [
        {
            "id": "p",
            "parent": "base",
            "to": "cand",
            "from": ["a", "b"],
            "split": "pro_rata",
            "amounts": [0.1],
            "selection": "predeclared",
        },
        {
            "id": "e",
            "parent": "base",
            "to": "cand",
            "from": ["a", "b"],
            "split": "equal",
            "amounts": [0.1],
            "selection": "predeclared",
        },
    ]
    ws = make_workspace(
        tmp_path,
        base,
        {"a": 0.6, "b": 0.2, "cand": 0.0, "cash": 0.2},
        cash={"mode": "declared_zero", "note": "zero"},
        extra={"grids": grids},
    )
    model, _analysis = build(ws)
    rows = {s["id"]: s for s in model.scenarios}
    p, e = rows["g-p-1"]["weights"], rows["g-e-1"]["weights"]
    assert p["a"] == pytest.approx(0.6 - 0.075) and p["b"] == pytest.approx(0.2 - 0.025)
    assert e["a"] == pytest.approx(0.55) and e["b"] == pytest.approx(0.15)
    assert p["cand"] == pytest.approx(0.1)


def test_scenario_order_does_not_change_results(tmp_path):
    ws = issue_workspace(tmp_path)
    _m, a1 = build(ws)
    one = {s["id"]: s["metrics"] for s in a1.report["scenarios"]}
    ws.manifest["scenarios"].append(
        funded("third", "cand", [{"from": "equity", "to": "cand", "weight": 0.2}])
    )
    ws.save()
    _m, a2 = build(ws)
    two = {s["id"]: s["metrics"] for s in a2.report["scenarios"]}
    for sid, metrics in one.items():
        assert two[sid] == metrics


def test_default_costs_constant_is_a_valid_shape():
    assert DEFAULT_COSTS["turnover_convention"] == "sum_abs_traded_notional"
