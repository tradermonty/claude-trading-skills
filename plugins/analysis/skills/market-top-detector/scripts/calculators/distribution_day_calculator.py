#!/usr/bin/env python3
"""
Component 1: Distribution Day Count (Weight: 25%)

O'Neil's Distribution Day Rules:
- Distribution Day: Index drops >= 0.2% on higher volume than previous day
- Stalling Day: Volume increases but price gain < 0.1% (half weight)
- Days expire after 25 trading days
- Count the higher of S&P 500 or NASDAQ

Scoring:
  6+ distribution days -> 100 (Critical)
  5 days -> 90
  4 days -> 75  (O'Neil's warning threshold)
  3 days -> 55
  2 days -> 30
  1 day  -> 15
  0 days -> 0
"""

from _price_bars import read_price
from price_bar_utils import gaps, unavailable
from price_bar_utils import price as bar_price
from session_sequence import normalize_sessions


def calculate_distribution_days(sp500_history: list[dict], nasdaq_history: list[dict]) -> dict:
    """
    Calculate distribution day count for S&P 500 and NASDAQ.

    Args:
        sp500_history: List of daily OHLCV dicts (most recent first), at least 30 days
        nasdaq_history: List of daily OHLCV dicts (most recent first), at least 30 days

    Returns:
        Dict with score (0-100), distribution_days, stalling_days, details
    """
    sp500_result = _count_distribution_days(sp500_history, "S&P 500")
    nasdaq_result = _count_distribution_days(nasdaq_history, "NASDAQ")

    bad = {
        name: result["data_gaps"]
        for name, result in (("S&P 500", sp500_result), ("NASDAQ", nasdaq_result))
        if result.get("data_gaps")
    }
    if bad:
        result = calculate_distribution_days([], [])
        for key, values in (("sp500", sp500_result), ("nasdaq", nasdaq_result)):
            valid = not bool(values.get("data_gaps"))
            result[key] = {
                "distribution_days": values["distribution_days"] if valid else None,
                "stalling_days": values["stalling_days"] if valid else None,
                "effective_count": values["distribution_days"] + 0.5 * values["stalling_days"]
                if valid
                else None,
                "details": values["details"],
                "duplicate_dates_dropped": values.get("duplicate_dates_dropped", []),
                "data_available": valid,
            }
        result.update(effective_count=None, raw_score=None, primary_index=None)
        return unavailable(result, bad)

    # Use the higher (worse) effective count
    sp500_effective = sp500_result["distribution_days"] + 0.5 * sp500_result["stalling_days"]
    nasdaq_effective = nasdaq_result["distribution_days"] + 0.5 * nasdaq_result["stalling_days"]

    if sp500_effective >= nasdaq_effective:
        primary = sp500_result
        primary_name = "S&P 500"
    else:
        primary = nasdaq_result
        primary_name = "NASDAQ"

    effective_count = max(sp500_effective, nasdaq_effective)
    raw_score = _score_distribution_days(effective_count)

    # Clustering analysis: check if distribution days are concentrated recently
    primary_details = primary["details"]
    clustering = _calculate_clustering_factor(primary_details)
    clustering_applied = effective_count >= 2 and clustering["factor"] > 0.5
    if clustering_applied:
        score = min(100, round(raw_score * 1.15))
    else:
        score = raw_score

    # Build signal description
    if effective_count >= 5:
        signal = "CRITICAL: Heavy distribution detected"
    elif effective_count >= 4:
        signal = "WARNING: O'Neil's threshold reached"
    elif effective_count >= 3:
        signal = "CAUTION: Moderate distribution"
    elif effective_count >= 1:
        signal = "MINOR: Some distribution present"
    else:
        signal = "CLEAR: No distribution"

    return {
        "score": score,
        "raw_score": raw_score,
        "effective_count": effective_count,
        "signal": signal,
        "clustering": clustering,
        "clustering_applied": clustering_applied,
        "primary_index": primary_name,
        "sp500": {
            "distribution_days": sp500_result["distribution_days"],
            "stalling_days": sp500_result["stalling_days"],
            "effective_count": sp500_effective,
            "details": sp500_result["details"],
            "duplicate_dates_dropped": sp500_result.get("duplicate_dates_dropped", []),
        },
        "nasdaq": {
            "distribution_days": nasdaq_result["distribution_days"],
            "stalling_days": nasdaq_result["stalling_days"],
            "effective_count": nasdaq_effective,
            "details": nasdaq_result["details"],
            "duplicate_dates_dropped": nasdaq_result.get("duplicate_dates_dropped", []),
        },
    }


