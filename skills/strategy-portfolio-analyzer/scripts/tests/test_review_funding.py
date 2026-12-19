"""PR 1087 regressions for declared balances, funding trades and disclosures."""

from __future__ import annotations

import csv
import math

import pytest
import spa_manifest as M
import spa_report as R
from spa_fixtures import funded, issue_workspace, make_workspace


def analyze(ws):
    ws.save()
    model, errors = M.load(str(ws.path))
    assert not errors, errors
    return R.build_analysis(model)


def small_sleeve(tmp_path, weight=5e-7):
    return make_workspace(
        tmp_path,
        {"a": [-0.1, 0.1], "b": [0.1, -0.1], "c": [0.1, -0.1]},
        {"a": 1 - weight, "b": weight, "c": 0.0, "cash": 0.0},
        cash={"mode": "declared_zero", "note": "zero yield"},
        scenarios=[funded("f", "c", [{"from": "a", "to": "c", "weight": 0.1}])],
        capital=100_000_000.0,
        extra={"tolerances": {"weight_sum_tolerance": 1e-6}},
    )


@pytest.mark.parametrize("weight", [5e-7, 5e-14])
def test_small_untouched_balance_is_not_traded(tmp_path, weight):
    analysis = analyze(small_sleeve(tmp_path, weight))
    for sid in ("f", "alt-cash-f"):
        lines = analysis.files[f"audit_trail/{sid}_weights.csv"].decode().splitlines()
        anchor = next(csv.DictReader(lines))
        assert float(anchor["trade_b"]) == 0.0
        assert float(anchor["weight_b"]) == weight


def test_positive_parent_position_counts_for_clone_detection(tmp_path):
    analysis = analyze(small_sleeve(tmp_path))
    row = next(s for s in analysis.report["scenarios"] if s["id"] == "f")
    assert row["diversification"] == "none: candidate duplicates b"


@pytest.mark.parametrize("weight", [5e-7, 5e-14])
def test_small_move_reaches_an_empty_destination(tmp_path, weight):
    ws = small_sleeve(tmp_path)
    ws.manifest["scenarios"][1]["moves"][0]["weight"] = weight
    rows = {s["id"]: s for s in analyze(ws).model.scenarios}
    assert rows["f"]["weights"]["c"] == weight
    assert rows["alt-cash-f"]["weights"]["cash"] == weight


def test_small_holdings_are_removed_and_redistributed_in_pro_rata_controls(tmp_path):
    ws = small_sleeve(tmp_path)
    ws.manifest["leave_one_out"] = {"funding_rule": "pro_rata", "selection": "predeclared"}
    rows = {s["id"]: s for s in analyze(ws).model.scenarios}
    assert rows["loo-a"]["weights"]["b"] == 1.0
    assert rows["loo-b"]["weights"]["a"] == 1.0
    assert rows["loo-b"]["weights"]["b"] == 0.0


def test_sum_tolerance_does_not_allow_overspending(tmp_path):
    ws = small_sleeve(tmp_path)
    ws.manifest["scenarios"][1]["moves"][0] = {"from": "b", "to": "c", "weight": 8e-7}
    ws.save()
    _, errors = M.load(str(ws.path))
    assert any(e["path"] == "scenarios[1].moves" for e in errors)


