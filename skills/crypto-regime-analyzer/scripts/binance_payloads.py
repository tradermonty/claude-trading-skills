"""Binance funding consumer boundaries, not a claim of live API compatibility."""

import math

from numeric_utils import MAX_ABS_FUNDING_RATE


class FundingPayloadError(ValueError):
    """Fixed diagnostics: do not include provider values or response bodies."""


def requested_perps(symbols):
    if not isinstance(symbols, list) or any(
        not isinstance(symbol, str) or not symbol.strip() for symbol in symbols
    ):
        raise FundingPayloadError("BINANCE_INVALID_COHORT")
    return {f"{symbol}USDT" for symbol in symbols}


def _rate(value, *, allow_string):
    types = (int, float, str) if allow_string else (int, float)
    if isinstance(value, bool) or not isinstance(value, types):
        raise FundingPayloadError("BINANCE_INVALID_RATE")
    try:
        number = float(value)
    except (ValueError, OverflowError):
        raise FundingPayloadError("BINANCE_INVALID_RATE") from None
    if not math.isfinite(number) or abs(number) > MAX_ABS_FUNDING_RATE:
        raise FundingPayloadError("BINANCE_INVALID_RATE")
    return number


def funding_from_response(payload, symbols):
    requested = requested_perps(symbols)
    if not isinstance(payload, list):
        raise FundingPayloadError("BINANCE_INVALID_RESPONSE")
    funding = {}
    for row in payload:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("symbol"), str)
            or not row["symbol"].strip()
            or row["symbol"] != row["symbol"].strip()
        ):
            raise FundingPayloadError("BINANCE_INVALID_ROW")
        symbol = row["symbol"]
        if symbol not in requested:
            continue  # Delivery/other instruments need not have a funding rate.
        if symbol in funding:
            raise FundingPayloadError("BINANCE_DUPLICATE_SYMBOL")
        funding[symbol] = _rate(row.get("lastFundingRate"), allow_string=True)
    return funding


def funding_from_cache(payload, symbols):
    requested = requested_perps(symbols)
    if not isinstance(payload, dict) or not set(payload).issubset(requested):
        raise FundingPayloadError("BINANCE_INVALID_CACHE")
    return {symbol: _rate(rate, allow_string=False) for symbol, rate in payload.items()}
