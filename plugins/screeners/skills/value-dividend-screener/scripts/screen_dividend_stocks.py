#!/usr/bin/env python3
"""
Value Dividend Stock Screener using FINVIZ + Financial Modeling Prep API

Two-stage screening approach:
1. FINVIZ Elite API: Pre-screen stocks with basic criteria (fast, cost-effective)
2. FMP API: Detailed analysis of pre-screened candidates (comprehensive)

Screens US stocks based on:
- Dividend yield >= 3.5%
- P/E ratio <= 20
- P/B ratio <= 2
- Dividend CAGR >= 5% (3-year)
- Revenue growth: positive trend over 3 years
- EPS growth: positive trend over 3 years
- Additional analysis: dividend sustainability, financial health, quality scores

Outputs top 20 stocks ranked by composite score.
"""

import argparse
import csv
import io
import json
import math
import os
import re
import sys
from datetime import date, datetime, timezone
from statistics import median
from typing import Optional

from _price_bars import read_price
from _report_provenance import capture, documented
from dividend_history import annual_totals, regular_dividends
from evaluation_coverage import build_evaluation_coverage

try:
    import requests
except ImportError:
    from pathlib import Path as _Path

    print(
        "ERROR: requests library not found. Install this skill's dependencies: "
        f"pip install -r {_Path(__file__).resolve().parents[1] / 'requirements.txt'}",
        file=sys.stderr,
    )
    sys.exit(2)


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

        Criteria:
        - Market cap: Mid-cap or higher
        - Dividend yield: 3%+
        - Dividend growth (3Y): 5%+
        - EPS growth (3Y): Positive
        - P/B: Under 2
        - P/E: Under 20
        - Sales growth (3Y): Positive
        - Geography: USA

        Returns:
            Set of stock symbols
        """
        # Build filter string in FINVIZ format: key_value,key_value,...
        filters = "cap_midover,fa_div_o3,fa_divgrowth_3yo5,fa_eps3years_pos,fa_pb_u2,fa_pe_u20,fa_sales3years_pos,geo_usa"

        params = {
            "type": "stocks",  # Required by /export/screener (#799)
            "v": "151",  # View type
            "f": filters,  # Filter conditions
            "ft": "4",  # File type: CSV export
            "auth": self.api_key,
        }

        try:
            print("Fetching pre-screened stocks from FINVIZ Elite API...", file=sys.stderr)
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
            # Exception text can include a credential-bearing request URL.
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
# run ends with no stocks; an unknown reason falls back to exit 1. Same convention as
# vcp-screener --universe-us (docs/dev/provider-contracts.md). The universe codes are specific
# to the FMP-only company-screener path; the evaluation-stage codes also apply to --use-finviz
# runs. FINVIZ pre-screen failures keep their existing ERROR exit 1.
_ZERO_RESULT_REASONS = {
    "universe_fetch_failed": 1,
    "universe_empty": 1,
    "universe_missing_required_field:symbol": 1,
    "universe_missing_required_field:price": 1,
    "universe_missing_required_field:lastAnnualDividend": 1,
    "incomplete_evaluation": 1,
    "all_candidates_rejected": 0,
}


def _emit_zero_result(reason: str) -> int:
    """Print the single machine-readable reason line to stderr; return its exit code."""
    print(f"ZERO_RESULT_REASON={reason}", file=sys.stderr)
    return _ZERO_RESULT_REASONS.get(reason, 1)


def _usable_number(value) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _usable_revenue_history(statements) -> bool:
    """Every observation consumed by the revenue growth decision must be measured."""
    return len(statements) >= 4 and all(
        isinstance(stmt, dict) and _usable_number(stmt.get("revenue")) for stmt in statements[:4]
    )


def _usable_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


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
    checks = (
        ("symbol", lambda r: _usable_text(r.get("symbol"))),
        ("price", lambda r: _usable_number(r.get("price"))),
        ("lastAnnualDividend", lambda r: _usable_number(r.get("lastAnnualDividend"))),
    )
    for field, usable in checks:
        if not any(usable(r) for r in dict_rows):
            return f"universe_missing_required_field:{field}"
    return None


def explain_empty_screen(rows, incomplete: bool) -> str:
    """Reason code for an FMP-only screen_stocks() that returned no candidates."""
    reason = explain_empty_universe(rows)
    if reason:
        return reason
    return "incomplete_evaluation" if incomplete else "all_candidates_rejected"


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


def _coverage_symbol(value):
    return value.strip().upper() if isinstance(value, str) and value.strip() else None


def _fetch_coverage_reason(client, component, symbol, data):
    if getattr(client, "rate_limit_reached", False):
        return "rate_limited"
    if data:
        return None
    error = getattr(client, "_last_error", None)
    kind = getattr(client, "_last_failure_kind", None)
    skipped = getattr(client, "_skipped_symbols", ())
    if component == "rsi" and any(s.endswith(":" + symbol) for s in skipped):
        return "provider_error"  # No HTTP call occurred; client error state can be unrelated.
    if _is_plan_restriction(error):
        return "plan_gated"
    if kind in {"invalid_json", "response_contract"}:
        return "invalid_data"
    if error or kind:
        return "provider_error"
    return "missing_data"


class _CoverageLedger:
    """Unique observed members, independent of legacy empty-result decisions."""

    def __init__(self):
        self.outcomes = {}
        self.fetches = {}
        self.active = None
        self.last_requested = None

    def include(self, symbols):
        for symbol in symbols:
            key = _coverage_symbol(symbol)
            if key:
                self.outcomes.setdefault(key, "not_requested")

    def key(self, symbol):
        if self.active and self.active[0] == symbol:
            return self.active[1]
        return _coverage_symbol(symbol)

    def record(self, symbol, reason):
        key = self.key(symbol)
        if key in self.outcomes and self.outcomes[key] is not None:
            invalid_identity = self.active and self.active[0] == symbol and not self.active[2]
            self.outcomes[key] = "invalid_data" if invalid_identity else reason

    def reason(self, symbol, component, fallback):
        return self.fetches.get(self.key(symbol), {}).get(component) or fallback


def _coverage(client):
    ledger = getattr(client, "_evaluation_coverage", None)
    if not isinstance(ledger, _CoverageLedger):
        ledger = client._evaluation_coverage = _CoverageLedger()
    return ledger


def _observe_fetch(client, symbol, component, data):
    ledger = _coverage(client)
    key = ledger.key(symbol)
    ledger.last_requested = key
    ledger.fetches.setdefault(key, {})[component] = _fetch_coverage_reason(
        client, component, str(symbol), data
    )
    return data


def _coverage_export(client, stats):
    if stats is not None:
        stats["evaluation_coverage"] = build_evaluation_coverage(_coverage(client).outcomes)


def _coverage_begin(client, stock):
    requested = stock.get("_coverage_requested", stock.get("symbol"))
    _coverage(client).active = (
        stock.get("symbol", ""),
        _coverage_symbol(requested),
        stock.get("_coverage_identity", True),
    )


def _coverage_rate_stop(client, symbol):
    ledger = _coverage(client)
    if ledger.last_requested == ledger.key(symbol):
        ledger.record(symbol, "rate_limited")


def _field_reason(row, fields):
    if not isinstance(row, dict):
        return "missing_data" if row is None else "invalid_data"
    for field in fields:
        value = row.get(field)
        if value is None:
            return "missing_data"
        if not _usable_number(value):
            return "invalid_data"
    return None


def _annual_reason(rows, fields):
    if not isinstance(rows, list):
        return "invalid_data"
    if not rows:
        return "missing_data"
    reasons = [_field_reason(row, fields) for row in rows[:4]]
    return next((reason for reason in reasons if reason), None) or (
        "insufficient_history" if len(rows) < 4 else None
    )


def _first_row_reason(rows, fields):
    if not isinstance(rows, list):
        return "invalid_data"
    return _field_reason(rows[0] if rows else None, fields)


def _coverage_universe(client, rows):
    named_rows = [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    _coverage(client).include(
        row.get("symbol") for row in named_rows if not row.get("isEtf") and not row.get("isFund")
    )
    return named_rows


def _coverage_yield(client, item, minimum):
    reason = _field_reason(item, ("price", "lastAnnualDividend"))
    if reason or item["price"] <= 0:
        _coverage(client).record(item.get("symbol"), reason or "invalid_data")
    elif math.isfinite(item["lastAnnualDividend"] / item["price"] * 100):
        if item["lastAnnualDividend"] / item["price"] * 100 < minimum:
            _coverage(client).record(item.get("symbol"), None)
    else:
        _coverage(client).record(item.get("symbol"), "invalid_data")


def _coverage_cap(client, rows, cap):
    kept = {_coverage_symbol(row.get("symbol")) for row in rows[:cap]}
    for row in rows[cap:]:
        if _coverage_symbol(row.get("symbol")) not in kept:
            _coverage(client).record(row.get("symbol"), "candidate_limit")


def _coverage_ratios(client, symbol, ratios, pe_max, pb_max):
    reason = _first_row_reason(ratios, ("priceToEarningsRatio", "priceToBookRatio"))
    if reason:
        _coverage(client).record(symbol, _coverage(client).reason(symbol, "valuation", reason))
    elif not (
        0 < ratios[0]["priceToEarningsRatio"] <= pe_max
        and 0 < ratios[0]["priceToBookRatio"] <= pb_max
    ):
        _coverage(client).record(symbol, None)


def _coverage_initial_candidates(client, max_candidates, stats):
    try:
        return client.screen_stocks(
            dividend_yield_min=3.0, pe_max=20, pb_max=2, max_candidates=max_candidates
        )
    except FMPPlanRestrictedError:
        _coverage_export(client, stats)
        raise


def _usable_quote(quote):
    return isinstance(quote, list) and bool(quote) and isinstance(quote[0], dict)


def _coverage_quote(client, symbol, quote):
    if not _usable_quote(quote):
        reason = "invalid_data" if quote else "missing_data"
        _coverage(client).record(symbol, _coverage(client).reason(symbol, "quote", reason))
        return
    if _coverage_symbol(quote[0].get("symbol")) != _coverage_symbol(symbol):
        _coverage(client).record(symbol, "invalid_data")


def _coverage_quote_row(symbol, row):
    row["_coverage_requested"] = symbol
    row["_coverage_identity"] = _coverage_symbol(row.get("symbol")) == _coverage_symbol(symbol)
    return row


def _enrich_ratios(stock, ratios):
    if isinstance(ratios, list) and ratios and isinstance(ratios[0], dict):
        stock["pe"] = ratios[0].get("priceToEarningsRatio")
        stock["priceToBook"] = ratios[0].get("priceToBookRatio")


def _coverage_rejection(client, symbol, component, reason):
    _coverage(client).record(
        symbol, _coverage(client).reason(symbol, component, reason) if reason else None
    )


def _dividend_reason(history, cagr, annual):
    rows = regular_dividends(history, date.today())
    if rows is None or annual_totals(rows) is None:
        return "invalid_data"
    if not rows:
        return "missing_data"
    if not (_usable_number(cagr) and _usable_number(annual) and annual > 0):
        return "insufficient_history"
    return None


def _rsi_reason(prices, rsi):
    if not isinstance(prices, list):
        return "invalid_data"
    if not prices:
        return "missing_data"
    if any(read_price(row, "close") is None for row in prices):
        return "invalid_data"
    if len(prices) < 20:
        return "insufficient_history"
    return None if _usable_number(rsi) and 0 <= rsi <= 100 else "invalid_data"


def _growth_reason(rows, field, cagr):
    reason = _annual_reason(rows, (field,))
    if reason:
        return reason
    return None if rows[3][field] > 0 and _usable_number(cagr) else "invalid_data"


def _actual_yield_reason(stock, actual_yield):
    reason = _field_reason(stock, ("price",))
    return reason or (
        None if stock["price"] > 0 and _usable_number(actual_yield) else "invalid_data"
    )


def _classification_reason(stock):
    if type(stock.get("isReit")) is bool:
        return None
    industry = stock.get("industry")
    if isinstance(industry, str):
        return "missing_data" if industry.strip().casefold() in {"", "n/a", "unknown"} else None
    return "missing_data" if industry is None else "invalid_data"


def _stability_reason(history, stability):
    rows = regular_dividends(history, date.today(), completed_only=True)
    if rows is None or annual_totals(rows) is None:
        return "invalid_data"
    if len(annual_totals(rows)) < 3:
        return "insufficient_history"
    return None if _usable_number(stability.get("volatility_pct")) else "invalid_data"


def _sustainability_reason(stock, income, flows, sustainability):
    classification = _classification_reason(stock)
    if classification:
        return classification
    if sustainability["fcf_coverage_status"] == "NO_DIVIDEND":
        return None
    if StockAnalyzer.is_reit(stock):
        reason = _first_row_reason(
            flows, ("netIncome", "depreciationAndAmortization", "dividendsPaid")
        )
        return reason or (
            None if _usable_number(sustainability["payout_ratio"]) else "invalid_data"
        )
    if _usable_number(sustainability["payout_ratio"]) and sustainability["payout_ratio"] >= 80:
        return None
    if sustainability["fcf_coverage_status"] in {
        "NEGATIVE_FCF",
        "ZERO_FCF",
        "INSUFFICIENT_FCF",
        "AT_LIMIT",
    }:
        return None
    fields = ("dividendsPaid", "operatingCashFlow", "capitalExpenditure")
    reason = _first_row_reason(flows, fields) or _first_row_reason(income, ("netIncome",))
    if reason:
        return reason
    return (
        None
        if all(
            _usable_number(sustainability[field])
            for field in ("payout_ratio", "fcf_amount", "fcf_payout_ratio")
        )
        else "invalid_data"
    )


def _health_reason(rows, health):
    debt = _first_row_reason(rows, ("totalDebt", "totalStockholdersEquity"))
    current = _first_row_reason(rows, ("totalCurrentAssets", "totalCurrentLiabilities"))
    debt_valid = (
        not debt
        and rows[0]["totalStockholdersEquity"] > 0
        and _usable_number(health["debt_to_equity"])
    )
    current_valid = (
        not current
        and rows[0]["totalCurrentLiabilities"] > 0
        and _usable_number(health["current_ratio"])
    )
    if debt_valid and health["debt_to_equity"] >= 2:
        return None
    if current_valid and health["current_ratio"] <= 1:
        return None
    return debt or current or (None if debt_valid and current_valid else "invalid_data")


def _quality_reason(metrics, income, quality):
    reason = _first_row_reason(metrics, ("roe",)) or _first_row_reason(
        income, ("revenue", "netIncome")
    )
    if reason:
        return reason
    converted = (metrics[0]["roe"] * 100, quality["profit_margin"], quality["quality_score"])
    return (
        None
        if income[0]["revenue"] > 0 and all(_usable_number(v) for v in converted)
        else "invalid_data"
    )


def _coverage_ranked(client, symbol, stock, inputs, calculated):
    ledger = _coverage(client)
    local = {
        "quote_identity": None if stock.get("_coverage_identity", True) else "invalid_data",
        "valuation": _field_reason(stock, ("pe", "priceToBook")),
        "rsi": _rsi_reason(inputs["prices"], calculated["rsi"]),
        "dividend_growth": _dividend_reason(inputs["dividends"], *calculated["dividend_growth"]),
        "dividend_yield": _actual_yield_reason(stock, calculated["dividend_yield"]),
        "revenue_growth": _growth_reason(inputs["income"], "revenue", calculated["revenue_growth"]),
        "eps_growth": _growth_reason(inputs["income"], "eps", calculated["eps_growth"]),
        "dividend_stability": _stability_reason(inputs["dividends"], calculated["stability"]),
        "reit_classification": _classification_reason(stock),
        "sustainability": _sustainability_reason(
            stock, inputs["income"], inputs["cashflow"], calculated["sustainability"]
        ),
        "financial_health": _health_reason(inputs["balance"], calculated["health"]),
        "quality": _quality_reason(inputs["metrics"], inputs["income"], calculated["quality"]),
    }
    components = {
        "dividend_growth": "dividends",
        "dividend_stability": "dividends",
        "revenue_growth": "income",
        "eps_growth": "income",
        "reit_classification": "profile",
        "sustainability": "cashflow",
        "financial_health": "balance",
        "quality": "key_metrics",
    }
    gaps = {
        name: ledger.reason(symbol, components.get(name, name), reason)
        for name, reason in local.items()
        if reason
    }
    ledger.record(symbol, next(iter(gaps.values()), None))
    return {"evaluation_unavailable": gaps} if gaps else {}


def _coverage_console(stats):
    block = stats.get("evaluation_coverage")
    if block:
        reasons = ", ".join(
            f"{key}={value}" for key, value in block["not_evaluated_reasons"].items()
        )
        print(
            f"Evaluation coverage: {block['evaluated']} / {block['universe_size']} "
            f"({block['verdict']})" + (f"; {reasons}" if reasons else ""),
            file=sys.stderr,
        )
        if block["verdict"] != "complete":
            print(
                "Incomplete evaluation: results are undetermined; ranked rows may retain fallback scores.",
                file=sys.stderr,
            )


def _coverage_json(output, stats):
    if "evaluation_coverage" in stats:
        output["evaluation_coverage"] = stats["evaluation_coverage"]


class FMPClient(SharedFMPClient):
    """Domain adapters backed by the generated shared FMP transport."""

    def screen_stocks(
        self,
        dividend_yield_min: float,
        pe_max: float,
        pb_max: float,
        market_cap_min: float = 2_000_000_000,
        max_candidates: int = 300,
    ) -> list[dict]:
        """Screen value-dividend candidates (dividend yield, P/E, P/B).

        The retired v3 stock-screener filtered by dividend yield / P/E / P/B
        server-side. /stable/company-screener cannot (it has no such params and
        returns no yield/P/E/P/B fields), so the same three gates are applied
        client-side, preserving the original criteria:

        1. company-screener returns the market-cap + exchange universe.
        2. A dividend-yield estimate (lastAnnualDividend / price) from the
           screener payload pre-filters to >= dividend_yield_min — free, no
           extra calls. ETFs / funds are dropped (no income statement to
           analyze downstream).
        3. The largest ``max_candidates`` (by market cap) are checked against
           /stable/ratios for priceToEarningsRatio <= pe_max and
           priceToBookRatio <= pb_max. The cap bounds API usage (one ratios
           call per candidate); raise it for broader coverage.

        Note: candidates are prioritized by market cap, not yield. Sorting by
        the estimated yield surfaces distorted values (special distributions /
        stale data on illiquid or delisted names produce absurd "yields"),
        whereas market cap surfaces the liquid quality payers the screen targets.
        """
        # Symbols dropped at gate 2 because /stable/ratios is plan-restricted
        # (issue #777); read by screen_value_dividend_stocks after the call.
        self.plan_restricted_ratios_skipped = 0
        raw_universe = self._get(
            "stock-screener",
            {
                "marketCapMoreThan": market_cap_min,
                "exchange": "NASDAQ,NYSE",
                "limit": 10000,
            },
        )
        # Read by screen_value_dividend_stocks to explain an empty result.
        self.universe_rows = raw_universe if isinstance(raw_universe, list) else None
        self.screen_incomplete = False
        universe = _coverage_universe(self, self.universe_rows)

        if not universe and _is_plan_restriction(self._last_error):
            raise FMPPlanRestrictedError(
                "FMP plan does not include the stock screener endpoint required "
                "for FMP-only screening (HTTP 402/403). Use --use-finviz, or "
                "switch to an FMP plan that includes the screener. See "
                "docs/en/getting-started.md#fmp-plans.",
                reason="universe_fetch_failed",
            )

        # Gate 1: dividend yield, estimated from screener fields (no extra calls).
        yield_candidates = []
        for item in universe:
            if item.get("isEtf") or item.get("isFund"):
                continue  # not an operating company; no statements to analyze
            _coverage_yield(self, item, dividend_yield_min)
            price = item.get("price")
            last_div = item.get("lastAnnualDividend")
            if not (_usable_number(price) and _usable_number(last_div)):
                self.screen_incomplete = True
                continue
            if price <= 0:
                continue
            est_yield = (last_div / price) * 100
            if est_yield >= dividend_yield_min:
                item = dict(item)
                item["_est_yield"] = est_yield
                yield_candidates.append(item)

        # Prioritize the largest dividend payers (liquid, with price history)
        # and cap to bound the per-candidate ratios calls.
        yield_candidates.sort(key=lambda s: s.get("marketCap") or 0, reverse=True)
        _coverage_cap(self, yield_candidates, max_candidates)
        yield_candidates = yield_candidates[:max_candidates]

        # Gate 2 + 3: P/E and P/B via /stable/ratios (one call per candidate).
        survivors = []
        plan_restricted_ratios = 0
        for item in yield_candidates:
            if self.rate_limit_reached:
                self.screen_incomplete = True
                break
            symbol = item.get("symbol")
            if not symbol:
                continue
            ratios = _observe_fetch(
                self, symbol, "valuation", self._get(f"ratios/{symbol}", {"limit": 1})
            )
            _coverage_ratios(self, symbol, ratios, pe_max, pb_max)
            first = ratios[0] if isinstance(ratios, list) and ratios else None
            first = first if isinstance(first, dict) else {}
            pe = first.get("priceToEarningsRatio")
            pb = first.get("priceToBookRatio")
            if not (_usable_number(pe) and _usable_number(pb)):
                # No explicit P/E and P/B comparison for this symbol: it was not evaluated.
                self.screen_incomplete = True
                if _is_plan_restriction(self._last_error):
                    plan_restricted_ratios += 1
                continue
            if 0 < pe <= pe_max and 0 < pb <= pb_max:
                item["pe"] = pe
                item["priceToBook"] = pb
                survivors.append(item)
        self.plan_restricted_ratios_skipped = plan_restricted_ratios
        if not survivors and plan_restricted_ratios:
            raise FMPPlanRestrictedError(
                "FMP plan does not include the ratios endpoint required for the "
                "P/E and P/B gates of FMP-only screening (HTTP 402/403). Use "
                "--use-finviz, or switch to an FMP plan that includes ratios. See "
                "docs/en/getting-started.md#fmp-plans."
            )
        return survivors

    def get_income_statement(self, symbol: str, limit: int = 5) -> list[dict]:
        """Get income statement"""
        return self._get(f"income-statement/{symbol}", {"limit": limit}) or []

    def get_balance_sheet(self, symbol: str, limit: int = 5) -> list[dict]:
        """Get balance sheet"""
        return self._get(f"balance-sheet-statement/{symbol}", {"limit": limit}) or []

    def get_cash_flow(self, symbol: str, limit: int = 5) -> list[dict]:
        """Get cash flow statement"""
        return self._get(f"cash-flow-statement/{symbol}", {"limit": limit}) or []

    def get_key_metrics(self, symbol: str, limit: int = 5) -> list[dict]:
        """Get key metrics"""
        return self._get(f"key-metrics/{symbol}", {"limit": limit}) or []

    def get_dividend_history(self, symbol: str) -> list[dict]:
        """Get dividend history"""
        return self._get(f"historical-price-full/stock_dividend/{symbol}") or {}

    def get_company_profile(self, symbol: str) -> Optional[dict]:
        """Get company profile including sector information."""
        result = self._get(f"profile/{symbol}")
        if result and isinstance(result, list) and len(result) > 0:
            return result[0]
        return None

    def get_historical_prices(self, symbol: str, days: int = 30) -> Optional[list[dict]]:
        data = self.get_dividend_prices(symbol, days)
        return data if data is not None else []


class RSICalculator:
    """Calculate RSI (Relative Strength Index)"""

    @staticmethod
    def calculate_rsi(prices: list[float], period: int = 14) -> Optional[float]:
        """
        Calculate RSI from price data.

        Args:
            prices: List of closing prices (oldest to newest)
            period: RSI period (default 14)

        Returns:
            RSI value (0-100) or None if insufficient data
        """
        if type(period) is not int or period <= 0:
            return None
        if len(prices) < period + 1:
            return None
        if any(read_price({"close": price}, "close") is None for price in prices):
            return None

        # Calculate price changes
        changes = [prices[i] - prices[i - 1] for i in range(1, len(prices))]

        # Separate gains and losses
        gains = [max(0, change) for change in changes]
        losses = [abs(min(0, change)) for change in changes]

        # Calculate initial average gain/loss
        avg_gain = sum(gains[:period]) / period
        avg_loss = sum(losses[:period]) / period

        # Smooth using Wilder's method for remaining periods
        for i in range(period, len(changes)):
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
    """Analyzes stock data and calculates scores"""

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
    def calculate_cagr(start_value: float, end_value: float, years: int) -> Optional[float]:
        """Calculate Compound Annual Growth Rate"""
        if start_value <= 0 or end_value <= 0 or years <= 0:
            return None
        return (pow(end_value / start_value, 1 / years) - 1) * 100

    @staticmethod
    def check_positive_trend(values: list[float]) -> bool:
        """Check if values show positive trend (允许一次回落)"""
        if len(values) < 3:
            return False

        # Check overall trend: first < last
        if values[0] >= values[-1]:
            return False

        # Allow one dip but overall upward trend
        dips = sum(1 for i in range(1, len(values)) if values[i] < values[i - 1])
        return dips <= 1

    @staticmethod
    def _cadence_window(rows, years_back: int, today):
        """Select the (years_back + 1) payment-year window from regular rows.

        Cadence is inferred from ex-date intervals only. FMP's per-row
        ``frequency`` labels are inconsistent (a normal quarterly payment can
        be tagged ``Irregular`` or ``Monthly``), so they never veto a cadence
        the intervals support. Returns ``(selected, ppy)`` or ``None``.
        """
        if not rows or len(rows) < 2 or len({r[0] for r in rows}) != len(rows):
            return None
        gaps = [(rows[i][0] - rows[i - 1][0]).days for i in range(1, len(rows))]
        typical = median(gaps[-27:])
        candidates = [
            ppy for ppy in (12, 4, 2, 1) if abs(typical - 365.25 / ppy) <= 0.2 * (365.25 / ppy)
        ]
        if len(candidates) != 1:
            return None
        ppy = candidates[0]
        needed = ppy * (years_back + 1)
        if len(rows) < needed:
            return None
        selected = rows[-needed:]
        interval = 365.25 / ppy
        selected_gaps = [
            (selected[i][0] - selected[i - 1][0]).days for i in range(1, len(selected))
        ]
        if any(not 0.5 * interval <= gap <= 1.5 * interval for gap in selected_gaps):
            return None
        if any(
            abs((selected[i + ppy][0] - selected[i][0]).days - 365.25) > 31
            for i in range(len(selected) - ppy)
        ):
            # A semiannual payer can move its ex-dates while still paying twice
            # in each calendar year (for example DEO's 2025/2026 date shift).
            # Admit only full consecutive calendar buckets, corroborated by
            # semiannual metadata; keep all interval and freshness guards.
            if ppy != 2:
                return None
            first_year, last_year = selected[0][0].year, selected[-1][0].year
            if last_year - first_year != years_back:
                return None
            for year in range(first_year, last_year + 1):
                if sum(r[0].year == year for r in rows) != ppy:
                    return None
            for _, _, frequency in selected:
                if isinstance(frequency, str):
                    frequency = frequency.lower().replace("-", "").replace("_", "").replace(" ", "")
                    if frequency not in {"semiannual", "2"}:
                        return None
                elif isinstance(frequency, bool) or frequency != 2:
                    return None
        if (today - selected[-1][0]).days > interval + min(31, interval / 2):
            return None
        return selected, ppy

    @staticmethod
    def analyze_dividend_growth(
        dividend_history: list[dict],
        years_back: int = 3,
        as_of=None,
        diagnostics: Optional[dict] = None,
    ) -> tuple[Optional[float], bool, Optional[float]]:
        """Regular payment-year CAGR, consistency and latest annual cash sum.

        Annual buckets contain N regular payments at a cadence inferred from
        ex-date intervals; fixed 365-day cuts must not produce four-versus-five
        payment comparisons. If that check fails and the recent rows contain
        ``Irregular``-labelled payments, retry once without them (treating them
        as supplementals); ``diagnostics["supplementals_excluded"]`` records how
        many rows were dropped when the retry is used. Otherwise fail closed.
        """
        from datetime import date as _date

        today = as_of or _date.today()
        if isinstance(years_back, bool) or not isinstance(years_back, int) or years_back < 1:
            return None, False, None
        rows = regular_dividends(dividend_history, today)
        if not rows:
            return None, False, None
        found = StockAnalyzer._cadence_window(rows, years_back, today)
        if found is None:
            irregular = {
                r[0] for r in rows if isinstance(r[2], str) and r[2].strip().lower() == "irregular"
            }
            if any(r[0] in irregular for r in rows[-48:]):
                found = StockAnalyzer._cadence_window(
                    [r for r in rows if r[0] not in irregular],
                    years_back,
                    today,
                )
                if found is not None and diagnostics is not None:
                    diagnostics["supplementals_excluded"] = len(irregular)
        if found is None:
            return None, False, None
        selected, ppy = found
        needed = len(selected)
        try:
            windows = [
                math.fsum(r[1] for r in selected[i : i + ppy]) for i in range(0, needed, ppy)
            ]
            if any(not math.isfinite(v) or v <= 0 for v in windows):
                return None, False, None
            cagr = StockAnalyzer.calculate_cagr(windows[0], windows[-1], years_back)
        except (OverflowError, ValueError):
            return None, False, None
        if cagr is None or not math.isfinite(cagr):
            return None, False, None
        consistent = all(windows[i] >= windows[i - 1] * 0.95 for i in range(1, len(windows)))
        return cagr, consistent, windows[-1]

    @staticmethod
    def analyze_revenue_growth(income_statements: list[dict]) -> tuple[bool, Optional[float]]:
        """Analyze revenue growth trend"""
        if len(income_statements) < 4:
            return False, None

        if not _usable_revenue_history(income_statements):
            return False, None
        revenues = [stmt["revenue"] for stmt in income_statements[:4]]
        revenues.reverse()  # Oldest to newest

        positive_trend = StockAnalyzer.check_positive_trend(revenues)
        cagr = (
            StockAnalyzer.calculate_cagr(revenues[0], revenues[-1], 3) if revenues[0] > 0 else None
        )

        return positive_trend, cagr

    @staticmethod
    def analyze_eps_growth(income_statements: list[dict]) -> tuple[bool, Optional[float]]:
        """Analyze EPS growth trend"""
        if len(income_statements) < 4:
            return False, None

        eps_values = [stmt.get("eps", 0) for stmt in income_statements[:4]]
        eps_values.reverse()  # Oldest to newest

        positive_trend = StockAnalyzer.check_positive_trend(eps_values)
        cagr = (
            StockAnalyzer.calculate_cagr(eps_values[0], eps_values[-1], 3)
            if eps_values[0] > 0
            else None
        )

        return positive_trend, cagr

    @staticmethod
    def analyze_dividend_sustainability(
        income_statements: list[dict], cash_flows: list[dict], is_reit: bool = False
    ) -> dict:
        """
        Analyze dividend sustainability.

        For REITs, uses FFO-based payout ratio instead of net income-based.

        Args:
            income_statements: List of income statements (newest first)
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
            # FFO means a usable FFO payout assessment, including dividend data.
            "sustainability_basis": "FFO_UNAVAILABLE" if is_reit else "EARNINGS_AND_FCF",
            "sustainable": False,
            "sustainability_note": "Required cash-flow data is unavailable; sustainability cannot be confirmed.",
        }

        if not cash_flows:
            return result

        latest_cf = cash_flows[0]
        raw_dividends = StockAnalyzer._finite_amount(latest_cf.get("dividendsPaid"))
        dividends_paid = abs(raw_dividends) if raw_dividends is not None else None

        operating_cf = StockAnalyzer._finite_amount(latest_cf.get("operatingCashFlow"))
        capex = StockAnalyzer._finite_amount(latest_cf.get("capitalExpenditure"))
        if operating_cf is not None and capex is not None:
            fcf = operating_cf - abs(capex)
            if math.isfinite(fcf):
                result["fcf_amount"] = fcf
                result["fcf_status"] = "POSITIVE" if fcf > 0 else "NEGATIVE" if fcf < 0 else "ZERO"
            else:
                result["fcf_status"] = "NON_FINITE"
                result["fcf_coverage_status"] = "NON_FINITE"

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
                result["sustainability_basis"] = "FFO"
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
            if income_statements:
                latest_income = income_statements[0]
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
            elif result["fcf_coverage_status"] == "NON_FINITE":
                result["sustainability_note"] = (
                    "Derived free cash flow is non-finite; dividend coverage cannot be assessed."
                )
            elif result["fcf_coverage_status"] == "MISSING_DATA":
                result["sustainability_note"] = (
                    "Free cash flow cannot be calculated from available data."
                )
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
    def analyze_financial_health(balance_sheets: list[dict]) -> dict:
        """Analyze financial health metrics"""
        result = {"debt_to_equity": None, "current_ratio": None, "healthy": False}

        if not balance_sheets:
            return result

        latest_bs = balance_sheets[0]

        # Debt-to-Equity ratio
        total_debt = latest_bs.get("totalDebt", 0)
        shareholders_equity = latest_bs.get("totalStockholdersEquity", 0)

        if shareholders_equity > 0:
            result["debt_to_equity"] = total_debt / shareholders_equity

        # Current ratio
        current_assets = latest_bs.get("totalCurrentAssets", 0)
        current_liabilities = latest_bs.get("totalCurrentLiabilities", 0)

        if current_liabilities > 0:
            result["current_ratio"] = current_assets / current_liabilities

        # Healthy if D/E < 2.0 and Current Ratio > 1.0
        if result["debt_to_equity"] is not None and result["current_ratio"] is not None:
            result["healthy"] = result["debt_to_equity"] < 2.0 and result["current_ratio"] > 1.0

        return result

    @staticmethod
    def analyze_dividend_stability(dividend_history: dict, as_of=None) -> dict:
        """
        Analyze dividend stability and growth consistency.

        Evaluates:
        - Year-over-year dividend growth
        - Volatility (variation in annual dividends)
        - Consecutive years of growth

        Args:
            dividend_history: Dict with 'historical' key containing dividend records

        Returns:
            Dict with is_stable, is_growing, volatility_pct, years_of_growth
        """
        result = {
            "is_stable": False,
            "is_growing": False,
            "volatility_pct": None,
            "years_of_growth": 0,
            "annual_dividends": {},
        }

        from datetime import date as _date

        rows = regular_dividends(dividend_history, as_of or _date.today(), completed_only=True)
        if not rows:
            return result
        totals = annual_totals(rows)
        if totals is None:
            return result
        annual_dividends = {str(year): amount for year, amount in totals.items()}

        if len(annual_dividends) < 3:
            return result

        result["annual_dividends"] = annual_dividends

        # Get sorted years (newest to oldest for analysis)
        years = sorted(annual_dividends.keys(), reverse=True)
        div_values = [annual_dividends[y] for y in years]

        # Calculate volatility (coefficient of variation)
        if len(div_values) >= 2:
            avg_div = sum(v / len(div_values) for v in div_values)
            if avg_div > 0:
                max_div = max(div_values)
                min_div = min(div_values)
                # Volatility as percentage variation from average
                volatility = ((max_div - min_div) / avg_div) * 100
                result["volatility_pct"] = round(volatility, 1)

                # Stable if volatility < 50% (allowing some variation)
                result["is_stable"] = volatility < 50

        # Count consecutive years of growth (from oldest to newest)
        years_oldest_first = sorted(annual_dividends.keys())
        div_values_oldest_first = [annual_dividends[y] for y in years_oldest_first]

        years_of_growth = 0
        for i in range(1, len(div_values_oldest_first)):
            # Allow small decrease (5%) as "no cut"
            if (
                int(years_oldest_first[i]) == int(years_oldest_first[i - 1]) + 1
                and div_values_oldest_first[i] >= div_values_oldest_first[i - 1] * 0.95
            ):
                years_of_growth += 1
            else:
                years_of_growth = 0  # Reset on dividend cut

        result["years_of_growth"] = years_of_growth

        # Growing if at least 2 consecutive years of growth and overall uptrend
        if len(div_values_oldest_first) >= 3:
            overall_growth = div_values_oldest_first[-1] > div_values_oldest_first[0]
            result["is_growing"] = years_of_growth >= 2 and overall_growth

        return result

    @staticmethod
    def analyze_revenue_trend(income_statements: list[dict]) -> dict:
        """
        Analyze revenue trend for year-over-year growth.

        Args:
            income_statements: List of income statements (newest first)

        Returns:
            Dict with is_uptrend, years_of_growth, cagr
        """
        result = {"is_uptrend": False, "years_of_growth": 0, "cagr": None}

        if len(income_statements) < 3:
            return result

        # Get revenues (newest first in input, reverse for analysis)
        revenues = [stmt.get("revenue", 0) for stmt in income_statements[:4]]
        revenues_oldest_first = list(reversed(revenues))

        # Count years of growth
        years_of_growth = 0
        for i in range(1, len(revenues_oldest_first)):
            if revenues_oldest_first[i] > revenues_oldest_first[i - 1]:
                years_of_growth += 1
            else:
                # Allow one dip but don't reset completely
                pass

        result["years_of_growth"] = years_of_growth

        # Calculate CAGR
        if revenues_oldest_first[0] > 0 and revenues_oldest_first[-1] > 0:
            years = len(revenues_oldest_first) - 1
            if years > 0:
                cagr = (
                    pow(revenues_oldest_first[-1] / revenues_oldest_first[0], 1 / years) - 1
                ) * 100
                result["cagr"] = round(cagr, 2)

        # Uptrend if overall growth and at least 2 years of growth
        overall_growth = revenues_oldest_first[-1] > revenues_oldest_first[0]
        result["is_uptrend"] = overall_growth and years_of_growth >= 2

        return result

    @staticmethod
    def analyze_earnings_trend(income_statements: list[dict]) -> dict:
        """
        Analyze earnings/profit trend for year-over-year growth.

        Args:
            income_statements: List of income statements (newest first)

        Returns:
            Dict with is_uptrend, years_of_growth, cagr
        """
        result = {"is_uptrend": False, "years_of_growth": 0, "cagr": None}

        if len(income_statements) < 3:
            return result

        # Get net income (newest first in input, reverse for analysis)
        earnings = [stmt.get("netIncome", 0) for stmt in income_statements[:4]]
        earnings_oldest_first = list(reversed(earnings))

        # Check for negative earnings (not a good sign)
        if any(e <= 0 for e in earnings_oldest_first):
            return result

        # Count years of growth
        years_of_growth = 0
        for i in range(1, len(earnings_oldest_first)):
            if earnings_oldest_first[i] > earnings_oldest_first[i - 1]:
                years_of_growth += 1

        result["years_of_growth"] = years_of_growth

        # Calculate CAGR
        if earnings_oldest_first[0] > 0 and earnings_oldest_first[-1] > 0:
            years = len(earnings_oldest_first) - 1
            if years > 0:
                cagr = (
                    pow(earnings_oldest_first[-1] / earnings_oldest_first[0], 1 / years) - 1
                ) * 100
                result["cagr"] = round(cagr, 2)

        # Uptrend if overall growth and at least 2 years of growth
        overall_growth = earnings_oldest_first[-1] > earnings_oldest_first[0]
        result["is_uptrend"] = overall_growth and years_of_growth >= 2

        return result

    @staticmethod
    def calculate_stability_score(stability: dict) -> float:
        """
        Calculate a stability score based on dividend stability metrics.

        Args:
            stability: Dict from analyze_dividend_stability

        Returns:
            Score from 0-100
        """
        score = 0

        # Stability bonus (max 40 points)
        if stability.get("is_stable"):
            score += 40
        elif stability.get("volatility_pct") is not None:
            # Partial credit for lower volatility
            volatility = stability["volatility_pct"]
            if volatility < 100:
                score += max(0, 40 - (volatility * 0.4))

        # Growth bonus (max 30 points)
        if stability.get("is_growing"):
            score += 30

        # Years of growth bonus (max 30 points, 10 per year)
        years = stability.get("years_of_growth", 0)
        score += min(years * 10, 30)

        return round(score, 1)

    @staticmethod
    def calculate_quality_score(key_metrics: list[dict], income_statements: list[dict]) -> dict:
        """Calculate quality scores (ROE, Profit Margin)"""
        result = {"roe": None, "profit_margin": None, "quality_score": 0}

        if not key_metrics or not income_statements:
            return result

        # ROE (Return on Equity)
        latest_metrics = key_metrics[0]
        result["roe"] = StockAnalyzer._finite_amount(latest_metrics.get("roe"))

        # Profit Margin
        latest_income = income_statements[0]
        revenue = latest_income.get("revenue", 0)
        net_income = latest_income.get("netIncome", 0)

        if revenue > 0:
            result["profit_margin"] = (net_income / revenue) * 100

        # Quality score (0-100)
        score = 0
        if result["roe"]:
            roe_pct = result["roe"] * 100
            score += min(roe_pct / 20 * 50, 50)  # Max 50 points for 20%+ ROE

        if result["profit_margin"]:
            score += min(result["profit_margin"] / 15 * 50, 50)  # Max 50 points for 15%+ margin

        result["quality_score"] = round(score, 1)

        return result


