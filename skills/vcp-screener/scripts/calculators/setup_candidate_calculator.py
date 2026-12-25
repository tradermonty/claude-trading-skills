#!/usr/bin/env python3
"""
Setup Candidate Calculator - broader Minervini-style base detection (candidate tier).

``calculate_vcp_pattern`` keeps its strict ``valid_vcp`` contract. This module adds a
separate, wider candidate tier so that bases Minervini actually bought are at least
surfaced as candidates. Minervini describes volatility contraction as a characteristic
that appears inside many named bases (cup with handle, double bottom, cup-completion
cheat), not as one pattern, so the tier accepts either:

1. A VCP variant: contractions built from ATR ZigZag swings over a 250-bar window, where
   short (< 5 bar) pullbacks merge into the contraction, later highs only need to stay at
   or below H1, the unconfirmed final pullback counts as a contraction, the final
   contraction must be the shallowest and <= 0.70 x T1, and the pattern is rejected if
   price undercut the last low or already closed above the pivot.
2. A cup with handle, or a cheat / low-cheat pause inside the cup: cup 15-250 bars,
   12-50% deep, >= 25% advance into the left lip, and a 3-30 bar pause (counting the
   pause high itself) that has not broken out. A pause in the upper third is a handle
   (<= 15% deep); in the lower or middle third it is a cheat (<= 10% range).

A setup is a candidate when it is detected and the latest close is within
-8% .. +3% of its pivot. Returned fields are new; nothing in the existing VCP result
changes meaning.

Thresholds come from secondary sources on Minervini's books (see
references/minervini_setup_taxonomy.md) and were checked against his 2021 US Investing
Championship entries (scripts/eval_minervini_recall.py).
"""

import math
from typing import Optional

BAND_BELOW = 8.0
BAND_ABOVE = 3.0
# The screener fetches 260 daily bars; the tier reads at most that window (longer cups
# simply have less prior-advance history to check).
MAX_WINDOW = 260

# VCP variant
VCP_LOOKBACK = 250
ATR_MULT = 1.5
ATR_PERIOD = 14
T1_MIN = 10.0
FINAL_RATIO = 0.70
MIN_CONTRACTION_DAYS = 5
MIN_DURATION = 15
SHOULDER_TOL = 1.01
STARTS = 3

# Cup / cheat
CUP_MIN, CUP_MAX = 15, 250
CUP_DEPTH_MIN, CUP_DEPTH_MAX = 12.0, 50.0
PRIOR_ADV, PRIOR_BARS, PRIOR_MIN_BARS = 25.0, 120, 40
LIP_TOL = 5.0
PAUSE_MIN, PAUSE_MAX = 3, 30
HANDLE_MAX, CHEAT_MAX = 15.0, 10.0

# Short base after a power move (VCP19b; fixed before checking Minervini's entries)
SB_BASE_MIN, SB_BASE_MAX = 8, 21  # bars from the base high to today, inclusive
SB_RUNUP_BARS, SB_RUNUP_MIN = 40, 20.0  # advance into the base high
# drawdown from the base high; 20% equals the research rule "high <= 25% above the low"
SB_DEPTH_MAX = 20.0
SB_SMA = 50


