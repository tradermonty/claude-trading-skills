#!/usr/bin/env python3
"""Compute the US breakout success-rate breadth series (s5_20) for one date or a range.

Three input paths, all producing the same JSON / history CSV / Markdown:

  research   --events EVENTS.csv --calendar CAL.csv
  daily bars --daily-bars BARS.(csv|parquet) --universe UNIV.(csv|parquet) --calendar CAL.csv
  FMP daily  --fmp (--universe FILE | --current-constituents sp500|nasdaq100 | --current-symbols-file FILE)

The offline paths need no API key. Exit codes: 0 success, 2 for input, data,
dependency, network or usage errors (message on stderr).
"""

from __future__ import annotations

import argparse
import hashlib
import math
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import breakout_events as be
import breakout_rates as br
import breakout_report as rep
import breakout_sources as src
import fetch_fmp_bars as fb
import session_calendar as sc

RESEARCH_SERIES = br.SERIES_KEY
DEFAULT_MIN_COVERAGE = 0.8
DEFAULT_MAX_FAIL_RATE = 0.05
DEFAULT_CACHE_DIR = ".cache/breakout-breadth-analyzer"
# Sessions before D that can still change D's value: two 20-session pools, the 5-session
# horizon, the 63-bar lookback and the 20-session cooldown that precedes the oldest signal.
INFLUENCE_SPAN = 2 * br.DEFAULT_WINDOW + br.DEFAULT_HORIZON + be.LOOKBACK + be.COOLDOWN
# Oldest signal that feeds the current pool / the previous pool, in sessions before D.
CURRENT_SIGNAL_START = br.DEFAULT_WINDOW + br.DEFAULT_HORIZON
PREVIOUS_SIGNAL_START = 2 * br.DEFAULT_WINDOW + br.DEFAULT_HORIZON


class UsageError(Exception):
    """Invalid command-line combination."""


def iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a YYYY-MM-DD date") from None


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument(
        "--events", help="Research events CSV: security,symbol,signal,close,pivot,open,c5"
    )
    p.add_argument(
        "--daily-bars", help="Daily bars CSV/Parquet: date,security_id,symbol,open,high,close"
    )
    p.add_argument(
        "--universe", help="Universe snapshots CSV/Parquet: snapshot_date,security_id,symbol"
    )
    p.add_argument("--calendar", help="Trading calendar CSV with a date column")
    p.add_argument(
        "--fmp", action="store_true", help="Fetch daily bars from FMP (needs FMP_API_KEY)"
    )
    p.add_argument("--current-constituents", choices=("sp500", "nasdaq100"))
    p.add_argument(
        "--current-symbols-file", help="Explicit CURRENT symbol list (survivorship bias)"
    )
    p.add_argument("--as-of", type=iso_date, help="Trading day D, evaluated before the open")
    p.add_argument("--from", dest="date_from", type=iso_date, help="Range start (inclusive)")
    p.add_argument("--to", dest="date_to", type=iso_date, help="Range end (inclusive)")
    p.add_argument("--output-dir", default="reports")
    p.add_argument(
        "--universe-name", help="Label; a non-research universe gets its own series name"
    )
    p.add_argument("--simulation-reproduction", action="store_true")
    p.add_argument("--save-events", help="Write detected events to this CSV")
    p.add_argument(
        "--events-through",
        type=iso_date,
        help="Events path: last signal day the events file is complete for",
    )
    p.add_argument("--min-coverage", type=float, default=DEFAULT_MIN_COVERAGE)
    p.add_argument("--max-fail-rate", type=float, default=DEFAULT_MAX_FAIL_RATE)
    p.add_argument("--cache-dir", default=DEFAULT_CACHE_DIR)
    p.add_argument(
        "--anchor",
        type=iso_date,
        help=f"FMP series start, fixed on first use (default {fb.DEFAULT_ANCHOR.isoformat()})",
    )
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--timeout", type=float, default=20.0)
    p.add_argument("--retries", type=int, default=2)
    p.add_argument("--max-requests", type=int, default=0, help="FMP request budget; 0 = unlimited")
    p.add_argument(
        "--min-interval",
        type=float,
        default=0.2,
        help="Seconds between FMP request starts. HTTP 429 is retried with backoff "
        "(Retry-After honoured) and logged; lower --workers or raise this if it recurs",
    )
    return p


