"""The reconciliation tool, exercised on a tiny synthetic research package.

The expected rates come from a naive, independent loop written here, so the test
does not simply compare the aggregation code with itself. No real research data
or ZIP is needed.
"""

import csv
import random
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

import reconcile_research as rr
from bbr_helpers import weekdays

CAL = weekdays(120, start=date(2019, 12, 2))


def build_package(root, seed=1):
    rng = random.Random(seed)
    (root / "p8").mkdir(parents=True)
    with (root / "p8" / "spy.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["date", "open", "close"])
        for day in CAL:
            writer.writerow([day.isoformat(), 1, 1])
    events = []
    for i in range(600):
        pos = rng.randrange(0, len(CAL) - 1)
        open_ = rng.uniform(50, 60) if rng.random() > 0.02 else float("nan")
        events.append(
            (f"SEC:{i}", f"T{i}", CAL[pos], 10.0, 9.0, open_, open_ * rng.uniform(0.97, 1.04))
        )
    with (root / "p8" / "breakouts.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["security", "symbol", "signal", "close", "pivot", "open", "c5"])
        for e in events:
            writer.writerow([e[0], e[1], e[2].isoformat(), e[3], e[4], e[5], e[6]])
    return events


def naive_rates(events):
    """Reference semantics, written as plainly as possible."""
    index = {d: i for i, d in enumerate(CAL)}
    finish = []
    for _, _, signal, _, _, open_, c5 in events:
        k = index[signal] + 5
        if k >= len(CAL):
            continue
        valid = open_ == open_ and c5 == c5 and open_ > 0 and c5 > 0
        win = valid and c5 * 0.999 > open_ * 1.001
        finish.append((k, valid, win))
    out = {}
    for p in range(20, len(CAL)):
        window = [f for f in finish if p - 20 <= f[0] <= p - 1 and f[1]]
        n = len(window)
        out[CAL[p]] = (sum(f[2] for f in window) / n if n else None, n)
    return out


def write_rates(root, rates, drop=None, tweak=None, extra=None):
    with (root / "p8" / "rates.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["date", "s5_20", "s5_20_n"])
        for day, (rate, n) in rates.items():
            if day == drop:
                continue
            if day == tweak:
                rate = (rate or 0.0) + 1e-9
            writer.writerow([day.isoformat(), "" if rate is None else repr(rate), float(n)])
        if extra:
            writer.writerow([extra.isoformat(), "0.5", "10.0"])


class TestReconcile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.events = build_package(self.root)
        self.rates = naive_rates(self.events)
        self.lo, self.hi = CAL[25], CAL[-1]

    def tearDown(self):
        self.tmp.cleanup()

    def run_reconcile(self):
        return rr.reconcile(self.root, self.lo, self.hi)

    def test_matches_an_independent_naive_implementation(self):
        write_rates(self.root, self.rates)
        result = self.run_reconcile()
        self.assertEqual(result["mismatches"], [])
        self.assertEqual((result["missing"], result["extra"]), ([], []))
        self.assertEqual(result["max_abs_error"], 0.0)
        self.assertEqual(result["dates_compared"], len([d for d in CAL if self.lo <= d <= self.hi]))

    def test_a_tiny_rate_difference_is_the_first_mismatch_with_events_listed(self):
        day = CAL[60]
        write_rates(self.root, self.rates, tweak=day)
        result = self.run_reconcile()
        self.assertEqual(result["mismatches"][0][0], day)
        self.assertGreater(result["max_abs_error"], 1e-12)
        lines, ok = rr.render(result)
        self.assertFalse(ok)
        self.assertTrue(any("FIRST MISMATCH" in line for line in lines))
        self.assertTrue(any("event(s) finish in" in line for line in lines))

    def test_a_count_difference_is_reported(self):
        rates = dict(self.rates)
        rate, n = rates[CAL[50]]
        rates[CAL[50]] = (rate, n + 1)
        write_rates(self.root, rates)
        mismatch = self.run_reconcile()["mismatches"][0]
        self.assertEqual(mismatch[0], CAL[50])
        self.assertIn("n differs", mismatch[1])

    def test_missing_and_extra_dates_are_detected(self):
        write_rates(self.root, self.rates, drop=CAL[70], extra=CAL[-1] + timedelta(days=3))
        result = self.run_reconcile()
        self.assertEqual(result["extra"], [CAL[70]])  # in the calendar, absent from rates.csv
        self.assertEqual(result["missing"], [])  # the extra rates row is outside the range
        wide = rr.reconcile(self.root, self.lo, CAL[-1] + timedelta(days=10))
        self.assertEqual(wide["missing"], [CAL[-1] + timedelta(days=3)])

    def test_main_reports_failure_through_the_exit_code(self):
        write_rates(self.root, self.rates, tweak=CAL[60])
        self.assertEqual(
            rr.main([str(self.root), "--from", self.lo.isoformat(), "--to", self.hi.isoformat()]), 1
        )
        self.assertEqual(rr.main([str(self.root / "nowhere")]), 2)