def calculate_setup_candidate(historical_prices: list[dict]) -> dict:
    """Detect a VCP-variant or cup/cheat base and say whether price is at its pivot.

    Args:
        historical_prices: Daily bars, most recent first. Needs high/low/close.

    Returns:
        Dict with candidate (bool), setup_type ("vcp" | "cup_with_handle" | None),
        entry_zone ("pivot" | "handle" | "cheat" | "low_cheat" | None), pivot_price,
        distance_to_pivot_pct, vcp_traits (num_contractions, depths, footprint) and cup
        (cup details or None).
    """
    result = {
        "candidate": False,
        "setup_type": None,
        "entry_zone": None,
        "pivot_price": None,
        "distance_to_pivot_pct": None,
        "vcp_traits": None,
        "cup": None,
        "short_base": None,
        "error": None,
    }
    bars = list(historical_prices or [])
    if len(bars) < 30:
        result["error"] = "Insufficient data (need 30+ days)"
        return result
    # Validate the consumed window in place; never drop or compress bad rows.
    window = bars[:MAX_WINDOW]
    bad = [
        b.get("date", f"row-{i}") if isinstance(b, dict) else f"row-{i}"
        for i, b in enumerate(window)
        if not _ok_bar(b)
    ]
    if bad:
        result.update(
            data_available=False, error=f"Invalid price data in consumed window ({len(bad)} bars)"
        )
        return result
    last_close = float(bars[0]["close"])

    vcp = _detect_vcp_variant(bars)
    cup = _detect_cup(bars)
    short = _detect_short_base(bars)
    result["cup"] = cup
    result["short_base"] = short
    if vcp:
        result["vcp_traits"] = vcp["traits"]

    # short_base is tried only when neither longer base is at its pivot
    setups = (("vcp", vcp), ("cup_with_handle", cup), ("short_base", short))
    for setup, info in setups:
        if not info:
            continue
        dist = (last_close / info["pivot"] - 1) * 100
        if -BAND_BELOW <= dist <= BAND_ABOVE:
            result.update(
                candidate=True,
                setup_type=setup,
                entry_zone=info.get("entry_zone", "pivot"),
                pivot_price=round(info["pivot"], 2),
                distance_to_pivot_pct=round(dist, 2),
            )
            return result
    # not at a pivot: still report the nearest detected setup for context
    for setup, info in setups:
        if info:
            result.update(
                setup_type=setup,
                entry_zone=info.get("entry_zone", "pivot"),
                pivot_price=round(info["pivot"], 2),
                distance_to_pivot_pct=round((last_close / info["pivot"] - 1) * 100, 2),
            )
            break
    return result


def _ok_bar(b: dict) -> bool:
    try:
        vals = [b[k] for k in ("high", "low", "close")]
    except (KeyError, TypeError):
        return False
    if any(isinstance(v, bool) for v in vals):
        return False
    try:
        return all(math.isfinite(float(v)) and float(v) > 0 for v in vals)
    except (TypeError, ValueError, OverflowError):
        return False


# ---------------------------------------------------------------- VCP variant


def _atr(h, lo, c, period=ATR_PERIOD):
    tr = [max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1])) for i in range(1, len(h))]
    return sum(tr[-period:]) / period if len(tr) >= period else 0.0


def _zigzag(h, lo, c):
    n = len(h)
    atr = _atr(h, lo, c)
    if atr <= 0:
        return [], []
    th = atr * ATR_MULT
    sh, sl = [], []
    ei, ev = 0, h[0]
    for i in range(min(ATR_PERIOD, n)):
        if h[i] > ev:
            ev, ei = h[i], i
    direction = 1
    for i in range(ei + 1, n):
        if direction == 1:
            if h[i] > ev:
                ev, ei = h[i], i
            elif ev - lo[i] >= th:
                sh.append((ei, ev))
                direction, ev, ei = -1, lo[i], i
        else:
            if lo[i] < ev:
                ev, ei = lo[i], i
            elif h[i] - ev >= th:
                sl.append((ei, ev))
                direction, ev, ei = 1, h[i], i
    return sh, sl


def _chain(start, sh, sl):
    h1v = start[1]
    out = []
    ci, cv = start
    for _ in range(6):
        low = next(((i, v) for i, v in sl if i > ci), None)
        if low is None:
            break
        li, lv = low
        if li - ci < MIN_CONTRACTION_DAYS:
            # merge short pullbacks: walk to a later, lower swing low while highs stay below
            scan = li
            while li - ci < MIN_CONTRACTION_DAYS:
                mid = next(((i, v) for i, v in sh if i > scan), None)
                if mid is None or mid[1] >= cv:
                    break
                nxt = next(((i, v) for i, v in sl if i > mid[0]), None)
                if nxt is None:
                    break
                scan = nxt[0]
                if nxt[1] <= lv:
                    li, lv = nxt
                else:
                    break
            if li - ci < MIN_CONTRACTION_DAYS:
                break
        if out and cv > h1v * SHOULDER_TOL:
            break
        out.append({"hi": ci, "hv": cv, "li": li, "lv": lv, "depth": (cv - lv) / cv * 100})
        nh = next(((i, v) for i, v in sh if i > li), None)
        if nh is None:
            break
        ci, cv = nh
    return out


