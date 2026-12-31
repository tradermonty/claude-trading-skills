"""Validate and fingerprint a frozen research schedule before simulating any arm."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta
from functools import lru_cache

VERSIONS = ("model", "rubric_id", "template_version", "feature_version", "rules", "features")
MODES = ("simulation", "retrospective", "recorded")
UNAVAILABLE = {
    "timeout",
    "failed",
    "late",
    "rate_limited",
    "malformed",
    "partial",
    "missing",
    "missing_record",
    "unavailable",
    "request_budget",
    "token_budget",
    "expired",
}


def fingerprint(value):
    wire = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return "sha256:" + hashlib.sha256(wire.encode()).hexdigest()


def label(value):
    if not isinstance(value, str) or not value or value.strip() != value or not value.isprintable():
        raise ValueError("expected a nonempty label")
    return value


@lru_cache(maxsize=8192)
def instant(wire):
    if not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{6})?Z", wire
    ):
        raise ValueError("use UTC timestamps with seconds or microseconds")
    return datetime.fromisoformat(wire[:-1] + "+00:00")


def stamp(t):
    return t.isoformat().replace("+00:00", "Z")


def number(value, lo, hi, integer=False):
    types = (int,) if integer else (int, float)
    if type(value) not in types or not lo <= value <= hi:
        raise ValueError("invalid plan or candidate number")
    return value


def _schedule(plan):
    cadence = number(plan["cadence_seconds"], 1, 86400, True)
    sample = number(plan.get("sample_seconds", cadence), 1, cadence, True)
    if cadence % sample or (plan["strategy"] == "vcp" and cadence != 300):
        raise ValueError(
            "fast cadence must divide the primary cadence, VCP compares five-minute cuts"
        )
    if plan["resolution"] == "minute" and (sample < 60 or sample % 60):
        raise ValueError("minute tape cannot support sub-minute sampling")
    scheduled = []
    last = ""
    for session in plan["sessions"]:
        start, end = instant(session["open"]), instant(session["close"])
        day = session["session_id"]
        if not (last < day == start.date().isoformat() == end.date().isoformat() and start < end):
            raise ValueError("expected ordered same-day sessions")
        last = day
        cuts = session["cutoffs"]
        if not isinstance(cuts, list) or not cuts:
            raise ValueError("keep explicit no-signal observations")
        first = instant(cuts[0])
        for i, cut in enumerate(cuts):
            t = instant(cut)
            if t != first + timedelta(seconds=i * sample) or not start <= t < end:
                raise ValueError("cutoff outside the frozen clock")
            if plan["resolution"] == "minute" and (t.second or t.microsecond):
                raise ValueError("align minute-only observations to whole minutes")
            scheduled.append((day, cut, (i * sample) % cadence == 0))
    if not scheduled:
        raise ValueError("empty evaluation period")
    return scheduled


def check_plan(plan):
    if plan["schema_version"] != "1.0" or plan["mode"] not in MODES:
        raise ValueError("unknown plan version or provenance")
    if plan["strategy"] not in ("rebound", "vcp", "momentum", "pullback"):
        raise ValueError("choose one strategy per study")
    if plan["resolution"] not in ("quote", "minute"):
        raise ValueError("state the execution resolution")
    universe = plan["watchlist"]
    if (
        not isinstance(universe, list)
        or not universe
        or len(set(map(label, universe))) != len(universe)
    ):
        raise ValueError("expected an ordered, unique watchlist")
    for key in VERSIONS:
        label(plan["versions"][key])
    for k in ("allocation_usd", "initial_capital"):
        number(plan[k], 0.01, 1e12)
    for k in ("fee_bps", "slippage_bps"):
        number(plan[k], 0, 9999)
    for k in ("delay_ms", "review_ms"):
        number(plan[k], 0, 86400000, True)
    number(plan["slots"], 1, 100000, True)
    number(plan["hold_seconds"], 1, 86400, True)
    number(plan["min_fit"], 0, 100)
    if type(plan.get("flow_pair", False)) is not bool:
        raise ValueError("flow_pair must be boolean")
    if plan.get("flow_pair"):
        label(plan["versions"]["flow"])
    scheduled = _schedule(plan)
    if "trained_through" in plan and instant(plan["trained_through"]) >= instant(
        plan["sessions"][0]["open"]
    ):
        raise ValueError("evaluate frozen scores only in later sessions")
    return scheduled


def _answer(judgment, cutoff, eligible):
    status = judgment["status"]
    if status not in UNAVAILABLE | {"ok", "abstained", "excluded"}:
        raise ValueError("unsupported decision status")
    if not eligible:
        return
    if status == "excluded":
        raise ValueError("move objective exclusions outside the eligible universe")
    if not cutoff <= instant(judgment["decision_at"]) <= instant(judgment["available_at"]):
        raise ValueError("inconsistent decision clock")
    if status == "ok":
        if judgment["timing"] not in ("now", "reject", "wait"):
            raise ValueError("invalid timing")
        number(judgment["fit"], 0, 100)


def _candidate(row, plan, cutoff):
    if type(row["eligible"]) is not bool or not isinstance(row["reasons"], list):
        raise ValueError("invalid eligibility or exclusions")
    if row.get("data_status", "ok") not in ("ok", "stale", "invalid", "missing"):
        raise ValueError("unknown market status")
    for code in row["reasons"]:
        label(code)
    number(row["source_rank"], 1, 2**53 - 1, True)
    if row["eligible"] or row["feature_score"] is not None:
        number(row["feature_score"], 0, 100)
    if row.get("max_entry") is not None:
        number(row["max_entry"], 1e-12, 1e12)
    instant(row["expires_at"])
    if row.get("features_at") and instant(row["features_at"]) > cutoff:
        raise ValueError("future features")
    _answer(row["judgment"], cutoff, row["eligible"])
    if plan.get("flow_pair"):
        _answer(row["judgment_flow"], cutoff, row["eligible"])
    if "vcp" in row:
        signal = row["vcp"]
        if signal["status"] not in ("confirmed", "wait", "missing"):
            raise ValueError("expected five-minute comparator evidence")
        if signal.get("available_at"):
            instant(signal["available_at"])
        if signal["status"] == "confirmed":
            instant(signal["available_at"])
        if signal.get("expires_at"):
            instant(signal["expires_at"])


def validate(experiment):
    try:
        plan, cycles = experiment["plan"], experiment["cycles"]
        schedule = check_plan(plan)
        if not isinstance(cycles, list) or len(cycles) != len(schedule):
            raise ValueError("missing or extra decision cycle")
        seen = set()
        for cycle, (day, cut, _) in zip(cycles, schedule):
            key = label(cycle["snapshot_id"])
            if key in seen or cycle["session_id"] != day or cycle["as_of"] != cut:
                raise ValueError("duplicate or mismatched cutoff")
            seen.add(key)
            if "episode_id" in cycle:
                label(cycle["episode_id"])
            if [r["symbol"] for r in cycle["candidates"]] != plan["watchlist"]:
                raise ValueError("keep the whole watchlist in frozen order")
            for row in cycle["candidates"]:
                _candidate(row, plan, instant(cut))
        if not isinstance(experiment["observations"], list):
            raise ValueError("expected a quote list")
        fingerprint(experiment)
        return schedule
    except (AttributeError, KeyError, IndexError, TypeError, OverflowError) as exc:
        raise ValueError("invalid experiment structure") from exc
