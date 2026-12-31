"""Net daily observations for fixed holding rules, using the evaluation exchange 1.0."""

from __future__ import annotations

import math
import re
import statistics

from gs_common import digest, require

RUNNER = "gs-hold-v1"
_RESULT_KEYS = (
    "cell_id",
    "trial_id",
    "run_id",
    "runner_version",
    "request_sha256",
    "rule_sha256",
    "data_sha256",
    "calendar_sha256",
    "comparator_sha256",
)


def _index(sessions, day):
    # Session dates are unique and sorted at planning. Search only for the endpoints.
    left, right = 0, len(sessions)
    while left < right:
        mid = (left + right) // 2
        if sessions[mid]["session"] < day:
            left = mid + 1
        else:
            right = mid
    require(left < len(sessions) and sessions[left]["session"] == day, "unknown fold endpoint")
    return left


def _window(plan, fold):
    sessions = plan["sessions"]
    start = _index(sessions, fold["start"])
    end = _index(sessions, fold["end"])
    require(2 <= end - start <= 20000, "fold needs an anchor and 2 to 20000 returns")
    return sessions[start : end + 1]


def _market(window):
    return [
        [s["session"], *s["bar"]] if s["bar"] is not None else [s["session"], None] for s in window
    ]


def _terms(plan, rule, fold):
    return {
        "rule": {
            "id": rule["rule_id"],
            "parameters": {"holding_sessions": rule["holding_sessions"]},
        },
        "runner_version": RUNNER,
        "strategy_version": rule["rule_id"],
        "fold": fold["id"],
        "calendar": plan["calendar"],
        "price_basis": plan["price_basis"],
        "data_cutoff": fold["end"],
        "capital": plan["capital"],
        "currency": plan["currency"],
        "costs": dict(plan["costs"]),
        "decision_clock": "close",
        "fill_clock": "next_open",
        "comparator_series_id": "idle-cash",
        "primary_metric": "total_return",
        "direction": "higher",
    }


