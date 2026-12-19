"""Regression tests for the second-round review findings."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import analyze_breakout_breadth as cli
import breakout_events as be
import breakout_sources as src
import fetch_fmp_bars as fb
import pytest
import session_calendar as sc
from bbr_helpers import bar_rows, detect, flat_then, snapshot, weekdays
from test_cli import load_json, research_files, run, write_csv


class TestNumericArguments(unittest.TestCase):
    def test_out_of_range_numbers_exit_2_without_traceback(self):
        bad = [
            ["--workers", "0"],
            ["--workers", "99"],
            ["--timeout", "nan"],
            ["--timeout", "0"],
            ["--retries", "-1"],
            ["--max-requests", "-5"],
            ["--min-coverage", "1.5"],
            ["--max-fail-rate", "-0.1"],
            ["--min-interval", "-1"],
        ]
        for extra in bad:
            code, _, err = run(["--events", "x.csv", "--calendar", "y.csv", *extra])
            self.assertEqual(code, 2, extra)
            self.assertNotIn("Traceback", err)
            self.assertIn(extra[0], err)


class TestCalendarValidation(unittest.TestCase):
    def test_offline_calendar_with_a_holiday_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            research_files(tmp)
            days = [d.isoformat() for d in sc.sessions_between(date(2024, 1, 2), date(2024, 3, 29))]
            days.append("2024-02-19")  # Presidents' Day
            write_csv(Path(tmp) / "cal.csv", ["date"], [[d] for d in sorted(days)])
            code, _, err = run(
                ["--events", f"{tmp}/ev.csv", "--calendar", f"{tmp}/cal.csv", "--output-dir", tmp]
            )
            self.assertEqual(code, 1)
            self.assertIn("exchange calendar", err)

    def test_offline_calendar_missing_a_session_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            research_files(tmp)
            cal = weekdays(60)
            rows = [[d.isoformat()] for i, d in enumerate(cal) if i != 20]
            write_csv(Path(tmp) / "cal.csv", ["date"], rows)
            code, _, err = run(
                ["--events", f"{tmp}/ev.csv", "--calendar", f"{tmp}/cal.csv", "--output-dir", tmp]
            )
            self.assertEqual(code, 1)
            self.assertIn("missing exchange sessions", err)

    def test_missing_calendar_library_exits_2_with_requirements_hint(self):
        with tempfile.TemporaryDirectory() as tmp:
            research_files(tmp)
            boom = sc.CalendarDependencyMissingError("pandas-market-calendars is not installed")
            with patch.object(sc, "compare_with_exchange", side_effect=boom):
                code, _, err = run(["--events", f"{tmp}/ev.csv", "--calendar", f"{tmp}/cal.csv"])
            self.assertEqual(code, 2)
            self.assertIn("requirements.txt", err)


class TestEventsOnlyCompleteness(unittest.TestCase):
    def test_stale_events_file_is_data_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp)  # signals end around position 40
            argv = ["--events", f"{tmp}/ev.csv", "--calendar", f"{tmp}/cal.csv"]
            argv += ["--as-of", cal[58].isoformat(), "--output-dir", tmp]
            self.assertEqual(run(argv)[0], 0)
            doc = load_json(tmp)
            self.assertEqual(doc["status"], "DATA_INCOMPLETE")
            self.assertIsNone(doc["research_multiplier"])
            self.assertIsNone(doc["data_through"])

    def test_events_through_declares_completeness(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp)
            argv = ["--events", f"{tmp}/ev.csv", "--calendar", f"{tmp}/cal.csv"]
            argv += ["--as-of", cal[45].isoformat(), "--events-through", cal[44].isoformat()]
            argv += ["--output-dir", tmp]
            self.assertEqual(run(argv)[0], 0)
            self.assertNotEqual(load_json(tmp)["status"], "DATA_INCOMPLETE")


class TestSeriesNaming(unittest.TestCase):
    def test_different_universe_files_get_different_series(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.csv", Path(tmp) / "b.csv"
            a.write_text("snapshot_date,security_id,symbol\n2024-01-02,S1,AAA\n")
            b.write_text("snapshot_date,security_id,symbol\n2024-01-02,S2,BBB\n")
            ns = cli.build_parser().parse_args(["--daily-bars", "x", "--universe", str(a)])
            nb = cli.build_parser().parse_args(["--daily-bars", "x", "--universe", str(b)])
            self.assertNotEqual(
                cli.series_name("daily_bars", ns), cli.series_name("daily_bars", nb)
            )

    def test_research_series_keeps_the_bare_key(self):
        ns = cli.build_parser().parse_args(["--events", "e", "--calendar", "c"])
        self.assertEqual(cli.series_name("events", ns)[0], cli.RESEARCH_SERIES)


class TestCoverageSpan(unittest.TestCase):
    def test_low_coverage_far_back_in_the_influence_span_is_incomplete(self):
        loaded = src.Loaded("daily_bars")
        loaded.calendar = weekdays(300)
        loaded.coverage = [1.0] * 300
        loaded.coverage[300 - cli.INFLUENCE_SPAN + 2] = 0.1
        reasons = cli.coverage_reasons(loaded, 300, 0.8)
        self.assertEqual(len(reasons), 1)
        self.assertIn("below 80%", reasons[0])
        loaded.coverage[300 - cli.INFLUENCE_SPAN + 2] = 1.0
        self.assertEqual(cli.coverage_reasons(loaded, 300, 0.8), [])


class TestPerSecurityResume(unittest.TestCase):
    def test_incremental_equals_full_with_a_lagging_security(self):
        cal = weekdays(200)
        closes, highs = flat_then(200, 80)
        rows = bar_rows("A", "AAA", cal, closes=closes, highs=highs)
        short = bar_rows("B", "BBB", cal[:120], closes=closes[:120], highs=highs[:120])
        snaps = [snapshot(cal[0], {"A": "AAA", "B": "BBB"})]
        full = detect(rows + short, snaps, cal)
        part_cal = cal[:150]
        part_rows = [r for r in rows if r["date"] <= part_cal[-1].isoformat()] + short
        first = detect(part_rows, snaps, part_cal)
        more = be.detect_events(be.load_bars(rows + short), snaps, cal, first.state)
        merged = sorted(first.events + more.events, key=lambda e: (e.signal, e.security))
        self.assertEqual(merged, sorted(full.events, key=lambda e: (e.signal, e.security)))


class TestFetchHardening(unittest.TestCase):
    def test_malformed_cache_files_are_misses(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "AAA.json"
            for text in ("[]", "{", '{"version": 99}', json.dumps({"bars": "x"})):
                path.write_text(text)
                self.assertIsNone(fb.load_cache(Path(tmp), "AAA"), text)

    def test_anchor_is_fixed_on_first_use_and_mismatch_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            series = Path(tmp)
            self.assertEqual(fb.resolve_anchor(series, None), fb.DEFAULT_ANCHOR)
            self.assertFalse((series / fb.SERIES_META).exists())  # nothing written before a fetch
            fb.commit_anchor(series, fb.DEFAULT_ANCHOR)
            self.assertEqual(fb.resolve_anchor(series, None), fb.DEFAULT_ANCHOR)
            with pytest.raises(fb.FetchError, match="series_anchor_mismatch"):
                fb.resolve_anchor(series, date(2021, 1, 4))

    def test_unreadable_anchor_with_cached_bars_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            series = Path(tmp)
            (series / "AAA.json").write_text("{}")
            with pytest.raises(fb.FetchError, match="series_anchor_unreadable"):
                fb.resolve_anchor(series, None)
            (series / fb.SERIES_META).write_text("garbage")
            with pytest.raises(fb.FetchError, match="series_anchor_unreadable"):
                fb.resolve_anchor(series, None)

    def test_pacing_spaces_request_starts(self):
        now = [100.0]
        slept = []

        def sleep(seconds):
            slept.append(seconds)
            now[0] += seconds

        client = fb.FMPClient("k" * 8, sleep=sleep, min_interval=0.5, clock=lambda: now[0])
        client._pace()
        client._pace()
        self.assertEqual(len(slept), 1)
        self.assertAlmostEqual(slept[0], 0.5)

    def test_constituent_sanity_band_warns_on_a_tiny_list(self):
        class C:
            def get(self, endpoint, params=None):
                return [{"symbol": "AAPL"}, {"symbol": "MSFT"}]

        _, info = fb.constituents(C(), "sp500")
        self.assertTrue(info["warnings"])


class TestSharedCalendarAdapter(unittest.TestCase):
    def test_compare_with_exchange_reports_missing_and_extra(self):
        days = list(sc.sessions_between(date(2024, 2, 1), date(2024, 2, 29)))
        days.remove(date(2024, 2, 14))
        days.append(date(2024, 2, 19))
        missing, extra = sc.compare_with_exchange(sorted(days))
        self.assertEqual(missing, [date(2024, 2, 14)])
        self.assertEqual(extra, [date(2024, 2, 19)])


class TestScopedReasons(unittest.TestCase):
    def _loaded(self):
        loaded = src.Loaded("fmp")
        loaded.calendar = weekdays(300)
        loaded.fetch_incomplete = [
            ("gap", [loaded.calendar[250]]),
            ("rate (applies to every date in this run)", None),
        ]
        return loaded

    def test_early_position_skips_unknown_sessions(self):
        loaded = self._loaded()
        outside = date(1900, 1, 1)
        loaded.fetch_incomplete = [
            ("outside", [outside]),
            ("mixed", [outside, loaded.calendar[0]]),
            ("global", None),
        ]
        self.assertEqual(cli.scoped_fetch_reasons(loaded, 1), ["mixed", "global"])

    def test_session_bound_reason_only_applies_inside_the_span(self):
        loaded = self._loaded()
        self.assertEqual(len(cli.scoped_fetch_reasons(loaded, 260)), 2)
        self.assertEqual(
            cli.scoped_fetch_reasons(loaded, 100), ["rate (applies to every date in this run)"]
        )
        self.assertEqual(len(cli.scoped_fetch_reasons(loaded, 250 + cli.INFLUENCE_SPAN + 1)), 1)

    def test_old_low_coverage_is_a_warning_not_a_gate(self):
        loaded = src.Loaded("daily_bars")
        loaded.calendar = weekdays(300)
        loaded.coverage = [1.0] * 300
        loaded.coverage[10] = 0.1
        loaded.detect_from = 0
        self.assertEqual(cli.coverage_reasons(loaded, 299, 0.8), [])
        warning = cli.old_coverage_warning(loaded, 299, 0.8)
        self.assertEqual(len(warning), 1)
        self.assertIn(loaded.calendar[10].isoformat(), warning[0])


class TestEventsToleranceIsZero(unittest.TestCase):
    def test_one_session_short_is_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp)
            loaded = src.Loaded("events")
            loaded.calendar = cal
            loaded.events = (
                [be.Event("S", "T", cal[40], 1, 1, 1, 1)] if hasattr(be, "Event") else []
            )
            self.assertEqual(loaded.events_tolerance, 0)
            self.assertTrue(cli.events_reasons(loaded, 47))  # needs signals through position 41
            self.assertFalse(cli.events_reasons(loaded, 46))
