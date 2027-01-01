"""Whole-sequence checks, including crash windows around release and journal writes."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tests"))
import rs_demo
import rs_journal
import rs_store
import rs_workflow
import sequence
from rs_common import digest, parse, read, sha, sibling, write
from rs_final import IDENTITY, dates
from rs_plan import STAGES, validate_plan
from rs_store import State, exclusive
from rs_workflow import dispatch
from test_rs_explore import adapt, pool_replies


@pytest.fixture
def study(tmp_path):
    d = tmp_path / "demo"
    rs_demo.prepare(d)
    return d


def start(d):
    return dispatch("plan", d / "work", sequence=d / "sequence.json", journal=d / "journal")


def log(d):
    return [parse(line) for line in (d / "journal/events.jsonl").read_bytes().splitlines()]


def views(d):
    return [
        i
        for i in log(d)
        if i["type"] == "holdout_viewed" and i["payload"]["purpose"] == "final_evaluation"
    ]


def issue(d):
    start(d)
    frozen = dispatch("run", d / "work")
    assert frozen["status"] == "WAITING_FOR_RELEASE" and frozen["charged_runs"] == 3
    return frozen["claim_sha256"]


def release(d):
    token = issue(d)
    info = dispatch("resume", d / "work", release=token)
    assert info["status"] == "WAITING_FOR_INPUT"
    assert info["holdout_viewed"]
    rs_demo.respond(d)
    return d / "response.json"


def fingerprint(row):
    return {**row, "result_sha256": digest({k: v for k, v in row.items() if k != "result_sha256"})}


def test_demo_cli(tmp_path, capsys):
    d = tmp_path / "sample"
    work = d / "work"
    assert rs_demo.main(["prepare", "--directory", str(d)]) == 0

    def run(cmd, *options):
        assert sequence.main([cmd, "--work-dir", str(work), *map(str, options)]) == 0
        return json.loads(capsys.readouterr().out)

    before = log(d)
    p = run("plan", "--journal", d / "journal", "--sequence", d / "sequence.json")
    assert p["status"] == "PLANNED" and log(d) == before
    assert [s["id"] for s in p["stages"]] == list(STAGES)
    frozen = run("run")
    assert not views(d) and not (work / "request.json").exists()
    assert frozen == run("status") == run("resume")
    with pytest.raises(ValueError, match="exact"):
        dispatch("resume", work, release="not-the-token")
    request = run("resume", "--release", frozen["claim_sha256"])
    assert request["status"] == "WAITING_FOR_INPUT"
    assert run("resume") == request
    assert len(views(d)) == 1
    assert rs_demo.main(["respond", "--directory", str(d)]) == 0
    summary = run("resume", "--result", d / "response.json")
    assert summary == run("status") == run("resume")
    assert summary["blocking_reasons"] and summary["missing_evidence"]
    assert summary["audit_sha256"] == sha(work / "audit/audit.json")
    assert summary["completed"] == list(STAGES)
    expected = read(HERE.parent / "assets/example/expected.json")
    assert {k: summary[k] for k in expected} == expected
    assert len(views(d)) == 1
    assert sum(e["type"] == "run_recorded" for e in log(d)) == 4
    assert "HOLD" in (work / "report.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("route", ["pool", "genetic"])
def test_discovery_through_real_audit(tmp_path, route):
    d = tmp_path
    cfg = adapt(rs_demo.config(), d / "inputs", route)
    work = d / "work"
    write(d / "sequence.json", cfg)
    rs_journal.demo(cfg, d / "journal")
    start(d)
    first = dispatch("run", work)
    if route == "pool":
        assert first["status"] == "WAITING_FOR_INPUT"
        assert dispatch("resume", work) == first
        external = d / "replies.json"
        write(external, {"wrong": []})
        with pytest.raises(ValueError, match="requested studies"):
            dispatch("resume", work, replies=external)
        assert dispatch("status", work) == first
        write(external, pool_replies(d / "inputs", read(work / "validation-requests.json")))
        first = dispatch("resume", work, replies=external)
    assert first["status"] == "WAITING_FOR_RELEASE"
    assert not views(d)
    dispatch("resume", work, release=first["claim_sha256"])
    request = read(work / "request.json")
    claim = request["claim"]
    if route == "pool":
        assert claim["parameters"]["base_versions"] == {"equity": "v1", "bond": "v1"}
        assert claim["parameters"]["moves"] == [{"from": "equity", "to": "buffer", "weight": 0.1}]
    else:
        assert len(claim["candidate_id"]) == 64
    row = {
        **{k: claim[k] for k in IDENTITY.split()},
        "schema": "research_final_result",
        "schema_version": "1.0",
        "status": "completed",
        "request_sha256": request["request_sha256"],
        "net": [[day, 0.001 if i % 3 else -0.001] for i, day in enumerate(dates(claim))],
        "comparator": [[day, 0.0] for day in dates(claim)],
        "evidence": {},
        "metrics": {},
    }
    write(d / "response.json", fingerprint(row))
    result = dispatch("resume", work, result=d / "response.json")
    assert result["completed"] == list(STAGES)
    assert not result["human_review"] and result["trade_authorization"] == "NOT_AUTHORIZED"
    assert result["charged_runs"] == first["charged_runs"] + 1
    assert len(views(d)) == 1
    assert result["disposition"] in ("HOLD", "INSUFFICIENT_EVIDENCE")
    assert dispatch("resume", work) == result


def test_audit_checkpoint_cannot_hide_an_intervening_view(study, monkeypatch):
    response = release(study)
    work = study / "work"
    cfg = read(work / "plan.json")
    complete = State.complete

    def interrupt(state, ack):
        if state.stage == "audit":
            raise InterruptedError
        complete(state, ack)

    with monkeypatch.context() as m:
        m.setattr(State, "complete", interrupt)
        with pytest.raises(InterruptedError):
            dispatch("resume", work, result=response)

    original = sha(work / "audit.json")
    store = rs_journal.sibling(rs_journal.JOURNAL, "journal_store")
    view = {
        "type": "holdout_viewed",
        "payload": {
            "view_id": "extra-view",
            "hypothesis_id": cfg["hypothesis_id"],
            "purpose": "diagnostic",
            "holdout_id": cfg["holdout_id"],
        },
    }
    store.write_events(study / "journal", [view], capture="contemporaneous")
    summary = dispatch("resume", work)
    assert summary["journal_advanced"] and not summary["human_review"]
    assert "Reconcile" in summary["next_action"]
    assert summary == dispatch("status", work)
    assert sha(work / "audit.json") == original and len(views(study)) == 1


def test_no_survivors(study):
    cfg = read(study / "sequence.json")
    cfg["checks"]["min_return"] = 1.0
    write(study / "sequence.json", cfg)
    start(study)
    work = study / "work"
    summary = dispatch("run", work)
    assert summary["status"] == "NO_SURVIVORS"
    assert summary["charged_runs"] == 3 and not summary["holdout_viewed"]
    assert dispatch("resume", work) == summary
    assert not (work / "freeze.json").exists() and not views(study)


@pytest.mark.parametrize(
    ("first", "second", "tolerance", "reasons"),
    [
        (0.009999, 0, 1e-6, []),
        (0.01, 0, 0, ["min_return", "min_improvement"]),
        (0.2, -0.1, 0, ["max_drawdown"]),
    ],
)
def test_validation_uses_dated_paths_at_thresholds(study, first, second, tolerance, reasons):
    cfg = read(study / "sequence.json")
    cfg["checks"].update(
        min_return=0.01, min_improvement=0.01, max_drawdown=0.1, tolerance=tolerance
    )
    path = study / "inputs/study.json"
    spec = read(path)
    spec["runner_version"] = "external-v1"
    for baseline, comparator in zip(spec["baseline"], spec["comparator"]):
        baseline[1] = comparator[1] = 0
    spec["baseline"][0][1], spec["baseline"][1][1] = first, second
    write(path, spec)
    cfg["inputs"]["study.json"] = sha(path)
    cfg["quality"]["inputs_sha256"] = digest(cfg["inputs"])
    write(study / "sequence.json", cfg)
    work = study / "work"
    start(study)
    assert dispatch("run", work)["status"] == "WAITING_FOR_INPUT"
    requests = read(work / "validation-requests.json")["requests"][spec["run_id"]]
    make_result = sibling("strategy-robustness-tester", "srt_plan").make_result
    replies = []
    for request in requests:
        rows = [[day, value, 0, 1, 0] for day, value in spec["baseline"]]
        # Only the last stress path crosses the limit, below report precision.
        if reasons and request == requests[-1]:
            rows[2][1] = -1e-19
        replies.append(make_result(request, {"rows": rows, "round_trips": 0, "missed_fills": 0}))
    write(study / "replies.json", {spec["run_id"]: replies[::-1]})
    info = dispatch("resume", work, replies=study / "replies.json")
    assert info["status"] == ("NO_SURVIVORS" if reasons else "WAITING_FOR_RELEASE")
    decision = read(work / "validate.json")["data"]["decisions"][0]
    assert decision["reasons"] == [requests[-1]["cell_id"] + ":" + key for key in reasons]
    assert not views(study)


def test_exact_final_improvement_is_compared_before_float_conversion(study):
    cfg = read(study / "sequence.json")
    cfg["checks"]["tolerance"] = 0
    write(study / "sequence.json", cfg)
    response = release(study)
    data = read(response)
    data["net"] = [[day, 0] for day, _ in data["comparator"]]
    data["net"][0][1] = 0.01
    data["net"][1][1] = -1e-19
    data["metrics"] = {"improvement": 0.01}
    write(response, fingerprint(data))
    with pytest.raises(ValueError, match="Reported final metric"):
        dispatch("resume", study / "work", result=response)
    data["net"][1][1] = 0
    write(response, fingerprint(data))
    assert dispatch("resume", study / "work", result=response)["status"] == "AUDITED"
    assert len(views(study)) == 1


@pytest.mark.parametrize(
    "evidence",
    [
        {"replay": {"run_id": "another-run", "strategy_version": "v1"}},
        {"perturbation": {"run_id": "demo-run", "strategy_version": "v2"}},
        {"sensitivity": {}},
    ],
)
def test_invalid_evidence_never_commits_final_result(study, evidence):
    response = release(study)
    work = study / "work"
    original = read(response)
    before = log(study)
    write(response, fingerprint({**original, "evidence": evidence}))
    with pytest.raises(ValueError):
        dispatch("resume", work, result=response)
    assert log(study) == before
    assert not (work / "evaluate.json").exists() and not (work / "audit").exists()
    assert dispatch("status", work)["status"] == "WAITING_FOR_INPUT"
    original["evidence"]["fills"] = "date,symbol,side,quantity,price,fees,decision_date\n"
    write(response, fingerprint(original))
    assert dispatch("resume", work, result=response)["status"] == "AUDITED"
    assert (work / "audit/fills.csv").read_text() == original["evidence"]["fills"]
    assert len(views(study)) == 1


@pytest.mark.parametrize("kind", ["failed", "missing", "summary"])
def test_failure_or_missing_evidence_is_not_a_pass(study, kind):
    response = release(study)
    src = read(response)
    src["comparator"] = []
    if kind != "missing":
        src["net"] = []
    if kind == "failed":
        src["status"] = "failed"
    else:
        src["metrics"] = {"improvement": 0.6}
    write(response, fingerprint(src))
    work = study / "work"
    result = dispatch("resume", work, result=response)
    assert dispatch("resume", work) == result
    if kind == "failed":
        assert result["status"] == "FINAL_FAILED" and "audit" not in result["completed"]
        assert log(study)[-1]["payload"]["status"] == "failed_pre_score"
    else:
        assert result["disposition"] == "INSUFFICIENT_EVIDENCE" and not result["human_review"]
    with pytest.raises(ValueError, match="permitted"):
        dispatch("resume", work, release=result["claim_sha256"])
    with pytest.raises(ValueError, match="pending"):
        dispatch("resume", work, result=response)
    assert len(views(study)) == 1


@pytest.mark.parametrize(
    "error",
    [
        "digest",
        "dates",
        "mismatch",
        "missing",
        "run",
        "strategy",
        "terms",
        "costs",
        "metrics",
        "nonpositive",
        "status",
        "unknown",
    ],
)
def test_altered_final_reply(study, error):
    path = release(study)
    data = read(path)
    if error == "dates":
        data["net"][1][0] = data["net"][0][0]
    elif error == "missing":
        data["comparator"].pop()
    elif error == "metrics":
        data["metrics"]["improvement"] = 0.45
    elif error == "nonpositive":
        data["net"][0][1] = -1
    else:
        key = {
            "digest": "result_sha256",
            "mismatch": "candidate_id",
            "run": "run_id",
            "strategy": "strategy_version",
            "terms": "request_sha256",
            "costs": "runner",
            "status": "status",
            "unknown": "command",
        }[error]
        data[key] = "wrong"
    write(path, data if error == "digest" else fingerprint(data))
    with pytest.raises(ValueError):
        dispatch("resume", study / "work", result=path)
    assert len(views(study)) == 1 and not (study / "work/evaluate.json").exists()


@pytest.mark.parametrize("phase", ["before", "after"])
def test_release_boundary_never_automatically_reopens(study, monkeypatch, phase):
    token = issue(study)
    work = study / "work"
    original = rs_journal.release

    def interrupt(*args):
        if phase == "after":
            original(*args)
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(rs_journal, "release", interrupt)
        with pytest.raises(InterruptedError):
            dispatch("resume", work, release=token)
    summary = dispatch("resume", work)
    assert not (work / "request.json").exists()
    if phase == "before":
        assert summary["status"] == "WAITING_FOR_RELEASE" and not views(study)
        dispatch("resume", work, release=token)
    else:
        assert summary["status"] == "RECONCILIATION_REQUIRED"
        with pytest.raises(ValueError, match="Reconcile"):
            dispatch("resume", work, release=token)
    assert len(views(study)) == 1


@pytest.mark.parametrize("step", ["register", "record", "freeze", "finish", "receipt"])
def test_interrupted_after_write_before_ack(study, step, monkeypatch):
    root = study / "work"
    if step in ("finish", "receipt"):
        result = release(study)
        cmd = "resume"
    else:
        start(study)
        result = None
        cmd = "run"
    with monkeypatch.context() as patch:
        if step == "receipt":

            def interrupted(self):
                raise InterruptedError

            patch.setattr(State, "accept_pending", interrupted)
        else:
            fn = getattr(rs_journal, step)

            def interrupt(*args):
                fn(*args)
                raise InterruptedError

            patch.setattr(rs_journal, step, interrupt)
        with pytest.raises(InterruptedError):
            dispatch(cmd, root, result=result)
    if step == "receipt":
        assert dispatch("status", root)["status"] == "IN_PROGRESS"
        with pytest.raises(ValueError, match="pending"):
            dispatch("resume", root, result=result)
    with monkeypatch.context() as patch:
        if step != "register":
            patch.setattr(rs_workflow, "explore", lambda *args: pytest.fail("repeated exploration"))
        resumed = dispatch("resume", root)
    assert resumed["status"] in ("AUDITED", "WAITING_FOR_RELEASE")
    saved = log(study)
    assert len(saved) == len({e["event_id"] for e in saved})
    assert sum(e["type"] == "run_recorded" for e in saved) == resumed["charged_runs"]


def test_unacknowledged_local_dispatch_never_retries(study, monkeypatch):
    start(study)

    def stop(*args):
        raise InterruptedError

    with monkeypatch.context() as patch:
        patch.setattr(rs_workflow, "validate", stop)
        with pytest.raises(InterruptedError):
            dispatch("run", study / "work")
    info = dispatch("resume", study / "work")
    assert info["status"] == "RECONCILIATION_REQUIRED"
    assert not views(study)


def test_single_worker_and_checkpoint_recovery(study, monkeypatch):
    start(study)
    root = study / "work"
    with exclusive(root), pytest.raises(ValueError, match="worker"):
        dispatch("run", root)
    with monkeypatch.context() as patch:

        def crash(*args):
            raise InterruptedError

        patch.setattr(rs_store, "write", crash)
        with pytest.raises(InterruptedError):
            dispatch("run", root)
    # Recreate an interrupted checkpoint write after a durable log append.
    initial = read(root / "checkpoint.json")
    with exclusive(root):
        s = State(root)
        assert s.done == []
        s.save_result(rs_journal.register(s.cfg, s.journal))
    write(root / "checkpoint.json", initial)
    assert dispatch("resume", root)["status"] == "WAITING_FOR_RELEASE"
    write(root / "checkpoint.json", initial)
    with pytest.raises(ValueError, match="checkpoint"):
        dispatch("resume", root)


@pytest.mark.parametrize(
    "target",
    [
        "config",
        "input",
        "copy",
        "receipt",
        "artifacts",
        "log",
        "code",
        "plan",
        "history",
        "injected",
    ],
)
def test_resume_requires_intact_evidence(study, target, monkeypatch):
    issue(study)
    work = study / "work"
    if target == "code":
        monkeypatch.setattr("rs_plan.code_digest", lambda: "changed")
    else:
        path = {
            "config": study / "sequence.json",
            "input": study / "inputs/study.json",
            "copy": work / "inputs/study.json",
            "receipt": work / "freeze.json",
            "artifacts": work / "validate/study-000/results.json",
            "log": work / "decisions.jsonl",
            "plan": work / "plan.json",
            "history": study / "journal/events.jsonl",
            "injected": work / "inputs/replies.json",
        }[target]
        if target == "plan":
            write(path, {**read(path), "run_id": "changed"})
        else:
            path.write_bytes(b"{}")
    with pytest.raises((ValueError, KeyError)):
        dispatch("resume", work)


def test_no_reuse_of_execution(study):
    issue(study)
    second = study / "second"
    dispatch("plan", second, sequence=study / "sequence.json", journal=study / "journal")
    with pytest.raises(ValueError):
        dispatch("run", second)


def test_cli_missing_input_and_no_traceback(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-S",
            "-B",
            str(HERE / "sequence.py"),
            "status",
            "--work-dir",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 2 and not result.stdout and "Traceback" not in result.stderr
    assert "plan.json" in result.stderr


@pytest.mark.parametrize(
    "field,value",
    [
        ("runner", "arbitrary"),
        ("command", "shell"),
        ("route", "unknown"),
        ("scope", "portfolio"),
        ("stages.0.after", ["freeze"]),
        ("stages.1.id", "register"),
        ("stages.5.output", "wrong"),
        ("stages.0.id", "other"),
        ("budget.runs", True),
        ("budget.candidates", 0),
        ("seed", -1),
        ("periods.final.start", "2024-01-05"),
        ("periods.validation.end", "2025-05-01"),
        ("periods.final.start", "2025-05-03"),
        ("checks.max_drawdown", 1),
        ("checks.tolerance", 0.1),
        ("quality.status", "NOT_TESTED"),
        ("quality.checked_rows", 0),
        ("quality.cutoff", "2026-01-02"),
        ("quality.inputs_sha256", "wrong"),
        ("decision_inputs", []),
        ("final_checks", ["A1"]),
        ("comparator", "strategy"),
        ("run_id", "demo-revision"),
        ("currency", "US"),
        ("inputs", {"../f.csv": "0" * 64}),
        ("explore", {"study": "study.json", "command": "tool"}),
    ],
)
def test_closed_plan(study, field, value):
    cfg = read(study / "sequence.json")
    ref = cfg
    parts = field.split(".")
    for key in parts[:-1]:
        ref = ref[int(key) if key.isdigit() else key]
    ref[parts[-1]] = value
    with pytest.raises(ValueError):
        validate_plan(cfg)


def test_reported_contradiction_goes_to_auditor(study):
    path = release(study)
    result = read(path)
    result["metrics"]["total_return"] = 0.8
    write(path, fingerprint(result))
    summary = dispatch("resume", study / "work", result=path)
    assert summary["disposition"] == "INVALID_BACKTEST"
    assert not summary["human_review"] and len(views(study)) == 1
    assert dispatch("resume", study / "work") == summary


def test_staged_unsafe_path(study):
    start(study)
    root = study / "work"
    try:
        (root / "evaluate").symlink_to(study / "inputs", target_is_directory=True)
    except OSError:
        pytest.skip("Local symlinks not permitted")
    with pytest.raises(ValueError, match="Unsafe"):
        dispatch("run", root)
