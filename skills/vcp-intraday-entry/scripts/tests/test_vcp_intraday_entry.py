import json
import subprocess
import sys
import unittest
from datetime import timedelta

import vcpi_fixtures as fixture

packet = fixture.packet
SCRIPT = fixture.SCRIPT


class EntryTests(unittest.TestCase):
    mod = fixture.mod

    def test_boundary_volume_and_close_confirm_only(self):
        p, _, _ = packet()
        out = self.mod.evaluate(p)
        self.assertEqual(out["status"], "CONFIRMED")
        self.assertEqual(out["rvol"], 1.5)
        self.assertEqual(out["reference_sessions"], 20)
        self.assertFalse(out["order_submitted"])
        self.assertNotIn("fill_price", out)

    def test_exact_sixty_percent_threshold_is_inclusive(self):
        p, _, _ = packet()
        p["bars"][-1].update(open=99.99, low=99.99, high=100.04, close=100.02)
        self.assertEqual(self.mod.evaluate(p)["status"], "CONFIRMED")
        p["bars"][-1]["high"] = 100.05
        self.assertEqual(self.mod.evaluate(p)["status"], "WAIT")

    def test_different_utc_offsets_during_reference_window(self):
        p, op, _ = packet("2025-03-10")
        self.assertEqual(op.hour, 13)
        self.assertTrue(any(row["start"][11:16] == "14:30" for row in p["bars"][:-1]))
        self.assertEqual(self.mod.evaluate(p)["status"], "CONFIRMED")

    def test_incomplete_and_future_bar_never_confirm(self):
        p, op, _ = packet()
        p["as_of"] = (op + timedelta(minutes=4, seconds=59)).isoformat()
        self.assertEqual(self.mod.evaluate(p)["status"], "WAIT")

    def test_missing_reference_is_not_weak_volume_or_silently_backfilled(self):
        p, _, _ = packet()
        p["bars"].pop(2)
        self.assertEqual(self.mod.evaluate(p)["status"], "DATA_INSUFFICIENT")

    def test_premarket_bars_do_not_count(self):
        p, op, _ = packet()
        p["bars"][-1]["start"] = (op - timedelta(minutes=5)).isoformat()
        self.assertEqual(self.mod.evaluate(p)["status"], "DATA_INSUFFICIENT")

    def test_plan_frozen_after_open_is_rejected(self):
        p, op, _ = packet()
        p["frozen_at"] = op.isoformat()
        with self.assertRaisesRegex(ValueError, "frozen_at"):
            self.mod.evaluate(p)

    def test_prior_low_touch_blocks(self):
        p, _, _ = packet()
        p["bars"][-1]["low"] = 96
        self.assertEqual(self.mod.evaluate(p)["status"], "INVALIDATED")

    def test_wick_and_opening_gap_are_not_crosses(self):
        for change in ({"close": 100}, {"open": 100.25}):
            with self.subTest(change=change):
                p, _, _ = packet()
                p["bars"][-1].update(change)
                self.assertEqual(self.mod.evaluate(p)["status"], "WAIT")

    def test_replay_does_not_use_next_open_before_next_bar_is_completed(self):
        p, op, _ = packet()
        p["bars"].append(
            dict(
                start=(op + timedelta(minutes=5)).isoformat(),
                open=101,
                high=102,
                low=100,
                close=101,
                volume=99,
            )
        )
        self.assertNotIn("modeled_fill", self.mod.evaluate(p, mode="replay"))
        p["as_of"] = (op + timedelta(minutes=10)).isoformat()
        self.assertEqual(self.mod.evaluate(p, mode="replay")["status"], "REPLAY_ELIGIBLE")
        p["bars"][-1].update(open=102, high=103)
        self.assertEqual(self.mod.evaluate(p, mode="replay")["status"], "SKIP")

    def test_live_never_models_fill_from_bar(self):
        p, op, _ = packet()
        p["bars"].append(
            dict(
                start=(op + timedelta(minutes=5)).isoformat(),
                open=101,
                high=102,
                low=100,
                close=101,
                volume=99,
            )
        )
        p["as_of"] = (op + timedelta(minutes=10)).isoformat()
        self.assertEqual(self.mod.evaluate(p)["status"], "EXPIRED")

    def test_last_bar_early_close_cannot_trigger_new_entry(self):
        p, op, cl = packet()
        p["as_of"] = cl.isoformat()
        p["bars"].pop()
        for j in range(42):
            p["bars"].append(
                dict(
                    start=(op + timedelta(minutes=5 * j)).isoformat(),
                    open=99,
                    high=101,
                    low=99,
                    close=100.5 if j == 41 else 99,
                    volume=150,
                )
            )
        self.assertEqual(self.mod.evaluate(p)["status"], "SKIP")

    def test_zero_volume_median_and_duplicate_conflict_fail_closed(self):
        p, _, _ = packet()
        for b in p["bars"][:-1]:
            b["volume"] = 0
        self.assertEqual(self.mod.evaluate(p)["status"], "DATA_INSUFFICIENT")
        p["bars"].append(dict(p["bars"][-1], volume=200))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.mod.evaluate(p)

    def test_bad_input_reports_error_without_traceback(self):
        run = subprocess.run(
            [sys.executable, str(SCRIPT), "--input", "-"],
            input="{}",
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 2)
        self.assertEqual(json.loads(run.stderr)["status"], "INVALID_INPUT")
        self.assertNotIn("Traceback", run.stderr)
