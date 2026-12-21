#!/usr/bin/env python3
"""
Dividend Growth Pullback Screener using FINVIZ + Financial Modeling Prep API

Two-stage screening approach:
1. FINVIZ Elite API: Pre-screen stocks with dividend growth + RSI criteria (fast, cost-effective)
2. FMP API: Detailed analysis of pre-screened candidates (comprehensive)

Screens for high-quality dividend growth stocks (12%+ dividend CAGR, 1.5%+ yield)
that are experiencing temporary pullbacks identified by RSI oversold conditions (RSI ≤40).

Usage:
    # Two-stage screening with FINVIZ (RECOMMENDED)
    python3 screen_dividend_growth_rsi.py --use-finviz

    # FMP-only screening (original method)
    python3 screen_dividend_growth_rsi.py

Environment variables:
    export FMP_API_KEY=your_fmp_key_here
    export FINVIZ_API_KEY=your_finviz_key_here  # Required for --use-finviz
"""

import argparse
import csv
import importlib.util
import io
import json
import math
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import requests
from _report_provenance import capture, documented
from dividend_history import annual_totals, regular_dividends

# Request exception messages can embed credential-bearing URLs. Log only their class.


class FINVIZClient:
    """Client for FINVIZ Elite API"""

    # FINVIZ moved the screener export here and requires type= from 2026-12-07 (#799).
    BASE_URL = "https://elite.finviz.com/export/screener"

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.session = requests.Session()

    def screen_stocks(self) -> set[str]:
        """
        Screen stocks using FINVIZ Elite API with predefined criteria

        Criteria for dividend growth pullback opportunities (Balanced):
        - Market cap: Mid-cap or higher
        - Dividend yield: 0.5-3% (captures dividend growers without REITs/utilities)
        - Dividend growth (3Y): 10%+ (we'll verify 12%+ with FMP)
        - EPS growth (3Y): 5%+ (positive earnings momentum)
        - Sales growth (3Y): 5%+ (positive revenue momentum)
        - RSI (14): Under 40 (oversold/pullback)
        - Geography: USA

        Returns:
            Set of stock symbols
        """
        # Build filter string in FINVIZ format: key_value,key_value,...
        # Balanced criteria: Div Growth 10%+, EPS/Sales Growth 5%+ (30-40 candidates expected)
        filters = "cap_midover,fa_div_0.5to3,fa_divgrowth_3yo10,fa_eps3years_o5,fa_sales3years_o5,geo_usa,ta_rsi_os40"

        params = {
            "type": "stocks",  # Required by /export/screener (#799)
            "v": "151",  # View type
            "f": filters,  # Filter conditions
            "ft": "4",  # File type: CSV export
            "auth": self.api_key,
        }

        try:
            print("Fetching pre-screened stocks from FINVIZ Elite API...", file=sys.stderr)
            print(
                "FINVIZ Filters: Div Yield 0.5-3%, Div Growth 10%+, EPS Growth 5%+, Sales Growth 5%+, RSI <40",
                file=sys.stderr,
            )
            response = self.session.get(self.BASE_URL, params=params, timeout=30)

            if response.status_code == 200:
                # Parse CSV response
                csv_content = response.content.decode("utf-8-sig")
                reader = csv.DictReader(io.StringIO(csv_content))

                symbols = set()
                for row in reader:
                    # FINVIZ CSV has 'Ticker' column
                    ticker = row.get("Ticker", "").strip()
                    if ticker:
                        symbols.add(ticker)

                print(f"✅ FINVIZ returned {len(symbols)} pre-screened stocks", file=sys.stderr)
                return symbols

            elif response.status_code == 401 or response.status_code == 403:
                print(
                    "ERROR: FINVIZ API authentication failed. Check your API key.", file=sys.stderr
                )
                print(f"Status code: {response.status_code}", file=sys.stderr)
                return set()
            else:
                print(f"ERROR: FINVIZ API request failed: {response.status_code}", file=sys.stderr)
                return set()

        except requests.exceptions.RequestException as e:
            print(f"ERROR: FINVIZ request exception: {type(e).__name__}", file=sys.stderr)
            return set()


from fmp_client import FMPClient as SharedFMPClient

_PLAN_RESTRICTION_MARKERS = (
    "http 402",
    "subscription",
    "legacy endpoint",
    "restricted endpoint",
    "premium query",
    "not available under your current",
)


# ZERO_RESULT_REASON -> exit code. One `ZERO_RESULT_REASON=<code>` line goes to stderr when a
# run ends with no qualified stocks; an unknown reason falls back to exit 1. Same convention as
# vcp-screener --universe-us (docs/dev/provider-contracts.md). The universe codes are specific
# to the FMP-only company-screener path; the evaluation-stage codes also apply to --use-finviz
# runs. FINVIZ pre-screen failures keep their existing ERROR exit 1.
_ZERO_RESULT_REASONS = {
    "universe_fetch_failed": 1,
    "universe_empty": 1,
    "universe_missing_required_field:symbol": 1,
    "universe_missing_required_field:price": 1,
    "incomplete_evaluation": 1,
    "all_candidates_rejected": 0,
}
_NO_ROWS = object()  # client did not record its universe (finviz mode, test doubles)


def _emit_zero_result(reason: str) -> int:
    """Print the single machine-readable reason line to stderr; return its exit code."""
    print(f"ZERO_RESULT_REASON={reason}", file=sys.stderr)
    return _ZERO_RESULT_REASONS.get(reason, 1)


def explain_empty_universe(rows) -> Optional[str]:
    """Reason code when the company-screener universe is unusable, else None.

    Value-based: a field counts as present only if at least one row carries a usable value
    for it, so a renamed or nulled column is told apart from rows the thresholds rejected.
    """
    if not isinstance(rows, list):
        return "universe_fetch_failed"
    if not rows:
        return "universe_empty"
    dict_rows = [r for r in rows if isinstance(r, dict)]
    has_symbol = any(isinstance(r.get("symbol"), str) and r["symbol"].strip() for r in dict_rows)
    if not has_symbol:
        return "universe_missing_required_field:symbol"
    if not any(_finite_number(r.get("price")) for r in dict_rows):
        return "universe_missing_required_field:price"
    return None


def _explain_empty_run(client, finviz_mode: bool, incomplete: bool) -> str:
    """Reason code for a run that ended with no qualified stocks."""
    if not finviz_mode:
        rows = getattr(client, "universe_rows", _NO_ROWS)
        reason = None if rows is _NO_ROWS else explain_empty_universe(rows)
        if reason:
            return reason
    return "incomplete_evaluation" if incomplete else "all_candidates_rejected"


def _positive_price(price) -> bool:
    return _finite_number(price) and price > 0


def _decide(decided: set, symbol, ok: bool) -> None:
    """Record that ``symbol`` was rejected by a named criterion on usable data."""
    decided.update([symbol] if ok else [])


def _dividend_reason(history, cagr, annual) -> Optional[str]:
    """Coverage reason when the dividend CAGR was not measured on usable data.

    Malformed payments or an unusable sum are invalid_data; an empty eligible history is
    missing_data; fewer than four eligible years (or no four consecutive years) is
    insufficient_history. Four consecutive eligible years with an unusable CAGR (overflow)
    are invalid_data. A finite CAGR returns None: the caller applies the threshold.
    """
    rows = regular_dividends(history, date.today(), completed_only=True)
    totals = None if rows is None else annual_totals(rows)
    if totals is None:
        return "invalid_data"
    if not rows:
        return "missing_data"
    if not (_finite_number(cagr) and _finite_number(annual) and annual > 0):
        years = sorted(totals)[-4:]
        if len(years) == 4 and years == list(range(years[0], years[0] + 4)):
            # Four consecutive eligible years exist, so the CAGR itself was unusable.
            return "invalid_data"
        return "insufficient_history"
    return None


def _record_empty_analysis(
    stats, results, client, finviz_mode: bool, expected: set, decided: set
) -> None:
    """After the analysis loop: record the reason code when no stock qualified.

    A symbol counts as evaluated only if it reached an explicit threshold decision; any
    expected symbol with neither a result nor a recorded rejection makes the run incomplete.
    """
    if results:
        return
    _set_zero_reason(stats, _explain_empty_run(client, finviz_mode, bool(expected - decided)))


def _set_zero_reason(stats: Optional[dict], reason: str) -> None:
    """Record why the run ended with no stocks, for the CLI to emit."""
    if stats is not None:
        stats["zero_result_reason"] = reason


def _load_coverage():
    """Load the vendored evaluation_coverage contract by path, under its own name."""
    name = "_dividend_growth_pullback_screener_evaluation_coverage"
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


