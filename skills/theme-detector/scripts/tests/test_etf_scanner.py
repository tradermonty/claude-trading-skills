"""Unit tests for ETFScanner FMP API migration.

Tests FMP backend, symbol normalization, caching, batching,
per-symbol retry, symbol-level fallback, and backend stats.
"""

from datetime import date
from json import JSONDecodeError
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import requests
from etf_scanner import ETFScanner, _frame_on_or_before


def test_dataframe_ceiling_handles_timezone_naive_aware_and_invalid_indexes():
    frame = pd.DataFrame(
        {"Close": [1.0, 2.0, 3.0, 4.0]},
        index=[
            "2026-04-06",
            pd.Timestamp("2026-04-06 23:30", tz="America/New_York"),
            "2026-04-07",
            "not-a-date",
        ],
    )

    filtered = _frame_on_or_before(frame, date(2026, 4, 6))

    assert filtered["Close"].tolist() == [1.0, 2.0]


def test_dataframe_ceiling_rejects_nat_numeric_and_all_future_rows():
    frame = pd.DataFrame(
        {"Close": [1.0, 2.0, 3.0]},
        index=[pd.NaT, 0, "2026-04-07"],
    )

    assert _frame_on_or_before(frame, date(2026, 4, 6)).empty


@patch("etf_scanner.yf")
def test_yfinance_batch_filters_provider_overfetch_before_metrics(mock_yf):
    scanner = ETFScanner(as_of_date=date(2026, 4, 6))
    mock_yf.download.return_value = pd.DataFrame(
        {
            "Close": list(range(1, 18)) + [1_000.0],
            "High": list(range(1, 18)) + [1_001.0],
            "Low": list(range(1, 18)) + [999.0],
        },
        index=pd.date_range("2026-03-21", periods=18, freq="D"),
    )
    mock_yf.Ticker.return_value.info = {}

    [result] = scanner._batch_stock_metrics_yfinance(["AAPL"])

    assert result["dist_from_52w_high"] == 0.0


@patch("etf_scanner.yf")
def test_yfinance_cache_filters_before_storing(mock_yf):
    scanner = ETFScanner(as_of_date=date(2026, 4, 6))
    mock_yf.download.return_value = pd.DataFrame(
        {"Close": [100.0, 999.0]},
        index=pd.to_datetime(["2026-04-06", "2026-04-07"]),
    )

    data = scanner._get_cached("AAPL")

    assert data is not None
    assert data["Close"].tolist() == [100.0]
    assert scanner._cache["AAPL_6mo_2026-04-06"].equals(data)


# ---------------------------------------------------------------------------
# TestCalculateRSI
# ---------------------------------------------------------------------------
class TestCalculateRSI:
    """Tests for the static _calculate_rsi method."""

    def test_known_sequence_rsi(self):
        """RSI of a known oscillating sequence returns a value in (0, 100)."""
        # 20 data points with alternating gains and losses
        prices = pd.Series(
            [
                44.0,
                44.34,
                44.09,
                44.15,
                43.61,
                44.33,
                44.83,
                45.10,
                45.42,
                45.84,
                46.08,
                45.89,
                46.03,
                45.61,
                46.28,
                46.28,
                46.00,
                46.03,
                46.41,
                46.22,
            ]
        )
        rsi = ETFScanner._calculate_rsi(prices, period=14)
        assert rsi is not None
        assert 0 < rsi < 100

    def test_insufficient_data_returns_none(self):
        """Fewer than period+1 data points returns None."""
        prices = pd.Series([10.0, 11.0, 12.0])
        assert ETFScanner._calculate_rsi(prices, period=14) is None

    def test_all_gains_returns_100(self):
        """Monotonically increasing prices produce RSI = 100."""
        prices = pd.Series([float(i) for i in range(1, 20)])
        rsi = ETFScanner._calculate_rsi(prices, period=14)
        assert rsi == 100.0

    def test_nan_close_returns_none(self):
        """A NaN close makes the window unusable instead of fabricating an RSI."""
        prices = pd.Series([float(i) for i in range(1, 20)])
        prices.iloc[5] = float("nan")
        assert ETFScanner._calculate_rsi(prices, period=14) is None

    def test_nan_close_at_window_edges_returns_none(self):
        """The guard covers the first and last bar, not only interior gaps."""
        for position in (0, -1):
            prices = pd.Series([float(i) for i in range(1, 20)])
            prices.iloc[position] = float("nan")
            assert ETFScanner._calculate_rsi(prices, period=14) is None

    def test_all_nan_series_returns_none(self):
        """A wholly unusable series must not fall through to a 100.0 RSI."""
        prices = pd.Series([float("nan")] * 20)
        assert ETFScanner._calculate_rsi(prices, period=14) is None

    def test_nan_close_in_flat_series_returns_none(self):
        """A missing bar in a flat series is unusable, not a 100.0 overbought read."""
        prices = pd.Series([50.0] * 20)
        prices.iloc[5] = float("nan")
        assert ETFScanner._calculate_rsi(prices, period=14) is None

    def test_infinite_close_returns_none(self):
        """A non-finite close is unusable, matching the other RSI copies' guard."""
        for bad in (float("inf"), float("-inf")):
            prices = pd.Series([float(i) for i in range(1, 20)])
            prices.iloc[5] = bad
            assert ETFScanner._calculate_rsi(prices, period=14) is None

    def test_non_numeric_close_returns_none(self):
        """A non-numeric close cannot be read as a price, so it fails closed."""
        prices = pd.Series([float(i) for i in range(1, 20)], dtype=object)
        prices.iloc[5] = object()
        assert ETFScanner._calculate_rsi(prices, period=14) is None


