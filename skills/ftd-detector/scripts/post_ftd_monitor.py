#!/usr/bin/env python3
"""
FTD Detector - Post-FTD Health Monitor

Monitors the health of a confirmed Follow-Through Day by tracking:
1. Distribution days after FTD (early distribution = high failure risk)
2. Rally failure (intraday breach of the rally low), separate from FTD-low warning
3. Power Trend confirmation (21EMA > 50SMA, slope positive)
4. Quality score calculation (0-100)

Data gaps (issue #655): a missing or non-finite value is never read as 0. Each
check validates the bars it reads and returns a conservative degraded result
with ``data_gap: True`` and a ``reason``. The quality score then stays an int:
``0`` with signal ``"Unavailable: data gap"``, never ``None``.
"""

from _market_calendar import previous_full_session_index
from _price_bars import find_bar_gaps, read_price
from ftd_lifecycle import assess_lifecycle, select_ftd_source
from session_sequence import normalize_sessions, session_mismatch

UNAVAILABLE_SIGNAL = "Unavailable: data gap"

# The power trend reads only the most recent sessions (the fetch used to be 80), so
# a bad bar months back cannot make it unavailable now that 500 sessions are fetched.
POWER_TREND_LOOKBACK = 80


def _gaps(bars: list[dict], required: tuple) -> dict:
    # Index volume 0 is provider missing data, so it is a gap (no zero_ok).
    return find_bar_gaps(bars, required, order="chronological")


def _gap_reason(gaps: dict, where: str) -> str:
    return (
        f"Data gap: {gaps['bad_bars']} bar(s) with missing or invalid "
        f"{'/'.join(gaps['required'])} {where} (latest bad: {gaps['latest_bad']})"
    )


def count_post_ftd_distribution(history: list[dict], ftd_idx: int) -> dict:
    """
    Count distribution days (down days on higher volume) after FTD.

    Volume is compared with the reference session: the previous session, or the
    most recent full-length session on an early-close session and the session
    after it (issue #892).
    Distribution within first 1-2 days = very bearish (FTD likely fails)
    Distribution on day 3 = moderately bearish
    Distribution on day 4-5 = mild negative

    Args:
        history: Daily OHLCV in chronological order
        ftd_idx: Index of the FTD day in history

    Returns:
        Dict with distribution count, timing, and details. On a missing or
        invalid close/volume in the monitored bars: ``distribution_count: 0``
        (always an int), ``data_gap: True`` and a ``reason``.
    """
    if ftd_idx >= len(history) - 1:
        return {
            "distribution_count": 0,
            "days_monitored": 0,
            "earliest_distribution_day": None,
            "details": [],
        }

    n = len(history)
    end = min(ftd_idx + 6, n)  # Monitor up to 5 days post-FTD
    gaps = _gaps(history[ftd_idx:end], ("close", "volume"))
    if gaps["bad_bars"]:
        return {
            "distribution_count": 0,
            "days_monitored": 0,
            "earliest_distribution_day": None,
            "details": [],
            "data_gap": True,
            "reason": _gap_reason(gaps, "in the 5 sessions after the FTD"),
        }

    distributions = []
    days_monitored = 0
    session_dates = [bar.get("date") for bar in history]

    for i in range(ftd_idx + 1, end):
        days_monitored += 1
        curr_close = history[i]["close"]
        prev_close = history[i - 1]["close"]
        curr_volume = history[i]["volume"]
        reference_idx, reference_basis = previous_full_session_index(
            "XNYS", session_dates, i, order="chronological"
        )
        if reference_idx is None:
            return {
                "distribution_count": 0,
                "days_monitored": days_monitored,
                "earliest_distribution_day": None,
                "details": [],
                "data_gap": True,
                "reason": (
                    f"Data gap: no full session reference for {history[i].get('date', 'N/A')}"
                ),
            }
        prev_volume = read_price(history[reference_idx], "volume")
        if prev_volume is None:
            return {
                "distribution_count": 0,
                "days_monitored": days_monitored,
                "earliest_distribution_day": None,
                "details": [],
                "data_gap": True,
                "reason": (
                    "Data gap: volume reference "
                    f"{history[reference_idx].get('date', 'N/A')} unavailable"
                ),
            }

        change_pct = (curr_close - prev_close) / prev_close * 100

        # Distribution day: down >= 0.2% on higher volume
        if change_pct <= -0.2 and curr_volume > prev_volume:
            day_num = i - ftd_idx
            distribution_day = {
                "day": day_num,
                "date": history[i].get("date", "N/A"),
                "change_pct": round(change_pct, 2),
                "volume_change_pct": round((curr_volume / prev_volume - 1) * 100, 1),
            }
            if reference_basis == "previous_full_session" and reference_idx is not None:
                distribution_day["volume_reference"] = {
                    "basis": reference_basis,
                    "date": history[reference_idx].get("date", "N/A"),
                }
            distributions.append(distribution_day)

    earliest = distributions[0]["day"] if distributions else None

    return {
        "distribution_count": len(distributions),
        "days_monitored": days_monitored,
        "earliest_distribution_day": earliest,
        "details": distributions,
    }


