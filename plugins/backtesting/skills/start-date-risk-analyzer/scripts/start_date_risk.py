#!/usr/bin/env python3
"""Compare monthly starting dates using local history and independent account replays."""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

from start_date_risk_engine import evaluate
from start_date_risk_inputs import load, require


def _numbers(value):
    if isinstance(value, Decimal):
        number = float(value)
        require(math.isfinite(number) and (not value or number != 0), "result beyond numeric range")
        return number
    if isinstance(value, dict):
        return {key: _numbers(v) for key, v in value.items()}
    if isinstance(value, list):
        return [_numbers(v) for v in value]
    return value


def analyze(path):
    return _numbers(evaluate(load(path)))


def _pct(x):
    return "—" if x is None else f"{x:.2%}"


def _fraction(s):
    count = s["complete_starts"]
    return (
        f"{s['losing_starts']}/{count} ({_pct(s['loss_frequency'])})" if count else "— (0 complete)"
    )


def _recovery(row):
    if row["status"] != "complete":
        return "—"
    if not row["first_loss"]:
        return "No loss"
    if not row["recovered"]:
        return "Unrecovered"
    return f"{row['recovery_days']} days"


def _scenario_lines(scenario):
    counts = scenario["cutoff_counts"]
    name = "Ongoing history" if scenario["mode"] == "existing_history" else "New account replays"
    lines = [
        f"## {scenario['id']} · {name}",
        "",
        "| Months | Losing starts / complete | Worst | Median | Largest drawdown | Incomplete | Gaps | Missing replays | Overlap |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for s in scenario["summary"]:
        lines.append(
            f"| {s['horizon_months']} | {_fraction(s)} | {_pct(s['worst_net_return'])} "
            f"| {_pct(s['median_net_return'])} | {_pct(s['largest_drawdown'])} "
            f"| {s['incomplete_starts']} | {s['missing_data']} | {s['missing_replays']} "
            f"| {'Yes' if s['overlapping_windows'] else 'No'} |"
        )
    lines += [
        "",
        f"At cutoff, {counts['unrecovered']} starts had never recovered from their first loss. "
        f"{counts['below_opening']} were below opening capital, including any that had recovered and fallen again. "
        f"Gaps or absent replays excluded {counts['missing_data'] + counts['missing_replay']} starts.",
        "",
        "| Start | Months | End | Status | Ending capital | Net return | Max drawdown | Recovery within window |",
        "|---|---:|---|---|---:|---:|---:|---|",
    ]
    for row in scenario["windows"]:
        status = row["status"].replace("_", " ")
        if row["missing_on"]:
            status += f" ({row['missing_on']})"
        capital = "—" if row["ending_capital"] is None else f"{row['ending_capital']:,.2f}"
        lines.append(
            f"| {row['start']} | {row['horizon_months']} | {row['end'] or '—'} | {status} "
            f"| {capital} | {_pct(row['net_return'])} | {_pct(row['max_drawdown'])} | {_recovery(row)} |"
        )
    return lines + [""]


def render(report):
    fee = report["fixed_fee"]
    treatment = "already included" if fee["included"] else "deducted after returns on charge dates"
    lines = [
        "# Start date risk",
        "",
        f"Research only. Through {report['as_of']}. Opening capital {report['currency']} "
        f"{report['capital']:,.2f}. Fixed fee {fee['amount']:g} per charge, {treatment}.",
        "",
        report["interpretation"],
        "Drawdowns use observed closes. Recovery runs from the first close below opening capital "
        "to the first close back at or above it, in calendar days.",
        "",
    ]
    for scenario in report["scenarios"]:
        lines += _scenario_lines(scenario)
    if report["comparisons"]:
        lines += [
            "## Matched starts",
            "",
            "Only dates complete for both scenarios enter each comparison.",
            "",
            "| A | B | Months | A lost | B lost | Median of B minus A |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for pair in report["comparisons"]:
            diff = pair["median_b_minus_a"]
            label = "—" if diff is None else f"{diff * 100:+.2f} pp"
            lines.append(
                f"| {pair['a']} | {pair['b']} | {pair['horizon_months']} | "
                f"{_fraction(pair['a_summary'])} | {_fraction(pair['b_summary'])} | {label} |"
            )
    return "\n".join(lines).rstrip() + "\n"


def publish(report, out):
    require(not out.exists() and not out.is_symlink(), "use a new output directory")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".start-risk-") as tmp:
        stage = Path(tmp)
        (stage / "report.json").write_bytes(
            (json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
        )
        (stage / "report.md").write_bytes(render(report).encode())
        stage.rename(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True, help="new local directory")
    args = parser.parse_args(argv)
    try:
        report = analyze(args.manifest)
        publish(report, args.output_dir)
    except (ValueError, OSError, csv.Error, ArithmeticError, RecursionError) as exc:
        detail = "file access failed" if isinstance(exc, OSError) else str(exc)
        print(f"start-date-risk: {detail}", file=sys.stderr)
        return 2
    print(args.output_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
