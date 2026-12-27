"""Paired net performance and fixed-length circular block intervals."""

import math
import random


def _growth(rows):
    factors = [1.0 + row["net_return"] for row in rows]
    if not factors or not all(0 < x < math.inf for x in factors):
        raise ValueError("expected finite net returns above -100%")
    return factors


def _path(factors):
    balance = peak = 1.0
    drawdown = 0.0
    for change in factors:
        balance *= change
        if balance > peak:
            peak = balance
        else:
            drawdown = max(drawdown, 1 - balance / peak)
    if not 0 < balance < math.inf:
        raise ValueError("compounded wealth outside numeric range")
    return balance - 1, drawdown


def _sharpe(returns):
    if len(returns) < 2:
        return None
    mean = math.fsum(returns) / len(returns)
    sd = math.sqrt(math.fsum((x - mean) ** 2 for x in returns) / (len(returns) - 1))
    # Same near-zero volatility cutoffs as trading-strategy-auditor.
    if sd <= max(1e-15, 1e-12 * abs(mean)):
        return None
    return mean / sd * math.sqrt(252)


def metrics(rows):
    """Rows represent post-anchor sessions. Turnover is cumulative, exposure a daily mean."""
    total, drawdown = _path(_growth(rows))
    return {
        "total_return": total,
        "max_drawdown": drawdown,
        "sharpe": _sharpe([r["net_return"] for r in rows]),
        "mean_exposure": math.fsum(r["exposure"] for r in rows) / len(rows),
        "turnover": math.fsum(r["turnover"] for r in rows),
    }


def _quantile(ordered, p):
    position = p * (len(ordered) - 1)
    left = int(position)
    fraction = position - left
    return ordered[left] * (1 - fraction) + ordered[left + 1] * fraction


def _score(factors, metric):
    if metric == "max_drawdown":
        return -_path(factors)[1]
    wealth = math.prod(factors)
    if not 0 < wealth < math.inf:
        raise ValueError("compounded wealth outside numeric range")
    return wealth - 1


def _check(groups, metric, block_size, resamples, seed):
    if not groups or metric not in ("total_return", "max_drawdown"):
        raise ValueError("expected contrast groups and a supported primary metric")
    dates = [row["date"] for row in groups[0][1]]
    for coefficient, rows in groups:
        if [row["date"] for row in rows] != dates or coefficient not in (-1, 1):
            raise ValueError("expected aligned dates and signed unit coefficients")
    if type(block_size) is not int or not 2 <= block_size <= len(dates) // 2:
        raise ValueError("need at least two blocks of two or more sessions")
    if type(resamples) is not int or resamples < 100 or type(seed) is not int:
        raise ValueError("expected at least 100 replicates and an integer seed")
    return len(dates)


def contrast(groups, metric, *, block_size, resamples, seed):
    """Resample aligned paths together, then recompute the signed statistic.

    Keep the historical exposure match fixed. These intervals are conditional on the
    chosen grid and block size. Block joins can distort drawdown, and the intervals
    have no multiplicity correction. Stop on an undefined draw to avoid tail selection.
    """
    n = _check(groups, metric, block_size, resamples, seed)
    series = [(sign, _growth(rows)) for sign, rows in groups]
    point = math.fsum(sign * _score(path, metric) for sign, path in series)
    # A single wrap suffices. Every leg sees the same blocks and partial last block.
    wrapped = [(sign, path + path[:block_size]) for sign, path in series]
    # The seed makes the statistical resampling reproducible.
    rng = random.Random(seed)  # nosec B311
    values = []
    for _ in range(resamples):
        starts = [int(rng.random() * n) for _ in range(0, n, block_size)]
        scores = []
        for sign, path in wrapped:
            sample = []
            for start in starts:
                sample.extend(path[start : start + block_size])
            del sample[n:]
            scores.append(sign * _score(sample, metric))
        values.append(math.fsum(scores))
    values.sort()
    return {
        "estimate": point,
        "lower": _quantile(values, 0.025),
        "upper": _quantile(values, 0.975),
        "method": "paired_circular_block_percentile_95",
        "valid_resamples": len(values),
    }
