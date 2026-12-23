"""Offline outcome analysis of pre-audited market-top component archives (#515)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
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
    if not all(type(v) in (int, float) and 0 < v < float("inf") for v in quotes):
        raise ValueError("invalid closing price")
    return Decimal(str(min(quotes[1:]))) <= Decimal("0.9") * Decimal(str(quotes[0]))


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


def evaluate(observations, prices):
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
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
    result = evaluate(rows, json.loads(prices, object_pairs_hook=unique))
    result["code_commit"] = manifest["code_commit"]
    result["config_sha256"] = manifest["config_sha256"]
    result["scores_sha256"] = manifest["scores_sha256"]
    result["closes_sha256"] = manifest["closes_sha256"]
    print(json.dumps(result, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