def check_ftd_invalidation(history: list[dict], ftd_idx: int, rally_low=None) -> dict:
    """Assess failure against the rally low, with FTD candle-low warning kept separate."""
    return assess_lifecycle(history, ftd_idx, rally_low)


def detect_power_trend(history: list[dict]) -> dict:
    """
    Detect Power Trend confirmation signals.

    Power Trend conditions:
    1. 21-day EMA > 50-day SMA
    2. 50-day SMA slope is positive (rising over last 5 days)
    3. Price above 21-day EMA

    Args:
        history: Daily OHLCV in chronological order (need 50+ days)

    Returns:
        Dict with power_trend flag and component checks. The EMA seeds on the
        oldest 21 closes and iterates every bar, so any missing or invalid close
        in the input makes the result unavailable: ``power_trend: None``,
        ``conditions_met: 0``, numeric fields ``None`` and a ``reason``.
    """
    if len(history) < 50:
        return {
            "power_trend": False,
            "reason": "Insufficient data (need 50+ days)",
            "ema_21": None,
            "sma_50": None,
            "price_above_21ema": None,
            "sma_50_rising": None,
        }

    gaps = _gaps(history, ("close",))
    if gaps["bad_bars"]:
        return {
            "power_trend": None,
            "conditions_met": 0,
            "reason": (
                f"Data gap: missing or invalid close in {gaps['bad_bars']} of "
                f"{gaps['checked_bars']} bars (latest bad: {gaps['latest_bad']})"
            ),
            "bad_bars": gaps["bad_bars"],
            "ema_21": None,
            "sma_50": None,
            "current_price": None,
            "ema_above_sma": None,
            "sma_50_rising": None,
            "price_above_21ema": None,
        }

    closes = [d["close"] for d in history]

    # Calculate 21-day EMA (using most recent data)
    ema_21 = _calculate_ema(closes, 21)

    # Calculate 50-day SMA (current)
    sma_50_current = sum(closes[-50:]) / 50

    # Calculate 50-day SMA from 5 days ago
    if len(closes) >= 55:
        sma_50_5d_ago = sum(closes[-55:-5]) / 50
        sma_50_rising = sma_50_current > sma_50_5d_ago
    else:
        sma_50_rising = None

    current_price = closes[-1]
    price_above_21ema = current_price > ema_21
    ema_above_sma = ema_21 > sma_50_current

    power_trend = ema_above_sma and (sma_50_rising is True) and price_above_21ema

    conditions_met = sum(
        [
            ema_above_sma,
            sma_50_rising is True,
            price_above_21ema,
        ]
    )

    return {
        "power_trend": power_trend,
        "conditions_met": conditions_met,
        "ema_21": round(ema_21, 2),
        "sma_50": round(sma_50_current, 2),
        "current_price": round(current_price, 2),
        "ema_above_sma": ema_above_sma,
        "sma_50_rising": sma_50_rising,
        "price_above_21ema": price_above_21ema,
    }


