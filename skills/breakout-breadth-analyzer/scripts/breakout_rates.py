#!/usr/bin/env python3
"""Point-in-time aggregation of breakout success events into a breadth series.

Pure standard-library code with no I/O. An event is a high-update signal on
trading day ``t``. The hypothetical buy is the open of ``t+1`` and the outcome
is fixed at the close of ``t+horizon`` (default 5, the purchase day being day 1
of the holding period). With one-way costs of ``cost_bps`` on each side the
event is a success when ``close[t+h] * (1 - c) > open[t+1] * (1 + c)``; a tie is
a failure and nothing is rounded before the comparison.

The value published for trading day ``D`` (as of the open) pools every event
whose *finish* day lies in positions ``D-window .. D-1`` of the trading
calendar. Every event counts once; the daily rates are never averaged. Nothing
at or after ``D`` is read, so the value cannot change when later data changes.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from fractions import Fraction
from typing import Any, Callable, NamedTuple

import session_calendar as sc

SERIES_KEY = "s5_20"
DEFAULT_HORIZON = 5
DEFAULT_WINDOW = 20
DEFAULT_COST_BPS = 10.0
DEFAULT_MIN_N = 30
DEFAULT_THRESHOLD = 0.5

STATUS_AT_OR_ABOVE = "AT_OR_ABOVE_50"
STATUS_BELOW = "BELOW_50"
STATUS_INSUFFICIENT = "INSUFFICIENT_DATA"
STATUS_INCOMPLETE = "DATA_INCOMPLETE"


class RateError(ValueError):
    """Raised for inputs that cannot be aggregated unambiguously."""


class SessionDateError(RateError):
    """Raised when a requested date is not a usable trading session."""


class Tallies(NamedTuple):
    """Per finish-position counters over the trading calendar."""

    wins: list
    valid: list
    excluded: list
    signals: list  # events signalled on each calendar position (confirmed or not)
    pending_total: int  # events whose outcome falls beyond the calendar end
    outside_calendar: int  # events whose signal lies after the calendar end
    confirmed_events: int


def series_key(horizon: int = DEFAULT_HORIZON, window: int = DEFAULT_WINDOW) -> str:
    return f"s{horizon}_{window}"


def cost_factors(cost_bps: float) -> tuple:
    """Return (sell_factor, buy_factor), e.g. (0.999, 1.001) for 10 bps."""
    return (10000.0 - cost_bps) / 10000.0, (10000.0 + cost_bps) / 10000.0


def _finite_positive(value: Any) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value) and value > 0


def is_success(open_price: float, final_close: float, cost_bps: float = DEFAULT_COST_BPS) -> bool:
    sell, buy = cost_factors(cost_bps)
    return final_close * sell > open_price * buy


def _as_date(value: Any) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise RateError(f"invalid_date: {value!r}") from None


def calendar_positions(calendar: Sequence[date]) -> dict:
    """Map date -> position; the calendar must be strictly increasing."""
    positions = {}
    previous = None
    for index, day in enumerate(calendar):
        if previous is not None and day <= previous:
            raise RateError("calendar_not_strictly_increasing")
        positions[day] = index
        previous = day
    return positions


def tally_events(
    events: Sequence[Any],
    calendar: Sequence[date],
    horizon: int = DEFAULT_HORIZON,
    cost_bps: float = DEFAULT_COST_BPS,
) -> Tallies:
    """Bucket events by the calendar position on which their outcome is fixed.

    ``events`` need ``signal`` (date or ISO text), ``open`` and ``c5`` (the close
    ``horizon`` sessions after the signal). Events whose finish position is
    beyond the calendar are unconfirmed and are kept out of every count. An event
    with a non-finite or non-positive price is excluded but still counted.
    """
    positions = calendar_positions(calendar)
    size = len(calendar)
    wins = [0] * size
    valid = [0] * size
    excluded = [0] * size
    signals = [0] * size
    pending_total = 0
    outside = 0
    confirmed = 0
    last_day = calendar[-1] if size else None
    for event in events:
        signal = _as_date(event.signal)
        pos = positions.get(signal)
        if pos is None:
            if last_day is not None and signal > last_day:
                outside += 1
                continue
            raise RateError(f"signal_not_a_trading_day: {signal.isoformat()}")
        signals[pos] += 1
        finish = pos + horizon
        if finish >= size:
            pending_total += 1
            continue
        confirmed += 1
        if _finite_positive(event.open) and _finite_positive(event.c5):
            valid[finish] += 1
            if is_success(event.open, event.c5, cost_bps):
                wins[finish] += 1
        else:
            excluded[finish] += 1
    return Tallies(wins, valid, excluded, signals, pending_total, outside, confirmed)


def _window_sums(tallies: Tallies, lo: int, hi: int) -> tuple:
    """Sum wins, valid and excluded over finish positions lo..hi inclusive."""
    lo = max(lo, 0)
    hi = min(hi, len(tallies.wins) - 1)
    if hi < lo:
        return 0, 0, 0
    return (
        sum(tallies.wins[lo : hi + 1]),
        sum(tallies.valid[lo : hi + 1]),
        sum(tallies.excluded[lo : hi + 1]),
    )


def _rate(wins: int, valid: int) -> float | None:
    return wins / valid if valid > 0 else None


def _date_at(position: int, calendar: Sequence[date], extension: date | None) -> date:
    if position < len(calendar):
        return calendar[position]
    if position == len(calendar) and extension is not None:
        return extension
    raise RateError("position_beyond_extended_calendar")


def window_record(
    tallies: Tallies,
    calendar: Sequence[date],
    position: int,
    window: int = DEFAULT_WINDOW,
    extension: date | None = None,
    horizon: int = DEFAULT_HORIZON,
) -> dict:
    """Aggregate for the trading day at ``position`` using finish days D-window..D-1.

    A finish session at index k holds events whose signal is at k - horizon, so a
    window is fully covered only when its first finish session is at least
    ``horizon`` sessions into the calendar.

    ``position == len(calendar)`` is the next session after the data: the
    window is read directly, so nothing is shifted twice.
    """
    if position < 0 or position > len(calendar):
        raise RateError("position_outside_calendar")
    lo, hi = position - window, position - 1
    wins, valid, excluded = _window_sums(tallies, lo, hi)
    prev_lo, prev_hi = position - 2 * window, position - window - 1
    p_wins, p_valid, _ = _window_sums(tallies, prev_lo, prev_hi)
    history_ok = lo - horizon >= 0
    prev_history_ok = prev_lo - horizon >= 0
    rate = _rate(wins, valid)
    previous_rate = _rate(p_wins, p_valid) if prev_history_ok else None
    change = None
    if rate is not None and previous_rate is not None:
        # Exact rational arithmetic: 0.6 - 0.5 must read +10.0 pp, not 9.999999999999998.
        change = float((Fraction(wins, valid) - Fraction(p_wins, p_valid)) * 100)
    return {
        "as_of": _date_at(position, calendar, extension),
        "position": position,
        "window_start": _date_at(lo, calendar, extension) if lo >= 0 else None,
        "window_end": _date_at(hi, calendar, extension) if hi >= 0 else None,
        "wins": wins,
        "losses": valid - wins,
        "n": valid,
        "excluded": excluded,
        "rate": rate,
        "previous_wins": p_wins,
        "previous_n": p_valid,
        "previous_rate": previous_rate,
        "change_pp": change,
        "history_insufficient": not history_ok,
        "previous_history_insufficient": not prev_history_ok,
    }


def unconfirmed_as_of(tallies: Tallies, position: int, horizon: int = DEFAULT_HORIZON) -> int:
    """Events signalled before D whose outcome is still unknown at D's open."""
    lo = max(position - horizon, 0)
    hi = min(position, len(tallies.signals))
    return sum(tallies.signals[lo:hi])