def _set_zero_reason(stats: Optional[dict], reason: str) -> None:
    """Record why the run ended with no stocks, for the CLI to emit."""
    if stats is not None:
        stats["zero_result_reason"] = reason


def _explain_no_candidates(client, finviz_mode: bool) -> str:
    """Reason code for a run whose candidate stage produced no candidates."""
    if finviz_mode:
        return "incomplete_evaluation"  # every FINVIZ quote lookup came back empty
    if not hasattr(client, "universe_rows"):
        return "unknown"
    return explain_empty_screen(client.universe_rows, client.screen_incomplete)


def _decide(decided: set, symbol, ok: bool) -> None:
    """Record that ``symbol`` was rejected by a named criterion on usable data."""
    decided.update([symbol] if ok else [])


def _well_formed_dividends(history) -> bool:
    """True for usable eligible payments, including a valid empty history."""
    rows = regular_dividends(history, date.today())
    return rows is not None and annual_totals(rows) is not None


def _record_empty_analysis(stats, results, client, expected: set, decided: set) -> None:
    """After the analysis loop: record the reason code when no stock qualified.

    A symbol counts as evaluated only if it reached an explicit threshold decision; any
    expected symbol with neither a result nor a recorded rejection makes the run incomplete.
    """
    if results:
        return
    incomplete = bool(expected - decided) or getattr(client, "screen_incomplete", False)
    reason = "incomplete_evaluation" if incomplete else "all_candidates_rejected"
    _set_zero_reason(stats, reason)


