"""Freeze a local study and compare four sizing policies on the same opportunities."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import fmean

from aps_evidence import (
    CONTROLS,
    POLICIES,
    constant_multiplier,
    decide,
    paired_interval,
    performance,
    shuffle,
)
from aps_inputs import load_study
from aps_model import predict
from aps_replay import replay


def multipliers(policy, signals, predictions):
    field = {"ridge": "multiplier", "rule": "rule", "matched": "matched"}
    return {
        key: 1.0 if policy == "fixed" else predictions[key][field[policy]]
        for key in (s["signal_id"] for s in signals)
    }


def accounts(signals, marks, config, predictions, policy):
    """Development is continuous across refits. The final account always starts flat."""
    dates = config["sessions"]
    start = config["folds"][-1]
    split = dates.index(start)
    before = [s for s in signals if s["decision_at"][:10] < start]
    after = [s for s in signals if s["decision_at"][:10] >= start]
    sizing = multipliers(policy, signals, predictions)
    # Settle any crossing trades in the development account only. Its subsequent
    # returns never enter the holdout and its unmatured labels cannot enter the fit.
    first, development = replay(before, dates, marks, config, sizing)
    final, holdout = replay(after, dates[split:], marks, config, sizing)
    return first + final, development[:split] + holdout


def summarize_folds(runs, config):
    folds = {}
    for i, start in enumerate(config["folds"]):
        next_fold = config["folds"][i + 1 : i + 2]
        end = next_fold[0] if next_fold else "9999-99-99"
        folds[start] = {
            name: performance(
                [day for day in days if start <= day["date"] < end],
                [row for row in rows if row["fold"] == start],
            )
            for name, (rows, days) in runs.items()
        }
    return folds


def enrich(policy, rows, signals, predictions):
    for row in rows:
        sid = row["signal_id"]
        signal = signals[sid]
        p = predictions[sid]
        row.update(
            policy=policy,
            symbol=signal["symbol"],
            decision_at=signal["decision_at"],
            exit_at=signal["exit_at"],
            label_at=signal["label_at"],
            reference_net_r=signal["net_r"],
            fold=p["fold"],
            score=p["score"],
            low=p["low"],
            high=p["high"],
            ridge_fallback=p["reason"],
            multiplier={
                "ridge": p["multiplier"],
                "fixed": 1.0,
                "rule": p["rule"],
                "matched": p["matched"],
            }[policy],
        )


def buckets(signals, predictions):
    groups = defaultdict(list)
    for s in signals:
        p = predictions[s["signal_id"]]
        key = "fallback" if p["reason"] else str(p["multiplier"])
        groups[key].append(s["net_r"])
    return {
        key: {"count": len(r), "mean_net_r": fmean(r), "win_rate": sum(v > 0 for v in r) / len(r)}
        for key, r in groups.items()
    }


def _report_metrics(policies):
    """Convert exact risk means to JSON numbers only for output."""
    return {
        name: {**stats, "risk_pct": float(stats["risk_pct"])} for name, stats in policies.items()
    }


def sensitivities(signals, sessions, marks, c, predictions, ridge_rows):
    def compare(rows, factor):
        result = {}
        for policy in POLICIES:
            sizes = multipliers(policy, rows, predictions)
            orders, days = replay(rows, sessions, marks, c, sizes, cost_factor=factor)
            result[policy] = performance(days, orders)
        return _report_metrics(result)

    best = max(
        (row for row in ridge_rows if row["realized_pnl"] > 0),
        key=lambda row: row["realized_pnl"],
        default=None,
    )
    return {
        "double_costs": compare(signals, 2.0),
        "removed_id": best["signal_id"] if best else None,
        "without_largest_winner": compare(
            [s for s in signals if s["signal_id"] != best["signal_id"]], 1.0
        )
        if best
        else None,
    }


def varied_sizes(active):
    """Unfilled signals and changes erased by caps do not establish variation."""
    funded = [r for r in active if r["shares"]]
    directions = {
        (r["shares"] > r["base_shares_same_book"]) - (r["shares"] < r["base_shares_same_book"])
        for r in funded
    }
    return (
        len({r["multiplier"] for r in funded}) > 1
        and len(directions) > 1
        and any(r["shares"] < r["high_shares_same_book"] for r in funded)
    )


def evaluate(plan, signals, marks, reference):
    c = plan["config"]
    fixed = accounts(signals, marks, c, {}, "fixed")
    gaps = [abs(d["nav"] - ref) for d, ref in zip(fixed[1], reference)]
    result = {
        "schema_version": "1.0",
        "plan_digest": plan["plan_digest"],
        "trial_id": c["trial_id"],
        "reference_max_error": max(gaps),
        "holdout_start": c["folds"][-1],
    }
    if max(gaps) > c["nav_tolerance"]:
        result.update(
            status="BASELINE_MISMATCH",
            decision="INCONCLUSIVE",
            reasons=["reference_mismatch"],
            worst_session=c["sessions"][gaps.index(max(gaps))],
        )
        return result, {}
    predictions = predict(signals, c)
    index = {s["signal_id"]: s for s in signals}
    runs = {}
    for policy in POLICIES:
        rows, days = (
            fixed if policy == "fixed" else accounts(signals, marks, c, predictions, policy)
        )
        enrich(policy, rows, index, predictions)
        runs[policy] = rows, days
    start = c["folds"][-1]
    final = [s for s in signals if s["decision_at"][:10] >= start]
    dates = c["sessions"][c["sessions"].index(start) :]
    folds = summarize_folds(runs, c)
    metrics = folds[start]
    ridge_rows = [row for row in runs["ridge"][0] if row["fold"] == start]
    active = [row for row in ridge_rows if not row["ridge_fallback"]]
    coverage = len(active) / len(final) if final else 0.0
    interval = paired_interval(runs["fixed"][1][-len(dates) :], runs["ridge"][1][-len(dates) :], c)
    bounds = constant_multiplier(ridge_rows)
    verdict, reasons = decide(
        metrics, interval, c, coverage, varied_sizes(active), constant_feasible=bounds["feasible"]
    )
    result.update(
        status="COMPLETE" if c["complete_opportunities"] else "CONDITIONAL_ONLY",
        decision=verdict,
        reasons=reasons,
        folds={date: _report_metrics(stats) for date, stats in folds.items()},
        interval=interval,
        model_coverage=coverage,
        constant_multiplier=bounds,
        buckets=buckets(final, predictions),
        risk_gap_pct_points={
            key: float(metrics["ridge"]["risk_pct"] - metrics[key]["risk_pct"]) for key in CONTROLS
        },
        shuffle=shuffle(final, dates, marks, c, predictions, metrics["ridge"]["sharpe"]),
        sensitivity=sensitivities(final, dates, marks, c, predictions, ridge_rows),
    )
    return result, runs


def show(value):
    return "unavailable" if value is None else f"{value:.4f}"


def report(result):
    lines = [
        "# Adaptive sizing study",
        "",
        f"**{result['decision']}** · {result['status']}",
        "",
        f"Holdout starts {result['holdout_start']}. Maximum fixed NAV error is "
        f"${result['reference_max_error']:.6f}.",
        "",
        f"Plan `{result['plan_digest']}`",
        "",
    ]
    if result["reasons"]:
        lines.extend([", ".join(result["reasons"]), ""])
    if "folds" not in result:
        return "\n".join(
            lines
            + [f"Check the reference on {result['worst_session']} before comparing policies.\n"]
        )
    lines.extend(
        [
            "| Policy | Net Sharpe | Max DD | CAGR | Mean risk | Missed | Costs |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    holdout = result["folds"][result["holdout_start"]]
    for name, p in holdout.items():
        lines.append(
            f"| {name} | {show(p['sharpe'])} | {p['max_drawdown']:.2%} | "
            f"{p['cagr']:.2%} | {p['risk_pct']:.3f}% | {p['missed']} | ${p['costs']:.2f} |"
        )
    bounds = result["constant_multiplier"]
    if bounds["feasible"] and holdout["ridge"]["signals"] > holdout["ridge"]["missed"]:
        lines.extend(["", "A single fixed multiplier reproduces every Ridge holdout fill."])
        lower, upper = bounds["lower_inclusive"], bounds["upper_exclusive"]
        # An exact nonempty interval can collapse when displayed as floats.
        if upper is None or lower < upper:
            limit = "∞" if upper is None else str(upper)
            lines.append(f"The approximate range is [{lower}, {limit}) for attribution only.")
    ci, sim = result["interval"], result["shuffle"]
    lines.extend(
        [
            "",
            f"Model coverage was {result['model_coverage']:.1%}. The paired 95% interval "
            f"for Ridge minus fixed Sharpe was [{show(ci['lower'])}, {show(ci['upper'])}].",
            "",
            f"Within-time shuffles used {sim['groups']} exchangeable groups and "
            f"{sim['distinct']} distinct allocations. Sharpe percentile was {show(sim['percentile'])}.",
            "",
            "| Sensitivity | Fixed Sharpe | Ridge Sharpe |",
            "|---|---:|---:|",
        ]
    )
    for key in ("double_costs", "without_largest_winner"):
        stress = result["sensitivity"][key]
        if stress:
            lines.append(
                f"| {key} | {show(stress['fixed']['sharpe'])} | {show(stress['ridge']['sharpe'])} |"
            )
    lines.extend(
        [
            "",
            "Review coverage, risk mismatches and individual fills before interpreting "
            "these historical results. Any candidate requires independent forward testing.",
            "",
        ]
    )
    return "\n".join(lines)


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "evaluate"):
        sub = commands.add_parser(name)
        sub.add_argument("--study", type=Path, required=True)
        sub.add_argument("--output-dir", type=Path, required=True)
        if name == "evaluate":
            sub.add_argument("--plan", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.output_dir
    try:
        study = load_study(args.study, getattr(args, "plan", None))
        if args.command == "prepare":
            out.mkdir(parents=True, exist_ok=False)
            write_json(out / "plan.json", study[0])
            print(study[0]["plan_digest"])
        else:
            result, runs = evaluate(*study)
            out.mkdir(parents=True, exist_ok=False)
            if runs:
                write_csv(out / "decisions.csv", [row for rows, _ in runs.values() for row in rows])
                for policy, (_, daily) in runs.items():
                    for day in daily:
                        day["period"] = (
                            "holdout" if day["date"] >= result["holdout_start"] else "development"
                        )
                    write_csv(out / f"daily_{policy}.csv", daily)
            (out / "report.md").write_text(report(result), encoding="utf-8")
            write_json(out / "results.json", result)
            print(result["status"], result["decision"])
        return 0
    except (OSError, ValueError, ArithmeticError, csv.Error) as exc:
        print(f"Study error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
