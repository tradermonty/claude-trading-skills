"""Exercise sensitivity imports and journal accounting with the real offline consumers."""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
SKILLS = SCRIPTS.parents[1]
JOURNAL = SKILLS / "strategy-research-journal"
AUDITOR = SKILLS / "trading-strategy-auditor"
EXAMPLE = AUDITOR / "assets/examples/standard-positive"
sys.path.insert(0, str(SCRIPTS))
from srt_evidence import write_evidence


def read(path):
    return json.loads(path.read_bytes())


def cli(script, *args):
    subprocess.run([sys.executable, script, *args], check=True, timeout=60)


@pytest.fixture
def grid():
    study = {
        "run_id": "run-0",
        "revision_id": "example-rev-1",
        "strategy_version": "1.0.0",
        "runner_version": "external-v1",
        "primary_metric": "total_return",
        "currency": "USD",
        "comparator_series_id": "benchmark",
        "predeclared_grid": True,
        "bars": [["2024-01-02", 100, 100, 100, 100], ["2024-01-03", 105, 105, 105, 105]],
    }
    plan = {
        "study": study,
        "plan_sha256": "a" * 64,
        "rule_sha256": "b" * 64,
        "data_sha256": "c" * 64,
    }
    cells = []
    for i, variant in enumerate(
        (
            {"kind": "baseline"},
            {"kind": "adjacent_parameter", "parameter": "lookback", "value": 19},
            {"kind": "execution_delay", "leg": "exit", "sessions": 1},
            {"kind": "price_noise", "bound": 0.001},
            {"kind": "random_timing", "block_size": 20},
        )
    ):
        cells.append(
            {
                "cell_id": f"c-{i}",
                "trial_id": f"trial-{i}",
                "run_id": f"run-{i}",
                "request_sha256": str(i) * 64,
                "result_sha256": str(i + 1) * 64,
                "seed": i,
                "variant": variant,
                "status": "completed",
                "reason": None,
                "metrics": {"total_return": 0.05 if not i else 0.01},
                "improvement": 0.03 if not i else -0.01,
            }
        )
    return plan, {"status": "COMPLETE", "cells": cells}


def test_retrospective_grid_includes_only_feasible_a7_variants(grid, tmp_path):
    plan, report = grid
    plan["study"]["predeclared_grid"] = False
    report["cells"][1].update(
        status="invalid", reason="below minimum", metrics=None, improvement=None
    )
    result = write_evidence(tmp_path, plan, report)
    assert result["exported"] and result["journal_runs"] == 4
    evidence = read(tmp_path / "sensitivity.json")
    assert not evidence["predeclared_grid"]
    assert [v["kind"] for v in evidence["variants"]] == ["execution_delay"]
    assert evidence["execution"]["runner_version"] == "external-v1"
    assert len(read(tmp_path / "journal.json")["cells"]) == 5


@pytest.mark.parametrize("problem", ["wrong_run", "mismatch", "incomplete", "gap", "no_variants"])
def test_withhold_evidence_on_gaps_or_baseline_mismatch(grid, tmp_path, problem):
    plan, report = grid
    if problem == "wrong_run":
        plan["study"]["run_id"] = "unrelated"
    elif problem == "mismatch":
        report["status"] = "BASELINE_MISMATCH"
    elif problem == "incomplete":
        report["status"] = "INCOMPLETE"
    elif problem == "gap":
        report["cells"][1].update(status="missing", metrics=None, improvement=None)
    else:
        del report["cells"][1:3]
    result = write_evidence(tmp_path, plan, report)
    assert not result["exported"] and result["reason"]
    assert {p.name for p in tmp_path.iterdir()} == {"journal.json", "journal-events.jsonl"}


def test_failed_and_missing_reruns_are_distinct_in_retrospective_import(grid, tmp_path):
    plan, report = grid
    plan["study"]["predeclared_grid"] = False
    report["status"] = "INCOMPLETE"
    for row, status in zip(report["cells"][2:], ("failed", "unscored", "missing")):
        row.update(status=status, reason="no observations", metrics=None, improvement=None)
    result = write_evidence(tmp_path, plan, report)
    assert result["journal_runs"] == 3
    mapping = read(tmp_path / "journal.json")
    assert [e["recorded"] for e in mapping["cells"]] == [True, True, True, False, False]
    journal = tmp_path / "journal"
    script = JOURNAL / "scripts/journal.py"
    cli(script, "init", "--journal", journal, "--journal-id", "jr-robust", "--title", "Example")
    templates = read(JOURNAL / "assets/event-template.json")["events"]
    context = tmp_path / "context.json"
    names = ("family_declared", "hypothesis_declared", "holdout_declared", "revision_declared")
    context.write_text(json.dumps([templates[k] for k in names]), encoding="utf-8")
    imports = tmp_path / "journal-events.jsonl"
    for src in (context, imports, imports):
        cli(script, "import", "--journal", journal, "--file", src)
    cli(script, "validate", "--journal", journal)
    events = [json.loads(line) for line in (journal / "events.jsonl").read_bytes().splitlines()]
    trials = [e for e in events if e["type"] == "trial_registered"]
    assert len(trials) == 3
    assert all(e["capture"] == "retrospective_import" for e in trials)
    assert all(not e["payload"]["extra"]["predeclared_grid"] for e in trials)
    runs = [e["payload"] for e in events if e["type"] == "run_recorded"]
    assert [r["status"] for r in runs] == ["scored", "scored", "failed_pre_score"]
    assert runs[1]["metrics"]["improvement"] == pytest.approx(-0.01)
    assert "metrics" not in runs[2]


