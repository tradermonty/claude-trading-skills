"""Independent arithmetic checks for the funded replay and stock-sizer handoff."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from aps_replay import net_r, replay

DAYS = ["2025-01-06", "2025-01-07", "2025-01-08"]
CONFIG = {
    "capital": 100000,
    "reference_shares": 100,
    "base_risk_pct": 0.5,
    "max_trade_risk_pct": 1,
    "max_open_risk_pct": 2,
    "max_position_pct": 100,
    "max_sector_pct": 100,
    "fee_per_order": 0,
    "fee_per_share": 0,
    "slippage_bps": 0,
}
BASE = {
    "signal_id": "a",
    "symbol": "AAA",
    "sector": "X",
    "decision_at": DAYS[0] + "T14:30:00Z",
    "exit_at": DAYS[0] + "T18:00:00Z",
    "entry": 100,
    "stop": 95,
    "exit_price": 105,
    "priority": 1,
    "blocked": False,
}
SECOND = dict(BASE, signal_id="b", symbol="BBB", priority=2)


def run(rows, overrides=None, marks=None, mult=1, factor=1):
    return replay(
        rows,
        DAYS,
        marks or {},
        {**CONFIG, **(overrides or {})},
        {s["signal_id"]: mult for s in rows},
        cost_factor=factor,
    )


@pytest.mark.parametrize(("cap", "expected"), [(1, 150), (0.6, 120)])
def test_fixed_fractional_parity(tmp_path, cap, expected):
    decisions, _ = run([BASE], {"max_trade_risk_pct": cap}, mult=1.5)
    row = decisions[0]
    assert row["requested_risk_pct"] == 0.75
    assert row["risk_pct"] == min(0.75, cap)
    assert row["shares"] == row["risk_shares"] == expected
    assert row["handoff_risk_pct"] == row["risk_pct"]
    check_sizer(tmp_path, row)


def check_sizer(tmp_path, row):
    script = Path(__file__).resolve().parents[3] / "position-sizer/scripts/position_sizer.py"
    if not script.exists():
        pytest.skip("paired stock-sizer contract is only available in the repository")
    args = [sys.executable, str(script), "--output-dir", str(tmp_path)]
    args.extend(["--risk-pct", str(row["handoff_risk_pct"])])
    for key in ("account_size", "entry", "stop"):
        args.extend(["--" + key.replace("_", "-"), str(row[key])])
    subprocess.run(args, check=True, capture_output=True)
    result = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert result["final_recommended_shares"] == row["shares"]
    assert result["final_risk_dollars"] == row["initial_risk"]
    assert result["final_risk_pct"] == round(row["effective_risk_pct"], 2)


@pytest.mark.parametrize(
    ("cap", "binding", "second", "shares"),
    [
        ({"max_open_risk_pct": 0.5}, "open_risk", SECOND, 0),
        ({"max_open_risk_pct": 0.62}, "open_risk", SECOND, 24),
        ({"max_position_pct": 13}, "position", dict(SECOND, symbol="AAA"), 30),
        ({"max_sector_pct": 13}, "sector", SECOND, 30),
        ({"max_sector_pct": 13}, "risk_budget", dict(SECOND, sector="Y"), 100),
        ({"max_sector_pct": 13}, "blocked", dict(SECOND, blocked=True), 0),
    ],
)
def test_competing_orders_and_blocks(cap, binding, second, shares):
    rows, days = run([second, BASE], cap)
    assert [row["signal_id"] for row in rows] == ["a", "b"]
    assert rows[0]["shares"] == 100
    assert rows[1]["shares"] == shares
    assert rows[1]["binding_constraint"] == binding
    assert days[0]["open_risk"] == 500 + shares * 5
    if not shares:
        assert rows[1]["risk_pct"] == 0
        assert rows[1]["handoff_risk_pct"] is None
    assert (rows, days) == run([BASE, second], cap)


def test_floor_and_affordability_after_fees():
    order = dict(BASE, entry=10.03, stop=10)
    rows, _ = run([order], {"capital": 1004, "fee_per_order": 2, "fee_per_share": 0.01})
    row = rows[0]
    assert row["rounded_down"] and row["risk_shares"] == 167
    assert row["binding_constraint"] == "cash" and row["shares"] == 99
    assert row["cash_after_entry"] == 8.04
    assert row["initial_risk"] == 2.97


def test_net_label_and_ledger_include_both_legs_once_and_allow_gaps():
    order = dict(BASE, exit_price=90)
    cfg = dict(CONFIG, fee_per_order=1, fee_per_share=0.01, slippage_bps=10)
    # 100 shares, -1000 gross, fees 2 + 2, slip 10 + 9.
    assert net_r(order, cfg) == pytest.approx(-1023 / 500)
    for factor in (1, 2):
        rows, days = run([order], cfg, factor=factor)
        assert rows[0]["costs"] == days[0]["costs"] == 23 * factor
        assert rows[0]["realized_pnl"] == -1000 - 23 * factor
        assert days[0]["turnover"] == 0.19
        assert days[-1]["nav"] == 99000 - 23 * factor
        assert days[-1]["net_return"] == 0
        assert days[-1]["cash"] == days[-1]["nav"]


def test_marks_are_known_only_after_session_and_funds_reused_at_exit():
    first = dict(BASE, exit_at=DAYS[2] + "T14:30:00Z", exit_price=100)
    middle = dict(
        SECOND, decision_at=DAYS[1] + "T14:30:00Z", exit_at=DAYS[1] + "T17:00:00Z", exit_price=100
    )
    last = dict(SECOND, signal_id="c", decision_at=first["exit_at"], exit_at=DAYS[2] + "T18:00:00Z")
    marks = {(DAYS[0], "AAA"): 120, (DAYS[1], "AAA"): 90}
    rows, days = run([first, middle, last], marks=marks)
    assert [r["account_size"] for r in rows] == [100000, 102000, 100000]
    assert [r["shares"] for r in rows] == [100, 102, 100]
    assert [d["nav"] for d in days] == [102000, 99000, 100500]
    assert days[0]["exposure_pct"] == pytest.approx(100 * 12000 / 102000)
    assert days[2]["open_risk"] == 500
    assert run([first, middle, last], marks={**marks, (DAYS[1], "AAA"): 200})[0] == rows
    with pytest.raises(ValueError, match="mark"):
        run([first])


def test_one_x_identity_and_zero_shares_are_costless():
    cfg = {"fee_per_order": 10, "max_sector_pct": 10}
    rows, daily = run([BASE, SECOND], cfg)
    assert rows[1]["shares"] == rows[1]["costs"] == 0
    assert daily[0]["costs"] == 20
    assert (rows, daily) == run([BASE, SECOND], cfg, mult=1.0)


def test_bad_dates_ids_and_stops():
    with pytest.raises(ValueError, match="dates"):
        run([dict(BASE, exit_at=BASE["decision_at"])])
    with pytest.raises(ValueError, match="duplicate"):
        run([BASE, BASE])
    with pytest.raises(ValueError, match="risk"):
        net_r(dict(BASE, stop=101), CONFIG)


def test_repeating_open_budget_pct_round_trips_without_losing_a_share(tmp_path):
    # The first entry leaves NAV of 99,992 and open risk of 500.
    # The remaining 499.92 dollars are exactly 49,992 cents of stop risk,
    # but the nearest float percentage in the stock CLI floors to 49,991.
    cheap = dict(SECOND, entry=1.03, stop=1.02)
    rows, _ = run([BASE, cheap], {"fee_per_order": 8, "max_open_risk_pct": 1})
    row = rows[1]
    assert row["shares"] == row["risk_shares"] == 49992
    assert row["initial_risk"] == 499.92
    assert row["handoff_risk_pct"] != row["risk_pct"]
    check_sizer(tmp_path, row)


def test_exit_fees_cannot_borrow_cash_against_another_position():
    # 100 shares in each order leaves $0 cash after the two entry fees.
    # A gap to zero cannot fund the exit fee, even with positive account NAV.
    gap = dict(BASE, exit_price=0)
    with pytest.raises(ValueError, match="exit costs"):
        run(
            [gap, SECOND],
            {
                "capital": 20002,
                "base_risk_pct": 2.5,
                "max_trade_risk_pct": 3,
                "max_open_risk_pct": 6,
                "fee_per_order": 1,
            },
        )


def test_peak_open_risk_uses_closing_equity_on_the_same_day():
    held = dict(BASE, exit_at=DAYS[1] + "T14:30:00Z")
    _, days = run([held], marks={(DAYS[0], "AAA"): 96})
    assert days[0]["nav"] == 99600
    assert days[0]["open_risk_pct"] == pytest.approx(500 * 100 / 99600)


def test_peak_open_risk_includes_entry_fee_before_same_day_exit():
    _, days = run([BASE], {"fee_per_order": 10})
    assert days[0]["open_risk_pct"] == pytest.approx(500 * 100 / 99990)


def test_exit_loss_can_raise_remaining_risk_before_recovery():
    early = dict(SECOND, stop=99.99, exit_price=50, exit_at=DAYS[0] + "T16:00:00Z")
    _, days = run([BASE, early])
    # Selling 900 BBB shares cuts NAV by 45,000 while AAA still risks 500.
    assert days[0]["open_risk"] == 509
    assert days[0]["open_risk_pct"] == pytest.approx(500 * 100 / 55000)


@pytest.mark.parametrize("blocked", [True, False])
@pytest.mark.parametrize("hypothetical_price", [96, 120])
def test_unfilled_exit_cannot_mark_another_lot(blocked, hypothetical_price):
    # A 10% cap leaves no room for a second AAA order, even without a block.
    missed = dict(
        BASE,
        signal_id="skipped",
        blocked=blocked,
        decision_at=DAYS[0] + "T15:00:00Z",
        exit_at=DAYS[0] + "T15:30:00Z",
        label_at=DAYS[0] + "T19:30:00Z",
        exit_price=hypothetical_price,
    )
    later = dict(SECOND, decision_at=DAYS[0] + "T16:00:00Z")
    rows, daily = run([BASE, missed, later], {"max_position_pct": 25 if blocked else 10})
    assert [row["shares"] for row in rows] == [100, 0, 100]
    assert rows[2]["account_size"] == 100000
    assert daily[0]["open_risk_pct"] == 1


def test_funded_exit_price_is_observable_before_label_matures():
    filled = dict(
        BASE,
        signal_id="filled",
        decision_at=DAYS[0] + "T15:00:00Z",
        exit_at=DAYS[0] + "T15:30:00Z",
        label_at=DAYS[0] + "T19:30:00Z",
        exit_price=120,
    )
    later = dict(SECOND, decision_at=DAYS[0] + "T16:00:00Z")
    rows, _ = run([BASE, filled, later], {"max_position_pct": 25})
    # The earlier exit realizes $2,000 and marks the other 100 shares up by $2,000.
    assert rows[2]["account_size"] == 104000
    assert rows[2]["shares"] == 104


def test_direct_replay_cannot_split_symbol_cap_by_case():
    alias = dict(SECOND, symbol="aaa", sector="x")
    rows, _ = run([BASE, alias], {"max_position_pct": 10})
    assert [row["shares"] for row in rows] == [100, 0]
