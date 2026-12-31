#!/usr/bin/env python3
"""
VCP Stock Screener - Main Orchestrator

Screens S&P 500 stocks for Mark Minervini's Volatility Contraction Pattern (VCP).
Uses a 3-phase pipeline: Pre-filter -> Trend Template -> VCP Detection & Scoring.

Usage:
    # Default (S&P 500, top 100 candidates, free tier API)
    python3 screen_vcp.py --api-key YOUR_KEY

    # Custom universe
    python3 screen_vcp.py --universe AAPL NVDA MSFT AMZN META

    # Full S&P 500 (requires paid API tier)
    python3 screen_vcp.py --full-sp500

Output:
    - JSON: vcp_screener_YYYY-MM-DD_HHMMSS.json
    - Markdown: vcp_screener_YYYY-MM-DD_HHMMSS.md
"""

import argparse
import os
import re
import sys
from datetime import datetime
from typing import Optional

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(__file__))

from _price_bars import find_bar_gaps, read_price
from _report_provenance import capture  # noqa: E402
from calculators.breakout_today_calculator import calculate_breakout_today, calculate_early_entry
from calculators.execution_state import compute_execution_state
from calculators.pattern_classifier import classify_pattern, is_strict_vcp
from calculators.pivot_proximity_calculator import calculate_pivot_proximity
from calculators.relative_strength_calculator import (
    calculate_relative_strength,
    rank_relative_strength_universe,
)
from calculators.setup_candidate_calculator import calculate_setup_candidate
from calculators.setup_rank_calculator import (
    RANK_FIELDS,
    rank_setup_candidates,
    report_finviz_urls,
)
from calculators.trend_template_calculator import calculate_trend_template
from calculators.vcp_pattern_calculator import (
    VCPPriceDataError,
    calculate_vcp_pattern,
    find_vcp_price_gaps,
)
from calculators.volume_pattern_calculator import calculate_volume_pattern
from coverage_client import (
    MAX_SESSION_GAP_DAYS,
    MIN_SCREEN_HISTORY,
    align_with_benchmark,
    failure_reason,
    history_problem,
    quote_problem,
    session_lag_days,
    unidentified_row,
    usable_market_cap,
)
from coverage_client import CoverageFMPClient as FMPClient
from evaluation_coverage import build_evaluation_coverage
from report_generator import generate_json_report, generate_markdown_report
from scorer import calculate_composite_score
from us_universe import (
    explain_empty_universe,
    fetch_us_universe,
    select_us_universe,
    unusable_us_rows,
)

# Symbols become URL parts and report text, so nothing else is requested or displayed.
_SYMBOL_RE = re.compile(r"[A-Z0-9^][A-Z0-9.^=-]{0,19}")
_MAX_PROVIDER_TEXT = 120


def _provider_text(value, default: str) -> str:
    """One line of printable provider text, or ``default`` when there is none."""
    if not isinstance(value, str):
        return default
    text = "".join(char if char.isprintable() else " " for char in value)
    return " ".join(text.split())[:_MAX_PROVIDER_TEXT].strip() or default


def _initial_outcomes(symbols, unusable_rows):
    """Starting coverage decision per symbol, plus the symbols safe to request."""
    outcomes = {
        sym: "missing_data" if _SYMBOL_RE.fullmatch(sym) else "invalid_data" for sym in symbols
    }
    outcomes.update(dict.fromkeys(unusable_rows, "invalid_data"))
    requested = [sym for sym in symbols if outcomes[sym] != "invalid_data"]
    if len(requested) < len(symbols):
        print(
            f"  {len(symbols) - len(requested)} unusable universe row(s) or symbol(s) not requested"
        )
    return outcomes, requested


def _history_outcome(client, sym, hist, benchmark_problem, sp500_history):
    """(history problem, coverage reason) for one fetched candidate history.

    The reason is None when the history can be scored.
    """
    problem = history_problem(hist, check_values=False, min_rows=YOUNG_STOCK_MIN_BARS)
    if problem:
        return problem, failure_reason(client, "historical", sym, problem)
    if benchmark_problem:
        return None, "benchmark_unavailable"
    return None, _session_gap_reason(hist, sp500_history)


def _listing_age_ruled_out(sym, hist, young_only):
    """True when a pre-filter young listing is ruled out by its history length."""
    return (
        sym in young_only
        and isinstance(hist, list)
        and bool(hist)
        and not (YOUNG_STOCK_MIN_BARS <= len(hist) < YOUNG_STOCK_MAX_BARS)
    )


def _session_gap_reason(hist, sp500_history):
    """Coverage reason when the newest candidate and benchmark sessions are too far apart."""
    lag = session_lag_days(hist, sp500_history)
    if lag > MAX_SESSION_GAP_DAYS:
        return "stale_price_data"
    if lag < -MAX_SESSION_GAP_DAYS:
        return "benchmark_unavailable"
    return None


def _split_constituents(rows) -> tuple:
    """(rows with a text symbol, coverage names of the other rows)."""
    if not isinstance(rows, list):
        return [], []
    usable, unidentified = [], []
    for number, row in enumerate(rows, 1):
        symbol = row.get("symbol") if isinstance(row, dict) else None
        if isinstance(symbol, str) and symbol.strip():
            usable.append(row)
        else:
            unidentified.append(unidentified_row(number))
    return usable, unidentified


# --universe-us ZERO_RESULT_REASON -> exit code. One `ZERO_RESULT_REASON=<code>` line goes to
# stderr; an unknown reason falls back to exit 1. Same convention as pead-screener and
# earnings-trade-analyzer (docs/dev/provider-contracts.md). Only --universe-us emits codes.
_ZERO_RESULT_REASONS = {
    "universe_fetch_failed": 1,
    "universe_empty": 1,
    "universe_missing_required_field:symbol": 1,
    "universe_missing_required_field:exchange": 1,
    "universe_missing_required_field:price": 1,
    "universe_missing_required_field:volume": 1,
    "universe_all_filtered": 1,
    "no_quotes_returned": 1,
    "incomplete_evaluation": 1,
    "all_rejected_by_prefilter": 0,
    "no_vcp_candidates": 0,
}


def _emit_zero_result(reason: str) -> int:
    """Print the single machine-readable reason line to stderr; return its exit code."""
    print(f"ZERO_RESULT_REASON={reason}", file=sys.stderr)
    return _ZERO_RESULT_REASONS.get(reason, 1)


def explain_empty_us_result(all_quotes, pre_filtered, coverage) -> str:
    """Reason code for a --universe-us run that ends with no VCP results (universe was OK).

    Decided from the run's evaluation coverage, not from intermediate lists: only a run in
    which every selected symbol reached a decision can be called a quiet day.
    """
    if not all_quotes:
        return "no_quotes_returned"
    if coverage["verdict"] != "complete":
        return "incomplete_evaluation"
    return "no_vcp_candidates" if pre_filtered else "all_rejected_by_prefilter"