def classify(
    n: int,
    rate: float | None,
    history_insufficient: bool,
    data_incomplete: bool,
    min_n: int = DEFAULT_MIN_N,
    threshold: float = DEFAULT_THRESHOLD,
    simulation_reproduction: bool = False,
) -> tuple:
    """Return (status, research_multiplier).

    Normal output leaves the multiplier null for INSUFFICIENT_DATA and
    DATA_INCOMPLETE. ``simulation_reproduction`` replays the research rule, where
    n < min_n falls back to a neutral rate and a multiplier of 1.0; it never
    rewrites the observed rate and never hides DATA_INCOMPLETE.
    """
    if data_incomplete:
        return STATUS_INCOMPLETE, None
    if history_insufficient or n < min_n or rate is None:
        return STATUS_INSUFFICIENT, (1.0 if simulation_reproduction else None)
    if rate >= threshold:
        return STATUS_AT_OR_ABOVE, 1.0
    return STATUS_BELOW, 0.5


def compute_series(
    events: Sequence[Any],
    calendar: Sequence[date],
    positions: Sequence[int],
    *,
    horizon: int = DEFAULT_HORIZON,
    window: int = DEFAULT_WINDOW,
    cost_bps: float = DEFAULT_COST_BPS,
    min_n: int = DEFAULT_MIN_N,
    extension: date | None = None,
    simulation_reproduction: bool = False,
    assess: Callable[[int], tuple] | None = None,
) -> list:
    """Records (with status, multiplier) for each requested calendar position.

    ``assess(position)`` may return ``(extra_history_insufficient, incomplete_reasons[, previous_short])``
    for data-quality checks that need more than the event list.
    """
    tallies = tally_events(events, calendar, horizon, cost_bps)
    out = []
    for position in positions:
        record = window_record(tallies, calendar, position, window, extension, horizon)
        record["unconfirmed"] = unconfirmed_as_of(tallies, position, horizon)
        verdict = assess(position) if assess else (False, [])
        extra_history, reasons = verdict[0], verdict[1]
        if len(verdict) > 2 and verdict[2]:  # previous pool built before the detection warm-up
            record["previous_history_insufficient"] = True
            record["previous_rate"] = None
            record["change_pp"] = None
        record["history_insufficient"] = record["history_insufficient"] or extra_history
        record["incomplete_reasons"] = list(reasons)
        status, multiplier = classify(
            record["n"],
            record["rate"],
            record["history_insufficient"],
            bool(reasons),
            min_n,
            DEFAULT_THRESHOLD,
            simulation_reproduction,
        )
        record["status"] = status
        record["research_multiplier"] = multiplier
        out.append(record)
    return out


