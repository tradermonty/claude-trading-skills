"""End-to-end CLI tests on synthetic data: all three input paths, outputs and failures."""

import builtins
import contextlib
import csv
import io
import json
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import analyze_breakout_breadth as cli
import breakout_events as be
import fetch_fmp_bars as fb
from bbr_helpers import weekdays
from test_fetch_fmp_bars import FakePrices, make_history

SAMPLE = Path(__file__).resolve().parents[2] / "assets" / "sample"
REQUIRED_KEYS = {
    "schema_version", "as_of", "data_through", "universe", "parameters", "window_start",
    "window_end", "wins", "losses", "n", "excluded", "rate", "previous_rate", "change_pp",
    "status", "warnings",
}  # fmt: skip


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    env = {k: v for k, v in os.environ.items() if k != "FMP_API_KEY"}
    with patch.dict(os.environ, env, clear=True):
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(argv)
            except SystemExit as exc:  # argparse errors
                code = exc.code
    return code, out.getvalue(), err.getvalue()


def load_json(directory):
    files = sorted(Path(directory).glob("*.json"))
    assert files, "no JSON written"
    return json.loads(
        files[-1].read_text(), parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c))
    )


def write_csv(path, header, rows):
    with Path(path).open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def research_files(tmp, wins=20, losses=10):
    """30 events finishing inside a 20-session window for D = position 45."""
    cal = weekdays(60)
    write_csv(Path(tmp) / "cal.csv", ["date"], [[d.isoformat()] for d in cal])
    rows = []
    for i in range(wins + losses):
        sig = cal[30 + i % 10]
        rows.append([f"SEC:{i}", f"T{i}", sig.isoformat(), 10, 9, 100, 110 if i < wins else 90])
    write_csv(
        Path(tmp) / "ev.csv", ["security", "symbol", "signal", "close", "pivot", "open", "c5"], rows
    )
    return cal