# ---------------------------------------------------------------------------
# TestCalculate52wDistances
# ---------------------------------------------------------------------------
class TestCalculate52wDistances:
    """Tests for the static _calculate_52w_distances method."""

    def test_at_52w_high_returns_zero(self):
        """When current price equals 52w high, dist_from_52w_high is 0."""
        close = pd.Series([90.0, 95.0, 100.0])
        high = pd.Series([92.0, 97.0, 100.0])
        low = pd.Series([88.0, 93.0, 98.0])
        result = ETFScanner._calculate_52w_distances(close, high, low)
        assert result["dist_from_52w_high"] == 0.0

    def test_at_52w_low_returns_zero(self):
        """When current price equals 52w low, dist_from_52w_low is 0."""
        close = pd.Series([100.0, 95.0, 88.0])
        high = pd.Series([102.0, 97.0, 90.0])
        low = pd.Series([98.0, 93.0, 88.0])
        result = ETFScanner._calculate_52w_distances(close, high, low)
        assert result["dist_from_52w_low"] == 0.0

    def test_midpoint_values(self):
        """Midpoint values produce non-zero distances for both."""
        close = pd.Series([50.0, 100.0, 75.0])
        high = pd.Series([52.0, 102.0, 77.0])
        low = pd.Series([48.0, 98.0, 73.0])
        result = ETFScanner._calculate_52w_distances(close, high, low)
        assert result["dist_from_52w_high"] is not None
        assert result["dist_from_52w_low"] is not None
        assert result["dist_from_52w_high"] > 0
        assert result["dist_from_52w_low"] > 0


# ---------------------------------------------------------------------------
# TestNormalizeSymbol
# ---------------------------------------------------------------------------
class TestNormalizeSymbol:
    """Tests for symbol normalization (dash to dot)."""

    def test_dash_to_dot(self):
        assert ETFScanner._normalize_symbol_for_fmp("BRK-B") == "BRK.B"

    def test_normal_symbol_unchanged(self):
        assert ETFScanner._normalize_symbol_for_fmp("AAPL") == "AAPL"

    def test_already_dot_unchanged(self):
        assert ETFScanner._normalize_symbol_for_fmp("BRK.B") == "BRK.B"


# ---------------------------------------------------------------------------
# TestFMPEndpointFallback
# ---------------------------------------------------------------------------
class TestFMPEndpointFallback:
    """Tests for _fmp_request stable -> v3 fallback."""

    def _make_scanner(self):
        return ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

    @patch("requests.Session")
    def test_stable_success_uses_stable_url_format(self, mock_requests):
        """Stable endpoint uses ?symbol= query param format."""
        scanner = self._make_scanner()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [{"symbol": "AAPL", "pe": 30}]
        mock_requests.return_value.get.return_value = mock_resp

        result = scanner._fmp_request("quote", "AAPL,MSFT")
        assert result is not None

        # Verify stable URL was called (base URL without symbols in path)
        called_url = mock_requests.return_value.get.call_args[0][0]
        assert "stable/quote" in called_url
        assert "AAPL,MSFT" not in called_url  # symbols in params, not path
        called_params = mock_requests.return_value.get.call_args[1]["params"]
        assert called_params["symbol"] == "AAPL,MSFT"

    @patch("requests.Session")
    def test_stable_failure_has_no_legacy_http(self, mock_requests):
        scanner = self._make_scanner()
        mock_requests.return_value.get.return_value = MagicMock(status_code=500, text="denied")
        assert scanner._fmp_request("quote", "AAPL") is None
        assert mock_requests.return_value.get.call_count == 1
        assert "/stable/quote" in mock_requests.return_value.get.call_args.args[0]

    @patch("requests.Session")
    def test_both_fail_returns_none(self, mock_requests):
        """When both stable and v3 fail, returns None."""
        scanner = self._make_scanner()
        fail_resp = MagicMock()
        fail_resp.status_code = 500
        mock_requests.return_value.get.return_value = fail_resp

        result = scanner._fmp_request("quote", "AAPL")
        assert result is None
        assert scanner.backend_stats()["fmp_failures"] == 1


