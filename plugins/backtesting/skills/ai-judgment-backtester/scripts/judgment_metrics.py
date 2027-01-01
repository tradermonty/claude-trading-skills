"""Paired session results, common opportunity denominators and episode uncertainty."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from statistics import fmean, median


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _mean(values):
    return fmean(values) if values else None


def _unavailable(row):
    # Later outages count against response coverage even if an earlier
    # attempt has already fixed that symbol's portfolio outcome.
    return row["missing"] or row["answer_missing"]


def metrics(book):
    rows = book["rows"]
    eligible = [r for r in rows if r["eligible"]]
    orders = [r["execution"] for r in rows if r["selected"]]
    known = [a["net"] for a in orders if a["net"] is not None]
    held = [a for a in orders if a["status"] == "filled"]
    delays = sorted(r["latency_ms"] for r in eligible if r["latency_ms"] is not None)
    days = [d for d in book["daily"] if d["evidence_complete"]]
    missing = sum(r["missing"] for r in rows)
    scored = sum(d["net"] for d in days)
    seen = sum(d["eligible"] for d in days)
    return {
        "eligible": len(eligible),
        "complete_days": len(days),
        "missing": missing,
        "eligible_coverage": _ratio(sum(not _unavailable(r) for r in eligible), len(eligible)),
        "selected": len(orders),
        "filled": len(held),
        "abstention_rate": _ratio(sum(r["abstained"] for r in eligible), len(eligible)),
        "fill_rate": _ratio(len(held), len(orders)),
        "entry_fill_rate": _ratio(sum(o["entry_at"] is not None for o in orders), len(orders)),
        "unavailable_decisions": sum(_unavailable(r) and not r["selected"] for r in rows),
        "exclusions": dict(Counter(r["reason"] for r in rows if not r["selected"])),
        "unfilled": dict(Counter(a["reason"] for a in orders if a["status"] != "filled")),
        "complete_day_net": scored if days else None,
        "net_per_eligible": _ratio(scored, seen),
        "selected_only": {"known": len(known), "mean_net": _mean(known)},
        "filled_only": {
            "mean_net": _mean([a["net"] for a in held]),
            "mean_mae_pct": _mean([a["mae_pct"] for a in held]),
            "mean_mfe_pct": _mean([a["mfe_pct"] for a in held]),
        },
        "latency_ms": {
            "count": len(delays),
            "median": median(delays) if delays else None,
            "p95": delays[math.ceil(0.95 * len(delays)) - 1] if delays else None,
        },
    }


def _groups(cycles):
    """Union whole sessions linked by any declared selloff. Never resample rows."""
    parent = {}

    def root(day):
        while parent[day] != day:
            parent[day] = parent[parent[day]]
            day = parent[day]
        return day

    episodes = {}
    for cycle in cycles:
        day = cycle["session_id"]
        parent.setdefault(day, day)
        episode = cycle.get("episode_id")
        if episode:
            other = episodes.setdefault(episode, day)
            parent[root(day)] = root(other)
    return {d: root(d) for d in parent}


def _uncertainty(days):
    clusters = defaultdict(list)
    for day in days:
        clusters[day["cluster"]].append(day["delta"])
    samples = [(math.fsum(rows), len(rows)) for rows in clusters.values()]
    n = len(samples)
    info = {
        "independent_groups": n,
        "mean_day_delta_interval_95": None,
        "replicates": 0,
        "seed": 1375,
    }
    if n < 2:
        return info
    gen = random.Random(info["seed"])
    boot = []
    for _ in range(2000):
        sampled = gen.choices(samples, k=n)
        boot.append(math.fsum(v for v, _ in sampled) / sum(c for _, c in sampled))
    boot.sort()
    info.update(mean_day_delta_interval_95=[boot[49], boot[1949]], replicates=len(boot))
    return info


def _selected(arm):
    by_day = defaultdict(dict)
    for row in arm["rows"]:
        if row["selected"]:
            by_day[row["session_id"]][row["id"]] = row
    return by_day


def _difference(first, second):
    rows = [r for key, r in first.items() if key not in second]
    return sorted(rows, key=lambda r: (r["as_of"], r["rank"]))


def _paired_days(treatment, control, groups, same_clock):
    ours, theirs = _selected(treatment), _selected(control)
    days = []
    for a, b in zip(treatment["daily"], control["daily"]):
        day = a["session_id"]
        complete = a["evidence_complete"] and b["evidence_complete"]
        if same_clock and a["eligible"] != b["eligible"]:
            raise ValueError("inconsistent opportunity denominator")
        added = _difference(ours[day], theirs[day])
        removed = _difference(theirs[day], ours[day])
        picked_a = list(
            dict.fromkeys(
                r["symbol"]
                for r in sorted(ours[day].values(), key=lambda x: (x["as_of"], x["rank"]))
            )
        )
        picked_b = list(
            dict.fromkeys(
                r["symbol"]
                for r in sorted(theirs[day].values(), key=lambda x: (x["as_of"], x["rank"]))
            )
        )
        days.append(
            dict(
                session_id=day,
                cluster=groups[day],
                complete=complete,
                eligible=a["eligible"] if same_clock else None,
                treatment_net=a["net"],
                control_net=b["net"],
                delta=a["net"] - b["net"] if complete else None,
                treatment_missing=a["missing"],
                control_missing=b["missing"],
                treatment_selected=picked_a,
                control_selected=picked_b,
                added=[s for s in picked_a if s not in picked_b],
                displaced=[s for s in picked_b if s not in picked_a],
                added_ids=[r["id"] for r in added],
                displaced_ids=[r["id"] for r in removed],
            )
        )
    return days


def _pairs(arm):
    # A single explicit episode per symbol can align two different entry times.
    selected = {}
    for r in arm["rows"]:
        if r["selected"] and r["episode_id"]:
            selected[r["session_id"], r["episode_id"], r["symbol"]] = r
    return selected


def _timing(treatment, control):
    ours, theirs = _pairs(treatment), _pairs(control)
    shifted = []
    for key in sorted(ours.keys() & theirs.keys()):
        a, b = ours[key], theirs[key]
        if a["decision_at"] != b["decision_at"]:
            shifted.append(
                dict(
                    session_id=key[0],
                    episode_id=key[1],
                    symbol=key[2],
                    treatment=a["execution"],
                    control=b["execution"],
                )
            )
    return shifted


def _pair(treatment, control, groups, same_clock=True):
    days = _paired_days(treatment, control, groups, same_clock)
    valid = [day for day in days if day["complete"]]
    delta = math.fsum(day["delta"] for day in valid)
    denominator = sum(day["eligible"] for day in valid) if same_clock else None
    uncertainty = _uncertainty(valid)
    valid_ids = {d["session_id"] for d in valid}
    extra = (
        None
        if same_clock
        else sum(
            r["eligible"]
            for r in treatment["rows"]
            if not r["primary"] and r["session_id"] in valid_ids
        )
    )
    if not valid or denominator == 0 or extra == 0:
        label = "insufficient_evidence"
    elif len(valid) < len(days):
        label = "incomplete_coverage"
    elif uncertainty["independent_groups"] < 2:
        label = "insufficient_groups"
    elif abs(delta) <= 1e-8:
        label = "tie"
    else:
        label = "higher_in_sample" if delta > 0 else "lower_in_sample"
    return dict(
        days=days,
        paired_days=len(valid),
        total_days=len(days),
        same_clock=same_clock,
        extra_cut_eligible=extra,
        total_delta=delta if valid else None,
        mean_day_delta=_ratio(delta, len(valid)),
        eligible=denominator,
        delta_per_eligible=_ratio(delta, denominator),
        wins=sum(d["delta"] > 1e-8 for d in valid),
        ties=sum(abs(d["delta"]) <= 1e-8 for d in valid),
        losses=sum(d["delta"] < -1e-8 for d in valid),
        timing_changes=_timing(treatment, control),
        status=label,
        **uncertainty,
    )


def compare(experiment, arms):
    groups = _groups(experiment["cycles"])
    pairs = [
        ("ai", "features"),
        ("ai", "rules"),
        ("features", "rules"),
        ("selection_only", "features"),
        ("timing_only", "fixed_features"),
        ("ai", "selection_only"),
        ("ai", "vcp_5m"),
        ("ai_flow", "ai"),
        ("ai_fast", "features_fast"),
        ("features_fast", "features"),
        ("ai_fast", "ai"),
    ]
    return {
        f"{a}_vs_{b}": _pair(arms[a], arms[b], groups, a.endswith("_fast") == b.endswith("_fast"))
        for a, b in pairs
        if a in arms and b in arms
    }


def monitor_audit(cycles):
    """Changes describe coverage and arrival history. They never supply executable prices."""
    counts = Counter()
    seen = set()
    for cycle in cycles:
        for row in cycle["candidates"]:
            for e in row.get("monitor_events", []):
                if e["event_id"] in seen:
                    raise ValueError("duplicate monitor event")
                seen.add(e["event_id"])
                counts[e["kind"]] += 1
    return {"events": len(seen), "kinds": dict(counts), "used_for_selection": False}
