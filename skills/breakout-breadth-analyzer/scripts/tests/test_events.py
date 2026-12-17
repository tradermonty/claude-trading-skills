"""Detection of 63-session high-update events from daily bars and universe snapshots."""

import math
import random
import unittest

import breakout_events as be
import pytest
from bbr_helpers import bar_rows, detect, flat_then, rising, snapshot, weekdays

CAL = weekdays(130)
N = len(CAL)


def positions(events):
    index = {d: i for i, d in enumerate(CAL)}
    return [index[e.signal] for e in events]


def one_security(closes, highs=None, opens=None, sid="A", symbol="AAA", skip=(), cal=CAL):
    rows = bar_rows(sid, symbol, cal, opens=opens, highs=highs, closes=closes, skip=skip)
    return detect(rows, [snapshot(cal[0], {sid: symbol})], cal)


class TestDetectionRule(unittest.TestCase):
    def test_exactly_63_prior_bars_required(self):
        closes, highs = flat_then(N, 63)
        self.assertEqual(positions(one_security(closes, highs).events), [63])
        closes, highs = flat_then(N, 62)
        self.assertEqual(one_security(closes, highs).events, [])

    def test_equal_to_prior_high_is_not_a_breakout(self):
        closes = [10.0] * N
        closes[70] = 10.0
        self.assertEqual(one_security(closes, [10.0] * N).events, [])
        closes[70] = 10.0001
        highs = [10.0] * N
        highs[70] = 10.0001
        events = one_security(closes, highs).events
        self.assertEqual(positions(events), [70])
        self.assertEqual(events[0].pivot, 10.0)

    def test_close_above_prior_high_is_detected_with_pivot(self):
        closes, highs = flat_then(N, 80, level=10.0, close_value=10.5)
        event = one_security(closes, highs).events[0]
        self.assertEqual((event.close, event.pivot), (10.5, 10.0))

    def test_signal_day_high_is_excluded_from_its_own_pivot_but_counts_afterwards(self):
        closes = [10.0] * N
        highs = [10.0] * N
        closes[70], highs[70] = 11.0, 12.0  # high above close on the signal day
        closes[71], highs[71] = 11.5, 11.5  # below day 70's high of 12
        events = one_security(closes, highs).events
        self.assertEqual(positions(events), [70])
        self.assertEqual(events[0].pivot, 10.0)

    def test_gap_inside_the_63_bar_window_blocks_the_signal(self):
        closes, highs = flat_then(N, 63)
        self.assertEqual(one_security(closes, highs, skip=(30,)).events, [])
        closes, highs = flat_then(N, 94)
        self.assertEqual(positions(one_security(closes, highs, skip=(30,)).events), [94])

    def test_non_finite_close_makes_the_high_unusable(self):
        closes, highs = flat_then(N, 63)
        closes[50] = float("nan")
        self.assertEqual(one_security(closes, highs).events, [])

    def test_missing_bars_are_not_closed_up(self):
        # Removing a bar must not shift later signals one session earlier.
        closes, highs = flat_then(N, 64)
        events = one_security(closes, highs, skip=(10,)).events
        self.assertEqual(events, [])  # 63 sessions are not clean until after position 73

    def test_non_positive_close_never_signals(self):
        closes = [-5.0] * N
        highs = [-6.0] * N
        self.assertEqual(one_security(closes, highs).events, [])