def _finish_empty_run(stats: dict) -> None:
    """Emit the reason line for a run with no stocks; exit when its code is non-zero."""
    print("\nNo stocks found matching all criteria.", file=sys.stderr)
    _coverage_console(stats)
    code = _emit_zero_result(stats.get("zero_result_reason", "unknown"))
    if code:
        sys.exit(code)


def screen_value_dividend_stocks(
    fmp_api_key: str,
    top_n: int = 20,
    finviz_symbols: Optional[set[str]] = None,
    max_candidates: int = 300,
    stats: Optional[dict] = None,
) -> list[dict]:
    """
    Main screening function

    Args:
        fmp_api_key: Financial Modeling Prep API key
        top_n: Number of top stocks to return
        finviz_symbols: Optional set of symbols from FINVIZ pre-screening
        stats: Optional dict filled with run statistics; currently
            plan_gated_skipped, the number of candidates skipped because a
            per-symbol analysis call was plan-restricted (issue #777).

    Returns:
        List of stocks with detailed analysis, sorted by composite score
    """
    client = FMPClient(fmp_api_key)
    _coverage(client).include(finviz_symbols or ())
    analyzer = StockAnalyzer()
    rsi_calc = RSICalculator()

    # Symbols rejected by a named threshold on usable data. An empty run is a quiet day only
    # if every candidate is in here; anything else was never really evaluated.
    decided: set[str] = set()

    # Step 1: Get candidate list
    gate2_plan_gated = 0
    if finviz_symbols:
        print(
            f"Step 1: Using FINVIZ pre-screened symbols ({len(finviz_symbols)} stocks)...",
            file=sys.stderr,
        )
        # Convert FINVIZ symbols to candidate format for FMP analysis
        # Fetch quote + profile to get sector information
        candidates = []
        plan_restricted = False
        print("Fetching quote and profile data from FMP for FINVIZ symbols...", file=sys.stderr)
        for symbol in finviz_symbols:
            quote = _observe_fetch(client, symbol, "quote", client._get(f"quote/{symbol}"))
            _coverage_quote(client, symbol, quote)
            if _usable_quote(quote):
                stock_data = _coverage_quote_row(symbol, quote[0].copy())
                # Fetch profile for sector information
                profile = _observe_fetch(
                    client, symbol, "profile", client.get_company_profile(symbol)
                )
                if profile:
                    stock_data["sector"] = profile.get("sector", "N/A")
                    stock_data["industry"] = profile.get("industry", "")
                    stock_data["companyName"] = profile.get(
                        "companyName", stock_data.get("name", "")
                    )
                # /stable quote omits P/E and P/B (v3 quote carried them); pull
                # them from /stable/ratios so the report's pe_ratio / pb_ratio
                # stay populated for FINVIZ-sourced candidates too.
                ratios = _observe_fetch(
                    client, symbol, "valuation", client._get(f"ratios/{symbol}", {"limit": 1})
                )
                _enrich_ratios(stock_data, ratios)
                candidates.append(stock_data)

            if _is_plan_restriction(getattr(client, "_last_error", None)):
                plan_restricted = True

            if client.rate_limit_reached:
                print(
                    f"⚠️  FMP rate limit reached while fetching quotes. Using {len(candidates)} symbols.",
                    file=sys.stderr,
                )
                break

        if not candidates and plan_restricted:
            _coverage_export(client, stats)
            raise FMPPlanRestrictedError(
                "FMP plan does not include the quote endpoint required to enrich "
                "FINVIZ candidates (HTTP 402/403); the ratios/profile lookups that "
                "depend on it are unavailable too. --use-finviz is already active; "
                "switch to an FMP plan that includes quote access. See "
                "docs/en/getting-started.md#fmp-plans."
            )

        print(
            f"Retrieved quote and profile data for {len(candidates)} symbols from FMP",
            file=sys.stderr,
        )
    else:
        print(
            "Step 1: Initial screening using FMP Stock Screener (Dividend Yield >= 3.0%, P/E <= 20, P/B <= 2)...",
            file=sys.stderr,
        )
        print("Criteria: Div Yield >= 3.0%, Div Growth >= 4.0% CAGR", file=sys.stderr)
        candidates = _coverage_initial_candidates(client, max_candidates, stats)
        gate2_plan_gated = getattr(client, "plan_restricted_ratios_skipped", 0)
        print(f"Found {len(candidates)} initial candidates", file=sys.stderr)

    if not candidates:
        print("No stocks found matching initial criteria", file=sys.stderr)
        _set_zero_reason(stats, _explain_no_candidates(client, bool(finviz_symbols)))
        _coverage_export(client, stats)
        return []

    results = []

    print("\nStep 2: Detailed analysis of candidates...", file=sys.stderr)
    print("Note: Analysis will continue until API rate limit is reached", file=sys.stderr)

    # Symbols whose analysis was blocked by a plan-restricted endpoint
    # (issue #777). Checked immediately after each fetch: _last_error only
    # describes the most recent call, so a later successful fetch would hide
    # an earlier plan restriction.
    plan_gated_symbols: set[str] = set()

    def _note_plan_restriction(symbol: str) -> None:
        if _is_plan_restriction(getattr(client, "_last_error", None)):
            plan_gated_symbols.add(symbol)

    for i, stock in enumerate(candidates, 1):  # Analyze all candidates until rate limit
        _coverage_begin(client, stock)
        symbol = stock.get("symbol", "")
        company_name = stock.get("name", stock.get("companyName", ""))

        print(f"[{i}/{len(candidates)}] Analyzing {symbol} - {company_name}...", file=sys.stderr)

        # Check if rate limit reached
        if client.rate_limit_reached:
            _coverage_rate_stop(client, symbol)
            print(f"\n⚠️  API rate limit reached after analyzing {i - 1} stocks.", file=sys.stderr)
            print(
                f"Returning results collected so far: {len(results)} qualified stocks",
                file=sys.stderr,
            )
            break

        # Fetch detailed data
        income_stmts = _observe_fetch(
            client, symbol, "income", client.get_income_statement(symbol, limit=5)
        )
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _coverage_rate_stop(client, symbol)
            break

        balance_sheets = _observe_fetch(
            client, symbol, "balance", client.get_balance_sheet(symbol, limit=5)
        )
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _coverage_rate_stop(client, symbol)
            break

        cash_flows = _observe_fetch(
            client, symbol, "cashflow", client.get_cash_flow(symbol, limit=5)
        )
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _coverage_rate_stop(client, symbol)
            break

        key_metrics = _observe_fetch(
            client, symbol, "key_metrics", client.get_key_metrics(symbol, limit=5)
        )
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _coverage_rate_stop(client, symbol)
            break

        dividend_history = _observe_fetch(
            client, symbol, "dividends", client.get_dividend_history(symbol)
        )
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _coverage_rate_stop(client, symbol)
            break

        # Fetch historical prices for RSI calculation
        historical_prices = _observe_fetch(
            client, symbol, "rsi", client.get_historical_prices(symbol, days=30)
        )
        _note_plan_restriction(symbol)
        if client.rate_limit_reached:
            _coverage_rate_stop(client, symbol)
            break

        # Calculate RSI for technical analysis
        rsi = None
        if historical_prices and len(historical_prices) >= 20:
            # Prices come newest first, reverse for RSI calculation
            prices = [read_price(p, "close") for p in reversed(historical_prices)]
            if any(price is None for price in prices):
                print("  ⚠️  RSI unavailable: missing or invalid close data", file=sys.stderr)
                _coverage_rejection(client, symbol, "rsi", "invalid_data")
                continue
            rsi = rsi_calc.calculate_rsi(prices, period=14)

        if rsi is None:
            print(
                "  ⚠️  RSI calculation failed (insufficient or invalid price data)", file=sys.stderr
            )
            _coverage_rejection(client, symbol, "rsi", _rsi_reason(historical_prices, rsi))
            continue

        # Store RSI for later filtering
        stock["_rsi"] = rsi

        # Fetch profile for sector information if not already present
        if not stock.get("sector") or stock.get("sector") == "N/A":
            profile = _observe_fetch(client, symbol, "profile", client.get_company_profile(symbol))
            _note_plan_restriction(symbol)
            if profile:
                stock["sector"] = profile.get("sector", "N/A")
                stock["industry"] = profile.get("industry", "")
            if client.rate_limit_reached:
                _coverage_rate_stop(client, symbol)
                break

        # Skip if insufficient data
        if len(income_stmts) < 4:
            _coverage_rejection(
                client, symbol, "income", _annual_reason(income_stmts, ("revenue",))
            )
            print("  ⚠️  Insufficient income statement data", file=sys.stderr)
            # A decision only when every short-history period carries a measured revenue.
            _decide(
                decided,
                symbol,
                isinstance(income_stmts, list)
                and bool(income_stmts)
                and all(
                    isinstance(stmt, dict) and _usable_number(stmt.get("revenue"))
                    for stmt in income_stmts
                ),
            )
            continue

        # Analyze dividend growth and get latest annual dividend
        div_diagnostics: dict = {}
        div_cagr, div_consistent, annual_dividend = analyzer.analyze_dividend_growth(
            dividend_history, diagnostics=div_diagnostics
        )
        if not div_cagr or div_cagr < 4.0:
            _coverage_rejection(
                client,
                symbol,
                "dividends",
                _dividend_reason(dividend_history, div_cagr, annual_dividend),
            )
            print("  ⚠️  Dividend CAGR < 4% (or no data)", file=sys.stderr)
            _decide(decided, symbol, _well_formed_dividends(dividend_history))
            continue

        # Calculate actual dividend yield
        current_price = stock.get("price", 0)
        if current_price <= 0 or not annual_dividend:
            _coverage_rejection(
                client, symbol, "quote", _field_reason(stock, ("price",)) or "invalid_data"
            )
            print(
                "  ⚠️  Cannot calculate dividend yield (price or dividend data missing)",
                file=sys.stderr,
            )
            _decide(decided, symbol, _usable_number(current_price))
            continue

        actual_dividend_yield = (annual_dividend / current_price) * 100

        # Verify dividend yield >= 3.0%
        if actual_dividend_yield < 3.0:
            _coverage_rejection(
                client,
                symbol,
                "quote",
                None if _usable_number(actual_dividend_yield) else "invalid_data",
            )
            print(f"  ⚠️  Dividend yield {actual_dividend_yield:.2f}% < 3.0%", file=sys.stderr)
            _decide(decided, symbol, True)
            continue

        # Analyze revenue growth
        revenue_positive, revenue_cagr = analyzer.analyze_revenue_growth(income_stmts)
        if not revenue_positive:
            _coverage_rejection(
                client, symbol, "income", _annual_reason(income_stmts, ("revenue",))
            )
            print("  ⚠️  Revenue trend not positive or unavailable", file=sys.stderr)
            _decide(decided, symbol, _usable_revenue_history(income_stmts))
            continue

        # Analyze EPS growth
        eps_positive, eps_cagr = analyzer.analyze_eps_growth(income_stmts)
        if not eps_positive:
            _coverage_rejection(client, symbol, "income", _annual_reason(income_stmts, ("eps",)))
            print("  ⚠️  EPS trend not positive", file=sys.stderr)
            _decide(decided, symbol, True)
            continue

        # NEW: Check dividend stability - filter out highly volatile dividends
        dividend_stability = analyzer.analyze_dividend_stability(dividend_history)
        if dividend_stability["volatility_pct"] and dividend_stability["volatility_pct"] > 100:
            # Allow if consistently growing despite volatility
            if not dividend_stability["is_growing"] or dividend_stability["years_of_growth"] < 3:
                _coverage_rejection(
                    client,
                    symbol,
                    "dividends",
                    _stability_reason(dividend_history, dividend_stability),
                )
                print(
                    f"  ⚠️  Dividend too volatile ({dividend_stability['volatility_pct']:.1f}%) and not consistently growing",
                    file=sys.stderr,
                )
                _decide(decided, symbol, True)
                continue

        # Check if this is a REIT (uses different payout ratio calculation)
        is_reit = analyzer.is_reit(stock)

        # Additional analysis
        sustainability = analyzer.analyze_dividend_sustainability(
            income_stmts, cash_flows, is_reit=is_reit
        )
        financial_health = analyzer.analyze_financial_health(balance_sheets)
        quality = analyzer.calculate_quality_score(key_metrics, income_stmts)

        # Calculate stability score (dividend_stability already analyzed above)
        stability_score = analyzer.calculate_stability_score(dividend_stability)

        # NEW: Analyze revenue and earnings trends
        revenue_trend = analyzer.analyze_revenue_trend(income_stmts)
        earnings_trend = analyzer.analyze_earnings_trend(income_stmts)

        # Calculate composite score (updated to include stability)
        composite_score = 0
        composite_score += min(div_cagr / 10 * 15, 15)  # Max 15 points for 10%+ div growth
        composite_score += stability_score * 0.2  # Max 20 points from stability (100 * 0.2)
        composite_score += min((revenue_cagr or 0) / 10 * 10, 10)  # Max 10 points for revenue
        composite_score += min((eps_cagr or 0) / 15 * 10, 10)  # Max 10 points for EPS
        sustainability_bonus = 10 if sustainability["sustainable"] else 0
        composite_score += sustainability_bonus
        composite_score += 10 if financial_health["healthy"] else 0
        composite_score += quality["quality_score"] * 0.25  # Max 25 points from quality

        # A null or non-numeric ROE is unknown, not zero (issue #961)
        roe = StockAnalyzer._finite_amount(key_metrics[0].get("roe")) if key_metrics else None
        result = {
            "symbol": symbol,
            "company_name": company_name,
            "sector": stock.get("sector", "N/A"),
            "market_cap": stock.get("marketCap", 0),
            "price": stock.get("price", 0),
            "dividend_yield": round(actual_dividend_yield, 2),
            "annual_dividend": round(annual_dividend, 2),
            "annual_dividend_basis": "regular_payment_year",
            "pe_ratio": stock.get("pe", 0),
            "pb_ratio": stock.get("priceToBook", 0),
            "rsi": rsi,
            "dividend_cagr_3y": round(div_cagr, 2),
            **(
                {"dividend_supplementals_excluded": div_diagnostics["supplementals_excluded"]}
                if div_diagnostics.get("supplementals_excluded")
                else {}
            ),
            "dividend_consistent": div_consistent,
            "dividend_stable": dividend_stability["is_stable"],
            "dividend_growing": dividend_stability["is_growing"],
            "dividend_volatility_pct": dividend_stability["volatility_pct"],
            "dividend_years_of_growth": dividend_stability["years_of_growth"],
            "revenue_cagr_3y": round(revenue_cagr, 2) if revenue_cagr else None,
            "revenue_uptrend": revenue_trend["is_uptrend"],
            "revenue_years_of_growth": revenue_trend["years_of_growth"],
            "eps_cagr_3y": round(eps_cagr, 2) if eps_cagr else None,
            "earnings_uptrend": earnings_trend["is_uptrend"],
            "earnings_years_of_growth": earnings_trend["years_of_growth"],
            "payout_ratio": round(sustainability["payout_ratio"], 1)
            if sustainability["payout_ratio"]
            else None,
            "fcf_payout_ratio": round(sustainability["fcf_payout_ratio"], 1)
            if sustainability["fcf_payout_ratio"] is not None
            else None,
            "fcf_amount": sustainability["fcf_amount"],
            "fcf_status": sustainability["fcf_status"],
            "fcf_coverage_status": sustainability["fcf_coverage_status"],
            "sustainability_basis": sustainability["sustainability_basis"],
            "sustainability_note": sustainability["sustainability_note"],
            "dividend_sustainable": sustainability["sustainable"],
            "sustainability_bonus": sustainability_bonus,
            "debt_to_equity": round(financial_health["debt_to_equity"], 2)
            if financial_health["debt_to_equity"]
            else None,
            "current_ratio": round(financial_health["current_ratio"], 2)
            if financial_health["current_ratio"]
            else None,
            "financially_healthy": financial_health["healthy"],
            "roe": round(roe * 100, 1) if roe is not None else None,
            "profit_margin": round(quality["profit_margin"], 1)
            if quality["profit_margin"]
            else None,
            "quality_score": quality["quality_score"],
            "stability_score": stability_score,
            "composite_score": round(composite_score, 1),
        }

        result.update(
            _coverage_ranked(
                client,
                symbol,
                stock,
                {
                    "income": income_stmts,
                    "balance": balance_sheets,
                    "cashflow": cash_flows,
                    "metrics": key_metrics,
                    "dividends": dividend_history,
                    "prices": historical_prices,
                },
                {
                    "rsi": rsi,
                    "dividend_growth": (div_cagr, annual_dividend),
                    "dividend_yield": actual_dividend_yield,
                    "revenue_growth": revenue_cagr,
                    "eps_growth": eps_cagr,
                    "stability": dividend_stability,
                    "sustainability": sustainability,
                    "health": financial_health,
                    "quality": quality,
                },
            )
        )
        results.append(result)
        print(
            f"  ✅ Passed all criteria (RSI: {rsi:.1f}, Score: {result['composite_score']})",
            file=sys.stderr,
        )

    _coverage_export(client, stats)
    # Plan gating in the analysis stage (issue #777): when every candidate
    # was blocked, the run is plan-gated, not a "no matches" result; when only
    # some were blocked, report how many were skipped. A symbol counts as
    # skipped only when it produced no result, so a symbol that qualified
    # despite one gated call is not counted.
    plan_gated_skipped = len(plan_gated_symbols - {r["symbol"] for r in results}) + gate2_plan_gated
    if stats is not None:
        stats["plan_gated_skipped"] = plan_gated_skipped
    expected = set(finviz_symbols or ()) or {c.get("symbol") for c in candidates}
    _record_empty_analysis(stats, results, client, expected, decided)
    if not results and plan_gated_skipped:
        raise FMPPlanRestrictedError(
            "FMP plan does not include the per-symbol analysis endpoints "
            "required for detailed analysis (income-statement, dividends, "
            "historical prices, and ratios for FMP-only screening) "
            f"(HTTP 402/403); {plan_gated_skipped} of {len(candidates)} "
            "candidate(s) could not be analyzed. Switch to an FMP plan that "
            "includes them. See docs/en/getting-started.md#fmp-plans."
        )
    if plan_gated_skipped:
        print(
            f"⚠️  {plan_gated_skipped} candidate(s) skipped: FMP plan does not "
            "include an endpoint required for detailed analysis. Results may "
            "be incomplete.",
            file=sys.stderr,
        )

    # Step 3: Filter by RSI
    # Prefer RSI <= 40 (oversold), but if none found, return lowest RSI stocks
    oversold_results = [r for r in results if r["rsi"] <= 40]

    if oversold_results:
        print(
            f"\nStep 3: Found {len(oversold_results)} oversold stocks (RSI <= 40)", file=sys.stderr
        )
        # Sort oversold stocks by composite score
        oversold_results.sort(key=lambda x: x["composite_score"], reverse=True)
        results = oversold_results[:top_n]
    else:
        print(
            "\nStep 3: No oversold stocks found (RSI <= 40). Returning lowest RSI stocks.",
            file=sys.stderr,
        )
        # Sort by RSI (lowest first), then by composite score
        results.sort(key=lambda x: (x["rsi"], -x["composite_score"]))
        results = results[:top_n]

    return results


