"""Read one immutable daily vintage and align observations to an explicit session grid."""

from __future__ import annotations

import csv
import io
import math
import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sig_common import canonical_hash, parse_json, read_local, require
from sig_quality import check_quality

_MAX_SESSIONS = 100_000
_MAX_CELLS = 200_000
_BASIS = ("raw", "split_adjusted", "split_and_dividend_adjusted")
_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,95}")
_STAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]{3}(?:[0-9]{3})?)?(?:Z|[+-][0-9]{2}:[0-5][0-9])"
)
_OHLCV = ("open", "high", "low", "close", "volume")


@dataclass
class Panel:
    calendar: str
    price_basis: str
    source_revision: str
    digest: str
    sessions: list[dict]
    instruments: list[str]
    bars: dict[str, list[dict | None]]
    members: dict[str, list[bool]]
    coverage: dict


def _records(raw, role, columns):
    """Reject duplicate headers and ragged rows before building any dictionaries."""
    path = "panel." + role
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, [])
        require(sorted(header) == sorted(columns), f"{path}: expected columns {', '.join(columns)}")
        for row in reader:
            field = f"{path}[{reader.line_num}]"
            require(len(row) == len(header), f"{field}: wrong column count")
            yield field, dict(zip(header, row))
    except (UnicodeError, csv.Error) as exc:
        raise ValueError(f"{path}: invalid UTF-8 CSV") from exc


def _name(value, field):
    require(isinstance(value, str) and _NAME.fullmatch(value), f"{field}: invalid identifier")
    return value


def _day(text, field):
    try:
        if date.fromisoformat(text).isoformat() == text:
            return text
    except ValueError:
        pass
    raise ValueError(f"{field}: expected YYYY-MM-DD")


def _timestamp(text, field):
    require(_STAMP.fullmatch(text), f"{field}: expected ISO timestamp with explicit offset")
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field}: invalid date or time") from exc


def _grid_time(text, field, zone, day):
    # Compare fixed-offset timestamps, even when clocks repeat a local hour.
    value = _timestamp(text, field)
    try:
        local = value.astimezone(zone)
    except OverflowError as exc:
        raise ValueError(f"{field}: invalid local time") from exc
    require(
        text.endswith("Z") or local.utcoffset() == value.utcoffset(),
        f"{field}: wrong timezone offset",
    )
    require(day == local.date().isoformat(), f"{field}: local session date mismatch")
    return value


def _sessions(raw, zone):
    grid = []
    previous = None
    for field, row in _records(raw, "sessions", ["date", "observed_at", "decision_at"]):
        day = _day(row["date"], field + ".date")
        end = _grid_time(row["observed_at"], field + ".observed_at", zone, day)
        cutoff = _grid_time(row["decision_at"], field + ".decision_at", zone, day)
        require(len(grid) < _MAX_SESSIONS, f"panel.sessions: exceeds {_MAX_SESSIONS} sessions")
        require(end <= cutoff, f"{field}.decision_at: before observation")
        require(
            previous is None or (grid[-1]["session"] < day and previous < end),
            f"{field}.date: sessions must increase strictly",
        )
        grid.append(
            {"session": day, "observed_at": row["observed_at"], "decision_at": row["decision_at"]}
        )
        previous = cutoff
    require(grid, "panel.sessions: empty calendar")
    return grid


def _number(text, field, volume):
    try:
        if text.isascii() and "_" not in text and 0 < len(text) <= 64:
            value = float(text)
            # A tiny decimal that underflows in binary must not become an observed zero.
            if math.isfinite(value) and (
                value > 0 or (volume and value == 0 and Decimal(text).is_zero())
            ):
                return value
    except (ValueError, InvalidOperation):
        pass
    raise ValueError(f"{field}: expected a finite positive value in range or zero volume")


def _bar(row, field, spec, session):
    for key in ("price_basis", "source_revision"):
        require(row[key] == spec[key], f"{field}.{key}: does not match panel.{key}")
    observed = _timestamp(row["observed_at"], field + ".observed_at")
    available = _timestamp(row["available_at"], field + ".available_at")
    grid_end = _timestamp(session["observed_at"], "panel.sessions.observed_at")
    require(observed == grid_end, f"{field}.observed_at: does not match scheduled observation")
    require(available >= observed, f"{field}.available_at: before observation")
    bar = {k: _number(row[k], field + "." + k, k == "volume") for k in _OHLCV}
    require(
        bar["low"] <= bar["open"] <= bar["high"] and bar["low"] <= bar["close"] <= bar["high"],
        f"{field}: OHLC prices are inconsistent",
    )
    return {
        **bar,
        "observed_at": row["observed_at"],
        "available_at": row["available_at"],
        "available_dt": available,
    }


