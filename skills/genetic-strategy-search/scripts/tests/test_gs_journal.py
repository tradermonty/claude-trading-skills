"""Import the published events into a real, disposable research journal."""

from __future__ import annotations

import json
import shutil
import sys
from argparse import Namespace
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from gs_evaluate import evaluate, make_result
from gs_workflow import Search, dispatch, initialize


def _run_search(tmp_path):
    sample = HERE.parent / "assets" / "example"
    for name in ("study.json", "sessions.csv", "bars.csv"):
        shutil.copyfile(sample / name, tmp_path / name)
    config = json.loads((sample / "search.json").read_bytes())
    config["limits"]["slots_per_arm"] = 20
    path = tmp_path / "search.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    root = tmp_path / "work"
    initialize(path, root)
    dispatch(Namespace(command="propose", work_dir=root))
    search = Search(root)
    tasks = search.next_batch().tasks
    # Fail one fold without fabricating a score. The rest arrive out of order.
    request = tasks[0][0]
    replies = [make_result(request, {"error": "no_prices"})]
    replies.extend(evaluate(search.plan, *task) for task in tasks[1:])
    external = tmp_path / "external.json"
    external.write_text(json.dumps(replies[::-1]), encoding="utf-8")
    dispatch(Namespace(command="ingest", work_dir=root, results=external))
    summary = dispatch(Namespace(command="run", work_dir=root))
    assert summary["validation_seen"] and summary["validation_runs"] > 0
    return config, root, request["trial_id"], summary


def _declarations(cfg):
    family = {"family_id": cfg["family_id"]}
    hypothesis = {"hypothesis_id": cfg["hypothesis_id"]}
    validation = cfg["validation"]
    protocol = {
        "hypothesis": cfg["rationale"],
        "mechanism": "Fictional price persistence",
        "falsifier": cfg["falsifier"],
        "objective": {"primary_metric": "median_sharpe", "direction": "higher_is_better"},
        "evaluation_protocol": {"holdout_id": "sealed"},
    }
    declarations = {
        "family_declared": {**family, "name": "Demo family", "mechanism": protocol["mechanism"]},
        "history_scope_declared": {
            **family,
            "covers_since": cfg["development"][0]["start"],
            "trials_completeness": "partial",
            "holdout_access_completeness": "complete",
        },
        "hypothesis_declared": {**family, **hypothesis, "name": "Demo hypothesis"},
        "holdout_declared": {
            **family,
            **hypothesis,
            "holdout_id": "diagnostic-period",
            "role": "validation",
            "period": {"start": validation["start"], "end": validation["end"]},
        },
        "revision_declared": {**hypothesis, "revision_id": cfg["revision_id"], "content": protocol},
    }
    events = [{"type": key, "payload": value} for key, value in declarations.items()]
    events.insert(
        -1,
        {
            "type": "holdout_declared",
            "payload": {
                **family,
                **hypothesis,
                "holdout_id": "sealed",
                "role": "holdout",
                "period": {"start": "2025-06-02", "end": "2025-07-01"},
            },
        },
    )
    return events


