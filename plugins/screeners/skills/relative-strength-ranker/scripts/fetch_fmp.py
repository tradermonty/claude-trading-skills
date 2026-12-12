#!/usr/bin/env python3
"""Fetch a complete declared universe and adjusted daily prices from FMP.

Requires only Python's standard library and FMP_API_KEY in the environment.
No API keys or provider error bodies are written to output or logs.

Provider contracts (checked 2026-12-12):
https://site.financialmodelingprep.com/faqs?code=chart
https://site.financialmodelingprep.com/developer/docs/stable/search-company-screener
https://site.financialmodelingprep.com/developer/docs/stable/historical-price-eod-full
https://site.financialmodelingprep.com/developer/docs/stable/historical-price-eod-dividend-adjusted

The full endpoint's close is split-adjusted, not dividend-adjusted. The
dividend-adjusted endpoint's adjClose is adjusted for both splits and dividends.
Never substitute close for a missing adjClose in total_return mode.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import math
import os
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from datetime import time as datetime_time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

API_BASE = "https://financialmodelingprep.com/stable/"
PRICE_ENDPOINTS = {
    "split_adjusted": "historical-price-eod/full",
    "total_return": "historical-price-eod/dividend-adjusted",
}
ALLOWED_ENDPOINTS = frozenset(
    ["sp500-constituent", "nasdaq-constituent", "company-screener"] + list(PRICE_ENDPOINTS.values())
)
SYMBOL_RE = re.compile(r"[A-Z0-9^][A-Z0-9.^=_-]{0,29}\Z")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
EASTERN = ZoneInfo("America/New_York")


class FetchError(Exception):
    """An intentionally sanitized error safe for display and persistence."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise FetchError("provider_redirect_blocked")


def parse_date(value: str) -> date:
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        raise FetchError("invalid_iso_date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise FetchError("invalid_iso_date") from None


def normalize_symbol(value: Any) -> str:
    if not isinstance(value, str):
        raise FetchError("invalid_symbol")
    value = value.strip().upper()
    if not SYMBOL_RE.fullmatch(value):
        raise FetchError("invalid_symbol")
    return value


def _valid_symbol_rows(rows: list[dict]) -> tuple[list[tuple[str, dict]], int]:
    """Return (symbol, row) pairs for normalizable symbols and the invalid-row count."""
    pairs = []
    invalid = 0
    for row in rows:
        try:
            pairs.append((normalize_symbol(row.get("symbol")), row))
        except FetchError:
            invalid += 1
    return pairs, invalid


def _number(value: Any, *, positive: bool) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FetchError("invalid_price" if positive else "invalid_volume")
    if not math.isfinite(value) or (value <= 0 if positive else value < 0):
        raise FetchError("invalid_price" if positive else "invalid_volume")
    return float(value)


def _payload_rows(payload: Any) -> list[dict]:
    # An HTTP-200 error object must never be mistaken for an empty universe.
    if not isinstance(payload, list) or any(not isinstance(row, dict) for row in payload):
        raise FetchError("provider_response_not_row_array")
    return payload


class FMPClient:
    """Small bounded transport. Keep the API host and endpoints fixed."""

    def __init__(self, api_key: str, timeout: float = 20.0, retries: int = 2):
        if not isinstance(api_key, str) or not api_key.strip():
            raise FetchError("FMP_API_KEY is not configured")
        self._api_key = api_key.strip()
        self.timeout = timeout
        self.retries = retries

    def get(self, endpoint: str, params: dict | None = None) -> list[dict]:
        if endpoint not in ALLOWED_ENDPOINTS:
            raise FetchError("unsupported_provider_endpoint")
        query = dict(params or {})
        query["apikey"] = self._api_key
        request = Request(
            API_BASE + endpoint + "?" + urlencode(query),
            headers={"User-Agent": "RelativeStrengthRanker/1.0", "Accept": "application/json"},
        )
        for attempt in range(self.retries + 1):
            try:
                # A per-call opener avoids shared mutable transport between workers.
                with build_opener(_NoRedirect()).open(request, timeout=self.timeout) as response:
                    raw = response.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise FetchError("provider_response_too_large")
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeError, ValueError):
                    raise FetchError("provider_response_not_json") from None
                return _payload_rows(payload)
            except HTTPError as exc:
                code = exc.code
                exc.close()
                if code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    time.sleep(min(0.5 * 2**attempt, 4.0))
                    continue
                raise FetchError(f"provider_http_{code}") from None
            except (URLError, TimeoutError, OSError, http.client.HTTPException):
                if attempt < self.retries:
                    time.sleep(min(0.5 * 2**attempt, 4.0))
                    continue
                raise FetchError("provider_network_failure") from None
        raise FetchError("provider_retry_limit")