# ---------------------------------------------------------------------------
# TestFMPQuoteFetch
# ---------------------------------------------------------------------------
class TestFMPQuoteFetch:
    """Tests for _fetch_fmp_quotes."""

    def _make_scanner(self):
        return ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

    @patch("requests.Session")
    def test_batch_returns_mapped_dict(self, mock_requests):
        """Quote fetch returns {symbol: quote_dict} mapping."""
        scanner = self._make_scanner()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [
            {"symbol": "AAPL", "pe": 30, "price": 150},
            {"symbol": "MSFT", "pe": 35, "price": 400},
        ]
        mock_requests.return_value.get.return_value = mock_resp

        result = scanner._fetch_fmp_quotes(["AAPL", "MSFT"])
        assert "AAPL" in result
        assert "MSFT" in result
        assert result["AAPL"]["pe"] == 30

    @patch("requests.Session")
    def test_splits_large_batch_by_quote_batch_size(self, mock_requests):
        """Symbols exceeding FMP_QUOTE_BATCH_SIZE are split into batches."""
        scanner = self._make_scanner()
        scanner.FMP_QUOTE_BATCH_SIZE = 3  # small batch for testing

        symbols = ["A", "B", "C", "D", "E"]
        # Return non-empty data so stable succeeds (no v3 fallback)
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [{"symbol": "X"}]
        mock_requests.return_value.get.return_value = mock_resp

        scanner._fetch_fmp_quotes(symbols)
        # 5 symbols / batch_size 3 = 2 batches, stable succeeds = 2 API calls
        assert mock_requests.return_value.get.call_count == 2

    @patch("requests.Session")
    def test_cache_uses_normalized_key(self, mock_requests):
        """BRK-B is cached as BRK.B (normalized)."""
        scanner = self._make_scanner()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [
            {"symbol": "BRK.B", "pe": 10, "price": 400},
        ]
        mock_requests.return_value.get.return_value = mock_resp

        result = scanner._fetch_fmp_quotes(["BRK-B"])
        # Cached under normalized key
        assert "BRK.B" in scanner._fmp_quote_cache
        # But result maps back to original symbol
        assert "BRK-B" in result

    @patch("requests.Session")
    def test_cache_hit_prevents_duplicate_call(self, mock_requests):
        """Second call for same symbol uses cache, no API call."""
        scanner = self._make_scanner()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [
            {"symbol": "AAPL", "pe": 30},
        ]
        mock_requests.return_value.get.return_value = mock_resp

        scanner._fetch_fmp_quotes(["AAPL"])
        call_count_1 = mock_requests.return_value.get.call_count

        scanner._fetch_fmp_quotes(["AAPL"])
        call_count_2 = mock_requests.return_value.get.call_count

        # No additional API call for cached symbol
        assert call_count_2 == call_count_1

    @patch("requests.Session")
    def test_api_error_returns_empty(self, mock_requests):
        """API error returns empty dict."""
        scanner = self._make_scanner()
        mock_requests.return_value.get.side_effect = requests.ConnectionError("Connection error")

        result = scanner._fetch_fmp_quotes(["AAPL"])
        assert result == {}

    @patch("requests.Session")
    def test_original_symbol_retry_normalizes_cache_key(self, mock_requests):
        """When retry returns BRK-B, it is cached under normalized BRK.B."""
        scanner = self._make_scanner()

        # Batch call with normalized BRK.B: stable fails, v3 fails
        fail_resp = MagicMock()
        fail_resp.status_code = 500
        # Retry with original BRK-B: stable returns data with BRK-B symbol
        retry_resp = MagicMock()
        retry_resp.status_code = 200
        retry_resp.json.return_value = [{"symbol": "BRK-B", "pe": 10}]
        mock_requests.return_value.get.side_effect = [fail_resp, retry_resp]

        result = scanner._fetch_fmp_quotes(["BRK-B"])
        # Cache key is normalized to BRK.B despite API returning BRK-B
        assert "BRK.B" in scanner._fmp_quote_cache
        # Result maps back to original symbol
        assert "BRK-B" in result
        assert result["BRK-B"]["pe"] == 10


