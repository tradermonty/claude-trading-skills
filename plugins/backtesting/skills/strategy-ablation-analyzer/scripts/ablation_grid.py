"""Validate a frozen study, enumerate unique component sets and bind supplied runs."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path

IDENT = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
RUN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
NAME = re.compile(r"[a-z][a-z0-9_-]{0,30}")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _pairs(items):
    obj = {}
    for key, value in items:
        require(key not in obj, f"duplicate JSON key {key}")
        obj[key] = value
    return obj


def digest(obj):
    raw = json.dumps(
        obj, allow_nan=False, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load(path):
    source = Path(path)
    require(
        source.is_file() and source.stat().st_size <= 64 * 1024**2, "expected a file up to 64 MiB"
    )
    value = json.loads(source.read_text(encoding="utf-8-sig"), object_pairs_hook=_pairs)
    digest(value)  # Reject NaN, infinity and invalid UTF-8 even outside the data arrays.
    return value


def fields(obj, expected, where):
    require(
        isinstance(obj, dict) and set(obj) == set(expected.split()),
        f"unexpected or missing fields in {where}",
    )


def _number(value, lo, hi):
    return type(value) in (int, float) and lo <= value <= hi and math.isfinite(value)


def _valid(value, regex):
    return isinstance(value, str) and regex.fullmatch(value)


def _unique(names, allowed):
    return (
        isinstance(names, list)
        and all(isinstance(x, str) and x in allowed for x in names)
        and len(names) == len(set(names))
    )


def check_pairs(pairs, names):
    require(isinstance(pairs, list), "expected interaction list")
    seen = set()
    for pair in pairs:
        require(
            _unique(pair, names) and len(pair) == 2, "interaction needs two distinct components"
        )
        key = frozenset(pair)
        require(key not in seen, "duplicate interaction")
        seen.add(key)


def _check_graph(names, requires):
    require(isinstance(requires, dict) and set(requires) <= set(names), "unknown dependency target")
    for key, deps in requires.items():
        require(_unique(deps, names) and key not in deps, "invalid dependency")
    pending = set(names)
    while pending:
        ready = {name for name in pending if pending.isdisjoint(requires.get(name, []))}
        require(ready, "cyclic dependencies")
        pending -= ready


def _check_dates(plan):
    days = plan["dates"]
    require(isinstance(days, list) and 4 <= len(days) <= 20000, "expected 4 to 20000 return dates")
    timeline = [plan["anchor_date"], *days]
    for day in timeline:
        require(
            isinstance(day, str) and date.fromisoformat(day).isoformat() == day,
            "expected ISO session date",
        )
    require(timeline == sorted(set(timeline)), "anchor and return dates must strictly increase")
    for key, low, high in (
        ("block_size", 2, len(days) // 2),
        ("resamples", 100, 10000),
        ("seed", 0, 10**12 - 1),
    ):
        require(
            type(plan[key]) is int and low <= plan[key] <= high,
            f"invalid {key} (range {low}..{high})",
        )


def validate(plan):
    fields(
        plan,
        "schema run_id revision_id strategy_version data_version comparator_series_id universe capital currency costs execution_timing primary_metric anchor_date dates components requires interactions predeclared_grid block_size resamples seed rebalance_bps",
        "plan",
    )
    require(plan["schema"] == "ablation_plan/1.0", "unknown plan schema")
    require(_valid(plan["run_id"], RUN), "invalid run_id")
    for key in ("revision_id", "comparator_series_id"):
        require(_valid(plan[key], IDENT), f"invalid {key}")
    require(_key(plan["run_id"]) != _key(plan["revision_id"]), "journal ID collision")
    for key in ("data_version", "universe", "costs", "execution_timing"):
        text = plan[key]
        require(isinstance(text, str) and text.strip() and len(text) <= 1000, f"invalid {key}")
    require(
        _valid(plan["strategy_version"], re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}")),
        "invalid strategy_version",
    )
    require(_valid(plan["currency"], re.compile(r"[A-Z]{3}")), "invalid currency")
    require(_number(plan["capital"], 1e-8, 10**12 - 1), "invalid starting capital")
    require(_number(plan["rebalance_bps"], 0, 9999), "invalid rebalance_bps")
    require(
        plan["primary_metric"] in ("total_return", "max_drawdown"), "unsupported primary_metric"
    )
    require(type(plan["predeclared_grid"]) is bool, "declare predeclared_grid as a boolean")
    names = plan["components"]
    require(
        isinstance(names, list) and 1 <= len(names) <= 32 and all(_valid(n, NAME) for n in names),
        "declare 1 to 32 component names",
    )
    require(len(set(names)) == len(names), "duplicate component")
    _check_graph(names, plan["requires"])
    check_pairs(plan["interactions"], names)
    _check_dates(plan)


def grid(plan):
    """Several comparisons can reuse one scored trial. Never apply dependency closure."""
    validate(plan)
    pin = digest(plan)
    names = plan["components"]
    trials = {}

    def add(members, label):
        key = tuple(c for c in names if c in members)
        if key not in trials:
            errors = [
                f"{c} requires {other}"
                for c in key
                for other in plan["requires"].get(c, [])
                if other not in key
            ]
            trials[key] = {
                "trial_id": "trial-" + digest([pin, key])[:24],
                "components": list(key),
                "roles": [],
                "status": "invalid" if errors else "missing",
                "problems": errors,
                "metrics": None,
                "run_id": None,
            }
        trials[key]["roles"].append(label)

    add([], "base")
    for i, name in enumerate(names):
        add([name], "add:" + name)
        add(names[: i + 1], "step:" + name)
    add(names, "full")
    for name in names:
        add(set(names) - {name}, "remove:" + name)
    for left, right in plan["interactions"]:
        add([left, right], f"pair:{left}:{right}")
    return list(trials.values())


def _key(name):
    return re.sub("[-_]+", "-", name.lower())


def _rows(raw, plan, label):
    require(
        isinstance(raw, list) and len(raw) == len(plan["dates"]), f"{label}: date count mismatch"
    )
    rows = []
    for day, row in zip(plan["dates"], raw):
        require(
            isinstance(row, list) and len(row) == 4 and row[0] == day,
            f"{label}: misaligned date, expected {day}",
        )
        _, net, exposure, turnover = row
        require(_number(net, -1, 10) and net > -1, f"{label}: invalid net return on {day}")
        require(_number(exposure, 0, 1), f"{label}: exposure outside [0,1] on {day}")
        require(_number(turnover, 0, 10**6), f"{label}: invalid turnover on {day}")
        rows.append(dict(date=day, net_return=net, exposure=exposure, turnover=turnover))
    return rows


def bind(plan, trials, results):
    fields(results, "schema plan_sha256 comparator cash runs", "results")
    require(results["schema"] == "ablation_results/1.0", "unknown results schema")
    require(results["plan_sha256"] == digest(plan), "results belong to another plan")
    data = {key: _rows(results[key], plan, key) for key in ("cash", "comparator")}
    require(
        all(row["exposure"] == row["turnover"] == 0 for row in data["cash"]),
        "cash must have zero exposure and turnover",
    )
    require(isinstance(results["runs"], list), "expected runs list")
    by_id = {trial["trial_id"]: trial for trial in trials}
    used = {_key(key) for key in by_id} | {_key(plan["revision_id"])}
    require(
        len(used) == len(trials) + 1 and _key(plan["run_id"]) not in used, "journal ID collision"
    )
    for record in results["runs"]:
        fields(record, "trial_id components run_id rows", "run")
        key, run = record["trial_id"], record["run_id"]
        require(isinstance(key, str) and key in by_id, "unexpected trial_id")
        trial = by_id[key]
        require(trial["status"] != "invalid", f"invalid component combination for {key}")
        require(key not in data, f"duplicate result for {key}")
        require(record["components"] == trial["components"], f"components differ for {key}")
        require(_valid(run, RUN) and _key(run) not in used, "invalid or reused run_id")
        if "full" in trial["roles"]:
            require(run == plan["run_id"], "full run_id differs from plan")
        else:
            require(_key(run) != _key(plan["run_id"]), "full run_id is reserved")
        used.add(_key(run))
        data[key] = _rows(record["rows"], plan, key)
        trial.update(run_id=run, status="scored", rows_sha256=digest(record["rows"]))
    return data
