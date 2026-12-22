#!/usr/bin/env python3
"""
Stockbee Momentum Burst Screener

Screens US equities for Stockbee-style short-term Momentum Burst candidates using
4% breakout, dollar breakout, range expansion, volume expansion, prior range
contraction, close-location, failure filters, and risk-distance scoring.

Input modes:
  A. FMP universe scan: --fmp-universe
  B. Explicit symbols: --symbols NVDA SMCI PLTR
  C. Offline OHLCV JSON: --prices-json data/daily_ohlcv.json

Output:
  - JSON: stockbee_momentum_burst_YYYY-MM-DD_HHMMSS.json
  - Markdown: stockbee_momentum_burst_YYYY-MM-DD_HHMMSS.md
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import io
import json
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

# Standalone callers can load this module by file path without adding scripts/.
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from _report_provenance import capture, documented
finally:
    sys.path.pop(0)

try:
    import requests
except ImportError:  # pragma: no cover - environment guard
    requests = None


def _load_calendar():
    """Use this standalone bundle's sibling even when loaded by file path."""
    name = "_stockbee_momentum_burst_screener_market_calendar"
    module = sys.modules.get(name)
    if module is None:
        path = Path(__file__).resolve().parent / "_market_calendar.py"
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(name, None)
            raise
    return module


calendar = _load_calendar()


def _load_coverage():
    """Load the vendored evaluation_coverage contract by path, like the calendar."""
    name = "_stockbee_momentum_burst_screener_evaluation_coverage"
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


coverage_contract = _load_coverage()

# Hard rejects that mean the screen had no evidence for the session, not a
# negative decision (docs/dev/evaluation-coverage-contract.md).
NO_EVIDENCE_REJECTS = (
    "stale_price_data",
    "insufficient_history",
    "invalid_price_date",
    "no_completed_price_data",
)


@dataclass
class Bar:
    """Normalized daily OHLCV bar."""

    date: str
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass
class BaseProfile:
    """Prior-base metrics computed from bars before the trigger day."""

    prior_base_days: int
    base_width_pct: float
    avg_prior_range_pct: float
    volume_dry_up: bool


@dataclass
class TriggerProfile:
    """Trigger metrics for the latest bar."""

    trigger_tags: list[str]
    primary_trigger: str
    day_gain_pct: float
    dollar_gain: float
    current_range_pct: float
    current_range_dollars: float
    volume_ratio_1d: float
    volume_ratio_20d: float
    close_location_pct: float
    prev_day_gain_pct: float


class ApiCallBudgetExceeded(Exception):
    """Raised when the configured API call budget has been exhausted."""


_SHARED_FMP_MODULE = "_stockbee_momentum_burst_screener_fmp_client"


