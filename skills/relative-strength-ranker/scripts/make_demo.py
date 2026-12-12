#!/usr/bin/env python3
"""Create explicitly synthetic, reproducible daily data for a no-API demonstration."""

import argparse
import json
import math
from datetime import date, timedelta
from pathlib import Path


def make_snapshot(with_exclusions=False):
    end = date(2026, 12, 11)
    days = []
    cursor = end
    while len(days) < 300:
        if cursor.weekday() < 5:
            days.append(cursor.isoformat())
        cursor -= timedelta(days=1)
    days.reverse()

    def series(annual_log_growth, initial=100.0):
        return [
            {
                "date": day,
                "close": round(initial * math.exp(annual_log_growth * i / 252), 8),
                "volume": 1000000 + (i % 7) * 10000,
            }
            for i, day in enumerate(days)
        ]

    symbols = [f"DEMO{i:02d}" for i in range(1, 25)]
    prices = {"DEMOETF": series(0.10)}
    metadata = {}
    for i, symbol in enumerate(symbols):
        prices[symbol] = series(-0.25 + i * 0.035, 20.0 + i * 2)
        metadata[symbol] = {"name": f"Synthetic example {i + 1}", "sector": "Demonstration"}
    if with_exclusions:
        symbols += ["DEMONEW", "DEMOGAP"]
        prices["DEMONEW"] = series(0.90)[-60:]
        prices["DEMOGAP"] = series(0.40)
        del prices["DEMOGAP"][-100]
    return {
        "schema_version": 1,
        "as_of": end.isoformat(),
        "benchmark": "DEMOETF",
        "price_basis": "split_adjusted",
        "data_source": "SYNTHETIC DEMONSTRATION - generated values, not market data",
        "universe": {
            "name": "SYNTHETIC DEMONSTRATION",
            "symbols": symbols,
            "membership_as_of": end.isoformat(),
            "point_in_time": True,
            "complete": True,
            "selection_notes": [
                "Fictitious symbols and synthetic weekday calendar; not actual stocks or exchange sessions."
            ],
        },
        "prices": prices,
        "metadata": metadata,
        "fetch_errors": [],
        "provenance": {"synthetic": True, "generator": "make_demo.py", "version": 1},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--with-exclusions",
        action="store_true",
        help="Include one short-history and one missing-date example.",
    )
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    snapshot = make_snapshot(args.with_exclusions)
    args.output.write_text(json.dumps(snapshot, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(
        f"SYNTHETIC demonstration: {len(snapshot['universe']['symbols'])} symbols -> {args.output}"
    )


if __name__ == "__main__":
    main()
