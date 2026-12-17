#!/usr/bin/env python3
"""
FTD Detector - Main Orchestrator

Detects Follow-Through Day (FTD) signals for market bottom confirmation
using William O'Neil's methodology with dual-index tracking.

Usage:
    python3 ftd_detector.py --api-key YOUR_KEY
    python3 ftd_detector.py  # uses FMP_API_KEY env var
    python3 ftd_detector.py --input-dir DIR  # no key: data saved to files
                                             # (see references/offline_snapshot.md)

Output:
    - JSON: ftd_detector_YYYY-MM-DD_HHMMSS.json
    - Markdown: ftd_detector_YYYY-MM-DD_HHMMSS.md
"""

import argparse
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(__file__))

from _market_calendar import CalendarDependencyMissingError, CalendarUnavailableError
from _price_bars import read_price
from _report_provenance import capture, documented  # noqa: E402
from fmp_client import FMPClient
from post_ftd_monitor import assess_post_ftd_health
from rally_tracker import get_market_state
from report_generator import generate_json_report, generate_markdown_report
from snapshot_client import SnapshotClient, SnapshotInputError

# Sessions fetched per symbol. The rally tracker replays the whole history, so a
# confirmed FTD survives while its uptrend lasts. One request per symbol: the
# API call count does not depend on this value.
FETCH_SESSIONS = 500


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="FTD Detector - Follow-Through Day Bottom Confirmation"
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--api-key", help="FMP API key (defaults to FMP_API_KEY environment variable)"
    )
    source.add_argument(
        "--input-dir",
        help=(
            "Read saved data instead of calling the FMP API (no key needed): "
            "history/<SYMBOL>.csv|.json and optional quote/<SYMBOL>.json. "
            "See references/offline_snapshot.md"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default="reports",
        help="Output directory for reports (default: reports/)",
    )
    parser.add_argument(
        "--nasdaq-symbol",
        choices=("^IXIC", "QQQ"),
        default="^IXIC",
        help="Nasdaq Composite (default), or explicit Nasdaq-100 ETF proxy",
    )
    args = parser.parse_args()
    if args.input_dir is not None and not args.input_dir.strip():
        parser.error("--input-dir is empty; pass the snapshot directory")
    return args


@capture
def main():
    args = parse_arguments()

    print("=" * 70)
    print("FTD Detector - Follow-Through Day Bottom Confirmation")
    print("O'Neil Rally Attempt + FTD State Machine (Dual Index)")
    print("=" * 70)
    print()

    if args.input_dir:
        try:
            client = SnapshotClient(args.input_dir)
        except SnapshotInputError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)
        print(f"Offline snapshot mode: reading {args.input_dir} (no API calls)")
    else:
        # Initialize FMP client
        try:
            client = FMPClient(api_key=args.api_key)
            print("FMP API client initialized")
        except ValueError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)

    try:
        _run(args, client)
    except SnapshotInputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


