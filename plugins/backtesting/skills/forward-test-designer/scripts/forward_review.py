"""Compare recorded signals with a frozen plan. Research state and operating goals stay apart."""

from __future__ import annotations

import math
from collections import Counter
from datetime import timedelta

from forward_inputs import STATUSES, check_plan, check_review, day, digest, require, tidy
from forward_stats import decide


def _share(part, whole):
    return part / whole if whole else None


def _coverage(rows):
    count = Counter(row[3] for row in rows)
    filled = count["closed"] + count["open"]
    decided = filled + count["unfilled"]
    return {
        "eligible_signals": len(rows),
        **{status: count[status] for status in STATUSES},
        "decision_rate": _share(decided, len(rows)),
        "fill_rate": _share(filled, decided),
        "complete_rate": _share(count["closed"], len(rows) - count["open"]),
    }


def _windows(rows, start, as_of, weeks):
    span = 7 * weeks
    out = []
    for index in range((as_of - start).days // span + 1):
        first = start + timedelta(days=index * span)
        last = first + timedelta(days=span - 1)
        inside = [r for r in rows if first <= day(r[1], "date") <= last]
        out.append(
            {
                "start": first.isoformat(),
                "end": last.isoformat(),
                "finished": last <= as_of,
                **_coverage(inside),
            }
        )
    return out


def _events(rows):
    """Mean outcome per event. An event waits until none of its signals is open."""
    waiting = {row[2] for row in rows if row[3] == "open"}
    events = {}
    for _, _, event, status, outcome in rows:
        if status == "closed" and event not in waiting:
            events.setdefault(event, []).append(outcome)
    return [math.fsum(v) / len(v) for v in events.values()]


def _objectives(design, metrics):
    out = []
    for item in design["operating_objectives"]:
        value = metrics.get(item["metric"])
        if value is None:
            state = "NOT_REPORTED"
        elif item["direction"] == "at_least":
            state = "MET" if value >= item["target"] else "UNMET"
        else:
            state = "MET" if value <= item["target"] else "UNMET"
        out.append({**item, "value": value, "state": state})
    return out


def _blockers(design, metrics, coverage, windows):
    """Risk limits come first, then records too incomplete for any test."""
    breached, gaps = [], []
    for item in design["risk_limits"]:
        value = metrics.get(item["metric"])
        if value is None:
            gaps.append(f"risk metric {item['metric']} is not reported")
        elif value > item["at_most"]:
            breached.append(f"{item['metric']} is {value:g}, limit {item['at_most']:g}")
    minimum = design["coverage"]["minimum_complete_rate"]
    checked = [("overall", coverage)]
    checked += [(f"window from {w['start']}", w) for w in windows if w["finished"]]
    for name, part in checked:
        rate = part["complete_rate"]
        if rate is not None and rate < minimum:
            gaps.append(f"complete records {rate:.1%} {name}, minimum {minimum:.1%}")
    if breached:
        return "STOP_RISK_LIMIT", breached
    return ("REPAIR_DATA", gaps) if gaps else (None, [])


def _test(plan, look, means):
    n = len(means)
    mean = math.fsum(means) / n
    error = math.sqrt(math.fsum((x - mean) ** 2 for x in means) / (n - 1) / n)
    require(error > 1e-12 * max(1, abs(mean)), "all event outcomes are equal: check the records")
    design, cut = plan["design"], look["critical_t"]
    worthwhile, alternative = design["effects"]["worthwhile"], design["test"]["alternative"]
    return {
        "look": look["look"],
        "independent_events": n,
        "mean": mean,
        "standard_error": error,
        "critical_t": cut,
        "limits": [mean - cut * error, mean + cut * error],
        "decision": decide(mean, error, cut, worthwhile, alternative),
    }


def _research_state(plan, review, means, deadline):
    looks = plan["looks"]
    reached = [k for k in looks if k["independent_events"] <= len(means)]
    due = [k for k in reached if k["look"] > review["looks_tested"]]
    late = day(review["as_of"], "as_of") >= deadline
    if not due:
        require(review["looks_tested"] < len(looks), "every planned look was already used")
        target = looks[review["looks_tested"]]["independent_events"]
        reason = f"{len(means)} independent events, the next look needs {target}"
        return ("TOO_FEW_OBSERVATIONS" if late else "KEEP_COLLECTING"), reason, None
    result = _test(plan, due[-1], means)
    if result["decision"] != "UNDECIDED":
        return result["decision"], f"decided at look {result['look']}", result
    reason = f"look {result['look']} does not decide"
    if result["look"] == len(looks):
        return "INCONCLUSIVE", reason, result
    return ("TOO_FEW_OBSERVATIONS" if late else "KEEP_COLLECTING"), reason, result


def make_review(plan, review, *, incomplete_sessions=False, pending_sessions=False):
    """A session-level data gap can block a look, but never suppress a risk stop."""
    check_plan(plan)
    require(plan["looks"], f"a {plan['status']} plan has no look to review")
    start, last_signal_day, deadline = check_review(review, plan)
    design = plan["design"]
    rows, metrics = review["records"], review["metrics"]
    coverage = _coverage(rows)
    windows = _windows(rows, start, last_signal_day, design["coverage"]["window_weeks"])
    means = _events(rows)
    state, reasons = _blockers(design, metrics, coverage, windows)
    if incomplete_sessions and state != "STOP_RISK_LIMIT":
        state = "REPAIR_DATA"
        reasons.append("resolve incomplete or inconsistent session evidence before testing")
    if pending_sessions and state is None:
        state = "KEEP_COLLECTING"
        reasons = ["wait for scheduled session evidence before testing"]
    tested = None
    if state is None:
        state, reason, tested = _research_state(plan, review, means, deadline)
        reasons = [reason]
    weeks = ((last_signal_day - start).days + 1) / 7
    goals = _objectives(design, metrics)
    met = [goal["state"] for goal in goals]
    overall = "UNMET" if "UNMET" in met else "MET" if set(met) == {"MET"} else "NOT_REPORTED"
    result = {
        "schema": "forward_test_review_result/1.0",
        "plan_sha256": plan["plan_sha256"],
        "review_sha256": digest(review),
        "as_of": review["as_of"],
        "timing": plan["timing"]["label"],
        "research_state": state,
        "reasons": reasons,
        "action": {rule["state"]: rule["action"] for rule in plan["rules"]}[state],
        "operating_state": overall,
        "operating_objectives": goals,
        "test": tested,
        "looks_tested": tested["look"] if tested else review["looks_tested"],
        "independent_events": len(means),
        "elapsed_weeks": weeks,
        "expected_events_by_now": plan["looks"][-1]["independent_events"]
        * weeks
        / plan["looks"][-1]["weeks"],
        "coverage": coverage,
        "windows": windows,
        "reopen_when": design["reopen_when"],
        "authorization": "RESEARCH_ONLY",
    }
    return tidy(result)
