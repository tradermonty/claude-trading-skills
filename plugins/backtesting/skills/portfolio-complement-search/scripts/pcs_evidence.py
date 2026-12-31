"""Retrospective research-journal events and one development-only A10 handoff."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SOURCE = {"kind": "backtester_output", "tool": "portfolio-complement-search", "tool_version": "1.0"}
METRICS = (
    "total_return",
    "sharpe",
    "max_drawdown",
    "total_costs",
    "turnover_annualized",
    "return_count",
)


def _period(metrics):
    return {"start": metrics["start_anchor"], "end": metrics["end_date"]}


def _events(plan, cell):
    """A measured run remains a trial even when it cannot be ranked."""
    metrics = cell["metrics"]
    if not metrics["return_count"]:
        return
    common = {
        "trial_id": cell["trial_id"],
        "data_period": _period(metrics),
        "data_fingerprint": {"kind": "sha256", "value": plan["manifest_sha256"]},
    }
    trial = {
        **common,
        "revision_id": plan["revision_id"],
        "origin": "portfolio_weight_search",
        "variation_kind": "portfolio_weight",
        "params": {key: cell[key] for key in ("candidate", "funding_id", "weight")},
        "extra": {"plan_sha256": plan["plan_sha256"], "scenario_id": cell["scenario_id"]},
    }
    yield {"type": "trial_registered", "source": SOURCE, "payload": trial}
    run = {
        **common,
        "run_id": cell["run_id"],
        "strategy_version": cell["strategy_version"],
        "status": "scored",
        "metrics": {name: metrics[name] for name in METRICS},
        "extra": {"screen_status": cell["status"], "reasons": cell["reasons"]},
    }
    if metrics["sharpe"] is not None:
        run["sharpe"] = {
            "value": metrics["sharpe"],
            "unit": "annualized",
            "periods_per_year": metrics["periods_per_year"],
        }
    yield {"type": "run_recorded", "source": SOURCE, "payload": run}


def write_journal(path, plan, report):
    """Emit input to journal.py import; never write to a live journal."""
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        for cell in report["cells"]:
            for event in _events(plan, cell):
                stream.write(json.dumps(event, sort_keys=True, allow_nan=False) + "\n")


def _export_pair(out, analyzer_path, manifest_path, cell, plan, scenario, candidate):
    """Run the trusted sibling CLI in private staging before publishing the pair."""
    with tempfile.TemporaryDirectory(dir=out) as staging:
        args = [
            sys.executable,
            str(analyzer_path),
            "export-auditor",
            "--manifest",
            str(manifest_path),
            "--scenario",
            cell["scenario_id"],
            "--audit-run-id",
            cell["run_id"],
            "--output-dir",
            staging,
        ]
        process = subprocess.run(args, capture_output=True)
        if process.returncode:
            raise ValueError("The portfolio analyzer refused the A10 export.")
        folders = list(Path(staging).glob("strategy_portfolio_auditor_export_*"))
        if len(folders) != 1:
            raise ValueError("Expected one A10 export.")
        path = folders[0] / "manifest_fragment.json"
        original = path.read_bytes()
        fragment = json.loads(original)
        metadata = fragment["spa_export"]
        expected_ids = {
            "base_portfolio": scenario["parent"],
            "portfolio_with_candidate": scenario["id"],
        }
        if (
            metadata["analysis_sha256"] != plan["manifest_sha256"]
            or metadata["scenario_ids"] != expected_ids
            or metadata["claim_period"] != _period(cell["metrics"])
            or any(metadata["candidate"].get(k) != v for k, v in candidate.items())
        ):
            raise ValueError("A10 export does not match the frozen candidate, scenario or period.")
        # SPA describes the cell's original declaration. The choice from that grid
        # used observed outcomes. Keep the original digest and preserve every NAV.
        grid_selection = metadata["selection_status"]
        metadata["selection_status"] = "chosen_after_outcomes"
        if "scenario_chosen_after_outcomes" not in metadata["caveats"]:
            metadata["caveats"].append("scenario_chosen_after_outcomes")
        annotated = (
            json.dumps(fragment, sort_keys=True, indent=2, allow_nan=False) + "\n"
        ).encode()
        path.write_bytes(annotated)
        folders[0].rename(out / "a10")
    return {
        "path": "a10/manifest_fragment.json",
        "sha256": hashlib.sha256(annotated).hexdigest(),
        "original_fragment_sha256": hashlib.sha256(original).hexdigest(),
        "grid_selection": grid_selection,
        "caveats": metadata["caveats"],
        "scope": "development_only",
    }


def freeze(output_dir, plan, report, scenario_id, manifest_path, analyzer_path):
    """Bind one shortlisted scenario to its source before requesting independent evaluation."""
    if scenario_id not in report["shortlist"]:
        raise ValueError("Only a shortlisted scenario may be frozen.")
    cell = next(row for row in report["cells"] if row["scenario_id"] == scenario_id)
    raw = manifest_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != plan["manifest_sha256"]:
        raise ValueError("Manifest changed before freeze.")
    manifest = json.loads(raw)
    scenario = next(s for s in manifest["scenarios"] if s["id"] == scenario_id)
    entry = next(s for s in manifest["strategies"] if s["id"] == scenario["candidate"])
    candidate = {
        "id": cell["candidate"],
        "version": cell["strategy_version"],
        "input_sha256": entry["sha256"],
    }
    frozen = {
        "schema": "portfolio_complement_frozen_scenario",
        "schema_version": "1.0",
        "selection": "chosen_after_outcomes",
        "development_period": _period(cell["metrics"]),
        "plan_sha256": plan["plan_sha256"],
        "manifest_sha256": plan["manifest_sha256"],
        "candidate": candidate,
        "base_weights": plan["base_weights"],
        "moves": scenario["moves"],
        **{key: cell[key] for key in ("scenario_id", "trial_id", "run_id", "funding_id", "weight")},
        **{key: manifest[key] for key in ("initial_capital", "currency", "rebalance", "costs")},
        "cash": manifest.get("cash"),
        "passive_control": manifest.get("passive_control"),
        "a10": _export_pair(
            output_dir, analyzer_path, manifest_path, cell, plan, scenario, candidate
        ),
        "trade_authorization": "NOT_AUTHORIZED",
    }
    with (output_dir / "frozen-scenario.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(frozen, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
