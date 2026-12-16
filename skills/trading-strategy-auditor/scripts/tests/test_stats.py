"""Stationary bootstrap, break-even cost stress and Deflated Sharpe (plan A5, A4, A6)."""

import math
import random
from statistics import NormalDist

import auditor_stats as st
import pytest

P = 252


def _paired(n=260, seed=5, edge=0.0008):
    rng = random.Random(seed)
    rc = [rng.gauss(0.0003, 0.008) for _ in range(n)]
    rs = [c + edge + rng.gauss(0.0, 0.002) for c in rc]
    return rs, rc


# ---------------------------------------------------------------------------
# Block lengths and index paths
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "n,expected", [(1, 1), (8, 2), (9, 3), (27, 3), (28, 4), (64, 4), (125, 5), (126, 6), (260, 7)]
)
def test_base_block_length_is_exact_ceil_cube_root(n, expected):
    assert st.base_block_length(n) == expected


def test_block_lengths_half_l0_l0_twice_l0():
    assert st.block_lengths(260) == [4, 7, 14]
    assert st.block_lengths(1) == [1, 2]


def test_same_seed_same_output_and_different_seed_differs():
    rs, rc = _paired()
    a = st.paired_interval(rs, rc, "annualized_return", "higher_is_better", P, 0.95, 300, 7)
    b = st.paired_interval(rs, rc, "annualized_return", "higher_is_better", P, 0.95, 300, 7)
    c = st.paired_interval(rs, rc, "annualized_return", "higher_is_better", P, 0.95, 300, 8)
    assert a == b
    assert a["lengths"][0]["lower"] != c["lengths"][0]["lower"]


def test_block_length_one_equals_iid_sampling():
    n, resamples, seed = 40, 5, 11
    paths = st.index_paths(n, 1, resamples, seed)
    rng = random.Random(seed)
    expected = [[int(rng.random() * n) for _ in range(n)] for _ in range(resamples)]
    assert [list(p) for p in paths] == expected


def test_circular_wrap_reaches_index_zero_after_the_last_index():
    n = 12
    paths = st.index_paths(n, 1000, 60, 3)
    wraps = [1 for path in paths for a, b in zip(path, path[1:]) if a == n - 1 and b == 0]
    assert wraps
    assert all(0 <= i < n for path in paths for i in path)


def test_long_blocks_mostly_continue_consecutively():
    paths = st.index_paths(200, 20, 50, 4)
    steps = [(b - a) % 200 for path in paths for a, b in zip(path, path[1:])]
    assert sum(1 for s in steps if s == 1) / len(steps) > 0.85  # builtin sum on ints only


def test_draws_use_only_rng_random():
    class Spy(random.Random):
        calls = []

        def random(self):
            Spy.calls.append("random")
            return super().random()

        def randrange(self, *a, **k):  # pragma: no cover - must not be called
            raise AssertionError("randrange used")

        def randint(self, *a, **k):  # pragma: no cover
            raise AssertionError("randint used")

        def choice(self, *a, **k):  # pragma: no cover
            raise AssertionError("choice used")

    real = random.Random
    try:
        st.random.Random = Spy
        st.index_paths(30, 3, 4, 99)
    finally:
        st.random.Random = real
    assert Spy.calls


# ---------------------------------------------------------------------------
# Improvement sign, percentile, interval
# ---------------------------------------------------------------------------


def test_sign_follows_metric_direction():
    rs, rc = _paired()
    hi = st.improvement(rs, rc, "annualized_return", "higher_is_better", P)
    lo = st.improvement(rs, rc, "annualized_return", "lower_is_better", P)
    assert hi > 0 and lo == pytest.approx(-hi)


def test_lower_is_better_drawdown_improvement_is_comparator_minus_strategy():
    calm = [0.001] * 60
    rough = [0.02, -0.05, 0.01, 0.02] * 15
    imp = st.improvement(calm, rough, "max_drawdown", "lower_is_better", P)
    dd_rough = st.series_metric([1 + r for r in rough], rough, "max_drawdown", P)
    assert imp == pytest.approx(dd_rough - 0.0)
    assert imp > 0


def test_percentile_linear_interpolation():
    vals = [0.0, 1.0, 2.0, 3.0, 4.0]
    assert st.percentile(vals, 0.0) == 0.0
    assert st.percentile(vals, 1.0) == 4.0
    assert st.percentile(vals, 0.5) == 2.0
    assert st.percentile(vals, 0.125) == pytest.approx(0.5)


