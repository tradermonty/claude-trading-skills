"""Check that a daily history is one bar per trading day, oldest first (issue #921).

The rally tracker counts rally days by counting rows, so a repeated or
out-of-order row silently shifts the day count and can produce an FTD earlier
than the calendar allows. ``normalize_sessions`` runs before any replay:

- An exact duplicate of the previous row (same date, same values) is dropped,
  and its date is recorded in ``dropped_duplicates``.
- A same-date row with different values cannot be resolved: ``error`` names it.
- A row dated before the previous row (out of order) sets ``error``.
- When ``as_of`` (ISO ``YYYY-MM-DD``) is given, an ISO-dated row after it sets ``error``.

Rows without a ``date`` are kept and not compared; the bar-gap checks handle
malformed rows. Dates are compared as strings, which orders ISO dates correctly.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date


def _date_of(bar: object):
    if not isinstance(bar, Mapping):
        return None
    value = bar.get("date")
    return None if value is None else str(value)


def _iso_day(label: str):
    try:
        return date.fromisoformat(label[:10])
    except ValueError:
        return None


def normalize_sessions(history: list, as_of: str | None = None) -> tuple[list, dict]:
    """Return ``(sessions, report)`` for a chronological (oldest-first) history.

    ``report`` is ``{"dropped_duplicates": [dates], "error": str | None}``. When
    ``error`` is set the history is unusable and the caller must report the index
    as unavailable instead of replaying it.
    """
    as_of_day = _iso_day(as_of) if as_of else None
    sessions: list = []
    dropped: list[str] = []
    previous = None
    previous_date = None
    for bar in history or []:
        label = _date_of(bar)
        if label is not None:
            if as_of_day is not None:
                day = _iso_day(label)
                if day is not None and day > as_of_day:
                    return sessions, _report(
                        dropped, f"Data error: bar dated {label} is after the as-of date {as_of}"
                    )
            if previous_date is not None:
                if label == previous_date:
                    if bar == previous:
                        dropped.append(label)
                        continue
                    return sessions, _report(
                        dropped,
                        f"Data error: two different bars dated {label}; "
                        "the session cannot be resolved",
                    )
                if label < previous_date:
                    return sessions, _report(
                        dropped,
                        f"Data error: bar dated {label} follows {previous_date} (out of order)",
                    )
            previous_date = label
        previous = bar
        sessions.append(bar)
    return sessions, _report(dropped, None)


def _report(dropped: list[str], error: str | None) -> dict:
    return {"dropped_duplicates": dropped, "error": error}


def sequence_note(report: dict) -> str:
    """Human-readable note for dropped duplicates, or "" when none were dropped."""
    dropped = report.get("dropped_duplicates") or []
    if not dropped:
        return ""
    shown = ", ".join(dropped[-5:])
    return f"dropped {len(dropped)} exact duplicate bar(s) (dates: {shown})"