def _fetch_reason(client, symbol=None) -> str:
    """Coverage reason for a fetch that returned nothing usable (#923)."""
    if getattr(client, "rate_limit_reached", False):
        return "rate_limited"
    # The endpoint breaker refuses without a request, leaving stale failure fields.
    skipped = getattr(client, "_skipped_symbols", None) or []
    if symbol and any(str(entry).endswith(f":{symbol}") for entry in skipped):
        return "provider_error"
    if _is_plan_restriction(getattr(client, "_last_error", None)):
        return "plan_gated"
    kind = getattr(client, "_last_failure_kind", None)
    if kind in {"transport", "http_4xx", "http_5xx", "http_429"}:
        return "provider_error"
    if kind in {"invalid_json", "response_contract"}:
        return "invalid_data"
    return "missing_data"


def _ordered_rows(payload, client, symbol, limit: int) -> tuple[list[dict], Optional[str]]:
    """Keep a contiguous prefix so an older row never replaces a malformed one.

    Capture the failure immediately, before a later fetch resets the client.
    A usable first income statement still supports the payout calculation.
    """
    if payload is None or payload == []:
        return [], _fetch_reason(client, symbol)
    if not isinstance(payload, list):
        return [], "invalid_data"
    rows = payload[:limit]
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            return rows[:index], "invalid_data"
    return rows, None


def _metrics_evidence_reason(key_metrics: list[dict], fetch_reason: Optional[str]) -> Optional[str]:
    """Check the raw inputs before score fallbacks replace unavailable values."""
    if fetch_reason:
        return fetch_reason
    for field in ("roe", "netProfitMargin", "peRatio", "pbRatio"):
        value = key_metrics[0].get(field)
        if value is None:
            return "missing_data"
        if not _finite_number(value):
            return "invalid_data"
        if field in ("roe", "netProfitMargin") and not _finite_number(value * 100):
            return "invalid_data"
    return None


def _growth_evidence_reason(income_stmts: list[dict], fetch_reason: Optional[str]) -> Optional[str]:
    """None when revenue and EPS growth were measured, else why they were not.

    A CAGR the screen cannot compute from reported non-positive values is still a
    measurement; a missing or non-numeric endpoint value is not.
    """
    if fetch_reason:
        return fetch_reason
    if len(income_stmts) < 4:
        return "insufficient_history"
    for row in (income_stmts[0], income_stmts[3]):
        for field in ("revenue", "eps"):
            value = row.get(field)
            if value is None:
                return "missing_data"
            if not _finite_number(value):
                return "invalid_data"
    return None


def _record_coverage(stats, expected, decided, not_evaluated, results) -> None:
    """Store the evaluation_coverage block for the reports (#923).

    A symbol is evaluated when a threshold rejected it on usable data, or when it
    qualified with measured growth and scoring inputs. Everything else keeps the one
    reason recorded where its analysis stopped.
    """
    if stats is None:
        return
    measured = {r.get("symbol") for r in results if not r.get("evaluation_unavailable")}
    stats["evaluation_coverage"] = _load_coverage().build_evaluation_coverage(
        {
            symbol: None
            if symbol in decided or symbol in measured
            else not_evaluated.get(symbol, "analysis_failed")
            for symbol in expected
            if isinstance(symbol, str) and symbol
        }
    )


def _empty_fetch_reason(rows, client, symbol) -> Optional[str]:
    """None when a fetch returned rows, else the fetch's coverage reason."""
    return None if rows else _fetch_reason(client, symbol)


def _price_reason(stock: dict) -> str:
    """A missing quote price is missing data; a nonpositive or non-finite one is invalid."""
    return "missing_data" if stock.get("price") is None else "invalid_data"


def _history_reason(client, symbol, prices) -> str:
    """A failed price fetch keeps its reason; a short history is insufficient."""
    return _fetch_reason(client, symbol) if prices is None else "insufficient_history"


def _note_missing_quote(not_evaluated: dict, client, symbol, stock_data) -> None:
    """A FINVIZ symbol without a usable quote keeps the quote fetch's reason."""
    if not stock_data:
        not_evaluated[symbol] = _fetch_reason(client, symbol)


def _mark_rate_limited(not_evaluated: dict, decided: set, rows) -> None:
    """Symbols (or candidate rows) the rate limit stopped before a decision."""
    for row in rows:
        symbol = row.get("symbol") if isinstance(row, dict) else row
        if symbol not in decided:
            not_evaluated.setdefault(symbol, "rate_limited")


def _mark_evidence(result: dict, not_evaluated: dict, growth_reason, metrics_reason) -> None:
    """Show both gaps on the row. Count a symbol just once, growth first."""
    unavailable = {}
    if growth_reason:
        unavailable["revenue_eps_growth"] = growth_reason
    if metrics_reason:
        unavailable["key_metrics"] = metrics_reason
    result["evaluation_unavailable"] = unavailable
    if unavailable:
        not_evaluated[result["symbol"]] = growth_reason or metrics_reason


class FMPPlanRestrictedError(RuntimeError):
    """The FMP plan does not serve an endpoint this screen requires.

    ``reason`` is the ZERO_RESULT_REASON code the CLI prints for it.
    """

    def __init__(self, message: str = "", reason: str = "incomplete_evaluation"):
        super().__init__(message)
        self.reason = reason


def _is_plan_restriction(error: Optional[str]) -> bool:
    """Return True when an FMP failure looks like plan/endpoint gating.

    The shared client records the redacted status/body in ``_last_error``.
    The shared client does not expose a plan flag, and 403 is also used for
    invalid keys or WAF blocks, so only the observed legacy/subscription/
    premium/restricted phrasings are treated as plan gating.
    """
    text = (error or "").lower()
    return any(marker in text for marker in _PLAN_RESTRICTION_MARKERS)


class FMPClient(SharedFMPClient):
    """Domain adapters backed by the generated shared FMP transport."""

    def screen_stocks(self, min_market_cap: int = 2000000000, exchange: str = None) -> list[dict]:
        """Screen stocks by market cap and exchange."""
        params = {"marketCapMoreThan": min_market_cap}
        if exchange:
            params["exchange"] = exchange

        result = self._get("stock-screener", params)
        # Read by screen_dividend_growth_pullbacks to explain an empty result.
        self.universe_rows = result if isinstance(result, list) else None
        if not result and _is_plan_restriction(self._last_error):
            raise FMPPlanRestrictedError(
                "FMP plan does not include the stock screener endpoint required "
                "for FMP-only screening (HTTP 402/403). Use --use-finviz, or "
                "switch to an FMP plan that includes the screener. See "
                "docs/en/getting-started.md#fmp-plans.",
                reason="universe_fetch_failed",
            )
        return self.universe_rows or []

    def get_historical_prices(self, symbol: str, days: int = 30) -> Optional[list[dict]]:
        data = self.get_dividend_prices(symbol, days)
        return data if data is not None else None

    def get_dividend_history(self, symbol: str) -> Optional[dict]:
        """Get historical dividend payments."""
        result = self._get(f"historical-price-full/stock_dividend/{symbol}")
        return result

    def get_income_statement(self, symbol: str, limit: int = 5) -> Optional[list[dict]]:
        """Get income statement data."""
        result = self._get(f"income-statement/{symbol}", {"limit": limit})
        return result if result is not None else []

    def get_balance_sheet(self, symbol: str, limit: int = 5) -> Optional[list[dict]]:
        """Get balance sheet data."""
        result = self._get(f"balance-sheet-statement/{symbol}", {"limit": limit})
        return result if result else []

    def get_cash_flow(self, symbol: str, limit: int = 5) -> Optional[list[dict]]:
        """Get cash flow statement data."""
        result = self._get(f"cash-flow-statement/{symbol}", {"limit": limit})
        return result if result else []

    def get_key_metrics(self, symbol: str, limit: int = 5) -> Optional[list[dict]]:
        """Get key financial metrics."""
        result = self._get(f"key-metrics/{symbol}", {"limit": limit})
        return result if result is not None else []

    def get_company_profile(self, symbol: str) -> Optional[dict]:
        """Get company profile including sector information."""
        result = self._get(f"profile/{symbol}")
        if result and isinstance(result, list) and len(result) > 0:
            return result[0]
        return None

    def get_quote_with_profile(self, symbol: str) -> Optional[dict]:
        """
        Get quote data merged with profile data to include sector information.

        Returns:
            Dict with quote data + sector/companyName from profile, or None on error
        """
        # First get quote data
        quote = self._get(f"quote/{symbol}")
        if not quote or not isinstance(quote, list) or len(quote) == 0:
            return None

        quote_data = quote[0].copy()

        # Then get profile for sector information
        profile = self.get_company_profile(symbol)
        if profile:
            # Merge profile data into quote (profile has more accurate sector/companyName)
            quote_data["sector"] = profile.get("sector", "Unknown")
            quote_data["companyName"] = profile.get("companyName", quote_data.get("name", ""))
            quote_data["industry"] = profile.get("industry", "")
        else:
            # Fallback if profile fetch fails
            quote_data["sector"] = quote_data.get("sector", "Unknown")
            quote_data["companyName"] = quote_data.get("name", quote_data.get("companyName", ""))

        return quote_data