def test_interval_contains_true_mean_on_constant_difference_series():
    rc = [0.0004 * ((-1) ** i) for i in range(160)]
    rs = [c + 0.001 for c in rc]
    out = st.paired_interval(rs, rc, "mean_excess_return", "higher_is_better", P, 0.95, 500, 1)
    truth = 0.001 * P
    assert out["point"] == pytest.approx(truth)
    for row in out["lengths"]:
        assert row["lower"] <= truth + 1e-9 and row["upper"] >= truth - 1e-9
        assert row["lower"] == pytest.approx(truth) and row["upper"] == pytest.approx(truth)


def test_interval_outcome_supported_ruled_out_inconclusive():
    rows = lambda lo, hi: {  # noqa: E731
        "point": 0.0,
        "lengths": [{"block_length": 1, "lower": lo, "upper": hi}],
    }
    assert st.interval_outcome(rows(0.02, 0.05), 0.01, False) == "supported"
    assert st.interval_outcome(rows(-0.05, 0.005), 0.01, False) == "ruled_out"
    assert st.interval_outcome(rows(-0.01, 0.05), 0.01, False) == "inconclusive"
    assert st.interval_outcome({"point": None, "lengths": []}, 0.01, False) == "undefined"


def test_interval_outcome_requires_every_block_length():
    mixed = {
        "point": 0.0,
        "lengths": [
            {"block_length": 1, "lower": 0.02, "upper": 0.05},
            {"block_length": 2, "lower": 0.0, "upper": 0.05},
        ],
    }
    assert st.interval_outcome(mixed, 0.01, False) == "inconclusive"


def test_distorted_interval_never_reports_ruled_out():
    low = {"point": 0.0, "lengths": [{"block_length": 1, "lower": -0.05, "upper": 0.005}]}
    assert st.interval_outcome(low, 0.01, True) == "unlikely_indicative"
    assert st.interval_outcome(low, 0.01, False) == "ruled_out"


@pytest.mark.parametrize("metric", ["total_return", "cagr", "sharpe", "max_drawdown"])
def test_every_primary_metric_has_a_defined_statistic(metric):
    rs, rc = _paired(n=130)
    out = st.paired_interval(rs, rc, metric, "higher_is_better", P, 0.9, 200, 2)
    assert out["point"] is not None
    assert all(r["lower"] is not None for r in out["lengths"])


def test_unsupported_metric_raises():
    with pytest.raises(ValueError):
        st.series_metric([1.0, 1.0], [0.0, 0.0], "bogus", P)


# ---------------------------------------------------------------------------
# Break-even cost
# ---------------------------------------------------------------------------


def test_breakeven_known_root():
    rc = [0.0004 * ((-1) ** i) for i in range(100)]
    rs = [c + 0.002 for c in rc]
    ts = [0.5] * 100
    tc = [0.0] * 100
    c_star, _ = st.breakeven_cost(rs, rc, ts, tc, "mean_excess_return", "higher_is_better", P)
    assert c_star == pytest.approx(40.0, abs=1e-6)


def test_breakeven_no_root_is_infinite():
    rs, rc = _paired()
    zero = [0.0] * len(rs)
    c_star, note = st.breakeven_cost(rs, rc, zero, zero, "annualized_return", "higher_is_better", P)
    assert c_star == math.inf and "1000 bps" in note


def test_breakeven_already_non_positive_is_zero():
    rs, rc = _paired(edge=-0.002)
    t = [0.1] * len(rs)
    c_star, _ = st.breakeven_cost(rs, rc, t, t, "annualized_return", "higher_is_better", P)
    assert c_star == 0.0


def test_breakeven_comparator_trading_more_means_no_root():
    rs, rc = _paired()
    c_star, _ = st.breakeven_cost(
        rs, rc, [0.0] * len(rs), [0.5] * len(rs), "annualized_return", "higher_is_better", P
    )
    assert c_star == math.inf


# ---------------------------------------------------------------------------
# Deflated Sharpe
# ---------------------------------------------------------------------------


def _reference_dsr(returns, trial_sharpes, n_trials):
    """Independent re-derivation, written term by term from the paper."""
    norm = NormalDist()
    t = len(returns)
    mean = math.fsum(returns) / t
    var_s = math.fsum((x - mean) ** 2 for x in returns) / (t - 1)
    sr = mean / math.sqrt(var_s)
    m2 = math.fsum((x - mean) ** 2 for x in returns) / t
    skew = math.fsum((x - mean) ** 3 for x in returns) / t / m2**1.5
    kurt = math.fsum((x - mean) ** 4 for x in returns) / t / m2**2
    mt = math.fsum(trial_sharpes) / len(trial_sharpes)
    v = math.fsum((x - mt) ** 2 for x in trial_sharpes) / (len(trial_sharpes) - 1)
    g = 0.5772156649
    sr0 = math.sqrt(v) * (
        (1 - g) * norm.inv_cdf(1 - 1 / n_trials) + g * norm.inv_cdf(1 - 1 / (n_trials * math.e))
    )
    den = 1 - skew * sr + (kurt - 1) / 4 * sr * sr
    return norm.cdf((sr - sr0) * math.sqrt(t - 1) / math.sqrt(den)), sr, sr0


