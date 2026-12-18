#!/usr/bin/env python3
"""
Institutional Flow Tracker - Main Screening Script

Screens for stocks with significant institutional ownership changes by reading
FMP's aggregate 13F summary (institutional-ownership/symbol-positions-summary).
Identifies stocks where smart money is accumulating or distributing.

Reliability is graded from FMP's coverage signals (holder breadth + whether a
comparable prior quarter exists) via data_quality.coverage_grade.

Usage:
    python3 track_institutional_flow.py --limit 100 --min-change-percent 10
    python3 track_institutional_flow.py --sector Technology --min-institutions 20
    python3 track_institutional_flow.py --api-key YOUR_KEY --output results.json

Requirements:
    - FMP API key (set FMP_API_KEY environment variable or pass --api-key)
    - Access to the company screener and 13F institutional ownership data.
      Allow one screener request, one or more quarterly summary requests
      per stock and a top holders request when a summary is available.
"""

import argparse
import datetime
import json
import os
import sys
from typing import Optional

from fmp_client import FMPClient

# Add scripts directory to path for data_quality import
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _report_provenance import capture, documented  # noqa: E402
from data_quality import (
    coverage_grade,
    current_quarter,
    deduplicate_share_classes,
    is_tradable_stock,
    iter_quarters,
    normalize_holder,
    quarter_end_date,
)

# ZERO_RESULT_REASON -> exit code. One `ZERO_RESULT_REASON=<code>` line goes to stderr when a
# screening run ends with no stock; an unknown reason falls back to exit 1. Same convention as
# vcp-screener (docs/dev/provider-contracts.md).
_ZERO_RESULT_REASONS = {
    "universe_fetch_failed": 1,
    "universe_empty": 1,
    "universe_missing_required_field:symbol": 1,
    "universe_missing_required_field:sector": 1,
    "incomplete_evaluation": 1,
    "no_ownership_data": 1,
    "no_stocks_in_sector": 0,
    "no_tradable_stocks": 0,
    "no_stocks_meeting_criteria": 0,
}


def _emit_zero_result(reason: str) -> int:
    """Print the single machine-readable reason line to stderr; return its exit code."""
    print(f"ZERO_RESULT_REASON={reason}", file=sys.stderr)
    return _ZERO_RESULT_REASONS.get(reason, 1)


def _has_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def explain_empty_universe(fetched_ok: bool, rows: list, sector: Optional[str]) -> Optional[str]:
    """Reason code when the screener universe cannot yield any stock, else None.

    Value-based: a field counts as present only if at least one row carries a usable value
    for it, so a renamed or nulled column is told apart from rows the filters rejected.
    """
    if not fetched_ok:
        return "universe_fetch_failed"
    if not rows:
        return "universe_empty"
    dict_rows = [r for r in rows if isinstance(r, dict)]
    if not any(_has_text(r.get("symbol")) for r in dict_rows):
        return "universe_missing_required_field:symbol"
    if sector and not any(_has_text(r.get("sector")) for r in dict_rows):
        return "universe_missing_required_field:sector"
    return None


def explain_empty_analysis(stats: dict) -> str:
    """Reason code for a run whose analyzed stocks all ended without a result.

    Decided from how many stocks reached a decision: a stock whose 13F summary fetch failed
    never did, so any such failure makes the run incomplete rather than quiet.
    """
    if stats["failed"]:
        return "incomplete_evaluation"
    if not stats["with_summary"]:
        return "no_ownership_data"
    return "no_stocks_meeting_criteria"


