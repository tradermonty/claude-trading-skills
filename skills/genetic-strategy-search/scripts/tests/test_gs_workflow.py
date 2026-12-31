"""Exercise the same generation protocol used for manual and automatic dispatch."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2]
SAMPLE = SKILL / "assets" / "example"
sys.path.insert(0, str(SKILL / "scripts"))

from gs_common import parse, read_json, write_json
from gs_evaluate import make_result
from gs_plan import _signal_module
from gs_workflow import Search, dispatch, initialize


@pytest.fixture()
def cfg(tmp_path):
    for file in ("study.json", "bars.csv", "sessions.csv"):
        shutil.copyfile(SAMPLE / file, tmp_path / file)
    c = read_json(SAMPLE / "search.json")
    c["limits"].update(slots_per_arm=12, population=6, generations=2)
    return c


def start(root, cfg):
    path = root.parent / "search.json"
    write_json(path, cfg)
    return initialize(path, root)


def command(name, root, results=None):
    return dispatch(Namespace(command=name, work_dir=root, results=results))


def snapshots(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def read_lines(path):
    return [parse(s) for s in path.read_bytes().splitlines()]


def cli(tmp_path, *args):
    return subprocess.run(
        [sys.executable, "-B", "-S", str(SKILL / "scripts" / "search.py"), *map(str, args)],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        timeout=90,
    )


def test_example_and_cli(tmp_path):
    help_text = cli(tmp_path, "--help")
    assert help_text.returncode == 0
    assert all(
        name in help_text.stdout for name in ("plan", "propose", "evaluate", "ingest", "run")
    )
    root = tmp_path / "run"
    p = cli(tmp_path, "plan", "--config", SAMPLE / "search.json", "--output-dir", root)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout)["maximum_fold_runs"] == 404
    r = cli(tmp_path, "run", "--work-dir", root)
    assert r.returncode == 0, r.stderr
    summary = json.loads(r.stdout)
    expected = read_json(SAMPLE / "expected.json")
    assert summary["matched"].pop("best_median_sharpe") == pytest.approx(
        expected["matched"].pop("best_median_sharpe")
    )
    assert summary == expected
    report = read_json(root / "shortlist.json")
    assert report["unequal_eligible_counts"]
    assert report["arms"]["genetic"]["duplicate"] > 0
    winners = [a["finalists"][0] for a in report["arms"].values()]
    assert winners[0]["rule"] == winners[1]["rule"]
    assert winners[0]["development_trial_id"] != winners[1]["development_trial_id"]
    for winner in winners:
        assert winner["rule"]["conditions"] == ["quiet", "recent_decline"]
        ledger = winner["development_folds"][0]["ledger"]
        assert ledger[0]["net_return"] == pytest.approx(109 / 108 * 0.9995 / 1.0005 - 1)
        transfer = winner["handoff"]
        series = (root / transfer["net_series"]).read_bytes()
        assert hashlib.sha256(series).hexdigest() == transfer["series_sha256"]
        assert (
            read_json(root / transfer["robustness_study"])["rule"]["id"]
            == winner["rule"]["rule_id"]
        )


@pytest.mark.parametrize(
    ("fields", "value", "error"),
    [
        ("limits.fold_runs", 51, "fold_runs"),
        ("limits.slots_per_arm", 13, "insufficient generations"),
        ("limits.finalists", 13, "limits.finalists"),
        ("limits.generations", 0, "generations"),
        ("limits.proposals_per_arm", 11, "proposals_per_arm"),
        ("limits.population", True, "population"),
        ("limits.elite", 7, "elite"),
        ("seeds.random", 0.5, "seeds.random"),
        ("crossover_probability", 1.5, "crossover_probability"),
        ("mutation_probability", False, "mutation_probability"),
        ("annualization", 0, "annualization"),
        ("minimum_round_trips", 0, "minimum_round_trips"),
        ("costs.fee_bps", 9999, "costs"),
        ("hypothesis_id", "demo_family", "distinct"),
        ("revision_id", "NO", "revision_id"),
        ("rationale", "  ", "rationale"),
        ("falsifier", "", "falsifier"),
        ("signal_study", "../outside.json", "signal_study"),
        ("validation_seen", True, "already seen"),
        ("validation.start", "2025-03-21", "overlap"),
        ("validation.start", "2025-03-25", "embargo"),
        ("validation.end", "2025-04-25", "sealed holdouts"),
        ("validation.id", "late", "duplicate fold"),
        ("development", [], "development"),
        ("ranking", "profit", "unsupported ranking"),
        ("catalog_sha256", "a" * 64, "catalog_sha256 mismatch"),
        ("data_sha256", "b" * 64, "data_sha256 mismatch"),
        ("panel_sha256", "c" * 64, "panel_sha256 mismatch"),
        ("conditions.active", "d" * 64, "wrong rule pin"),
        ("instrument", "OTHER", "single instrument"),
        ("calendar", "OTHER", "calendar mismatch"),
        ("max_conditions", 4, "max_conditions"),
        ("holding_sessions", [1, 1], "unique"),
        ("holding_sessions", [True], "holding_sessions"),
        ("holdout", "extra.csv", "unsupported fields"),
    ],
)
def test_reject_incomplete_or_unbounded_input(cfg, tmp_path, fields, value, error):
    keys = fields.split(".")
    obj = cfg if len(keys) == 1 else cfg[keys[0]]
    obj[keys[-1]] = value
    root = tmp_path / "invalid"
    with pytest.raises(ValueError, match=error):
        start(root, cfg)
    assert not root.exists()


def test_warmup_is_never_scored(cfg, tmp_path):
    cfg["development"][0]["start"] = "2025-01-02"
    with pytest.raises(ValueError, match="warm-up"):
        start(tmp_path / "out", cfg)


def test_no_budget_no_dispatch(cfg, tmp_path):
    del cfg["limits"]["fold_runs"]
    write_json(tmp_path / "search.json", cfg)
    result = cli(
        tmp_path, "plan", "--config", tmp_path / "search.json", "--output-dir", tmp_path / "work"
    )
    assert result.returncode == 2 and "fold_runs" in result.stderr
    assert "Traceback" not in result.stderr and not (tmp_path / "work").exists()


def test_resume_reverse_and_single_validation_use(tmp_path, cfg, monkeypatch):
    a, b = tmp_path / "auto", tmp_path / "manual"
    start(a, cfg)
    start(b, cfg)
    full = command("run", a)
    assert full["validation_seen"]
    # Read each stage afresh, including a validation dispatch without results.
    for i in range(1, 4):
        record = command("propose", b)
        assert record["phase"] == ("validation" if i == 3 else "development")
        assert read_json(b / "checkpoint.json")["validation_seen"] == (i == 3)
        assert record == command("propose", b)
        command("evaluate", b)
        path = b / record["batch"] / "results.json"
        original = read_json(path)
        write_json(path, original[::-1])
        if i != 2:
            result = command("ingest", b)
        else:
            result = command("ingest", b, path)
    assert full == result
    assert snapshots(a) == snapshots(b)
    with pytest.raises(ValueError, match="complete"):
        command("propose", b)

    def unexpected(*args):
        pytest.fail("a verified resume must never dispatch new evaluations")

    monkeypatch.setattr("gs_workflow.evaluate", unexpected)
    assert full == command("run", b)
    assert snapshots(a) == snapshots(b)


@pytest.mark.parametrize(
    "what",
    [
        "plan",
        "stale",
        "requests",
        "proposals",
        "rehashed_date",
        "duplicate",
        "missing",
        "extra",
        "committed",
        "receipt",
        "checkpoint",
        "hash",
    ],
)
def test_reject_tampering_and_missing_folds(tmp_path, cfg, what):
    root = tmp_path / "work"
    start(root, cfg)
    old = read_json(root / "checkpoint.json")
    command("propose", root)
    batch = root / "batch-001"
    command("evaluate", root)
    if what in ("requests", "proposals"):
        path = batch / (what + ".json")
        data = read_json(path)
        data[0]["seed"] += 1
        write_json(path, data)
    elif what in ("committed", "receipt", "stale"):
        command("ingest", root)
        if what == "committed":
            write_json(batch / "results.json", [])
        elif what == "receipt":
            write_json(batch / "receipt.json", "changed")
        else:
            write_json(root / "checkpoint.json", old)
    elif what == "checkpoint":
        write_json(root / "checkpoint.json", {**old, "validation_seen": True})
    elif what == "plan":
        path = root / "search-plan.json"
        write_json(path, {**read_json(path), "capital": 1})
    else:
        path = batch / "results.json"
        data = read_json(path)
        if what == "rehashed_date":
            payload = data[0]["payload"]
            payload["rows"][0][0] = "2035-01-01"
            data[0] = make_result(read_json(batch / "requests.json")[0], payload)
        if what == "duplicate":
            data[1] = data[0]
        if what == "missing":
            data.pop()
        if what == "extra":
            data.append(data[0])
        if what == "hash":
            data[0]["result_sha256"] = "c" * 64
        write_json(path, data)
    with pytest.raises(ValueError):
        command("run", root)
    assert not (root / "batch-002").exists()


def test_no_eligible_trial_skips_validation(tmp_path, cfg):
    root = tmp_path / "work"
    cfg["minimum_round_trips"] = 1000
    start(root, cfg)
    r = command("run", root)
    assert r["matched"]["higher_median_sharpe"] is None
    assert r["validation_seen"] is False and r["fold_runs"] == 48
    report = read_json(root / "shortlist.json")
    assert all(not a["finalists"] for a in report["arms"].values())
    assert len(read_lines(root / "trials.jsonl")) == 24


def test_against_tiny_exhaustive_search(tmp_path, cfg):
    cfg["conditions"] = {k: cfg["conditions"][k] for k in ("quiet", "recent_decline")}
    cfg["holding_sessions"] = [1, 2]
    root = tmp_path / "work"
    assert start(root, cfg)["rule_count"] == 6
    result = command("run", root)
    assert result["matched"]["slots_per_arm"] == result["matched"]["shared_rules"] == 6
    assert result["matched"]["higher_median_sharpe"] == "tie"
    expected = (
        {(("quiet",), h) for h in (1, 2)}
        | {(("recent_decline",), h) for h in (1, 2)}
        | {(("quiet", "recent_decline"), h) for h in (1, 2)}
    )
    trials = read_lines(root / "trials.jsonl")
    for arm in ("genetic", "random"):
        rows = [x for x in trials if x["phase"] == "development" and x["arm"] == arm]
        assert {
            (tuple(x["rule"]["conditions"]), x["rule"]["holding_sessions"]) for x in rows
        } == expected
        assert (
            max(x["score"]["median_sharpe"] for x in rows if x["score"])
            == result["matched"]["best_median_sharpe"][arm]
        )


def test_selection_seed_is_a_new_trial(tmp_path, cfg):
    plans = []
    for seed in (17, 18):
        cfg["seeds"]["genetic"] = seed
        root = tmp_path / str(seed)
        start(root, cfg)
        plans.append(Search(root).next_batch())
    assert {r["trial_id"] for r in plans[0].requests}.isdisjoint(
        {r["trial_id"] for r in plans[1].requests}
    )


def test_no_retry_budget_reports_no_evolved_rules(tmp_path, cfg):
    cfg["limits"]["proposals_per_arm"] = cfg["limits"]["slots_per_arm"]
    root = tmp_path / "work"
    start(root, cfg)
    command("run", root)
    arms = read_json(root / "shortlist.json")["arms"]
    assert arms["genetic"]["parent_derived_slots"] == 0
    assert arms["genetic"]["fallback_slots"] == 6
    assert arms["random"]["fallback_slots"] == 0


def _mutate_future(tmp_path, cfg):
    bars = tmp_path / "bars.csv"
    lines = bars.read_text().splitlines()
    for i, row in enumerate(lines):
        fields = row.split(",")
        if cfg["validation"]["start"] <= fields[0] <= "2025-12-31":
            fields[2:6] = ["50"] * 4
            lines[i] = ",".join(fields)
    bars.write_bytes(("\n".join(lines) + "\n").encode())
    path = tmp_path / "study.json"
    study = read_json(path)
    study["panel"]["observations"]["sha256"] = hashlib.sha256(bars.read_bytes()).hexdigest()
    write_json(path, study)
    module = _signal_module()
    catalog, panel = module.load_study(path)
    out = tmp_path / "updated"
    out.mkdir()
    info = module.evaluate(catalog, panel, out)
    for key in ("data_sha256", "panel_sha256"):
        cfg[key] = info[key]


def test_future_prices_cannot_change_development_selection(tmp_path, cfg):
    def replay(root):
        start(root, cfg)
        command("run", root)
        return read_json(root / "shortlist.json"), read_lines(root / "proposals.jsonl")

    a, p = replay(tmp_path / "original")
    _mutate_future(tmp_path, cfg)
    b, q = replay(tmp_path / "altered")
    assert a["plan_sha256"] != b["plan_sha256"]
    assert a["matched"] == b["matched"]
    assert [{k: v for k, v in x.items() if k != "trial_id"} for x in p] == [
        {k: v for k, v in x.items() if k != "trial_id"} for x in q
    ]
    for arm in a["arms"]:
        f1, f2 = (report["arms"][arm]["finalists"] for report in (a, b))
        assert f1
        assert [x["rule"] for x in f1] == [x["rule"] for x in f2]
        assert f1[0]["validation"]["total_return"] != f2[0]["validation"]["total_return"]


@pytest.mark.parametrize("raw", ['{"a":1,"a":2}', "[NaN]", "[1e-500]"])
def test_malformed_input(raw):
    with pytest.raises(ValueError):
        parse(raw)


def test_interruption_before_validation_requests_marks_access(cfg, tmp_path, monkeypatch):
    from gs_workflow import Batch

    cfg["limits"]["slots_per_arm"] = 6
    root = tmp_path / "run"
    start(root, cfg)
    command("propose", root)
    command("evaluate", root)
    assert command("ingest", root)["next"] == "validation"

    def interrupted(self):
        raise OSError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(Batch, "issue", interrupted)
        with pytest.raises(OSError):
            command("propose", root)
    assert read_json(root / "checkpoint.json")["validation_seen"] is True
    assert command("run", root)["validation_seen"] is True


@pytest.mark.parametrize("phase", ["development", "validation"])
def test_interrupted_local_attempt_is_charged_once(cfg, tmp_path, monkeypatch, phase):
    import gs_workflow

    cfg["limits"].update(slots_per_arm=6, fold_runs=28)
    root = tmp_path / "run"
    start(root, cfg)
    if phase == "validation":
        command("propose", root)
        command("evaluate", root)
        assert command("ingest", root)["next"] == "validation"
    search = Search(root)
    batch = search.next_batch()
    assert batch.phase == phase
    attempts = []
    original = gs_workflow.evaluate

    def interrupted(plan, request, rule, fold):
        attempts.append(request["run_id"])
        result = original(plan, request, rule, fold)
        if len(attempts) == 2:
            raise OSError("lost result")
        return result

    monkeypatch.setattr(gs_workflow, "evaluate", interrupted)
    with pytest.raises(OSError, match="lost result"):
        command("run", root)
    assert read_json(root / "checkpoint.json")["validation_seen"] == (phase == "validation")
    path = batch.path / "results.json"
    assert not path.exists()
    # A complete external array must not silently replace an interrupted local run.
    foreign = tmp_path / "foreign.json"
    replies = [make_result(req, {"error": "external"}) for req in batch.requests]
    write_json(foreign, replies)
    with pytest.raises(ValueError, match="interrupted local"):
        command("ingest", root, foreign)
    write_json(path, replies)
    with pytest.raises(ValueError, match="interrupted local"):
        command("run", root)
    path.unlink()

    command("evaluate", root)
    assert attempts == [req["run_id"] for req in batch.requests]
    assert not list(batch.path.glob("attempt-*.json"))
    results = read_json(path)
    assert results[0]["status"] == "completed"
    assert results[1] == make_result(batch.requests[1], {"error": "interrupted"})
    with pytest.raises(ValueError, match="conflicting local"):
        command("ingest", root, foreign)
    write_json(path, replies)
    with pytest.raises(ValueError, match="conflicting local"):
        command("ingest", root)
    write_json(path, results[::-1])
    summary = command("run", root)
    assert summary["fold_runs"] == 28
    assert len(attempts) == len(set(attempts))
    assert not list(root.glob("batch-*/local-digest.json"))
    failed = [
        event["payload"]
        for event in read_lines(root / "journal-events.jsonl")
        if event["type"] == "run_recorded"
        and event["payload"]["trial_id"] == batch.requests[1]["trial_id"]
    ]
    assert len(failed) == 1 and failed[0]["status"] == "failed_pre_score"
    assert "interrupted" in failed[0]["failure_note"]


def test_interruption_publishing_local_results_never_redispatches(cfg, tmp_path, monkeypatch):
    import gs_workflow

    root = tmp_path / "run"
    start(root, cfg)
    command("propose", root)
    batch = Search(root).next_batch()

    def interrupted(path, data):
        if path.name == "results.json":
            raise OSError("batch publication interrupted")
        write_json(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(gs_workflow, "write_json", interrupted)
        with pytest.raises(OSError, match="publication interrupted"):
            command("evaluate", root)

    def unexpected(*args):
        pytest.fail("attempts already persisted")

    monkeypatch.setattr(gs_workflow, "evaluate", unexpected)
    command("evaluate", root)
    assert all(r["status"] == "completed" for r in read_json(batch.path / "results.json"))
    assert not list(batch.path.glob("attempt-*.json"))
    command("ingest", root)


def test_cli_rejects_stale_inputs_and_incompatible_export(cfg, tmp_path, capsys, monkeypatch):
    import gs_workflow
    from search import main

    root = tmp_path / "work"
    path = tmp_path / "search.json"
    write_json(path, cfg)
    assert main(["plan", "--config", str(path), "--output-dir", str(root)]) == 0
    assert main(["plan", "--config", str(path), "--output-dir", str(root)]) == 2
    with pytest.raises(SystemExit) as err:
        main(["export-manifoldbt", "--work-dir", str(root)])
    assert err.value.code == 2

    def error(*args):
        raise OSError("test write failure")

    monkeypatch.setattr(gs_workflow, "dispatch", error)
    assert main(["run", "--work-dir", str(root)]) == 1
    assert "test write failure" in capsys.readouterr().err