def _finite_number(value) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _dict_rows(payload) -> list[dict]:
    """Keep only dict rows of a list payload; any other shape becomes [].

    A 200 response can carry an error dict or malformed rows; statement
    consumers index ``[0]`` and call ``.get``, so they must only see dicts.
    """
    if not isinstance(payload, list):
        return []
    return [row for row in payload if isinstance(row, dict)]


def _finite_or_none(value) -> Optional[float]:
    """Return a finite int/float unchanged, or None for bool/str/None/NaN/inf."""
    return value if _finite_number(value) else None


def _finite_percent(value) -> float:
    """FMP decimal (0.25) to a finite percent (25.0); 0 when unusable."""
    decimal = _finite_or_none(value)
    percent = _finite_or_none(decimal * 100) if decimal is not None else None
    return percent if percent is not None else 0


def _finite_ratio(numerator: float, denominator: float) -> Optional[float]:
    """Divide and round to 2 dp; None when the result is not finite."""
    try:
        ratio = numerator / denominator
    except (OverflowError, ZeroDivisionError):
        return None
    return round(ratio, 2) if math.isfinite(ratio) else None


class RSICalculator:
    """Calculate Relative Strength Index (RSI) from price data."""

    @staticmethod
    def calculate_rsi(prices: list[float], period: int = 14) -> Optional[float]:
        """
        Calculate RSI using standard formula.

        Args:
            prices: List of closing prices (oldest first)
            period: RSI period (default 14)

        Returns:
            RSI value (0-100) or None if insufficient data
        """
        if type(period) is not int or period <= 0:
            return None
        if any(not _finite_number(price) or price <= 0 for price in prices):
            return None
        if len(prices) < period + 1:
            return None

        # Calculate price changes
        changes = [prices[i] - prices[i - 1] for i in range(1, len(prices))]

        # Separate gains and losses
        gains = [change if change > 0 else 0 for change in changes]
        losses = [-change if change < 0 else 0 for change in changes]

        # Calculate initial average gain and loss
        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period

        # Calculate smoothed averages for remaining periods
        for i in range(period, len(gains)):
            avg_gain = (avg_gain * (period - 1) + gains[i]) / period
            avg_loss = (avg_loss * (period - 1) + losses[i]) / period

        # Calculate RSI. A series with no movement is undefined, not overbought.
        if avg_loss == 0:
            return None if avg_gain == 0 else 100.0

        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))

        if not math.isfinite(rsi):
            return None
        return round(rsi, 2)