def calculate_ftd_quality_score(market_state: dict) -> dict:
    """
    Calculate FTD quality score (0-100) based on multiple factors.

    Scoring:
    - Base (FTD Day): Day 4-7 = 60pts, Day 8-10 = 50pts
    - Price Gain: >=2.0% = +15, >=1.5% = +10, >=1.25% = +5
    - Volume vs 50-day avg: Above = +10, Below = +0
    - Dual Index Confirm: Both = +15, Single = +0
    - Post-FTD Health (Day 1-5): No dist = +10, Dist Day 4-5 = -5,
                                  Dist Day 3 = -15, Dist Day 1-2 = -30

    Args:
        market_state: Output from get_market_state() with post-FTD analysis

    Returns:
        Dict with total_score, breakdown, signal, and guidance. ``total_score``
        is always an int. On a data gap in ANY index analysis, the post-FTD
        distribution check or the invalidation check, it is ``0`` with signal
        ``"Unavailable: data gap"``, exposure ``"Not assessed"`` and ``data_gap: True``.
        Any index gap gates the score because a gapped index loses its FTD,
        which would otherwise promote the other index to FTD source (and could
        turn an invalidated S&P FTD into a "Strong FTD" from NASDAQ). Only the
        power trend never gates the score.
    """
    score = 0
    breakdown = {}

    # Find the primary FTD data
    sp500 = market_state.get("sp500", {})
    nasdaq = market_state.get("nasdaq", {})
    dual = market_state.get("dual_confirmation", False)

    # Fail closed on any gapped index, before an FTD source is chosen
    gapped_indices = [
        f"{label}: {idx_data.get('error', 'Data gap')}"
        for label, idx_data in (("S&P 500", sp500), (nasdaq.get("index", "NASDAQ"), nasdaq))
        if idx_data.get("data_gap") is True
    ]
    mismatch = market_state.get("session_mismatch")
    if gapped_indices or mismatch:
        reasons = [mismatch["reason"]] if mismatch else []
        return _unavailable("; ".join(reasons + gapped_indices), None)

    # Use whichever index confirmed FTD
    ftd_data = None
    ftd_source = None
    selected = select_ftd_source(market_state)
    if selected:
        idx_data = market_state[selected]
        ftd_data = idx_data["ftd"]
        ftd_source = idx_data.get("index", "S&P 500" if selected == "sp500" else "NASDAQ")

    if ftd_data is None:
        return {
            "total_score": 0,
            "breakdown": {},
            "signal": "No FTD",
            "guidance": (
                "Uptrend resumed on a new high without a follow-through day; "
                "no FTD quality score applies."
                if market_state.get("combined_state") == "UPTREND_RESUMED"
                else "No Follow-Through Day detected. Stay defensive."
            ),
            "exposure_range": "Not assessed",
        }

    # Fail closed: never score an FTD whose own data or post-FTD checks are gapped
    post_ftd = market_state.get("post_ftd_distribution", {})
    inv = market_state.get("ftd_invalidation", {})
    reasons = []
    if not inv or (type(inv.get("invalidated")) is not bool and not inv.get("data_gap")):
        reasons.append("Data gap: FTD lifecycle evidence missing")
    for part in (ftd_data, post_ftd, inv):
        if part.get("data_gap"):
            reasons.append(part.get("reason") or part.get("error") or "Data gap")
    if "invalidated" in inv and inv["invalidated"] is None and not inv.get("data_gap"):
        reasons.append("FTD invalidation status unknown")
    if reasons:
        return _unavailable("; ".join(reasons), ftd_source)

    # 1. Base score from FTD day number
    day_num = ftd_data.get("ftd_day_number", 0)
    if 4 <= day_num <= 7:
        base = 60
        breakdown["base"] = f"Day {day_num} FTD: +60 (prime window)"
    elif 8 <= day_num <= 10:
        base = 50
        breakdown["base"] = f"Day {day_num} FTD: +50 (late window)"
    else:
        base = 40
        breakdown["base"] = f"Day {day_num} FTD: +40 (out of window)"
    score += base

    # 2. Price gain bonus
    gain = ftd_data.get("gain_pct", 0)
    # The tier is set from the unrounded gain; the rounded gain_pct can cross a
    # threshold (1.496% prints as 1.50%). Decide the bonus from the tier when
    # present and keep the rounded gain for display only.
    level = {
        "strong": FTD_GAIN_STRONG,
        "recommended": FTD_GAIN_RECOMMENDED,
        "minimum": FTD_GAIN_MINIMUM,
    }.get(ftd_data.get("gain_tier"), gain)
    if level >= FTD_GAIN_STRONG:
        gain_bonus = 15
        breakdown["gain"] = f"{gain:+.2f}% gain: +15 (strong)"
    elif level >= FTD_GAIN_RECOMMENDED:
        gain_bonus = 10
        breakdown["gain"] = f"{gain:+.2f}% gain: +10 (recommended)"
    elif level >= FTD_GAIN_MINIMUM:
        gain_bonus = 5
        breakdown["gain"] = f"{gain:+.2f}% gain: +5 (minimum)"
    else:
        gain_bonus = 0
        breakdown["gain"] = f"{gain:+.2f}% gain: +0"
    score += gain_bonus

    # 3. Volume vs 50-day average
    vol_above = ftd_data.get("volume_above_avg")
    if vol_above is True:
        vol_bonus = 10
        breakdown["volume"] = "Above 50-day avg volume: +10"
    elif vol_above is False:
        vol_bonus = 0
        breakdown["volume"] = "Below 50-day avg volume: +0"
    else:
        vol_bonus = 0
        breakdown["volume"] = "Volume avg data unavailable: +0"
    score += vol_bonus

    # 4. Dual index confirmation
    if dual:
        dual_bonus = 15
        breakdown["dual_confirm"] = f"Both S&P 500 + {nasdaq.get('index', 'NASDAQ')} confirmed: +15"
    else:
        dual_bonus = 0
        breakdown["dual_confirm"] = f"Single index ({ftd_source}): +0"
    score += dual_bonus

    # 5. Post-FTD health (distribution days)
    dist_count = post_ftd.get("distribution_count", 0)
    days_monitored = post_ftd.get("days_monitored", 0)
    earliest_dist = post_ftd.get("earliest_distribution_day")

    if days_monitored == 0:
        health_adj = 0
        breakdown["post_ftd"] = "Post-FTD data not yet available: +0"
    elif dist_count == 0:
        health_adj = 10
        breakdown["post_ftd"] = f"No post-FTD distribution ({days_monitored} days clean): +10"
    elif earliest_dist is not None and earliest_dist <= 2:
        health_adj = -30
        breakdown["post_ftd"] = f"Distribution on Day {earliest_dist}: -30 (very bearish)"
    elif earliest_dist is not None and earliest_dist == 3:
        health_adj = -15
        breakdown["post_ftd"] = "Distribution on Day 3: -15 (moderately bearish)"
    elif earliest_dist is not None and earliest_dist >= 4:
        health_adj = -5
        breakdown["post_ftd"] = f"Distribution on Day {earliest_dist}: -5 (mild negative)"
    else:
        health_adj = 0
        breakdown["post_ftd"] = "Post-FTD data unavailable: +0"

    # Additional penalty for multiple distribution days (per post_ftd_guide.md)
    if dist_count >= 2:
        health_adj -= 20
        breakdown["post_ftd"] += f" + multiple distributions ({dist_count}x): -20"

    score += health_adj

    # Clamp score
    score = max(0, min(100, score))

    # FTD invalidation overrides all scoring
    if inv.get("invalidated"):
        breakdown["invalidation"] = (
            f"FTD invalidated on {inv.get('invalidation_date', 'N/A')} "
            f"(Day {inv.get('days_after_ftd', '?')})"
        )
        return {
            "total_score": 0,
            "breakdown": breakdown,
            "signal": "Failed/Invalidated",
            "guidance": "FTD invalidated. Reduce exposure, wait for new rally attempt.",
            "exposure_range": "Not assessed",
            "ftd_source": ftd_source,
        }

    # A warning weakens the event, but does not erase or fail the rally.
    if inv.get("warning"):
        raw_score = score
        score = min(score, 59)
        breakdown["warning"] = (
            f"FTD-day low breached: cap 59 (raw {raw_score}); heuristic, not failure"
        )

    # Determine signal and guidance
    if score >= 80:
        signal = "Strong FTD"
        guidance = (
            "Strong technical FTD; breadth, leadership and portfolio risk still require assessment."
        )
        exposure = "Not assessed"
    elif score >= 60:
        signal = "Moderate FTD"
        guidance = (
            "Moderate technical FTD; assess breadth, leadership and portfolio risk separately."
        )
        exposure = "Not assessed"
    elif score >= 40:
        signal = "Weak FTD"
        guidance = "Weak technical FTD; assess breadth, leadership and portfolio risk separately."
        exposure = "Not assessed"
    else:
        signal = "Very weak FTD"
        guidance = "Weak technical quality; use the explicit rally reference to assess failure."
        exposure = "Not assessed"

    if inv.get("warning"):
        signal = "FTD under pressure"
        guidance = "FTD-day low breached; rally failure requires a rally low breach. Assess risk separately."

    return {
        "total_score": score,
        "breakdown": breakdown,
        "signal": signal,
        "guidance": guidance,
        "exposure_range": exposure,
        "ftd_source": ftd_source,
    }


