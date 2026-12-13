"""Compare stock-ranking features on common monthly cohorts. Research only."""

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import equity_inputs

try:
    import numpy as np
except ModuleNotFoundError as exc:
    if exc.name != "numpy":
        raise
    print("Install NumPy with python -m pip install -r requirements.txt", file=sys.stderr)
    raise SystemExit(2) from None

import equity_stats as stats


class InsufficientData(ValueError):
    """The supplied history cannot support a complete comparison."""


NAMES = ("momentum", "T06", "T07", "resilience")
COSTS = (0, 5, 20)


def returns(prices):
    return prices[1:] / prices[:-1] - 1


def features(close, market, ends):
    # Exclude the decision month, including its last close.
    months = ends[-38:-1]
    a, b = months[-12], months[-1]
    stock = returns(close[months])
    index = returns(market[months])
    if index.std() < 1e-12:
        raise InsufficientData("Constant benchmark")
    beta = np.cov(stock, index)[0, 1] / np.var(index, ddof=1)
    residual = (stock - stock.mean() - beta * (index - index.mean()))[-11:]
    daily = returns(close[a : b + 1])
    base = returns(market[a : b + 1])
    if not np.any(base < 0):
        raise InsufficientData("No down days")
    if residual.std(ddof=1) < 1e-12:
        return None
    return (
        close[b] / close[a] - 1,
        float(np.sign(daily).mean()),
        residual.mean() / residual.std(ddof=1),
        (daily - base)[base < 0].mean(),
        beta,
        daily.std(ddof=1),
    )


def forward(bars, days, i, horizon, terminal, sid=""):
    end = days[i + 1 + horizon]
    entry = days[i + 1]
    last, payment = terminal
    if last and last < entry:
        raise ValueError("Cannot enter after delisting")
    try:
        price = bars[entry][0]
        if last and last < end:
            payoff = float(payment)
            if not math.isfinite(payoff) or not -1 <= payoff <= 10:
                raise ValueError("Invalid settlement")
            return bars[last][1] * (1 + payoff) / price - 1
        return bars[end][0] / price - 1
    except KeyError as exc:
        raise InsufficientData(
            f"Missing execution or terminal price for {sid} on {exc}. "
            "Include post-exit bars through the horizon for continues_trading exits."
        ) from exc


def cohort(days, roster, master, bars, market, ends):
    i = ends[-1]
    day = days[i]
    data = {}
    counts = {"delisted_by_decision": 0, "short_history": 0, "zero_residual_vol": 0, "members": 0}
    start = ends[-38]
    for r in roster:
        if r["start_date"] > day or (r["end_date"] and r["end_date"] < day):
            continue
        sid = r["security_id"]
        counts["members"] += 1
        last = master[sid]["delisting_date"]
        if last and last <= day:
            counts["delisted_by_decision"] += 1
            continue
        if max(master[sid]["listing_date"], r["member_since"]) > days[start]:
            counts["short_history"] += 1
            continue
        history = bars[sid]
        # Never use availability of the future outcome to select names.
        close = np.array([history[d][1] for d in days[start : ends[-2] + 1]])
        f = features(close, market[start : ends[-2] + 1], np.asarray(ends[-38:]) - start)
        if f is None:
            counts["zero_residual_vol"] += 1
            continue
        data[sid] = (f, math.log(history[day][2]), r["industry"])
    if len(data) < 10:
        raise InsufficientData(f"Fewer than ten eligible names at {day}: {counts}")
    ids = sorted(data)
    scores, size, industry = zip(*(data[s] for s in ids))
    matrix = np.array(scores)
    _, codes = np.unique(industry, return_inverse=True)
    controls = np.column_stack([np.eye(max(codes) + 1)[codes], size, matrix[:, 4:]])
    return ids, matrix, controls, counts


def analyze(panel, horizon=21, trials=3):
    if horizon < 1 or not 3 <= trials <= 10**8:
        raise ValueError("Require positive horizon and 3 to 100000000 family trials")
    days, roster, master, bars, market, report = panel
    market = np.asarray(market, dtype=float)
    ends = [i for i in range(len(days) - 1) if days[i][:7] != days[i + 1][:7]]
    rows = []
    for k in range(37, len(ends)):
        i = ends[k]
        if i + 1 + horizon >= len(days):
            break
        ids, matrix, controls, counts = cohort(days, roster, master, bars, market, ends[: k + 1])
        outcome = np.array(
            [
                forward(
                    bars[s],
                    days,
                    i,
                    horizon,
                    (master[s]["delisting_date"], master[s]["terminal_outcome"]),
                    s,
                )
                for s in ids
            ]
        )
        incremental = np.column_stack([controls, stats.ranks(matrix[:, 0])])
        signals = {}
        for j, name in enumerate(NAMES):
            signal = stats.evaluate(matrix[:, j], outcome, controls, ids)
            signal["incremental_rank_ic"] = (
                stats.partial(matrix[:, j], outcome, incremental) if j else None
            )
            signals[name] = signal
            top = signal["quintiles"][-1]
            signal["top_minus_momentum"] = top - signals["momentum"]["quintiles"][-1]
            signal["target_turnover"] = (
                stats.turnover(rows[-1]["signals"][name]["top_weights"], signal["top_weights"])
                if rows
                else None
            )
            signal["net_top"] = {
                str(c): (1 + top) * (1 - c / 10000) / (1 + c / 10000) - 1 for c in COSTS
            }
        rows.append(
            {
                "date": days[i],
                "year": days[i][:4],
                "entry": days[i + 1],
                "exit": days[i + 1 + horizon],
                "start_index": i + 1,
                "regime": "up" if market[i] > market[ends[k - 12]] else "down_or_flat",
                "eligible": len(ids),
                "coverage": counts,
                "signals": signals,
            }
        )
    if not rows:
        raise InsufficientData("Need 38 observed month ends plus a complete forward horizon")
    return {
        "status": "RESEARCH_ONLY",
        "check_hash": report["check_hash"],
        "input_hash": report["inputs"]["input_hash"],
        "checker_version": report["checker_version"],
        "thresholds": report["thresholds"],
        "warnings": [
            f["message"]
            for f in report["structural_checks"]["findings"]
            if f["severity"] == "warning"
        ],
        "panel_status": report["status"],
        "findings": [f["code"] for f in report["structural_checks"]["findings"]],
        "horizon": horizon,
        "trials": trials,
        "one_way_bps": COSTS,
        "sessions": len(days),
        "summary": {name: stats.summarize(rows, name, horizon, trials) for name in NAMES},
        "dates": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--check-hash", required=True)
    parser.add_argument("--horizon", type=int, default=21)
    parser.add_argument("--trials", type=int, default=3)
    args = parser.parse_args()
    try:
        panel = equity_inputs.load(args.manifest, args.report, args.check_hash)
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            output = json.dumps(
                analyze(panel, args.horizon, args.trials), allow_nan=False, sort_keys=True
            )
    except InsufficientData as exc:
        print(json.dumps({"status": "INSUFFICIENT_DATA", "reason": str(exc)}), file=sys.stderr)
        return 1
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        OSError,
        ArithmeticError,
        csv.Error,
        np.linalg.LinAlgError,
    ) as exc:
        print(json.dumps({"status": "INVALID_INPUT", "reason": str(exc)}), file=sys.stderr)
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