def _finish_empty_us_run(args, results, *explain_args) -> None:
    """Emit the reason line for an empty --universe-us result and exit with its code."""
    if not args.universe_us or results:
        return
    code = _emit_zero_result(explain_empty_us_result(*explain_args))
    if code:
        sys.exit(code)


# Historical scan window default (~5 years in trading days). Used by
# argparse `const=` so bare `--history` keeps the prior default behavior.
DEFAULT_HISTORY_DAYS = 1260


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="VCP Stock Screener - Minervini Volatility Contraction Pattern"
    )

    parser.add_argument(
        "--api-key", help="FMP API key (defaults to FMP_API_KEY environment variable)"
    )
    parser.add_argument(
        "--max-candidates",
        type=int,
        default=100,
        help="Max stocks for full VCP analysis after pre-filter (default: 100)",
    )
    parser.add_argument(
        "--top", type=int, default=20, help="Top results to include in report (default: 20)"
    )
    parser.add_argument("--output-dir", default="reports/", help="Output directory for reports")
    parser.add_argument(
        "--universe", nargs="+", help="Custom symbols to screen (overrides S&P 500)"
    )
    parser.add_argument(
        "--full-sp500",
        action="store_true",
        help="Screen all S&P 500 stocks (requires paid API tier, ~350 calls)",
    )
    parser.add_argument(
        "--universe-us",
        action="store_true",
        help=(
            "Screen US-listed common stocks and ADRs (NYSE, NASDAQ, AMEX; price > $10, "
            "volume > 200k) from the FMP company screener; analyzes every pre-filter pass "
            "(about 2,300 API calls, 10-15 minutes)"
        ),
    )
    parser.add_argument(
        "--mode",
        choices=["all", "prebreakout"],
        default="all",
        help="Output mode: 'all' shows everything, 'prebreakout' shows entry_ready only (default: all)",
    )
    parser.add_argument(
        "--max-above-pivot",
        type=float,
        default=3.0,
        help="Max %% above pivot for entry_ready (default: 3.0)",
    )
    parser.add_argument(
        "--max-risk", type=float, default=15.0, help="Max risk %% for entry_ready (default: 15.0)"
    )
    parser.add_argument(
        "--no-require-valid-vcp",
        action="store_true",
        help="Do not require valid_vcp=True for entry_ready",
    )
    parser.add_argument(
        "--min-atr-pct",
        type=float,
        default=1.0,
        help="Min avg daily range %% to exclude stale/acquired stocks (default: 1.0)",
    )
    parser.add_argument(
        "--ext-threshold",
        type=float,
        default=8.0,
        help="SMA50 distance %% where extended penalty starts (default: 8.0)",
    )
    parser.add_argument(
        "--min-contractions",
        type=int,
        default=2,
        help="Minimum contractions for valid VCP (default: 2)",
    )
    parser.add_argument(
        "--t1-depth-min",
        type=float,
        default=10.0,
        help="Minimum T1 depth %% (default: 10.0)",
    )
    parser.add_argument(
        "--breakout-volume-ratio",
        type=float,
        default=1.5,
        help="Breakout volume ratio vs 50d avg (default: 1.5)",
    )
    parser.add_argument(
        "--trend-min-score",
        type=float,
        default=85.0,
        help="Minimum trend template raw score for Phase 2 pass (default: 85.0)",
    )
    parser.add_argument(
        "--atr-multiplier",
        type=float,
        default=1.5,
        help="ATR multiplier for ZigZag swing detection (default: 1.5)",
    )
    parser.add_argument(
        "--contraction-ratio",
        type=float,
        default=0.70,
        help="Max ratio for successive contractions (default: 0.70)",
    )
    parser.add_argument(
        "--min-contraction-days",
        type=int,
        default=5,
        help="Minimum days per contraction (default: 5)",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=120,
        help="VCP pattern lookback window in days (default: 120)",
    )
    parser.add_argument(
        "--max-sma200-extension",
        type=float,
        default=50.0,
        help="Max %% above SMA200 before Overextended state (default: 50.0)",
    )
    parser.add_argument(
        "--wide-and-loose-threshold",
        type=float,
        default=15.0,
        help="Final contraction depth %% above which (with <10d duration) flags wide-and-loose (default: 15.0)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help=(
            "Minervini strict mode: only include stocks with valid_vcp=True AND "
            "execution_state in ('Pre-breakout', 'Breakout') AND dry-up ratio <= 0.70"
        ),
    )

    hist_group = parser.add_argument_group("Historical single-ticker mode")
    # --history accepts an optional integer: scan-window length in trading days.
    # Bare --history uses DEFAULT_HISTORY_DAYS (5 years). The total fetch is
    # this value plus lookback, outcome window, and a safety buffer (computed
    # internally in run_historical).
    hist_group.add_argument(
        "--history",
        nargs="?",
        type=int,
        const=DEFAULT_HISTORY_DAYS,
        default=None,
        metavar="DAYS",
        help=(
            f"Scan a single ticker's history for all VCPs. With a value, scans "
            f"NNN trading days back from the present; without a value, defaults "
            f"to {DEFAULT_HISTORY_DAYS} trading days (~5 years). Requires --ticker."
        ),
    )
    hist_group.add_argument(
        "--ticker",
        help="Ticker symbol for historical scan (e.g. FIX, TSLA)",
    )
    hist_group.add_argument(
        "--stride-days",
        type=int,
        default=5,
        help="Trading-day step for the as-of cursor (default 5)",
    )
    hist_group.add_argument(
        "--outcome-days",
        type=int,
        default=60,
        help="Forward window for outcome evaluation (default 60)",
    )

    parser.add_argument(
        "--observations-dir", help="Write a separate local all-member JSON for this screen"
    )
    args = parser.parse_args()
    if args.observations_dir and args.history is not None:
        parser.error("--observations-dir requires a current screen, not --history")

    if args.universe and args.universe_us:
        parser.error("--universe and --universe-us cannot be combined")
    if args.max_candidates < 1:
        parser.error("--max-candidates must be positive")

    # Lower bound is 2 by design: VCP requires successive contractions, and
    # contraction_ratio scoring needs at least 2 to compute ratios.
    if not (2 <= args.min_contractions <= 4):
        parser.error("--min-contractions must be 2-4")
    if not (1.0 <= args.t1_depth_min <= 50.0):
        parser.error("--t1-depth-min must be 1.0-50.0")
    if not (0.5 <= args.breakout_volume_ratio <= 10.0):
        parser.error("--breakout-volume-ratio must be 0.5-10.0")
    if not (0 <= args.trend_min_score <= 100):
        parser.error("--trend-min-score must be 0-100")
    if not (0.5 <= args.atr_multiplier <= 5.0):
        parser.error("--atr-multiplier must be 0.5-5.0")
    if not (0.1 <= args.contraction_ratio <= 1.0):
        parser.error("--contraction-ratio must be 0.1-1.0")
    if not (1 <= args.min_contraction_days <= 30):
        parser.error("--min-contraction-days must be 1-30")
    if not (30 <= args.lookback_days <= 365):
        parser.error("--lookback-days must be 30-365")
    if args.history is not None:
        if not args.ticker:
            parser.error("--history requires --ticker SYM")
        if not (100 <= args.history <= 5040):
            parser.error(
                "--history must be 100-5040 trading days (approximately 5 months to 20 years)"
            )
        if not (1 <= args.stride_days <= 60):
            parser.error("--stride-days must be 1-60")
        if not (5 <= args.outcome_days <= 252):
            parser.error("--outcome-days must be 5-252")

    return args


