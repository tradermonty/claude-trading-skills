"""Freeze one local signal study, the split and all search limits before proposing rules."""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

from gs_common import digest, read_json, require

VERSION = "1.0"
RANKING = "median_sharpe_worst_drawdown_complexity_id"
ID = r"[a-z0-9][a-z0-9_-]{0,63}"
NAME = r"[A-Za-z0-9][A-Za-z0-9._:-]{0,63}"
FIELDS = """schema schema_version execution_id family_id hypothesis_id revision_id rationale falsifier
instrument calendar signal_study catalog_sha256 panel_sha256 data_sha256 conditions
holding_sessions max_conditions capital currency costs annualization minimum_round_trips
development validation validation_seen embargo_sessions seeds ranking limits
crossover_probability mutation_probability"""


def _keys(value, fields, path):
    expected = set(fields.split())
    require(isinstance(value, dict), f"{path}: expected object")
    require(
        set(value) == expected,
        f"{path}: missing or unsupported fields {sorted(expected ^ set(value))}",
    )


def _match(value, pattern, name):
    require(isinstance(value, str) and re.fullmatch(pattern, value), f"invalid {name}")


def _integer(value, lo, hi, name):
    require(type(value) is int and lo <= value <= hi, f"{name}: integer {lo}..{hi} required")


def _number(value, lo, hi, name):
    require(type(value) in (float, int) and lo <= value <= hi, f"{name}: out of range")


def _budget(config):
    limits = config["limits"]
    _keys(
        limits,
        "slots_per_arm proposals_per_arm fold_runs generations population elite tournament finalists",
        "limits",
    )
    for key, high in (
        ("slots_per_arm", 300),
        ("fold_runs", 5000),
        ("generations", 30),
        ("population", 100),
        ("tournament", 100),
        ("finalists", 10),
    ):
        _integer(limits[key], 1, high, "limits." + key)
    _integer(limits["elite"], 0, limits["population"], "limits.elite")
    _integer(limits["proposals_per_arm"], limits["slots_per_arm"], 3000, "limits.proposals_per_arm")
    require(
        limits["slots_per_arm"] <= limits["population"] * limits["generations"],
        "insufficient generations or population",
    )
    require(limits["finalists"] <= limits["slots_per_arm"], "finalists exceed slots")
    _keys(config["seeds"], "genetic random", "seeds")
    for arm, seed in config["seeds"].items():
        _integer(seed, 0, 999_999_999_999, "seeds." + arm)
    for key in ("crossover_probability", "mutation_probability"):
        _number(config[key], 0, 1, key)


def _validate(config):
    _keys(config, FIELDS, "config")
    require(
        (config["schema"], config["schema_version"]) == ("genetic_strategy_search", VERSION),
        "expected genetic_strategy_search 1.0",
    )
    for name in ("execution_id", "family_id", "hypothesis_id", "revision_id"):
        _match(config[name], ID, name)
    require(
        len(
            {
                re.sub(r"[-_]+", "-", config[k])
                for k in ("family_id", "hypothesis_id", "revision_id")
            }
        )
        == 3,
        "journal IDs must be distinct",
    )
    for name in ("instrument", "calendar"):
        _match(config[name], NAME, name)
    for key in ("rationale", "falsifier"):
        require(
            isinstance(config[key], str) and config[key].strip() and len(config[key]) <= 1000,
            f"{key}: expected nonempty text",
        )
    _match(config["signal_study"], r"[A-Za-z0-9][A-Za-z0-9._-]*\.json", "signal_study")
    for pin in ("catalog_sha256", "panel_sha256", "data_sha256"):
        _match(config[pin], r"[a-f0-9]{64}", pin)
    require(isinstance(config["conditions"], dict) and config["conditions"], "conditions: required")
    _integer(config["max_conditions"], 1, 3, "max_conditions")
    horizons = config["holding_sessions"]
    require(
        isinstance(horizons, list) and 1 <= len(horizons) <= 64,
        "holding_sessions: expected 1..64 horizons",
    )
    for h in horizons:
        _integer(h, 1, 1000, "holding_sessions")
    require(config["ranking"] == RANKING, "unsupported ranking")
    require(config["validation_seen"] is False, "validation already seen: choose an unused slice")
    require(
        isinstance(config["development"], list) and 1 <= len(config["development"]) <= 8,
        "development: require 1..8 folds",
    )
    _integer(config["embargo_sessions"], 0, 20000, "embargo_sessions")
    _integer(config["minimum_round_trips"], 1, 10000, "minimum_round_trips")
    _integer(config["annualization"], 1, 366, "annualization")
    _match(config["currency"], "[A-Z]{3}", "currency")
    _number(config["capital"], 1e-8, 1e12, "capital")
    _keys(config["costs"], "fee_bps slippage_bps", "costs")
    for name, amount in config["costs"].items():
        _number(amount, 0, 9999, "costs." + name)
    require(sum(config["costs"].values()) < 10000, "costs: one-way rate must be below 100%")
    _budget(config)


