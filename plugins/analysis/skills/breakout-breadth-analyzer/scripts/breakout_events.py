#!/usr/bin/env python3
"""Detect 63-session high-update events from daily bars and a universe history.

Standard library only (Parquet input needs the optional pandas + pyarrow).

Detection rule for security ``s`` on calendar position ``i``:
    prev  = max(intraday high over positions i-63 .. i-1), defined only when
            all 63 highs are finite (a gap in the calendar grid is a gap, never
            closed up)
    event = close[i] > prev (strictly) and close[i] > 0
A monthly universe snapshot dated ``t`` applies to signals on trading days
strictly after ``t`` up to and including the next snapshot date. Re-detection of
the same ``security_id`` is suppressed for 20 sessions after the last *adopted*
event (``i - last < 20``), across snapshots. An event needs a next session to
buy on; one without it is not adopted and does not start a cooldown. The buy
price is the open of ``i+1`` (kept even when missing; scoring excludes it later).
"""

from __future__ import annotations

import csv
import math
from bisect import bisect_right
from collections import deque
from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any, NamedTuple

LOOKBACK = 63
COOLDOWN = 20
HORIZON = 5
NAN = float("nan")
ONE_DAY = timedelta(days=1)

BAR_COLUMNS = ("date", "security_id", "symbol", "open", "high", "close")
UNIVERSE_COLUMNS = ("snapshot_date", "security_id", "symbol")
CALENDAR_COLUMNS = ("date",)
EVENT_COLUMNS = ("security", "symbol", "signal", "close", "pivot", "open", "c5")


class DataError(ValueError):
    """Input data is malformed or inconsistent."""


class ConflictError(DataError):
    """Duplicate keys carry contradictory values."""


class DependencyError(RuntimeError):
    """An optional dependency required by the requested input is missing."""


class Event(NamedTuple):
    security: str
    symbol: str
    signal: date
    close: float
    pivot: float
    open: float
    c5: float


# ------------------------------------------------------------------- readers


def parse_date(value: Any) -> date:
    if isinstance(value, date):
        return value if type(value) is date else value.date()
    text = str(value).strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        raise DataError(f"invalid_date: {value!r}") from None


def parse_float(value: Any) -> float:
    """Missing, blank, NaN or unparsable values become NaN (never zero)."""
    if value is None:
        return NAN
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return NAN
    try:
        return float(text)
    except ValueError:
        return NAN


def _require_columns(columns: Iterable[str], required: Sequence[str], label: str) -> None:
    columns = list(columns)
    # Blank names (trailing commas in spreadsheet exports) are never read, so they
    # cannot overwrite anything; a repeated real name would let the last copy win.
    named = [c for c in columns if c]
    duplicated = sorted({c for c in named if named.count(c) > 1})
    if duplicated:
        raise DataError(
            f"{label}: duplicate column name(s) {', '.join(repr(c) for c in duplicated)}"
        )
    missing = [c for c in required if c not in set(columns)]
    if missing:
        raise DataError(f"{label}: missing column(s) {', '.join(missing)}")


def _optional_pandas() -> Any:
    """Return the pandas module, or None when the optional dependency is absent."""
    try:
        import pandas as pd  # optional: only for Parquet input
    except ImportError:
        return None
    return pd


def _read_parquet(path: Path) -> tuple:
    pd = _optional_pandas()
    if pd is None:
        raise DependencyError(
            "Parquet input needs pandas and pyarrow (pip install pandas pyarrow), "
            "or use CSV input, which needs no extra package"
        )
    try:
        frame = pd.read_parquet(path)
    except ImportError:
        raise DependencyError(
            "Parquet input needs a Parquet engine (pip install pyarrow)"
        ) from None
    except (ValueError, TypeError, KeyError) as exc:
        # pyarrow's ArrowInvalid (e.g. exactly repeated column names) is a ValueError.
        raise DataError(f"cannot read Parquet file {path.name}: {exc}") from None
    columns = [str(c).strip() for c in frame.columns]
    frame.columns = columns
    return columns, frame


def read_table(path: Any, required: Sequence[str], label: str) -> list:
    """Read a CSV or Parquet table into a list of dict rows with required columns."""
    path = Path(path)
    suffix = path.suffix.lower()
    try:
        if suffix in (".parquet", ".pq"):
            columns, frame = _read_parquet(path)
            _require_columns(columns, required, label)
            return frame.astype(object).where(frame.notna(), None).to_dict("records")
        with path.open(newline="", encoding="utf-8-sig") as stream:
            reader = csv.DictReader(stream)
            reader.fieldnames = [str(n).strip() for n in (reader.fieldnames or [])]
            _require_columns(reader.fieldnames, required, label)
            return list(reader)
    except OSError as exc:
        raise DataError(f"{label}: cannot read {path.name}: {exc.strerror}") from None