class StockAnalyzer:
    """Analyze stock fundamentals and dividend growth."""

    @staticmethod
    def calculate_cagr(start_value: float, end_value: float, years: int) -> Optional[float]:
        """Calculate Compound Annual Growth Rate."""
        if any(not _finite_number(value) for value in (start_value, end_value, years)):
            return None
        if start_value <= 0 or end_value <= 0 or years <= 0:
            return None
        return round(((end_value / start_value) ** (1 / years) - 1) * 100, 2)

    @staticmethod
    def analyze_dividend_growth(
        dividend_history: list[dict],
        as_of=None,
    ) -> tuple[Optional[float], bool, Optional[float], int]:
        """Regular cash in four consecutive available completed calendar years."""
        rows = regular_dividends(dividend_history, as_of or date.today(), completed_only=True)
        if not rows:
            return None, False, None, 0
        annual = annual_totals(rows)
        if annual is None or len(annual) < 4:
            return None, False, None, 0
        all_years = sorted(annual)
        years = all_years[-4:]
        if years != list(range(years[0], years[0] + 4)):
            return None, False, None, 0
        values = [annual[year] for year in years]
        try:
            cagr = StockAnalyzer.calculate_cagr(values[0], values[-1], 3)
        except (OverflowError, ValueError):
            return None, False, None, 0
        if cagr is None or not math.isfinite(cagr):
            return None, False, None, 0
        consistent = all(values[i] >= values[i - 1] * 0.95 for i in range(1, 4))
        streak = 0
        for i in range(len(all_years) - 1, 0, -1):
            if (
                all_years[i] == all_years[i - 1] + 1
                and annual[all_years[i]] >= annual[all_years[i - 1]] * 0.95
            ):
                streak += 1
            else:
                break
        return cagr, consistent, values[-1], streak

    @staticmethod
    def _finite_amount(value: object) -> Optional[float]:
        """Return a financial amount only when it is numeric and finite."""
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        try:
            amount = float(value)
        except OverflowError:
            return None
        return amount if math.isfinite(amount) else None

    @staticmethod
    def is_reit(stock_data: dict) -> bool:
        """
        Determine if a stock is a REIT from an explicit flag or industry.

        Args:
            stock_data: Dict containing isReit and/or industry fields

        Returns:
            True if the stock is likely a REIT
        """
        industry = stock_data.get("industry", "") or ""

        industry_lower = industry.lower()
        if stock_data.get("isReit") is True:
            return True
        if re.search(
            r"\breits?\b|\breal estate investment trusts?\b", industry_lower
        ) and not re.search(r"\bnon[- ]reits?\b", industry_lower):
            return True

        return False

    @staticmethod
    def calculate_ffo(cash_flows: list[dict]) -> Optional[float]:
        """
        Calculate Funds From Operations (FFO) for REITs.

        FFO = Net Income + Depreciation & Amortization

        Args:
            cash_flows: List of cash flow statements (newest first)

        Returns:
            FFO value or None if data is missing
        """
        if not cash_flows:
            return None

        latest_cf = cash_flows[0]
        net_income = StockAnalyzer._finite_amount(latest_cf.get("netIncome"))
        depreciation = StockAnalyzer._finite_amount(latest_cf.get("depreciationAndAmortization"))
        if net_income is None or depreciation is None:
            return None
        ffo = net_income + depreciation
        return ffo if math.isfinite(ffo) else None

    @staticmethod
    def calculate_ffo_payout_ratio(cash_flows: list[dict]) -> Optional[float]:
        """
        Calculate FFO payout ratio for REITs.

        FFO Payout Ratio = Dividends Paid / FFO

        Args:
            cash_flows: List of cash flow statements (newest first)

        Returns:
            FFO payout ratio as percentage, or None if calculation fails
        """
        if not cash_flows:
            return None

        ffo = StockAnalyzer.calculate_ffo(cash_flows)
        if not ffo or ffo <= 0:
            return None

        latest_cf = cash_flows[0]
        raw_dividends = StockAnalyzer._finite_amount(latest_cf.get("dividendsPaid"))
        if raw_dividends is None or raw_dividends == 0:
            return None
        payout = (abs(raw_dividends) / ffo) * 100
        return payout if math.isfinite(payout) else None

    @staticmethod
    def calculate_payout_ratios(
        income_stmts: list[dict], cash_flows: list[dict], is_reit: bool = False
    ) -> dict:
        """
        Analyze dividend sustainability.

        For REITs, uses FFO-based payout ratio instead of net income-based.

        Args:
            income_stmts: List of income statements (newest first)
            cash_flows: List of cash flow statements (newest first)
            is_reit: Whether the stock is a REIT (uses FFO for payout calculation)

        Returns:
            Dict with payout_ratio, fcf_payout_ratio, and sustainable flag
        """
        result = {
            "payout_ratio": None,
            "fcf_payout_ratio": None,
            "fcf_amount": None,
            "fcf_status": "MISSING_DATA",
            "fcf_coverage_status": "MISSING_DATA",
            "sustainability_basis": "FFO" if is_reit else "EARNINGS_AND_FCF",
            "sustainable": False,
            "sustainability_note": "Required cash-flow data is unavailable; sustainability cannot be confirmed.",
        }

        if not cash_flows:
            return result

        latest_cf = cash_flows[0]
        raw_dividends = StockAnalyzer._finite_amount(latest_cf.get("dividendsPaid"))
        dividends_paid = abs(raw_dividends) if raw_dividends is not None else None

        fcf = StockAnalyzer._finite_amount(latest_cf.get("freeCashFlow"))
        if fcf is not None:
            result["fcf_amount"] = fcf
            result["fcf_status"] = "POSITIVE" if fcf > 0 else "NEGATIVE" if fcf < 0 else "ZERO"

        if dividends_paid is None:
            result["sustainability_note"] = (
                "Dividend payment data is unavailable; sustainability cannot be confirmed."
            )
            return result
        if dividends_paid == 0:
            result["fcf_coverage_status"] = "NO_DIVIDEND"
            result["sustainability_note"] = (
                "No dividend payment was reported; no sustainability bonus is awarded."
            )
            return result

        fcf = result["fcf_amount"]
        if fcf is not None:
            if fcf < 0:
                result["fcf_coverage_status"] = "NEGATIVE_FCF"
            elif fcf == 0:
                result["fcf_coverage_status"] = "ZERO_FCF"
            elif fcf < dividends_paid:
                result["fcf_coverage_status"] = "INSUFFICIENT_FCF"
            elif fcf == dividends_paid:
                result["fcf_coverage_status"] = "AT_LIMIT"
            else:
                result["fcf_coverage_status"] = "COVERED"
            if fcf > 0:
                fcf_payout = (dividends_paid / fcf) * 100
                if math.isfinite(fcf_payout):
                    result["fcf_payout_ratio"] = fcf_payout

        # For REITs, use FFO-based payout ratio
        if is_reit:
            ffo_payout = StockAnalyzer.calculate_ffo_payout_ratio(cash_flows)
            if ffo_payout is not None:
                result["payout_ratio"] = ffo_payout
                result["sustainable"] = ffo_payout < 80
                result["sustainability_note"] = (
                    "Dividend payout is below 80% of FFO; FCF status is informational for this REIT."
                    if result["sustainable"]
                    else "FFO payout does not meet the under-80% threshold; this does not establish a future dividend cut."
                )
            else:
                result["sustainability_note"] = (
                    "FFO coverage cannot be assessed from available data; FCF status is informational for this REIT."
                )
        else:
            # For non-REITs, use traditional net income-based payout ratio
            if income_stmts:
                latest_income = income_stmts[0]
                net_income = StockAnalyzer._finite_amount(latest_income.get("netIncome"))
                if net_income is not None and net_income > 0:
                    payout = (dividends_paid / net_income) * 100
                    if math.isfinite(payout):
                        result["payout_ratio"] = payout

            result["sustainable"] = (
                result["payout_ratio"] is not None
                and result["payout_ratio"] < 80
                and result["fcf_coverage_status"] == "COVERED"
                and result["fcf_payout_ratio"] is not None
                and result["fcf_payout_ratio"] < 100
            )
            if result["fcf_coverage_status"] == "NEGATIVE_FCF":
                result["sustainability_note"] = (
                    "Observed negative free cash flow does not cover dividends; a future cut is not certain."
                )
            elif result["fcf_coverage_status"] == "ZERO_FCF":
                result["sustainability_note"] = (
                    "Observed zero free cash flow does not cover dividends; a future cut is not certain."
                )
            elif result["fcf_coverage_status"] == "INSUFFICIENT_FCF":
                result["sustainability_note"] = (
                    "Observed free cash flow is below dividends; a future cut is not certain."
                )
            elif result["fcf_coverage_status"] == "AT_LIMIT":
                result["sustainability_note"] = (
                    "Free cash flow exactly equals dividends, leaving no coverage buffer."
                )
            elif result["fcf_coverage_status"] == "MISSING_DATA":
                result["sustainability_note"] = "Reported free cash flow is unavailable or invalid."
            elif result["payout_ratio"] is None:
                result["sustainability_note"] = (
                    "Earnings payout cannot be assessed from available data."
                )
            elif result["payout_ratio"] >= 80:
                result["sustainability_note"] = (
                    "Earnings payout does not meet the under-80% threshold."
                )
            else:
                result["sustainability_note"] = (
                    "Earnings payout is below 80% and free cash flow covers dividends with a buffer."
                )

        return result

    @staticmethod
    def get_payout_ratio_from_metrics(key_metrics: list[dict]) -> Optional[float]:
        """
        Get payout ratio directly from key_metrics as fallback.

        Args:
            key_metrics: List of key metrics (newest first)

        Returns:
            Payout ratio as percentage, or None if not available
        """
        if not key_metrics:
            return None

        latest = key_metrics[0]
        payout_ratio = StockAnalyzer._finite_amount(latest.get("payoutRatio"))

        if payout_ratio is not None and payout_ratio >= 0:
            # payoutRatio from FMP is a decimal (e.g., 0.316 = 31.6%)
            return payout_ratio * 100 if math.isfinite(payout_ratio * 100) else None

        return None

    @staticmethod
    def analyze_financial_health(balance_sheet: list[dict]) -> dict:
        """Analyze financial health metrics.

        Returns ``debt_to_equity``, ``current_ratio``, ``financially_healthy``
        and ``health_issues`` (empty when healthy). Leverage fails closed:
        D/E must be computable and below 2.0. Non-positive equity is
        ``non_positive_equity``; missing, non-numeric or negative debt, or
        missing/non-numeric equity, is ``leverage_unavailable``. The current
        ratio is checked only when current liabilities are reported and
        positive; then unusable current assets are ``current_ratio_unavailable``.
        """
        unavailable = {
            "debt_to_equity": None,
            "current_ratio": None,
            "financially_healthy": False,
            "health_issues": ["balance_sheet_unavailable"],
        }
        if not isinstance(balance_sheet, list) or not balance_sheet:
            return unavailable
        latest = balance_sheet[0]
        if not isinstance(latest, dict):
            return unavailable

        issues: list[str] = []

        total_debt = _finite_or_none(latest.get("totalDebt"))
        total_equity = _finite_or_none(latest.get("totalStockholdersEquity"))
        debt_to_equity: Optional[float] = None
        if total_equity is not None and total_equity <= 0:
            issues.append("non_positive_equity")
        else:
            if total_equity is not None and total_debt is not None and total_debt >= 0:
                debt_to_equity = _finite_ratio(total_debt, total_equity)
            if debt_to_equity is None:
                issues.append("leverage_unavailable")
            elif debt_to_equity >= 2.0:
                issues.append("high_debt_to_equity")

        current_assets = _finite_or_none(latest.get("totalCurrentAssets"))
        current_liabilities = _finite_or_none(latest.get("totalCurrentLiabilities"))
        current_ratio: Optional[float] = None
        if current_liabilities is not None and current_liabilities > 0:
            if current_assets is not None:
                current_ratio = _finite_ratio(current_assets, current_liabilities)
            if current_ratio is None:
                issues.append("current_ratio_unavailable")
            elif current_ratio <= 1.0:
                issues.append("low_current_ratio")

        return {
            "debt_to_equity": debt_to_equity,
            "current_ratio": current_ratio,
            "financially_healthy": not issues,
            "health_issues": issues,
        }

    @staticmethod
    def analyze_growth_metrics(income_stmts: list[dict]) -> dict:
        """Analyze revenue and EPS growth trends."""
        if not income_stmts or len(income_stmts) < 4:
            return {"revenue_cagr_3y": None, "eps_cagr_3y": None}

        # Sort by date (newest first from API)
        revenue_3y_ago = income_stmts[3].get("revenue", 0)
        revenue_latest = income_stmts[0].get("revenue", 0)

        eps_3y_ago = income_stmts[3].get("eps", 0)
        eps_latest = income_stmts[0].get("eps", 0)

        revenue_cagr = StockAnalyzer.calculate_cagr(revenue_3y_ago, revenue_latest, 3)
        eps_cagr = StockAnalyzer.calculate_cagr(eps_3y_ago, eps_latest, 3)

        return {"revenue_cagr_3y": revenue_cagr, "eps_cagr_3y": eps_cagr}

    @staticmethod
    def calculate_composite_score(stock_data: dict) -> float:
        """
        Calculate composite score (0-100) based on:
        - Dividend Growth (40%): Reward higher CAGR
        - Financial Quality (30%): ROE, profit margins, debt levels
        - Technical Setup (20%): Lower RSI = better entry opportunity
        - Valuation (10%): P/E and P/B for context
        """
        score = 0.0

        # Dividend Growth Score (40 points max)
        div_cagr = stock_data.get("dividend_cagr_3y", 0)
        if div_cagr >= 20:
            score += 40
        elif div_cagr >= 15:
            score += 35
        elif div_cagr >= 12:
            score += 30
        else:
            score += 20

        # Add bonus for consistency
        if stock_data.get("dividend_consistent", False):
            score += 5

        # Financial Quality Score (30 points max)
        # Values that are None or not finite score like a missing key: lowest
        # tier for roe/margin, no points for D/E, P/E and P/B.
        roe = _finite_or_none(stock_data.get("roe"))
        roe = 0.0 if roe is None else roe
        profit_margin = _finite_or_none(stock_data.get("profit_margin"))
        profit_margin = 0.0 if profit_margin is None else profit_margin
        debt_to_equity = _finite_or_none(stock_data.get("debt_to_equity"))
        debt_to_equity = 999.0 if debt_to_equity is None else debt_to_equity

        if roe >= 20:
            score += 12
        elif roe >= 15:
            score += 10
        elif roe >= 10:
            score += 7
        else:
            score += 3

        if profit_margin >= 20:
            score += 10
        elif profit_margin >= 15:
            score += 8
        elif profit_margin >= 10:
            score += 6
        else:
            score += 3

        if debt_to_equity < 0.5:
            score += 8
        elif debt_to_equity < 1.0:
            score += 6
        elif debt_to_equity < 2.0:
            score += 3

        # Technical Setup Score (20 points max) - Lower RSI = Higher score
        rsi = stock_data.get("rsi", 50)
        if rsi <= 25:
            score += 20  # Extreme oversold
        elif rsi <= 30:
            score += 18
        elif rsi <= 35:
            score += 15
        elif rsi <= 40:
            score += 12
        else:
            score += 5

        # Valuation Score (10 points max) - Context only, not exclusionary
        pe_ratio = _finite_or_none(stock_data.get("pe_ratio"))
        pe_ratio = 999.0 if pe_ratio is None else pe_ratio
        pb_ratio = _finite_or_none(stock_data.get("pb_ratio"))
        pb_ratio = 999.0 if pb_ratio is None else pb_ratio

        if pe_ratio < 15:
            score += 5
        elif pe_ratio < 25:
            score += 3

        if pb_ratio < 3:
            score += 5
        elif pb_ratio < 5:
            score += 3

        return round(min(score, 100), 1)