def _count_distribution_days(history: list[dict], index_name: str) -> dict:
    """Count distribution and stalling days in the last 25 trading days"""
    # One bar per trading day (#921): drop exact duplicates, reject ambiguous sequences.
    history, sequence = normalize_sessions(history, max_sessions=26)
    dropped = sequence["dropped_duplicates"]
    if sequence["error"]:
        return {
            "distribution_days": 0,
            "stalling_days": 0,
            "details": [],
            "data_available": False,
            "data_gaps": sequence["error"],
            "duplicate_dates_dropped": dropped,
        }

    empty = {"distribution_days": 0, "stalling_days": 0, "details": []}
    # A history that was two or more rows before deduplication is still price-checked,
    # so duplicates collapsing to one bad session stay unavailable instead of clear.
    if len(history) < 2 and not dropped:
        return {**empty, "duplicate_dates_dropped": dropped}

    bad = gaps(history[:26], ("close", "volume"), {"close": "adjClose"})
    if bad:
        return {
            **empty,
            "data_available": False,
            "data_gaps": bad,
            "duplicate_dates_dropped": dropped,
        }

    if len(history) < 2:
        return {**empty, "duplicate_dates_dropped": dropped}

    # We need at least 26 days to check 25 days of change
    # history[0] = most recent, history[1] = day before, etc.
    window = min(25, len(history) - 1)  # 25 trading day window

    distribution_days = 0
    stalling_days = 0
    details = []

    for i in range(window):
        today = history[i]
        yesterday = history[i + 1]

        today_close = bar_price(today, "close", "adjClose")
        yesterday_close = bar_price(yesterday, "close", "adjClose")
        today_volume = read_price(today, "volume", allow_zero=True)
        yesterday_volume = read_price(yesterday, "volume", allow_zero=True)

        if yesterday_close == 0 or yesterday_volume == 0:
            continue

        pct_change = (today_close - yesterday_close) / yesterday_close * 100
        volume_increase = today_volume > yesterday_volume

        date = today.get("date", f"day-{i}")

        # Distribution day: price drops >= 0.2% AND volume increases
        if pct_change <= -0.2 and volume_increase:
            distribution_days += 1
            details.append(
                {
                    "date": date,
                    "type": "distribution",
                    "pct_change": round(pct_change, 2),
                    "volume_change": round((today_volume / yesterday_volume - 1) * 100, 1),
                    "window_index": i,
                }
            )

        # Stalling day: volume increases but price gain < 0.1%
        elif volume_increase and 0 <= pct_change < 0.1:
            stalling_days += 1
            details.append(
                {
                    "date": date,
                    "type": "stalling",
                    "pct_change": round(pct_change, 2),
                    "volume_change": round((today_volume / yesterday_volume - 1) * 100, 1),
                    "window_index": i,
                }
            )

    return {
        "distribution_days": distribution_days,
        "stalling_days": stalling_days,
        "details": details,
        "duplicate_dates_dropped": dropped,
    }


def _calculate_clustering_factor(details: list) -> dict:
    """
    Calculate how clustered distribution/stalling events are in recent days.

    Looks at window_index of events: index 0-4 = most recent 5 days.
    Returns factor = recent_count / total_count (0.0-1.0).
    """
    if not details:
        return {"factor": 0.0, "recent_count": 0, "total_count": 0}

    total_count = len(details)
    recent_count = sum(1 for d in details if d.get("window_index", 99) < 5)
    factor = recent_count / total_count if total_count > 0 else 0.0

    return {
        "factor": round(factor, 2),
        "recent_count": recent_count,
        "total_count": total_count,
    }


def _score_distribution_days(effective_count: float) -> int:
    """Convert effective distribution day count to 0-100 score"""
    if effective_count >= 6:
        return 100
    elif effective_count >= 5:
        return 90
    elif effective_count >= 4:
        return 75
    elif effective_count >= 3:
        return 55
    elif effective_count >= 2:
        return 30
    elif effective_count >= 1:
        return 15
    else:
        return 0