# ---------------------------------------------------------------------------
# TestFMPHistoricalFetch
# ---------------------------------------------------------------------------
class TestFMPHistoricalFetch:
    """Tests for _fetch_fmp_historical."""

    def _make_scanner(self):
        return ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

    def test_as_of_filters_future_and_malformed_rows_fail_closed(self, monkeypatch):
        scanner = ETFScanner(
            fmp_api_key="test_key",
            rate_limit_sec=0,
            as_of_date=date(2026, 2, 13),
        )
        rows = [
            {"date": "2026-02-14", "close": 151},
            {"date": "not-a-date", "close": 999},
            {"close": 998},
            {"date": "2026-02-13", "close": 150},
        ]
        monkeypatch.setattr(
            scanner,
            "_fmp_request",
            lambda *_args, **_kwargs: {"symbol": "AAPL", "historical": rows},
        )

        result = scanner._fetch_fmp_historical(["AAPL"], timeseries=20)

        assert result == {"AAPL": [{"date": "2026-02-13", "close": 150}]}

    @patch("requests.Session")
    def test_multi_symbol_parses_historicalStockList(self, mock_requests):
        """Multi-symbol response uses historicalStockList format."""
        scanner = self._make_scanner()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "historicalStockList": [
                {
                    "symbol": "AAPL",
                    "historical": [
                        {"date": "2026-02-14", "close": 150},
                        {"date": "2026-02-13", "close": 148},
                    ],
                },
                {
                    "symbol": "MSFT",
                    "historical": [
                        {"date": "2026-02-14", "close": 400},
                    ],
                },
            ]
        }
        mock_requests.return_value.get.return_value = mock_resp

        result = scanner._fetch_fmp_historical(["AAPL", "MSFT"], timeseries=20)
        assert "AAPL" in result
        assert "MSFT" in result
        assert len(result["AAPL"]) == 2

    @patch("requests.Session")
    def test_single_symbol_parses_historical(self, mock_requests):
        """Single-symbol response uses {symbol, historical} format."""
        scanner = self._make_scanner()
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "symbol": "AAPL",
            "historical": [
                {"date": "2026-02-14", "close": 150},
            ],
        }
        mock_requests.return_value.get.return_value = mock_resp

        result = scanner._fetch_fmp_historical(["AAPL"], timeseries=20)
        assert "AAPL" in result

    @patch("requests.Session")
    def test_batches_in_groups_of_5(self, mock_requests):
        """Historical fetch batches symbols in groups of FMP_HIST_BATCH_SIZE."""
        scanner = self._make_scanner()
        scanner.FMP_HIST_BATCH_SIZE = 2  # small batch for testing

        # Each batch returns empty but valid response
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"historicalStockList": []}
        mock_requests.return_value.get.return_value = mock_resp

        scanner._fetch_fmp_historical(["A", "B", "C", "D", "E"], timeseries=20)
        # 5 symbols / batch_size 2 = 3 batch calls
        # No per-symbol retry since all symbols missing -> 5 more calls
        # But with empty data, all symbols are missing -> retry each
        assert mock_requests.return_value.get.call_count == 3 + 5

    @patch("requests.Session")
    def test_batch_incomplete_retries_missing_per_symbol(self, mock_requests):
        """Missing symbols from batch get retried individually."""
        scanner = self._make_scanner()

        # First batch call returns only AAPL (MSFT missing)
        batch_resp = MagicMock()
        batch_resp.status_code = 200
        batch_resp.json.return_value = {
            "historicalStockList": [
                {"symbol": "AAPL", "historical": [{"close": 150}]},
            ]
        }
        # Per-symbol retry for MSFT succeeds
        retry_resp = MagicMock()
        retry_resp.status_code = 200
        retry_resp.json.return_value = {
            "symbol": "MSFT",
            "historical": [{"close": 400}],
        }
        mock_requests.return_value.get.side_effect = [batch_resp, retry_resp]

        result = scanner._fetch_fmp_historical(["AAPL", "MSFT"], timeseries=20)
        assert "AAPL" in result
        assert "MSFT" in result

    @patch("requests.Session")
    def test_api_error_returns_empty(self, mock_requests):
        """Total failure returns empty dict."""
        scanner = self._make_scanner()
        mock_requests.return_value.get.side_effect = requests.Timeout("Timeout")

        result = scanner._fetch_fmp_historical(["AAPL"], timeseries=20)
        assert result == {}

    @patch("requests.Session")
    def test_original_symbol_retry_normalizes_result_key(self, mock_requests):
        """When retry returns BRK-B, result key is normalized to BRK.B."""
        scanner = self._make_scanner()

        # Batch with normalized BRK.B: stable+v3 both fail
        fail_resp = MagicMock()
        fail_resp.status_code = 500
        # Per-symbol retry with normalized BRK.B: fails
        # Per-symbol retry with original BRK-B: returns data
        retry_resp = MagicMock()
        retry_resp.status_code = 200
        retry_resp.json.return_value = {
            "symbol": "BRK-B",
            "historical": [{"close": 400}],
        }
        mock_requests.return_value.get.side_effect = [
            fail_resp,  # normalized batch
            fail_resp,  # normalized per-symbol retry
            retry_resp,  # original symbol succeeds
        ]

        result = scanner._fetch_fmp_historical(["BRK-B"], timeseries=20)
        # Result maps to original symbol despite API returning BRK-B
        assert "BRK-B" in result
        assert result["BRK-B"][0]["close"] == 400


# ---------------------------------------------------------------------------
# TestBatchStockMetricsFMP
# ---------------------------------------------------------------------------
class TestBatchStockMetricsFMP:
    """Tests for FMP-based batch_stock_metrics internal path."""

    def _make_scanner(self):
        return ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

    @patch("requests.Session")
    def test_pe_from_quote(self, mock_requests):
        """PE ratio is extracted from FMP quote data."""
        scanner = self._make_scanner()

        # Quote response
        quote_resp = MagicMock()
        quote_resp.status_code = 200
        quote_resp.json.return_value = [
            {"symbol": "AAPL", "pe": 30.5, "price": 150, "yearHigh": 180, "yearLow": 120},
        ]
        # Historical response for RSI
        hist_resp = MagicMock()
        hist_resp.status_code = 200
        hist_resp.json.return_value = {
            "historicalStockList": [
                {"symbol": "AAPL", "historical": [{"close": 150 - i * 0.5} for i in range(20)]},
            ]
        }
        mock_requests.return_value.get.side_effect = [quote_resp, hist_resp]

        results = scanner._batch_stock_metrics_fmp(["AAPL"])
        assert len(results) == 1
        assert results[0]["pe_ratio"] == 30.5

    @patch("requests.Session")
    def test_52w_distances_from_quote(self, mock_requests):
        """52-week distances come from yearHigh/yearLow in quote."""
        scanner = self._make_scanner()

        quote_resp = MagicMock()
        quote_resp.status_code = 200
        quote_resp.json.return_value = [
            {"symbol": "AAPL", "pe": 30, "price": 150, "yearHigh": 200, "yearLow": 100},
        ]
        hist_resp = MagicMock()
        hist_resp.status_code = 200
        hist_resp.json.return_value = {"historicalStockList": []}
        mock_requests.return_value.get.side_effect = [quote_resp] + [hist_resp] * 20

        results = scanner._batch_stock_metrics_fmp(["AAPL"])
        assert results[0]["dist_from_52w_high"] == round((200 - 150) / 200, 4)
        assert results[0]["dist_from_52w_low"] == round((150 - 100) / 150, 4)

    @patch("requests.Session")
    def test_rsi_from_historical_close(self, mock_requests):
        """RSI is calculated from historical close prices."""
        scanner = self._make_scanner()

        quote_resp = MagicMock()
        quote_resp.status_code = 200
        quote_resp.json.return_value = [
            {"symbol": "AAPL", "pe": 30, "price": 150, "yearHigh": 180, "yearLow": 120},
        ]
        # FMP returns newest-first; code reverses to oldest-first for RSI.
        # Decreasing close here -> reversed = increasing -> RSI=100
        hist_resp = MagicMock()
        hist_resp.status_code = 200
        hist_resp.json.return_value = {
            "historicalStockList": [
                {"symbol": "AAPL", "historical": [{"close": float(150 - i)} for i in range(20)]},
            ]
        }
        mock_requests.return_value.get.side_effect = [quote_resp, hist_resp]

        results = scanner._batch_stock_metrics_fmp(["AAPL"])
        # After reversal: monotonic increase -> RSI = 100
        assert results[0]["rsi_14"] is not None
        assert results[0]["rsi_14"] == 100.0

    @patch("requests.Session")
    def test_missing_fields_return_none(self, mock_requests):
        """Missing quote fields produce None for those metrics."""
        scanner = self._make_scanner()

        quote_resp = MagicMock()
        quote_resp.status_code = 200
        quote_resp.json.return_value = [
            {"symbol": "AAPL"},  # No pe, price, yearHigh, yearLow
        ]
        hist_resp = MagicMock()
        hist_resp.status_code = 200
        hist_resp.json.return_value = {"historicalStockList": []}
        mock_requests.return_value.get.side_effect = [quote_resp] + [hist_resp] * 20

        results = scanner._batch_stock_metrics_fmp(["AAPL"])
        assert results[0]["pe_ratio"] is None
        assert results[0]["dist_from_52w_high"] is None
        assert results[0]["rsi_14"] is None

    def test_empty_symbols_returns_empty(self):
        """Empty input returns empty list."""
        scanner = self._make_scanner()
        results = scanner.batch_stock_metrics([])
        assert results == []


