"""Hand examples and an independent session-by-session bootstrap calculation."""

import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ablation_stats import contrast, metrics

OPTIONS = {"block_size": 2, "resamples": 100, "seed": 7}


def rows(returns):
    return [
        {"date": f"2025-01-{i:02}", "net_return": r, "exposure": 0.5, "turnover": 0.125}
        for i, r in enumerate(returns, 1)
    ]


def test_net_returns_include_anchor_and_sample_volatility():
    # Initial dollar falls to 0.9, rises to 1.08. Sample SD = 0.3 / sqrt(2).
    assert metrics(rows([-0.1, 0.2])) == pytest.approx(
        {
            "total_return": 0.08,
            "max_drawdown": 0.1,
            "sharpe": 0.05 * math.sqrt(252 * 2) / 0.3,
            "mean_exposure": 0.5,
            "turnover": 0.25,
        }
    )
    assert metrics(rows([0.1] * 3))["sharpe"] is None
    assert metrics(rows([0.0]))["sharpe"] is None
    assert metrics(rows([0.2, -0.1, -0.1, 0.1]))["max_drawdown"] == pytest.approx(0.19)


def test_identical_series_cancel_in_every_draw():
    a = rows([0.1, 0.2, -0.4, 0.2])
    result = contrast([(1, a), (-1, a)], "total_return", **OPTIONS)
    assert result["lower"] == result["upper"] == result["estimate"] == 0
    assert result["valid_resamples"] == OPTIONS["resamples"]


def test_drawdown_improvement_is_positive_and_includes_initial_loss():
    safer = rows([-0.10, 0.05, 0.05, 0.05])
    riskier = rows([-0.25, 0.20, 0.20, 0.20])
    result = contrast([(1, safer), (-1, riskier)], "max_drawdown", **OPTIONS)
    assert result["estimate"] == pytest.approx(0.15)


def reference_value(path, metric):
    balance = peak = 1.0
    dd = 0.0
    for r in path:
        balance *= 1 + r
        peak = max(peak, balance)
        dd = max(dd, 1 - balance / peak)
    return balance - 1 if metric == "total_return" else -dd


@pytest.mark.parametrize("metric", ["total_return", "max_drawdown"])
def test_joint_interaction_matches_reference_including_wrap_and_partial_block(metric):
    # Interaction AB - A - B + base. Five sessions force a short final block.
    inputs = [
        (1, [0.04, -0.01, -0.06, 0.07, -0.01]),
        (-1, [0.01, 0.02, -0.10, 0.06, 0.04]),
        (-1, [0.03, -0.05, -0.01, 0.01, -0.02]),
        (1, [0.01, -0.02, -0.03, 0.01, 0.01]),
    ]
    groups = [(weight, rows(path)) for weight, path in inputs]
    result = contrast(groups, metric, **OPTIONS)
    assert result == contrast(groups, metric, **OPTIONS)
    assert result["estimate"] == pytest.approx(
        sum(weight * reference_value(path, metric) for weight, path in inputs)
    )
    rng = random.Random(7)
    values = []
    for _ in range(100):
        indices = []
        for _block in range(3):
            start = int(rng.random() * 5)
            indices.extend([start, (start + 1) % 5])
        values.append(
            sum(
                weight * reference_value([path[i] for i in indices[:5]], metric)
                for weight, path in inputs
            )
        )
    values.sort()
    assert result["lower"] == pytest.approx(values[2] * 0.525 + values[3] * 0.475)
    assert result["upper"] == pytest.approx(values[96] * 0.475 + values[97] * 0.525)


def test_contrast_rejects_misaligned_calendar_and_invalid_settings():
    a = rows([0.1] * 4)
    with pytest.raises(ValueError):
        contrast([(1, a), (-1, a[::-1])], "total_return", **OPTIONS)
    with pytest.raises(ValueError):
        contrast([(1, a), (-1, a)], "other", **OPTIONS)
    for key, invalid in (("block_size", 1), ("block_size", 3), ("resamples", 0), ("seed", None)):
        options = {**OPTIONS, key: invalid}
        with pytest.raises(ValueError):
            contrast([(1, a), (-1, a)], "max_drawdown", **options)


@pytest.mark.parametrize("bad", [[], [float("inf")], [float("nan")], [-1.01], [1e160] * 2])
def test_bad_wealth_cannot_produce_a_valid_metric(bad):
    with pytest.raises(ValueError):
        metrics(rows(bad))


@pytest.mark.parametrize("metric", ["total_return", "max_drawdown"])
def test_resample_overflow_blocks_interval_instead_of_omitting_tail(metric):
    # Original path is finite. Some replicates draw the high-return block twice.
    path = rows([10.0] * 200 + [0.0] * 200)
    assert math.isfinite(metrics(path)[metric])
    with pytest.raises(ValueError, match="compounded wealth"):
        contrast([(1, path), (-1, rows([0] * 400))], metric, block_size=200, resamples=100, seed=7)
