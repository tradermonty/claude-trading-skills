#!/usr/bin/env python3
"""
PEAD Stock Screener - Main Orchestrator

Screens post-earnings gap-up stocks for Post-Earnings Announcement Drift (PEAD)
patterns using weekly candle analysis.

Two input modes:
  Mode A: FMP earnings calendar -> profile batch -> gap filter -> weekly analysis
  Mode B: earnings-trade-analyzer JSON output -> grade filter -> weekly analysis

Usage:
    # Mode A: FMP earnings calendar (default)
    python3 screen_pead.py --api-key YOUR_KEY --output-dir reports/

    # Mode B: From earnings-trade-analyzer JSON
    python3 screen_pead.py --candidates-json reports/earnings_analysis.json --output-dir reports/

Output:
    - JSON: pead_screener_YYYY-MM-DD_HHMMSS.json
    - Markdown: pead_screener_YYYY-MM-DD_HHMMSS.md
"""

import argparse
import json
import logging
import math
import os
import sys
from datetime import date, datetime, timedelta
from numbers import Real
from typing import NoReturn, Optional

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(__file__))

from _report_provenance import capture  # noqa: E402
from calculators.breakout_calculator import calculate_breakout
from calculators.liquidity_calculator import calculate_liquidity
from calculators.risk_reward_calculator import calculate_risk_reward
from calculators.weekly_candle_calculator import analyze_weekly_pattern, daily_to_weekly
from evaluation_coverage import build_evaluation_coverage
from fmp_client import ApiCallBudgetExceeded, FMPClient
from price_bar_utils import PriceBarGap, require_price
from report_generator import format_coverage, generate_json_report, generate_markdown_report
from scorer import calculate_composite_score

logger = logging.getLogger(__name__)


def calculate_price_gap(daily_prices: list[dict], earnings_date: str, timing: str) -> float:
    """Preserve the public helper's 0.0 fallback for an absent session."""
    _require_dates(daily_prices, earnings_date)
    value = _measured_gap(daily_prices, earnings_date, timing)
    return 0.0 if value is None else value


def _measured_gap(daily_prices: list[dict], earnings_date: str, timing: str) -> Optional[float]:
    """Calculate actual price gap from daily OHLCV data.

    BMO: gap = (open[earnings_date] / close[prev_day]) - 1
    AMC/unknown: gap = (open[next_day] / close[earnings_date]) - 1

    Args:
        daily_prices: Most-recent-first daily price data
        earnings_date: YYYY-MM-DD string
        timing: 'bmo', 'amc', or 'unknown'

    Returns:
        Gap percentage, or None if the required sessions are unavailable.
    """
    # Find earnings date index
    earnings_idx = -1
    for i, bar in enumerate(daily_prices):
        if bar.get("date") == earnings_date:
            earnings_idx = i
            break

    if earnings_idx == -1:
        return None

    timing_lower = (timing or "").lower().strip()

    if timing_lower == "bmo":
        # BMO: gap = open[earnings_date] / close[prev_day] - 1
        prev_idx = earnings_idx + 1  # most-recent-first
        if prev_idx >= len(daily_prices):
            return None
        base_price = require_price(daily_prices[prev_idx], "close")
        gap_price = require_price(daily_prices[earnings_idx], "open")
    else:
        # AMC or unknown: gap = open[next_day] / close[earnings_date] - 1
        next_idx = earnings_idx - 1  # most-recent-first
        if next_idx < 0:
            return None
        base_price = require_price(daily_prices[earnings_idx], "close")
        gap_price = require_price(daily_prices[next_idx], "open")

    if not base_price:
        return None

    return round(((gap_price / base_price) - 1.0) * 100.0, 2)


