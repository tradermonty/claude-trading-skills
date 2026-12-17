"""Effective history rebasing for as_of evaluation.

Given a most-recent-first history and an optional as_of date, return a
slice such that effective_history[0] is the evaluation session. All
downstream modules consume effective_history without needing to know
as_of_index.
"""

from __future__ import annotations


class AsOfNotFoundError(ValueError):
    """The requested session is absent from this symbol's history."""


def prepare_effective_history(
    history: list[dict],
    as_of: str | None,
    required_min_sessions: int,
) -> tuple[list[dict], dict]:
    """Rebase history so index 0 is the evaluation session.

    Args:
        history: Most-recent-first list of OHLCV dicts (history[0] = latest).
        as_of: ISO date string or None. If None, evaluation session = history[0].
            If given, the date must exist in history.
        required_min_sessions: If the resulting effective_history has fewer rows,
            an "insufficient_lookback" audit flag is appended.

    Returns:
        (effective_history, audit) where audit has:
            - as_of_resolved: str
            - sessions_available: int
            - audit_flags: list[str]

    Raises:
        ValueError: If history is empty or as_of is not found.
    """
    if not history and as_of is None:
        raise ValueError("history is empty; cannot prepare effective_history")

    audit: dict = {"as_of_resolved": None, "sessions_available": 0, "audit_flags": []}

    if as_of is None:
        effective = history
        # A missing date is reported by session validation, not as a KeyError (#921).
        audit["as_of_resolved"] = history[0].get("date")
    else:
        # Match on the session day, the same identity session validation uses (#921),
        # so a same-day row in another date format is not sliced away unchecked.
        idx = next(
            (i for i, row in enumerate(history) if str(row.get("date") or "")[:10] == as_of[:10]),
            None,
        )
        if idx is None:
            raise AsOfNotFoundError(f"as_of {as_of} not found in loaded history")
        effective = history[idx:]
        audit["as_of_resolved"] = as_of

    audit["sessions_available"] = len(effective)
    if len(effective) < required_min_sessions:
        audit["audit_flags"].append("insufficient_lookback")
    return effective, audit