def read_calendar(path: Any) -> list:
    rows = read_table(path, CALENDAR_COLUMNS, "calendar")
    return build_calendar(row["date"] for row in rows)


def build_calendar(values: Iterable[Any]) -> list:
    """Sorted unique session dates; an empty calendar is an error."""
    days = sorted({parse_date(v) for v in values})
    if not days:
        raise DataError("calendar: no dates")
    return days


# ------------------------------------------------------------ bars / universe


class BarBook(NamedTuple):
    """Daily bars by security: sid -> {date: (open, high, close)} plus symbols."""

    bars: dict
    symbols: dict  # sid -> {date: symbol seen on the bar}
    duplicates_collapsed: int


def load_bars(rows: Iterable[dict]) -> BarBook:
    """Index bars by (security_id, date); identical repeats collapse, others raise."""
    bars: dict = {}
    symbols: dict = {}
    collapsed = 0
    for row in rows:
        sid = str(row["security_id"]).strip()
        if not sid:
            raise DataError("bars: empty security_id")
        day = parse_date(row["date"])
        values = (parse_float(row["open"]), parse_float(row["high"]), parse_float(row["close"]))
        per = bars.setdefault(sid, {})
        if day in per:
            if _same_values(per[day], values):
                collapsed += 1
                continue
            raise ConflictError(f"bars: conflicting duplicate for {sid} on {day.isoformat()}")
        per[day] = values
        symbols.setdefault(sid, {})[day] = str(row.get("symbol") or "").strip()
    return BarBook(bars, symbols, collapsed)


def _same_values(left: Sequence[float], right: Sequence[float]) -> bool:
    for a, b in zip(left, right):
        if math.isnan(a) and math.isnan(b):
            continue
        if a != b:
            return False
    return True


class Snapshot(NamedTuple):
    date: date
    members: dict  # sid -> symbol


def load_universe(rows: Iterable[dict]) -> list:
    """Sorted snapshots. Contradictory rows or a shared ticker raise ConflictError."""
    grouped: dict = {}
    for row in rows:
        if "snapshot_date" not in row or "security_id" not in row:
            _require_columns(row.keys(), ("snapshot_date", "security_id"), "universe")
        day = parse_date(row["snapshot_date"])
        sid = str(row["security_id"]).strip()
        symbol = str(row.get("symbol") or "").strip()
        if not sid:
            raise DataError("universe: empty security_id")
        members = grouped.setdefault(day, {})
        if sid in members and members[sid] != symbol:
            raise ConflictError(
                f"universe: {sid} has two symbols in snapshot {day.isoformat()}: "
                f"{members[sid]!r} vs {symbol!r}"
            )
        members[sid] = symbol
    snapshots = []
    for day in sorted(grouped):
        owners: dict = {}
        for sid, symbol in grouped[day].items():
            if symbol and owners.setdefault(symbol, sid) != sid:
                raise ConflictError(
                    f"universe: symbol {symbol} maps to two securities in snapshot {day.isoformat()}"
                )
        snapshots.append(Snapshot(day, grouped[day]))
    if not snapshots:
        raise DataError("universe: no rows")
    return snapshots


# ------------------------------------------------------------------ detection


def prior_high_series(high: Sequence[float], window: int = LOOKBACK) -> list:
    """prev[i] = max(high[i-window:i]) when all those highs are finite, else NaN."""
    out = [NAN] * len(high)
    window_max: deque = deque()  # indexes with strictly decreasing finite highs
    last_invalid = -1
    for i, value in enumerate(high):
        if i >= window and last_invalid < i - window:
            out[i] = high[window_max[0]]
        if math.isfinite(value) and value > 0:
            while window_max and high[window_max[-1]] <= value:
                window_max.pop()
            window_max.append(i)
        else:
            last_invalid = i
            window_max.clear()
        while window_max and window_max[0] <= i - window:
            window_max.popleft()
    return out


