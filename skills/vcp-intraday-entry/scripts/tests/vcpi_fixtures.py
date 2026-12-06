"""Synthetic snapshot builder shared by the vcp-intraday-entry tests.

Sessions come from the vendored shared XNYS calendar, so holidays, early closes
and DST are exercised through the same code path the CLI uses.
"""

import copy
from datetime import date, datetime, timedelta, timezone
from functools import cache
from pathlib import Path

import check_vcp_intraday_entry as mod
from _market_calendar import previous_session_before, session_for_date

SCRIPT = Path(mod.__file__).resolve()
REPO_ROOT = Path(__file__).resolve().parents[4]
EXAMPLE = REPO_ROOT / "examples" / "vcp-intraday-entry" / "confirmed.json"
FULL_SESSION = timedelta(hours=6, minutes=30)


@cache
def hours(day):
    """(open, close) in UTC for an XNYS session date."""
    session = session_for_date("XNYS", day)
    assert session is not None, f"{day} is not an XNYS session"
    return (
        session.market_open.astimezone(timezone.utc),
        session.market_close.astimezone(timezone.utc),
    )


@cache
def previous(day):
    return previous_session_before("XNYS", day, max_search_days=14).session_date


def full_sessions_before(day, count=20):
    """The most recent `count` full (6h30m) sessions before `day`, oldest first."""
    found = []
    cursor = previous(day)
    while len(found) < count:
        op, close = hours(cursor)
        if close - op == FULL_SESSION:
            found.append(cursor)
        cursor = previous(cursor)
    return found[::-1]


def bar(start, volume=100, o=99, h=100, lo=98, c=99):
    return dict(start=start.isoformat(), open=o, high=h, low=lo, close=c, volume=volume)


def session_starts(day):
    op, close = hours(day)
    return [op + i * timedelta(minutes=5) for i in range((close - op) // timedelta(minutes=5))]


def packet(day="2025-11-28"):
    """Fresh deep copy of a memoized synthetic snapshot (the build walks the calendar)."""
    return copy.deepcopy(_packet(day))


@cache
def _packet(day):
    session = date.fromisoformat(day)
    open_, close = hours(session)
    prior = full_sessions_before(session)
    rows = [bar(start) for d in prior for start in session_starts(d)]
    rows.append(dict(start=open_.isoformat(), open=99, high=101, low=99, close=100.5, volume=150))
    return (
        dict(
            schema_version="1.0",
            symbol="TEST",
            session=day,
            source="synthetic fixture",
            frozen_at=hours(previous(session))[1].isoformat(),
            as_of=(open_ + timedelta(minutes=5)).isoformat(),
            pivot=100,
            stop=96,
            max_entry=102,
            bars=rows,
        ),
        open_,
        close,
    )


def utc(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc)
