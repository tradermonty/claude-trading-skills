"""Reconcile paired net reruns without inferring robustness or authorizing trades."""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter
from decimal import Decimal, localcontext

from srt_demo import simulate
from srt_plan import digest, fields, integer, make_result, number, require

EPS = 1e-12
PATH_PRECISION = 34


def _bind(plan, results):
    """Identity problems invalidate a batch. Missing deliveries remain individual gaps."""
    require(isinstance(results, list), "supply a JSON array of results")
    requests = {c["cell_id"]: c["request"] for c in plan["cells"] if c["request"]}
    received = {}
    for result in results:
        require(
            isinstance(result, dict) and isinstance(result.get("cell_id"), str),
            "missing result identity",
        )
        key = result["cell_id"]
        require(key in requests, "unexpected result cell")
        require(key not in received, "duplicate result cell")
        payload = result.get("payload")
        require(isinstance(payload, dict), "missing result payload")
        expected = make_result(requests[key], payload)
        require(digest(result) == digest(expected), "result or request digest mismatch")
        received[key] = result
    return received


def _path(returns):
    # Retain the compounded decimals until the paired threshold check.
    with localcontext() as ctx:
        ctx.prec = PATH_PRECISION
        nav = peak = Decimal(1)
        depth = Decimal(0)
        for rate in returns:
            nav *= 1 + Decimal(str(rate))
            require(math.isfinite(float(nav)) and float(nav) > 0, "invalid_wealth_path")
            peak = max(peak, nav)
            depth = max(depth, 1 - nav / peak)
        return {"total_return": nav - 1, "max_drawdown": depth}


def _report_metrics(metrics):
    """Convert path decimals to JSON numbers while preserving integer counts."""
    return {k: float(v) if isinstance(v, Decimal) else v for k, v in metrics.items()}


def _measure(study, payload):
    fields(payload, "rows round_trips missed_fills", "dated_rerun")
    rows = payload["rows"]
    grid = study["baseline"]
    require(isinstance(rows, list) and len(rows) == len(grid), "incomplete_session_grid")
    require(len(rows) >= study["minimum_sessions"], "insufficient_sessions")
    require(
        integer(payload["round_trips"]) and integer(payload["missed_fills"]), "invalid_fill_counts"
    )
    bps = study["costs"]
    rate = (bps["fee_bps"] + bps["slippage_bps"]) / 10000
    for row, (day, _) in zip(rows, grid):
        require(isinstance(row, list) and len(row) == 5 and row[0] == day, "misaligned_session")
        _, net, traded, held, cost = row
        require(
            number(net, -1, 10)
            and net > -1
            and number(traded, 0, 1e6)
            and number(held, 0, 1)
            and number(cost, 0, 1e6),
            "invalid_net_row",
        )
        require(
            math.isclose(traded * rate, cost, rel_tol=1e-10, abs_tol=EPS), "cost_basis_mismatch"
        )
    metrics = _path(r[1] for r in rows)
    metrics.update(
        turnover=math.fsum(r[2] for r in rows),
        exposure=statistics.fmean(r[3] for r in rows),
        cost_fraction=math.fsum(r[4] for r in rows),
        round_trips=payload["round_trips"],
        missed_fills=payload["missed_fills"],
    )
    return metrics


def _row(cell, result, study, control):
    req = cell["request"]
    row = {k: v for k, v in cell.items() if k != "request"}
    row.update(
        request_sha256=req["request_sha256"] if req else None,
        result_sha256=None,
        status="invalid",
        metrics=None,
        improvement=None,
        delta_vs_base=None,
        performance_loss=None,
        extra_turnover=None,
        extra_cost=None,
        sign_reversal=None,
        meets_minimum=None,
    )
    if req is None:
        return row
    if not result:
        row.update(status="missing", reason="missing_response")
        return row
    row["result_sha256"] = result["result_sha256"]
    data = result["payload"]
    if result["status"] == "failed":
        fields(data, "error", "failure")
        require(
            isinstance(data["error"], str)
            and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", data["error"]),
            "provide a short failure code",
        )
        row.update(status="failed", reason=data["error"])
        return row
    try:
        m = _measure(study, data)
        if study["runner_version"] == "demo-ma-v1":
            # A valid response hash alone cannot detect a cached run under a new label.
            require(data == simulate(study, req), "demo_replay_mismatch")
    except ValueError as exc:
        row.update(status="unscored", reason=str(exc))
        return row
    metric = study["primary_metric"]
    sign = 1 if study["direction"] == "higher" else -1
    with localcontext() as ctx:
        ctx.prec = PATH_PRECISION
        improvement = sign * (m[metric] - control[metric])
        meets_minimum = improvement >= Decimal(str(study["minimum_improvement"]))
    row.update(
        status="completed",
        metrics=_report_metrics(m),
        improvement=float(improvement),
        meets_minimum=meets_minimum,
    )
    return row


