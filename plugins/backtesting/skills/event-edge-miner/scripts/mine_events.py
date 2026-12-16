"""Offline earnings reaction study on a pinned historical equity panel."""

import argparse
import csv
import json
import math
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from pathlib import Path

import event_panel as p
from event_summary import summarize

HORIZONS = (1, 5, 20, 60)
COSTS = (0, 5, 20)


def number(x):
    if type(x) not in (int, float) or not math.isfinite(x):
        raise ValueError("Expected finite first-print or consensus value")
    return x


def consensus(event):
    released = p.instant(event["released_at"])
    known = {}
    for vintage in event.get("consensus", []):
        stamp = p.instant(vintage["as_of"])
        seen = p.instant(vintage["available_at"])
        if seen < stamp:
            raise ValueError("Vintage available before publication")
        if seen < released:
            if stamp in known:
                raise ValueError("Ambiguous prior vintage")
            known[stamp] = vintage
    return known[max(known)] if known else None


def release_timing(panel, i, released):
    """The first close strictly after release is at i. Intraday rows are excluded."""
    local_day = released.astimezone(p.NY).date().isoformat()
    if local_day == panel.days[i]:
        return "before_open"
    if local_day == panel.days[i - 1]:
        return "after_close"
    return "non_session"


def classify(panel, i, event):
    sid = event["security_id"]
    forecast = consensus(event)
    if not forecast or forecast.get("eps") is None:
        return "missing_consensus"
    if event.get("eps") is None:
        return "missing_actual"
    if (i, sid) not in panel.bars or (i - 1, sid) not in panel.bars:
        return "missing_reaction"
    _, prev, before = panel.bars[i - 1, sid]
    _, close, after = panel.bars[i, sid]
    if max(before, after) >= panel.open_at(i + 1):
        return "late_bar"
    surprise = (number(event["eps"]) - number(forecast["eps"])) / prev
    change = close / prev - 1
    response = "muted" if abs(change) < 0.01 else "aligned" if change * surprise > 0 else "contrary"
    revenue = None
    if event.get("revenue") is not None and forecast.get("revenue") is not None:
        revenue = number(event["revenue"]) > number(forecast["revenue"])
    return {
        "security_id": sid,
        "period": event["period"],
        "released_at": event["released_at"],
        "available_at": event["available_at"],
        "vintage": forecast["as_of"],
        "vintage_available_at": forecast["available_at"],
        "date": panel.days[i],
        "index": i,
        "surprise": surprise,
        "direction": "beat" if surprise > 0 else "miss" if surprise < 0 else "inline",
        "revenue_beat": revenue,
        "initial_return": change,
        "reaction": response if surprise else "inline",
    }


def collect(panel, events, excluded):
    batches = defaultdict(list)
    seen = set()
    for e in events:
        if e.get("revision", 0) != 0:
            raise ValueError("Revised actuals are not initial releases")
        key = e["security_id"], e["period"]
        if not all(isinstance(s, str) and s.strip() for s in key) or key in seen:
            raise ValueError("Require one initial release per security and fiscal period")
        seen.add(key)
        release = p.instant(e["released_at"])
        available = p.instant(e["available_at"])
        if available < release:
            raise ValueError("Results cannot be available before release")
        i = bisect_right(panel.closes, release)
        if i == 0 or i + 1 >= len(panel.days):
            excluded["outside_window"] += 1
        elif key[0] not in panel.roster[i]:
            excluded["not_member"] += 1
        elif available >= panel.open_at(i + 1):
            excluded["late_release"] += 1
        else:
            batches[i].append(e)
    return batches


def outcome(panel, row, delay, h, overlap):
    entry = row["index"] + 1 + delay
    end = entry + h
    if end >= len(panel.days):
        return {"reason": "right_censored"}
    try:
        stock = panel.payoff(row["security_id"], entry, end)
        peers = [panel.payoff(s, entry, end) for s in row["controls"]]
    except KeyError:
        return {"reason": "missing_fill"}
    benchmark = sum(peers) / len(peers)
    return {
        "entry": panel.days[entry],
        "exit": panel.days[end],
        "overlap": overlap,
        "stock": stock - 1,
        "control": benchmark - 1,
        "gross_excess": stock - benchmark,
        "net_excess": {
            str(c): stock * (1 - c / 10000) / (1 + c / 10000) - benchmark for c in COSTS
        },
    }