def passes_trend_filter(tt_result: dict, trend_min_score: float = 85.0) -> bool:
    """Check if a stock passes Phase 2 trend template filter.

    Uses raw_score (before extended penalty) so that the CLI --trend-min-score
    flag can override the calculator's hardcoded 85-point gate.
    """
    return tt_result.get("raw_score", 0) >= trend_min_score


YOUNG_STOCK_MAX_BARS = 200  # fewer bars than this cannot compute the 200-day MA
YOUNG_STOCK_MIN_BARS = 30  # the setup-candidate calculator needs 30 bars
YOUNG_STOCK_MAX_BELOW_HIGH = 25.0  # % below the all-time (since-listing) high


def young_stock_trend_ok(historical: list[dict]) -> bool:
    """Trend stand-in for recent listings that cannot pass the 200-day Trend Template.

    Minervini buys the first base after an IPO as it nears all-time highs (primary base,
    3+ weeks, correction of no more than 25-35%). A young stock qualifies when it has
    30-199 bars and the latest close is within 25% of its high since listing.
    """
    n = len(historical or [])
    if n < YOUNG_STOCK_MIN_BARS or n >= YOUNG_STOCK_MAX_BARS:
        return False
    try:
        top = max(float(b["high"]) for b in historical)
        close = float(historical[0]["close"])
    except (KeyError, TypeError, ValueError):
        return False
    return top > 0 and (1 - close / top) * 100 <= YOUNG_STOCK_MAX_BELOW_HIGH


def pre_filter_stock(quote: dict, skip_low_check: bool = False) -> tuple:
    """
    Cheap pre-filter using quote data only.

    Criteria:
    - Price > $10
    - At least 20% above 52-week low (skipped when ``skip_low_check``; the screener uses
      that only for stocks it then confirms are recent listings)
    - Within 30% of 52-week high
    - Average volume > 200,000

    Returns:
        (passed: bool, stage2_likelihood_score: float)
    """
    price = quote.get("price", 0)
    year_high = quote.get("yearHigh", 0)
    year_low = quote.get("yearLow", 0)
    # FMP's /stable quote dropped the v3-only `avgVolume` field, so fall back to
    # the session `volume` as a liquidity floor; without this the < 200k check
    # rejects 100% of the universe. (v3 `avgVolume` still wins when present.)
    avg_volume = _quote_volume(quote)

    if price <= 10:
        return False, 0
    if avg_volume < 200000:
        return False, 0

    # Check distance from 52w low
    if year_low <= 0:
        return False, 0
    pct_above_low = (price - year_low) / year_low
    if pct_above_low < 0.20 and not skip_low_check:
        return False, 0

    # Check distance from 52w high
    if year_high <= 0:
        return False, 0
    pct_below_high = (year_high - price) / year_high
    if pct_below_high > 0.30:
        return False, 0

    # Stage 2 likelihood score (higher = more likely in uptrend)
    # Combines proximity to high and distance from low
    # Cap pct_above_low at 1.0 to normalize score to 0-100 range
    capped_above_low = min(pct_above_low, 1.0)
    score = capped_above_low * 50 + (1 - pct_below_high) * 50

    return True, score


