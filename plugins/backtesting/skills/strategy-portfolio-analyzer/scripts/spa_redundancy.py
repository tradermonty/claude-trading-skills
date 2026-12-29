"""Returns-based redundancy: correlations, joint losses, clones and stress behavior.

Float rule: never use builtin ``sum`` on floats; use ``math.fsum`` or index-order loops.
Stress math matches the auditor's stress_numbers and stress_problem (MIN_STRESS_DAYS = 5).
"""

from __future__ import annotations

import math

import spa_series as S
from spa_metrics import deepest_interval, drawdown_depths

MIN_STRESS_DAYS = 5
SHARE_ROUNDOFF = 1e-12
TAIL_FRACTION = 0.05


def _mean(values):
    return math.fsum(values) / len(values)


def pearson(a, b):
    """Pearson correlation. Returns (value, undefined_reason)."""
    if len(a) < 2:
        return None, "insufficient_sample"
    sa, sb = S.sample_stdev(a), S.sample_stdev(b)
    if S.zero_volatility(sa, _mean(a)) or S.zero_volatility(sb, _mean(b)):
        return None, "zero_volatility"
    ma, mb = _mean(a), _mean(b)
    num = math.fsum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = math.sqrt(math.fsum((x - ma) ** 2 for x in a))
    db = math.sqrt(math.fsum((y - mb) ** 2 for y in b))
    value = num / (da * db)
    return max(-1.0, min(1.0, value)), None


def tracking_error(a, b, periods):
    diff = [x - y for x, y in zip(a, b)]
    sd = S.sample_stdev(diff)
    return None if sd is None else sd * math.sqrt(periods)


def classify_pair(a, b, tol, periods):
    """identical, near_identical, scaled_clone_suspect or None, with disclosed tolerances."""
    if max(abs(x - y) for x, y in zip(a, b)) <= tol["identical_abs"]:
        return "identical"
    corr, _why = pearson(a, b)
    if corr is None or corr < tol["near_identical_corr"]:
        return None
    track_err = tracking_error(a, b, periods)
    if track_err is not None and track_err <= tol["near_identical_te"]:
        return "near_identical"
    return "scaled_clone_suspect"


def rolling_correlation(a, b, window):
    """Rolling Pearson correlation, step 1. One entry per full window (None when undefined)."""
    n = len(a)
    if n < window:
        return []
    return [pearson(a[i - window : i], b[i - window : i])[0] for i in range(window, n + 1)]


def rolling_summary(values, window, n):
    if n < window or not values:
        return {"status": "insufficient_sample", "windows": 0}
    defined = sorted(v for v in values if v is not None)
    out = {
        "status": "ok",
        "window": window,
        "windows": len(values),
        "undefined_windows": len(values) - len(defined),
        "min": None,
        "median": None,
        "max": None,
        "last": values[-1],
    }
    if defined:
        mid = len(defined) // 2
        median = defined[mid] if len(defined) % 2 else (defined[mid - 1] + defined[mid]) / 2.0
        out.update({"min": defined[0], "median": median, "max": defined[-1]})
    return out


def _nav_path(rets):
    nav, out = 1.0, [1.0]
    for r in rets:
        nav = nav * (1.0 + r)
        out.append(nav)
    return out


def _fraction(numerator, denominator):
    return {
        "value": numerator / denominator if denominator else None,
        "numerator": numerator,
        "denominator": denominator,
    }


def _loss_counts(a, b):
    a_neg = b_neg = both = 0
    for x, y in zip(a, b):
        a_neg += x < 0
        b_neg += y < 0
        both += x < 0 and y < 0
    return {
        "a_negative_days": a_neg,
        "b_negative_days": b_neg,
        "both_negative_days": both,
        "p_b_neg_given_a_neg": _fraction(both, a_neg),
    }


def joint_losses(a, b):
    """Simultaneous losses and behavior of ``b`` on ``a``'s worst days."""
    k = max(1, int(math.ceil(TAIL_FRACTION * len(a))))
    worst = sorted(range(len(a)), key=lambda i: (a[i], i))[:k]
    return {
        **_loss_counts(a, b),
        "a_worst_tail": {
            "days": k,
            "b_also_lost_days": len([i for i in worst if b[i] < 0]),
        },
    }


def _activity_sample(n, corr, reason, losses, minimum):
    # The optional evidence rule gates Pearson only. Counts retain their denominators.
    if n < minimum:
        corr, reason = None, "insufficient_sample"
    both = losses["both_negative_days"]
    return {
        "n": n,
        "correlation": {"value": corr, "undefined_reason": reason},
        "joint_losses": {
            "a_negative_days": losses["a_negative_days"],
            "b_negative_days": losses["b_negative_days"],
            "both_negative_days": both,
            "frequency": _fraction(both, n),
            "p_b_neg_given_a_neg": losses["p_b_neg_given_a_neg"],
            "p_a_neg_given_b_neg": _fraction(both, losses["b_negative_days"]),
        },
    }


def _activity_state(left, right):
    if left is None or right is None:
        return "unknown"
    if left and right:
        return "both_active"
    if left or right:
        return "a_only" if left else "b_only"
    return "both_idle"