def _candidate_gap(candidate: dict, daily_prices: list[dict]) -> float:
    """Missing evidence cannot count as a measured rejection at the budget limit."""
    if candidate.get("gap_pct") is not None:
        return candidate["gap_pct"]
    day = candidate["earnings_date"]
    timing = candidate.get("earnings_timing", "")
    gap = _measured_gap(daily_prices, day, timing)
    if gap is None:
        raise PriceBarGap(f"Unavailable: missing session for earnings gap on {day}")
    return gap


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="PEAD Stock Screener - Post-Earnings Announcement Drift"
    )

    # Common arguments
    parser.add_argument(
        "--api-key", help="FMP API key (defaults to FMP_API_KEY environment variable)"
    )
    parser.add_argument(
        "--watch-weeks",
        type=int,
        default=5,
        help="Monitoring period in weeks after earnings (default: 5)",
    )
    parser.add_argument(
        "--max-api-calls",
        type=int,
        default=200,
        help="Local request limit for this run, independent of FMP quotas (default: 200)",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=20,
        help="Top results to include in report (default: 20)",
    )
    parser.add_argument(
        "--output-dir",
        default="reports/",
        help="Output directory for reports (default: reports/)",
    )

    # Mode A arguments
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=14,
        help="Days back for earnings calendar (Mode A, default: 14)",
    )
    parser.add_argument(
        "--min-gap",
        type=float,
        default=3.0,
        help="Minimum earnings gap %% (Mode A, default: 3.0)",
    )
    parser.add_argument(
        "--min-market-cap",
        type=float,
        default=500_000_000,
        help="Minimum market cap (Mode A, default: 500000000)",
    )

    # Mode B arguments
    parser.add_argument(
        "--candidates-json",
        help="Path to earnings-trade-analyzer JSON output (Mode B)",
    )
    parser.add_argument(
        "--min-grade",
        default="B",
        choices=["A", "B", "C", "D"],
        help="Minimum grade filter (Mode B, default: B)",
    )

    return parser.parse_args()


def validate_input_json(data: dict) -> list[dict]:
    """
    Validate earnings-trade-analyzer JSON output for Mode B.

    Checks:
    1. schema_version == "1.0" -> ValueError if mismatch
    2. 'results' key exists and is a list
    3. Each result has required fields: symbol, earnings_date, earnings_timing, gap_pct, grade
    4. Missing fields -> warn + skip that record (don't abort unless ALL fail)

    Returns:
        Validated list of result dicts.

    Raises:
        ValueError: If schema_version != "1.0" or all records are invalid
    """
    if not isinstance(data, dict):
        raise ValueError("Input JSON must be an object")

    # Check schema version
    schema_version = data.get("schema_version", "")
    if schema_version != "1.0":
        raise ValueError(
            f"Schema version mismatch: expected '1.0', got '{schema_version}'. "
            "This input may be from an incompatible version of earnings-trade-analyzer."
        )

    # Check results key
    results = data.get("results")
    if not isinstance(results, list):
        raise ValueError("Input JSON missing 'results' key or 'results' is not a list")

    required_fields = ["symbol", "earnings_date", "earnings_timing", "gap_pct", "grade"]
    valid_timings = {"bmo", "amc", "unknown"}
    valid_grades = {"A", "B", "C", "D"}
    validated = []

    for i, record in enumerate(results):
        if not isinstance(record, dict):
            logger.warning("Skipping record %d: expected an object", i)
            continue
        # Check required field existence
        missing = [f for f in required_fields if f not in record]
        if missing:
            logger.warning(
                "Skipping record %d: missing required fields %s",
                i,
                missing,
            )
            continue

        # Type and value range validation
        errors = []
        if not isinstance(record["symbol"], str) or not record["symbol"].strip():
            errors.append("symbol must be a non-empty string")
        earnings_date = record["earnings_date"]
        if not isinstance(earnings_date, str) or len(earnings_date) != 10:
            errors.append("earnings_date must be YYYY-MM-DD string")
        else:
            try:
                if date.fromisoformat(earnings_date).isoformat() != earnings_date:
                    raise ValueError
            except ValueError:
                errors.append("earnings_date must be a valid YYYY-MM-DD date")
        if (
            not isinstance(record["earnings_timing"], str)
            or record["earnings_timing"] not in valid_timings
        ):
            errors.append("earnings_timing must be bmo, amc, or unknown")
        gap_pct = record["gap_pct"]
        if (
            isinstance(gap_pct, bool)
            or not isinstance(gap_pct, (int, float))
            or (isinstance(gap_pct, float) and not math.isfinite(gap_pct))
        ):
            errors.append("gap_pct must be a finite number")
        if not isinstance(record["grade"], str) or record["grade"] not in valid_grades:
            errors.append("grade must be A, B, C, or D")

        if errors:
            logger.warning(
                "Skipping record %d: %s",
                i,
                "; ".join(errors),
            )
            continue

        validated.append(record)

    if not validated:
        raise ValueError(
            f"All {len(results)} records failed validation. No valid candidates to process."
        )

    return validated


