#!/usr/bin/env python3
"""Plan rule ablations or compare paired net result series offline."""

import argparse
import csv
import json
import sys
from pathlib import Path

from ablation_compare import analyze
from ablation_export import export
from ablation_grid import bind, digest, grid, load, require
from ablation_summary import summary


def _save(path, value):
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, sort_keys=True, allow_nan=False, ensure_ascii=False)
        handle.write("\n")


def _table(out, report):
    fields = [
        "comparison",
        "classification",
        "status",
        "positive",
        "negative",
        "unavailable_ids",
        "primary_metric",
        "estimate",
        "lower",
        "upper",
        "method",
        "valid_resamples",
    ]
    fields += ["delta_" + key for key in report["comparator"]]
    with (out / "contributions.csv").open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for effect in report["comparisons"]:
            row = dict(effect, primary_metric=report["plan"]["primary_metric"])
            for key in ("positive", "negative", "unavailable_ids"):
                row[key] = "|".join(row.get(key, []))
            row.update({"delta_" + k: v for k, v in row.pop("delta", {}).items()})
            writer.writerow(row)


def run(plan, results, out, explore):
    trials = grid(plan)
    pin = digest(plan)
    request = {
        "schema": "ablation_requests/1.0",
        "plan_sha256": pin,
        "plan": plan,
        "trials": [
            {**trial, "status": "invalid" if trial["problems"] else "planned"} for trial in trials
        ],
    }
    require(results is not None or not explore, "--explore requires --results")
    if results is not None:
        data = bind(plan, trials, results)
        report = analyze(plan, trials, data, explore)
        report.update(plan_sha256=pin, results_sha256=digest(results))
    out.mkdir(parents=True, exist_ok=True)
    require(not out.is_symlink() and not any(out.iterdir()), "use a fresh output directory")
    _save(out / "grid.json", request)
    if results is None:
        return "PLANNED"
    report["exports"] = export(out, plan, trials, report["comparator"])
    _table(out, report)
    with (out / "summary.md").open("x", encoding="utf-8") as handle:
        handle.write(summary(report))
    _save(out / "report.json", report)
    return report["status"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="frozen ablation plan")
    parser.add_argument("--results", type=Path, help="omit to generate the grid before testing")
    parser.add_argument(
        "--explore",
        nargs=2,
        action="append",
        default=[],
        metavar=("A", "B"),
        help="retrospective interaction using existing runs only",
    )
    parser.add_argument("--output-dir", type=Path, required=True, help="new or empty directory")
    args = parser.parse_args(argv)
    try:
        plan = load(args.manifest)
        results = load(args.results) if args.results else None
        if args.results:
            require(isinstance(results, dict), "results must be a JSON object")
        print(run(plan, results, args.output_dir, args.explore))
        return 0
    except (OSError, ValueError, OverflowError, RecursionError, csv.Error) as error:
        print(f"ablation: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