def make_request(plan, rule, fold, trial_id, seed):
    """Bind one search trial and fold to a versioned daily evaluation request."""
    require(
        isinstance(trial_id, str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", trial_id),
        "invalid trial ID",
    )
    require(type(seed) is int and seed in plan["seeds"].values(), "unexpected search seed")
    window = _window(plan, fold)
    dates = [s["session"] for s in window]
    # Development has no previously scored baseline. Pin zero-yield cash as
    # both prior and comparator. Handoff replaces the prior with the actual path.
    cash = digest([[d, 0.0] for d in dates[1:]])
    terms = _terms(plan, rule, fold)
    frozen = terms.pop("rule")
    # A caller can mutate the in-memory plan without updating its stored hash.
    # Bind the actual decisions and scoring inputs, keeping data_sha256 OHLC-only
    # for the shared exchange. The final close cannot trigger an in-fold fill.
    decisions = [
        [s["decision_at"], [s["states"][name] for name in rule["conditions"]]] for s in window[:-1]
    ]
    scoring = [plan["annualization"], plan["minimum_round_trips"]]
    key = digest([plan["plan_sha256"], trial_id, seed, rule, fold, decisions, scoring])[:24]
    req = {
        "schema": "strategy_evaluation_request",
        "schema_version": "1.0",
        "plan_sha256": plan["plan_sha256"],
        "cell_id": "gsc-" + key,
        "run_id": "gsr-" + key,
        "trial_id": trial_id,
        "seed": seed,
        "variant": {"kind": "baseline"},
        **terms,
        "period": {"start": dates[0], "end": dates[-1]},
        "cost_basis": "net",
        "rule_sha256": digest(frozen),
        "calendar_sha256": digest(dates),
        "data_sha256": digest(_market(window)),
        "baseline_sha256": cash,
        "comparator_sha256": cash,
    }
    req["request_sha256"] = digest(req)
    return req


def make_result(request, payload):
    """Same wire format and digest as strategy-robustness-tester's make_result."""
    result = {
        "schema": "strategy_evaluation_result",
        "schema_version": "1.0",
        **{k: request[k] for k in _RESULT_KEYS},
        "status": "failed" if "error" in payload else "completed",
        "payload": payload,
    }
    result["result_sha256"] = digest(result)
    return result


def _state(session, conditions):
    states = [session["states"][key] for key in conditions]
    require(
        states and all(s in ("TRUE", "FALSE", "UNKNOWN") for s in states), "invalid signal state"
    )
    if "FALSE" in states:
        return "FALSE"
    return "UNKNOWN" if "UNKNOWN" in states else "TRUE"


def _daily_rows(window, rule, rate):
    """Keep ratios in units of the prior close's wealth. Never open a partial trade."""
    horizon = rule["holding_sessions"]
    rows = []
    ledger = []
    unknown = purged = 0
    due = None
    entry = None
    wealth = 1.0
    for i in range(1, len(window)):
        previous, today = window[i - 1], window[i]
        signal = _state(previous, rule["conditions"])
        unknown += int(signal == "UNKNOWN")
        opening, _, _, close = today["bar"]
        prior = previous["bar"][3]
        turnover = 0.0
        value = 1.0
        if due == i:
            turnover = opening / prior
            value = turnover * (1 - rate)
            trade_return = opening / entry["entry_open"] * (1 - rate) / (1 + rate) - 1
            if not -1 < trade_return < math.inf:
                return {"error": "invalid_net_path"}, {}
            ledger.append(
                {
                    **entry,
                    "exit_session": today["session"],
                    "exit_open": opening,
                    "net_return": trade_return,
                }
            )
            due = None
        elif due is not None:
            value = close / prior
        elif signal == "TRUE":
            if i + horizon >= len(window):
                purged += 1
            else:
                entry = {
                    "decision_at": previous["decision_at"],
                    "entry_session": today["session"],
                    "entry_open": opening,
                }
                due = i + horizon
                turnover = 1 / (1 + rate)
                value = (close / opening) / (1 + rate)
        net = value - 1
        wealth *= 1 + net
        if not (-1 < net <= 10 and turnover <= 1e6 and 0 < wealth < math.inf):
            return {"error": "invalid_net_path"}, {}
        rows.append([today["session"], net, turnover, int(due is not None), turnover * rate])
    payload = {"rows": rows, "round_trips": len(ledger), "missed_fills": 0}
    return payload, {"ledger": ledger, "unknown": unknown, "purged": purged}


def _simulate(plan, rule, fold):
    window = _window(plan, fold)
    if any(s["bar"] is None for s in window):
        return {"error": "missing_price"}, {}
    costs = plan["costs"]
    return _daily_rows(window, rule, (costs["fee_bps"] + costs["slippage_bps"]) / 10000)


def _check_request(plan, request, rule, fold):
    require(isinstance(request, dict), "expected evaluation request")
    expected = make_request(plan, rule, fold, request.get("trial_id"), request.get("seed"))
    require(digest(request) == digest(expected), "evaluation request mismatch")


def evaluate(plan, request, rule, fold):
    """Execute only the local fixed-holding grammar for an intact request."""
    _check_request(plan, request, rule, fold)
    payload, _ = _simulate(plan, rule, fold)
    return make_result(request, payload)


def annualized_sharpe(rates, annualization):
    mean = math.fsum(rates) / len(rates)
    std = math.sqrt(math.fsum((r - mean) ** 2 for r in rates) / (len(rates) - 1))
    # Match the portfolio analyzer's zero-volatility convention, including
    # constant returns separated only by floating-point roundoff.
    return None if std <= max(1e-15, abs(mean) * 1e-12) else math.sqrt(annualization) * mean / std


def _metrics(rows, annualization):
    rates = [row[1] for row in rows]
    sharpe = annualized_sharpe(rates, annualization)
    peak = nav = 1.0
    depth = 0.0
    for r in rates:
        nav *= 1 + r
        peak = max(peak, nav)
        depth = max(depth, 1 - nav / peak)
    return {"sessions": len(rows), "sharpe": sharpe, "drawdown": depth, "total_return": nav - 1}


def verify(plan, request, rule, fold, result):
    """Replay each dated net row. A valid failure stays unscored."""
    _check_request(plan, request, rule, fold)
    require(
        isinstance(result, dict) and isinstance(result.get("payload"), dict),
        "missing result payload",
    )
    payload = result["payload"]
    require(
        digest(result) == digest(make_result(request, payload)), "evaluation result digest mismatch"
    )
    if "error" in payload:
        reason = payload["error"]
        require(
            len(payload) == 1
            and isinstance(reason, str)
            and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,63}", reason),
            "expected a short failure code",
        )
        return {
            "sharpe": None,
            "drawdown": None,
            "round_trips": None,
            "unknown": None,
            "purged": None,
            "total_return": None,
            "sessions": None,
            "ledger": [],
            "reason": reason,
        }
    reference, summary = _simulate(plan, rule, fold)
    require(digest(reference) == digest(payload), "dated rows or fill counts differ from replay")
    metrics = _metrics(payload["rows"], plan["annualization"])
    trips = payload["round_trips"]
    reason = None
    if trips < plan["minimum_round_trips"]:
        reason = "insufficient_round_trips"
    elif metrics["sharpe"] is None:
        reason = "undefined_sharpe"
    return {**metrics, **summary, "round_trips": trips, "reason": reason}


