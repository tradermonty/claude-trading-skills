"""Breakouts today: did the stock break out on the screening day?

Two triggers, both judged on the newest bar against levels known the day before:

- Early entry: the close clears the high of the shortest tight pause in the prior
  3-10 sessions (range <= 8%, pause volume <= the 50-day average) on volume of at
  least 1.4x the 50-day average, with the close above the 50-day MA.
- Setup-pivot breakout: yesterday's setup-candidate pivot is cleared by the close
  on volume of at least 1.4x the 50-day average.

Validation (2010-2026 Minervini entries, 132 judgeable): the early trigger fired
within one session of 52 entries versus about 9.6 expected on random uptrend days
of the same stocks. It shows that his buys cluster on such days; it does not
measure what happened after the breakout.
"""

from __future__ import annotations

import math

from calculators.setup_candidate_calculator import calculate_setup_candidate

PAUSE_MIN = 3
PAUSE_MAX = 10
PAUSE_RANGE_PCT = 8.0
PAUSE_VOLUME_MAX = 1.0
TRIGGER_VOLUME_MIN = 1.4
MIN_BARS = 51  # today plus the 50 prior sessions the volume average needs
AVG_BARS = 50


def _num(value, positive: bool) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(x) or x < 0 or (positive and x == 0):
        return None
    return x


def _clean(history: list[dict], n: int) -> list[tuple[float, float, float, float]] | None:
    """(high, low, close, volume) for the newest n bars, or None if any value is malformed."""
    out = []
    for b in (history or [])[:n]:
        h, lo, c = (_num(b.get(k), True) for k in ("high", "low", "close"))
        v = _num(b.get("volume"), False)
        if None in (h, lo, c, v):
            return None
        out.append((h, lo, c, v))
    return out if len(out) == n else None


def _empty_early() -> dict:
    return {
        "data_available": False,
        "triggered_today": False,
        "pause_high": None,
        "pause_days": None,
        "pause_volume_ratio": None,
        "trigger_volume_ratio": None,
        "close": None,
    }


def calculate_early_entry(history: list[dict]) -> dict:
    """Early-entry trigger on history[0] (newest-first bars)."""
    bars = _clean(history, MIN_BARS)
    if bars is None:
        return _empty_early()
    avg = sum(v for *_, v in bars[1 : 1 + AVG_BARS]) / AVG_BARS
    out = _empty_early()
    out["data_available"] = True
    if avg <= 0:
        return out
    _, _, c0, v0 = bars[0]
    out["close"] = c0
    out["trigger_volume_ratio"] = round(v0 / avg, 2)
    sma50 = sum(c for _, _, c, _ in bars[:50]) / 50
    # Shortest pause that is both narrow and quiet; if none is quiet, report the shortest
    # narrow one (not triggered) so the level is still visible.
    fallback = None
    for n in range(PAUSE_MIN, PAUSE_MAX + 1):
        seg = bars[1 : 1 + n]
        hi, lo = max(h for h, *_ in seg), min(lo for _, lo, *_ in seg)
        if (hi / lo - 1) * 100 > PAUSE_RANGE_PCT:
            continue
        pause_vol = sum(v for *_, v in seg) / n / avg
        found = {"pause_high": hi, "pause_days": n, "pause_volume_ratio": round(pause_vol, 2)}
        if pause_vol <= PAUSE_VOLUME_MAX:
            out.update(found)
            out["triggered_today"] = c0 > hi and v0 >= TRIGGER_VOLUME_MIN * avg and c0 > sma50
            return out
        fallback = fallback or found
    if fallback:
        out.update(fallback)
    return out


def calculate_breakout_today(history: list[dict]) -> dict:
    """Close above yesterday's setup-candidate pivot on volume (newest-first bars)."""
    out = {"triggered_today": False, "pivot_price": None, "setup_type": None, "volume_ratio": None}
    bars = _clean(history, AVG_BARS + 1)
    if bars is None:
        return out
    avg = sum(v for *_, v in bars[1 : 1 + AVG_BARS]) / AVG_BARS
    sc = calculate_setup_candidate((history or [])[1:261])
    if not sc.get("candidate") or not sc.get("pivot_price") or avg <= 0:
        return out
    pivot = float(sc["pivot_price"])
    _, _, c0, v0 = bars[0]
    out.update(pivot_price=pivot, setup_type=sc.get("setup_type"), volume_ratio=round(v0 / avg, 2))
    out["triggered_today"] = c0 > pivot and v0 >= TRIGGER_VOLUME_MIN * avg
    return out
