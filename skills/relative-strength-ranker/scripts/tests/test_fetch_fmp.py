"""Provider contract tests; all transport is mocked and no credentials are used."""

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

MODULE_PATH = Path(__file__).resolve().parents[1] / "fetch_fmp.py"
spec = importlib.util.spec_from_file_location("fetch_fmp", MODULE_PATH)
fmp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fmp)


def bars(symbol="SPY", end=date(2026, 12, 11), count=300, adjusted=False):
    days = []
    day = end
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day -= timedelta(days=1)
    field = "adjClose" if adjusted else "close"
    return [
        {"symbol": symbol, "date": day.isoformat(), field: 100.0 + i / 100, "volume": 10000}
        for i, day in enumerate(reversed(days))
    ]


def args(*extra):
    return fmp.parse_args(
        ["--symbols", "AAA,BBB", "--output", "unused.json", "--workers", "1", *extra]
    )


class FakePrices:
    def __init__(self, data=None, failures=None):
        self.data = data or {symbol: bars(symbol) for symbol in ("SPY", "AAA", "BBB")}
        self.failures = failures or {}
        self.calls = []

    def get(self, endpoint, params=None):
        params = dict(params or {})
        self.calls.append((endpoint, params))
        symbol = params.get("symbol")
        if symbol in self.failures:
            raise self.failures[symbol]
        return self.data[symbol]


class TestPriceContracts(unittest.TestCase):
    def test_split_basis_uses_close_not_adjclose(self):
        row = {"date": "2026-12-11", "symbol": "AAA", "close": 50, "adjClose": 42}
        out = fmp.normalize_prices(
            [row], "AAA", "split_adjusted", date(2026, 1, 1), date(2026, 12, 11)
        )
        self.assertEqual(out[0]["close"], 50)

    def test_total_return_uses_adjclose_and_rejects_plain_close_fallback(self):
        row = {"date": "2026-12-11", "close": 50, "adjClose": 42}
        self.assertEqual(
            fmp.normalize_prices(
                [row], "AAA", "total_return", date(2026, 1, 1), date(2026, 12, 11)
            )[0]["close"],
            42,
        )
        row.pop("adjClose")
        with self.assertRaisesRegex(fmp.FetchError, "invalid_price"):
            fmp.normalize_prices([row], "AAA", "total_return", date(2026, 1, 1), date(2026, 12, 11))

    def test_invalid_prices_are_not_converted_to_valid_numbers(self):
        for value in (True, False, float("nan"), float("inf"), 0, -1, "100", None):
            with self.subTest(value=value), self.assertRaises(fmp.FetchError):
                fmp.normalize_prices(
                    [{"date": "2026-12-11", "close": value}],
                    "AAA",
                    "split_adjusted",
                    date(2026, 1, 1),
                    date(2026, 12, 11),
                )

    def test_duplicate_dates_and_wrong_instrument_fail(self):
        row = {"date": "2026-12-11", "close": 100}
        with self.assertRaisesRegex(fmp.FetchError, "duplicate_price_date"):
            fmp.normalize_prices(
                [row, row], "AAA", "split_adjusted", date(2026, 1, 1), date(2026, 12, 11)
            )
        with self.assertRaisesRegex(fmp.FetchError, "symbol_mismatch"):
            fmp.normalize_prices(
                [{**row, "symbol": "BBB"}],
                "AAA",
                "split_adjusted",
                date(2026, 1, 1),
                date(2026, 12, 11),
            )

    def test_invalid_volume_is_dropped_and_non_array_response_fails(self):
        quality = {}
        out = fmp.normalize_prices(
            [{"date": "2026-12-11", "close": 10, "volume": True}],
            "AAA",
            "split_adjusted",
            date(2026, 1, 1),
            date(2026, 12, 11),
            quality=quality,
        )
        self.assertEqual(out, [{"date": "2026-12-11", "close": 10.0}])
        self.assertEqual(quality, {"invalid_volume_rows": 1})
        for value in ({"Error Message": "secret"}, None, "oops", [True]):
            with self.subTest(value=value), self.assertRaisesRegex(fmp.FetchError, "not_row_array"):
                fmp._payload_rows(value)

    def test_future_bars_do_not_enter_snapshot(self):
        rows = [{"date": "2026-12-11", "close": 10}, {"date": "2026-12-14", "close": 10000}]
        result = fmp.normalize_prices(
            rows, "AAA", "split_adjusted", date(2026, 1, 1), date(2026, 12, 11)
        )
        self.assertEqual([row["date"] for row in result], ["2026-12-11"])