class InstitutionalFlowTracker:
    """Track institutional ownership changes across stocks.

    HTTP/auth/retry live in the vendored ``fmp_client.py`` (generated,
    Issue #495). The client sends the apikey via header, so the key never
    appears in a URL — including any URL embedded in a raised exception
    message (the same guarantee the hand-rolled ``_get`` documented).
    """

    def __init__(self, api_key: str, as_of: Optional[datetime.date] = None):
        self.api_key = api_key
        self._fmp = FMPClient(api_key=api_key)
        self._as_of = as_of or datetime.date.today()
        # Cache of the most recent quarter that has filed 13F data, so we don't
        # re-probe the lag window for every symbol.
        self._latest_yq: Optional[tuple[int, int]] = None
        # Zero-result bookkeeping (Issue #969): why the last screen_stocks() run was empty,
        # whether the screener body was a list, and how each analyzed stock's 13F summary
        # fetch ended (found / clean no-data / provider failure).
        self.empty_reason: Optional[str] = None
        self.screener_ok = True
        self._summary_wellformed = True
        self._probe_outcomes: dict[tuple[int, int], bool] = {}
        self._summary_stats = {"with_summary": 0, "no_summary": 0, "failed": 0}

    def get_company_screener(
        self, market_cap_min: int = 1000000000, limit: int = 100
    ) -> list[dict]:
        """Get list of stocks meeting market cap criteria (/stable company-screener)."""
        data = self._fmp._institutional_get(
            "company-screener", marketCapMoreThan=market_cap_min, limit=limit
        )
        self.screener_ok = isinstance(data, list)
        return data if self.screener_ok else []

    def get_ownership_summary(self, symbol: str, year: int, quarter: int) -> Optional[dict]:
        """Get the aggregate 13F positions summary for one symbol/quarter.

        Same endpoint as ``FMPClient.get_13f_summary``, read raw so a well-formed answer (a
        list, possibly empty) can be told from None or an error body (Issue #969).
        """
        data = self._fmp._institutional_get(
            "institutional-ownership/symbol-positions-summary",
            symbol=symbol,
            year=year,
            quarter=quarter,
        )
        self._summary_wellformed = isinstance(data, list) and (
            not data or isinstance(data[0], dict)
        )
        return data[0] if self._summary_wellformed and data else None

    def latest_summary(
        self, symbol: str, max_lookback: int = 5
    ) -> tuple[Optional[int], Optional[int], Optional[dict]]:
        """Return (year, quarter, summary) for the most recent filed quarter.

        13F data lags the quarter end by ~45 days, so the current calendar
        quarter is usually not yet filed. Probe backward until a quarter with
        data is found, caching the result for subsequent symbols.
        """
        self._probe_outcomes = {}
        result = self._find_latest_summary(symbol, max_lookback)
        # Each quarter keeps the outcome of its last attempt, so a retry that recovers clears
        # an earlier failure. The stock is unevaluated for classification only if a quarter
        # newer than the one used ended failed (any failed quarter when none was used).
        used = (result[0], result[1]) if result[2] else None
        if any(
            not ok and (used is None or quarter > used)
            for quarter, ok in self._probe_outcomes.items()
        ):
            self._summary_stats["failed"] += 1
        else:
            self._summary_stats["with_summary" if result[2] else "no_summary"] += 1
        return result

    def _probe_summary(self, symbol: str, year: int, quarter: int) -> Optional[dict]:
        """One summary fetch; remember whether an empty result was not a well-formed answer.

        A list body, including a clean ``[]`` (no 13F filing for that quarter), is a decision.
        None, an error dict or any other shape leaves the stock unevaluated.
        """
        self._summary_wellformed = True
        summary = self.get_ownership_summary(symbol, year, quarter)
        self._probe_outcomes[(year, quarter)] = bool(summary) or self._summary_wellformed
        return summary

    def _find_latest_summary(
        self, symbol: str, max_lookback: int
    ) -> tuple[Optional[int], Optional[int], Optional[dict]]:
        if self._latest_yq is not None:
            summary = self._probe_summary(symbol, *self._latest_yq)
            if summary:
                return (*self._latest_yq, summary)

        y0, q0 = current_quarter(self._as_of)
        for year, quarter in iter_quarters(y0, q0, max_lookback):
            summary = self._probe_summary(symbol, year, quarter)
            if summary:
                self._latest_yq = (year, quarter)
                return (year, quarter, summary)
        return (None, None, None)

    def get_top_holders(self, symbol: str, year: int, quarter: int, limit: int = 10) -> list[dict]:
        """Get the top institutional holders (by market value) for a quarter.

        Reads page 0 of extract-analytics/holder, which the feed returns sorted
        by position size. Returns compact {name, shares, change, ...} records.
        """
        rows = self._fmp.get_institutional_holders(symbol, year, quarter, page=0)
        if not isinstance(rows, list):
            return []
        return [normalize_holder(r) for r in rows[:limit]]

    def calculate_ownership_metrics(
        self, symbol: str, company_name: str, market_cap: float
    ) -> Optional[dict]:
        """Calculate institutional ownership metrics for a stock.

        Reads FMP's aggregate summary (deltas reconciled server-side). Returns
        None for stocks graded C (no comparable prior quarter or breadth too
        thin to rank).
        """
        year, quarter, summary = self.latest_summary(symbol)
        if not summary:
            return None

        investors = summary.get("investorsHolding", 0) or 0
        last_investors = summary.get("lastInvestorsHolding", 0) or 0
        grade = coverage_grade(investors, last_investors)

        # Skip stocks with insufficient coverage (grade C)
        if grade == "C":
            return None

        current_shares = summary.get("numberOf13Fshares", 0) or 0
        previous_shares = summary.get("lastNumberOf13Fshares", 0) or 0
        shares_change = summary.get("numberOf13FsharesChange")
        if shares_change is None:
            shares_change = current_shares - previous_shares
        pct_change = (shares_change / previous_shares * 100) if previous_shares > 0 else 0.0

        increased = summary.get("increasedPositions", 0) or 0
        reduced = summary.get("reducedPositions", 0) or 0
        new_positions = summary.get("newPositions", 0) or 0
        closed_positions = summary.get("closedPositions", 0) or 0
        unchanged = max(0, investors - increased - reduced - new_positions)

        institution_change = summary.get("investorsHoldingChange")
        if institution_change is None:
            institution_change = investors - last_investors

        prev_year, prev_quarter = list(iter_quarters(year, quarter, 2))[1]
        top_holders = self.get_top_holders(symbol, year, quarter, limit=10)

        return {
            "symbol": symbol,
            "company_name": company_name,
            "market_cap": market_cap,
            "current_quarter": summary.get("date") or quarter_end_date(year, quarter),
            "previous_quarter": quarter_end_date(prev_year, prev_quarter),
            "current_total_shares": current_shares,
            "previous_total_shares": previous_shares,
            "shares_change": shares_change,
            "percent_change": round(pct_change, 2),
            "current_institution_count": investors,
            "previous_institution_count": last_investors,
            "institution_count_change": institution_change,
            "buyers": increased,
            "sellers": reduced,
            "unchanged": unchanged,
            "new_positions": new_positions,
            "closed_positions": closed_positions,
            "ownership_percent": round(summary.get("ownershipPercent", 0) or 0, 2),
            "ownership_percent_change": round(summary.get("ownershipPercentChange", 0) or 0, 2),
            "top_holders": top_holders,
            "reliability_grade": grade,
        }

    def screen_stocks(
        self,
        min_market_cap: int = 1000000000,
        min_change_percent: float = 10.0,
        min_institutions: int = 10,
        sector: Optional[str] = None,
        top: int = 50,
        sort_by: str = "ownership_change",
        limit: int = 100,
    ) -> list[dict]:
        """Screen for stocks with significant institutional changes"""

        print(f"Fetching stocks with market cap >= ${min_market_cap:,}...")
        stocks = self.get_company_screener(market_cap_min=min_market_cap, limit=limit)
        self.empty_reason = None
        self._summary_stats = {"with_summary": 0, "no_summary": 0, "failed": 0}

        universe_reason = explain_empty_universe(self.screener_ok, stocks, sector)
        if universe_reason:
            print("No stocks found in screener")
            self.empty_reason = universe_reason
            return []

        # Skip malformed rows (not an object, or no text symbol); the check above
        # guarantees at least one usable row remains.
        usable = [s for s in stocks if isinstance(s, dict) and _has_text(s.get("symbol"))]
        if len(usable) < len(stocks):
            print(f"Skipped {len(stocks) - len(usable)} malformed screener rows")
        stocks = usable

        # Filter by sector if specified (a non-text sector never matches)
        if sector:
            stocks = [
                s
                for s in stocks
                if isinstance(s.get("sector"), str) and s["sector"].lower() == sector.lower()
            ]
            print(f"Filtered to {len(stocks)} stocks in {sector} sector")
            if not stocks:
                self.empty_reason = "no_stocks_in_sector"

        # Filter out ETFs and non-tradable stocks early (saves API calls)
        tradable_stocks = []
        for s in stocks:
            profile = {
                "symbol": s.get("symbol", ""),
                "companyName": s.get("companyName", ""),
                "isEtf": s.get("isEtf", False),
                "isFund": s.get("isFund", False),
                "isActivelyTrading": s.get("isActivelyTrading", True),
            }
            if is_tradable_stock(profile):
                tradable_stocks.append(s)

        skipped = len(stocks) - len(tradable_stocks)
        if skipped > 0:
            print(f"Skipped {skipped} ETFs/funds/inactive stocks")

        stocks = tradable_stocks
        if not stocks and not self.empty_reason:
            self.empty_reason = "no_tradable_stocks"
        print(f"Analyzing institutional ownership for {len(stocks)} stocks...")
        print("This may take a few minutes. Please wait...\n")

        results = []
        for i, stock in enumerate(stocks, 1):
            symbol = stock.get("symbol", "")
            company_name = stock.get("companyName", "")
            market_cap = stock.get("marketCap", 0)

            if i % 10 == 0:
                print(f"Progress: {i}/{len(stocks)} stocks analyzed...")

            # Rate limiting lives in the vendored client (0.3s between any
            # two FMP calls, Issue #495); the former fixed per-symbol sleep
            # is redundant and removed.

            metrics = self.calculate_ownership_metrics(symbol, company_name, market_cap)

            if metrics:
                # Apply filters
                if abs(metrics["percent_change"]) >= min_change_percent:
                    if metrics["current_institution_count"] >= min_institutions:
                        results.append(metrics)

        # Deduplicate share classes (BRK-A/B, GOOG/GOOGL, etc.)
        results = deduplicate_share_classes(results)

        print(f"\nFound {len(results)} stocks meeting criteria")
        if not results and not self.empty_reason:
            self.empty_reason = explain_empty_analysis(self._summary_stats)

        # Sort results
        if sort_by == "ownership_change":
            results.sort(key=lambda x: abs(x["percent_change"]), reverse=True)
        elif sort_by == "institution_count_change":
            results.sort(key=lambda x: abs(x["institution_count_change"]), reverse=True)

        return results[:top]

    def generate_report(self, results: list[dict], output_file: str = None, output_dir: str = None):
        """Generate markdown report from screening results"""

        if not results:
            print("No results to report")
            return

        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        report = f"""# Institutional Flow Analysis Report
**Generated:** {timestamp}
**Stocks Analyzed:** {len(results)}

## Summary

This report identifies stocks with significant institutional ownership changes based on FMP's
aggregate 13F summary data. Only stocks with **Grade A or B** coverage are included; Grade C
(no comparable prior quarter, or too few 13F holders to rank) is excluded.

### Key Findings

**Top Accumulators (Institutions Buying):**
"""

        # Top accumulators
        accumulators = [r for r in results if r["percent_change"] > 0][:10]
        if accumulators:
            report += "\n| Symbol | Company | Ownership Change | Grade | Institution Change | Top Holder |\n"
            report += (
                "|--------|---------|-----------------|-------|-------------------|------------|\n"
            )
            for r in accumulators:
                top_holder = r["top_holders"][0]["name"] if r["top_holders"] else "N/A"
                report += (
                    f"| {r['symbol']} | {r['company_name'][:30]} "
                    f"| **+{r['percent_change']}%** | {r['reliability_grade']} "
                    f"| +{r['institution_count_change']} | {top_holder[:30]} |\n"
                )
        else:
            report += "\nNo significant accumulation detected.\n"

        report += "\n**Top Distributors (Institutions Selling):**\n"

        # Top distributors
        distributors = [r for r in results if r["percent_change"] < 0][:10]
        if distributors:
            report += "\n| Symbol | Company | Ownership Change | Grade | Institution Change | Previously Top Holder |\n"
            report += "|--------|---------|-----------------|-------|-------------------|-----------------------|\n"
            for r in distributors:
                top_holder = r["top_holders"][0]["name"] if r["top_holders"] else "N/A"
                report += (
                    f"| {r['symbol']} | {r['company_name'][:30]} "
                    f"| **{r['percent_change']}%** | {r['reliability_grade']} "
                    f"| {r['institution_count_change']} | {top_holder[:30]} |\n"
                )
        else:
            report += "\nNo significant distribution detected.\n"

        report += "\n## Detailed Results\n\n"

        for r in results[:20]:  # Top 20 detailed
            direction = "Accumulation" if r["percent_change"] > 0 else "Distribution"
            grade_label = f"Grade {r['reliability_grade']}"
            if r["reliability_grade"] == "B":
                grade_label += " (Reference Only)"

            report += f"""### {r["symbol"]} - {r["company_name"]}

**Signal:** {direction} ({r["percent_change"]:+.2f}% institutional ownership change)
**Data Reliability:** {grade_label} (institutional ownership: {r["ownership_percent"]:.1f}%)

**Metrics:**
- Market Cap: ${r["market_cap"]:,.0f}
- Current Quarter: {r["current_quarter"]}
- Institutions: {r["current_institution_count"]} (Increased: {r.get("buyers", "N/A")}, Reduced: {r.get("sellers", "N/A")}, New: {r.get("new_positions", "N/A")}, Closed: {r.get("closed_positions", "N/A")})
- Net Shares Change: {r["shares_change"]:+,.0f}
- Previous Total 13F Shares: {r["previous_total_shares"]:,.0f}

**Top 5 Current Holders:**
"""
            for i, holder in enumerate(r["top_holders"][:5], 1):
                report += f"{i}. {holder['name']}: {holder['shares']:,} shares (Change: {holder['change']:+,})\n"

            report += "\n---\n\n"

        report += """
## Methodology

### Data Source

Metrics come from FMP's aggregate 13F summary
(`institutional-ownership/symbol-positions-summary`), which reconciles
quarter-over-quarter deltas across all filing managers at source:

- **Net shares change / % change:** `numberOf13FsharesChange` vs prior quarter
- **Breadth:** number of 13F holders (`investorsHolding`) and its change
- **Buyers / Sellers / New / Closed:** managers that increased, reduced, newly
  opened, or closed positions

### Reliability Grades (coverage-based)

- **Grade A:** prior quarter present and >= 50 institutional holders -> dense, rankable
- **Grade B:** prior quarter present and >= 10 holders -> usable, reference only
- **Grade C:** no comparable prior quarter, or < 10 holders -> EXCLUDED

### Interpretation Guide

**Strong Accumulation (>15% increase):**
- Monitor for potential breakout
- Validate with fundamental analysis
- Consider initiating/adding to position

**Moderate Accumulation (7-15% increase):**
- Positive signal
- Combine with other analysis
- Watch for continuation

**Strong Distribution (>15% decrease):**
- Warning sign
- Re-evaluate thesis
- Consider trimming/exiting

**Moderate Distribution (7-15% decrease):**
- Early warning
- Monitor closely
- Tighten stop-loss

For detailed interpretation framework, see:
`institutional-flow-tracker/references/interpretation_framework.md`

---

**Data Source:** Financial Modeling Prep API (13F Filings, /stable)
**Note:** 13F data has ~45-day reporting lag. Use as confirming indicator, not real-time signal.
"""

        # Determine output path
        if output_file:
            output_path = output_file if output_file.endswith(".md") else f"{output_file}.md"
        else:
            filename = (
                f"institutional_flow_screening_{datetime.datetime.now().strftime('%Y%m%d')}.md"
            )
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)
                output_path = os.path.join(output_dir, filename)
            else:
                output_path = filename

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"\nReport saved to: {output_path}")

        return report


