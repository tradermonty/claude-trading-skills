"""Contracts for repeatable plans and strict joins of dated, tagged runs."""

import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
from ablation_grid import bind, digest, grid, load


@pytest.fixture
def plan():
    return load(SKILL / "assets/plan.json")


@pytest.fixture
def results():
    return load(SKILL / "assets/results.json")


def test_grid_keys_are_stable_and_multiple_roles_reuse_one_trial(plan):
    trials = grid(plan)
    assert trials == grid(dict(reversed(plan.items())))
    ids = {t["trial_id"] for t in trials}
    assert len(ids) == len(trials) == 11
    assert ids.isdisjoint(t["trial_id"] for t in grid(dict(plan, costs="different fees")))
    by_role = {role: trial for trial in trials for role in trial["roles"]}
    assert by_role["base"]["components"] == []
    assert by_role["add:filter"] is by_role["step:filter"]
    assert by_role["step:confirm"] is by_role["pair:filter:confirm"]
    assert by_role["step:duplicate"] is by_role["remove:churn"]
    assert by_role["step:churn"] is by_role["full"]


def test_dependencies_flag_illegal_runs_without_adding_prerequisites(plan, results):
    plan["requires"] = {"duplicate": ["confirm"], "confirm": ["filter"]}
    trials = grid(plan)
    by_role = {role: trial for trial in trials for role in trial["roles"]}
    assert by_role["full"]["status"] == by_role["step:confirm"]["status"] == "missing"
    assert by_role["remove:filter"]["status"] == "invalid"
    bad = by_role["add:confirm"]
    assert bad["components"] == ["confirm"] and bad["problems"] == ["confirm requires filter"]
    run = dict(results["runs"][0], trial_id=bad["trial_id"], components=bad["components"])
    results.update(plan_sha256=digest(plan), runs=[run])
    with pytest.raises(ValueError, match="invalid component combination"):
        bind(plan, trials, results)


@pytest.mark.parametrize(
    "changes,reason",
    [
        ({"extra": 1}, "fields in plan"),
        ({"components": ["x", "x"]}, "duplicate component"),
        ({"requires": {"absent": ["filter"]}}, "unknown dependency"),
        ({"requires": {"filter": ["absent"]}}, "invalid dependency"),
        ({"requires": {"filter": ["filter"]}}, "invalid dependency"),
        ({"requires": {"filter": ["churn"], "churn": ["filter"]}}, "cyclic"),
        ({"interactions": [["churn", "churn"]]}, "two distinct"),
        ({"interactions": [["filter", "churn"], ["churn", "filter"]]}, "duplicate interaction"),
        ({"anchor_date": "20250101"}, "ISO session|isoformat"),
        ({"dates": ["2025-02-01"] * 8}, "strictly increase"),
        ({"seed": True}, "invalid seed"),
        ({"capital": float("inf")}, "invalid starting capital"),
        ({"predeclared_grid": "true"}, "as a boolean"),
        ({"run_id": "bad run"}, "invalid run_id"),
    ],
)
def test_invalid_plan(plan, changes, reason):
    with pytest.raises(ValueError, match=reason):
        grid({**plan, **changes})


@pytest.mark.parametrize("raw", ['{"a": 1, "a": 2}', '{"x": NaN}', '{"x": 1e999}'])
def test_reject_ambiguous_json_before_hashing(tmp_path, raw):
    path = tmp_path / "invalid.json"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError):
        load(path)


def test_results_keyed_by_trial_not_input_position(plan, results):
    trials = grid(plan)
    results["runs"].reverse()
    bind(plan, trials, results)
    by_id = {run["trial_id"]: run for run in results["runs"]}
    for trial in trials:
        source = by_id[trial["trial_id"]]
        assert trial["run_id"] == source["run_id"]
        assert trial["rows_sha256"] == digest(source["rows"])
    changed = dict(plan, capital=plan["capital"] / 2)
    with pytest.raises(ValueError, match="another plan"):
        bind(changed, grid(changed), results)


@pytest.mark.parametrize(
    "column,value,reason",
    [
        (0, "2399-01-01", "misaligned date"),
        (1, -1, "invalid net return"),
        (1, float("nan"), "invalid net return"),
        (2, 1.001, "exposure outside"),
        (3, False, "invalid turnover"),
    ],
)
def test_reject_invalid_dated_result(plan, results, column, value, reason):
    results["runs"][0]["rows"][2][column] = value
    with pytest.raises(ValueError, match=reason):
        bind(plan, grid(plan), results)


@pytest.mark.parametrize(
    "case,reason",
    [
        ("short", "date count mismatch"),
        ("cash", "cash must have zero"),
        ("extra", "fields in results"),
        ("unplanned", "unexpected trial_id"),
        ("wrong_rules", "components differ"),
        ("duplicate", "duplicate result"),
        ("alias", "invalid or reused run_id"),
        ("reserved", "full run_id is reserved"),
        ("wrong_full", "full run_id differs"),
        ("trial_collision", "invalid or reused run_id"),
    ],
)
def test_run_and_control_bindings(plan, results, case, reason):
    runs = results["runs"]
    full = next(run for run in runs if run["components"] == plan["components"])
    others = [run for run in runs if run is not full]
    first = others[0]
    if case == "short":
        results["comparator"].pop()
    elif case == "cash":
        results["cash"][0][3] = 0.5
    elif case == "extra":
        results["other"] = []
    elif case == "unplanned":
        first["trial_id"] = "unplanned"
    elif case == "wrong_rules":
        first["components"] = plan["components"]
    elif case == "duplicate":
        runs.append(dict(first, run_id="extra-run"))
    elif case == "alias":
        first["run_id"], others[1]["run_id"] = "Run_One", "run-one"
    elif case == "reserved":
        results["runs"] = [dict(first, run_id=plan["run_id"])]
    elif case == "wrong_full":
        full["run_id"] = "different-full-model"
    else:
        first["run_id"] = first["trial_id"]
    with pytest.raises(ValueError, match=reason):
        bind(plan, grid(plan), results)