class TestAsOfAndSnapshots(unittest.TestCase):
    def test_before_and_after_17et_policy(self):
        before = datetime(2026, 12, 11, 21, 59, tzinfo=timezone.utc)
        after = datetime(2026, 12, 11, 22, 0, tzinfo=timezone.utc)
        self.assertEqual(fmp.completed_date_ceiling(None, before), date(2026, 12, 10))
        self.assertEqual(fmp.completed_date_ceiling(None, after), date(2026, 12, 11))
        with self.assertRaisesRegex(fmp.FetchError, "not_yet_completed"):
            fmp.completed_date_ceiling("2026-12-11", before)

    def test_weekend_resolves_to_returned_benchmark_date_with_disclosure(self):
        now = datetime(2026, 12, 13, 3, 0, tzinfo=timezone.utc)  # Saturday 22 ET
        snapshot = fmp.fetch_snapshot(args(), FakePrices(), now)
        self.assertEqual(snapshot["as_of"], "2026-12-11")
        self.assertEqual(snapshot["provenance"]["completed_calendar_cutoff"], "2026-12-12")
        self.assertTrue(snapshot["provenance"]["freshness_notes"])
        self.assertEqual(snapshot["universe"]["membership_as_of"], "2026-12-12")
        self.assertFalse(snapshot["universe"]["point_in_time"])

    def test_failed_prices_preserve_declared_roster(self):
        fake = FakePrices(failures={"BBB": fmp.FetchError("provider_http_402")})
        snapshot = fmp.fetch_snapshot(args(), fake, datetime(2026, 12, 12, 15, tzinfo=timezone.utc))
        self.assertEqual(snapshot["universe"]["symbols"], ["AAA", "BBB"])
        self.assertTrue(snapshot["universe"]["complete"])
        self.assertNotIn("BBB", snapshot["prices"])
        self.assertEqual(
            snapshot["fetch_errors"], [{"symbol": "BBB", "reason": "provider_http_402"}]
        )

    def test_unexpected_provider_exception_is_sanitized(self):
        secret = "apikey=NOT-A-REAL-KEY"  # pragma: allowlist secret
        fake = FakePrices(failures={"BBB": RuntimeError("http://example.invalid/?" + secret)})
        snapshot = fmp.fetch_snapshot(args(), fake, datetime(2026, 12, 12, 15, tzinfo=timezone.utc))
        self.assertNotIn(secret, json.dumps(snapshot))
        self.assertEqual(
            snapshot["fetch_errors"][0]["reason"], "unexpected_price_acquisition_failure"
        )

    def test_stale_or_short_benchmark_aborts_before_stock_requests(self):
        for history, code in ((bars(end=date(2026, 12, 1)), "stale"), (bars(count=252), "253")):
            fake = FakePrices({"SPY": history})
            with self.subTest(code=code), self.assertRaisesRegex(fmp.FetchError, code):
                fmp.fetch_snapshot(args(), fake, datetime(2026, 12, 12, 15, tzinfo=timezone.utc))
            self.assertEqual(len(fake.calls), 1)

    def test_same_total_return_endpoint_and_field_for_benchmark_and_stocks(self):
        fake = FakePrices({symbol: bars(symbol, adjusted=True) for symbol in ("SPY", "AAA", "BBB")})
        snapshot = fmp.fetch_snapshot(
            args("--price-basis", "total_return"),
            fake,
            datetime(2026, 12, 12, 15, tzinfo=timezone.utc),
        )
        self.assertEqual(snapshot["price_basis"], "total_return")
        self.assertTrue(
            all(endpoint == "historical-price-eod/dividend-adjusted" for endpoint, _ in fake.calls)
        )
        self.assertEqual(snapshot["provenance"]["price_field"], "adjClose")
        self.assertTrue(
            all("close" in row for series in snapshot["prices"].values() for row in series)
        )

    def test_custom_symbols_deduplicate_without_merging_classes(self):
        symbols, duplicates = fmp.read_symbols("brk.b,BRK-B,BRK.B,aaa", None)
        self.assertEqual(symbols, ["AAA", "BRK-B", "BRK.B"])
        self.assertEqual(duplicates, 1)
        for bad in ("AAA&apikey=x", "=SUM(A1)", "AAA/BBB", "https://evil.invalid"):
            with self.subTest(bad=bad), self.assertRaises(fmp.FetchError):
                fmp.read_symbols(bad, None)


