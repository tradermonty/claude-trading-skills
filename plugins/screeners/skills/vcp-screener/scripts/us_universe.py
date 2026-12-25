"""US-listed universe for --universe-us, built from the FMP company screener.

Common stocks on NYSE, NASDAQ and AMEX, including ADRs of non-US companies, excluding
ETFs and funds, actively trading, price above $10 and daily volume above 200,000
shares. The screener's own filters do the work; select_us_universe re-applies them
defensively so a provider change cannot widen the universe silently.
"""

from __future__ import annotations

import math

from coverage_client import unidentified_row

US_SCREENER_URL = "https://financialmodelingprep.com/stable/company-screener"
US_EXCHANGES = ("NASDAQ", "NYSE", "AMEX")
MIN_PRICE = 10.0
MIN_VOLUME = 200_000
US_SCREENER_PARAMS = {
    "exchange": ",".join(US_EXCHANGES),
    "isEtf": "false",
    "isFund": "false",
    "isActivelyTrading": "true",
    "priceMoreThan": "10",
    "volumeMoreThan": "200000",
    "limit": "10000",
}


def fetch_us_universe(client) -> list[dict] | None:
    """Raw company-screener rows, or None when the endpoint fails or returns a non-list."""
    data = client._rate_limited_get(US_SCREENER_URL, dict(US_SCREENER_PARAMS))
    return data if isinstance(data, list) else None


def _number(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if math.isfinite(x) else None


def select_us_universe(rows: list) -> list[dict]:
    """Constituent-style dicts (symbol, name, sector) for rows that meet the universe rules."""
    out, seen = [], set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        symbol = row["symbol"].strip().upper() if _has_text(row.get("symbol")) else ""
        exchange = row.get("exchangeShortName") or row.get("exchange")
        price, volume = _number(row.get("price")), _number(row.get("volume"))
        if (
            not symbol
            or symbol in seen
            or exchange not in US_EXCHANGES
            or row.get("isEtf") is True
            or row.get("isFund") is True
            or row.get("isActivelyTrading") is False
            or price is None
            or price <= MIN_PRICE
            or volume is None
            or volume <= MIN_VOLUME
        ):
            continue
        seen.add(symbol)
        out.append(
            {
                "symbol": symbol,
                "name": row.get("companyName") or symbol,
                "sector": row.get("sector") or "Unknown",
            }
        )
    return out


def _has_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def unusable_us_rows(rows: list) -> list[str]:
    """Names of rows that may belong to the universe but cannot be judged.

    A row that fails a rule on a readable field (exchange, ETF, fund, inactive, price or
    volume floor) is outside the universe and is not listed, whatever its other fields hold.
    """
    selected = {c["symbol"] for c in select_us_universe(rows)}
    names = []
    for number, row in enumerate(rows or [], 1):
        if not isinstance(row, dict):
            names.append(unidentified_row(number))
            continue
        exchange = row.get("exchangeShortName") or row.get("exchange")
        price, volume = _number(row.get("price")), _number(row.get("volume"))
        if (
            (_has_text(exchange) and exchange not in US_EXCHANGES)
            or row.get("isEtf") is True
            or row.get("isFund") is True
            or row.get("isActivelyTrading") is False
            or (price is not None and price <= MIN_PRICE)
            or (volume is not None and volume <= MIN_VOLUME)
        ):
            continue
        if not _has_text(row.get("symbol")):
            names.append(unidentified_row(number))
        elif row["symbol"].strip().upper() not in selected:
            names.append(row["symbol"].strip().upper())
    return list(dict.fromkeys(names))


def explain_empty_universe(rows) -> str:
    """Reason code for a --universe-us run whose selected universe is empty.

    Value-based, like pead-screener's marketCap check: a field counts as present only if
    at least one row carries a usable value for it, so a renamed or nulled column is told
    apart from rows that were legitimately rejected by the universe rules.
    """
    if rows is None:
        return "universe_fetch_failed"
    if not rows:
        return "universe_empty"
    dict_rows = [r for r in rows if isinstance(r, dict)]
    checks = (
        ("symbol", lambda r: _has_text(r.get("symbol"))),
        (
            "exchange",
            lambda r: _has_text(r.get("exchangeShortName")) or _has_text(r.get("exchange")),
        ),
        ("price", lambda r: _number(r.get("price")) is not None),
        ("volume", lambda r: _number(r.get("volume")) is not None),
    )
    for field, usable in checks:
        if not any(usable(r) for r in dict_rows):
            return f"universe_missing_required_field:{field}"
    return "universe_all_filtered"
