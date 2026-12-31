"""Enumerate a bounded grammar, then suggest equal-budget development trials."""

from __future__ import annotations

import math
from itertools import combinations
from random import Random

from gs_common import digest, require


def _constraint_key(atoms):
    """Canonical weak/strict order on the operands, or None if inconsistent.

    A directed edge a -> b with strength 1 means a <= b, and 2 means a < b.
    Use the strongest path. Literal thresholds have their own fixed total order.
    """
    nodes = {v for a, _, b in atoms for v in (a, b)}
    variables = {v for v in nodes if isinstance(v, str)}
    constants = sorted(nodes - variables)
    edges = {(a, a): 1 for a in nodes}
    different = set()

    def add(a, b, strength):
        edges[a, b] = max(edges.get((a, b), 0), strength)

    for a, b in zip(constants, constants[1:]):
        add(a, b, 2)
    for a, op, b in atoms:
        if op == "ne":
            different.add((a, b))
        elif op == "eq":
            add(a, b, 1)
            add(b, a, 1)
        elif op in ("lt", "lte"):
            add(a, b, 2 if op == "lt" else 1)
        else:
            add(b, a, 2 if op == "gt" else 1)

    _close_order(nodes, edges)

    def equivalents(x):
        # x == y makes x != z and y != z the same exclusion.
        return frozenset(v for v in nodes if (x, v) in edges and (v, x) in edges)

    unresolved = set()
    for a, b in different:
        if (a, b) in edges:
            add(a, b, 2)
        elif (b, a) in edges:
            add(b, a, 2)
        else:
            unresolved.add(frozenset((equivalents(a), equivalents(b))))
    if different:
        _close_order(nodes, edges)
    if any(edges[a, a] == 2 for a in nodes):
        return None
    # Only tight numeric bounds matter, e.g. x > 3 AND x > 4 is just x > 4.
    pairs = frozenset((a, b, s) for (a, b), s in edges.items() if a in variables and b in variables)
    bounds = frozenset(
        (
            x,
            next(((c, edges[c, x]) for c in reversed(constants) if (c, x) in edges), None),
            next(((c, edges[x, c]) for c in constants if (x, c) in edges), None),
        )
        for x in variables
    )
    return pairs, bounds, frozenset(unresolved)


def _close_order(nodes, edges):
    for via in nodes:
        for a in nodes:
            if (a, via) not in edges:
                continue
            for b in nodes:
                if (via, b) in edges:
                    path = max(edges[a, via], edges[via, b])
                    edges[a, b] = max(path, edges.get((a, b), 0))


def _domain_bounds(atoms, features):
    """Relations guaranteed by known values in the single-source v1 catalog."""
    variables = {v for a, _, b in atoms for v in (a, b) if isinstance(v, str)}
    channels = []
    for key in variables:
        feature = features[key]
        card = feature.get("card_id")
        if card in ("CLOSE", "I-SMA", "I-DONCHIAN"):
            yield key, "gt", 0
        elif card in ("I-RSI", "I-RV", "I-VOLUME-RATIO"):
            yield key, "gte", 0
        elif card == "I-RETURN":
            # A very large price decline can round to exactly -1.
            yield key, "gte", -1
        if card == "I-RSI":
            yield key, "lte", 100
        if card == "I-DONCHIAN":
            # Half-open ranges of prior bars, measured backwards from yesterday.
            lag = feature["lag_bars"]
            channels.append((key, feature["output"], lag, lag + feature["lookback_bars"]))

    for (a, x, start, end), (b, y, other_start, other_end) in combinations(channels, 2):
        if x != y and max(start, other_start) < min(end, other_end):
            # Any shared bar has low <= high. Disjoint windows imply no order.
            yield a, "lte" if x == "prior_low" else "gte", b


def _signature(atoms, features=None):
    current, previous = [], []
    for left, op, right in atoms:
        if op == "cross_above":
            op = "gt"
            previous.append((left, "lte", right))
        elif op == "cross_below":
            op = "lt"
            previous.append((left, "gte", right))
        current.append((left, op, right))
    if features:
        current.extend(_domain_bounds(current, features))
        previous.extend(_domain_bounds(previous, features))
    now = _constraint_key(current)
    before = _constraint_key(previous)
    return (now, before) if now is not None and before is not None else None


def _atoms(pins, catalog):
    require(isinstance(pins, dict) and pins, "conditions: expected nonempty pinned comparisons")
    features = catalog["features"]
    atoms = {}
    for name, pin in pins.items():
        condition = catalog["conditions"].get(name)
        require(condition and condition["rule_id"] == pin, f"conditions.{name}: wrong rule pin")
        right = condition["right"]
        atoms[name] = (
            features[condition["left"]]["parameter_id"],
            condition["operator"],
            features[right]["parameter_id"] if isinstance(right, str) else right["value"],
        )
    require(len(set(pins.values())) == len(pins), "conditions: duplicate rule alias")
    return atoms


