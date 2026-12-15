"""Optional on-demand FMP EOD import. Never log URLs or API keys."""

import json
import os
import re
import sys
import time
from datetime import date
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import pandas as pd

ENDPOINT = "https://financialmodelingprep.com/stable/historical-price-eod/dividend-adjusted"


class SymbolDataError(RuntimeError):
    """Unusable data for one symbol; the scan excludes it and continues."""


def _is_session_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _price(value, symbol):
    # Reject booleans, strings and out-of-range numbers before pandas coerces them.
    if type(value) not in (int, float) or not 0 < value < 1e9:
        raise SymbolDataError(f"{symbol}: nonnumeric or out-of-range FMP price")
    return float(value)


def pull(symbol, begin, end, key):
    params = urlencode({"symbol": symbol, "from": str(begin), "to": str(end), "apikey": key})
    for attempt in range(3):
        try:
            with urlopen(ENDPOINT + "?" + params, timeout=35) as response:
                rows = json.load(response)
            if not isinstance(rows, list):
                raise SymbolDataError(
                    f"{symbol}: no FMP price list. Check symbol and account access."
                )
            records = []
            for r in rows:
                if not isinstance(r, dict) or r.get("symbol", symbol) != symbol:
                    raise SymbolDataError(f"{symbol}: malformed FMP record or wrong symbol")
                day = r.get("date")
                if not _is_session_date(day):
                    raise SymbolDataError(f"{symbol}: malformed FMP session date")
                if not str(begin) <= day <= str(end):
                    raise SymbolDataError(f"{symbol}: FMP returned a session outside the request")
                records.append(
                    dict(
                        symbol=symbol,
                        date=day,
                        open=_price(r["adjOpen"], symbol),
                        high=_price(r["adjHigh"], symbol),
                        low=_price(r["adjLow"], symbol),
                        close=_price(r["adjClose"], symbol),
                        # Volume is optional; drop values pandas cannot hold.
                        volume=v
                        if type(v := r.get("volume")) in (int, float) and abs(v) < 1e15
                        else None,
                    )
                )
            return records
        except HTTPError as e:
            if e.code == 404:  # unknown or delisted symbol: exclude only this name
                raise SymbolDataError(f"{symbol}: FMP HTTP 404") from None
            if e.code != 429 and e.code < 500:
                raise RuntimeError(f"{symbol}: FMP HTTP {e.code}") from None
        except (OSError, HTTPException, ValueError):  # URLError, resets, timeouts
            pass
        except (KeyError, TypeError):
            raise SymbolDataError(f"{symbol}: expected adjusted FMP OHLC data") from None
        if attempt < 2:
            time.sleep(2 ** (attempt + 1))
    raise RuntimeError(f"{symbol}: FMP unavailable after three attempts")


def fetch(universe, start_year, end):
    key = os.environ.get("FMP_API_KEY")
    if not key:
        raise ValueError("Provide FMP_API_KEY in the environment, or use --prices.")
    records = []
    for symbol in universe:
        rows = []
        try:
            for y in range(start_year, end.year + 1, 5):
                rows += pull(symbol, date(y, 1, 1), min(date(y + 4, 12, 31), end), key)
                time.sleep(0.25)
        except SymbolDataError as e:
            print(f"WARNING: {e}; excluded", file=sys.stderr)
            continue
        records.extend(rows)
    if not records:
        raise ValueError("No prices returned by FMP")
    return pd.DataFrame.from_records(records)
