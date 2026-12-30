"""Order the setup-candidate tier, mark its focus names, and build Finviz chart links.

The day's candidates are ordered by the mean of three percentile ranks (VCP20):

- 12-month (252-session) return minus SPY's return over the same bars, larger first
- 50-day average dollar volume (close x volume), larger first
- volume dry-up: 10-day mean volume / 50-day mean volume, smaller first

A value that cannot be computed (short history, malformed bars) takes the middle rank.

A candidate is marked ``focus`` when all of these hold:

- its 12-month RS is in the top half of the day's candidates (a missing value never is)
- its close is within -5% .. +3% of its pivot
- its base depth is <= 8% (cup pause depth, final VCP contraction, or short-base drawdown)

Research (VCP20, 2014-2021 candidate universes): on periods not used to choose the rule,
the focus condition kept about a third of the candidates and 13 of 17 Minervini entries
(about 6.4 expected by chance); on the period used to choose the ordering it kept 21 of
37. Nothing here changes valid_vcp, composite_score or the execution state.
"""

from __future__ import annotations

import math

from calculators.pattern_classifier import is_strict_vcp

DOLLAR_VOLUME_BARS = 50
RS_LOOKBACK_BARS = 126
RS_12M_BARS = 252
DRYUP_SHORT, DRYUP_LONG = 10, 50
FOCUS_DIST_MIN = -5.0
FOCUS_DEPTH_MAX = 8.0
FINVIZ_CHART_URL = "https://finviz.com/screener.ashx?v=211&t="
FINVIZ_CHUNK_SIZE = 50

RANK_FIELDS = (
    "rank",
    "rank_score",
    "dollar_volume_50d",
    "rs_126_vs_spy",
    "rs_252_vs_spy",
    "volume_dryup",
    "base_depth_pct",
    "focus",
)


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


def _benchmark_return_on_dates(
    history: list[dict], benchmark: list[dict], bars: int
) -> float | None:
    """Benchmark return between the stock's own endpoint dates (None if a date is missing)."""
    d_now, d_then = history[0].get("date"), history[bars].get("date")
    by_date = {b.get("date"): b for b in benchmark or [] if isinstance(b, dict) and b.get("date")}
    now_bar, then_bar = by_date.get(d_now), by_date.get(d_then)
    if now_bar is None or then_bar is None:
        return None
    now = _number(now_bar.get("close"), positive=True)
    then = _number(then_bar.get("close"), positive=True)
    if now is None or then is None:
        return None
    return (now / then - 1.0) * 100.0


def return_vs_benchmark(
    history: list[dict], benchmark: list[dict], bars: int = RS_LOOKBACK_BARS
) -> float | None:
    """Stock return minus benchmark return over ``bars`` sessions, in percentage points.

    When the bars carry dates, the benchmark is read on the stock's own endpoint dates,
    so a session missing from either series cannot shift the comparison window.
    """
    stock = _period_return(history, bars)
    if stock is None:
        return None
    if history[0].get("date") and history[bars].get("date"):
        bench = _benchmark_return_on_dates(history, benchmark, bars)
    else:
        bench = _period_return(benchmark, bars)
    if bench is None:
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


def volume_dryup(history: list[dict]) -> float | None:
    """10-day mean volume / 50-day mean volume (newest-first bars); None if not computable."""
    bars = (history or [])[:DRYUP_LONG]
    if len(bars) < DRYUP_LONG:
        return None
    vols = [_number(b.get("volume"), positive=False) for b in bars]
    if any(v is None for v in vols):
        return None
    long_mean = sum(vols) / DRYUP_LONG
    if long_mean <= 0:
        return None
    return (sum(vols[:DRYUP_SHORT]) / DRYUP_SHORT) / long_mean


def base_depth_pct(sc: dict) -> float | None:
    """Depth of the base that made the candidate: cup pause, final VCP contraction, short base."""
    setup = sc.get("setup_type")
    if setup == "cup_with_handle":
        value = (sc.get("cup") or {}).get("pause_depth_pct")
    elif setup == "vcp":
        depths = (sc.get("vcp_traits") or {}).get("depths_pct") or []
        value = depths[-1] if depths else None
    elif setup == "short_base":
        value = (sc.get("short_base") or {}).get("depth_pct")
    else:
        value = None
    return _number(value, positive=False)


