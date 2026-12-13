"""Aggregation semantics: windows, weighting, status table, point-in-time safety."""

import random
import unittest
from datetime import date

import breakout_rates as br
import pytest
from bbr_helpers import Ev, weekdays

CAL = weekdays(80)
SIZE = len(CAL)
D = 45  # evaluation position used by most tests


def events_finishing(position, wins, losses, horizon=5):
    """Events whose outcome is fixed at calendar ``position``."""
    signal = CAL[position - horizon]
    out = [Ev(signal, 100.0, 110.0, f"W{position}-{i}") for i in range(wins)]
    out += [Ev(signal, 100.0, 90.0, f"L{position}-{i}") for i in range(losses)]
    return out


def record(events, position=D, cal=CAL, extension=None, **kwargs):
    return br.compute_series(events, cal, [position], extension=extension, **kwargs)[0]


class TestSuccessRule(unittest.TestCase):
    def test_tie_is_failure_and_nothing_is_rounded(self):
        self.assertFalse(br.is_success(100.0, 100.0, cost_bps=0))
        self.assertTrue(br.is_success(100.0, 100.0000001, cost_bps=0))

    def test_costs_can_wipe_out_a_profit(self):
        self.assertFalse(br.is_success(100.0, 100.15))  # +0.15% < 20 bps round trip
        self.assertTrue(br.is_success(100.0, 100.21))

    def test_cost_factors_are_the_exact_research_constants(self):
        self.assertEqual(br.cost_factors(10.0), (0.999, 1.001))

    def test_gap_up_open_uses_the_real_open(self):
        # Signal close 100, open gaps to 105, final close 104: a loss even though 104 > 100.
        self.assertFalse(br.is_success(105.0, 104.0))


class TestWindowBoundaries(unittest.TestCase):
    def test_finish_days_d_minus_21_to_d_are_cut_correctly(self):
        events = (
            events_finishing(D - 21, 5, 0)  # outside, too old
            + events_finishing(D - 20, 1, 1)  # first included day
            + events_finishing(D - 1, 2, 0)  # last included day
            + events_finishing(D, 7, 0)  # finishes at D: unknown before the open
        )
        rec = record(events)
        self.assertEqual((rec["wins"], rec["losses"], rec["n"]), (3, 1, 4))
        self.assertEqual(rec["window_start"], CAL[D - 20])
        self.assertEqual(rec["window_end"], CAL[D - 1])
        self.assertEqual(rec["rate"], 0.75)

    def test_events_are_weighted_equally_not_daily_rates(self):
        events = events_finishing(D - 10, 1, 0) + events_finishing(D - 9, 3, 6)
        rec = record(events)
        self.assertEqual((rec["wins"], rec["n"], rec["rate"]), (4, 10, 0.4))

    def test_zero_event_days_inside_the_window_are_harmless(self):
        rec = record(events_finishing(D - 15, 2, 2))
        self.assertEqual((rec["n"], rec["rate"]), (4, 0.5))

    def test_previous_window_and_change_in_percentage_points(self):
        now = events_finishing(D - 3, 6, 4)  # 60%
        before = events_finishing(D - 30, 5, 5)  # 50% in D-40..D-21
        rec = record(now + before)
        self.assertEqual(rec["previous_rate"], 0.5)
        self.assertAlmostEqual(rec["change_pp"], 10.0, places=9)
        self.assertEqual(rec["previous_n"], 10)

    def test_change_is_null_when_previous_window_is_empty_or_short(self):
        rec = record(events_finishing(D - 3, 6, 4))
        self.assertIsNone(rec["previous_rate"])
        self.assertIsNone(rec["change_pp"])
        early = record(events_finishing(30, 3, 3), position=35)
        self.assertTrue(early["previous_history_insufficient"])
        self.assertIsNone(early["change_pp"])

    def test_history_insufficient_before_the_first_full_window(self):
        rec = record(events_finishing(8, 2, 1), position=15)
        self.assertTrue(rec["history_insufficient"])
        self.assertEqual(rec["status"], br.STATUS_INSUFFICIENT)
        self.assertEqual((rec["wins"], rec["n"]), (2, 3))  # partial values stay visible
        self.assertFalse(record([], position=25)["history_insufficient"])

    def test_history_includes_the_outcome_horizon(self):
        # A finish session at position k needs its signal at k-5 inside the calendar,
        # so a full current window needs 20 + 5 sessions and the previous one 40 + 5.
        for position, short, prev_short in (
            (20, True, True),
            (24, True, True),
            (25, False, True),
            (40, False, True),
            (44, False, True),
            (45, False, False),
        ):
            rec = record([], position=position)
            self.assertEqual(rec["history_insufficient"], short, position)
            self.assertEqual(rec["previous_history_insufficient"], prev_short, position)
            if prev_short:
                self.assertIsNone(rec["previous_rate"], position)


