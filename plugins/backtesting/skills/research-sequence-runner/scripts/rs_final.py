"""A single, explicitly released handoff to a trusted offline evaluator."""

from __future__ import annotations

import math
import statistics
from datetime import date, timedelta
from decimal import Decimal, localcontext

from rs_common import PATH_PRECISION, digest, net_path, require
from rs_plan import keys, number

DENIED = "NOT_AUTHORIZED"
IDENTITY = "run_id candidate_id strategy_version data_version final_data_sha256 runner"


def freeze(cfg, winner, registration):
    """The external interface receives one immutable claim, never a runner command."""
    binding = {
        key: cfg[key]
        for key in (
            "plan_sha256",
            "execution_id",
            "revision_id",
            "run_id",
            "scope",
            "strategy_version",
            "data_version",
            "final_data_sha256",
            "runner",
            "seed",
            "currency",
            "clock",
            "calendar",
            "decision_inputs",
            "capital",
            "costs",
            "objective",
            "checks",
            "comparator",
            "final_checks",
        )
    }
    record = {
        **binding,
        "schema": "frozen_research_claim",
        "schema_version": "1.0",
        "candidate_id": winner["candidate_id"],
        "parameters": winner["params"],
        "validation_run": winner["run_id"],
        "selection_sha256": digest(winner),
        "trial_id": registration["trial_id"],
        "period": cfg["periods"]["final"],
        "trade_authorization": DENIED,
    }
    return {**record, "claim_sha256": digest(record)}


def request(frozen, view):
    envelope = {
        "schema": "research_final_request",
        "schema_version": "1.0",
        "claim": frozen,
        "access": view,
        "expected_result": "research_final_result",
        "trade_authorization": DENIED,
    }
    return {**envelope, "request_sha256": digest(envelope)}


def dates(claim):
    """Return dates exclude the initial capital anchor."""
    day = date.fromisoformat(claim["period"]["start"])
    end = date.fromisoformat(claim["period"]["end"])
    holidays = set(claim["calendar"]["holidays"])
    while day < end:
        day += timedelta(days=1)
        if day.weekday() < 5 and day.isoformat() not in holidays:
            yield day.isoformat()


def _series(rows, expected):
    require(isinstance(rows, list), "Expected dated rows")
    if not rows:
        return []
    require(len(rows) == len(expected), "Incomplete final calendar")
    values = []
    for item, day in zip(rows, expected):
        require(isinstance(item, list) and len(item) == 2 and item[0] == day, "Wrong final dates")
        number(item[1], -1, 10, "net decimal return")
        require(item[1] > -1, "Invalid net path")
        values.append(item[1])
    return values


def _score(claim, result):
    expected = list(dates(claim))
    net = _series(result["net"], expected)
    comparator = _series(result["comparator"], expected)
    reported = result["metrics"]
    require(
        isinstance(reported, dict)
        and set(reported) <= {"total_return", "max_drawdown", "improvement"},
        "Unknown final metric",
    )
    for key, value in reported.items():
        number(value, -1e12, 1e12, key)
    if not net:
        return {}, None
    with localcontext() as ctx:
        ctx.prec = PATH_PRECISION
        total, depth = net_path(net)
        metrics = {"total_return": total, "max_drawdown": depth}
        if comparator:
            improvement = total - net_path(comparator)[0]
            metrics["improvement"] = improvement
            # The auditor checks the reported return and drawdown separately.
            if "improvement" in reported:
                error = Decimal(str(reported["improvement"])) - improvement
                require(
                    abs(error) <= Decimal(str(claim["checks"]["tolerance"])),
                    "Reported final metric differs from dated series",
                )
    std = statistics.stdev(net) if len(net) > 1 else 0
    sharpe = statistics.mean(net) * math.sqrt(252) / std if std > 1e-15 else None
    return {key: float(value) for key, value in metrics.items()}, sharpe


def verify(requested, reply):
    """Reject cross-run artifacts. Missing series stay missing for the auditor."""
    keys(
        reply,
        IDENTITY
        + " schema schema_version request_sha256 status net comparator metrics evidence result_sha256",
        "final reply",
    )
    raw = {k: v for k, v in reply.items() if k != "result_sha256"}
    require(reply["result_sha256"] == digest(raw), "Changed final result")
    claim = requested["claim"]
    require(
        reply["schema"] == "research_final_result"
        and reply["schema_version"] == "1.0"
        and reply["request_sha256"] == requested["request_sha256"]
        and all(reply[key] == claim[key] for key in IDENTITY.split()),
        "Final reply does not match the frozen request",
    )
    require(isinstance(reply["evidence"], dict), "Invalid final evidence")
    if reply["status"] == "failed":
        require(
            all(reply[k] == [] for k in ("net", "comparator"))
            and reply["metrics"] == reply["evidence"] == {},
            "A failed run cannot carry scored results",
        )
        return reply
    require(reply["status"] == "completed", "Expected completed or failed")
    measured, sharpe = _score(claim, reply)
    return {
        **raw,
        "metrics": measured,
        "sharpe": sharpe,
        "reported_metrics": reply["metrics"],
        "source_sha256": reply["result_sha256"],
    }
