"""Synthetic calendar, bar and event builders shared by the tests."""

import functools
from datetime import date, timedelta

import breakout_events as be
import session_calendar as sc

NAN = float("nan")


@functools.cache
def _sessions(start, stop):
    return tuple(sc.sessions_between(start, stop))


def weekdays(count, start=date(2024, 1, 1)):
    """``count`` real NYSE sessions from ``start`` (the name is kept for readability)."""
    days = _sessions(start, start + timedelta(days=int(count * 1.6) + 20))
    return list(days[:count])


def bar_rows(sid, symbol, calendar, opens=None, highs=None, closes=None, skip=()):
    """Bars for one security aligned to ``calendar``; ``skip`` positions are absent."""
    n = len(calendar)
    closes = closes if closes is not None else [10.0] * n
    opens = opens if opens is not None else closes
    highs = highs if highs is not None else [max(o, c) for o, c in zip(opens, closes)]
    rows = []
    for i, day in enumerate(calendar):
        if i in skip:
            continue
        rows.append(
            {
                "date": day.isoformat(),
                "security_id": sid,
                "symbol": symbol,
                "open": opens[i],
                "high": highs[i],
                "close": closes[i],
            }
        )
    return rows


def flat_then(n, breakout_at, level=10.0, high_pad=0.0, close_value=11.0):
    """Flat closes/highs at ``level`` with one close above the prior high at ``breakout_at``."""
    closes = [level] * n
    highs = [level + high_pad] * n
    closes[breakout_at] = close_value
    highs[breakout_at] = max(close_value, level)
    return closes, highs


def rising(n, start=10.0, step=1.0):
    closes = [start + step * i for i in range(n)]
    highs = [c + 0.1 for c in closes]
    return closes, highs


def snapshot(day, members):
    return be.Snapshot(day, dict(members))


def detect(rows, snapshots, calendar, state=None):
    return be.detect_events(be.load_bars(rows), snapshots, calendar, state)


class Ev:
    """Minimal event for the aggregation tests."""

    def __init__(self, signal, open_, c5, security="X"):
        self.security = security
        self.symbol = security
        self.signal = signal
        self.open = open_
        self.c5 = c5
        self.close = 0.0
        self.pivot = 0.0
