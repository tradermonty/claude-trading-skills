"""Paired effects, order-dependent additions and retrospective allocations."""

import math

from ablation_grid import check_pairs
from ablation_stats import contrast, metrics


def matched_rows(target, benchmark, cash, bps):
    """Blend a net comparator sleeve and cash, resetting the sleeve weight each session."""
    available = math.fsum(r["exposure"] for r in benchmark) / len(benchmark)
    if target > available and not math.isclose(target, available, rel_tol=1e-12):
        return None, None  # Do not quietly substitute leverage or an unmatched comparator.
    weight = min(target / available, 1.0) if available else 0.0
    rows = []
    drift = weight  # Start at the target. No assumed entry from some other portfolio.
    for risky, safe in zip(benchmark, cash):
        transfer = abs(weight - drift)
        net = weight * risky["net_return"] + (1 - weight) * safe["net_return"]
        charge = transfer * bps / 10000
        rows.append(
            {
                "date": risky["date"],
                "net_return": net - charge * (1 + net),
                "exposure": weight * risky["exposure"],
                "turnover": transfer + weight * risky["turnover"],
            }
        )
        drift = weight * (1 + risky["net_return"]) / (1 + net)
    return weight, rows


def _effect(label, positive, negative, classification, series, scores, plan):
    """Metric deltas are raw. Flip the primary drawdown contrast so positive means better."""
    record = dict(
        comparison=label, classification=classification, positive=positive, negative=negative
    )
    absent = [key for key in positive + negative if key not in series]
    if absent:
        return dict(record, status="unavailable", unavailable_ids=absent)
    legs = [(1, key) for key in positive] + [(-1, key) for key in negative]
    delta = {}
    for field in scores["comparator"]:
        terms = [(sign, scores[key][field]) for sign, key in legs]
        delta[field] = (
            None if any(x is None for _, x in terms) else math.fsum(sign * x for sign, x in terms)
        )
    interval = contrast(
        [(sign, series[key]) for sign, key in legs],
        plan["primary_metric"],
        block_size=plan["block_size"],
        resamples=plan["resamples"],
        seed=plan["seed"],
    )
    return dict(record, status="scored", delta=delta, **interval)


def _roles(trials):
    return {role: t["trial_id"] for t in trials for role in t["roles"]}


def _design(plan, trials, explore):
    """Describe the planned signed contrasts independently of run availability."""
    names = plan["components"]
    check_pairs(plan["interactions"] + explore, names)
    kind = "declared" if plan["predeclared_grid"] else "exploratory"
    ids = _roles(trials)
    by_members = {frozenset(t["components"]): t["trial_id"] for t in trials}
    previous = ids["base"]
    for name in names:
        step = ids["step:" + name]
        yield "add:" + name, [ids["add:" + name]], [ids["base"]], kind
        yield "step:" + name, [step], [previous], kind
        yield "remove:" + name, [ids["full"]], [ids["remove:" + name]], kind
        previous = step
    for pair in plan["interactions"] + explore:
        a, b = pair
        joint = by_members.get(frozenset(pair), f"unplanned:{a}:{b}")
        yield (
            f"interaction:{a}:{b}",
            [joint, ids["base"]],
            [ids["add:" + a], ids["add:" + b]],
            "exploratory" if pair in explore else kind,
        )


def analyze(plan, trials, data, explore):
    """Return all trials and all contrasts, including unavailable comparisons."""
    series = dict(data)
    scores = {key: metrics(rows) for key, rows in series.items()}
    design = list(_design(plan, trials, explore))
    kind = "declared" if plan["predeclared_grid"] else "exploratory"
    for trial in trials:
        key = trial["trial_id"]
        if key not in series:
            continue
        trial["metrics"] = scores[key]
        weight, fixed = matched_rows(
            scores[key]["mean_exposure"], data["comparator"], data["cash"], plan["rebalance_bps"]
        )
        control = "fixed:" + key
        trial["matched_control"] = {
            "classification": "retrospective",
            "comparator_weight": weight,
            "status": "matched" if fixed else "requires_leverage",
            "metrics": metrics(fixed) if fixed else None,
        }
        if fixed:
            series[control] = fixed
            scores[control] = trial["matched_control"]["metrics"]
        design.extend(
            [
                ("vs_comparator:" + key, [key], ["comparator"], kind),
                ("vs_cash:" + key, [key], ["cash"], kind),
                ("vs_matched:" + key, [key], [control], "retrospective"),
            ]
        )
    effects = [_effect(*item, series, scores, plan) for item in design]
    missing = [t["trial_id"] for t in trials if t["status"] == "missing"]
    invalid = [t["trial_id"] for t in trials if t["status"] == "invalid"]
    return {
        "schema": "ablation_report/1.0",
        "status": "INCOMPLETE" if missing else "COMPLETE",
        "trade_authorization": "NOT_AUTHORIZED",
        "plan": plan,
        "missing_trials": missing,
        "invalid_trials": invalid,
        "comparator": scores["comparator"],
        "cash": scores["cash"],
        "trials": trials,
        "comparisons": effects,
        "interpretation": [
            "Positive estimates favor inclusion. Raw deltas retain the stated metric's sign.",
            "A fixed weight uses the realized full-period average exposure and is retrospective.",
            "Intervals condition on the grid, sample and fixed weights. They are not adjusted for multiple comparisons. Block joins can distort drawdown.",
            "Completeness measures presence of feasible runs only. Supplied net results and common execution assumptions require independent verification.",
        ],
    }