def screen_dividend_growth_pullbacks(
    api_key: str,
    min_yield: float = 1.5,
    min_div_growth: float = 12.0,
    rsi_max: float = 40.0,
    max_candidates: int = None,
    finviz_symbols: Optional[set[str]] = None,
    stats: Optional[dict] = None,
) -> list[dict]:
    """
    Main screening function.

    Args:
        api_key: FMP API key
        min_yield: Minimum dividend yield % (default 1.5%)
        min_div_growth: Minimum 3-year dividend CAGR % (default 12%)
        rsi_max: Maximum RSI value (default 40)
        max_candidates: Maximum number of candidates to analyze (None = all)
        finviz_symbols: Optional set of symbols from FINVIZ pre-screening
        stats: Optional dict filled with run statistics: plan_gated_skipped,
            the number of candidates skipped because a per-symbol analysis call
            was plan-restricted (issue #777), and health_excluded, a
            {reason: count} map of candidates rejected by the financial-health
            gate (issue #842; only set when non-empty). A symbol whose balance
            sheet was itself plan-restricted is counted only as plan-gated; one
            gated on another call but unhealthy is counted in both.

    Returns:
        List of qualified stocks with full analysis
    """
    client = FMPClient(api_key)
    analyzer = StockAnalyzer()
    rsi_calc = RSICalculator()

    print(f"\n{'=' * 80}", file=sys.stderr)
    print("Dividend Growth Pullback Screener", file=sys.stderr)
    print(f"{'=' * 80}", file=sys.stderr)
    print("\nCriteria:", file=sys.stderr)
    print(f"  - Dividend Yield ≥ {min_yield}%", file=sys.stderr)
    print(f"  - Dividend Growth (3Y CAGR) ≥ {min_div_growth}%", file=sys.stderr)
    print(f"  - RSI ≤ {rsi_max}", file=sys.stderr)
    print("  - Market Cap ≥ $2B", file=sys.stderr)
    print("  - Exchange: NYSE, NASDAQ", file=sys.stderr)
    print(f"\n{'=' * 80}\n", file=sys.stderr)

    # Symbols rejected by a named threshold on usable data. An empty run is a quiet day only
    # if every candidate is in here; anything else was never really evaluated.
    decided: set[str] = set()
    # Why each requested symbol that reached no decision was not evaluated (#923).
    not_evaluated: dict[str, str] = {}

    # Step 1: Get candidate list
    if finviz_symbols:
        print(
            f"Step 1: Using FINVIZ pre-screened symbols ({len(finviz_symbols)} stocks)...",
            file=sys.stderr,
        )
        # Convert FINVIZ symbols to candidate format for FMP analysis
        # We'll fetch quote data with profile to get sector information
        candidates = []
        plan_restricted = False
        print("Fetching quote and profile data from FMP for FINVIZ symbols...", file=sys.stderr)
        for symbol in finviz_symbols:
            stock_data = client.get_quote_with_profile(symbol)
            if stock_data:
                candidates.append(stock_data)
            _note_missing_quote(not_evaluated, client, symbol, stock_data)

            if _is_plan_restriction(getattr(client, "_last_error", None)):
                plan_restricted = True

            if client.rate_limit_reached:
                _mark_rate_limited(not_evaluated, decided, finviz_symbols)
                print(
                    f"⚠️  FMP rate limit reached while fetching quotes. Using {len(candidates)} symbols.",
                    file=sys.stderr,
                )
                break

        if not candidates and plan_restricted:
            raise FMPPlanRestrictedError(
                "FMP plan does not include the quote endpoint required to enrich "
                "FINVIZ candidates (HTTP 402/403); the profile lookup that depends "
                "on it is unavailable too. --use-finviz is already active; switch "
                "to an FMP plan that includes quote access. See "
                "docs/en/getting-started.md#fmp-plans."
            )

        print(
            f"Retrieved quote and profile data for {len(candidates)} symbols from FMP",
            file=sys.stderr,
        )
    else:
        print("Step 1: Initial screening using FMP Stock Screener...", file=sys.stderr)
        candidates = client.screen_stocks(min_market_cap=2000000000)
        print(f"Found {len(candidates)} initial candidates", file=sys.stderr)

    if not candidates:
        print("ERROR: No candidates found or API error", file=sys.stderr)
        # FINVIZ mode: every symbol's quote lookup came back empty, so nothing was evaluated.
        _set_zero_reason(stats, _explain_empty_run(client, bool(finviz_symbols), True))
        _record_coverage(stats, set(finviz_symbols or ()), decided, not_evaluated, [])
        return []

    # Limit candidates if specified
    if max_candidates and not finviz_symbols:
        candidates = candidates[:max_candidates]
        print(f"Limiting analysis to first {max_candidates} candidates", file=sys.stderr)

    print("\nStep 2: Detailed analysis of candidates...", file=sys.stderr)
    print("Note: Analysis will continue until API rate limit is reached\n", file=sys.stderr)

    results = []

    # Symbols whose analysis was blocked by a plan-restricted endpoint
    # (issue #777). Checked immediately after each fetch: _last_error only
    # describes the most recent call, so a later successful fetch would hide
    # an earlier plan restriction.
    plan_gated_symbols: set[str] = set()
    health_excluded: dict[str, int] = {}

    def _note_plan_restriction(symbol: str) -> bool:
        gated = _is_plan_restriction(getattr(client, "_last_error", None))
        if gated:
            plan_gated_symbols.add(symbol)
        return gated

    for i, stock in enumerate(candidates, 1):
        symbol = stock.get("symbol", "")
        company_name = stock.get("companyName", "")

        print(f"[{i}/{len(candidates)}] Analyzing {symbol} - {company_name}...", file=sys.stderr)

        # Check rate limit
        if client.rate_limit_reached:
            _mark_rate_limited(not_evaluated, decided, candidates[i - 1 :])
            print(f"\n⚠️  API rate limit reached after analyzing {i - 1} stocks.", file=sys.stderr)
            print(
                f"Returning results collected so far: {len(results)} qualified stocks",
                file=sys.stderr,
            )
            break

        # Get current price
        current_price = stock.get("price", 0)
        if not _positive_price(current_price):
            print("  ⚠️  No valid price data", file=sys.stderr)
            not_evaluated[symbol] = _price_reason(stock)
            continue

        # Fetch dividend history
        dividend_history = client.get_dividend_history(symbol)
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _mark_rate_limited(not_evaluated, decided, candidates[i - 1 :])
            break

        if not dividend_history:
            print("  ⚠️  No dividend history", file=sys.stderr)
            not_evaluated[symbol] = _fetch_reason(client, symbol)
            continue

        # Analyze dividend growth
        div_cagr, div_consistent, annual_dividend, div_years_of_growth = (
            analyzer.analyze_dividend_growth(dividend_history)
        )
        if div_cagr is None or not annual_dividend:
            print("  ⚠️  Dividend CAGR or annual dividend not measurable", file=sys.stderr)
            # Always a reason here: a missing CAGR or annual amount is never "measurable".
            not_evaluated[symbol] = _dividend_reason(dividend_history, div_cagr, annual_dividend)
            continue

        if div_cagr < min_div_growth:
            print(f"  ⚠️  Dividend CAGR {div_cagr}% < {min_div_growth}%", file=sys.stderr)
            _decide(decided, symbol, True)
            continue

        # Calculate actual dividend yield
        actual_dividend_yield = (annual_dividend / current_price) * 100

        if actual_dividend_yield < min_yield:
            print(
                f"  ⚠️  Dividend yield {actual_dividend_yield:.2f}% < {min_yield}%", file=sys.stderr
            )
            _decide(decided, symbol, True)
            continue

        print(
            f"  ✓ Dividend: {actual_dividend_yield:.2f}% yield, {div_cagr}% CAGR", file=sys.stderr
        )

        # Fetch historical prices for RSI
        historical_prices = client.get_historical_prices(symbol, days=30)
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _mark_rate_limited(not_evaluated, decided, candidates[i - 1 :])
            break

        if not historical_prices or len(historical_prices) < 20:
            print("  ⚠️  Insufficient price data for RSI calculation", file=sys.stderr)
            not_evaluated[symbol] = _history_reason(client, symbol, historical_prices)
            continue

        # Calculate RSI
        prices = [p["close"] for p in reversed(historical_prices)]  # Oldest first
        rsi = rsi_calc.calculate_rsi(prices, period=14)

        if rsi is None:
            print("  ⚠️  RSI calculation failed", file=sys.stderr)
            not_evaluated[symbol] = "invalid_data"
            continue

        if rsi > rsi_max:
            print(f"  ⚠️  RSI {rsi} > {rsi_max}", file=sys.stderr)
            _decide(decided, symbol, True)
            continue

        print(f"  ✓ RSI: {rsi} (oversold)", file=sys.stderr)

        # Fetch additional fundamental data
        income_stmts, income_reason = _ordered_rows(
            client.get_income_statement(symbol, limit=5), client, symbol, limit=4
        )
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _mark_rate_limited(not_evaluated, decided, candidates[i - 1 :])
            break

        balance_sheet = _dict_rows(client.get_balance_sheet(symbol, limit=5))
        balance_reason = _empty_fetch_reason(balance_sheet, client, symbol)
        balance_sheet_gated = _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _mark_rate_limited(not_evaluated, decided, candidates[i - 1 :])
            break

        cash_flow = _dict_rows(client.get_cash_flow(symbol, limit=5))
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _mark_rate_limited(not_evaluated, decided, candidates[i - 1 :])
            break

        key_metrics, metrics_reason = _ordered_rows(
            client.get_key_metrics(symbol, limit=1), client, symbol, limit=1
        )
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _mark_rate_limited(not_evaluated, decided, candidates[i - 1 :])
            break

        # Analyze growth metrics
        growth_metrics = analyzer.analyze_growth_metrics(income_stmts if income_stmts else [])

        # Check for positive revenue and EPS growth
        revenue_cagr = growth_metrics.get("revenue_cagr_3y")
        eps_cagr = growth_metrics.get("eps_cagr_3y")

        if revenue_cagr is not None and revenue_cagr < 0:
            print("  ⚠️  Negative revenue growth", file=sys.stderr)
            _decide(decided, symbol, True)
            continue

        if eps_cagr is not None and eps_cagr < 0:
            print("  ⚠️  Negative EPS growth", file=sys.stderr)
            _decide(decided, symbol, True)
            continue

        # Analyze financial health
        health_metrics = analyzer.analyze_financial_health(balance_sheet if balance_sheet else [])

        if not health_metrics.get("financially_healthy", False):
            reasons = list(health_metrics.get("health_issues") or []) or ["unspecified"]
            print(f"  ⚠️  Financial health concerns: {', '.join(reasons)}", file=sys.stderr)
            measured_issues = [
                reason
                for reason in reasons
                if reason in {"non_positive_equity", "high_debt_to_equity", "low_current_ratio"}
            ]
            if not balance_sheet_gated:
                for reason in measured_issues:
                    health_excluded[reason] = health_excluded.get(reason, 0) + 1
            _decide(decided, symbol, bool(measured_issues))
            not_evaluated[symbol] = balance_reason or "missing_data"  # ignored once decided
            continue

        # Extract additional metrics
        latest_metrics = key_metrics[0] if key_metrics else {}

        # Check if this is a REIT (uses different payout ratio calculation)
        is_reit = analyzer.is_reit(stock)

        # Calculate payout ratios using the new method
        payout_ratios = analyzer.calculate_payout_ratios(
            income_stmts if income_stmts else [], cash_flow if cash_flow else [], is_reit=is_reit
        )
        payout_ratio = payout_ratios["payout_ratio"]
        fcf_payout_ratio = payout_ratios["fcf_payout_ratio"]

        # Fallback to key_metrics if calculation failed (only for non-REITs)
        if payout_ratio is None and not is_reit:
            payout_ratio = analyzer.get_payout_ratio_from_metrics(
                key_metrics if key_metrics else []
            )

        # The metrics fallback is display-only; it cannot replace missing coverage evidence.
        dividend_sustainable = payout_ratios["sustainable"]

        # Build result object
        result = {
            "symbol": symbol,
            "company_name": company_name,
            "sector": stock.get("sector", "Unknown"),
            "market_cap": stock.get("marketCap", 0),
            "price": current_price,
            "dividend_yield": round(actual_dividend_yield, 2),
            "annual_dividend": round(annual_dividend, 2),
            "annual_dividend_basis": "regular_completed_calendar_year",
            "dividend_cagr_3y": div_cagr,
            "dividend_consistent": div_consistent,
            "rsi": rsi,
            # None (JSON null) when missing or unusable; scores no valuation points.
            "pe_ratio": _finite_or_none(latest_metrics.get("peRatio")),
            "pb_ratio": _finite_or_none(latest_metrics.get("pbRatio")),
            "revenue_cagr_3y": revenue_cagr,
            "eps_cagr_3y": eps_cagr,
            "payout_ratio": round(payout_ratio, 1) if payout_ratio is not None else None,
            "fcf_payout_ratio": round(fcf_payout_ratio, 1)
            if fcf_payout_ratio is not None
            else None,
            "fcf_amount": payout_ratios["fcf_amount"],
            "fcf_status": payout_ratios["fcf_status"],
            "fcf_coverage_status": payout_ratios["fcf_coverage_status"],
            "sustainability_basis": payout_ratios["sustainability_basis"],
            "sustainability_note": payout_ratios["sustainability_note"],
            "dividend_sustainable": dividend_sustainable,
            "dividend_years_of_growth": div_years_of_growth,
            "debt_to_equity": health_metrics.get("debt_to_equity"),
            "current_ratio": health_metrics.get("current_ratio"),
            "financially_healthy": health_metrics.get("financially_healthy", False),
            # roe and netProfitMargin from FMP are decimals (e.g., 0.25 = 25%),
            # like payoutRatio above; convert to whole-number percents so they
            # match the composite-score thresholds and the report's "%" display.
            "roe": _finite_percent(latest_metrics.get("roe")),
            "profit_margin": _finite_percent(latest_metrics.get("netProfitMargin")),
        }
        _mark_evidence(
            result,
            not_evaluated,
            _growth_evidence_reason(income_stmts, income_reason),
            _metrics_evidence_reason(key_metrics, metrics_reason),
        )

        # Calculate composite score
        result["composite_score"] = analyzer.calculate_composite_score(result)

        results.append(result)
        print(f"  ✅ QUALIFIED - Score: {result['composite_score']}", file=sys.stderr)

    # Plan gating in the analysis stage (issue #777): when every candidate
    # was blocked, the run is plan-gated, not a "no matches" result; when only
    # some were blocked, report how many were skipped. A symbol counts as
    # skipped only when it produced no result, so a symbol that qualified
    # despite one gated call is not counted.
    plan_gated_skipped = len(plan_gated_symbols - {r["symbol"] for r in results})
    if stats is not None:
        stats["plan_gated_skipped"] = plan_gated_skipped
        if health_excluded:
            stats["health_excluded"] = dict(health_excluded)
    expected = set(finviz_symbols or ()) or {c.get("symbol") for c in candidates}
    _record_empty_analysis(stats, results, client, bool(finviz_symbols), expected, decided)
    _record_coverage(stats, expected, decided, not_evaluated, results)
    if not results and plan_gated_skipped:
        raise FMPPlanRestrictedError(
            "FMP plan does not include the per-symbol analysis endpoints "
            "required for detailed analysis (dividends, historical prices, "
            "income-statement, balance-sheet-statement, cash-flow-statement, "
            "key-metrics) (HTTP 402/403); "
            f"{plan_gated_skipped} of {len(candidates)} candidate(s) could not "
            "be analyzed. Switch to an FMP plan that includes them. See "
            "docs/en/getting-started.md#fmp-plans."
        )
    if plan_gated_skipped:
        print(
            f"⚠️  {plan_gated_skipped} candidate(s) skipped: FMP plan does not "
            "include an endpoint required for detailed analysis. Results may "
            "be incomplete.",
            file=sys.stderr,
        )

    # Sort by composite score
    results.sort(key=lambda x: x["composite_score"], reverse=True)

    print(f"\n{'=' * 80}", file=sys.stderr)
    print("Screening Complete!", file=sys.stderr)
    print(f"Qualified Stocks: {len(results)}", file=sys.stderr)
    print(f"{'=' * 80}\n", file=sys.stderr)

    return results


