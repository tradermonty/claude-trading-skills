"""Freeze local FTD study inputs, then replay the unchanged study offline."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import sys
from datetime import date
from pathlib import Path

from .detector import decisions, detector_config, require_closed, session_dates
from .outcomes import HORIZONS, MIN_CASES, MIN_DISJOINT, RECHECK, partition
from .report import render

COLUMNS = ("date", "open", "high", "low", "close", "volume")


def _canonical(day):
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError("Dates must use YYYY-MM-DD")
    return day


def _prices(fields):
    row = dict(zip(COLUMNS[1:], map(float, fields)))
    if not all(math.isfinite(n) and n > 0 for n in row.values()):
        raise ValueError("Expected finite positive prices and volume")
    if not all(row["low"] <= row[key] <= row["high"] for key in ("open", "close")):
        raise ValueError("OHLC range is inconsistent")
    return row


def load_bars(content, dates):
    """Gaps occupy the original exchange sessions. Never collapse a gap by joining dates."""
    reader = csv.reader(io.StringIO(content.decode("utf-8-sig")), strict=True)
    if next(reader, []) != list(COLUMNS):
        raise ValueError("Expected exactly " + ",".join(COLUMNS))
    valid = set(dates)
    bars = {}
    previous = ""
    for line, fields in enumerate(reader, 2):
        if len(fields) != len(COLUMNS):
            raise ValueError(f"Wrong column count on line {line}")
        day = _canonical(fields[0])
        if day not in valid or day <= previous:
            raise ValueError(f"Unordered, duplicate or out-of-grid date on line {line}")
        previous = day
        bars[day] = {"date": day, **_prices(fields[1:])}
    if not bars:
        raise ValueError("No daily bars supplied")
    return [bars.get(day) for day in dates]


def _encode(data):
    return json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"


def prepare(args):
    days = session_dates(_canonical(args.first), _canonical(args.through))
    if not days or days[0] != args.first or days[-1] != args.through:
        raise ValueError("Both sample bounds must be XNYS sessions")
    require_closed(args.first, args.through)
    if args.holdout not in days:
        raise ValueError("Holdout must start on a session in the grid")
    config = detector_config()
    if days.index(args.holdout) < config["lookback_sessions"]:
        raise ValueError("Include a full detector lookback before the first holdout close")
    raw = {"^GSPC": args.sp500.read_bytes(), args.nasdaq_symbol: args.nasdaq.read_bytes()}
    if raw["^GSPC"] == raw[args.nasdaq_symbol]:
        raise ValueError("Expected distinct instrument files")
    series = {symbol: load_bars(data, days) for symbol, data in raw.items()}
    manifest = {
        "protocol": 1,
        "first": args.first,
        "through": args.through,
        "first_holdout": args.holdout,
        "source": args.source,
        "price_basis": args.price_basis,
        "calendar": "XNYS final daily bars, America/New_York",
        "calendar_sha256": hashlib.sha256(_encode(days).encode()).hexdigest(),
        "sha256": {k: hashlib.sha256(v).hexdigest() for k, v in raw.items()},
        "study_sha256": {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(Path(__file__).parent.glob("*.py"))
        },
        "detector": config,
        "horizons": list(HORIZONS),
        "recheck": RECHECK,
        "matching": "latest prior unused FTD_WINDOW on same rally day within instrument and split",
        "intervals": {
            "method": "Bartlett HAC, session lag H-1",
            "min_cases": MIN_CASES,
            "min_nonoverlapping": MIN_DISJOINT,
        },
    }
    return manifest, days, series


def run(args):
    frozen, days, series = prepare(args)
    if args.command == "freeze":
        with args.manifest.open("x", encoding="utf-8") as handle:
            handle.write(_encode(frozen))
        return
    if args.manifest.read_text(encoding="utf-8") != _encode(frozen):
        raise ValueError("Study or inputs differ from the frozen manifest")
    split = days.index(args.holdout)
    readings = decisions(days, series)
    results = {}
    for symbol, bars in series.items():
        rows = readings[symbol]
        results[symbol] = {
            "development": partition(days, bars, rows, 0, split),
            "holdout": partition(days, bars, rows, split, len(days)),
        }
    report = {"manifest": frozen, "results": results}
    data, markdown = _encode(report), render(report)
    args.output_dir.mkdir()
    (args.output_dir / "results.json").write_text(data, encoding="utf-8")
    (args.output_dir / "summary.md").write_text(markdown, encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("freeze", "run"):
        sub = commands.add_parser(name)
        sub.add_argument("--sp500", type=Path, required=True, help="^GSPC CSV")
        sub.add_argument("--nasdaq", type=Path, required=True, help="Second instrument CSV")
        sub.add_argument("--nasdaq-symbol", choices=("^IXIC", "QQQ"), default="^IXIC")
        sub.add_argument("--first", required=True, help="First session including warm-up")
        sub.add_argument("--through", required=True, help="Last completed session, inclusive")
        sub.add_argument("--holdout", required=True, help="First held-out session")
        sub.add_argument("--source", choices=("fictional", "archived", "revised"), required=True)
        sub.add_argument("--price-basis", choices=("raw", "split-adjusted"), required=True)
        sub.add_argument("--manifest", type=Path, required=True)
        if name == "run":
            sub.add_argument("--output-dir", type=Path, required=True, help="New directory")
    try:
        run(parser.parse_args(argv))
    except (ArithmeticError, OSError, ValueError, ImportError, RuntimeError, csv.Error) as error:
        print(f"Cannot run study — {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
