"""VCP-only failure accounting without changing the generated FMP client."""

from __future__ import annotations

import math
from datetime import date

from fmp_client import FMPClient

# The longest RS return needs 252 sessions plus its initial close; the
# 200-session moving-average comparison also needs 22 earlier sessions.
MIN_SCREEN_HISTORY = 253

# Newest candidate and benchmark sessions further apart than this do not describe the
# same market. Seven calendar days cover long exchange closures and provider lag.
MAX_SESSION_GAP_DAYS = 7


class CoverageFMPClient(FMPClient):
    """Retain only reason codes, never provider bodies, keys or request URLs."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Header errors from requests can quote the key, so refuse it before any request.
        if not all("!" <= char <= "~" for char in self.api_key):
            raise ValueError(
                "FMP API key contains a space, control or non-ASCII character. "
                "Check FMP_API_KEY or --api-key."
            )
        self.coverage_failures = {}
        self._coverage_attempts = []

    def _rate_limited_get(self, url, params=None, quiet=False, **retry_state):
        """Check row shapes before the generated client reads symbols from them."""
        data = super()._rate_limited_get(url, params, quiet=quiet, **retry_state)
        if "/historical-price" in url:
            if data and not _history_shape_ok(data, _requested_symbol(url, params)):
                # The whole response is unusable: dropping one row would hide a session.
                self._last_error = "malformed price history response"
                self._last_failure_kind = "response_contract"
                return None
        elif "/quote" in url and isinstance(data, list):
            return [q for q in data if isinstance(q, dict) and isinstance(q.get("symbol"), str)]
        return data

    def _warn_fallback(self, base_url, is_last, reason):
        if reason:
            if "HTTP 402" in reason or (
                "HTTP 403" in reason and "legacy endpoint" in reason.lower()
            ):
                code = "plan_gated"
            elif any(text in reason for text in ("HTTP ", "request exception", "rate limit")):
                code = "provider_error"
            elif "no rows" in reason:
                code = "missing_data"
            else:
                code = "invalid_data"
            self._coverage_attempts.append(code)
        super()._warn_fallback(base_url, is_last, reason)

    def _request_with_fallback(self, endpoint_key, symbols_str, extra_params=None):
        self._coverage_attempts = []
        data = super()._request_with_fallback(endpoint_key, symbols_str, extra_params)
        codes = self._coverage_attempts
        default = "provider_error" if self._disabled_endpoints else "missing_data"
        reason = next(
            (c for c in ("plan_gated", "provider_error", "invalid_data") if c in codes), default
        )
        for symbol in symbols_str.split(","):
            key = (endpoint_key, symbol)
            if data:
                self.coverage_failures.pop(key, None)
            else:
                self.coverage_failures[key] = reason
        return data


def _bars_ok(rows):
    return isinstance(rows, list) and all(isinstance(row, dict) for row in rows)


def _requested_symbol(url, params):
    symbol = (params or {}).get("symbol")
    if isinstance(symbol, str) and symbol:
        return symbol
    return url.rstrip("/").split("/")[-1]


def _history_shape_ok(data, requested=None):
    """True for the three FMP history shapes when every row and symbol has a usable type.

    In a flat list a missing or null symbol means the requested symbol (the generated
    client's reading); a different symbol would silently drop a session, so it is not
    usable. Rows are never dropped here.
    """
    if isinstance(data, list):
        if not _bars_ok(data):
            return False
        norm = requested.replace("-", ".") if requested else None
        for row in data:
            symbol = row.get("symbol")
            if symbol is None or symbol == "":
                continue
            if not isinstance(symbol, str):
                return False
            if norm and symbol.replace("-", ".") != norm:
                return False
        return True
    if not isinstance(data, dict):
        return False
    if "historicalStockList" in data:
        entries = data["historicalStockList"]
        return _bars_ok(entries) and all(
            isinstance(entry.get("symbol"), str) and _bars_ok(entry.get("historical"))
            for entry in entries
        )
    if not isinstance(data.get("symbol", ""), str):
        return False
    return "historical" not in data or _bars_ok(data["historical"])


def unidentified_row(number):
    """Coverage name for a universe row without a symbol; never a requestable symbol."""
    return f"<unidentified row {number}>"


def failure_reason(client, endpoint, symbol, default="missing_data"):
    return getattr(client, "coverage_failures", {}).get((endpoint, symbol), default)


def _valid_number(value, *, positive=True):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        finite = math.isfinite(value)
    except OverflowError:  # an integer too large for a float
        return False
    return finite and (value > 0 if positive else value >= 0)


def usable_market_cap(value):
    """Market capitalization for the report, or None when the provider value is not one."""
    return value if _valid_number(value, positive=False) else None


def quote_problem(quote):
    """Distinguish incomplete quote evidence from a valid pre-filter rejection."""
    if not isinstance(quote, dict):
        return "missing_data"
    values = [quote.get(k) for k in ("price", "yearHigh", "yearLow")]
    volume = quote.get("avgVolume") or quote.get("volume")
    if any(value is None for value in values) or volume is None:
        return "missing_data"
    if not all(_valid_number(value) for value in values) or not _valid_number(
        volume, positive=False
    ):
        return "invalid_data"
    return None


def _session_date(value):
    """Parse a strict ISO YYYY-MM-DD session date; None when not canonical."""
    if not isinstance(value, str) or len(value) != 10:
        return None
    try:
        session = date.fromisoformat(value)
    except ValueError:
        return None
    # Python 3.11+ also parses ISO week dates such as 2026-W46-5.
    return session if session.isoformat() == value else None


def session_lag_days(rows, benchmark):
    """Days from the newest ``rows`` session to the newest benchmark session.

    Positive when ``rows`` is older. Both inputs must have passed ``history_problem``.
    """
    return (_session_date(benchmark[0]["date"]) - _session_date(rows[0]["date"])).days


def align_with_benchmark(rows, benchmark, *, min_rows):
    """Pair a ticker history with the benchmark bar of the same date, index by index.

    Both inputs are newest-first and have passed ``history_problem``. Ticker bars outside
    the benchmark's date range are dropped. Raises ValueError when the rest cannot be
    compared; the message contains only validated dates and counts.
    """
    newest = rows[0]["date"]
    benchmark = [bar for bar in benchmark if bar["date"] <= newest]
    if not benchmark:
        raise ValueError(f"no SPY session on or before {newest}")
    if -session_lag_days(rows, benchmark) > MAX_SESSION_GAP_DAYS:
        raise ValueError(f"SPY history ends {benchmark[0]['date']}, too long before {newest}")
    by_date = {bar["date"]: bar for bar in benchmark}
    first, last = benchmark[-1]["date"], benchmark[0]["date"]
    shared = [bar for bar in rows if first <= bar["date"] <= last]
    missing = [bar["date"] for bar in shared if bar["date"] not in by_date]
    if missing:
        raise ValueError(f"SPY history lacks {len(missing)} ticker session(s), first {missing[-1]}")
    if len(shared) < min_rows:
        raise ValueError(f"{len(shared)} sessions shared with SPY, {min_rows} needed")
    return shared, [by_date[bar["date"]] for bar in shared]


def history_problem(rows, *, benchmark=False, check_values=True, min_rows=MIN_SCREEN_HISTORY):
    """Require ``min_rows`` (default 253) distinct, newest-first dated sessions with finite observations.

    Failures return fixed codes only: missing_data, invalid_data, insufficient_history,
    duplicate_sessions, unordered_history. Row contents are never echoed.
    Screening defers values to each calculator's consumed window with check_values=False.
    Candidate histories pass a lower ``min_rows`` so recent listings can be evaluated by
    the young-stock rule; the benchmark keeps the full requirement.
    """
    if not rows:
        return "missing_data"
    if not isinstance(rows, list):
        return "invalid_data"
    if len(rows) < min_rows:
        return "insufficient_history"
    previous = None
    for row in rows:
        if not isinstance(row, dict):
            return "invalid_data"
        session = row.get("date")
        if session is None:
            return "missing_data"
        session = _session_date(session)
        if session is None:
            return "invalid_data"
        # Calculators index bar[0] as the newest bar, so require strictly newest-first
        # dates: an equal date is not a new session, a later one is out of order.
        if previous is not None:
            if session == previous:
                return "duplicate_sessions"
            if session > previous:
                return "unordered_history"
        previous = session
        if not check_values:
            continue
        prices = [row.get("close", row.get("adjClose"))]
        if not benchmark:
            prices += [row.get("high"), row.get("low")]
        if any(value is None for value in prices) or (not benchmark and row.get("volume") is None):
            return "missing_data"
        if not all(_valid_number(value) for value in prices):
            return "invalid_data"
        if not benchmark and not _valid_number(row["volume"], positive=False):
            return "invalid_data"
    return None
