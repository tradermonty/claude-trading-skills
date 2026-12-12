"""Numerical and input-contract tests for complete-universe RS ranking."""

import contextlib
import copy
import csv
import importlib.util
import io
import json
import math
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "rank_rs.py"
spec = importlib.util.spec_from_file_location("rank_rs", SCRIPT)
rs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rs)


def days(n=253):
    values = []
    current = date(2025, 1, 2)
    while len(values) < n:
        if current.weekday() < 5:
            values.append(current.isoformat())
        current += timedelta(days=1)
    return values


def snapshot(growth=None, n=253):
    growth = growth or {"LOW": 0.0, "MID": 0.001, "HIGH": 0.002}
    calendar = days(n)
    prices = {}
    for symbol, g in {"SPY": 0.0005, **growth}.items():
        prices[symbol] = [
            {"date": day, "close": 100 * (1 + g) ** i, "volume": 1000}
            for i, day in enumerate(calendar)
        ]
    return {
        "schema_version": 1,
        "as_of": calendar[-1],
        "benchmark": "SPY",
        "price_basis": "split_adjusted",
        "data_source": "synthetic test fixture",
        "universe": {
            "name": "Synthetic test",
            "symbols": list(growth),
            "membership_as_of": calendar[-1],
            "point_in_time": False,
            "complete": True,
        },
        "prices": prices,
        "metadata": {},
        "fetch_errors": [],
    }


class NumericalTests(unittest.TestCase):
    def test_weighted_formula_and_excess(self):
        result = rs.rank_snapshot(snapshot())
        high = result["ranking"][0]
        expected = sum(
            ((1.002**n) - 1) * 100 * w for n, w in ((63, 0.4), (126, 0.2), (189, 0.2), (252, 0.2))
        )
        bench = sum(
            ((1.0005**n) - 1) * 100 * w for n, w in ((63, 0.4), (126, 0.2), (189, 0.2), (252, 0.2))
        )
        self.assertEqual(high["symbol"], "HIGH")
        self.assertAlmostEqual(high["weighted_return_pct"], expected, places=10)
        self.assertAlmostEqual(high["weighted_excess_pp"], expected - bench, places=10)

    def test_63_intervals_needs_64_prices(self):
        data = snapshot({"ONE": 0.0}, n=64)
        for i, row in enumerate(data["prices"]["ONE"]):
            row["close"] = 100 + i
        result = rs.rank_snapshot(data, method="3m")
        self.assertAlmostEqual(result["ranking"][0]["weighted_return_pct"], 63)
        self.assertEqual(result["settings"]["required_bars"], 64)
        data["prices"]["ONE"].pop(0)
        self.assertEqual(rs.rank_snapshot(data, method="3m")["coverage"]["ranked"], 0)

    def test_true_percentiles(self):
        result = rs.rank_snapshot(snapshot())
        self.assertEqual([r["rank"] for r in result["ranking"]], [1, 2, 3])
        self.assertEqual([r["rs_percentile"] for r in result["ranking"]], [100, 50, 0])

    def test_ties_use_competition_rank_and_midrank(self):
        result = rs.rank_snapshot(snapshot({"A": 0.002, "B": 0.002, "C": 0}))
        self.assertEqual([r["rank"] for r in result["ranking"]], [1, 1, 3])
        self.assertEqual([r["rs_percentile"] for r in result["ranking"]], [75, 75, 0])
        equal = rs.rank_snapshot(snapshot({"A": 0.002, "B": 0.002, "C": 0.002}))
        self.assertEqual([r["rs_percentile"] for r in equal["ranking"]], [50, 50, 50])

    def test_single_stock_percentile_is_unknown(self):
        result = rs.rank_snapshot(snapshot({"ONLY": 0.001}))
        self.assertIsNone(result["ranking"][0]["rs_percentile"])
        self.assertTrue(any("single stock" in item for item in result["warnings"]))

    def test_display_filter_preserves_population_rank(self):
        data = snapshot()
        for row in data["prices"]["HIGH"]:
            row["close"] *= 0.01
        base = rs.rank_snapshot(data)
        filtered = rs.rank_snapshot(data, min_price=50, min_percentile=40)
        self.assertEqual(len(filtered["ranking"]), 3)
        self.assertEqual([r["symbol"] for r in filtered["selected"]], ["MID"])
        self.assertEqual(filtered["selected"][0]["rank"], 2)
        self.assertEqual(filtered["selected"][0]["rs_percentile"], 50)
        self.assertEqual(
            [(r["symbol"], r["rank"]) for r in base["ranking"]],
            [(r["symbol"], r["rank"]) for r in filtered["ranking"]],
        )

    def test_top_is_only_display_limit(self):
        result = rs.rank_snapshot(snapshot(), top=1)
        self.assertEqual(len(result["ranking"]), 3)
        self.assertEqual(len(result["selected"]), 1)
        self.assertEqual(sum(r["selected"] for r in result["ranking"]), 1)

    def test_top_limit_tie_is_disclosed(self):
        result = rs.rank_snapshot(snapshot({"A": 0.002, "B": 0.002, "C": 0}), top=1)
        self.assertTrue(any("splits a tied" in item for item in result["warnings"]))

    def test_benchmark_changes_excess_not_order(self):
        first = snapshot()
        second = copy.deepcopy(first)
        second["prices"]["SPY"] = [
            {**row, "close": 100 * 1.003**i} for i, row in enumerate(second["prices"]["SPY"])
        ]
        a, b = rs.rank_snapshot(first), rs.rank_snapshot(second)
        self.assertEqual(
            [(r["symbol"], r["rs_percentile"]) for r in a["ranking"]],
            [(r["symbol"], r["rs_percentile"]) for r in b["ranking"]],
        )
        self.assertNotEqual(
            a["ranking"][0]["weighted_excess_pp"], b["ranking"][0]["weighted_excess_pp"]
        )

    def test_strong_rank_can_have_negative_return(self):
        result = rs.rank_snapshot(snapshot({"A": -0.001, "B": -0.002, "C": -0.003}))
        self.assertEqual(result["ranking"][0]["rs_percentile"], 100)
        self.assertLess(result["ranking"][0]["weighted_return_pct"], 0)


