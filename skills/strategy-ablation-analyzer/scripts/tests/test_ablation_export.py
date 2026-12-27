"""Check journal and A7 compatibility against the real offline consumers."""

import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
SKILLS = SCRIPTS.parents[1]
JOURNAL = SKILLS / "strategy-research-journal"
AUDITOR = SKILLS / "trading-strategy-auditor"
sys.path.insert(0, str(SCRIPTS))
from ablation_export import export


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def cli(script, *args):
    subprocess.run([sys.executable, script, *args], check=True, timeout=30)


@pytest.fixture
def grid():
    plan = {
        "components": ["a", "b"],
        "anchor_date": "2024-01-02",
        "dates": ["2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08"],
        "run_id": "run-ab",
        "strategy_version": "1.0.0",
        "revision_id": "example-rev-1",
        "comparator_series_id": "benchmark",
        "currency": "USD",
        "primary_metric": "total_return",
        "predeclared_grid": True,
        "seed": 42,
    }

    def cell(names, roles, ret, loss):
        return {
            "trial_id": "t-" + names,
            "run_id": "run-" + names,
            "components": list(names) if names != "base" else [],
            "roles": roles,
            "status": "scored",
            "metrics": {"total_return": ret, "max_drawdown": loss, "sharpe": None},
        }

    trials = [
        cell("base", ["base"], 0.04, 0.12),
        cell("a", ["add:a", "remove:b"], 0.08, 0.10),
        cell("b", ["add:b", "remove:a"], -0.02, 0.22),
        cell("ab", ["full"], 0.06, 0.08),
    ]
    return plan, trials, {"total_return": 0.01, "max_drawdown": 0.11}


def test_drawdown_direction_and_dependency_exclusion(grid, tmp_path):
    plan, trials, _ = grid
    plan["primary_metric"] = "max_drawdown"
    trials[2].update(status="invalid", metrics=None, run_id=None)
    outcome = export(tmp_path, *grid)
    assert outcome["a7"] == "exported"
    data = read(tmp_path / "sensitivity.json")
    assert data["base_improvement"] == pytest.approx(0.03)
    assert data["predeclared_grid"] is True
    assert len(data["variants"]) == 1
    assert data["variants"][0]["improvement"] == pytest.approx(0.01)


@pytest.mark.parametrize(
    "index,reason", [(1, "withheld_missing_removal"), (3, "withheld_missing_full")]
)
def test_missing_required_cell_withholds_whole_a7(grid, tmp_path, index, reason):
    grid[1][index].update(status="missing", metrics=None, run_id=None)
    outcome = export(tmp_path, *grid)
    assert outcome["a7"] == reason
    assert outcome["note"] and outcome["scored_trials"] == 3
    assert {p.name for p in tmp_path.iterdir()} == {"journal.json", "journal-events.jsonl"}
    assert read(tmp_path / "journal.json")["trials"] == grid[1]
    assert len((tmp_path / "journal-events.jsonl").read_bytes().splitlines()) == 6


def test_no_allowed_removals(grid, tmp_path):
    for row in grid[1][1:3]:
        row.update(status="invalid", metrics=None, run_id=None)
    assert export(tmp_path, *grid)["a7"] == "withheld_no_eligible_removal"


@pytest.mark.parametrize("incomplete", [True, False])
def test_partial_or_exploratory_grid_is_not_confirmatory(grid, tmp_path, incomplete):
    plan, trials, _ = grid
    if incomplete:
        trials[0].update(status="missing", metrics=None, run_id=None)
    else:
        plan["predeclared_grid"] = False
    export(tmp_path, *grid)
    data = read(tmp_path / "sensitivity.json")
    assert not data["predeclared_grid"]
    assert [r["improvement"] for r in data["variants"]] == pytest.approx([-0.03, 0.07])


def test_journal_accepts_retrospective_import_once(grid, tmp_path):
    grid[1][-1]["metrics"]["sharpe"] = 0.7
    export(tmp_path, *grid)
    journal = tmp_path / "journal"
    script = JOURNAL / "scripts/journal.py"
    cli(script, "init", "--journal", journal, "--journal-id", "jr-ab", "--title", "Demo")
    templates = read(JOURNAL / "assets/event-template.json")["events"]
    keys = ["family_declared", "hypothesis_declared", "holdout_declared", "revision_declared"]
    context = tmp_path / "context.json"
    context.write_text(json.dumps([templates[k] for k in keys]), encoding="utf-8")
    for path in (context, tmp_path / "journal-events.jsonl", tmp_path / "journal-events.jsonl"):
        cli(script, "import", "--journal", journal, "--file", path)
    cli(script, "validate", "--journal", journal)
    events = [json.loads(line) for line in (journal / "events.jsonl").read_bytes().splitlines()]
    scored = [e for e in events if e["type"] == "run_recorded"]
    assert [e["payload"]["trial_id"] for e in scored] == [r["trial_id"] for r in grid[1]]
    assert all(e["capture"] == "retrospective_import" for e in scored)
    assert scored[2]["payload"]["metrics"]["total_return"] == -0.02
    assert scored[-1]["payload"]["sharpe"]["periods_per_year"] == 252


@pytest.mark.parametrize("mismatch", [None, "run_id", "currency"])
def test_auditor_recomputes_full_improvement_and_binds_run(grid, tmp_path, mismatch):
    src = AUDITOR / "assets/examples/standard-positive"
    manifest = read(src / "manifest.json")
    manifest["claim"]["primary_metric"]["name"] = "total_return"
    plan, trials, comparator = grid

    def nav(name):
        with (src / name).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def total(rows):
        return float(rows[-1]["nav"]) / float(rows[0]["nav"]) - 1

    strategy = nav("strategy.csv")
    plan["anchor_date"] = strategy[0]["date"]
    plan["dates"] = [r["date"] for r in strategy[1:]]
    if mismatch == "currency":
        plan["currency"] = "JPY"
    plan["run_id"] = trials[-1]["run_id"] = "other" if mismatch == "run_id" else manifest["run_id"]
    trials[-1]["metrics"]["total_return"] = total(strategy)
    comparator["total_return"] = total(nav("benchmark.csv"))
    export(tmp_path, *grid)
    for i, artifact in enumerate(manifest["artifacts"]):
        if artifact["role"] == "sensitivity_evidence":
            manifest["artifacts"][i] = read(tmp_path / "artifact.json")
        else:
            shutil.copyfile(src / artifact["path"], tmp_path / artifact["path"])
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    cli(AUDITOR / "scripts/audit.py", "--manifest", path, "--output-dir", tmp_path)
    audit = read(next(tmp_path.glob("*/audit.json")))
    status = {r["id"]: r["status"] for r in audit["artifacts"]}
    assert status["ablation-sensitivity"] == ("quarantined" if mismatch else "verified")
    a7 = next(c for c in audit["checks"] if c["id"] == "A7")
    probe = next(p for p in a7["probes"] if p["id"] == "sensitivity_variants")
    if mismatch:
        assert probe["status"] == "NOT_TESTED"
    else:
        # Keep the negative variant visible without misreporting a base mismatch.
        assert probe["status"] == "WARN" and "sign flip" in probe["reason"]
        assert "base improvement differs" not in probe["reason"]