class TestUniverseEnumeration(unittest.TestCase):
    def setUp(self):
        self.options = fmp.parse_args(
            [
                "--universe",
                "us-stocks",
                "--output",
                "unused.json",
                "--page-size",
                "3",
                "--max-pages",
                "3",
            ]
        )
        self.now = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)

    def test_short_page_does_not_stop_enumeration_and_no_strength_filters(self):
        calls = []

        class Client:
            def get(self, endpoint, query):
                calls.append((endpoint, query.copy()))
                if query["exchange"] == "NYSE":
                    return {0: [{"symbol": "AAA"}], 1: [{"symbol": "BBB"}], 2: []}[query["page"]]
                return []

        roster, _, evidence = fmp.enumerate_universe(self.options, Client(), self.now)
        self.assertEqual(roster["symbols"], ["AAA", "BBB"])
        self.assertTrue(roster["complete"])
        self.assertEqual(len(evidence["exchanges"]["NYSE"]["pages"]), 3)
        self.assertTrue(
            all(
                "priceMoreThan" not in q
                and "volumeMoreThan" not in q
                and "marketCapMoreThan" not in q
                and "country" not in q
                for _, q in calls
            )
        )
        self.assertTrue(all(q["includeAllShareClasses"] == "true" for _, q in calls))

    def test_repeated_pages_are_bounded_and_marked_incomplete(self):
        calls = []

        class Client:
            def get(self, endpoint, query):
                calls.append(query.copy())
                return [{"symbol": "AAA"}] if query["exchange"] == "NYSE" else []

        roster, _, _ = fmp.enumerate_universe(self.options, Client(), self.now)
        self.assertFalse(roster["complete"])
        self.assertTrue(any("repeated page" in note for note in roster["selection_notes"]))
        self.assertEqual(len([c for c in calls if c["exchange"] == "NYSE"]), 2)

    def test_page_limit_does_not_claim_complete(self):
        class Client:
            def get(self, endpoint, query):
                return [{"symbol": "A" + str(query["page"])}] if query["exchange"] == "NYSE" else []

        roster, _, _ = fmp.enumerate_universe(self.options, Client(), self.now)
        self.assertEqual(len(roster["symbols"]), 3)
        self.assertFalse(roster["complete"])

    def test_overlapping_page_and_filter_contradiction_are_disclosed(self):
        class Client:
            def get(self, endpoint, query):
                if query["exchange"] != "NYSE":
                    return []
                return {
                    0: [{"symbol": "AAA"}, {"symbol": "ETF", "isEtf": True}],
                    1: [{"symbol": "AAA"}, {"symbol": "BBB"}],
                    2: [],
                }[query["page"]]

        roster, _, _ = fmp.enumerate_universe(self.options, Client(), self.now)
        self.assertFalse(roster["complete"])
        self.assertEqual(roster["symbols"], ["AAA", "BBB"])

    def test_index_truncation_sanity_check(self):
        class Client:
            def __init__(self, n):
                self.n = n

            def get(self, endpoint, query):
                return [{"symbol": f"S{i}"} for i in range(self.n)]

        opts = fmp.parse_args(["--universe", "sp500", "--output", "unused.json"])
        self.assertFalse(fmp.enumerate_universe(opts, Client(100), self.now)[0]["complete"])
        self.assertTrue(fmp.enumerate_universe(opts, Client(503), self.now)[0]["complete"])