@capture
def main():
    parser = argparse.ArgumentParser(
        description="Screen value dividend stocks using FINVIZ + FMP API (two-stage approach)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Two-stage screening: FINVIZ pre-screen + FMP detailed analysis (RECOMMENDED)
  python3 screen_dividend_stocks.py --use-finviz

  # FMP-only screening (original method)
  python3 screen_dividend_stocks.py

  # Provide API keys as arguments
  python3 screen_dividend_stocks.py --use-finviz --fmp-api-key YOUR_FMP_KEY --finviz-api-key YOUR_FINVIZ_KEY

  # Custom output location
  python3 screen_dividend_stocks.py --use-finviz --output /path/to/results.json

  # Get top 50 stocks
  python3 screen_dividend_stocks.py --use-finviz --top 50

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

    # Reports belong to the caller's workspace, including when installed as a skill.
    default_output = os.path.join("reports", "dividend_screener_results.json")

    parser.add_argument(
        "--output",
        type=str,
        default=default_output,
        help=f"Output JSON file path (default: {default_output})",
    )

    parser.add_argument(
        "--top", type=int, default=20, help="Number of top stocks to return (default: 20)"
    )
    parser.add_argument(
        "--max-candidates",
        type=int,
        default=300,
        help=(
            "FMP-only mode: max candidates (largest dividend payers by market cap) to "
            "value-check via /stable/ratios for P/E and P/B (default: 300). Bounds API usage "
            "since /stable cannot filter P/E or P/B server-side. Ignored with --use-finviz."
        ),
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

        print(f"\n{'=' * 60}", file=sys.stderr)
        print("VALUE DIVIDEND STOCK SCREENER (TWO-STAGE)", file=sys.stderr)
        print(f"{'=' * 60}\n", file=sys.stderr)

        finviz_client = FINVIZClient(finviz_api_key)
        finviz_symbols = finviz_client.screen_stocks()

        if not finviz_symbols:
            print("ERROR: FINVIZ pre-screening failed or returned no results", file=sys.stderr)
            sys.exit(1)
    else:
        print(f"\n{'=' * 60}", file=sys.stderr)
        print("VALUE DIVIDEND STOCK SCREENER (FMP ONLY)", file=sys.stderr)
        print(f"{'=' * 60}\n", file=sys.stderr)

    # Run detailed screening
    stats: dict = {}
    try:
        results = screen_value_dividend_stocks(
            fmp_api_key,
            top_n=args.top,
            finviz_symbols=finviz_symbols,
            max_candidates=args.max_candidates,
            stats=stats,
        )
    except FMPPlanRestrictedError as exc:
        # Keep the CLI boundary independent of exception/request text. The
        # library exception retains detailed endpoint/count diagnostics.
        _emit_zero_result(exc.reason)
        _coverage_console(stats)
        print(
            "ERROR: FMP plan does not include the stock screener endpoint or a "
            "required per-symbol analysis endpoint (quotes, ratios, dividends, "
            "historical prices or financials; HTTP 402/403). Use an FMP plan "
            "that includes the required endpoints. See "
            "docs/en/getting-started.md#fmp-plans.",
            file=sys.stderr,
        )
        sys.exit(1)

    if not results:
        _finish_empty_run(stats)
        return  # quiet day (exit 0): nothing to write

    # Add metadata
    output_data = {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
            "criteria": {
                "dividend_yield_min": 3.0,
                "pe_ratio_max": 20,
                "pb_ratio_max": 2,
                "dividend_cagr_min": 4.0,
                "dividend_stability": "low volatility, year-over-year growth",
                "revenue_trend": "positive over 3 years",
                "eps_trend": "positive over 3 years",
            },
            "scoring": {
                "dividend_growth": "max 15 points (10%+ CAGR)",
                "dividend_stability": "max 20 points (stable, growing)",
                "revenue_growth": "max 10 points (10%+ CAGR)",
                "eps_growth": "max 10 points (15%+ CAGR)",
                "dividend_sustainable": "10 points only when sector-appropriate coverage is confirmed",
                "financial_health": "10 points",
                "quality_score": "max 25 points",
            },
            "total_results": len(results),
            "annual_dividend_basis": "regular_payment_year",
        },
        "stocks": results,
    }
    if stats.get("plan_gated_skipped"):
        output_data["metadata"]["plan_gated_skipped"] = stats["plan_gated_skipped"]
    _coverage_json(output_data, stats)

    print(
        "Dividend basis: latest N regular payments at a validated annual cadence; "
        "explicit specials and future ex-dates excluded (not a fixed-day TTM or forward dividend).",
        file=sys.stderr,
    )
    # Write to file
    os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(documented(output_data), f, indent=2, ensure_ascii=False)

    print(f"\n{'=' * 60}", file=sys.stderr)
    print(f"✅ Screening complete! Found {len(results)} stocks.", file=sys.stderr)
    _coverage_console(stats)
    print(f"📄 Results saved to: {args.output}", file=sys.stderr)
    print(f"{'=' * 60}\n", file=sys.stderr)


if __name__ == "__main__":
    main()
