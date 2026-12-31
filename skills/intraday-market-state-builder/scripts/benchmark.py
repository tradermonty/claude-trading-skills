"""Replay fictional watchlists locally. Measures ingestion and snapshot construction only."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter

from radar_state import SnapshotBuilder, build_snapshot

REPLAY = Path(__file__).resolve().parents[1] / "assets" / "replay.json"
SIZES = (100, 200, 500)


def generate(size: int) -> dict:
    """Alternate a breakout with trades and quotes and an OHLCV-only recovery."""
    data = json.loads(REPLAY.read_text(encoding="utf-8"))
    templates = data["events"]
    watchlist = [f"SIM{i:03d}" for i in range(1, size + 1)]
    events = [e for e in templates if e["symbol"] == data["benchmark"]]
    plans = {}
    for i, symbol in enumerate(watchlist):
        example = "BREAK" if i % 2 == 0 else "BOUNCE"
        if example in data["plans"]:
            plans[symbol] = data["plans"][example].copy()
        for event in templates:
            if event["symbol"] != example:
                continue
            copy = dict(event, symbol=symbol)
            if event["type"] == "bar":
                copy["volume"] *= 1 + (i % 9)
            events.append(copy)
    # The fixture uses fixed-width UTC timestamps throughout.
    events.sort(key=lambda e: e["received_at"])
    data.update(
        run_id=f"simulation-{size}",
        watchlist_revision=f"demo-{size}",
        watchlist=watchlist,
        plans=plans,
        events=events,
    )
    return data


def measure(data: dict) -> list[dict]:
    """Time an initial snapshot and a subsequent arrival of trades and bar revisions."""
    config = data.copy()
    events = config.pop("events")
    engine = SnapshotBuilder(config)
    cycles = []
    start = 0
    for cutoff in (data["as_of"], "2025-01-10T14:35:35Z"):
        end = start
        while end < len(events) and events[end]["received_at"] <= cutoff:
            end += 1
        arrivals = events[start:end]
        t0 = perf_counter()
        engine.update(arrivals)
        snapshot = engine.snapshot(cutoff)
        t1 = perf_counter()
        # The batch call sees the entire tape, including events received after cutoff.
        batch = build_snapshot(data, as_of=cutoff)
        t2 = perf_counter()
        rows = snapshot["rows"]
        if snapshot != batch or [row["symbol"] for row in rows] != data["watchlist"]:
            raise ValueError(f"snapshot mismatch or incomplete watchlist at {cutoff}")
        cycles.append(
            {
                "as_of": cutoff,
                "symbols": len(rows),
                "new_events": len(arrivals),
                "coverage": snapshot["coverage"],
                "quote_coverage": dict(
                    Counter(
                        row["flow"]["quote_status"] if row["flow"] else "unavailable"
                        for row in rows
                    )
                ),
                "incremental_ms": round((t1 - t0) * 1000, 3),
                "batch_ms": round((t2 - t1) * 1000, 3),
                "batch_matches": True,
            }
        )
        start = end
    return cycles


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--size", type=int, choices=SIZES, help="Default: run all three sizes.")
    parser.add_argument("--save-input", type=Path, help="Write a new input JSON for --size.")
    args = parser.parse_args()
    if args.save_input and not args.size:
        parser.error("--save-input requires --size")
    try:
        cycles = []
        for size in [args.size] if args.size else SIZES:
            data = generate(size)
            cycles.extend(measure(data))
            if args.save_input:
                with args.save_input.open("x", encoding="utf-8") as output:
                    json.dump(data, output, allow_nan=False)
                    output.write("\n")
        print(json.dumps({"mode": "simulation", "cycles": cycles}, indent=2))
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