# ---------------------------------------------------------------- session dates


def nearest_sessions(day: date, calendar: Sequence[date]) -> tuple:
    """(previous, next) calendar sessions around ``day``; either may be None."""
    before = [d for d in calendar if d < day]
    after = [d for d in calendar if d > day]
    return (before[-1] if before else None, after[0] if after else None)


def resolve_position(day: date, calendar: Sequence[date]) -> tuple:
    """Return (position, extension_date) for a requested as-of date.

    A date inside the calendar must be one of its sessions. The single exchange
    session after the last data date is allowed (``position == len(calendar)``);
    anything else raises SessionDateError with nearby sessions. Session facts come
    from the shared exchange calendar.
    """
    positions = calendar_positions(calendar)
    if day in positions:
        return positions[day], None
    last = calendar[-1]
    if day > last:
        expected = sc.next_session_after(last)
        if day == expected:
            return len(calendar), expected
        raise SessionDateError(
            f"as_of {day.isoformat()} is beyond the data: data ends {last.isoformat()}, "
            f"the latest usable date is the next session {expected.isoformat()}"
        )
    before, after = nearest_sessions(day, calendar)
    reason = "not a trading session" if not sc.is_session(day) else "missing from the calendar"
    raise SessionDateError(
        f"as_of {day.isoformat()} is {reason}; nearest sessions: "
        f"{before.isoformat() if before else 'none'} / {after.isoformat() if after else 'none'}"
    )