def calculate_setup_quality(gap_pct: float, pattern_result: dict) -> float:
    """Calculate setup quality score based on earnings gap and pattern.

    Args:
        gap_pct: Earnings gap percentage
        pattern_result: Result from analyze_weekly_pattern()

    Returns:
        Setup quality score (0-100)
    """
    score = 0.0

    # Gap quality (0-50 points)
    if gap_pct >= 10.0:
        score += 50
    elif gap_pct >= 7.0:
        score += 40
    elif gap_pct >= 5.0:
        score += 30
    elif gap_pct >= 3.0:
        score += 20
    else:
        score += 10

    # Pattern quality (0-50 points)
    stage = pattern_result.get("stage", "MONITORING")
    weeks = pattern_result.get("weeks_since_earnings", 0)
    red_candle = pattern_result.get("red_candle")

    if stage == "BREAKOUT":
        score += 50
    elif stage == "SIGNAL_READY":
        score += 40
        # Bonus for red candle with long lower wick (institutional support)
        if red_candle and red_candle.get("lower_wick_pct", 0) > 30:
            score += 5
    elif stage == "MONITORING":
        # Earlier in the cycle is better
        if weeks <= 2:
            score += 25
        else:
            score += 15
    else:  # EXPIRED
        score += 0

    return min(100.0, score)


def analyze_stock(
    symbol: str,
    daily_prices: list[dict],
    earnings_date: str,
    earnings_timing: str,
    gap_pct: float,
    current_price: float,
    watch_weeks: int = 5,
) -> Optional[dict]:
    """
    Full PEAD analysis for a single stock.

    Args:
        symbol: Stock symbol
        daily_prices: Most-recent-first daily OHLCV data
        earnings_date: Earnings announcement date (YYYY-MM-DD)
        earnings_timing: 'bmo', 'amc', or 'unknown'
        gap_pct: Earnings gap percentage
        current_price: Current stock price
        watch_weeks: Maximum monitoring window in weeks

    Returns:
        Analysis result dict or None on failure
    """
    if not daily_prices or len(daily_prices) < 5:
        return None

    # A supplied gap in Mode B does not prove that this history reaches
    # the event. AMC (and unknown timing) needs a later trading session.
    latest = datetime.strptime(daily_prices[0]["date"], "%Y-%m-%d")
    event = datetime.strptime(earnings_date, "%Y-%m-%d")
    if latest < event or (latest == event and earnings_timing != "bmo"):
        return None

    if (
        isinstance(current_price, bool)
        or not isinstance(current_price, Real)
        or not math.isfinite(current_price)
        or current_price <= 0
    ):
        raise PriceBarGap(
            f"Unavailable: missing or invalid current price; bar date: {daily_prices[0].get('date')}"
        )

    # 1. Convert to weekly candles
    weekly_candles = daily_to_weekly(daily_prices, earnings_date=earnings_date)
    if not weekly_candles:
        return None

    # 2. Analyze weekly pattern
    pattern = analyze_weekly_pattern(weekly_candles, earnings_date, watch_weeks=watch_weeks)

    # 3. Calculate setup quality
    setup_score = calculate_setup_quality(gap_pct, pattern)

    # 4. Calculate breakout
    red_candle = pattern.get("red_candle")
    if red_candle:
        breakout = calculate_breakout(weekly_candles, red_candle, current_price)
    else:
        breakout = {
            "is_breakout": False,
            "breakout_pct": 0.0,
            "volume_confirmation": False,
            "score": 0.0,
        }

    # 5. Calculate liquidity
    liquidity = calculate_liquidity(daily_prices, current_price)

    # 6. Calculate risk/reward
    if red_candle:
        rr = calculate_risk_reward(current_price, red_candle)
    else:
        rr = {
            "entry_price": current_price,
            "stop_price": 0.0,
            "target_price": 0.0,
            "risk_pct": 0.0,
            "reward_pct": 0.0,
            "risk_reward_ratio": 0.0,
            "score": 25.0,
        }

    # 7. Composite score
    composite = calculate_composite_score(
        setup_score=setup_score,
        breakout_score=breakout["score"],
        liquidity_score=liquidity["score"],
        rr_score=rr["score"],
    )

    return {
        "symbol": symbol,
        "stage": pattern["stage"],
        "earnings_date": earnings_date,
        "earnings_timing": earnings_timing,
        "gap_pct": gap_pct,
        "weeks_since_earnings": pattern["weeks_since_earnings"],
        "red_candle": red_candle,
        "current_price": current_price,
        "breakout_pct": breakout["breakout_pct"],
        "entry_price": rr["entry_price"],
        "stop_price": rr["stop_price"],
        "target_price": rr["target_price"],
        "risk_pct": rr["risk_pct"],
        "risk_reward_ratio": rr["risk_reward_ratio"],
        "adv20_dollar": liquidity["adv20_dollar"],
        "composite_score": composite["composite_score"],
        "rating": composite["rating"],
        "guidance": composite["guidance"],
        "components": composite["component_breakdown"],
    }


