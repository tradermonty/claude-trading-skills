"""Statistics for the auditor: stationary bootstrap, break-even cost stress, Deflated Sharpe.

Float rule: never use builtin ``sum`` on floats. Totals use ``math.fsum``; products use an
index-order ``reduce(mul, ...)`` so every platform multiplies in the same order. Random draws
come only from ``random.Random(seed).random()``.
"""

from __future__ import annotations

import math
import random
from functools import reduce
from itertools import accumulate
from operator import mul
from statistics import NormalDist

from auditor_series import zero_volatility

EULER_GAMMA = 0.5772156649
MIN_DSR_RETURNS = 30
BISECTION_ITERATIONS = 40
COST_STRESS_MAX_BPS = 1000.0
PAIRED_METRICS = ("cagr", "total_return", "annualized_return", "max_drawdown", "sharpe")
DISTORTED_METRICS = ("max_drawdown",)


# ---------------------------------------------------------------------------
# Block lengths and index paths
# ---------------------------------------------------------------------------


def base_block_length(n):
    """L0 = ceil(n ** (1/3)) by exact integer arithmetic (a rule of thumb, not an optimum)."""
    length = 1
    while length**3 < n:
        length += 1
    return length


def block_lengths(n):
    """Sorted distinct lengths: ceil(0.5 * L0) (minimum 1), L0 and 2 * L0."""
    l0 = base_block_length(n)
    return sorted({max(1, -(-l0 // 2)), l0, 2 * l0})


def iter_index_paths(n, length, resamples, seed):
    """Stationary-bootstrap index sequences (Politis and Romano) with circular wrap.

    A new block starts at ``int(rng.random() * n)``; otherwise the previous index continues as
    ``(i + 1) % n`` with probability ``1 - 1/length``. Length 1 draws one uniform index per
    position, which is plain iid sampling. Paths are generated one at a time so memory stays
    O(n) whatever the number of resamples; the draw order is unchanged, so a seed always gives
    the same sequences.
    """
    rng = random.Random(seed)  # nosec B311 - seeded statistical resampling, not security related
    draw = rng.random
    p_new = 1.0 / length
    for _ in range(resamples):
        idx = int(draw() * n)
        path = [idx]
        for _step in range(n - 1):
            if length == 1 or draw() < p_new:
                idx = int(draw() * n)
            else:
                idx = (idx + 1) % n
            path.append(idx)
        yield path


def index_paths(n, length, resamples, seed):
    """All paths as a tuple of tuples (small inputs and tests only; use iter_index_paths)."""
    return tuple(tuple(p) for p in iter_index_paths(n, length, resamples, seed))


# ---------------------------------------------------------------------------
# Statistics on a return sequence
# ---------------------------------------------------------------------------


def _product(values):
    return reduce(mul, values, 1.0)


def _drawdown_of_growth(growth):
    navs = list(accumulate(growth, mul, initial=1.0))
    peaks = list(accumulate(navs, max))
    return max(1.0 - nav / peak for nav, peak in zip(navs, peaks))


def _sharpe(values, periods):
    n = len(values)
    if n < 2:
        return None
    mean = math.fsum(values) / n
    var = math.fsum([(v - mean) ** 2 for v in values]) / (n - 1)
    sd = math.sqrt(var)
    if zero_volatility(sd, mean):
        return None
    return mean / sd * math.sqrt(periods)


def series_metric(growth, returns, metric, periods):
    """One metric on a sequence given its growth factors (1 + r) and returns.

    ``cagr`` and ``annualized_return`` share the bootstrap statistic prod(1 + r) ** (P / n) - 1.
    Returns None when the value is undefined or overflows.
    """
    n = len(growth)
    try:
        if metric == "total_return":
            return _product(growth) - 1.0
        if metric in ("cagr", "annualized_return"):
            return _product(growth) ** (periods / n) - 1.0
        if metric == "max_drawdown":
            return _drawdown_of_growth(growth)
        if metric == "sharpe":
            return _sharpe(returns, periods)
    except (OverflowError, ZeroDivisionError, ValueError):
        return None
    raise ValueError("unsupported bootstrap metric " + metric)


def _finite(x):
    return x is not None and math.isfinite(x)


def direction_sign(direction):
    return 1.0 if direction == "higher_is_better" else -1.0


def improvement(rs, rc, metric, direction, periods):
    """Positive always means better: metric(strategy) - metric(comparator), flipped for lower."""
    sign = direction_sign(direction)
    if metric == "mean_excess_return":
        diff = math.fsum([a - b for a, b in zip(rs, rc)]) / len(rs)
        return sign * diff * periods
    ms = series_metric([1.0 + r for r in rs], rs, metric, periods)
    mc = series_metric([1.0 + r for r in rc], rc, metric, periods)
    if not (_finite(ms) and _finite(mc)):
        return None
    return sign * (ms - mc)


def percentile(sorted_values, q):
    """Linear interpolation between order statistics at position q * (len - 1)."""
    pos = q * (len(sorted_values) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def _resample_one(arrays, idx, metric, periods, sign):
    gs, rs_, gc, rc_, diff = arrays
    if metric == "mean_excess_return":
        return sign * math.fsum([diff[i] for i in idx]) / len(idx) * periods
    ms = series_metric([gs[i] for i in idx], [rs_[i] for i in idx], metric, periods)
    mc = series_metric([gc[i] for i in idx], [rc_[i] for i in idx], metric, periods)
    if not (_finite(ms) and _finite(mc)):
        return None
    return sign * (ms - mc)


def bootstrap_improvements(rs, rc, metric, direction, periods, length, resamples, seed):
    """Resampled improvements (positive is better) and the number of undefined draws."""
    n = len(rs)
    arrays = (
        [1.0 + r for r in rs],
        rs,
        [1.0 + r for r in rc],
        rc,
        [a - b for a, b in zip(rs, rc)],
    )
    sign = direction_sign(direction)
    values, dropped = [], 0
    for idx in iter_index_paths(n, length, resamples, seed):
        value = _resample_one(arrays, idx, metric, periods, sign)
        if _finite(value):
            values.append(value)
        else:
            dropped += 1
    return values, dropped


def paired_interval(rs, rc, metric, direction, periods, confidence, resamples, seed):
    """Percentile intervals of the improvement for every block length (plan A5).

    Returns {"n", "point", "l0", "lengths": [{"block_length", "lower", "upper", "dropped"}]}.
    ``point`` is the same statistic on the unresampled aligned sequence; it is None when
    undefined, in which case no interval is reported.
    """
    n = len(rs)
    point = improvement(rs, rc, metric, direction, periods)
    out = {"n": n, "point": point, "l0": base_block_length(n), "lengths": []}
    if point is None:
        return out
    alpha = 1.0 - confidence
    for length in block_lengths(n):
        values, dropped = bootstrap_improvements(
            rs, rc, metric, direction, periods, length, resamples, seed
        )
        if not values:
            out["lengths"].append(
                {"block_length": length, "lower": None, "upper": None, "dropped": dropped}
            )
            continue
        values.sort()
        out["lengths"].append(
            {
                "block_length": length,
                "lower": percentile(values, alpha / 2.0),
                "upper": percentile(values, 1.0 - alpha / 2.0),
                "dropped": dropped,
            }
        )
    return out


def interval_outcome(result, minimum, distorted):
    """supported | ruled_out | unlikely_indicative | inconclusive | undefined.

    ``supported``: lower bound above the minimum for every block length. ``ruled_out``: upper
    bound below it for every length. A distorted statistic (max drawdown: resampled paths break
    drawdown sequencing) reports ``unlikely_indicative`` instead of ``ruled_out`` so it can never
    set an archive stop rule.
    """
    rows = result["lengths"]
    if result["point"] is None or not rows or any(r["lower"] is None for r in rows):
        return "undefined"
    if all(r["lower"] > minimum for r in rows):
        return "supported"
    if all(r["upper"] < minimum for r in rows):
        return "unlikely_indicative" if distorted else "ruled_out"
    return "inconclusive"


# ---------------------------------------------------------------------------
# Break-even cost stress
# ---------------------------------------------------------------------------


def _net_of_cost(returns, turnover, bps):
    return [r - bps * 1e-4 * t for r, t in zip(returns, turnover)]


def _improvement_at(rs, rc, ts, tc, metric, direction, periods, bps):
    """Return (side, value): side is "ok", "strategy_ruin" or "comparator_ruin".

    A period return at or below -100% makes a compounded statistic meaningless. On the strategy
    side that is a plainly non-positive improvement; on the comparator side the improvement is
    undefined.
    """
    a, b = _net_of_cost(rs, ts, bps), _net_of_cost(rc, tc, bps)
    if any(1.0 + r <= 0.0 for r in b):
        return "comparator_ruin", None
    if any(1.0 + r <= 0.0 for r in a):
        return "strategy_ruin", None
    return "ok", improvement(a, b, metric, direction, periods)


def breakeven_cost(rs, rc, ts, tc, metric, direction, periods):
    """Extra one-way cost c* (bps per unit turnover) at which the improvement reaches zero.

    Bisection on [0, 1000] bps with 40 iterations. Returns (c_star, note) where c_star is
    ``math.inf`` when the improvement is still positive at 1000 bps, 0.0 when it is already
    not positive at 0 bps, and None when the comparator return is driven to -100% or below at
    some probed cost, or the improvement is undefined at 0 bps (no break-even is defined; the
    caller reports it as not tested). A strategy return driven to -100% or below counts as a
    non-positive improvement, so the bisection keeps narrowing toward the break-even.
    """
    undefined = (
        None,
        "no break-even: a comparator period return reaches -100% or below at some cost",
    )
    side, f0 = _improvement_at(rs, rc, ts, tc, metric, direction, periods, 0.0)
    if side != "ok" or f0 is None:
        return None, "no break-even: the improvement is undefined before any extra cost"
    if f0 <= 0.0:
        return 0.0, "improvement is not positive before any extra cost"
    side, top = _improvement_at(rs, rc, ts, tc, metric, direction, periods, COST_STRESS_MAX_BPS)
    if side == "ok" and top is not None and top > 0.0:
        return math.inf, "not reached within 1000 bps"
    lo, hi = 0.0, COST_STRESS_MAX_BPS
    for _ in range(BISECTION_ITERATIONS):
        mid = (lo + hi) / 2.0
        side, value = _improvement_at(rs, rc, ts, tc, metric, direction, periods, mid)
        if side == "comparator_ruin":
            return undefined
        if side == "ok" and value is not None and value > 0.0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0, "bisection on [0, 1000] bps, 40 iterations"


# ---------------------------------------------------------------------------
# Deflated Sharpe ratio (Bailey and Lopez de Prado, 2014)
# ---------------------------------------------------------------------------

_NORMAL = NormalDist()


def moments(values):
    """Population skewness and non-excess kurtosis; None when the variance is zero."""
    n = len(values)
    mean = math.fsum(values) / n
    m2 = math.fsum([(v - mean) ** 2 for v in values]) / n
    if m2 <= 0.0:
        return None
    m3 = math.fsum([(v - mean) ** 3 for v in values]) / n
    m4 = math.fsum([(v - mean) ** 4 for v in values]) / n
    return m3 / m2**1.5, m4 / (m2 * m2)


def sample_variance(values):
    n = len(values)
    mean = math.fsum(values) / n
    return math.fsum([(v - mean) ** 2 for v in values]) / (n - 1)


def expected_max_sharpe(variance, n_trials):
    """SR0 = sqrt(V) * ((1 - g) * inv_cdf(1 - 1/N) + g * inv_cdf(1 - 1/(N e)))."""
    g = EULER_GAMMA
    return math.sqrt(variance) * (
        (1.0 - g) * _NORMAL.inv_cdf(1.0 - 1.0 / n_trials)
        + g * _NORMAL.inv_cdf(1.0 - 1.0 / (n_trials * math.e))
    )


RAW_TRIALS_LABEL = "raw trial count (conservative: overstates independent trials)"
EFFECTIVE_TRIALS_LABEL = "declared effective independent trials"


def resolve_trials(raw_count, effective):
    """Return (n_trials, label, reason). A given effective count needs 2 <= n <= raw count."""
    if effective is None:
        return raw_count, RAW_TRIALS_LABEL, None
    if effective < 2 or effective > raw_count:
        return None, None, "effective_trials_out_of_range"
    return effective, EFFECTIVE_TRIALS_LABEL, None


def deflated_sharpe(returns, trial_sharpes, n_trials):
    """Compute the DSR for per-period ``returns`` against per-period ``trial_sharpes``.

    Worked example (test_stats): T = 252 alternating returns 0.002 +/- 0.01 give a per-period
    Sharpe of 0.19960, skew 0 and kurtosis 1, so den = 1. Trial Sharpes 0.05, 0.10, 0.15, 0.20
    and 0.25 give V = 0.00625; with N = 5, SR0 = sqrt(V) * 1.19259 = 0.09428 and
    DSR = Phi((0.19960 - 0.09428) * sqrt(251)) = Phi(1.6686) = 0.9524.

    Returns (result, reason): result is a dict, or None with a reason code when an input is
    insufficient: ``too_few_returns``, ``too_few_trials``, ``returns_constant``,
    ``trial_sharpes_identical``, ``dsr_denominator_nonpositive`` or ``dsr_not_finite``.
    """
    t = len(returns)
    if t < MIN_DSR_RETURNS:
        return None, "too_few_returns"
    if n_trials < 2 or len(trial_sharpes) < 2:
        return None, "too_few_trials"
    mom = moments(returns)
    if mom is None:
        return None, "returns_constant"
    skew, kurt = mom
    mean = math.fsum(returns) / t
    var = math.fsum([(v - mean) ** 2 for v in returns]) / (t - 1)
    sr = mean / math.sqrt(var)
    den = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if not (math.isfinite(den) and den > 0.0):
        return None, "dsr_denominator_nonpositive"
    trial_variance = sample_variance(trial_sharpes)
    if trial_variance <= 0.0 or max(trial_sharpes) - min(trial_sharpes) <= 1e-12:
        return None, "trial_sharpes_identical (no deflation possible)"
    sr0 = expected_max_sharpe(trial_variance, n_trials)
    dsr = _NORMAL.cdf((sr - sr0) * math.sqrt(t - 1) / math.sqrt(den))
    if not all(math.isfinite(x) for x in (sr, sr0, dsr, skew, kurt)):
        return None, "dsr_not_finite"
    return {
        "dsr": dsr,
        "sharpe_per_period": sr,
        "sr0": sr0,
        "skewness": skew,
        "kurtosis": kurt,
        "returns": t,
        "trials_used": n_trials,
    }, None
