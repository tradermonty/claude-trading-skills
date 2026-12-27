"""Equal-weight episode summaries, bootstrap intervals and deletion diagnostics."""

import math
import random
from collections import defaultdict


def _percentile(ordered, probability):
    position = probability * (len(ordered) - 1)
    index = int(position)
    fraction = position - index
    return ordered[index] * (1 - fraction) + ordered[math.ceil(position)] * fraction


def estimate(samples, seed, resamples):
    """Average within each episode before resampling episodes with replacement.

    The 95% percentile interval assumes distinct episodes are independent.
    It does not correct dependence between overlapping windows across episodes.
    """
    if type(resamples) is not int or resamples <= 0:
        raise ValueError("expected a positive integer resample count")
    groups = defaultdict(list)
    for key, value in samples:
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("expected a finite observation")
        groups[key].append(value)
    keys = sorted(groups)
    means = [math.fsum(groups[key]) / len(groups[key]) for key in keys]
    count = len(keys)
    point = math.fsum(means) / count if count else None
    result = {
        "n": sum(map(len, groups.values())),
        "episodes": count,
        "mean": point,
        "lower": None,
        "upper": None,
        "influence": None,
    }
    if count < 2:
        return result

    # The seed makes the statistical bootstrap reproducible.
    rng = random.Random(seed)  # nosec B311
    draws = sorted(math.fsum(rng.choices(means, k=count)) / count for _ in range(resamples))
    result["lower"] = _percentile(draws, 0.025)
    result["upper"] = _percentile(draws, 0.975)
    # Deletion changes the mean by (point - removed) / (count - 1).
    # Find the largest change in one pass, then recompute without the outlier.
    index = max(range(count), key=lambda i: abs(means[i] - point))
    without = math.fsum(v for i, v in enumerate(means) if i != index) / (count - 1)
    result["influence"] = {
        "episode_id": keys[index],
        "mean_without": without,
        "change": without - point,
    }
    return result


def _summarize(rows, seed, resamples):
    observations = {
        key: []
        for key in (
            "first_only_net",
            "with_addons_net",
            "incremental_net",
            "recovery_sessions",
            "control_delta",
            "win_rate",
        )
    }
    for row in rows:
        key = row["episode_id"]
        for field in ("first_only_net", "with_addons_net", "recovery_sessions", "control_delta"):
            if row[field] is not None:
                observations[field].append((key, row[field]))
        first, addons = row["first_only_net"], row["with_addons_net"]
        if addons is not None:
            observations["win_rate"].append((key, int(addons > 0)))
            if first is not None:
                observations["incremental_net"].append(
                    (key, row.get("incremental_net", addons - first))
                )

    return {
        "n": len(rows),
        "recovered": len(observations["recovery_sessions"]),
        **{field: estimate(data, seed, resamples) for field, data in observations.items()},
    }


def describe(episodes, seed, resamples):
    """Report overall and first-signal regime results, retaining censored counts."""
    grouped = defaultdict(list)
    for episode in episodes:
        grouped[episode["regime"]].append(episode)
    return {
        "overall": _summarize(episodes, seed, resamples),
        "by_regime": {
            regime: _summarize(grouped[regime], seed, resamples) for regime in sorted(grouped)
        },
    }