def _history_failure_reason(client: FMPClient, symbol: str) -> str:
    """Classify a failed history lookup immediately, without publishing provider text."""
    kind = getattr(client, "_last_failure_kind", None)
    if getattr(client, "rate_limit_reached", False) is True or kind == "http_429":
        return "rate_limited"
    # A disabled endpoint can skip the request and leave stale failure fields.
    if any(entry.endswith(f":{symbol}") for entry in getattr(client, "_skipped_symbols", ())):
        return "provider_error"
    error = getattr(client, "_last_error", None)
    if isinstance(error, str) and error.startswith("HTTP 402"):
        return "plan_gated"
    if kind in {"invalid_json", "response_contract"}:
        return "invalid_data"
    if kind in {"transport", "http_4xx", "http_5xx"}:
        return "provider_error"
    return "missing_data"


def _fetch_history(client: FMPClient, symbol: str) -> tuple[list[dict], Optional[str]]:
    """Pair the history rows with a terminal reason when no rows can be used."""
    data = client.get_historical_prices(symbol, days=90)
    if data is None:
        return [], _history_failure_reason(client, symbol)
    if not isinstance(data, dict) or "historical" not in data:
        return [], "invalid_data"
    rows = data["historical"]
    if rows is None or rows == []:
        return [], "missing_data"
    if not isinstance(rows, list):
        return [], "invalid_data"
    return rows, None


def _require_dates(daily_prices: list[dict], earnings_date: str) -> None:
    """Reject unusable session dates before gap matching and weekly aggregation."""
    try:
        datetime.strptime(earnings_date, "%Y-%m-%d")
        sessions = [datetime.strptime(bar["date"], "%Y-%m-%d") for bar in daily_prices]
    except (KeyError, TypeError, ValueError) as exc:
        raise PriceBarGap("Unavailable: missing or invalid earnings or price-bar date") from exc

    # Gap calculations use adjacent rows as distinct trading sessions.
    if any(newer <= older for newer, older in zip(sessions, sessions[1:])):
        raise PriceBarGap("Unavailable: price-bar dates must be strictly descending")


def _fit_history_budget(candidates: list[dict], remaining: int) -> list[dict]:
    """Keep the ordered prefix the local budget can fund, or stop before reporting."""
    needed = len(candidates)  # 1 historical call per candidate
    print(f"  API calls remaining: {remaining}")
    print(f"  Estimated calls needed: {needed} (1 per candidate)")

    if remaining <= 0:
        _exit_zero_result("history_budget_exhausted")
    if needed > remaining:
        # Trim candidates to fit budget
        candidates = candidates[:remaining]
        print(f"  WARNING: Trimmed to {len(candidates)} candidates to fit API budget")
    else:
        print("  Budget sufficient")
    print()
    return candidates


def _history_metadata(candidates: list[dict], eligible: int, mode: str) -> dict:
    """Report budget selection, independent of data quality and result filters."""
    # Count retained candidates after both initial trimming and any later budget
    # stop. Timing is inherited from the upstream report in Mode B (#352).
    omitted = eligible - len(candidates)
    if mode == "A":
        timing_candidates_total = len(candidates)
        timing_unknown_count = sum(1 for c in candidates if c.get("earnings_timing") == "unknown")
        timing_source = "fmp_stable_includeReportTimes"
    else:
        timing_candidates_total = None
        timing_unknown_count = None
        timing_source = None

    return {
        "candidates_eligible": eligible,
        "candidates_retained": len(candidates),
        "candidates_omitted_by_budget": omitted,
        "budget_status": "partial" if omitted else "complete",
        "timing_unknown_count": timing_unknown_count,
        "timing_candidates_total": timing_candidates_total,
        "timing_source": timing_source,
    }


