"""Candidate-specific robustness exchange and threshold checks on non-final observations."""

from __future__ import annotations

import math
import statistics
from decimal import Decimal, localcontext

from rs_common import (
    PATH_PRECISION,
    content,
    digest,
    net_path,
    parse,
    read,
    require,
    sha,
    sibling,
    write,
)

ROBUSTNESS = "strategy-robustness-tester"
GENETIC = "genetic-strategy-search"


def study_plan(cfg, study):
    """Validate every dispatch constraint before a local or external trial is allowed."""
    sibling(ROBUSTNESS, "srt_demo")
    plan = sibling(ROBUSTNESS, "srt_plan").prepare(study)
    dates = plan["period"]
    periods = [cfg["periods"][key] for key in ("development", "validation")]
    require(
        any(p["start"] <= dates["start"] and dates["end"] <= p["end"] for p in periods),
        "robustness study crosses development or validation boundaries",
    )
    for key in ("revision_id", "strategy_version", "costs", "currency"):
        require(study[key] == cfg[key], f"robustness {key} mismatch")
    require(
        study["primary_metric"] == cfg["objective"]
        and study["capital"] == cfg["capital"]
        and study["comparator_series_id"] == cfg["comparator"]
        and study["decision_clock"] == "close"
        and study["fill_clock"] == "next_open",
        "robustness terms mismatch",
    )
    require(study["run_id"] != cfg["run_id"], "reserve a distinct final run")
    return plan


def _study(cfg, inputs, root, item):
    spec = cfg["explore"]
    if cfg["route"] == "genetic":
        study = read(root / item["study"])
        require(
            study["strategy_version"] == study["rule"]["id"] == item["candidate_id"]
            and study["runner_version"] == "gs-hold-v1",
            "wrong genetic rule handoff",
        )
        # The strategy version identifies the reviewed sequence implementation.
        # Preserve the native strategy version (rule fingerprint) as the rule ID.
        return dict(study, strategy_version=cfg["strategy_version"])
    if cfg["route"] == "pool":
        path = spec["studies"].get(item["params"]["scenario_id"])
        if path is None:
            return None
    else:
        path = spec["study"]
    require(sha(inputs / path) == cfg["inputs"][path], "robustness input changed")
    study = read(inputs / path)
    require(study["rule"] == item["params"]["rule"], "changed validation rule")
    return study


def _prepared(cfg, inputs, root, exploration, decisions):
    plans = []
    ids = {
        cfg["run_id"],
        *(e["payload"]["run_id"] for e in exploration["events"] if e["type"] == "run_recorded"),
    }
    requests = {}
    charged = exploration["runs"] + 1
    for item in exploration["candidates"]:
        study = _study(cfg, inputs, root, item)
        if study is None:
            decisions.append(
                {
                    "candidate_id": item["candidate_id"],
                    "scenario_id": item["params"]["scenario_id"],
                    "status": "ELIMINATED",
                    "reasons": ["missing_robustness_study"],
                }
            )
            continue
        plan = study_plan(cfg, study)
        feasible = [c["request"] for c in plan["cells"] if c["request"]]
        for req in feasible:
            require(req["run_id"] not in ids, "validation run ID conflict")
            ids.add(req["run_id"])
        charged += len(feasible)
        require(charged <= cfg["budget"]["runs"], "validation run budget exceeded")
        if cfg["route"] != "genetic" and study["runner_version"] != "demo-ma-v1":
            requests[study["run_id"]] = feasible
        plans.append((item, plan))
    return plans, requests


def _replies(item, plan, external, gs):
    study = plan["study"]
    if study["run_id"] in external:
        return external[study["run_id"]]
    make_result = sibling(ROBUSTNESS, "srt_plan").make_result
    replies = []
    for cell in plan["cells"]:
        request = cell["request"]
        if not request:
            continue
        if gs:
            payload = sibling(GENETIC, "gs_evaluate").sensitivity_payload(
                gs, item["params"]["rule"], gs["validation"], request["variant"]
            )
        else:
            payload = sibling(ROBUSTNESS, "srt_demo").simulate(study, request)
        replies.append(make_result(request, payload))
    return replies