def _paired(cells, base):
    for row in cells:
        if row["metrics"] is not None:
            delta = row["improvement"] - base["improvement"]
            row.update(
                delta_vs_base=delta,
                performance_loss=-delta,
                extra_turnover=row["metrics"]["turnover"] - base["metrics"]["turnover"],
                extra_cost=row["metrics"]["cost_fraction"] - base["metrics"]["cost_fraction"],
                sign_reversal=(
                    row["improvement"] != 0
                    and (row["improvement"] < 0) != (base["improvement"] < 0)
                ),
            )


def _parity(study, cells, received):
    base = cells[0]
    if base["metrics"] is None:
        return None, None
    actual = received[base["cell_id"]]["payload"]
    match = all(abs(r[1] - ref[1]) <= EPS for r, ref in zip(actual["rows"], study["baseline"]))
    zero = None
    for row in cells:
        if row["variant"].get("bound") == 0 and row["metrics"] is not None:
            control = received[row["cell_id"]]["payload"]
            zero = all(control[k] == actual[k] for k in ("round_trips", "missed_fills")) and all(
                abs(x - y) <= EPS
                for a, b in zip(actual["rows"], control["rows"])
                for x, y in zip(a[1:], b[1:])
            )
    return match, zero


def _quantile(values, q):
    position = q * (len(values) - 1)
    index = int(position)
    return values[index] + (position - index) * (values[math.ceil(position)] - values[index])


def _noise(rows, minimum, warnings):
    values = sorted(r["improvement"] for r in rows if r["metrics"] and r["variant"]["bound"] > 0)
    ready = len(values) >= minimum
    if rows and not ready:
        warnings.append("insufficient_noise_simulations")
    return {
        "valid": len(values),
        "stdev": statistics.pstdev(values) if ready else None,
        "p05": _quantile(values, 0.05) if ready else None,
        "p50": _quantile(values, 0.5) if ready else None,
    }


def _random(rows, base, minimum, warnings):
    # Keep all seeds visible. Inactive paths are never counted as matched evidence.
    available = [r for r in rows if r["metrics"]]
    valid = [r for r in available if r["metrics"]["round_trips"] and r["metrics"]["exposure"] > 0]
    ready = len(valid) >= minimum
    if rows and not ready:
        warnings.append("insufficient_random_simulations")
    result = {
        "descriptive_only": True,
        "valid": len(valid),
        "inactive": len(available) - len(valid),
        "matched": None,
        "exposure_mismatches": None,
        "trade_count_mismatches": None,
        "base_percentile": None,
        "matched_base_percentile": None,
        "at_least_as_good_fraction": None,
    }
    if base["delta_vs_base"] is None or not rows:
        return result
    exposure = {
        r["cell_id"]
        for r in valid
        if abs(r["metrics"]["exposure"] - base["metrics"]["exposure"]) > EPS
    }
    trades = {
        r["cell_id"] for r in valid if r["metrics"]["round_trips"] != base["metrics"]["round_trips"]
    }
    result.update(
        exposure_mismatches=len(exposure),
        trade_count_mismatches=len(trades),
        matched=len(valid) - len(exposure | trades),
    )

    def empirical(sample):
        score = base["improvement"]
        below = sum(r["improvement"] < score for r in sample)
        ties = sum(r["improvement"] == score for r in sample)
        return 100 * (below + 0.5 * ties) / len(sample), (len(sample) - below) / len(sample)

    if ready:
        result["base_percentile"], result["at_least_as_good_fraction"] = empirical(valid)
        if result["matched"] >= minimum:
            unmatched = exposure | trades
            comparable = [r for r in valid if r["cell_id"] not in unmatched]
            result["matched_base_percentile"] = empirical(comparable)[0]
    return result


