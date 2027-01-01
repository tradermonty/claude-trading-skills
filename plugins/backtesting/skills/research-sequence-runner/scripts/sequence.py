#!/usr/bin/env python3
"""Plan, run and resume a bounded offline research sequence."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for command, label in (
        ("plan", "pin inputs and preview the stages without reading final data"),
        ("run", "start the planned study and stop at the first handoff"),
        ("status", "verify saved evidence and show the next permitted action"),
        ("resume", "continue verified work or respond to a pending handoff"),
    ):
        p = commands.add_parser(command, help=label, allow_abbrev=False)
        p.add_argument("--work-dir", dest="root", type=Path, required=True)
        if command == "plan":
            p.add_argument("--sequence", type=Path, required=True)
            p.add_argument("--journal", type=Path, required=True)
        if command == "resume":
            group = p.add_mutually_exclusive_group()
            group.add_argument(
                "--replies", type=Path, help="external validation results by study ID"
            )
            group.add_argument(
                "--release", help="authorize one final request using the frozen claim digest"
            )
            group.add_argument(
                "--result", type=Path, help="the trusted evaluator's single final reply"
            )
    return parser.parse_args(argv)


def main(argv=None):
    args = arguments(argv)
    from rs_workflow import dispatch

    try:
        result = dispatch(**vars(args))
        print(json.dumps(result, sort_keys=True, allow_nan=False))
        return 0
    except (
        ValueError,
        OverflowError,
        RecursionError,
        ImportError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
    ) as exc:
        print(f"Invalid or incomplete sequence: {exc}", file=sys.stderr)
        return 2
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"Sequence interrupted: {exc}. Check status before resuming.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
