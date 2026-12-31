#!/usr/bin/env python3
"""Run an offline, paired intraday experiment against a frozen evaluation plan."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from judgment_demo import example
from judgment_import import load_radar, parse_json
from judgment_report import render
from judgment_study import evaluate


def _save(target, experiment, result, report):
    if target.exists() or target.is_symlink():
        raise FileExistsError("use a new output directory")
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        bundle = Path(scratch) / "bundle"
        bundle.mkdir(mode=0o700)
        for name, content in (("experiment", experiment), ("results", result)):
            with (bundle / (name + ".json")).open("w", encoding="utf-8") as f:
                json.dump(content, f, sort_keys=True, allow_nan=False, indent=2)
                f.write("\n")
        (bundle / "report.md").write_text(report, encoding="utf-8")
        bundle.rename(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--demo", action="store_true", help="run both fictional scenarios")
    inputs.add_argument("--input", type=Path, help="normalized experiment JSON")
    inputs.add_argument("--radar", type=Path, help="local Trade Radar manifest JSON")
    parser.add_argument(
        "--output-dir", type=Path, help="new private directory under an existing parent"
    )
    opts = parser.parse_args()
    if not opts.demo and not opts.output_dir:
        parser.error("provide --output-dir to preserve the inputs and results")
    try:
        if opts.demo:
            experiment = example()
        elif opts.radar:
            experiment = load_radar(opts.radar)
        else:
            experiment = parse_json(opts.input.read_text(encoding="utf-8"))
        result = evaluate(experiment)
        report = render(result)
        if opts.output_dir:
            _save(opts.output_dir, experiment, result, report)
    except FileExistsError:
        parser.error("use a new output directory")
    except (
        ValueError,
        OSError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
        AttributeError,
        RecursionError,
    ):
        # Never echo raw paths, identifiers or a private payload in diagnostics.
        parser.error(
            "cannot replay or save experiment. Check source, schedule, timestamps and output parent."
        )
    print(report, end="")


if __name__ == "__main__":
    main()
