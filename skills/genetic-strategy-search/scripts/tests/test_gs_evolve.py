"""Fictional finite grammars, lineage, bounded proposals and deterministic ranking."""

from __future__ import annotations

import itertools
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gs_common import digest, read_json
from gs_evolve import grammar, propose, rank
from gs_plan import _signal_module


def fixture(*specs):
    """Use the subset of a compiled v1 catalog consumed by the grammar."""
    catalog = {"features": {}, "conditions": {}}
    pins = {}
    for name, left, op, right in specs:
        for x in (left, right):
            if isinstance(x, str):
                catalog["features"][x] = {"parameter_id": digest(x)}
        pins[name] = digest([left, op, right])
        catalog["conditions"][name] = {
            "id": name,
            "left": left,
            "operator": op,
            "right": right if isinstance(right, str) else {"value": right},
            "rule_id": pins[name],
        }
    cfg = {
        "conditions": pins,
        "holding_sessions": [2, 1],
        "max_conditions": 3,
        "seeds": {"random": 22, "genetic": 42},
        "limits": {
            "slots_per_arm": 100,
            "proposals_per_arm": 300,
            "population": 20,
            "generations": 5,
            "elite": 2,
            "tournament": 3,
        },
        "crossover_probability": 0.7,
        "mutation_probability": 0.9,
    }
    return cfg, catalog


def family(n=8):
    return fixture(*[(f"c{i}", f"x{i}", "gt", 0) for i in range(n)])


def run(cfg, space, valid=True):
    history = []
    for g in range(1, cfg["limits"]["generations"] + 1):
        batch = propose(cfg, space, history, g)
        for row in batch:
            if row["status"] == "accepted":
                r = row["rule"]
                row["score"] = (
                    {"median_sharpe": r["holding_sessions"], "worst_drawdown": 0.01}
                    if valid
                    else None
                )
        history.extend(batch)
    return history


def accepted(history, arm):
    return [p for p in history if p["arm"] == arm and p["status"] == "accepted"]


def test_exhaustive_matches_both_arms_and_ranking_ties():
    cfg, cat = family(3)
    cfg["limits"]["population"] = 4
    expected = {
        (tuple(cs), h)
        for n in range(1, 4)
        for cs in itertools.combinations(["c0", "c1", "c2"], n)
        for h in (1, 2)
    }
    space = grammar(cfg, cat)
    assert len(space) == len(expected) == 14
    history = run(cfg, space)
    for arm in ("genetic", "random"):
        rules = [x["rule"] for x in accepted(history, arm)]
        assert {(tuple(r["conditions"]), r["holding_sessions"]) for r in rules} == expected
        assert len(rules) == len(expected)
    assert [p["rule"] for p in rank(accepted(history, "genetic"))] == [
        p["rule"] for p in rank(accepted(history, "random"))
    ]
    assert propose(cfg, space, history, 6) == []


def test_condition_and_horizon_order_do_not_matter():
    cfg, cat = family(5)
    space = grammar(cfg, cat)
    cfg["conditions"] = dict(reversed(list(cfg["conditions"].items())))
    cfg["holding_sessions"].reverse()
    assert space == grammar(cfg, cat)
    # Renaming local signal IDs cannot change the underlying rules.
    cfg["conditions"]["other"] = cfg["conditions"].pop("c1")
    cat["conditions"]["other"] = dict(cat["conditions"].pop("c1"), id="other")
    assert [x["rule_id"] for x in grammar(cfg, cat)] == [x["rule_id"] for x in space]


