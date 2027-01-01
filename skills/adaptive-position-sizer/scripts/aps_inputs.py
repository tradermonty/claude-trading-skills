"""Strict v1 study reader. Parse and hash the same bytes for each file."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
from datetime import date, datetime
from pathlib import Path

from aps_replay import net_r

FILES = ("study.json", "signals.csv", "outcomes.csv", "marks.csv", "reference.csv")
IDENTIFIER = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}")
SIGNAL = "signal_id symbol sector decision_at priority blocked entry stop".split()
OUTCOME = "signal_id exit_at exit_price label_at".split()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    require(len(pairs) == len(dict(pairs)), "duplicate JSON key")
    return dict(pairs)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def number(value, name, minimum=None, maximum=None):
    require(type(value) in (str, int, float), f"invalid {name}")
    n = float(value)
    require(math.isfinite(n), f"nonfinite {name}")
    if minimum is not None:
        require(n >= minimum, f"{name} below minimum")
    if maximum is not None:
        require(n <= maximum, f"{name} above maximum")
    return n


def validate(c):
    require(isinstance(c, dict), "expected study object")
    percentages = (
        "base_risk_pct max_trade_risk_pct max_open_risk_pct max_position_pct max_sector_pct"
    )
    bounds = {
        "reference_shares": (1, 10**9),
        "min_train": (2, 10**7),
        "min_sessions": (3, 10**6),
        "min_trades": (2, 10**7),
        "seed": (0, 2**32 - 1),
        "block_sessions": (1, 10**5),
        "bootstrap_samples": (100, 100000),
        "shuffle_samples": (1, 10000),
    }
    numeric = {
        "capital": (0.01, 1e15),
        "ridge_alpha": (1e-12, 1e12),
        "min_coverage": (0, 1),
        "fee_per_order": (0, None),
        "fee_per_share": (0, None),
        "slippage_bps": (0, 10000),
        "risk_tolerance": (0, 1),
        "nav_tolerance": (0, 0.01),
        "min_sharpe_gain": (0, None),
        "rule_low": (None, None),
        "rule_high": (None, None),
        **{key: (0, 100) for key in percentages.split()},
    }
    fields = (
        "schema_version strategy trial_id prior_trials complete_opportunities holdout_used "
        "features rule_feature folds sessions"
    ).split()
    require(set(c) == set(fields) | set(bounds) | set(numeric), "missing or unknown study fields")
    require(c["schema_version"] == "1.0", "unsupported schema version")
    for flag in ("complete_opportunities", "holdout_used"):
        require(type(c[flag]) is bool, f"expected boolean {flag}")
    for name in ("prior_trials", "sessions", "folds", "features"):
        values = c[name]
        require(
            isinstance(values, list)
            and all(isinstance(x, str) for x in values)
            and len(values) == len(set(values)),
            f"invalid or duplicate {name}",
        )
    strategy = c["strategy"]
    require(
        isinstance(strategy, dict)
        and set(strategy) == {"version", "universe", "entry", "stop", "exit", "priority"}
        and all(isinstance(x, str) and x.strip() for x in strategy.values()),
        "missing frozen strategy definition",
    )
    for value in [strategy["version"], c["trial_id"], *c["prior_trials"]]:
        require(isinstance(value, str) and IDENTIFIER.fullmatch(value), "invalid study identifier")
    require(c["trial_id"] not in c["prior_trials"], "trial ID reused")
    for key, (lo, hi) in bounds.items():
        require(type(c[key]) is int and lo <= c[key] <= hi, f"invalid {key}")
    for key, (lo, hi) in numeric.items():
        require(type(c[key]) in (int, float), f"expected numeric {key}")
        number(c[key], key, lo, hi)
    require(c["base_risk_pct"] > 0, "base risk must be positive")
    require(c["rule_low"] < c["rule_high"], "rule boundaries out of order")
    features = c["features"]
    require(1 <= len(features) <= 32 and c["rule_feature"] in features, "invalid features or rule")
    for name in features:
        require(
            re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name)
            and not name.endswith("_at")
            and name
            not in SIGNAL
            + OUTCOME
            + [
                "net_r",
                "outcome",
                "realized_pnl",
                "shares",
                "decision",
                "exit",
                "label",
                "features",
            ],
            "invalid or reserved feature name",
        )
    for name in ("sessions", "folds"):
        require(c[name] and c[name] == sorted(c[name]), f"expected sorted {name}")
    for day in c["sessions"]:
        require(date.fromisoformat(day).isoformat() == day, "use YYYY-MM-DD dates")
    require(set(c["folds"]) <= set(c["sessions"]), "fold outside calendar")


def rows(raw, fields, name):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(reader.fieldnames == fields, f"{name} columns must be {fields}")
    for row in reader:
        require(None not in row and None not in row.values(), f"malformed {name} row")
        yield row


def timestamp(value):
    require(
        re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value),
        "timestamps must be UTC YYYY-MM-DDTHH:MM:SSZ",
    )
    datetime.fromisoformat(value[:-1])
    return value


def _exposure_key(value, name):
    """Validate raw ASCII before folding symbol and sector aliases."""
    require(IDENTIFIER.fullmatch(value), f"invalid {name}")
    return value.upper()


def read_signals(files, c):
    columns = SIGNAL + [col for key in c["features"] for col in (key, key + "_at")]
    sessions = set(c["sessions"])
    data = {}
    sectors = {}
    for s in rows(files["signals.csv"], columns, "signals"):
        sid = s["signal_id"]
        require(sid not in data, "duplicate signal ID")
        require(IDENTIFIER.fullmatch(sid), "invalid signal_id")
        for key in ("symbol", "sector"):
            s[key] = _exposure_key(s[key], key)
        require(sectors.setdefault(s["symbol"], s["sector"]) == s["sector"], "conflicting sector")
        decision = timestamp(s["decision_at"])
        require(decision[:10] in sessions, "decision outside calendar")
        require(s["blocked"] in ("0", "1"), "blocked must be 0 or 1")
        s["blocked"] = s["blocked"] == "1"
        s["priority"] = int(s["priority"])
        for name in ("entry", "stop"):
            s[name] = number(s[name], name)
        require(0 < s["stop"] < s["entry"], "invalid entry or initial stop")
        s["features"] = {}
        for name in c["features"]:
            raw, at = s.pop(name), s.pop(name + "_at")
            require(bool(raw) == bool(at), "feature and availability must be paired")
            if raw:
                require(timestamp(at) <= decision, f"late feature {name} at {sid}")
            s["features"][name] = number(raw, name) if raw else None
        data[sid] = s
    require(data, "no signals")
    for outcome in rows(files["outcomes.csv"], OUTCOME, "outcomes"):
        s = data.get(outcome["signal_id"])
        require(s and "exit_at" not in s, "unknown or duplicate outcome")
        end, known = timestamp(outcome["exit_at"]), timestamp(outcome["label_at"])
        require(
            end[:10] in sessions and s["decision_at"] < end <= known, "invalid exit/label clock"
        )
        s.update(
            exit_at=end, label_at=known, exit_price=number(outcome["exit_price"], "exit_price", 0)
        )
        s["net_r"] = number(net_r(s, c), "net R")
    require(all("net_r" in s for s in data.values()), "missing outcome")
    return sorted(data.values(), key=lambda s: (s["decision_at"], s["priority"], s["signal_id"]))


def load_study(folder: Path, plan_path=None):
    files = {name: (folder / name).read_bytes() for name in FILES}
    config = json.loads(files["study.json"], object_pairs_hook=unique_object)
    validate(config)
    plan = {
        "schema_version": "1.0",
        "config": config,
        "strategy_digest": digest(config["strategy"]),
        "sha256": {key: hashlib.sha256(raw).hexdigest() for key, raw in files.items()},
    }
    plan["plan_digest"] = digest(plan)
    if plan_path is not None:
        stored = json.loads(plan_path.read_bytes(), object_pairs_hook=unique_object)
        require(digest(stored) == digest(plan), "frozen plan or input digest mismatch")
    signals = read_signals(files, config)
    sessions = config["sessions"]
    dates = {day: i for i, day in enumerate(sessions)}
    marks = {}
    for row in rows(files["marks.csv"], ["date", "symbol", "close"], "marks"):
        key = row["date"], _exposure_key(row["symbol"], "symbol")
        require(key[0] in dates and key not in marks, "invalid or duplicate mark")
        marks[key] = number(row["close"], "close", 0)
        require(marks[key] > 0, "nonpositive mark")
    for s in signals:
        first, last = dates[s["decision_at"][:10]], dates[s["exit_at"][:10]]
        for day in sessions[first:last]:
            require((day, s["symbol"]) in marks, f"missing mark on {day} for {s['symbol']}")
    reference = list(rows(files["reference.csv"], ["date", "nav"], "reference"))
    require([row["date"] for row in reference] == sessions, "reference calendar mismatch")
    nav = [number(row["nav"], "nav", 0) for row in reference]
    require(min(nav) > 0, "nonpositive reference NAV")
    return plan, signals, marks, nav