def _grid(per_date: dict, index_of: dict, size: int) -> tuple:
    """Calendar-aligned open/high/close lists; bars off the calendar are counted."""
    opens, highs, closes = [NAN] * size, [NAN] * size, [NAN] * size
    off_calendar = 0
    for day, (o, h, c) in per_date.items():
        pos = index_of.get(day)
        if pos is None:
            off_calendar += 1
            continue
        opens[pos], highs[pos], closes[pos] = o, h, c
    for pos in range(size):
        if not math.isfinite(closes[pos]):
            highs[pos] = NAN  # high set to NaN where close is not finite
    return opens, highs, closes, off_calendar


class SecurityGrid(NamedTuple):
    sid: str
    open: list
    close: list
    prev: list
    signal_positions: list
    off_calendar: int
    last_bar_position: int | None


def build_security_grid(sid: str, per_date: dict, index_of: dict, size: int) -> SecurityGrid:
    opens, highs, closes, off = _grid(per_date, index_of, size)
    prev = prior_high_series(highs)
    positions = [
        i
        for i in range(size)
        if math.isfinite(prev[i])
        and math.isfinite(closes[i])
        and closes[i] > 0
        and closes[i] > prev[i]
    ]
    present = [index_of[d] for d in per_date if d in index_of]
    return SecurityGrid(sid, opens, closes, prev, positions, off, max(present) if present else None)


class DetectionState(NamedTuple):
    """Resumable state for append-only bar updates.

    ``last_adopted`` is the last adopted signal date per security id (the cooldown
    clock). ``processed`` is, per security, the last signal day that was fully
    decided: the earlier of its last available bar and the session before the
    calendar end. A security whose bars lag the calendar is therefore resumed from
    its own last bar, never from the calendar end.
    """

    last_adopted: dict  # sid -> date
    processed: dict  # sid -> date


class DetectionResult(NamedTuple):
    events: list
    state: DetectionState
    stats: dict


def _periods(snapshots: Sequence[Snapshot], calendar: Sequence[date]) -> list:
    """(start, end_exclusive, members) signal-position ranges per snapshot."""
    out = []
    for n, snap in enumerate(snapshots):
        start = bisect_right(calendar, snap.date)
        if n + 1 < len(snapshots):
            end = bisect_right(calendar, snapshots[n + 1].date)
        else:
            end = len(calendar)
        out.append((start, end, snap.members))
    return out


def _symbol_for(sid: str, snapshot_symbol: str, book: BarBook, day: date) -> str:
    return snapshot_symbol or book.symbols.get(sid, {}).get(day, "") or sid


def _resume(state: DetectionState | None, index_of: dict) -> tuple:
    """(last adopted positions, first undecided position per security)."""
    if state is None:
        return {}, {}
    for day in state.processed.values():
        if day not in index_of:
            raise DataError("state: processed date is not on the calendar")
    last = {sid: index_of[d] for sid, d in state.last_adopted.items() if d in index_of}
    first = {sid: index_of[d] + 1 for sid, d in state.processed.items()}
    return last, first


def detect_events(
    book: BarBook,
    snapshots: Sequence[Snapshot],
    calendar: Sequence[date],
    state: DetectionState | None = None,
    horizon: int = HORIZON,
) -> DetectionResult:
    """Detect adopted events. With ``state`` each security resumes after its own cursor."""
    size = len(calendar)
    index_of = {d: i for i, d in enumerate(calendar)}
    last, first_pos = _resume(state, index_of)
    grids: dict = {}
    events: list = []
    stats = {"off_calendar_bars": 0, "signals_without_next_session": 0, "cooldown_skipped": 0}
    for start, end, members in _periods(snapshots, calendar):
        for sid, snap_symbol in members.items():
            if sid not in book.bars:
                continue
            if sid not in grids:
                grids[sid] = build_security_grid(sid, book.bars[sid], index_of, size)
                stats["off_calendar_bars"] += grids[sid].off_calendar
            span = (max(start, first_pos.get(sid, 0)), end)
            _adopt(grids[sid], snap_symbol, span, last, events, stats, book, calendar, horizon)
    events.sort(key=lambda e: (e.signal, e.security))
    processed = {}
    for sid, grid in grids.items():
        if grid.last_bar_position is not None and size >= 2:
            processed[sid] = calendar[min(size - 2, grid.last_bar_position)]
    if state is not None:  # keep cursors of securities without bars this run
        for sid, day in state.processed.items():
            processed.setdefault(sid, day)
    new_last = {sid: calendar[i] for sid, i in last.items()}
    return DetectionResult(events, DetectionState(new_last, processed), stats)


