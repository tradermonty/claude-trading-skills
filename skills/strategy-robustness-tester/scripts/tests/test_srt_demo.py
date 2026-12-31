"""Hand-check the fictional strategy at the open, close and end of sample."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from srt_demo import _perturb, _shuffle, simulate, validate_demo


def _study():
    return {
        "runner_version": "demo-ma-v1",
        "decision_clock": "close",
        "fill_clock": "next_open",
        "costs": {"fee_bps": 6, "slippage_bps": 4},
        "rule": {"id": "demo-ma", "parameters": {"lookback": 2}},
        "bars": [
            ["2024-01-04", 100, 100, 100, 100],
            ["2024-01-05", 100, 110, 100, 110],
            ["2024-01-08", 120, 132, 120, 132],
            ["2024-01-09", 145, 145, 119, 119],
            ["2024-01-10", 108, 108, 90, 90],
            ["2024-01-11", 90, 90, 90, 90],
        ],
    }


def _run(study, kind="baseline", seed=0, **changes):
    return simulate(study, {"variant": {"kind": kind, **changes}, "seed": seed})


def test_friday_decision_monday_open_and_both_cost_legs():
    result = _run(_study())
    friday, monday, tuesday, wednesday, thursday = result["rows"]
    assert friday == ["2024-01-05", 0, 0, 0, 0]
    # No participation in the gap to Monday's entry open.
    assert monday[0] == "2024-01-08"
    assert monday[1:] == pytest.approx([1.1 / 1.001 - 1, 1 / 1.001, 1, 0.001 / 1.001])
    assert tuesday[1:] == pytest.approx([119 / 132 - 1, 0, 1, 0])
    assert wednesday[1:] == pytest.approx([108 / 119 * 0.999 - 1, 108 / 119, 0, 0.108 / 119])
    assert thursday[1:] == [0, 0, 0, 0]
    assert result["round_trips"] == 1
    assert result["missed_fills"] == 0


def test_extra_delay_uses_sessions_and_reruns_state():
    study = _study()
    entry = _run(study, "execution_delay", leg="entry", sessions=1)["rows"]
    assert entry[1][1:] == [0, 0, 0, 0]
    assert entry[2][1] == pytest.approx(119 / 145 / 1.001 - 1)
    assert entry[3][3] == 0
    delayed_exit = _run(study, "execution_delay", leg="exit", sessions=1)
    assert delayed_exit["rows"][3][1:] == pytest.approx([90 / 119 - 1, 0, 1, 0])
    assert delayed_exit["rows"][4][1:] == pytest.approx([-0.001, 1, 0, 0.001])
    study["bars"].pop()
    pending = _run(study, "execution_delay", leg="exit", sessions=1)
    assert pending["rows"] == delayed_exit["rows"][:-1]
    assert pending["missed_fills"] == 1
    assert pending["round_trips"] == 0


def test_neighbor_rebuilds_decisions_without_future_prices():
    study = _study()
    original = _run(study)
    neighbor = _run(study, "adjacent_parameter", parameter="lookback", value=3)
    assert neighbor["rows"][1][3] == 0
    assert neighbor["rows"][2][3] == 1
    study["bars"][-1][1:] = [180, 190, 100, 155]
    assert _run(study)["rows"][:-1] == original["rows"][:-1]


def test_seeded_ohlc_perturbation_and_zero_parity():
    study = _study()
    assert _run(study, "price_noise", seed=91, bound=0) == _run(study)
    noisy = _run(study, "price_noise", seed=91, bound=0.05)
    assert noisy == _run(study, "price_noise", seed=91, bound=0.05)
    assert noisy != _run(study, "price_noise", seed=92, bound=0.05)
    for before, after in zip(study["bars"], _perturb(study["bars"], 0.05, 91)):
        assert before[0] == after[0]
        multiplier = after[1] / before[1]
        assert 0.95 <= multiplier <= 1.05
        assert after[1:] == pytest.approx([x * multiplier for x in before[1:]])
    assert study == _study()


def test_shuffled_entries_preserve_block_counts_and_warmup():
    eligible = [False, False, True, True, False, False, True, False]
    shuffled = _shuffle(eligible, 2, 3, 45)
    assert shuffled[:2] == eligible[:2]
    for start in (2, 5):
        assert sum(shuffled[start : start + 3]) == sum(eligible[start : start + 3])
    study = json.loads((SCRIPTS.parent / "assets/example/study.json").read_bytes())
    assert study["baseline"] == [row[:2] for row in _run(study)["rows"]]
    a = _run(study, "random_timing", seed=0, block_size=20)
    assert a == _run(study, "random_timing", seed=0, block_size=20)
    assert a != _run(study, "random_timing", seed=1, block_size=20)


@pytest.mark.parametrize(
    "key,value",
    [
        ("runner_version", "import-foreign-code"),
        ("decision_clock", "open"),
        ("fill_clock", "close"),
        ("rule", {"id": "demo-ma", "parameters": {"lookback": True}}),
        ("rule", {"id": "demo-ma", "parameters": {"lookback": 1}}),
        ("rule", {"id": "demo-ma", "parameters": {"lookback": 2, "other": 1}}),
        ("rule", {"id": "other", "parameters": {"lookback": 2}}),
    ],
)
def test_demo_does_not_accept_unsupported_models(key, value):
    study = _study()
    study[key] = value
    with pytest.raises(ValueError):
        validate_demo(study)


def test_price_perturbation_never_emits_zero_after_underflow():
    with pytest.raises(ValueError, match="positive"):
        _perturb([["2024-01-02", *([5e-324] * 4)]], 0.99, 1)


def test_unimplemented_request_cannot_be_replayed_as_baseline():
    with pytest.raises(ValueError, match="unsupported"):
        _run(_study(), "unrecognized")
