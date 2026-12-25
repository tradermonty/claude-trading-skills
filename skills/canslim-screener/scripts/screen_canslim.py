#!/usr/bin/env python3
"""
CANSLIM Stock Screener - Phase 3 (Full CANSLIM)

Screens US stocks using William O'Neil's CANSLIM methodology.
Phase 3 implements all 7 components: C, A, N, S, L, I, M (100% coverage)

Usage:
    python3 screen_canslim.py --api-key YOUR_KEY --max-candidates 40
    python3 screen_canslim.py  # Uses FMP_API_KEY environment variable

Output:
    - JSON: canslim_screener_YYYY-MM-DD_HHMMSS.json
    - Markdown: canslim_screener_YYYY-MM-DD_HHMMSS.md
"""

import argparse
import importlib.util
import os
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from _report_provenance import capture

# Add calculators directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "calculators"))

from calculators.earnings_calculator import calculate_quarterly_growth
from calculators.growth_calculator import calculate_annual_growth
from calculators.institutional_calculator import calculate_institutional_sponsorship
from calculators.leadership_calculator import RELATIVE_SCORING_PATHS, calculate_leadership
from calculators.market_calculator import calculate_market_direction
from calculators.new_highs_calculator import calculate_newness
from calculators.supply_demand_calculator import calculate_supply_demand
from fmp_client import FMPClient
from report_generator import generate_json_report, generate_markdown_report
from scorer import (
    calculate_composite_score_phase3,
    check_minimum_thresholds_phase3,
)

# Machine-readable zero-result reasons (Issue #969). One ZERO_RESULT_REASON=<code> line on
# stderr; an unknown code falls back to exit 1. CANSLIM never rejects a usable stock by a
# threshold (every analyzed symbol is ranked), so an empty ranking is always a data failure
# and no code exits 0. Codes are listed in docs/dev/provider-contracts.md.
_ZERO_RESULT_REASONS = {
    "market_quote_fetch_failed": 1,
    "market_quote_missing_required_field:price": 1,
    "incomplete_evaluation": 1,
}


def _emit_zero_result(reason: str) -> int:
    """Print the single machine-readable reason line to stderr; return its exit code."""
    print(f"ZERO_RESULT_REASON={reason}", file=sys.stderr)
    return _ZERO_RESULT_REASONS.get(reason, 1)


# S&P 500 sample tickers (top 40 by market cap)
DEFAULT_UNIVERSE = [
    "AAPL",
    "MSFT",
    "GOOGL",
    "AMZN",
    "NVDA",
    "META",
    "TSLA",
    "BRK.B",
    "UNH",
    "JNJ",
    "XOM",
    "V",
    "PG",
    "JPM",
    "MA",
    "HD",
    "CVX",
    "MRK",
    "ABBV",
    "PEP",
    "COST",
    "AVGO",
    "KO",
    "ADBE",
    "LLY",
    "TMO",
    "WMT",
    "MCD",
    "CSCO",
    "ACN",
    "ORCL",
    "ABT",
    "NKE",
    "CRM",
    "DHR",
    "VZ",
    "TXN",
    "AMD",
    "QCOM",
    "INTC",
]