NUMERIC_RANGES = (
    ("workers", 1, 8),
    ("timeout", 1, 60),
    ("retries", 0, 3),
    ("max_requests", 0, 1_000_000),
    ("min_coverage", 0, 1),
    ("max_fail_rate", 0, 1),
    ("min_interval", 0, 10),
)


def parse_args(argv: list | None = None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)
    for name, low, high in NUMERIC_RANGES:
        value = getattr(args, name)
        if not math.isfinite(value) or not low <= value <= high:
            parser.error(f"--{name.replace('_', '-')} must be between {low} and {high}")
    return args


def validate_args(args: argparse.Namespace) -> str:
    """Return the input mode and reject ambiguous combinations."""
    modes = [bool(args.events), bool(args.daily_bars), bool(args.fmp)]
    if sum(modes) != 1:
        raise UsageError("choose exactly one of --events, --daily-bars, --fmp")
    if args.events and not args.calendar:
        raise UsageError("--events needs --calendar")
    if args.daily_bars and not (args.universe and args.calendar):
        raise UsageError("--daily-bars needs --universe and --calendar")
    if args.events_through and not args.events:
        raise UsageError("--events-through applies to --events only")
    if args.fmp:
        chosen = [
            bool(args.universe),
            bool(args.current_constituents),
            bool(args.current_symbols_file),
        ]
        if sum(chosen) != 1:
            raise UsageError(
                "--fmp needs exactly one of --universe FILE, --current-constituents, "
                "--current-symbols-file (a current list is an explicit opt-in)"
            )
    if args.as_of and (args.date_from or args.date_to):
        raise UsageError("use either --as-of or --from/--to")
    if bool(args.date_from) != bool(args.date_to):
        raise UsageError("--from and --to must be given together")
    return "events" if args.events else "daily_bars" if args.daily_bars else "fmp"


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower() or "universe"


def file_digest(path: str) -> str:
    """Short content hash, so different universe files never share outputs or cache."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:8]
    except OSError:
        raise be.DataError(f"cannot read {Path(path).name}") from None


def default_label(mode: str, args: argparse.Namespace) -> str:
    if mode == "events":
        return "events"
    if mode == "daily_bars":
        return f"universe_{file_digest(args.universe)}"
    if args.current_constituents:
        return args.current_constituents
    if args.current_symbols_file:
        return f"symbols_{file_digest(args.current_symbols_file)}"
    return f"universe_{file_digest(args.universe)}"


def series_name(mode: str, args: argparse.Namespace) -> tuple:
    """(series, universe label). Only the research universe keeps the bare key."""
    if mode == "events" and not args.universe_name:
        return RESEARCH_SERIES, "Research point-in-time universe (events as supplied)"
    label = args.universe_name or default_label(mode, args)
    return f"{RESEARCH_SERIES}__{slug(label)}", label


# ----------------------------------------------------------------- computation


def resolve_positions(args: argparse.Namespace, calendar: list) -> tuple:
    """(positions, extension_date) for a single as-of date or an inclusive range."""
    if args.date_from:
        first, ext_a = br.resolve_position(args.date_from, calendar)
        last, extension = br.resolve_position(args.date_to, calendar)
        if ext_a is not None or first > last:
            raise UsageError("--from must be a calendar session on or before --to")
        return list(range(first, last + 1)), extension
    if args.as_of:
        position, extension = br.resolve_position(args.as_of, calendar)
        return [position], extension
    return [len(calendar)], sc.next_session_after(calendar[-1])


def coverage_reasons(loaded: src.Loaded, position: int, min_coverage: float) -> list:
    """Sessions in the whole span that can influence D whose price coverage is too low."""
    lo = max(position - INFLUENCE_SPAN, 0)
    hi = min(position, len(loaded.coverage))
    bad = [
        (loaded.calendar[i], c)
        for i, c in enumerate(loaded.coverage[lo:hi], start=lo)
        if c is not None and c < min_coverage
    ]
    if not bad:
        return []
    worst = ", ".join(f"{d.isoformat()} {c:.0%}" for d, c in bad[:5])
    more = f" and {len(bad) - 5} more" if len(bad) > 5 else ""
    return [f"{len(bad)} session(s) below {min_coverage:.0%} price coverage ({worst}{more})"]


def scoped_fetch_reasons(loaded: src.Loaded, position: int) -> list:
    """Fetch problems that touch D: session-bound ones only when inside D's influence span."""
    index_of = {d: i for i, d in enumerate(loaded.calendar)}
    lo = position - INFLUENCE_SPAN
    reasons = []
    for reason, sessions in loaded.fetch_incomplete:
        if sessions is None or any(lo <= index_of[d] < position for d in sessions if d in index_of):
            reasons.append(reason)
    return reasons