def _folds(config, dates, warmup_end):
    calendar = {day: i for i, day in enumerate(dates)}
    ids = set()
    lengths = []
    end = None
    for fold in [*config["development"], config["validation"]]:
        _keys(fold, "id start end", "fold")
        _match(fold["id"], NAME, "fold.id")
        require(fold["id"] not in ids, "duplicate fold ID")
        ids.add(fold["id"])
        for key in ("start", "end"):
            require(
                isinstance(fold[key], str) and fold[key] in calendar,
                f"fold.{key}: outside calendar",
            )
        start = calendar[fold["start"]]
        require(start > warmup_end, "exclude indicator warm-up from scoring")
        if end is not None:
            require(
                start - end > config["embargo_sessions"],
                "folds overlap, out of order or embargo too short",
            )
        end = calendar[fold["end"]]
        require(2 <= end - start <= 20000, "fold needs anchor and 2..20000 ordered return dates")
        lengths.append(end - start + 1)
    require(end == len(dates) - 1, "remove all dates beyond validation, including sealed holdouts")
    return lengths


def _signal_module():
    # Resolve a fixed, installed sibling. Never take an executable path from an input.
    sibling = Path(__file__).resolve().parents[2] / "strategy-signal-library" / "scripts"
    require(
        (sibling / "sig_evaluate.py").is_file(),
        "install strategy-signal-library alongside this skill",
    )
    sys.path.insert(0, str(sibling))
    try:
        import sig_evaluate
    finally:
        sys.path.pop(0)
    require(
        Path(sig_evaluate.__file__).resolve().parent == sibling,
        "unexpected strategy-signal-library location",
    )
    return sig_evaluate


def _signals(path, cfg):
    signals = _signal_module()
    catalog, panel = signals.load_study(path)
    require(
        panel.coverage["scope"] == "single" and panel.instruments == [cfg["instrument"]],
        "expected the declared single instrument",
    )
    require(panel.calendar == cfg["calendar"], "calendar mismatch")
    require(panel.digest == cfg["data_sha256"], "data_sha256 mismatch")
    require(
        hashlib.sha256(signals.canonical(catalog) + b"\n").hexdigest() == cfg["catalog_sha256"],
        "catalog_sha256 mismatch",
    )
    require(
        len(panel.sessions) <= 20001 and len(panel.sessions) * len(catalog["conditions"]) <= 200000,
        "reduce the signal grid",
    )
    timeline = []
    for s, bar in zip(panel.sessions, panel.bars[cfg["instrument"]]):
        prices = None if bar is None else [bar[k] for k in ("open", "high", "low", "close")]
        require(prices is None or max(prices) <= 1e12, "bar outside runner price limits")
        timeline.append({**s, "bar": prices, "states": {}})
    by_date = {s["session"]: i for i, s in enumerate(timeline)}
    h = hashlib.sha256()
    warmup = -1
    for row in signals.rows(catalog, panel):
        h.update(signals.canonical(row) + b"\n")
        name = row["signal_id"]
        if name in cfg["conditions"]:
            i = by_date[row["session"]]
            timeline[i]["states"][name] = row["state"]
            if row["reason"] in ("WARM_UP", "NO_PREVIOUS"):
                warmup = max(warmup, i)
    require(h.hexdigest() == cfg["panel_sha256"], "panel_sha256 mismatch")
    require(
        all(row["states"].keys() == cfg["conditions"].keys() for row in timeline),
        "incomplete conditions on signal grid",
    )
    return catalog, timeline, warmup, panel.source_revision


def _capacity(config, count, lengths):
    limits = config["limits"]
    slots = min(count, limits["slots_per_arm"])
    finalists = min(slots, limits["finalists"])
    runs = 2 * (slots * (len(lengths) - 1) + finalists)
    require(runs <= limits["fold_runs"], "fold_runs cannot cover both arms and validation")
    require(
        2 * (slots * sum(lengths[:-1]) + finalists * lengths[-1]) <= 500000,
        "reduce fold-session budget",
    )
    return runs


def build_plan(path):
    from gs_evolve import grammar

    config = read_json(path, 2 << 20)
    _validate(config)
    catalog, timeline, warmup, revision = _signals(path.parent / config["signal_study"], config)
    space = grammar(config, catalog)
    require(space, "empty rule grammar")
    lengths = _folds(config, [s["session"] for s in timeline], warmup)
    runs = _capacity(config, len(space), lengths)
    plan = {
        **config,
        "schema": "genetic_search_plan",
        "tool_version": VERSION,
        "research_only": True,
        "catalog": catalog,
        "source_revision": revision,
        "price_basis": catalog["price_basis"],
        "sessions": timeline,
        "rule_count": len(space),
        "maximum_fold_runs": runs,
        "validation_status": "reserved",
        "provider_verified": False,
    }
    plan["plan_sha256"] = digest(plan)
    return plan
