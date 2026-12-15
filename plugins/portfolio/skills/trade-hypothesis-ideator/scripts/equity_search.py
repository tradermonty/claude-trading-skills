"""Screen stock research proposals against a user-supplied research history."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

AXES = ("evidence", "independence", "feasibility", "sample", "costs", "portfolio_contribution")
IDENTITY = ("family", "variant", "parent")
CARD = (*IDENTITY, "signal", "requires", "horizon_sessions", "counterparty", "persistence")
CARD += ("resolution", "control", "falsifier", "ratings", "evidence_source")
ENTRY = (*IDENTITY, "seen_periods", "status", "evidence", "blockers")


def label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected nonempty text")
    return re.sub(r"[\s_-]+", "-", value.strip().casefold())


def rows(obj, key):
    if not isinstance(obj, dict) or not isinstance(obj.get(key), list):
        raise ValueError(f"expected list: {key}")
    return obj[key]


def require(obj, *keys):
    if not isinstance(obj, dict) or not set(keys) <= obj.keys():
        raise ValueError(f"expected object with {', '.join(keys)}")


def exact(obj, *keys):
    require(obj, *keys)
    extra = sorted(obj.keys() - set(keys))
    if extra:
        raise ValueError(f"unexpected field: {', '.join(map(repr, extra))}")


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate key: {key!r}")
        obj[key] = value
    return obj


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)


def families(catalog):
    exact(catalog, "families", "candidates")
    names = {}
    for item in rows(catalog, "families"):
        exact(item, "family", "aliases")
        primary = label(item["family"])
        for name in [primary, *rows(item, "aliases")]:
            key = label(name)
            if key in names:
                raise ValueError(f"ambiguous alias: {key}")
            names[key] = primary
    return names


def resolve(names, value):
    key = label(value)
    if key not in names:
        raise ValueError(f"unknown mechanism: {key}")
    return names[key]


def identity(item, names, previous):
    require(item, *IDENTITY)
    family = resolve(names, item["family"])
    variant = label(item["variant"])
    parent = item["parent"]
    if parent is not None:
        key = label(parent)
        if key == variant or previous.get(key) != family:
            raise ValueError(f"invalid parent for {variant}")
    return family, variant


def history(ledger, names):
    exact(ledger, "version", "entries")
    if type(ledger["version"]) is not int or ledger["version"] != 1:
        raise ValueError("expected ledger version 1")
    groups = defaultdict(list)
    previous = {}
    for item in rows(ledger, "entries"):
        exact(item, *ENTRY)
        family, variant = identity(item, names, previous)
        if variant in previous:
            raise ValueError(f"duplicate history: {variant}")
        if item["status"] not in ("tested", "blocked", "rejected"):
            raise ValueError("invalid history status")
        if item["status"] == "tested" and not rows(item, "seen_periods"):
            raise ValueError(f"tested entry needs seen_periods: {variant!r}")
        if item["evidence"] is not None:
            label(item["evidence"])
        for value in rows(item, "blockers") + rows(item, "seen_periods"):
            label(value)
        previous[variant] = family
        groups[family].append(item)
    return groups, previous


def validate_card(card):
    exact(card, *CARD)
    for key in ("signal", "counterparty", "persistence", "resolution", "falsifier"):
        label(card[key])
    exact(card["control"], "rule", "timing")
    for key in ("rule", "timing"):
        label(card["control"][key])
    if type(card["horizon_sessions"]) is not int or card["horizon_sessions"] < 1:
        raise ValueError("expected positive horizon_sessions")
    fields = {label(field) for field in rows(card, "requires")}
    if not fields:
        raise ValueError("missing data requirements")
    ratings = card["ratings"]
    require(ratings, *AXES)
    if set(ratings) != set(AXES):
        raise ValueError("unexpected rating axis")
    for rating in ratings.values():
        if rating is not None and (type(rating) is not int or not 0 <= rating <= 4):
            raise ValueError("ratings must be null or integers 0..4")
    if ratings["evidence"] is not None or card["evidence_source"] is not None:
        label(card["evidence_source"])
    return fields


def search(catalog, ledger, mechanism=None, available=None, horizon=None):
    names = families(catalog)
    groups, previous = history(ledger, names)
    target = resolve(names, mechanism) if mechanism is not None else None
    fields = None if available is None else {label(value) for value in available}
    if horizon is not None and (type(horizon) is not int or horizon < 1):
        raise ValueError("expected positive horizon")
    results = {"ranked": [], "unrated": [], "excluded": []}
    representatives = {}
    seen = set()
    for card in rows(catalog, "candidates"):
        family, variant = identity(card, names, previous)
        if variant in seen or previous.get(variant, family) != family:
            raise ValueError(f"conflicting variant: {variant}")
        seen.add(variant)
        required = validate_card(card)
        # Classify before filtering so a narrower search cannot create novelty.
        representative = representatives.setdefault(family, variant)
        if target is not None and family != target:
            continue
        if fields is not None and not required <= fields:
            continue
        if horizon is not None and card["horizon_sessions"] != horizon:
            continue

        prior = groups[family]
        blocked = any(item["status"] != "tested" or item["blockers"] for item in prior)
        novelty = "parameter_variant" if prior or variant != representative else "new_mechanism"
        if variant in previous:
            novelty = "already_seen"
        result = dict(card, family=family, history=prior, novelty=novelty, score=None)
        if blocked or variant in previous:
            result["reason"] = "blocked_family" if blocked else "already_seen"
            results["excluded"].append(result)
        elif None in card["ratings"].values():
            results["unrated"].append(result)
        else:
            result["score"] = sum(card["ratings"].values()) / len(AXES)
            results["ranked"].append(result)
    results["ranked"].sort(key=lambda row: (-row["score"], label(row["variant"])))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--mechanism")
    parser.add_argument("--available", nargs="+", help="All available data fields")
    parser.add_argument("--horizon", type=int, help="Exact holding period in sessions")
    args = parser.parse_args()
    try:
        result = search(
            load(args.catalog),
            load(args.ledger),
            args.mechanism,
            args.available,
            args.horizon,
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