def analyze_stock(
    symbol: str,
    historical: list[dict],
    quote: dict,
    sp500_history: list[dict],
    sector: str = "Unknown",
    company_name: str = "",
    ext_threshold: float = 8.0,
    min_contractions: int = 2,
    t1_depth_min: float = 10.0,
    contraction_ratio: float = 0.70,
    atr_multiplier: float = 1.5,
    min_contraction_days: int = 5,
    lookback_days: int = 120,
    breakout_volume_ratio: float = 1.5,
    max_sma200_extension: float = 50.0,
    wide_and_loose_threshold: float = 15.0,
    as_of_offset: int = 0,
    price_bar_gap_exclusions: Optional[list] = None,
) -> Optional[dict]:
    """
    Full VCP analysis for a single stock (Phase 3).
    No additional API calls needed - uses pre-fetched data.

    Args:
        as_of_offset: Index into ``historical`` (most-recent-first) that the
            analysis should treat as "today". Default 0 = analyze right edge,
            matching cross-sectional screening. Positive values shift the
            as-of cursor into the past for historical/walk-forward analysis;
            the caller is responsible for synthesizing ``quote`` (price /
            yearHigh / yearLow) from the OHLCV slice at that offset.
            ``sp500_history`` is sliced identically so RS comparisons stay
            aligned. Bars more recent than ``historical[as_of_offset]`` are
            ignored.
    """
    # Historical mode: shift the as-of cursor by slicing both arrays so
    # historical[as_of_offset] becomes index 0 for every downstream calculator.
    if as_of_offset > 0:
        historical = historical[as_of_offset:]
        if sp500_history:
            sp500_history = sp500_history[as_of_offset:]

    # Validate pattern observations before RS/TT can consume invalid closes.
    vcp_result = calculate_vcp_pattern(
        historical,
        lookback_days=lookback_days,
        atr_multiplier=atr_multiplier,
        min_contraction_days=min_contraction_days,
        min_contractions=min_contractions,
        t1_depth_min=t1_depth_min,
        contraction_ratio=contraction_ratio,
        wide_and_loose_threshold=wide_and_loose_threshold,
    )

    if vcp_result.get("data_available") is False:
        _record_price_gap(symbol, vcp_result, price_bar_gap_exclusions)
        return None

    price = quote.get("price", 0)
    market_cap = usable_market_cap(quote.get("marketCap", 0))

    # 1. Relative Strength (needed for Trend Template criterion 7)
    rs_result = calculate_relative_strength(historical, sp500_history)
    if rs_result.get("data_available") is False:
        _record_price_gap(symbol, rs_result, price_bar_gap_exclusions)
        return None
    rs_rank = rs_result.get("rs_rank_estimate", 0)

    # 2. Trend Template
    tt_result = calculate_trend_template(
        historical,
        quote,
        rs_rank=rs_rank,
        ext_threshold=ext_threshold,
        max_sma200_extension=max_sma200_extension,
    )
    if tt_result.get("data_available") is False:
        _record_price_gap(symbol, tt_result, price_bar_gap_exclusions)
        return None

    # 4. Volume Pattern
    # Slice to the same lookback window the VCP calculator used. Contraction
    # high_idx/low_idx are chronological indices over historical[:lookback_days];
    # _zone_volume_analysis maps them back via n - 1 - chrono_idx, so n must
    # equal that slice length or the reverse mapping reads the wrong bars.
    pivot_price = vcp_result.get("pivot_price")
    historical_lookback = historical[:lookback_days]
    vol_result = calculate_volume_pattern(
        historical_lookback,
        pivot_price=pivot_price,
        contractions=vcp_result.get("contractions"),
        breakout_volume_ratio=breakout_volume_ratio,
    )
    if vol_result.get("data_available") is False:
        _record_price_gap(symbol, vol_result, price_bar_gap_exclusions)
        return None

    # 5. Pivot Proximity
    last_low = None
    contractions = vcp_result.get("contractions", [])
    if contractions:
        last_low = contractions[-1].get("low_price")

    piv_result = calculate_pivot_proximity(
        current_price=price,
        pivot_price=pivot_price,
        last_contraction_low=last_low,
        breakout_volume=vol_result.get("breakout_volume_detected", False),
    )

    # 6. Execution State — separates "strong pattern" from "buyable now"
    sma200_tt = tt_result.get("sma200")
    sma200_distance_pct: Optional[float] = None
    if sma200_tt and sma200_tt > 0:
        sma200_distance_pct = (price - sma200_tt) / sma200_tt * 100

    exec_state_result = compute_execution_state(
        distance_from_pivot_pct=piv_result.get("distance_from_pivot_pct"),
        price=price,
        sma50=tt_result.get("sma50"),
        sma200=sma200_tt,
        sma200_distance_pct=sma200_distance_pct,
        last_contraction_low=last_low,
        breakout_volume=vol_result.get("breakout_volume_detected", False),
        max_sma200_extension=max_sma200_extension,
    )
    validation = vcp_result.get("validation") or {}
    if validation.get("tail_invalidated"):
        # A recovered quote cannot restore a base whose low broke after it formed.
        if exec_state_result["state"] != "Invalid":
            exec_state_result["state"] = "Damaged"
        exec_state_result["reasons"].extend(validation["issues"])
    execution_state = exec_state_result["state"]

    # 7. Pattern Classifier
    valid_vcp = vcp_result.get("valid_vcp", False)
    wide_and_loose = vcp_result.get("wide_and_loose", False)
    final_depth = contractions[-1].get("depth_pct") if contractions else None

    pattern_type = classify_pattern(
        valid_vcp=valid_vcp,
        num_contractions=vcp_result.get("num_contractions", 0),
        final_contraction_depth=final_depth,
        execution_state=execution_state,
        dry_up_ratio=vol_result.get("dry_up_ratio"),
        wide_and_loose=wide_and_loose,
    )

    # 8. Composite Score (with State Caps)
    composite = calculate_composite_score(
        trend_score=tt_result.get("score", 0),
        contraction_score=vcp_result.get("score", 0),
        volume_score=vol_result.get("score", 0),
        pivot_score=piv_result.get("score", 0),
        rs_score=rs_result.get("score", 0),
        valid_vcp=valid_vcp,
        execution_state=execution_state,
        pattern_type=pattern_type,
        wide_and_loose=wide_and_loose,
        sma200_extension_pct=sma200_distance_pct,
    )

    # 9. Broader setup-candidate tier (VCP variant or cup/cheat at its pivot). Additive:
    # it does not change valid_vcp, the composite score or the execution state.
    setup_candidate = calculate_setup_candidate(historical)
    setup_candidate["young_stock"] = len(historical) < YOUNG_STOCK_MAX_BARS
    # Rank fields are filled across the day's universe by rank_setup_candidates (main);
    # a single-stock analysis has no universe to rank against.
    setup_candidate.update({field: None for field in RANK_FIELDS})

    # 10. Breakouts today (additive): early-entry pause break and setup-pivot breakout,
    # both judged against levels known the day before.
    early_entry = calculate_early_entry(historical)
    breakout_today = calculate_breakout_today(historical)

    return {
        "symbol": symbol,
        "company_name": company_name,
        "sector": sector,
        "price": price,
        "market_cap": market_cap,
        "composite_score": composite["composite_score"],
        "quality_rating": composite.get("quality_rating", composite["rating"]),
        "rating": composite["rating"],
        "rating_description": composite["rating_description"],
        "guidance": composite["guidance"],
        "valid_vcp": valid_vcp,
        "execution_state": execution_state,
        "execution_state_reasons": exec_state_result.get("reasons", []),
        "pattern_type": pattern_type,
        "wide_and_loose": wide_and_loose,
        "state_cap_applied": composite.get("state_cap_applied", False),
        "cap_reason": composite.get("cap_reason"),
        "sma200_distance_pct": round(sma200_distance_pct, 1)
        if sma200_distance_pct is not None
        else None,
        "distance_from_pivot_pct": piv_result.get("distance_from_pivot_pct"),
        "weakest_component": composite["weakest_component"],
        "weakest_score": composite["weakest_score"],
        "strongest_component": composite["strongest_component"],
        "strongest_score": composite["strongest_score"],
        "trend_template": tt_result,
        "vcp_pattern": vcp_result,
        "volume_pattern": vol_result,
        "pivot_proximity": piv_result,
        "relative_strength": rs_result,
        "setup_candidate": setup_candidate,
        "early_entry": early_entry,
        "breakout_today": breakout_today,
    }


def _quote_volume(quote):
    volume_field = "avgVolume" if quote.get("avgVolume") else "volume"
    label = f"quote ({_provider_text(quote.get('date'), 'date unavailable')})"
    gaps = find_bar_gaps(
        [{**quote, "label": label}],
        [volume_field],
        zero_ok=[volume_field],
        order="newest_first",
        date_key="label",
    )
    if gaps["bad_bars"]:
        gaps["source"] = "quote"
        raise VCPPriceDataError(gaps)
    return read_price(quote, volume_field, allow_zero=True)


def _record_price_gap(symbol, component, exclusions):
    gaps = component.get("data_gaps")
    reason = str(VCPPriceDataError(gaps)) if gaps else component["error"]
    print(f"{symbol}: {reason}", file=sys.stderr)
    if exclusions is not None:
        exclusions.append({"symbol": symbol, "reason": reason, "data_gaps": gaps})