def test_exact_sum_accepts_decimal_move_arithmetic_but_rejects_a_real_difference(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["tolerances"] = {"weight_sum_tolerance": 0}
    child = ws.manifest["scenarios"][1]
    child["moves"][0]["from"] = "div"
    child["weights"] = {"equity": 0.6, "div": 0.2, "cand": 0.1, "cash": 0.1}
    assert analyze(ws).report["scenarios"][1]["weights"] == child["weights"]

    child["weights"]["div"] += 5e-10
    ws.save()
    _, errors = M.load(str(ws.path))
    assert any(e["code"] == "weights_sum_invalid" for e in errors)

    child["weights"]["cand"] -= 5e-10
    ws.save()
    _, errors = M.load(str(ws.path))
    assert any(e["code"] == "undeclared_funding" for e in errors)


def test_exact_sum_cross_check_includes_intermediate_balances(tmp_path):
    ws = small_sleeve(tmp_path, weight=0.0)
    ws.manifest["tolerances"]["weight_sum_tolerance"] = 0
    child = ws.manifest["scenarios"][1]
    child.update(
        kind="user_alternative",
        moves=[
            {"from": "a", "to": "b", "weight": 0.15},
            {"from": "b", "to": "c", "weight": 0.14},
        ],
        weights={"a": 0.85, "b": 0.01, "c": 0.14, "cash": 0.0},
    )
    assert analyze(ws).report["scenarios"][1]["weights"] == child["weights"]


def test_explicit_funded_total_disclosed_once_and_moves_remain_authoritative(tmp_path):
    ws = issue_workspace(tmp_path)
    given = {"equity": 0.5, "div": 0.3, "cand": 0.1000000005, "cash": 0.1}
    ws.manifest["scenarios"][1]["weights"] = given
    ws.manifest["scenarios"].append(
        funded("other", "cand", [{"from": "div", "to": "cand", "weight": 0.1}])
    )
    analysis = analyze(ws)
    block = analysis.report["assumptions"]["weight_renormalization"]
    assert block["rescaled"] == [
        {"scenario_id": "funded", "declared_total": math.fsum(given.values())}
    ]
    assert analysis.model.scenarios[1]["weights"]["cand"] == 0.1


@pytest.mark.parametrize("count", [73, 2000])
def test_repeated_transfers_exhaust_the_source_without_overdrawing_it(tmp_path, count):
    ws = small_sleeve(tmp_path, weight=0.0)
    ws.manifest["scenarios"][1]["moves"] = [{"from": "a", "to": "c", "weight": 1 / count}] * count
    rows = {s["id"]: s for s in analyze(ws).model.scenarios}
    assert rows["f"]["weights"]["a"] == 0.0
    assert rows["f"]["weights"]["c"] == 1.0
    assert rows["alt-cash-f"]["weights"]["cash"] == 1.0


def test_later_credits_cannot_fund_earlier_transfers(tmp_path):
    ws = small_sleeve(tmp_path)
    ws.manifest["scenarios"][1].update(
        kind="user_alternative",
        moves=[
            {"from": "b", "to": "c", "weight": 0.1},
            {"from": "a", "to": "b", "weight": 0.1},
        ],
    )
    ws.save()
    _, errors = M.load(str(ws.path))
    assert any(e["path"] == "scenarios[1].moves" for e in errors)


def test_pro_rata_control_preserves_a_tiny_last_peer(tmp_path):
    ws = small_sleeve(tmp_path)
    ws.manifest["scenarios"][0]["weights"] = {"a": 0.5, "b": 0.5, "c": 1e-18, "cash": 0}
    ws.manifest["leave_one_out"] = {"funding_rule": "pro_rata", "selection": "predeclared"}
    row = next(s for s in analyze(ws).model.scenarios if s["id"] == "loo-a")
    assert row["weights"]["a"] == 0.0
    assert row["weights"]["c"] == 2e-18
    assert row["moves"][-1]["weight"] == 1e-18


def test_partially_spent_source_keeps_its_roundoff_scale_across_credits(tmp_path):
    ws = small_sleeve(tmp_path, weight=0.3)
    child = ws.manifest["scenarios"][1]
    child.update(
        kind="user_alternative",
        moves=[
            {"from": "a", "to": "b", "weight": 0.68},
            {"from": "b", "to": "a", "weight": 0.01},
            {"from": "a", "to": "c", "weight": 0.03},
        ],
    )
    assert analyze(ws).model.scenarios[1]["weights"]["a"] == 0.0


def test_child_and_grid_can_spend_parent_remainder_including_controls(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["moves"] = [{"from": "div", "to": "cand", "weight": 0.28}]
    ws.manifest["scenarios"].append(
        funded("child", "cand", [{"from": "div", "to": "cand", "weight": 0.02}], "funded")
    )
    ws.manifest["grids"] = [
        {
            "id": "rest",
            "parent": "funded",
            "to": "cand",
            "from": ["div"],
            "amounts": [0.02],
            "split": "equal",
            "selection": "predeclared",
        }
    ]
    rows = {s["id"]: s["weights"] for s in analyze(ws).model.scenarios}
    for sid in ("child", "g-rest-1"):
        assert rows[sid]["div"] == rows["alt-cash-" + sid]["div"] == 0.0
        assert rows[sid]["cand"] == pytest.approx(0.3)
        assert rows["alt-cash-" + sid]["cash"] == pytest.approx(0.12)
    assert rows["hold-funded"]["div"] == pytest.approx(0.02)

    ws.manifest["scenarios"][2]["moves"][0]["weight"] = 0.0200001
    ws.save()
    _, errors = M.load(str(ws.path))
    assert any(e["path"] == "scenarios[2].moves" for e in errors)


def test_inherited_roundoff_covers_unchanged_sleeves_in_child_weight_check(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["tolerances"] = {"weight_sum_tolerance": 0}
    ws.manifest["scenarios"][1]["moves"] = [{"from": "div", "to": "cand", "weight": 0.28}]
    ws.manifest["scenarios"].append(
        funded(
            "child",
            "cand",
            [{"from": "equity", "to": "cand", "weight": 0.02}],
            "funded",
            weights={"equity": 0.58, "div": 0.02, "cand": 0.3, "cash": 0.1},
        )
    )
    rows = analyze(ws).model.scenarios
    assert rows[2]["weights"]["div"] == rows[1]["weights"]["div"]


def test_replenished_child_does_not_inherit_depleted_balance_roundoff(tmp_path):
    ws = small_sleeve(tmp_path, weight=0.0)
    ws.manifest["scenarios"][1]["moves"][0]["weight"] = 1.0
    ws.manifest["scenarios"].append(
        funded("refill", "a", [{"from": "c", "to": "a", "weight": 1e-16}], "f")
    )
    ws.manifest["scenarios"].append(
        funded("child", "c", [{"from": "a", "to": "c", "weight": 5e-17}], "refill")
    )
    assert analyze(ws).model.scenarios[3]["weights"]["a"] == 5e-17


def test_replenished_source_uses_the_new_balance_for_roundoff(tmp_path):
    ws = small_sleeve(tmp_path, weight=0.0)
    ws.manifest["scenarios"][1].update(
        kind="user_alternative",
        moves=[
            {"from": "a", "to": "b", "weight": 1.0},
            {"from": "b", "to": "a", "weight": 1e-16},
            {"from": "a", "to": "c", "weight": 5e-17},
        ],
    )
    assert analyze(ws).model.scenarios[1]["weights"]["a"] == 5e-17


def test_small_cash_position_still_requires_an_assumption(tmp_path):
    ws = make_workspace(
        tmp_path,
        {"a": [0.1, -0.1]},
        {"a": 0.9999995, "cash": 5e-7},
        extra={"tolerances": {"weight_sum_tolerance": 1e-6}},
    )
    _, errors = M.load(str(ws.path))
    assert any(e["code"] == "cash_assumption_missing" for e in errors)


def test_roundoff_in_a_transfer_leaves_other_sleeves_exactly_unchanged(tmp_path):
    ws = issue_workspace(tmp_path)
    ws.manifest["scenarios"][1]["moves"][0]["weight"] = 0.05
    analysis = analyze(ws)
    trades = analysis.sims["funded"]["rows"][0]["trades"]
    assert trades[1] == trades[3] == 0.0