def _fetch_market_data(args, client):
    """Step 1: fetch both indexes' history and quotes (4 API calls or snapshot reads)."""

    # ========================================================================
    # Step 1: Fetch Market Data (4 API calls)
    # ========================================================================
    print()
    print("Step 1: Fetching Market Data")
    print("-" * 70)

    # S&P 500 history (FETCH_SESSIONS trading days; the state machine replays all of it)
    print("  Fetching S&P 500 history...", end=" ", flush=True)
    sp500_history_data = client.get_historical_prices("^GSPC", days=FETCH_SESSIONS)
    sp500_history = sp500_history_data.get("historical", []) if sp500_history_data else []
    if sp500_history:
        print(f"OK ({len(sp500_history)} days)")
    else:
        print("FAILED")
        print("ERROR: Cannot proceed without S&P 500 data", file=sys.stderr)
        if args.input_dir:
            print(
                "  Expected history/^GSPC.csv or history/^GSPC.json in the snapshot directory",
                file=sys.stderr,
            )
        sys.exit(1)

    nasdaq_symbol = args.nasdaq_symbol
    nasdaq_label = (
        "Nasdaq Composite (^IXIC)" if nasdaq_symbol == "^IXIC" else "QQQ (Nasdaq-100 ETF proxy)"
    )
    # Price and volume always come from the same selected instrument.
    print(f"  Fetching {nasdaq_label} history...", end=" ", flush=True)
    qqq_history_data = client.get_historical_prices(nasdaq_symbol, days=FETCH_SESSIONS)
    qqq_history = qqq_history_data.get("historical", []) if qqq_history_data else []
    if qqq_history:
        print(f"OK ({len(qqq_history)} days)")
    else:
        print("WARN - NASDAQ data unavailable, using S&P 500 only")

    # S&P 500 quote (for current price)
    print("  Fetching S&P 500 quote...", end=" ", flush=True)
    sp500_quote_list = client.get_quote("^GSPC")
    sp500_quote = sp500_quote_list[0] if sp500_quote_list else None
    if sp500_quote:
        print(f"OK (${sp500_quote.get('price', 0):.2f})")
    else:
        print("WARN - Using historical close as current price")

    # QQQ quote
    print(f"  Fetching {nasdaq_label} quote...", end=" ", flush=True)
    qqq_quote_list = client.get_quote(nasdaq_symbol)
    qqq_quote = qqq_quote_list[0] if qqq_quote_list else None
    if qqq_quote:
        print(f"OK (${qqq_quote.get('price', 0):.2f})")
    else:
        print("WARN - Using historical close as current price")

    if args.input_dir:
        _warn_short_snapshot(client, sp500_history, qqq_history)

    print()

    return sp500_history, qqq_history, sp500_quote, qqq_quote, nasdaq_label