def score(summaries, minimum_round_trips):
    """Aggregate complete development folds, with the eligibility floor per fold."""
    if not summaries:
        return None
    for row in summaries:
        if (
            row["round_trips"] is None
            or row["round_trips"] < minimum_round_trips
            or row["sharpe"] is None
            or not math.isfinite(row["sharpe"])
            or row["drawdown"] is None
            or not math.isfinite(row["drawdown"])
        ):
            return None
    return {
        "median_sharpe": statistics.median(row["sharpe"] for row in summaries),
        "worst_drawdown": max(row["drawdown"] for row in summaries),
    }


def handoff(plan, rule, fold, result):
    """Freeze an already evaluated fold for sensitivity testing and portfolio analysis."""
    require(result["status"] == "completed", "cannot export failed result")
    for seed in plan["seeds"].values():
        request = make_request(plan, rule, fold, result["trial_id"], seed)
        if request["request_sha256"] == result["request_sha256"]:
            break
    else:
        raise ValueError("result does not match a configured seed and fold")
    verify(plan, request, rule, fold, result)
    baseline = [row[:2] for row in result["payload"]["rows"]]
    horizon = rule["holding_sessions"]
    study = {
        "schema": "strategy_robustness_study",
        "schema_version": "1.0",
        "revision_id": plan["revision_id"],
        "run_id": "gsf-" + result["result_sha256"][:24],
        **_terms(plan, rule, fold),
        "bars": _market(_window(plan, fold)),
        "predeclared_grid": False,
        "comparator": [[day, 0.0] for day, _ in baseline],
        "baseline": baseline,
        "minimum_improvement": 0,
        "minimum_sessions": 2,
        "minimum_simulations": 1,
        "rerun_budget": 3,
        "experiments": {
            "parameters": {"holding_sessions": {"min": 1, "max": horizon + 1, "step": 1}}
        },
    }
    csv = "date,net_return\n" + "".join(f"{date},{rate}\n" for date, rate in baseline)
    return {"study": study, "series_csv": csv}


def sensitivity_payload(plan, rule, fold, variant):
    """Replay a baseline or immediate holding neighbor of the locally prepared study."""
    require(isinstance(variant, dict), "expected sensitivity variant")
    if variant == {"kind": "baseline"}:
        return _simulate(plan, rule, fold)[0]
    value = variant.get("value")
    require(
        set(variant) == {"kind", "parameter", "value"}
        and variant["kind"] == "adjacent_parameter"
        and variant["parameter"] == "holding_sessions"
        and type(value) is int
        and value > 0
        and abs(value - rule["holding_sessions"]) == 1,
        "unsupported sensitivity variant",
    )
    return _simulate(plan, {**rule, "holding_sessions": value}, fold)[0]
