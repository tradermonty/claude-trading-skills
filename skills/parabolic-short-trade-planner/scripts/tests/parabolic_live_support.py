"""Shared helpers for tests that drive ``screen_parabolic.main`` in live mode offline.

Live mode requires fresh bars and a non-empty earnings calendar, so the clock is
frozen and the dry-run fixture's bars are moved to the session before it.
"""

from __future__ import annotations

from datetime import date, datetime

RUN_DATE = date(2026, 4, 30)  # a Thursday
PREVIOUS_SESSION = date(2026, 4, 29)
# A symbol outside every test universe: enough for a non-empty calendar.
CALENDAR = [{"symbol": "ZZZ", "date": "2026-05-05"}]


def shift_bars(bars: list[dict], latest: date = PREVIOUS_SESSION) -> list[dict]:
    """Copy ``bars`` with every date moved so the newest one is ``latest``."""
    newest = max(date.fromisoformat(bar["date"]) for bar in bars)
    delta = latest - newest
    return [{**bar, "date": (date.fromisoformat(bar["date"]) + delta).isoformat()} for bar in bars]


def frozen_datetime(day: date = RUN_DATE) -> type[datetime]:
    """A ``datetime`` replacement whose ``now()`` is noon on ``day``."""

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(day.year, day.month, day.day, 12, 0, tzinfo=tz)

    return Frozen
