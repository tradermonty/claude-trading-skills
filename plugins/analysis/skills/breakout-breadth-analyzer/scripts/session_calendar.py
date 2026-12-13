#!/usr/bin/env python3
"""Thin adapter over the shared exchange-calendar runtime (``_market_calendar``).

Every session decision in this skill goes through the XNYS calendar of the
repository's shared calendar contract (docs/dev/market-calendar-contract.md);
there are no hand-written holiday rules here. A missing ``pandas-market-calendars``
raises ``CalendarDependencyMissingError``, which the CLI maps to exit status 2.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import _market_calendar as mc

VENUE = "XNYS"
EASTERN = ZoneInfo("America/New_York")
# Daily bars are treated as final one hour after the cash close at the earliest.
COMPLETION_CLOCK = time(17, 0)

CalendarUnavailableError = mc.CalendarUnavailableError
CalendarDependencyMissingError = mc.CalendarDependencyMissingError


def sessions_between(start: date, end: date) -> list[date]:
    """Regular sessions from ``start`` through ``end`` inclusive, in order."""
    if start > end:
        return []
    # The shared module exposes no public list accessor; its schedule helper is the
    # single provider call the public functions are built on.
    _, _, schedule = mc._schedule(VENUE, start, end)
    return [
        label.date() if hasattr(label, "date") else date.fromisoformat(str(label)[:10])
        for label in schedule.index
    ]


def is_session(day: date) -> bool:
    return mc.session_for_date(VENUE, day) is not None


def next_session_after(day: date) -> date:
    return mc.next_session_after(VENUE, day).session_date


def previous_session_before(day: date) -> date:
    return mc.previous_session_before(VENUE, day).session_date


def expected_last_completed_session(now: datetime) -> date:
    """Latest session whose daily bar should be final at ``now``."""
    local = mc.require_aware(now).astimezone(EASTERN)
    today = mc.session_for_date(VENUE, local.date())
    if today is not None:
        cutoff = max(
            today.market_close.astimezone(EASTERN),
            datetime.combine(local.date(), COMPLETION_CLOCK, EASTERN),
        )
        if local >= cutoff:
            return today.session_date
    return previous_session_before(local.date())


def compare_with_exchange(calendar: Sequence[date]) -> tuple[list[date], list[date]]:
    """(missing, extra): exchange sessions absent from ``calendar`` and dates that are not sessions.

    Compared over the calendar's own span, so a calendar may start or end anywhere
    but must not skip or invent a session in between.
    """
    if not calendar:
        return [], []
    expected = sessions_between(calendar[0], calendar[-1])
    have = set(calendar)
    want = set(expected)
    return sorted(want - have), sorted(have - want)


def describe(days: Sequence[date], limit: int = 5) -> str:
    shown = ", ".join(d.isoformat() for d in days[:limit])
    return shown + (f" and {len(days) - limit} more" if len(days) > limit else "")
