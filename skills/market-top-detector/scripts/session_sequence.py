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
    try:
        return date.fromisoformat(label)
    except (TypeError, ValueError):
        return None


def normalize_sessions(history: list, max_sessions: int | None = None) -> tuple[list, dict]:
    """Return ``(sessions, report)`` for a newest-first history.

    Scanning stops once ``max_sessions`` distinct rows are kept, so a defect
    far outside the analyzed window does not block the result.
    ``report`` is ``{"dropped_duplicates": [dates], "error": str | None}``.
    """
    sessions: list = []
    dropped: list[str] = []
    previous = None
    previous_label = None
    for bar in history or []:
        if max_sessions is not None and len(sessions) >= max_sessions:
            break
        raw = bar.get("date") if isinstance(bar, Mapping) else None
        label = None if raw is None else str(raw)
        if label is not None and previous_label is not None:
            if label == previous_label:
                if bar == previous:
                    dropped.append(label)
                    continue
                return sessions, _report(
                    dropped,
                    f"Data error: two different bars dated {label}; the session cannot be resolved",
                )
            day, previous_day = _iso_day(label), _iso_day(previous_label)
            if day is not None and previous_day is not None and day > previous_day:
                return sessions, _report(
                    dropped,
                    f"Data error: bar dated {label} follows {previous_label} (out of order)",
                )
        if label is not None:
            previous_label = label
        previous = bar
        sessions.append(bar)
    return sessions, _report(dropped, None)


def _report(dropped: list[str], error: str | None) -> dict:
    return {"dropped_duplicates": dropped, "error": error}