def old_coverage_warning(loaded: src.Loaded, first_position: int, min_coverage: float) -> list:
    """Low-coverage sessions older than the hard 128-session gate; a warning, not a gate."""
    if loaded.coverage is None:
        return []
    hi = min(first_position - INFLUENCE_SPAN, len(loaded.coverage))
    bad = [
        loaded.calendar[i].isoformat()
        for i in range(0, max(hi, 0))
        if loaded.coverage[i] is not None and loaded.coverage[i] < min_coverage
    ]
    if not bad:
        return []
    more = f" and {len(bad) - 5} more" if len(bad) > 5 else ""
    return [
        f"{len(bad)} session(s) older than the {INFLUENCE_SPAN}-session gate have price coverage "
        f"below {min_coverage:.0%} ({', '.join(bad[:5])}{more}); through the 20-session "
        "cooldown they can still shift older events, so treat the series with care."
    ]


def events_reasons(loaded: src.Loaded, position: int) -> list:
    """Events-only completeness: signals must be known through D-1-horizon."""
    if not loaded.events:
        return ["events file is empty"]
    positions = {d: i for i, d in enumerate(loaded.calendar)}
    known = loaded.events_through or max(e.signal for e in loaded.events)
    known_pos = positions.get(known)
    if known_pos is None:
        return [f"events end {known.isoformat()}, which is not a calendar session"]
    needed = min(position, len(loaded.calendar)) - 1 - br.DEFAULT_HORIZON
    if needed - known_pos > loaded.events_tolerance:
        label = "events are complete through" if loaded.events_through else "latest event is"
        return [
            f"{label} {known.isoformat()} but the window needs signals through "
            f"{loaded.calendar[max(needed, 0)].isoformat()}"
        ]
    return []


def make_assess(loaded: src.Loaded, args: argparse.Namespace):
    """Per-date data-quality check over the full span that can influence D."""

    def assess(position: int) -> tuple:
        reasons = scoped_fetch_reasons(loaded, position)
        extra_history = False
        previous_short = False
        if loaded.detect_from is not None:
            extra_history = position - CURRENT_SIGNAL_START < loaded.detect_from
            previous_short = position - PREVIOUS_SIGNAL_START < loaded.detect_from
        if loaded.coverage is not None:
            reasons += coverage_reasons(loaded, position, args.min_coverage)
        if loaded.mode == "events":
            reasons += events_reasons(loaded, position)
        return extra_history, reasons, previous_short

    return assess


def count_notes(rec: dict) -> list:
    """Sample-size notes; only meaningful when the data itself is complete."""
    if rec["status"] == br.STATUS_INCOMPLETE:
        return []
    notes = []
    if 0 < rec["n"] < br.DEFAULT_MIN_N:
        notes.append(
            f"Only {rec['n']} valid events (< {br.DEFAULT_MIN_N}); shown as reference, "
            "status INSUFFICIENT_DATA."
        )
    if rec["n"] == 0:
        notes.append("Zero valid events in the window; the rate is null.")
    return notes


def annotate(records: list, loaded: src.Loaded) -> None:
    """Attach data_through and display warnings per record."""
    for rec in records:
        before = min(rec["position"], len(loaded.calendar)) - 1
        limit = loaded.calendar[before] if before >= 0 else None
        if loaded.data_through is None or limit is None:
            limit = None  # not observable (events-only input without --events-through)
        else:
            limit = min(limit, loaded.data_through)
        rec["data_through"] = limit
        notes = []
        if rec["history_insufficient"]:
            notes.append(
                "History is shorter than 25 sessions (20-session window plus the 5-session outcome horizon) or the detection warm-up; "
                "values are partial."
            )
        if rec["previous_history_insufficient"] and not rec["history_insufficient"]:
            notes.append("The previous window lacks history; change_pp is not available.")
        notes += count_notes(rec)
        if rec["excluded"]:
            notes.append(f"{rec['excluded']} event(s) excluded for missing or non-positive prices.")
        notes += ["DATA_INCOMPLETE: " + reason for reason in rec["incomplete_reasons"]]
        rec["warnings"] = notes


