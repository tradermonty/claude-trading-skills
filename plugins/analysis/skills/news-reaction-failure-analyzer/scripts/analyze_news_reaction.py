#!/usr/bin/env python3
"""
News Reaction Failure Analyzer

Step 2 of Jason Shapiro's COT contrarian process: judge whether a market
FAILED to react to news favorable to the crowded side (a "news failure").
Generic beyond COT/futures -- consumes a COT-crowding detector's output (or
an explicit --direction) plus a Claude-curated events JSON, fetches the
underlying price series with a documented fallback chain, and produces a
fail-closed 3-value verdict (CONFIRMED / NOT_CONFIRMED / INSUFFICIENT_EVIDENCE)
using the drift-significance test implemented in reaction_math.py.

Data source notes (verified live against the FMP stable API, 2026-07):
  - `stable/historical-price-eod/light` per-symbol coverage on a Premium+
    key is uneven: some futures symbols (indices ES, metals GC/SI, all FX
    majors, Brent BZ, BTC) return 200 with data; most others (rates, most
    energy, most metals, DX, other equity indices) return 402. A few
    (VX, and several agri commodities) return 200 with ZERO rows -- a
    distinct failure mode from HTTP errors that must be checked explicitly
    (`rows == 0` is treated as a source failure, same as a 402/5xx).
  - ETF proxies are a fallback when futures prices are unavailable.
    The proxy still needs FMP light EOD access for that ETF.
    Proxy use is recorded in run_context.proxy_used and echoed in the
    Markdown report footer (tracking error / expense drag / roll caveat).
  - The `light` EOD endpoint's row shape uses a `price` field, NOT `close`
    -- verified across futures, ETF, and FX symbols alike. reaction_math's
    build_sorted_series() accepts `close` (other endpoints) or falls back
    to `price` (this endpoint) so this doesn't need special-casing here.
  - COT symbols (ES, GC, B6, ...) are NOT FMP price symbols; PRICE_SOURCE_CHAINS
    is the explicit map, verified live at implementation time (see
    references/price-source-map.md for the full per-market status table).
  - No reliable FMP news endpoint exists for futures; events are curated by
    Claude via WebSearch into an events JSON (see references/news-failure-
    patterns.md for the curation guide and 4-tier source hierarchy).

Redaction: dual-layer (value-based primary + pattern-family secondary), a
self-contained copy of the proven cot-contrarian-detector pattern -- see
`_redact()` below.

Output:
  - JSON: nrf_<symbol>_YYYY-MM-DD.json
  - Markdown: nrf_<symbol>_YYYY-MM-DD.md
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from _report_provenance import capture, documented

try:
    import requests
except ImportError:  # pragma: no cover - environment guard
    requests = None

from reaction_math import (
    DRIFT_Z_DEFAULT,
    ET,
    MIN_EVENTS_DEFAULT,
    Z_THRESHOLD_DEFAULT,
    build_sorted_series,
    classify_reaction,
    compute_daily_stdev,
    compute_effective_date,
    compute_returns,
    compute_zscore_1d,
    compute_zscore_3d,
    direction_adjusted_zscore,
    expected_direction_for,
    find_date_index,
    synthesize_result,
)

SKILL_NAME = "news-reaction-failure-analyzer"
SCHEMA_VERSION = "1.0"

WINDOW_DAYS_DEFAULT = 10
MAX_DETECTOR_AGE_DAYS_DEFAULT = 10

# Extra calendar days fetched before/after the nominal window so effective-
# date snapping and the 60-trading-day daily_stdev lookback both have real
# bars to work with, without a second round-trip. The lookahead fetch is
# deliberately over-requested and then clipped to --as-of by
# fetch_price_series()'s cutoff filter -- it only pays off on a
# live/current --as-of run, where "after as_of" simply doesn't exist yet in
# FMP's data; on a backdated --as-of it fetches real future-relative-to-
# as_of bars that the cutoff filter then discards, to avoid lookahead bias.
PRICE_FETCH_LOOKBACK_DAYS = 130
PRICE_FETCH_LOOKAHEAD_DAYS = 10

# --- Price-source map (verified live, 2026-07-12; see
# references/price-source-map.md for the full status table and caveats).
# {cot_symbol: [(price_symbol, kind, invert), ...]} -- tried in order; a
# source fails on HTTP error OR rows == 0; first success wins.
PRICE_SOURCE_CHAINS: dict[str, list[tuple[str, str, bool]]] = {
    "ES": [("ESUSD", "futures", False)],
    "NQ": [("NQUSD", "futures", False), ("QQQ", "etf", False)],
    "YM": [("YMUSD", "futures", False), ("DIA", "etf", False)],
    "QR": [("RTYUSD", "futures", False), ("IWM", "etf", False)],
    "VX": [("VXUSD", "futures", False)],  # 200/0 rows on this key -> no_price_source
    "GC": [("GCUSD", "futures", False)],
    "SI": [("SIUSD", "futures", False)],
    "HG": [("HGUSD", "futures", False), ("CPER", "etf", False)],
    "PL": [("PLUSD", "futures", False), ("PPLT", "etf", False)],
    "PA": [("PAUSD", "futures", False), ("PALL", "etf", False)],
    "CL": [("CLUSD", "futures", False), ("BZUSD", "futures", False), ("USO", "etf", False)],
    "NG": [("NGUSD", "futures", False), ("UNG", "etf", False)],
    "RB": [("RBUSD", "futures", False), ("UGA", "etf", False)],
    "HO": [("HOUSD", "futures", False)],  # no proxy -> no_price_source
    "ZT": [("ZTUSD", "futures", False), ("SHY", "etf", False)],
    "ZF": [("ZFUSD", "futures", False), ("IEI", "etf", False)],
    "ZN": [("ZNUSD", "futures", False), ("IEF", "etf", False)],
    "ZB": [("ZBUSD", "futures", False), ("TLT", "etf", False)],
    "ZQ": [("ZQUSD", "futures", False)],  # no proxy -> no_price_source
    "DX": [("DXUSD", "futures", False), ("UUP", "etf", False)],
    "B6": [("GBPUSD", "futures", False)],
    "E6": [("EURUSD", "futures", False)],
    "J6": [("JPYUSD", "futures", False)],
    "S6": [("CHFUSD", "futures", False)],
    "D6": [("CADUSD", "futures", False)],
    "A6": [("AUDUSD", "futures", False)],
    "N6": [("NZDUSD", "futures", False)],
    "BT": [("BTCUSD", "futures", False)],
    # Agri: probed at implementation time -- all 0 rows or 402 on this key,
    # no ETF proxy documented -> every agri market is no_price_source (v1
    # limitation; a proxy chain can be added once a working source is found).
    "ZC": [("ZCUSD", "futures", False)],
    "ZS": [("ZSUSD", "futures", False)],
    "ZM": [("ZMUSD", "futures", False)],
    "ZL": [("ZLUSD", "futures", False)],
    "ZW": [("ZWUSD", "futures", False)],
}


# --- Redaction (self-contained copy of the cot-contrarian-detector pattern)
#
# `requests` exceptions embed the full request URL -- including `?apikey=...`
# -- in their str(). Pattern-based redaction alone only catches shapes with
# an "apikey" marker; value-based redaction (passing the known `secret`)
# also catches a bare key with no marker at all (e.g. echoed into an HTML
# error page body). Both layers are applied; neither is sufficient alone.
_APIKEY_PATTERNS = (
    re.compile(r"apikey\s*=\s*[^&\s'\"]+", re.IGNORECASE),
    re.compile(r'"apikey"\s*:\s*"[^"]*"', re.IGNORECASE),
    re.compile(r"'apikey'\s*:\s*'[^']*'", re.IGNORECASE),
    re.compile(r"apikey%3d[^&\s'\"]+", re.IGNORECASE),
)


def _redact(text: str | None, secret: str | None = None) -> str | None:
    """Redact the FMP API key from an error/exception string. See
    cot-contrarian-detector/scripts/screen_cot_crowding.py for the proven
    original of this pattern (self-contained copy here, not imported, so
    this skill has no cross-skill dependency)."""
    if not text:
        return text
    if secret:
        text = text.replace(secret, "***REDACTED***")
    for pattern in _APIKEY_PATTERNS:
        text = pattern.sub("apikey=***REDACTED***", text)
    return text


def get_api_key(cli_key: str | None) -> str | None:
    """Resolve the FMP API key: --api-key argument takes priority over env."""
    if cli_key:
        return cli_key
    api_key = os.environ.get("FMP_API_KEY")
    if not api_key:
        print("Warning: FMP_API_KEY environment variable not set", file=sys.stderr)
    return api_key


_SCHEMA_DRIFT_REASONS = frozenset(
    {
        "not_a_list",
        "row_not_object",
        "missing_date",
        "invalid_date",
        "missing_price",
        "invalid_price",
    }
)


def _canonical_iso_date(raw_date: Any) -> bool:
    """True when raw_date is a string in canonical YYYY-MM-DD form."""
    if not isinstance(raw_date, str):
        return False
    try:
        return date.fromisoformat(raw_date).isoformat() == raw_date
    except ValueError:
        return False


def _is_after_cutoff(row: Any, as_of: str | None) -> bool:
    """True for an object row whose date is canonical ISO and strictly after as_of.

    Such a row is outside the information cutoff: it can neither validate nor
    invalidate a source. A row whose date cannot be parsed is NOT after the
    cutoff -- it cannot be placed, so it stays subject to validation.
    """
    return (
        as_of is not None
        and isinstance(row, dict)
        and _canonical_iso_date(row.get("date"))
        and row["date"] > as_of
    )


def _validate_light_rows(data: Any, as_of: str | None = None) -> str | None:
    """Validate raw light-endpoint fields without leaking response values.

    The generic series builder accepts close for other endpoints. This HTTP
    boundary requires the actual light endpoint's price field and canonical dates.
    With `as_of`, rows dated strictly after it are ignored (see _is_after_cutoff);
    any malformed row at or before it still rejects the whole response.
    """
    if not isinstance(data, list):
        return "schema_drift:not_a_list"
    for row in data:
        if not isinstance(row, dict):
            return "schema_drift:row_not_object"
        if "date" not in row:
            return "schema_drift:missing_date"
        if not _canonical_iso_date(row["date"]):
            return "schema_drift:invalid_date"
        if _is_after_cutoff(row, as_of):
            continue
        if "price" not in row:
            return "schema_drift:missing_price"
        price = row["price"]
        if isinstance(price, bool) or not isinstance(price, (int, float)):
            return "schema_drift:invalid_price"
        try:
            if not math.isfinite(price):
                return "schema_drift:invalid_price"
        except OverflowError:
            return "schema_drift:invalid_price"
    return None


def _status_code_for_error(error: str) -> str:
    """Map a fetch error string to a static, response-free reason code.

    Raw error text can carry response bodies or exception text, so only the
    status family survives: schema_drift:<reason> from the validator, http_<NNN>,
    invalid_json, request_exception, or a generic `error`.
    """
    prefix = "schema_drift:"
    if error.startswith(prefix) and error[len(prefix) :] in _SCHEMA_DRIFT_REASONS:
        return error
    http_match = re.match(r"HTTP (\d{3})\b", error)
    if http_match:
        return f"http_{http_match.group(1)}"
    if error.startswith("invalid JSON response"):
        return "invalid_json"
    if error.startswith("request exception"):
        return "request_exception"
    return "error"


def _client_class():
    """Load the adjacent generated client without global fmp_client collisions."""
    name = "_news_reaction_generated_fmp"
    path = Path(__file__).resolve().with_name("fmp_client.py")
    module = sys.modules.get(name)
    if module is None or getattr(module, "__file__", None) != str(path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(name, None)
            raise
    return module.FMPClient


class PriceClient:
    """Generated stable transport plus the analyzer's existing light-row boundary.

    Use as a context manager or close explicitly. Injected replacement sessions
    belong to this client; the previous owned session is closed on replacement.
    """

    def __init__(self, api_key: str, sleep_seconds: float = 0.25):
        if requests is None:
            print(
                "ERROR: requests library not found. Install this skill's dependencies: "
                f"pip install -r {Path(__file__).resolve().parents[1] / 'requirements.txt'}",
                file=sys.stderr,
            )
            sys.exit(2)
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("An explicit FMP API key is required")
        self.api_key = api_key
        self._closed = False
        self._transport = _client_class()(api_key=api_key)
        self.sleep_seconds = sleep_seconds

    @property
    def session(self):
        return self._transport.session

    @session.setter
    def session(self, value):
        if self._closed:
            raise RuntimeError("PriceClient is closed")
        if value is self._transport.session:
            return
        close = getattr(self._transport.session, "close", None)
        if close is not None:
            close()
        self._transport.session = value

    @property
    def sleep_seconds(self):
        return self._transport.RATE_LIMIT_DELAY

    @sleep_seconds.setter
    def sleep_seconds(self, value):
        self._transport.RATE_LIMIT_DELAY = value

    @property
    def api_calls_made(self):
        """Generated transport's response-attempt counter, including retries."""
        return self._transport.api_calls_made

    @property
    def last_call_time(self):
        return self._transport.last_call_time

    def close(self):
        if not self._closed:
            self._closed = True
            close = getattr(self.session, "close", None)
            if close is not None:
                close()

    def __enter__(self):
        if self._closed:
            raise RuntimeError("PriceClient is closed")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def get_eod_rows(
        self, symbol: str, from_date: str, to_date: str, as_of: str | None = None
    ) -> tuple[list[dict[str, Any]] | None, str | None]:
        """Fetch daily EOD rows for one symbol. Returns (rows, None) on
        success -- rows may be an EMPTY list (a distinct, documented failure
        mode, e.g. VXUSD on this key: 200 OK but zero rows) -- or
        (None, error) on an HTTP/transport failure or malformed endpoint schema.

        With `as_of` (the information cutoff), a row whose date parses as
        canonical ISO and is strictly after it is ignored by validation and, if
        malformed, dropped from the result. Valid rows after the cutoff are
        still returned so the caller can tell "all rows are future" from an
        empty response. Without `as_of` every row is validated (strict)."""
        if self._closed:
            raise RuntimeError("PriceClient is closed")
        data = self._transport.fetch_news_eod(symbol, from_date, to_date)
        error = self._transport._last_error
        if error == "daily rate limit already reached":
            error = "HTTP 429 (daily rate limit)"
        if error:
            return None, error
        schema_error = _validate_light_rows(data, as_of)
        if schema_error:
            return None, schema_error
        # The generic series helper prioritizes close for full-endpoint callers.
        # Light's validated price must not be shadowed by an unrelated extra field.
        # A malformed row after the cutoff was ignored above; drop it here so it
        # cannot reach series building.
        return [
            {key: value for key, value in row.items() if key != "close"}
            for row in data
            if not _is_after_cutoff(row, as_of) or _validate_light_rows([row]) is None
        ], None