def parse_arguments():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(
        description="CANSLIM Stock Screener - Phase 3 (Full CANSLIM: C, A, N, S, L, I, M)"
    )

    parser.add_argument(
        "--api-key", help="FMP API key (defaults to FMP_API_KEY environment variable)"
    )

    parser.add_argument(
        "--max-candidates",
        type=int,
        default=40,
        help=(
            "Maximum stocks to analyze (default: 40). Allow 3 shared FMP requests "
            "plus 8 per stock with default RS. Retries and fallbacks can add requests. "
            "Check your remaining quota and endpoint access."
        ),
    )

    parser.add_argument(
        "--top",
        type=int,
        default=20,
        help="Number of top stocks to include in report (default: 20)",
    )

    parser.add_argument(
        "--output-dir",
        default="reports/",
        help="Output directory for reports (default: reports/)",
    )

    parser.add_argument(
        "--universe",
        nargs="+",
        help="Custom list of stock symbols to screen (overrides default S&P 500)",
    )

    parser.add_argument(
        "--rs-benchmark",
        default="^GSPC",
        help=(
            "Benchmark symbol for L-component Relative Strength (default: ^GSPC). "
            "Examples: SPY, QQQ, IWM. The M component continues to use ^GSPC for "
            "EMA scale consistency regardless of this flag."
        ),
    )

    parser.add_argument(
        "--disable-rs",
        action="store_true",
        help=(
            "Skip L component calculation (saves the per-stock 365-day price fetch; "
            "also skips the custom RS benchmark fetch when applicable). "
            "L score is set to neutral 50."
        ),
    )

    parser.add_argument(
        "--observations-dir",
        help=(
            "Also write one local JSON with the evaluation of every requested symbol, "
            "before the --top limit. The reports and API requests stay the same."
        ),
    )

    return parser.parse_args()


def _load_coverage():
    """Load the vendored evaluation_coverage contract by path, under its own name."""
    name = "_canslim_screener_evaluation_coverage"
    module = sys.modules.get(name)
    if module is None:
        path = Path(__file__).resolve().parent / "evaluation_coverage.py"
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(name, None)
            raise
    return module


def _not_evaluated(collector, symbol, client, reason=None):
    """Record why a symbol reached no screening decision (#923).

    A missing profile or quote takes the client's reason for the failed fetch
    (rate_limited, plan_gated, provider_error, missing_data or invalid_data).
    """
    if collector is None:
        return
    if reason is None:
        reason = getattr(client, "_last_error", None) or "missing_data"
    collector[symbol] = reason


def _note_session(sessions, symbol, history):
    """Keep the latest valid date of the newest bar in each history fetched for the symbol."""
    bars = history.get("historical") if isinstance(history, dict) else None
    if sessions is None or not bars or not isinstance(bars[0], dict):
        return
    try:
        newest = date.fromisoformat(str(bars[0].get("date"))[:10]).isoformat()
    except ValueError:
        return
    sessions[symbol] = max(newest, sessions.get(symbol, newest))


def _write_optional_observations(args, requested, outcomes, results, sessions, coverage):
    """Write the opt-in sidecar; a failure must not cost the reports."""
    directory = getattr(args, "observations_dir", None)
    if not directory:
        return
    from canslim_observations import export_observations

    try:
        target = export_observations(
            directory, requested, outcomes, results, sessions, coverage, args
        )
        print(f"  Observations: {target}")
    except (OSError, ValueError) as exc:
        print(f"Warning: could not write observations to {directory!r}: {exc}", file=sys.stderr)


def _component_reason(payload, result, fetch_reason=None, measured_rejection=False):
    """Separate unavailable inputs from a measured low score without rescoring."""
    if not payload:
        return fetch_reason or "missing_data"
    if result.get("error") and not measured_rejection:
        return "missing_data"
    return None


