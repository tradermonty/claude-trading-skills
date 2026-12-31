"""Fictional rules-only frames and local monitor timing. No network or scheduler."""

from __future__ import annotations

import json
from collections import Counter
from datetime import timedelta
from pathlib import Path
from time import perf_counter

from monitor_inputs import STRATEGIES, instant, stamp

TAPE = Path(__file__).resolve().parents[1] / "assets" / "replay.json"
SIZES = (100, 200, 500)


def _decision(symbol, strategy, position, step, quote_expiry):
    # Only the fictional rebound rule for the focus symbols needs the latest quote.
    row = {
        "symbol": symbol,
        "strategy": strategy,
        "status": "ok",
        "fit": 40,
        "timing": "reject",
        "selected": False,
        "rank": None,
        "reasons": ["outside_setup"],
    }
    if position and strategy == "rebound":
        selected = step["timing"] == "now"
        row.update(
            fit=step["fit"] - 2 * (position - 1),
            timing=step["timing"],
            selected=selected,
            rank=position if selected else None,
            reasons=["recovery_confirmed"] if selected else ["waiting_for_recovery"],
            expires_at=quote_expiry,
        )
    return row


def frames(size=1):
    """Expand the small tape to compatible snapshot/decision pairs, then a clock tick."""
    if type(size) is not int or not 1 <= size <= 500:
        raise ValueError("simulation needs 1 to 500 symbols")
    tape = json.loads(TAPE.read_text(encoding="utf-8"))
    symbols = ["BOUNCE"] if size == 1 else [f"SIM{i:03}" for i in range(1, size + 1)]
    # Mirror the five fictional rebound selections in the ranker's shortlist example.
    order = tape["initial_priority"]
    for index, step in enumerate(tape["updates"], 1):
        order = step.get("priority", order)
        leaders = symbols if size == 1 else [symbols[i - 1] for i in order if i <= size]
        positions = {symbol: n for n, symbol in enumerate(leaders, 1)}
        now = step["as_of"]
        quote_expiry = stamp(instant(now) + timedelta(seconds=tape["quote_ttl_s"]))
        snapshot = {
            "schema_version": "rules-1.0",
            "mode": "simulation",
            "run_id": f"demo-{size}",
            "watchlist_revision": "r1",
            "session_id": tape["session_id"],
            "session_close": tape["session_close"],
            "source": "fictional",
            "snapshot_id": f"demo-{size}-{index}",
            "as_of": now,
            "rows": [
                {
                    "symbol": symbol,
                    "status": "ok",
                    "received_at": now,
                    "expires_at": tape["bar_expires_at"],
                }
                for symbol in symbols
            ],
        }
        decisions = {
            "schema_version": "1.0",
            "adapter": "rules",
            "snapshot_id": snapshot["snapshot_id"],
            "published_at": now,
            "scope": "watchlist",
            "rubric_version": "fictional-1",
            "matrix": [
                _decision(symbol, strategy, positions.get(symbol), step, quote_expiry)
                for symbol in symbols
                for strategy in STRATEGIES
            ],
        }
        yield {"snapshot": snapshot, "decisions": decisions, "now": now}
    yield {"now": tape["clock_at"]}


def _run(size, *, timed):
    from monitor_engine import Monitor

    monitor = Monitor(watchlist_id="demo")
    focus = "BOUNCE" if size == 1 else "SIM002"
    timeline, events = [], []
    for frame in frames(size):
        operation = monitor.update if "snapshot" in frame else monitor.expire
        start = perf_counter()
        changes = operation(**frame)
        changed = perf_counter()
        view = monitor.view()
        selected = monitor.inspect(focus)
        viewed = perf_counter()
        events.extend(changes)
        cell = selected["strategies"]["rebound"]
        row = {
            "now": frame["now"],
            "step": "update" if "snapshot" in frame else "expire",
            "state": cell["state"],
            "entered_at": cell["entered_at"],
            "fit": cell["fit"],
            "rank": cell["rank"],
            "leaders": view["rankings"]["rebound"],
            "coverage": view["coverage"],
            "changes": [
                e["kind"] for e in changes if e["symbol"] == focus and e["strategy"] == "rebound"
            ],
        }
        if timed:
            row.update(
                step_ms=round((changed - start) * 1000, 3),
                view_ms=round((viewed - changed) * 1000, 3),
            )
        timeline.append(row)
    return {
        "view": view,
        "events": events,
        "summary": {
            "symbol": focus,
            "strategy": "rebound",
            "event_counts": dict(Counter(e["kind"] for e in events)),
            "timeline": timeline,
        },
    }


def replay(size=1):
    """Return a reproducible final snapshot, full change history and focus timeline."""
    return _run(size, timed=False)


def measure(size):
    """Time local updates, expiry and view reads separately from fixture generation."""
    result = _run(size, timed=True)
    counts = result["summary"]["event_counts"]
    return {
        "mode": "simulation",
        "symbols": size,
        "cells": result["view"]["coverage"]["cells"],
        "entry_count": counts["candidate_entered"],
        "expiry_count": counts["expired"],
        "cycles": result["summary"]["timeline"],
    }