# ---------------------------------------------------------------------------
# TestETFVolumeRatioFMP
# ---------------------------------------------------------------------------
class TestETFVolumeRatioFMP:
    """Tests for FMP-based ETF volume ratio calculation."""

    def _make_scanner(self):
        return ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

    @patch("requests.Session")
    def test_20d_60d_from_historical(self, mock_requests):
        """Volume ratio is calculated from 20d/60d averages."""
        scanner = self._make_scanner()

        # 60 days of volume data
        hist_data = [
            {
                "date": f"2026-02-{14 - i:02d}" if i < 14 else f"2026-01-{31 - (i - 14):02d}",
                "volume": 1_000_000 + i * 10_000,
            }
            for i in range(60)
        ]
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "historicalStockList": [
                {"symbol": "XLK", "historical": hist_data},
            ]
        }
        mock_requests.return_value.get.return_value = mock_resp

        result = scanner._batch_etf_volume_ratios_fmp(["XLK"])
        assert "XLK" in result
        assert result["XLK"]["vol_20d"] is not None
        assert result["XLK"]["vol_60d"] is not None
        assert result["XLK"]["vol_ratio"] is not None

    @patch("requests.Session")
    def test_insufficient_data_returns_none(self, mock_requests):
        """Fewer than 20 data points returns None values."""
        scanner = self._make_scanner()

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "historicalStockList": [
                {
                    "symbol": "XLK",
                    "historical": [
                        {"date": "2026-02-14", "volume": 1000000},
                    ],
                },
            ]
        }
        mock_requests.return_value.get.return_value = mock_resp

        result = scanner._batch_etf_volume_ratios_fmp(["XLK"])
        assert result["XLK"]["vol_20d"] is None


# ---------------------------------------------------------------------------
# TestBatchETFVolumeRatios
# ---------------------------------------------------------------------------
class TestBatchETFVolumeRatios:
    """Tests for the public batch_etf_volume_ratios method."""

    @patch("requests.Session")
    def test_batch_returns_all_etfs(self, mock_requests):
        """Batch fetches volume ratios for multiple ETFs."""
        scanner = ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

        hist_data = [{"volume": 1_000_000} for _ in range(60)]
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "historicalStockList": [
                {"symbol": "XLK", "historical": hist_data},
                {"symbol": "SMH", "historical": hist_data},
            ]
        }
        mock_requests.return_value.get.return_value = mock_resp

        result = scanner.batch_etf_volume_ratios(["XLK", "SMH"])
        assert "XLK" in result
        assert "SMH" in result