def fetch_price_series(
    client: PriceClient,
    chain: list[tuple[str, str, bool]],
    from_date: str,
    to_date: str,
    as_of: str,
) -> dict[str, Any]:
    """Try each (price_symbol, kind, invert) in `chain` in order. A source
    fails on an HTTP/transport error, a malformed response (schema drift in
    any row dated at or before `as_of`), `rows == 0` (a distinct, documented
    failure mode -- some symbols return 200 with an empty body rather than an
    HTTP error), or no rows at or before `as_of`. First success wins.

    `as_of` is an INFORMATION CUTOFF, not just a report label: any bar
    dated after it is dropped before a source is considered successful.
    Without this, a backdated --as-of run would see prices that hadn't
    happened yet at that date (lookahead bias) -- the caller intentionally
    over-requests `to_date` past `as_of` (see PRICE_FETCH_LOOKAHEAD_DAYS)
    so a live/current-date run has real bars near the window edge; this is
    what actually enforces the cutoff for a backdated run. A source whose
    rows are entirely after `as_of` degrades the same way as "0 rows".

    Returns a dict:
      success: {"error": None, "series": [(date, close), ...], "price_symbol",
                "source_kind", "proxy_used", "inverted", "attempts": [...]}
      all fail: {"error": "no_price_source", "series": [], "price_symbol": None,
                 "attempts": [...]}
    `attempts` is a list of {"price_symbol", "kind", "status"}. `status` is
    always a static reason code (`ok`, `0 rows`, `no_rows_before_as_of`,
    `schema_drift:<reason>`, `http_<NNN>`, `invalid_json`, `request_exception`,
    `error`) and never carries response text. main() copies it into
    run_context.price_attempts.
    """
    attempts: list[dict[str, Any]] = []
    for price_symbol, kind, invert in chain:
        rows, error = client.get_eod_rows(price_symbol, from_date, to_date, as_of=as_of)
        if error:
            attempts.append(
                {
                    "price_symbol": price_symbol,
                    "kind": kind,
                    "status": _status_code_for_error(error),
                }
            )
            continue
        if not rows:
            attempts.append({"price_symbol": price_symbol, "kind": kind, "status": "0 rows"})
            continue
        series = build_sorted_series(rows)
        series = [(d, c) for d, c in series if d <= as_of]
        if not series:
            attempts.append(
                {"price_symbol": price_symbol, "kind": kind, "status": "no_rows_before_as_of"}
            )
            continue
        attempts.append({"price_symbol": price_symbol, "kind": kind, "status": "ok"})
        return {
            "error": None,
            "series": series,
            "price_symbol": price_symbol,
            "source_kind": kind,
            "proxy_used": kind == "etf",
            "inverted": invert,
            "attempts": attempts,
        }
    return {
        "error": "no_price_source",
        "series": [],
        "price_symbol": None,
        "source_kind": None,
        "proxy_used": False,
        "inverted": False,
        "attempts": attempts,
    }


