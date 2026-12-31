"""Replay a recorded registration and a human-reviewed, offline shadow run."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from .artifacts import _artifact_file_digests, _artifact_paths
from .common import (
    ReplayError,
    _load_json,
    _repo_module,
    _require_mapping_keys,
    _require_non_empty_string,
    _run_cli,
    _write_json,
)


def _canonical(artifacts, name):
    return Path(artifacts[name]["files"]["canonical"])


def _shadow_audit(repo_root, spec, step, inputs, consumed, work, stage):
    """Read the existing audit excerpt without rerunning a fresh audit."""
    audit = _load_json(inputs["shadow_manifest"], "shadow manifest")["audit"]
    artifacts = _artifact_paths(stage, step["output_files"])
    _write_json(_canonical(artifacts, "strategy_audit_report"), audit)
    return artifacts


def _shadow_registration(repo_root, spec, step, inputs, consumed, work, stage):
    monitor = _repo_module(repo_root, "research_shadow", repo_root / "scripts")
    data = monitor.load(inputs["shadow_manifest"])
    audit = _load_json(_canonical(consumed, "strategy_audit_report"), "audit")
    if audit != data["audit"]:
        raise ReplayError("audit differs from the supplied shadow manifest")
    plan, registration = data["plan"], data["registration"]
    deadline = monitor._registration(plan, audit, registration)
    design = plan["design"]
    receipt = {
        "approval": registration["approval"],
        "journal_note_id": registration["note"]["payload"]["note_id"],
        "registered_at": registration["note"]["recorded_at"],
        "binding": {
            "audit_run_id": audit["run_id"],
            "plan_sha256": plan["plan_sha256"],
            "registration_sha256": monitor.digest(registration),
            "revision_id": design["revision_id"],
            "strategy_version": design["strategy_version"],
            "data_version": design["data_version"],
            "intended_start": design["observation_start"],
            "deadline_exclusive": deadline.isoformat(),
        },
    }
    artifacts = _artifact_paths(stage, step["output_files"])
    _write_json(_canonical(artifacts, "registered_forward_plan"), receipt)
    return artifacts


def _shadow_review(repo_root, spec, step, inputs, consumed, work, stage):
    registered = _load_json(_canonical(consumed, "registered_forward_plan"), "registered plan")
    root = work / "reviews"
    result = _run_cli(
        [
            sys.executable,
            str(repo_root / "scripts/research_shadow.py"),
            "--manifest",
            str(inputs["shadow_manifest"]),
            "--output-dir",
            str(root),
        ],
        repo_root,
    )
    run = Path(result.stdout.strip())
    if not run.is_dir() or run.resolve().parent != root.resolve():
        raise ReplayError("monitoring CLI did not return a local review directory")
    summary = _load_json(run / "summary.json", "review summary")
    if not registered["binding"].items() <= summary.items():
        raise ReplayError("review does not match the registered forward plan")
    artifacts = _artifact_paths(stage, step["output_files"])
    for name, filename in (
        ("session_log", "sessions.json"),
        ("exception_report", "exceptions.json"),
        ("review_summary", "summary.json"),
        ("journal_note", "journal-note.json"),
    ):
        shutil.copyfile(run / filename, _canonical(artifacts, name))
    shutil.copyfile(run / "summary.md", artifacts["review_summary"]["files"]["markdown"])
    return artifacts


def _review_decision(path, summary):
    """Only replay a fictional decision made for this exact observation snapshot."""
    signals = {"input_sha256", "research_state", "operating_state", "incident_count"}
    decision = _require_mapping_keys(
        _load_json(path, "human review"),
        label="human review",
        required=signals | {"fictional", "reviewer", "decision", "next_check"},
    )
    if decision["fictional"] is not True or decision["decision"] != "record_research_only":
        raise ReplayError("explicit fictional research-only review required")
    for key in ("reviewer", "next_check"):
        _require_non_empty_string(decision[key], key)
    if summary["trade_authorization"] != "NOT_AUTHORIZED" or any(
        decision[key] != summary[key] for key in signals
    ):
        raise ReplayError("human review does not match this observation snapshot")
    return decision


def _append_review(repo_root, work, seed, note_path):
    """Exercise the journal writer without publishing its wall-clock timestamps."""
    journal = work / "journal"
    script = repo_root / "skills/strategy-research-journal/scripts/journal.py"

    def execute(command, *args):
        return _run_cli(
            [sys.executable, str(script), command, "--journal", str(journal), *args], repo_root
        ).stdout

    execute("init", "--journal-id", "shadow-replay", "--title", "Fictional shadow replay")
    execute("import", "--file", str(seed))
    execute("append", "--event", str(note_path))
    validation = json.loads(execute("validate"))
    if validation["rule_violations"] or validation["torn_tail"]:
        raise ReplayError("review journal did not validate")
    event = json.loads((journal / "events.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    if (
        event["type"] != "note"
        or event["payload"] != _load_json(note_path, "review note")["payload"]
    ):
        raise ReplayError("journal did not append the reviewed note")
    return {
        "journal": "disposable",
        "seq": event["seq"],
        "note_id": event["payload"]["note_id"],
        "revision_id": event["payload"]["target_id"],
    }


def _shadow_record(repo_root, spec, step, inputs, consumed, work, stage):
    summary = _load_json(_canonical(consumed, "review_summary"), "review summary")
    decision = _review_decision(inputs["human_review"], summary)
    note_path = _canonical(consumed, "journal_note")
    note = _load_json(note_path, "review note")["payload"]
    if note["extra"]["summary_sha256"] != summary["summary_sha256"]:
        raise ReplayError("journal note does not match the reviewed summary")
    record = {
        "human_review": decision,
        "first_discrepancy": summary["first_discrepancy"],
        "trade_authorization": summary["trade_authorization"],
        "artifact_sha256": _artifact_file_digests(consumed),
        "receipt": _append_review(repo_root, work, inputs["journal_seed"], note_path),
    }
    artifacts = _artifact_paths(stage, step["output_files"])
    _write_json(_canonical(artifacts, "review_record"), record)
    return artifacts