def test_search_journal_preserves_failed_trials_and_validation(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(HERE.parents[1] / "strategy-research-journal" / "scripts"))
    import journal

    config, root, failed_id, report = _run_search(tmp_path)
    journal_dir = tmp_path / "journal"

    def command(name, *args):
        status = journal.main([name, "--journal", str(journal_dir), *map(str, args)])
        out, err = capsys.readouterr()
        assert status == 0, err
        return out

    command("init", "--journal-id", "search-test", "--title", "Fictional research")
    setup = tmp_path / "setup.json"
    setup.write_text(json.dumps(_declarations(config)), encoding="utf-8")
    command("import", "--file", setup)
    events = root / "journal-events.jsonl"
    command("import", "--file", events)
    log = (journal_dir / "events.jsonl").read_bytes()
    command("import", "--file", events)
    assert (journal_dir / "events.jsonl").read_bytes() == log
    command("validate")
    stored = [json.loads(line) for line in log.splitlines()]
    runs = {e["payload"]["trial_id"]: e["payload"] for e in stored if e["type"] == "run_recorded"}
    assert runs[failed_id]["status"] == "failed_pre_score"
    assert "no_prices" in runs[failed_id]["failure_note"]
    assert "metrics" not in runs[failed_id]
    assert sum(len(run["extra"]["folds"]) for run in runs.values()) == report["fold_runs"]
    views = [e for e in stored if e["type"] == "holdout_viewed"]
    assert len(views) == 1 and views[0]["payload"]["purpose"] == "diagnostic"
    assert views[0]["capture"] == "retrospective_import"
    paths = command("snapshot", "--output-dir", tmp_path / "snapshot")
    family = json.loads(Path(paths.splitlines()[0]).read_bytes())["families"][0]
    assert (
        next(h for h in family["holdouts"] if h["holdout_id"] == "diagnostic-period")["freshness"]
        == "used"
    )
    counts = family["counts"]
    # Imported observations are lower bounds until the history is reconciled.
    expected = 2 * config["limits"]["slots_per_arm"] + report["validation_runs"]
    assert counts["attempted_runs"] == {"observed_lower_bound": expected, "total": "unknown"}
    assert counts["failed_attempts"]["observed_lower_bound"] == 1
    for key in ("exact_replays", "unverified_reruns"):
        assert counts[key]["observed_lower_bound"] == 0
    assert counts["effective_trials_estimate"] is None

    # Only a human selection is allowed to identify the audited trial.
    shortlist = json.loads((root / "shortlist.json").read_bytes())
    finalist = shortlist["arms"]["genetic"]["finalists"][0]
    chosen = finalist["development_trial_id"]
    decision = {
        "type": "selection_made",
        "payload": {
            "selection_id": "fictional-selection",
            "family_id": config["family_id"],
            "hypothesis_id": config["hypothesis_id"],
            "selected_trial_id": chosen,
            "selected_run_id": runs[chosen]["run_id"],
            "selection_rule": "demo choice after review",
            "candidate_trial_ids": list(runs),
            "rationale": "Exercise journal compatibility on invented observations.",
        },
    }
    choice = tmp_path / "selection.json"
    choice.write_text(json.dumps([decision]), encoding="utf-8")
    command("import", "--file", choice)
    out = tmp_path / "audit"
    version = finalist["rule"]["rule_id"]
    command(
        "export-ledger",
        "--output-dir",
        out,
        "--run-id",
        "fictional-review",
        "--strategy-version",
        version,
    )
    doc = json.loads(next(out.glob("strategy_trial_ledger_*.json")).read_bytes())
    assert (doc["sharpe_unit"], doc["periods_per_year"]) == ("annualized", 252)
    assert len(doc["trials"]) == expected
    monkeypatch.syspath_prepend(str(HERE.parents[1] / "trading-strategy-auditor" / "scripts"))
    import auditor_imports

    parsed, reason = auditor_imports.parse_trial_ledger(
        doc, {"run_id": "fictional-review", "strategy_version": version}
    )
    assert reason is None and len(parsed["trials"]) == expected
    import statistics

    rates = []
    for fold in finalist["development_folds"]:
        path, pointer = fold["series_ref"].split("#/")
        item = json.loads((root / path).read_bytes())[int(pointer.split("/")[0])]
        rates.extend(row[1] for row in item["payload"]["rows"])
    pooled = statistics.mean(rates) / statistics.stdev(rates) * 252**0.5
    assert abs(runs[chosen]["sharpe"]["value"] - pooled) < 1e-10
    assert runs[chosen]["metrics"] == finalist["development_score"]

    # A separate budget with the same inputs and seeds must retain its own
    # attempts, even if an earlier attempt failed and this one succeeds.
    second = tmp_path / "second"
    config["execution_id"] = "fictional-search-02"
    path = tmp_path / "search.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    initialize(path, second)
    independent = dispatch(Namespace(command="run", work_dir=second))
    second_events = second / "journal-events.jsonl"
    command("import", "--file", second_events)
    command("validate")
    latest = [json.loads(line) for line in (journal_dir / "events.jsonl").read_bytes().splitlines()]
    all_runs = [e["payload"] for e in latest if e["type"] == "run_recorded"]
    second_count = 2 * config["limits"]["slots_per_arm"] + independent["validation_runs"]
    assert len({r["run_id"] for r in all_runs}) == expected + second_count
    assert sum(len(r["extra"]["folds"]) for r in all_runs) == (
        report["fold_runs"] + independent["fold_runs"]
    )
    assert len({e["payload"]["view_id"] for e in latest if e["type"] == "holdout_viewed"}) == 2
    assert all("replay_of_run_id" not in r for r in all_runs)


@pytest.mark.parametrize("value", [None, "", "bad id", 1])
def test_require_declared_execution_id(tmp_path, value):
    config = json.loads((HERE.parent / "assets/example/search.json").read_bytes())
    if value is None:
        del config["execution_id"]
    else:
        config["execution_id"] = value
    path = tmp_path / "search.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    with pytest.raises(ValueError, match="execution_id"):
        initialize(path, tmp_path / "out")
