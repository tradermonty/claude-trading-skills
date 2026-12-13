#!/usr/bin/env python3
"""Load events, calendar and universe for the three input paths into one ``Loaded`` record."""

from __future__ import annotations

import os
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import breakout_events as be
import fetch_fmp_bars as fb
import session_calendar as sc

SURVIVORSHIP = (
    "Universe is a CURRENT constituent list applied to the whole history: delisted and "
    "removed names are missing (survivorship bias). Do not compare with the point-in-time "
    "research series."
)
LATE_START_SESSIONS = 5  # a security whose first bar is later than this after the anchor


class Loaded:
    """Everything the computation needs, whatever path produced it."""

    def __init__(self, mode: str):
        self.mode = mode
        self.events: list = []
        self.calendar: list = []
        self.coverage: list | None = None
        self.detect_from: int | None = None
        self.data_through: date | None = None
        self.events_through: date | None = None
        self.events_tolerance = 0
        self.warnings: list = []
        self.universe: dict = {}
        self.provenance: dict = {}
        self.fetch: dict | None = None
        self.fetch_incomplete: list = []


def check_calendar(calendar: list, label: str) -> None:
    """A supplied calendar must match the exchange sessions over its span."""
    missing, extra = sc.compare_with_exchange(calendar)
    if missing or extra:
        parts = []
        if missing:
            parts.append(f"missing exchange sessions: {sc.describe(missing)}")
        if extra:
            parts.append(f"dates that are not exchange sessions: {sc.describe(extra)}")
        raise be.DataError(f"{label} does not match the exchange calendar ({'; '.join(parts)})")


def load_research(args: Any, label: str) -> Loaded:
    out = Loaded("events")
    out.calendar = be.read_calendar(args.calendar)
    check_calendar(out.calendar, "calendar")
    out.events = be.read_events_csv(args.events)
    latest = max((e.signal for e in out.events), default=None)
    out.events_through = args.events_through
    out.data_through = args.events_through
    out.events_tolerance = 0
    out.universe = {
        "name": label,
        "kind": "research_events",
        "point_in_time": None,
        "survivorship_bias": None,
        "securities": len({e.security for e in out.events}),
        "events": len(out.events),
    }
    out.provenance = {
        "path": "research_events",
        "data_source": Path(args.events).name,
        "calendar_source": Path(args.calendar).name,
        "universe_method": "not observable from an events file",
        "universe_size": None,
        "symbols_requested": None,
        "symbols_succeeded": None,
        "last_bar_date": None,
        "latest_signal_date": latest,
        "events_through": args.events_through,
    }
    out.warnings.append(
        "Events-only input: price coverage and data freshness cannot be observed, so data_through "
        "is null unless --events-through is given. Completeness is judged only from the latest "
        "event date or --events-through."
    )
    return out


def bars_rows_from_fetch(fetch: fb.BarFetch, snapshots: list) -> tuple:
    """Turn symbol histories into security-keyed bar rows; reject ambiguous symbols."""
    owners: dict = {}
    last_seen: dict = {}
    for snap in snapshots:
        for sid, symbol in snap.members.items():
            if owners.setdefault(symbol, sid) != sid:
                raise be.ConflictError(f"universe: symbol {symbol} is reused by two securities")
            last_seen[(sid, symbol)] = snap.date
    rows = []
    seen_dates: set = set()
    overlaps = 0
    for (sid, symbol), _ in sorted(last_seen.items(), key=lambda kv: kv[1], reverse=True):
        for day, o, h, c in fetch.bars.get(symbol, []):  # newest symbol wins on overlaps
            if (sid, day) in seen_dates:
                overlaps += 1
                continue
            seen_dates.add((sid, day))
            rows.append(
                {
                    "date": day,
                    "security_id": sid,
                    "symbol": symbol,
                    "open": o,
                    "high": h,
                    "close": c,
                }
            )
    return rows, overlaps


def late_starters(book: be.BarBook, calendar: list) -> list:
    """Security ids whose first bar is well after the calendar start (IPOs or truncated data)."""
    index_of = {d: i for i, d in enumerate(calendar)}
    late = []
    for sid, per in book.bars.items():
        firsts = [index_of[d] for d in per if d in index_of]
        if firsts and min(firsts) > LATE_START_SESSIONS:
            late.append(sid)
    return sorted(late)