class TestCooldown(unittest.TestCase):
    def test_day_19_rejected_day_20_adopted(self):
        closes, highs = rising(N)
        events = one_security(closes, highs).events
        self.assertEqual(positions(events), [63, 83, 103, 123])
        self.assertNotIn(82, positions(events))

    def test_skipped_signals_do_not_restart_the_clock(self):
        closes, highs = rising(N)
        stats = one_security(closes, highs).stats
        self.assertGreater(stats["cooldown_skipped"], 0)
        # 83 is exactly 20 after 63 even though 64..82 also signalled.
        self.assertIn(83, positions(one_security(closes, highs).events))

    def test_ticker_change_keeps_one_security_series(self):
        closes, highs = rising(N)
        rows = bar_rows("A", "OLD", CAL, highs=highs, closes=closes)
        snaps = [snapshot(CAL[0], {"A": "OLD"}), snapshot(CAL[75], {"A": "NEW"})]
        events = detect(rows, snaps, CAL).events
        self.assertEqual(positions(events)[:2], [63, 83])
        self.assertEqual([e.symbol for e in events[:2]], ["OLD", "NEW"])

    def test_ticker_reuse_by_another_security_is_independent(self):
        closes, highs = rising(N)
        rows = bar_rows("A", "ABC", CAL, highs=highs, closes=closes)
        rows += bar_rows("B", "ABC", CAL, highs=highs, closes=closes)
        snaps = [snapshot(CAL[0], {"A": "ABC"}), snapshot(CAL[75], {"B": "ABC"})]
        events = detect(rows, snaps, CAL).events
        self.assertEqual(
            [(e.security, p) for e, p in zip(events, positions(events))][:2], [("A", 63), ("B", 76)]
        )

    def test_one_symbol_on_two_securities_in_a_snapshot_is_an_error(self):
        with pytest.raises(be.ConflictError):
            be.load_universe(
                [
                    {"snapshot_date": "2024-01-01", "security_id": "A", "symbol": "ABC"},
                    {"snapshot_date": "2024-01-01", "security_id": "B", "symbol": "ABC"},
                ]
            )

    def test_signal_on_snapshot_date_belongs_to_the_previous_snapshot(self):
        closes, highs = rising(N)
        rows = bar_rows("A", "AAA", CAL, highs=highs, closes=closes)
        rows += bar_rows("B", "BBB", CAL)
        snaps = [snapshot(CAL[0], {"B": "BBB"}), snapshot(CAL[70], {"A": "AAA"})]
        events = [e for e in detect(rows, snaps, CAL).events if e.security == "A"]
        self.assertEqual(positions(events)[0], 71)

    def test_exit_and_reentry_keep_the_cooldown(self):
        closes, highs = rising(N)
        rows = bar_rows("A", "AAA", CAL, highs=highs, closes=closes)
        rows += bar_rows("B", "BBB", CAL)
        snaps = [
            snapshot(CAL[0], {"A": "AAA"}),
            snapshot(CAL[70], {"B": "BBB"}),
            snapshot(CAL[75], {"A": "AAA", "B": "BBB"}),
        ]
        events = [e for e in detect(rows, snaps, CAL).events if e.security == "A"]
        self.assertEqual(positions(events)[:2], [63, 83])  # 76 is only 13 after 63

    def test_event_is_still_tracked_after_leaving_the_universe(self):
        closes, highs = rising(N)
        rows = bar_rows("A", "AAA", CAL, highs=highs, closes=closes)
        rows += bar_rows("B", "BBB", CAL)
        snaps = [snapshot(CAL[0], {"A": "AAA"}), snapshot(CAL[65], {"B": "BBB"})]
        events = [e for e in detect(rows, snaps, CAL).events if e.security == "A"]
        self.assertEqual(positions(events), [63])
        self.assertEqual(events[0].c5, closes[68])


class TestPrices(unittest.TestCase):
    def test_buy_price_is_next_session_open_even_with_a_gap(self):
        closes, highs = flat_then(N, 70)
        opens = list(closes)
        opens[71] = 12.5
        event = one_security(closes, highs, opens=opens).events[0]
        self.assertEqual(event.open, 12.5)

    def test_missing_next_open_is_kept_as_nan_for_scoring(self):
        closes, highs = flat_then(N, 70)
        event = one_security(closes, highs, skip=(71,)).events[0]
        self.assertTrue(math.isnan(event.open))

    def test_confirmation_close_is_five_sessions_later(self):
        closes, highs = flat_then(N, 70)
        closes[75] = 13.0
        self.assertEqual(one_security(closes, highs).events[0].c5, 13.0)

    def test_event_without_a_next_session_is_not_adopted_and_does_not_start_cooldown(self):
        closes, highs = rising(84)
        cal = CAL[:84]
        self.assertEqual(
            positions(one_security(closes, highs, cal=cal).events), [63]
        )  # 83 is the last session
        closes, highs = rising(85)
        cal = CAL[:85]
        self.assertEqual(
            [CAL.index(e.signal) for e in one_security(closes, highs, cal=cal).events], [63, 83]
        )


