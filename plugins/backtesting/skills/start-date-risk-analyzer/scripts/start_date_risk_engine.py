"""Compute start cohorts without carrying future information into completed horizons."""

from __future__ import annotations

import calendar
from bisect import bisect_left, bisect_right
from datetime import date
from decimal import Decimal, localcontext
from itertools import combinations
from statistics import median

from start_date_risk_inputs import require

ZERO = Decimal(0)
ONE = Decimal(1)


def anniversary(start, months):
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    eom = start.day == calendar.monthrange(start.year, start.month)[1]
    return date(year, month, last if eom else min(last, start.day))


def _iso(d):
    return d.isoformat() if d is not None else None


def _starting_gap(source, start):
    if start < source["anchor"]:
        return start
    if source["depleted"] is not None and start >= source["depleted"]:
        return start
    if source["column"] == "nav" and not source["values"].get(start):
        return start
    return None


def _grow(balance, source, previous, current):
    value = source["values"][current]
    if source["column"] == "net_return":
        return balance * (ONE + value)
    prior = source["values"][previous]
    if prior == 0:
        return ZERO
    return balance * value / prior


def _snapshot(balance, capital, drawdown, fees, first_loss, recovered):
    return {
        "ending_capital": balance,
        "net_return": (balance - capital) / capital,
        "max_drawdown": drawdown,
        "fees_deducted": fees,
        "first_loss": _iso(first_loss),
        "recovered": _iso(recovered),
        "recovery_days": (recovered - first_loss).days if recovered else None,
    }


def _walk(config, source, begin, end, checkpoints):
    """Price the path once. Save immutable snapshots before inspecting any later gap."""
    dates = config["calendar"]
    peak = capital = balance = config["capital"]
    fees = drawdown = ZERO
    first_loss = recovered = None
    gap = _starting_gap(source, dates[begin])
    saved = {}
    for i in range(begin, end + 1):
        stamp = dates[i]
        if i > begin:
            if stamp not in source["values"]:
                gap = gap or stamp
            if gap:
                break
            balance = _grow(balance, source, dates[i - 1], stamp)
            if stamp in config["fee_dates"] and not config["fee_included"]:
                charge = min(balance, config["fee_amount"])
                balance -= charge
                fees += charge
            require(balance <= Decimal("1e100"), "capital exceeds supported range")
            # Suppress division noise far below the input precision and smallest fee ratio.
            if abs(balance - capital) <= capital * Decimal("1e-72"):
                balance = capital
            peak = max(peak, balance)
            drawdown = max(drawdown, (peak - balance) / peak)
            if first_loss is None and balance < capital:
                first_loss = stamp
            if first_loss and recovered is None and balance >= capital:
                recovered = stamp
        if i in checkpoints and not gap:
            saved[i] = _snapshot(balance, capital, drawdown, fees, first_loss, recovered)
    return saved, gap


def _windows(config, start, source):
    dates = config["calendar"]
    begin = bisect_left(dates, start)
    last = bisect_right(dates, config["as_of"]) - 1
    targets = [(h, anniversary(start, h)) for h in config["horizons_months"]]
    ends = {h: bisect_right(dates, min(due, config["as_of"])) - 1 for h, due in targets}
    snapshots, gap = {}, None
    if source is not None:
        snapshots, gap = _walk(config, source, begin, last, set(ends.values()) | {last})
    rows = []
    for months, due in targets:
        end = ends[months]
        missing = gap if gap and gap <= dates[end] else None
        if source is None:
            status = "missing_replay"
        elif missing:
            status = "missing_data"
        elif due > config["as_of"]:
            status = "incomplete"
        elif end == begin:
            status, missing = "missing_data", due
        else:
            status = "complete"
        metrics = snapshots[end] if status == "complete" else {}
        rows.append(
            {
                "start": _iso(start),
                "horizon_months": months,
                "anniversary": _iso(due),
                "end": _iso(dates[end]) if due <= config["as_of"] and end > begin else None,
                "status": status,
                "missing_on": _iso(missing),
                "net_return": None,
                "ending_capital": None,
                "max_drawdown": None,
                "fees_deducted": None,
                "first_loss": None,
                "recovered": None,
                "recovery_days": None,
                **metrics,
            }
        )
    cutoff_row = {
        "start": _iso(start),
        "observed_through": _iso(dates[last]),
        "missing_on": _iso(gap),
    }
    if source is None or gap:
        cutoff_row["status"] = "missing_replay" if source is None else "missing_data"
        cutoff_row["observed_through"] = None
    else:
        latest = snapshots[last]
        cutoff_row.update(latest)
        cutoff_row["status"] = _recovery_state(latest)
        cutoff_row["below_opening"] = latest["ending_capital"] < config["capital"]
    return rows, cutoff_row


