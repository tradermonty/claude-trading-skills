"""Check that a most-recent-first history is one bar per trading day (issue #921).

Distribution-day detection indexes rows positionally, so a repeated or
out-of-order provider row silently shifts every age, window and count.
``normalize_sessions`` runs on the effective history before any detection:

- An exact duplicate of the adjacent row (same date, same values) is dropped,
  keeping the first occurrence; its date is recorded in ``dropped_duplicates``.
- A same-date row with different values cannot be resolved: ``error`` names it.
- A row dated later than the row before it (out of order for newest-first
  data) sets ``error``.
- An invalid date, or a date after today in America/New_York, sets ``error``.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from zoneinfo import ZoneInfo


class SessionSequenceError(ValueError):
    """The history is not one bar per trading day and cannot be repaired."""


def _iso_day(label):
    # Accept a time suffix ("2026-11-20 00:00:00") like _market_calendar does.
    try:
        day = date.fromisoformat(label[:10])
        return day if day.isoformat() == label[:10] else None
    except (TypeError, ValueError):
        return None


def _values(bar):
    return {key: value for key, value in bar.items() if key != "date"}


def normalize_sessions(history: list, today: date | None = None) -> tuple[list, dict]:
    """Return ``(sessions, report)`` for a newest-first history.

    ``report`` is ``{"dropped_duplicates": [dates], "error": str | None}``.
    When ``error`` is set the history is unusable and the caller must report
    the symbol as unavailable instead of analyzing it.
    """
    cutoff = today if today is not None else datetime.now(ZoneInfo("America/New_York")).date()
    sessions: list = []
    dropped: list[str] = []
    previous = None
    previous_date = None
    previous_label = None
    for bar in history or []:
        raw = bar.get("date") if isinstance(bar, Mapping) else None
        label = None if raw is None else str(raw)
        day = _iso_day(label)
        if day is None:
            return sessions, _report(dropped, f"Data error: invalid session date {label!r}")
        if day > cutoff:
            return sessions, _report(
                dropped, f"Data error: bar dated {label} is after today ({cutoff.isoformat()})"
            )
        if previous_date is not None:
            if day == previous_date:
                # Same values with a differently formatted label is still a duplicate.
                if _values(bar) == _values(previous):
                    dropped.append(label)
                    continue
                return sessions, _report(
                    dropped,
                    f"Data error: two different bars dated {label}; the session cannot be resolved",
                )
            if day > previous_date:
                return sessions, _report(
                    dropped,
                    f"Data error: bar dated {label} follows {previous_label} (out of order)",
                )
        previous_date = day
        previous_label = label
        previous = bar
        sessions.append(bar)
    return sessions, _report(dropped, None)


def _report(dropped: list[str], error: str | None) -> dict:
    return {"dropped_duplicates": dropped, "error": error}