def test_dsr_worked_example_symmetric_two_point_returns():
    """T = 252 alternating returns 0.002 +/- 0.01: skew 0, kurtosis 1, den = 1 exactly.

    Per-period Sharpe = 0.002 / (0.01 * sqrt(252 / 251)) = 0.19960; trial Sharpes
    0.05..0.25 give V = 0.00625; N = 5 gives SR0 = sqrt(V) * ((1 - g) * 0.84162 + g * 1.44967)
    = sqrt(V) * 1.19259 = 0.09428; the statistic is (0.19960 - 0.09428) * sqrt(251) = 1.6686 and
    DSR = Phi(1.6686) = 0.9524 (literal values below come from an independent script).
    """
    returns = [0.002 + 0.01 * ((-1) ** i) for i in range(252)]
    trials = [0.05, 0.10, 0.15, 0.20, 0.25]
    result, reason = st.deflated_sharpe(returns, trials, 5)
    assert reason is None
    assert result["skewness"] == pytest.approx(0.0, abs=1e-9)
    assert result["kurtosis"] == pytest.approx(1.0, abs=1e-9)
    assert result["sharpe_per_period"] == pytest.approx(0.1996, abs=5e-5)
    assert result["sr0"] == pytest.approx(0.09428, abs=5e-5)
    assert result["dsr"] == pytest.approx(0.9524, abs=5e-5)
    ref, sr, sr0 = _reference_dsr(returns, trials, 5)
    assert result["dsr"] == pytest.approx(ref, abs=1e-12)
    assert result["sharpe_per_period"] == pytest.approx(sr, abs=1e-12)
    assert result["sr0"] == pytest.approx(sr0, abs=1e-12)


def test_dsr_matches_reference_on_skewed_returns():
    rng = random.Random(8)
    returns = [rng.gauss(0.0006, 0.01) - (0.03 if rng.random() < 0.02 else 0.0) for _ in range(300)]
    trials = [0.02, 0.05, 0.11, 0.07, 0.09, 0.03]
    result, reason = st.deflated_sharpe(returns, trials, 8.5)
    assert reason is None
    assert result["dsr"] == pytest.approx(_reference_dsr(returns, trials, 8.5)[0], abs=1e-12)


def test_dsr_effective_trials_below_two_not_tested():
    assert st.resolve_trials(10, 1.5) == (None, None, "effective_trials_out_of_range")
    assert st.resolve_trials(10, 1.0)[2] == "effective_trials_out_of_range"


def test_dsr_effective_trials_above_raw_not_tested():
    assert st.resolve_trials(10, 10.5) == (None, None, "effective_trials_out_of_range")
    assert st.resolve_trials(10, 10)[0] == 10 and st.resolve_trials(10, 2)[0] == 2


def test_raw_trial_count_is_labelled_conservative():
    n, label, reason = st.resolve_trials(12, None)
    assert n == 12 and reason is None
    assert label == "raw trial count (conservative: overstates independent trials)"


def test_dsr_denominator_guard(monkeypatch):
    returns = [0.002 + 0.01 * ((-1) ** i) for i in range(60)]
    monkeypatch.setattr(st, "moments", lambda values: (100.0, 1.0))
    result, reason = st.deflated_sharpe(returns, [0.1, 0.2, 0.3], 3)
    assert result is None and reason == "dsr_denominator_nonpositive"


@pytest.mark.parametrize(
    "returns,trials,n,reason",
    [
        ([0.001, 0.002] * 10, [0.1, 0.2], 2, "too_few_returns"),
        ([0.001, -0.002] * 30, [0.1], 2, "too_few_trials"),
        ([0.001, -0.002] * 30, [0.1, 0.2], 1.5, "too_few_trials"),
        ([0.001] * 60, [0.1, 0.2], 2, "returns_constant"),
    ],
)
def test_dsr_insufficient_inputs_give_reason(returns, trials, n, reason):
    assert st.deflated_sharpe(returns, trials, n) == (None, reason)