def external_study(manifest, drawdown):
    """A single nonzero net return suffices to check the sign convention by hand."""
    from srt_plan import make_result, prepare

    with (EXAMPLE / "strategy.csv").open(encoding="utf-8", newline="") as stream:
        dates = [r["date"] for r in csv.DictReader(stream)]
    assert len(dates) - 1 >= 126
    base, comparison, neighbor = (-0.02, -0.05, -0.06) if drawdown else (0.05, 0.02, 0.01)

    def dated(change):
        return [[day, change if i == 0 else 0.0] for i, day in enumerate(dates[1:])]

    study = read(SCRIPTS.parent / "assets/example/study.json")
    study.update(
        run_id=manifest["run_id"],
        strategy_version=manifest["claim"]["strategy"]["version"],
        runner_version="external-v1",
        rule={"id": "external", "parameters": {"lookback": 20}},
        capital=100,
        data_cutoff=dates[-1],
        bars=[[day, 100, 100, 100, 100] for day in dates],
        comparator_series_id="benchmark",
        comparator=dated(comparison),
        baseline=dated(base),
        minimum_sessions=126,
        calendar="weekdays",
        primary_metric="max_drawdown" if drawdown else "total_return",
        direction="lower" if drawdown else "higher",
        costs={"fee_bps": 0, "slippage_bps": 0},
        experiments={"parameters": {"lookback": {"min": 2, "max": 50, "step": 1}}, "delays": [1]},
    )
    plan = prepare(study)
    results = []
    for cell in plan["cells"]:
        value = neighbor if cell["variant"].get("value") == 19 else base
        rows = [[day, r, float(i == 0), 1, 0] for i, (day, r) in enumerate(dated(value))]
        results.append(
            make_result(cell["request"], {"rows": rows, "round_trips": 0, "missed_fills": 0})
        )
    return plan, results


def export_series(out, manifest, study):
    manifest["series"] = manifest["series"][:2]
    manifest["artifacts"] = manifest["artifacts"][:2]
    manifest["upstream_evidence"] = []
    manifest["trial_history"] = None
    for item, key in zip(manifest["artifacts"], ("baseline", "comparator")):
        path = out / item["path"]
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["date", "nav", "turnover"])
            nav = study["capital"]
            writer.writerow([study["bars"][0][0], nav, 0])
            for i, (day, net) in enumerate(study[key]):
                nav *= 1 + net
                writer.writerow([day, nav, int(i == 0)])
        item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("drawdown,declared", [(False, True), (True, False)])
def test_real_auditor_marks_sign_reversal_on_same_comparator(tmp_path, drawdown, declared):
    from srt_evaluate import evaluate

    manifest = read(EXAMPLE / "manifest.json")
    plan, results = external_study(manifest, drawdown)
    study = plan["study"]
    report = evaluate(plan, results)
    info = write_evidence(tmp_path, plan, report)
    assert info["exported"]
    evidence = read(tmp_path / "sensitivity.json")
    assert evidence["base_improvement"] == pytest.approx(0.03)
    assert sorted(row["improvement"] for row in evidence["variants"]) == pytest.approx(
        [-0.01, 0.03, 0.03, 0.03]
    )
    assert {row["kind"] for row in evidence["variants"]} == {
        "adjacent_parameter",
        "execution_delay",
    }

    claim = manifest["claim"]
    claim["primary_metric"] = {
        "name": study["primary_metric"],
        "direction": study["direction"] + "_is_better",
    }
    claim["provenance"]["sensitivity_grid"]["fixed_before_testing"] = declared
    claim["costs"].update(commission_bps=0, slippage_bps=0)
    claim["decision_criteria"]["min_worthwhile_improvement"] = study["minimum_improvement"]
    export_series(tmp_path, manifest, study)
    manifest["artifacts"].append(read(tmp_path / "artifact.json"))
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    cli(AUDITOR / "scripts/audit.py", "--manifest", path, "--output-dir", tmp_path)
    review = read(next(tmp_path.glob("*/audit.json")))
    assert {row["id"]: row["status"] for row in review["artifacts"]}[
        "robustness-sensitivity"
    ] == "verified"
    check = next(row for row in review["checks"] if row["id"] == "A7")
    probe = next(p for p in check["probes"] if p["id"] == "sensitivity_variants")
    assert probe["status"] == "WARN"
    assert probe["observed"][0]["sign_flip"] is True
    assert probe["observed"][0]["predeclared_grid"] is declared
    assert "base improvement differs" not in probe["reason"]
