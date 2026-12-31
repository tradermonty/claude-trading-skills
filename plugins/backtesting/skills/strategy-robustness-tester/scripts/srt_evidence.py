"""Write retrospective journal records and the eligible subset of A7 rerun evidence."""

from __future__ import annotations

import hashlib
import json

PRODUCER = "strategy-robustness-tester"
VERSION = "1.0"
SOURCE = {"kind": "backtester_output", "tool": PRODUCER, "tool_version": VERSION}
A7_KINDS = ("adjacent_parameter", "execution_delay")


def _encode(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode()


def _write(path, value):
    data = _encode(value)
    with path.open("xb") as stream:
        stream.write(data)
    return hashlib.sha256(data).hexdigest()


def _events(plan, cell, period):
    study = plan["study"]
    common = {
        "trial_id": cell["trial_id"],
        "data_period": period,
        "data_fingerprint": {"kind": "sha256", "value": plan["data_sha256"]},
    }
    trial = {
        **common,
        "revision_id": study["revision_id"],
        "origin": "grid_cell",
        "params": cell["variant"],
        "seed": cell["seed"],
        "rule_fingerprint": {"kind": "sha256", "value": plan["rule_sha256"]},
        "extra": {
            "cell_id": cell["cell_id"],
            "request_sha256": cell["request_sha256"],
            "plan_sha256": plan["plan_sha256"],
            "predeclared_grid": study["predeclared_grid"],
        },
    }
    yield {"type": "trial_registered", "source": SOURCE, "payload": trial}
    run = {
        **common,
        "run_id": cell["run_id"],
        "strategy_version": study["strategy_version"],
        "extra": {
            "result_sha256": cell["result_sha256"],
            "runner_version": study["runner_version"],
        },
    }
    if cell["status"] == "failed":
        run.update(status="failed_pre_score", failure_note=cell["reason"])
    else:
        run.update(status="scored", metrics={**cell["metrics"], "improvement": cell["improvement"]})
    yield {"type": "run_recorded", "source": SOURCE, "payload": run}


def _journal(out, plan, report, period):
    """Include undelivered and infeasible cells in the mapping without inventing runs."""
    entries = []
    run_count = 0
    with (out / "journal-events.jsonl").open("xb") as stream:
        for cell in report["cells"]:
            recorded = cell["status"] in ("completed", "failed")
            entry = {
                key: cell[key]
                for key in ("cell_id", "trial_id", "run_id", "status", "variant", "reason")
            }
            entry["recorded"] = recorded
            entries.append(entry)
            if recorded:
                for event in _events(plan, cell, period):
                    stream.write(_encode(event))
                run_count += 1
    _write(
        out / "journal.json",
        {
            "schema": "robustness_journal_mapping",
            "schema_version": VERSION,
            "plan_sha256": plan["plan_sha256"],
            "revision_id": plan["study"]["revision_id"],
            "status": report["status"],
            "predeclared_grid": plan["study"]["predeclared_grid"],
            "cells": entries,
        },
    )
    return run_count


def _sensitivity(study, report):
    """Use each run's reconciled improvement against the very same external comparator."""
    if report["status"] != "COMPLETE":
        return None, report["status"]
    cells = [cell for cell in report["cells"] if cell["status"] != "invalid"]
    if any(row["status"] != "completed" or row["improvement"] is None for row in cells):
        return None, "INCOMPLETE"
    bases = [row for row in cells if row["variant"]["kind"] == "baseline"]
    if len(bases) != 1 or bases[0]["run_id"] != study["run_id"]:
        return None, "BASELINE_MISMATCH"
    variants = []
    for row in cells:
        variant = row["variant"]
        if variant["kind"] not in A7_KINDS:
            continue
        variants.append(
            {
                "variant_id": row["trial_id"],
                "description": json.dumps(variant, sort_keys=True),
                "kind": variant["kind"],
                "improvement": row["improvement"],
            }
        )
    if not variants:
        return None, "NO_ELIGIBLE_VARIANTS"
    return {
        "schema": "strategy_sensitivity_evidence",
        "schema_version": VERSION,
        "run_id": study["run_id"],
        "strategy_version": study["strategy_version"],
        "primary_metric": study["primary_metric"],
        "comparator_series_id": study["comparator_series_id"],
        "base_improvement": bases[0]["improvement"],
        "predeclared_grid": study["predeclared_grid"],
        "execution": {
            "kind": "same_code_replay",
            "runner": "strategy evaluation runner",
            "runner_version": study["runner_version"],
            "seed": bases[0]["seed"],
        },
        "variants": variants,
    }, None


def write_evidence(out, plan, report):
    """Export the reconciled study into a fresh staging directory."""
    study = plan["study"]
    period = {"start": study["bars"][0][0], "end": study["bars"][-1][0]}
    runs = _journal(out, plan, report, period)
    evidence, reason = _sensitivity(study, report)
    if evidence:
        digest = _write(out / "sensitivity.json", evidence)
        _write(
            out / "artifact.json",
            {
                "id": "robustness-sensitivity",
                "role": "sensitivity_evidence",
                "path": "sensitivity.json",
                "sha256": digest,
                "producer": PRODUCER,
                "producer_version": VERSION,
                "scope": {
                    "run_id": study["run_id"],
                    "strategy_version": study["strategy_version"],
                    "period": period,
                    "cost_basis": "net",
                    "units": "decimal/" + study["currency"],
                },
            },
        )
    return {
        "exported": evidence is not None,
        "reason": reason,
        "predeclared_grid": study["predeclared_grid"],
        "journal_runs": runs,
    }