def _diagnostics(study, cells, warnings):
    def subset(kind):
        return [r for r in cells if r["variant"]["kind"] == kind and r["status"] != "invalid"]

    neighbors = subset("adjacent_parameter")
    measured = [r for r in neighbors if r["metrics"]]
    passing = sum(r["meets_minimum"] for r in measured)
    minimum = study["minimum_simulations"]
    deterministic = measured + [r for r in subset("execution_delay") if r["metrics"]]
    worst = min(deterministic, key=lambda r: r["improvement"], default=None)
    return {
        "neighbors": {
            "requested": len(neighbors),
            "completed": len(measured),
            "meeting_minimum": passing,
            "fraction_meeting_minimum": passing / len(neighbors)
            if neighbors and len(neighbors) == len(measured)
            else None,
        },
        "worst_case": (
            {
                "cell_id": worst["cell_id"],
                "improvement": worst["improvement"],
                "variant": worst["variant"],
            }
            if worst
            else None
        ),
        "sign_reversals": [r["cell_id"] for r in deterministic if r["sign_reversal"]],
        "noise": _noise(subset("price_noise"), minimum, warnings),
        "random_timing": _random(subset("random_timing"), cells[0], minimum, warnings),
    }


def evaluate(plan, results):
    study = plan["study"]
    received = _bind(plan, results)
    control = _path(r[1] for r in study["comparator"])
    cells = [_row(c, received.get(c["cell_id"]), study, control) for c in plan["cells"]]
    counts = Counter(c["status"] for c in cells)
    gaps = [
        f"{c['cell_id']}:{c['reason']}"
        for c in cells
        if c["status"] not in ("completed", "invalid")
    ]
    match, zero = _parity(study, cells, received)
    if match:
        _paired(cells, cells[0])
    if match is False:
        gaps.append("baseline_path_mismatch")
    if zero is False:
        gaps.append("zero_noise_mismatch")
    diagnostics = _diagnostics(study, cells, gaps)
    status = "BASELINE_MISMATCH" if match is False else ("INCOMPLETE" if gaps else "COMPLETE")
    warnings = list(gaps)
    timing = diagnostics["random_timing"]
    if timing["exposure_mismatches"] or timing["trade_count_mismatches"]:
        warnings.append("random_exposure_or_trade_count_mismatch")
    if timing["matched"] is not None and timing["matched"] < study["minimum_simulations"]:
        warnings.append("insufficient_matched_random_paths")
    if not study["predeclared_grid"]:
        warnings.append("retrospective_grid")
    return {
        "schema": "strategy_robustness_report",
        "schema_version": "1.0",
        **{
            k: plan[k]
            for k in (
                "tool_version",
                "plan_sha256",
                "period",
                "primary_metric",
                "direction",
                "comparator_series_id",
                "runner_version",
                "strategy_version",
                "fold",
                "calendar_sha256",
                "rule_sha256",
                "data_sha256",
                "comparator_sha256",
                "baseline_sha256",
                "costs",
                "price_basis",
                "currency",
                "capital",
                "data_cutoff",
            )
        },
        "run_id": study["run_id"],
        "predeclared_grid": study["predeclared_grid"],
        "minimum_improvement": study["minimum_improvement"],
        "status": status,
        "counts": {
            **plan["counts"],
            "received": len(received),
            **{k: counts[k] for k in ("missing", "failed", "unscored", "completed")},
        },
        "warnings": warnings,
        "baseline_match": match,
        "zero_noise_match": zero,
        "comparator_metrics": _report_metrics(control),
        "cells": cells,
        **diagnostics,
        "trade_authorization": "NOT_AUTHORIZED",
    }
