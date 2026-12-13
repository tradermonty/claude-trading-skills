#!/usr/bin/env python3
"""Recompute the s5_20 series from a research package and compare it with rates.csv.

The research directory is external and read-only: this tool never copies it and
nothing in the skill depends on it. Pass the directory that contains ``p8/`` (or
the ``p8`` directory itself). Inputs: breakouts.csv, spy.csv (calendar), rates.csv.

For every session in the compared range the tool checks that ``s5_20_n`` matches
exactly and that ``s5_20`` agrees within an absolute tolerance, and it reports
dates that exist on only one side. Exit code 0 when everything matches, 1 on any
difference, 2 on unreadable input.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from datetime import date
from pathlib import Path

import breakout_events as be
import breakout_rates as br

DEFAULT_FROM = date(2020, 1, 2)
DEFAULT_TO = date(2026, 12, 4)
TOLERANCE = 1e-12
SPOTS = {
    date(2020, 1, 2): (296, 579),
    date(2022, 6, 15): (84, 201),
    date(2026, 12, 4): (145, 385),
}
EXPECTED_SECURITIES = 2955
EXPECTED_EVENTS = 56720


def locate(root: Path, name: str) -> Path:
    for candidate in (root / "p8" / name, root / name):
        if candidate.is_file():
            return candidate
    raise be.DataError(f"{name} not found under {root}")


def read_reference(path: Path) -> dict:
    """date -> (rate or None, n) from rates.csv."""
    out = {}
    with path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        for col in ("date", "s5_20", "s5_20_n"):
            if col not in (reader.fieldnames or []):
                raise be.DataError(f"rates.csv: missing column {col}")
        for row in reader:
            rate = be.parse_float(row["s5_20"])
            n = be.parse_float(row["s5_20_n"])
            out[be.parse_date(row["date"])] = (
                None if math.isnan(rate) else rate,
                None if math.isnan(n) else int(round(n)),
            )
    return out


def _diff(ours: dict, ref: tuple) -> str | None:
    rate, n = ref
    if n is None or ours["n"] != n:
        return f"n differs: computed {ours['n']} vs reference {n}"
    if (ours["rate"] is None) != (rate is None):
        return f"rate null mismatch: computed {ours['rate']} vs reference {rate}"
    if rate is not None and abs(ours["rate"] - rate) > TOLERANCE:
        return f"rate differs: computed {ours['rate']!r} vs reference {rate!r}"
    return None


def explain(events: list, calendar: list, record: dict, limit: int = 5) -> list:
    """Events finishing inside the record's window, for a human to inspect."""
    pos = {d: i for i, d in enumerate(calendar)}
    lo, hi = record["position"] - br.DEFAULT_WINDOW, record["position"] - 1
    rows = []
    for event in events:
        finish = pos.get(event.signal, -10) + br.DEFAULT_HORIZON
        if lo <= finish <= hi:
            rows.append(event)
    rows.sort(key=lambda e: (e.signal, e.security))
    lines = [
        f"  {len(rows)} event(s) finish in {record['window_start']}..{record['window_end']}; first {limit}:"
    ]
    for e in rows[:limit]:
        win = br.is_success(e.open, e.c5) if e.open > 0 and e.c5 > 0 else "excluded"
        lines.append(
            f"    {e.security} {e.symbol} signal={e.signal} open={e.open!r} c5={e.c5!r} -> {win}"
        )
    return lines


def reconcile(root: Path, date_from: date, date_to: date) -> dict:
    events = be.read_events_csv(locate(root, "breakouts.csv"))
    calendar = be.read_calendar(locate(root, "spy.csv"))
    reference = read_reference(locate(root, "rates.csv"))
    tallies = br.tally_events(events, calendar)
    index = {d: i for i, d in enumerate(calendar)}
    in_range = [d for d in calendar if date_from <= d <= date_to]
    ref_dates = {d for d in reference if date_from <= d <= date_to}
    missing = sorted(ref_dates - set(in_range))
    extra = sorted(set(in_range) - ref_dates)
    mismatches = []
    max_err = 0.0
    records = {}
    for day in in_range:
        if day not in reference:
            continue
        rec = br.window_record(tallies, calendar, index[day])
        records[day] = rec
        problem = _diff(rec, reference[day])
        ref_rate = reference[day][0]
        if rec["rate"] is not None and ref_rate is not None:
            max_err = max(max_err, abs(rec["rate"] - ref_rate))
        if problem:
            mismatches.append((day, problem))
    spots = []
    for day, (wins, n) in SPOTS.items():
        rec = records.get(day)
        ok = rec is not None and (rec["wins"], rec["n"]) == (wins, n)
        spots.append((day, (wins, n), (rec["wins"], rec["n"]) if rec else None, ok))
    return {
        "events": events,
        "calendar": calendar,
        "dates_compared": len(records),
        "missing": missing,
        "extra": extra,
        "mismatches": mismatches,
        "max_abs_error": max_err,
        "spots": spots,
        "securities": len({e.security for e in events}),
        "records": records,
    }


def render(result: dict) -> tuple:
    lines = [
        f"securities={result['securities']} (expected {EXPECTED_SECURITIES}); "
        f"events={len(result['events'])} (expected {EXPECTED_EVENTS})",
        f"dates compared={result['dates_compared']}  mismatches={len(result['mismatches'])}  "
        f"max_abs_rate_error={result['max_abs_error']!r}",
        f"dates only in reference rates.csv={len(result['missing'])}  "
        f"dates only in calendar={len(result['extra'])}",
    ]
    for day in result["missing"][:5]:
        lines.append(f"  missing from calendar: {day}")
    for day in result["extra"][:5]:
        lines.append(f"  missing from rates.csv: {day}")
    for day, want, got, ok in result["spots"]:
        lines.append(
            f"spot {day}: expected wins/n={want[0]}/{want[1]} got={got} {'OK' if ok else 'FAIL'}"
        )
    ok = (
        not result["mismatches"]
        and not result["missing"]
        and not result["extra"]
        and all(s[3] for s in result["spots"])
        and result["securities"] == EXPECTED_SECURITIES
        and len(result["events"]) == EXPECTED_EVENTS
    )
    if result["mismatches"]:
        day, problem = result["mismatches"][0]
        lines.append(f"FIRST MISMATCH {day}: {problem}")
        lines += explain(result["events"], result["calendar"], result["records"][day])
    lines.append("RESULT: " + ("PASS" if ok else "DIFFERENCES FOUND"))
    return lines, ok


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("research_dir", help="Extracted research directory (contains p8/)")
    parser.add_argument("--from", dest="date_from", default=DEFAULT_FROM.isoformat())
    parser.add_argument("--to", dest="date_to", default=DEFAULT_TO.isoformat())
    args = parser.parse_args(argv)
    try:
        result = reconcile(
            Path(args.research_dir), be.parse_date(args.date_from), be.parse_date(args.date_to)
        )
    except (be.DataError, br.RateError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    lines, ok = render(result)
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