def _run(args, client):
    sp500_history, qqq_history, sp500_quote, qqq_quote, nasdaq_label = _fetch_market_data(
        args, client
    )

    nasdaq_symbol = args.nasdaq_symbol
    # ========================================================================
    # Step 2: Run State Machine (Rally Tracker)
    # ========================================================================
    print("Step 2: Analyzing Market State")
    print("-" * 70)

    try:
        # A bar dated after today (New York) is a provider error, not a session (#921)
        as_of = datetime.now(ZoneInfo("America/New_York")).date().isoformat()
        market_state = get_market_state(
            sp500_history, qqq_history, nasdaq_label=nasdaq_label, as_of=as_of
        )
    except CalendarDependencyMissingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    except CalendarUnavailableError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    market_state["nasdaq"]["index"] = nasdaq_label
    sp500_state = market_state["sp500"]["state"]
    nasdaq_state = market_state["nasdaq"]["state"]
    combined = _combined_label(market_state)

    print(f"  S&P 500 State: {sp500_state}")
    print(f"  NASDAQ State:  {nasdaq_state}")
    print(f"  Combined:      {combined}")

    # Print swing low info if found
    for label, idx_data in [("S&P 500", market_state["sp500"]), ("NASDAQ", market_state["nasdaq"])]:
        swing = idx_data.get("swing_low")
        if swing:
            print(
                f"  {label} Swing Low: {swing['swing_low_date']} "
                f"(${swing['swing_low_price']:.2f}, "
                f"{swing['decline_pct']:.1f}% decline)"
            )
        rally = idx_data.get("rally_attempt")
        if rally and rally.get("day1_date"):
            print(f"  {label} Rally Day 1: {rally['day1_date']} (Day {rally['current_day_count']})")

    print()

    # ========================================================================
    # Step 3: Post-FTD Health Assessment
    # ========================================================================
    print("Step 3: Post-FTD Health Assessment")
    print("-" * 70)

    # Convert to chronological for post-FTD analysis
    sp500_chrono = list(reversed(sp500_history))
    nasdaq_chrono = list(reversed(qqq_history)) if qqq_history else []

    try:
        market_state = assess_post_ftd_health(market_state, sp500_chrono, nasdaq_chrono)
    except CalendarDependencyMissingError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    except CalendarUnavailableError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    quality = market_state.get("quality_score", {})
    print(f"  Quality Score: {quality.get('total_score', 0)}/100")
    print(f"  Signal: {quality.get('signal', 'N/A')}")
    print(f"  Guidance: {quality.get('guidance', 'N/A')}")
    print(f"  Exposure Range: {quality.get('exposure_range', 'N/A')}")

    # Power trend
    pt = market_state.get("power_trend", {})
    if pt and "power_trend" in pt and pt["power_trend"] is None:
        print(f"  Power Trend: Unavailable ({pt.get('reason', 'data gap')})")
    elif pt:
        print(
            f"  Power Trend: {'YES' if pt.get('power_trend') else 'No'} "
            f"({pt.get('conditions_met', 0)}/3 conditions)"
        )

    # Post-FTD distribution
    dist = market_state.get("post_ftd_distribution", {})
    if dist and dist.get("data_gap"):
        print(f"  Post-FTD Distribution Days: Unavailable ({dist.get('reason', 'data gap')})")
    elif dist:
        print(
            f"  Post-FTD Distribution Days: {dist.get('distribution_count', 0)} "
            f"(monitored {dist.get('days_monitored', 0)} days)"
        )

    if market_state.get("data_gap"):
        for label, key in (("S&P 500", "sp500"), ("NASDAQ", "nasdaq")):
            if market_state[key].get("data_gap"):
                print(f"  {label}: {market_state[key].get('error')}")

    # Invalidation
    inv = market_state.get("ftd_invalidation", {})
    if inv and inv.get("invalidated"):
        print(
            f"  FTD INVALIDATED on {inv.get('invalidation_date')} "
            f"({inv.get('days_after_ftd')} days after FTD)"
        )

    print()

    # ========================================================================
    # Step 4: Generate Reports
    # ========================================================================
    print("Step 4: Generating Reports")
    print("-" * 70)

    analysis = {
        "metadata": {
            "schema_version": 2,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "api_calls": client.get_api_stats(),
            "instruments": {
                "sp500": {"symbol": "^GSPC", "kind": "index"},
                "nasdaq": {
                    "symbol": nasdaq_symbol,
                    "label": nasdaq_label,
                    "kind": "index" if nasdaq_symbol == "^IXIC" else "etf_proxy",
                },
            },
            "index_prices": {
                "sp500": sp500_quote.get("price", 0)
                if sp500_quote
                else (read_price(sp500_history[0], "close") if sp500_history else None),
                "nasdaq": qqq_quote.get("price", 0)
                if qqq_quote
                else (read_price(qqq_history[0], "close") if qqq_history else None),
            },
        },
        "market_state": {
            "combined_state": market_state["combined_state"],
            "market_status": market_state.get("market_status"),
            "dual_confirmation": market_state["dual_confirmation"],
            "ftd_index": market_state.get("ftd_index"),
            # Downstream consumers (stanley-druckenmiller) read market_state only
            "data_gap": bool(market_state.get("data_gap")),
        },
        "data_gap": bool(market_state.get("data_gap")),
        "data_quality": market_state.get("data_quality", {}),
        "sp500": _serialize_index(market_state["sp500"]),
        "nasdaq": _serialize_index(market_state["nasdaq"]),
        "quality_score": quality,
        "post_ftd_distribution": market_state.get("post_ftd_distribution", {}),
        "ftd_invalidation": market_state.get("ftd_invalidation", {}),
        "power_trend": market_state.get("power_trend", {}),
    }
    if market_state.get("session_mismatch"):
        analysis["market_state"]["session_mismatch"] = market_state["session_mismatch"]
        for key in ("sp500", "nasdaq"):
            analysis[key]["last_session_date"] = market_state["session_mismatch"][key]
    if args.input_dir:
        analysis["metadata"]["data_source"] = client.describe()

    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    os.makedirs(args.output_dir, exist_ok=True)
    json_file = os.path.join(args.output_dir, f"ftd_detector_{timestamp}.json")
    md_file = os.path.join(args.output_dir, f"ftd_detector_{timestamp}.md")

    generate_json_report(documented(analysis), json_file)
    generate_markdown_report(analysis, md_file)

    print()
    print("=" * 70)
    print("FTD Detection Complete")
    print("=" * 70)
    print(f"  Combined State: {_combined_label(market_state)}")
    print(f"  Quality Score: {quality.get('total_score', 0)}/100 ({quality.get('signal', 'N/A')})")
    print(f"  JSON Report: {json_file}")
    print(f"  Markdown Report: {md_file}")
    print()

    stats = client.get_api_stats()
    print("API Usage:")
    print(f"  API calls made: {stats['api_calls_made']}")
    print(f"  Cache entries: {stats['cache_entries']}")
    print()