def analyze_stock(
    symbol: str,
    client: FMPClient,
    market_data: dict,
    rs_benchmark_historical: Optional[dict] = None,
    rs_benchmark: str = "^GSPC",
    disable_rs: bool = False,
    rs_price_diagnostics: Optional[list] = None,
    not_evaluated: Optional[dict] = None,
    rs_benchmark_error: Optional[str] = None,
    sessions: Optional[dict] = None,
) -> Optional[dict]:
    """
    Analyze a single stock using CANSLIM Phase 3 components (7 components: C, A, N, S, L, I, M)

    Args:
        symbol: Stock ticker
        client: FMP API client
        market_data: Pre-calculated market direction data
        rs_benchmark_historical: RS benchmark historical prices (FMP response shape) for the
                                 L component's relative-strength calculation. May be None when
                                 the benchmark fetch failed; the L calculator falls back to
                                 absolute performance with a 20% penalty in that case.
        rs_benchmark: Benchmark symbol surfaced into the L component output (e.g. "^GSPC", "SPY").
        disable_rs: When True, skip the per-stock 365-day fetch and emit a neutral L=50 result.
        rs_price_diagnostics: Optional collector for candidates excluded due to invalid
                              consumed RS closes. Excluded stocks are never ranked.
        sessions: Optional collector for the date of the symbol's newest fetched daily bar.

    Returns:
        Dict with analysis results, or None if analysis failed
    """
    print(f"  Analyzing {symbol}...", end=" ", flush=True)

    try:
        # Get company profile
        profile = client.get_profile(symbol)
        if not profile:
            print("✗ Profile unavailable")
            _not_evaluated(not_evaluated, symbol, client)
            return None

        company_name = profile[0].get("companyName", symbol)
        sector = profile[0].get("sector", "Unknown")
        market_cap = profile[0].get("mktCap", 0)

        # Get quote
        quote = client.get_quote(symbol)
        if not quote:
            print("✗ Quote unavailable")
            _not_evaluated(not_evaluated, symbol, client)
            return None

        price = quote[0].get("price", 0)

        unavailable = {}

        # C Component: Current Quarterly Earnings
        quarterly_income = client.get_income_statement(symbol, period="quarter", limit=8)
        quarterly_income_error = (
            getattr(client, "_last_error", None) if not quarterly_income else None
        )
        c_result = (
            calculate_quarterly_growth(quarterly_income)
            if quarterly_income
            else {"score": 0, "error": "No quarterly data"}
        )

        unavailable["C"] = _component_reason(quarterly_income, c_result, quarterly_income_error)

        # A Component: Annual Growth
        annual_income = client.get_income_statement(symbol, period="annual", limit=5)
        annual_income_error = getattr(client, "_last_error", None) if not annual_income else None
        a_result = (
            calculate_annual_growth(annual_income)
            if annual_income
            else {"score": 50, "error": "No annual data"}
        )

        unavailable["A"] = _component_reason(
            annual_income,
            a_result,
            annual_income_error,
            measured_rejection=str(a_result.get("error", "")).startswith(
                "Negative or zero EPS in year "
            ),
        )

        # N and S share the existing 90-bar request; N can measure volume when
        # stable quotes do not include avgVolume (issue #993).
        historical_prices = client.get_historical_prices(symbol, days=90)
        historical_prices_error = (
            getattr(client, "_last_error", None) if not historical_prices else None
        )
        _note_session(sessions, symbol, historical_prices)
        n_result = calculate_newness(quote[0], historical_prices)
        history_required = n_result.get("unavailable_input") == "historical_volume"
        unavailable["N"] = _component_reason(
            historical_prices if history_required else quote,
            n_result,
            historical_prices_error if history_required else None,
        )

        # S Component: Supply/Demand
        s_result = (
            calculate_supply_demand(historical_prices)
            if historical_prices
            else {"score": 0, "error": "No price history data"}
        )

        unavailable["S"] = _component_reason(historical_prices, s_result, historical_prices_error)

        # L Component: Leadership / Relative Strength
        # When --disable-rs is set, skip the 365-day fetch entirely and emit a neutral
        # placeholder so downstream composite scoring still has a value to multiply by.
        if disable_rs:
            # Mirror the full Phase 3.1 l_component schema so downstream consumers
            # (JSON parsers, report templates, postmortem tools) can read fields
            # uniformly without special-casing the disable-rs branch. Multi-period
            # numeric fields are None; available_periods is empty; missing_periods
            # lists every configured window.
            l_result = {
                "score": 50,
                "skipped": True,
                "reason": "Disabled by --disable-rs",
                # Legacy fields
                "stock_52w_performance": None,
                "sp500_52w_performance": None,
                "relative_performance": None,
                "rs_rank_estimate": None,
                "days_analyzed": 0,
                "interpretation": "L component skipped via --disable-rs (neutral 50)",
                "quality_warning": None,
                "error": None,
                # Phase 3.1 multi-period fields
                "rs_3m_return": None,
                "rs_6m_return": None,
                "rs_12m_return": None,
                "benchmark_3m_return": None,
                "benchmark_6m_return": None,
                "benchmark_12m_return": None,
                "rel_3m": None,
                "rel_6m": None,
                "rel_12m": None,
                "weighted_stock_performance": None,
                "weighted_relative_performance": None,
                "available_periods": [],
                "missing_periods": ["3m", "6m", "12m"],
                "benchmark_52w_performance": None,
                "rs_benchmark": rs_benchmark,
                "rs_benchmark_relative_return": None,
                "rs_rating": "Skipped",
                "rs_component_score": 50,
                "rs_rank_percentile": None,
            }
        else:
            historical_prices_52w_data = client.get_historical_prices(symbol, days=365)
            historical_prices_52w_data_error = (
                getattr(client, "_last_error", None) if not historical_prices_52w_data else None
            )
            _note_session(sessions, symbol, historical_prices_52w_data)
            historical_prices_52w = (
                historical_prices_52w_data.get("historical", [])
                if historical_prices_52w_data
                else []
            )
            rs_benchmark_list = (
                rs_benchmark_historical.get("historical", []) if rs_benchmark_historical else None
            )
            l_result = (
                calculate_leadership(
                    historical_prices_52w,
                    sp500_historical=rs_benchmark_list,
                    rs_benchmark=rs_benchmark,
                )
                if historical_prices_52w
                else {
                    "score": 0,
                    "error": "No 52-week price history",
                    "rs_benchmark": rs_benchmark,
                    "rs_component_score": 0,
                    "rs_rating": "Weak",
                    "rs_rank_percentile": None,
                }
            )

            unavailable["L"] = _component_reason(
                historical_prices_52w, l_result, historical_prices_52w_data_error
            )
            # A benchmark return alone is not enough: L must have been scored on a
            # relative path, not the penalized absolute fallback.
            if (
                not unavailable["L"]
                and l_result.get("rs_scoring_path") not in RELATIVE_SCORING_PATHS
            ):
                unavailable["L"] = rs_benchmark_error or "missing_data"

        if l_result.get("data_gaps"):
            reason = l_result["error"]
            print(f"  {symbol}: excluded from ranking: {reason}", file=sys.stderr)
            if rs_price_diagnostics is not None:
                rs_price_diagnostics.append(
                    {"symbol": symbol, "reason": reason, "data_gaps": l_result["data_gaps"]}
                )
            _not_evaluated(not_evaluated, symbol, None, "invalid_data")
            return None

        # I Component: Institutional Sponsorship (with Finviz fallback)
        institutional_holders = client.get_institutional_holders(symbol)
        institutional_holders_error = (
            getattr(client, "_last_error", None) if not institutional_holders else None
        )
        i_result = calculate_institutional_sponsorship(
            institutional_holders, profile[0], symbol=symbol, use_finviz_fallback=True
        )

        # Validate the summary first. An empty names page can also signal missing
        # data, but must not hide a malformed count in the summary.
        if isinstance(institutional_holders, dict) and i_result.get("num_holders") is None:
            unavailable["I"] = (
                "missing_data"
                if institutional_holders.get("num_holders") is None
                else "invalid_data"
            )
        elif isinstance(institutional_holders, dict) and institutional_holders.get(
            "top_holders_error"
        ):
            unavailable["I"] = institutional_holders["top_holders_error"]
        elif i_result.get("ownership_pct") is None:
            unavailable["I"] = institutional_holders_error or "missing_data"

        # M Component: Market Direction (use pre-calculated)
        m_result = market_data
        if m_result.get("error"):
            unavailable["M"] = m_result.get("evaluation_unavailable_reason") or "missing_data"
        unavailable = {component: reason for component, reason in unavailable.items() if reason}
        if unavailable:
            _not_evaluated(not_evaluated, symbol, None, next(iter(unavailable.values())))

        # Calculate composite score (Phase 3: 7 components - FULL CANSLIM)
        composite = calculate_composite_score_phase3(
            c_score=c_result.get("score", 0),
            a_score=a_result.get("score", 50),
            n_score=n_result.get("score", 0),
            s_score=s_result.get("score", 0),
            l_score=l_result.get("score", 0),
            i_score=i_result.get("score", 0),
            m_score=m_result.get("score", 50),
        )

        # Check minimum thresholds (Phase 3)
        threshold_check = check_minimum_thresholds_phase3(
            c_score=c_result.get("score", 0),
            a_score=a_result.get("score", 50),
            n_score=n_result.get("score", 0),
            s_score=s_result.get("score", 0),
            l_score=l_result.get("score", 0),
            i_score=i_result.get("score", 0),
            m_score=m_result.get("score", 50),
        )

        print(f"✓ Score: {composite['composite_score']:.1f} ({composite['rating']})")

        return {
            "symbol": symbol,
            "evaluation_unavailable": unavailable,
            "company_name": company_name,
            "sector": sector,
            "price": price,
            "market_cap": market_cap,
            "composite_score": composite["composite_score"],
            "rating": composite["rating"],
            "rating_description": composite["rating_description"],
            "guidance": composite["guidance"],
            "weakest_component": composite["weakest_component"],
            "weakest_score": composite["weakest_score"],
            "c_component": c_result,
            "a_component": a_result,
            "n_component": n_result,
            "s_component": s_result,
            "l_component": l_result,  # NEW: Phase 3
            "i_component": i_result,
            "m_component": m_result,
            "threshold_check": threshold_check,
        }

    except Exception as e:
        print(f"✗ Error: {e}", file=sys.stderr)
        _not_evaluated(not_evaluated, symbol, None, "invalid_data")
        return None