def parameters(args: argparse.Namespace) -> dict:
    return {
        "series": RESEARCH_SERIES,
        "lookback_sessions": be.LOOKBACK,
        "cooldown_sessions": be.COOLDOWN,
        "horizon_sessions": br.DEFAULT_HORIZON,
        "window_sessions": br.DEFAULT_WINDOW,
        "one_way_cost_bps": br.DEFAULT_COST_BPS,
        "min_n": br.DEFAULT_MIN_N,
        "threshold": br.DEFAULT_THRESHOLD,
        "min_coverage": args.min_coverage,
        "max_fail_rate": args.max_fail_rate,
        "influence_span_sessions": INFLUENCE_SPAN,
        "timezone": "America/New_York",
    }


def load(
    args: argparse.Namespace, mode: str, series: str, label: str, client: Any, now: datetime | None
) -> src.Loaded:
    if mode == "events":
        return src.load_research(args, label)
    if mode == "daily_bars":
        return src.load_daily_bars(args, label)
    return src.load_fmp(args, label, series, client, now)


def compute(
    args: argparse.Namespace, mode: str, client: Any = None, now: datetime | None = None
) -> dict:
    series, label = series_name(mode, args)
    loaded = load(args, mode, series, label, client, now)
    positions, extension = resolve_positions(args, loaded.calendar)
    records = br.compute_series(
        loaded.events,
        loaded.calendar,
        positions,
        extension=extension,
        simulation_reproduction=args.simulation_reproduction,
        assess=make_assess(loaded, args),
    )
    loaded.warnings += old_coverage_warning(loaded, min(positions), args.min_coverage)
    annotate(records, loaded)
    if args.save_events:
        be.write_events_csv(loaded.events, args.save_events)
    provenance = dict(loaded.provenance)
    provenance["events_total"] = len(loaded.events)
    provenance["calendar_first"] = loaded.calendar[0]
    provenance["calendar_last"] = loaded.calendar[-1]
    return rep.build_document(
        records,
        series=series,
        universe=loaded.universe,
        parameters=parameters(args),
        data_through=loaded.data_through,
        warnings=loaded.warnings,
        provenance=provenance,
        fetch=loaded.fetch,
        multiplier_mode="simulation_reproduction" if args.simulation_reproduction else "normal",
    )


def write_outputs(doc: dict, output_dir: Path) -> list:
    first, last = doc["history"][0]["date"], doc["history"][-1]["date"]
    stem = f"breakout_breadth_{doc['series']}_{last}"
    paths = [output_dir / f"{stem}.json", output_dir / f"{stem}.md"]
    history = output_dir / f"breakout_breadth_history_{doc['series']}_{first}_{last}.csv"
    rep.write_json(doc, paths[0])
    rep.write_markdown(doc, paths[1])
    rep.write_history_csv(doc, history)
    return paths + [history]


def main(argv: list | None = None) -> int:
    try:
        args = parse_args(argv)
        mode = validate_args(args)
        doc = compute(args, mode)
        paths = write_outputs(doc, Path(args.output_dir))
    except UsageError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except (be.DependencyError, sc.CalendarDependencyMissingError) as exc:
        hint = (
            "" if "requirements.txt" in str(exc) else ". See requirements.txt in the skill folder"
        )
        print(f"Error: {exc}{hint}", file=sys.stderr)
        return 2
    except (be.DataError, br.RateError, sc.CalendarUnavailableError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except fb.FetchError as exc:
        print(f"Error: data acquisition failed: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Error: file operation failed: {exc.strerror}", file=sys.stderr)
        return 1
    print("\n".join(rep.headline(doc)))
    for warning in dict.fromkeys(doc["warnings"]):
        print(f"WARNING: {warning}")
    for path in paths:
        print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
