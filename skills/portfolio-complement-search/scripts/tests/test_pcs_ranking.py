"""Check screens and CSV fields with the analyzer's published fictional report."""

import csv
import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from pcs_ranking import rank, write_csv

EXAMPLE = (
    SCRIPTS.parents[1]
    / "strategy-portfolio-analyzer/assets/examples/issue-60-30-10/expected/analysis.json"
)


def cell(sid):
    return dict(
        scenario_id=sid,
        funding_id="equity",
        candidate="cand",
        weight=0.1,
        trial_id=f"trial-{sid}",
        run_id=f"run-{sid}",
    )


@pytest.fixture
def study():
    analysis = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    index = {s["id"]: s for s in analysis["scenarios"]}
    plan = {
        "base_weights": index["base"]["weights"],
        "cells": [cell("funded")],
        "predeclared": True,
        "screen": {
            "order": ["sharpe", "max_drawdown"],
            "tie_break": "scenario_id",
            "shortlist_size": 1,
            "minimum_days": 25,
            "exclude_clones": True,
            "required_comparisons": ["base"],
            "min_sharpe_gain": 0,
            "max_drawdown_increase": 0,
        },
    }
    return plan, analysis, index["funded"]


def test_comparison_units_and_explicit_cash_and_passive_failures(study, tmp_path):
    plan, analysis, scenario = study
    plan["screen"]["required_comparisons"] += ["cash_alternative", "passive_alternative"]
    report = rank(plan, analysis)
    assert report["status"] == "NO_SURVIVOR"
    assert report["cells"][0]["reasons"] == [
        "limit_breach:max_drawdown",
        "sharpe_gain_below_minimum:cash_alternative",
        "sharpe_gain_below_minimum:passive_alternative",
    ]
    path = tmp_path / "results.csv"
    write_csv(path, report)
    with path.open(encoding="utf-8", newline="") as stream:
        (row,) = csv.DictReader(stream)
    assert float(row["delta_max_drawdown_vs_base"]) == -0.018287640408
    assert float(row["delta_sharpe_vs_cash_alternative"]) == -0.0790792049
    assert float(row["total_costs"]) == scenario["metrics"]["total_costs"]
    assert json.loads(row["stress_vs_base"])["windows"][0]["days"] == 10
    peers = json.loads(row["correlations"])
    assert set(peers) == {"div", "equity"}
    assert peers["equity"]["full"]["n"] == scenario["metrics"]["return_count"]
    assert peers["div"]["both_active"] is None
    assert "uncertain_holdings:div" in row["flags"]


@pytest.mark.parametrize(("first", "shortlist"), [("sharpe", "a"), ("max_drawdown", "d")])
def test_equal_coordinates_survive_frontier_and_rank_by_stable_id(study, first, shortlist):
    plan, analysis, scenario = study
    if first == "max_drawdown":
        plan["screen"]["order"].reverse()
    plan["cells"].clear()
    for sid, sharpe, depth in [("b", 1, 0.04), ("c", 0.9, 0.04), ("d", 0.8, 0.03), ("a", 1, 0.04)]:
        row = deepcopy(scenario)
        row.update(id=sid, limit_checks=[])
        row["metrics"].update(sharpe=sharpe, max_drawdown=depth)
        analysis["scenarios"].append(row)
        plan["cells"].append(cell(sid))
    report = rank(plan, analysis)
    assert set(report["frontier"]) == {"a", "b", "d"}
    assert report["shortlist"] == [shortlist]
    assert report["cells"][1]["reasons"] == ["dominated_by:a"]
    assert report["counts"] == dict(
        planned=4, measured=4, unscored=0, excluded=0, dominated=1, frontier=3, shortlisted=1
    )
    analysis["scenarios"].reverse()
    plan["cells"].reverse()
    assert rank(plan, analysis)["frontier"] == report["frontier"]