class DataContractTests(unittest.TestCase):
    def test_missing_benchmark_is_global_failure(self):
        data = snapshot()
        del data["prices"]["SPY"]
        with self.assertRaises(rs.InputError):
            rs.rank_snapshot(data)

    def test_stale_benchmark_is_not_silently_used(self):
        data = snapshot(n=260)
        data["prices"]["SPY"].pop()
        with self.assertRaisesRegex(rs.InputError, "no bar on as_of"):
            rs.rank_snapshot(data)

    def test_invalid_benchmark_close_is_global_failure(self):
        data = snapshot()
        data["prices"]["SPY"][10]["close"] = None
        with self.assertRaises(rs.InputError):
            rs.rank_snapshot(data)

    def test_stale_stock_is_excluded(self):
        data = snapshot()
        data["prices"]["HIGH"].pop()
        result = rs.rank_snapshot(data)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(
            result["exclusions"], [{"symbol": "HIGH", "reason": "missing_as_of_price"}]
        )

    def test_missing_middle_session_not_compressed(self):
        data = snapshot(n=260)
        data["prices"]["HIGH"].pop(100)
        result = rs.rank_snapshot(data)
        self.assertTrue(result["exclusions"][0]["reason"].startswith("missing_required_sessions"))

    def test_short_history_excluded_without_weight_renormalization(self):
        data = snapshot()
        data["prices"]["HIGH"] = data["prices"]["HIGH"][-64:]
        full = rs.rank_snapshot(data)
        short = rs.rank_snapshot(data, method="3m")
        self.assertEqual(full["coverage"]["ranked"], 2)
        self.assertEqual(short["coverage"]["ranked"], 3)
        high = next(r for r in short["ranking"] if r["symbol"] == "HIGH")
        self.assertIsNone(high["periods"]["12m"]["return_pct"])
        self.assertIsNone(high["diagnostics"]["sma200"])

    def test_invalid_stock_prices_exclude_stock(self):
        for value in (None, True, 0, -1, math.nan, math.inf, "100"):
            with self.subTest(value=value):
                data = snapshot()
                data["prices"]["HIGH"][100]["close"] = value
                result = rs.rank_snapshot(data)
                self.assertEqual(result["coverage"]["ranked"], 2)
                self.assertTrue(
                    result["exclusions"][0]["reason"].startswith("invalid_required_close")
                )

    def test_duplicates_rejected_for_stock_and_benchmark(self):
        data = snapshot()
        data["prices"]["HIGH"].append(dict(data["prices"]["HIGH"][100]))
        self.assertTrue(
            rs.rank_snapshot(data)["exclusions"][0]["reason"].startswith("duplicate_price_date")
        )
        data["prices"]["SPY"].append(dict(data["prices"]["SPY"][100]))
        with self.assertRaises(rs.InputError):
            rs.rank_snapshot(data)

    def test_invalid_and_mixed_basis(self):
        for basis in ("raw", "unknown", None):
            data = snapshot()
            data["price_basis"] = basis
            with self.assertRaises(rs.InputError):
                rs.rank_snapshot(data)
        data = snapshot()
        data["metadata"]["HIGH"] = {"price_basis": "total_return"}
        self.assertEqual(rs.rank_snapshot(data)["exclusions"][0]["reason"], "mixed_price_basis")
        data["metadata"]["SPY"] = {"price_basis": "total_return"}
        with self.assertRaises(rs.InputError):
            rs.rank_snapshot(data)

    def test_incomplete_roster_is_partial(self):
        data = snapshot()
        data["universe"]["complete"] = False
        result = rs.rank_snapshot(data)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["coverage"]["ranked_pct"], 100)
        self.assertIn("PARTIAL", rs.report_markdown(result))

    def test_missing_stock_does_not_disappear_from_denominator(self):
        data = snapshot()
        data["universe"]["symbols"].append("MISSING")
        result = rs.rank_snapshot(data)
        self.assertEqual(result["coverage"]["requested"], 4)
        self.assertEqual(result["coverage"]["ranked_pct"], 75)
        self.assertEqual(result["exclusions"][0]["symbol"], "MISSING")

    def test_future_prices_ignored_without_lookahead(self):
        data = snapshot()
        expected = rs.rank_snapshot(data)
        for bars in data["prices"].values():
            bars.append({"date": "2099-01-01", "close": 1e9})
        result = rs.rank_snapshot(data)
        self.assertEqual(
            [r["weighted_return_pct"] for r in expected["ranking"]],
            [r["weighted_return_pct"] for r in result["ranking"]],
        )
        self.assertEqual(sum(result["future_bars_ignored_by_symbol"].values()), 4)

    def test_roster_deduplication_and_benchmark_exclusion(self):
        data = snapshot()
        data["universe"]["symbols"] += ["high", "SPY"]
        result = rs.rank_snapshot(data)
        self.assertEqual(result["coverage"]["duplicate_entries_removed"], 1)
        self.assertTrue(result["coverage"]["benchmark_removed_from_roster"])
        self.assertEqual(result["coverage"]["requested"], 3)

    def test_bad_volume_not_used_for_ranking(self):
        data = snapshot()
        data["prices"]["HIGH"][-1]["volume"] = math.nan
        result = rs.rank_snapshot(data)
        self.assertEqual(result["status"], "complete")
        self.assertIsNone(result["ranking"][0]["diagnostics"]["avg_volume20"])

    def test_unavailable_technical_field_does_not_pass_filter(self):
        data = snapshot(n=64)
        result = rs.rank_snapshot(data, method="3m", above_sma200=True)
        self.assertEqual(result["coverage"]["ranked"], 3)
        self.assertEqual(result["coverage"]["displayed"], 0)

    def test_point_in_time_cannot_use_future_membership(self):
        data = snapshot()
        data["universe"].update(point_in_time=True, membership_as_of="2099-01-01")
        with self.assertRaises(rs.InputError):
            rs.rank_snapshot(data)

    def test_invalid_options(self):
        for options in (
            {"top": 0},
            {"top": True},
            {"method": "unknown"},
            {"min_percentile": 101},
            {"min_price": -1},
            {"min_excess_pp": math.nan},
        ):
            with self.subTest(options=options), self.assertRaises(rs.InputError):
                rs.rank_snapshot(snapshot(), **options)