def _adopt(grid, snap_symbol, span, last, events, stats, book, calendar, horizon) -> None:
    size = len(calendar)
    lo = bisect_right(grid.signal_positions, span[0] - 1)
    for i in grid.signal_positions[lo:]:
        if i >= span[1]:
            break
        if i - last.get(grid.sid, -100) < COOLDOWN:
            stats["cooldown_skipped"] += 1
            continue
        if i + 1 >= size:
            stats["signals_without_next_session"] += 1
            continue
        last[grid.sid] = i
        c5 = grid.close[i + horizon] if i + horizon < size else NAN
        symbol = _symbol_for(grid.sid, snap_symbol, book, calendar[i])
        events.append(
            Event(grid.sid, symbol, calendar[i], grid.close[i], grid.prev[i], grid.open[i + 1], c5)
        )


def refresh_prices(events: Sequence[Event], book: BarBook, calendar: Sequence[date]) -> list:
    """Re-read the t+1 open and t+5 close of earlier events once bars have arrived."""
    index_of = {d: i for i, d in enumerate(calendar)}
    out = []
    for event in events:
        pos = index_of[event.signal]
        per = book.bars.get(event.security, {})
        open_, c5 = event.open, event.c5
        if pos + 1 < len(calendar):
            bar = per.get(calendar[pos + 1])
            open_ = bar[0] if bar is not None else NAN
        if pos + HORIZON < len(calendar):
            bar = per.get(calendar[pos + HORIZON])
            c5 = bar[2] if bar is not None else NAN
        out.append(event._replace(open=open_, c5=c5))
    return out


refresh_c5 = refresh_prices  # earlier name


# ------------------------------------------------------------------- coverage


def coverage_by_position(
    book: BarBook, snapshots: Sequence[Snapshot], calendar: Sequence[date]
) -> list:
    """Share of the universe in force that has a finite close on each session."""
    index_of = {d: i for i, d in enumerate(calendar)}
    size = len(calendar)
    have = [0] * size
    expected = [0] * size
    for start, end, members in _periods(snapshots, calendar):
        for pos in range(start, end):
            expected[pos] += len(members)
        for sid in members:
            for day, (_, _, close) in book.bars.get(sid, {}).items():
                pos = index_of.get(day)
                if pos is not None and start <= pos < end and math.isfinite(close) and close > 0:
                    have[pos] += 1
    return [have[i] / expected[i] if expected[i] else None for i in range(size)]


def internal_gap_count(book: BarBook, calendar: Sequence[date]) -> int:
    """Calendar sessions missing between a security's first and last bar."""
    index_of = {d: i for i, d in enumerate(calendar)}
    total = 0
    for per in book.bars.values():
        positions = sorted(index_of[d] for d in per if d in index_of)
        if positions:
            total += (positions[-1] - positions[0] + 1) - len(positions)
    return total


def first_detection_position(
    book: BarBook, snapshots: Sequence[Snapshot], calendar: Sequence[date]
) -> int | None:
    """Earliest position where a signal is possible and the cooldown has warmed up."""
    index_of = {d: i for i, d in enumerate(calendar)}
    firsts = [
        min(index_of[d] for d in per if d in index_of)
        for per in book.bars.values()
        if any(d in index_of for d in per)
    ]
    if not firsts:
        return None
    first_snapshot = bisect_right(calendar, snapshots[0].date)
    return max(min(firsts) + LOOKBACK, first_snapshot) + COOLDOWN


# --------------------------------------------------------------- events csv io


def read_events_csv(path: Any) -> list:
    """Read ``security,symbol,signal,close,pivot,open,c5`` events (extra columns ignored)."""
    rows = read_table(path, EVENT_COLUMNS, "events")
    events: dict = {}
    for row in rows:
        event = Event(
            str(row["security"]).strip(),
            str(row["symbol"]).strip(),
            parse_date(row["signal"]),
            parse_float(row["close"]),
            parse_float(row["pivot"]),
            parse_float(row["open"]),
            parse_float(row["c5"]),
        )
        key = (event.security, event.signal)
        previous = events.get(key)
        if previous is not None:
            if _same_values(previous[3:], event[3:]):
                continue
            raise ConflictError(
                f"events: conflicting duplicate for {event.security} on {event.signal.isoformat()}"
            )
        events[key] = event
    return list(events.values())


def write_events_csv(events: Iterable[Event], path: Any) -> None:
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(EVENT_COLUMNS)
        for e in events:
            writer.writerow(
                [e.security, e.symbol, e.signal.isoformat(), e.close, e.pivot, e.open, e.c5]
            )