def analyse_bars(out: Loaded, rows: list, snapshots: list) -> None:
    book = be.load_bars(rows)
    result = be.detect_events(book, snapshots, out.calendar)
    out.events = result.events
    out.coverage = be.coverage_by_position(book, snapshots, out.calendar)
    out.detect_from = be.first_detection_position(book, snapshots, out.calendar)
    in_calendar = (d for per in book.bars.values() for d in per if d <= out.calendar[-1])
    out.data_through = max(in_calendar, default=None)
    gaps = be.internal_gap_count(book, out.calendar)
    if gaps:
        out.warnings.append(
            f"{gaps} calendar session(s) have no bar inside securities' histories; "
            "those securities are skipped for the affected signals and outcomes."
        )
    if result.stats["off_calendar_bars"]:
        out.warnings.append(
            f"{result.stats['off_calendar_bars']} bar(s) fall on dates outside the calendar and were ignored."
        )
    if book.duplicates_collapsed:
        out.warnings.append(
            f"{book.duplicates_collapsed} identical duplicate bar row(s) were collapsed."
        )
    late = late_starters(book, out.calendar)
    if late:
        out.warnings.append(
            f"{len(late)} security(ies) start more than {LATE_START_SESSIONS} sessions after the "
            f"calendar start (e.g. {', '.join(late[:5])}); their 20-session cooldown phase can "
            "differ from a run that has earlier data."
        )
    out.provenance.update(
        {
            "universe_size": len(snapshots[-1].members),
            "snapshots": len(snapshots),
            "bars_securities": len(book.bars),
            "securities_starting_after_calendar_start": len(late),
            "last_bar_date": out.data_through,
            "signals_without_next_session": result.stats["signals_without_next_session"],
            "cooldown_skipped": result.stats["cooldown_skipped"],
            "detection_start_position": out.detect_from,
        }
    )


def load_daily_bars(args: Any, label: str) -> Loaded:
    out = Loaded("daily_bars")
    out.calendar = be.read_calendar(args.calendar)
    check_calendar(out.calendar, "calendar")
    snapshots = be.load_universe(be.read_table(args.universe, be.UNIVERSE_COLUMNS, "universe"))
    rows = be.read_table(args.daily_bars, be.BAR_COLUMNS, "daily_bars")
    out.universe = {
        "name": label,
        "kind": "point_in_time_snapshots",
        "point_in_time": True,
        "survivorship_bias": False,
        "securities": len({s for snap in snapshots for s in snap.members}),
        "snapshots": len(snapshots),
    }
    out.provenance = {
        "path": "daily_bars",
        "data_source": Path(args.daily_bars).name,
        "calendar_source": Path(args.calendar).name,
        "universe_method": "caller-supplied snapshots (not verified by this tool)",
        "symbols_requested": None,
        "symbols_succeeded": None,
    }
    analyse_bars(out, rows, snapshots)
    return out


def read_symbols(path: str) -> list:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        raise be.DataError("cannot read the symbols file") from None
    tokens = re.split(r"[\s,]+", "\n".join(line.partition("#")[0] for line in text.splitlines()))
    symbols = set()
    for token in tokens:
        if not token:
            continue
        try:
            symbols.add(fb.normalize_symbol(token))
        except fb.FetchError:
            raise be.DataError(f"invalid symbol in the symbols file: {token!r}") from None
    if not symbols:
        raise be.DataError("symbols file is empty")
    return sorted(symbols)


def fmp_universe(args: Any, client: Any, anchor: date) -> tuple:
    """(snapshots, description, point_in_time, warnings)."""
    if args.universe:
        snaps = be.load_universe(be.read_table(args.universe, be.UNIVERSE_COLUMNS, "universe"))
        return snaps, "caller-supplied snapshot file", True, []
    warnings: list = []
    if args.current_constituents:
        symbols, info = fb.constituents(client, args.current_constituents)
        warnings = info["warnings"]
        desc = f"current {args.current_constituents} constituents (FMP)"
    else:
        symbols = read_symbols(args.current_symbols_file)
        desc = "current symbol list from file"
    members = {f"SYM:{s}": s for s in symbols}
    return [be.Snapshot(anchor - be.ONE_DAY, members)], desc, False, warnings


