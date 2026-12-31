#!/usr/bin/env python3
"""Measure daily historical conditions using only observations available at each decision."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from sig_catalog import inventory
from sig_common import require
from sig_evaluate import evaluate, explain, load_study


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="list versioned cards, outputs and comparisons")
    for name, help_text in (
        ("validate", "validate the study, data and evidence without writing a panel"),
        ("evaluate", "write a catalog, signals and coverage to a new directory"),
        ("explain", "show available source values for one decision"),
    ):
        cmd = commands.add_parser(name, help=help_text, allow_abbrev=False)
        cmd.add_argument("--study", required=True, type=Path, help="local signal-study/v1 JSON")
        if name == "evaluate":
            cmd.add_argument("--output-dir", type=Path, required=True, help="new directory")
        if name == "explain":
            cmd.add_argument("--instrument", required=True, help="stable security ID")
            cmd.add_argument("--session", required=True, help="local date YYYY-MM-DD")
            cmd.add_argument("--signal", required=True, help="condition ID")
    return parser.parse_args(argv)


def run(args):
    if args.command == "list":
        return inventory()
    catalog, panel = load_study(args.study)
    if args.command == "validate":
        return {
            "valid": True,
            "data_sha256": panel.digest,
            "sessions": len(panel.sessions),
            "instruments": len(panel.instruments),
            "conditions": len(catalog["conditions"]),
            **panel.coverage,
        }
    if args.command == "explain":
        return explain(catalog, panel, args.instrument, args.session, args.signal)
    output = args.output_dir
    require(not os.path.lexists(output), "output-dir: choose a new directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        out = Path(temp) / "panel"
        out.mkdir()
        result = evaluate(catalog, panel, out)
        require(not os.path.lexists(output), "output-dir: already exists")
        out.rename(output)
    return result


def main(argv=None):
    args = arguments(argv)
    try:
        print(json.dumps(run(args), indent=2, sort_keys=True, allow_nan=False))
        return 0
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (ArithmeticError, RecursionError, TypeError, KeyError, IndexError) as exc:
        print(f"error: invalid study ({type(exc).__name__})", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: local file read/write failed ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
