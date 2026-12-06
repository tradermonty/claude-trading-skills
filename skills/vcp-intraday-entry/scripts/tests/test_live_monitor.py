import unittest
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import vcpi_fixtures as fixture

packet = fixture.packet


class LiveTests(unittest.TestCase):
    def test_end_to_end_signal_age_boundary(self):
        p, op, _ = packet()
        p["as_of"] = p["received_at"] = (op + timedelta(seconds=380)).isoformat()
        for age, expected in ((90, "ALERT_READY"), (91, "STALE")):
            with self.subTest(age=age):
                out = self.mod.evaluate_live(p, op + timedelta(seconds=300 + age))
                self.assertEqual(out["status"], expected)
                if age == 91:
                    self.assertNotIn("alert_id", out)

    def test_freshness_budgets_do_not_stack(self):
        p, op, _ = packet()
        p["as_of"] = p["received_at"] = (op + timedelta(seconds=390)).isoformat()
        out = self.mod.evaluate_live(p, op + timedelta(seconds=480))
        self.assertEqual(out["status"], "STALE")

    def test_naive_upstream_clock_requires_verified_zone(self):
        raw = "2025-11-26 13:00:00"
        with self.assertRaisesRegex(ValueError, "screener-timezone"):
            self.mod.source_time(raw, None)
        self.assertEqual(self.mod.source_time(raw, "America/Los_Angeles").hour, 21)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.mod.source_time("2025-11-02 01:30:00", "America/Los_Angeles")

    mod = fixture.mod

    def test_historical_snapshot_cannot_be_live_alert(self):
        p, op, _ = packet()
        p["received_at"] = p["as_of"]
        self.assertEqual(self.mod.evaluate_live(p, op + timedelta(days=1))["status"], "STALE")

    def test_slot_only_cannot_be_a_live_policy(self):
        p, _, _ = packet()
        p["bars"].pop(2)
        # Replay-only research policy: signal (and therefore live) evaluation rejects it.
        self.assertNotEqual(
            self.mod.evaluate(p, mode="replay", reference_policy="same_slot")["status"],
            "DATA_INSUFFICIENT",
        )
        with self.assertRaisesRegex(ValueError, "replay"):
            self.mod.evaluate(p, reference_policy="same_slot")

    def test_freshness_is_rechecked_after_evaluation(self):
        # Review finding: processing that crosses the 90-second boundary must not alert.
        p, op, _ = packet()
        start = op + timedelta(seconds=389.99)  # signal bar closed at op + 300 s
        p["as_of"] = p["received_at"] = start.isoformat()
        late = self.mod.evaluate_live(p, start, clock=lambda: op + timedelta(seconds=394.08))
        self.assertEqual(
            (late["status"], late["reason"]), ("STALE", "SIGNAL_AGE_EXCEEDS_90_SECONDS")
        )
        self.assertNotIn("alert_id", late)
        on_time = self.mod.evaluate_live(p, start, clock=lambda: op + timedelta(seconds=390))
        self.assertEqual(on_time["status"], "ALERT_READY")

    def test_live_first_alert_and_duplicate(self):
        p, op, _ = packet()
        p["received_at"] = (op + timedelta(seconds=307)).isoformat()
        result = self.mod.evaluate_live(p, op + timedelta(seconds=310))
        self.assertEqual(result["status"], "ALERT_READY")
        with TemporaryDirectory() as d:
            self.assertEqual(self.mod.claim_alert(result, Path(d))["status"], "ALERT_READY")
            self.assertEqual(self.mod.claim_alert(result, Path(d))["status"], "DUPLICATE")

    def test_wall_clock_expiry_and_late_delivery(self):
        p, op, _ = packet()
        p["as_of"] = (op + timedelta(seconds=590)).isoformat()
        p["received_at"] = p["as_of"]
        self.assertEqual(self.mod.evaluate_live(p, op + timedelta(minutes=10))["status"], "EXPIRED")
        self.assertEqual(self.mod.evaluate_live(p, op + timedelta(seconds=595))["status"], "STALE")

    def test_planner_rejects_wrong_day_and_checks_raw_pivot(self):
        p, _, _ = packet()
        row = dict(
            symbol="TEST",
            decision_code="ACTIONABLE_PREBREAKOUT",
            execution_state="Pre-breakout",
            plan_valid_for_session=p["session"],
            trade_plan=dict(signal_entry=100.1, worst_entry=102, stop_loss_price=96),
            order_templates={"sentinel": True},
        )
        planner = dict(
            schema_version="1.0",
            generated_at=p["frozen_at"],
            actionable_orders=[row],
            input_metadata={"screener_generated_at": p["frozen_at"]},
            parameters=dict(max_chase_pct=2, stop_buffer_pct=0, pivot_buffer_pct=0.1),
        )
        screener = dict(
            metadata={"generated_at": p["frozen_at"]},
            results=[
                dict(
                    symbol="TEST",
                    valid_vcp=True,
                    execution_state="Pre-breakout",
                    vcp_pattern=dict(pivot_price=100, contractions=[{"low_price": 96}]),
                )
            ],
        )
        bound = self.mod.bind_plan(dict(p, pivot=101), planner, screener)
        self.assertEqual(bound["pivot"], 100)
        self.assertNotIn("order_templates", bound)
        row["plan_valid_for_session"] = "2025-11-26"
        with self.assertRaisesRegex(ValueError, "not approved"):
            self.mod.bind_plan(p, planner, screener)
        row["plan_valid_for_session"] = p["session"]
        row["trade_plan"]["worst_entry"] = 103
        with self.assertRaisesRegex(ValueError, "do not agree"):
            self.mod.bind_plan(p, planner, screener)
        planner["actionable_orders"] = []
        with self.assertRaisesRegex(ValueError, "actionable"):
            self.mod.bind_plan(p, planner, screener)