def completed_date_ceiling(requested: str | None, now: datetime) -> date:
    """Conservatively exclude today's daily bar until 17:00 Eastern."""
    if now.tzinfo is None:
        raise FetchError("now_must_be_timezone_aware")
    local = now.astimezone(EASTERN)
    ceiling = local.date()
    if local.timetz().replace(tzinfo=None) < datetime_time(17):
        ceiling -= timedelta(days=1)
    if requested is not None:
        target = parse_date(requested)
        if target > ceiling:
            raise FetchError("requested_date_is_not_yet_completed_under_17ET_policy")
        return target
    return ceiling


def read_symbols(raw: str | None, symbols_file: str | None) -> tuple[list[str], int]:
    """Read comma/whitespace-delimited symbols, not arbitrary company-name CSVs."""
    if symbols_file:
        try:
            raw = Path(symbols_file).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            raise FetchError("cannot_read_symbols_file") from None
    raw = raw or ""
    lines = [line.partition("#")[0] for line in raw.splitlines()]
    tokens = [token for token in re.split(r"[\s,]+", "\n".join(lines)) if token]
    if not tokens:
        raise FetchError("empty_custom_universe")
    symbols = [normalize_symbol(token) for token in tokens]
    unique = sorted(set(symbols))
    return unique, len(symbols) - len(unique)


def _metadata(row: dict) -> dict:
    out = {}
    for target, candidates in {
        "name": ("name", "companyName"),
        "sector": ("sector",),
        "industry": ("industry", "subSector"),
        "exchange": ("exchangeShortName", "exchange"),
    }.items():
        for key in candidates:
            if isinstance(row.get(key), str) and row[key].strip():
                out[target] = row[key].strip()[:500]
                break
    return out


