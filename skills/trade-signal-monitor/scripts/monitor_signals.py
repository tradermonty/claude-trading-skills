#!/usr/bin/env python3
"""Track intraday review candidates from local data. No delivery or execution."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from monitor_store import read_json, step
from radar_replay import SIZES, measure, replay


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="Replay one fictional symbol")
    mode.add_argument(
        "--benchmark", action="store_true", help="Measure local processing of fictional frames"
    )
    mode.add_argument("--snapshot", type=Path, help="Ordered market snapshot JSON")
    mode.add_argument("--expire", action="store_true", help="Advance time without new observations")
    parser.add_argument("--size", type=int, choices=SIZES, help="Benchmark symbols (default 200)")
    parser.add_argument(
        "--decisions", type=Path, help="Matching ranker output or rule decisions JSON"
    )
    parser.add_argument("--watchlist-id", help="Stable identifier for this list")
    parser.add_argument("--store", type=Path, help="Dedicated local directory for one monitor")
    parser.add_argument("--now", help="Trusted UTC processing clock, ending in Z")
    parser.add_argument(
        "--confirmations", type=int, help="Successive qualifying cutoffs required (default 2)"
    )
    args = parser.parse_args(argv)
    if args.size and not args.benchmark:
        parser.error("--size requires --benchmark")
    if args.benchmark or args.demo:
        if any(
            x is not None
            for x in (args.now, args.store, args.watchlist_id, args.decisions, args.confirmations)
        ):
            parser.error("simulations use only the supplied example")
    elif not (args.now and args.store and args.watchlist_id):
        parser.error("supply --watchlist-id, --store and --now")
    elif bool(args.snapshot) != bool(args.decisions):
        parser.error("--snapshot and --decisions must be supplied together")
    return args


def run(args):
    if args.demo:
        return replay()
    if args.benchmark:
        return measure(args.size or 200)
    snapshot = read_json(args.snapshot) if args.snapshot else None
    decisions = read_json(args.decisions) if args.decisions else None
    view, events = step(
        args.store,
        args.watchlist_id,
        args.now,
        snapshot=snapshot,
        decisions=decisions,
        confirmations=args.confirmations if args.confirmations is not None else 2,
    )
    return {"view": view, "events": events}


def main(argv=None):
    args = arguments(argv)
    try:
        print(json.dumps(run(args), allow_nan=False, separators=(",", ":")))
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
        # Do not echo untrusted JSON, watchlist contents, or local paths.
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        print(f"Invalid input or unavailable monitor store ({reason})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
