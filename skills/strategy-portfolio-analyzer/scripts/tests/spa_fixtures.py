"""Synthetic fixtures for the portfolio analyzer tests.

Fixtures are written into a temporary directory and hashes are computed at build time, so no hex
literals live in Python source. Returns use ``random.Random(seed).random()`` combined with ``+`` and
``*`` only (no libm-dependent draws), so every platform builds the same files.
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
from datetime import date, timedelta
from pathlib import Path


def weekday_dates(first: date, count: int):
    """``count`` consecutive weekdays starting on the first weekday on or after ``first``."""
    out = []
    cur = first
    while len(out) < count:
        if cur.weekday() < 5:
            out.append(cur)
        cur += timedelta(days=1)
    return out


def prev_weekday(d: date) -> date:
    cur = d - timedelta(days=1)
    while cur.weekday() >= 5:
        cur -= timedelta(days=1)
    return cur


def approx_normal(rng: random.Random) -> float:
    """Approximately normal draw from four uniforms, using + and * only."""
    return (rng.random() + rng.random() + rng.random() + rng.random() - 2.0) * 1.7320508


def synthetic_returns(seed: int, count: int, mean: float, scale: float):
    rng = random.Random(seed)
    return [mean + scale * approx_normal(rng) for _ in range(count)]


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_series(path: Path, dates, values, column="net_return"):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["date," + column]
    for d, v in zip(dates, values):
        lines.append(d.isoformat() + "," + repr(float(v)))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


DEFAULT_COSTS = {
    "incremental_turnover_bps": {"default": 0.0, "by_strategy": {}},
    "turnover_convention": "sum_abs_traded_notional",
    "initial_funding": "from_parent",
    "internal_strategy_costs": "included_in_net_returns",
}


class Workspace:
    """A manifest plus its CSV files in a temporary directory."""

    def __init__(self, root: Path, manifest: dict, dates):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.manifest = manifest
        self.dates = dates
        self.path = root / "manifest.json"
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.manifest, indent=2) + "\n", encoding="utf-8")

    def rehash(self, strategy_id: str):
        for s in self.manifest["strategies"]:
            if s["id"] == strategy_id:
                s["sha256"] = sha256_file(self.root / s["path"])
        self.save()

    def strategy(self, strategy_id: str) -> dict:
        return next(s for s in self.manifest["strategies"] if s["id"] == strategy_id)

    def rewrite_series(self, strategy_id, dates, values, column="net_return"):
        s = self.strategy(strategy_id)
        write_series(self.root / s["path"], dates, values, column)
        self.rehash(strategy_id)


def strategy_entry(root: Path, sid, dates, values, role="strategy", capital=100.0):
    rel = "series/" + sid + ".csv"
    write_series(root / rel, dates, values)
    return {
        "id": sid,
        "name": "Synthetic " + sid,
        "version": "v1",
        "run_id": None,
        "role": role,
        "provenance": {"producer": "synthetic", "producer_version": "1", "note": None},
        "path": rel,
        "sha256": sha256_file(root / rel),
        "value_column": "net_return",
        "flow_treatment": "none",
        "basis": "net",
        "internal_costs": "included_in_net_returns",
        "total_return": True,
        "return_unit": "decimal",
        "currency": "USD",
        "initial_capital": capital,
        "start_date": prev_weekday(dates[0]).isoformat(),
        "exposure": {"embedded_leverage": "unknown", "shorts": "unknown"},
    }


def make_workspace(
    root: Path,
    returns: dict,
    weights: dict,
    *,
    roles=None,
    capital=100.0,
    first=date(2024, 1, 2),
    rebalance=None,
    costs=None,
    cash=None,
    passive=None,
    scenarios=None,
    extra=None,
):
    """Build a manifest over weekday-calendar series. ``returns`` maps strategy id -> returns."""
    roles = roles or {}
    count = len(next(iter(returns.values())))
    dates = weekday_dates(first, count)
    strategies = [
        strategy_entry(root, sid, dates, vals, roles.get(sid, "strategy"))
        for sid, vals in returns.items()
    ]
    base = {
        "id": "base",
        "label": "Base allocation",
        "kind": "base",
        "weights": weights,
        "selection": "predeclared",
    }
    manifest = {
        "schema": "strategy_portfolio_analysis_manifest",
        "schema_version": "1.0",
        "analysis_id": "spa-test",
        "as_of": dates[-1].isoformat(),
        "currency": "USD",
        "initial_capital": capital,
        "window": {"start": prev_weekday(dates[0]).isoformat(), "end": dates[-1].isoformat()},
        "alignment": {"mode": "strict"},
        "calendar": {"kind": "weekdays", "holidays": []},
        "strategies": strategies,
        "cash": cash,
        "passive_control": passive,
        "rebalance": rebalance or {"policy": "buy_and_hold"},
        "costs": copy.deepcopy(costs or DEFAULT_COSTS),
        "scenarios": [base] + list(scenarios or []),
        "leave_one_out": None,
        "grids": [],
        "selection": None,
        "holdings": [],
        "sector_exposures": [],
        "stress_windows": [],
        "risk_limits": None,
        "provenance": {},
    }
    manifest.update(extra or {})
    return Workspace(root, manifest, dates)


def funded(sid, candidate, moves, parent="base", selection="predeclared", **more):
    out = {
        "id": sid,
        "label": "Funded " + sid,
        "kind": "funded_candidate",
        "parent": parent,
        "candidate": candidate,
        "moves": moves,
        "selection": selection,
    }
    out.update(more)
    return out


def issue_workspace(root: Path, count=80, **kwargs):
    """The issue example: equity 60, diversifier 30, candidate 0, cash 10 (declared zero)."""
    returns = {
        "equity": synthetic_returns(11, count, 0.0006, 0.010),
        "div": synthetic_returns(12, count, 0.0002, 0.004),
        "cand": synthetic_returns(13, count, 0.0003, 0.006),
    }
    weights = {"equity": 0.6, "div": 0.3, "cand": 0.0, "cash": 0.1}
    cash = {"mode": "declared_zero", "note": "synthetic zero yield"}
    scenarios = [funded("funded", "cand", [{"from": "equity", "to": "cand", "weight": 0.1}])]
    return make_workspace(root, returns, weights, cash=cash, scenarios=scenarios, **kwargs)


ACTIVITY_HEADER = "start_date,date,strategy_id,active\n"


def with_activity(ws, contents=ACTIVITY_HEADER, **options):
    path = ws.root / "activity.csv"
    path.write_bytes(contents.encode("utf-8"))
    ws.manifest["activity"] = {
        "path": path.name,
        "sha256": sha256_file(path),
        "definition": "any_gross_exposure",
        "interval": "previous_aligned_close_to_close",
        "fixed_before_outcomes": True,
        **options,
    }
    ws.save()
    return ws