def _recovery_state(snapshot):
    if snapshot["first_loss"] is None:
        return "no_loss"
    return "recovered" if snapshot["recovered"] else "unrecovered"


def _stats(rows):
    values = [row["net_return"] for row in rows]
    losses = len([v for v in values if v < 0])
    return {
        "complete_starts": len(rows),
        "losing_starts": losses,
        "winning_starts": len([v for v in values if v > 0]),
        "flat_starts": values.count(0),
        "loss_frequency": Decimal(losses) / len(rows) if rows else None,
        "worst_net_return": min(values, default=None),
        "median_net_return": median(values) if values else None,
        "largest_drawdown": max((r["max_drawdown"] for r in rows), default=None),
        "overlapping_windows": any(a["end"] > b["start"] for a, b in zip(rows, rows[1:])),
    }


def _summarize(rows, months):
    sample = [r for r in rows if r["horizon_months"] == months]
    statuses = [r["status"] for r in sample]
    return {
        "horizon_months": months,
        "scheduled_starts": len(sample),
        "missing_replays": statuses.count("missing_replay"),
        "missing_data": statuses.count("missing_data"),
        "incomplete_starts": statuses.count("incomplete"),
        **_stats([r for r in sample if r["status"] == "complete"]),
    }


def _scenario(config, scenario):
    windows, through_cutoff, inputs = [], [], []
    for start in config["starts"]:
        source = scenario["sources"].get(start)
        if source and (not inputs or scenario["mode"] == "new_account"):
            inputs.append(
                {
                    "anchor": _iso(source["anchor"]),
                    "value_column": source["column"],
                    "sha256": source["sha256"],
                }
            )
        rows, latest = _windows(config, start, source)
        windows.extend(rows)
        through_cutoff.append(latest)
    statuses = [r["status"] for r in through_cutoff]
    return {
        "id": scenario["id"],
        "mode": scenario["mode"],
        "inputs": inputs,
        "windows": windows,
        "summary": [_summarize(windows, h) for h in config["horizons_months"]],
        "through_cutoff": through_cutoff,
        "cutoff_counts": {
            "no_loss": statuses.count("no_loss"),
            "recovered": statuses.count("recovered"),
            "unrecovered": statuses.count("unrecovered"),
            "below_opening": len([r for r in through_cutoff if r.get("below_opening")]),
            "missing_replay": statuses.count("missing_replay"),
            "missing_data": statuses.count("missing_data"),
        },
    }


def _eligible(scenario, months):
    return {
        r["start"]: r
        for r in scenario["windows"]
        if r["horizon_months"] == months and r["status"] == "complete"
    }


def _pair(left, right, months):
    a, b = _eligible(left, months), _eligible(right, months)
    common = sorted(a.keys() & b.keys())
    diffs = [b[d]["net_return"] - a[d]["net_return"] for d in common]
    return {
        "a": left["id"],
        "b": right["id"],
        "horizon_months": months,
        "eligible_starts": common,
        "a_summary": _stats([a[d] for d in common]),
        "b_summary": _stats([b[d] for d in common]),
        "median_b_minus_a": median(diffs) if common else None,
    }


def evaluate(config):
    with localcontext() as ctx:
        ctx.prec = 80
        scenarios = [_scenario(config, s) for s in config["scenarios"]]
        return {
            "schema": "start_date_risk_report/1.0",
            "research_only": True,
            "manifest_sha256": config["manifest_sha256"],
            "currency": config["currency"],
            "capital": config["capital"],
            "as_of": _iso(config["as_of"]),
            "fixed_fee": {
                "amount": config["fee_amount"],
                "included": config["fee_included"],
                "dates": [_iso(d) for d in sorted(config["fee_dates"]) if d <= config["as_of"]],
            },
            "interpretation": "Overlapping windows share observations. Historical frequencies are descriptive and do not estimate independent future loss probabilities.",
            "scenarios": scenarios,
            "comparisons": [
                _pair(a, b, months)
                for a, b in combinations(scenarios, 2)
                for months in config["horizons_months"]
            ],
        }
