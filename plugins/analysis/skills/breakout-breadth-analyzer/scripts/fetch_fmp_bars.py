#!/usr/bin/env python3
"""Fetch split-adjusted daily open/high/close bars from FMP with a per-symbol cache.

Standard library only. FMP_API_KEY comes from the environment; it is never
printed, logged, cached or placed in an error message.

Endpoint: https://financialmodelingprep.com/stable/historical-price-eod/full
(open/high/low/close are split-adjusted and not dividend-adjusted, the price
basis the breakout research requires; contract as documented in the
relative-strength-ranker skill, which checked it on 2026-12-12; this module's
live behaviour has not been exercised by the automated tests, which mock HTTP).

Reuse pattern from relative-strength-ranker: fixed host and endpoints, no
redirects, bounded responses, sanitized errors, bounded retries with backoff.
Added here: a per-symbol cache keyed by series name, incremental top-up with an
overlap check (a changed overlap means a split re-adjustment and triggers a full
refetch), a request budget, and a structured fetch log of rate limits, retries
and failures.
"""

from __future__ import annotations

import http.client
import json
import math
import os
import re
import tempfile
import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, NamedTuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

API_BASE = "https://financialmodelingprep.com/stable/"
PRICE_ENDPOINT = "historical-price-eod/full"
CONSTITUENT_ENDPOINTS = {"sp500": "sp500-constituent", "nasdaq100": "nasdaq-constituent"}
ALLOWED_ENDPOINTS = frozenset([PRICE_ENDPOINT, *CONSTITUENT_ENDPOINTS.values()])
SYMBOL_RE = re.compile(r"[A-Z0-9^][A-Z0-9.^=_-]{0,29}\Z")
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
EASTERN = ZoneInfo("America/New_York")
OVERLAP_DAYS = 10
CACHE_VERSION = 1