class OutputTests(unittest.TestCase):
    def test_reports_contain_all_rows_and_escape_metadata(self):
        data = snapshot()
        data["metadata"]["HIGH"] = {"name": "=formula|<script>"}
        result = rs.rank_snapshot(data, top=1)
        with tempfile.TemporaryDirectory() as folder:
            paths = rs.write_outputs(result, folder)
            self.assertEqual(len(paths), 4)
            self.assertTrue(all(Path(p).is_file() for p in paths.values()))
            rows = list(csv.DictReader(io.StringIO(Path(paths["rs_ranking.csv"]).read_text())))
            self.assertEqual(len(rows), 3)
            self.assertTrue(rows[0]["name"].startswith("'="))
            self.assertEqual(Path(paths["watchlist.txt"]).read_text(), "HIGH\n")
            report = Path(paths["rs_report.md"]).read_text()
            self.assertNotIn("<script>", report)
            self.assertIn("\\|", report)

    def test_fatal_cli_preserves_success_and_writes_error(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            input_path = root / "input.json"
            input_path.write_text(json.dumps(snapshot()))
            args = [
                sys.executable,
                str(SCRIPT),
                "--input",
                str(input_path),
                "--output-dir",
                str(root / "reports"),
            ]
            first = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            before = (root / "reports" / "rs_ranking.json").read_bytes()
            data = snapshot()
            del data["prices"]["SPY"]
            input_path.write_text(json.dumps(data))
            failed = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(failed.returncode, 2)
            self.assertEqual((root / "reports" / "rs_ranking.json").read_bytes(), before)
            self.assertTrue((root / "reports" / "rs_error.json").exists())
            input_path.write_text(json.dumps(snapshot()))
            again = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(again.returncode, 0)
            self.assertFalse((root / "reports" / "rs_error.json").exists())

    def test_staging_failure_does_not_replace_any_previous_report(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rs.write_outputs(rs.rank_snapshot(snapshot()), root)
            before = {name: (root / name).read_bytes() for name in rs.OUTPUT_NAMES}
            atomic_text = rs._atomic_text

            def fail_staging(path, content):
                if path.parent.name.startswith(".rs-publish-") and path.name == "rs_report.md":
                    raise OSError("simulated staging failure")
                return atomic_text(path, content)

            updated = snapshot({"LOW": 0.004, "MID": 0.001, "HIGH": 0.002})
            with (
                patch.object(rs, "load_snapshot", return_value=updated),
                patch.object(rs, "_atomic_text", side_effect=fail_staging),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                status = rs.main(["--input", "unused.json", "--output-dir", folder])
            self.assertEqual(status, 2)
            self.assertEqual({name: (root / name).read_bytes() for name in rs.OUTPUT_NAMES}, before)
            error = json.loads((root / "rs_error.json").read_text())
            self.assertTrue(error["previous_reports_preserved"])
            self.assertFalse(error["new_ranking_published"])
            self.assertFalse(error["outputs_may_be_mixed"])
            self.assertEqual(list(root.glob(".rs-publish-*")), [])

    def test_later_publication_failure_rolls_back_earlier_replacements(self):
        for preexisting in (False, True):
            with self.subTest(preexisting=preexisting), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                if preexisting:
                    rs.write_outputs(rs.rank_snapshot(snapshot()), root)
                before = (
                    {name: (root / name).read_bytes() for name in rs.OUTPUT_NAMES}
                    if preexisting
                    else {}
                )
                replace = rs.os.replace
                published = []

                def fail_publication(
                    source, target, root=root, published=published, replace=replace
                ):
                    source, target = Path(source), Path(target)
                    if target.parent == root and source.name == target.name:
                        if target.name == "rs_report.md":
                            raise OSError("simulated publication failure")
                        published.append(target.name)
                    return replace(source, target)

                updated = snapshot({"LOW": 0.004, "MID": 0.001, "HIGH": 0.002})
                with (
                    patch.object(rs, "load_snapshot", return_value=updated),
                    patch.object(rs.os, "replace", side_effect=fail_publication),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    status = rs.main(["--input", "unused.json", "--output-dir", folder])
                self.assertEqual(status, 2)
                self.assertEqual(published, ["rs_ranking.csv"])
                if preexisting:
                    self.assertEqual(
                        {name: (root / name).read_bytes() for name in rs.OUTPUT_NAMES}, before
                    )
                else:
                    self.assertFalse(any((root / name).exists() for name in rs.OUTPUT_NAMES))
                error = json.loads((root / "rs_error.json").read_text())
                self.assertTrue(error["previous_reports_preserved"])
                self.assertFalse(error["new_ranking_published"])
                self.assertFalse(error["outputs_may_be_mixed"])
                self.assertEqual(list(root.glob(".rs-publish-*")), [])

    def test_failed_rollback_retains_recovery_files_and_reports_mixed_outputs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            rs.write_outputs(rs.rank_snapshot(snapshot()), root)
            before = {name: (root / name).read_bytes() for name in rs.OUTPUT_NAMES}
            (root / "rs_error.json").write_text('{"old_error":true}')
            replace, unlink = rs.os.replace, Path.unlink

            def fail_json_rollback(source, target):
                source, target = Path(source), Path(target)
                if source.name == "previous-rs_ranking.json" and target.parent == root:
                    raise OSError("simulated rollback failure")
                return replace(source, target)

            def fail_error_cleanup(path, *args, **kwargs):
                if path == root / "rs_error.json":
                    raise OSError("simulated stale-error cleanup failure")
                return unlink(path, *args, **kwargs)

            updated = snapshot({"LOW": 0.004, "MID": 0.001, "HIGH": 0.002})
            stderr = io.StringIO()
            with (
                patch.object(rs, "load_snapshot", return_value=updated),
                patch.object(rs.os, "replace", side_effect=fail_json_rollback),
                patch.object(Path, "unlink", new=fail_error_cleanup),
                contextlib.redirect_stderr(stderr),
            ):
                status = rs.main(["--input", "unused.json", "--output-dir", folder])
            self.assertEqual(status, 2)
            error = json.loads((root / "rs_error.json").read_text())
            self.assertFalse(error["previous_reports_preserved"])
            self.assertTrue(error["new_ranking_published"])
            self.assertTrue(error["outputs_may_be_mixed"])
            self.assertEqual(error["rollback_failed_outputs"], ["rs_ranking.json"])
            recovery = Path(error["recovery_directory"])
            self.assertEqual(
                (recovery / "previous-rs_ranking.json").read_bytes(), before["rs_ranking.json"]
            )
            self.assertNotEqual((root / "rs_ranking.json").read_bytes(), before["rs_ranking.json"])
            for name in rs.OUTPUT_NAMES:
                if name != "rs_ranking.json":
                    self.assertEqual((root / name).read_bytes(), before[name])
            self.assertIn("Do not use this output set", stderr.getvalue())
            self.assertNotIn("previous reports, if any, are preserved", stderr.getvalue())

    def test_require_complete_partial_exit(self):
        with tempfile.TemporaryDirectory() as folder:
            data = snapshot()
            data["universe"]["symbols"].append("MISSING")
            path = Path(folder) / "input.json"
            path.write_text(json.dumps(data))
            completed = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    "--input",
                    str(path),
                    "--output-dir",
                    str(Path(folder) / "out"),
                    "--require-complete",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(completed.returncode, 2)
            report = json.loads((Path(folder) / "out" / "rs_ranking.json").read_text())
            self.assertEqual(report["status"], "partial")

    def test_duplicate_json_and_nan_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            for content in ('{"a":1,"a":2}', '{"value":NaN}'):
                path.write_text(content)
                with self.assertRaises(rs.InputError):
                    rs.load_snapshot(path)

    def test_provenance_secrets_redacted(self):
        data = snapshot()
        data["provenance"] = {
            "api_key": "secret",  # pragma: allowlist secret
            "url": "https://example.org?apikey=secret&symbol=SPY",
        }
        result = rs.rank_snapshot(data)
        self.assertNotIn("secret", json.dumps(result))


class MaintainerRegressionTests(unittest.TestCase):
    def test_zero_ranked_stocks_exit_nonzero_with_reason(self):
        empty = snapshot()
        for symbol in ("LOW", "MID", "HIGH"):
            del empty["prices"][symbol]
        with tempfile.TemporaryDirectory() as folder:
            err = io.StringIO()
            with (
                patch.object(rs, "load_snapshot", return_value=empty),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(err),
            ):
                status = rs.main(["--input", "unused.json", "--output-dir", folder])
            self.assertEqual(status, 1)
            self.assertIn("ZERO_RESULT_REASON=no_rankable_stocks", err.getvalue())
            self.assertTrue((Path(folder) / "rs_ranking.json").exists())

    def test_negative_zero_is_formatted_without_sign(self):
        self.assertEqual(rs._format(-0.0001), "0.00")
        self.assertEqual(rs._format(-0.005, 2), "-0.01")
        self.assertEqual(rs._format(None), "N/A")


class FetchErrorAttributionTests(unittest.TestCase):
    def test_exclusion_carries_fetch_error_and_report_shows_it(self):
        snap = snapshot()
        del snap["prices"]["LOW"]
        snap["fetch_errors"] = [{"symbol": "LOW", "reason": "provider_http_402"}]
        result = rs.rank_snapshot(snap)
        self.assertEqual(
            result["exclusions"],
            [
                {
                    "symbol": "LOW",
                    "reason": "missing_price_history",
                    "fetch_error": "provider_http_402",
                }
            ],
        )
        report = rs.report_markdown(result)
        self.assertIn("| LOW | missing_price_history | provider_http_402 |", report)

    def test_data_quality_exclusion_has_no_fetch_error(self):
        snap = snapshot()
        snap["prices"]["LOW"] = snap["prices"]["LOW"][-100:]
        result = rs.rank_snapshot(snap)
        self.assertNotIn("fetch_error", result["exclusions"][0])
        self.assertIn(
            "| LOW | insufficient_history:need_253_bars | - |", rs.report_markdown(result)
        )


if __name__ == "__main__":
    unittest.main()