def quantile(values, level):
    return sorted(values)[math.ceil(len(values) * level) - 1]


def study(panel, events):
    excluded = Counter()
    batches = collect(panel, events, excluded)
    rows = []
    history = defaultdict(list)
    counts = Counter()
    last = {}
    for i, batch in sorted(batches.items()):
        reporters = {e["security_id"] for e in batch}
        if len(reporters) != len(batch):
            raise ValueError("Multiple releases in one reaction session for one stock")
        counts[i] = len(reporters)
        prior = [v for d in range(i - 252, i) for v in history.get(d, ())]
        cutoff = quantile(prior, 0.9) if i >= 253 and prior else None
        busy_cut = quantile([counts[d] for d in range(i - 252, i)], 0.8) if i >= 253 else None
        for event in sorted(batch, key=lambda e: e["security_id"]):
            released = p.instant(event["released_at"])
            if panel.open_at(i) <= released < panel.closes[i]:
                excluded["intraday"] += 1
                continue
            row = classify(panel, i, event)
            if isinstance(row, str):
                excluded[row] += 1
                continue
            surprise = row["surprise"]
            history[i].append(surprise)
            sid = row["security_id"]
            industry = panel.roster[i][sid]
            peers = sorted(
                s for s, g in panel.roster[i].items() if g == industry and s not in reporters
            )
            if not peers:
                excluded["no_control"] += 1
                continue
            e01 = surprise > 0 and surprise >= cutoff if cutoff is not None else None
            busy = (counts[i] - 1 >= max(1, busy_cut)) if busy_cut is not None else None
            row.update(
                release_timing=release_timing(panel, i, released),
                controls=peers,
                industry=industry,
                other_reports=counts[i] - 1,
                busy=busy,
                busy_cut=busy_cut,
                surprise_cut=cutoff,
                prior_reports=len(prior),
                E01=e01,
                E02=None
                if e01 is None or row["revenue_beat"] is None
                else e01 and row["revenue_beat"],
                E03=None if e01 is None else e01 and busy,
                outcomes={},
            )
            for delay in (0, 1):
                results = row["outcomes"][str(delay)] = {}
                for h in HORIZONS:
                    key = sid, delay, h
                    overlap = i < last.get(key, -1)
                    results[str(h)] = outcome(panel, row, delay, h, overlap)
                    if not overlap:
                        last[key] = i + h
            rows.append(row)
    summary = summarize(rows)
    return {
        "status": "RESEARCH_ONLY"
        if any(cell["n_events"] for cell in summary)
        else "INSUFFICIENT_DATA",
        "submitted": len(events),
        "classified": len(rows),
        "coverage": {
            "missing_revenue_pairs": sum(r["revenue_beat"] is None for r in rows),
            "unknown_surprise_cut": sum(r["surprise_cut"] is None for r in rows),
            "unknown_busy_cut": sum(r["busy"] is None for r in rows),
            "reaction_dates": len({r["index"] for r in rows}),
        },
        "excluded": dict(excluded),
        "events": rows,
        "summary": summary,
        "one_way_bps": COSTS,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--check-hash", required=True)
    args = parser.parse_args()
    try:
        panel, report = p.load(args.manifest, args.report, args.check_hash)
        raw = args.events.read_bytes()
        data = json.loads(raw, object_pairs_hook=p.unique)
        if (
            data["schema"] != "earnings-events/v1"
            or data["initial_prints_only"] is not True
            or data["eps_on_price_basis"] is not True
            or data["complete_calendar"] is not True
            or not isinstance(data["events"], list)
            or not data["source"].strip()
        ):
            raise ValueError(
                "Require dated first prints, compatible EPS units and a complete release feed"
            )
        result = study(panel, data["events"])
        result.update(
            check_hash=args.check_hash,
            input_hash=report["inputs"]["input_hash"],
            panel_status=report["status"],
            events_hash=p.digest(raw),
            source=data["source"],
            warnings=[f["code"] for f in report["structural_checks"]["findings"]],
        )
        print(json.dumps(result, allow_nan=False, sort_keys=True))
        return 0 if result["status"] == "RESEARCH_ONLY" else 1
    except (
        ValueError,
        KeyError,
        AttributeError,
        TypeError,
        IndexError,
        ArithmeticError,
        csv.Error,
        OSError,
    ) as exc:
        print(json.dumps({"status": "INSUFFICIENT_DATA", "reason": str(exc)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