def _pending(chain, h, lo):
    """Count the unconfirmed pullback after the last confirmed low as the final contraction."""
    if not chain:
        return chain
    n = len(h)
    seg = range(chain[-1]["li"] + 1, n)
    if len(seg) < 3:
        return chain
    hi = max(seg, key=lambda i: h[i])
    if hi >= n - 2:
        return chain
    li = min(range(hi + 1, n), key=lambda i: lo[i])
    if h[hi] > chain[0]["hv"] * SHOULDER_TOL or li - hi < 2:
        return chain
    if any(c["hi"] == hi for c in chain):
        return chain
    return chain + [
        {"hi": hi, "hv": h[hi], "li": li, "lv": lo[li], "depth": (h[hi] - lo[li]) / h[hi] * 100}
    ]


def _valid(chain):
    if len(chain) < 2 or chain[0]["depth"] < T1_MIN:
        return False
    last = chain[-1]["depth"]
    if last > FINAL_RATIO * chain[0]["depth"] or any(last > c["depth"] for c in chain[:-1]):
        return False
    return chain[-1]["li"] - chain[0]["hi"] >= MIN_DURATION


def _detect_vcp_variant(bars) -> Optional[dict]:
    w = list(reversed(bars[:VCP_LOOKBACK]))
    h = [float(b["high"]) for b in w]
    lo = [float(b["low"]) for b in w]
    c = [float(b["close"]) for b in w]
    sh, sl = _zigzag(h, lo, c)
    if not sh or not sl:
        return None
    n = len(w)

    def live(ch):
        """Valid and not stale: no undercut of the last low, no earlier close above the pivot."""
        if not _valid(ch):
            return False
        last = ch[-1]
        if any(lo[i] < last["lv"] for i in range(last["li"] + 1, n)):
            return False
        # the latest bar may be the breakout itself; earlier closes above the pivot mean it already broke out
        return not any(c[i] > last["hv"] for i in range(last["hi"] + 1, n - 1))

    # Judge staleness per chain before choosing, so a spent older pattern cannot hide a live one.
    best, best_len = None, -1
    for start in sorted(sh, key=lambda x: x[1], reverse=True)[:STARTS]:
        ch = _pending(_chain(start, sh, sl), h, lo)
        if live(ch) and len(ch) > best_len:
            best, best_len = ch, len(ch)
    if best is None:
        return None
    last = best[-1]
    weeks = max(1, round((n - 1 - best[0]["hi"]) / 5))
    depths = [round(x["depth"], 1) for x in best]
    return {
        "pivot": last["hv"],
        "traits": {
            "num_contractions": len(best),
            "depths_pct": depths,
            "footprint": f"{weeks}W {round(max(depths))}/{round(depths[-1])} {len(best)}T",
        },
    }


# ---------------------------------------------------------------- cup / cheat