@capture
def main():
    """Main screening workflow"""
    args = parse_arguments()

    print("=" * 60)
    print("CANSLIM Stock Screener - Phase 3 (Full CANSLIM)")
    print(
        "Components: C (Earnings), A (Growth), N (Newness), S (Supply/Demand), L (Leadership), I (Institutional), M (Market)"
    )
    print("=" * 60)
    print()

    # Initialize FMP client
    try:
        client = FMPClient(api_key=args.api_key)
        print("✓ FMP API client initialized")
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        _screen(args, client)
    finally:
        # Market or RS data failures can stop the run before reports are written.
        stats = client.get_api_stats()
        print(f"FMP request attempts: {stats['api_calls_made']} (including retries and fallbacks)")
        print(f"  Cache entries: {stats['cache_entries']}")


def _screen(args, client):
    # Determine universe
    if args.universe:
        universe = args.universe[: args.max_candidates]
        print(f"✓ Custom universe: {len(universe)} stocks")
    else:
        universe = DEFAULT_UNIVERSE[: args.max_candidates]
        print(f"✓ Default universe (S&P 500 top {len(universe)}): {len(universe)} stocks")

    # Cold cache, distinct symbols, first available quarter, no retries or fallbacks.
    # M uses two quotes and one history. L reuses that history for the default benchmark.
    shared = 4 if not args.disable_rs and args.rs_benchmark != "^GSPC" else 3
    # Profile, quote, two statements, 90 bars, ownership summary and top holders,
    # plus 365 bars when RS is enabled.
    per_stock = 7 if args.disable_rs else 8
    estimated = shared + len(universe) * per_stock
    print(
        f"Estimated FMP requests: {estimated} ({shared} shared + {len(universe)} × {per_stock} "
        "per stock on first success). Extra quarter checks, fallbacks and retries can add requests."
    )
    print()

    # Step 1: Calculate market direction (M component) once for all stocks
    print("Step 1: Analyzing Market Direction (M Component)")
    print("-" * 60)

    sp500_quote = client.get_quote("^GSPC")
    vix_quote = client.get_quote("^VIX")

    if not sp500_quote:
        print("ERROR: Unable to fetch S&P 500 data", file=sys.stderr)
        sys.exit(_emit_zero_result("market_quote_fetch_failed"))

    # Fetch ^GSPC historical prices for the M component. ^GSPC must remain the
    # benchmark for the M component to keep scale consistent with the ^GSPC quote
    # (see test_canslim_fixes.py::TestBenchmarkScaleConsistency).
    print("Fetching ^GSPC 52-week data for M component (EMA)...")
    market_sp500_historical = client.get_historical_prices("^GSPC", days=365)
    market_history_error = (
        getattr(client, "_last_error", None) if not market_sp500_historical else None
    )
    if market_sp500_historical and market_sp500_historical.get("historical"):
        market_days = len(market_sp500_historical.get("historical", []))
        print(f"✓ ^GSPC historical data: {market_days} days")
    else:
        print("⚠️  ^GSPC historical data unavailable - M component will use EMA fallback")

    # Resolve the L component's benchmark fetch. When the user kept the default
    # ^GSPC, reuse the already-fetched series (FMPClient cache also covers this,
    # but the explicit reuse here documents the intent). When --disable-rs is
    # set, skip the benchmark fetch entirely.
    rs_benchmark_historical = None
    rs_benchmark_error = None
    if not args.disable_rs:
        if args.rs_benchmark == "^GSPC":
            rs_benchmark_historical = market_sp500_historical
            rs_benchmark_error = market_history_error
        else:
            print(
                f"Fetching {args.rs_benchmark} 52-week data for L component (Relative Strength)..."
            )
            rs_benchmark_historical = client.get_historical_prices(args.rs_benchmark, days=365)
            rs_benchmark_error = (
                getattr(client, "_last_error", None) if not rs_benchmark_historical else None
            )
            if rs_benchmark_historical and rs_benchmark_historical.get("historical"):
                rs_days = len(rs_benchmark_historical.get("historical", []))
                print(f"✓ {args.rs_benchmark} historical data: {rs_days} days")
            else:
                print(
                    f"⚠️  {args.rs_benchmark} historical data unavailable - "
                    "L component will fall back to absolute performance with 20% penalty"
                )
    else:
        print("⚠️  --disable-rs set: L component will be fixed at neutral 50 (no RS fetch)")

    # Calculate M component using real ^GSPC historical prices for accurate EMA
    market_sp500_list = (
        market_sp500_historical.get("historical", []) if market_sp500_historical else []
    )
    market_data = calculate_market_direction(
        sp500_quote=sp500_quote[0],
        sp500_prices=market_sp500_list if market_sp500_list else None,
        vix_quote=vix_quote[0] if vix_quote else None,
    )

    if market_data.get("error"):
        market_data["evaluation_unavailable_reason"] = market_history_error or "missing_data"

    # A quote without a usable price is as unusable as no quote: fail closed rather
    # than rank candidates on a fabricated neutral M score.
    if market_data.get("sp500_price") is None:
        print(
            f"ERROR: Unable to determine market direction: {market_data.get('error')}",
            file=sys.stderr,
        )
        sys.exit(_emit_zero_result("market_quote_missing_required_field:price"))

    print(f"S&P 500: ${market_data['sp500_price']:.2f}")
    _dist = market_data.get("distance_from_ema_pct")
    if isinstance(_dist, (int, float)):
        print(f"Distance from 50-EMA: {_dist:+.2f}%")
    else:
        print("Distance from 50-EMA: N/A (insufficient history)")
    print(f"Trend: {market_data['trend']}")
    print(f"M Score: {market_data['score']}/100")
    print(f"Interpretation: {market_data['interpretation']}")

    if market_data.get("warning"):
        print()
        print(f"⚠️  WARNING: {market_data['warning']}")
        if market_data["score"] == 0:
            print("    Consider raising cash allocation. CANSLIM doesn't work in bear markets.")

    print()

    # Step 2: Progressive filtering and analysis
    print(f"Step 2: Analyzing {len(universe)} Stocks")
    print("-" * 60)

    results = []
    not_evaluated: dict[str, str] = {}
    sessions: dict[str, str] = {}
    rs_price_diagnostics = []
    for symbol in universe:
        analysis = analyze_stock(
            symbol,
            client,
            market_data,
            rs_benchmark_historical=rs_benchmark_historical,
            rs_benchmark=args.rs_benchmark,
            disable_rs=args.disable_rs,
            rs_price_diagnostics=rs_price_diagnostics,
            not_evaluated=not_evaluated,
            rs_benchmark_error=rs_benchmark_error,
            sessions=sessions,
        )
        if analysis:
            results.append(analysis)

    # Every symbol counts once; fallback-ranked rows still have unavailable evidence.
    analyzed = {stock.get("symbol") for stock in results}
    outcomes = {
        symbol: not_evaluated.get(symbol, None if symbol in analyzed else "invalid_data")
        for symbol in universe
    }
    coverage = _load_coverage().build_evaluation_coverage(outcomes)
    requested = args.universe or DEFAULT_UNIVERSE

    print()
    print(f"✓ Successfully analyzed {len(results)} stocks")
    print()

    if not results and rs_price_diagnostics:
        print("No rankable results: RS price data gaps prevented evaluation.", file=sys.stderr)
        _write_optional_observations(args, requested, outcomes, results, sessions, coverage)
        sys.exit(_emit_zero_result("incomplete_evaluation"))

    # Step 3: Rank by composite score
    print("Step 3: Ranking Results")
    print("-" * 60)

    results.sort(key=lambda x: x["composite_score"], reverse=True)

    # Display top 5
    print("Top 5 Stocks:")
    for i, stock in enumerate(results[:5], 1):
        print(f"  {i}. {stock['symbol']:6} - {stock['composite_score']:5.1f} ({stock['rating']})")

    print()

    # Step 4: Generate reports
    print("Step 4: Generating Reports")
    print("-" * 60)

    os.makedirs(args.output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_file = os.path.join(args.output_dir, f"canslim_screener_{timestamp}.json")
    md_file = os.path.join(args.output_dir, f"canslim_screener_{timestamp}.md")

    metadata = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S UTC"),
        "schema_version": "3.1",
        "phase": "3.1 (7 components - FULL CANSLIM with multi-period RS)",
        "components_included": ["C", "A", "N", "S", "L", "I", "M"],
        "candidates_analyzed": len(results),
        "universe_size": len(universe),
        "fmp_requests": {
            "estimated": estimated,
            "attempted": client.get_api_stats()["api_calls_made"],
        },
        "screening_options": {
            "rs_benchmark": args.rs_benchmark,
            "rs_disabled": args.disable_rs,
        },
        "market_condition": {
            "trend": market_data["trend"],
            "M_score": market_data["score"],
            "warning": market_data.get("warning"),
            # Set when the M score is a neutral fallback rather than a measured trend.
            "error": market_data.get("error"),
        },
    }

    if rs_price_diagnostics:
        metadata["rs_price_gap_exclusions"] = rs_price_diagnostics

    # Limit to top N for report
    top_results = results[: args.top]

    generate_json_report(top_results, metadata, json_file, evaluation_coverage=coverage)
    generate_markdown_report(top_results, metadata, md_file, evaluation_coverage=coverage)

    print()
    print("=" * 60)
    print("✓ CANSLIM Screening Complete")
    print("=" * 60)
    print(
        f"  Evaluation coverage: {coverage['evaluated']}/{coverage['universe_size']} "
        f"({coverage['verdict']})"
    )
    print(f"  JSON Report: {json_file}")
    print(f"  Markdown Report: {md_file}")
    _write_optional_observations(args, requested, outcomes, results, sessions, coverage)
    print()

    # No symbol could be evaluated: the reports above are written, but this is a data
    # failure, not a quiet day.
    if not results:
        sys.exit(_emit_zero_result("incomplete_evaluation"))


if __name__ == "__main__":
    main()
