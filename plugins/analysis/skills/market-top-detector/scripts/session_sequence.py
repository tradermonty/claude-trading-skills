"""Check that a most-recent-first index history is one bar per trading day (issue #921).

The distribution-day count indexes rows positionally, so a repeated or
out-of-order provider row silently shifts the 25-session window.
``normalize_sessions`` runs before counting:

- An exact duplicate of the adjacent row (same date, same values) is dropped,
  keeping the first occurrence; its date is recorded in ``dropped_duplicates``.
- A same-date row with different values cannot be resolved: ``error`` names it.
- A row dated later than the row before it (out of order for newest-first
  data) sets ``error``.

Invalid and future-dated rows are removed earlier, at the CLI boundary
(``_history_on_or_before``), so rows with non-ISO labels are not judged here;
ordering is only compared when both dates are ISO dates.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date


def _iso_day(label):
    # Like the CLI boundary, read the session day from the first ten characters,
    # so "2026-11-20" and "2026-11-20 00:00:00" are the same session.
    try:
        return date.fromisoformat(label[:10])
    except (TypeError, ValueError):
        return None


def _session_key(label):
    """Calendar day when the label is ISO, else the raw label (test dummies)."""
    day = _iso_day(label)
    return day if day is not None else label


def _values(bar):
    return {key: value for key, value in bar.items() if key != "date"}


def normalize_sessions(history: list, max_sessions: int | None = None) -> tuple[list, dict]:
    """Return ``(sessions, report)`` for a newest-first history.

    Scanning stops once ``max_sessions`` distinct rows are kept, so a defect
    far outside the analyzed window does not block the result. Rows that repeat
    the last kept session are still checked, because that session is the
    comparison baseline for the last counted day.
    ``report`` is ``{"dropped_duplicates": [dates], "error": str | None}``.
    """
    sessions: list = []
    dropped: list[str] = []
    previous = None
    previous_label = None
    previous_key = None
    for bar in history or []:
        raw = bar.get("date") if isinstance(bar, Mapping) else None
        label = None if raw is None else str(raw)
        key = None if label is None else _session_key(label)
        # The first row past a full window is still checked (duplicate, conflict,
        # order) because the window's oldest row is a comparison baseline.
        if key is not None and previous_key is not None:
            if key == previous_key:
                if isinstance(previous, Mapping) and _values(bar) == _values(previous):
                    dropped.append(label)
                    continue
                return sessions, _report(
                    dropped,
                    f"Data error: two different bars dated {label}; the session cannot be resolved",
                )
            if isinstance(key, date) and isinstance(previous_key, date) and key > previous_key:
                return sessions, _report(
                    dropped,
                    f"Data error: bar dated {label} follows {previous_label} (out of order)",
                )
        if max_sessions is not None and len(sessions) >= max_sessions:
            break
        if key is not None:
            previous_label, previous_key = label, key
        previous = bar
        sessions.append(bar)
    return sessions, _report(dropped, None)


def _report(dropped: list[str], error: str | None) -> dict:
    return {"dropped_duplicates": dropped, "error": error}
