"""Recorded FMP aftermarket quote through the standalone consumer boundary."""

import copy
import json
from pathlib import Path
from unittest.mock import Mock

import pytest
from fmp_client import FMPClient

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures/aftermarket_quote.json"


@pytest.mark.parametrize("as_list", [True, False])
def test_recorded_aftermarket_quote_normalizes_prices_and_caches(as_list):
    row = json.loads(FIXTURE_PATH.read_text())[0]
    client = FMPClient(api_key="fixture-only")
    client._rate_limited_get = Mock(return_value=[copy.deepcopy(row)] if as_list else row)
    quote = client.get_aftermarket_quote("AAPL")
    assert quote == {
        "price": None,
        "bid": row["bidPrice"],
        "ask": row["askPrice"],
        "volume": row["volume"],
        "timestamp": row["timestamp"],
        "high": None,
        "low": None,
        "source": "fmp_aftermarket_quote",
    }
    assert client.get_aftermarket_quote("AAPL") == quote
    client._rate_limited_get.assert_called_once_with(
        "https://financialmodelingprep.com/stable/aftermarket-quote",
        params={"symbol": "AAPL"},
        quiet=True,
    )


@pytest.mark.parametrize("bid,ask", [(1.0, 2.0), (0, 0)])
def test_canonical_aftermarket_prices_take_precedence_over_aliases(bid, ask):
    client = FMPClient(api_key="fixture-only")
    client._rate_limited_get = Mock(
        return_value=[{"bidPrice": bid, "askPrice": ask, "bid": 9, "ask": 10}]
    )
    quote = client.get_aftermarket_quote("AAPL")
    assert (quote["bid"], quote["ask"]) == (bid, ask)


def test_legacy_aftermarket_prices_remain_supported():
    client = FMPClient(api_key="fixture-only")
    client._rate_limited_get = Mock(return_value=[{"bid": 1.0, "ask": 2.0, "price": 1.5}])
    quote = client.get_aftermarket_quote("AAPL")
    assert (quote["bid"], quote["ask"], quote["price"]) == (1.0, 2.0, 1.5)
