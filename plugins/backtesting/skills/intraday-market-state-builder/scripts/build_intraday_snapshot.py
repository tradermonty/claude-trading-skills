#!/usr/bin/env python3
"""Build one Trade Radar JSON snapshot from a local replay file."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from radar_state import build_snapshot


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--as-of", help="Override the decision cutoff (ISO 8601 with offset)")
    parser.add_argument(
        "--output", type=Path, help="Create a new JSON file instead of writing stdout"
    )
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
        if not isinstance(data, dict):
            raise ValueError("input must be a JSON object")
        result = build_snapshot(data, args.as_of)
        output = json.dumps(result, indent=2, allow_nan=False)
        if args.output:
            with args.output.open("x", encoding="utf-8") as f:
                print(output, file=f)
        else:
            print(output)
    except (ValueError, KeyError, TypeError, OverflowError, OSError) as exc:
        print(f"Invalid snapshot request: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
