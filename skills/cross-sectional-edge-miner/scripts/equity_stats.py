"""Cross-sectional ranks, tie-safe portfolios and time-series diagnostics."""

from statistics import NormalDist

import numpy as np


def positions(x):
    _, inv, count = np.unique(x, return_inverse=True, return_counts=True)
    right = count.cumsum()[inv]
    return right - count[inv], right


def ranks(x):
    left, right = positions(x)
    return (left + right) / 2


def corr(x, y):
    a = x - np.mean(x)
    b = y - np.mean(y)
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    return float(a @ b / denom) if denom else None


def ic(x, y):
    return corr(ranks(x), ranks(y))


def weights(x):
    """Split a tie's allocation equally across every name in the tie."""
    left, right = positions(x)
    cuts = np.linspace(0, len(x), 6)[:, None]
    overlap = np.minimum(right, cuts[1:]) - np.maximum(left, cuts[:-1])
    return np.maximum(overlap, 0) / (right - left) * 5 / len(x)


def partial(x, y, controls):
    matrix = np.column_stack([ranks(x), ranks(y)])
    coef, _, rank, _ = np.linalg.lstsq(controls, matrix, rcond=None)
    residual = matrix - controls @ coef
    if len(x) - rank < 3 or np.min(np.linalg.norm(residual, axis=0)) < 1e-8:
        return None
    return corr(*residual.T)


def evaluate(x, y, controls, ids):
    w = weights(x)
    q = w @ y
    top = {sid: float(v) for sid, v in zip(ids, w[4]) if v > 0}
    return {
        "rank_ic": ic(x, y),
        "adjusted_rank_ic": partial(x, y, controls),
        "quintiles": q.tolist(),
        "q5_minus_q1": float(q[4] - q[0]),
        "top_weights": top,
        "max_weight": max(top.values()),
        "effective_names": float(1 / (w[4] @ w[4])),
        "max_abs_contribution": float(np.max(np.abs(w[4] * y))),
    }


def uncertainty(values, starts, horizon, trials=1):
    """Bartlett covariance of the mean in session time, including irregular starts."""
    pairs = [(v, t) for v, t in zip(values, starts) if v is not None]
    n = len(pairs)
    result = {"n": n, "mean": None, "se": None, "interval": None}
    if not n:
        return result
    x, t = map(np.asarray, zip(*pairs))
    result["mean"] = float(x.mean())
    if n < 10 or t[-1] - t[0] < 2 * horizon:
        return result
    u = x - x.mean()
    variance = float(u @ u)
    for j in range(1, n):
        i = np.searchsorted(t, t[j] - horizon)
        variance += 2 * u[j] * (u[i:j] @ (1 - (t[j] - t[i:j]) / horizon))
    if variance <= 0:
        return result
    se = float(np.sqrt(variance / (n * (n - 1))))
    radius = NormalDist().inv_cdf(1 - 0.025 / trials) * se
    result.update(se=se, interval=[result["mean"] - radius, result["mean"] + radius])
    return result


def turnover(prev, current):
    return 0.5 * sum(abs(prev.get(k, 0) - current.get(k, 0)) for k in prev.keys() | current.keys())


def summarize(rows, name, horizon, trials):
    series = [r["signals"][name] for r in rows]
    starts = [r["start_index"] for r in rows]
    summary = {
        key: uncertainty([s[key] for s in series], starts, horizon, trials)
        for key in (
            "rank_ic",
            "adjusted_rank_ic",
            "incremental_rank_ic",
            "q5_minus_q1",
            "top_minus_momentum",
        )
    }
    for field in ("year", "regime"):
        groups = {}
        for row, s in zip(rows, series):
            groups.setdefault(row[field], []).append(s["top_minus_momentum"])
        summary[field] = {
            k: {"n": len(v), "mean_top_minus_momentum": float(np.mean(v))}
            for k, v in groups.items()
        }
    turnover_values = [s["target_turnover"] for s in series[1:]]
    summary["mean_target_turnover"] = float(np.mean(turnover_values)) if turnover_values else None
    summary["mean_net_top"] = {
        cost: float(np.mean([s["net_top"][cost] for s in series])) for cost in series[0]["net_top"]
    }
    summary["peak_weight"] = max(s["max_weight"] for s in series)
    return summary
