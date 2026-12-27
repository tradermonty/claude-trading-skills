"""Offline accounting and evidence regression tests for execution-feasibility-analyzer."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
from replay_execution import main

EXAMPLE = SKILL / "assets" / "demo.json"
AUDITOR = SKILL.parent / "trading-strategy-auditor" / "scripts" / "audit.py"


@pytest.fixture
def plan():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def run(plan, tmp_path, directory="out"):
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    out = tmp_path / directory
    assert main(["--manifest", str(path), "--output-dir", str(out)]) == 0
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["input_sha256"] == sha256(path.read_bytes()).hexdigest()
    events = json.loads((out / "events.json").read_text(encoding="utf-8"))["events"]
    return report, events["feasible"]


def rows(tmp_path, name):
    with (tmp_path / "out" / name).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_demo_by_hand_and_repeatability(plan, tmp_path):
    report, events = run(plan, tmp_path)
    assert [int(r["nav"]) for r in rows(tmp_path, "feasible.csv")] == [1000, 1002, 1004, 1006, 1008]
    assert {int(r["nav"]) for r in rows(tmp_path, "base.csv")} == {1000}
    assert report["comparison"]["retained_fraction"] == 1
    assert report["paths"]["feasible"]["turnover"] == 0.2
    assert events[1]["reserved"] == 200
    assert events[2]["settled_cash"] == 800
    assert events[-1]["positions"] == {"DEMO": 2}
    assert report["trade_authorization"] == "NOT_AUTHORIZED"
    run(plan, tmp_path, "second")
    for artifact in (tmp_path / "out").iterdir():
        assert artifact.read_bytes() == (tmp_path / "second" / artifact.name).read_bytes()


def test_same_time_priority_prevents_double_spending(plan, tmp_path):
    plan["account"]["settled_cash"] = 300
    plan["orders"].append(dict(plan["orders"][0], id="other", strategy="core"))
    report, events = run(plan, tmp_path)
    failure = report["paths"]["feasible"]["first_violation"]
    assert failure["order_id"] == "entry"
    assert failure["reason"] == "cash_at_submission"
    assert failure["shortfall"] == 100 and failure["reserved"] == 200
    assert [e["order_id"] for e in events if e["event"] == "filled"] == ["other"]
    assert report["paths"]["feasible"]["peak_debt"] == 0
    assert report["paths"]["ideal"]["peak_debt"] == 100
    assert report["comparison"]["retained_fraction"] == 0


def test_shared_size_partial_and_no_reuse(plan, tmp_path):
    plan["quotes"][0]["ask_size"] = 3
    for name in ("other", "third"):
        plan["orders"].append(dict(plan["orders"][0], id=name))
    report, events = run(plan, tmp_path)
    assert [r["quantity"] for r in rows(tmp_path, "fills.csv")] == ["2", "1"]
    assert events[-1]["reserved"] == 0
    assert events[-1]["settled_cash"] == 700
    assert report["paths"]["feasible"]["reasons"] == {"partial_capacity": 1, "no_remaining_size": 1}
    assert report["comparison"]["retained_fraction"] == 0.5


def test_opening_gap_does_not_resize_frozen_order(plan, tmp_path):
    plan["account"]["settled_cash"] = 210
    plan["quotes"][0]["ask"] = 110
    report, events = run(plan, tmp_path)
    summary = report["paths"]["feasible"]
    assert summary["funding_shortfalls"] == 1
    assert summary["max_shortfall"] == 10
    assert summary["first_violation"]["reason"] == "cash_at_fill"
    assert events[-1]["settled_cash"] == 210 and not rows(tmp_path, "fills.csv")
    assert report["comparison"]["retained_fraction"] == 0


def test_loan_interest_slippage_commission_and_drawdown(plan, tmp_path):
    plan["account"].update(settled_cash=100, credit_limit=125, annual_interest=0.365)
    plan["costs"].update(commission_bps=100, slippage_bps=100)
    report, events = run(plan, tmp_path)
    metrics = report["paths"]["feasible"]
    # Fill 2 * 101 plus 2.02 commission. Daily interest on the 104.02 loan rounds to 0.10.
    assert metrics["fees"] == 2.02 and metrics["interest"] == 0.30
    assert metrics["peak_debt"] == 104.32
    assert metrics["max_drawdown"] == pytest.approx(0.0202)
    assert metrics["net_return"] == pytest.approx(0.0368)
    assert events[-1]["nav"] == 103.68
    assert float(rows(tmp_path, "fills.csv")[0]["price"]) == 101


def sale(plan):
    plan["account"].update(settled_cash=0, positions={"DEMO": 2})
    plan["orders"][0].update(side="sell", reserve_price=None, ideal_price=99)


@pytest.mark.parametrize("holiday, expected", [(False, True), (True, False)])
def test_sale_reuse_requires_settlement_even_on_trading_day(plan, tmp_path, holiday, expected):
    buy = dict(plan["orders"][0], id="reuse", quantity=1, submitted_at="2025-01-08T14:29:00Z")
    sale(plan)
    plan["orders"].append(buy)
    plan["quotes"].append(dict(plan["quotes"][0], at="2025-01-08T14:30:00Z"))
    if holiday:
        plan["settlement_days"].remove("2025-01-08")
    report, events = run(plan, tmp_path)
    assert events[2]["unsettled"] == 198 and events[2]["settled_cash"] == 0
    assert events[2]["settlement_day"] == ("2025-01-09" if holiday else "2025-01-08")
    assert events[-1]["positions"]["DEMO"] == int(expected)
    assert events[-1]["settled_cash"] == (98 if expected else 198)
    assert report["paths"]["feasible"]["max_shortfall"] == (0 if expected else 100)


def test_share_reservation_and_same_day_settlement(plan, tmp_path):
    sale(plan)
    plan["settlement_lag"] = 0
    plan["orders"].append(dict(plan["orders"][0], id="second"))
    report, events = run(plan, tmp_path)
    assert report["comparison"]["retained_fraction"] is None
    assert report["paths"]["feasible"]["reasons"] == {"shares_at_submission": 1}
    assert events[3]["settled_cash"] == 198 and events[3]["unsettled"] == 0
    assert events[-1]["positions"]["DEMO"] == 0


@pytest.mark.parametrize("mode", ["delayed", "observed"])
def test_later_execution_cannot_use_earlier_or_sizing_quote(plan, tmp_path, mode):
    order = plan["orders"][0]
    plan["quotes"].append(dict(plan["quotes"][0], at="2025-01-07T14:31:00Z", ask=102))
    if mode == "delayed":
        plan["delay_seconds"] = 90
    else:
        plan["minimum_lag_sessions"] = 0
        at = plan["quotes"][0]["at"]
        order.update(sized_at=at, submitted_at=at, sizing_price_at=at)
    report, events = run(plan, tmp_path)
    assert events[2]["observed_at"] == "2025-01-07T14:31:00Z"
    assert report["comparison"]["retained_fraction"] == 0.5


@pytest.mark.parametrize(
    "reason",
    [
        "missing_quote",
        "missing_capacity",
        "noncausal_sizing",
        "missing_sizing_price",
        "execution_too_early",
    ],
)
def test_incomplete_evidence_never_reports_retention(plan, tmp_path, reason):
    if reason == "missing_quote":
        plan["quotes"] = []
    if reason == "missing_capacity":
        plan["quotes"][0]["ask_size"] = None
    if reason == "noncausal_sizing":
        plan["orders"][0]["sizing_price_at"] = plan["quotes"][0]["at"]
    if reason == "missing_sizing_price":
        plan["orders"][0]["sizing_price_at"] = "2025-01-06T20:59:00Z"
    if reason == "execution_too_early":
        plan["minimum_lag_sessions"] = 2
    report, events = run(plan, tmp_path)
    assert report["comparison"]["unresolved"] == [reason]
    assert report["comparison"]["retained_fraction"] is None
    assert events[-1]["reserved"] == 0 and not rows(tmp_path, "fills.csv")


@pytest.mark.parametrize("side, limit", [("buy", 99), ("sell", 100)])
def test_limits_respected(plan, tmp_path, side, limit):
    if side == "sell":
        sale(plan)
    plan["orders"][0]["limit"] = limit
    report, events = run(plan, tmp_path)
    assert report["paths"]["feasible"]["reasons"] == {"outside_limit": 1}
    assert events[-1]["reserved"] == 0 and not rows(tmp_path, "fills.csv")


def test_nonpositive_ideal_increment_suppresses_ratio(plan, tmp_path):
    plan["orders"][0]["ideal_price"] = 104
    report, _ = run(plan, tmp_path)
    assert report["comparison"]["ideal_increment"] == 0
    assert report["comparison"]["retained_fraction"] is None


@pytest.mark.parametrize(
    "case",
    [
        "duplicate",
        "infinite",
        "invalid_units",
        "duplicate_order",
        "no_marks",
        "empty_calendar",
        "bad_timestamp",
        "duplicate_quote",
        "missing_field",
        "unranked",
        "invalid_hour",
        "impossible_date",
        "crossed_quote",
    ],
)
def test_reject_invalid_input_without_export(plan, tmp_path, case):
    if case == "infinite":
        plan["costs"]["commission_bps"] = float("inf")
    if case == "invalid_units":
        plan["orders"][0]["quantity"] = True
    if case == "duplicate_order":
        plan["orders"] *= 2
    if case == "no_marks":
        plan["sessions"][-1]["marks"] = {}
    if case == "empty_calendar":
        plan["settlement_days"] = []
    if case == "bad_timestamp":
        plan["orders"][0]["submitted_at"] = "2025-01-07"
    if case == "duplicate_quote":
        plan["quotes"] *= 2
    if case == "missing_field":
        del plan["orders"][0]["ideal_price"]
    if case == "unranked":
        plan["priority"] = ["core"]
    if case == "invalid_hour":
        plan["quotes"][0]["at"] = "2025-01-07T14:65:00Z"
    if case == "impossible_date":
        plan["settlement_days"].append("2025-02-29")
    if case == "crossed_quote":
        plan["quotes"][0]["bid"] = 101
    raw = json.dumps(plan)
    if case == "duplicate":
        raw = '{"currency":"USD",' + raw[1:]
    path = tmp_path / "case.json"
    path.write_text(raw, encoding="utf-8")
    assert main(["--manifest", str(path), "--output-dir", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out").exists()


def test_no_overwrite(tmp_path):
    destination = tmp_path / "out"
    destination.mkdir()
    existing = destination / "report.json"
    existing.write_text("prior", encoding="utf-8")
    assert main(["--manifest", str(EXAMPLE), "--output-dir", str(destination)]) == 2
    assert existing.read_text(encoding="utf-8") == "prior"


@pytest.mark.parametrize("tamper", [False, True])
def test_auditor_real_a4_round_trip(plan, tmp_path, tamper):
    run(plan, tmp_path)
    out = tmp_path / "out"
    if tamper:
        with (out / "fills.csv").open("a", encoding="utf-8") as f:
            f.write("\n")
    subprocess.run(
        [
            sys.executable,
            str(AUDITOR),
            "--manifest",
            str(out / "audit-manifest.json"),
            "--output-dir",
            str(tmp_path / "audit"),
        ],
        check=True,
        timeout=30,
    )
    audit = json.loads(next((tmp_path / "audit").rglob("audit.json")).read_text(encoding="utf-8"))
    assert not audit["manifest_errors"]
    probes = {p["id"]: p["status"] for c in audit["checks"] if c["id"] == "A4" for p in c["probes"]}
    artifact = next(a for a in audit["artifacts"] if a["id"] == "fills")
    if tamper:
        assert artifact["status"] == "quarantined"
        assert probes["fills_sanity"] == "NOT_TESTED"
    else:
        assert all(a["status"] == "verified" for a in audit["artifacts"])
        assert probes["fills_sanity"] == probes["trade_reconciliation"] == "PASS"
        assert all(
            probes[k] == "NOT_TESTED"
            for k in ("price_availability", "capacity", "borrow", "financing")
        )
    assert audit["disposition"] == "INSUFFICIENT_EVIDENCE"


def test_sizing_quote_cannot_fill_without_a_later_observation(plan, tmp_path):
    at = plan["quotes"][0]["at"]
    plan["orders"][0].update(signal_at=at, sizing_price_at=at, sized_at=at, submitted_at=at)
    plan["minimum_lag_sessions"] = 0
    report, _ = run(plan, tmp_path)
    assert report["comparison"]["unresolved"] == ["missing_quote"]
    assert not rows(tmp_path, "fills.csv")


def test_earlier_submission_has_priority_on_delayed_arrival(plan, tmp_path):
    plan["quotes"][0]["ask_size"] = 2
    plan["orders"].append(
        dict(
            plan["orders"][0],
            strategy="core",
            id="first-ranked",
            submitted_at="2025-01-07T14:29:55Z",
        )
    )
    report, events = run(plan, tmp_path)
    assert [e["order_id"] for e in events if e["event"] == "filled"] == ["entry"]
    assert report["paths"]["feasible"]["reasons"] == {"no_remaining_size": 1}
    assert report["paths"]["base"]["net_return"] == 0.008
    assert report["comparison"]["retained_fraction"] == 0


def test_zero_lag_still_observes_settlement_holiday(plan, tmp_path):
    sale(plan)
    plan["settlement_days"].remove("2025-01-07")
    plan["settlement_lag"] = 0
    _, events = run(plan, tmp_path)
    assert events[2]["settlement_day"] == "2025-01-08"
    assert events[2]["unsettled"] == 198 and events[2]["settled_cash"] == 0


def test_after_close_arrival_releases_cash_without_carry(plan, tmp_path):
    plan["delay_seconds"] = 86400
    report, events = run(plan, tmp_path)
    assert report["paths"]["feasible"]["reasons"] == {"delay_past_close": 1}
    assert events[-1]["reserved"] == 0 and not rows(tmp_path, "fills.csv")


def test_partially_filled_sell_uses_net_proceeds(plan, tmp_path):
    sale(plan)
    plan["quotes"][0].update(bid=100, bid_size=1)
    plan["costs"].update(commission_bps=100, slippage_bps=100)
    report, events = run(plan, tmp_path)
    assert events[2]["price"] == 99 and events[2]["unsettled"] == 98.01
    assert events[-1]["settled_cash"] == 98.01
    assert events[-1]["positions"]["DEMO"] == 1
    assert report["paths"]["feasible"]["fees"] == 0.99


def test_order_rejected_when_fees_alone_exceed_budget(plan, tmp_path):
    plan["account"]["settled_cash"] = 200
    plan["costs"]["commission_bps"] = 5
    report, events = run(plan, tmp_path)
    assert report["paths"]["feasible"]["max_shortfall"] == 0.1
    assert events[-1]["settled_cash"] == 200 and events[-1]["fees"] == 0


def test_nominal_borrowing_with_interest_breaches_limit(plan, tmp_path):
    plan["account"].update(settled_cash=100, credit_limit=100, annual_interest=0.365)
    report, _ = run(plan, tmp_path)
    assert report["comparison"]["unresolved"] == ["interest_over_limit"]
    assert report["comparison"]["retained_fraction"] is None
