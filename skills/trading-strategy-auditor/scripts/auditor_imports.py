"""JSON evidence imports (plan section 6): trial ledger, perturbation, replay, sensitivity.

Every parser takes the strictly loaded object plus the manifest context and returns
``(value, None)`` or ``(None, reason)``. A reason makes the artifact ``schema_invalid``.
Types are checked before allowlists; bool is never a number; nothing is coerced.
"""

from __future__ import annotations

import math

from auditor_series import parse_date

MAX_ITEMS = 5000
MAX_INT = 10**12
MAX_TEXT = 200
ID_CAP = 120
TRIAL_KINDS = frozenset({"complete", "partial", "unknown"})
SHARPE_UNITS = frozenset({"per_period", "annualized"})
EXEC_KINDS = frozenset({"same_code_replay", "independent_implementation"})
PERTURB_METHODS = frozenset({"shuffle_future_rows", "replace_future_with_noise", "truncate_future"})
VARIANT_KINDS = frozenset(
    {"start_date", "rebalance_month", "adjacent_parameter", "execution_delay", "ablation"}
)


# ---------------------------------------------------------------------------
# Typed readers
# ---------------------------------------------------------------------------


def is_num(v):
    """A finite JSON number; bool is not a number."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    try:
        return math.isfinite(float(v))
    except (OverflowError, ValueError):
        return False


def is_int(v, low=0):
    return isinstance(v, int) and not isinstance(v, bool) and low <= v <= MAX_INT


def is_text(v, cap=MAX_TEXT):
    return isinstance(v, str) and 0 < len(v) <= cap


def enum(v, allowed):
    """Type check first, then the allowlist; an unhashable value is simply not allowed."""
    return isinstance(v, str) and v in allowed


def _obj(v):
    return v if isinstance(v, dict) else None


def header_problem(obj, schema, ctx):
    """None when the common header matches this run, else a short reason."""
    if not isinstance(obj, dict):
        return "document is not an object"
    if obj.get("schema") != schema or not isinstance(obj.get("schema"), str):
        return "wrong schema"
    if obj.get("schema_version") != "1.0" or not isinstance(obj.get("schema_version"), str):
        return "unsupported schema_version"
    if obj.get("run_id") != ctx["run_id"] or not isinstance(obj.get("run_id"), str):
        return "run_id does not match the manifest"
    if obj.get("strategy_version") != ctx["strategy_version"] or not isinstance(
        obj.get("strategy_version"), str
    ):
        return "strategy_version does not match the manifest"
    return None


# ---------------------------------------------------------------------------
# 6.1 Trial ledger
# ---------------------------------------------------------------------------


def _trial(t):
    if not isinstance(t, dict):
        return None
    ok = (
        is_text(t.get("trial_id"), ID_CAP)
        and parse_date(t.get("date")) is not None
        and isinstance(t.get("params"), dict)
        and (t.get("sharpe") is None or is_num(t.get("sharpe")))
        and isinstance(t.get("selected"), bool)
        and (t.get("discarded_reason") is None or isinstance(t.get("discarded_reason"), str))
    )
    if not ok:
        return None
    return {"sharpe": t["sharpe"], "selected": t["selected"], "discarded": t["discarded_reason"]}


def _holdout(h):
    if not isinstance(h, dict):
        return None
    period = h.get("period")
    if period is not None:
        if not isinstance(period, dict):
            return None
        a, b = parse_date(period.get("start")), parse_date(period.get("end"))
        if a is None or b is None or b < a:
            return None
    if not is_int(h.get("access_count")) or not isinstance(h.get("reused"), bool):
        return None
    return {"access_count": h["access_count"], "reused": h["reused"]}


def _ledger_units(obj):
    unit = obj.get("sharpe_unit")
    if not enum(unit, SHARPE_UNITS):
        return None
    ppy = obj.get("periods_per_year")
    if unit == "annualized" and not is_int(ppy, 1):
        return None
    if ppy is not None and not is_int(ppy, 1):
        return None
    return unit, ppy


def _ledger_effective(obj):
    eff, method = obj.get("effective_trials"), obj.get("effective_trials_method")
    if eff is None:
        return (None, None) if method is None or isinstance(method, str) else False
    if not is_num(eff) or eff < 1 or not is_text(method):
        return False
    return eff, method


def parse_trial_ledger(obj, ctx):
    problem = header_problem(obj, "strategy_trial_ledger", ctx)
    if problem:
        return None, problem
    if not enum(obj.get("history_completeness"), TRIAL_KINDS):
        return None, "history_completeness not allowed"
    if not isinstance(obj.get("selection_rule"), str):
        return None, "selection_rule must be text"
    units = _ledger_units(obj)
    eff = _ledger_effective(obj)
    raw = obj.get("trials")
    if units is None or eff is False or not isinstance(raw, list) or len(raw) > MAX_ITEMS:
        return None, "units, effective trials or trial list invalid"
    trials = [_trial(t) for t in raw]
    holdout = _holdout(obj.get("holdout"))
    if any(t is None for t in trials) or holdout is None:
        return None, "a trial or the holdout record is invalid"
    if len([t for t in trials if t["selected"]]) != 1:
        return None, "exactly one trial must be selected"
    return {
        "history_completeness": obj["history_completeness"],
        "sharpe_unit": units[0],
        "periods_per_year": units[1],
        "effective_trials": eff[0],
        "effective_trials_method": eff[1],
        "trials": trials,
        "holdout": holdout,
    }, None


# ---------------------------------------------------------------------------
# Shared: execution record (6.2 and 6.4)
# ---------------------------------------------------------------------------


def _execution(v):
    if not isinstance(v, dict):
        return None
    ok = (
        enum(v.get("kind"), EXEC_KINDS)
        and is_text(v.get("runner"))
        and is_text(v.get("runner_version"))
        and (
            v.get("seed") is None
            or (isinstance(v.get("seed"), int) and not isinstance(v["seed"], bool))
        )
    )
    return {"kind": v["kind"]} if ok else None


# ---------------------------------------------------------------------------
# 6.2 Perturbation
# ---------------------------------------------------------------------------

RESULT_COUNTS = ("decisions_changed", "weights_changed", "nav_changed")


def _perturb_result(r):
    if not isinstance(r, dict):
        return None
    if not all(is_int(r.get(k)) for k in RESULT_COUNTS):
        return None
    first = r.get("first_changed_date")
    if first is not None and parse_date(first) is None:
        return None
    for key in ("max_abs_weight_diff", "max_abs_nav_rel_diff"):
        if not is_num(r.get(key)) or r[key] < 0:
            return None
    zero = all(r[k] == 0 for k in RESULT_COUNTS)
    if zero != (first is None):
        return None
    return {
        "counts": {k: r[k] for k in RESULT_COUNTS},
        "first_changed_date": parse_date(first) if first else None,
        "max_abs_weight_diff": r["max_abs_weight_diff"],
        "max_abs_nav_rel_diff": r["max_abs_nav_rel_diff"],
    }


def _name_list(v, allow_empty):
    if not isinstance(v, list) or len(v) > MAX_ITEMS or (not v and not allow_empty):
        return None
    if not all(is_text(x, ID_CAP) for x in v):
        return None
    return list(v)


def _window_before_cutoff(win, cutoff, lag, cal):
    """True when the window ends before cutoff minus ``lag`` sessions (plan 6.2)."""
    if win["end"] >= cutoff:
        return False
    if cal is None:
        return True
    between = cal.sessions_between(win["end"], cutoff)
    if between is None:
        return False
    after = [s for s in between if s > win["end"]]
    return len(after) >= lag + 1


def _perturbation_contradiction(result, tol, inputs, untested, start, end, ctx):
    """A reason when the document contradicts itself or lies outside the audited period."""
    counts_zero = all(v == 0 for v in result["counts"].values())
    if counts_zero and (
        result["max_abs_weight_diff"] > tol["weight_abs"]
        or result["max_abs_nav_rel_diff"] > tol["nav_rel"]
    ):
        return "a measured difference exceeds the producer's own tolerance but no change is counted"
    if set(inputs) & set(untested):
        return "an input is listed as both perturbed and untested"
    period = ctx.get("period")
    if period and (end < period["start"] or start > period["end"]):
        return "comparison window lies entirely outside the claim period"
    return None


def parse_perturbation(obj, ctx):
    problem = header_problem(obj, "strategy_perturbation_evidence", ctx)
    if problem:
        return None, problem
    ex = _execution(obj.get("execution"))
    cutoff = parse_date(obj.get("cutoff_date"))
    cw = _obj(obj.get("comparison_window"))
    start = parse_date(cw.get("start")) if cw else None
    end = parse_date(cw.get("end")) if cw else None
    lag = obj.get("execution_lag_sessions")
    inputs = _name_list(obj.get("perturbed_inputs"), False)
    untested = _name_list(obj.get("untested_inputs"), True)
    result = _perturb_result(obj.get("result"))
    tol = _obj(obj.get("tolerance"))
    tol_ok = tol is not None and all(
        is_num(tol.get(k)) and tol[k] >= 0 for k in ("weight_abs", "nav_rel")
    )
    if None in (ex, cutoff, start, end, inputs, untested, result) or not tol_ok or not is_int(lag):
        return None, "a perturbation field is missing or invalid"
    if not enum(obj.get("perturbation_method"), PERTURB_METHODS) or end < start:
        return None, "perturbation_method or window invalid"
    if lag != ctx["execution_lag_sessions"]:
        return None, "execution_lag_sessions differs from the declared clock"
    contradiction = _perturbation_contradiction(result, tol, inputs, untested, start, end, ctx)
    if contradiction:
        return None, contradiction
    if not _window_before_cutoff({"end": end}, cutoff, lag, ctx["calendar"]):
        return None, "comparison window does not end before the cutoff minus the lag"
    return {
        "execution_kind": ex["kind"],
        "cutoff_date": cutoff,
        "window": {"start": start, "end": end},
        "perturbed_inputs": inputs,
        "untested_inputs": untested,
        "method": obj["perturbation_method"],
        "result": result,
        "tolerance": {"weight_abs": tol["weight_abs"], "nav_rel": tol["nav_rel"]},
        "calendar_checked": ctx["calendar"] is not None,
    }, None


# ---------------------------------------------------------------------------
# 6.3 Replay
# ---------------------------------------------------------------------------


def _claimed_result(v):
    if not isinstance(v, dict):
        return None
    first = v.get("first_divergence_date")
    if first is not None and parse_date(first) is None:
        return None
    diff = v.get("max_abs_nav_rel_diff")
    if not is_num(diff) or diff < 0:
        return None
    return {
        "first_divergence_date": parse_date(first) if first else None,
        "max_abs_nav_rel_diff": diff,
    }


def _id_or_none(v):
    return v is None or is_text(v, ID_CAP)


def _code_ref_ok(v):
    if v is None:
        return True
    return isinstance(v, dict) and is_text(v.get("repo"), 200) and is_text(v.get("commit"), 64)


def parse_replay(obj, ctx):
    problem = header_problem(obj, "strategy_replay_evidence", ctx)
    if problem:
        return None, problem
    kind = obj.get("replay_kind")
    data_ids = _name_list(obj.get("data_artifact_ids"), True)
    claimed = _claimed_result(obj.get("producer_claimed_result"))
    seed = obj.get("seed")
    ok = (
        enum(kind, EXEC_KINDS)
        and _code_ref_ok(obj.get("code_ref"))
        and _id_or_none(obj.get("code_artifact_id"))
        and _id_or_none(obj.get("environment_artifact_id"))
        and is_text(obj.get("replayed_series_id"), ID_CAP)
        and data_ids is not None
        and claimed is not None
        and (seed is None or (isinstance(seed, int) and not isinstance(seed, bool)))
    )
    if not ok:
        return None, "a replay field is missing or invalid"
    return {
        "replay_kind": kind,
        "replayed_series_id": obj["replayed_series_id"],
        "code_artifact_id": obj.get("code_artifact_id"),
        "environment_artifact_id": obj.get("environment_artifact_id"),
        "data_artifact_ids": data_ids,
        "claimed": claimed,
    }, None


# ---------------------------------------------------------------------------
# 6.4 Sensitivity
# ---------------------------------------------------------------------------


def _variant(v):
    ok = (
        isinstance(v, dict)
        and is_text(v.get("variant_id"), ID_CAP)
        and enum(v.get("kind"), VARIANT_KINDS)
        and isinstance(v.get("description"), str)
        and is_num(v.get("improvement"))
    )
    return {"kind": v["kind"], "improvement": float(v["improvement"])} if ok else None


def parse_sensitivity(obj, ctx):
    problem = header_problem(obj, "strategy_sensitivity_evidence", ctx)
    if problem:
        return None, problem
    raw = obj.get("variants")
    if not isinstance(raw, list) or not raw or len(raw) > MAX_ITEMS:
        return None, "variants must be a non-empty list"
    variants = [_variant(v) for v in raw]
    ok = (
        None not in variants
        and obj.get("primary_metric") == ctx["primary_metric"]
        and isinstance(obj.get("primary_metric"), str)
        and obj.get("comparator_series_id") == ctx["comparator_series_id"]
        and is_num(obj.get("base_improvement"))
        and _execution(obj.get("execution")) is not None
        and isinstance(obj.get("predeclared_grid"), bool)
    )
    if not ok:
        return None, "a sensitivity field is missing, invalid or does not match the claim"
    return {
        "base_improvement": float(obj["base_improvement"]),
        "variants": variants,
        "predeclared_grid": obj["predeclared_grid"],
    }, None
