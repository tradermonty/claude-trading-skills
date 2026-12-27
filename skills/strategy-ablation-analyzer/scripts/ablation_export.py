"""Export the complete grid, retrospective journal imports and A7 ablations."""

from __future__ import annotations

import hashlib
import json

PRODUCER = "strategy-ablation-analyzer"
VERSION = "1.0"


def _encode(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode()


def _write(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def _events(plan, scored, period):
    source = {"kind": "backtester_output", "tool": PRODUCER, "tool_version": VERSION}
    for trial in scored:
        common = {"trial_id": trial["trial_id"], "data_period": period}
        registration = {
            **common,
            "revision_id": plan["revision_id"],
            "origin": "grid_cell",
            "params": {"components": trial["components"]},
        }
        yield {"type": "trial_registered", "source": source, "payload": registration}
        run = {
            **common,
            "run_id": trial["run_id"],
            "strategy_version": plan["strategy_version"],
            "status": "scored",
            "metrics": trial["metrics"],
        }
        sharpe = trial["metrics"]["sharpe"]
        if sharpe is not None:
            run["sharpe"] = {"value": sharpe, "unit": "annualized", "periods_per_year": 252}
        yield {"type": "run_recorded", "source": source, "payload": run}


def _sensitivity(plan, trials, comparator, declared):
    # The auditor's "base" is the full model in its manifest, not the empty rule set.
    metric = plan["primary_metric"]
    sign = -1 if metric == "max_drawdown" else 1

    def improvement(row):
        return sign * (row["metrics"][metric] - comparator[metric])

    by_role = {role: t for t in trials for role in t["roles"]}
    full = by_role.get("full")
    if not full or full["status"] != "scored" or full["run_id"] != plan["run_id"]:
        return None, "withheld_missing_full"
    variants = []
    for name in plan["components"]:
        row = by_role.get("remove:" + name)
        if row and row["status"] == "invalid":
            continue  # Forbidden by dependencies, not an omitted negative result.
        if not row or row["status"] != "scored":
            return None, "withheld_missing_removal"
        variants.append(
            {
                "variant_id": row["trial_id"],
                "kind": "ablation",
                "description": "Remove " + name,
                "improvement": improvement(row),
            }
        )
    if not variants:
        return None, "withheld_no_eligible_removal"
    return {
        "schema": "strategy_sensitivity_evidence",
        "schema_version": "1.0",
        "run_id": plan["run_id"],
        "strategy_version": plan["strategy_version"],
        "primary_metric": metric,
        "comparator_series_id": plan["comparator_series_id"],
        "execution": {
            "kind": "same_code_replay",
            "runner": PRODUCER,
            "runner_version": VERSION,
            "seed": plan["seed"],
        },
        "predeclared_grid": declared,
        "base_improvement": improvement(full),
        "variants": variants,
    }, "exported"


def export(out, plan, trials, comparator_metrics):
    """Keep missing and forbidden cells visible without inventing attempted runs."""
    period = {"start": plan["anchor_date"], "end": plan["dates"][-1]}
    scored = [row for row in trials if row["status"] == "scored"]
    grid = {"schema": "ablation_grid", "schema_version": "1.0", "plan": plan, "trials": trials}
    _write(out / "journal.json", _encode(grid))
    events = _events(plan, scored, period)
    _write(out / "journal-events.jsonl", b"".join(map(_encode, events)))

    incomplete = any(row["status"] == "missing" for row in trials)
    declared = plan["predeclared_grid"] and not incomplete
    evidence, status = _sensitivity(plan, trials, comparator_metrics, declared)
    if evidence:
        data = _encode(evidence)
        artifact = {
            "id": "ablation-sensitivity",
            "role": "sensitivity_evidence",
            "path": "sensitivity.json",
            "sha256": hashlib.sha256(data).hexdigest(),
            "producer": PRODUCER,
            "producer_version": VERSION,
            "scope": {
                "run_id": plan["run_id"],
                "strategy_version": plan["strategy_version"],
                "period": period,
                "cost_basis": "net",
                "units": "decimal/" + plan["currency"],
            },
        }
        _write(out / "sensitivity.json", data)
        _write(out / "artifact.json", _encode(artifact))
    return {
        "a7": status,
        "predeclared_grid": declared,
        "scored_trials": len(scored),
        "note": "Incomplete grid. Missing cells are excluded from scored journal events."
        if incomplete
        else None,
    }
