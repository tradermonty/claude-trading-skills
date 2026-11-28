"""Validate session identity before positional FTD calculations (issue #921)."""

from datetime import date, datetime
from zoneinfo import ZoneInfo


def validate_history(history, *, as_of=None):
    """Return chronological unique bars, an audit, and an optional rejection reason.

    Never sort conflicting input or choose between different bars for one session.
    Exact duplicate dictionaries are removed without mutating the caller's input.
    """
    today = as_of or datetime.now(ZoneInfo("America/New_York")).date()
    unique = []
    seen = {}
    audit = {"duplicate_rows_dropped": 0, "duplicate_dates": []}
    for bar in history:
        label = bar.get("date") if isinstance(bar, dict) else None
        try:
            session = date.fromisoformat(label)
            if session.isoformat() != label:
                raise ValueError
        except (TypeError, ValueError):
            return [], audit, f"Invalid session date: {label!r}"
        if session > today:
            return [], audit, f"Future session date: {label}"
        if label in seen:
            if bar != seen[label]:
                return [], audit, f"Conflicting duplicate session date: {label}"
            audit["duplicate_rows_dropped"] += 1
            if label not in audit["duplicate_dates"]:
                audit["duplicate_dates"].append(label)
            continue
        if unique and label <= unique[-1]["date"]:
            return [], audit, f"Non-ascending session date: {label}"
        seen[label] = bar
        unique.append(bar)
    return unique, audit, None
