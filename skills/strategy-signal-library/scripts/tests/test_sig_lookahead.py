"""Replay the sibling lookahead tester's canonical price perturbations offline."""

from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
TESTER = SCRIPTS.parents[1] / "lookahead-bias-tester"
sys.path[:0] = [str(SCRIPTS), str(TESTER / "scripts")]

import lookahead_inputs as probe
from sig_evaluate import _compare
from sig_indicators import evaluate_feature


def _replay(data):
    """Rebuild from the entire perturbed input, never clipping it at the cutoff first."""
    observations = {
        row["event_at"]: {
            "close": row["value"],
            "available_at": row["available_at"],
            "available_dt": probe.timestamp(row["available_at"]),
        }
        for row in data["decision_inputs"]["close_price"]["rows"]
    }
    grid = [{"decision_at": at} for at in data["decision_times"]]
    bars = [observations.get(at) for at in data["decision_times"]]
    feature = {"card_id": "I-SMA", "lookback_bars": 3, "lag_bars": 0}
    means = evaluate_feature(feature, bars, grid)
    closes = evaluate_feature({**feature, "card_id": "CLOSE", "lookback_bars": 1}, bars, grid)
    return [(x, y, _compare("gt", (x, y))[0]) for x, y in zip(closes, means)]


def test_close_above_sma_is_invariant_to_future_price_perturbations():
    plan = probe.read(TESTER / "assets" / "example.json")
    baseline = _replay(plan)
    assert [row[2] for row in baseline] == ["UNKNOWN", "UNKNOWN", "TRUE", "TRUE", "TRUE"]
    seen = set()
    for name, meta, job in probe.cases(plan):
        replay = _replay(job["data"])
        if name == "repeat":
            assert replay == baseline
            continue
        stop = plan["decision_times"].index(meta["cutoff"]) + 1
        assert replay[:stop] == baseline[:stop]
        assert replay[stop:] != baseline[stop:]
        seen.add((meta["cutoff"], meta["method"]))
    assert seen == {
        (cutoff, method)
        for cutoff in plan["cutoffs"]
        for method in ("truncate_future", "replace_future_with_noise")
    }
