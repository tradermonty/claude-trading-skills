"""Sample size, power and seeded simulation for one clustered mean, standard library only."""

from __future__ import annotations

import math
import random
from functools import cache
from statistics import NormalDist

NORMAL = NormalDist()
_STEPS = 400
MIN_EVENTS = 20  # Below this the spread is too uncertain and the t integral loses accuracy.


@cache
def _chi_grid(df):
    """Simpson nodes and weights for S = sqrt(chi-square(df) / df)."""
    width = 9 / math.sqrt(2 * df)
    low, high = max(1e-12, 1 - width), 1 + width
    step = (high - low) / _STEPS
    constant = math.log(2) + df / 2 * math.log(df / 2) - math.lgamma(df / 2)
    nodes = []
    for i in range(_STEPS + 1):
        s = low + i * step
        weight = 1 if i in (0, _STEPS) else 4 if i % 2 else 2
        density = math.exp(constant + (df - 1) * math.log(s) - df * s * s / 2)
        nodes.append((s, weight * step / 3 * density))
    return nodes


def t_tail(value, df, shift=0.0):
    """P(T > value) for Student t, noncentral with mean shift: average Phi(shift - value*S)."""
    return math.fsum(w * NORMAL.cdf(shift - value * s) for s, w in _chi_grid(df))


@cache
def critical_t(tail, df):
    """Value exceeded with probability `tail` when there is no effect."""
    low, high = 0.0, 1.0
    while t_tail(high, df) > tail:
        high *= 2
    for _ in range(50):
        middle = (low + high) / 2
        low, high = (middle, high) if t_tail(middle, df) > tail else (low, middle)
    return (low + high) / 2


def one_tail(alpha, alternative):
    return alpha / 2 if alternative == "two_sided" else alpha


def event_spread(spread, size, correlation):
    """Standard deviation of the mean of `size` equally correlated outcomes."""
    return spread * math.sqrt((1 + (size - 1) * correlation) / size)


def power(events, effect, sd, alpha, alternative):
    """Chance that a t-test on `events` independent means detects `effect`."""
    if events < 2:
        return 0.0
    tail = one_tail(alpha, alternative)
    shift = effect / sd * math.sqrt(events)
    if events > 100_000:  # Student t and the normal curve agree here.
        cut = NORMAL.inv_cdf(1 - tail)
        both = NORMAL.cdf(-shift - cut) if alternative == "two_sided" else 0
        return NORMAL.cdf(shift - cut) + both
    cut = critical_t(tail, events - 1)
    both = t_tail(cut, events - 1, -shift) if alternative == "two_sided" else 0
    return t_tail(cut, events - 1, shift) + both


def normal_events(effect, sd, alpha, target, alternative):
    """Textbook count ((z_alpha + z_power) * sd / effect)^2, before the t correction."""
    z = NORMAL.inv_cdf(1 - one_tail(alpha, alternative)) + NORMAL.inv_cdf(target)
    return (z * sd / effect) ** 2


def required_events(effect, sd, alpha, target, alternative):
    """Smallest count with the target power, never below MIN_EVENTS."""
    events = max(MIN_EVENTS, math.ceil(normal_events(effect, sd, alpha, target, alternative)))
    if events > 100_000:
        return events
    while power(events, effect, sd, alpha, alternative) < target:
        events += 1
    return events


def detectable_effect(events, sd, alpha, target, alternative):
    """Smallest effect that `events` independent means detect with the target power."""
    low, high = 0.0, sd
    while power(events, high, sd, alpha, alternative) < target:
        high *= 2
    for _ in range(40):
        middle = (low + high) / 2
        enough = power(events, middle, sd, alpha, alternative) >= target
        low, high = (low, middle) if enough else (middle, high)
    return high