class TestIncrementalAndOrder(unittest.TestCase):
    def build(self, n):
        cal = CAL[:n]
        rows = []
        for k in range(4):
            closes, highs = rising(n, start=10.0 + k, step=1.0 + 0.1 * k)
            rows += bar_rows(f"S{k}", f"T{k}", cal, highs=highs, closes=closes)
        snaps = [
            snapshot(cal[0], {f"S{k}": f"T{k}" for k in range(4)}),
            snapshot(cal[90], {f"S{k}": f"T{k}" for k in (0, 1, 2)}),
        ]
        return rows, snaps, cal

    @staticmethod
    def key(event):
        return (event.security, event.signal, event.symbol, event.close, event.pivot, event.open)

    def test_incremental_equals_full_recompute(self):
        rows, snaps, cal = self.build(130)
        full = detect(rows, snaps, cal)
        part_rows, _, part_cal = self.build(100)
        first = detect(part_rows, snaps, part_cal)
        second = be.detect_events(be.load_bars(rows), snaps, cal, first.state)
        merged = be.refresh_c5(first.events, be.load_bars(rows), cal) + second.events
        self.assertEqual(sorted(map(self.key, merged)), sorted(map(self.key, full.events)))
        self.assertEqual(
            sorted((e.security, e.signal, e.c5) for e in merged if not math.isnan(e.c5)),
            sorted((e.security, e.signal, e.c5) for e in full.events if not math.isnan(e.c5)),
        )

    def test_row_order_does_not_change_events(self):
        rows, snaps, cal = self.build(130)
        shuffled = list(rows)
        random.Random(7).shuffle(shuffled)
        self.assertEqual(detect(rows, snaps, cal).events, detect(shuffled, snaps, cal).events)

    def test_identical_duplicates_collapse_conflicts_raise(self):
        rows = bar_rows("A", "AAA", CAL[:5])
        book = be.load_bars(rows + rows[:2])
        self.assertEqual(book.duplicates_collapsed, 2)
        bad = dict(rows[0], close=99.0)
        with pytest.raises(be.ConflictError):
            be.load_bars(rows + [bad])

    def test_conflicting_universe_symbols_raise(self):
        with pytest.raises(be.ConflictError):
            be.load_universe(
                [
                    {"snapshot_date": "2024-01-01", "security_id": "A", "symbol": "X"},
                    {"snapshot_date": "2024-01-01", "security_id": "A", "symbol": "Y"},
                ]
            )

    def test_missing_columns_are_reported(self):
        with pytest.raises(be.DataError, match="missing column.*security_id"):
            be.load_universe([{"snapshot_date": "2024-01-01"}])
        with pytest.raises(be.DataError):
            be.load_universe([])
        with pytest.raises(be.DataError):
            be.parse_date("not-a-date")


class TestRollingHighAgainstNaiveReference(unittest.TestCase):
    def test_matches_brute_force_with_gaps(self):
        rng = random.Random(3)
        values = [rng.uniform(5, 15) for _ in range(300)]
        for i in rng.sample(range(300), 8):
            values[i] = float("nan")
        got = be.prior_high_series(values)
        for i, value in enumerate(got):
            window = values[i - 63 : i] if i >= 63 else None
            if window is None or any(not math.isfinite(v) for v in window):
                self.assertTrue(math.isnan(value), i)
            else:
                self.assertEqual(value, max(window), i)


class TestCoverage(unittest.TestCase):
    def test_coverage_and_gap_helpers(self):
        rows = []
        for k in range(4):
            rows += bar_rows(f"S{k}", f"T{k}", CAL[:70], skip=(60,) if k == 0 else ())
        # Whole-market gap on position 65.
        rows = [r for r in rows if r["date"] != CAL[65].isoformat()]
        snaps = [snapshot(CAL[0], {f"S{k}": f"T{k}" for k in range(4)})]
        book = be.load_bars(rows)
        cov = be.coverage_by_position(book, snaps, CAL[:70])
        self.assertEqual(cov[65], 0.0)
        self.assertEqual(cov[60], 0.75)
        self.assertEqual(cov[10], 1.0)
        self.assertGreaterEqual(be.internal_gap_count(book, CAL[:70]), 5)


class TestDuplicateColumns(unittest.TestCase):
    """A repeated header would let the last column silently win (csv.DictReader)."""

    def _read(self, text, required, label):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.csv"
            path.write_text(text, encoding="utf-8")
            return be.read_table(path, required, label)

    def test_duplicate_column_is_rejected(self):
        with self.assertRaisesRegex(be.DataError, "events: duplicate column"):
            self._read("date,c5,c5\n2025-01-02,1,2\n", ["date", "c5"], "events")

    def test_duplicate_after_whitespace_strip_is_rejected(self):
        with self.assertRaisesRegex(be.DataError, "duplicate column.*c5"):
            self._read("date,c5, c5 \n2025-01-02,1,2\n", ["date"], "calendar")

    def test_blank_trailing_header_columns_are_ignored(self):
        rows = self._read("date,,\n2025-01-02,,\n", ["date"], "calendar")
        self.assertEqual(rows[0]["date"], "2025-01-02")

    def test_parquet_with_exactly_repeated_columns_is_a_data_error(self):
        import tempfile
        from pathlib import Path

        pa = pytest.importorskip("pyarrow")
        pq = pytest.importorskip("pyarrow.parquet")
        pytest.importorskip("pandas")
        table = pa.Table.from_arrays(
            [pa.array(["2025-01-02"]), pa.array([1.0]), pa.array([2.0])],
            names=["date", "close", "close"],
        )
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bars.parquet"
            pq.write_table(table, path)
            with self.assertRaises(be.DataError):
                be.read_table(path, ["date", "close"], "daily_bars")

    def test_distinct_columns_still_read(self):
        rows = self._read("date, c5 \n2025-01-02,1\n", ["date", "c5"], "events")
        self.assertEqual(rows, [{"date": "2025-01-02", "c5": "1"}])