def _middle_for_missing(values: dict[str, float | None], larger_first: bool) -> dict[str, float]:
    """Fraction ranks (0 best .. 1 worst) with missing values placed in the middle."""
    present = {k: (v if larger_first else -v) for k, v in values.items() if v is not None}
    ranks = _fraction_ranks(present) if present else {}
    return {k: ranks.get(k, 0.5) for k in values}


def _top_half(values: dict[str, float | None]) -> set[str]:
    """Keys whose value ranks above the middle of all keys (missing values rank lowest)."""
    n = len(values)
    out = set()
    for k, v in values.items():
        if v is None:
            continue
        below = sum(1 for x in values.values() if x is None or x < v)
        ties = sum(1 for x in values.values() if x is not None and x == v)
        pct = (below + (ties + 1) / 2) / n  # average ascending rank / n, like pandas pct=True
        if pct > 0.5:
            out.add(k)
    return out


def rank_setup_candidates(
    results: list[dict], histories: dict[str, list[dict]], benchmark: list[dict]
) -> None:
    """Add rank and focus fields to each result's ``setup_candidate`` block, in place.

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

    dv, rs6, rs12, dry = {}, {}, {}, {}
    for r in cands:
        sym = r["symbol"]
        hist = histories.get(sym) or []
        dv[sym] = dollar_volume_50d(hist)
        rs6[sym] = return_vs_benchmark(hist, benchmark)
        rs12[sym] = return_vs_benchmark(hist, benchmark, RS_12M_BARS)
        dry[sym] = volume_dryup(hist)

    parts = (
        _middle_for_missing(rs12, larger_first=True),
        _middle_for_missing(dv, larger_first=True),
        _middle_for_missing(dry, larger_first=False),
    )
    score = {s: sum(p[s] for p in parts) / len(parts) for s in dv}
    order = sorted(score, key=lambda s: (score[s], s))
    position = {s: i + 1 for i, s in enumerate(order)}
    strong = _top_half(rs12)

    for r in cands:
        sym, sc = r["symbol"], r["setup_candidate"]
        depth = base_depth_pct(sc)
        dist = sc.get("distance_to_pivot_pct")
        sc["rank"] = position[sym]
        sc["rank_score"] = round(score[sym], 4)
        sc["dollar_volume_50d"] = round(dv[sym], 0) if dv[sym] is not None else None
        sc["rs_126_vs_spy"] = round(rs6[sym], 2) if rs6[sym] is not None else None
        sc["rs_252_vs_spy"] = round(rs12[sym], 2) if rs12[sym] is not None else None
        sc["volume_dryup"] = round(dry[sym], 3) if dry[sym] is not None else None
        sc["base_depth_pct"] = depth
        sc["focus"] = bool(
            sym in strong
            and isinstance(dist, (int, float))
            and dist >= FOCUS_DIST_MIN
            and depth is not None
            and depth <= FOCUS_DEPTH_MAX
        )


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


def focus_candidates(results: list[dict]) -> list[dict]:
    """Focus-marked setup candidates in rank order."""
    return [r for r in ordered_setup_candidates(results) if r["setup_candidate"].get("focus")]


def report_finviz_urls(results: list[dict]) -> dict[str, list[str]]:
    """Finviz URLs: strict VCP (score order), setup tier (rank order), breakouts today."""
    strict = sorted(
        (r for r in results if is_strict_vcp(r)),
        key=lambda r: -(r.get("composite_score") or 0),
    )
    return {
        "strict_vcp": finviz_chart_urls([r["symbol"] for r in strict]),
        "setup_candidates": finviz_chart_urls(
            [r["symbol"] for r in ordered_setup_candidates(results)]
        ),
        "breakouts_today": finviz_chart_urls([r["symbol"] for r in breakouts_today(results)]),
        "focus": finviz_chart_urls([r["symbol"] for r in focus_candidates(results)]),
    }
