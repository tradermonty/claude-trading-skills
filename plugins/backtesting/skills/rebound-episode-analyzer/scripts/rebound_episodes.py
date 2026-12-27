"""Group selloffs in observation order. Account for lagged orders separately."""

from decimal import Decimal
from fractions import Fraction

from rebound_input import require


def _regime(bar):
    r = bar.get("regime", {})
    if r.get("as_of") != bar["date"] or "breadth" not in r or "uptrend" not in r:
        return "unknown"
    if min(r["breadth"], r["uptrend"]) >= 0.5:
        return "strong"
    if max(r["breadth"], r["uptrend"]) < 0.5:
        return "weak"
    return "mixed"


def _signal(bar, high, rule):
    if rule["kind"] == "flag":
        require(
            not bar["signal"] or bar["close"] < high, f"signal outside a decline at {bar['date']}"
        )
        return bar["signal"]
    # Inclusive decimal boundary, e.g. exactly 7% below the running peak.
    return Decimal(str(bar["close"])) <= Decimal(str(high)) * (1 - Decimal(str(rule["threshold"])))


def _order(study, ep, i):
    fill = i + study["execution_lag"]
    reason = None
    if ep["recovery"] is not None:
        reason = "already_recovered"
    elif i >= ep["exit"]:
        reason = "holding_period_over"
    elif fill >= ep["exit"]:
        reason = "too_late_to_fill"
    elif len(ep["orders"]) >= study["max_entries"]:
        reason = "capital_limit"
    if reason is None:
        # Reserve at observation time, including any pending tranches.
        ep["orders"].append(fill)
    ep["decisions"].append((i, reason))


def group(study):
    """The decision at t uses only the current bar, prior state and frozen rules."""
    groups, flags = [], []
    peak = 0
    active = None
    for i, bar in enumerate(study["bars"]):
        price = bar["close"]
        peak = max(peak, price)
        signal = _signal(bar, peak, study["signal"])
        flags.append(signal)
        if active is None:
            if not signal:
                continue
            active = {
                "episode_id": f"ep-{study['study_id']}-{bar['date']}",
                "start": i,
                "peak": peak,
                "regime": _regime(bar),
                "exit": i + study["execution_lag"] + study["exit_sessions"],
                "recovery": None,
                "reset": None,
                "streak": 0,
                "orders": [],
                "decisions": [],
            }
            groups.append(active)
        recovered = price >= active["peak"]
        if recovered and active["recovery"] is None:
            active["recovery"] = i
        if signal:
            _order(study, active, i)
        active["streak"] = active["streak"] + 1 if recovered and not signal else 0
        if i >= active["exit"] and active["streak"] >= study["reset_sessions"]:
            active["reset"] = i
            active = None
    return groups, flags


def day(study, index):
    if index is None or index >= len(study["bars"]):
        return None
    return study["bars"][index]["date"]


def _funded(study, entry, end):
    """Keep decimal inputs exact until break-even and offsetting tranches are resolved."""
    bars = study["bars"]
    fee = Fraction(str(study["cost_bps"])) / 10000
    outlay = Fraction(str(bars[entry]["close"])) * (1 + fee)
    proceeds = Fraction(str(bars[end]["close"])) * (1 - fee)
    return (proceeds - outlay) / outlay


def net(study, entry, end):
    return float(_funded(study, entry, end))


def decisions(study, ep):
    """Keep all signals, including ones with no observed or permitted fill."""
    for j, (i, reason) in enumerate(ep["decisions"]):
        eligible = i + study["execution_lag"]
        fill = day(study, eligible) if reason is None else None
        status = "skipped" if reason else "pending"
        if fill:
            status = "first_entry" if not j else "add_on"
        yield {
            "episode_id": ep["episode_id"],
            "signal_date": day(study, i),
            "signal_type": "repeat" if j else "first",
            "status": status,
            "reason": reason,
            "entry_date": fill,
            "reference_date": day(study, eligible),
            "signal_close": study["bars"][i]["close"],
            "entry_close": study["bars"][eligible]["close"] if fill else None,
            "committed_capital": study["capital_limit"] / study["max_entries"] if fill else 0,
        }


def summarize(study, ep, control):
    bars, slots = study["bars"], study["max_entries"]
    start, recovery, end = ep["start"], ep["recovery"], ep["exit"]
    first = ep["orders"][0]
    filled = [i for i in ep["orders"] if i < len(bars)]
    complete = end < len(bars)
    # Report recovery even if the turnaround precedes execution. Such a duration
    # cannot be represented by a fill-to-recovery interval in the auditor.
    exportable = complete and recovery is not None and recovery >= first
    reference = control["index"]
    matched_net = control_entry = control_exit = None
    if reference is not None:
        k = reference + study["execution_lag"]
        control_entry = day(study, k)
        control_exit = day(study, k + study["exit_sessions"])
        matched_net = net(study, k, k + study["exit_sessions"])
    gains = [_funded(study, k, end) for k in filled] if complete else []
    first_net = float(gains[0]) if complete else None
    staggered = sum(gains) / slots if complete else None
    upfront = gains[0] * len(filled) / slots if complete else None
    return {
        "episode_id": ep["episode_id"],
        "first_signal": day(study, start),
        "prior_peak": ep["peak"],
        "regime": ep["regime"],
        "signal_days": len(ep["decisions"]),
        "entries": len(filled),
        "add_ons": max(0, len(filled) - 1),
        "pending": len(ep["orders"]) - len(filled),
        "skipped": len(ep["decisions"]) - len(ep["orders"]),
        "entry_date": day(study, first),
        "exit_date": day(study, end),
        "recovery_date": day(study, recovery),
        "reset_date": day(study, ep["reset"]),
        "recovery_sessions": recovery - start if recovery is not None else None,
        "unrecovered": recovery is None,
        "exit_censored": not complete,
        "auditor_eligible": exportable,
        "capital_used": study["capital_limit"] * (len(filled) / slots),
        "first_only_net": float(gains[0] / slots) if complete else None,
        "with_addons_net": float(staggered) if complete else None,
        "incremental_net": float(sum(gains[1:]) / slots) if complete else None,
        "same_spend_upfront_net": float(upfront) if complete else None,
        "timing_delta": float(staggered - upfront) if complete else None,
        "first_fill_net": first_net,
        "control_date": control["date"],
        "control_entry": control_entry,
        "control_exit": control_exit,
        "control_reason": control["reason"],
        "control_net": matched_net,
        "control_delta": first_net - matched_net if complete and matched_net is not None else None,
    }
