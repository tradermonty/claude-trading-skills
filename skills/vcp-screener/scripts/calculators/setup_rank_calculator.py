"""Order the setup-candidate tier and build Finviz chart links.

The setup tier (see setup_candidate_calculator) lists 50-140 names a day. This module
ranks the day's candidates by the mean of two percentile ranks:

- 50-day average dollar volume (close x volume), larger first
- 126-session (6-month) return minus SPY's return over the same bars, larger first

A candidate whose value cannot be computed (too little history) ranks last on that
component. The order is a convenience for reading the list: in out-of-sample checks it
placed 5 of 17 Minervini entries in the day's top 10 versus about 2.5 by chance, which
is not distinguishable from chance. It changes no existing field (valid_vcp,
composite_score, execution state).
"""

from __future__ import annotations

import math

DOLLAR_VOLUME_BARS = 50
RS_LOOKBACK_BARS = 126
FINVIZ_CHART_URL = "https://finviz.com/screener.ashx?v=211&t="
FINVIZ_CHUNK_SIZE = 50

RANK_FIELDS = ("rank", "rank_score", "dollar_volume_50d", "rs_126_vs_spy")


def _number(value, positive: bool) -> float | None:
    """Finite float (strictly positive when ``positive``, else non-negative), or None."""
    if isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(x) or x < 0 or (positive and x == 0):
        return None
    return x


def dollar_volume_50d(history: list[dict]) -> float | None:
    """Mean close x volume over the newest 50 bars (fewer if the history is shorter).

    Any malformed bar in the window makes the value uncomputable (None) so the
    candidate ranks last on liquidity instead of aborting the run.
    """
    bars = (history or [])[:DOLLAR_VOLUME_BARS]
    values = []
    for b in bars:
        close = _number(b.get("close"), positive=True)
        volume = _number(b.get("volume"), positive=False)
        if close is None or volume is None:
            return None
        values.append(close * volume)
    if not values:
        return None
    return sum(values) / len(values)


def _period_return(history: list[dict], bars: int) -> float | None:
    if not history or len(history) <= bars:
        return None
    now = _number(history[0].get("close"), positive=True)
    then = _number(history[bars].get("close"), positive=True)
    if now is None or then is None:
        return None
    return (now / then - 1.0) * 100.0


def return_vs_benchmark(
    history: list[dict], benchmark: list[dict], bars: int = RS_LOOKBACK_BARS
) -> float | None:
    """Stock return minus benchmark return over ``bars`` sessions, in percentage points."""
    stock = _period_return(history, bars)
    bench = _period_return(benchmark, bars)
    if stock is None or bench is None:
        return None
    return stock - bench


def _fraction_ranks(values: dict[str, float | None]) -> dict[str, float]:
    """0 = best (largest) .. 1 = worst; ties share their average rank; None ranks last."""
    n = len(values)
    if n <= 1:
        return {k: 0.0 for k in values}
    floor = float("-inf")
    keyed = sorted(values, key=lambda k: -(values[k] if values[k] is not None else floor))
    out: dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        vi = values[keyed[i]]
        while j + 1 < n and values[keyed[j + 1]] == vi:
            j += 1
        avg = (i + j) / 2.0
        for k in keyed[i : j + 1]:
            out[k] = avg / (n - 1)
        i = j + 1
    return out


def rank_setup_candidates(
    results: list[dict], histories: dict[str, list[dict]], benchmark: list[dict]
) -> None:
    """Add rank fields to each result's ``setup_candidate`` block, in place.

    Non-candidates get the same keys set to None.
    """
    cands = []
    for r in results:
        sc = r.get("setup_candidate")
        if not isinstance(sc, dict):
            continue
        for f in RANK_FIELDS:
            sc[f] = None
        if sc.get("candidate"):
            cands.append(r)
    if not cands:
        return

    dv, rs = {}, {}
    for r in cands:
        sym = r["symbol"]
        hist = histories.get(sym) or []
        dv[sym] = dollar_volume_50d(hist)
        rs[sym] = return_vs_benchmark(hist, benchmark)

    dv_rank, rs_rank = _fraction_ranks(dv), _fraction_ranks(rs)
    score = {s: (dv_rank[s] + rs_rank[s]) / 2.0 for s in dv}
    order = sorted(score, key=lambda s: (score[s], s))
    position = {s: i + 1 for i, s in enumerate(order)}

    for r in cands:
        sym, sc = r["symbol"], r["setup_candidate"]
        sc["rank"] = position[sym]
        sc["rank_score"] = round(score[sym], 4)
        sc["dollar_volume_50d"] = round(dv[sym], 0) if dv[sym] is not None else None
        sc["rs_126_vs_spy"] = round(rs[sym], 2) if rs[sym] is not None else None


def finviz_chart_urls(symbols: list[str], chunk_size: int = FINVIZ_CHUNK_SIZE) -> list[str]:
    """Finviz screener URLs (chart view) for the symbols, split into chunks."""
    syms = [s for s in symbols if s]
    return [
        FINVIZ_CHART_URL + ",".join(syms[i : i + chunk_size])
        for i in range(0, len(syms), chunk_size)
    ]


def ordered_setup_candidates(results: list[dict]) -> list[dict]:
    """Setup candidates in rank order; unranked candidates keep their input order at the end."""
    cands = [r for r in results if (r.get("setup_candidate") or {}).get("candidate")]
    big = len(cands) + 1
    return sorted(cands, key=lambda r: r["setup_candidate"].get("rank") or big)


def breakouts_today(results: list[dict]) -> list[dict]:
    """Results whose early-entry or setup-pivot trigger fired today, strongest volume first."""

    def fired(r, key):
        return bool((r.get(key) or {}).get("triggered_today"))

    def volume(r):
        e = (r.get("early_entry") or {}).get("trigger_volume_ratio") or 0
        p = (r.get("breakout_today") or {}).get("volume_ratio") or 0
        return max(e, p)

    hits = [r for r in results if fired(r, "early_entry") or fired(r, "breakout_today")]
    return sorted(hits, key=lambda r: (-volume(r), r.get("symbol", "")))


def report_finviz_urls(results: list[dict]) -> dict[str, list[str]]:
    """Finviz URLs: strict VCP (score order), setup tier (rank order), breakouts today."""
    strict = sorted(
        (r for r in results if r.get("valid_vcp")),
        key=lambda r: -(r.get("composite_score") or 0),
    )
    return {
        "strict_vcp": finviz_chart_urls([r["symbol"] for r in strict]),
        "setup_candidates": finviz_chart_urls(
            [r["symbol"] for r in ordered_setup_candidates(results)]
        ),
        "breakouts_today": finviz_chart_urls([r["symbol"] for r in breakouts_today(results)]),
    }