def grammar(config, catalog):
    """Prefer shortest representatives, breaking ties by pinned signal rule IDs."""
    pins = config["conditions"]
    atoms = _atoms(pins, catalog)
    maximum, holds = config["max_conditions"], config["holding_sessions"]
    require(type(maximum) is int and 1 <= maximum <= 3, "max_conditions: use 1 to 3")
    require(
        isinstance(holds, list)
        and holds
        and all(type(h) is int and h > 0 for h in holds)
        and len(set(holds)) == len(holds),
        "holding_sessions: expected unique positive integers",
    )
    count = sum(math.comb(len(atoms), n) for n in range(1, maximum + 1))
    require(count * len(holds) <= 50_000, "grammar: exceeds 50000 nominal rules")
    seen = set()
    space = []
    names = sorted(atoms, key=pins.__getitem__)
    features = {f["parameter_id"]: f for f in catalog["features"].values()}
    for size in range(1, maximum + 1):
        for group in combinations(names, size):
            signature = _signature([atoms[c] for c in group], features)
            if signature is None:
                continue
            if signature in seen:
                require(size != 1, "conditions: equivalent comparison alias")
                continue
            seen.add(signature)
            for horizon in sorted(holds):
                identity = {"and": [pins[c] for c in group], "holding_sessions": horizon}
                space.append(
                    {
                        "rule_id": digest(identity),
                        "conditions": sorted(group),
                        "holding_sessions": horizon,
                    }
                )
    require(space, "conditions: no consistent rules")
    return space


def _order(trial):
    score, rule = trial["score"], trial["rule"]
    return (
        -score["median_sharpe"],
        score["worst_drawdown"],
        len(rule["conditions"]),
        rule["rule_id"],
    )


def rank(trials):
    """Never promote a failed or ineligible trial to winner or parent."""
    return sorted((p for p in trials if p.get("score") is not None), key=_order)


def _pool(history, limits, generation):
    latest = rank(p for p in history if p["generation"] == generation - 1)
    elite = rank(history)[: limits["elite"]]
    active = {p["rule"]["rule_id"]: p for p in elite + latest}
    return rank(list(active.values())[: limits["population"]])


def _mutate(rng, config, names, hold):
    """Return the attempted mutation and its genes, even if the change is infeasible."""
    action = rng.choice(["add", "remove", "replace", "step"])
    other = sorted(set(config["conditions"]) - names)
    if action in ("add", "replace") and not other:
        return action, hold, "no_alternative"
    if action in ("remove", "replace"):
        names.remove(rng.choice(sorted(names)))
    if action in ("add", "replace"):
        names.add(rng.choice(other))
    if action == "step":
        values = sorted(config["holding_sessions"])
        i = values.index(hold)
        neighbors = values[max(i - 1, 0) : i] + values[i + 1 : i + 2]
        if not neighbors:
            return action, hold, "no_neighbor"
        hold = rng.choice(neighbors)
    return action, hold, None


def _child(rng, config, pool):
    def tournament(candidates):
        count = min(len(candidates), config["limits"]["tournament"])
        return min(rng.sample(candidates, count), key=_order)["rule"]

    first = tournament(pool)
    parents = [first["rule_id"]]
    names = set(first["conditions"])
    hold = first["holding_sessions"]
    operation = "tournament"
    if len(pool) > 1 and rng.random() < config["crossover_probability"]:
        second = tournament([p for p in pool if p["rule"]["rule_id"] != parents[0]])
        parents.append(second["rule_id"])
        genes = sorted(names.union(second["conditions"]))
        size = rng.randint(1, min(len(genes), config["max_conditions"]))
        names = set(rng.sample(genes, size))
        hold = rng.choice([hold, second["holding_sessions"]])
        operation = "crossover"
    reason = None
    if rng.random() < config["mutation_probability"]:
        action, hold, reason = _mutate(rng, config, names, hold)
        operation += "+" + action
    if not 1 <= len(names) <= config["max_conditions"]:
        reason = "condition_count"
    return operation, parents, tuple(sorted(names)), hold, reason


def _arm(config, space, history, generation, arm):
    limits = config["limits"]
    prior = [p for p in history if p["arm"] == arm]
    trials = [p for p in prior if p["status"] == "accepted"]
    seen = {p["rule"]["rule_id"] for p in trials}
    remaining = min(limits["slots_per_arm"], len(space)) - len(seen)
    allowance = limits["proposals_per_arm"] - len(prior)
    target = min(limits["population"], remaining, allowance)
    if target <= 0:
        return []
    # Reserve one dispatch per unfilled slot. Every rejection spends a retry.
    retries = min(2 * target, max(0, allowance - remaining))
    rng = Random(digest([arm, config["seeds"][arm], generation]))
    pool = _pool(trials, limits, generation) if arm == "genetic" else []
    lookup = {(tuple(r["conditions"]), r["holding_sessions"]): r for r in space}
    bag = [r for r in space if r["rule_id"] not in seen]
    rng.shuffle(bag)
    batch = []
    while target:
        if pool and retries:
            op, parents, names, hold, reason = _child(rng, config, pool)
            rule = lookup.get((names, hold)) if not reason else None
        else:
            while bag[-1]["rule_id"] in seen:
                bag.pop()
            rule = bag.pop()
            op = "random" if arm == "random" else ("fallback" if pool else "seed")
            parents, reason = [], None
            names, hold = tuple(rule["conditions"]), rule["holding_sessions"]
        if rule is None:
            status, reason = "rejected", reason or "excluded_conjunction"
            retries -= 1
        elif rule["rule_id"] in seen:
            status, reason = "duplicate", "already_suggested"
            retries -= 1
        else:
            status = "accepted"
            seen.add(rule["rule_id"])
            target -= 1
        row = {
            "arm": arm,
            "generation": generation,
            "rule": rule,
            "status": status,
            "parents": parents,
            "operation": op,
            "reason": reason,
        }
        if rule is None:
            row["candidate"] = {"conditions": list(names), "holding_sessions": hold}
        batch.append(row)
    return batch


def propose(config, space, history, generation):
    """Previous scores are development-only. Never borrow a trial from the other arm."""
    if not 1 <= generation <= config["limits"]["generations"]:
        return []
    return [
        row
        for arm in ("genetic", "random")
        for row in _arm(config, space, history, generation, arm)
    ]