# ---------------------------------------------------------------------------
# TestSymbolLevelFallback
# ---------------------------------------------------------------------------
class TestSymbolLevelFallback:
    """Tests for symbol-level FMP -> yfinance fallback."""

    @patch("requests.Session")
    @patch("etf_scanner.yf")
    def test_partial_fmp_success_fills_missing_from_yfinance(self, mock_yf, mock_requests):
        """Partial FMP success -> missing symbols fall back to yfinance."""
        scanner = ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

        # FMP: only AAPL succeeds
        quote_resp = MagicMock()
        quote_resp.status_code = 200
        quote_resp.json.return_value = [
            {"symbol": "AAPL", "pe": 30, "price": 150, "yearHigh": 180, "yearLow": 120},
        ]

        # Symbols are fetched one per request (no comma-batching on /stable),
        # so route by symbol/endpoint rather than a fixed call sequence: AAPL
        # succeeds via FMP, MSFT fails (→ yfinance fallback).
        def fake_get(url, params=None, headers=None, timeout=None):
            p = params or {}
            # symbol is in params for /stable, in the path for the v3 fallback
            symbol = p.get("symbol") or url.rstrip("/").rsplit("/", 1)[-1]
            resp = MagicMock()
            if "AAPL" in symbol:
                resp.status_code = 200
                if "quote" in url:
                    resp.json.return_value = [
                        {"symbol": "AAPL", "pe": 30, "price": 150, "yearHigh": 180, "yearLow": 120}
                    ]
                else:  # /stable historical returns a flat OHLCV list
                    resp.json.return_value = [
                        {"symbol": "AAPL", "close": float(150 - i)} for i in range(20)
                    ]
            else:  # MSFT → FMP fails on both stable and v3
                resp.status_code = 500
            return resp

        mock_requests.return_value.get.side_effect = fake_get

        # yfinance fallback: download for MSFT
        mock_df = pd.DataFrame(
            {
                "Close": np.linspace(300, 400, 20),
                "High": np.linspace(305, 405, 20),
                "Low": np.linspace(295, 395, 20),
                "Volume": [1_000_000] * 20,
            }
        )
        mock_yf.download.return_value = mock_df
        mock_ticker = MagicMock()
        mock_ticker.info = {"trailingPE": 35.0}
        mock_yf.Ticker.return_value = mock_ticker

        results = scanner.batch_stock_metrics(["AAPL", "MSFT"])
        assert len(results) == 2
        # AAPL from FMP
        aapl = [r for r in results if r["symbol"] == "AAPL"][0]
        assert aapl["pe_ratio"] == 30
        # MSFT from yfinance fallback
        msft = [r for r in results if r["symbol"] == "MSFT"][0]
        assert msft["pe_ratio"] == 35.0
        # Stats show fallback occurred
        assert scanner.backend_stats()["yf_fallbacks"] >= 1

    @patch("requests.Session")
    def test_all_fmp_success_no_yfinance_calls(self, mock_requests):
        """When FMP succeeds for all symbols, yfinance is not called."""
        scanner = ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

        quote_resp = MagicMock()
        quote_resp.status_code = 200
        quote_resp.json.return_value = [
            {"symbol": "AAPL", "pe": 30, "price": 150, "yearHigh": 180, "yearLow": 120},
        ]
        hist_resp = MagicMock()
        hist_resp.status_code = 200
        hist_resp.json.return_value = {
            "historicalStockList": [
                {"symbol": "AAPL", "historical": [{"close": float(150 - i)} for i in range(20)]},
            ]
        }
        mock_requests.return_value.get.side_effect = [quote_resp, hist_resp]

        with patch("etf_scanner.yf") as mock_yf:
            scanner.batch_stock_metrics(["AAPL"])
            mock_yf.download.assert_not_called()

        assert scanner.backend_stats()["yf_calls"] == 0

    @patch("etf_scanner.HAS_REQUESTS", False)
    @patch("etf_scanner.yf")
    def test_all_fmp_fail_falls_back_entirely(self, mock_yf):
        """Without requests library, falls back entirely to yfinance."""
        scanner = ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

        mock_df = pd.DataFrame(
            {
                "Close": np.linspace(100, 150, 20),
                "High": np.linspace(105, 155, 20),
                "Low": np.linspace(95, 145, 20),
                "Volume": [1_000_000] * 20,
            }
        )
        mock_yf.download.return_value = mock_df
        mock_ticker = MagicMock()
        mock_ticker.info = {"trailingPE": 25.0}
        mock_yf.Ticker.return_value = mock_ticker

        results = scanner.batch_stock_metrics(["AAPL"])
        assert len(results) == 1
        assert scanner.backend_stats()["yf_calls"] == 1


# ---------------------------------------------------------------------------
# TestBackendStats
# ---------------------------------------------------------------------------
class TestBackendStats:
    """Tests for backend_stats() tracking."""

    def test_initial_stats_all_zero(self):
        scanner = ETFScanner(fmp_api_key="test_key")
        stats = scanner.backend_stats()
        assert stats["fmp_calls"] == 0
        assert stats["fmp_failures"] == 0
        assert stats["yf_calls"] == 0
        assert stats["yf_fallbacks"] == 0

    @patch("requests.Session")
    def test_stats_after_fmp_success(self, mock_requests):
        """FMP calls are counted after successful requests."""
        scanner = ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [
            {"symbol": "AAPL", "pe": 30, "price": 150, "yearHigh": 180, "yearLow": 120},
        ]
        mock_requests.return_value.get.return_value = mock_resp

        scanner._fmp_request("quote", "AAPL")
        stats = scanner.backend_stats()
        assert stats["fmp_calls"] == 1
        assert stats["fmp_failures"] == 0

    @patch("requests.Session")
    @patch("etf_scanner.yf")
    def test_stats_after_yfinance_fallback(self, mock_yf, mock_requests):
        """yf_calls and yf_fallbacks are counted after fallback."""
        scanner = ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

        # FMP fails for everything
        fail_resp = MagicMock()
        fail_resp.status_code = 500
        mock_requests.return_value.get.return_value = fail_resp

        # yfinance works
        mock_df = pd.DataFrame(
            {
                "Close": np.linspace(100, 150, 20),
                "High": np.linspace(105, 155, 20),
                "Low": np.linspace(95, 145, 20),
                "Volume": [1_000_000] * 20,
            }
        )
        mock_yf.download.return_value = mock_df
        mock_ticker = MagicMock()
        mock_ticker.info = {"trailingPE": 25.0}
        mock_yf.Ticker.return_value = mock_ticker

        scanner.batch_stock_metrics(["AAPL"])
        stats = scanner.backend_stats()
        assert stats["yf_calls"] == 1
        assert stats["yf_fallbacks"] == 1  # FMP attempted but failed entirely
        assert stats["fmp_failures"] > 0

    @patch("requests.Session")
    @patch("etf_scanner.yf")
    def test_yf_calls_and_yf_fallbacks_increment(self, mock_yf, mock_requests):
        """yf_fallbacks increments when partial FMP data triggers fallback."""
        scanner = ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)

        # FMP: AAPL succeeds, MSFT missing
        quote_resp = MagicMock()
        quote_resp.status_code = 200
        quote_resp.json.return_value = [
            {"symbol": "AAPL", "pe": 30, "price": 150, "yearHigh": 180, "yearLow": 120},
        ]
        hist_resp = MagicMock()
        hist_resp.status_code = 200
        hist_resp.json.return_value = {
            "historicalStockList": [
                {"symbol": "AAPL", "historical": [{"close": float(150 - i)} for i in range(20)]},
            ]
        }
        mock_requests.return_value.get.side_effect = [
            quote_resp,
            hist_resp,
            # Per-symbol retry for MSFT fails
            MagicMock(status_code=500),
            MagicMock(status_code=500),
        ] + [MagicMock(status_code=503)] * 20

        mock_df = pd.DataFrame(
            {
                "Close": np.linspace(300, 400, 20),
                "High": np.linspace(305, 405, 20),
                "Low": np.linspace(295, 395, 20),
                "Volume": [1_000_000] * 20,
            }
        )
        mock_yf.download.return_value = mock_df
        mock_ticker = MagicMock()
        mock_ticker.info = {"trailingPE": 35.0}
        mock_yf.Ticker.return_value = mock_ticker

        scanner.batch_stock_metrics(["AAPL", "MSFT"])
        stats = scanner.backend_stats()
        assert stats["yf_fallbacks"] == 1
        assert stats["yf_calls"] == 1


