"""Generate a compact, fully auditable experiment with deliberately mixed results."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def _at(day, seconds):
    when = datetime.fromisoformat(day + "T14:35:00") + timedelta(seconds=seconds)
    return when.isoformat() + "Z"


def _cycle(day, offset, scenario, watchlist):
    decisions = []
    tape = []
    for i, symbol in enumerate(watchlist, 1):
        key = str(i)
        active = scenario["active"]
        valid = active == "all" or i in active
        action = scenario.get("timing", "now")
        status = scenario.get("status", "ok") if valid else "excluded"
        available = _at(day, offset + 1)
        features = scenario.get("features", {}).get(key, 60 - i)
        fit = scenario.get("fits", {}).get(key, 75 - i % 5)
        decisions.append(
            {
                "symbol": symbol,
                "source_rank": i,
                "eligible": valid,
                "reasons": [] if valid else ["outside_setup"],
                "feature_score": features,
                "max_entry": scenario.get("cap"),
                "expires_at": _at(day, offset + 30),
                "judgment": {
                    "status": status,
                    "timing": action if status == "ok" else None,
                    "fit": fit if status == "ok" else None,
                    "decision_at": available,
                    "available_at": available,
                },
            }
        )
        if not valid:
            continue
        entry, exit_bid = scenario.get("prices", {}).get(
            key, [100, scenario.get("exit_bid", {}).get(key, 100)]
        )
        for when, bid, ask in [
            (3, entry - 0.02, entry),
            (33, entry - 0.25, entry - 0.23),
            (63, exit_bid, exit_bid + 0.02),
        ]:
            tape.append(
                dict(
                    symbol=symbol, at=_at(day, offset + when), bid=round(bid, 2), ask=round(ask, 2)
                )
            )
    return {
        "snapshot_id": f"demo-{day}-{offset}",
        "session_id": day,
        "as_of": _at(day, offset),
        "episode_id": "rebound-" + day,
        "candidates": decisions,
    }, tape


def example():
    config = json.loads((ASSETS / "scenarios.json").read_text(encoding="utf-8"))
    watchlist = [f"SIM{i:03}" for i in range(1, 31)]
    first, second = config["selection"], config["timing"]
    cases = [
        (first["date"], [dict(first, active="all")]),
        (
            second["date"],
            [
                dict(active=[2, 7], prices=second[k], cap=second["cap"], timing=t)
                for k, t in (("early", "wait"), ("late", "now"))
            ],
        ),
        (config["no_signal"], [dict(active=[])]),
        (config["outage"], [dict(active=[2], status="timeout")]),
        (config["abstention"], [dict(active=[2], status="abstained")]),
    ]
    sessions, cycles, tape = [], [], []
    for day, scenarios in cases:
        cutoffs = []
        for i, scenario in enumerate(scenarios):
            cycle, quotes = _cycle(day, 300 * i, scenario, watchlist)
            cutoffs.append(cycle["as_of"])
            cycles.append(cycle)
            tape.extend(quotes)
        sessions.append(
            dict(session_id=day, open=day + "T14:30:00Z", close=day + "T21:00:00Z", cutoffs=cutoffs)
        )
    plan = dict(
        schema_version="1.0",
        strategy="rebound",
        mode="simulation",
        watchlist=watchlist,
        sessions=sessions,
        versions=dict(
            model="fictional",
            rubric_id="fictional-1",
            template_version="example-1",
            feature_version="sample-1",
            rules="source-1",
            features="scripted-1",
        ),
        cadence_seconds=300,
        review_ms=2000,
        delay_ms=250,
        slots=5,
        initial_capital=50000,
        allocation_usd=10000,
        slippage_bps=2,
        fee_bps=1,
        hold_seconds=60,
        min_fit=65,
        resolution="quote",
    )
    return {
        "plan": plan,
        "cycles": cycles,
        "observations": sorted(tape, key=lambda q: (q["at"], q["symbol"])),
    }
