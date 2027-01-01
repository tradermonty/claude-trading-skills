#!/usr/bin/env python3
"""Replay a fixed order ledger offline and export dated evidence for trading-strategy-auditor."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import localcontext
from hashlib import sha256
from pathlib import Path

from execution_comparison import compare, render_comparison
from execution_inputs import load_plan, require
from execution_replay import UNRESOLVED, replay

FILL_HEADER = "date,symbol,side,quantity,price,fees,decision_date"
UNSUPPORTED = ("timestamp_trace", "price_availability", "capacity", "borrow", "financing")


def _json(path, data):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True, default=float, allow_nan=False)
        handle.write("\n")


def _csv(path, columns, rows):
    with path.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns.split(","))
        writer.writerows(rows)


def _audit_manifest(plan, out):
    period = {"start": plan["sessions"][0]["close"][:10], "end": plan["sessions"][-1]["close"][:10]}
    scope = {
        "run_id": plan["run_id"],
        "strategy_version": plan["strategy_version"],
        "period": period,
        "cost_basis": "net",
        "units": "decimal/USD",
    }
    artifacts = []
    for name, role in (
        ("feasible", "series_csv"),
        ("base", "series_csv"),
        ("fills", "fills_csv"),
        ("sessions", "calendar_csv"),
    ):
        path = out / (name + ".csv")
        artifacts.append(
            {
                "id": name,
                "path": path.name,
                "sha256": sha256(path.read_bytes()).hexdigest(),
                "producer": "execution-feasibility-analyzer",
                "producer_version": "1.0",
                "role": role,
                "scope": scope,
            }
        )
    return {
        "schema": "trading_strategy_audit_manifest",
        "schema_version": "1.0",
        "run_id": plan["run_id"],
        "requested_mode": "standard_audit",
        "as_of": period["end"],
        "calendar": {"kind": "sessions_artifact", "artifact_id": "sessions"},
        "claim": {
            "strategy": {"name": "Order replay", "version": plan["strategy_version"]},
            "goal": "return",
            "claim_scope": "standalone",
            "period": period,
            "benchmark": "Base orders",
            "comparator_series_id": "base",
            "primary_metric": {"name": "total_return", "direction": "higher_is_better"},
            "units": {"return_unit": "decimal", "currency": "USD"},
            "universe": {"kind": "fixed_list", "name": "Supplied ledger"},
            "trading_clock": {
                "timezone": "UTC",
                "observation_time": "per order",
                "decision_time": "sized_at",
                "execution": "other",
                "execution_lag_sessions": plan["minimum_lag_sessions"],
            },
            "costs": {"basis": "net", "description": "fills plus interest", **plan["costs"]},
            "decision_inputs": ["order ledger", "quotes", "session and settlement calendars"],
            "has_ml_component": False,
            "rule_frozen": False,
            "selection_adjusted": False,
            "decision_criteria": {"min_worthwhile_improvement": 0},
            "provenance": {},
            "reported_metrics": [],
        },
        "artifacts": artifacts,
        "fills": {"artifact_id": "fills"},
        "series": [
            {
                "id": name,
                "artifact_id": name,
                "basis": "net",
                "currency": "USD",
                "role": role,
                "flow_treatment": "none",
                "value_column": "nav",
                "total_return": True,
            }
            for name, role in (("feasible", "strategy"), ("base", "control"))
        ],
    }


def _report(plan, digest, paths):
    metrics = {key: path.summary() for key, path in paths.items()}
    ideal = metrics["ideal"]["net_return"] - metrics["ideal_base"]["net_return"]
    realized = metrics["feasible"]["net_return"] - metrics["base"]["net_return"]
    gaps = sorted(
        {reason for m in metrics.values() for reason in m["reasons"] if reason in UNRESOLVED}
    )
    comparison = {
        "ideal_increment": ideal,
        "feasible_increment": realized,
        "retained_fraction": realized / ideal if ideal > 0 and not gaps else None,
        "unresolved": gaps,
        "positive_denominator": ideal > 0,
    }
    for metric in ("max_drawdown", "turnover"):
        comparison[metric + "_change"] = metrics["feasible"][metric] - metrics["base"][metric]
    return {
        "schema": "execution_report/1.0",
        "run_id": plan["run_id"],
        "strategy_version": plan["strategy_version"],
        "input_sha256": digest,
        "paths": metrics,
        "comparison": comparison,
        "trade_authorization": "NOT_AUTHORIZED",
        "auditor_probes": dict.fromkeys(UNSUPPORTED, "NOT_TESTED"),
        "assumptions": {
            key: value for key, value in plan.items() if key not in ("orders", "quotes", "sessions")
        },
        "model": "Long only, first eligible quote, residual canceled, sale proceeds held until settlement. Ideal reference prices ignore funding and capacity. No verification of upstream signals or actual market access.",
    }


def analyze(manifest: Path, out: Path):
    plan, digest = load_plan(manifest)
    with localcontext() as ctx:
        ctx.prec = 80
        paths = {
            name: replay(plan, ideal=ideal, base_only=base_only)
            for name, ideal, base_only in (
                ("base", False, True),
                ("feasible", False, False),
                ("ideal_base", True, True),
                ("ideal", True, False),
            )
        }
        report = _report(plan, digest, paths)

    out.mkdir(parents=True, exist_ok=True)
    require(not out.is_symlink() and not any(out.iterdir()), "use a fresh output directory")
    for name, path in paths.items():
        _csv(out / f"{name}.csv", "date,nav,turnover", path.series)
    _csv(out / "fills.csv", FILL_HEADER, paths["feasible"].fills)
    _csv(out / "sessions.csv", "date", [(s["open"][:10],) for s in plan["sessions"]])
    _json(
        out / "events.json",
        {"orders": plan["orders"], "events": {name: path.history for name, path in paths.items()}},
    )
    _json(out / "audit-manifest.json", _audit_manifest(plan, out))
    _json(out / "report.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path)
    source.add_argument(
        "--demo", choices=("single", "comparison"), help="Use packaged fictional data"
    )
    parser.add_argument("--comparison", type=Path, help="Paired execution scenarios (optional)")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.demo:
        if args.comparison is not None:
            parser.error("--demo cannot be combined with --comparison")
        assets = Path(__file__).resolve().parents[1] / "assets"
        args.manifest = assets / "demo.json"
        if args.demo == "comparison":
            args.comparison = assets / "comparison.json"
    try:
        if args.comparison is None:
            analyze(args.manifest, args.output_dir)
        else:
            report = compare(args.manifest, args.comparison)
            out = args.output_dir
            out.mkdir(parents=True, exist_ok=True)
            require(not out.is_symlink() and not any(out.iterdir()), "use a fresh output directory")
            _json(out / "report.json", report)
            with (out / "report.md").open("x", encoding="utf-8") as stream:
                stream.write(render_comparison(report))
    except (ValueError, OSError, ArithmeticError, RecursionError) as exc:
        print(f"execution replay failed: {exc}", file=sys.stderr)
        return 2
    print(args.output_dir / "report.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
