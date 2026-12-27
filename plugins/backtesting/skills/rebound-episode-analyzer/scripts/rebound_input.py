"""Validate the frozen observation, execution and matching rules."""

import json
import math
import re
from datetime import date
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _object(pairs):
    out = {}
    for key, value in pairs:
        require(key not in out, f"duplicate key {key}")
        out[key] = value
    return out


def _fields(obj, keys, where):
    require(
        isinstance(obj, dict) and set(obj) == set(keys.split()),
        f"missing or unexpected fields in {where}",
    )


def _number(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi and math.isfinite(value)


def _integer(obj, field, lo, hi):
    x = obj[field]
    require(type(x) is int and lo <= x <= hi, f"{field} requires an integer in {lo}..{hi}")


def _date(value):
    require(
        isinstance(value, str) and date.fromisoformat(value).isoformat() == value,
        "expected ISO date YYYY-MM-DD",
    )
    return value


def _bar(bar, flag, previous):
    require(isinstance(bar, dict), "expected a bar object")
    fields = "date close" + (" signal" if flag else "")
    _fields(bar, fields + (" regime" if "regime" in bar else ""), "bar")
    day = _date(bar["date"])
    require(day > previous, "bar dates must strictly increase")
    require(_number(bar["close"], 1e-8, 1e12), f"invalid close at {day}")
    if flag:
        require(type(bar["signal"]) is bool, f"expected boolean signal at {day}")
    if "regime" in bar:
        r = bar["regime"]
        require(
            isinstance(r, dict) and "as_of" in r and 2 <= len(r) <= 3,
            "expected as_of and breadth or uptrend",
        )
        require(_date(r["as_of"]) <= day, f"future regime at {day}")
        for key in r.keys() - {"as_of"}:
            require(
                key in {"breadth", "uptrend"} and _number(r[key], 0, 1),
                f"invalid regime value at {day}",
            )
    return day


def validate(study):
    _fields(
        study,
        "schema study_id price_basis observation_clock signal execution_lag "
        "exit_sessions recovery reset_sessions capital_limit max_entries cost_bps "
        "match seed resamples bars",
        "study",
    )
    require(study["schema"] == "rebound_study/1.0", "unsupported study schema")
    name = study["study_id"]
    require(
        isinstance(name, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", name),
        "invalid study_id",
    )
    require(study["price_basis"] in ("close", "adjusted_close"), "unknown price_basis")
    require(study["observation_clock"] == "close", "observe signals at the close")
    require(study["recovery"] == "prior_peak", "recovery must be prior_peak")
    for key, low, high in (
        ("execution_lag", 1, 252),
        ("exit_sessions", 1, 2520),
        ("reset_sessions", 1, 252),
        ("max_entries", 1, 100),
        ("seed", 0, 10**12 - 1),
        ("resamples", 100, 10000),
    ):
        _integer(study, key, low, high)
    require(_number(study["capital_limit"], 1e-8, 1e12), "invalid capital_limit")
    require(_number(study["cost_bps"], 0, 9999), "invalid cost_bps")
    match = study["match"]
    _fields(match, "lookback drawdown_tolerance volatility_tolerance", "match")
    _integer(match, "lookback", 2, 252)
    for k in ("drawdown_tolerance", "volatility_tolerance"):
        require(_number(match[k], 1e-12, 1), f"invalid {k}")
    rule = study["signal"]
    require(
        isinstance(rule, dict) and rule.get("kind") in ("drawdown", "flag"), "invalid signal rule"
    )
    flag = rule["kind"] == "flag"
    _fields(rule, "kind" if flag else "kind threshold", "signal")
    if not flag:
        require(_number(rule["threshold"], 1e-12, 1) and rule["threshold"] < 1, "invalid threshold")
    bars = study["bars"]
    require(isinstance(bars, list) and 1 <= len(bars) <= 20000, "expected 1..20000 bars")
    previous = ""
    for bar in bars:
        previous = _bar(bar, flag, previous)
    return study


def read_study(path):
    path = Path(path)
    require(path.is_file() and path.stat().st_size <= 16 * 1024**2, "expected a file up to 16 MiB")
    return validate(json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_object))