@capture
def main():
    args = parse_arguments()

    # Configure logging
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    print("=" * 70)
    print("PEAD Stock Screener")
    print("Post-Earnings Announcement Drift")
    print("=" * 70)
    print()

    # Determine mode
    mode = "B" if args.candidates_json else "A"
    print(f"Mode: {mode} ({'JSON Input' if mode == 'B' else 'FMP Earnings Calendar'})")

    # Initialize FMP client (needed for both modes for historical data)
    try:
        client = FMPClient(api_key=args.api_key, max_api_calls=args.max_api_calls)
        print("FMP API client initialized")
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    # ========================================================================
    # Phase 1: Get Candidates
    # ========================================================================
    print()
    print("Phase 1: Get Candidates")
    print("-" * 70)

    candidates = []

    if mode == "A":
        candidates, reason = _get_candidates_mode_a(client, args)
    else:
        candidates, reason = _get_candidates_mode_b(args)

    if not candidates:
        _exit_zero_result(reason)

    print(f"  Total candidates: {len(candidates)}")
    print()

    # ========================================================================
    # Phase 1.5: Budget Check
    # ========================================================================
    print("Phase 1.5: Budget Check")
    print("-" * 70)

    eligible = len(candidates)
    candidates = _fit_history_budget(candidates, client.get_api_stats()["budget_remaining"])

    # ========================================================================
    # Phase 2: Fetch Historical Data & Weekly Candle Analysis
    # ========================================================================
    print("Phase 2: Fetch Historical Data")
    print("-" * 70)

    results = []
    excluded = []
    # Index the full eligible list before budget omissions. Mode B can include
    # separate earnings events for the same ticker, even on a history cache hit.
    outcomes: dict[int, Optional[str]] = dict.fromkeys(range(eligible), "not_requested")
    for i, candidate in enumerate(candidates):
        symbol = candidate["symbol"]
        if (i + 1) % 10 == 0 or i == len(candidates) - 1:
            print(f"  Progress: {i + 1}/{len(candidates)}", flush=True)

        try:
            daily_prices, fetch_failure = _fetch_history(client, symbol)
        except ApiCallBudgetExceeded:
            # Retries or endpoint fallback can cost more than the estimate.
            candidates = candidates[:i]
            print(f"  WARNING: API budget exceeded at {symbol}. Processing collected data.")
            break

        if fetch_failure:
            outcomes[i] = fetch_failure
            continue

        try:
            _require_dates(daily_prices, candidate["earnings_date"])
            current_price = require_price(daily_prices[0], "close")

            # Calculate actual price gap if not already provided (Mode A)
            gap_pct = _candidate_gap(candidate, daily_prices)
            if isinstance(gap_pct, bool) or not math.isfinite(gap_pct):
                raise PriceBarGap("Unavailable: invalid earnings gap")

            # Apply min-gap filter (using actual price gap, not EPS estimate)
            if mode == "A" and abs(gap_pct) < args.min_gap:
                outcomes[i] = None
                continue

            analysis = analyze_stock(
                symbol=symbol,
                daily_prices=daily_prices,
                earnings_date=candidate["earnings_date"],
                earnings_timing=candidate.get("earnings_timing", ""),
                gap_pct=gap_pct,
                current_price=current_price,
                watch_weeks=args.watch_weeks,
            )
        except PriceBarGap as exc:
            outcomes[i] = "invalid_data"
            reason = {"symbol": symbol, "reason": str(exc)}
            excluded.append(reason)
            logger.warning("%s excluded: %s", symbol, exc)
            continue

        outcomes[i] = None if analysis else "insufficient_history"
        if analysis:
            print(
                f"  {symbol:6} Stage: {analysis['stage']:14} "
                f"Score: {analysis['composite_score']:5.1f} ({analysis['rating']})"
            )
            results.append(analysis)

    coverage = build_evaluation_coverage(outcomes)
    if not coverage["evaluated"] and eligible > len(candidates):
        _exit_zero_result("history_budget_exhausted")
    print()

    # ========================================================================
    # Phase 3: Score & Report
    # ========================================================================
    print("Phase 3: Generate Reports")
    print("-" * 70)

    # Create output directory if needed
    os.makedirs(args.output_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_file = os.path.join(args.output_dir, f"pead_screener_{timestamp}.json")
    md_file = os.path.join(args.output_dir, f"pead_screener_{timestamp}.md")

    api_stats = client.get_api_stats()

    metadata = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "lookback_days": args.lookback_days if mode == "A" else None,
        "watch_weeks": args.watch_weeks,
        "mode": mode,
        "input_file": args.candidates_json if mode == "B" else None,
        "min_gap": args.min_gap if mode == "A" else None,
        "min_market_cap": args.min_market_cap if mode == "A" else None,
        "min_grade": args.min_grade if mode == "B" else None,
        "api_stats": api_stats,
        **_history_metadata(candidates, eligible, mode),
    }

    if excluded:
        metadata["price_bar_gap_exclusions"] = excluded

    # Sort by stage priority then composite score before top-N cutoff
    stage_priority = {"BREAKOUT": 0, "SIGNAL_READY": 1, "MONITORING": 2, "EXPIRED": 3}
    results.sort(
        key=lambda r: (stage_priority.get(r["stage"], 9), -r["composite_score"]),
    )
    top_results = results[: args.top] if len(results) > args.top else results

    generate_json_report(top_results, metadata, json_file, evaluation_coverage=coverage)
    generate_markdown_report(top_results, metadata, md_file, evaluation_coverage=coverage)

    # ========================================================================
    # Summary
    # ========================================================================
    print()
    print("=" * 70)
    print(f"PEAD Screening Results: {len(results)} · {format_coverage(coverage)}")
    print("=" * 70)
    if excluded:
        print(f"Price-bar gap exclusions: {len(excluded)}")

    # Stage counts
    stage_counts = {}
    for r in results:
        stage = r.get("stage", "UNKNOWN")
        stage_counts[stage] = stage_counts.get(stage, 0) + 1

    print()
    print("Stage Distribution:")
    for stage in ["BREAKOUT", "SIGNAL_READY", "MONITORING", "EXPIRED"]:
        count = stage_counts.get(stage, 0)
        print(f"  {stage:14} {count}")

    # Top 5
    if results:
        print()
        print(f"Top {min(5, len(results))} Results:")
        # Sort by stage priority then score
        stage_priority = {"BREAKOUT": 0, "SIGNAL_READY": 1, "MONITORING": 2, "EXPIRED": 3}
        sorted_results = sorted(
            results,
            key=lambda r: (stage_priority.get(r["stage"], 9), -r["composite_score"]),
        )
        for i, r in enumerate(sorted_results[:5], 1):
            print(
                f"  {i}. {r['symbol']:6} {r['stage']:14} "
                f"Score: {r['composite_score']:5.1f} ({r['rating']})"
            )
    elif coverage["verdict"] == "complete":
        print()
        print("  No PEAD candidates found.")

    print()
    print(f"  JSON Report:    {json_file}")
    print(f"  Markdown Report: {md_file}")
    print()
    print("API Usage:")
    print(f"  API calls made: {api_stats['api_calls_made']}")
    print(f"  Budget remaining: {api_stats['budget_remaining']}")
    print()


