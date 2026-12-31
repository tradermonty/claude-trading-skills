"""Validation and time normalization for caller-supplied market observations."""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from functools import lru_cache


@lru_cache(maxsize=4096)
def instant(value):
    """Only accept times whose UTC conversion is unambiguous and lossless."""
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)",
        value,
    ):
        raise ValueError("expected ISO timestamp with UTC offset")
    value = re.sub(r"\.(\d+)", lambda m: "." + m[1].ljust(6, "0"), value)
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def iso(ts):
    return ts.isoformat().replace("+00:00", "Z")


def label(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def integer(value, minimum=1):
    if type(value) is not int or value < minimum or value > 2**53 - 1:
        raise ValueError("invalid integer")
    return value


def price(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 1e-12 <= value <= 1e12:
        raise ValueError("invalid price")
    return value


def schedule(config):
    """Validate explicit boundaries, including early closes, without a venue lookup."""
    days = {}
    for entry in config["calendar"]:
        day = entry["session_id"]
        start, end = instant(entry["open"]), instant(entry["close"])
        if (
            day in days
            or day != start.date().isoformat()
            or start.date() != end.date()
            or start >= end
            or start.second
            or end.second
            or start.microsecond
            or end.microsecond
            or type(entry["full_session"]) is not bool
        ):
            raise ValueError("invalid calendar entry")
        days[day] = (start, end, entry["full_session"])
    if config["session_id"] not in days:
        raise ValueError("unknown session_id")
    return days


def validate(config):
    if config["schema_version"] != "1.0" or config["mode"] not in (
        "simulation",
        "replay",
        "observation",
    ):
        raise ValueError("invalid schema_version or mode")
    for key in ("run_id", "watchlist_revision", "source", "feed_coverage", "basis"):
        if not label(config[key]):
            raise ValueError(f"invalid {key}")
    symbols = config["watchlist"]
    if (
        not isinstance(symbols, list)
        or not symbols
        or not all(label(s) for s in symbols)
        or len(set(symbols)) != len(symbols)
    ):
        raise ValueError("expected ordered, nonempty, unique watchlist")
    if config.get("benchmark") is not None and not label(config["benchmark"]):
        raise ValueError("invalid benchmark")
    plans = config.get("plans", {})
    if not isinstance(plans, dict) or not set(plans) <= set(symbols):
        raise ValueError("plans must be keyed by watchlist symbols")
    for key in ("max_bar_age_s", "max_quote_age_s", "flow_window_s", "rvol_sessions"):
        integer(config[key])
    return schedule(config)


def plan_at_open(raw, start, previous_close):
    if not isinstance(raw, dict) or set(raw) - {"frozen_at", "flags", "pivot", "stop", "max_entry"}:
        raise ValueError("invalid plan")
    frozen = instant(raw["frozen_at"])
    flags = raw.get("flags", [])
    if frozen >= start or not isinstance(flags, list) or not all(label(f) for f in flags):
        raise ValueError("invalid freeze time or flags")
    if any(f.casefold() == "vcp" for f in flags) and (
        previous_close is None or frozen < previous_close
    ):
        raise ValueError("VCP plan must be frozen after the preceding session")
    levels = {key: price(raw[key]) for key in ("pivot", "stop", "max_entry") if key in raw}
    if "stop" in levels and levels["stop"] >= levels["pivot"]:
        raise ValueError("stop must be below pivot")
    if "max_entry" in levels and levels["max_entry"] < levels["pivot"]:
        raise ValueError("cap below pivot")
    if not flags and not levels:
        raise ValueError("empty plan")
    return {"frozen_at": iso(frozen), "flags": list(flags), **levels}


def validate_values(event):
    kind = event["type"]
    if kind == "quote":
        if price(event["bid"]) > price(event["ask"]):
            raise ValueError("crossed quote")
    elif kind == "trade":
        price(event["price"])
        integer(event["size"])
    elif kind == "bar":
        if integer(event["minutes"]) != 1 or type(event["complete"]) is not bool:
            raise ValueError("expected explicit 1-minute observations")
        o, h, low, c = (price(event[key]) for key in ("open", "high", "low", "close"))
        if not low <= min(o, c) <= max(o, c) <= h:
            raise ValueError("inconsistent OHLC")
        integer(event["volume"], 0)
    else:
        raise ValueError("unknown event type")


def visible_events(records, cutoff, config, days):
    """Resolve revisions only among records available at this particular cutoff."""
    versions = {}
    for received, raw in records:
        if received is None:
            raise ValueError("unavailable receipt time")
        if received > cutoff:
            continue
        ts = instant(raw["timestamp"])
        day = ts.date().isoformat()
        if day not in days:
            continue
        start, end, _ = days[day]
        if not start <= ts <= end or (day != config["session_id"] and raw["type"] != "bar"):
            continue
        if ts > received or raw["basis"] != config["basis"] or not label(raw["id"]):
            raise ValueError("event time, price basis or ID invalid")
        rev = integer(raw["revision"], 0)
        event = {**raw, "timestamp": ts, "received_at": received}
        bucket = versions.setdefault(event["id"], {})
        if rev in bucket and json.dumps(bucket[rev], default=iso, sort_keys=True) != json.dumps(
            event, default=iso, sort_keys=True
        ):
            raise ValueError("conflicting duplicate")
        bucket[rev] = event
    resolved = []
    for bucket in versions.values():
        winner = bucket[max(bucket)]
        if any(
            (e["type"], e["timestamp"], e.get("complete"))
            != (winner["type"], winner["timestamp"], winner.get("complete"))
            for e in bucket.values()
        ):
            raise ValueError("revision changed event identity")
        # Match each trade against the quotes that were known at its own receipt.
        for observation in bucket.values() if winner["type"] == "quote" else [winner]:
            validate_values(observation)
            resolved.append(observation)
    return sorted(resolved, key=lambda e: (e["timestamp"], e["id"], e["revision"]))
