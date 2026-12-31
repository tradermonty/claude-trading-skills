"""Screen already funded development scenarios. All financial arithmetic comes from SPA."""

from __future__ import annotations

import csv
import json
from collections import Counter

CONTROLS = ("base", "cash_alternative", "passive_alternative")
MEASURES = ("total_return", "sharpe", "max_drawdown", "turnover_annualized", "total_costs")
METRICS = (*MEASURES, "return_count", "start_anchor", "end_date", "periods_per_year")


def _comparison(source):
    if not source:
        return None
    delta = {}
    for key in MEASURES:
        item = source["differences"][key]
        value = item["change"]
        # SPA displays these differences in percentage points, unlike the raw metrics.
        if value is not None and item["unit"] == "percentage_points":
            value = round(value / 100, 12)
        delta[key] = value
    return {"scenario_id": source["scenario_id"], "delta": delta, "stress": source["stress"]}


def _diagnostics(analysis, weights, candidate):
    """Compare with each held non-cash sleeve. Never infer activity from returns."""
    redundancy = analysis["redundancy"]
    activity = redundancy.get("activity")
    held = sorted(
        s["id"] for s in analysis["strategies"] if s["role"] != "cash" and weights[s["id"]] > 0
    )
    flags, correlations = [], {}
    snapshots = redundancy["holdings"]["snapshots"]
    for sid in [candidate, *held]:
        snap = snapshots.get(sid, {})
        if snap.get("status") != "ok" or snap["stale"] or snap["partial"]:
            flags.append(f"uncertain_holdings:{sid}")
    if not activity:
        flags.append("activity_not_supplied")
    elif not activity["fixed_before_outcomes"]:
        flags.append("activity_retrospective")

    def peers(section):
        pairs = {}
        for pair in section.get("pairs", []):
            a, b = pair["a"], pair["b"]
            if candidate in (a, b):
                pairs[b if a == candidate else a] = pair
        return pairs

    returns, active = peers(redundancy["returns"]), peers(activity or {})
    for sid in held:
        pair = returns[sid]
        if pair["class"] != "none":
            flags.append(f"{pair['class']}:{sid}")
        row = {
            "full": pair["correlation"],
            "class": pair["class"],
            "both_active": None,
            "unknown_days": None,
        }
        if sid in active:
            sample = active[sid]["both_active"]
            row["both_active"] = {"n": sample["n"], **sample["correlation"]}
            row["unknown_days"] = active[sid]["counts"]["unknown"]
            if row["unknown_days"]:
                flags.append(f"unknown_activity:{sid}")
        correlations[sid] = row
    return correlations, flags


def _screen(cell, scenario, plan, analysis):
    screen = plan["screen"]
    metrics = {k: scenario["metrics"][k] if scenario else None for k in METRICS}
    comparisons = {
        k: _comparison(scenario["comparisons"].get(k)) if scenario else None for k in CONTROLS
    }
    result = dict(
        cell,
        metrics=metrics,
        comparisons=comparisons,
        correlations={},
        flags=[],
        reasons=[],
        rank=None,
        status="UNSCORED",
    )
    if not scenario:
        result["reasons"].append("missing_scenario")
        return result
    correlations, flags = _diagnostics(analysis, plan["base_weights"], cell["candidate"])
    result.update(correlations=correlations, flags=flags)
    missing, excluded = [], []
    if not plan["predeclared"] or scenario["selection_status"] != "predeclared":
        excluded.append("retrospective_selection")
    if cell.get("duplicate_input"):
        excluded.append("already_held_input")
    if screen["exclude_clones"] and any(p["class"] != "none" for p in correlations.values()):
        excluded.append("clone_of_held_strategy")
    if metrics["return_count"] < screen["minimum_days"]:
        missing.append("insufficient_days")
    for check in scenario["limit_checks"]:
        if not check["predeclared"]:
            excluded.append("retrospective_limit:" + check["limit"])
        if check["status"] == "breach":
            excluded.append("limit_breach:" + check["limit"])
        elif check["status"] != "within_limit":
            missing.append("limit_untested:" + check["limit"])
    for key in screen["required_comparisons"]:
        comp = comparisons[key]
        if not comp:
            missing.append("missing_comparison:" + key)
            continue
        delta = comp["delta"]
        for name in MEASURES:
            if delta[name] is None or metrics[name] is None:
                missing.append(f"undefined:{key}:{name}")
        if delta["sharpe"] is not None and delta["sharpe"] < screen["min_sharpe_gain"]:
            excluded.append("sharpe_gain_below_minimum:" + key)
        if (
            delta["max_drawdown"] is not None
            and delta["max_drawdown"] > screen["max_drawdown_increase"]
        ):
            excluded.append("drawdown_increase_above_maximum:" + key)
    result["reasons"] = missing + excluded
    if not missing:
        result["status"] = "EXCLUDED" if excluded else "ELIGIBLE"
    return result