def _observations(raw, grid, spec):
    index = {s["session"]: i for i, s in enumerate(grid)}
    columns = [
        "date",
        "security_id",
        *_OHLCV,
        "observed_at",
        "available_at",
        "price_basis",
        "source_revision",
    ]
    bars, last = {}, {}
    for field, row in _records(raw, "observations", columns):
        sid = _name(row["security_id"], field + ".security_id")
        i = index.get(row["date"])
        require(i is not None, f"{field}.date: outside the session grid")
        if sid not in bars:
            require(
                (len(bars) + 1) * len(grid) <= _MAX_CELLS,
                f"panel: exceeds {_MAX_CELLS} date-instrument cells",
            )
            bars[sid] = [None] * len(grid)
        require(bars[sid][i] is None, f"{field}: duplicate security_id and date")
        require(i > last.get(sid, -1), f"{field}.date: instrument dates must increase")
        last[sid] = i
        bars[sid][i] = _bar(row, field, spec, grid[i])
    require(bars, "panel.observations: at least one observation required")
    return bars


def _membership(raw, grid, bars):
    days = [s["session"] for s in grid]
    members = {sid: [False] * len(grid) for sid in bars}
    rows = _records(raw, "membership", ["security_id", "start_date", "end_date", "industry"])
    intervals = []
    for field, row in rows:
        sid = _name(row["security_id"], field + ".security_id")
        start = _day(row["start_date"], field + ".start_date")
        end = _day(row["end_date"], field + ".end_date") if row["end_date"] else "9999-12-31"
        require(start <= end, f"{field}.end_date: inverted interval")
        require(row["industry"].strip(), f"{field}.industry: required")
        require(len(intervals) < _MAX_CELLS, f"panel.membership: exceeds {_MAX_CELLS} intervals")
        intervals.append((sid, start, end, field))
    previous = {}
    for sid, start, end, field in sorted(intervals):
        require(previous.get(sid, "") < start, f"{field}.start_date: overlapping membership")
        previous[sid] = end
        a, b = bisect_left(days, start), bisect_right(days, end)
        if a < b:
            require(sid in bars, f"{field}.security_id: member without any observations")
            members[sid][a:b] = [True] * (b - a)
    require(
        all(any(flags) for flags in members.values()),
        "panel.membership: no active interval for observed ID",
    )
    return members


def _validate(spec, clock):
    fields = {"scope", "calendar", "price_basis", "source_revision", "sessions", "observations"}
    require(isinstance(spec, dict), "panel: expected an object")
    scope = spec.get("scope")
    require(scope in ("single", "independent", "historical_universe"), "panel.scope: invalid scope")
    if scope == "historical_universe":
        fields.update(("membership", "quality_report", "check_hash"))
    for key in sorted(fields):
        require(key in spec, f"panel.{key}: required")
    require(set(spec) == fields, "panel: unexpected field for this scope")
    _name(spec["source_revision"], "panel.source_revision")
    _name(spec["calendar"], "panel.calendar")
    require(spec["price_basis"] in _BASIS, "panel.price_basis: unsupported price basis")
    require(
        isinstance(clock, dict) and spec["calendar"] == clock.get("calendar"),
        "panel.calendar: clock mismatch",
    )
    try:
        return ZoneInfo(clock.get("timezone"))
    except (ValueError, TypeError, ZoneInfoNotFoundError) as exc:
        raise ValueError("decision_clock.timezone: IANA timezone unavailable") from exc


def load_panel(root: Path, spec: dict, clock: dict) -> Panel:
    """Validate the declared dataset once. Never derive a calendar from observed rows."""
    zone = _validate(spec, clock)
    grid = _sessions(read_local(root, spec["sessions"], "panel.sessions"), zone)
    bars = _observations(read_local(root, spec["observations"], "panel.observations"), grid, spec)
    scope = spec["scope"]
    coverage = {"scope": scope, "provider_verified": False, "universe_coverage": "unverified"}
    if scope == "historical_universe":
        members = _membership(read_local(root, spec["membership"], "panel.membership"), grid, bars)
        report = parse_json(
            read_local(root, spec["quality_report"], "panel.quality_report"), "panel.quality_report"
        )
        coverage.update(check_quality(report, spec, clock, grid, bars, members))
    else:
        require(
            (len(bars) == 1) == (scope == "single"),
            "panel.scope: single needs one security_id and independent needs multiple",
        )
        members = {sid: [True] * len(grid) for sid in bars}
    # Bind the vintage and data bytes, independent of location or the research rule.
    data = {k: spec[k] for k in ("scope", "calendar", "price_basis", "source_revision")}
    data["timezone"] = clock["timezone"]
    for key in ("sessions", "observations", "membership"):
        if key in spec:
            data[key] = spec[key]["sha256"]
    return Panel(
        spec["calendar"],
        spec["price_basis"],
        spec["source_revision"],
        canonical_hash(data),
        grid,
        sorted(bars),
        bars,
        members,
        coverage,
    )
