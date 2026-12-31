"""Point-in-time observations for one validated feature and one aligned instrument."""

from __future__ import annotations

import math
from collections import deque
from datetime import datetime


def _mean(values):
    # On a flat window, rounding the total before dividing can manufacture
    # a strict crossover even though the observed value never changed.
    first = values[0]
    if all(value == first for value in values):
        return first
    try:
        return math.fsum(values) / len(values)
    except OverflowError:
        # The sum of finite prices can overflow even when the mean is representable.
        return math.fsum(x / len(values) for x in values)


def _return(start, end):
    return (end - start) / start


def _measure(feature, window):
    card = feature["card_id"]
    if card == "CLOSE":
        return window[-1]["close"]
    if card == "I-RETURN":
        return _return(window[0]["close"], window[-1]["close"])
    if card == "I-SMA":
        return _mean([bar["close"] for bar in window])
    if card == "I-DONCHIAN":
        if feature["output"] == "prior_high":
            return max(bar["high"] for bar in window)
        return min(bar["low"] for bar in window)
    if card == "I-VOLUME-RATIO":
        baseline = _mean([bar["volume"] for bar in window[:-1]])
        return window[-1]["volume"] / baseline
    if card == "I-RV":
        returns = [_return(a["close"], b["close"]) for a, b in zip(window, window[1:])]
        if not all(math.isfinite(r) for r in returns):
            return math.nan
        mean = _mean(returns)
        # hypot scales the deviations before squaring them.
        std = math.hypot(*(r - mean for r in returns)) / math.sqrt(len(returns) - 1)
        if feature["output"] == "realized_vol_annual":
            std *= math.sqrt(feature["parameters"]["annualization_observations"])
        return std
    raise ValueError("unsupported indicator")


def _rsi(gain, loss):
    if gain == loss:
        return 50.0
    numerator, total = 100.0 * gain, gain + loss
    if math.isfinite(numerator) and math.isfinite(total):
        return numerator / total
    # A finite price change can overflow when scaled to a percentage.
    return 100.0 / (1.0 + loss / gain)


def _wilder_seed(changes):
    gains = [max(d, 0.0) for d in changes]
    losses = [max(-d, 0.0) for d in changes]
    try:
        up, down = math.fsum(gains), math.fsum(losses)
    except OverflowError:
        gain, loss = _mean(gains), _mean(losses)
        return gain, loss, _rsi(gain, loss)
    # The common divisor cancels in the seed ratio. Dividing both totals
    # first can move an exact boundary by one unit in the last place.
    return up / len(changes), down / len(changes), _rsi(up, down)


def _wilder(bars, n):
    """Seed once per contiguous run. Visibility is checked separately over the entire run."""
    start = 0
    for end, bar in enumerate(bars):
        if bar is None:
            start = end + 1
        if end - start < n:
            yield None
            continue
        if end - start == n:
            changes = [bars[i]["close"] - bars[i - 1]["close"] for i in range(start + 1, end + 1)]
            gain, loss, value = _wilder_seed(changes)
        else:
            change = bar["close"] - bars[end - 1]["close"]
            gain = gain * ((n - 1) / n) + max(change, 0.0) / n
            loss = loss * ((n - 1) / n) + max(-change, 0.0) / n
            # Equal decay preserves the ratio exactly. Recomputing it can
            # manufacture a crossing, even though the close did not move.
            if change != 0 or n == 1:
                value = _rsi(gain, loss)
        yield value


def _windows(bars, width, recursive):
    """Yield inclusive source bounds and the latest publication in linear time.

    Publication order can differ from session order. Retain a decreasing queue
    of publication times so even a long Wilder history never needs rescanning.
    """
    latest = deque()
    run_start = 0
    for end, bar in enumerate(bars):
        if bar is None:
            run_start = end + 1
        else:
            while latest and bars[latest[-1]]["available_dt"] <= bar["available_dt"]:
                latest.pop()
            latest.append(end)
        start = end - width + 1
        if recursive:
            start = min(start, run_start)
        while latest and latest[0] < start:
            latest.popleft()
        yield start, end, start < run_start, bars[latest[0]] if latest else None


def _sample(reason, start=None, end=None, latest=None, value=None):
    return {
        "reason": reason,
        "value": value,
        "start": start,
        "end": end,
        "latest_input_available_at": latest["available_at"] if latest else None,
    }


def evaluate_feature(feature, bars, sessions):
    """Measure on session t-lag, using the decision cutoff of session t."""
    card = feature["card_id"]
    n = feature["lookback_bars"]
    shift = feature["lag_bars"] + int(card == "I-DONCHIAN")
    width = n if card in ("CLOSE", "I-SMA", "I-DONCHIAN") else n + 1
    rsi = None
    if card == "I-RSI":
        width += feature["parameters"]["burn_in_bars"]
        rsi = _wilder(bars, n)

    rows = [_sample("WARM_UP") for _ in range(min(shift, len(sessions)))]
    for start, end, missing, latest in _windows(bars, width, rsi is not None):
        t = end + shift
        if t >= len(sessions):
            break
        # A late observation may legitimately enter a later RSI. Gate the
        # full recursive path before exposing any value at this decision.
        value = next(rsi) if rsi is not None else None
        if start < 0:
            rows.append(_sample("WARM_UP"))
            continue
        decision = datetime.fromisoformat(sessions[t]["decision_at"].replace("Z", "+00:00"))
        if missing:
            reason = "MISSING_SESSION"
        elif latest["available_dt"] > decision:
            reason = "LATE_INPUT"
        else:
            try:
                if rsi is None:
                    value = _measure(feature, bars[start : end + 1])
                reason = "OK" if math.isfinite(value) else "NONFINITE_RESULT"
            except ZeroDivisionError:
                reason = "ZERO_DENOMINATOR"
            except OverflowError:
                reason = "NONFINITE_RESULT"
        rows.append(_sample(reason, start, end, latest, value if reason == "OK" else None))
    return rows