def is_stale_price(
    historical: list[dict],
    lookback: int = 10,
    threshold: float = 1.0,
) -> bool:
    """Detect acquired/pinned stocks with abnormally flat price action.

    Args:
        historical: Price data (most-recent-first)
        lookback: Number of recent days to check
        threshold: Max average daily range % to be considered stale

    Returns:
        True if the stock's price action is stale (likely acquired/pinned)
    """
    if len(historical) < lookback:
        return False

    recent = historical[:lookback]
    gaps = find_bar_gaps(recent, ["high", "low", "close"], order="newest_first")
    if gaps["bad_bars"]:
        raise VCPPriceDataError(gaps)
    ranges = []
    for bar in recent:
        high = read_price(bar, "high")
        low = read_price(bar, "low")
        close = read_price(bar, "close")
        ranges.append((high - low) / close * 100)

    if not ranges:
        return False

    avg_range_pct = sum(ranges) / len(ranges)
    return avg_range_pct < threshold


def compute_entry_ready(
    result: dict,
    max_above_pivot: float = 3.0,
    max_risk: float = 15.0,
    require_valid_vcp: bool = True,
) -> bool:
    """Determine if a stock is entry-ready based on configurable thresholds.

    Args:
        result: Analysis result dict from analyze_stock()
        max_above_pivot: Max % above pivot for entry readiness
        max_risk: Max risk % for entry readiness
        require_valid_vcp: Whether valid_vcp=True is required
    """
    # State-based immediate rejection
    state = result.get("execution_state")
    if state in ("Invalid", "Damaged", "Overextended", "Extended", "Early-post-breakout"):
        return False

    valid_vcp = result.get("valid_vcp", False)
    distance = result.get("distance_from_pivot_pct")
    dry_up_ratio = result.get("volume_pattern", {}).get("dry_up_ratio")
    risk_pct = result.get("pivot_proximity", {}).get("risk_pct")

    if require_valid_vcp and not valid_vcp:
        return False
    if distance is None:
        return False
    if not (-8.0 <= distance <= max_above_pivot):
        return False
    if dry_up_ratio is None or dry_up_ratio > 1.0:
        return False
    # Reject if price is below stop level (risk_pct == 0 means price < stop)
    trade_status = result.get("pivot_proximity", {}).get("trade_status")
    if trade_status == "BELOW STOP LEVEL":
        return False
    if risk_pct is None or risk_pct <= 0 or risk_pct > max_risk:
        return False
    return True


def run_historical(args, client) -> None:
    """Historical single-ticker scan: fetch long history, walk the as-of
    cursor, attach forward outcomes, write reports. Exits via return."""
    from historical_report import (
        generate_historical_json_report,
        generate_historical_markdown_report,
    )
    from historical_scanner import sanitize_ticker, scan_history

    try:
        ticker = sanitize_ticker(args.ticker)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    # Required bars = scan window (args.history) + lookback at the oldest
    # offset + outcome window. A 60-bar buffer protects against FMP returning
    # fewer bars than requested due to holidays/halts/recent listings.
    scan_days = args.history
    required_days = scan_days + args.lookback_days + args.outcome_days
    fetch_days = required_days + 60
    print()
    print(f"Historical VCP Scan — {ticker}")
    print("-" * 70)
    print(
        f"  Fetching {fetch_days}-day history for {ticker} and SPY...",
        end=" ",
        flush=True,
    )
    ticker_data = client.get_historical_prices(ticker, days=fetch_days)
    spy_data = client.get_historical_prices("SPY", days=fetch_days)
    historical = ticker_data.get("historical", []) if ticker_data else []
    sp500_history = spy_data.get("historical", []) if spy_data else []
    if not historical:
        print("FAILED")
        print(f"ERROR: No historical data returned for {ticker}", file=sys.stderr)
        sys.exit(1)
    print(f"OK ({len(historical)} ticker bars, {len(sp500_history)} SPY bars)")
    if len(historical) < required_days:
        print(
            f"  WARN: requested ~{required_days} bars but FMP returned "
            f"{len(historical)}; oldest part of the scan window will be truncated."
        )

    # The analyser pairs both series by index, so equal positions must be equal dates.
    min_rows = max(args.lookback_days + 30, 63)  # scanner minimum; RS needs 63 closes
    for name, rows in ((ticker, historical), ("SPY", sp500_history)):
        problem = history_problem(rows, check_values=False, min_rows=min_rows)
        if problem:
            print(f"ERROR: Unusable price history for {name}: {problem}", file=sys.stderr)
            sys.exit(1)
    fetched = len(historical)
    try:
        historical, sp500_history = align_with_benchmark(
            historical, sp500_history, min_rows=min_rows
        )
    except ValueError as exc:
        print(f"ERROR: Cannot compare {ticker} with SPY: {exc}", file=sys.stderr)
        sys.exit(1)
    if len(historical) < fetched:
        print(
            f"  WARN: dropped {fetched - len(historical)} {ticker} bars outside the SPY history",
            file=sys.stderr,
        )

    print(
        f"  Sweeping history (stride={args.stride_days}d, "
        f"lookback={args.lookback_days}d, outcome={args.outcome_days}d)..."
    )
    analyzer_kwargs = {
        "ext_threshold": args.ext_threshold,
        "min_contractions": args.min_contractions,
        "t1_depth_min": args.t1_depth_min,
        "contraction_ratio": args.contraction_ratio,
        "atr_multiplier": args.atr_multiplier,
        "min_contraction_days": args.min_contraction_days,
        "breakout_volume_ratio": args.breakout_volume_ratio,
        "max_sma200_extension": args.max_sma200_extension,
        "wide_and_loose_threshold": args.wide_and_loose_threshold,
    }
    try:
        detections = scan_history(
            ticker,
            historical,
            sp500_history,
            stride_days=args.stride_days,
            outcome_days=args.outcome_days,
            lookback_days=args.lookback_days,
            analyzer_kwargs=analyzer_kwargs,
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"  Found {len(detections)} unique VCP detections")
    print()

    os.makedirs(args.output_dir, exist_ok=True)
    # Use the same YYYY-MM-DD_HHMMSS pattern as the cross-sectional report so
    # repeated same-day runs don't overwrite previous output.
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_file = os.path.join(args.output_dir, f"vcp_history_{ticker}_{timestamp}.json")
    md_file = os.path.join(args.output_dir, f"vcp_history_{ticker}_{timestamp}.md")
    history_range = ""
    if historical:
        history_range = f"{historical[-1].get('date', '?')} to {historical[0].get('date', '?')}"
    metadata = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "symbol": ticker,
        "scan_days": scan_days,
        "stride_days": args.stride_days,
        "lookback_days": args.lookback_days,
        "outcome_days": args.outcome_days,
        "bars_fetched": fetched,
        "bars_scanned": len(historical),
        "history_range": history_range,
        "tuning_params": analyzer_kwargs,
        "api_stats": client.get_api_stats(),
    }
    generate_historical_json_report(ticker, detections, metadata, json_file)
    generate_historical_markdown_report(ticker, detections, metadata, md_file)

    print()
    print("=" * 70)
    print(f"Historical VCP scan complete — {ticker}")
    print("=" * 70)
    print(f"  Detections: {len(detections)}")
    print(f"  JSON Report:     {json_file}")
    print(f"  Markdown Report: {md_file}")
    print()