def test_unknown_activity_is_diagnostic_but_clones_can_be_excluded(study):
    plan, analysis, scenario = study
    scenario["limit_checks"] = []
    pair = next(
        p
        for p in analysis["redundancy"]["returns"]["pairs"]
        if {p["a"], p["b"]} == {"equity", "cand"}
    )
    pair["class"] = "near_identical"
    analysis["redundancy"]["activity"] = {
        "fixed_before_outcomes": True,
        "pairs": [
            {
                "a": "cand",
                "b": "equity",
                "counts": {"unknown": 6},
                "both_active": {
                    "n": 1,
                    "correlation": {"value": None, "undefined_reason": "insufficient_sample"},
                },
            }
        ],
    }
    row = rank(plan, analysis)["cells"][0]
    assert row["reasons"] == ["clone_of_held_strategy"]
    assert {"unknown_activity:equity", "near_identical:equity"} <= set(row["flags"])
    assert row["correlations"]["equity"]["both_active"]["value"] is None
    assert row["correlations"]["equity"]["unknown_days"] == 6
    plan["screen"]["exclude_clones"] = False
    assert rank(plan, analysis)["shortlist"] == ["funded"]


@pytest.mark.parametrize("missing", ["short", "volatility", "limit", "control", "scenario"])
def test_incomplete_evidence_never_selects_a_runner_up(study, missing):
    plan, analysis, scenario = study
    scenario["limit_checks"] = []
    other = deepcopy(scenario)
    other["id"] = "other"
    plan["cells"].append(cell("other"))
    if missing == "short":
        other["metrics"]["return_count"] = 2
    elif missing == "volatility":
        other["metrics"]["sharpe"] = None
    elif missing == "limit":
        other["limit_checks"] = [
            {"limit": "max_risk_share", "predeclared": True, "status": "not_evaluated"}
        ]
    elif missing == "control":
        other["comparisons"].pop("base")
    if missing != "scenario":
        analysis["scenarios"].append(other)
    report = rank(plan, analysis)
    assert report["status"] == "INCOMPLETE"
    assert report["counts"]["unscored"] == 1
    assert report["frontier"] == ["funded"]
    assert report["shortlist"] == []
    assert report["cells"][0]["reasons"] == ["incomplete_search"]


def test_hindsight_and_no_analysis(study, tmp_path):
    plan, analysis, scenario = study
    scenario["limit_checks"] = []
    scenario["selection_status"] = "chosen_after_outcomes"
    assert rank(plan, analysis)["cells"][0]["reasons"] == ["retrospective_selection"]
    report = rank(plan, None)
    assert report["status"] == "INCOMPLETE"
    assert report["counts"]["measured"] == 0
    path = tmp_path / "missing.csv"
    write_csv(path, report)
    with path.open(encoding="utf-8", newline="") as stream:
        (row,) = csv.DictReader(stream)
    assert row["sharpe"] == row["delta_total_return_vs_base"] == ""


def test_thresholds_use_fractional_drawdowns_and_include_equality(study):
    plan, analysis, scenario = study
    scenario["limit_checks"] = []
    plan["screen"].update(max_drawdown_increase=0.01, min_sharpe_gain=0.05)
    base = scenario["comparisons"]["base"]["differences"]
    base["max_drawdown"]["change"] = 1.0  # an increase of one percentage point
    base["sharpe"]["change"] = 0.05
    assert rank(plan, analysis)["shortlist"] == ["funded"]
    base["max_drawdown"]["change"] = 1.01
    assert rank(plan, analysis)["cells"][0]["reasons"] == ["drawdown_increase_above_maximum:base"]
    plan["predeclared"] = False
    scenario["limit_checks"] = [
        {"limit": "max_risk_share", "status": "within_limit", "predeclared": False}
    ]
    assert set(rank(plan, analysis)["cells"][0]["reasons"]) == {
        "retrospective_selection",
        "retrospective_limit:max_risk_share",
        "drawdown_increase_above_maximum:base",
    }