def _frontier(eligible, screen, complete):
    def order(row):
        m = row["metrics"]
        values = {"sharpe": -m["sharpe"], "max_drawdown": m["max_drawdown"]}
        return tuple(values[k] for k in screen["order"]) + (row["scenario_id"],)

    # The declared order always places a dominating point earlier. Equal coordinates
    # remain on the frontier together; only the shortlist cap can split such a tie.
    frontier = []
    for row in sorted(eligible, key=order):
        m = row["metrics"]
        for prior in frontier:
            p = prior["metrics"]
            if (
                p["sharpe"] >= m["sharpe"]
                and p["max_drawdown"] <= m["max_drawdown"]
                and (p["sharpe"] > m["sharpe"] or p["max_drawdown"] < m["max_drawdown"])
            ):
                row["status"] = "DOMINATED"
                row["reasons"].append("dominated_by:" + prior["scenario_id"])
                break
        else:
            frontier.append(row)
            row["rank"] = len(frontier)
            if complete and len(frontier) <= screen["shortlist_size"]:
                row["status"] = "SHORTLISTED"
            else:
                row["status"] = "FRONTIER"
                row["reasons"].append("shortlist_cap" if complete else "incomplete_search")
    return [row["scenario_id"] for row in frontier]


def rank(plan, analysis):
    """Keep all planned trials, even when the analyzer could not align the series."""
    scenarios = {row["id"]: row for row in analysis["scenarios"]} if analysis else {}
    rows = [
        _screen(cell, scenarios.get(cell["scenario_id"]), plan, analysis) for cell in plan["cells"]
    ]
    eligible = [r for r in rows if r["status"] == "ELIGIBLE"]
    complete = all(r["status"] != "UNSCORED" for r in rows)
    frontier = _frontier(eligible, plan["screen"], complete)
    shortlist = frontier[: plan["screen"]["shortlist_size"]] if complete else []
    counts = Counter(r["status"] for r in rows)
    return {
        "status": "INCOMPLETE" if not complete else ("SHORTLISTED" if shortlist else "NO_SURVIVOR"),
        "cells": rows,
        "frontier": frontier,
        "shortlist": shortlist,
        "counts": {
            "planned": len(rows),
            "measured": sum(bool(r["metrics"]["return_count"]) for r in rows),
            "unscored": counts["UNSCORED"],
            "excluded": counts["EXCLUDED"],
            "dominated": counts["DOMINATED"],
            "frontier": len(frontier),
            "shortlisted": len(shortlist),
        },
    }


def write_csv(path, report):
    """One row per allocation. Preserve per-window and per-sleeve diagnostics as JSON."""
    fields = (
        "scenario_id",
        "candidate",
        "funding_id",
        "weight",
        "trial_id",
        "run_id",
        "status",
        "rank",
    )
    columns = [*fields, "reasons", "flags", *METRICS, "correlations"]
    for key in CONTROLS:
        columns.extend(f"delta_{m}_vs_{key}" for m in MEASURES)
        columns.append(f"stress_vs_{key}")
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, columns, lineterminator="\n")
        writer.writeheader()
        for cell in report["cells"]:
            row = {k: cell[k] for k in fields}
            row.update(cell["metrics"])
            row["reasons"] = "|".join(cell["reasons"])
            row["flags"] = "|".join(cell["flags"])
            row["correlations"] = json.dumps(cell["correlations"], sort_keys=True)
            for key, comparison in cell["comparisons"].items():
                if comparison:
                    row.update({f"delta_{m}_vs_{key}": v for m, v in comparison["delta"].items()})
                    row[f"stress_vs_{key}"] = json.dumps(comparison["stress"], sort_keys=True)
            writer.writerow(row)
