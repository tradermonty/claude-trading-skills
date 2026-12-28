"""Read and check the design and review files. Unknown, missing and nonfinite values are errors."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date, timedelta
from pathlib import Path

IDENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")
SHA = re.compile(r"[0-9a-f]{64}")
STATUSES = ("closed", "open", "unfilled", "missed")
ALTERNATIVES = ("greater", "two_sided")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _pairs(items):
    out = {}
    for key, value in items:
        require(key not in out, f"duplicate JSON key {key}")
        out[key] = value
    return out


def digest(value):
    raw = json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def tidy(value):
    """Six significant digits, so that a plan and its digest do not depend on the platform."""
    if isinstance(value, dict):
        return {key: tidy(item) for key, item in value.items()}
    if isinstance(value, list):
        return [tidy(item) for item in value]
    return float(f"{value:.6g}") if isinstance(value, float) else value


def load(path):
    source = Path(path)
    require(source.is_file(), f"{path}: file not found")
    require(source.stat().st_size <= 16 * 1024**2, f"{path}: larger than 16 MiB")
    value = json.loads(source.read_text(encoding="utf-8-sig"), object_pairs_hook=_pairs)
    digest(value)  # Rejects NaN and infinity anywhere in the file.
    require(isinstance(value, dict), f"{path}: expected a JSON object")
    return value


def _fields(value, names, where):
    require(
        isinstance(value, dict) and set(value) == set(names.split()),
        f"{where}: expected exactly the fields {names}",
    )


def _number(value, low, high, where):
    good = type(value) in (int, float) and math.isfinite(value) and low <= value <= high
    require(good, f"{where}: expected a number from {low} to {high}")


def _whole(value, low, high, where):
    require(
        type(value) is int and low <= value <= high, f"{where}: expected an integer {low}..{high}"
    )


def _text(value, where):
    require(
        isinstance(value, str) and value.strip() and len(value) <= 1000,
        f"{where}: expected 1 to 1000 characters",
    )


def _match(value, pattern, where):
    require(isinstance(value, str) and pattern.fullmatch(value), f"{where}: invalid identifier")


def day(value, where):
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        parsed = None
    require(parsed and parsed.isoformat() == value, f"{where}: expected YYYY-MM-DD")
    return parsed


def _list(value, where):
    require(isinstance(value, list) and value, f"{where}: expected a nonempty list")
    return value


def _check_test(test):
    _fields(test, "alternative alpha power strategies_tested looks", "test")
    require(test["alternative"] in ALTERNATIVES, "test.alternative: greater or two_sided")
    _number(test["alpha"], 0.001, 0.2, "test.alpha")
    _number(test["power"], 0.5, 0.99, "test.power")
    _whole(test["strategies_tested"], 1, 100, "test.strategies_tested")
    looks = _list(test["looks"], "test.looks")
    require(len(looks) <= 10, "test.looks: 10 at most")
    for share in looks:
        _number(share, 0.01, 1, "test.looks")
    require(
        looks == sorted(set(looks)) and looks[-1] == 1,
        "test.looks: increasing shares of the sample, ending with 1",
    )


def _check_effects(effects):
    _fields(effects, "worthwhile weaker historical", "effects")
    _number(effects["worthwhile"], 1e-9, 1e9, "effects.worthwhile")
    _number(effects["weaker"], 1e-9, 1e9, "effects.weaker")
    require(effects["weaker"] < effects["worthwhile"], "effects.weaker must be below worthwhile")
    if effects["historical"] is not None:
        _number(effects["historical"], -1e9, 1e9, "effects.historical")


def _check_history(history):
    _fields(history, "independent_events spread periods", "history")
    _whole(history["independent_events"], 0, 10**6, "history.independent_events")
    if history["spread"] is not None:
        _number(history["spread"], 1e-9, 1e9, "history.spread")
    require(isinstance(history["periods"], list), "history.periods: expected a list")
    for period in history["periods"]:
        _fields(period, "start end used_for_selection", "history.periods")
        start, end = (day(period[k], "history.periods") for k in ("start", "end"))
        require(start <= end, "history.periods: end before start")
        require(type(period["used_for_selection"]) is bool, "used_for_selection: expected boolean")


def _check_sampling(sampling):
    _fields(
        sampling,
        "signals_per_week cluster_size correlation cluster_rule complete_rate max_weeks",
        "sampling",
    )
    _number(sampling["signals_per_week"], 0.001, 10_000, "sampling.signals_per_week")
    _whole(sampling["cluster_size"], 1, 1000, "sampling.cluster_size")
    if sampling["correlation"] is not None:
        _number(sampling["correlation"], 0, 1, "sampling.correlation")
    _text(sampling["cluster_rule"], "sampling.cluster_rule")
    _number(sampling["complete_rate"], 0.01, 1, "sampling.complete_rate")
    _whole(sampling["max_weeks"], 1, 1040, "sampling.max_weeks")


def _check_metrics(design):
    names = []
    for item in design["risk_limits"]:
        _fields(item, "metric at_most", "risk_limits")
        _number(item["at_most"], -1e12, 1e12, "risk_limits.at_most")
        names.append(item["metric"])
    for item in design["operating_objectives"]:
        _fields(item, "metric direction target", "operating_objectives")
        require(item["direction"] in ("at_least", "at_most"), "direction: at_least or at_most")
        _number(item["target"], -1e12, 1e12, "operating_objectives.target")
        names.append(item["metric"])
    for name in names:
        _match(name, IDENT, "metric")
    require(len(names) == len(set(names)), "metric names must be unique")


def check_design(design):
    _fields(
        design,
        "schema plan_id revision_id strategy_version data_version prepared_on observation_start "
        "outcomes_seen amendment_reason hypothesis comparator outcome test effects history "
        "sampling coverage risk_limits operating_objectives reopen_when simulations seed",
        "design",
    )
    require(design["schema"] == "forward_test_design/1.0", "unknown design schema")
    for key in ("plan_id", "revision_id"):
        _match(design[key], IDENT, key)
    for key in ("strategy_version", "data_version"):
        _match(design[key], VERSION, key)
    for key in ("prepared_on", "observation_start"):
        day(design[key], key)
    require(type(design["outcomes_seen"]) is bool, "outcomes_seen: expected boolean")
    if design["amendment_reason"] is not None:
        _text(design["amendment_reason"], "amendment_reason")
    _text(design["hypothesis"], "hypothesis")
    _fields(design["comparator"], "description design", "comparator")
    _text(design["comparator"]["description"], "comparator.description")
    require(
        design["comparator"]["design"] in ("paired_difference", "fixed_hurdle"),
        "comparator.design: only paired_difference or fixed_hurdle. Two separate groups with "
        "unequal variances need another method",
    )
    _fields(design["outcome"], "name unit basis", "outcome")
    for key, value in design["outcome"].items():
        _text(value, "outcome." + key)
    _check_test(design["test"])
    _check_effects(design["effects"])
    _check_history(design["history"])
    _check_sampling(design["sampling"])
    _fields(design["coverage"], "minimum_complete_rate window_weeks", "coverage")
    _number(design["coverage"]["minimum_complete_rate"], 0.01, 1, "coverage.minimum_complete_rate")
    _whole(design["coverage"]["window_weeks"], 1, 520, "coverage.window_weeks")
    for key in ("risk_limits", "operating_objectives", "reopen_when"):
        _list(design[key], key)
    _check_metrics(design)
    for reason in design["reopen_when"]:
        _text(reason, "reopen_when")
    _whole(design["simulations"], 1000, 100_000, "simulations")
    _whole(design["seed"], 0, 10**12, "seed")


def check_plan(plan):
    require(plan.get("schema") == "forward_test_plan/1.0", "unknown plan schema")
    body = {key: value for key, value in plan.items() if key != "plan_sha256"}
    require(plan.get("plan_sha256") == digest(body), "plan was changed after it was written")


def check_review(review, plan):
    """Validate the review and return the inclusive signal window and exclusive deadline."""
    _fields(review, "schema plan_sha256 as_of looks_tested records metrics", "review")
    require(review["schema"] == "forward_test_review/1.0", "unknown review schema")
    _match(review["plan_sha256"], SHA, "plan_sha256")
    require(review["plan_sha256"] == plan["plan_sha256"], "review belongs to another plan")
    design = plan["design"]
    start = day(design["observation_start"], "observation_start")
    as_of = day(review["as_of"], "as_of")
    require(as_of >= start, "as_of is before the observation start")
    deadline = start + timedelta(weeks=design["sampling"]["max_weeks"])
    last_signal_day = min(as_of, deadline - timedelta(days=1))
    _whole(review["looks_tested"], 0, len(design["test"]["looks"]), "looks_tested")
    require(isinstance(review["records"], list), "records: expected a list")
    seen = set()
    for row in review["records"]:
        require(
            isinstance(row, list) and len(row) == 5,
            "records: expected [signal_id, date, event_id, status, outcome]",
        )
        signal, when, event, status, outcome = row
        for name in (signal, event):
            _text(name, "records")
        require(signal not in seen, f"duplicate signal {signal}")
        seen.add(signal)
        require(
            start <= day(when, signal) <= last_signal_day, f"{signal}: date outside the observation"
        )
        require(status in STATUSES, f"{signal}: status must be one of {', '.join(STATUSES)}")
        if status == "closed":
            _number(outcome, -1e12, 1e12, f"{signal}: outcome")
        else:
            require(outcome is None, f"{signal}: only a closed signal has an outcome")
    require(isinstance(review["metrics"], dict), "metrics: expected an object")
    known = {x["metric"] for x in design["risk_limits"] + design["operating_objectives"]}
    require(set(review["metrics"]) <= known, "metrics: not declared in the plan")
    for name, value in review["metrics"].items():
        if value is not None:
            _number(value, -1e12, 1e12, f"metrics.{name}")
    return start, last_signal_day, deadline
