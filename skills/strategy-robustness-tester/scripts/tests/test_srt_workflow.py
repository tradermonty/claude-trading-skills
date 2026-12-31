"""Regression tests for the frozen plan, trust boundary and paired daily comparisons."""

from __future__ import annotations

import csv
import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
SAMPLE = SCRIPTS.parent / "assets/example"
sys.path.insert(0, str(SCRIPTS))
from robustness import main
from srt_demo import simulate
from srt_evaluate import evaluate
from srt_plan import digest, load, make_result, prepare, verified_plan


@pytest.fixture
def study():
    return load(SAMPLE / "study.json")


def run(study):
    plan = prepare(study)
    requests = [c["request"] for c in plan["cells"] if c["request"]]
    return plan, [make_result(r, simulate(study, r)) for r in requests]


def save(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return str(path)


def resign(plan, results, i, payload):
    results[i] = make_result(plan["cells"][i]["request"], payload)


def test_cli_expected_and_replay(tmp_path, capsys):
    plan_path = tmp_path / "plan"
    stage = tmp_path / "results"
    out = tmp_path / "report"
    args = ["prepare", "--study", str(SAMPLE / "study.json"), "--output-dir", str(plan_path)]
    assert main(args) == 0
    assert "14 reruns requested" in capsys.readouterr().out
    assert main(args) == 2
    assert "new output" in capsys.readouterr().err
    plan = plan_path / "plan.json"
    requests = load(plan_path / "requests.json")
    assert requests[0] == load(SAMPLE / "request.json")
    assert len({r["request_sha256"] for r in requests}) == 14
    assert len({r["trial_id"] for r in requests}) == 14
    assert requests[0]["request_sha256"] == digest(
        {k: v for k, v in requests[0].items() if k != "request_sha256"}
    )
    frozen = ["--plan", str(plan), "--output-dir"]
    assert main(["demo", *frozen, str(stage)]) == 0
    assert main(["demo", *frozen, str(tmp_path / "replay")]) == 0
    responses = stage / "results.json"
    assert responses.read_bytes() == (tmp_path / "replay/results.json").read_bytes()
    results = load(responses)
    assert results[0] == load(SAMPLE / "result.json")
    assert main(["evaluate", *frozen, str(out), "--results", str(responses)]) == 0
    report = load(out / "robustness.json")
    expected = load(SAMPLE / "expected.json")
    assert [round(r["improvement"], 9) for r in report["cells"][:5]] == expected.pop("improvements")
    assert {k: report[k] for k in expected} == expected
    assert report["evidence"]["exported"]
    assert report["worst_case"]["variant"] == {
        "kind": "execution_delay",
        "leg": "entry",
        "sessions": 1,
    }
    assert report["noise"]["p05"] < report["noise"]["p50"] and report["noise"]["stdev"] > 0
    assert len(load(out / "sensitivity.json")["variants"]) == 4
    with (out / "variants.csv").open(newline="", encoding="utf-8") as f:
        table = list(csv.DictReader(f))
    assert len(table) == 14 and table[3]["sign_reversal"] == "True"
    assert float(table[3]["performance_loss"]) == pytest.approx(0.045797894 - 0.013836815)
    assert float(table[3]["extra_cost"]) == pytest.approx(
        float(table[3]["extra_turnover"]) * 0.0005
    )
    assert evaluate(verified_plan(plan), list(reversed(results)))["cells"] == report["cells"]


@pytest.mark.parametrize(
    "change",
    [
        lambda s: s.update(rerun_budget=13),
        lambda s: s.update(data_cutoff="2024-06-30"),
        lambda s: s["bars"][3].__setitem__(2, None),
        lambda s: s["bars"][3].__setitem__(3, 100000),
        lambda s: s["bars"][3].__setitem__(0, s["bars"][2][0]),
        lambda s: s["comparator"].pop(),
        lambda s: s["baseline"][1].__setitem__(1, True),
        lambda s: s.update(direction="lower"),
        lambda s: s["experiments"]["noise"].update(bound=1),
        lambda s: s["experiments"]["noise"].update(seeds=[42, 42]),
        lambda s: s["experiments"].update(delays=[0]),
        lambda s: s["experiments"]["parameters"]["lookback"].update(step=0),
        lambda s: s["experiments"].update(parameters={"unexpected": {}}),
        lambda s: s.update(experiments={}),
        lambda s: s["costs"].update(fee_bps=-1),
        lambda s: s.update(revision_id="demo_1396"),
        lambda s: s.update(predeclared_grid="true"),
        lambda s: s.update(runner_command="not-a-command"),
        lambda s: s["rule"].update(id="test"),
        lambda s: s.update(minimum_simulations=0),
    ],
)
def test_invalid_studies(study, change):
    change(study)
    with pytest.raises(ValueError):
        prepare(study)


def test_invalid_cells_preserved_and_not_dispatched(study):
    study["experiments"]["parameters"]["lookback"]["min"] = 20
    study["experiments"]["delays"].append(181)
    study["rerun_budget"] = 13
    plan, results = run(study)
    assert plan["counts"] == {"planned": 16, "requested": 13, "invalid": 3}
    report = evaluate(plan, results)
    assert report["status"] == "COMPLETE"
    assert report["counts"]["invalid"] == 3
    assert report["neighbors"]["requested"] == 1
    assert all(c["request_sha256"] is None for c in report["cells"] if c["status"] == "invalid")
    study["experiments"]["parameters"]["lookback"].update(step=0.5, min=1)
    assert prepare(study)["cells"][1]["reason"] == "unsupported_lookback"


def test_bounded_decimal_neighbors(study):
    study.update(
        runner_version="independent-v1",
        rule={"id": "other", "parameters": {"rate": 0.2}},
        experiments={"parameters": {"rate": {"min": 0.1, "max": 0.3, "step": 0.1}}},
    )
    plan = prepare(study)
    assert [c["variant"]["value"] for c in plan["cells"][1:]] == [0.1, 0.3]
    assert plan["counts"]["invalid"] == 0


def test_external_references_are_only_data(study, tmp_path, capsys):
    study["runner_version"] = "my-runner-v1"
    plan = prepare(study)
    path = save(tmp_path / "plan.json", plan)
    assert main(["demo", "--plan", path, "--output-dir", str(tmp_path / "x")]) == 2
    assert "demo-ma-v1" in capsys.readouterr().err
    assert not (tmp_path / "x").exists()
    plan["cells"][1]["request"]["seed"] = 9
    with pytest.raises(ValueError, match="changed plan"):
        verified_plan(Path(save(tmp_path / "plan.json", plan)))


@pytest.mark.parametrize("raw", ['{"a":1,"a":2}', '{"number":NaN}', '{"number":1e999}', "[]"])
def test_malformed_plan_rejected(raw, tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(raw)
    with pytest.raises(ValueError):
        verified_plan(path)


def test_result_binding_and_duplicate_rejection(study):
    plan, results = run(study)
    with pytest.raises(ValueError, match="duplicate"):
        evaluate(plan, [*results, results[1]])
    for key in (
        "cell_id",
        "strategy_version",
        "runner_version",
        "request_sha256",
        "rule_sha256",
        "data_sha256",
        "comparator_sha256",
        "calendar_sha256",
        "result_sha256",
        "trial_id",
        "run_id",
    ):
        with pytest.raises(ValueError):
            evaluate(plan, [{**results[0], key: "other"}])
    # Even a self-consistent response for a different fold must not be accepted.
    changed = deepcopy(study)
    changed["fold"] = "other"
    changed["costs"]["fee_bps"] = 0
    foreign = prepare(changed)
    assert foreign["plan_sha256"] != plan["plan_sha256"]
    with pytest.raises(ValueError, match="unexpected"):
        evaluate(foreign, results)
    results[1]["payload"]["rows"][4][1] = 0.5
    with pytest.raises(ValueError, match="digest"):
        evaluate(plan, results)


def test_partial_grid_preserves_every_cell_without_export(study, tmp_path):
    plan, results = run(study)
    resign(plan, results, 1, {"error": "runner_failed"})
    resign(plan, results, 2, {"total_return": 0.1})
    results.pop(3)
    out = tmp_path / "report"
    assert (
        main(
            [
                "evaluate",
                "--plan",
                save(tmp_path / "plan.json", plan),
                "--results",
                save(tmp_path / "results.json", results),
                "--output-dir",
                str(out),
            ]
        )
        == 0
    )
    report = load(out / "robustness.json")
    assert report["counts"] == {
        "planned": 14,
        "requested": 14,
        "invalid": 0,
        "missing": 1,
        "failed": 1,
        "unscored": 1,
        "received": 13,
        "completed": 11,
    }
    assert [c["status"] for c in report["cells"][1:4]] == ["failed", "unscored", "missing"]
    assert report["neighbors"]["fraction_meeting_minimum"] is None
    assert report["status"] == "INCOMPLETE"
    assert not (out / "sensitivity.json").exists() and not (out / "artifact.json").exists()
    assert len(load(out / "journal.json")["cells"]) == 14
    assert len((out / "journal-events.jsonl").read_text().splitlines()) == 24
    with (out / "variants.csv").open(newline="", encoding="utf-8") as f:
        assert list(csv.DictReader(f))[2]["improvement"] == ""


@pytest.mark.parametrize(
    "change,reason",
    [
        (lambda d: d["rows"].pop(), "incomplete_session_grid"),
        (lambda d: d["rows"][0].__setitem__(0, "2023-10-12"), "misaligned_session"),
        (lambda d: d["rows"][0].__setitem__(4, 0.01), "cost_basis_mismatch"),
        (lambda d: d["rows"][0].__setitem__(1, -1), "invalid_net_row"),
        (lambda d: d.update(round_trips=True), "invalid_fill_counts"),
    ],
)
def test_malformed_observations_are_unscored(study, change, reason):
    p, r = run(study)
    data = r[1]["payload"]
    change(data)
    resign(p, r, 1, data)
    report = evaluate(p, r)
    assert report["status"] == "INCOMPLETE"
    assert report["cells"][1]["reason"] == reason
    assert report["cells"][1]["metrics"] is None


def test_same_total_different_baseline_path_suppresses_paired_inference(study):
    study["baseline"].reverse()
    for i, row in enumerate(study["baseline"]):
        row[0] = study["bars"][i + 1][0]
    p, r = run(study)
    report = evaluate(p, r)
    assert report["status"] == "BASELINE_MISMATCH"
    assert report["random_timing"]["base_percentile"] is None
    assert all(c["performance_loss"] is None for c in report["cells"])
    missing = evaluate(p, r[1:])
    assert missing["baseline_match"] is None and missing["status"] == "INCOMPLETE"


def external(study):
    # Supply separately bound rows to test validation without the local demo replay.
    _, results = run(study)
    plan = prepare({**study, "runner_version": "fixture-v1"})
    return plan, [make_result(c["request"], r["payload"]) for c, r in zip(plan["cells"], results)]


def test_zero_noise_must_reproduce_fills_too(study):
    p, r = external(study)
    idx = next(i for i, c in enumerate(p["cells"]) if c["variant"].get("bound") == 0)
    broken = r[idx]["payload"]
    broken["missed_fills"] += 1
    resign(p, r, idx, broken)
    report = evaluate(p, r)
    assert report["status"] == "INCOMPLETE" and report["zero_noise_match"] is False
    assert "zero_noise_mismatch" in report["warnings"]


def test_minimum_history_and_random_sample(study):
    study["minimum_sessions"] = 181
    plan, results = run(study)
    report = evaluate(plan, results)
    assert report["counts"]["unscored"] == 14 and report["status"] == "INCOMPLETE"
    assert report["worst_case"] is None and report["noise"]["p05"] is None
    study["minimum_sessions"] = 126
    study["predeclared_grid"] = False
    plan, results = external(study)
    for i in (-1, -2, -3):
        data = deepcopy(results[i]["payload"])
        data["round_trips"] = 0
        resign(plan, results, i, data)
    report = evaluate(plan, results)
    assert report["random_timing"]["valid"] == 2
    assert report["random_timing"]["base_percentile"] is None
    assert "insufficient_random_simulations" in report["warnings"]
    assert "retrospective_grid" in report["warnings"]
    assert report["status"] == "INCOMPLETE"


def test_tied_simulations_have_midrank(study):
    p, r = external(study)
    for i in range(-5, 0):
        resign(p, r, i, r[0]["payload"])
    timing = evaluate(p, r)["random_timing"]
    assert timing["matched"] == 5 and timing["matched_base_percentile"] == 50
    assert timing["at_least_as_good_fraction"] == 1


def test_relabeling_the_demo_baseline_cannot_hide_delay_failure(study):
    plan, results = run(study)
    resign(plan, results, 3, results[0]["payload"])
    report = evaluate(plan, results)
    assert report["status"] == "INCOMPLETE"
    assert report["cells"][3]["reason"] == "demo_replay_mismatch"
    # The adjacent 19-session run legitimately produced the same returns.
    assert report["cells"][1]["status"] == "completed"


def test_drawdown_exact_boundary_and_zero_base_follow_auditor(study):
    study.update(
        primary_metric="max_drawdown",
        direction="lower",
        minimum_improvement=0.05,
        runner_version="external-v1",
        experiments={"parameters": study["experiments"]["parameters"]},
    )
    for key in ("baseline", "comparator"):
        study[key] = [[day, -0.10 if i == 0 else 0.0] for i, (day, _) in enumerate(study[key])]
    plan = prepare(study)
    results = []
    for cell, loss in zip(plan["cells"], (0.10, 0.05, 0.20)):
        rows = [
            [day, -loss if i == 0 else 0.0, 0, 1, 0] for i, (day, _) in enumerate(study["baseline"])
        ]
        results.append(
            make_result(cell["request"], {"rows": rows, "round_trips": 0, "missed_fills": 0})
        )
    report = evaluate(plan, results)
    assert report["cells"][1]["improvement"] == 0.05
    assert report["neighbors"]["fraction_meeting_minimum"] == 0.5
    assert report["sign_reversals"] == [plan["cells"][2]["cell_id"]]


@pytest.mark.parametrize(
    "metric,direction,rerun,control",
    [
        ("total_return", "higher", [0.105000011, -0.100000011], [0.100000011, -0.105000011]),
        ("max_drawdown", "lower", [-0.093750009, -0.299999991], [-0.100000009, -0.306249991]),
    ],
)
def test_compounded_improvement_at_and_just_below_minimum(study, metric, direction, rerun, control):
    # Each pair of two-day wealth products differs by exactly 0.01. For the
    # drawdown case both paths decline from the anchor, so the same gap applies.
    study.update(
        primary_metric=metric,
        direction=direction,
        minimum_improvement=0.01,
        runner_version="external-v1",
        experiments={"parameters": study["experiments"]["parameters"]},
    )
    for key, rates in (("baseline", rerun), ("comparator", control)):
        for i, row in enumerate(study[key]):
            row[1] = rates[i] if i < 2 else 0.0
    plan = prepare(study)
    results = []
    for i, cell in enumerate(plan["cells"]):
        rows = [[day, rate, 0, 1, 0] for day, rate in study["baseline"]]
        if i == 2:
            rows[2][1] = -1e-19  # A real shortfall smaller than one float step at 0.01.
        results.append(
            make_result(cell["request"], {"rows": rows, "round_trips": 0, "missed_fills": 0})
        )
    report = evaluate(plan, results)
    assert report["status"] == "COMPLETE"
    assert [r["meets_minimum"] for r in report["cells"]] == [True, True, False]
    assert report["neighbors"]["fraction_meeting_minimum"] == 0.5
    assert [r["improvement"] for r in report["cells"]] == [0.01, 0.01, 0.01]
    assert json.loads(json.dumps(report, allow_nan=False)) == report