# --- Detector-json handling --------------------------------------------------


def load_json_file(
    path: str,
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    """Read and parse JSON, returning data plus a machine-readable failure reason.

    ``unreadable`` covers filesystem and UTF-8 decoding failures, while
    ``parse_error`` means the file was readable text but not valid JSON.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return None, f"cannot read {path}: {exc}", "unreadable"
    try:
        return json.loads(text), None, None
    except json.JSONDecodeError as exc:
        return None, f"invalid JSON in {path}: {exc}", "parse_error"


def _market_vintage_values(
    detector: dict[str, Any], row: dict[str, Any], symbol: str
) -> list[Any] | None:
    """Selected dates only; absent legacy fields are allowed, malformed containers are not."""
    values = [row["data_date"]] if "data_date" in row else []
    if "data_provenance" not in detector:
        return values
    provenance = detector["data_provenance"]
    if not isinstance(provenance, dict):
        return None
    if "market_data_dates" not in provenance:
        return values
    dates = provenance["market_data_dates"]
    if not isinstance(dates, dict):
        return None
    if symbol in dates:
        values.append(dates[symbol])
    return values


def resolve_direction_from_detector(
    detector_data: Any,
    symbol: str,
    as_of: str,
    max_age_days: int,
) -> tuple[str | None, str | None, dict[str, Any]]:
    """Implements the CLI's --detector-json lookup algorithm (plan §2):

    (a) symbol not in markets[], or present in skipped[] -> refuse with
        reason `detector_missing_symbol`.
    (b) classification == NEUTRAL -> refuse with reason `not_crowded`
        (fail-closed; only an explicit --direction overrides this).
    (c) detector run_context.data_date missing/empty, not a string,
        unparsable, or dated AFTER --as-of -> reason
        `detector_missing_data_date` / `detector_invalid_data_date` /
        `detector_future_data_date` respectively (all fail-closed -- a
        detector-json's classification is meaningless without a
        trustworthy vintage). `data_date` is REQUIRED: run_context.as_of
        is the RUN date, not the DATA vintage, and never substitutes for a
        missing data_date -- doing so would let stale COT data masquerade
        as fresh (age computed against as_of would come out 0). Older than
        --max-detector-age-days vs --as-of -> reason `detector_json_stale`.

    (d) Apply the same date guards to each explicitly supplied selected row/map
        vintage. Absent legacy fields fall back to the report; explicit invalid
        dates never fall back. The oldest validated date determines context age.

    `detector_data` is untrusted, parsed JSON: valid JSON but the wrong
    shape (top-level list/string/null, `markets`/`skipped` not lists, list
    items not dicts, ...) must never crash -- it degrades to
    `malformed_detector_json` (top-level) or to treating the bad field as
    absent (per-field), exactly like every other fail-closed path here.

    Returns (direction, refusal_reason, detector_context). `direction` is
    None whenever `refusal_reason` is set.
    """
    if not isinstance(detector_data, dict):
        return None, "malformed_detector_json", {}

    run_context = detector_data.get("run_context")
    if not isinstance(run_context, dict):
        run_context = {}
    data_date = run_context.get("data_date")
    ctx = {"run_context": run_context, "data_date": data_date}

    markets_raw = detector_data.get("markets")
    markets = markets_raw if isinstance(markets_raw, list) else []
    skipped_raw = detector_data.get("skipped")
    skipped_list = skipped_raw if isinstance(skipped_raw, list) else []
    skipped_symbols = {s.get("symbol") for s in skipped_list if isinstance(s, dict)}
    market_row = next(
        (m for m in markets if isinstance(m, dict) and m.get("symbol") == symbol), None
    )

    if market_row is None or symbol in skipped_symbols:
        return None, "detector_missing_symbol", ctx

    if data_date is None or data_date == "":
        return None, "detector_missing_data_date", ctx
    if not isinstance(data_date, str):
        return None, "detector_invalid_data_date", ctx
    try:
        as_of_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
        data_dt = datetime.strptime(data_date[:10], "%Y-%m-%d").date()
    except ValueError:
        return None, "detector_invalid_data_date", ctx
    age_days = (as_of_dt - data_dt).days
    ctx["detector_age_days"] = age_days
    if age_days < 0:
        return None, "detector_future_data_date", ctx
    if age_days > max_age_days:
        return None, "detector_json_stale", ctx

    market_dates = _market_vintage_values(detector_data, market_row, symbol)
    if market_dates is None:
        return None, "detector_invalid_data_date", ctx
    for candidate in market_dates:
        if candidate is None or candidate == "":
            return None, "detector_missing_data_date", ctx
        if not isinstance(candidate, str):
            return None, "detector_invalid_data_date", ctx
        try:
            market_dt = datetime.strptime(candidate[:10], "%Y-%m-%d").date()
        except ValueError:
            return None, "detector_invalid_data_date", ctx
        market_age = (as_of_dt - market_dt).days
        if market_age < 0 or market_age > max_age_days:
            ctx.update(data_date=candidate, detector_age_days=market_age)
            reason = "detector_future_data_date" if market_age < 0 else "detector_json_stale"
            return None, reason, ctx
        if market_age > age_days:
            age_days = market_age
            ctx.update(data_date=candidate, detector_age_days=market_age)

    classification = market_row.get("classification")
    if classification == "NEUTRAL":
        return None, "not_crowded", ctx
    if classification not in ("CROWDED_LONG", "CROWDED_SHORT"):
        return None, "detector_missing_symbol", ctx
    return classification, None, ctx


# --- Events JSON validation ---------------------------------------------------

VALID_EXPECTED_IMPACTS = {"BULLISH", "BEARISH"}

# 4-tier source hierarchy per references/news-failure-patterns.md.
VALID_SOURCE_TIERS = {"primary", "official", "wire", "portal"}


def validate_events(
    events_raw: Any, as_of: str, window_days: int
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate structural completeness and window membership. An event
    missing source_url / expected_impact / a parsable event_time, or
    outside [as_of - window_days, as_of], is moved to dropped_events[] with
    a reason -- never silently ignored. Returns (valid_events, dropped).

    `events_raw` is untrusted, parsed JSON -- items that aren't dicts (e.g.
    `{"events": [1, 2, 3]}`) are dropped individually with reason
    `malformed_event_item` rather than crashing; `events_raw` not being a
    list at all is a caller-level (main()) concern, not this function's
    (see the `malformed_events_json` top-level check in main()).

    An unrecognized `source_tier` (not one of the 4-tier hierarchy) does
    NOT affect the verdict math, so the event is kept -- but flagged with
    `source_tier_invalid: True` rather than silently treated as valid.
    """
    as_of_dt = datetime.strptime(as_of, "%Y-%m-%d").date()
    window_start = as_of_dt - timedelta(days=window_days)

    valid: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []

    for event in events_raw:
        if not isinstance(event, dict):
            dropped.append({"event_id": "?", "reason": "malformed_event_item"})
            continue

        event_id = event.get("event_id", "?")

        if not event.get("source_url"):
            dropped.append({"event_id": event_id, "reason": "missing_source_url"})
            continue
        if event.get("expected_impact") not in VALID_EXPECTED_IMPACTS:
            dropped.append({"event_id": event_id, "reason": "missing_expected_impact"})
            continue

        event_time = event.get("event_time")
        try:
            dt = datetime.fromisoformat(event_time) if event_time else None
        except (TypeError, ValueError):
            dt = None
        if dt is None or dt.tzinfo is None:
            dropped.append({"event_id": event_id, "reason": "unparsable_event_time"})
            continue

        # Normalize to the ET calendar date before comparing against the
        # window/as-of bounds -- the same ET used for the 16:00 close
        # cutoff in compute_effective_date(), one source of truth. Using
        # the input's own raw offset (dt.date()) instead would judge the
        # same market moment differently depending on how the curator
        # happened to express the timestamp (e.g. a late-UTC timestamp
        # that's actually ET-evening the day before would be wrongly
        # excluded; a late-Pacific timestamp that's actually ET-early-next-
        # day would be wrongly admitted -- news-side lookahead).
        event_date = dt.astimezone(ET).date()
        if not (window_start <= event_date <= as_of_dt):
            dropped.append({"event_id": event_id, "reason": "outside_window"})
            continue

        if event.get("source_tier") not in VALID_SOURCE_TIERS:
            event = {**event, "source_tier_invalid": True}
        valid.append(event)

    return valid, dropped


# --- Per-event price computation glue ----------------------------------------


def build_event_record(
    event: dict[str, Any], series: list[tuple[str, float]], direction: str
) -> dict[str, Any]:
    """Combine reaction_math primitives into one evidence record for a
    single event. `usable=False` (+ `reason`) when any required piece
    (effective date, both return horizons, daily_stdev) is unavailable --
    the caller drops such events with the given reason rather than feeding
    partial data into the verdict."""
    event_id = event.get("event_id", "?")
    trading_dates = [d for d, _ in series]

    try:
        effective_date = compute_effective_date(event["event_time"], trading_dates)
    except (ValueError, KeyError) as exc:
        return {"event_id": event_id, "usable": False, "reason": f"effective_date_error: {exc}"}

    if effective_date is None:
        return {"event_id": event_id, "usable": False, "reason": "no_trading_day_on_or_after_event"}

    returns = compute_returns(series, effective_date)
    if returns["return_1d"] is None or returns["return_3d"] is None:
        return {"event_id": event_id, "usable": False, "reason": "insufficient_price_window"}

    daily_stdev = compute_daily_stdev(series, effective_date)
    if daily_stdev is None:
        return {"event_id": event_id, "usable": False, "reason": "insufficient_stdev_history"}

    zscore_1d = compute_zscore_1d(returns["return_1d"], daily_stdev)
    zscore_3d = compute_zscore_3d(returns["return_3d"], daily_stdev)
    adjusted_z3 = direction_adjusted_zscore(zscore_3d, direction)
    reaction = classify_reaction(adjusted_z3) if adjusted_z3 is not None else None

    return {
        "event_id": event_id,
        "usable": True,
        "reason": None,
        "effective_date": effective_date,
        "effective_date_index": find_date_index(series, effective_date),
        "return_1d": returns["return_1d"],
        "return_3d": returns["return_3d"],
        "daily_stdev": daily_stdev,
        "zscore_1d": zscore_1d,
        "zscore_3d": zscore_3d,
        "zscore_3d_adjusted": adjusted_z3,
        "reaction": reaction,
    }


# --- Report assembly -----------------------------------------------------


def build_run_context(
    price_symbol: str | None,
    price_source: str | None,
    proxy_used: bool,
    inverted: bool,
    window_days: int,
    min_events: int,
    z_threshold: float,
    drift_z: float,
    as_of: str,
    detector_json: str | None,
    detector_age_days: int | None,
    price_attempts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "price_symbol": price_symbol,
        "price_source": price_source,
        "proxy_used": proxy_used,
        "inverted": inverted,
        "window_days": window_days,
        "min_events": min_events,
        "z_threshold": z_threshold,
        "drift_z": drift_z,
        "thresholds_doc": "references/news-failure-patterns.md#verdict-thresholds",
        "as_of": as_of,
        "detector_json": detector_json,
        "detector_age_days": detector_age_days,
        "price_attempts": price_attempts or [],
    }


def generate_json_report(output: dict[str, Any], output_path: str) -> None:
    Path(output_path).write_text(
        json.dumps(documented(output), indent=2, sort_keys=False), encoding="utf-8"
    )


def _fmt(value: Any, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _price_attempts_lines(run_context: dict[str, Any]) -> list[str]:
    attempts = run_context.get("price_attempts") or []
    if not attempts:
        return []
    parts = [f"`{a.get('price_symbol')}` {a.get('status')}" for a in attempts]
    return [f"Price attempts: {'; '.join(parts)}"]


def generate_markdown_report(output: dict[str, Any], output_path: str) -> None:
    run_context = output.get("run_context", {})
    aggregate = output.get("aggregate", {})
    evidence = output.get("evidence", [])
    dropped = output.get("dropped_events", [])
    clusters = output.get("clusters", [])

    lines = [
        "# News Reaction Failure Report",
        "",
        f"Symbol: {output.get('symbol')}",
        f"Direction: `{output.get('direction')}`  (expected: {output.get('expected_direction')})",
        f"As-of date: {run_context.get('as_of')}",
        f"Price source: `{run_context.get('price_symbol')}` "
        f"({run_context.get('price_source')}, proxy_used={run_context.get('proxy_used')})",
        *_price_attempts_lines(run_context),
        "",
        "## Verdict",
        "",
        f"**{output.get('verdict')}** (confidence: {output.get('confidence')})",
        f"Actual reaction: **{output.get('actual_reaction')}**",
        f"Relevant events used: {output.get('relevant_events_used')}",
        "",
        "## Aggregate Statistics",
        "",
        f"- mean_z3: {_fmt(aggregate.get('mean_z3'))}",
        f"- drift_stat: {_fmt(aggregate.get('drift_stat'))}",
        f"- responded_ratio: {_fmt(aggregate.get('responded_ratio'))}",
        "",
        "## Evidence",
        "",
    ]
    if evidence:
        lines += [
            "| Event | Date | Impact | Return 1d/3d | z1d/z3d | Reaction | Source |",
            "|---|---|---|---|---|---|---|",
        ]
        for e in evidence:
            tier_label = e.get("source_tier") or "source"
            if e.get("source_tier_invalid"):
                tier_label = f"{tier_label}*"
            lines.append(
                f"| {e.get('event')} | {e.get('effective_date')} | {e.get('expected_impact')} | "
                f"{_fmt(e.get('return_1d'))}% / {_fmt(e.get('return_3d'))}% | "
                f"{_fmt(e.get('zscore_1d'))} / {_fmt(e.get('zscore_3d'))} | "
                f"{e.get('reaction')} | [{tier_label}]({e.get('source_url')}) |"
            )
        if any(e.get("source_tier_invalid") for e in evidence):
            lines.append("")
            lines.append(
                "\\* source_tier not in {primary, official, wire, portal} -- flagged, "
                "not excluded (tier doesn't affect the verdict math)."
            )
    else:
        lines.append("None.")

    clustered = [c for c in clusters if len(c.get("cluster_members", [])) > 1]
    if clustered:
        lines += [
            "",
            "## Clustered Events",
            "",
            "Overlapping-window events collapsed into one cluster for the verdict "
            "(independence guard). Each cluster's own z3 -- the earliest member's "
            "window z3, not an average -- is what drives drift_stat; other members "
            "are shown for transparency only.",
            "",
            "| Cluster Date | Cluster z3 (used) | Members (event_id: z3) |",
            "|---|---|---|",
        ]
        for c in clustered:
            members_str = ", ".join(
                f"{m['event_id']}: {_fmt(m.get('zscore_3d_adjusted'))}"
                for m in c.get("cluster_members", [])
            )
            lines.append(
                f"| {c.get('effective_date')} | {_fmt(c.get('zscore_3d_adjusted'))} | {members_str} |"
            )

    lines += ["", "## Dropped Events", ""]
    if dropped:
        lines += ["| Event ID | Reason |", "|---|---|"]
        for d in dropped:
            lines.append(f"| {d.get('event_id')} | {d.get('reason')} |")
    else:
        lines.append("None.")

    if run_context.get("proxy_used"):
        lines += [
            "",
            "## Proxy Data Caveat",
            "",
            f"Price data for this analysis used an ETF proxy (`{run_context.get('price_symbol')}`) "
            "because the underlying futures symbol returned no usable price data (see price attempts). ETF "
            "proxies carry tracking error, expense drag, and roll-timing differences versus the "
            "actual futures contract -- treat the reaction-direction read as approximate.",
        ]

    lines += [
        "",
        "## Methodology",
        "",
        "Verdict is a drift-significance test on direction-adjusted 3-day z-scores of "
        "relevant (expected_impact-matching) events, clustered to guard independence. "
        "See `references/news-failure-patterns.md` for the full methodology and "
        "`references/price-source-map.md` for the price-source fallback chain used. "
        "This is a crowding-confirmation screen only -- not a standalone trade signal.",
        "",
    ]

    Path(output_path).write_text("\n".join(lines), encoding="utf-8")


# --- CLI -----------------------------------------------------------------


def _iso_date_arg(value: str) -> str:
    """argparse type for --as-of. The price cutoff compares dates as strings, so
    "2026-1-5" would let later prices through."""
    if not _canonical_iso_date(value):
        raise argparse.ArgumentTypeError(f"must be zero-padded YYYY-MM-DD, got {value!r}")
    return value


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Judge whether a market failed to react to news favorable to the "
        "crowded side (Jason Shapiro contrarian process, step 2)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--symbol", required=True, help="COT symbol, e.g. ES, GC, B6")
    parser.add_argument("--price-symbol", help="Override the price-source map (skips the chain)")
    parser.add_argument("--direction", choices=["CROWDED_LONG", "CROWDED_SHORT"])
    parser.add_argument("--detector-json", help="cot-contrarian-detector JSON report path")
    parser.add_argument("--max-detector-age-days", type=int, default=MAX_DETECTOR_AGE_DAYS_DEFAULT)
    parser.add_argument("--events-json", help="Curated events JSON (required for a verdict)")
    parser.add_argument("--window-days", type=int, default=WINDOW_DAYS_DEFAULT)
    parser.add_argument("--min-events", type=int, default=MIN_EVENTS_DEFAULT)
    parser.add_argument("--z-threshold", type=float, default=Z_THRESHOLD_DEFAULT)
    parser.add_argument("--drift-z", type=float, default=DRIFT_Z_DEFAULT)
    parser.add_argument(
        "--as-of",
        type=_iso_date_arg,
        default=date.today().strftime("%Y-%m-%d"),
        help="Information cutoff, zero-padded YYYY-MM-DD (default: today)",
    )
    parser.add_argument("--output-dir", default="reports/")
    parser.add_argument("--format", choices=["json", "md", "both"], default="both")
    parser.add_argument(
        "--api-key", help="FMP API key (overrides FMP_API_KEY environment variable)"
    )
    parser.add_argument("--sleep-seconds", type=float, default=0.25)
    return parser.parse_args()


def _insufficient_evidence_output(
    symbol: str,
    direction: str | None,
    reason: str,
    args: argparse.Namespace,
    run_context: dict,
    dropped_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    expected_direction = expected_direction_for(direction) if direction else None
    return {
        "schema_version": SCHEMA_VERSION,
        "skill": SKILL_NAME,
        "symbol": symbol,
        "direction": direction,
        "expected_direction": expected_direction,
        "actual_reaction": "NO_DATA",
        "verdict": "INSUFFICIENT_EVIDENCE",
        "confidence": "MEDIUM",
        "relevant_events_used": 0,
        "aggregate": {"mean_z3": None, "drift_stat": None, "responded_ratio": None},
        "evidence": [],
        "clusters": [],
        "dropped_events": dropped_events if dropped_events is not None else [],
        "verdict_reason": reason,
        "run_context": run_context,
    }


@capture
def main() -> None:
    args = parse_arguments()
    print("=" * 72)
    print("News Reaction Failure Analyzer")
    print("=" * 72)

    symbol = args.symbol.upper()
    os.makedirs(args.output_dir, exist_ok=True)
    json_path = os.path.join(args.output_dir, f"nrf_{symbol}_{args.as_of}.json")
    md_path = os.path.join(args.output_dir, f"nrf_{symbol}_{args.as_of}.md")

    def emit(output: dict[str, Any]) -> None:
        if args.format in ("json", "both"):
            generate_json_report(output, json_path)
        if args.format in ("md", "both"):
            generate_markdown_report(output, md_path)
        print(f"Verdict: {output['verdict']} (confidence: {output['confidence']})")
        if args.format in ("json", "both"):
            print(f"  JSON Report: {json_path}")
        if args.format in ("md", "both"):
            print(f"  Markdown Report: {md_path}")

    # --- Resolve direction ---------------------------------------------
    direction = args.direction
    detector_age_days = None
    if direction is None and args.detector_json:
        detector_data, error, load_reason = load_json_file(args.detector_json)
        if error:
            print(f"WARN: {error}", file=sys.stderr)
            run_context = build_run_context(
                None,
                None,
                False,
                False,
                args.window_days,
                args.min_events,
                args.z_threshold,
                args.drift_z,
                args.as_of,
                args.detector_json,
                None,
            )
            reason = (
                "detector_json_unreadable"
                if load_reason == "unreadable"
                else "detector_json_parse_error"
            )
            emit(_insufficient_evidence_output(symbol, None, reason, args, run_context))
            sys.exit(0)
        direction, reason, ctx = resolve_direction_from_detector(
            detector_data, symbol, args.as_of, args.max_detector_age_days
        )
        detector_age_days = ctx.get("detector_age_days")
        if direction is None:
            run_context = build_run_context(
                None,
                None,
                False,
                False,
                args.window_days,
                args.min_events,
                args.z_threshold,
                args.drift_z,
                args.as_of,
                args.detector_json,
                detector_age_days,
            )
            emit(_insufficient_evidence_output(symbol, None, reason, args, run_context))
            sys.exit(0)

    if direction is None:
        run_context = build_run_context(
            None,
            None,
            False,
            False,
            args.window_days,
            args.min_events,
            args.z_threshold,
            args.drift_z,
            args.as_of,
            args.detector_json,
            None,
        )
        emit(
            _insufficient_evidence_output(symbol, None, "no_direction_provided", args, run_context)
        )
        sys.exit(0)

    # --- Events JSON (required for a verdict) ---------------------------
    if not args.events_json:
        run_context = build_run_context(
            None,
            None,
            False,
            False,
            args.window_days,
            args.min_events,
            args.z_threshold,
            args.drift_z,
            args.as_of,
            args.detector_json,
            detector_age_days,
        )
        emit(
            _insufficient_evidence_output(
                symbol, direction, "no_events_provided", args, run_context
            )
        )
        sys.exit(0)

    events_data, error, load_reason = load_json_file(args.events_json)
    if error:
        print(f"WARN: {error}", file=sys.stderr)
        run_context = build_run_context(
            None,
            None,
            False,
            False,
            args.window_days,
            args.min_events,
            args.z_threshold,
            args.drift_z,
            args.as_of,
            args.detector_json,
            detector_age_days,
        )
        reason = (
            "events_json_unreadable" if load_reason == "unreadable" else "events_json_parse_error"
        )
        emit(_insufficient_evidence_output(symbol, direction, reason, args, run_context))
        sys.exit(0)
    # events_data is untrusted, parsed JSON: valid JSON but the wrong shape
    # (top-level list/string/null, or "events" not a list at all) must
    # never crash -- degrade to malformed_events_json, exactly like every
    # other fail-closed path here. Per-item shape problems (an item in a
    # valid list not being a dict) are handled inside validate_events()
    # instead, as individual dropped_events entries.
    if not isinstance(events_data, dict) or not isinstance(events_data.get("events"), list):
        run_context = build_run_context(
            None,
            None,
            False,
            False,
            args.window_days,
            args.min_events,
            args.z_threshold,
            args.drift_z,
            args.as_of,
            args.detector_json,
            detector_age_days,
        )
        emit(
            _insufficient_evidence_output(
                symbol, direction, "malformed_events_json", args, run_context
            )
        )
        sys.exit(0)
    events_raw = events_data["events"]
    valid_events, dropped_events = validate_events(events_raw, args.as_of, args.window_days)

    # --- Price data (fallback chain) ------------------------------------
    api_key = get_api_key(args.api_key)
    if not api_key:
        print("Error: FMP API key is required. Set FMP_API_KEY or use --api-key.", file=sys.stderr)
        sys.exit(1)

    if args.price_symbol:
        chain = [(args.price_symbol, "explicit_override", False)]
    else:
        chain = PRICE_SOURCE_CHAINS.get(symbol)
        if not chain:
            run_context = build_run_context(
                None,
                None,
                False,
                False,
                args.window_days,
                args.min_events,
                args.z_threshold,
                args.drift_z,
                args.as_of,
                args.detector_json,
                detector_age_days,
            )
            emit(
                _insufficient_evidence_output(
                    symbol,
                    direction,
                    "no_price_source",
                    args,
                    run_context,
                    dropped_events,
                )
            )
            sys.exit(0)

    client = PriceClient(api_key=api_key, sleep_seconds=args.sleep_seconds)
    try:
        as_of_date = datetime.strptime(args.as_of, "%Y-%m-%d").date()
        from_date = (as_of_date - timedelta(days=PRICE_FETCH_LOOKBACK_DAYS)).strftime("%Y-%m-%d")
        to_date = (as_of_date + timedelta(days=PRICE_FETCH_LOOKAHEAD_DAYS)).strftime("%Y-%m-%d")
        price_result = fetch_price_series(client, chain, from_date, to_date, as_of=args.as_of)
    finally:
        client.close()

    run_context = build_run_context(
        price_result["price_symbol"],
        price_result.get("source_kind"),
        price_result["proxy_used"],
        price_result["inverted"],
        args.window_days,
        args.min_events,
        args.z_threshold,
        args.drift_z,
        args.as_of,
        args.detector_json,
        detector_age_days,
        price_attempts=[
            {"symbol": symbol, **attempt} for attempt in price_result.get("attempts", [])
        ],
    )

    if price_result["error"]:
        emit(
            _insufficient_evidence_output(
                symbol,
                direction,
                "no_price_source",
                args,
                run_context,
                dropped_events,
            )
        )
        sys.exit(0)

    # --- Build evidence, filter relevant, cluster + verdict --------------
    expected_direction = expected_direction_for(direction)
    all_evidence = []
    usable_relevant = []
    for event in valid_events:
        record = build_event_record(event, price_result["series"], direction)
        is_relevant = event.get("expected_impact") == expected_direction
        if not record["usable"]:
            dropped_events.append(
                {"event_id": event.get("event_id", "?"), "reason": record["reason"]}
            )
            continue
        all_evidence.append({**event, **record, "is_relevant": is_relevant})
        if is_relevant:
            usable_relevant.append(record | {"event_id": event.get("event_id", "?")})

    if not all_evidence and not usable_relevant:
        emit(
            _insufficient_evidence_output(
                symbol,
                direction,
                "no_usable_events",
                args,
                run_context,
                dropped_events,
            )
        )
        sys.exit(0)

    result = synthesize_result(
        usable_relevant, direction, args.min_events, args.drift_z, args.z_threshold
    )

    evidence_out = [
        {
            "event_id": e.get("event_id"),
            "event": e.get("event"),
            "source_url": e.get("source_url"),
            "event_time": e.get("event_time"),
            "expected_impact": e.get("expected_impact"),
            "source_tier": e.get("source_tier"),
            "source_tier_invalid": e.get("source_tier_invalid", False),
            "effective_date": e.get("effective_date"),
            "return_1d": round(e["return_1d"] * 100, 2) if e.get("return_1d") is not None else None,
            "return_3d": round(e["return_3d"] * 100, 2) if e.get("return_3d") is not None else None,
            "zscore_1d": round(e["zscore_1d"], 2) if e.get("zscore_1d") is not None else None,
            "zscore_3d": round(e["zscore_3d"], 2) if e.get("zscore_3d") is not None else None,
            "reaction": e.get("reaction"),
            "is_relevant": e.get("is_relevant"),
        }
        for e in all_evidence
    ]

    # Cluster transparency: member events (including each one's own,
    # never-averaged z3) are always shown, even though only the earliest
    # member's z3 drives drift_stat (see reaction_math.cluster_events()).
    clusters_out = [
        {
            "effective_date": c["effective_date"],
            "zscore_3d_adjusted": round(c["zscore_3d_adjusted"], 2),
            "cluster_members": [
                {"event_id": m["event_id"], "zscore_3d_adjusted": round(m["zscore_3d_adjusted"], 2)}
                for m in c["cluster_members"]
            ],
        }
        for c in result["clusters"]
    ]

    output = {
        "schema_version": SCHEMA_VERSION,
        "skill": SKILL_NAME,
        "symbol": symbol,
        "direction": direction,
        "expected_direction": expected_direction,
        "actual_reaction": result["actual_reaction"],
        "verdict": result["verdict"],
        "confidence": result["confidence"],
        "relevant_events_used": result["n"],
        "aggregate": {
            "mean_z3": round(result["mean_z3"], 2) if result["mean_z3"] is not None else None,
            "drift_stat": round(result["drift_stat"], 2)
            if result["drift_stat"] is not None
            else None,
            "responded_ratio": result["responded_ratio"],
        },
        "evidence": evidence_out,
        "clusters": clusters_out,
        "dropped_events": dropped_events,
        "verdict_reason": result.get("verdict_reason"),
        "run_context": run_context,
    }
    emit(output)


if __name__ == "__main__":
    main()