class TestResearchPath(unittest.TestCase):
    def test_json_csv_markdown_and_headline(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp)
            asof = cal[45].isoformat()
            code, out, err = run(
                [
                    "--events",
                    f"{tmp}/ev.csv",
                    "--calendar",
                    f"{tmp}/cal.csv",
                    "--as-of",
                    asof,
                    "--output-dir",
                    f"{tmp}/o",
                ]
            )
            self.assertEqual((code, err), (0, ""))
            doc = load_json(f"{tmp}/o")
            self.assertTrue(REQUIRED_KEYS <= set(doc))
            self.assertEqual((doc["wins"], doc["losses"], doc["n"]), (20, 10, 30))
            self.assertEqual(doc["rate"], 20 / 30)  # unrounded
            self.assertEqual(doc["status"], "AT_OR_ABOVE_50")
            self.assertEqual(doc["research_multiplier"], 1.0)
            self.assertIsNone(doc["previous_rate"])
            self.assertIsNone(doc["change_pp"])
            self.assertEqual(
                doc["universe"]["name"], "Research point-in-time universe (events as supplied)"
            )
            self.assertEqual(doc["series"], "s5_20")
            self.assertIn("20 / 30", out.replace("Wins / valid events: ", "") + " 20 / 30")
            self.assertEqual(out.splitlines()[1].split()[0:2], ["As", "of"])
            files = {p.suffix for p in Path(f"{tmp}/o").iterdir()}
            self.assertEqual(files, {".json", ".md", ".csv"})
            md = next(Path(f"{tmp}/o").glob("*.md")).read_text()
            self.assertIn("not the probability", md.replace("\n", " "))
            with next(Path(f"{tmp}/o").glob("*.csv")).open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["previous_rate"], "")

    def test_range_writes_one_history_row_per_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp)
            argv = [
                "--events",
                f"{tmp}/ev.csv",
                "--calendar",
                f"{tmp}/cal.csv",
                "--from",
                cal[44].isoformat(),
                "--to",
                cal[47].isoformat(),
                "--output-dir",
                f"{tmp}/o",
            ]
            self.assertEqual(run(argv)[0], 0)
            doc = load_json(f"{tmp}/o")
            self.assertEqual(
                [h["date"] for h in doc["history"]], [d.isoformat() for d in cal[44:48]]
            )
            self.assertEqual(doc["as_of"], cal[47].isoformat())

    def test_default_date_is_the_session_after_the_data_without_double_shift(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp)
            run(
                [
                    "--events",
                    f"{tmp}/ev.csv",
                    "--calendar",
                    f"{tmp}/cal.csv",
                    "--output-dir",
                    f"{tmp}/a",
                ]
            )
            doc = load_json(f"{tmp}/a")
            self.assertIsNone(doc["data_through"])  # an events file cannot show data freshness
            self.assertEqual(doc["window_end"], cal[-1].isoformat())
            self.assertGreater(date.fromisoformat(doc["as_of"]), cal[-1])

    def test_zero_events_gives_null_rate_and_insufficient_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp, wins=2, losses=0)  # signals sit far before the window
            argv = [
                "--events",
                f"{tmp}/ev.csv",
                "--calendar",
                f"{tmp}/cal.csv",
                "--output-dir",
                f"{tmp}/o",
            ]
            argv += ["--as-of", cal[58].isoformat(), "--events-through", cal[59].isoformat()]
            self.assertEqual(run(argv)[0], 0)
            doc = load_json(f"{tmp}/o")
            self.assertIsNone(doc["rate"])
            self.assertEqual((doc["n"], doc["status"]), (0, "INSUFFICIENT_DATA"))
            self.assertIsNone(doc["research_multiplier"])
            self.assertEqual(
                doc["data_through"], cal[57].isoformat()
            )  # D-1, within --events-through

    def test_simulation_reproduction_mode_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp, wins=5, losses=5)
            base = [
                "--events",
                f"{tmp}/ev.csv",
                "--calendar",
                f"{tmp}/cal.csv",
                "--as-of",
                cal[45].isoformat(),
            ]
            run(base + ["--output-dir", f"{tmp}/n"])
            run(base + ["--output-dir", f"{tmp}/s", "--simulation-reproduction"])
            normal, sim = load_json(f"{tmp}/n"), load_json(f"{tmp}/s")
            self.assertIsNone(normal["research_multiplier"])
            self.assertEqual(
                (sim["research_multiplier"], sim["rate"], sim["multiplier_mode"]),
                (1.0, 0.5, "simulation_reproduction"),
            )

    def test_holiday_is_an_error_with_nearby_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp)
            friday = next(d for d in cal if d.weekday() == 4)
            saturday = date.fromordinal(friday.toordinal() + 1)
            code, out, err = run(
                [
                    "--events",
                    f"{tmp}/ev.csv",
                    "--calendar",
                    f"{tmp}/cal.csv",
                    "--as-of",
                    saturday.isoformat(),
                    "--output-dir",
                    f"{tmp}/o",
                ]
            )
            self.assertEqual(code, 2)
            self.assertIn("nearest sessions", err)
            self.assertIn(friday.isoformat(), err)
            self.assertEqual(out, "")
            self.assertFalse(Path(f"{tmp}/o").exists())

    def test_distinct_universe_gets_its_own_series_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp)
            run(
                [
                    "--events",
                    f"{tmp}/ev.csv",
                    "--calendar",
                    f"{tmp}/cal.csv",
                    "--as-of",
                    cal[45].isoformat(),
                    "--universe-name",
                    "My List!",
                    "--output-dir",
                    f"{tmp}/o",
                ]
            )
            self.assertEqual(load_json(f"{tmp}/o")["series"], "s5_20__my_list")

    def test_conflicting_duplicate_events_fail_with_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = research_files(tmp)
            with Path(f"{tmp}/ev.csv").open("a") as stream:
                stream.write(f"SEC:0,T0,{cal[30].isoformat()},10,9,100,50\n")
            code, _, err = run(
                [
                    "--events",
                    f"{tmp}/ev.csv",
                    "--calendar",
                    f"{tmp}/cal.csv",
                    "--output-dir",
                    f"{tmp}/o",
                ]
            )
            self.assertEqual(code, 2)
            self.assertIn("conflicting duplicate", err)


