"""Offline, retrospective matched controls. Never reads or writes the model book."""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

LOOKBACK = 20
HORIZON = 5


def load_panel(manifest, report, check_hash):
    # Reuse the same pinned report and availability checks as the equity miner.
    loader = (
        Path(__file__).resolve().parents[2] / "cross-sectional-edge-miner/scripts/equity_inputs.py"
    )
    if not loader.is_file():
        raise ValueError("Use a full skills checkout with cross-sectional-edge-miner installed")
    spec = importlib.util.spec_from_file_location("study_panel", loader)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load(manifest, report, check_hash)


def features(history, dates):
    bars = [history[d] for d in dates]
    closes = [bar[1] for bar in bars]
    returns = [b / a - 1 for a, b in zip(closes, closes[1:])]
    return {
        "market_cap": bars[-1][2],
        "volatility": statistics.stdev(returns),
        "momentum": closes[-1] / closes[0] - 1,
        "volume_ratio": bars[-1][3] / statistics.mean(bar[3] for bar in bars[:-1]),
        "distance_from_high": closes[-1] / max(closes) - 1,
    }


def distance(a, b):
    # Calipers in log size, daily volatility and trailing return, fixed before selection.
    gaps = (
        abs(math.log2(a["market_cap"] / b["market_cap"])),
        abs(a["volatility"] - b["volatility"]) / 0.02,
        abs(a["momentum"] - b["momentum"]) / 0.10,
    )
    # Allow only floating-point rounding at the inclusive normalized boundary.
    return sum(gaps) if max(gaps) <= 1 + 1e-14 else None


def classify(row, history, dates, terminal):
    start, end = dates[0], dates[-1]
    if terminal and terminal <= end:
        return "terminal_unresolved"
    if any(day not in history for day in dates):
        return "missing_outcome"
    base = Fraction(str(history[start][1]))
    final = Fraction(str(history[end][1]))
    row["return_5d"] = float(final / base - 1)
    if final * 5 >= base * 6:
        # A window already containing a previous five-session surge has no clean onset.
        return "ambiguous_onset" if row["prior_surge"] else "winner"
    return "loss" if final < base else "nonwinner"


def cohort(panel, i):
    days, roster, master, bars, _, _ = panel
    day = days[i]
    rows = {}
    for member in roster:
        if member["start_date"] > day or (member["end_date"] and member["end_date"] < day):
            continue
        sid = member["security_id"]
        if sid in rows:
            raise ValueError("Overlapping membership for " + sid)
        row = rows[sid] = {"security_id": sid, "industry": member["industry"]}
        last = master[sid]["delisting_date"]
        if last and last <= day:
            row["label"] = "inactive"
            continue
        if max(member["member_since"], master[sid]["listing_date"]) > days[i - LOOKBACK]:
            row["label"] = "short_history"
            continue
        history = bars[sid]
        row["features"] = features(history, days[i - LOOKBACK : i + 1])
        row["prior_surge"] = (
            Fraction(str(history[day][1])) * 5 >= Fraction(str(history[days[i - HORIZON]][1])) * 6
        )
        row["label"] = classify(row, history, days[i : i + HORIZON + 1], last)
    return rows


def match(rows):
    pools = defaultdict(list)
    for sid, r in rows.items():
        if r["label"] == "loss" and r["industry"] and not r["prior_surge"]:
            pools[r["industry"]].append(sid)
    pairs = []
    for sid, row in sorted(rows.items()):
        if row["label"] != "winner":
            continue
        matches = []
        for peer in pools[row["industry"]]:
            gap = distance(row["features"], rows[peer]["features"])
            if gap is not None:
                matches.append((gap, peer))
        best = min(matches, default=(None, None))
        pairs.append(
            {
                "winner": sid,
                "control": best[1],
                "distance": best[0],
                "eligible_controls": len(matches),
            }
        )
    return pairs


def study(panel):
    days, _, _, _, _, report = panel
    if len(days) < LOOKBACK + HORIZON + 1 or days != sorted(set(days)):
        raise ValueError("Need at least 26 ordered unique sessions")
    windows = []
    counts = Counter()
    contrasts = defaultdict(list)
    for i in range(LOOKBACK, len(days) - HORIZON, HORIZON):
        rows = cohort(panel, i)
        pairs = match(rows)
        counts.update(r["label"] for r in rows.values())
        for pair in pairs:
            if pair["control"] is not None:
                for key in ("volume_ratio", "distance_from_high"):
                    contrasts[key].append(
                        rows[pair["winner"]]["features"][key]
                        - rows[pair["control"]]["features"][key]
                    )
        windows.append(
            {"as_of": days[i], "end": days[i + HORIZON], "members": rows, "pairs": pairs}
        )
    return {
        "schema": "winner_loser_study/v1",
        "panel_status": report["status"],
        "status": "RESEARCH_ONLY",
        "panel_hash": report["inputs"]["input_hash"],
        "check_hash": report["check_hash"],
        "research_only": True,
        "required_replay": "Freeze the rule and replay on an untouched eligible universe before any predictive claim.",
        "memberships": sum(counts.values()),
        "labels": dict(counts),
        "matched": len(contrasts["volume_ratio"]),
        "mean_paired_differences": {
            k: statistics.mean(v) if v else None for k, v in contrasts.items()
        },
        "windows": windows,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--check-hash", required=True)
    args = p.parse_args()
    try:
        print(
            json.dumps(
                study(load_panel(args.manifest, args.report, args.check_hash)),
                allow_nan=False,
                sort_keys=True,
            )
        )
    except (
        OSError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        ArithmeticError,
        csv.Error,
    ) as exc:
        print(f"Invalid panel: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