class TestNAndStatus(unittest.TestCase):
    def test_n_zero_has_null_rate(self):
        rec = record([])
        self.assertEqual(rec["n"], 0)
        self.assertIsNone(rec["rate"])
        self.assertEqual(rec["status"], br.STATUS_INSUFFICIENT)
        self.assertIsNone(rec["research_multiplier"])

    def test_n_29_is_reference_only(self):
        rec = record(events_finishing(D - 5, 20, 9))
        self.assertEqual(
            (rec["n"], rec["status"], rec["research_multiplier"]),
            (29, br.STATUS_INSUFFICIENT, None),
        )
        self.assertAlmostEqual(rec["rate"], 20 / 29)

    def test_n_30_is_classified(self):
        rec = record(events_finishing(D - 5, 20, 10))
        self.assertEqual(
            (rec["n"], rec["status"], rec["research_multiplier"]), (30, br.STATUS_AT_OR_ABOVE, 1.0)
        )

    def test_rate_exactly_half_counts_as_at_or_above(self):
        rec = record(events_finishing(D - 5, 15, 15))
        self.assertEqual(
            (rec["rate"], rec["status"], rec["research_multiplier"]),
            (0.5, br.STATUS_AT_OR_ABOVE, 1.0),
        )

    def test_just_below_half(self):
        rec = record(events_finishing(D - 5, 14, 16))
        self.assertEqual((rec["status"], rec["research_multiplier"]), (br.STATUS_BELOW, 0.5))

    def test_data_incomplete_overrides_and_never_gets_a_multiplier(self):
        events = events_finishing(D - 5, 20, 10)
        rec = record(events, assess=lambda pos: (False, ["market-wide gap"]))
        self.assertEqual((rec["status"], rec["research_multiplier"]), (br.STATUS_INCOMPLETE, None))
        rec = record(
            events,
            assess=lambda pos: (False, ["market-wide gap"]),
            simulation_reproduction=True,
        )
        self.assertEqual((rec["status"], rec["research_multiplier"]), (br.STATUS_INCOMPLETE, None))

    def test_simulation_reproduction_only_changes_the_multiplier(self):
        rec = record(events_finishing(D - 5, 3, 7), simulation_reproduction=True)
        self.assertEqual((rec["status"], rec["research_multiplier"]), (br.STATUS_INSUFFICIENT, 1.0))
        self.assertEqual(rec["rate"], 0.3)  # the observed rate is never rewritten to 50%
        self.assertEqual(
            br.classify(0, None, False, False, simulation_reproduction=True),
            (br.STATUS_INSUFFICIENT, 1.0),
        )


class TestExclusionsAndUnconfirmed(unittest.TestCase):
    def test_bad_prices_are_excluded_and_counted_not_filled(self):
        sig = CAL[D - 8]
        events = [
            Ev(sig, float("nan"), 110.0, "a"),
            Ev(sig, 100.0, float("inf"), "b"),
            Ev(sig, 0.0, 110.0, "c"),
            Ev(sig, 100.0, -1.0, "d"),
            Ev(sig, 100.0, 110.0, "ok"),
        ]
        rec = record(events)
        self.assertEqual((rec["n"], rec["excluded"], rec["wins"]), (1, 4, 1))

    def test_unconfirmed_events_are_separate_and_never_counted(self):
        # Signals at D-3 and D-5 finish at D+2 and D: both are pending at D's open.
        events = [
            Ev(CAL[D - 3], 100.0, 110.0, "p1"),
            Ev(CAL[D - 5], 100.0, 110.0, "p2"),
            Ev(CAL[D - 6], 100.0, 110.0, "done"),  # finishes at D-1
        ]
        rec = record(events)
        self.assertEqual((rec["n"], rec["unconfirmed"]), (1, 2))
        tallies = br.tally_events(events, CAL)
        self.assertEqual(tallies.pending_total, 0)

    def test_events_whose_outcome_is_beyond_the_calendar_are_pending(self):
        events = [Ev(CAL[SIZE - 3], 100.0, 110.0, "late")]
        tallies = br.tally_events(events, CAL)
        self.assertEqual((tallies.pending_total, tallies.confirmed_events), (1, 0))

    def test_signal_on_a_weekend_is_rejected(self):
        with pytest.raises(br.RateError):
            br.tally_events([Ev(date(2024, 1, 6), 1.0, 1.0)], CAL)

    def test_signal_after_the_calendar_is_set_aside_not_fatal(self):
        tallies = br.tally_events([Ev(date(2030, 1, 7), 1.0, 1.0)], CAL)
        self.assertEqual(tallies.outside_calendar, 1)