@pytest.mark.parametrize(
    "specs",
    [
        [("x", "gt", 4), ("x", "lte", 4)],
        [("x", "eq", 3), ("x", "ne", 3)],
        [("x", "gte", 5), ("x", "lt", 3)],
        [("x", "gte", 5), ("x", "lte", 5), ("x", "ne", 5)],
        [("x", "cross_above", 3), ("x", "cross_below", 4)],
        [("x", "cross_below", "y"), ("y", "lt", "x")],
        [("x", "lte", "y"), ("y", "lte", "z"), ("z", "lt", "x")],
        [("x", "gt", 3), ("y", "lt", 2), ("x", "lte", "y")],
        [("x", "eq", "y"), ("y", "eq", "z"), ("z", "ne", "x")],
    ],
)
def test_contradictions_pruned_before_dispatch(specs):
    cfg, cat = fixture(*[(str(i), *r) for i, r in enumerate(specs)])
    assert all(len(r["conditions"]) < len(specs) for r in grammar(cfg, cat))


@pytest.mark.parametrize(
    "card,op,threshold,possible",
    [
        ("CLOSE", "lte", 0, False),
        ("I-SMA", "cross_above", 0, False),  # Requires a nonpositive prior SMA.
        ("I-RSI", "gt", 100, False),
        ("I-RSI", "lt", 0, False),
        ("I-RSI", "cross_below", 101, False),  # Prior state alone is impossible.
        ("I-RSI", "cross_below", 100, True),
        ("I-RSI", "cross_above", 0, True),
        ("I-RV", "lt", 0, False),
        ("I-RV", "eq", 0, True),
        ("I-VOLUME-RATIO", "lt", 0, False),
        ("I-VOLUME-RATIO", "eq", 0, True),
        ("I-RETURN", "lt", -1, False),
        ("I-RETURN", "eq", -1, True),
    ],
)
def test_indicator_domains_apply_on_both_decisions(card, op, threshold, possible):
    cfg, cat = fixture(("test", "x", op, threshold))
    cat["features"]["x"]["card_id"] = card
    if possible:
        assert len(grammar(cfg, cat)) == len(cfg["holding_sessions"])
    else:
        with pytest.raises(ValueError, match="no consistent rules"):
            grammar(cfg, cat)


@pytest.mark.parametrize("lag,possible", [(0, False), (2, False), (3, True)])
def test_opposite_breakouts_require_disjoint_donchian_windows(lag, possible):
    study = read_json(Path(__file__).resolve().parents[2] / "assets" / "example" / "study.json")
    lower = next(f for f in study["blueprint"]["features"] if f["id"] == "lower")
    lower["lag_bars"] = lag
    study["conditions"] = [
        {"id": "above", "left": "close", "operator": "gt", "right": "upper"},
        {"id": "below", "left": "close", "operator": "lt", "right": "lower"},
    ]
    catalog = _signal_module().compile_catalog(study)
    pins = {key: c["rule_id"] for key, c in catalog["conditions"].items()}
    cfg = {"conditions": pins, "max_conditions": 2, "holding_sessions": [1]}
    groups = {tuple(r["conditions"]) for r in grammar(cfg, catalog)}
    assert groups == {("above",), ("below",)} | ({("above", "below")} if possible else set())


@pytest.mark.parametrize(
    "strong,weak",
    [
        (("x", "gt", 4), ("x", "gt", 3)),
        (("x", "gt", 4), ("x", "gte", 4)),
        (("x", "cross_above", 4), ("x", "gt", 4)),
        (("x", "lt", "y"), ("x", "ne", "y")),
    ],
)
def test_redundant_conjunctions_consume_no_extra_slots(strong, weak):
    cfg, cat = fixture(("a", *strong), ("b", *weak))
    assert len(grammar(cfg, cat)) == 4


def test_exclusions_follow_equal_operands():
    cfg, cat = fixture(("same", "x", "eq", "y"), ("a", "x", "ne", 2), ("b", "y", "ne", 2))
    space = grammar(cfg, cat)
    # x == y makes the two exclusions interchangeable. Their conjunction
    # without the equality is a distinct rule.
    assert len(space) == 2 * (3 + 1 + 1)