def enumerate_universe(
    args: argparse.Namespace, client: Any, now: datetime
) -> tuple[dict, dict, dict]:
    """Enumerate the roster in full before requesting individual histories."""
    membership_date = now.astimezone(EASTERN).date().isoformat()
    base = {
        "membership_as_of": membership_date,
        "point_in_time": False,
        "complete": True,
        "selection_notes": [
            "Membership was acquired now; historical prices do not create a historical point-in-time universe."
        ],
    }
    if args.symbols is not None or args.symbols_file is not None:
        symbols, duplicates = read_symbols(args.symbols, args.symbols_file)
        base.update(name=args.universe_name or "User-specified symbols", symbols=symbols)
        base["selection_notes"].append(
            "The supplied symbols are the entire comparison roster; no screening filter was applied."
        )
        return base, {}, {"source": "user_symbols", "duplicate_symbols_removed": duplicates}

    preset = args.universe or "sp500"
    if preset in ("sp500", "nasdaq100"):
        endpoint = "sp500-constituent" if preset == "sp500" else "nasdaq-constituent"
        rows = _payload_rows(client.get(endpoint, {}))
        if not rows:
            raise FetchError("provider_constituent_list_empty")
        pairs, invalid_rows = _valid_symbol_rows(rows)
        if not pairs:
            raise FetchError("provider_constituent_list_empty")
        metadata = {}
        for symbol, row in pairs:
            metadata[symbol] = _metadata(row)
        symbols = sorted(metadata)
        if invalid_rows:
            base["complete"] = False
            base["selection_notes"].append(
                f"{invalid_rows} constituent row(s) had an invalid symbol and were left out; enumeration is incomplete."
            )
        low, high = (450, 550) if preset == "sp500" else (90, 125)
        if not low <= len(symbols) <= high:
            base["complete"] = False
            base["selection_notes"].append(
                "Provider constituent count is outside the preset sanity band; enumeration is unverified and must be treated as partial."
            )
        if len(symbols) != len(pairs):
            base["selection_notes"].append(
                "Duplicate identical symbols in the constituent response were removed."
            )
        base.update(
            name="S&P 500 (current FMP constituents)"
            if preset == "sp500"
            else "Nasdaq-100 (current FMP constituents)",
            symbols=symbols,
        )
        base["selection_notes"].append(
            "The unpaginated provider constituent endpoint defines this roster; no price, liquidity, trend, or RS filter was applied."
        )
        return (
            base,
            metadata,
            {
                "endpoint": endpoint,
                "response_rows": len(rows),
                "unique_symbols": len(symbols),
                "invalid_symbol_rows": invalid_rows,
            },
        )

    # Enumerate each exchange independently. Continue until an empty page, even
    # after a short page: servers can enforce a smaller page size than requested.
    metadata: dict[str, dict] = {}
    evidence = {"endpoint": "company-screener", "exchanges": {}, "invalid_symbol_rows": 0}
    for exchange in ("NYSE", "NASDAQ", "AMEX"):
        seen: set[str] = set()
        page_fingerprints: set[str] = set()
        pages = []
        reached_end = False
        for page in range(args.max_pages):
            query = {
                "exchange": exchange,
                "isEtf": "false",
                "isFund": "false",
                "isActivelyTrading": "true",
                "includeAllShareClasses": "true",
                "page": page,
                "limit": args.page_size,
            }
            rows = _payload_rows(client.get("company-screener", query))
            if not rows:
                pages.append({"page": page, "rows": 0})
                reached_end = True
                break
            pairs, invalid_rows = _valid_symbol_rows(rows)
            if invalid_rows:
                evidence["invalid_symbol_rows"] += invalid_rows
                base["complete"] = False
                base["selection_notes"].append(
                    f"{exchange}: rows with an invalid symbol were left out; enumeration is incomplete."
                )
            symbols = [symbol for symbol, _ in pairs]
            raw_symbols = sorted(repr(row.get("symbol")) for row in rows)
            fingerprint = hashlib.sha256("\n".join(raw_symbols).encode()).hexdigest()
            pages.append({"page": page, "rows": len(rows), "symbols_sha256": fingerprint})
            if fingerprint in page_fingerprints:
                base["complete"] = False
                base["selection_notes"].append(
                    f"{exchange}: repeated page detected; enumeration stopped as incomplete."
                )
                break
            page_fingerprints.add(fingerprint)
            if seen.intersection(symbols) or len(set(symbols)) != len(symbols):
                base["complete"] = False
                base["selection_notes"].append(
                    f"{exchange}: overlapping or duplicate page symbols; membership may have shifted during enumeration."
                )
            seen.update(symbols)
            for symbol, row in pairs:
                # If returned flags contradict requested filters, exclude the
                # row and mark the provider enumeration unreliable.
                invalid_flag = any(
                    key in row and row[key] is not expected
                    for key, expected in (
                        ("isEtf", False),
                        ("isFund", False),
                        ("isActivelyTrading", True),
                    )
                )
                short_exchange = row.get("exchangeShortName")
                invalid_exchange = short_exchange is not None and short_exchange != exchange
                if invalid_flag or invalid_exchange:
                    base["complete"] = False
                    base["selection_notes"].append(
                        f"{exchange}: provider row contradicted the requested listing filters; row excluded."
                    )
                    continue
                metadata[symbol] = _metadata(row)
        if not reached_end:
            base["complete"] = False
            base["selection_notes"].append(
                f"{exchange}: an empty terminal page was not observed within the page bound."
            )
        evidence["exchanges"][exchange] = {"pages": pages, "empty_terminal_page": reached_end}
    if not metadata:
        raise FetchError("provider_screener_universe_empty")
    base.update(
        name="Active NYSE/NASDAQ/AMEX non-ETF, non-fund listings (ADRs and share classes included)",
        symbols=sorted(metadata),
    )
    base["selection_notes"].extend(
        [
            "Listing eligibility uses FMP server filters; this is not an independently audited common-stock-only security master. Preferred shares or warrants may remain if the provider classifies them as active non-fund listings.",
            "No country, price, liquidity, market-cap, technical, or RS filter was applied; foreign-company ADRs are included.",
        ]
    )
    base["selection_notes"] = list(dict.fromkeys(base["selection_notes"]))
    evidence["query_filters"] = {
        "isEtf": False,
        "isFund": False,
        "isActivelyTrading": True,
        "includeAllShareClasses": True,
    }
    return base, metadata, evidence


