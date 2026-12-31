"""Verify offline handoffs with the real journal and analyzer CLIs."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
SKILLS = SCRIPTS.parents[1]
JOURNAL = SKILLS / "strategy-research-journal"
SPA = SKILLS / "strategy-portfolio-analyzer"
EXAMPLE = SPA / "assets/examples/issue-60-30-10"
MANIFEST = EXAMPLE / "manifest.json"
ANALYZER = SPA / "scripts/portfolio_analyzer.py"

sys.path.insert(0, str(SCRIPTS))
from pcs_evidence import freeze, write_journal


def read(path):
    return json.loads(path.read_bytes())


@pytest.fixture
def study():
    analysis = read(EXAMPLE / "expected/analysis.json")
    scenario = next(s for s in analysis["scenarios"] if s["id"] == "funded")
    plan = {
        "plan_sha256": "a" * 64,
        "manifest_sha256": analysis["manifest_sha256"],
        "revision_id": "example-rev-1",
        "base_weights": analysis["scenarios"][0]["weights"],
    }
    cell = {
        "scenario_id": "funded",
        "candidate": "cand",
        "strategy_version": "v1",
        "funding_id": "from-equity",
        "weight": 0.1,
        "trial_id": "t-funded",
        "run_id": "r-funded",
        "metrics": scenario["metrics"],
        "status": "SHORTLISTED",
        "reasons": [],
    }
    return plan, {"shortlist": ["funded"], "cells": [cell]}


def test_journal_import_retains_losses_and_unrankable_measurements(study, tmp_path):
    plan, report = study
    cell = report["cells"][0]
    for i, status in enumerate(("EXCLUDED", "DOMINATED", "UNSCORED", "UNSCORED")):
        metrics = dict(cell["metrics"], total_return=-0.2)
        if i == 2:
            metrics.update(sharpe=None)
        if i == 3:
            metrics = {"return_count": None}
        report["cells"].append(
            dict(
                cell,
                scenario_id=f"s{i}",
                trial_id=f"t{i}",
                run_id=f"r{i}",
                weight=0.01 * (i + 1),
                metrics=metrics,
                status=status,
            )
        )
    batch = tmp_path / "journal-events.jsonl"
    write_journal(batch, plan, report)

    journal = tmp_path / "journal"

    def run(command, *args):
        subprocess.run(
            [sys.executable, JOURNAL / "scripts/journal.py", command, "--journal", journal, *args],
            check=True,
            timeout=30,
        )

    run("init", "--journal-id", "jr-pcs", "--title", "Synthetic study")
    templates = read(JOURNAL / "assets/event-template.json")["events"]
    keys = ["family_declared", "hypothesis_declared", "holdout_declared", "revision_declared"]
    context = tmp_path / "context.json"
    context.write_text(json.dumps([templates[k] for k in keys]), encoding="utf-8")
    for path in (context, batch, batch):
        run("import", "--file", path)
    run("validate")
    events = [json.loads(line) for line in (journal / "events.jsonl").read_bytes().splitlines()]
    trials = [e["payload"] for e in events if e["type"] == "trial_registered"]
    assert len(trials) == 4
    assert trials[0]["origin"] == "portfolio_weight_search"
    assert trials[0]["data_fingerprint"]["value"] == plan["manifest_sha256"]
    runs = [e for e in events if e["type"] == "run_recorded"]
    assert all(e["capture"] == "retrospective_import" for e in runs)
    payloads = [e["payload"] for e in runs]
    assert [p["run_id"] for p in payloads] == ["r-funded", "r0", "r1", "r2"]
    assert payloads[0]["sharpe"]["periods_per_year"] == 252
    assert payloads[1]["metrics"]["total_return"] == -0.2
    assert payloads[2]["extra"]["screen_status"] == "DOMINATED"
    assert payloads[3]["metrics"]["sharpe"] is None and "sharpe" not in payloads[3]


def test_frozen_pair_preserves_identity_and_short_window_caveat(study, tmp_path):
    freeze(tmp_path, *study, "funded", MANIFEST, ANALYZER)
    frozen = read(tmp_path / "frozen-scenario.json")
    pair = tmp_path / frozen["a10"]["path"]
    fragment = read(pair)
    assert frozen["a10"]["sha256"] == hashlib.sha256(pair.read_bytes()).hexdigest()
    assert frozen["a10"]["scope"] == "development_only"
    assert "below_a5_minimum" in frozen["a10"]["caveats"]
    assert frozen["selection"] == "chosen_after_outcomes"
    assert frozen["a10"]["grid_selection"] == "predeclared"
    assert fragment["spa_export"]["selection_status"] == "chosen_after_outcomes"
    assert "scenario_chosen_after_outcomes" in fragment["spa_export"]["caveats"]
    assert frozen["moves"] == [{"from": "equity", "to": "cand", "weight": 0.1}]
    candidate = next(s for s in read(MANIFEST)["strategies"] if s["id"] == "cand")
    assert frozen["candidate"] == {
        "id": "cand",
        "version": "v1",
        "input_sha256": candidate["sha256"],
    }
    assert fragment["spa_export"]["candidate"]["input_sha256"] == candidate["sha256"]
    assert {s["role"] for s in fragment["series"]} == {"base_portfolio", "portfolio_with_candidate"}
    for artifact in fragment["artifacts"]:
        assert artifact["scope"]["run_id"] == "r-funded"
        data = (pair.parent / artifact["path"]).read_bytes()
        assert artifact["sha256"] == hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize("field", ["shortlist", "manifest_sha256", "strategy_version", "candidate"])
def test_mismatched_candidate_or_stale_selection_writes_nothing(study, tmp_path, field):
    plan, report = study
    if field == "shortlist":
        report["shortlist"] = []
    elif field == "manifest_sha256":
        plan[field] = "b" * 64
    else:
        report["cells"][0][field] = "other"
    with pytest.raises(ValueError):
        freeze(tmp_path, plan, report, "funded", MANIFEST, ANALYZER)
    assert not list(tmp_path.iterdir())
