"""Validate a recorded allocation path against the fixed comparator's aligned closes."""

from __future__ import annotations

import math
import re

import spa_check as C
import spa_engine as E
import spa_scenarios as SC
import spa_series as S

MAX_TIMING_CELLS = 500_000
_REQUIRED = {"fixed_scenario_id", "close_utc", "between_changes", "changes"}
_TIMES = ("information_cutoff", "decision_at", "effective_at")
_CHANGE = {*_TIMES, "weights"}
_CLOCK = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]Z")


def _clock(value):
    return isinstance(value, str) and _CLOCK.fullmatch(value) is not None


def _timestamp(value):
    return (
        isinstance(value, str)
        and len(value) == 20
        and value[10] == "T"
        and S.parse_date(value[:10]) is not None
        and _clock(value[11:])
    )


def _validate(chk, raw, model, dates):
    if not isinstance(raw, dict) or set(raw) not in (_REQUIRED, _REQUIRED | {"close_overrides"}):
        chk.bad(
            "allocation_timing",
            "expected " + ", ".join(sorted(_REQUIRED)) + " and optional close_overrides",
        )
        return False
    before = chk.total
    if not any(
        s["id"] == raw["fixed_scenario_id"]
        and s["source"] == "user"
        and s["selection_status"] == "predeclared"
        for s in model.scenarios
    ):
        chk.bad("allocation_timing.fixed_scenario_id", "must name a predeclared user scenario")
    if model.provenance.get("scenarios", {}).get("fixed_before_outcomes") is not True:
        chk.bad("provenance.scenarios.fixed_before_outcomes", "must be true for allocation timing")
    if raw["between_changes"] != "rebalance_to_last_target":
        chk.bad("allocation_timing.between_changes", "must be rebalance_to_last_target")
    if not _clock(raw["close_utc"]):
        chk.bad("allocation_timing.close_utc", "must be HH:MM:SSZ")
    overrides = raw.get("close_overrides", {})
    if not isinstance(overrides, dict) or any(
        day not in dates or not _clock(clock) for day, clock in overrides.items()
    ):
        chk.bad("allocation_timing.close_overrides", "must map aligned dates to HH:MM:SSZ")
    if not isinstance(raw["changes"], list) or not raw["changes"]:
        chk.bad("allocation_timing.changes", "must be a non-empty array")
    return chk.total == before


def _valid_times(chk, row, path, previous):
    for key in _TIMES:
        if not _timestamp(row[key]):
            chk.bad(path + "." + key, "must be YYYY-MM-DDTHH:MM:SSZ")
            return False
    # Fixed-width, whole-second UTC strings have the same lexical and chronological order.
    if not row["information_cutoff"] <= row["decision_at"] <= row["effective_at"]:
        chk.bad(path, "requires information_cutoff <= decision_at <= effective_at")
        return False
    if previous and any(row[k] <= previous[k] for k in ("decision_at", "effective_at")):
        chk.bad(path, "decision_at and effective_at must each strictly increase")
        return False
    return True


def _weights(chk, raw, path, ctx):
    if not isinstance(raw, dict) or set(raw) != set(ctx.sleeve_ids):
        chk.bad(path, "must name exactly the declared sleeves including any cash sleeve")
        return None
    if not all(C.is_number(w) for w in raw.values()):
        chk.bad(path, "every weight must be a finite number")
        return None
    # Reject impossible individual weights before fsum can overflow on their total.
    if any(w > SC.LEVERAGE_CAP for w in raw.values()):
        chk.err("leverage_not_supported", path, "a weight exceeds 100%")
        return None
    return SC._check_weights(chk, raw, path, ctx)


def read_timing(chk, raw, model):
    """Called after alignment, scenario expansion and ordinary manifest validation."""
    if len(model.dates) * len(model.sleeve_ids) > MAX_TIMING_CELLS:
        chk.err(
            "analysis_too_large",
            "allocation_timing",
            f"timing exceeds {MAX_TIMING_CELLS} aligned date-sleeve cells",
        )
        return None
    dates = {day.isoformat(): t for t, day in enumerate(model.dates)}
    if not _validate(chk, raw, model, dates):
        return None
    overrides = dict(raw.get("close_overrides", {}))
    schedule = E.rebalance_schedule(
        model.rebalance, model.dates, model.calendar, set(model.explained)
    )
    ctx = SC.Context(
        model.sleeve_ids,
        model.strategy_sleeves,
        model.cash_id,
        model.passive_id,
        model.tolerances["weight_sum_tolerance"],
        model.capital,
    )
    changes = []
    for i, row in enumerate(raw["changes"]):
        path = f"allocation_timing.changes[{i}]"
        if not isinstance(row, dict) or set(row) != _CHANGE:
            chk.bad(path, "expected " + ", ".join(sorted(_CHANGE)))
            return None
        if not _valid_times(chk, row, path, changes[-1] if changes else None):
            return None
        day = row["effective_at"][:10]
        t = dates.get(day)
        if (i == 0 and t != 0) or (i > 0 and t not in schedule):
            chk.bad(
                path + ".effective_at",
                "first change must be at the aligned anchor and later changes at scheduled "
                "rebalance closes with a following return",
            )
            return None
        if row["effective_at"][11:] != overrides.get(day, raw["close_utc"]):
            chk.bad(path + ".effective_at", "must match the declared UTC close for this date")
            return None
        weights = _weights(chk, row["weights"], path + ".weights", ctx)
        if weights is None:
            return None
        changes.append(
            {
                **row,
                "t": t,
                "weights": weights,
                "declared_weight_total": math.fsum(row["weights"].values()),
            }
        )
    return {**raw, "close_overrides": overrides, "changes": changes}
