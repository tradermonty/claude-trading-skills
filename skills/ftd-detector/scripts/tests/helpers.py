"""Importable test helpers for FTD Detector tests"""

from datetime import date, timedelta
from datetime import date as session_date

_next_session = 0


def make_bar(close, volume=1_000_000, date=None, open_=None, high=None, low=None):
    """Create a bar, mapping legacy descriptive labels to real session dates."""
    global _next_session
    if date in ("day-000", "day-00", "pre-ftd"):
        _next_session = 0
    if date is None or not (len(date) == 10 and date[4:5] == "-" and date[:4].isdigit()):
        date = (session_date(2020, 1, 1) + timedelta(days=_next_session)).isoformat()
        _next_session += 1
    if open_ is None:
        open_ = close
    if high is None:
        # Default close sits in the lower half of the range (0.4545), so a plain
        # synthetic bar is never an upper-half Day 1 by accident.
        high = close * 1.006
    if low is None:
        low = close * 0.995
    return {
        "date": date,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    }


def make_correction_history(peak=100.0, decline_pct=5.0, down_days=5, base_volume=1_000_000):
    """
    Build a synthetic chronological history with a clear correction.

    Returns history with: flat lead-in -> peak -> decline -> swing low.
    Total length ~ 20 bars (enough for find_swing_low lookback).
    """
    bars = []
    day = 0

    # 10-day flat lead-in near peak
    for i in range(10):
        price = peak * (0.98 + 0.02 * (i / 10))
        bars.append(make_bar(price, base_volume, date=f"day-{day:03d}"))
        day += 1

    # Peak day
    bars.append(make_bar(peak, base_volume, date=f"day-{day:03d}"))
    day += 1

    # Decline phase: down_days of steady decline to reach target
    low_price = peak * (1 - decline_pct / 100)
    step = (peak - low_price) / down_days
    for i in range(1, down_days + 1):
        price = peak - step * i
        bars.append(make_bar(price, base_volume, date=f"day-{day:03d}"))
        day += 1

    return bars, day


def make_rally_history(
    peak=100.0,
    decline_pct=5.0,
    down_days=5,
    rally_days=10,
    rally_gain_per_day=0.3,
    base_volume=1_000_000,
    ftd_day=None,
    ftd_gain_pct=1.5,
    ftd_volume_mult=1.5,
):
    """
    Build a full correction -> rally history with optional FTD.

    Args:
        ftd_day: If set, inject an FTD-qualifying day at this rally day number.
        ftd_gain_pct: Gain percentage for the FTD day.
        ftd_volume_mult: Volume multiplier for FTD day vs previous day.

    Returns (history, swing_low_idx, day1_idx, ftd_day_idx).
    """
    bars, day = make_correction_history(peak, decline_pct, down_days, base_volume)
    swing_low_idx = len(bars) - 1
    swing_low_price = bars[-1]["close"]

    day1_idx = None
    ftd_day_idx = None
    prev_close = swing_low_price

    for rally_num in range(1, rally_days + 1):
        vol = base_volume

        if ftd_day is not None and rally_num == ftd_day:
            # FTD day: large gain, higher volume than previous day
            gain = ftd_gain_pct / 100
            price = prev_close * (1 + gain)
            vol = int(base_volume * ftd_volume_mult)
            ftd_day_idx = len(bars)
        else:
            price = prev_close * (1 + rally_gain_per_day / 100)

        bars.append(
            make_bar(
                price,
                vol,
                date=f"day-{day:03d}",
                low=price * 0.997,
            )
        )
        if day1_idx is None and price > prev_close:
            day1_idx = len(bars) - 1
        prev_close = price
        day += 1

    return bars, swing_low_idx, day1_idx, ftd_day_idx


def assign_session_dates(bars, start=None):
    """Give chronological bars consecutive weekday ISO dates (mutates and returns)."""
    session = start or date(2024, 3, 4)
    for bar in bars:
        bar["date"] = session.isoformat()
        session += timedelta(days=1)
        while session.weekday() >= 5:
            session += timedelta(days=1)
    return bars


def make_long_ftd_history(lead_in=56, post_days=0, peak=100.0, confirmed=True, ftd_gain_pct=2.1):
    """Chronological dated history: flat lead-in, correction, 8-day rally, optional FTD.

    The lead-in pushes the total past 60 bars, so the oldest bars sit outside the
    state machine's 60-session window but inside the power-trend input.
    Returns (bars, ftd_idx).
    """
    bars, _, _, ftd_idx = make_rally_history(
        peak=peak,
        rally_days=8,
        ftd_day=5 if confirmed else None,
        ftd_gain_pct=ftd_gain_pct,
    )
    bars = [make_bar(peak * 0.98) for _ in range(lead_in)] + bars
    if ftd_idx is not None:
        ftd_idx += lead_in
    last = bars[-1]["close"]
    for _ in range(post_days):
        last *= 1.001
        bars.append(make_bar(last, low=last * 0.997))
    return assign_session_dates(bars), ftd_idx


def align_session_dates(*histories):
    """Give synthetic histories of different lengths a common last session."""
    calendar = assign_session_dates([{} for _ in range(max(map(len, histories)))])
    for bars in histories:
        for bar, session in zip(reversed(bars), reversed(calendar)):
            bar["date"] = session["date"]