class FetchError(Exception):
    """A sanitized error that is safe to display and persist."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise FetchError("provider_redirect_blocked")


class FetchLog:
    """Thread-safe counters and events describing one acquisition run."""

    def __init__(self, max_requests: int = 0):
        self._lock = threading.Lock()
        self.max_requests = max_requests
        self.counters = {
            "requests": 0,
            "retries": 0,
            "rate_limited": 0,
            "cache_hits": 0,
            "incremental_fetches": 0,
            "full_fetches": 0,
            "adjustment_refetches": 0,
        }
        self.http_errors: dict = {}
        self.failures: list = []

    def bump(self, key: str, amount: int = 1) -> None:
        with self._lock:
            self.counters[key] = self.counters.get(key, 0) + amount

    def reserve_request(self) -> bool:
        with self._lock:
            if self.max_requests and self.counters["requests"] >= self.max_requests:
                return False
            self.counters["requests"] += 1
            return True

    def http_error(self, code: int) -> None:
        with self._lock:
            self.http_errors[str(code)] = self.http_errors.get(str(code), 0) + 1

    def fail(self, symbol: str, reason: str) -> None:
        with self._lock:
            self.failures.append({"symbol": symbol, "reason": reason})

    def summary(self) -> dict:
        with self._lock:
            return {
                **self.counters,
                "http_errors": dict(self.http_errors),
                "failures": sorted(self.failures, key=lambda r: r["symbol"]),
            }


def normalize_symbol(value: Any) -> str:
    if not isinstance(value, str):
        raise FetchError("invalid_symbol")
    value = value.strip().upper()
    if not SYMBOL_RE.fullmatch(value):
        raise FetchError("invalid_symbol")
    return value


class FMPClient:
    """Bounded transport with retry, backoff and Retry-After handling."""

    def __init__(
        self,
        api_key: str,
        timeout: float = 20.0,
        retries: int = 2,
        log: FetchLog | None = None,
        sleep: Callable[[float], None] = time.sleep,
        min_interval: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        if not isinstance(api_key, str) or not api_key.strip():
            raise FetchError("FMP_API_KEY is not configured")
        self._api_key = api_key.strip()
        self.timeout = timeout
        self.retries = retries
        self.log = log or FetchLog()
        self._sleep = sleep
        self.min_interval = min_interval
        self._clock = clock
        self._pace_lock = threading.Lock()
        self._next_at = 0.0

    def _pace(self) -> None:
        """Keep at least ``min_interval`` seconds between request starts, across threads."""
        if self.min_interval <= 0:
            return
        with self._pace_lock:
            now = self._clock()
            start = max(now, self._next_at)
            if start > now:
                self._sleep(start - now)
            self._next_at = start + self.min_interval

    def _backoff(self, attempt: int, retry_after: str | None) -> float:
        if retry_after and retry_after.strip().isdigit():
            return float(min(int(retry_after.strip()), 30))
        return min(0.5 * 2**attempt, 4.0)

    def _once(self, request: Request) -> list:
        with build_opener(_NoRedirect()).open(request, timeout=self.timeout) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise FetchError("provider_response_too_large")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError):
            raise FetchError("provider_response_not_json") from None
        if not isinstance(payload, list) or any(not isinstance(r, dict) for r in payload):
            raise FetchError("provider_response_not_row_array")
        return payload

    def get(self, endpoint: str, params: dict | None = None) -> list:
        if endpoint not in ALLOWED_ENDPOINTS:
            raise FetchError("unsupported_provider_endpoint")
        query = dict(params or {})
        query["apikey"] = self._api_key
        request = Request(
            API_BASE + endpoint + "?" + urlencode(query),
            headers={"User-Agent": "BreakoutBreadthAnalyzer/1.0", "Accept": "application/json"},
        )
        for attempt in range(self.retries + 1):
            if not self.log.reserve_request():
                raise FetchError("request_budget_exhausted")
            self._pace()
            try:
                return self._once(request)
            except HTTPError as exc:
                code = exc.code
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                exc.close()
                self.log.http_error(code)
                if code == 429:
                    self.log.bump("rate_limited")
                if code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    self.log.bump("retries")
                    self._sleep(self._backoff(attempt, retry_after))
                    continue
                raise FetchError(f"provider_http_{code}") from None
            except (URLError, TimeoutError, OSError, http.client.HTTPException):
                if attempt < self.retries:
                    self.log.bump("retries")
                    self._sleep(self._backoff(attempt, None))
                    continue
                raise FetchError("provider_network_failure") from None
        raise FetchError("provider_retry_limit")


# ---------------------------------------------------------------------- bars


def _price(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value > 0 else None


def normalize_bars(payload: list, symbol: str, start: date, end: date) -> list:
    """Return sorted ``[iso_date, open, high, close]`` with None for invalid prices.

    A bar with a bad price is kept with None so the grid keeps its session; the
    detector then treats it as missing instead of closing the gap.
    """
    seen = set()
    bars = []
    for row in payload:
        text = row.get("date")
        try:
            day = date.fromisoformat(text[:10])
        except (TypeError, ValueError):
            raise FetchError("invalid_iso_date") from None
        if day < start or day > end:
            continue
        if row.get("symbol") is not None and normalize_symbol(row["symbol"]) != symbol:
            raise FetchError("provider_symbol_mismatch")
        if day in seen:
            raise FetchError("duplicate_price_date")
        seen.add(day)
        bars.append(
            [
                day.isoformat(),
                _price(row.get("open")),
                _price(row.get("high")),
                _price(row.get("close")),
            ]
        )
    bars.sort(key=lambda bar: bar[0])
    return bars


def _cache_path(cache_dir: Path, symbol: str) -> Path:
    return cache_dir / f"{symbol.replace('/', '_')}.json"


def _valid_bars(bars: Any) -> bool:
    """Every row is ``[iso date, open, high, close]`` with None or a positive finite price."""
    if not isinstance(bars, list):
        return False
    previous = ""
    for bar in bars:
        if not (isinstance(bar, list) and len(bar) == 4 and isinstance(bar[0], str)):
            return False
        try:
            date.fromisoformat(bar[0])
        except ValueError:
            return False
        if bar[0] <= previous:
            return False
        previous = bar[0]
        for value in bar[1:]:
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return False
            if not math.isfinite(value) or value <= 0:
                return False
    return True


def load_cache(cache_dir: Path, symbol: str) -> dict | None:
    """A malformed or foreign cache file is a miss, never an error."""
    path = _cache_path(cache_dir, symbol)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        if data.get("version") != CACHE_VERSION or data.get("symbol") != symbol:
            return None
        date.fromisoformat(data["fetched_through"])
        date.fromisoformat(data["history_start"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return data if _valid_bars(data.get("bars")) else None


def save_cache(
    cache_dir: Path, symbol: str, bars: list, fetched_through: date, history_start: date
) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _cache_path(cache_dir, symbol)
    payload = {
        "version": CACHE_VERSION,
        "symbol": symbol,
        "endpoint": PRICE_ENDPOINT,
        "fetched_through": fetched_through.isoformat(),
        "history_start": history_start.isoformat(),
        "bars": bars,
    }
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=cache_dir, prefix=path.name + ".", suffix=".tmp", delete=False
    ) as stream:
        temporary = stream.name
        json.dump(payload, stream, allow_nan=False)
    os.replace(temporary, path)


def _overlap_changed(old: list, new: list) -> bool:
    """True when overlapping closes differ, which signals a split re-adjustment."""
    fresh = {bar[0]: bar[3] for bar in new}
    for bar in old:
        other = fresh.get(bar[0])
        if bar[3] is None or other is None:
            continue
        if abs(bar[3] - other) > 1e-6 * max(abs(bar[3]), 1e-12):
            return True
    return False


def _merge(old: list, new: list) -> list:
    merged = {bar[0]: bar for bar in old}
    merged.update({bar[0]: bar for bar in new})
    return [merged[key] for key in sorted(merged)]


def _through(bars: list, ceiling: date) -> date:
    """What the cache really covers: the earlier of the ceiling and the last bar received."""
    return min(ceiling, date.fromisoformat(bars[-1][0])) if bars else ceiling


def _query(symbol: str, start: date, end: date) -> dict:
    return {"symbol": symbol, "from": start.isoformat(), "to": end.isoformat()}


def get_symbol_bars(
    client: Any,
    symbol: str,
    history_start: date,
    ceiling: date,
    cache_dir: Path | None,
    log: FetchLog,
) -> list:
    """Cached, incremental bars for one symbol through ``ceiling``."""
    cached = load_cache(cache_dir, symbol) if cache_dir else None
    through = None
    if cached is not None:
        try:
            through = date.fromisoformat(cached["fetched_through"])
            if date.fromisoformat(cached["history_start"]) > history_start:
                cached = None  # cache was built for a shorter history
        except (KeyError, ValueError):
            cached = None
    if cached is not None and through is not None:
        if through >= ceiling:
            log.bump("cache_hits")
            return [b for b in cached["bars"] if b[0] <= ceiling.isoformat()]
        since = max(through - timedelta(days=OVERLAP_DAYS), history_start)
        new = normalize_bars(
            client.get(PRICE_ENDPOINT, _query(symbol, since, ceiling)), symbol, since, ceiling
        )
        log.bump("incremental_fetches")
        old_overlap = [b for b in cached["bars"] if b[0] >= since.isoformat()]
        if not _overlap_changed(old_overlap, new):
            merged = _merge(cached["bars"], new)
            if cache_dir:
                save_cache(cache_dir, symbol, merged, _through(merged, ceiling), history_start)
            return merged
        log.bump("adjustment_refetches")
    bars = normalize_bars(
        client.get(PRICE_ENDPOINT, _query(symbol, history_start, ceiling)),
        symbol,
        history_start,
        ceiling,
    )
    log.bump("full_fetches")
    if not bars:
        raise FetchError("empty_price_history")
    if cache_dir:
        save_cache(cache_dir, symbol, bars, _through(bars, ceiling), history_start)
    return bars


class BarFetch(NamedTuple):
    bars: dict  # symbol -> list of [date, open, high, close]
    requested: int
    succeeded: int
    failed: int
    log: dict
    ceiling: date


def fetch_universe_bars(
    client: Any,
    symbols: Sequence[str],
    history_start: date,
    ceiling: date,
    cache_dir: Path | None,
    log: FetchLog,
    workers: int = 4,
) -> BarFetch:
    """Fetch every symbol; failures are logged and counted, never silently dropped."""
    unique = sorted(set(symbols))

    def one(symbol: str) -> tuple:
        try:
            return (
                symbol,
                get_symbol_bars(client, symbol, history_start, ceiling, cache_dir, log),
                None,
            )
        except FetchError as exc:
            return symbol, None, str(exc)
        except Exception:  # never propagate provider text, it may echo credentials
            return symbol, None, "unexpected_price_acquisition_failure"

    bars: dict = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for symbol, result, error in pool.map(one, unique):
            if error:
                log.fail(symbol, error)
            else:
                bars[symbol] = result
    return BarFetch(bars, len(unique), len(bars), len(unique) - len(bars), log.summary(), ceiling)


CONSTITUENT_BANDS = {"sp500": (450, 550), "nasdaq100": (90, 125)}


def constituents(client: Any, preset: str) -> tuple:
    """Current index constituents as ``(symbols, info)``; not point in time.

    ``info`` carries the response size, the number of dropped (invalid-symbol) rows
    and human-readable warnings when the count looks wrong for the index.
    """
    rows = client.get(CONSTITUENT_ENDPOINTS[preset], {})
    symbols = set()
    dropped = 0
    for row in rows:
        try:
            symbols.add(normalize_symbol(row.get("symbol")))
        except FetchError:
            dropped += 1
    if not symbols:
        raise FetchError("provider_constituent_list_empty")
    warnings = []
    if dropped:
        warnings.append(f"{dropped} constituent row(s) had an invalid symbol and were left out.")
    low, high = CONSTITUENT_BANDS[preset]
    if not low <= len(symbols) <= high:
        warnings.append(
            f"Provider returned {len(symbols)} {preset} constituents, outside the expected "
            f"{low}-{high}; the list may be partial."
        )
    return sorted(symbols), {"rows": len(rows), "dropped_rows": dropped, "warnings": warnings}


DEFAULT_ANCHOR = date(2020, 1, 2)
SERIES_META = "_series.json"


def _has_cached_bars(series_dir: Path) -> bool:
    return series_dir.is_dir() and any(
        f.suffix == ".json" and f.name != SERIES_META for f in series_dir.iterdir()
    )


def resolve_anchor(series_dir: Path | None, requested: date | None) -> date:
    """The fixed first session of a series, read from its cache metadata.

    Detection restarts from this date every run, so the cooldown phase never depends
    on the run date or on how old each symbol's cache is. Changing it for an existing
    cache is refused. Nothing is written here; call ``commit_anchor`` after the first
    successful fetch.
    """
    meta = series_dir / SERIES_META if series_dir else None
    stored = None
    if meta is not None and meta.exists():
        try:
            stored = date.fromisoformat(json.loads(meta.read_text(encoding="utf-8"))["anchor"])
        except (OSError, ValueError, KeyError, TypeError):
            raise FetchError(
                f"series_anchor_unreadable: {SERIES_META} in the cache cannot be read; "
                "delete the cache directory to rebuild it (or restore the file)"
            ) from None
    elif series_dir is not None and _has_cached_bars(series_dir):
        raise FetchError(
            f"series_anchor_unreadable: cached bars exist but {SERIES_META} is missing; "
            "delete the cache directory to rebuild it"
        )
    if stored is not None:
        if requested is not None and requested != stored:
            raise FetchError(
                f"series_anchor_mismatch: cache is anchored at {stored.isoformat()}; "
                "use another --universe-name or delete the cache to change it"
            )
        return stored
    return requested or DEFAULT_ANCHOR


def commit_anchor(series_dir: Path | None, anchor: date) -> None:
    """Persist the anchor atomically once data for the series has been fetched."""
    if series_dir is None:
        return
    meta = series_dir / SERIES_META
    if meta.exists():
        return
    series_dir.mkdir(parents=True, exist_ok=True)
    tmp = meta.with_name(SERIES_META + ".tmp")
    tmp.write_text(json.dumps({"version": 1, "anchor": anchor.isoformat()}), encoding="utf-8")
    os.replace(tmp, meta)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
