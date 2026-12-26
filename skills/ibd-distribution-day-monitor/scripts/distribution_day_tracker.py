"""IBD-style Distribution Day detection, enrichment, and counting.

All input histories must be most-recent-first (history[0] = evaluation session).
DD at history[k] has age_sessions = k. expired = age > expiration_sessions.

5% invalidation contract (C2):
- Display: high_since = max(high in history[0 : k+1]), DD day high INCLUDED.
- Invalidation: scan history[0 : k] within expiration window only,
  using rule.invalidation_price_source ("high" or "close"). DD day EXCLUDED.
- Today DD (k=0) -> no post-DD sessions -> invalidated = False, but
  high_since = DD day's intraday high (not None).
"""

from __future__ import annotations

import math

from _market_calendar import (
    CalendarUnavailableError,
    _schedule,
    parse_session_date,
    previous_full_session_index,
)
from models import DDRecord, DistributionDayRule

EPSILON = 1e-12
D25_PRIOR_SESSIONS = 50
STALLING_TOLERANCE = 1e-9  # boundary tolerance on the max-gain comparison


def detect_distribution_days(
    effective_history: list[dict],
    rule: DistributionDayRule,
) -> tuple[list[DDRecord], list[dict]]:
    """Detect raw Distribution Days (no enrichment).

    Returns (records, skipped_sessions). Records have only detection-time fields.
    """
    records: list[DDRecord] = []
    skipped: list[dict] = []
    session_dates = [row.get("date") for row in effective_history]

    for i in range(len(effective_history) - 1):
        today = effective_history[i]
        yesterday = effective_history[i + 1]
        if not _has_valid_detection_pair(today, yesterday):
            skipped.append({"date": today.get("date"), "reason": "missing_or_invalid_close_volume"})
            continue

        reference_idx, reference_basis = previous_full_session_index(
            "XNYS", session_dates, i, order="most_recent_first"
        )
        if reference_idx is None:
            skipped.append({"date": today.get("date"), "reason": "volume_reference_unavailable"})
            continue
        reference = effective_history[reference_idx]
        if not _has_valid_volume(reference):
            skipped.append({"date": today.get("date"), "reason": "missing_or_invalid_close_volume"})
            continue

        pct_change = today["close"] / yesterday["close"] - 1
        volume_up = today["volume"] > reference["volume"]
        kind = None
        if pct_change <= rule.min_decline_pct + EPSILON and volume_up:
            kind = "distribution"
        elif rule.stalling_dd and volume_up and _is_stalling(today, pct_change, rule):
            kind = "stalling"
        if kind is not None:
            volume_change_pct = today["volume"] / reference["volume"] - 1
            records.append(
                DDRecord(
                    date=today["date"],
                    dd_index=i,
                    age_sessions=i,
                    close=today["close"],
                    pct_change=pct_change,
                    volume=today["volume"],
                    prev_volume=reference["volume"],
                    volume_change_pct=volume_change_pct,
                    volume_reference=(
                        reference_basis if reference_basis == "previous_full_session" else None
                    ),
                    volume_reference_date=(
                        reference.get("date")
                        if reference_basis == "previous_full_session"
                        else None
                    ),
                    kind=kind,
                )
            )
    return records, skipped


def _positive_number(value: object) -> bool:
    """Require a finite positive JSON number, excluding booleans and numeric strings."""
    if type(value) not in (int, float):
        return False
    try:
        return value > 0 and math.isfinite(value)
    except OverflowError:
        return False


def _is_stalling(today: dict, pct_change: float, rule: DistributionDayRule) -> bool:
    """A day that is not a normal DD: no decline beyond the DD threshold, a gain of at most
    stalling_max_gain_pct, and (optionally) a close in the lower half of a valid range.
    The caller has already checked that volume is strictly above the previous session."""
    if pct_change <= rule.min_decline_pct + EPSILON:
        return False
    if pct_change > rule.stalling_max_gain_pct / 100 + STALLING_TOLERANCE:
        return False
    if not rule.stalling_require_lower_half:
        return True
    high, low, close = today.get("high"), today.get("low"), today["close"]
    if not (
        _positive_number(low) and _positive_number(high) and low <= close <= high and low < high
    ):
        return False
    return (close - low) / (high - low) < 0.5


def enrich_records(
    records: list[DDRecord],
    effective_history: list[dict],
    rule: DistributionDayRule,
) -> list[DDRecord]:
    """Fill display, invalidation, expiration, and status fields on each record."""
    for r in records:
        k = r.dd_index

        # --- Display: high_since includes DD day (history[0 : k+1]) ---
        sessions_on_or_after_dd = effective_history[0 : k + 1]
        valid_highs = [
            row["high"] for row in sessions_on_or_after_dd if _positive_number(row.get("high"))
        ]
        r.high_since = max(valid_highs) if valid_highs else r.close

        # --- Invalidation: scan history[0 : k] within expiration window ---
        threshold = r.close * (1 + rule.invalidation_gain_pct)
        r.invalidation_price = threshold if math.isfinite(threshold) else None
        ev = _find_invalidation_event(effective_history, k, r.close, rule)
        r.invalidation_date = ev["date"] if ev else None
        r.invalidation_trigger_price = ev["trigger_price"] if ev else None
        r.invalidation_trigger_source = ev["trigger_source"] if ev else None

        # --- Status priority: invalidated > expired > active ---
        if ev is not None:
            r.status = "invalidated"
            r.removal_reason = "invalidated_5pct_gain"
        elif r.age_sessions > rule.expiration_sessions:
            r.status = "expired"
            r.removal_reason = "expired_25_sessions"
        else:
            r.status = "active"
            r.removal_reason = None

        r.expires_in_sessions = max(rule.expiration_sessions - r.age_sessions, 0)
    return records