def _coverage_line(coverage: Optional[dict]) -> str:
    """'evaluated / total (verdict)' plus the reasons, for Markdown and the console."""
    if not coverage:
        return ""
    line = f"{coverage['evaluated']} / {coverage['universe_size']} symbols ({coverage['verdict']})"
    reasons = coverage.get("not_evaluated_reasons") or {}
    if reasons:
        line += "; not evaluated: " + ", ".join(f"{k} {v}" for k, v in reasons.items())
    return line


def _unavailable_note(stock: dict) -> str:
    """Identify the assumptions behind a fallback ranking."""
    unavailable = stock.get("evaluation_unavailable") or {}
    note = ""
    if "revenue_eps_growth" in unavailable:
        note += f"**Growth:** *not measured* ({unavailable['revenue_eps_growth']})\n"
    if "key_metrics" in unavailable:
        note += f"**Key metrics:** *incomplete* ({unavailable['key_metrics']})\n"
    return note


def generate_markdown_report(
    results: list[dict],
    criteria: dict,
    output_path: str,
    evaluation_coverage: Optional[dict] = None,
):
    """Generate human-readable markdown report."""
    coverage = evaluation_coverage or {}
    incomplete = bool(coverage) and coverage.get("verdict") != "complete"

    report = f"""# Dividend Growth Pullback Screening Report

**Generated:** {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")} UTC
**Data Source:** Financial Modeling Prep API
**Dividend basis:** Regular cash from the latest available completed calendar year;
current/future years and explicit special payouts are excluded. This does not
certify provider completeness, freshness or split/FX adjustment.

## Executive Summary

**Total Qualified Stocks:** {len(results)}

{f"**Evaluated:** {_coverage_line(coverage)}" + chr(10) + chr(10) if coverage else ""}### Screening Criteria

- **Dividend Yield:** ≥ {criteria["dividend_yield_min"]}%
- **Dividend Growth (3Y CAGR):** ≥ {criteria["dividend_cagr_min"]}%
- **RSI:** ≤ {criteria["rsi_max"]} (oversold/pullback)
- **Market Cap:** ≥ $2 billion
- **Financial Health:** Positive revenue/EPS growth, D/E < 2.0, Current Ratio > 1.0

---

"""

    if not results and incomplete:
        report += """## Result Undetermined

Not every requested symbol was evaluated, so an empty list does not mean no stock
qualified: the result is **undetermined**. See the not-evaluated reasons above.

"""
    elif not results:
        report += """## No Stocks Qualified

**Possible Reasons:**
- Strong bull market with few oversold stocks
- Dividend growth criteria (12%+) is very selective
- RSI threshold may be too strict for current market conditions

**Recommendations:**
- Relax RSI threshold to ≤45 for early pullback phase
- Lower dividend growth to ≥10% for more candidates
- Check back during market corrections or sector rotations

"""
    else:
        if incomplete:
            report += (
                "> **Partial evaluation:** some requested symbols were not evaluated (reasons "
                "above), so a qualifying stock may be missing from this list. Flagged rows "
                "may have unverified growth or use fallback scores for missing key metrics.\n\n"
            )
        for i, stock in enumerate(results, 1):
            rsi_interpretation = (
                "Extreme Oversold"
                if stock["rsi"] < 30
                else "Strong Oversold"
                if stock["rsi"] < 35
                else "Early Pullback"
            )

            report += f"""## {i}. {stock["symbol"]} - {stock["company_name"]}

**Sector:** {stock["sector"]}
**Market Cap:** ${stock["market_cap"] / 1e9:.1f}B
**Current Price:** ${stock["price"]:.2f}
**Composite Score:** {stock["composite_score"]}/100
{_unavailable_note(stock)}
### Dividend Growth Profile

| Metric | Value | Assessment |
|--------|-------|------------|
| Dividend Yield | **{stock["dividend_yield"]:.2f}%** | {
                "✓ Above 2%" if stock["dividend_yield"] >= 2 else "⚠ Below 2%"
            } |
| Annual Dividend | ${stock["annual_dividend"]:.2f} | |
| 3Y Dividend CAGR | **{stock["dividend_cagr_3y"]:.2f}%** | {
                "🔥 Exceptional"
                if stock["dividend_cagr_3y"] >= 20
                else "✓ Excellent"
                if stock["dividend_cagr_3y"] >= 15
                else "✓ Strong"
            } |
| Dividend Consistency | {"Yes" if stock["dividend_consistent"] else "No"} | {
                "✓" if stock["dividend_consistent"] else "⚠"
            } |
| Payout Ratio | {f"{stock['payout_ratio']:.1f}%" if stock["payout_ratio"] else "N/A"} | {
                "✓ Sustainable"
                if stock["payout_ratio"] and stock["payout_ratio"] < 70
                else "⚠ High"
                if stock["payout_ratio"] and stock["payout_ratio"] < 100
                else "❌ Risk"
                if stock["payout_ratio"]
                else "N/A"
            } |

### Technical Setup

| Metric | Value | Interpretation |
|--------|-------|----------------|
| RSI (14-period) | **{stock["rsi"]:.1f}** | {rsi_interpretation} |
| Entry Timing | {
                "Immediate - Scale in 50%"
                if stock["rsi"] < 30
                else "Good - Full position OK"
                if stock["rsi"] < 35
                else "Conservative - High conviction"
            } | |
| Stop Loss Suggestion | {
                f"{((stock['rsi'] - 30) / 2 + 3):.0f}% below entry"
                if stock["rsi"] >= 30
                else "8% below entry"
            } | |

**RSI Context:** {
                "Extreme oversold reading suggests panic selling or negative news. Wait for RSI to turn up (>30) before entry to confirm stabilization."
                if stock["rsi"] < 30
                else "Strong oversold in uptrend. Normal correction creating entry opportunity. Can initiate position with standard risk management."
                if stock["rsi"] < 35
                else "Early pullback in uptrend. Conservative entry point with lower risk of further decline. Suitable for high-conviction additions."
            }

### Business Fundamentals

| Metric | Value | Status |
|--------|-------|--------|
| Revenue CAGR (3Y) | {
                f"{stock['revenue_cagr_3y']:.2f}%" if stock["revenue_cagr_3y"] else "N/A"
            } | {"✓" if stock["revenue_cagr_3y"] and stock["revenue_cagr_3y"] > 0 else "⚠"} |
| EPS CAGR (3Y) | {f"{stock['eps_cagr_3y']:.2f}%" if stock["eps_cagr_3y"] else "N/A"} | {
                "✓" if stock["eps_cagr_3y"] and stock["eps_cagr_3y"] > 0 else "⚠"
            } |
| ROE | {f"{stock['roe']:.1f}%" if stock["roe"] else "N/A"} | {
                "✓ Excellent"
                if stock["roe"] and stock["roe"] >= 20
                else "✓ Good"
                if stock["roe"] and stock["roe"] >= 15
                else "⚠ Moderate"
                if stock["roe"]
                else "N/A"
            } |
| Net Profit Margin | {f"{stock['profit_margin']:.1f}%" if stock["profit_margin"] else "N/A"} | {
                "✓" if stock["profit_margin"] and stock["profit_margin"] >= 10 else "⚠"
            } |

### Dividend Coverage

- Basis: {stock.get("sustainability_basis", "Unavailable")}
- Reported FCF: {stock.get("fcf_status", "MISSING_DATA")}
- FCF coverage: {stock.get("fcf_coverage_status", "MISSING_DATA")}
- Sustainability confirmed: {"Yes" if stock["dividend_sustainable"] else "No"}
- {stock.get("sustainability_note", "Coverage evidence is unavailable.")}

### Financial Health

| Metric | Value | Status |
|--------|-------|--------|
| Debt-to-Equity | {
                f"{stock['debt_to_equity']:.2f}" if stock["debt_to_equity"] is not None else "N/A"
            } | {
                "✓ Very Low"
                if stock["debt_to_equity"] and stock["debt_to_equity"] < 0.5
                else "✓ Low"
                if stock["debt_to_equity"] and stock["debt_to_equity"] < 1.0
                else "⚠ Moderate"
                if stock["debt_to_equity"]
                else "N/A"
            } |
| Current Ratio | {f"{stock['current_ratio']:.2f}" if stock["current_ratio"] else "N/A"} | {
                "✓ Healthy"
                if stock["current_ratio"] and stock["current_ratio"] > 1.2
                else "⚠ Adequate"
                if stock["current_ratio"]
                else "N/A"
            } |

### Investment Thesis

**10-Year Dividend Projection ({stock["dividend_cagr_3y"]:.0f}% CAGR):**
- Current Yield on Cost: {stock["dividend_yield"]:.2f}%
- Year 5 Yield on Cost: {stock["dividend_yield"] * (1 + stock["dividend_cagr_3y"] / 100) ** 5:.2f}%
- Year 10 Yield on Cost: {
                stock["dividend_yield"] * (1 + stock["dividend_cagr_3y"] / 100) ** 10:.2f}%

**Entry Strategy:**
{f"- RSI {stock['rsi']:.0f} indicates {rsi_interpretation.lower()} condition"}
- {
                "Scale in with 50% position now, add remaining on RSI >30 confirmation"
                if stock["rsi"] < 30
                else f"Full position acceptable with stop loss {((stock['rsi'] - 30) / 2 + 3):.0f}% below entry"
                if stock["rsi"] < 35
                else "Conservative entry for high-conviction add with 3-5% stop loss"
            }
- Time horizon: 6-12 months minimum (long-term dividend growth play)

**Risk Factors:**
{
                f"- Payout ratio {stock['payout_ratio']:.0f}% limits dividend growth runway"
                if stock["payout_ratio"] and stock["payout_ratio"] > 70
                else "- Monitor payout ratio sustainability"
            }
{
                f"- Debt-to-equity {stock['debt_to_equity']:.1f} requires monitoring"
                if stock["debt_to_equity"] and stock["debt_to_equity"] > 1.0
                else ""
            }
- RSI can remain oversold in downtrends - watch for reversal confirmation
- Dividend growth may slow if business growth moderates

---

"""

    report += f"""
## Methodology

This screening combines fundamental dividend analysis with technical timing indicators:

1. **Fundamental Filter:** Dividend yield ≥{criteria["dividend_yield_min"]}%, dividend CAGR ≥{criteria["dividend_cagr_min"]}%, positive business growth
2. **Technical Filter:** RSI ≤{criteria["rsi_max"]} identifies temporary pullbacks in quality stocks
3. **Quality Filter:** Financial health checks (debt, liquidity, profitability)
4. **Ranking:** Composite score balancing dividend growth (40%), quality (30%), technical setup (20%), valuation (10%)

**Investment Philosophy:**
High dividend growth stocks (12%+ CAGR) compound wealth through rising dividends rather than high current yield. A 1.5% yielding stock growing dividends at 15%/year becomes a 4% yielder in 6 years and 9% yielder in 12 years - far superior to a 4% yielder growing at 3%/year. Buying during RSI oversold conditions (≤40) enhances returns by entering at technical support levels.

---

**Disclaimer:** This report is for informational purposes only. Past dividend growth does not guarantee future performance. RSI oversold conditions do not guarantee price reversals. Conduct thorough due diligence and consult a financial advisor before making investment decisions.

**Report Generated:** {datetime.now(timezone.utc).replace(tzinfo=None).isoformat()}Z
"""

    # Write report
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(report)

    print(f"✅ Markdown report saved: {output_path}", file=sys.stderr)


