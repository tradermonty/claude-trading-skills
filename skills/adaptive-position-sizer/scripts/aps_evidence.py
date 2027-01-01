"""Matched account comparisons and inference on the final, dated holdout."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from fractions import Fraction
from statistics import fmean, quantiles

from aps_replay import replay

CONTROLS = ("fixed", "rule", "matched")
POLICIES = (*CONTROLS, "ridge")


def sharpe(returns):
    if len(returns) < 2:
        return None
    mean = fmean(returns)
    variance = math.fsum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    if variance <= 1e-30:
        return None
    return math.sqrt(252 / variance) * mean


def _risk_fraction(value):
    """Use the recorded decimal value, preserving already exact means."""
    return value if isinstance(value, Fraction) else Fraction(str(value))


def performance(daily, decisions):
    returns = [d["net_return"] for d in daily]
    wealth = peak = 1.0
    drawdown = 0.0
    for value in returns:
        wealth *= 1 + value
        peak = max(peak, wealth)
        drawdown = max(drawdown, 1 - wealth / peak)
    growth = wealth ** (252 / len(returns)) - 1
    # Converting a float mean after aggregation can move it across the tolerance.
    total_risk = sum(_risk_fraction(row["effective_risk_pct"]) for row in decisions)
    return {
        "sessions": len(daily),
        "signals": len(decisions),
        "missed": sum(row["shares"] == 0 for row in decisions),
        "sharpe": sharpe(returns),
        "cagr": growth,
        "max_drawdown": drawdown,
        "calmar": growth / drawdown if drawdown else None,
        "risk_pct": total_risk / len(decisions) if decisions else Fraction(0),
        "peak_open_risk_pct": max(day["open_risk_pct"] for day in daily),
        "peak_exposure_pct": max(day["peak_exposure_pct"] for day in daily),
        "mean_exposure_pct": fmean(day["exposure_pct"] for day in daily),
        "turnover": math.fsum(day["turnover"] for day in daily),
        "costs": math.fsum(day["costs"] for day in daily),
    }


def paired_interval(fixed, ridge, config):
    """Circular moving blocks. Both arms draw the same contiguous sessions."""
    if [r["date"] for r in fixed] != [r["date"] for r in ridge]:
        raise ValueError("unpaired dates")
    n, block = len(fixed), config["block_sessions"]
    count = config["bootstrap_samples"]
    rng = random.Random(config["seed"])
    diffs = []
    if n >= 2 * block:
        for _ in range(count):
            indices = []
            while len(indices) < n:
                start = rng.randrange(n)
                indices.extend((start + i) % n for i in range(block))
            a, b = (sharpe([d[i]["net_return"] for i in indices[:n]]) for d in (fixed, ridge))
            if a is not None and b is not None:
                diffs.append(b - a)
    low = high = None
    if len(diffs) >= 0.95 * count:
        cuts = quantiles(diffs, n=40, method="inclusive")
        low, high = cuts[0], cuts[-1]
    return {
        "lower": low,
        "upper": high,
        "valid": len(diffs),
        "requested": count,
        "block_sessions": block,
    }


def shuffle(signals, sessions, marks, config, predictions, observed):
    """Diagnostic for within-timestamp allocation only. Preserve every fallback."""
    by_time = defaultdict(list)
    original = {}
    for s in signals:
        sid = s["signal_id"]
        pred = predictions[sid]
        original[sid] = pred["multiplier"]
        if not s["blocked"] and not pred["reason"]:
            by_time[s["decision_at"]].append(sid)
    groups = [ids for ids in by_time.values() if len({original[key] for key in ids}) > 1]
    rng = random.Random(config["seed"])
    scores = []
    seen = set()
    if groups and observed is not None:
        for _ in range(config["shuffle_samples"]):
            assignment = original.copy()
            for ids in groups:
                values = [original[key] for key in ids]
                rng.shuffle(values)
                assignment.update(zip(ids, values))
            # Store the assignment compactly, including any repeated draws in the percentile.
            seen.add(bytes(int(assignment[key] * 2) for ids in groups for key in ids))
            _, days = replay(signals, sessions, marks, config, assignment)
            value = sharpe([d["net_return"] for d in days])
            if value is not None:
                scores.append(value)
    return {
        "groups": len(groups),
        "distinct": len(seen),
        "valid": len(scores),
        "requested": config["shuffle_samples"],
        "percentile": 100 * sum(v <= observed for v in scores) / len(scores) if scores else None,
    }


def constant_multiplier(rows):
    """Intersect the exact multiplier intervals that reproduce the holdout book.

    With all preceding fills matched, NAV and the non-multiplier caps are the
    same at the next decision. At capacity there is no upper bound, even on
    a tie. A zero fill below capacity still imposes a strict upper bound.
    """
    lower, upper = Fraction(0), None
    for row in rows:
        step = Fraction(row["risk_per_share"]) / Fraction(row["base_risk_dollars"])
        shares = row["shares"]
        lower = max(lower, shares * step)
        if shares < row["capacity_shares"]:
            limit = (shares + 1) * step
            upper = limit if upper is None else min(upper, limit)
    return {
        "feasible": upper is None or lower < upper,
        "lower_inclusive": float(lower),
        "upper_exclusive": None if upper is None else float(upper),
    }


def decide(metrics, interval, config, coverage, varied, *, constant_feasible=False):
    """Insufficient evidence takes precedence over failure to improve."""
    model = metrics["ridge"]
    problems = []
    if config["holdout_used"]:
        problems.append("holdout_reused")
    if not config["complete_opportunities"]:
        problems.append("partial_opportunity_set")
    if model["sessions"] < config["min_sessions"] or any(
        stats["signals"] - stats["missed"] < config["min_trades"] for stats in metrics.values()
    ):
        problems.append("small_sample")
    if coverage < config["min_coverage"] or not coverage:
        problems.append("low_model_coverage")
    if interval["lower"] is None or any(m["sharpe"] is None for m in metrics.values()):
        problems.append("undefined_inference")
    risk = _risk_fraction(model["risk_pct"])
    tolerance = _risk_fraction(config["risk_tolerance"])
    for key in CONTROLS:
        control = _risk_fraction(metrics[key]["risk_pct"])
        if not control or abs(risk - control) > control * tolerance:
            problems.append(f"risk_mismatch_{key}")
    if problems:
        return "INCONCLUSIVE", problems
    if constant_feasible:
        problems.append("constant_multiplier")
    elif not varied:
        problems.append("insufficient_size_variation")
    if interval["lower"] <= 0:
        problems.append("uncertain_sharpe_gain")
    if model["max_drawdown"] > metrics["fixed"]["max_drawdown"]:
        problems.append("deeper_drawdown")
    for key in CONTROLS:
        if model["sharpe"] - metrics[key]["sharpe"] <= config["min_sharpe_gain"]:
            problems.append(f"no_increment_over_{key}")
    return ("KEEP_FIXED" if problems else "FORWARD_TEST_CANDIDATE"), problems
