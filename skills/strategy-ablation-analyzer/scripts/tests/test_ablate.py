"""Offline acceptance tests covering CLI, contribution signs, controls and coverage."""

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
import ablate
from ablation_compare import matched_rows
from ablation_grid import digest, grid, load

PLAN = SKILL / "assets/plan.json"
RESULTS = SKILL / "assets/results.json"


def compare(report, label):
    return next(c for c in report["comparisons"] if c["comparison"] == label)


def cell(report, role):
    return next(c for c in report["trials"] if role in c["roles"])


def modify(**changes):
    plan = {**load(PLAN), **changes}
    payload = load(RESULTS)
    cells = {tuple(t["components"]): t for t in grid(plan)}
    payload["plan_sha256"] = digest(plan)
    for run in payload["runs"]:
        run["trial_id"] = cells[tuple(run["components"])]["trial_id"]
    payload["runs"] = [
        r for r in payload["runs"] if cells[tuple(r["components"])]["status"] != "invalid"
    ]
    return plan, payload


def test_example_outside_repo_without_site_packages(tmp_path):
    proc = subprocess.run(
        [
            sys.executable,
            "-S",
            SKILL / "scripts/ablate.py",
            "--manifest",
            PLAN,
            "--results",
            RESULTS,
            "--output-dir",
            "out",
        ],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=True,
        timeout=20,
    )
    assert proc.stdout.strip() == "COMPLETE"
    out = tmp_path / "out"
    report = load(out / "report.json")
    assert len(report["trials"]) == report["exports"]["scored_trials"] == 11
    assert report["trade_authorization"] == "NOT_AUTHORIZED"
    assert report["plan_sha256"] == load(RESULTS)["plan_sha256"]
    assert report["results_sha256"] == digest(load(RESULTS))
    assert load(out / "journal.json")["trials"] == report["trials"]
    assert len((out / "journal-events.jsonl").read_text().splitlines()) == 22
    assert len(load(out / "sensitivity.json")["variants"]) == 4
    summary = (out / "summary.md").read_text(encoding="utf-8")
    assert "+1.789" in summary and "Exploratory" in summary and "retrospective" in summary
    with (out / "contributions.csv").open(encoding="utf-8", newline="") as handle:
        table = list(csv.DictReader(handle))
    assert len(table) == len(report["comparisons"]) == 46
    assert [float(c["estimate"]) for c in table] == [c["estimate"] for c in report["comparisons"]]


def test_plan_is_stable_and_scoring_never_overwrites(tmp_path, capsys):
    args = ["--manifest", str(PLAN), "--output-dir", str(tmp_path / "requests")]
    assert ablate.main(args) == 0
    assert capsys.readouterr().out.strip() == "PLANNED"
    original = (tmp_path / "requests/grid.json").read_bytes()
    assert {t["status"] for t in json.loads(original)["trials"]} == {"planned"}
    assert ablate.main([*args, "--results", str(RESULTS)]) == 2
    assert "fresh output" in capsys.readouterr().err
    for label in ("one", "two"):
        args[-1] = str(tmp_path / label)
        assert ablate.main([*args, "--results", str(RESULTS)]) == 0
        assert (tmp_path / label / "grid.json").read_bytes() == original
    for item in (tmp_path / "one").iterdir():
        assert item.read_bytes() == (tmp_path / "two" / item.name).read_bytes()


def test_known_rule_effects_and_matched_control(tmp_path):
    plan, results = modify()
    ablate.run(plan, results, tmp_path, [])
    report = load(tmp_path / "report.json")

    def estimate(label):
        return compare(report, label)["estimate"]

    for role in ("add", "step", "remove"):
        assert estimate(role + ":duplicate") == 0
        assert estimate(role + ":churn") < 0
    assert estimate("add:confirm") == 0
    assert estimate("remove:confirm") == pytest.approx(0.0039316805)
    assert estimate("step:confirm") == pytest.approx(estimate("interaction:filter:confirm"))
    assert estimate("add:filter") == pytest.approx(0.017888884)
    target = cell(report, "add:filter")
    assert target["matched_control"]["comparator_weight"] == 0.5
    fixed = compare(report, "vs_matched:" + target["trial_id"])
    assert fixed["classification"] == "retrospective"
    assert fixed["estimate"] == fixed["lower"] == fixed["upper"] == 0
    assert fixed["delta"]["max_drawdown"] == 0
    assert fixed["delta"]["turnover"] < 0
    full = cell(report, "full")
    assert estimate("vs_cash:" + full["trial_id"]) < 0
    assert compare(report, "vs_cash:" + full["trial_id"])["delta"]["sharpe"] is None
    assert sum(estimate("step:" + n) for n in plan["components"]) == pytest.approx(
        full["metrics"]["total_return"] - cell(report, "base")["metrics"]["total_return"]
    )


