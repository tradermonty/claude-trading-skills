"""Offline paired replays. Vary only explicitly allowed settings on one frozen ledger."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, localcontext

from execution_inputs import load_conditions, load_plan
from execution_replay import UNRESOLVED, ZERO, replay

PATHS = {
    "base": (False, True),
    "feasible": (False, False),
    "ideal_base": (True, True),
    "ideal": (True, False),
}
BLOCKERS = UNRESOLVED | {"fixed_fee_over_limit", "nonpositive_nav"}


def _wealth(account, external):
    """External invoices reduce net wealth at close without entering the funding ledger."""
    peak = drawdown = paid = ZERO
    depleted = False
    payments = []
    for day, nav, _ in account.series:
        balance = max(ZERO, nav - paid) if not depleted else ZERO
        if day in external:
            debit = min(balance, external[day][1])
            balance -= debit
            paid += debit
            payments.append({"date": day, "charge_id": external[day][0], "amount": debit})
        depleted = balance == 0
        peak = max(peak, balance)
        if peak:
            drawdown = max(drawdown, 1 - balance / peak)
    payments.extend(
        {"date": e["at"][:10], "charge_id": e["charge_id"], "amount": e["charge"]}
        for e in account.history
        if e["event"] == "fixed_fee"
    )
    return {
        "charges": payments,
        "last_account_close": account.series[-1][0],
        "opening_nav": account.series[0][1],
        "account_nav": account.series[-1][1],
        "net_wealth": balance,
        "net_return": balance / account.series[0][1] - 1 if account.series[0][1] else None,
        "max_drawdown": drawdown,
        "internal_fees": account.internal_fees,
        "external_fees": paid,
        "total_fees": account.fees + account.internal_fees + paid,
    }


def _outcome(event):
    status = event["event"]
    reason = event.get("reason")
    if reason in BLOCKERS:
        status = "unavailable"
    elif reason == "delay_past_close":
        status = "expired"
    return {
        "at": event["at"],
        "status": status,
        "reason": reason,
        "filled": event.get("quantity", 0),
        "price": event.get("price") if status in ("partial", "filled") else None,
        "commission": event.get("fee", ZERO),
        "shortfall": event.get("shortfall", ZERO),
    }


def _path(plan, scenario, name):
    ideal, base_only = PATHS[name]
    fee = scenario["fixed_fee"]
    charges = {
        day: (identifier, Decimal(fee["amount"]))
        for day, identifier in zip(fee["dates"], fee["charge_ids"])
    }
    internal = fee["paid_by"] == "internal"
    account = replay(
        dict(
            plan,
            account=dict(plan["account"], settled_cash=scenario["settled_cash"]),
            delay_seconds=scenario["delay_seconds"],
        ),
        ideal=ideal,
        base_only=base_only,
        comparison=True,
        skipped=scenario["skip_order_ids"],
        internal_charges=charges if internal else {},
    )
    summary = account.summary()
    summary.update(_wealth(account, {} if internal else charges))
    summary["unresolved"] = sorted(BLOCKERS.intersection(summary["reasons"]))
    if summary["unresolved"]:
        # The simulated book remains inspectable, but cannot establish a participant outcome.
        summary.update(net_wealth=None, net_return=None, max_drawdown=None)
    orders = [
        o for o in plan["orders"] if not base_only or o["strategy"] in plan["base_strategies"]
    ]
    summary["order_count"] = len(orders)
    summary["requested_quantity"] = sum(o["quantity"] for o in orders)
    summary["filled_quantity"] = sum(f[3] for f in account.fills)
    outcomes = {}
    slippage = ZERO
    for event in account.history:
        if event["order_id"] is not None and event["event"] != "reserved":
            outcomes[event["order_id"]] = _outcome(event)
    for order in orders:
        result = outcomes.get(order["id"])
        if result is None:
            if not account.halted:
                raise ValueError("order has no terminal event")
            outcomes[order["id"]] = _outcome(
                dict(at=order["submitted_at"], event="unsubmitted", reason=account.halted)
            )
        elif result["filled"] and not ideal:
            price = account.quotes[order["symbol"], result["at"]][
                "ask" if order["side"] == "buy" else "bid"
            ]
            slippage += abs(result["price"] - price) * result["filled"]
    summary["outcome_counts"] = dict(Counter(row["status"] for row in outcomes.values()))
    summary["slippage_cost"] = slippage
    return summary, outcomes


def _run(plan, scenario):
    feasible, outcomes = _path(plan, scenario, "feasible")
    paths = {"feasible": feasible}
    for name in PATHS:
        if name != "feasible":
            paths[name], _ = _path(plan, scenario, name)
    return {"settings": scenario, "paths": paths}, outcomes


def _pair(order, a, b):
    known = "unavailable" not in (a["status"], b["status"])
    common = min(a["filled"], b["filled"]) if known else None
    sign = 1 if order["side"] == "buy" else -1
    return {
        "order_id": order["id"],
        "symbol": order["symbol"],
        "side": order["side"],
        "requested": order["quantity"],
        "a": a,
        "b": b,
        "filled_delta": b["filled"] - a["filled"] if known else None,
        "commission_delta": b["commission"] - a["commission"] if known else None,
        "matched_quantity": common,
        "matched_price_cost": sign * common * (b["price"] - a["price"]) if common else None,
    }


def _difference(b, a):
    return None if a is None or b is None else b - a


def _controls(plan, a, b):
    """Perturb one input at a time at A. Also run the delay x fee cell."""
    left, right = a["settings"], b["settings"]
    start, end = a["paths"]["feasible"], b["paths"]["feasible"]
    controls, effects = {}, {"total": _difference(end["net_return"], start["net_return"])}
    for label, keys in (
        ("delay_only", ("delay_seconds",)),
        ("fees_only", ("fixed_fee",)),
        ("cash_only", ("settled_cash",)),
        ("skips_only", ("skip_order_ids",)),
        ("delay_and_fees", ("delay_seconds", "fixed_fee")),
    ):
        settings = dict(left, **{key: right[key] for key in keys})
        if settings == left:
            path = start
        elif settings == right:
            path = end
        else:
            path, _ = _path(plan, settings, "feasible")
        controls[label] = {"net_return": path["net_return"], "unresolved": path["unresolved"]}
        effects[label] = _difference(path["net_return"], start["net_return"])
    effects["delay_fee_interaction"] = _difference(
        _difference(effects["delay_and_fees"], effects["delay_only"]), effects["fees_only"]
    )
    residual = effects["total"]
    for component in ("delay_and_fees", "cash_only", "skips_only"):
        residual = _difference(residual, effects[component])
    effects["other_interactions"] = residual
    return controls, effects


def _condition(plan, row):
    a, left = _run(plan, row["a"])
    b, right = _run(plan, row["b"])
    controls, effects = _controls(plan, a, b)
    delta = effects["total"]
    ordering = "unavailable" if delta is None else "a" if delta < 0 else "b" if delta > 0 else "tie"
    return {
        "id": row["id"],
        "ordering": ordering,
        "a": a,
        "b": b,
        "orders": [_pair(o, left[o["id"]], right[o["id"]]) for o in plan["orders"]],
        "controls": controls,
        "effects": effects,
    }


def compare(manifest, comparison):
    plan, digest = load_plan(manifest)
    rows, evidence = load_conditions(comparison, plan)
    with localcontext() as ctx:
        ctx.prec = 80
        results = [_condition(plan, row) for row in rows]
    reversals = []
    previous = None
    for row in results:
        if row["ordering"] == "unavailable":
            previous = None
        elif row["ordering"] != "tie":
            if previous and previous["ordering"] != row["ordering"]:
                reversals.append([previous["id"], row["id"]])
            previous = row
    return {
        "schema": "execution_comparison_report/1.0",
        "run_id": plan["run_id"],
        "strategy_version": plan["strategy_version"],
        "currency": plan["currency"],
        "input_sha256": digest,
        "comparison_sha256": evidence,
        "metric": "feasible participant net return, B minus A",
        "conditions": results,
        "reversals": reversals,
        "trade_authorization": "NOT_AUTHORIZED",
    }


def render_comparison(report):
    """Keep gaps and all observations in the reading order supplied by the researcher."""

    def fmt(value):
        return "—" if value is None else f"{value:+.5%}"

    lines = [
        "# Paired execution replay",
        "",
        f"Run `{report['run_id']}` · USD · offline research only",
        "",
        "Feasible net returns include commissions, interest and fixed fees. "
        "Effects are return differences relative to A. A dash means unavailable.",
        "",
        "| Condition | A | B | B − A | Delay only | Fee only | Delay × fee | Higher return | Missing evidence or constraint |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in report["conditions"]:
        a, b = (row[side]["paths"]["feasible"] for side in ("a", "b"))
        effects = row["effects"]
        gaps = sorted(set(a["unresolved"] + b["unresolved"]))
        lines.append(
            f"| {row['id']} | {fmt(a['net_return'])} | {fmt(b['net_return'])} | "
            f"{fmt(effects['total'])} | {fmt(effects['delay_only'])} | {fmt(effects['fees_only'])} | "
            f"{fmt(effects['delay_fee_interaction'])} | {row['ordering']} | {', '.join(gaps) or '—'} |"
        )
    lines.extend(["", "## Observed reversals", ""])
    lines.extend(f"- {start} → {end}" for start, end in report["reversals"])
    if not report["reversals"]:
        lines.append("No reversal observed among comparable conditions.")
    lines.extend(
        [
            "",
            "Ties retain the last strict ordering. Unavailable comparisons interrupt the sequence. "
            "No break-even point is inferred between observations.",
            "",
            "See `report.json` for the original order counts, paired fills, funding gaps, "
            "charges, controls and interaction terms. Displayed percentages are rounded.",
            "",
        ]
    )
    return "\n".join(lines)