def test_stale_pin_and_aliases():
    cfg, cat = family(2)
    cfg["conditions"]["c0"] = "wrong"
    with pytest.raises(ValueError, match="conditions"):
        grammar(cfg, cat)
    for b in [("x", "gt", "y"), ("y", "lt", "x")]:
        cfg, cat = fixture(("a", "x", "gt", "y"), ("b", *b))
        with pytest.raises(ValueError, match="alias"):
            grammar(cfg, cat)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_conditions", 4),
        ("max_conditions", True),
        ("holding_sessions", [1, 1]),
        ("holding_sessions", [False]),
        ("holding_sessions", []),
        ("conditions", {}),
    ],
)
def test_invalid_grammar(field, value):
    cfg, cat = family()
    cfg[field] = value
    with pytest.raises(ValueError, match=field):
        grammar(cfg, cat)


def test_nominal_enumeration_cap():
    with pytest.raises(ValueError, match="50000"):
        grammar(*family(65))


def test_fixed_seeds_interruption_independent_arms_and_lineage():
    cfg, cat = family()
    space = grammar(cfg, cat)
    state = random.getstate()
    full = run(cfg, space)
    assert random.getstate() == state
    reversed_history = list(reversed([p for p in full if p["generation"] < 3]))
    for p in reversed_history:
        if p["status"] == "accepted":
            assert "score" in p
    g3 = propose(cfg, space, reversed_history, 3)
    assert g3 == [
        {k: v for k, v in p.items() if k != "score"} for p in full if p["generation"] == 3
    ]
    for arm in ("genetic", "random"):
        ids = [p["rule"]["rule_id"] for p in accepted(full, arm)]
        assert len(ids) == len(set(ids)) == 100
        counts = sum(1 for p in full if p["arm"] == arm)
        assert counts <= cfg["limits"]["proposals_per_arm"]
    assert any(p["status"] == "duplicate" for p in full)
    assert any(p["status"] == "rejected" for p in full)
    assert any(len(p["parents"]) == 2 for p in full)
    for p in full:
        earlier = {
            q["rule"]["rule_id"]
            for q in accepted(full, "genetic")
            if q["generation"] < p["generation"]
        }
        assert set(p["parents"]) <= earlier
    cfg["seeds"]["genetic"] += 1
    other = run(cfg, space)
    assert accepted(other, "random") == accepted(full, "random")
    assert accepted(other, "genetic") != accepted(full, "genetic")


def test_all_invalid_parent_pool_is_bounded_and_unranked():
    cfg, cat = family()
    history = run(cfg, grammar(cfg, cat), False)
    assert rank(accepted(history, "genetic")) == []
    assert len(accepted(history, "genetic")) == 100
    assert not any(p["parents"] for p in history)


def test_stagnation_bound_and_logged_fallback():
    cfg, cat = family()
    cfg.update(crossover_probability=0, mutation_probability=0)
    cfg["limits"]["proposals_per_arm"] = 102
    history = run(cfg, grammar(cfg, cat))
    assert len(accepted(history, "genetic")) == 100
    assert sum(p["arm"] == "genetic" for p in history) <= 102
    assert any(p["operation"] == "fallback" for p in history)
    assert all(p["status"] == "duplicate" for p in history if p["parents"])


def test_ties_resolve_in_declared_priority_order():
    def trial(name, s, d, n):
        return {
            "rule": {"rule_id": name, "conditions": list(range(n))},
            "score": None if s is None else {"median_sharpe": s, "worst_drawdown": d},
        }

    rows = [
        trial("z", 4, 0.4, 3),
        trial("c", 3, 0.1, 2),
        trial("b", 3, 0.1, 2),
        trial("a", 3, 0.2, 1),
        trial("d", 3, 0.1, 3),
        trial("x", None, 0, 1),
    ]
    assert [p["rule"]["rule_id"] for p in rank(rows)] == ["z", "b", "c", "d", "a"]