def _coerce_market_cap(value) -> Optional[float]:
    """Return ``value`` as a number, or None when it is missing or non-numeric.

    Native ints/floats pass through unchanged (so the JSON report keeps the
    integer shape FMP sends); numeric strings are parsed; anything else is None.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        parsed = value
    else:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
    # float("nan") / float("inf") parse without error but would bypass the
    # `< min_market_cap` floor (both comparisons are False); reject them.
    return parsed if math.isfinite(parsed) else None


def _has_usable_cap(row) -> bool:
    """True when ``row`` is a dict holding a usable ``marketCap`` or ``mktCap``."""
    return isinstance(row, dict) and any(
        _coerce_market_cap(row.get(key)) is not None for key in ("marketCap", "mktCap")
    )


def profile_market_cap(profile: dict) -> float:
    """Read market cap from an FMP profile dict.

    ``/stable/profile`` returns ``marketCap``; the legacy ``/api/v3/profile``
    returned ``mktCap``. The stable key wins when it holds a usable number;
    otherwise fall back to the legacy key. Missing / null / non-numeric values
    collapse to 0.0 so the caller's ``<`` comparison never raises and the
    symbol simply fails the cap floor (Issue #328).
    """
    for key in ("marketCap", "mktCap"):
        cap = _coerce_market_cap(profile.get(key))
        if cap is not None:
            return cap
    return 0.0


# ZERO_RESULT_REASON -> (exit_code, level, one-line explanation). Both
# `_get_candidates_mode_a` and `_get_candidates_mode_b` return `(candidates,
# reason)`; `reason` is None when `candidates` is non-empty. See
# docs/dev/provider-contracts.md.
_ZERO_RESULT_REASONS = {
    "no_earnings_rows": (
        0,
        "WARNING",
        "The FMP earnings calendar returned no rows for the selected date range.",
    ),
    "calendar_fetch_failed": (
        1,
        "ERROR",
        "The earnings calendar fetch failed (no usable response body); "
        "the provider may be down or the response shape may have changed.",
    ),
    "calendar_budget_exhausted": (
        1,
        "ERROR",
        "API budget was exhausted while fetching the earnings calendar "
        "(one call per day in the lookback window). "
        "Increase --max-api-calls or reduce --lookback-days and retry.",
    ),
    "profiles_budget_exhausted": (
        1,
        "ERROR",
        "API budget was exhausted before company profile fetching completed. "
        "Increase --max-api-calls or reduce --lookback-days and retry.",
    ),
    "history_budget_exhausted": (
        1,
        "ERROR",
        "The local API call budget ran out before any candidate could be evaluated "
        "with historical prices. Increase --max-api-calls or narrow the input.",
    ),
    "no_profiles_returned": (
        1,
        "ERROR",
        "The FMP API returned earnings symbols but no company profiles for any of them.",
    ),
    "profiles_missing_required_field:marketCap": (
        1,
        "ERROR",
        "None of the returned profiles contain a marketCap or mktCap field; "
        "the FMP response shape may have changed.",
    ),
    "all_below_market_cap_floor": (
        0,
        "INFO",
        "All candidates were below the minimum market cap floor.",
    ),
    "no_input_candidates": (
        0,
        "INFO",
        "No records in the input JSON met the minimum grade filter.",
    ),
}


def _exit_zero_result(reason: str):
    """Print the ZERO_RESULT_REASON line and explanation, then exit without reports."""
    exit_code, level, message = _ZERO_RESULT_REASONS.get(
        reason, (1, "ERROR", f"No candidates found (reason: {reason}).")
    )
    print(f"ZERO_RESULT_REASON={reason}", file=sys.stderr)
    print(f"  {level}: {message}", file=sys.stderr)
    sys.exit(exit_code)


def _get_candidates_mode_a(client: FMPClient, args) -> tuple[list[dict], Optional[str]]:
    """Get candidates from FMP earnings calendar (Mode A).

    Returns:
        ``(candidates, reason)`` where ``reason`` is ``None`` when
        ``candidates`` is non-empty, else one of the keys in
        ``_ZERO_RESULT_REASONS``.
    """
    # Calculate date range
    to_date = datetime.now().strftime("%Y-%m-%d")
    from_date = (datetime.now() - timedelta(days=args.lookback_days)).strftime("%Y-%m-%d")

    print(f"  Fetching earnings calendar: {from_date} to {to_date}")

    try:
        earnings = client.get_earnings_calendar(from_date, to_date)
    except ApiCallBudgetExceeded:
        # The calendar is fetched one day at a time (lookback_days + 1 calls).
        return [], "calendar_budget_exhausted"
    if not isinstance(earnings, list):
        print("  ERROR: Earnings calendar fetch failed (no usable response body)", file=sys.stderr)
        return [], "calendar_fetch_failed"
    if not earnings:
        print("  WARNING: No earnings data returned")
        return [], "no_earnings_rows"

    print(f"  Raw earnings events: {len(earnings)}")

    # Keep per-symbol profile fallback requests deterministic too.
    symbols = sorted(
        {
            e["symbol"]
            for e in earnings
            if isinstance(e, dict) and isinstance(e.get("symbol"), str) and e["symbol"]
        }
    )
    if not symbols:
        return [], "no_earnings_rows"

    # Prefer a single /stable/company-screener call for the market-cap floor so
    # fully covered earnings windows avoid per-symbol calls (#970).
    # Resolve absent symbols with /stable/profile: coverage may be plan-dependent.
    universe: Optional[dict[str, dict]] = None
    get_universe = getattr(client, "get_market_cap_universe", None)
    if callable(get_universe):
        try:
            maybe_universe = get_universe(args.min_market_cap)
        except ApiCallBudgetExceeded:
            return [], "profiles_budget_exhausted"
        if isinstance(maybe_universe, dict) and maybe_universe:
            universe = maybe_universe

    profiles = dict(universe or {})
    # A row whose cap is missing/null/non-numeric/non-finite is unresolved, not
    # below the floor: re-fetch it like an absent symbol.
    missing_symbols = [symbol for symbol in symbols if not _has_usable_cap(profiles.get(symbol))]
    if missing_symbols:
        print(f"  Fetching profiles for {len(missing_symbols)} unresolved symbols...")
        try:
            profiles.update(client.get_company_profiles(missing_symbols))
        except ApiCallBudgetExceeded:
            # Do not return a partial selection as a completed screening run.
            return [], "profiles_budget_exhausted"
        if client.get_api_stats().get("rate_limit_reached"):
            return [], "profiles_budget_exhausted"

    if not profiles:
        api_stats = client.get_api_stats()
        if api_stats.get("budget_remaining") == 0 or api_stats.get("rate_limit_reached"):
            return [], "profiles_budget_exhausted"
        return [], "no_profiles_returned"

    # Build candidates with market cap filter (gap filter deferred to Phase 2
    # where actual price data is available for accurate gap calculation)
    grade_map = {e.get("symbol"): e for e in earnings if isinstance(e, dict)}
    candidates = []
    any_usable_cap = any(_has_usable_cap(profiles.get(s)) for s in symbols)

    for symbol in symbols:
        earning = grade_map.get(symbol, {})
        profile = profiles.get(symbol, {})

        # Market cap filter (/stable returns marketCap; v3 returned mktCap)
        market_cap = profile_market_cap(profile)
        if market_cap < args.min_market_cap:
            continue

        timing = earning.get("time")
        # Normalize timing. Anything that isn't a confirmed bmo/amc session
        # (missing key, None/null from the provider, or an unrecognized
        # string) becomes the canonical "unknown" -- never an empty string,
        # so this matches the {"bmo", "amc", "unknown"} set that Mode B's
        # validate_input_json requires (#352).
        if timing in ("bmo", "Before Market Open"):
            timing = "bmo"
        elif timing in ("amc", "After Market Close"):
            timing = "amc"
        else:
            timing = "unknown"

        candidates.append(
            {
                "symbol": symbol,
                "earnings_date": earning.get("date", ""),
                "earnings_timing": timing,
                "gap_pct": None,  # Calculated from price data in Phase 2
                "market_cap": market_cap,
            }
        )

    print(f"  Candidates after market cap filter: {len(candidates)}")

    if candidates:
        # Set the order before budget trimming. Stable stage/score sorts
        # preserve it for ties. Mode B keeps its upstream order.
        candidates.sort(key=lambda c: (-c["market_cap"], c["symbol"]))
        return candidates, None
    if not any_usable_cap:
        return [], "profiles_missing_required_field:marketCap"
    return [], "all_below_market_cap_floor"


def _mode_b_input_error(json_path: str, reason: str) -> NoReturn:
    """Keep input/exception contents out of CLI diagnostics."""
    print(f"ERROR: Invalid Mode B input {json_path}: {reason}", file=sys.stderr)
    sys.exit(1)


def _load_mode_b_input(json_path: str) -> list[dict]:
    try:
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as exc:
        _mode_b_input_error(
            json_path, f"invalid JSON syntax at line {exc.lineno}, column {exc.colno}"
        )
    except UnicodeError:
        _mode_b_input_error(json_path, "input must be valid UTF-8 JSON")
    except OSError:
        _mode_b_input_error(json_path, "cannot read file; check the path and read permissions")
    except ValueError:
        _mode_b_input_error(json_path, "JSON value cannot be decoded; check numeric value limits")
    except RecursionError:
        _mode_b_input_error(json_path, "JSON nesting exceeds decoder limits")

    try:
        return validate_input_json(data)
    except ValueError:
        _mode_b_input_error(
            json_path,
            "expected a JSON object with schema_version '1.0' "
            "and a non-empty results list of valid records",
        )


def _get_candidates_mode_b(args) -> tuple[list[dict], Optional[str]]:
    """Get candidates from earnings-trade-analyzer JSON (Mode B).

    Returns:
        ``(candidates, reason)`` where ``reason`` is ``None`` when
        ``candidates`` is non-empty, else one of the keys in
        ``_ZERO_RESULT_REASONS``.

    Raises:
        SystemExit(1): On file not found, JSON parse error, or validation error.
    """
    json_path = args.candidates_json
    print(f"  Loading: {json_path}")

    if not os.path.exists(json_path):
        print(f"  ERROR: File not found: {json_path}", file=sys.stderr)
        sys.exit(1)

    # Validation errors are fatal in Mode B (bad input should not silently succeed).
    validated = _load_mode_b_input(json_path)

    print(f"  Validated records: {len(validated)}")

    # Grade filter
    grade_order = {"A": 0, "B": 1, "C": 2, "D": 3}
    min_grade_rank = grade_order.get(args.min_grade, 1)

    candidates = []
    for record in validated:
        grade = record.get("grade", "D")
        grade_rank = grade_order.get(grade, 3)
        if grade_rank <= min_grade_rank:
            candidates.append(
                {
                    "symbol": record["symbol"],
                    "earnings_date": record["earnings_date"],
                    "earnings_timing": record.get("earnings_timing", ""),
                    "gap_pct": record.get("gap_pct", 0),
                    "grade": grade,
                }
            )

    print(f"  After grade filter (>= {args.min_grade}): {len(candidates)}")

    if candidates:
        return candidates, None
    return [], "no_input_candidates"


if __name__ == "__main__":
    main()