def _warn_short_snapshot(client, sp500_history, qqq_history):
    """Say when a snapshot is shorter or older than what the live run would see."""
    for label, history in (("S&P 500", sp500_history), ("Nasdaq", qqq_history)):
        if history and len(history) < FETCH_SESSIONS:
            print(
                f"  NOTE: {label} snapshot has {len(history)} sessions; the API run "
                f"replays {FETCH_SESSIONS}. Cycles older than the file are not replayed."
            )
    today = datetime.now(ZoneInfo("America/New_York")).date()
    for symbol, latest in client.describe()["latest_bar_date"].items():
        age = (today - datetime.fromisoformat(latest).date()).days
        print(
            f"  {symbol} latest bar: {latest}" + (f" (WARNING: {age} days old)" if age > 4 else "")
        )


def _combined_label(market_state: dict) -> str:
    """Console label; a gapped run's NO_SIGNAL means "unavailable", not "uptrend"."""
    if market_state.get("data_gap"):
        return f"{market_state['combined_state']} (data gap — state unavailable)"
    return market_state["combined_state"]


def _serialize_index(idx_data: dict) -> dict:
    """Serialize index analysis for JSON output, removing large rally_days lists."""
    result = {
        "index": idx_data.get("index"),
        "state": idx_data.get("state"),
        "market_status": idx_data.get("market_status"),
        "ftd_lifecycle": idx_data.get("ftd_lifecycle"),
        "current_price": idx_data.get("current_price"),
        "lookback_high": idx_data.get("lookback_high"),
        "correction_depth_pct": idx_data.get("correction_depth_pct"),
        "data_quality": idx_data.get("data_quality", {}),
    }
    # Only present when the analysis failed (e.g. "Insufficient data" or a data gap)
    if idx_data.get("error"):
        result["error"] = idx_data["error"]
    if idx_data.get("data_gap"):
        result["data_gap"] = True

    swing = idx_data.get("swing_low")
    if swing:
        result["swing_low"] = {
            "date": swing.get("swing_low_date"),
            "price": swing.get("swing_low_price"),
            "decline_pct": swing.get("decline_pct"),
            "down_days": swing.get("down_days"),
            "recent_high_date": swing.get("recent_high_date"),
            "recent_high_price": swing.get("recent_high_price"),
        }

    rally = idx_data.get("rally_attempt")
    if rally:
        result["rally_attempt"] = {
            "day1_date": rally.get("day1_date"),
            "day1_low": rally.get("day1_low"),
            "reference_low": rally.get("reference_low"),
            "reference_low_date": rally.get("reference_low_date"),
            "reset_count": rally.get("reset_count", 0),
            "prior_ftd_events": rally.get("prior_ftd_events", []),
            "current_day_count": rally.get("current_day_count"),
            "invalidated": rally.get("invalidated"),
            "invalidation_reason": rally.get("invalidation_reason"),
            "end_reason": rally.get("end_reason"),
        }

    cycle = idx_data.get("cycle")
    if cycle:
        result["cycle"] = cycle

    ftd = idx_data.get("ftd")
    if ftd:
        result["ftd"] = {
            "ftd_detected": ftd.get("ftd_detected"),
            "ftd_date": ftd.get("ftd_date"),
            "ftd_day_number": ftd.get("ftd_day_number"),
            "ftd_low": ftd.get("ftd_low"),
            "gain_pct": ftd.get("gain_pct"),
            "gain_tier": ftd.get("gain_tier"),
            "volume_reference": ftd.get("volume_reference"),
            "volume_above_avg": ftd.get("volume_above_avg"),
        }

    return result


if __name__ == "__main__":
    main()
