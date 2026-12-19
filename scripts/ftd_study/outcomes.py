"""Outcomes from frozen FTD decisions. Units are percent or percentage points."""

from __future__ import annotations

from collections import Counter, defaultdict
from math import sqrt
from statistics import fmean

HORIZONS = (5, 20, 60)
MIN_CASES = 10
MIN_DISJOINT = 5
RECHECK = 5


def match(rows, start, end):
    """Pair on the same rally day, nearest earlier control without replacement."""
    available = defaultdict(list)
    pairs = []
    for i in range(start, end):
        row = rows[i]
        if row["kind"] == "control":
            available[row["stage"]].append(i)
        elif row["kind"] == "event" and available[row["stage"]]:
            pairs.append((i, available[row["stage"]].pop()))
    return pairs


def outcome(bars, origin, horizon, end, *, rally_low=None, ftd_low=None):
    """Never borrow a bar from another split or fast-forward over missing evidence."""
    if origin + horizon >= end:
        return "right_censored"
    future = bars[origin + 1 : origin + horizon + 1]
    if None in future:
        return "missing_forward_bar"
    base = peak = bars[origin]["close"]
    worst = 0.0
    for bar in future:
        peak = max(peak, bar["close"])
        worst = min(worst, bar["close"] / peak - 1)
    result = {
        "return_pct": 100 * (future[-1]["close"] / base - 1),
        "positive_pct": 100 * int(future[-1]["close"] > base),
        "drawdown_pct": 100 * worst,
    }
    # As in assess_lifecycle, count a warning on the failure session but
    # stop the event clock there. Return and drawdown use the full window.
    breached = warned = False
    for bar in future:
        if ftd_low is not None and bar["close"] < ftd_low:
            warned = True
        if rally_low is not None and bar["low"] < rally_low:
            breached = True
            break
    if rally_low is not None:
        result["breach_pct"] = 100 * int(breached)
    if ftd_low is not None:
        result["warning_pct"] = 100 * int(warned)
    return result


def _disjoint(origins, horizon):
    count, last = 0, -horizon
    for i in sorted(origins):
        if i >= last + horizon:
            count += 1
            last = i
    return count


def estimate(values, horizon):
    """Bartlett HAC for an irregular time series, preserving actual session spacing."""
    n = len(values)
    support = _disjoint(values, horizon)
    result = {
        "mean": fmean(values.values()) if n else None,
        "ci95": None,
        "disjoint_windows": support,
        "status": "insufficient_sample",
    }
    if n < MIN_CASES or support < MIN_DISJOINT:
        return result
    # Zero influence on unsampled sessions. At lag h the forward windows
    # no longer share any daily returns. Never concatenate sparse event days.
    residual = {i: x - result["mean"] for i, x in values.items()}
    variance = sum(x * x for x in residual.values())
    for lag in range(1, horizon):
        cross = sum(x * residual.get(i - lag, 0.0) for i, x in residual.items())
        variance += 2 * (1 - lag / horizon) * cross
    if variance <= 0:
        result["status"] = "no_variation"
        return result
    half = 1.96 * sqrt(variance / (n * (n - 1)))
    result.update(ci95=[result["mean"] - half, result["mean"] + half], status="descriptive")
    return result


def summarize(observations, horizon):
    complete = {i: item for i, item in observations.items() if isinstance(item, dict)}
    fields = next(iter(complete.values()), {})
    return {
        "n": len(complete),
        "eligible": len(observations),
        "right_censored": sum(v == "right_censored" for v in observations.values()),
        "missing": sum(v == "missing_forward_bar" for v in observations.values()),
        "metrics": {
            key: estimate({i: outcome[key] for i, outcome in complete.items()}, horizon)
            for key in fields
        },
    }


def _reassess(rows, i, end):
    """A later snapshot must describe the same active confirmation on its own leg."""
    if i + RECHECK >= end:
        return "right_censored"
    later = rows[i + RECHECK]
    if later["kind"] == "excluded":
        return "missing_evidence"
    if later["state"] != "FTD_CONFIRMED" or later["ftd_date"] != rows[i]["ftd_date"]:
        return "no_longer_active"
    if later["score"] is None:
        return "other_score_source"
    return "scored"


def _groups(rows, bars, end, horizon, origins, events, pairs, reassessed):
    """Use only complete pairs for matched means, never rematch after seeing outcomes."""
    groups = {
        "unconditional": {i: outcome(bars, i, horizon, end) for i in origins},
        "events": {},
        "matched_events": {},
        "controls": {},
        "day_five": {},
    }

    def measure(i, offset=0):
        return outcome(
            bars,
            i + offset,
            horizon,
            end,
            rally_low=rows[i]["rally_low"],
            ftd_low=bars[i]["low"] if rows[i]["kind"] == "event" else None,
        )

    groups["events"] = {i: measure(i) for i in events}
    groups["day_five"] = {i + RECHECK: measure(i, RECHECK) for i in reassessed}
    for event, control in pairs:
        a, b = groups["events"][event], measure(control)
        if isinstance(a, str) or isinstance(b, str):
            reason = "right_censored" if "right_censored" in (a, b) else "missing_forward_bar"
            a = b = reason
        groups["matched_events"][event] = a
        groups["controls"][control] = b
    return {key: summarize(obs, horizon) for key, obs in groups.items()}


def partition(dates, bars, rows, start, end):
    """Process one instrument and one time split. end is exclusive."""
    available = [i for i in range(start, end) if rows[i]["kind"] != "excluded"]
    events = [i for i in available if rows[i]["kind"] == "event"]
    matches = dict(match(rows, start, end))
    followup = {i: _reassess(rows, i, end) for i in events}
    rescored = [i for i in events if followup[i] == "scored"]
    ledger = []
    for i in events:
        ledger.append(
            {
                "date": dates[i],
                "stage": rows[i]["stage"],
                "rally_low": rows[i]["rally_low"],
                "ftd_low": bars[i]["low"],
                "event_score": rows[i]["score"],
                "control_date": dates[matches[i]] if i in matches else None,
                "day_five_status": followup[i],
                "day_five_date": dates[i + RECHECK] if i + RECHECK < end else None,
                "day_five_score": rows[i + RECHECK]["score"] if i in rescored else None,
            }
        )
    return {
        "first": dates[start],
        "last": dates[end - 1],
        "sessions": end - start,
        "available": len(available),
        "excluded": dict(
            Counter(row["reason"] for row in rows[start:end] if row["kind"] == "excluded")
        ),
        "states": dict(Counter(rows[i]["state"] for i in available)),
        "eligible_control_days": sum(rows[i]["kind"] == "control" for i in available),
        "matched": len(matches),
        "day_five": dict(Counter(followup.values())),
        "events": ledger,
        "horizons": {
            str(h): _groups(rows, bars, end, h, available, events, matches.items(), rescored)
            for h in HORIZONS
        },
    }
