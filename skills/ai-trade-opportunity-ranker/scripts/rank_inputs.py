"""Validate the Trade Radar v1 envelope and project a narrow numeric feature set."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timedelta

STRATEGIES = ("vcp", "rebound", "momentum", "pullback")
NUMERIC = (
    "last",
    "high",
    "low",
    "return_pct",
    "range_pct",
    "pivot_distance_pct",
    "vwap",
    "rvol",
    "relative_return_pct",
)
REQUIRED = {
    "vcp": ("close_5m", "pivot_distance_pct", "rvol"),
    "rebound": ("vwap",),
    "momentum": ("rvol",),
    "pullback": ("vwap",),
}


def digest(obj):
    wire = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(wire.encode()).hexdigest()


def stamp(value):
    return value.isoformat().replace("+00:00", "Z")


def instant(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?Z", value
    ):
        raise ValueError("expected a UTC timestamp from the snapshot builder")
    return datetime.fromisoformat(value[:-1] + "+00:00")


def label(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip() == value


def numeric(value):
    return type(value) in (float, int) and math.isfinite(value)


def positive(value):
    return type(value) is int and 0 < value <= 2**53 - 1


def verify(snapshot):
    if snapshot["schema_version"] != "1.0" or snapshot["mode"] not in (
        "simulation",
        "replay",
        "observation",
    ):
        raise ValueError("expected a Trade Radar v1.0 snapshot")
    if snapshot["snapshot_id"] != digest({k: v for k, v in snapshot.items() if k != "snapshot_id"}):
        raise ValueError("snapshot_id does not match the supplied observations")
    start, cutoff, end = (instant(snapshot[k]) for k in ("session_open", "as_of", "session_close"))
    if (
        not start < end
        or cutoff < start
        or not (
            start.date() == end.date() == cutoff.date()
            and snapshot["session_id"] == start.date().isoformat()
        )
    ):
        raise ValueError("invalid session clocks")
    if not all(
        label(snapshot[k])
        for k in ("run_id", "watchlist_revision", "basis", "source", "feed_coverage")
    ):
        raise ValueError("missing run metadata")
    if not all(
        positive(snapshot[k])
        for k in ("max_bar_age_s", "max_quote_age_s", "flow_window_s", "rvol_sessions")
    ):
        raise ValueError("invalid freshness or feature window")
    rows = snapshot["rows"]
    if not isinstance(rows, list) or not rows or not all(label(row["symbol"]) for row in rows):
        raise ValueError("invalid watchlist")
    if len({r["symbol"] for r in rows}) != len(rows):
        raise ValueError("duplicate symbol")
    return cutoff


def verify_rubric(rubric):
    if not label(rubric["version"]) or set(rubric["strategies"]) != set(STRATEGIES):
        raise ValueError("expected four named strategies and a version")
    for spec in rubric["strategies"].values():
        if (
            set(spec) != {"instructions", "minimum_fit"}
            or not label(spec["instructions"])
            or len(spec["instructions"]) > 800
            or not numeric(spec["minimum_fit"])
            or not 0 <= spec["minimum_fit"] <= 100
        ):
            raise ValueError("invalid rubric instructions or minimum fit")
    return digest(rubric)


def _exclusions(c):
    by_strategy = c.get("strategy_exclusions", {})
    if not isinstance(by_strategy, dict) or set(by_strategy) - set(STRATEGIES):
        raise ValueError("invalid strategy exclusions")
    for values in [c.get("exclusions", []), *by_strategy.values()]:
        if not isinstance(values, list) or not all(label(x) for x in values):
            raise ValueError("expected exclusion codes")


def candidates(snapshot, shortlist):
    symbols = [row["symbol"] for row in snapshot["rows"]]
    if shortlist is None:
        return {s: dict(symbol=s, candidate_id=s, source_rank=i) for i, s in enumerate(symbols, 1)}
    if shortlist["snapshot_id"] != snapshot["snapshot_id"] or not isinstance(
        shortlist["candidates"], list
    ):
        raise ValueError("shortlist must be bound to this snapshot")
    mapping, ids = {}, set()
    allowed = {
        "symbol",
        "candidate_id",
        "source_rank",
        "exclusions",
        "strategy_exclusions",
        "plan_expires_at",
    }
    for item in shortlist["candidates"]:
        symbol, key = item["symbol"], item["candidate_id"]
        if (
            set(item) - allowed
            or symbol not in symbols
            or symbol in mapping
            or not label(key)
            or key in ids
            or not positive(item["source_rank"])
        ):
            raise ValueError("invalid shortlist, duplicate or unknown candidate")
        _exclusions(item)
        if "plan_expires_at" in item:
            instant(item["plan_expires_at"])
        mapping[symbol] = item
        ids.add(key)
    return mapping


def _bar(bar, start, cutoff, minutes):
    ts, received = instant(bar["timestamp"]), instant(bar["received_at"])
    if (
        bar["complete"] is not True
        or not start < ts <= received <= cutoff
        or (ts - start) % timedelta(minutes=minutes)
        or not numeric(bar["close"])
        or bar["close"] <= 0
        or type(bar["volume"]) is not int
        or bar["volume"] < 0
    ):
        raise ValueError("invalid completed bar")
    return ts, received


def _flow(snapshot, flow, cutoff):
    fields = {k: None for k in ("spread_bps", "signed_volume", "unknown_volume", "trades_per_min")}
    if not flow:
        return fields
    for kind, limit in (("quote", "max_quote_age_s"), ("trade", "flow_window_s")):
        if flow[kind + "_at"] is None:
            continue
        ts = instant(flow[kind + "_at"])
        if (
            not instant(snapshot["session_open"])
            <= ts
            <= instant(flow[kind + "_received_at"])
            <= cutoff
        ):
            raise ValueError("invalid flow time")
        age = (cutoff - ts).total_seconds()
        if kind == "quote" and flow["quote_status"] == "ok" and age <= snapshot[limit]:
            fields["spread_bps"] = flow["spread_bps"]
        if kind == "trade" and age < snapshot[limit]:
            for key in ("signed_volume", "unknown_volume", "trades_per_min"):
                fields[key] = flow[key]
    return fields


def project(snapshot, row, cutoff):
    """Extract only completed, available numeric observations. Never pass the raw row."""
    start = instant(snapshot["session_open"])
    minute, five = (row["bars"][k] for k in ("last_1m", "last_5m"))
    ts, received = _bar(minute, start, cutoff, 1)
    if not numeric(row["bar_age_s"]) or row["bar_age_s"] != (cutoff - ts).total_seconds():
        raise ValueError("inconsistent bar age")
    if five:
        stamp5, received5 = _bar(five, start, cutoff, 5)
        if not timedelta(0) <= ts - stamp5 < timedelta(minutes=5):
            raise ValueError("misaligned completed five-minute bar")
        received = max(received, received5)
    f = row["features"]
    state = {k: f[k] for k in NUMERIC}
    state.update(_flow(snapshot, row["flow"], cutoff))
    state.update(close_5m=five["close"] if five else None, volume_1m=minute["volume"])
    if not all(x is None or numeric(x) for x in state.values()):
        raise ValueError("invalid numeric feature")
    path = f["path"]
    if (
        not isinstance(path, list)
        or not 1 <= len(path) <= 5
        or not all(numeric(x) and x > 0 for x in path)
        or path[-1] != minute["close"]
        or path[-1] != f["last"]
        or not 0 < f["low"] <= min(path) <= max(path) <= f["high"]
        or not numeric(f["return_pct"])
        or f["range_pct"] < 0
        or (f["rvol"] is not None and f["rvol"] < 0)
        or (f["vwap"] is not None and f["vwap"] <= 0)
    ):
        raise ValueError("inconsistent feature path")
    state["path"] = list(path)
    expires = min(
        instant(snapshot["session_close"]),
        ts + timedelta(seconds=min(snapshot["max_bar_age_s"], 86400)),
    )
    flow = row.get("flow") or {}
    for kind, fields, seconds in (
        ("quote", ("spread_bps",), snapshot["max_quote_age_s"]),
        ("trade", ("signed_volume", "unknown_volume", "trades_per_min"), snapshot["flow_window_s"]),
    ):
        if any(state[k] is not None for k in fields):
            received = max(received, instant(flow[kind + "_received_at"]))
            expires = min(
                expires, instant(flow[kind + "_at"]) + timedelta(seconds=min(seconds, 86400))
            )
    return state, received, expires


def plan_checks(row, start, state):
    plan = row["plan"]
    if not isinstance(plan, dict) or "pivot" not in plan:
        return ["no_pivot"]
    try:
        pivot = plan["pivot"]
        if (
            not numeric(pivot)
            or pivot <= 0
            or instant(plan["frozen_at"]) >= start
            or not math.isclose(
                state["pivot_distance_pct"], 100 * (state["last"] / pivot - 1), abs_tol=1e-8
            )
        ):
            return ["invalid_plan"]
        reasons = []
        if "stop" in plan and (
            not numeric(plan["stop"])
            or not 0 < plan["stop"] < state["low"]
            or plan["stop"] >= pivot
        ):
            reasons.append("stop_touched_or_invalid")
        if "max_entry" in plan and (
            not numeric(plan["max_entry"]) or plan["max_entry"] < max(pivot, state["last"])
        ):
            reasons.append("above_cap_or_invalid")
        if state["last"] <= pivot or (state["close_5m"] is not None and state["close_5m"] <= pivot):
            reasons.append("pivot_not_cleared")
        return reasons
    except (KeyError, ValueError, TypeError, OverflowError):
        return ["invalid_plan"]


def evidence(state):
    """Facts derived locally. Each code is paired with the fields that support it."""
    facts = {}
    if state["vwap"] is not None:
        facts["above_vwap" if state["last"] > state["vwap"] else "at_or_below_vwap"] = [
            "last",
            "vwap",
        ]
    if state["rvol"] is not None:
        facts["volume_expanding" if state["rvol"] > 1 else "volume_at_or_below_median"] = ["rvol"]
    if state["pivot_distance_pct"] is not None and state["pivot_distance_pct"] > 0:
        facts["above_pivot"] = ["pivot_distance_pct"]
    if len(state["path"]) >= 3 and state["path"][-1] > state["path"][-2] > state["path"][-3]:
        facts["two_rising_closes"] = ["path"]
    if state["signed_volume"] is not None:
        facts["signed_flow_estimate"] = ["signed_volume", "unknown_volume"]
    return facts
