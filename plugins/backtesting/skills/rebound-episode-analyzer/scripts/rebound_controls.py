"""Match earlier non-signal sessions to episode starts without replacement."""

import math
import random
from collections import deque


def _inclusive_limit(value):
    # Subtracting decimal quotes in binary can move a boundary match just
    # above its limit, e.g. a 4% drawdown minus 3% compared with 1%.
    return value + max(5e-16, value * 1e-12)


def _features(bars, last_target, lookback):
    # features[i] uses observations strictly before i, even for a control.
    features = [(None, None)]
    peak = 0.0
    returns = deque(maxlen=lookback)
    for i in range(last_target):
        close = bars[i]["close"]
        peak = max(peak, close)
        if i:
            returns.append(close / bars[i - 1]["close"] - 1)
        volatility = None
        if len(returns) == lookback:
            mean = math.fsum(returns) / lookback
            volatility = math.hypot(*(x - mean for x in returns)) / math.sqrt(lookback - 1)
        features.append(((peak - close) / peak, volatility))
    return features


def _select(features, flags, target, horizon, rules, used, rng):
    drawdown, volatility = features[target]
    if volatility is None:
        return None, None, 0, "insufficient_history"

    dd_limit = rules["drawdown_tolerance"]
    vol_limit = rules["volatility_tolerance"]
    dd_bound, vol_bound = _inclusive_limit(dd_limit), _inclusive_limit(vol_limit)
    eligible = qualifying = 0
    available = []
    # A control's exit close must precede the first signal, even for a long lag.
    for day in range(rules["lookback"] + 1, target - horizon):
        if flags[day]:
            continue
        eligible += 1
        dd, vol = features[day]
        dd_gap, vol_gap = abs(dd - drawdown), abs(vol - volatility)
        if dd_gap > dd_bound or vol_gap > vol_bound:
            continue
        qualifying += 1
        if day not in used:
            available.append((math.hypot(dd_gap / dd_limit, vol_gap / vol_limit), day))

    if not eligible:
        return None, None, 0, "no_eligible_history"
    if not qualifying:
        return None, None, 0, "outside_tolerances"
    if not available:
        return None, None, 0, "controls_exhausted"
    tie_bound = _inclusive_limit(min(available)[0])
    nearest = [pair for pair in available if pair[0] <= tie_bound]
    distance, chosen = rng.choice(nearest) if len(nearest) > 1 else nearest[0]
    return chosen, distance, len(available), None


def match_controls(study, flags, first_indices):
    """Greedily match in chronological order, preserving unmatched observations.

    Calipers and distances use absolute drawdown and daily sample volatility.
    Only ties at the nearest normalized Euclidean distance use the study seed.
    """
    targets = sorted(first_indices)
    if not targets:
        return {}
    bars, rules = study["bars"], study["match"]
    features = _features(bars, targets[-1], rules["lookback"])
    horizon = study["execution_lag"] + study["exit_sessions"]
    rng = random.Random(study["seed"])  # nosec B311
    used = set()
    matches = {}
    for target in targets:
        index, distance, count, reason = _select(features, flags, target, horizon, rules, used, rng)
        if index is not None:
            used.add(index)
        matches[target] = {
            "index": index,
            "date": bars[index]["date"] if index is not None else None,
            "reason": reason,
            "candidate_count": count,
            "prior_drawdown": features[target][0],
            "prior_volatility": features[target][1],
            "control_drawdown": features[index][0] if index is not None else None,
            "control_volatility": features[index][1] if index is not None else None,
            "distance": distance,
        }
    return matches
