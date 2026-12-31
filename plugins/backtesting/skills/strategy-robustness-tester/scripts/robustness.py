#!/usr/bin/env python3
"""Plan and reconcile frozen daily strategy reruns. Offline research only."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tempfile
from pathlib import Path

from srt_demo import simulate, validate_demo
from srt_evaluate import evaluate
from srt_evidence import write_evidence
from srt_plan import load, make_result, prepare, require, verified_plan


def _arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for verb, help_text in (
        ("prepare", "pin the study and issue bounded requests"),
        ("demo", "replay only the built-in fictional moving average rule"),
        ("evaluate", "validate dated reruns and export eligible evidence"),
    ):
        cmd = commands.add_parser(verb, help=help_text)
        if verb == "prepare":
            cmd.add_argument("--study", type=Path, required=True)
        else:
            cmd.add_argument("--plan", type=Path, required=True)
        if verb == "evaluate":
            cmd.add_argument(
                "--results", type=Path, required=True, help="JSON array of received results"
            )
        cmd.add_argument("--output-dir", type=Path, required=True, help="a new local directory")
    return parser.parse_args(argv)


def _write(path, data, compact=False):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(
            data,
            f,
            sort_keys=True,
            indent=None if compact else 2,
            allow_nan=False,
            separators=(",", ":") if compact else None,
        )
        f.write("\n")


def _table(path, cells):
    keys = (
        "cell_id",
        "trial_id",
        "run_id",
        "seed",
        "status",
        "reason",
        "improvement",
        "delta_vs_base",
        "performance_loss",
        "extra_turnover",
        "extra_cost",
        "sign_reversal",
        "meets_minimum",
        "request_sha256",
        "result_sha256",
    )
    metrics = (
        "total_return",
        "max_drawdown",
        "turnover",
        "cost_fraction",
        "exposure",
        "round_trips",
        "missed_fills",
    )
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["kind", "variant", *keys, *metrics], lineterminator="\n"
        )
        writer.writeheader()
        for cell in cells:
            row = {k: cell[k] for k in keys}
            row.update(cell["metrics"] or {})
            row.update(
                kind=cell["variant"]["kind"], variant=json.dumps(cell["variant"], sort_keys=True)
            )
            writer.writerow(row)


def _run(args, out):
    if args.command == "prepare":
        plan = prepare(load(args.study))
        requests = [c["request"] for c in plan["cells"] if c["request"]]
        _write(out / "plan.json", plan)
        _write(out / "requests.json", requests)
        counts = plan["counts"]
        return f"{counts['requested']} reruns requested, {counts['invalid']} invalid. No reruns started."
    plan = verified_plan(args.plan)
    if args.command == "demo":
        validate_demo(plan["study"])
        results = []
        for cell in plan["cells"]:
            req = cell["request"]
            if req:
                results.append(make_result(req, simulate(plan["study"], req)))
        _write(out / "results.json", results, compact=True)
        return f"Generated {len(results)} fictional results."
    report = evaluate(plan, load(args.results))
    report["evidence"] = write_evidence(out, plan, report)
    _write(out / "robustness.json", report)
    _table(out / "variants.csv", report["cells"])
    counts = report["counts"]
    return (
        f"{report['status']} · {counts['completed']}/{counts['requested']} completed · "
        f"A7 exported = {report['evidence']['exported']}. Review warnings in robustness.json."
    )


def main(argv=None):
    args = _arguments(argv)
    output = args.output_dir
    try:
        require(not os.path.lexists(output), "choose a new output directory")
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as temp:
            out = Path(temp) / "study"
            out.mkdir()
            status = _run(args, out)
            out.rename(output)
        print(status)
        return 0
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (ArithmeticError, RecursionError, TypeError, KeyError, IndexError) as exc:
        print(f"error: invalid study or results ({type(exc).__name__})", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: cannot read or write local study ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