@pytest.mark.parametrize("failure", [requests.Timeout("secret-url"), ValueError("secret-json")])
def test_fmp_expected_failure_warns_and_retains_fallback(monkeypatch, capsys, failure):

    scanner = ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)
    response = MagicMock(status_code=200)
    response.json.return_value = [{"symbol": "AAPL"}]
    get = MagicMock(side_effect=[failure, response])
    monkeypatch.setattr(requests.Session, "get", lambda self, *a, **kw: get(*a, **kw))
    assert scanner._fmp_request("quote", "AAPL") is None
    assert scanner.backend_stats()["fmp_failures"] == 1
    err = capsys.readouterr().err
    assert "degraded" in err.lower()
    assert "secret" not in err and "test_key" not in err


def test_fmp_programming_error_propagates(monkeypatch):

    monkeypatch.setattr(requests.Session, "get", MagicMock(side_effect=AssertionError))
    with pytest.raises(AssertionError):
        ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)._fmp_request("quote", "AAPL")


@pytest.mark.parametrize(
    "failure", [requests.ConnectionError("secret-pe"), requests.Timeout("secret-url")]
)
def test_pe_expected_failure_warns(monkeypatch, capsys, failure):
    import etf_scanner

    monkeypatch.setattr(etf_scanner.yf, "Ticker", MagicMock(side_effect=failure))
    assert ETFScanner(rate_limit_sec=0)._get_pe_ratio("FAKE") is None
    err = capsys.readouterr().err
    assert "degraded" in err.lower() and "secret" not in err


def test_pe_programming_error_propagates(monkeypatch):
    import etf_scanner

    monkeypatch.setattr(etf_scanner.yf, "Ticker", MagicMock(side_effect=AssertionError))
    with pytest.raises(AssertionError):
        ETFScanner(rate_limit_sec=0)._get_pe_ratio("FAKE")


@pytest.mark.parametrize("value", ["invalid", {}, []])
def test_invalid_pe_conversion_warns(monkeypatch, capsys, value):
    import etf_scanner

    monkeypatch.setattr(
        etf_scanner.yf, "Ticker", MagicMock(return_value=MagicMock(info={"trailingPE": value}))
    )
    assert ETFScanner(rate_limit_sec=0)._get_pe_ratio("FAKE") is None
    assert "Degraded" in capsys.readouterr().err


@pytest.mark.parametrize("family", ["curl", "yfinance", "json"])
def test_yfinance_provider_exception_families(monkeypatch, capsys, family):
    import etf_scanner
    from curl_cffi.requests.exceptions import RequestException
    from yfinance.exceptions import YFException

    failure = {
        "curl": RequestException("secret-transport"),
        "yfinance": YFException("secret-provider"),
        "json": JSONDecodeError("secret-response", "secret-body", 0),
    }[family]
    monkeypatch.setattr(etf_scanner.yf, "Ticker", MagicMock(side_effect=failure))
    assert ETFScanner(rate_limit_sec=0)._get_pe_ratio("FAKE") is None
    err = capsys.readouterr().err
    assert "Degraded" in err and "secret" not in err


