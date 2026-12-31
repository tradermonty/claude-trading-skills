"""NAV simulation with drifting weights, scheduled rebalancing and incremental costs.

Float rule: never use builtin ``sum`` on floats; use ``math.fsum`` or index-order loops.
The simulation uses ``+ - * /`` and ``fsum`` only, so its outputs are reproducible across platforms.
"""

from __future__ import annotations

import math

FUNDING_PHASE = "funding"
DRIFT_PHASE = "drift"
REBALANCE_PHASE = "rebalance"
WEIGHT_TOL = 1e-12  # fixed: weights must total 1 within float round-off; not user configurable
# Default relative tolerance of the NAV reconciliation (sleeve values against NAV, and the
# pre-trade return identity). The analysis passes the manifest's ``tolerances.reconciliation_rel``
# explicitly; this default only serves direct calls of ``simulate``.
RECON_REL = 1e-9


class ReconciliationError(Exception):
    """A per-date identity failed. This is a defect, not an input problem."""


def assert_reconciled(sleeves_post, nav_post, weights, rel_tol, t):
    """NAV and weight identities after trading on date index ``t``."""
    total = math.fsum(sleeves_post)
    if not math.isfinite(total) or abs(total - nav_post) > rel_tol * abs(nav_post):
        raise ReconciliationError("sleeve values do not sum to the NAV at t=" + str(t))
    if abs(math.fsum(weights) - 1.0) > WEIGHT_TOL:
        raise ReconciliationError("weights do not sum to 1 at t=" + str(t))


def assert_identity_three(nav_pre, prev_nav, prev_weights, rets, t, rel_tol, *, nav_paths=None):
    """Plan identity 3, using weighted growth factors to avoid cancellation near a total loss."""
    factors = _growth_factors(rets, t, nav_paths)
    expected = prev_nav * math.fsum(w * f for w, f in zip(prev_weights, factors))
    if abs(nav_pre - expected) > rel_tol * abs(nav_pre):
        raise ReconciliationError("pre-trade NAV breaks the return identity at t=" + str(t))