def normalize_prices(
    payload: Any,
    symbol: str,
    basis: str,
    start: date,
    end: date,
    quality: dict | None = None,
) -> list[dict]:
    """Normalize one EOD history.

    Volume is not used for ranking, so an invalid volume is dropped, never fatal.
    With ``quality`` (stock histories), a row with an invalid close is skipped and
    counted; the ranker then excludes the stock only if that session is required.
    Without it (the benchmark, which defines the session grid), any invalid close
    fails the whole history.
    """
    rows = _payload_rows(payload)
    counts = quality if quality is not None else {}
    price_field = "close" if basis == "split_adjusted" else "adjClose"
    seen = set()
    prices = []
    for row in rows:
        day = parse_date(row.get("date"))
        if day < start or day > end:
            continue
        if row.get("symbol") is not None and normalize_symbol(row["symbol"]) != symbol:
            raise FetchError("provider_symbol_mismatch")
        if day in seen:
            raise FetchError("duplicate_price_date")
        seen.add(day)
        try:
            close = _number(row.get(price_field), positive=True)
        except FetchError:
            if quality is None:
                raise
            counts["invalid_close_rows"] = counts.get("invalid_close_rows", 0) + 1
            continue
        bar = {"date": day.isoformat(), "close": close}
        if "volume" in row and row["volume"] is not None:
            try:
                bar["volume"] = _number(row["volume"], positive=False)
            except FetchError:
                counts["invalid_volume_rows"] = counts.get("invalid_volume_rows", 0) + 1
        prices.append(bar)
    if not prices:
        raise FetchError(
            "invalid_price" if counts.get("invalid_close_rows") else "empty_price_history"
        )
    return sorted(prices, key=lambda row: row["date"])


def fetch_snapshot(
    args: argparse.Namespace, client: Any | None = None, now: datetime | None = None
) -> dict:
    now = now or datetime.now(timezone.utc)
    ceiling = completed_date_ceiling(args.as_of, now)
    benchmark = normalize_symbol(args.benchmark)
    if client is None:
        client = FMPClient(os.environ.get("FMP_API_KEY", ""), args.timeout, args.retries)
    universe, metadata, enumeration = enumerate_universe(args, client, now)
    endpoint = PRICE_ENDPOINTS[args.price_basis]
    # 550 calendar days allows substantial buffer beyond 253 US trading closes.
    start = ceiling - timedelta(days=550)
    params = {"symbol": benchmark, "from": start.isoformat(), "to": ceiling.isoformat()}
    bench = normalize_prices(
        client.get(endpoint, params), benchmark, args.price_basis, start, ceiling
    )
    if len(bench) < 253:
        raise FetchError("benchmark_needs_253_daily_prices")
    if any(parse_date(row["date"]).weekday() >= 5 for row in bench):
        raise FetchError("benchmark_contains_nonweekday_sessions")
    effective = parse_date(bench[-1]["date"])
    lag = (ceiling - effective).days
    if lag > args.max_benchmark_lag_days:
        raise FetchError("benchmark_history_is_stale")
    notes = []
    if effective != ceiling:
        notes.append(
            f"The requested calendar cutoff was {ceiling.isoformat()}; the latest returned completed benchmark session was {effective.isoformat()}. The benchmark EOD dates, rather than a separate exchange calendar, define the session grid."
        )
    prices = {benchmark: bench}
    errors = []
    params = {"from": start.isoformat(), "to": effective.isoformat()}

    dropped: dict[str, dict] = {}

    def get_stock(symbol: str) -> tuple[str, list[dict] | None, str | None, dict]:
        quality: dict = {}
        try:
            result = normalize_prices(
                client.get(endpoint, {**params, "symbol": symbol}),
                symbol,
                args.price_basis,
                start,
                effective,
                quality=quality,
            )
            return symbol, result, None, quality
        except FetchError as exc:
            return symbol, None, str(exc), quality
        except Exception:
            # Do not propagate provider exception text: it may contain credentials.
            return symbol, None, "unexpected_price_acquisition_failure", quality

    targets = [symbol for symbol in universe["symbols"] if symbol != benchmark]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(get_stock, symbol) for symbol in targets]
        for future in as_completed(futures):
            symbol, bars, error, quality = future.result()
            if quality:
                dropped[symbol] = quality
            if error:
                errors.append({"symbol": symbol, "reason": error})
            else:
                prices[symbol] = bars
    return {
        "schema_version": 1,
        "as_of": effective.isoformat(),
        "benchmark": benchmark,
        "price_basis": args.price_basis,
        "data_source": "FMP " + endpoint,
        "universe": universe,
        "prices": dict(sorted(prices.items())),
        "metadata": metadata,
        "fetch_errors": sorted(errors, key=lambda row: row["symbol"]),
        "provenance": {
            "retrieved_at": now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "price_endpoint": endpoint,
            "price_field": "close" if args.price_basis == "split_adjusted" else "adjClose",
            "adjustment_documentation": "https://site.financialmodelingprep.com/faqs?code=chart",
            "requested_as_of": args.as_of,
            "completed_calendar_cutoff": ceiling.isoformat(),
            "effective_as_of": effective.isoformat(),
            "benchmark_calendar_day_lag": lag,
            "completion_policy": "Exclude today's EOD bar until 17:00 America/New_York; use returned benchmark session dates.",
            "freshness_notes": notes,
            "universe_enumeration": enumeration,
            "price_rows_dropped": dict(sorted(dropped.items())),
        },
    }