def _filter_report_candidates(results, args):
    # Apply prebreakout filter if requested
    if args.mode == "prebreakout":
        total_before = len(results)
        results = [r for r in results if r.get("entry_ready", False)]
        print(f"  Pre-breakout filter: {total_before} -> {len(results)} candidates")
        print()

    # Apply strict mode filter if requested
    if args.strict:
        total_before = len(results)
        results = [r for r in results if is_strict_vcp(r)]
        print(f"  Strict mode filter: {total_before} -> {len(results)} candidates")
        print()

    return results


def _write_optional_observations(args, outcomes, rejected, analyses, results, sessions, metadata):
    directory = getattr(args, "observations_dir", None)
    if not directory:
        return
    from vcp_observations import export_observations

    try:
        export_observations(
            directory, outcomes, rejected, analyses, results, sessions, metadata, args
        )
    except OSError as exc:
        print(f"Warning: could not write observations to {directory!r}: {exc}", file=sys.stderr)


@capture
def main():
    args = parse_arguments()

    if not (0 < args.ext_threshold < 50):
        print("ERROR: --ext-threshold must be between 0 and 50 (exclusive)", file=sys.stderr)
        sys.exit(1)

    print("=" * 70)
    print("VCP Stock Screener")
    print("Mark Minervini's Volatility Contraction Pattern")
    print("=" * 70)
    print()

    # Initialize FMP client
    try:
        client = FMPClient(api_key=args.api_key)
        print("FMP API client initialized")
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    # ------------------------------------------------------------------------
    # Historical single-ticker mode dispatch — completes via early return.
    # ------------------------------------------------------------------------
    if args.history is not None:
        run_historical(args, client)
        return

    # ========================================================================
    # Phase 1: Pre-Filter (API-efficient)
    # ========================================================================
    print()
    print("Phase 1: Pre-Filter")
    print("-" * 70)

    # Determine universe
    unusable_rows = []  # universe rows that cannot be requested; counted in coverage
    if args.universe:
        symbols = args.universe
        universe_desc = f"Custom ({len(symbols)} stocks)"
        print(f"  Using custom universe: {len(symbols)} stocks")
    elif args.universe_us:
        print("  Fetching US-listed universe...", end=" ", flush=True)
        rows = fetch_us_universe(client)
        constituents = select_us_universe(rows) if rows is not None else None
        if not constituents:
            print("FAILED")
            print(
                "ERROR: Unable to fetch the US-listed universe from the FMP company-screener "
                "endpoint. Your FMP plan may not include it; use --full-sp500 or --universe.",
                file=sys.stderr,
            )
            sys.exit(_emit_zero_result(explain_empty_universe(rows)))
        unusable_rows = unusable_us_rows(rows)
        symbols = [c["symbol"] for c in constituents]
        print(f"OK ({len(symbols)} stocks)")
    else:
        print("  Fetching S&P 500 constituents...", end=" ", flush=True)
        constituents, unusable_rows = _split_constituents(client.get_sp500_constituents())
        if not constituents:
            print("FAILED")
            print("ERROR: Unable to fetch S&P 500 constituents", file=sys.stderr)
            sys.exit(1)
        symbols = [c["symbol"] for c in constituents]
        universe_desc = f"S&P 500 ({len(symbols)} stocks)"
        print(f"OK ({len(symbols)} stocks)")

    # Coverage counts unique requested symbols, not repeated input rows.
    symbols = [sym.strip().upper() for sym in symbols]
    symbols = list(dict.fromkeys(symbols + unusable_rows))
    universe_label = "Custom" if args.universe else "US listed" if args.universe_us else "S&P 500"
    universe_desc = f"{universe_label} ({len(symbols)} stocks)"
    rejected = {}
    outcomes, requested = _initial_outcomes(symbols, unusable_rows)
    price_bar_gap_exclusions = []

    # Build sector/name lookup
    sector_map = {}
    name_map = {}
    if not args.universe and constituents:
        for c in constituents:
            sym = c["symbol"].strip().upper()
            sector_map[sym] = _provider_text(c.get("sector"), "Unknown")
            name_map[sym] = _provider_text(c.get("name"), sym)

    # Batch fetch quotes
    print("  Fetching quotes...", end=" ", flush=True)
    all_quotes = client.get_batch_quotes(requested)
    print(f"OK ({len(all_quotes)} quotes)")

    # Apply pre-filter
    print("  Applying pre-filter...", end=" ", flush=True)
    pre_filtered = []
    young_only = set()  # passed the pre-filter only by skipping the 52-week-low rule
    for sym in requested:
        quote = all_quotes.get(sym)
        if not isinstance(quote, dict) or not quote:
            outcomes[sym] = failure_reason(client, "quote", sym)
            continue
        try:
            _quote_volume(quote)
        except VCPPriceDataError as exc:
            _record_price_gap(sym, {"data_gaps": exc.data_gaps}, price_bar_gap_exclusions)
            outcomes[sym] = "price_bar_gap"
            continue
        problem = quote_problem(quote)
        if problem:
            outcomes[sym] = problem
            continue
        passed, likelihood = pre_filter_stock(quote)
        if not passed:
            # A recent listing's 52-week low is its post-IPO low, so the 20%-above-low rule
            # rejects first bases (GBOX, TSP in 2021). Hold such stocks back; after their
            # history is fetched they continue only if they are recent listings.
            passed, likelihood = pre_filter_stock(quote, skip_low_check=True)
            if passed:
                young_only.add(sym)
        if passed:
            pre_filtered.append((sym, likelihood, quote))
            outcomes[sym] = "candidate_limit"
        else:
            rejected[sym] = "prefilter"
            outcomes[sym] = None

    # Sort by Stage 2 likelihood, take top candidates
    # stocks held back only for the recent-listing check rank behind every regular candidate,
    # so they never take a --max-candidates slot from an established stock
    pre_filtered.sort(key=lambda x: (x[0] in young_only, -x[1]))
    max_candidates = (
        len(pre_filtered) if args.full_sp500 or args.universe_us else args.max_candidates
    )
    candidates = pre_filtered[:max_candidates]

    print(f"{len(pre_filtered)} passed, taking top {len(candidates)}")
    print()

    # ========================================================================
    # Phase 2: Trend Template Filter
    # ========================================================================
    print("Phase 2: Trend Template Filter")
    print("-" * 70)

    # Fetch SPY historical for RS calculation
    print("  Fetching SPY 260-day history...", end=" ", flush=True)
    spy_data = client.get_historical_prices("SPY", days=260) if candidates else None
    sp500_history = spy_data.get("historical", []) if spy_data else []
    benchmark_problem = history_problem(sp500_history, benchmark=True, check_values=False)
    if not benchmark_problem:
        print(f"OK ({len(sp500_history)} days)")
    else:
        print("SPY comparison unavailable; affected candidates cannot be evaluated")

    # Fetch historical data for candidates
    candidate_symbols = [c[0] for c in candidates]
    print(f"  Fetching 260-day histories for {len(candidate_symbols)} candidates...")

    candidate_histories = {}
    sessions = {}
    for i, sym in enumerate(candidate_symbols):
        if (i + 1) % 20 == 0 or i == len(candidate_symbols) - 1:
            print(f"    Progress: {i + 1}/{len(candidate_symbols)}", flush=True)
        data = client.get_historical_prices(sym, days=260)
        hist = data.get("historical", []) if isinstance(data, dict) else []
        problem, reason = _history_outcome(client, sym, hist, benchmark_problem, sp500_history)
        # A validated symbol session is known even when SPY cannot support scoring.
        if not problem:
            sessions[sym] = hist[0]["date"]
        if _listing_age_ruled_out(sym, hist, young_only):
            # held back for the recent-listing check, but its history length rules it out:
            # the same completed pre-filter rejection as before, whatever the benchmark state
            rejected[sym] = "listing_age"
            outcomes[sym] = None
            continue
        if reason is not None:
            outcomes[sym] = reason
        else:
            candidate_histories[sym] = hist

    # Apply Trend Template filter
    print("  Applying 7-point Trend Template...", end=" ", flush=True)
    trend_passed = []

    for sym, _likelihood, quote in candidates:
        hist = candidate_histories.get(sym, [])
        young = bool(hist) and YOUNG_STOCK_MIN_BARS <= len(hist) < YOUNG_STOCK_MAX_BARS
        if not hist or len(hist) < YOUNG_STOCK_MIN_BARS:
            continue

        pattern_gaps = find_vcp_price_gaps(hist, args.lookback_days)
        volume_gaps = find_bar_gaps(
            hist[: min(50, args.lookback_days)],
            ["volume"],
            zero_ok=["volume"],
            order="newest_first",
        )
        gaps = pattern_gaps if pattern_gaps["bad_bars"] else volume_gaps
        if gaps["bad_bars"]:
            _record_price_gap(sym, {"data_gaps": gaps}, price_bar_gap_exclusions)
            outcomes[sym] = "price_bar_gap"
            continue

        # Recent listings (30-199 bars) cannot pass the 200-day Trend Template; they enter
        # Phase 3 only through the young-stock rule (near the since-listing high).
        if young:
            # the young-stock gate consumes every high and the latest close
            gate_gaps = find_bar_gaps(hist, ["high"], order="newest_first")
            if not gate_gaps["bad_bars"]:
                gate_gaps = find_bar_gaps(hist[:1], ["close"], order="newest_first")
            if gate_gaps["bad_bars"]:
                _record_price_gap(sym, {"data_gaps": gate_gaps}, price_bar_gap_exclusions)
                outcomes[sym] = "price_bar_gap"
                continue
            outcomes[sym] = None  # a completed filter decision either way
            rejected[sym] = "young_trend"
            if young_stock_trend_ok(hist):
                trend_passed.append((sym, quote))
            continue

        # Quick RS calculation for criterion 7
        rs_result = calculate_relative_strength(hist, sp500_history)
        if rs_result.get("data_available") is False:
            _record_price_gap(sym, rs_result, price_bar_gap_exclusions)
            outcomes[sym] = "price_bar_gap"
            continue
        rs_rank = rs_result.get("rs_rank_estimate", 0)

        tt_result = calculate_trend_template(
            hist, quote, rs_rank=rs_rank, ext_threshold=args.ext_threshold
        )
        if tt_result.get("data_available") is False:
            _record_price_gap(sym, tt_result, price_bar_gap_exclusions)
            outcomes[sym] = "price_bar_gap"
            continue
        if rs_result.get("error") or tt_result.get("error"):
            outcomes[sym] = "analysis_failed"
            continue
        outcomes[sym] = None
        rejected[sym] = "trend_template"
        if passes_trend_filter(tt_result, args.trend_min_score):
            trend_passed.append((sym, quote))

    print(f"{len(trend_passed)} passed")
    print()

    # ========================================================================
    # Phase 3: VCP Detection & Scoring
    # ========================================================================
    print("Phase 3: VCP Detection & Scoring")
    print("-" * 70)

    results = []
    for sym, quote in trend_passed:
        hist = candidate_histories.get(sym, [])
        sector = sector_map.get(sym, "Unknown")
        name = name_map.get(sym, sym)

        # For custom universe, try to get name from quote
        if not name or name == sym:
            name = _provider_text(quote.get("name"), sym)
        if not sector or sector == "Unknown":
            sector = _provider_text(quote.get("sector"), "Unknown")

        # Skip stale/acquired stocks
        try:
            stale = is_stale_price(hist, threshold=args.min_atr_pct)
        except VCPPriceDataError as exc:
            _record_price_gap(sym, {"data_gaps": exc.data_gaps}, price_bar_gap_exclusions)
            outcomes[sym] = "price_bar_gap"
            continue
        if stale:
            rejected[sym] = "stale_price"
            print(f"  Skipping {sym} (stale price - likely acquired/pinned)")
            continue

        print(f"  Analyzing {sym}...", end=" ", flush=True)
        analysis = analyze_stock(
            sym,
            hist,
            quote,
            sp500_history,
            sector,
            name,
            ext_threshold=args.ext_threshold,
            min_contractions=args.min_contractions,
            t1_depth_min=args.t1_depth_min,
            contraction_ratio=args.contraction_ratio,
            atr_multiplier=args.atr_multiplier,
            min_contraction_days=args.min_contraction_days,
            lookback_days=args.lookback_days,
            breakout_volume_ratio=args.breakout_volume_ratio,
            max_sma200_extension=args.max_sma200_extension,
            wide_and_loose_threshold=args.wide_and_loose_threshold,
            price_bar_gap_exclusions=price_bar_gap_exclusions,
        )

        if analysis:
            score = analysis["composite_score"]
            print(f"Score: {score:.1f} ({analysis['rating']})")
            results.append(analysis)
        else:
            outcomes[sym] = (
                "price_bar_gap"
                if price_bar_gap_exclusions and price_bar_gap_exclusions[-1]["symbol"] == sym
                else "analysis_failed"
            )
            print("FAILED")

    print()

    # Re-rank RS across the universe for percentile-based scoring
    # Only stocks with a full screening history (253 sessions, the population evaluated
    # before short histories were admitted) form the percentile population, so admitting
    # recent listings cannot change the RS or composite score of any established stock.
    if results:
        rs_map = {
            r["symbol"]: r["relative_strength"]
            for r in results
            if len(candidate_histories.get(r["symbol"], [])) >= MIN_SCREEN_HISTORY
        }
        ranked_rs = rank_relative_strength_universe(rs_map) if rs_map else {}
        for r in results:
            if r["symbol"] not in ranked_rs:
                continue
            r["relative_strength"] = ranked_rs[r["symbol"]]
            # Recalculate composite score with updated RS (preserving state caps)
            composite = calculate_composite_score(
                trend_score=r["trend_template"].get("score", 0),
                contraction_score=r["vcp_pattern"].get("score", 0),
                volume_score=r["volume_pattern"].get("score", 0),
                pivot_score=r["pivot_proximity"].get("score", 0),
                rs_score=r["relative_strength"].get("score", 0),
                valid_vcp=r.get("valid_vcp", False),
                execution_state=r.get("execution_state"),
                pattern_type=r.get("pattern_type"),
                wide_and_loose=r.get("wide_and_loose", False),
                sma200_extension_pct=r.get("sma200_extension_pct"),
            )
            r["composite_score"] = composite["composite_score"]
            r["quality_rating"] = composite.get("quality_rating", composite["rating"])
            r["rating"] = composite["rating"]
            r["rating_description"] = composite["rating_description"]
            r["guidance"] = composite["guidance"]
            r["weakest_component"] = composite["weakest_component"]
            r["weakest_score"] = composite["weakest_score"]
            r["strongest_component"] = composite["strongest_component"]
            r["strongest_score"] = composite["strongest_score"]
            r["state_cap_applied"] = composite.get("state_cap_applied", False)
            r["cap_reason"] = composite.get("cap_reason")

    # Order the setup-candidate tier (additive; no existing field changes)
    rank_setup_candidates(results, candidate_histories, sp500_history)

    # Compute entry_ready using CLI thresholds
    require_vcp = not args.no_require_valid_vcp
    for r in results:
        r["entry_ready"] = compute_entry_ready(
            r,
            max_above_pivot=args.max_above_pivot,
            max_risk=args.max_risk,
            require_valid_vcp=require_vcp,
        )

    # Sort by composite score
    results.sort(key=lambda x: x["composite_score"], reverse=True)

    analyses = results  # mode/strict rebind results; keep every scored member
    results = _filter_report_candidates(results, args)

    # ========================================================================
    # Generate Reports
    # ========================================================================
    print("Generating Reports")
    print("-" * 70)

    os.makedirs(args.output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_file = os.path.join(args.output_dir, f"vcp_screener_{timestamp}.json")
    md_file = os.path.join(args.output_dir, f"vcp_screener_{timestamp}.md")

    api_stats = client.get_api_stats()

    metadata = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "universe_description": universe_desc,
        "max_candidates": max_candidates,
        "ext_threshold": args.ext_threshold,
        "tuning_params": {
            "min_contractions": args.min_contractions,
            "t1_depth_min": args.t1_depth_min,
            "breakout_volume_ratio": args.breakout_volume_ratio,
            "trend_min_score": args.trend_min_score,
            "atr_multiplier": args.atr_multiplier,
            "contraction_ratio": args.contraction_ratio,
            "min_contraction_days": args.min_contraction_days,
            "lookback_days": args.lookback_days,
            "max_sma200_extension": args.max_sma200_extension,
            "wide_and_loose_threshold": args.wide_and_loose_threshold,
            "strict": args.strict,
        },
        "funnel": {
            "universe": len(symbols),
            "pre_filter_passed": len(pre_filtered),
            "trend_template_passed": len(trend_passed),
            "vcp_candidates": len(results),
        },
        "api_stats": api_stats,
    }

    top_results = results[: args.top]
    if price_bar_gap_exclusions:
        metadata["price_bar_gap_exclusions"] = price_bar_gap_exclusions
    coverage = build_evaluation_coverage(outcomes)
    generate_json_report(
        top_results, metadata, json_file, all_results=results, evaluation_coverage=coverage
    )
    generate_markdown_report(
        top_results, metadata, md_file, all_results=results, evaluation_coverage=coverage
    )
    _write_optional_observations(args, outcomes, rejected, analyses, results, sessions, metadata)

    # ========================================================================
    # Summary
    # ========================================================================
    print()
    print("=" * 70)
    print("VCP Screening Complete")
    if price_bar_gap_exclusions:
        print(f"Excluded (price-bar gaps): {len(price_bar_gap_exclusions)}")
    print("=" * 70)
    print(
        f"Evaluation coverage: {coverage['evaluated']}/{coverage['universe_size']} evaluated ({coverage['verdict']})"
    )

    # Top 5 display
    if results:
        print()
        print(f"Top {min(5, len(results))} Results:")
        for i, s in enumerate(results[:5], 1):
            pivot = s.get("vcp_pattern", {}).get("pivot_price")
            pivot_str = f"Pivot: ${pivot:.2f}" if pivot else ""
            print(
                f"  {i}. {s['symbol']:6} Score: {s['composite_score']:5.1f} "
                f"({s['rating']}) {pivot_str}"
            )
    else:
        print()
        if coverage["verdict"] == "complete":
            print("  No VCP candidates found in this screening run.")
        else:
            print("  Result undetermined: incomplete evaluation coverage.")
            gated = coverage["not_evaluated_reasons"].get("plan_gated", 0)
            if gated:
                print(
                    f"  {gated} symbol(s) were refused by FMP as plan-gated (HTTP 402/403): "
                    "this is a plan restriction, not a market result. "
                    "See docs/en/getting-started.md#fmp-plans."
                )

    finviz = report_finviz_urls(results)
    if any(finviz.values()):
        print()
        print("Finviz charts:")
        for url in finviz["breakouts_today"]:
            print(f"  Breakouts today:   {url}")
        for url in finviz["strict_vcp"]:
            print(f"  Strict VCP:        {url}")
        for url in finviz["setup_candidates"]:
            print(f"  Setup candidates:  {url}")

    print()
    print(f"  JSON Report:    {json_file}")
    print(f"  Markdown Report: {md_file}")
    print()
    print("API Usage:")
    print(f"  API calls made: {api_stats['api_calls_made']}")
    print(f"  Cache entries:  {api_stats['cache_entries']}")
    print()

    # --universe-us only: a run with no results states why, after the reports are written.
    _finish_empty_us_run(args, results, all_quotes, pre_filtered, coverage)


if __name__ == "__main__":
    main()