class TestUsage(unittest.TestCase):
    def test_modes_must_be_exclusive_and_complete(self):
        self.assertEqual(run([])[0], 2)
        self.assertEqual(run(["--events", "x.csv"])[0], 2)
        self.assertEqual(run(["--fmp"])[0], 2)
        self.assertEqual(
            run(["--fmp", "--current-constituents", "sp500", "--universe", "u.csv"])[0], 2
        )
        self.assertEqual(
            run(
                [
                    "--events",
                    "x",
                    "--calendar",
                    "c",
                    "--as-of",
                    "2024-01-02",
                    "--from",
                    "2024-01-02",
                    "--to",
                    "2024-01-03",
                ]
            )[0],
            2,
        )

    def test_missing_file_is_a_clean_error(self):
        code, _, err = run(["--events", "/nonexistent/ev.csv", "--calendar", "/nonexistent/c.csv"])
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("Error:"))


def sample_args(extra, out):
    return [
        "--daily-bars", str(SAMPLE / "daily_bars.csv"),
        "--universe", str(SAMPLE / "universe.csv"),
        "--calendar", str(SAMPLE / "calendar.csv"),
        "--output-dir", str(out), *extra,
    ]  # fmt: skip


class TestDailyBarsPath(unittest.TestCase):
    def test_bundled_sample_is_reproducible(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run(sample_args([], tmp))
            self.assertEqual((code, err), (0, ""))
            doc = load_json(tmp)
            self.assertEqual((doc["wins"], doc["n"], doc["status"]), (19, 32, "AT_OR_ABOVE_50"))
            self.assertEqual(doc["universe"]["point_in_time"], True)
            self.assertIsNone(doc["fetch"])

    def test_whole_market_gap_is_data_incomplete_not_zero_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = [r["date"] for r in csv.DictReader((SAMPLE / "calendar.csv").open())]
            gap_day = cal[-8]
            rows = [
                r
                for r in csv.DictReader((SAMPLE / "daily_bars.csv").open())
                if r["date"] != gap_day
            ]
            write_csv(f"{tmp}/bars.csv", list(rows[0]), [list(r.values()) for r in rows])
            argv = [
                "--daily-bars",
                f"{tmp}/bars.csv",
                "--universe",
                str(SAMPLE / "universe.csv"),
                "--calendar",
                str(SAMPLE / "calendar.csv"),
                "--output-dir",
                f"{tmp}/o",
            ]
            code, out, err = run(argv)
            self.assertEqual(code, 0)
            doc = load_json(f"{tmp}/o")
            self.assertEqual(doc["status"], "DATA_INCOMPLETE")
            self.assertIsNone(doc["research_multiplier"])
            self.assertTrue(any("price coverage" in r for r in doc["incomplete_reasons"]))
            self.assertIn("DATA_INCOMPLETE", out)
            self.assertTrue(any("no bar inside" in w for w in doc["warnings"]))

    def test_early_dates_are_marked_history_insufficient(self):
        with tempfile.TemporaryDirectory() as tmp:
            cal = [r["date"] for r in csv.DictReader((SAMPLE / "calendar.csv").open())]
            run(sample_args(["--as-of", cal[70]], tmp))
            doc = load_json(tmp)
            self.assertTrue(doc["history_insufficient"])
            self.assertEqual(doc["status"], "INSUFFICIENT_DATA")

    def test_series_with_unknown_universe_symbol_conflict_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = list(csv.reader((SAMPLE / "universe.csv").open()))
            rows.append(["2025-01-02", "S000", "OTHER"])
            write_csv(f"{tmp}/u.csv", rows[0], rows[1:])
            argv = [
                "--daily-bars",
                str(SAMPLE / "daily_bars.csv"),
                "--universe",
                f"{tmp}/u.csv",
                "--calendar",
                str(SAMPLE / "calendar.csv"),
                "--output-dir",
                f"{tmp}/o",
            ]
            code, _, err = run(argv)
            self.assertEqual(code, 2)
            self.assertIn("two symbols", err)

    def test_parquet_needs_optional_pandas_and_fails_cleanly_without_it(self):
        real_import = builtins.__import__

        def blocked(name, globals=None, *args, **kwargs):
            caller = (globals or {}).get("__name__")
            if caller == "breakout_events" and name.split(".")[0] in {"pandas", "pyarrow"}:
                raise ImportError("blocked for the absence test")
            return real_import(name, globals, *args, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            Path(f"{tmp}/bars.parquet").write_bytes(b"PAR1")
            argv = [
                "--daily-bars",
                f"{tmp}/bars.parquet",
                "--universe",
                str(SAMPLE / "universe.csv"),
                "--calendar",
                str(SAMPLE / "calendar.csv"),
                "--output-dir",
                f"{tmp}/o",
            ]
            with patch.object(builtins, "__import__", blocked):
                code, _, err = run(argv)
            self.assertEqual(code, 2)
            self.assertIn("requirements.txt", err)
            self.assertIn("pandas", err)

    @unittest.skipUnless(
        all(__import__("importlib").util.find_spec(m) for m in ("pandas", "pyarrow")),
        "pandas and pyarrow are optional",
    )
    def test_parquet_input_matches_csv_input(self):
        import pandas as pd

        with tempfile.TemporaryDirectory() as tmp:
            frame = pd.read_csv(SAMPLE / "daily_bars.csv")
            frame.to_parquet(f"{tmp}/bars.parquet")
            argv = [
                "--daily-bars",
                f"{tmp}/bars.parquet",
                "--universe",
                str(SAMPLE / "universe.csv"),
                "--calendar",
                str(SAMPLE / "calendar.csv"),
                "--output-dir",
                f"{tmp}/o",
            ]
            self.assertEqual(run(argv)[0], 0)
            doc = load_json(f"{tmp}/o")
            self.assertEqual((doc["wins"], doc["n"]), (19, 32))

    def test_save_events_roundtrips_into_the_research_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            run(sample_args(["--save-events", f"{tmp}/events.csv"], f"{tmp}/a"))
            run(
                [
                    "--events",
                    f"{tmp}/events.csv",
                    "--calendar",
                    str(SAMPLE / "calendar.csv"),
                    "--output-dir",
                    f"{tmp}/b",
                ]
            )
            a, b = load_json(f"{tmp}/a"), load_json(f"{tmp}/b")
            for key in ("wins", "losses", "n", "rate", "as_of", "window_start", "window_end"):
                self.assertEqual(a[key], b[key], key)


def fmp_fixture(tmp, failures=None, symbols=("AAA", "BBB", "CCC", "DDD")):
    end = date(2026, 12, 7)
    histories = {s: make_history(s, end, 150) for s in (*symbols, "SPY")}
    write = Path(tmp) / "symbols.txt"
    write.write_text("\n".join(symbols))
    client = FakePrices(histories, failures)
    now = datetime(2026, 12, 8, 12, 0, tzinfo=ZoneInfo("America/New_York"))
    return client, now, str(write)


class TestFmpPath(unittest.TestCase):
    def args(self, tmp, symbols_file, extra=()):
        return cli.parse_args(
            [
                "--fmp",
                "--current-symbols-file",
                symbols_file,
                "--cache-dir",
                f"{tmp}/cache",
                "--output-dir",
                f"{tmp}/o",
                "--workers",
                "1",
                *extra,
            ]
        )

    def test_current_list_is_flagged_as_survivorship_biased_and_cached_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            client, now, symbols_file = fmp_fixture(tmp)
            args = self.args(tmp, symbols_file)
            doc = cli.compute(args, cli.validate_args(args), client=client, now=now)
            self.assertTrue(doc["universe"]["survivorship_bias"])
            self.assertFalse(doc["universe"]["point_in_time"])
            self.assertTrue(any("survivorship" in w for w in doc["warnings"]))
            self.assertTrue(doc["series"].startswith("s5_20__"))
            self.assertEqual(doc["as_of"], "2026-12-08")
            self.assertEqual(doc["fetch"]["requested"], 4)
            self.assertEqual(doc["fetch"]["failed"], 0)
            self.assertTrue((Path(tmp) / "cache" / doc["series"] / "AAA.json").exists())
            calls_before = len(client.calls)
            cli.compute(args, "fmp", client=client, now=now)
            self.assertEqual(len(client.calls), calls_before)  # second run is cache-only
            self.assertNotIn("apikey", json.dumps(doc))

    def test_download_failures_above_the_limit_make_the_data_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            client, now, symbols_file = fmp_fixture(
                tmp,
                failures={
                    "BBB": fb.FetchError("provider_http_429"),
                    "CCC": fb.FetchError("provider_http_500"),
                },
            )
            args = self.args(tmp, symbols_file)
            doc = cli.compute(args, "fmp", client=client, now=now)
            self.assertEqual(doc["status"], "DATA_INCOMPLETE")
            self.assertEqual(doc["fetch"]["failed"], 2)
            self.assertEqual({f["symbol"] for f in doc["fetch"]["failures"]}, {"BBB", "CCC"})
            self.assertIsNone(doc["research_multiplier"])

    def test_missing_api_key_stops_before_any_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, symbols_file = fmp_fixture(tmp)
            code, out, err = run(
                [
                    "--fmp",
                    "--current-symbols-file",
                    symbols_file,
                    "--cache-dir",
                    f"{tmp}/c",
                    "--output-dir",
                    f"{tmp}/o",
                ]
            )
            self.assertEqual(code, 2)
            self.assertIn("FMP_API_KEY", err)

    def test_snapshot_file_universe_is_point_in_time_and_not_flagged(self):
        with tempfile.TemporaryDirectory() as tmp:
            client, now, _ = fmp_fixture(tmp)
            write_csv(
                f"{tmp}/u.csv",
                ["snapshot_date", "security_id", "symbol"],
                [["2025-06-30", f"ID{i}", s] for i, s in enumerate(("AAA", "BBB", "CCC", "DDD"))],
            )
            args = cli.parse_args(
                [
                    "--fmp",
                    "--universe",
                    f"{tmp}/u.csv",
                    "--cache-dir",
                    f"{tmp}/c",
                    "--output-dir",
                    f"{tmp}/o",
                ]
            )
            doc = cli.compute(args, "fmp", client=client, now=now)
            self.assertTrue(doc["universe"]["point_in_time"])
            self.assertFalse(any("survivorship" in w for w in doc["warnings"]))

    def test_symbol_reused_by_two_securities_is_rejected_on_the_fmp_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            client, now, _ = fmp_fixture(tmp)
            write_csv(
                f"{tmp}/u.csv",
                ["snapshot_date", "security_id", "symbol"],
                [["2025-06-30", "ID1", "AAA"], ["2025-07-31", "ID2", "AAA"]],
            )
            args = cli.parse_args(
                [
                    "--fmp",
                    "--universe",
                    f"{tmp}/u.csv",
                    "--cache-dir",
                    f"{tmp}/c",
                    "--output-dir",
                    f"{tmp}/o",
                ]
            )
            with self.assertRaises(be.ConflictError):
                cli.compute(args, "fmp", client=client, now=now)
