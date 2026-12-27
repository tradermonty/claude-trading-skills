#!/usr/bin/env python3
"""Analyze rebound episodes from a single offline series of session closes."""

import argparse
import csv
import sys
from pathlib import Path

from rebound_analysis import analyze
from rebound_input import read_study
from rebound_output import write_report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", required=True, type=Path, help="study JSON with dated session closes"
    )
    parser.add_argument(
        "--output-dir", required=True, type=Path, help="new or empty output directory"
    )
    args = parser.parse_args(argv)
    try:
        report = analyze(read_study(args.input))
        write_report(report, args.output_dir)
        c = report["counts"]
        print(f"{c['episodes']} episodes, {c['signal_days']} signal days, {c['entries']} fills")
        return 0
    except (OSError, ValueError, OverflowError, RecursionError, csv.Error) as exc:
        print(f"rebound: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
