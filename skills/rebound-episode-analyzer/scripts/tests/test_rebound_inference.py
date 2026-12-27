"""Checks for episode weights, bootstrap intervals and paired path comparisons."""

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rebound_inference import describe, estimate


def test_nothing_observed():
    assert estimate([], 17, 100) == {
        "n": 0,
        "episodes": 0,
        "mean": None,
        "lower": None,
        "upper": None,
        "influence": None,
    }
    summary = describe([], 17, 100)
    assert summary["by_regime"] == {}
    assert summary["overall"]["n"] == summary["overall"]["recovered"] == 0
    assert summary["overall"]["win_rate"]["mean"] is None


def test_many_signals_from_one_episode_give_no_interval():
    result = estimate([("d1", 3), ("d1", -2), ("d1", 2)], 17, 100)
    assert (result["n"], result["episodes"], result["mean"]) == (3, 1, 1)
    assert result["lower"] is result["upper"] is result["influence"] is None


def test_resample_whole_declines_and_ignore_the_input_order():
    samples = [("z", -5), ("a", 0), ("z", -7), ("a", 2), ("b", 2), ("z", -6)]
    original_rng = random.getstate()
    result = estimate(samples, 17, 1000)
    assert result == estimate(samples[::-1], 17, 1000)
    assert random.getstate() == original_rng
    assert result["n"] == 6 and result["episodes"] == 3
    assert result["mean"] == -1  # (-6 + 1 + 2) / 3
    assert result["influence"] == {"episode_id": "z", "mean_without": 1.5, "change": 2.5}
    collapsed = estimate([("a", 1), ("b", 2), ("z", -6)], 17, 1000)
    assert {**result, "n": 3} == collapsed
    assert result["lower"] == -6 and result["upper"] == 2


def test_seeded_interpolation_and_tied_influence():
    samples = [("b", 2), ("a", -2)]
    assert estimate(samples, 3, 100)["influence"]["episode_id"] == "a"
    # With this seed the two means from the bootstrap draws are 0 and -2.
    result = estimate(samples, 7, 2)
    assert result["lower"] == pytest.approx(-1.95)
    assert result["upper"] == pytest.approx(-0.05)


@pytest.mark.parametrize("bad", [float("inf"), float("nan"), True, "1", None])
def test_invalid_measurements_never_turn_into_cases(bad):
    with pytest.raises(ValueError):
        estimate([("a", bad)], 34, 100)


@pytest.mark.parametrize("resamples", [0, 1.5, True])
def test_invalid_resamples(resamples):
    with pytest.raises(ValueError):
        estimate([], 34, resamples)


def test_use_only_observed_pairs_and_display_recovery_censoring():
    def row(label, regime, first, addons, recovery, control):
        return {
            "episode_id": label,
            "regime": regime,
            "first_only_net": first,
            "with_addons_net": addons,
            "recovery_sessions": recovery,
            "control_delta": control,
        }

    episodes = [
        row("d1", "weak", -0.03, 0.01, 12, None),
        row("d2", "weak", 0.01, 0, 6, -0.03),
        row("d3", "strong", 0.05, None, None, None),
        row("d4", "unknown", None, None, None, None),
    ]
    summary = describe(episodes, 5, 100)
    assert describe(episodes[::-1], 5, 100) == summary
    pooled, groups = summary["overall"], summary["by_regime"]
    assert pooled["n"] == 4 and pooled["recovered"] == 2
    assert pooled["first_only_net"]["n"] == 3 and pooled["with_addons_net"]["n"] == 2
    assert pooled["incremental_net"]["n"] == 2
    assert pooled["incremental_net"]["mean"] == pytest.approx(0.015)
    assert pooled["win_rate"]["n"] == 2 and pooled["win_rate"]["mean"] == 0.5
    assert pooled["recovery_sessions"]["n"] == 2 and pooled["recovery_sessions"]["mean"] == 9
    assert pooled["control_delta"]["n"] == 1 and pooled["control_delta"]["mean"] == -0.03
    assert groups["weak"]["n"] == 2 and groups["weak"]["recovered"] == 2
    assert groups["strong"]["incremental_net"]["mean"] is None
    assert groups["unknown"]["n"] == 1 and groups["unknown"]["win_rate"]["n"] == 0
