#!/usr/bin/env python3
"""Compare bounded rule evolution with equal-budget random sampling on daily observations."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser(
        "plan",
        help="pin a signal study and a bounded search in a new directory",
        allow_abbrev=False,
    )
    p.add_argument("--config", required=True, type=Path)
    p.add_argument("--output-dir", required=True, type=Path)
    for name, help_text in [
        ("propose", "freeze the next batch of requests"),
        ("evaluate", "run the offline evaluator on the pending batch"),
        ("ingest", "verify and commit the pending results"),
        ("run", "resume through validation and write the comparison"),
    ]:
        p = commands.add_parser(name, help=help_text, allow_abbrev=False)
        p.add_argument("--work-dir", required=True, type=Path)
        if name == "ingest":
            p.add_argument(
                "--results",
                type=Path,
                help="external JSON result array, defaults to the pending batch output",
            )
    return parser.parse_args(argv)


def main(argv=None):
    args = arguments(argv)
    from gs_workflow import dispatch

    try:
        print(json.dumps(dispatch(args), sort_keys=True, allow_nan=False))
        return 0
    except (ValueError, RecursionError, OverflowError) as exc:
        print(f"invalid search: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"I/O error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