def _unavailable(reason: str, ftd_source) -> dict:
    """Conservative quality result for unusable data: int 0, never None."""
    result = {
        "total_score": 0,
        "breakdown": {},
        "signal": UNAVAILABLE_SIGNAL,
        "guidance": (
            f"{reason}. FTD confirmation unavailable; do not increase exposure on this signal."
        ),
        "exposure_range": "Not assessed",
        "data_gap": True,
        "reason": reason,
    }
    if ftd_source is not None:
        result["ftd_source"] = ftd_source
    return result


def _post_ftd_data_quality(market_state: dict, sp500_history: list[dict]) -> dict:
    """Per-index window check plus the power trend's full-input close check."""
    quality = {}
    for key in ("sp500", "nasdaq"):
        quality[key] = dict(market_state.get(key, {}).get("data_quality") or {})
    # Counted only when the power trend actually runs (50+ bars); below that the
    # power trend reports "Insufficient data", not a data gap.
    window = sp500_history[-POWER_TREND_LOOKBACK:] if sp500_history else []
    quality["sp500"]["power_trend_bad_bars"] = (
        _gaps(window, ("close",))["bad_bars"] if len(window) >= 50 else 0
    )
    return quality


def assess_post_ftd_health(
    market_state: dict, sp500_history: list[dict], nasdaq_history: list[dict]
) -> dict:
    """
    Full post-FTD health assessment including distribution, invalidation,
    and power trend.

    Args:
        market_state: Output from get_market_state()
        sp500_history: S&P 500 chronological history
        nasdaq_history: NASDAQ chronological history

    Returns:
        Enriched market_state with post-FTD analysis, a bool ``data_gap`` (an
        index window, distribution or invalidation check hit missing data) and
        ``data_quality`` per index. A power-trend-only gap leaves ``data_gap``
        False and shows up as ``power_trend: None`` with a reason.
    """
    # Recompute primary-event health; never reuse a past evaluation's fields.
    market_state.pop("post_ftd_distribution", None)
    market_state.pop("ftd_invalidation", None)
    data_gap = bool(market_state.get("data_gap"))
    # Count sessions on the same one-bar-per-day history the rally tracker
    # replayed (issue #921): drop exact duplicates; an unresolvable sequence is a gap.
    sp500_history, sp500_sequence = normalize_sessions(sp500_history or [])
    nasdaq_history, nasdaq_sequence = normalize_sessions(nasdaq_history or [])
    for key, sequence in (("sp500", sp500_sequence), ("nasdaq", nasdaq_sequence)):
        if sequence["error"]:
            index = market_state.setdefault(key, {})
            index.update(
                data_gap=True, error=sequence["error"], state="NO_SIGNAL", market_status=None
            )
            index.setdefault("data_quality", {})["sequence_error"] = sequence["error"]
    sequence_gap = bool(sp500_sequence["error"] or nasdaq_sequence["error"])
    # Direct callers can supply different histories after replay. Never clear
    # a previously detected mismatch just because these inputs are shorter.
    if not sequence_gap and sp500_history and nasdaq_history:
        mismatch = session_mismatch(
            str(sp500_history[-1]["date"]),
            str(nasdaq_history[-1]["date"]),
            market_state.get("nasdaq", {}).get("index", "NASDAQ"),
        )
        if mismatch:
            market_state.setdefault("session_mismatch", mismatch)
    index_gap = (
        sequence_gap
        or bool(market_state.get("session_mismatch"))
        or any((market_state.get(key) or {}).get("data_gap") for key in ("sp500", "nasdaq"))
    )

    # Find which index has the confirmed FTD. With a gapped index there is no
    # FTD source at all (get_market_state already reports NO_SIGNAL): promoting
    # the other index's FTD could be more bullish than the healed data.
    candidates = (
        []
        if (data_gap or index_gap)
        else [
            ("sp500", market_state.get("sp500", {}), sp500_history),
            ("nasdaq", market_state.get("nasdaq", {}), nasdaq_history),
        ]
    )
    selected = select_ftd_source(market_state)
    for _label, idx_data, hist in candidates:
        if _label != selected:
            continue
        ftd = idx_data.get("ftd", {})
        if ftd and ftd.get("ftd_detected") and hist:
            # Find FTD index in history
            ftd_date = ftd.get("ftd_date")
            ftd_idx = None
            for i, d in enumerate(hist):
                if d.get("date") == ftd_date:
                    ftd_idx = i
                    break

            if ftd_idx is not None:
                # Distribution check
                dist = count_post_ftd_distribution(hist, ftd_idx)
                market_state["post_ftd_distribution"] = dist

                # Invalidation check
                attempt = idx_data.get("rally_attempt") or {}
                # The rally low is the failure reference; day1_low only
                # serves hand-built states that predate "reference_low".
                reference = attempt.get("reference_low", attempt.get("day1_low"))
                inv = check_ftd_invalidation(hist, ftd_idx, reference)
                inv["rally_day1_date"] = attempt.get("day1_date")
                market_state["ftd_invalidation"] = inv

                if dist.get("data_gap") or inv.get("data_gap"):
                    # Gapped post-FTD history (direct callers only; production
                    # catches it in the 60-session window): the FTD can be
                    # neither confirmed nor invalidated, so the state is unavailable.
                    data_gap = True
                    market_state["combined_state"] = "NO_SIGNAL"
                    market_state["dual_confirmation"] = False
                    market_state["ftd_index"] = None
                elif (
                    inv.get("invalidated")
                    and market_state.get("combined_state") != "UPTREND_RESUMED"
                ):
                    # a failed event never replaces a resumed uptrend on the other index
                    market_state["combined_state"] = "FTD_INVALIDATED"

                break  # Use first confirmed FTD index only (matches quality score logic)

    if index_gap and not market_state.get("data_gap"):
        # Direct caller passed a hand-built market_state: apply the same rule.
        market_state["combined_state"] = "NO_SIGNAL"
        market_state["dual_confirmation"] = False
        market_state["ftd_index"] = None
    data_gap = data_gap or index_gap
    market_state["data_gap"] = data_gap
    market_state["data_quality"] = _post_ftd_data_quality(market_state, sp500_history)

    # Power trend check (use S&P 500 as primary)
    if sp500_history and len(sp500_history) >= 50:
        market_state["power_trend"] = detect_power_trend(sp500_history[-POWER_TREND_LOOKBACK:])
    else:
        market_state["power_trend"] = {
            "power_trend": False,
            "reason": "Insufficient S&P 500 data",
        }

    # Calculate quality score
    market_state["quality_score"] = calculate_ftd_quality_score(market_state)
    market_state["quality_score"]["position_sizing"] = {
        "status": "not_assessed",
        "missing_context": ["market_breadth", "leadership", "portfolio_risk_limits"],
    }
    if market_state["quality_score"].get("data_gap"):
        market_state["data_gap"] = True
        market_state["combined_state"] = "NO_SIGNAL"
        market_state["dual_confirmation"] = False
        market_state["ftd_index"] = None

    # Keep the IBD status in step with any combined_state override above.
    if market_state.get("data_gap") or market_state["combined_state"] == "NO_SIGNAL":
        market_state["market_status"] = None
    elif market_state["combined_state"] == "FTD_INVALIDATED":
        market_state["market_status"] = "market_in_correction"

    return market_state


# --- Helper ---

# Import thresholds from rally_tracker
FTD_GAIN_STRONG = 2.0
FTD_GAIN_RECOMMENDED = 1.5
FTD_GAIN_MINIMUM = 1.25


def _calculate_ema(prices: list[float], period: int) -> float:
    """Calculate EMA from prices ordered oldest first (chronological).

    Fewer than ``period`` prices returns the simple average of the prices given.
    Raises ValueError if prices is empty or period < 1.
    """
    if not prices:
        raise ValueError("prices must not be empty")
    if period < 1:
        raise ValueError("period must be >= 1")
    if len(prices) < period:
        return sum(prices) / len(prices)

    sma = sum(prices[:period]) / period
    ema = sma
    k = 2 / (period + 1)
    for price in prices[period:]:
        ema = price * k + ema * (1 - k)
    return ema