def _period_key(d, frequency):
    if frequency == "week_end":
        iso = d.isocalendar()
        return (iso[0], iso[1])
    if frequency == "quarter_end":
        return (d.year, (d.month - 1) // 3)
    return (d.year, d.month)


def rebalance_schedule(policy, dates, calendar, skip_dates):
    """Return the set of return indices t (1 <= t < T) that rebalance at the close.

    ``dates`` is d_0..d_T. A calendar date is a period end when the next calendar session, found on
    the calendar (skipping explained-gap dates) and never from the data, falls in another period.
    A date that has a row in ``dates`` is never skipped, even when it is listed in ``skip_dates``:
    only a session that is really missing from the data can be an explained gap.
    """
    horizon = len(dates) - 1
    skip_dates = frozenset(skip_dates) - frozenset(dates)
    kind = policy.get("policy")
    if kind == "buy_and_hold":
        return set()
    if kind == "daily":
        return set(range(1, horizon))
    out = set()
    freq = policy.get("frequency")
    for t in range(1, horizon):
        nxt = calendar.next_session_after(dates[t], frozenset(skip_dates))
        if nxt is not None and _period_key(nxt, freq) != _period_key(dates[t], freq):
            out.add(t)
    return out


def _abs_trades(trades):
    return [abs(x) for x in trades]


def _cost(fees, trades):
    return math.fsum(f * abs(x) for f, x in zip(fees, trades))


def _row(t, phase, weights, trades, cost, nav_pre, nav_post, turnover):
    return {
        "t": t,
        "phase": phase,
        "weights": list(weights),
        "trades": list(trades),
        "cost": cost,
        "nav_pre": nav_pre,
        "nav_post": nav_post,
        "turnover": turnover,
    }


def _fund(weights, parent, fees, capital):
    """Anchor funding: trades from the parent weights, cost, post-funding sleeves."""
    n = len(weights)
    if parent is None:
        return [0.0] * n, 0.0
    trades = [(weights[i] - parent[i]) * capital for i in range(n)]
    return trades, _cost(fees, trades)


def _growth_factors(rets, t, nav_paths):
    factors = [1.0 + r for r in rets]
    if nav_paths:
        for i, path in nav_paths.items():
            factors[i] = path[t] / path[t - 1]
    return factors


def simulate(
    weights,
    returns,
    fees,
    schedule,
    capital,
    parent_weights=None,
    record=False,
    rel_tol=RECON_REL,
    *,
    nav_paths=None,
    target_changes=None,
):
    """Simulate one policy and reconcile every date.

    ``returns[i][t-1]`` is sleeve i's return on return date t (t = 1..T). Weights are target
    weights; ``schedule`` holds the t values that rebalance back to them at the close.
    ``nav_paths`` maps sleeve indices to observed NAVs, including the aligned anchor.
    Optional ``target_changes`` replaces the target at validated rebalance closes. A new
    target persists until superseded. Pass the anchor target separately as ``weights``.
    """
    n = len(weights)
    horizon = len(returns[0])
    trades0, k0 = _fund(weights, parent_weights, fees, capital)
    n0 = capital - k0
    sleeves = [w * n0 for w in weights]
    nav = [capital]
    costs = [k0]
    turnover = [0.5 * math.fsum(_abs_trades(trades0)) / capital if parent_weights else 0.0]
    ledger = [(0, k0)] if k0 > 0.0 else []
    rows = []
    if record:
        rows.append(_row(0, FUNDING_PHASE, weights, trades0, k0, capital, n0, turnover[0]))
    sum_w = [0.0] * n
    min_w = [float("inf")] * n
    max_w = [float("-inf")] * n
    nav_pre = []
    nav_now = n0
    prev_weights = list(weights)
    nav_paths = nav_paths or {}
    # Between trades the units held are constant. Revalue from that anchor
    # to avoid accumulating rounding error over a long sequence of returns.
    anchors = {i: (sleeves[i], path[0]) for i, path in nav_paths.items()}
    for t in range(1, horizon + 1):
        rets = [r[t - 1] for r in returns]
        drifted = [sleeves[i] * (1.0 + rets[i]) for i in range(n)]
        for i, path in nav_paths.items():
            value, level = anchors[i]
            ratio = path[t] / level
            if 0.0 < ratio < math.inf:
                drifted[i] = value * ratio
            else:
                drifted[i] = sleeves[i] * (path[t] / path[t - 1])
        pre = math.fsum(drifted)
        if not math.isfinite(pre) or pre <= 0.0:
            raise ReconciliationError("non-positive NAV at t=" + str(t))
        assert_identity_three(pre, nav_now, prev_weights, rets, t, rel_tol, nav_paths=nav_paths)
        v = [x / pre for x in drifted]
        for i in range(n):
            sum_w[i] += v[i]
            min_w[i] = min(min_w[i], v[i])
            max_w[i] = max(max_w[i], v[i])
        if abs(math.fsum(v) - 1.0) > WEIGHT_TOL:
            raise ReconciliationError("drifted weights do not sum to 1 at t=" + str(t))
        nav_pre.append(pre)
        if record:
            rows.append(_row(t, DRIFT_PHASE, v, [0.0] * n, 0.0, pre, pre, 0.0))
        if t in schedule and t < horizon:
            # A change at this close cannot affect the return that just ended.
            if target_changes is not None:
                weights = target_changes.get(t, weights)
            trades = [weights[i] * pre - drifted[i] for i in range(n)]
            k = _cost(fees, trades)
            nav_now = pre - k
            sleeves = [w * nav_now for w in weights]
            for i, path in nav_paths.items():
                if sleeves[i] != drifted[i]:
                    anchors[i] = sleeves[i], path[t]
            tau = 0.5 * math.fsum(_abs_trades(trades)) / pre
            if k > 0.0:
                ledger.append((t, k))
            if record:
                rows.append(_row(t, REBALANCE_PHASE, weights, trades, k, pre, nav_now, tau))
            assert_reconciled(sleeves, nav_now, weights, rel_tol, t)
            prev_weights = list(weights)
            costs.append(k)
            turnover.append(tau)
        else:
            nav_now = pre
            sleeves = drifted
            prev_weights = v
            costs.append(0.0)
            turnover.append(0.0)
        nav.append(nav_now)
    stats = {
        "mean": [x / horizon for x in sum_w],
        "min": min_w,
        "max": max_w,
    }
    out = {
        "nav": nav,
        "nav_pre": nav_pre,
        "n0_post": n0,
        "costs": costs,
        "turnover": turnover,
        "ledger": ledger,
        "realized": stats,
    }
    if record:
        out["rows"] = rows
    return out


def net_returns(nav):
    """Daily net returns NAV_t / NAV_{t-1} - 1, so a rebalance cost lands on its own date."""
    return [nav[i] / nav[i - 1] - 1.0 for i in range(1, len(nav))]


def run_scenario(
    weights,
    parent_weights,
    returns,
    fees,
    schedule,
    capital,
    funding,
    rel_tol,
    record=False,
    *,
    nav_paths=None,
    target_changes=None,
):
    """Simulate a scenario with incremental costs, and again with every cost set to zero.

    ``funding`` is ``from_parent`` or ``none``. The before-cost path is a separate run. ``rel_tol``
    is the manifest's ``tolerances.reconciliation_rel`` and has no default here.
    """
    parent = parent_weights if funding == "from_parent" else None
    with_costs = simulate(
        weights,
        returns,
        fees,
        schedule,
        capital,
        parent,
        record,
        rel_tol,
        nav_paths=nav_paths,
        target_changes=target_changes,
    )
    zero = [0.0] * len(fees)
    before = simulate(
        weights,
        returns,
        zero,
        schedule,
        capital,
        parent,
        False,
        rel_tol,
        nav_paths=nav_paths,
        target_changes=target_changes,
    )
    with_costs["nav_before_costs"] = before["nav"]
    with_costs["net_returns"] = net_returns(with_costs["nav"])
    return with_costs