def spread_interval(spread, events):
    """95% chi-square interval for a spread, using the Wilson-Hilferty quantile."""
    df = events - 1

    def quantile(p):
        return df * (1 - 2 / (9 * df) + NORMAL.inv_cdf(p) * math.sqrt(2 / (9 * df))) ** 3

    return [spread * math.sqrt(df / quantile(p)) for p in (0.975, 0.025)]


def decide(mean, error, cut, worthwhile, alternative):
    """Rule shared by the simulation and the review. An effect is ruled out before it is claimed."""
    low, high = mean - cut * error, mean + cut * error
    if high < worthwhile and (alternative == "greater" or low > -worthwhile):
        return "NO_WORTHWHILE_EFFECT"
    if low > 0:
        return "EFFECT_SUPPORTED"
    if alternative == "two_sided" and high < 0:
        return "EFFECT_AGAINST"
    return "UNDECIDED"


def _rate(count, runs):
    """Share of runs with a 95% Wilson interval for the simulation noise."""
    z = 1.959963984540054
    p, spread = count / runs, z * z / runs
    centre = (p + spread / 2) / (1 + spread)
    half = z * math.sqrt(p * (1 - p) / runs + spread / (4 * runs)) / (1 + spread)
    return {"rate": p, "low": max(0.0, centre - half), "high": min(1.0, centre + half)}


def _draw(rng, looks, size, shared, own):
    """One null test: (mean, standard error) of event means per look, then of single trades."""
    total = squares = trade_squares = 0.0
    done, path = 0, []
    for goal in looks:
        for _ in range(goal - done):
            common = rng.gauss(0, shared) if shared else 0.0
            event = 0.0
            for _ in range(size):
                outcome = common + rng.gauss(0, own)
                event += outcome
                trade_squares += outcome * outcome
            event /= size
            total += event
            squares += event * event
        done = goal
        mean = total / done
        path.append((mean, math.sqrt((squares / done - mean * mean) / (done - 1))))
    trades = done * size
    return path, math.sqrt((trade_squares / trades - mean * mean) / (trades - 1))


def simulate(looks, setup, effects, *, runs, seed):
    """Run the declared test on correlated normal trades. Each scenario shifts the same draws."""
    size, rho, alternative = setup["size"], setup["correlation"], setup["alternative"]
    if size == 1:
        rho = 0
    shared, own = (setup["spread"] * math.sqrt(x) for x in (rho, 1 - rho))
    tail = one_tail(setup["alpha_per_test"], alternative)
    cuts = [critical_t(tail, n - 1) for n in looks]
    unsplit = [critical_t(tail * len(looks), n - 1) for n in looks]
    # Beyond this many trades the critical value no longer moves.
    trade_cut = critical_t(tail, min(looks[-1] * size, 100_000) - 1)
    verdicts = {name: {} for name in effects}
    peeking = ignoring = 0
    # The seed makes the draws reproducible.
    rng = random.Random(seed)  # nosec B311

    def beyond(statistic, cut):
        return statistic > cut or (alternative == "two_sided" and statistic < -cut)

    for _ in range(runs):
        path, trade_error = _draw(rng, looks, size, shared, own)
        for name, effect in effects.items():
            for (mean, error), cut in zip(path, cuts):
                verdict = decide(mean + effect, error, cut, setup["worthwhile"], alternative)
                if verdict != "UNDECIDED":
                    break
            verdicts[name][verdict] = verdicts[name].get(verdict, 0) + 1
        peeking += any(beyond(m / e, cut) for (m, e), cut in zip(path, unsplit))
        ignoring += beyond(path[-1][0] / trade_error, trade_cut)
    return {
        "scenarios": [
            {
                "name": name,
                "effect": effect,
                "outcomes": {k: _rate(v, runs) for k, v in sorted(verdicts[name].items())},
            }
            for name, effect in effects.items()
        ],
        "false_alarms_without_look_control": _rate(peeking, runs),
        "false_alarms_if_clusters_ignored": _rate(ignoring, runs),
    }
