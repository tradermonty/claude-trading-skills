"""FMP acquisition tests. All transport is mocked; no network, no real credentials."""

import email.message
import io
import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo

import fetch_fmp_bars as fb
import pytest
import session_calendar as sc

FAKE_KEY = "unit-test-key-0000"  # pragma: allowlist secret


class FakeResponse:
    def __init__(self, payload):
        self._raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, limit=-1):
        return self._raw


class FakeOpener:
    """Pops scripted outcomes: a payload, or an exception instance to raise."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append((request.full_url, timeout))
        outcome = self.script.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return FakeResponse(outcome)


def http_error(code, retry_after=None):
    headers = email.message.Message()
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return HTTPError("https://example.invalid/x", code, "err", headers, io.BytesIO(b"secret body"))


def client_with(script, retries=2, max_requests=0):
    log = fb.FetchLog(max_requests)
    sleeps = []
    client = fb.FMPClient(FAKE_KEY, timeout=5, retries=retries, log=log, sleep=sleeps.append)
    opener = FakeOpener(script)
    return client, log, sleeps, opener


class TestTransport(unittest.TestCase):
    def test_rate_limit_is_retried_and_logged(self):
        client, log, sleeps, opener = client_with([http_error(429, retry_after=3), [{"a": 1}]])
        with patch.object(fb, "build_opener", return_value=opener):
            rows = client.get(fb.PRICE_ENDPOINT, {"symbol": "AAA"})
        self.assertEqual(rows, [{"a": 1}])
        summary = log.summary()
        self.assertEqual(
            (summary["requests"], summary["retries"], summary["rate_limited"]), (2, 1, 1)
        )
        self.assertEqual(summary["http_errors"], {"429": 1})
        self.assertEqual(sleeps, [3.0])
        self.assertTrue(all(timeout == 5 for _, timeout in opener.requests))

    def test_exhausted_retries_raise_a_sanitized_error(self):
        client, log, sleeps, opener = client_with([http_error(503)] * 3)
        with patch.object(fb, "build_opener", return_value=opener):
            with pytest.raises(fb.FetchError) as info:
                client.get(fb.PRICE_ENDPOINT, {"symbol": "AAA"})
        self.assertEqual(str(info.value), "provider_http_503")
        self.assertNotIn(FAKE_KEY, str(info.value))
        self.assertNotIn("secret body", str(info.value))
        self.assertEqual(len(sleeps), 2)

    def test_network_failure_is_retried_then_reported(self):
        client, log, sleeps, opener = client_with([URLError("boom " + FAKE_KEY)] * 3)
        with patch.object(fb, "build_opener", return_value=opener):
            with pytest.raises(fb.FetchError) as info:
                client.get(fb.PRICE_ENDPOINT, {})
        self.assertEqual(str(info.value), "provider_network_failure")
        self.assertEqual(log.summary()["retries"], 2)

    def test_non_retryable_status_fails_immediately(self):
        client, log, sleeps, opener = client_with([http_error(403)])
        with patch.object(fb, "build_opener", return_value=opener):
            with pytest.raises(fb.FetchError):
                client.get(fb.PRICE_ENDPOINT, {})
        self.assertEqual((log.summary()["retries"], sleeps), (0, []))

    def test_error_object_with_http_200_is_not_an_empty_universe(self):
        client, *_, opener = client_with([{"Error Message": "limit"}])
        with patch.object(fb, "build_opener", return_value=opener):
            with pytest.raises(fb.FetchError):
                client.get(fb.PRICE_ENDPOINT, {})

    def test_request_budget_stops_further_calls(self):
        client, log, sleeps, opener = client_with([[]], max_requests=1)
        with patch.object(fb, "build_opener", return_value=opener):
            client.get(fb.PRICE_ENDPOINT, {})
            with pytest.raises(fb.FetchError) as info:
                client.get(fb.PRICE_ENDPOINT, {})
        self.assertEqual(str(info.value), "request_budget_exhausted")

    def test_endpoint_allowlist_and_missing_key(self):
        client, *_ = client_with([])
        with pytest.raises(fb.FetchError):
            client.get("quote", {})
        with pytest.raises(fb.FetchError):
            fb.FMPClient("   ")


class TestBars(unittest.TestCase):
    def test_normalize_keeps_sessions_with_bad_prices_as_none(self):
        rows = [
            {"date": "2026-12-01", "open": 10, "high": 11, "close": 10.5},
            {"date": "2026-12-02", "open": 0, "high": 11, "close": "x"},
            {"date": "2025-01-01", "open": 1, "high": 1, "close": 1},
        ]
        bars = fb.normalize_bars(rows, "AAA", date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(bars, [["2026-12-01", 10.0, 11.0, 10.5], ["2026-12-02", None, 11.0, None]])

    def test_duplicates_and_symbol_mismatch_are_errors(self):
        row = {"date": "2026-12-01", "open": 1, "high": 1, "close": 1}
        with pytest.raises(fb.FetchError):
            fb.normalize_bars([row, row], "AAA", date(2026, 1, 1), date(2026, 12, 31))
        with pytest.raises(fb.FetchError):
            fb.normalize_bars(
                [{**row, "symbol": "BBB"}], "AAA", date(2026, 1, 1), date(2026, 12, 31)
            )

    def test_expected_last_session_uses_17_et_and_exchange_calendar(self):
        et = ZoneInfo("America/New_York")
        last = sc.expected_last_completed_session
        self.assertEqual(last(datetime(2026, 12, 8, 16, 59, tzinfo=et)), date(2026, 12, 7))
        self.assertEqual(last(datetime(2026, 12, 8, 17, 0, tzinfo=et)), date(2026, 12, 8))
        self.assertEqual(last(datetime(2026, 12, 12, 12, 0, tzinfo=et)), date(2026, 12, 11))  # Sat
        self.assertEqual(
            last(datetime(2026, 11, 26, 20, 0, tzinfo=et)), date(2026, 11, 25)
        )  # Thanksgiving


def make_history(symbol, end, count, scale=1.0):
    days = list(sc.sessions_between(end - timedelta(days=int(count * 1.7) + 30), end))[-count:]
    return [
        {
            "symbol": symbol,
            "date": d.isoformat(),
            "open": scale * (10 + (d.toordinal() - 739000) * 0.01),
            "high": scale * (10.5 + (d.toordinal() - 739000) * 0.01),
            "close": scale * (10.2 + (d.toordinal() - 739000) * 0.01),
        }
        for d in reversed(days)
    ]


class FakePrices:
    """Serves histories by symbol honouring from/to; counts calls."""

    def __init__(self, histories, failures=None):
        self.histories = histories
        self.failures = failures or {}
        self.calls = []

    def get(self, endpoint, params=None):
        params = params or {}
        self.calls.append((endpoint, dict(params)))
        if endpoint != fb.PRICE_ENDPOINT:
            return [{"symbol": s} for s in self.histories]
        symbol = params["symbol"]
        if symbol in self.failures:
            raise self.failures[symbol]
        low, high = params["from"], params["to"]
        return [r for r in self.histories[symbol] if low <= r["date"] <= high]


class TestCacheAndIncremental(unittest.TestCase):
    def test_full_then_hit_then_incremental_then_split_refetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            log = fb.FetchLog()
            start = date(2026, 1, 1)
            prices = FakePrices({"AAA": make_history("AAA", date(2026, 12, 4), 200)})
            first = fb.get_symbol_bars(prices, "AAA", start, date(2026, 12, 4), cache, log)
            self.assertEqual(len(prices.calls), 1)
            fb.get_symbol_bars(prices, "AAA", start, date(2026, 12, 4), cache, log)
            self.assertEqual(len(prices.calls), 1)  # served from cache
            prices.histories["AAA"] = make_history("AAA", date(2026, 12, 11), 205)
            grown = fb.get_symbol_bars(prices, "AAA", start, date(2026, 12, 11), cache, log)
            self.assertEqual(len(prices.calls), 2)
            self.assertGreater(len(grown), len(first))
            since = prices.calls[1][1]["from"]
            self.assertEqual(
                since, (date(2026, 12, 4) - timedelta(days=fb.OVERLAP_DAYS)).isoformat()
            )
            # A split re-adjusts history: the overlap check forces a full refetch.
            prices.histories["AAA"] = make_history("AAA", date(2026, 12, 14), 207, scale=0.5)
            fb.get_symbol_bars(prices, "AAA", start, date(2026, 12, 14), cache, log)
            summary = log.summary()
            self.assertEqual(summary["adjustment_refetches"], 1)
            self.assertEqual(summary["cache_hits"], 1)
            self.assertEqual(summary["incremental_fetches"], 2)

    def test_cache_files_never_contain_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            prices = FakePrices({"AAA": make_history("AAA", date(2026, 12, 4), 30)})
            fb.get_symbol_bars(
                prices, "AAA", date(2026, 1, 1), date(2026, 12, 4), Path(tmp), fb.FetchLog()
            )
            text = (Path(tmp) / "AAA.json").read_text()
            self.assertNotIn("apikey", text)

    def test_failures_are_counted_and_listed_not_dropped_silently(self):
        prices = FakePrices(
            {s: make_history(s, date(2026, 12, 4), 30) for s in ("AAA", "BBB", "CCC")},
            failures={
                "BBB": fb.FetchError("provider_http_500"),
                "CCC": RuntimeError("leak " + FAKE_KEY),
            },
        )
        log = fb.FetchLog()
        result = fb.fetch_universe_bars(
            prices, ["AAA", "BBB", "CCC"], date(2026, 1, 1), date(2026, 12, 4), None, log, 2
        )
        self.assertEqual((result.requested, result.succeeded, result.failed), (3, 1, 2))
        reasons = {f["symbol"]: f["reason"] for f in result.log["failures"]}
        self.assertEqual(reasons["BBB"], "provider_http_500")
        self.assertEqual(reasons["CCC"], "unexpected_price_acquisition_failure")
        self.assertNotIn(FAKE_KEY, json.dumps(result.log))

    def test_empty_history_is_a_failure(self):
        prices = FakePrices({"AAA": []})
        with pytest.raises(fb.FetchError):
            fb.get_symbol_bars(
                prices, "AAA", date(2026, 1, 1), date(2026, 12, 4), None, fb.FetchLog()
            )

    def test_constituents_ignores_invalid_symbols(self):
        class C:
            def get(self, endpoint, params=None):
                return [{"symbol": "aapl"}, {"symbol": "bad symbol"}, {"symbol": None}]

        symbols, info = fb.constituents(C(), "sp500")
        self.assertEqual(symbols, ["AAPL"])
        self.assertEqual(info["dropped_rows"], 2)
