import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equity_stats as stats
import mine_edges as m


def test_ties_and_null():
    assert stats.ic([1, 2, 2], [3, 1, 1]) == pytest.approx(-1)
    assert stats.ic([1, 1, 1], [1, 2, 3]) is None
    w = stats.weights([0] * 10)
    assert np.allclose(w, 0.1)
    tied = stats.weights([0, 1, 1, 2, 3, 4, 5, 6, 7, 8])
    assert np.allclose(tied[:, 1], tied[:, 2])
    assert np.allclose(tied.sum(axis=1), 1)


def test_known_effect():
    x = np.arange(30.0)
    factors = np.column_stack([np.ones(30), x % 2])
    z = stats.evaluate(x, x / 100, factors, [str(i) for i in range(30)])
    assert z["rank_ic"] == pytest.approx(1)
    assert z["adjusted_rank_ic"] == pytest.approx(1)
    assert z["q5_minus_q1"] == pytest.approx(0.24)
    assert z["quintiles"][4] == pytest.approx(0.265)
    assert stats.evaluate(x, np.ones(30), factors, list(map(str, x)))["rank_ic"] is None
    assert (
        stats.evaluate(x, x, np.column_stack([x, factors]), list(map(str, x)))["adjusted_rank_ic"]
        is None
    )


def test_forward():
    days = ["d0", "d1", "d2", "d3"]
    bars = {"d0": (1, 5), "d1": (10, 11), "d2": (12, 15), "d3": (20, 23)}
    assert m.forward(bars, days, 0, 2, ("", "")) == 1
    assert m.forward(bars, days, 0, 2, ("d2", "-0.5")) == -0.25
    assert m.forward(bars, days, 0, 2, ("d1", "-1")) == -1
    assert m.forward(bars, days, 0, 2, ("d3", "-1")) == 1
    with pytest.raises(ValueError):
        m.forward(bars, days, 0, 2, ("d0", "-1"))
    del bars["d3"]
    with pytest.raises(ValueError):
        m.forward(bars, days, 0, 2, ("", ""))


def test_overlap():
    assert stats.uncertainty([1] * 3, [0, 1, 2], 21)["se"] is None
    x = list(range(12))
    assert stats.uncertainty(x, x, 3)["se"] > stats.uncertainty(x, x, 1)["se"]


def test_skipped_month_and_future():
    rng = np.random.default_rng(1027)
    market = np.exp(np.cumsum(rng.normal(0, 0.01, 800)))
    close = np.exp(np.cumsum(rng.normal(0, 0.01, 800)))
    ends = list(range(19, 760, 20))
    before = m.features(close, market, ends)
    close[740:] *= 100
    assert np.allclose(m.features(close, market, ends), before)
    assert before[0] == pytest.approx(close[739] / close[519] - 1)
    assert before[1] == pytest.approx(np.sign(np.diff(close[519:740])).mean())


def test_costs_turnover_and_trial_count():
    assert stats.turnover({"a": 0.5, "b": 0.5}, {"b": 0.5, "c": 0.5}) == 0.5
    x = list(range(16))
    assert (
        stats.uncertainty(x, x, 2, 9)["interval"][1] > stats.uncertainty(x, x, 2, 3)["interval"][1]
    )
    with pytest.raises(ValueError):
        m.analyze(None, 21, 2)


def test_incremental_information():
    momentum = np.arange(40.0)
    market = np.ones((40, 1))
    additional = np.column_stack([market, stats.ranks(momentum)])
    assert stats.partial(momentum, momentum, additional) is None
    independent = momentum % 7
    assert stats.partial(independent, independent, additional) == pytest.approx(1)