class TestTransportAndCLI(unittest.TestCase):
    def test_http_error_does_not_expose_key_and_403_is_not_retried(self):
        secret = "NOT-A-REAL-API-KEY"  # pragma: allowlist secret
        error = HTTPError("https://example.invalid/?apikey=" + secret, 403, secret, {}, None)
        with patch.object(fmp, "build_opener") as factory:
            factory.return_value.open.side_effect = error
            with self.assertRaises(fmp.FetchError) as raised:
                fmp.FMPClient(secret).get("sp500-constituent")
            self.assertEqual(str(raised.exception), "provider_http_403")
            self.assertNotIn(secret, str(raised.exception))
            self.assertEqual(factory.return_value.open.call_count, 1)

    def test_retry_bound_and_network_error_redaction(self):
        with patch.object(fmp, "build_opener") as factory, patch.object(fmp.time, "sleep") as sleep:
            factory.return_value.open.side_effect = URLError(
                "https://example.invalid/?apikey=private"
            )
            with self.assertRaisesRegex(fmp.FetchError, "provider_network_failure"):
                fmp.FMPClient("private", retries=2).get("sp500-constituent")
            self.assertEqual(factory.return_value.open.call_count, 3)
            self.assertEqual(sleep.call_count, 2)

    def test_provider_error_json_and_redirect_are_not_followed(self):
        with patch.object(fmp, "build_opener") as factory:
            response = factory.return_value.open.return_value.__enter__.return_value
            response.read.return_value = b'{"Error Message":"apikey=private"}'
            with self.assertRaisesRegex(fmp.FetchError, "not_row_array") as raised:
                fmp.FMPClient("private").get("sp500-constituent")
            self.assertNotIn("private", str(raised.exception))
        with self.assertRaisesRegex(fmp.FetchError, "redirect_blocked"):
            fmp._NoRedirect().redirect_request(None, None, 302, None, None, "https://evil.invalid")

    def test_missing_key_is_clear_and_does_not_write_snapshot(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {}, clear=True):
            path = Path(directory) / "snapshot.json"
            output = io.StringIO()
            with contextlib.redirect_stderr(output):
                status = fmp.main(["--symbols", "AAA", "--output", str(path)])
            self.assertEqual(status, 2)
            self.assertIn("FMP_API_KEY is not configured", output.getvalue())
            self.assertFalse(path.exists())

    def test_output_is_atomic_and_rejects_nan(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.json"
            fmp.write_snapshot({"old": True}, str(path))
            with self.assertRaises(ValueError):
                fmp.write_snapshot({"bad": float("nan")}, str(path))
            self.assertEqual(json.loads(path.read_text()), {"old": True})
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])

    def test_unexpected_global_exception_is_not_a_credential_traceback(self):
        output = io.StringIO()
        with (
            patch.object(fmp, "fetch_snapshot", side_effect=RuntimeError("apikey=private")),
            contextlib.redirect_stderr(output),
        ):
            status = fmp.main(["--symbols", "AAA", "--output", "unused.json"])
        self.assertEqual(status, 2)
        self.assertNotIn("private", output.getvalue())
        self.assertIn("unexpected_acquisition_error", output.getvalue())

    def test_unbounded_or_nonfinite_options_rejected(self):
        for option, value in (
            ("--workers", "0"),
            ("--workers", "100"),
            ("--retries", "10"),
            ("--timeout", "nan"),
            ("--page-size", "10000"),
        ):
            with (
                self.subTest(option=option, value=value),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                fmp.parse_args(["--output", "unused.json", option, value])


class TestTransientHttpClientErrors(unittest.TestCase):
    def test_incomplete_read_is_retried_as_network_failure(self):
        import http.client

        with patch.object(fmp, "build_opener") as factory, patch.object(fmp.time, "sleep"):
            factory.return_value.open.side_effect = http.client.IncompleteRead(b"partial")
            with self.assertRaisesRegex(fmp.FetchError, "provider_network_failure"):
                fmp.FMPClient("private", retries=2).get("sp500-constituent")
            self.assertEqual(factory.return_value.open.call_count, 3)


class TestReviewRobustness(unittest.TestCase):
    def test_stock_invalid_close_row_is_skipped_and_counted(self):
        rows = [
            {"date": "2026-12-10", "close": None},
            {"date": "2026-12-11", "close": 10, "volume": -5},
        ]
        quality = {}
        out = fmp.normalize_prices(
            rows, "AAA", "split_adjusted", date(2026, 1, 1), date(2026, 12, 11), quality=quality
        )
        self.assertEqual([row["date"] for row in out], ["2026-12-11"])
        self.assertNotIn("volume", out[0])
        self.assertEqual(quality, {"invalid_close_rows": 1, "invalid_volume_rows": 1})

    def test_benchmark_invalid_close_still_fails(self):
        rows = [{"date": "2026-12-10", "close": None}, {"date": "2026-12-11", "close": 10}]
        with self.assertRaisesRegex(fmp.FetchError, "invalid_price"):
            fmp.normalize_prices(
                rows, "SPY", "split_adjusted", date(2026, 1, 1), date(2026, 12, 11)
            )

    def test_all_invalid_closes_report_invalid_price(self):
        with self.assertRaisesRegex(fmp.FetchError, "invalid_price"):
            fmp.normalize_prices(
                [{"date": "2026-12-11", "close": 50}],
                "AAA",
                "total_return",
                date(2026, 1, 1),
                date(2026, 12, 11),
                quality={},
            )

    def test_snapshot_records_dropped_rows_in_provenance(self):
        data = {symbol: bars(symbol) for symbol in ("SPY", "AAA", "BBB")}
        data["AAA"][0]["close"] = None
        data["BBB"][5]["volume"] = float("nan")
        now = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
        snap = fmp.fetch_snapshot(args(), FakePrices(data), now)
        self.assertEqual(snap["fetch_errors"], [])
        self.assertEqual(
            snap["provenance"]["price_rows_dropped"],
            {"AAA": {"invalid_close_rows": 1}, "BBB": {"invalid_volume_rows": 1}},
        )

    def test_invalid_constituent_symbol_is_skipped_and_marks_incomplete(self):
        options = fmp.parse_args(["--universe", "nasdaq100", "--output", "unused.json"])
        good = [{"symbol": f"S{i:03d}"} for i in range(100)]

        class Client:
            def get(self, endpoint, query):
                return good + [{"symbol": "BAD SYMBOL"}, {"symbol": None}]

        now = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
        roster, _, evidence = fmp.enumerate_universe(options, Client(), now)
        self.assertEqual(len(roster["symbols"]), 100)
        self.assertFalse(roster["complete"])
        self.assertEqual(evidence["invalid_symbol_rows"], 2)
        self.assertTrue(any("invalid symbol" in note for note in roster["selection_notes"]))

    def test_invalid_screener_symbol_is_skipped_and_marks_incomplete(self):
        options = fmp.parse_args(
            ["--universe", "us-stocks", "--output", "unused.json", "--max-pages", "3"]
        )

        class Client:
            def get(self, endpoint, query):
                if query["exchange"] == "NYSE" and query["page"] == 0:
                    return [{"symbol": "AAA"}, {"symbol": "B@D"}]
                return []

        now = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
        roster, _, evidence = fmp.enumerate_universe(options, Client(), now)
        self.assertEqual(roster["symbols"], ["AAA"])
        self.assertFalse(roster["complete"])
        self.assertEqual(evidence["invalid_symbol_rows"], 1)


class TestPageFingerprintUsesRawRows(unittest.TestCase):
    def test_pages_differing_only_in_invalid_rows_are_not_repeats(self):
        options = fmp.parse_args(
            ["--universe", "us-stocks", "--output", "unused.json", "--max-pages", "5"]
        )
        pages = {0: [{"symbol": "B@D1"}], 1: [{"symbol": "B@D2"}], 2: [{"symbol": "AAA"}], 3: []}

        class Client:
            def get(self, endpoint, query):
                return pages[query["page"]] if query["exchange"] == "NYSE" else []

        now = datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
        roster, _, evidence = fmp.enumerate_universe(options, Client(), now)
        self.assertEqual(roster["symbols"], ["AAA"])
        self.assertEqual(len(evidence["exchanges"]["NYSE"]["pages"]), 4)
        self.assertTrue(evidence["exchanges"]["NYSE"]["empty_terminal_page"])


if __name__ == "__main__":
    unittest.main()