def benchmark_problems(bars: list, calendar: list, expected_last: date) -> list:
    """(reason, sessions) pairs where SPY does not match the exchange sessions it should cover."""
    reasons = []
    have = {date.fromisoformat(b[0]) for b in bars}
    missing = [d for d in calendar if d not in have]
    known = set(calendar)
    extra = sorted(d for d in have if d not in known and d <= expected_last)
    if missing:
        reasons.append(
            (
                f"benchmark SPY has no bar on {len(missing)} session(s): {sc.describe(missing)}",
                missing,
            )
        )
    if extra:
        reasons.append(
            (f"benchmark SPY has bars on non-session dates: {sc.describe(extra)}", extra)
        )
    last = max(have)
    if last < expected_last:
        reasons.append(
            (
                f"benchmark SPY last bar is {last.isoformat()} but the last completed session is "
                f"{expected_last.isoformat()}",
                [expected_last],
            )
        )
    return reasons


def load_fmp(
    args: Any, label: str, series: str, client: Any = None, now: datetime | None = None
) -> Loaded:
    now = now or fb.utc_now()
    log = fb.FetchLog(args.max_requests)
    if client is None:
        client = fb.FMPClient(
            os.environ.get("FMP_API_KEY", ""),
            args.timeout,
            args.retries,
            log,
            min_interval=args.min_interval,
        )
    cache = Path(args.cache_dir) / series
    anchor = fb.resolve_anchor(cache, args.anchor)
    expected_last = sc.expected_last_completed_session(now)
    snapshots, desc, point_in_time, universe_warnings = fmp_universe(args, client, anchor)
    benchmark = fb.fetch_universe_bars(client, ["SPY"], anchor, expected_last, cache, log, 1)
    if benchmark.failed:
        raise fb.FetchError("benchmark_unavailable: " + log.summary()["failures"][0]["reason"])
    spy = benchmark.bars["SPY"]
    fb.commit_anchor(cache, anchor)
    first_session = max(date.fromisoformat(spy[0][0]), anchor)
    calendar = sc.sessions_between(first_session, expected_last)
    wanted = {s for snap in snapshots for s in snap.members.values()}
    fetch = fb.fetch_universe_bars(
        client, sorted(wanted - {"SPY"}), anchor, expected_last, cache, log, args.workers
    )
    if "SPY" in wanted:  # the benchmark is also a member: keep it, do not drop it silently
        fetch = fetch._replace(
            bars={**fetch.bars, "SPY": spy},
            requested=fetch.requested + 1,
            succeeded=fetch.succeeded + 1,
        )
    rows, overlaps = bars_rows_from_fetch(fetch, snapshots)
    out = Loaded("fmp")
    out.calendar = calendar
    out.fetch = {
        **fetch.log,
        "ceiling": expected_last,
        "requested": fetch.requested,
        "succeeded": fetch.succeeded,
        "failed": fetch.failed,
    }
    out.universe = {
        "name": label,
        "kind": "fmp_" + ("point_in_time_snapshots" if point_in_time else "current_constituents"),
        "point_in_time": point_in_time,
        "survivorship_bias": not point_in_time,
        "securities": len({s for snap in snapshots for s in snap.members}),
        "snapshots": len(snapshots),
    }
    out.provenance = {
        "path": "fmp_daily",
        "data_source": "FMP " + fb.PRICE_ENDPOINT + " (split-adjusted, not dividend-adjusted)",
        "calendar_source": "exchange calendar (shared XNYS contract); SPY bars checked against it",
        "universe_method": desc,
        "series_anchor": anchor,
        "retrieved_at": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "completion_policy": "a session is final after its close and 17:00 America/New_York",
        "expected_last_session": expected_last,
        "symbols_requested": fetch.requested,
        "symbols_succeeded": fetch.succeeded,
        "ticker_overlap_dates_dropped": overlaps,
    }
    out.warnings.extend(universe_warnings)
    if not point_in_time:
        out.warnings.append(SURVIVORSHIP)
    out.fetch_incomplete.extend(benchmark_problems(spy, calendar, expected_last))
    rate = fetch.failed / fetch.requested if fetch.requested else 0.0
    if fetch.failed:
        out.warnings.append(
            f"{fetch.failed} of {fetch.requested} symbols failed to download (see fetch.failures)."
        )
    if rate > args.max_fail_rate:
        out.fetch_incomplete.append(
            (
                f"download failure rate {rate:.1%} exceeds the allowed {args.max_fail_rate:.1%} "
                "(applies to every date in this run)",
                None,
            )
        )
    analyse_bars(out, rows, snapshots)
    return out
