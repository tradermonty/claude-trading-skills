#!/usr/bin/env python3
"""Rank one Trade Radar snapshot using a recording or explicit, paid Jev calls."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rank_dispatch import Limits
from rank_engine import Recorded, rank
from rank_jev import Jev

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def _unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("duplicate JSON key")
    return result


def load(path):
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="Use the bundled offline simulation")
    mode.add_argument("--recorded", type=Path, help="Use a local file of bound replies")
    mode.add_argument(
        "--jev",
        action="store_true",
        help="Send permitted features and criteria to TypeSafe (billable)",
    )
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--shortlist", type=Path)
    parser.add_argument("--rubric", type=Path, default=ASSETS / "criteria.json")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument(
        "--ttl", type=int, default=60, help="Validity in seconds from snapshot cutoff"
    )
    parser.add_argument(
        "--rate", type=float, default=0.042, help="USD per million estimated input tokens"
    )
    parser.add_argument("--output", type=Path, help="Create a new JSON file")
    parser.add_argument("--history", type=Path, help="Append one full cycle to a local JSONL file")
    defaults = Limits()
    parser.add_argument(
        "--max-calls", type=int, default=defaults.max_calls, help="Attempts including retries"
    )
    parser.add_argument(
        "--max-tokens", type=int, default=defaults.max_tokens, help="Estimated input token budget"
    )
    parser.add_argument(
        "--workers", type=int, default=defaults.workers, help="Concurrent online sends"
    )
    parser.add_argument(
        "--retries", type=int, default=defaults.retries, help="Retries per transient failure"
    )
    parser.add_argument(
        "--timeout-s", type=float, default=defaults.timeout_s, help="Seconds per attempt"
    )
    parser.add_argument(
        "--deadline-s",
        type=float,
        default=defaults.deadline_s,
        help="Seconds for the dispatch cycle",
    )
    args = parser.parse_args(argv)
    if args.demo:
        if args.snapshot:
            parser.error("--demo already supplies its own snapshot")
        args.snapshot, args.recorded = ASSETS / "snapshot.json", ASSETS / "recorded.json"
    if not args.snapshot:
        parser.error("supply --snapshot or choose --demo")
    if args.history:
        paths = [args.snapshot, args.rubric, args.recorded, args.shortlist, args.output]
        if args.history.suffix != ".jsonl" or any(
            p and p.resolve() == args.history.resolve() for p in paths
        ):
            parser.error("--history requires a separate .jsonl file")
    return args


def main(argv=None):
    args = arguments(argv)
    try:
        limits = Limits(**{k: getattr(args, k) for k in vars(Limits())})
        adapter = Jev() if args.jev else Recorded(load(args.recorded))
        if args.output and args.output.exists():
            raise ValueError("output already exists")
        result = rank(
            load(args.snapshot),
            load(args.rubric),
            adapter,
            shortlist=load(args.shortlist) if args.shortlist else None,
            limits=limits,
            top_k=args.top_k,
            ttl=args.ttl,
            rate=args.rate,
        )
        wire = json.dumps(result, allow_nan=False, separators=(",", ":"))
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                print(wire, file=stream)
        else:
            print(wire)
        if args.history:
            with args.history.open("a", encoding="utf-8") as stream:
                stream.write(wire + "\n")
    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        OverflowError,
        OSError,
        RecursionError,
    ) as exc:
        # Never echo raw input, provider details or secrets.
        reason = (
            str(exc)
            if type(exc) is ValueError and "TYPESAFE_API_KEY" in str(exc)
            else type(exc).__name__
        )
        print(
            f"Invalid ranking request ({reason}). Check inputs, versions, limits and output paths.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