def write_snapshot(snapshot: dict, output: str) -> None:
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=path.name + ".",
            suffix=".tmp",
            delete=False,
        ) as stream:
            temporary = stream.name
            json.dump(snapshot, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary and Path(temporary).exists():
            Path(temporary).unlink()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--universe",
        choices=("sp500", "nasdaq100", "us-stocks"),
        help="Default: sp500. Current provider membership, not historical point-in-time membership.",
    )
    group.add_argument("--symbols", help="Comma- or whitespace-separated explicit tickers.")
    group.add_argument(
        "--symbols-file",
        help="UTF-8 text list of tickers, separated by whitespace/commas; # comments allowed.",
    )
    parser.add_argument(
        "--universe-name", help="Optional descriptive label for a custom ticker list."
    )
    parser.add_argument("--benchmark", default="SPY")
    parser.add_argument(
        "--as-of",
        help="Calendar cutoff YYYY-MM-DD; output records the actual completed benchmark session.",
    )
    parser.add_argument("--price-basis", choices=tuple(PRICE_ENDPOINTS), default="split_adjusted")
    parser.add_argument("--output", required=True, help="Destination snapshot JSON.")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--page-size", type=int, default=1000)
    parser.add_argument(
        "--max-pages",
        type=int,
        default=30,
        help="Per-exchange enumeration bound. Hitting it marks enumeration incomplete.",
    )
    parser.add_argument(
        "--max-benchmark-lag-days",
        type=int,
        default=4,
        help="Reject benchmark histories older than this many calendar days before cutoff.",
    )
    return parser


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)
    for name, low, high in (
        ("workers", 1, 8),
        ("retries", 0, 3),
        ("page_size", 1, 1000),
        ("max_pages", 1, 100),
        ("max_benchmark_lag_days", 0, 7),
    ):
        if not low <= getattr(args, name) <= high:
            parser.error(f"--{name.replace('_', '-')} must be between {low} and {high}")
    if not math.isfinite(args.timeout) or not 1 <= args.timeout <= 60:
        parser.error("--timeout must be between 1 and 60 seconds")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        snapshot = fetch_snapshot(args)
        write_snapshot(snapshot, args.output)
    except FetchError as exc:
        print(f"Acquisition failed: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError):
        print("Acquisition failed: output_or_data_error", file=sys.stderr)
        return 2
    except Exception:
        print("Acquisition failed: unexpected_acquisition_error", file=sys.stderr)
        return 2
    count = len(snapshot["universe"]["symbols"])
    failed = len(snapshot["fetch_errors"])
    complete = "complete" if snapshot["universe"]["complete"] else "INCOMPLETE"
    print(f"Saved snapshot: {args.output}")
    print(
        f"As of {snapshot['as_of']} | roster {count} | price acquisition failures {failed} | enumeration {complete}"
    )
    for note in snapshot["provenance"]["freshness_notes"]:
        print(note)
    if failed:
        print(
            "Failed symbols remain in the roster and will be disclosed in the ranking coverage report."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