def count_active_in_window(
    records: list[DDRecord],
    max_age_sessions: int,
) -> int:
    """Count active records within elapsed-session window (age <= max_age_sessions).

    Note: 'within N elapsed sessions' (age 0..N inclusive). NOT '直近 N 取引日'
    (which would be age 0..N-1).
    """
    return sum(1 for r in records if r.status == "active" and r.age_sessions <= max_age_sessions)


def _complete_d25_history(history: list[dict], rule: DistributionDayRule) -> bool:
    """Check all 26-bar windows and the oldest detection's volume reference."""
    oldest = D25_PRIOR_SESSIONS + 25
    if len(history) < oldest + 2:
        return False
    days = [parse_session_date(row["date"]) for row in history]
    try:
        reference, _ = previous_full_session_index("XNYS", days, oldest)
        if reference is None:
            return False
        # Match the whole sequence. A holiday placeholder can mask a missing
        # session even when the number of rows appears correct.
        _, _, schedule = _schedule("XNYS", days[reference], days[0])
    except CalendarUnavailableError:
        return False
    if days[: reference + 1] != list(schedule.index.date[::-1]):
        return False
    for i, row in enumerate(history[: reference + 1]):
        if not _has_valid_volume(row):
            return False
        if i <= oldest and not _has_valid_detection_pair(row, history[i + 1]):
            return False
        if i < oldest and rule.invalidation_price_source == "high":
            high = row.get("high")
            if type(high) not in (int, float) or not row["close"] <= high < math.inf:
                return False
    return True


def d25_percentile(
    current: int, history: list[dict], records: list[DDRecord], rule: DistributionDayRule
) -> dict | None:
    """Midrank against the same symbol's previous 50 complete d25 counts."""
    if not _complete_d25_history(history, rule):
        return None
    # Today's active list loses DDs that were active on a comparison date.
    # Use all detections and apply their first invalidation only from that day.
    days = [str(row["date"])[:10] for row in history[: D25_PRIOR_SESSIONS + 1]]
    relevant = [r for r in records if r.dd_index <= D25_PRIOR_SESSIONS + 25]
    if any(r.invalidation_price is None for r in relevant):
        return None
    max_age = min(rule.expiration_sessions, 25)
    counts = [
        sum(
            1
            for r in relevant
            if 0 <= r.dd_index - i <= max_age
            and (r.invalidation_date is None or str(r.invalidation_date)[:10] > day)
        )
        for i, day in enumerate(days[1:], start=1)
    ]
    below = sum(count < current for count in counts)
    return {
        "value": 100 * (below + 0.5 * counts.count(current)) / len(counts),
        "sample_size": len(counts),
        "tie_method": "midrank",
        "first_date": days[-1],
        "last_date": days[1],
    }


def _has_valid_detection_pair(today: dict, yesterday: dict) -> bool:
    """For DD detection: requires close, volume only (high not needed)."""
    for row in (today, yesterday):
        for key in ("close", "volume"):
            v = row.get(key)
            if not _positive_number(v):
                return False
    return math.isfinite(today["close"] / yesterday["close"] - 1)


def _has_valid_volume(row: dict) -> bool:
    """A volume reference must be a positive finite number."""
    return _positive_number(row.get("volume"))


def _find_invalidation_event(
    effective_history: list[dict],
    dd_index: int,
    dd_close: float,
    rule: DistributionDayRule,
) -> dict | None:
    """Find the first chronological post-DD session where price crosses 5% threshold.

    Constraints:
    - Scans only post-DD sessions (effective_history[0 : dd_index]).
    - Restricts to expiration_sessions window: event_index >= dd_index - expiration.
    - Iterates oldest-first (chronological) to return the FIRST crossing.
    - Skips rows where row[source] is missing, None, or <= 0.
    - Today DD (dd_index <= 0) -> no scan, returns None.
    """
    if dd_index <= 0:
        return None

    source = rule.invalidation_price_source
    if source not in {"high", "close"}:
        raise ValueError(f"Unsupported invalidation_price_source: {source}")

    threshold = dd_close * (1 + rule.invalidation_gain_pct)
    if not math.isfinite(threshold):
        return None
    min_event_index = max(dd_index - rule.expiration_sessions, 0)

    # Most-recent-first: index dd_index-1 is newest post-DD, min_event_index is oldest in scan.
    # Chronological order = oldest -> newest = min_event_index -> dd_index-1.
    for event_index in range(dd_index - 1, min_event_index - 1, -1):
        row = effective_history[event_index]
        trigger_value = row.get(source)
        if not _positive_number(trigger_value):
            continue
        if trigger_value >= threshold:
            return {
                "date": row["date"],
                "trigger_price": trigger_value,
                "trigger_source": source,
                "elapsed_sessions_since_dd": dd_index - event_index,
            }
    return None