def _reasons(report, checks, comparator, replies):
    if report["status"] != "COMPLETE" or report["baseline_match"] is not True:
        return [report["status"], *report["warnings"]]
    # Random timing is a control, not another candidate. Out-of-domain neighbors
    # are documented in the report and never satisfy a required perturbation.
    if any(
        c["status"] == "invalid" and c["reason"] != "outside_parameter_bounds"
        for c in report["cells"]
    ):
        return ["unsupported_stress_case"]
    tests = [
        c
        for c in report["cells"]
        if c["status"] == "completed" and c["variant"]["kind"] != "random_timing"
    ]
    if not any(
        c["variant"]["kind"] in ("execution_delay", "adjacent_parameter")
        or c["variant"].get("bound", 0) > 0
        for c in tests
    ):
        return ["no_feasible_stress_test"]
    reasons = []
    # The tester validates cell bindings, but its JSON metrics have already
    # been rounded to floats. Apply the sequence's own limits to dated paths.
    received = {r["cell_id"]: r["payload"] for r in replies}
    limits = {key: Decimal(str(value)) for key, value in checks.items()}
    eps = limits["tolerance"]
    with localcontext() as ctx:
        ctx.prec = PATH_PRECISION
        control, _ = net_path(row[1] for row in comparator)
        for cell in tests:
            key = cell["cell_id"]
            total, depth = net_path(row[1] for row in received[key]["rows"])
            if total + eps < limits["min_return"]:
                reasons.append(key + ":min_return")
            if depth > limits["max_drawdown"] + eps:
                reasons.append(key + ":max_drawdown")
            if not cell["meets_minimum"] or total - control + eps < limits["min_improvement"]:
                reasons.append(key + ":min_improvement")
    return reasons


def _journal_events(path, replies):
    events = [parse(line) for line in content(path / "journal-events.jsonl").splitlines()]
    received = {r["run_id"]: r for r in replies}
    for event in events:
        run = event["payload"]
        if event["type"] != "run_recorded" or run["status"] != "scored":
            continue
        rates = [row[1] for row in received[run["run_id"]]["payload"]["rows"]]
        mean, stdev = statistics.fmean(rates), statistics.stdev(rates)
        if stdev > max(1e-15, abs(mean) * 1e-12):
            run["sharpe"] = {
                "unit": "annualized",
                "periods_per_year": 252,
                "value": math.sqrt(252) * mean / stdev,
            }
    return events


def _score(cfg, item, plan, path, replies):
    report = sibling(ROBUSTNESS, "srt_evaluate").evaluate(plan, replies)
    path.mkdir(exist_ok=False, parents=True)
    write(path / "plan.json", plan)
    write(path / "results.json", replies)
    report["evidence"] = sibling(ROBUSTNESS, "srt_evidence").write_evidence(path, plan, report)
    write(path / "robustness.json", report)
    events = _journal_events(path, replies)
    reasons = _reasons(report, cfg["checks"], plan["study"]["comparator"], replies)
    decision = {
        "candidate_id": item["candidate_id"],
        "scenario_id": item["params"].get("scenario_id"),
        "run_id": report["run_id"],
        "status": "ELIMINATED" if reasons else "SURVIVED",
        "reasons": reasons,
        "counts": report["counts"],
        "report_sha256": digest(report),
    }
    if reasons:
        return decision, events, None
    baseline = report["cells"][0]
    baseline_run = next(
        e["payload"] for e in events if e["payload"].get("run_id") == report["run_id"]
    )
    metrics = {k: baseline["metrics"][k] for k in ("total_return", "max_drawdown")}
    metrics["improvement"] = baseline["improvement"]
    survivor = {
        "candidate_id": item["candidate_id"],
        "params": item["params"],
        "run_id": report["run_id"],
        "metrics": metrics,
        "sharpe": baseline_run.get("sharpe", {}).get("value"),
        "validation_plan_sha256": plan["plan_sha256"],
    }
    return decision, events, survivor


def validate(cfg, inputs, out, exploration):
    """Pause before any dispatch when a non-built-in runner needs to respond."""
    decisions, events, candidates = [], [], []
    root = out.parent / "explore" / "genetic"
    plans, requests = _prepared(cfg, inputs, root, exploration, decisions)
    replies_file = inputs / "replies.json"
    if requests and not replies_file.exists():
        return {
            "waiting": True,
            "request": {
                "schema": "research_validation_requests",
                "schema_version": "1.0",
                "requests": requests,
            },
        }
    external = read(replies_file) if replies_file.exists() else {}
    require(
        isinstance(external, dict) and external.keys() == requests.keys(),
        "expected replies keyed by requested study run IDs",
    )
    gs = read(root / "search-plan.json") if cfg["route"] == "genetic" else None
    runs = 0
    for i, (item, plan) in enumerate(plans):
        replies = _replies(item, plan, external, gs)
        decision, rows, survivor = _score(cfg, item, plan, out / f"study-{i:03}", replies)
        runs += plan["counts"]["requested"]
        decisions.append(decision)
        events.extend(rows)
        if survivor:
            candidates.append(survivor)
    candidates.sort(
        key=lambda c: (
            -c["metrics"]["improvement"],
            c["metrics"]["max_drawdown"],
            c["candidate_id"],
            c["run_id"],
        )
    )
    return {"candidates": candidates, "runs": runs, "decisions": decisions, "events": events}