@capture
def main():
    parser = argparse.ArgumentParser(
        description="Screen dividend growth stocks with RSI oversold using FINVIZ + FMP API (two-stage approach)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Two-stage screening: FINVIZ pre-screen + FMP detailed analysis (RECOMMENDED)
  python3 screen_dividend_growth_rsi.py --use-finviz

  # FMP-only screening (original method)
  python3 screen_dividend_growth_rsi.py

  # Provide API keys as arguments
  python3 screen_dividend_growth_rsi.py --use-finviz --fmp-api-key YOUR_FMP_KEY --finviz-api-key YOUR_FINVIZ_KEY

  # Custom parameters
  python3 screen_dividend_growth_rsi.py --use-finviz --min-yield 2.0 --min-div-growth 15.0 --rsi-max 35

Environment Variables:
  FMP_API_KEY       - Financial Modeling Prep API key
  FINVIZ_API_KEY    - FINVIZ Elite API key (required for --use-finviz)
        """,
    )

    parser.add_argument(
        "--fmp-api-key", type=str, help="FMP API key (or set FMP_API_KEY environment variable)"
    )
    parser.add_argument(
        "--finviz-api-key",
        type=str,
        help="FINVIZ Elite API key (or set FINVIZ_API_KEY environment variable)",
    )
    parser.add_argument(
        "--use-finviz",
        action="store_true",
        help="Use FINVIZ Elite API for pre-screening (recommended to reduce FMP API calls)",
    )
    parser.add_argument(
        "--min-yield", type=float, default=1.5, help="Minimum dividend yield %% (default: 1.5)"
    )
    parser.add_argument(
        "--min-div-growth",
        type=float,
        default=12.0,
        help="Minimum 3-year dividend CAGR %% (default: 12.0)",
    )
    parser.add_argument(
        "--rsi-max", type=float, default=40.0, help="Maximum RSI value (default: 40.0)"
    )
    parser.add_argument(
        "--max-candidates",
        type=int,
        default=None,
        help="Maximum candidates to analyze (default: all, only applies to FMP-only mode)",
    )

    args = parser.parse_args()

    # Get FMP API key
    fmp_api_key = args.fmp_api_key or os.environ.get("FMP_API_KEY")
    if not fmp_api_key:
        print(
            "ERROR: FMP API key required. Provide via --fmp-api-key or FMP_API_KEY environment variable",
            file=sys.stderr,
        )
        sys.exit(1)

    # FINVIZ pre-screening (optional)
    finviz_symbols = None
    if args.use_finviz:
        finviz_api_key = args.finviz_api_key or os.environ.get("FINVIZ_API_KEY")
        if not finviz_api_key:
            print(
                "ERROR: FINVIZ API key required when using --use-finviz. Provide via --finviz-api-key or FINVIZ_API_KEY environment variable",
                file=sys.stderr,
            )
            sys.exit(1)

        print(f"\n{'=' * 80}", file=sys.stderr)
        print("DIVIDEND GROWTH PULLBACK SCREENER (TWO-STAGE)", file=sys.stderr)
        print(f"{'=' * 80}\n", file=sys.stderr)

        finviz_client = FINVIZClient(finviz_api_key)
        finviz_symbols = finviz_client.screen_stocks()

        if not finviz_symbols:
            print("ERROR: No stocks found in FINVIZ pre-screening", file=sys.stderr)
            sys.exit(1)

        print(f"\n{'=' * 80}\n", file=sys.stderr)

    # Run screening
    stats: dict = {}
    try:
        results = screen_dividend_growth_pullbacks(
            api_key=fmp_api_key,
            min_yield=args.min_yield,
            min_div_growth=args.min_div_growth,
            rsi_max=args.rsi_max,
            max_candidates=args.max_candidates,
            finviz_symbols=finviz_symbols,
            stats=stats,
        )
    except FMPPlanRestrictedError as exc:
        # Keep the CLI boundary independent of exception/request text. The
        # library exception retains detailed endpoint/count diagnostics.
        _emit_zero_result(exc.reason)
        print(
            "ERROR: FMP plan does not include the stock screener endpoint or a "
            "required per-symbol analysis endpoint (quotes, ratios, dividends, "
            "historical prices or financials; HTTP 402/403). Use an FMP plan "
            "that includes the required endpoints. See "
            "docs/en/getting-started.md#fmp-plans.",
            file=sys.stderr,
        )
        sys.exit(1)

    # Prepare metadata
    criteria = {
        "dividend_yield_min": args.min_yield,
        "dividend_cagr_min": args.min_div_growth,
        "rsi_max": args.rsi_max,
        "revenue_trend": "positive over 3 years",
        "eps_trend": "positive over 3 years",
    }

    # Generate outputs
    today = date.today().isoformat()

    # Determine output directory (project root logs/ folder)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    # Navigate from skills/dividend-growth-pullback-screener/scripts to project root
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(script_dir)))
    logs_dir = os.path.join(project_root, "logs")
    os.makedirs(logs_dir, exist_ok=True)

    # JSON output
    json_output = {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
            "criteria": criteria,
            "total_results": len(results),
            "annual_dividend_basis": "regular_completed_calendar_year",
        },
        "stocks": results,
    }
    coverage = stats.get("evaluation_coverage")
    if coverage:
        json_output["evaluation_coverage"] = coverage
    if stats.get("plan_gated_skipped"):
        json_output["metadata"]["plan_gated_skipped"] = stats["plan_gated_skipped"]
    if stats.get("health_excluded"):
        json_output["metadata"]["health_excluded"] = stats["health_excluded"]

    json_path = os.path.join(logs_dir, f"dividend_growth_pullback_results_{today}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(documented(json_output), f, indent=2)

    print(f"✅ JSON results saved: {json_path}", file=sys.stderr)

    # Markdown report
    md_path = os.path.join(logs_dir, f"dividend_growth_pullback_screening_{today}.md")
    generate_markdown_report(results, criteria, md_path, evaluation_coverage=coverage)

    print(f"\n{'=' * 80}", file=sys.stderr)
    print(f"Screening complete! Found {len(results)} qualified stocks.", file=sys.stderr)
    if coverage:
        print(f"Evaluated: {_coverage_line(coverage)}", file=sys.stderr)
    print(f"{'=' * 80}\n", file=sys.stderr)
    _finish_empty_run(results, stats)


def _finish_empty_run(results: list, stats: dict) -> None:
    """Emit the reason line for a run with no stocks; exit when its code is non-zero.

    Runs after the (empty) reports are written, as before. A quiet day exits 0; a provider or
    data failure that ended empty exits 1.
    """
    if results:
        return
    code = _emit_zero_result(stats.get("zero_result_reason", "unknown"))
    if code:
        sys.exit(code)


if __name__ == "__main__":
    main()