def activity_pair(pair, returns, flags, minimum):
    """Compare a precomputed full pair to the same returns on shared active dates."""
    a, b = pair["a"], pair["b"]
    counts = dict.fromkeys(("both_active", "a_only", "b_only", "both_idle", "unknown"), 0)
    shared_a, shared_b = [], []
    for i, (left, right) in enumerate(zip(flags[a], flags[b])):
        state = _activity_state(left, right)
        counts[state] += 1
        if state == "both_active":
            shared_a.append(returns[a][i])
            shared_b.append(returns[b][i])
    full = pair["correlation"]
    n = full["n"]
    known = n - counts["unknown"]
    corr, reason = pearson(shared_a, shared_b)
    return {
        "a": a,
        "b": b,
        "counts": counts,
        "coverage": _fraction(known, n),
        "share_of_known": _fraction(counts["both_active"], known),
        "all": _activity_sample(
            n, full["value"], full["undefined_reason"], pair["joint_losses"], minimum
        ),
        "both_active": _activity_sample(
            len(shared_a), corr, reason, _loss_counts(shared_a, shared_b), minimum
        ),
    }


def _dd_interval(navs):
    return deepest_interval(list(drawdown_depths(navs)))


def joint_drawdown(a, b, *, nav_a=None, nav_b=None):
    na = _nav_path(a) if nav_a is None else nav_a
    nb = _nav_path(b) if nav_b is None else nav_b
    joint = 0
    for da, db in zip(drawdown_depths(na), drawdown_depths(nb)):
        if da > 0 and db > 0:
            joint += 1
    ia, ib = _dd_interval(na), _dd_interval(nb)
    overlap = None
    if ia and ib:
        overlap = max(0, min(ia[1], ib[1]) - max(ia[0], ib[0]))
    return {"joint_drawdown_days": joint, "max_drawdown_interval_overlap_days": overlap}


def _growth(returns, navs):
    if navs is None:
        return [1.0 + r for r in returns]
    return [navs[i + 1] / navs[i] for i in range(len(returns))]


def _window_rows(diffs, factors_s, factors_o, dates, windows, tie_abs):
    total = math.fsum(diffs)
    rows, covered = [], set()
    for w in windows:
        idx = [i for i, d in enumerate(dates) if w["start"] <= d <= w["end"]]
        covered.update(idx)
        s_cum = S.product(factors_s[i] for i in idx) - 1.0 if idx else None
        o_cum = S.product(factors_o[i] for i in idx) - 1.0 if idx else None
        excess = math.fsum(diffs[i] for i in idx) if idx else 0.0
        rows.append(
            {
                "window": w["id"],
                "days": len(idx),
                "scenario_return": s_cum,
                "other_return": o_cum,
                "difference": None if s_cum is None else s_cum - o_cum,
                "share_of_total_excess": excess / total if total > tie_abs and idx else None,
            }
        )
    return rows, covered, total


def stress_split(
    rs, ro, dates, windows, periods, share_max=0.5, *, tie_abs, scenario_nav=None, other_nav=None
):
    """Crisis benefit versus normal-period drag, with observation counts on both sides."""
    out = {
        "status": "unverified",
        "reason": None,
        "windows": [],
        "window_count": len(windows),
        "normal_days": len(rs),
        "normal_period_drag": None,
        "crisis_benefit": None,
        "largest_window_share": None,
        "single_episode_concentration": {"status": "undefined", "flag": False, "reason": None},
    }
    if not windows:
        out["reason"] = "no stress windows declared"
        return out
    diffs = [x - y for x, y in zip(rs, ro)]
    factors_s, factors_o = _growth(rs, scenario_nav), _growth(ro, other_nav)
    rows, covered, total = _window_rows(diffs, factors_s, factors_o, dates, windows, tie_abs)
    normal = [i for i in range(len(rs)) if i not in covered]
    out["windows"], out["normal_days"] = rows, len(normal)
    if normal:
        n = len(normal)
        a = S._finite_or_none(
            lambda: S.product(factors_s[i] for i in normal) ** (periods / n) - 1.0
        )
        b = S._finite_or_none(
            lambda: S.product(factors_o[i] for i in normal) ** (periods / n) - 1.0
        )
        if a is not None and b is not None:
            out["normal_period_drag"] = a - b
    shares = [r["share_of_total_excess"] for r in rows if r["share_of_total_excess"] is not None]
    out["largest_window_share"] = max(shares) if shares else None
    conc = out["single_episode_concentration"]
    if total <= tie_abs:
        conc["reason"] = "total_excess_not_positive"
    elif shares:
        # A small total magnifies NAV-ratio round-off in the share. Allow one unit
        # of round-off at 1.0 per session in return units before dividing by total.
        share_tol = max(SHARE_ROUNDOFF, len(rs) * math.ulp(1.0) / total)
        conc.update(
            {"status": "defined", "flag": out["largest_window_share"] > share_max + share_tol}
        )
    short = len([r for r in rows if r["days"] < MIN_STRESS_DAYS])
    if short:
        out["reason"] = (
            f"{short} of {len(windows)} stress windows have fewer than "
            f"{MIN_STRESS_DAYS} observed sessions"
        )
    elif len(normal) < MIN_STRESS_DAYS or out["normal_period_drag"] is None:
        out["reason"] = f"fewer than {MIN_STRESS_DAYS} sessions fall outside the stress windows"
    else:
        out["status"] = "verified"
        out["crisis_benefit"] = {r["window"]: r["difference"] for r in rows}
    return out