def _finish_empty_run(tracker: InstitutionalFlowTracker, results: list) -> None:
    """Emit the reason line for an empty screen and exit when its code is nonzero."""
    if results or not tracker.empty_reason:
        return
    code = _emit_zero_result(tracker.empty_reason)
    if code:
        sys.exit(code)


@capture
def main():
    parser = argparse.ArgumentParser(
        description="Track institutional ownership changes across stocks",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Screen top 50 stocks by institutional change (>10%)
  python3 track_institutional_flow.py --top 50 --min-change-percent 10

  # Focus on Technology sector
  python3 track_institutional_flow.py --sector Technology --min-institutions 20

  # Limit the number of stocks to reduce API calls
  python3 track_institutional_flow.py --limit 50 --min-change-percent 5

  # Custom output directory
  python3 track_institutional_flow.py --output-dir reports/
        """,
    )

    parser.add_argument(
        "--api-key",
        type=str,
        default=os.getenv("FMP_API_KEY"),
        help="FMP API key (or set FMP_API_KEY environment variable)",
    )
    parser.add_argument(
        "--top", type=int, default=50, help="Number of top stocks to return (default: 50)"
    )
    parser.add_argument(
        "--min-change-percent",
        type=float,
        default=10.0,
        help="Minimum %% change in institutional ownership (default: 10.0)",
    )
    parser.add_argument(
        "--min-market-cap",
        type=int,
        default=1000000000,
        help="Minimum market cap in dollars (default: 1B)",
    )
    parser.add_argument(
        "--sector", type=str, help="Filter by specific sector (e.g., Technology, Healthcare)"
    )
    parser.add_argument(
        "--min-institutions",
        type=int,
        default=10,
        help="Minimum number of institutional holders (default: 10)",
    )
    parser.add_argument(
        "--sort-by",
        type=str,
        choices=["ownership_change", "institution_count_change"],
        default="ownership_change",
        help="Sort results by metric (default: ownership_change)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Number of stocks to fetch from screener (default: 100). "
        "Lower values reduce API calls.",
    )
    parser.add_argument("--output", type=str, help="Output file path for JSON results")
    parser.add_argument(
        "--output-dir",
        type=str,
        default="reports/",
        help="Output directory for reports (default: reports/)",
    )

    args = parser.parse_args()

    # Validate API key
    if not args.api_key:
        print("Error: FMP API key required", file=sys.stderr)
        print("Set FMP_API_KEY environment variable or pass --api-key argument", file=sys.stderr)
        print(
            "Get free API key at: https://financialmodelingprep.com/developer/docs", file=sys.stderr
        )
        sys.exit(1)

    # Initialize tracker
    tracker = InstitutionalFlowTracker(args.api_key)

    # Run screening
    results = tracker.screen_stocks(
        min_market_cap=args.min_market_cap,
        min_change_percent=args.min_change_percent,
        min_institutions=args.min_institutions,
        sector=args.sector,
        top=args.top,
        sort_by=args.sort_by,
        limit=args.limit,
    )

    # Save JSON results if requested
    if args.output:
        json_output = args.output if args.output.endswith(".json") else f"{args.output}.json"
        if args.output_dir:
            os.makedirs(args.output_dir, exist_ok=True)
            json_output = os.path.join(args.output_dir, os.path.basename(json_output))
        with open(json_output, "w", encoding="utf-8") as f:
            json.dump(documented(results), f, indent=2)
        print(f"JSON results saved to: {json_output}")

    # Generate markdown report
    tracker.generate_report(results, output_dir=args.output_dir)

    # Print summary
    if results:
        print("\n" + "=" * 80)
        print("TOP 10 INSTITUTIONAL FLOW CHANGES (Grade A/B only)")
        print("=" * 80)
        print(f"{'Symbol':<8} {'Company':<25} {'Change':>10} {'Grade':>6} {'Institutions':>12}")
        print("-" * 80)
        for r in results[:10]:
            print(
                f"{r['symbol']:<8} {r['company_name'][:25]:<25} "
                f"{r['percent_change']:>9.2f}% {r['reliability_grade']:>5} "
                f"{r['institution_count_change']:>+11d}"
            )

    _finish_empty_run(tracker, results)


if __name__ == "__main__":
    main()
