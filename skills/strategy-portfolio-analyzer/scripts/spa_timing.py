"""Offline allocation-timing diagnostics, isolated from fixed-scenario selection and exports."""

from __future__ import annotations

import math

import spa_engine as E
from spa_timing_csv import Tables

_PAIRS = (("recorded", "fixed"), ("hindsight", "fixed"), ("recorded", "hindsight"))


def _closes(sim):
    # A rebalance row supersedes the drift row at the same close.
    rows = {r["t"]: r for r in sim["rows"]}
    return [rows[t] for t in range(len(sim["nav"]))]


def _average(closes):
    # Include funding, exclude the last close: each exposure earns exactly one return.
    count = len(closes) - 1
    n = len(closes[0]["weights"])
    means = [math.fsum(closes[t]["weights"][i] for t in range(count)) / count for i in range(n)]
    total = math.fsum(means)
    return [x / total for x in means]


def _summary(name, sim):
    net = sim["nav"][-1]
    gross = sim["nav_before_costs"][-1]
    return {
        "retrospective": name == "hindsight",
        "terminal_nav": net,
        "terminal_nav_before_costs": gross,
        "turnover_one_way": math.fsum(sim["turnover"]),
        "incremental_cost": math.fsum(sim["costs"]),
        "cost_drag": gross - net,
    }


def _pnl(sim, closes, t, returns):
    if t == 0:
        return [0.0] * len(returns), 0.0
    # Pro-rata charges leave the weights unchanged. Use the prior post-trade
    # weights even on a date when a new target takes effect.
    prior = closes[t - 1]
    gross = sim["nav_before_costs"][t - 1]
    weighted = [w * r[t - 1] for w, r in zip(prior["weights"], returns)]
    carry = (gross - prior["nav_post"]) * math.fsum(weighted)
    return [gross * x for x in weighted], carry


def _residual(observed, components, tolerance, scale, where):
    residual = math.fsum(
        (
            observed,
            -components["gross_invested"],
            -components["gross_cash"],
            components["incremental_cost_difference"],
            components["cost_carry_difference"],
        )
    )
    if not math.isfinite(residual) or abs(residual) > tolerance * scale:
        raise E.ReconciliationError("allocation timing bridge failed at " + str(where))
    return residual


def _comparison(model, sims, closes, tables, first, second):
    name = first + "_minus_" + second
    a, b = sims[first], sims[second]
    left, right = closes[first], closes[second]
    returns = [model.returns[sid] for sid in model.sleeve_ids]
    cash = model.sleeve_ids.index(model.cash_id) if model.cash_id else None
    tolerance = model.tolerances["reconciliation_rel"]
    columns = {
        key: []
        for key in (
            "gross_invested",
            "gross_cash",
            "incremental_cost_difference",
            "cost_carry_difference",
        )
    }
    gap = 0.0
    peak = previous = model.capital
    for t in range(len(model.dates)):
        pnl_a, carry_a = _pnl(a, left, t, returns)
        pnl_b, carry_b = _pnl(b, right, t, returns)
        pnl = [x - y for x, y in zip(pnl_a, pnl_b)]
        daily = {
            "gross_invested": math.fsum(x for i, x in enumerate(pnl) if i != cash),
            "gross_cash": pnl[cash] if cash is not None else 0.0,
            "incremental_cost_difference": a["costs"][t] - b["costs"][t],
            "cost_carry_difference": carry_a - carry_b,
        }
        for key, value in daily.items():
            columns[key].append(value)
        prior_gap = gap
        gap = left[t]["nav_post"] - right[t]["nav_post"]
        change = gap - prior_gap
        gross = max(a["nav_before_costs"][t], b["nav_before_costs"][t])
        residual = _residual(change, daily, tolerance, max(previous, gross), t)
        tables.bridge(t, name, daily, pnl, change, gap, residual)
        peak = max(peak, gross)
        previous = gross

    totals = {key: math.fsum(values) for key, values in columns.items()}
    return {
        "retrospective": "hindsight" in (first, second),
        "terminal_wealth_difference": gap,
        **totals,
        "residual": _residual(gap, totals, tolerance, peak, "terminal"),
    }


def analyze(model, fixed, funding_weights, run, fees):
    """Run both controls with the fixed comparator's calendar, costs and funding source."""
    config = model.allocation_timing
    ids = model.sleeve_ids
    targets = {row["t"]: [row["weights"][s] for s in ids] for row in config["changes"]}
    recorded = run(targets.pop(0), funding_weights, record=True, target_changes=targets)
    closes = {"fixed": _closes(fixed), "recorded": _closes(recorded)}
    mean = _average(closes["recorded"])
    hindsight = run(mean, funding_weights, record=True)
    closes["hindsight"] = _closes(hindsight)
    sims = {"fixed": fixed, "hindsight": hindsight, "recorded": recorded}
    tables = Tables(model)
    for name, sim in sims.items():
        tables.policy(name, sim, closes[name], fees)
    block = {
        **config,
        "averaging": "Equal-weight arithmetic mean of recorded weights entering each aligned return, including drift and cash (full-period hindsight).",
        "average_weights": dict(zip(ids, mean)),
        "policies": {name: _summary(name, sim) for name, sim in sims.items()},
        "comparisons": {
            a + "_minus_" + b: _comparison(model, sims, closes, tables, a, b) for a, b in _PAIRS
        },
    }
    return block, tables.files()