def _load_shared_fmp():
    """Load the sibling generated client by path (never `import fmp_client`)."""
    module = sys.modules.get(_SHARED_FMP_MODULE)
    if module is None:
        path = Path(__file__).resolve().parent / "fmp_client.py"
        spec = importlib.util.spec_from_file_location(_SHARED_FMP_MODULE, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[_SHARED_FMP_MODULE] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(_SHARED_FMP_MODULE, None)
            raise
    return module


def _delegated(name: str) -> property:
    """Property that reads/writes `name` on the wrapped shared client."""
    return property(
        lambda self: getattr(self._client, name),
        lambda self, value: setattr(self._client, name, value),
    )


class FMPClient:
    """Thin adapter over the generated stable-only FMP client (#495 Batch C)."""

    session = _delegated("session")
    api_calls_made = _delegated("api_calls_made")
    max_api_calls = _delegated("max_api_calls")
    last_call_time = _delegated("last_call_time")
    rate_limit_reached = _delegated("rate_limit_reached")

    def __init__(self, api_key: str | None = None, max_api_calls: int = 500):
        if requests is None:
            print(
                "ERROR: requests library not found. Install this skill's dependencies: "
                f"pip install -r {Path(__file__).resolve().parents[1] / 'requirements.txt'}",
                file=sys.stderr,
            )
            sys.exit(2)
        self.api_key = api_key or os.getenv("FMP_API_KEY")
        if not self.api_key:
            raise ValueError(
                "FMP API key required. Set FMP_API_KEY or use --prices-json for offline mode."
            )
        shared = _load_shared_fmp()
        self._budget_error = shared.ApiCallBudgetExceeded
        self._client = shared.FMPClient(api_key=self.api_key, max_api_calls=max_api_calls)
        self.cache: dict[str, Any] = {}
        self.last_fetch_error: str | None = None
        self.last_universe_rows: list | None = None

    def _call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except self._budget_error as exc:
            raise ApiCallBudgetExceeded(str(exc)) from exc

    def get_universe(
        self,
        min_market_cap: float,
        min_price: float,
        min_volume: int,
        max_symbols: int,
    ) -> list[dict[str, Any]]:
        """Fetch a broad liquid US-equity universe from FMP's company screener."""
        cache_key = f"universe_{min_market_cap}_{min_price}_{min_volume}_{max_symbols}"
        if cache_key in self.cache:
            return self.cache[cache_key]

        params = {
            "marketCapMoreThan": int(min_market_cap),
            "priceMoreThan": min_price,
            "volumeMoreThan": int(min_volume),
            "exchange": "NASDAQ,NYSE,AMEX",
            "isActivelyTrading": "true",
            "limit": 10000,
        }
        data = self._call(self._client.fetch_screener_rows, params)
        self.last_fetch_error = self._client._last_error if data is None else None
        self.last_universe_rows = data if isinstance(data, list) else None
        if not isinstance(data, list):
            return []

        universe = []
        for item in data:
            if not isinstance(item, dict):
                continue
            symbol = normalize_symbol(item.get("symbol", ""))
            if not symbol:
                continue
            if item.get("isEtf") or item.get("isFund") or item.get("isActivelyTrading") is False:
                continue
            item = dict(item)
            item["symbol"] = symbol
            universe.append(item)

        universe.sort(key=lambda row: row.get("marketCap") or row.get("mktCap") or 0, reverse=True)
        universe = universe[:max_symbols]
        self.cache[cache_key] = universe
        return universe

    def get_historical_prices(self, symbol: str, days: int = 80) -> list[dict[str, Any]]:
        """Fetch most-recent-first daily OHLCV bars for one symbol."""
        symbol = normalize_symbol(symbol)
        cache_key = f"history_{symbol}_{days}"
        if cache_key in self.cache:
            # Only provider answers are cached, so a cache hit has no fetch error.
            self.last_fetch_error = None
            return self.cache[cache_key]

        rows = self._call(self._client.fetch_eod_rows, symbol, days, pad_days=10)
        # None = transport/HTTP failure (the reason is the client's last error);
        # [] = the provider answered without rows.
        self.last_fetch_error = self._client._last_error if rows is None else None
        # Keep every supplied row for date validation; apply the requested
        # history length only after the completed-session cutoff in analysis.
        bars = normalize_fmp_historical_response(rows, symbol, None)
        if rows is not None:
            # Only a provider answer is cached; a transport failure may recover.
            self.cache[cache_key] = bars
        return bars

    def get_api_stats(self) -> dict[str, Any]:
        return {
            "api_calls_made": self.api_calls_made,
            "max_api_calls": self.max_api_calls,
            "budget_remaining": max(0, self.max_api_calls - self.api_calls_made),
            "cache_entries": len(self.cache),
            "rate_limit_reached": self.rate_limit_reached,
        }


def normalize_symbol(value: Any) -> str:
    """Normalize a symbol string while preserving FMP-style class-share dashes."""
    if value is None:
        return ""
    symbol = str(value).strip().upper()
    if not symbol or symbol in {"NAN", "NULL", "NONE"}:
        return ""
    return symbol.replace(".", "-")


def to_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def to_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def safe_round(value: Any, digits: int = 2) -> float:
    return round(to_float(value), digits)


def _iso_date(value: str) -> date:
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
        return parsed
    except (TypeError, ValueError) as exc:
        raise ValueError("date must be canonical YYYY-MM-DD") from exc


def _date_arg(value: str) -> str:
    try:
        _iso_date(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc
    return value


def _age_arg(value: str) -> int:
    try:
        count = int(value)
        if count < 0:
            raise ValueError
    except ValueError as exc:
        raise argparse.ArgumentTypeError("bar age must be a non-negative integer") from exc
    return count


def resolve_expected_session(as_of: str | None, *, now: datetime | None = None) -> date:
    """Freeze the latest completed NYSE session, or an earlier explicit cutoff."""
    now = calendar.require_aware(now if now is not None else datetime.now(timezone.utc))
    today = now.astimezone(ZoneInfo("America/New_York")).date()
    completed = calendar.previous_session_on_or_before("XNYS", today)
    if completed.market_close > now:
        completed = calendar.previous_session_before("XNYS", completed.session_date)
    if as_of is None:
        return completed.session_date
    requested = calendar.previous_session_on_or_before("XNYS", _iso_date(as_of)).session_date
    if requested > completed.session_date:
        raise ValueError("as-of exceeds the latest completed NYSE session")
    return requested


@lru_cache(maxsize=512)
def _bar_age(day: date, expected: date) -> int | None:
    # Many symbols share a date; cache deterministic exchange-calendar queries.
    if calendar.session_for_date("XNYS", day) is None:
        return None
    return calendar.count_sessions("XNYS", day, expected, include_start=False, include_end=True)


def _eligible_bars(bars: list[Bar], args: argparse.Namespace):
    expected = getattr(args, "_expected_session", None)
    if expected is None:
        expected = resolve_expected_session(getattr(args, "as_of", None))
    allowed = getattr(args, "max_bar_age_sessions", 0)
    if type(allowed) is not int or allowed < 0:
        raise ValueError("max_bar_age_sessions must be a non-negative integer")
    info = {
        "expected_session": expected.isoformat(),
        "max_bar_age_sessions": allowed,
        "latest_bar_date": None,
        "bar_age_sessions": None,
    }
    try:
        for bar in bars:
            _iso_date(bar.date)
    except ValueError:
        return [], info, ["invalid_price_date"]
    eligible = sorted(
        (bar for bar in bars if bar.date <= info["expected_session"]),
        key=lambda bar: bar.date,
        reverse=True,
    )
    history_days = getattr(args, "history_days", None)
    if history_days is not None:
        eligible = eligible[:history_days]
    if not eligible:
        return [], info, ["no_completed_price_data"]
    info["latest_bar_date"] = eligible[0].date
    age = _bar_age(_iso_date(eligible[0].date), expected)
    info["bar_age_sessions"] = age
    if age is None:
        return eligible, info, ["invalid_price_date"]
    return eligible, info, ["stale_price_data"] if age > allowed else []


def normalize_bars(raw_bars: list[dict[str, Any]], limit: int | None = None) -> list[Bar]:
    """Normalize raw OHLCV dicts into most-recent-first Bar objects."""
    bars: list[Bar] = []
    invalid_dates: list[Bar] = []
    for row in raw_bars or []:
        if not isinstance(row, dict):
            continue
        bar = Bar(
            date=str(row.get("date") or row.get("timestamp") or ""),
            open=to_float(row.get("open")),
            high=to_float(row.get("high")),
            low=to_float(row.get("low")),
            close=to_float(row.get("close") or row.get("adjClose")),
            volume=to_int(row.get("volume")),
        )
        try:
            _iso_date(bar.date)
        except ValueError:
            # Keep unplaceable rows even when OHLC is unusable or beyond the limit.
            # Analysis must reject the symbol rather than silently hide bad dates.
            invalid_dates.append(bar)
            continue
        if min(bar.open, bar.high, bar.low, bar.close) <= 0:
            continue
        if bar.high < bar.low:
            continue
        bars.append(bar)

    bars.sort(key=lambda b: b.date, reverse=True)
    if limit is not None:
        bars = bars[:limit]
    return invalid_dates + bars


def normalize_fmp_historical_response(
    data: Any, symbol: str, limit: int | None
) -> list[dict[str, Any]]:
    """Normalize FMP stable/v3 historical responses to raw bar dicts."""
    if not data:
        return []
    if isinstance(data, list):
        rows = []
        for row in data:
            if not isinstance(row, dict):
                continue
            row_symbol = normalize_symbol(row.get("symbol") or symbol)
            if row_symbol == normalize_symbol(symbol):
                rows.append({k: v for k, v in row.items() if k != "symbol"})
        return rows[:limit]
    if isinstance(data, dict):
        if isinstance(data.get("historical"), list):
            return data["historical"][:limit]
        if isinstance(data.get("historicalStockList"), list):
            target = normalize_symbol(symbol)
            for entry in data["historicalStockList"]:
                if normalize_symbol(entry.get("symbol")) == target:
                    return (entry.get("historical") or [])[:limit]
    return []


def read_universe_file(path: str) -> list[str]:
    """Read symbols from CSV, JSON, or plain-text file."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Universe file not found: {path}")
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        data = json.loads(text)
        values: list[Any]
        if isinstance(data, list):
            values = data
        elif isinstance(data, dict):
            values = data.get("symbols") or data.get("universe") or data.get("tickers") or []
        else:
            values = []
        symbols = []
        for item in values:
            if isinstance(item, dict):
                symbols.append(normalize_symbol(item.get("symbol") or item.get("ticker")))
            else:
                symbols.append(normalize_symbol(item))
        return sorted({s for s in symbols if s})

    if p.suffix.lower() == ".csv":
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames:
            lower_fields = {f.lower(): f for f in reader.fieldnames}
            symbol_field = (
                lower_fields.get("symbol")
                or lower_fields.get("ticker")
                or lower_fields.get("tickers")
                or reader.fieldnames[0]
            )
            return sorted({normalize_symbol(row.get(symbol_field)) for row in reader if row})

    symbols = []
    for line in text.splitlines():
        token = line.split(",")[0].strip()
        if token and not token.startswith("#"):
            symbols.append(normalize_symbol(token))
    return sorted({s for s in symbols if s})


MAP_ROW_FIELDS = ("historical",)
LIST_ROW_FIELDS = ("historical", "bars", "prices")


def offline_rows(value: Any, fields: tuple[str, ...]) -> tuple[list[Any], str | None]:
    """Pick the OHLCV rows of one offline entry.

    ``value`` is a symbol's rows, or a dict holding them under one of ``fields``;
    the first non-empty list wins. Without rows, the reason is ``missing_data``
    when they are absent, null or an empty list, and ``invalid_data`` when a
    field holds something other than a list.
    """
    if isinstance(value, list):
        return value, None if value else "missing_data"
    if value is None:
        return [], "missing_data"
    if not isinstance(value, dict):
        return [], "invalid_data"
    reason = "missing_data"
    for field in fields:
        rows = value.get(field)
        if isinstance(rows, list):
            if rows:
                return rows, None
        elif rows is not None:
            reason = "invalid_data"
    return [], reason


def read_prices_json(path: str, unusable: dict[str, str] | None = None) -> dict[str, list[Bar]]:
    """Read offline OHLCV JSON in one of several common shapes.

    Every symbol the file names is kept: in the result when it has usable bars,
    otherwise in ``unusable`` with an evaluation_coverage reason,
    ``missing_data`` (no rows) or ``invalid_data``. List items that are not a
    dict or carry no ``symbol``/``ticker`` name no symbol and are skipped.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entries: list[tuple[str, Any, tuple[str, ...]]] = []

    if isinstance(data, dict) and "symbols" in data and isinstance(data["symbols"], dict):
        data = data["symbols"]

    if isinstance(data, dict):
        for symbol, value in data.items():
            entries.append((normalize_symbol(symbol), value, MAP_ROW_FIELDS))
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, dict):
                symbol = normalize_symbol(item.get("symbol") or item.get("ticker"))
                entries.append((symbol, item, LIST_ROW_FIELDS))

    normalized: dict[str, list[Bar]] = {}
    reasons: dict[str, str] = {}
    for symbol, value, fields in entries:
        if not symbol:
            continue
        rows, reason = offline_rows(value, fields)
        try:
            bars = normalize_bars(rows) if rows else []
        except (ValueError, TypeError, OverflowError):
            # A row that cannot be converted (e.g. volume "Infinity") makes this
            # entry unusable; it must not abort the file or hide other entries.
            bars = []
            reason = "invalid_data"
        if bars:
            normalized[symbol] = bars
            reasons.pop(symbol, None)
        elif symbol not in normalized:
            # A repeated symbol without usable rows does not hide earlier bars.
            reasons[symbol] = reason or "invalid_data"
    if unusable is not None:
        unusable.update(reasons)
    return normalized


def average(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def pct_change(new: float, old: float) -> float:
    if old <= 0:
        return 0.0
    return ((new / old) - 1.0) * 100.0


def close_location_pct(bar: Bar) -> float:
    day_range = bar.high - bar.low
    if day_range <= 0:
        return 50.0
    return ((bar.close - bar.low) / day_range) * 100.0


def up_streak_before_trigger(bars: list[Bar], max_days: int = 5) -> int:
    """Count consecutive up closes immediately before the latest trigger bar."""
    streak = 0
    for idx in range(1, min(len(bars) - 1, max_days) + 1):
        if bars[idx].close > bars[idx + 1].close:
            streak += 1
        else:
            break
    return streak


def has_recent_breakdown(
    bars: list[Bar], lookback_days: int = 5, threshold_pct: float = -4.0
) -> bool:
    """Return True if any prior day had a close-to-close breakdown at/below threshold."""
    end = min(len(bars) - 1, lookback_days + 1)
    for idx in range(1, end):
        if pct_change(bars[idx].close, bars[idx + 1].close) <= threshold_pct:
            return True
    return False


def detect_base_profile(
    bars: list[Bar],
    min_base_days: int,
    max_base_days: int,
    max_base_width_pct: float,
    max_prior_avg_range_pct: float,
) -> BaseProfile:
    """Detect the best simple prior consolidation window before the trigger day."""
    if len(bars) < min_base_days + 2:
        return BaseProfile(0, 0.0, 0.0, False)

    best: BaseProfile | None = None
    longest_window = min(max_base_days, len(bars) - 1)
    for window in range(min_base_days, longest_window + 1):
        prior = bars[1 : 1 + window]
        ref_close = prior[0].close
        if ref_close <= 0:
            continue
        base_width_pct = (
            (max(b.high for b in prior) - min(b.low for b in prior)) / ref_close
        ) * 100
        avg_range_pct = average([((b.high - b.low) / b.close) * 100 for b in prior if b.close > 0])
        if base_width_pct <= max_base_width_pct and avg_range_pct <= max_prior_avg_range_pct:
            # Compare base volume with the older pre-base volume, when available.
            base_vol = average([float(b.volume) for b in prior])
            older = bars[1 + window : 1 + window * 2]
            older_vol = average([float(b.volume) for b in older]) if older else 0.0
            volume_dry_up = bool(older_vol and base_vol <= older_vol * 0.85)
            candidate = BaseProfile(window, base_width_pct, avg_range_pct, volume_dry_up)
            if best is None:
                best = candidate
            elif candidate.prior_base_days > best.prior_base_days:
                best = candidate
            elif (
                candidate.prior_base_days == best.prior_base_days
                and candidate.base_width_pct < best.base_width_pct
            ):
                best = candidate

    if best:
        return best

    fallback_window = min(longest_window, max(min_base_days, 1))
    prior = bars[1 : 1 + fallback_window]
    ref_close = prior[0].close if prior else 1.0
    width = (
        ((max(b.high for b in prior) - min(b.low for b in prior)) / ref_close) * 100
        if prior
        else 0.0
    )
    avg_range = average([((b.high - b.low) / b.close) * 100 for b in prior if b.close > 0])
    return BaseProfile(0, width, avg_range, False)


def detect_triggers(bars: list[Bar], args: argparse.Namespace) -> TriggerProfile:
    """Detect trigger tags and current-day metrics."""
    latest = bars[0]
    prev = bars[1]
    prior_2 = bars[2]
    day_gain_pct = pct_change(latest.close, prev.close)
    dollar_gain = latest.close - latest.open
    current_range = latest.high - latest.low
    current_range_pct = (current_range / latest.close) * 100 if latest.close > 0 else 0.0
    prior_ranges = [b.high - b.low for b in bars[1:4]]
    prior_range_max = max(prior_ranges) if prior_ranges else 0.0
    prev_day_gain_pct = pct_change(prev.close, prior_2.close)
    volume_ratio_1d = latest.volume / prev.volume if prev.volume > 0 else 0.0
    avg_vol_20 = average([float(b.volume) for b in bars[1:21]])
    volume_ratio_20d = latest.volume / avg_vol_20 if avg_vol_20 > 0 else 0.0

    trigger_tags: list[str] = []
    volume_floor_ok = latest.volume >= args.min_volume
    volume_expanded = latest.volume > prev.volume

    if day_gain_pct >= args.four_pct_threshold and volume_expanded and volume_floor_ok:
        trigger_tags.append("4pct_breakout")
    if dollar_gain >= args.dollar_threshold and volume_floor_ok:
        trigger_tags.append("dollar_breakout")
    if (
        current_range > prior_range_max
        and prev_day_gain_pct <= args.max_prev_day_gain_for_range
        and volume_expanded
        and volume_floor_ok
    ):
        trigger_tags.append("range_expansion")
    if latest.volume >= args.nine_million_volume:
        trigger_tags.append("9m_volume")

    primary_order = ["4pct_breakout", "range_expansion", "dollar_breakout", "9m_volume"]
    primary = next((tag for tag in primary_order if tag in trigger_tags), "none")

    return TriggerProfile(
        trigger_tags=trigger_tags,
        primary_trigger=primary,
        day_gain_pct=day_gain_pct,
        dollar_gain=dollar_gain,
        current_range_pct=current_range_pct,
        current_range_dollars=current_range,
        volume_ratio_1d=volume_ratio_1d,
        volume_ratio_20d=volume_ratio_20d,
        close_location_pct=close_location_pct(latest),
        prev_day_gain_pct=prev_day_gain_pct,
    )


def trigger_score(profile: TriggerProfile) -> int:
    score = 0
    if "4pct_breakout" in profile.trigger_tags:
        score += 14
        if profile.day_gain_pct >= 7:
            score += 3
    if "range_expansion" in profile.trigger_tags:
        score += 10
    if "dollar_breakout" in profile.trigger_tags:
        score += 8
    if "9m_volume" in profile.trigger_tags:
        score += 2
    return min(20, score)


def volume_score(profile: TriggerProfile) -> int:
    best_ratio = max(profile.volume_ratio_1d, profile.volume_ratio_20d)
    if best_ratio >= 3.0:
        return 15
    if best_ratio >= 2.0:
        return 12
    if best_ratio >= 1.5:
        return 9
    if best_ratio >= 1.0:
        return 6
    return 0


def setup_score(base: BaseProfile, prev_bar: Bar, args: argparse.Namespace) -> int:
    score = 0
    if base.prior_base_days >= 10:
        score += 10
    elif base.prior_base_days >= 5:
        score += 8
    elif base.prior_base_days >= 3:
        score += 6
    elif base.prior_base_days > 0:
        score += 3

    if base.base_width_pct and base.base_width_pct <= 8:
        score += 7
    elif base.base_width_pct <= 12:
        score += 5
    elif base.base_width_pct <= args.max_base_width_pct:
        score += 3

    prev_range_pct = (
        ((prev_bar.high - prev_bar.low) / prev_bar.close) * 100 if prev_bar.close > 0 else 0
    )
    if prev_range_pct <= args.narrow_prior_day_range_pct:
        score += 5
    elif prev_bar.close < prev_bar.open:
        score += 4

    if base.volume_dry_up:
        score += 3

    return min(25, score)


def close_quality_score(location_pct: float) -> int:
    if location_pct >= 90:
        return 10
    if location_pct >= 80:
        return 9
    if location_pct >= 70:
        return 7
    if location_pct >= 60:
        return 5
    if location_pct >= 50:
        return 3
    return 0


def risk_distance_score(risk_pct_to_stop: float) -> int:
    if risk_pct_to_stop <= 0:
        return 0
    if risk_pct_to_stop <= 2.5:
        return 15
    if risk_pct_to_stop <= 4.0:
        return 12
    if risk_pct_to_stop <= 6.0:
        return 8
    if risk_pct_to_stop <= 8.0:
        return 5
    if risk_pct_to_stop <= 10.0:
        return 2
    return 0


def failure_filter_score(
    profile: TriggerProfile,
    base: BaseProfile,
    prior_up_streak: int,
    recent_breakdown: bool,
    args: argparse.Namespace,
) -> tuple[int, list[str]]:
    score = 10
    reasons: list[str] = []
    if prior_up_streak >= 3:
        score -= 4
        reasons.append("prior_3day_runup")
    if recent_breakdown:
        score -= 4
        reasons.append("recent_4pct_breakdown")
    if base.base_width_pct > args.max_base_width_pct:
        score -= 3
        reasons.append("wide_prior_base")
    if profile.close_location_pct < 50:
        score -= 2
        reasons.append("weak_close_location")
    return max(0, score), reasons


def market_gate_score(market_gate: str) -> int:
    if market_gate == "allowed":
        return 5
    if market_gate == "neutral":
        return 3
    return 0


def score_to_rating(score: int) -> str:
    if score >= 90:
        return "A"
    if score >= 80:
        return "A-"
    if score >= 70:
        return "B"
    if score >= 55:
        return "Watch"
    return "Reject"


def score_to_state(score: int, market_gate: str, hard_rejected: bool) -> str:
    if hard_rejected:
        return "REJECTED"
    if market_gate == "restrictive" and score >= 70:
        return "MANUAL_REVIEW_ONLY"
    if score >= 80:
        return "ACTIONABLE_DAY1"
    if score >= 70:
        return "MANUAL_REVIEW"
    if score >= 55:
        return "WATCH_ONLY"
    return "REJECTED"


def analyze_symbol(symbol: str, bars: list[Bar], args: argparse.Namespace) -> dict[str, Any]:
    """Analyze one symbol and return a structured result."""
    symbol = normalize_symbol(symbol)
    bars, freshness, reject_reasons = _eligible_bars(bars, args)
    if reject_reasons or len(bars) < max(25, args.min_base_days + 3):
        return {
            "symbol": symbol,
            "state": "REJECTED",
            "rating": "Reject",
            "setup_score": 0,
            "reject_reasons": reject_reasons or ["insufficient_history"],
            "date": freshness["latest_bar_date"],
            **freshness,
            "downstream_action": downstream_action("REJECTED", "Reject"),
        }

    latest = bars[0]
    prev = bars[1]
    if latest.close < args.min_price:
        reject_reasons.append("below_min_price")
    if latest.volume < args.min_volume:
        reject_reasons.append("below_min_volume")

    profile = detect_triggers(bars, args)
    executable_tags = [t for t in profile.trigger_tags if t != "9m_volume"]
    if not executable_tags:
        reject_reasons.append("no_momentum_burst_trigger")

    base = detect_base_profile(
        bars,
        min_base_days=args.min_base_days,
        max_base_days=args.max_base_days,
        max_base_width_pct=args.max_base_width_pct,
        max_prior_avg_range_pct=args.max_prior_avg_range_pct,
    )
    prior_up_streak = up_streak_before_trigger(bars)
    recent_breakdown = has_recent_breakdown(
        bars,
        lookback_days=args.recent_breakdown_lookback,
        threshold_pct=-abs(args.breakdown_threshold_pct),
    )

    entry_reference = latest.close
    stop_reference = latest.low
    risk_pct_to_stop = ((entry_reference - stop_reference) / entry_reference) * 100
    if entry_reference <= stop_reference:
        reject_reasons.append("invalid_stop_reference")
    if risk_pct_to_stop > args.max_risk_pct_to_stop:
        reject_reasons.append("risk_too_wide")

    components = {
        "trigger": trigger_score(profile),
        "volume": volume_score(profile),
        "setup": setup_score(base, prev, args),
        "close_quality": close_quality_score(profile.close_location_pct),
        "risk_distance": risk_distance_score(risk_pct_to_stop),
        "failure_filters": 0,
        "market_gate": market_gate_score(args.market_gate),
    }
    components["failure_filters"], soft_failure_tags = failure_filter_score(
        profile, base, prior_up_streak, recent_breakdown, args
    )
    composite_score = int(sum(components.values()))
    hard_rejected = bool(reject_reasons)
    rating = score_to_rating(composite_score if not hard_rejected else 0)
    state = score_to_state(composite_score, args.market_gate, hard_rejected)
    if freshness["bar_age_sessions"] and state == "ACTIONABLE_DAY1":
        # A tolerated stale bar is never a Day 1 signal; require manual review.
        state = "MANUAL_REVIEW"
        soft_failure_tags = [*soft_failure_tags, "stale_bar_tolerated"]

    return {
        "symbol": symbol,
        "date": latest.date,
        **freshness,
        "state": state,
        "rating": rating,
        "setup_score": composite_score if not hard_rejected else 0,
        "raw_setup_score": composite_score,
        "primary_trigger": profile.primary_trigger,
        "trigger_tags": profile.trigger_tags,
        "day_gain_pct": safe_round(profile.day_gain_pct),
        "dollar_gain": safe_round(profile.dollar_gain),
        "close": safe_round(latest.close),
        "prev_close": safe_round(prev.close),
        "open": safe_round(latest.open),
        "high": safe_round(latest.high),
        "low": safe_round(latest.low),
        "volume": latest.volume,
        "prev_volume": prev.volume,
        "volume_ratio_1d": safe_round(profile.volume_ratio_1d, 2),
        "volume_ratio_20d": safe_round(profile.volume_ratio_20d, 2),
        "current_range_pct": safe_round(profile.current_range_pct),
        "current_range_dollars": safe_round(profile.current_range_dollars),
        "close_location_pct": safe_round(profile.close_location_pct),
        "prior_base_days": base.prior_base_days,
        "base_width_pct": safe_round(base.base_width_pct),
        "avg_prior_range_pct": safe_round(base.avg_prior_range_pct),
        "volume_dry_up": base.volume_dry_up,
        "prior_up_streak": prior_up_streak,
        "recent_4pct_breakdown": recent_breakdown,
        "entry_reference": safe_round(entry_reference),
        "stop_reference": safe_round(stop_reference),
        "risk_pct_to_stop": safe_round(risk_pct_to_stop),
        "exit_template": "3_to_5_day_or_abnormal_profit_protection",
        "components": components,
        "soft_failure_tags": soft_failure_tags,
        "reject_reasons": reject_reasons,
        "downstream_action": downstream_action(state, rating),
    }


def downstream_action(state: str, rating: str) -> str:
    if state == "ACTIONABLE_DAY1":
        return "Send to technical-analyst, then position-sizer if chart review passes."
    if state == "MANUAL_REVIEW":
        return "Manual chart review only; consider reduced risk if upgraded by chart quality."
    if state == "MANUAL_REVIEW_ONLY":
        return (
            "Market gate is restrictive; review for model book or very selective exceptions only."
        )
    if state == "WATCH_ONLY":
        return "Watchlist/model-book candidate; wait for cleaner risk or follow-through."
    return "Do not trade from this screen; retain only for review statistics."


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stockbee Momentum Burst Screener")

    # Input modes
    parser.add_argument("--api-key", help="FMP API key; defaults to FMP_API_KEY")
    parser.add_argument(
        "--fmp-universe", action="store_true", help="Fetch a broad US universe from FMP"
    )
    parser.add_argument("--symbols", nargs="*", default=[], help="Explicit symbols to scan")
    parser.add_argument("--universe-file", help="CSV, JSON, or TXT file containing symbols")
    parser.add_argument("--prices-json", help="Offline OHLCV JSON keyed by symbol")

    parser.add_argument(
        "--as-of",
        type=_date_arg,
        help="Completed daily cutoff YYYY-MM-DD; default: latest completed NYSE session",
    )
    parser.add_argument(
        "--max-bar-age-sessions",
        type=_age_arg,
        default=0,
        help="Allowed age in NYSE sessions (default: 0)",
    )

    # API / universe controls
    parser.add_argument("--max-symbols", type=int, default=300, help="Maximum symbols to process")
    parser.add_argument("--history-days", type=int, default=80, help="Daily bars per symbol")
    parser.add_argument("--max-api-calls", type=int, default=500, help="FMP API call budget")

    # Liquidity / price gates
    parser.add_argument("--min-price", type=float, default=5.0, help="Minimum latest close")
    parser.add_argument("--min-volume", type=int, default=100_000, help="Minimum latest volume")
    parser.add_argument(
        "--min-market-cap", type=float, default=500_000_000, help="FMP universe market cap floor"
    )

    # Trigger thresholds
    parser.add_argument("--four-pct-threshold", type=float, default=4.0)
    parser.add_argument("--dollar-threshold", type=float, default=0.90)
    parser.add_argument("--nine-million-volume", type=int, default=9_000_000)
    parser.add_argument("--max-prev-day-gain-for-range", type=float, default=2.0)

    # Setup / failure thresholds
    parser.add_argument("--min-base-days", type=int, default=3)
    parser.add_argument("--max-base-days", type=int, default=20)
    parser.add_argument("--max-base-width-pct", type=float, default=15.0)
    parser.add_argument("--max-prior-avg-range-pct", type=float, default=5.0)
    parser.add_argument("--narrow-prior-day-range-pct", type=float, default=3.0)
    parser.add_argument("--recent-breakdown-lookback", type=int, default=5)
    parser.add_argument("--breakdown-threshold-pct", type=float, default=4.0)
    parser.add_argument("--max-risk-pct-to-stop", type=float, default=10.0)
    parser.add_argument(
        "--market-gate",
        choices=["allowed", "neutral", "restrictive"],
        default="neutral",
        help="Latest market-regime/exposure decision",
    )

    # Output controls
    parser.add_argument("--top", type=int, default=50, help="Top non-rejected candidates in report")
    parser.add_argument(
        "--include-rejected", action="store_true", help="Include rejected names in markdown"
    )
    parser.add_argument("--output-dir", default="reports/", help="Output directory")

    return parser.parse_args()


def build_symbol_list(args: argparse.Namespace) -> list[str]:
    symbols = {normalize_symbol(s) for s in args.symbols if normalize_symbol(s)}
    if args.universe_file:
        symbols.update(read_universe_file(args.universe_file))
    return sorted(symbols)[: args.max_symbols]


_PLAN_MARKERS = (
    "subscription",
    "legacy endpoint",
    "restricted endpoint",
    "premium query",
    "not available under your current",
)


def _is_plan_restriction(error: str | None) -> bool:
    """HTTP 402, or a 403 whose body carries an entitlement marker (not a bad key or WAF)."""
    text = (error or "").lower()
    if text.startswith("http 402"):
        return True
    return text.startswith("http 403") and any(m in text for m in _PLAN_MARKERS)


def fetch_failure_reason(last_error: str | None) -> str:
    """evaluation_coverage reason code for an empty fetch; never a response body."""
    if not last_error:
        return "missing_data"
    if last_error.startswith(("HTTP 429", "daily rate limit")):
        return "rate_limited"
    if last_error.startswith("HTTP 402"):
        return "plan_gated"
    if last_error.startswith(("HTTP ", "request exception")):
        return "provider_error"
    return "invalid_data"


# --fmp-universe ZERO_RESULT_REASON -> exit code. One `ZERO_RESULT_REASON=<code>` line goes
# to stderr; an unknown reason falls back to exit 1. Same convention as vcp-screener
# --universe-us (docs/dev/provider-contracts.md). Only --fmp-universe emits codes.
_ZERO_RESULT_REASONS = {
    "universe_fetch_failed": 1,
    "universe_empty": 1,
    "universe_missing_required_field:symbol": 1,
    "universe_all_filtered": 1,
    "incomplete_evaluation": 1,
    "no_momentum_burst_candidates": 0,
}


class UniverseUnavailable(ValueError):
    """--fmp-universe produced no symbols; ``reason`` is its ZERO_RESULT_REASON code."""

    def __init__(self, message: str, reason: str):
        super().__init__(message)
        self.reason = reason


def _emit_zero_result(reason: str) -> int:
    """Print the single machine-readable reason line to stderr; return its exit code."""
    print(f"ZERO_RESULT_REASON={reason}", file=sys.stderr)
    return _ZERO_RESULT_REASONS.get(reason, 1)


def explain_empty_universe(rows: Any) -> str:
    """Reason code for an --fmp-universe run whose selected universe is empty.

    Value-based: a field counts as present only if at least one row carries a usable value
    for it, so a renamed or nulled column is told apart from rows legitimately filtered out.
    """
    if rows is None:
        return "universe_fetch_failed"
    if not rows:
        return "universe_empty"
    # Same normalization the universe selector applies, so a row it drops ("NULL") is missing.
    has_symbol = any(isinstance(r, dict) and normalize_symbol(r.get("symbol")) for r in rows)
    if not has_symbol:
        return "universe_missing_required_field:symbol"
    return "universe_all_filtered"


def explain_empty_result(coverage: dict[str, Any]) -> str:
    """Reason code for an --fmp-universe run with no non-rejected candidate.

    Decided from the evaluation coverage, not from intermediate lists: only a run in which
    every selected symbol reached a decision can be called a quiet day.
    """
    return (
        "incomplete_evaluation"
        if coverage["verdict"] != "complete"
        else "no_momentum_burst_candidates"
    )


def _finish_empty_fmp_run(
    args: argparse.Namespace, results: list[dict[str, Any]], coverage: dict[str, Any]
) -> None:
    """Emit the reason line for an empty --fmp-universe result and exit on a failure code."""
    # --prices-json wins over --fmp-universe (see collect_price_data), so it is not a live run.
    if (
        args.prices_json
        or not args.fmp_universe
        or any(r.get("state") != "REJECTED" for r in results)
    ):
        return
    code = _emit_zero_result(explain_empty_result(coverage))
    if code:
        sys.exit(code)


def collect_price_data(
    args: argparse.Namespace,
    outcomes: dict[str, str | None] | None = None,
) -> tuple[dict[str, list[Bar]], dict[str, Any] | None]:
    """Collect price data from offline JSON or FMP.

    ``outcomes`` receives one entry per requested symbol: None when bars were
    collected, otherwise an evaluation_coverage reason.
    """
    if outcomes is None:
        outcomes = {}
    if args.prices_json:
        unusable: dict[str, str] = {}
        offline = read_prices_json(args.prices_json, unusable)
        explicit_symbols = set(build_symbol_list(args))
        if explicit_symbols:
            offline = {s: bars for s, bars in offline.items() if s in explicit_symbols}
            for symbol in sorted(explicit_symbols):
                outcomes[symbol] = (
                    None if symbol in offline else unusable.get(symbol, "missing_data")
                )
        else:
            # The file's symbols are the universe, including those without usable bars.
            outcomes.update(dict.fromkeys(offline))
            outcomes.update(unusable)
        return offline, None

    client = FMPClient(api_key=args.api_key, max_api_calls=args.max_api_calls)

    if args.fmp_universe:
        universe_rows = client.get_universe(
            min_market_cap=args.min_market_cap,
            min_price=args.min_price,
            min_volume=args.min_volume,
            max_symbols=args.max_symbols,
        )
        symbols = [row["symbol"] for row in universe_rows]
    else:
        symbols = build_symbol_list(args)

    if not symbols:
        if args.fmp_universe and (client.last_fetch_error or "").startswith(
            ("HTTP 402", "HTTP 403")
        ):
            reason = explain_empty_universe(client.last_universe_rows)
            if not _is_plan_restriction(client.last_fetch_error):
                raise UniverseUnavailable(
                    "FMP refused the company screener request for --fmp-universe (HTTP 403). "
                    "Check the API key and that the plan includes the screener.",
                    reason,
                )
            raise UniverseUnavailable(
                "FMP plan does not include the company screener endpoint required for "
                "--fmp-universe (HTTP 402/403). Use --symbols, --universe-file or "
                "--prices-json, or switch to an FMP plan that includes the screener. "
                "See docs/en/getting-started.md#fmp-plans.",
                reason,
            )
        message = (
            "No symbols to process. Use --fmp-universe, --symbols, --universe-file, "
            "or --prices-json."
        )
        if args.fmp_universe:
            raise UniverseUnavailable(message, explain_empty_universe(client.last_universe_rows))
        raise ValueError(message)

    price_data: dict[str, list[Bar]] = {}
    for idx, symbol in enumerate(symbols, 1):
        if idx % 25 == 0 or idx == len(symbols):
            print(f"  Fetching history: {idx}/{len(symbols)}", flush=True)
        try:
            raw = client.get_historical_prices(symbol, days=args.history_days)
        except ApiCallBudgetExceeded:
            print(f"WARNING: API budget exhausted at {symbol}. Processing collected data.")
            outcomes.update((s, "not_requested") for s in symbols[idx - 1 :] if s not in outcomes)
            break
        bars = normalize_bars(raw)
        if bars:
            price_data[symbol] = bars
            outcomes[symbol] = None
        else:
            outcomes[symbol] = (
                "invalid_data" if raw else fetch_failure_reason(client.last_fetch_error)
            )

    return price_data, client.get_api_stats()


def sort_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    state_priority = {
        "ACTIONABLE_DAY1": 0,
        "MANUAL_REVIEW": 1,
        "MANUAL_REVIEW_ONLY": 2,
        "WATCH_ONLY": 3,
        "REJECTED": 4,
    }
    return sorted(
        results,
        key=lambda row: (state_priority.get(row.get("state"), 9), -row.get("setup_score", 0)),
    )


def report_warnings(metadata: dict[str, Any]) -> list[str]:
    """Top-level report warnings (empty when nothing needs the reader's attention)."""
    processed = metadata.get("symbols_processed", 0)
    stale = metadata.get("stale_price_data_count", 0)
    if processed > 0 and stale == processed:
        return [
            f"All {processed} processed symbols have stale price bars (expected session "
            f"{metadata.get('expected_session', 'unknown')}). The provider may not have "
            "published that session's EOD bar yet, or the input data or --as-of does not "
            "cover it; rerun later, or pass --max-bar-age-sessions to accept older bars "
            "deliberately. Zero candidates here does not mean no setups."
        ]
    return []


def generate_json_report(
    results: list[dict[str, Any]],
    metadata: dict[str, Any],
    output_path: str,
    evaluation_coverage: dict[str, Any] | None = None,
) -> None:
    payload = {
        "schema_version": "1.0",
        "skill": "stockbee-momentum-burst-screener",
        "warnings": report_warnings(metadata),
        "metadata": metadata,
        "candidates": results,
    }
    if evaluation_coverage is not None:
        payload["evaluation_coverage"] = evaluation_coverage
    Path(output_path).write_text(
        json.dumps(documented(payload), indent=2, sort_keys=False), encoding="utf-8"
    )


def coverage_incomplete(coverage: dict[str, Any] | None) -> bool:
    return coverage is not None and coverage["verdict"] != "complete"


def coverage_summary_lines(coverage: dict[str, Any] | None) -> list[str]:
    """Evaluated / total beside the headline counts, with reasons when incomplete."""
    if coverage is None:
        return []
    lines = [
        f"- Evaluation coverage: {coverage['evaluated']}/{coverage['universe_size']} "
        f"evaluated ({coverage['verdict']})"
    ]
    if coverage["not_evaluated_reasons"]:
        reasons = ", ".join(f"{k}: {v}" for k, v in coverage["not_evaluated_reasons"].items())
        lines.append(f"- Not evaluated: {reasons}. Missing symbols may change the conclusion.")
    if coverage_incomplete(coverage):
        lines.append(
            "- Result undetermined for the full universe; candidates cover only evaluated symbols."
        )
    return lines


def format_candidate_md(row: dict[str, Any]) -> str:
    tags = ", ".join(row.get("trigger_tags") or []) or "none"
    rejects = ", ".join(row.get("reject_reasons") or []) or "none"
    soft = ", ".join(row.get("soft_failure_tags") or []) or "none"

    # Hard-reject skeletons (e.g. insufficient_history) omit numeric fields, so
    # render any missing value as "n/a" instead of None / a format crash.
    def fmt(value: Any) -> str:
        return "n/a" if value is None else str(value)

    volume = row.get("volume")
    volume_str = f"{volume:,}" if isinstance(volume, (int, float)) else "n/a"
    return "\n".join(
        [
            f"### {row['symbol']} — {fmt(row.get('rating'))} / {fmt(row.get('setup_score'))}",
            "",
            f"- State: `{fmt(row.get('state'))}`",
            f"- Trigger: `{fmt(row.get('primary_trigger'))}` ({tags})",
            f"- Price: close {fmt(row.get('close'))}, day gain {fmt(row.get('day_gain_pct'))}%, "
            f"dollar gain {fmt(row.get('dollar_gain'))}",
            f"- Volume: {volume_str} "
            f"({fmt(row.get('volume_ratio_1d'))}x previous day, "
            f"{fmt(row.get('volume_ratio_20d'))}x 20d avg)",
            f"- Close location: {fmt(row.get('close_location_pct'))}%",
            f"- Base: {fmt(row.get('prior_base_days'))} days, width {fmt(row.get('base_width_pct'))}%",
            f"- Entry / stop reference: {fmt(row.get('entry_reference'))} / "
            f"{fmt(row.get('stop_reference'))} ({fmt(row.get('risk_pct_to_stop'))}% risk to stop)",
            f"- Soft failure tags: {soft}",
            f"- Reject reasons: {rejects}",
            f"- Downstream action: {fmt(row.get('downstream_action'))}",
            "",
        ]
    )


def generate_markdown_report(
    results: list[dict[str, Any]],
    metadata: dict[str, Any],
    output_path: str,
    top: int,
    include_rejected: bool,
    evaluation_coverage: dict[str, Any] | None = None,
) -> None:
    counts: dict[str, int] = {}
    for row in results:
        counts[row.get("state", "UNKNOWN")] = counts.get(row.get("state", "UNKNOWN"), 0) + 1

    non_rejected = [r for r in results if r.get("state") != "REJECTED"]
    actionable = non_rejected[:top]
    rejected = [r for r in results if r.get("state") == "REJECTED"]

    lines = [
        "# Stockbee Momentum Burst Report",
        "",
        f"Generated at: {metadata['generated_at']}",
        f"Market gate: `{metadata['market_gate']}`",
        f"Input mode: `{metadata['input_mode']}`",
        "",
        "## Summary",
        "",
        f"- Symbols processed: {metadata['symbols_processed']}",
        *coverage_summary_lines(evaluation_coverage),
        f"- Non-rejected candidates: {len(non_rejected)}",
        f"- Rejected candidates: {len(rejected)}",
        f"- Expected completed NYSE session: {metadata.get('expected_session', 'unavailable')}",
        f"- Maximum bar age (sessions): {metadata.get('max_bar_age_sessions', 0)}",
        f"- Stale price data rejected: {metadata.get('stale_price_data_count', 0)}",
        "",
        "| State | Count |",
        "|---|---:|",
    ]
    for state in [
        "ACTIONABLE_DAY1",
        "MANUAL_REVIEW",
        "MANUAL_REVIEW_ONLY",
        "WATCH_ONLY",
        "REJECTED",
    ]:
        lines.append(f"| {state} | {counts.get(state, 0)} |")

    warnings = report_warnings(metadata)
    if warnings:
        lines.extend(["", "## Warnings", ""])
        lines.extend(f"- WARNING: {w}" for w in warnings)

    lines.extend(["", "## Candidates", ""])
    if actionable:
        for row in actionable:
            lines.append(format_candidate_md(row))
    elif coverage_incomplete(evaluation_coverage):
        lines.append("Result undetermined: incomplete evaluation coverage.")
        lines.append("")
    else:
        lines.append("No non-rejected candidates found.")
        lines.append("")

    if include_rejected and rejected:
        lines.extend(["", "## Rejected", ""])
        for row in rejected[: min(50, len(rejected))]:
            lines.append(format_candidate_md(row))

    Path(output_path).write_text("\n".join(lines), encoding="utf-8")


@capture
def main() -> None:
    args = parse_arguments()
    print("=" * 72)
    print("Stockbee Momentum Burst Screener")
    print("=" * 72)

    try:
        args._expected_session = resolve_expected_session(args.as_of)
        outcomes: dict[str, str | None] = {}
        price_data, api_stats = collect_price_data(args, outcomes)
    except UniverseUnavailable as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(_emit_zero_result(exc.reason))
    except (ValueError, FileNotFoundError, calendar.CalendarUnavailableError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2 if isinstance(exc, calendar.CalendarDependencyMissingError) else 1)

    if not price_data:
        print("No price data found; the report records why no symbol was evaluated.")

    print(f"  Symbols with price data: {len(price_data)}")
    results = []
    try:
        for symbol, bars in price_data.items():
            results.append(analyze_symbol(symbol, bars, args))
    except (ValueError, calendar.CalendarUnavailableError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2 if isinstance(exc, calendar.CalendarDependencyMissingError) else 1)

    for row in results:
        missing = [r for r in row["reject_reasons"] if r in NO_EVIDENCE_REJECTS]
        if missing:
            outcomes[row["symbol"]] = missing[0]
    coverage = coverage_contract.build_evaluation_coverage(outcomes)

    results = sort_results(results)
    input_mode = (
        "prices_json" if args.prices_json else "fmp_universe" if args.fmp_universe else "symbols"
    )
    metadata = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "input_mode": input_mode,
        "symbols_processed": len(price_data),
        "market_gate": args.market_gate,
        "as_of": args.as_of,
        "expected_session": args._expected_session.isoformat(),
        "max_bar_age_sessions": args.max_bar_age_sessions,
        "latest_bar_dates": {r["symbol"]: r["latest_bar_date"] for r in results},
        "stale_price_data_count": sum("stale_price_data" in r["reject_reasons"] for r in results),
        "thresholds": {
            "four_pct_threshold": args.four_pct_threshold,
            "dollar_threshold": args.dollar_threshold,
            "min_price": args.min_price,
            "min_volume": args.min_volume,
            "max_risk_pct_to_stop": args.max_risk_pct_to_stop,
            "max_base_width_pct": args.max_base_width_pct,
        },
        "api_stats": api_stats,
    }

    os.makedirs(args.output_dir, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    json_path = os.path.join(args.output_dir, f"stockbee_momentum_burst_{timestamp}.json")
    md_path = os.path.join(args.output_dir, f"stockbee_momentum_burst_{timestamp}.md")

    generate_json_report(results, metadata, json_path, evaluation_coverage=coverage)
    generate_markdown_report(
        results,
        metadata,
        md_path,
        top=args.top,
        include_rejected=args.include_rejected,
        evaluation_coverage=coverage,
    )

    print()
    print("Screening complete")
    print(
        f"  Evaluation coverage: {coverage['evaluated']}/{coverage['universe_size']} "
        f"evaluated ({coverage['verdict']})"
    )
    print(f"  JSON Report:     {json_path}")
    print(f"  Markdown Report: {md_path}")
    top = [r for r in results if r.get("state") != "REJECTED"][:5]
    if not top and coverage_incomplete(coverage):
        print("  Result undetermined: incomplete evaluation coverage.")
    if top:
        print()
        print("Top candidates:")
        for idx, row in enumerate(top, 1):
            print(
                f"  {idx}. {row['symbol']:6} {row['state']:18} "
                f"Score: {row['setup_score']:3} ({row['rating']}) "
                f"Trigger: {row['primary_trigger']}"
            )
    _finish_empty_fmp_run(args, results, coverage)


if __name__ == "__main__":
    main()
