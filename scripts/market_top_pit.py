"""Offline outcome analysis of pre-audited market-top component archives (#515)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from decimal import Context, Decimal, localcontext
from functools import lru_cache
from importlib import import_module
from pathlib import Path

import numpy as np
import pandas_market_calendars as calendars

scorer = import_module("skills.market-top-detector.scripts.scorer")
VERSION = "market-top-pit-v1"
KEYS = tuple(scorer.COMPONENT_WEIGHTS)
BANDS = ("[0,20]", "(20,40]", "(40,60]", "(60,80]", "(80,100]")


@lru_cache(maxsize=1)
def weeks():
    schedule = calendars.get_calendar("NYSE").schedule("2000-01-01", "2026-04-01")
    dates = [stamp.date().isoformat() for stamp in schedule.index]
    result = {}
    for i, stamp in enumerate(schedule.market_close):
        if stamp.year > 2025:
            break
        if stamp.isocalendar()[:2] != schedule.index[i + 1].isocalendar()[:2]:
            result[dates[i]] = (stamp.to_pydatetime(), dates[i : i + 41])
    return result


def score(row, close):
    if row["schema_version"] != VERSION or row["score_version"] != "market-top-risk-v1":
        raise ValueError("wrong protocol or score version")
    if datetime.fromisoformat(row["as_of"]) != close:
        raise ValueError("wrong session close")
    raw = row["raw"]
    if set(raw) != set(KEYS):
        raise ValueError("expected six components")
    available = {key: raw[key] is not None for key in KEYS}
    if not any(available.values()):
        raise ValueError("no components")
    values = {k: v for k, v in raw.items() if v is not None}
    if not all(type(v) in (int, float) and 0 <= v <= 100 for v in values.values()):
        raise ValueError("invalid component")
    observed, published, retrieved = (
        datetime.fromisoformat(row[field])
        for field in ("max_observation_at", "published_at", "retrieved_at")
    )
    for stamp in (observed, published, retrieved):
        if stamp.utcoffset() != timedelta(0) or stamp > close:
            raise ValueError("late or unverified input")
    if published > retrieved:
        raise ValueError("retrieval precedes publication")
    if observed > published:
        raise ValueError("publication precedes observation")
    result = scorer.calculate_composite_score(values, available)
    if result["composite_score"] != row["score"] or type(row["score"]) not in (int, float):
        raise ValueError("score mismatch")
    mask = "".join("1" if available[k] else "0" for k in KEYS)
    return mask, result["composite_score"]


def label(window, prices):
    if window[0] < "2016" <= window[-1]:
        return "purged"
    quotes = [prices.get(day) for day in window]
    if len(quotes) != 41 or any(v is None for v in quotes):
        return "incomplete_horizon"
    # Preserve the previous JSON float magnitude limits, but never round prices
    # to binary floats for ranking or threshold comparisons.
    if not all(
        (type(v) in (int, float) and 0 < v < float("inf"))
        or (isinstance(v, Decimal) and v.is_finite() and 0 < float(v) < float("inf"))
        for v in quotes
    ):
        raise ValueError("invalid closing price")
    base = Decimal(str(quotes[0]))
    low = min(Decimal(str(value)) for value in quotes[1:])
    # Multiplication by nine can add one significant digit.
    with localcontext(Context(prec=len(base.as_tuple().digits) + 1)):
        return low <= Decimal("0.9") * base


def wilson(events, n):
    if not n:
        return None
    z = 1.959963984540054
    center = (events + z * z / 2) / (n + z * z)
    half = z * (events * (1 - events / n) + z * z / 4) ** 0.5 / (n + z * z)
    return [max(0, center - half), min(1, center + half)]


def block_interval(timeline):
    # Retain missing weeks and other masks in their original calendar slots.
    n = len(timeline)
    if n < 104 or sum(v is not None for v in timeline) < 104:
        return None
    values = np.array(timeline, dtype=float)
    rng = np.random.default_rng(515)
    starts = rng.integers(0, n - 51, size=(2000, (n + 51) // 52))
    indices = (starts[:, :, None] + np.arange(52)).reshape(2000, -1)[:, :n]
    samples = values[indices]
    counts = np.isfinite(samples).sum(axis=1)
    if not counts.all():
        return None
    return np.quantile(np.nansum(samples, axis=1) / counts, [0.025, 0.975]).tolist()


def summarize(rows, length):
    bands = {}
    for index, name in enumerate(BANDS):
        timeline = [None] * length
        for pos, risk, event in rows:
            if sum(risk > edge for edge in (20, 40, 60, 80)) == index:
                timeline[pos] = event
        n = len(timeline) - timeline.count(None)
        events = timeline.count(True)
        bands[name] = dict(
            n=n,
            events=events,
            non_events=n - events,
            rate=events / n if n else None,
            wilson95=wilson(events, n),
            block95=block_interval(timeline),
        )
    counts = Counter((risk > 60, event) for _, risk, event in rows)
    tp, fp, fn, tn = [
        counts[key] for key in ((True, True), (True, False), (False, True), (False, False))
    ]
    return dict(
        n=len(rows),
        bands=bands,
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=tp / (tp + fp) if tp + fp else None,
        recall=tp / (tp + fn) if tp + fn else None,
    )


def evaluate(observations, prices, *, examples=None):
    calendar = weeks()
    scored = {}
    ids = set()
    for row in observations:
        day = row["session"]
        identifier = row["observation_id"]
        if (
            not isinstance(identifier, str)
            or not identifier.strip()
            or identifier in ids
            or day in scored
            or day not in calendar
        ):
            raise ValueError("invalid or duplicate weekly observation")
        ids.add(identifier)
        scored[day] = score(row, calendar[day][0])
    output = {}
    for split, holdout in (("development", False), ("holdout", True)):
        days = [day for day in calendar if (day >= "2016") == holdout]
        groups = {}
        excluded = Counter()
        for pos, day in enumerate(days):
            if day not in scored:
                excluded["missing_archive"] += 1
                continue
            mask, risk = scored[day]
            outcome = label(calendar[day][1], prices)
            if isinstance(outcome, str):
                excluded[outcome] += 1
                continue
            if examples is not None and (split, outcome) not in examples:
                forward = calendar[day][1][1:]
                low = min(forward, key=prices.__getitem__)
                change = Decimal(str(prices[low])) / Decimal(str(prices[day])) - 1
                examples[split, outcome] = (
                    f"{day}, score {risk}, mask {mask}, minimum forward return "
                    f"{change:.4%} on {low} ({prices[day]} to {prices[low]})"
                )
            groups.setdefault(mask, []).append((pos, risk, outcome))
        output[split] = dict(
            weeks=len(days),
            evaluated=sum(map(len, groups.values())),
            status="partial" if groups and excluded else "complete" if groups else "infeasible",
            excluded=dict(excluded),
            coverage=1 - sum(excluded.values()) / len(days),
            by_mask={key: summarize(rows, len(days)) for key, rows in groups.items()},
        )
    return dict(
        schema_version=VERSION, calibrated_probability=False, component_order=KEYS, splits=output
    )


def unique(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("duplicate JSON key")
        obj[k] = v
    return obj


def load(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"hash mismatch for {path.name}")
    return data.decode("utf-8")


def percent(value):
    return "N/A" if value is None else f"{value:.2%}"


def interval(bounds):
    return "N/A" if bounds is None else " to ".join(map(percent, bounds))


def markdown(result, examples):
    lines = [
        "# Market-top outcome analysis",
        "",
        "Event: S&P 500 closes at least 10% below the starting close within 40 sessions.",
        "These observed frequencies do not calibrate the heuristic risk score.",
        "Partial coverage may introduce selection bias. Infeasible splits have no usable weeks.",
        "Weekly windows overlap. Wilson intervals are descriptive. N/A means undefined "
        "or insufficient data for a block interval.",
        "",
        "Mask order (1 = available): " + ", ".join(result["component_order"]),
        "",
    ]
    for key in ("schema_version", "code_commit", "config_sha256", "scores_sha256", "closes_sha256"):
        lines.append(f"- {key}: `{result[key]}`")
    for split, data in result["splits"].items():
        lines.extend(
            [
                "",
                f"## {split.title()} ({data['status']})",
                "",
                f"Coverage: {data['evaluated']}/{data['weeks']} weeks ({percent(data['coverage'])})",
                "",
            ]
        )
        for reason, count in sorted(data["excluded"].items()):
            lines.append(f"- Excluded ({reason}): {count}")
        for event, name in ((True, "event"), (False, "non-event")):
            lines.append(f"- First {name}: {examples.get((split, event), 'none observed')}")
        for mask, group in sorted(data["by_mask"].items()):
            lines.extend(
                [
                    "",
                    f"### Mask {mask} (n={group['n']})",
                    "",
                    f"Alert above 60: TP {group['tp']}, FP (false alarms) {group['fp']}, "
                    f"FN (misses) {group['fn']}, TN {group['tn']}. "
                    f"Precision {percent(group['precision'])}, recall {percent(group['recall'])}.",
                    "",
                    "| Band | n | Events | Non-events | Rate | Wilson 95% | 52-week block 95% |",
                    "| --- | ---: | ---: | ---: | ---: | --- | --- |",
                ]
            )
            for name, band in group["bands"].items():
                lines.append(
                    f"| {name} | {band['n']} | {band['events']} | {band['non_events']} | "
                    f"{percent(band['rate'])} | {interval(band['wilson95'])} | "
                    f"{interval(band['block95'])} |"
                )
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--report", type=Path, help="Create a new Markdown report")
    args = parser.parse_args(argv)
    directory = args.archive
    manifest = json.loads(
        (directory / "manifest.json").read_text(encoding="utf-8"), object_pairs_hook=unique
    )
    observations = load(directory / "scores.jsonl", manifest["scores_sha256"])
    prices = load(directory / "closes.json", manifest["closes_sha256"])
    rows = [json.loads(line, object_pairs_hook=unique) for line in observations.splitlines()]
    for key, size in (("code_commit", 40), ("config_sha256", 64)):
        if not re.fullmatch(rf"[0-9a-f]{{{size}}}", manifest[key]) or any(
            row[key] != manifest[key] for row in rows
        ):
            raise ValueError(f"invalid or inconsistent {key}")
    examples = {} if args.report else None
    result = evaluate(
        rows, json.loads(prices, object_pairs_hook=unique, parse_float=Decimal), examples=examples
    )
    result["code_commit"] = manifest["code_commit"]
    result["config_sha256"] = manifest["config_sha256"]
    result["scores_sha256"] = manifest["scores_sha256"]
    result["closes_sha256"] = manifest["closes_sha256"]
    payload = json.dumps(result, sort_keys=True, allow_nan=False)
    if args.report:
        report = markdown(result, examples)
        try:
            with args.report.open("x", encoding="utf-8") as stream:
                stream.write(report)
        except OSError as exc:
            parser.error(str(exc))
    print(payload)


if __name__ == "__main__":
    main()