class TestPointInTimeAndOrder(unittest.TestCase):
    def setUp(self):
        rng = random.Random(11)
        self.events = []
        for i in range(400):
            pos = rng.randrange(0, SIZE - 1)
            self.events.append(Ev(CAL[pos], 100.0, rng.uniform(90, 112), f"E{i}"))

    def test_changing_or_deleting_data_at_or_after_d_does_not_move_d(self):
        base = record(self.events)
        altered = []
        for e in self.events:
            pos = CAL.index(e.signal)
            if pos + 5 >= D:  # finishes at or after D
                altered.append(Ev(e.signal, 1.0, 1000.0, e.security))
            else:
                altered.append(e)
        self.assertEqual(base, {**record(altered)})
        kept = [e for e in self.events if CAL.index(e.signal) + 5 < D]
        self.assertEqual(base["wins"], record(kept)["wins"])
        self.assertEqual(base["n"], record(kept)["n"])

    def test_truncated_calendar_with_extension_equals_the_full_calendar(self):
        full = record(self.events, position=D)
        truncated_cal = CAL[:D]
        trunc = br.compute_series(self.events, truncated_cal, [D], extension=CAL[D])[0]
        for key in (
            "wins",
            "losses",
            "n",
            "excluded",
            "rate",
            "previous_rate",
            "change_pp",
            "window_start",
            "window_end",
            "unconfirmed",
        ):
            self.assertEqual(full[key], trunc[key], key)

    def test_event_order_does_not_matter(self):
        shuffled = list(self.events)
        random.Random(5).shuffle(shuffled)
        self.assertEqual(record(self.events), record(shuffled))

    def test_series_over_a_range_is_consistent_with_single_dates(self):
        series = br.compute_series(self.events, CAL, list(range(30, 60)))
        for rec in series:
            single = record(self.events, position=rec["position"])
            self.assertEqual(rec, single)


class TestSessionResolution(unittest.TestCase):
    def test_holiday_and_weekend_suggest_nearest_sessions(self):
        cal = [date(2022, 6, 15), date(2022, 6, 16), date(2022, 6, 17), date(2022, 6, 21)]
        with pytest.raises(br.SessionDateError) as info:
            br.resolve_position(date(2022, 6, 20), cal)  # Juneteenth observed
        self.assertIn("2022-06-17", str(info.value))
        self.assertIn("2022-06-21", str(info.value))
        with pytest.raises(br.SessionDateError):
            br.resolve_position(date(2022, 6, 18), cal)

    def test_one_session_past_the_data_is_allowed_but_not_two(self):
        cal = [date(2026, 12, 3), date(2026, 12, 4)]
        self.assertEqual(br.resolve_position(date(2026, 12, 7), cal), (2, date(2026, 12, 7)))
        with pytest.raises(br.SessionDateError):
            br.resolve_position(date(2026, 12, 8), cal)
        with pytest.raises(br.SessionDateError):
            br.resolve_position(date(2026, 12, 5), cal)  # Saturday

    def test_nyse_rules_come_from_the_shared_calendar(self):
        import session_calendar as sc

        self.assertEqual(sc.next_session_after(date(2026, 4, 2)), date(2026, 4, 6))  # Good Friday
        self.assertEqual(sc.next_session_after(date(2022, 6, 17)), date(2022, 6, 21))
        self.assertTrue(sc.is_session(date(2021, 12, 31)))
        self.assertFalse(sc.is_session(date(2026, 11, 26)))  # Thanksgiving
        self.assertTrue(sc.is_session(date(2026, 11, 27)))  # shortened day is a session
        self.assertFalse(sc.is_session(date(2025, 1, 9)))  # national day of mourning

    def test_calendar_must_increase(self):
        with pytest.raises(br.RateError):
            br.calendar_positions([date(2024, 1, 3), date(2024, 1, 2)])
