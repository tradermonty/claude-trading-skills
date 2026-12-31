"""Optional, quote-based intraday estimates for one validated symbol and session."""

from __future__ import annotations

from bisect import bisect_right
from datetime import datetime, timezone
from decimal import Decimal
from itertools import groupby
from operator import itemgetter


def _utc(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _quote_at(times, groups, as_of, known_by, max_age_s):
    """Seek by event time, then discard observations not yet received at known_by."""
    for i in range(bisect_right(times, as_of) - 1, -1, -1):
        # A revision received after a print must not erase the original quote
        # from that print's information set. Different quote IDs may still tie.
        eligible = {}
        for q in groups[i]:
            if q["received_at"] > known_by:
                continue
            old = eligible.get(q["id"])
            if old is None or q["revision"] > old["revision"]:
                eligible[q["id"]] = q
        if not eligible:
            continue
        latest = max(eligible.values(), key=itemgetter("received_at"))
        if (as_of - times[i]).total_seconds() > max_age_s:
            return "stale", latest
        if len({(q["bid"], q["ask"]) for q in eligible.values()}) > 1:
            return "ambiguous", latest
        return "ok", latest
    return "missing", None


def _midpoint(quote):
    return (Decimal(str(quote["bid"])) + Decimal(str(quote["ask"]))) / 2


def flow_features(events, cutoff, max_quote_age_s, window_s, session_open):
    """Consume resolved trades and the visible quote history. Missing channels stay null."""
    quotes, trades = [], []
    for event in events:
        stamp = event["timestamp"]
        if not session_open <= stamp <= cutoff or event["received_at"] > cutoff:
            continue
        if event["type"] == "quote":
            quotes.append(event)
        elif event["type"] == "trade" and (cutoff - stamp).total_seconds() < window_s:
            trades.append(event)

    stamp_key = itemgetter("timestamp")
    quotes.sort(key=stamp_key)
    times, groups = [], []
    for ts, rows in groupby(quotes, key=stamp_key):
        times.append(ts)
        groups.append(list(rows))

    status, current = _quote_at(times, groups, cutoff, cutoff, max_quote_age_s)
    spread = bps = None
    if status == "ok":
        width = Decimal(str(current["ask"])) - Decimal(str(current["bid"]))
        spread = float(width)
        bps = float(10_000 * width / _midpoint(current))

    signed, unknown, classified = 0, 0, False
    for trade in trades:
        quality, quote = _quote_at(
            times, groups, trade["timestamp"], trade["received_at"], max_quote_age_s
        )
        if quality == "ok" and quote["bid"] < quote["ask"]:
            price = Decimal(str(trade["price"]))
            mid = _midpoint(quote)
            if price != mid:
                signed += trade["size"] if price > mid else -trade["size"]
                classified = True
                continue
        unknown += trade["size"]

    last = max(trades, key=itemgetter("timestamp", "received_at"), default=None)
    seconds = min(window_s, (cutoff - session_open).total_seconds())
    return {
        "quote_status": status,
        "quote_at": _utc(current["timestamp"]) if current else None,
        "quote_received_at": _utc(current["received_at"]) if current else None,
        "spread_usd": spread,
        "spread_bps": bps,
        "trade_at": _utc(last["timestamp"]) if last else None,
        "trade_received_at": _utc(last["received_at"]) if last else None,
        "trade_count": len(trades) or None,
        "trades_per_min": len(trades) * 60 / seconds if trades and seconds > 0 else None,
        "signed_volume": signed if classified else None,
        "unknown_volume": unknown if trades else None,
        "method": "quote_midpoint",
    }
