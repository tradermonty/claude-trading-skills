"""Offline synthetic tests. Run from the skill directory with unittest discover."""

import json
import os
import subprocess
import sys
import unittest
from datetime import date, datetime
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fmp_data
import screen_failed_rally as cli
from failed_rally import Rules, scan


def make_bars(start=date(2025, 1, 6)):
    # After 26 quiet weeks, peak 160, then floor 100, then 5/6 retracement.
    # The following Monday crosses the daily MA. Friday confirms the weekly MA.
    calendar = cli.load_calendar(cli.ASSETS / "sessions.csv")
    days = [d for d in calendar if start <= d <= date(2025, 10, 31)]
    rows = []
    for d in days:
        week = (d - date(2025, 1, 6)).days // 7  # weeks before 2025 stay quiet
        close, high, low = {
            26: (155, 160, 151),
            27: (110, 120, 100),
            28: (145, 150, 140),
            29: (90, 95, 89),
        }.get(week, (100, 101, 99))
        rows.append(dict(date=pd.Timestamp(d), open=close, high=high, low=low, close=close))
    return pd.DataFrame(rows).set_index("date")


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.g = make_bars()

    def result(self, day, **kw):
        return scan("TST", "Stock", self.g, pd.Timestamp(day), Rules(**kw))

    def test_sequence(self):
        for d, stage in [
            ("2025-07-11", "peak_watch"),
            ("2025-07-18", "correction"),
            ("2025-07-24", "correction"),
            ("2025-07-25", "deep_retest"),
            ("2025-07-28", "day_fired"),
            ("2025-08-01", "both_fired"),
            ("2025-09-05", "both_fired"),
            ("2025-09-08", "correction"),
        ]:
            self.assertEqual(self.result(d)[0]["stage"], stage, d)
        current, alerts, _ = self.result("2025-08-01")
        self.assertEqual([x["rule"] for x in alerts], ["day", "week"])
        self.assertAlmostEqual(current["retraced"], 5 / 6)
        self.assertEqual(current["trough"], 100)
        self.assertTrue(current["heat"])
        self.assertEqual(current["expiry"], "2025-09-05")

    def test_frozen_inputs_and_custom_rules(self):
        d = "2025-07-25"
        before = self.result(d)[0]
        self.g.loc["2025-07-28":, :] *= 3
        self.assertEqual(self.result(d)[0], before)
        self.assertEqual(self.result(d, deep=90)[0]["stage"], "rebound")
        self.assertFalse(self.result(d, gain=80)[0]["heat"])
        self.assertIsNone(self.result(d, recovery=80)[0].get("setup"))
        with self.assertRaises(ValueError):
            Rules(window=0)

    def test_peak_retake_precedes_trigger(self):
        self.g.loc["2025-07-28", "high"] = 160
        state, events, _ = self.result("2025-07-28")
        self.assertEqual(state["stage"], "no_anchor")
        self.assertEqual(events, [])

    def test_shortened_week(self):
        self.g = self.g.drop(pd.Timestamp("2025-08-01"))
        self.assertEqual(self.result("2025-07-31")[0]["stage"], "day_fired")
        signal = self.result("2025-08-01")[1][-1]
        self.assertEqual(signal["signal"], "2025-07-31")
        self.assertEqual(signal["release"], "2025-08-01")

    def test_same_week_reversal_waits(self):
        self.g.loc["2025-07-18", ["high", "close"]] = (150, 145)
        self.assertEqual(self.result("2025-07-25")[0]["stage"], "correction")

    def test_data_quality(self):
        idx = self.g.index
        self.assertIsNone(cli.quality_issue(self.g, idx))
        self.assertIn("missing", cli.quality_issue(self.g.drop(idx[100]), idx))
        self.assertIn("last session", cli.quality_issue(self.g.iloc[:-1], idx))
        self.assertIn("duplicate", cli.quality_issue(pd.concat([self.g, self.g]), idx))
        self.g.loc[idx[20], "high"] = 1
        self.assertIn("out of range", cli.quality_issue(self.g, idx))

    def test_market_cutoff(self):
        cal = cli.load_calendar(cli.ASSETS / "sessions.csv")
        early = datetime(2026, 11, 27, 12, 59, tzinfo=cli.ET)
        self.assertEqual(cli.resolve_cutoff(cal, now=early)[1], date(2026, 11, 25))
        with self.assertRaises(ValueError):
            cli.resolve_cutoff(cal, date(2026, 11, 27), now=early)
        self.assertEqual(cli.resolve_cutoff(cal, now=early.replace(hour=13))[1], date(2026, 11, 27))
        july = datetime(2026, 7, 3, 10, 0, tzinfo=cli.ET)
        self.assertEqual(cli.resolve_cutoff(cal, now=july), (date(2026, 7, 3), date(2026, 7, 2)))

    def test_offline_fmp_to_csv_equivalence(self):
        rows = [
            dict(
                symbol="TST",
                date=str(d.date()),
                adjOpen=r.open,
                adjHigh=r.high,
                adjLow=r.low,
                adjClose=r.close,
                volume=100,
            )
            for d, r in make_bars(date(2024, 7, 1)).iterrows()
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            u = path / "universe.csv"
            u.write_text("symbol,kind\nTST,Stock\n")
            common = ["screen_failed_rally.py", "--universe", str(u), "--as-of", "2025-10-31"]
            with (
                patch.object(
                    fmp_data,
                    "urlopen",
                    return_value=BytesIO(json.dumps(rows, default=int).encode()),
                ),
                patch.dict(os.environ, FMP_API_KEY="test-no-network"),  # pragma: allowlist secret
                patch.object(
                    sys,
                    "argv",
                    common + ["--fmp", "--start-year", "2024", "--out", str(path / "one")],
                ),
            ):
                cli.main()
            with patch.object(
                sys,
                "argv",
                common + ["--prices", str(path / "one/prices.csv"), "--out", str(path / "two")],
            ):
                cli.main()
            sig = pd.read_csv(path / "one/signals.csv")
            self.assertEqual(sig.prior_deep_week.tolist(), ["2025-07-25", "2025-07-25"])
            for name in ("signals.csv", "status.csv", "watchlist.csv", "weekly_history.csv"):
                self.assertEqual(
                    (path / "one" / name).read_bytes(), (path / "two" / name).read_bytes()
                )


def fmp_rows(bars, symbol="TST", **override):
    return [
        dict(
            symbol=symbol,
            date=str(d.date()),
            adjOpen=r.open,
            adjHigh=r.high,
            adjLow=r.low,
            adjClose=r.close,
            volume=100,
            **override,
        )
        for d, r in bars.iterrows()
    ]


def response(rows):
    return BytesIO(json.dumps(rows, default=int).encode())


class ReviewFindingTests(unittest.TestCase):
    def test_partial_first_week_is_not_a_lookback_week(self):
        # Starting on a Wednesday must not let the July high count as a 26-week high.
        g = make_bars().iloc[2:].reset_index()
        g["symbol"] = "TST"
        cal = cli.load_calendar(cli.ASSETS / "sessions.csv")
        _, events, _, rejected = cli.screen(g, {"TST": "Stock"}, cal, date(2025, 10, 31), Rules())
        self.assertTrue(rejected.empty)
        self.assertTrue(events.empty)

    def test_extension_exactly_at_threshold_is_heated(self):
        g = make_bars()
        g.loc["2025-07-07":"2025-07-11", ["open", "high", "low", "close"]] = (100, 120, 99, 100)
        state = scan("TST", "Stock", g, pd.Timestamp("2025-07-11"), Rules(gain=20, ext=20))[0]
        self.assertTrue(state["heat"])

    def test_truncated_response_is_retried(self):
        from http.client import IncompleteRead

        rows = fmp_rows(make_bars().iloc[:5])
        with (
            patch.object(fmp_data, "urlopen", side_effect=[IncompleteRead(b"["), response(rows)]),
            patch.object(fmp_data.time, "sleep"),
        ):
            got = fmp_data.pull("TST", date(2025, 1, 1), date(2025, 12, 31), "k")
        self.assertEqual(len(got), 5)

    def test_bad_symbol_is_excluded_not_fatal(self):
        bars = make_bars().iloc[:5]
        bad = [{k: v for k, v in r.items() if k != "adjLow"} for r in fmp_rows(bars, "AAA")]
        with (
            patch.object(
                fmp_data, "urlopen", side_effect=[response(bad), response(fmp_rows(bars, "BBB"))]
            ),
            patch.object(fmp_data.time, "sleep"),
            patch.dict(os.environ, FMP_API_KEY="k"),  # pragma: allowlist secret
        ):
            df = fmp_data.fetch({"AAA": "Stock", "BBB": "Stock"}, 2025, date(2025, 12, 31))
        self.assertEqual(set(df.symbol), {"BBB"})

    def test_cli_exit_codes(self):
        with TemporaryDirectory() as tmp:
            cmd = [
                sys.executable,
                cli.__file__,
                "--prices",
                str(Path(tmp) / "missing.csv"),
                "--out",
                tmp,
            ]
            for flags, expected in [([], 1), (["-S"], 2)]:
                result = subprocess.run(
                    [cmd[0], *flags, *cmd[1:]], text=True, capture_output=True, timeout=30
                )
                self.assertEqual(result.returncode, expected, result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                if expected == 2:
                    self.assertIn("requirements.txt", result.stderr)

    def test_malformed_date_never_echoes_key(self):
        key = "secret-test-value"  # pragma: allowlist secret
        rows = fmp_rows(make_bars().iloc[:5])
        rows[0]["date"] = f"2025-01-06 apikey={key}"
        with TemporaryDirectory() as tmp:
            u = Path(tmp) / "universe.csv"
            u.write_text("symbol,kind\nTST,Stock\n")
            argv = ["x", "--fmp", "--start-year", "2025", "--as-of", "2025-10-31"]
            argv += ["--universe", str(u), "--out", str(Path(tmp) / "out")]
            with (
                patch.object(fmp_data, "urlopen", return_value=response(rows)),
                patch.dict(os.environ, FMP_API_KEY=key),
                patch.object(sys, "argv", argv),
                patch.object(sys, "stderr", new=StringIO()) as err,
            ):
                self.assertEqual(cli.main(), 1)
        self.assertNotIn(key, err.getvalue())

    def test_calendar_rejects_offset_times(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sessions.csv"
            path.write_text("date,close_et\n2026-11-27,13:00-05:00\n")
            with self.assertRaises(ValueError):
                cli.load_calendar(path)

    def test_exact_ten_percent_correction_counts(self):
        g = make_bars() * 0.02
        g.loc["2025-07-07":"2025-07-11", "high"] = 3.30
        g.loc["2025-07-14":"2025-07-18", ["open", "high", "low", "close"]] = (3.0, 3.05, 2.97, 3.0)
        state = scan("TST", "Stock", g, pd.Timestamp("2025-07-18"), Rules())[0]
        self.assertEqual(state["stage"], "correction")

    def test_impossible_fmp_date_excludes_only_that_symbol(self):
        bars = make_bars().iloc[:5]
        bad = fmp_rows(bars, "AAA")
        bad[0]["date"] = "2025-02-30"
        with (
            patch.object(
                fmp_data, "urlopen", side_effect=[response(bad), response(fmp_rows(bars, "BBB"))]
            ),
            patch.object(fmp_data.time, "sleep"),
            patch.dict(os.environ, FMP_API_KEY="k"),  # pragma: allowlist secret
        ):
            df = fmp_data.fetch({"AAA": "Stock", "BBB": "Stock"}, 2025, date(2025, 12, 31))
        self.assertEqual(set(df.symbol), {"BBB"})

    def test_connection_reset_is_retried(self):
        rows = fmp_rows(make_bars().iloc[:5])
        with (
            patch.object(fmp_data, "urlopen", side_effect=[ConnectionResetError(), response(rows)]),
            patch.object(fmp_data.time, "sleep"),
        ):
            got = fmp_data.pull("TST", date(2025, 1, 1), date(2025, 12, 31), "k")
        self.assertEqual(len(got), 5)

    def test_fmp_error_object_excludes_only_that_symbol(self):
        bars = make_bars().iloc[:5]
        error = BytesIO(b'{"Error Message": "No historical data"}')
        with (
            patch.object(fmp_data, "urlopen", side_effect=[error, response(fmp_rows(bars, "BBB"))]),
            patch.object(fmp_data.time, "sleep"),
            patch.dict(os.environ, FMP_API_KEY="k"),  # pragma: allowlist secret
        ):
            df = fmp_data.fetch({"AAA": "Stock", "BBB": "Stock"}, 2025, date(2025, 12, 31))
        self.assertEqual(set(df.symbol), {"BBB"})

    def test_calendar_rejects_blank_close(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sessions.csv"
            path.write_text("date,close_et\n2026-07-01,16:00\n2026-07-02,\n")
            with self.assertRaises(ValueError):
                cli.load_calendar(path)

    def test_nonnumeric_fmp_price_excludes_only_that_symbol(self):
        bars = make_bars().iloc[:5]
        for bad_value in (True, 10**400):
            bad = fmp_rows(bars, "AAA")
            bad[0]["adjLow"] = bad_value
            with (
                patch.object(
                    fmp_data,
                    "urlopen",
                    side_effect=[response(bad), response(fmp_rows(bars, "BBB"))],
                ),
                patch.object(fmp_data.time, "sleep"),
                patch.dict(os.environ, FMP_API_KEY="k"),  # pragma: allowlist secret
            ):
                df = fmp_data.fetch({"AAA": "Stock", "BBB": "Stock"}, 2025, date(2025, 12, 31))
            self.assertEqual(set(df.symbol), {"BBB"})

    def test_replay_starts_at_eligibility(self):
        # 2025-01-06 history reaches 140 sessions on 2025-07-29: the 07-28 daily break and
        # the 07-25 deep week happened while the name was still unscreenable.
        g = make_bars().reset_index()
        g["symbol"] = "TST"
        cal = cli.load_calendar(cli.ASSETS / "sessions.csv")
        _, events, weeks, _ = cli.screen(g, {"TST": "Stock"}, cal, date(2025, 10, 31), Rules())
        self.assertEqual(events.rule.tolist(), ["week"])
        self.assertEqual(events.release.tolist(), ["2025-08-01"])
        self.assertGreaterEqual(weeks["asof"].min(), "2025-07-29")

    def test_http_404_excludes_only_that_symbol(self):
        from urllib.error import HTTPError

        bars = make_bars().iloc[:5]
        missing = HTTPError("u", 404, "Not Found", None, None)
        with (
            patch.object(
                fmp_data, "urlopen", side_effect=[missing, response(fmp_rows(bars, "BBB"))]
            ),
            patch.dict(os.environ, FMP_API_KEY="k"),  # pragma: allowlist secret
        ):
            df = fmp_data.fetch({"AAA": "Stock", "BBB": "Stock"}, 2025, date(2025, 12, 31))
        self.assertEqual(set(df.symbol), {"BBB"})

    def test_overflowing_volume_becomes_missing(self):
        g = make_bars().reset_index()
        g["symbol"] = "TST"
        g["volume"] = pd.Series([10**400] + [100] * (len(g) - 1), dtype=object)
        q = cli.normalize(g, {"TST": "Stock"}, date(2025, 10, 31))
        self.assertTrue(pd.isna(q.volume.iloc[0]))
        self.assertEqual(q.volume.iloc[1], 100)

    def test_overflowing_fmp_volume_becomes_missing(self):
        rows = fmp_rows(make_bars().iloc[:5])
        rows[0]["volume"] = 10**400
        with patch.object(fmp_data, "urlopen", return_value=response(rows)):
            got = fmp_data.pull("TST", date(2025, 1, 1), date(2025, 12, 31), "k")
        self.assertIsNone(got[0]["volume"])
        self.assertEqual(got[1]["volume"], 100)


if __name__ == "__main__":
    unittest.main()