def test_curl_cffi_absence_preserves_requests_fallback(monkeypatch, capsys):
    """Optional curl-cffi absence must not prevent offline/FMP use."""
    import builtins
    import importlib.util
    from pathlib import Path

    real_import = builtins.__import__

    def without_curl(name, *args, **kwargs):
        if name.startswith("curl_cffi"):
            raise ImportError("fictional absent optional transport")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_curl)
    spec = importlib.util.spec_from_file_location(
        "scanner_without_curl", Path(__file__).parents[1] / "etf_scanner.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.HAS_REQUESTS
    assert not any(error.__module__.startswith("curl_cffi") for error in module._YF_ERRORS)
    monkeypatch.setattr(module.yf, "Ticker", MagicMock(side_effect=requests.Timeout("private")))
    assert module.ETFScanner(rate_limit_sec=0)._get_pe_ratio("FAKE") is None
    assert "Degraded" in capsys.readouterr().err


@pytest.mark.parametrize("missing", ["yfinance", "yfinance.exceptions"])
def test_optional_yfinance_imports_preserve_fmp(monkeypatch, missing):
    import builtins
    import importlib.util
    from pathlib import Path

    original = builtins.__import__

    def without_optional(name, *args, **kwargs):
        if name == missing:
            raise ImportError("fictional optional absence")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_optional)
    spec = importlib.util.spec_from_file_location(
        "scanner_without_yf", Path(__file__).parents[1] / "etf_scanner.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.HAS_REQUESTS
    assert module.HAS_YFINANCE is (missing != "yfinance")
    response = MagicMock(status_code=200)
    response.json.return_value = [{"symbol": "FAKE"}]
    monkeypatch.setattr(requests.Session, "get", MagicMock(return_value=response))
    assert module.ETFScanner(fmp_api_key="test_key", rate_limit_sec=0)._fmp_request(
        "quote", "FAKE"
    ) == [{"symbol": "FAKE"}]


# Issue #1008: yf.download(single_symbol) returns (Price, Ticker) columns.
@pytest.mark.parametrize("multi", [False, True])
@pytest.mark.parametrize(
    "count,mean60,ratio", [(60, 400 / 3, 1.5), (30, 500 / 3, 1.2), (20, 200, 1)]
)
def test_issue1008_volume_layout_means_and_cache(monkeypatch, multi, count, mean60, ratio):
    import etf_scanner as mod

    frame = pd.DataFrame(
        {"Volume": [100] * (count - 20) + [200] * 20},
        index=pd.date_range("2026-01-01", periods=count),
    )
    if multi:
        frame.columns = pd.MultiIndex.from_product(
            [frame.columns, ["SPY"]], names=["Price", "Ticker"]
        )
    before = frame.copy(deep=True)
    scanner = ETFScanner()
    scanner._cache["SPY_6mo_live"] = frame
    monkeypatch.setattr(mod, "HAS_YFINANCE", True)
    result = scanner._get_etf_volume_ratio_yfinance("SPY")
    assert result["vol_20d"] == 200
    assert result["vol_60d"] == pytest.approx(mean60)
    assert result["vol_ratio"] == pytest.approx(ratio)
    pd.testing.assert_frame_equal(frame, before)
    pd.testing.assert_frame_equal(scanner._cache["SPY_6mo_live"], before)


@pytest.mark.parametrize("case", ["empty", "short", "missing", "zero", "multiple", "duplicate"])
def test_issue1008_unavailable_volume_remains_safe(monkeypatch, case):
    import etf_scanner as mod

    frame = pd.DataFrame(
        {"Volume": [0 if case == "zero" else 100] * (19 if case == "short" else 60)}
    )
    if case == "empty":
        frame = frame.iloc[:0]
    if case == "missing":
        frame = frame.rename(columns={"Volume": "Renamed"})
    if case in {"multiple", "duplicate"}:
        frame = pd.concat([frame, frame], axis=1)
        tickers = ["SPY", "XLK"] if case == "multiple" else ["SPY", "SPY"]
        frame.columns = pd.MultiIndex.from_tuples(
            [("Volume", t) for t in tickers], names=["Price", "Ticker"]
        )
    else:
        frame.columns = pd.MultiIndex.from_product(
            [frame.columns, ["SPY"]], names=["Price", "Ticker"]
        )
    scanner = ETFScanner()
    scanner._cache["SPY_6mo_live"] = frame
    monkeypatch.setattr(mod, "HAS_YFINANCE", True)
    result = scanner._get_etf_volume_ratio_yfinance("SPY")
    assert result["vol_ratio"] is None
    assert result["vol_20d"] == (0 if case == "zero" else None)
    assert result["vol_60d"] == (0 if case == "zero" else None)


@pytest.mark.parametrize("fmp_key", [None, "offline-fixture"])
def test_issue1008_public_fallback_preserves_asof(monkeypatch, fmp_key):
    import etf_scanner as mod

    frame = pd.DataFrame(
        {"Volume": [100] * 40 + [200] * 20 + [100_000]},
        index=pd.date_range("2026-01-01", periods=61),
    )
    frame.columns = pd.MultiIndex.from_product([frame.columns, ["SPY"]], names=["Price", "Ticker"])
    scanner = ETFScanner(fmp_api_key=fmp_key, as_of_date=date(2026, 3, 1))
    monkeypatch.setattr(mod, "HAS_YFINANCE", True)
    monkeypatch.setattr(mod, "HAS_REQUESTS", True)
    monkeypatch.setattr(mod.yf, "download", lambda *a, **kw: frame)
    monkeypatch.setattr(scanner, "_batch_etf_volume_ratios_fmp", lambda symbols: {})
    result = scanner.batch_etf_volume_ratios(["SPY"])["SPY"]
    assert result["vol_ratio"] == pytest.approx(1.5)
    assert result["vol_20d"] == 200
    stats = scanner.backend_stats()["etf"]
    assert stats["yf_calls"] == 1
    assert stats["yf_fallbacks"] == (1 if fmp_key else 0)
    assert len(scanner._cache["SPY_6mo_2026-03-01"]) == 60
    assert isinstance(scanner._cache["SPY_6mo_2026-03-01"].columns, pd.MultiIndex)
