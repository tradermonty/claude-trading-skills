"""Immutable, bounded requests for reruns on a single daily calendar."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date
from decimal import Decimal

TOOL_VERSION = "1.0"
ID = r"[a-z0-9][a-z0-9_-]{0,63}"
NAME = r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}"
STUDY_FIELDS = (
    "schema schema_version run_id revision_id strategy_version runner_version fold "
    "predeclared_grid rule capital currency calendar price_basis data_cutoff decision_clock "
    "fill_clock costs bars comparator_series_id comparator baseline primary_metric direction "
    "minimum_improvement minimum_sessions minimum_simulations rerun_budget experiments"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(obj, keys, label):
    require(isinstance(obj, dict) and set(obj) == set(keys.split()), f"invalid fields in {label}")


def number(value, lo=-1e12, hi=1e12):
    return type(value) in (int, float) and lo <= value <= hi and math.isfinite(value)


def integer(value, lo=0, hi=10**12 - 1):
    return type(value) is int and lo <= value <= hi


def digest(value):
    raw = json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def load(path):
    require(not path.is_symlink() and path.is_file(), "supply a regular local JSON file")
    with path.open("rb") as stream:
        limit = 128 * 1024**2
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, "JSON input exceeds 128 MiB")
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    digest(data)  # reject non-finite numbers and invalid Unicode, even in unused fields
    return data


def _market(study):
    bars = study["bars"]
    require(
        isinstance(bars, list) and 3 <= len(bars) <= 20001, "need an anchor and 2–20000 sessions"
    )
    dates = []
    for bar in bars:
        require(isinstance(bar, list) and len(bar) == 5, "expected date and OHLC prices")
        day, op, high, low, close = bar
        require(
            isinstance(day, str) and date.fromisoformat(day).isoformat() == day,
            "expected YYYY-MM-DD session dates",
        )
        require(
            all(number(p, 0) and p > 0 for p in bar[1:])
            and low <= min(op, close)
            and max(op, close) <= high,
            "missing or inconsistent OHLC price",
        )
        dates.append(day)
    require(sorted(set(dates)) == dates, "sessions must be unique and increasing")
    require(study["data_cutoff"] == dates[-1], "data cutoff must end on the last session")
    for key in ("baseline", "comparator"):
        rows = study[key]
        require(
            isinstance(rows, list) and len(rows) == len(dates) - 1, f"{key} session count mismatch"
        )
        for day, row in zip(dates[1:], rows):
            require(
                isinstance(row, list)
                and len(row) == 2
                and row[0] == day
                and number(row[1], -1, 10)
                and row[1] > -1,
                f"{key} needs one dated net return per session",
            )


def _identity(study):
    fields(study, STUDY_FIELDS, "study")
    require(
        study["schema"] == "strategy_robustness_study" and study["schema_version"] == "1.0",
        "expected strategy_robustness_study 1.0",
    )
    for name in (
        "run_id",
        "revision_id",
        "strategy_version",
        "runner_version",
        "fold",
        "comparator_series_id",
        "calendar",
        "price_basis",
        "decision_clock",
        "fill_clock",
        "currency",
    ):
        pattern = {
            "run_id": r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}",
            "revision_id": ID,
            "comparator_series_id": ID,
            "currency": "[A-Z]{3}",
        }.get(name, NAME)
        require(
            isinstance(study[name], str) and re.fullmatch(pattern, study[name]), f"invalid {name}"
        )
    identifiers = {re.sub(r"[-_]+", "-", study[k].casefold()) for k in ("run_id", "revision_id")}
    require(len(identifiers) == 2, "run and journal revision IDs collide")
    require(type(study["predeclared_grid"]) is bool, "declare predeclared_grid explicitly")
    require(number(study["capital"], 0) and study["capital"] > 0, "expected positive capital")
    fields(study["costs"], "fee_bps slippage_bps", "costs")
    require(
        all(number(x, 0, 9999) for x in study["costs"].values())
        and sum(study["costs"].values()) < 10000,
        "invalid one-way cost basis",
    )
    require(
        (study["primary_metric"], study["direction"])
        in (("total_return", "higher"), ("max_drawdown", "lower")),
        "metric and direction must agree",
    )
    require(number(study["minimum_improvement"]), "invalid minimum improvement")
    require(
        integer(study["minimum_sessions"], 2, 20000)
        and integer(study["minimum_simulations"], 1, 5000)
        and integer(study["rerun_budget"], 1, 5000),
        "invalid sample minimum or rerun budget",
    )


def _rule(rule):
    fields(rule, "id parameters", "frozen rule")
    require(isinstance(rule["id"], str) and re.fullmatch(NAME, rule["id"]), "invalid rule id")
    params = rule["parameters"]
    require(isinstance(params, dict) and len(params) <= 64, "expected numeric parameter map")
    for name, value in params.items():
        require(re.fullmatch(NAME, name) and number(value), "invalid frozen parameter")


def _neighbors(study, grid):
    params = study["rule"]["parameters"]
    require(
        isinstance(grid, dict) and grid.keys() <= params.keys(), "unknown perturbation parameter"
    )
    for key, spec in sorted(grid.items()):
        fields(spec, "min max step", key)
        base = params[key]
        require(
            all(number(x) for x in spec.values())
            and spec["min"] <= base <= spec["max"]
            and spec["step"] > 0,
            "parameter bounds must contain the frozen value",
        )
        for sign in (-1, 1):
            value = Decimal(str(base)) + sign * Decimal(str(spec["step"]))
            value = int(value) if value == int(value) else float(value)
            require(value != base, "step is below numeric precision")
            valid = spec["min"] <= value <= spec["max"]
            reason = None if valid else "outside_parameter_bounds"
            if (
                valid
                and study["runner_version"] == "demo-ma-v1"
                and not integer(value, 2, len(study["bars"]) - 1)
            ):
                reason = "unsupported_lookback"
            yield (
                {"kind": "adjacent_parameter", "parameter": key, "value": value},
                0,
                reason,
            )


def _seeds(values):
    require(
        isinstance(values, list)
        and 1 <= len(values) <= 5000
        and all(integer(v) for v in values)
        and len(set(values)) == len(values),
        "expected distinct integer seeds",
    )
    return sorted(values)


def _variants(study):
    exp = study["experiments"]
    require(
        isinstance(exp, dict) and exp.keys() <= {"parameters", "delays", "noise", "random_timing"},
        "invalid experiment map",
    )
    yield {"kind": "baseline"}, 0, None
    yield from _neighbors(study, exp.get("parameters", {}))
    delays = exp.get("delays", [])
    require(
        isinstance(delays, list)
        and len(delays) <= 5000
        and all(integer(d, 1, 20000) for d in delays)
        and len(set(delays)) == len(delays),
        "expected distinct positive delay sessions",
    )
    for n in sorted(delays):
        for leg in ("entry", "exit"):
            yield (
                {"kind": "execution_delay", "leg": leg, "sessions": n},
                0,
                (None if n < len(study["bars"]) - 1 else "delay_outside_period"),
            )
    if "noise" in exp:
        noise = exp["noise"]
        fields(noise, "bound seeds", "noise")
        require(
            number(noise["bound"], 0, 1) and 0 < noise["bound"] < 1, "noise bound must be in (0,1)"
        )
        seeds = _seeds(noise["seeds"])
        yield {"kind": "price_noise", "bound": 0}, seeds[0], None
        for seed in seeds:
            yield {"kind": "price_noise", "bound": noise["bound"]}, seed, None
    if "random_timing" in exp:
        timing = exp["random_timing"]
        fields(timing, "block_size seeds", "random_timing")
        size = timing["block_size"]
        require(integer(size, 2, len(study["bars"]) - 1), "invalid random block size")
        for seed in _seeds(timing["seeds"]):
            yield {"kind": "random_timing", "block_size": size}, seed, None


def _bindings(study):
    dates = [bar[0] for bar in study["bars"]]
    keys = (
        "strategy_version",
        "runner_version",
        "fold",
        "currency",
        "capital",
        "calendar",
        "price_basis",
        "data_cutoff",
        "decision_clock",
        "fill_clock",
        "costs",
        "comparator_series_id",
        "primary_metric",
        "direction",
    )
    return {
        **{k: study[k] for k in keys},
        "rule_sha256": digest(study["rule"]),
        "data_sha256": digest(study["bars"]),
        "calendar_sha256": digest(dates),
        "comparator_sha256": digest(study["comparator"]),
        "baseline_sha256": digest(study["baseline"]),
        "period": {"start": dates[0], "end": dates[-1]},
        "cost_basis": "net",
    }


def prepare(study):
    _identity(study)
    _market(study)
    _rule(study["rule"])
    variants = list(_variants(study))
    valid = sum(reason is None for _, _, reason in variants)
    require(valid >= 2, "declare at least one feasible perturbation")
    require(
        valid <= study["rerun_budget"],
        f"rerun budget exceeded ({valid} required including controls)",
    )
    require(valid * (len(study["bars"]) - 1) <= 750000, "too many rerun sessions")
    if study["runner_version"] == "demo-ma-v1":
        from srt_demo import validate_demo

        validate_demo(study)
    binding = _bindings(study)
    plan_hash = digest([TOOL_VERSION, study, variants])
    cells = []
    for variant, seed, reason in variants:
        key = digest([plan_hash, variant, seed])[:24]
        cell = {
            "cell_id": "rbc-" + key,
            "trial_id": "rbt-" + key,
            "run_id": study["run_id"] if variant["kind"] == "baseline" else "rbr-" + key,
            "variant": variant,
            "seed": seed,
        }
        request = None
        if reason is None:
            request = {
                "schema": "strategy_evaluation_request",
                "schema_version": "1.0",
                "plan_sha256": plan_hash,
                **binding,
                **cell,
            }
            request["request_sha256"] = digest(request)
        cells.append({**cell, "request": request, "reason": reason})
    require(len({c["run_id"] for c in cells}) == len(cells), "run ID collision")
    return {
        "schema": "strategy_robustness_plan",
        "schema_version": "1.0",
        "tool_version": TOOL_VERSION,
        "plan_sha256": plan_hash,
        **binding,
        "study": study,
        "cells": cells,
        "counts": {"planned": len(cells), "requested": valid, "invalid": len(cells) - valid},
    }


def verified_plan(path):
    supplied = load(path)
    require(isinstance(supplied, dict) and "study" in supplied, "missing study")
    plan = prepare(supplied["study"])
    require(digest(plan) == digest(supplied), "changed plan or request binding")
    return plan


def make_result(request, payload):
    """Wrap net rows from a trusted local backtester, or an explicit failure code."""
    keys = (
        "cell_id",
        "trial_id",
        "run_id",
        "runner_version",
        "request_sha256",
        "rule_sha256",
        "data_sha256",
        "calendar_sha256",
        "comparator_sha256",
    )
    result = {
        "schema": "strategy_evaluation_result",
        "schema_version": "1.0",
        **{k: request[k] for k in keys},
        "status": "failed" if "error" in payload else "completed",
        "payload": payload,
    }
    result["result_sha256"] = digest(result)
    return result