def test_drawdown_direction_and_post_hoc_pairs(tmp_path):
    plan, results = modify(primary_metric="max_drawdown", predeclared_grid=True, interactions=[])
    ablate.run(plan, results, tmp_path, [["confirm", "filter"], ["filter", "churn"]])
    report = load(tmp_path / "report.json")
    effect = compare(report, "add:filter")
    assert effect["classification"] == "declared"
    assert effect["estimate"] == pytest.approx(0.0244019358)
    assert effect["estimate"] == -effect["delta"]["max_drawdown"]
    assert compare(report, "interaction:confirm:filter")["classification"] == "exploratory"
    assert compare(report, "interaction:filter:churn")["status"] == "unavailable"
    a7 = load(tmp_path / "sensitivity.json")
    assert a7["predeclared_grid"]
    assert a7["base_improvement"] == pytest.approx(
        report["comparator"]["max_drawdown"] - cell(report, "full")["metrics"]["max_drawdown"]
    )


def test_dependency_is_not_silently_repaired(tmp_path):
    plan, results = modify(requires={"confirm": ["filter"]}, predeclared_grid=True)
    ablate.run(plan, results, tmp_path, [])
    report = load(tmp_path / "report.json")
    assert report["status"] == "COMPLETE" and not report["missing_trials"]
    assert cell(report, "add:confirm")["status"] == "invalid"
    assert compare(report, "add:confirm")["status"] == "unavailable"
    assert compare(report, "step:confirm")["status"] == "scored"
    assert compare(report, "interaction:filter:confirm")["status"] == "unavailable"
    assert len(load(tmp_path / "sensitivity.json")["variants"]) == 3


def test_missing_removal_stays_visible(tmp_path):
    plan, results = modify()
    skipped = next(t for t in grid(plan) if "remove:confirm" in t["roles"])
    results["runs"] = [r for r in results["runs"] if r["trial_id"] != skipped["trial_id"]]
    assert ablate.run(plan, results, tmp_path, []) == "INCOMPLETE"
    report = load(tmp_path / "report.json")
    assert report["missing_trials"] == [skipped["trial_id"]]
    assert compare(report, "remove:confirm")["unavailable_ids"] == [skipped["trial_id"]]
    assert not (tmp_path / "sensitivity.json").exists()
    assert report["exports"]["a7"] == "withheld_missing_removal"
    assert len(load(tmp_path / "journal.json")["trials"]) == 11
    assert len((tmp_path / "journal-events.jsonl").read_text().splitlines()) == 20


def test_empty_grid_does_not_fabricate_metrics(tmp_path):
    plan, results = modify()
    results["runs"] = []
    ablate.run(plan, results, tmp_path, [])
    report = load(tmp_path / "report.json")
    assert len(report["missing_trials"]) == 11
    assert all("estimate" not in c for c in report["comparisons"])
    assert not (tmp_path / "journal-events.jsonl").read_bytes()
    assert "n/a" in (tmp_path / "summary.md").read_text(encoding="utf-8")


def test_match_tracks_drift_cost_and_does_not_imply_leverage():
    risky = [dict(date=str(i), net_return=0.10, exposure=0.8, turnover=0.2) for i in range(2)]
    cash = [dict(net_return=0.02)] * 2
    w, fixed = matched_rows(0.4, risky, cash, 100)
    assert w == 0.5
    shift = abs(0.5 - 0.55 / 1.06)
    assert fixed[0]["net_return"] == pytest.approx(0.06)
    assert fixed[1]["net_return"] == pytest.approx((1 - 0.01 * shift) * 1.06 - 1)
    assert fixed[1]["turnover"] == pytest.approx(0.1 + shift)
    assert matched_rows(0.9, risky, cash, 0) == (None, None)
    assert matched_rows(0, [dict(r, exposure=0) for r in risky], cash, 0)[0] == 0


def test_insufficient_comparator_exposure_is_labeled(tmp_path):
    plan, results = modify()
    for r in results["comparator"]:
        r[2] = 0.75
    ablate.run(plan, results, tmp_path, [])
    report = load(tmp_path / "report.json")
    base = cell(report, "base")
    assert base["matched_control"]["status"] == "requires_leverage"
    assert compare(report, "vs_matched:" + base["trial_id"])["status"] == "unavailable"


@pytest.mark.parametrize(
    "case,reason",
    [
        ("unknown", "two distinct"),
        ("duplicate", "duplicate interaction"),
        ("no_runs", "requires --results"),
        ("null", "JSON object"),
        ("dates", "misaligned date"),
    ],
)
def test_bad_input_does_not_publish(tmp_path, capsys, case, reason):
    out = tmp_path / "out"
    args = ["--manifest", str(PLAN), "--output-dir", str(out)]
    payload = load(RESULTS)
    if case == "dates":
        payload["cash"][0][0] = payload["cash"][1][0]
    if case == "null":
        payload = None
    if case != "no_runs":
        results = tmp_path / "results.json"
        results.write_text(json.dumps(payload))
        args.extend(["--results", str(results)])
    if case in ("unknown", "duplicate", "no_runs"):
        args.extend(["--explore", "filter", "unknown" if case == "unknown" else "confirm"])
    assert ablate.main(args) == 2
    assert reason in capsys.readouterr().err and not out.exists()
