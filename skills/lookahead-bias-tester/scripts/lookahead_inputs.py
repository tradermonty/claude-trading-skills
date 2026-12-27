"""Frozen research inputs and deterministic, isolated rerun requests."""

from __future__ import annotations

import hashlib
import json
import math
import re
from copy import deepcopy
from datetime import datetime
from pathlib import Path


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def read(path):
    obj = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique)
    encode(obj)  # reject nonfinite values and invalid Unicode before trusting any fields
    return obj


def encode(obj):
    return (json.dumps(obj, sort_keys=True, allow_nan=False, ensure_ascii=False) + "\n").encode()


def digest(obj):
    return hashlib.sha256(encode(obj)).hexdigest()


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:_-]{0,119}", value)


def number(value):
    return type(value) in (float, int) and abs(value) <= 1e100 and math.isfinite(value)


def timestamp(value):
    require(
        isinstance(value, str)
        and re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])",
            value,
        ),
        "expected an ISO timestamp with offset",
    )
    result = datetime.fromisoformat(
        value.removesuffix("Z") + ("+00:00" if value.endswith("Z") else "")
    )
    require(result.tzinfo is not None, "missing timezone offset")
    return result


def available_at(row, rule):
    published = timestamp(row["available_at"])
    if rule == "published":
        return published
    return max(published, timestamp(row["event_at"]))


def history(data, name, at):
    """Return the latest available vintage per key and event for a decision.

    Training rows are optionally bounded by the last N decision sessions.
    The adapter is responsible for rebuilding derived signals on each call.
    """
    spec = data["decision_inputs"][name]
    clock = timestamp(at)
    window = data["training_window_sessions"]
    earliest = None
    if window and spec["kind"] == "training":
        index = data["decision_times"].index(at)
        if index >= window:
            earliest = timestamp(data["decision_times"][index - window])
    latest = {}
    for row in spec["rows"]:
        if available_at(row, spec["availability"]) > clock:
            continue
        event = timestamp(row["event_at"])
        if earliest is not None and event <= earliest:
            continue
        key = event, row["key"]
        if key not in latest or timestamp(row["available_at"]) > timestamp(
            latest[key]["available_at"]
        ):
            latest[key] = row
    return [latest[key] for key in sorted(latest)]


def _validate_input(spec):
    require(
        isinstance(spec, dict) and set(spec) == {"kind", "availability", "rows"},
        "invalid input declaration",
    )
    kind = spec["kind"]
    require(kind in ("price", "membership", "feature", "training"), "invalid input kind")
    require(
        spec["availability"] in ("published", "effective_and_published"),
        "unknown availability rule",
    )
    require(isinstance(spec["rows"], list), "missing input rows")
    seen = set()
    for row in spec["rows"]:
        require(
            isinstance(row, dict) and set(row) == {"key", "event_at", "available_at", "value"},
            "invalid observation",
        )
        require(identifier(row["key"]), "invalid observation key")
        unique = (row["key"], timestamp(row["event_at"]), timestamp(row["available_at"]))
        require(unique not in seen, "duplicate observation")
        seen.add(unique)
        value = row["value"]
        if kind == "membership":
            require(isinstance(value, bool), "membership requires true/false")
        else:
            require(number(value) and (kind != "price" or value > 0), "invalid observation value")


def validate(plan):
    keys = {
        "run_id",
        "strategy_version",
        "seed",
        "training_window_sessions",
        "execution_lag_sessions",
        "decision_times",
        "decision_inputs",
        "cutoffs",
        "tolerance",
        "runner",
        "runner_version",
    }
    require(
        isinstance(plan, dict) and set(plan) - {"baseline"} == keys,
        "missing or unexpected plan fields",
    )
    for field in ("run_id", "strategy_version", "runner", "runner_version"):
        require(identifier(plan[field]), "invalid " + field)
    for field in ("execution_lag_sessions", "training_window_sessions", "seed"):
        require(type(plan[field]) is int and 0 <= plan[field] < 10**12, "invalid " + field)
    tol = plan["tolerance"]
    require(
        isinstance(tol, dict)
        and set(tol) == {"weight_abs", "nav_rel"}
        and all(number(x) and x >= 0 for x in tol.values()),
        "invalid tolerance",
    )
    times = plan["decision_times"]
    require(isinstance(times, list) and times, "missing decision times")
    parsed = [timestamp(t) for t in times]
    days = [t.date() for t in parsed]
    require(
        parsed == sorted(set(parsed)) and days == sorted(set(days)),
        "need one ordered decision per session",
    )
    cutoffs = plan["cutoffs"]
    require(isinstance(cutoffs, list) and cutoffs, "missing cutoff timestamps")
    points = [timestamp(t) for t in cutoffs]
    require(points == sorted(set(points)), "cutoffs must be distinct and increasing")
    for t in points:
        require(t.date() in days and parsed[0] <= t, "cutoff outside decision sessions")
        require(
            parsed[days.index(t.date())].utcoffset() == t.utcoffset(),
            "use session offset for cutoff",
        )
    inputs = plan["decision_inputs"]
    require(isinstance(inputs, dict) and 0 < len(inputs) <= 5000, "declare decision inputs")
    for key, spec in inputs.items():
        require(identifier(key), "invalid input identifier")
        _validate_input(spec)


def _perturb(spec, cutoff, method, seed):
    rows = []
    modified = 0
    point = timestamp(cutoff)
    for index, row in enumerate(spec["rows"]):
        if available_at(row, spec["availability"]) <= point:
            rows.append(row)
            continue
        modified += 1
        if method == "truncate_future":
            continue
        value = row["value"]
        if spec["kind"] == "membership":
            row["value"] = not value
        else:
            # Independent seeded magnitudes without relying on Python's hash randomization.
            scale = 1.1 + int(digest([seed, cutoff, index])[:4], 16) / 65536
            candidate = (value or 1.0) * scale
            if candidate == value:
                candidate = value + 1.0
            row["value"] = candidate
        rows.append(row)
    spec["rows"] = rows
    return modified


def cases(plan):
    """Yield one full repeat, then separate truncation and replacement per input."""
    validate(plan)
    original = {k: v for k, v in plan.items() if k not in ("baseline", "cutoffs", "tolerance")}
    # Python callers can share specs or rows across inputs. A single deepcopy
    # preserves those aliases and would perturb the control input as well.
    original["decision_inputs"] = {
        name: deepcopy(spec) for name, spec in original["decision_inputs"].items()
    }
    yield "repeat", {}, _job(original, original["decision_times"][-1])
    for i, cutoff in enumerate(plan["cutoffs"], 1):
        for j, key in enumerate(sorted(plan["decision_inputs"]), 1):
            for method in ("truncate_future", "replace_future_with_noise"):
                data = deepcopy(original)
                spec = data["decision_inputs"][key]
                count = _perturb(spec, cutoff, method, plan["seed"])
                meta = {
                    "cutoff": cutoff,
                    "input": key,
                    "method": method,
                    "changed_input_rows": count,
                }
                job = _job(data, cutoff) if count else None
                yield f"c{i}_i{j}_{method}", meta, job


def _job(data, end_at):
    body = {"data": data, "end_at": end_at}
    return {**body, "input_sha256": digest(body)}


def prepare(plan):
    """Return deterministic jobs for an external, operator-controlled runner."""
    return {key: job for key, _, job in cases(plan) if job is not None}