def _detect_cup(bars) -> Optional[dict]:
    w = list(reversed(bars[:MAX_WINDOW]))
    n = len(w)
    if n < CUP_MIN + PAUSE_MIN + 5:
        return None
    h = [float(b["high"]) for b in w]
    lo = [float(b["low"]) for b in w]
    c = [float(b["close"]) for b in w]
    best = None
    for r in range(max(CUP_MIN, n - PAUSE_MAX), n - PAUSE_MIN + 1):
        hr = h[r]
        if max(h[r:]) > hr:
            continue
        if r + 1 < n - 1 and max(c[r + 1 : n - 1]) > hr:
            continue
        pause_low = min(lo[r + 1 :]) if r + 1 < n else hr
        a, b = max(0, r - CUP_MAX), r - CUP_MIN
        if b <= a:
            continue
        lip = max(range(a, b + 1), key=lambda i: (h[i], -i))
        hl = h[lip]
        if hr > hl * (1 + LIP_TOL / 100):
            continue
        cup_low_i = min(range(lip, r + 1), key=lambda i: lo[i])
        bl = lo[cup_low_i]
        depth = (hl - bl) / hl * 100
        if not (CUP_DEPTH_MIN <= depth <= CUP_DEPTH_MAX) or cup_low_i >= r:
            continue
        if pause_low <= bl:
            continue
        pa = max(0, lip - PRIOR_BARS)
        if lip - pa < PRIOR_MIN_BARS or (hl / min(lo[pa:lip]) - 1) * 100 < PRIOR_ADV:
            continue
        pos = (hr - bl) / (hl - bl)
        pdepth = (hr - pause_low) / hr * 100
        if pos >= 2 / 3:
            zone = "handle"
            if pdepth > HANDLE_MAX or pause_low < bl + (hl - bl) / 2:
                continue
        else:
            zone = "cheat" if pos >= 1 / 3 else "low_cheat"
            if pdepth > CHEAT_MAX or hr < bl * 1.05:
                continue
        key = (zone == "handle", -(n - 1 - r))
        if best is None or key > best[0]:
            best = (
                key,
                {
                    "pivot": hr,
                    "entry_zone": zone,
                    "cup_bars": r - lip,
                    "depth_pct": round(depth, 1),
                    "pause_depth_pct": round(pdepth, 1),
                    "pause_bars": n - r,  # bars from the pause high to now, inclusive (3-30)
                    "position_in_cup": round(pos, 2),
                },
            )
    return best[1] if best else None


# ---------------------------------------------------------------- short base


def _volume(b: dict) -> Optional[float]:
    v = b.get("volume") if isinstance(b, dict) else None
    if isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if math.isfinite(x) and x >= 0 else None


def _detect_short_base(bars) -> Optional[dict]:
    """A 2-4 week base right after a power move (bars newest-first).

    Base high (pivot) = highest high of the newest SB_BASE_MAX bars, set 8-21 bars ago
    (inclusive of today); the advance into it from the lowest low of the SB_RUNUP_BARS
    bars before the high bar is at least SB_RUNUP_MIN %; the base drawdown from its high
    is at most SB_DEPTH_MAX %; mean volume in the
    newer half of the base is no higher than in the older half; close above the 50-day MA.
    """
    if len(bars) < SB_SMA:
        return None
    window = bars[:SB_BASE_MAX]
    h = max(range(len(window)), key=lambda i: float(window[i]["high"]))
    if h + 1 < SB_BASE_MIN or len(bars) < h + 1 + SB_RUNUP_BARS:
        return None
    base = bars[: h + 1]
    pivot = float(bars[h]["high"])
    base_low = min(float(b["low"]) for b in base)
    depth = (1 - base_low / pivot) * 100
    if depth > SB_DEPTH_MAX:
        return None
    start_low = min(float(b["low"]) for b in bars[h + 1 : h + 1 + SB_RUNUP_BARS])
    runup = (pivot / start_low - 1) * 100
    if runup < SB_RUNUP_MIN:
        return None
    if float(bars[0]["close"]) <= sum(float(b["close"]) for b in bars[:SB_SMA]) / SB_SMA:
        return None
    vols = [_volume(b) for b in base]
    if any(v is None for v in vols):
        return None
    half = (h + 1) // 2
    newer, older = vols[:half], vols[half:]
    if not newer or not older or sum(newer) / len(newer) > sum(older) / len(older):
        return None
    return {
        "pivot": pivot,
        "entry_zone": "pivot",
        "base_bars": h + 1,
        "depth_pct": round(depth, 1),
        "runup_pct": round(runup, 1),
    }
