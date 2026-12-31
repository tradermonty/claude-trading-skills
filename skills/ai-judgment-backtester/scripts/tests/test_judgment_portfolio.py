"""The replay only spends available cash and uses actually observed future prints."""

from copy import deepcopy

import pytest
from judgment_portfolio import simulate

DAY = "2025-01-10"
NEXT = "2025-01-13"


def stamp(minute, day=DAY):
    return f"{day}T15:{minute:02d}:00Z"


def policy(**overrides):
    plan = dict(
        initial_capital=1000,
        slots=1,
        allocation_usd=1000,
        delay_ms=0,
        slippage_bps=0,
        fee_bps=0,
        hold_seconds=120,
        resolution="quote",
        sessions=[
            dict(session_id=day, open=stamp(0, day), close=stamp(10, day)) for day in (DAY, NEXT)
        ],
    )
    return {**plan, **overrides}


def order(symbol="A", minute=0, day=DAY, **overrides):
    item = dict(
        symbol=symbol,
        id=f"{symbol}.{minute}.{day}",
        session_id=day,
        decision_at=stamp(minute, day),
        expires_at=stamp(9, day),
        max_entry=None,
        rank=1,
    )
    return {**item, **overrides}


def print_at(minute, price=100, symbol="A", day=DAY, **overrides):
    return {**dict(symbol=symbol, at=stamp(minute, day), bid=price, ask=price), **overrides}


def test_no_selection_flat_even_on_empty_tape():
    result = simulate(policy(), [], [])
    assert result["attempts"] == []
    assert [row["net"] for row in result["daily"]] == [0, 0]
    assert result["ending_equity"] == 1000
    assert result["exposure_pct"] == result["drawdown_pct"] == 0


def test_costs_fill_at_ask_exit_at_bid_integer_budget():
    plan = policy(slippage_bps=100, fee_bps=100)
    tape = [print_at(0, 1), print_at(1, 99, ask=100), print_at(2, 80), print_at(3, 110, ask=111)]
    before = deepcopy(tape)
    result = simulate(plan, [order()], tape)
    (attempt,) = result["attempts"]
    assert tape == before
    assert attempt["shares"] == 9
    assert (attempt["entry_price"], attempt["exit_price"]) == pytest.approx((101, 108.9))
    net = 9 * (108.9 * 0.99 - 101 * 1.01)
    assert attempt["net"] == pytest.approx(net)
    assert result["daily"][1]["start_equity"] == pytest.approx(1000 + net)
    assert result["ending_equity"] == pytest.approx(1000 + net)
    assert attempt["mae_pct"] == pytest.approx((80 * 0.99 * 0.99 / (101 * 1.01) - 1) * 100)
    assert attempt["mfe_pct"] == pytest.approx((108.9 * 0.99 / (101 * 1.01) - 1) * 100)
    assert result["drawdown_pct"] == pytest.approx(9 * (101 * 1.01 - 80 * 0.99 * 0.99) / 10)
    assert result["daily"][0]["exposure_pct"] == pytest.approx(9 * 101 * 1.01 / 1000 * 20)


def test_delay_subsecond_release_cannot_fill_equal_or_earlier():
    release = stamp(0)[:-1] + ".250000Z"
    ready = stamp(0)[:-1] + ".750000Z"
    after = stamp(0)[:-1] + ".750001Z"
    tape = [print_at(0, 1, at=ready), print_at(0, 100, at=after), print_at(2, 3), print_at(3, 110)]
    result = simulate(policy(delay_ms=500), [order(decision_at=release)], tape)
    (a,) = result["attempts"]
    assert (a["entry_at"], a["exit_at"], a["net"]) == (after, stamp(3), 100)


def test_reservations_slots_and_reuse_exactly_on_exit():
    orders = [order("D", 4), order("B", 0, rank=2), order("A"), order("C", 3), order("A", 1)]
    tape = [
        print_at(1, 100, "B"),
        print_at(2),
        print_at(4, 110),
        print_at(5, 110, "D"),
        print_at(7, 110, "D"),
    ]
    data = simulate(policy(), orders, tape)
    outcomes = {a["id"]: a for a in data["attempts"]}
    assert outcomes[orders[0]["id"]]["shares"] == 9
    assert outcomes[orders[2]["id"]]["net"] == 100
    for i in (1, 3, 4):
        a = outcomes[orders[i]["id"]]
        assert (a["status"], a["net"]) == ("unfilled", 0)
    assert data["ending_equity"] == 1100


def test_shared_cash_no_leverage_and_parallel_portfolios():
    orders = [order(), order("B", rank=2), order("C", rank=3)]
    tape = [print_at(1, 100, s) for s in "ABC"] + [print_at(3, 90, s) for s in "ABC"]
    p = policy(allocation_usd=700, slots=3)
    first = simulate(p, orders, tape)
    assert sorted(a["shares"] for a in first["attempts"]) == [0, 3, 7]
    assert first["ending_equity"] == 900
    assert simulate(p, orders, tape) == first


@pytest.mark.parametrize(
    "obs, reason",
    [
        ([print_at(1, 120), print_at(2, 80), print_at(4, 120)], "entry_cap"),
        ([print_at(2), print_at(3)], "expired"),
        ([print_at(1, 1001)], "insufficient_cash"),
    ],
)
def test_first_quote_only_and_exclusive_expiry(obs, reason):
    (attempt,) = simulate(
        policy(),
        [order(max_entry=105 if reason == "entry_cap" else None, expires_at=stamp(2))],
        obs,
    )["attempts"]
    assert (attempt["status"], attempt["reason"], attempt["net"]) == ("unfilled", reason, 0)


def test_entry_deadline_before_ready_and_holding_window_are_deterministic():
    result = simulate(policy(delay_ms=60000), [order(expires_at=stamp(1)), order("B", 7)], [])
    assert result["daily"][0]["complete"]
    assert all(row["status"] == "unfilled" for row in result["attempts"])


@pytest.mark.parametrize("tape", [[], [print_at(1, 100), print_at(2, 101)]])
def test_missing_entry_or_exit_blocks_a_fictitious_restart(tape):
    later = [print_at(1, 100, day=NEXT), print_at(3, 101, day=NEXT)]
    out = simulate(policy(), [order(), order(day=NEXT)], tape + later)
    assert all(a["status"] == "missing" and a["net"] is None for a in out["attempts"])
    assert all(not d["complete"] and d["net"] is None for d in out["daily"])
    assert out["ending_equity"] is None
    if tape:
        assert out["attempts"][0]["shares"] == 10
        assert out["attempts"][0]["entry_at"] == stamp(1)


def test_minute_tape_accepts_only_observed_boundaries_and_future_cannot_change_entry():
    plan = policy(resolution="minute", delay_ms=100)
    obs = [print_at(1), print_at(3, 101)]
    a = simulate(plan, [order()], obs)["attempts"][0]
    obs[1] = print_at(3, 50)
    b = simulate(plan, [order()], obs)["attempts"][0]
    assert a["net"] != b["net"]
    assert (a["entry_price"], a["shares"], a["entry_at"]) == (
        b["entry_price"],
        b["shares"],
        b["entry_at"],
    )
    with pytest.raises(ValueError):
        simulate(plan, [order()], [print_at(1, at=stamp(1)[:-1] + ".500000Z")])


@pytest.mark.parametrize(
    "bad",
    [
        {"ask": float("nan")},
        {"bid": False},
        {"bid": 103},
        {"ask": 0},
        {"bid": -1},
        {"symbol": ""},
        {"at": stamp(11)},
    ],
)
def test_reject_invalid_quote(bad):
    with pytest.raises(ValueError):
        simulate(policy(), [order()], [{**print_at(1), **bad}])


@pytest.mark.parametrize(
    "overrides",
    [
        {"slots": False},
        {"initial_capital": 0},
        {"delay_ms": -1},
        {"hold_seconds": 0},
        {"fee_bps": 10000},
        {"resolution": "second"},
        {"allocation_usd": -1},
    ],
)
def test_reject_invalid_policy(overrides):
    with pytest.raises(ValueError):
        simulate(policy(**overrides), [], [])


def test_duplicate_print_or_intent_fails_closed():
    with pytest.raises(ValueError):
        simulate(policy(), [order()], [print_at(1), print_at(1)])
    with pytest.raises(ValueError):
        simulate(policy(), [order(), order()], [])


def test_minute_deadline_precludes_execution_without_market_evidence():
    # There is no possible minute observation strictly between decision and expiry.
    result = simulate(policy(resolution="minute"), [order(expires_at=stamp(1))], [])
    assert result["complete"] and result["attempts"][0]["status"] == "unfilled"


def test_missing_exit_locks_prior_capital_and_pending_expiry_releases_it():
    intents = [order(expires_at=stamp(2)), order("B", 2), order("C", 6)]
    tape = [print_at(2, 100), print_at(3, 100, "B"), print_at(7, 100, "C"), print_at(9, 90, "C")]
    result = simulate(policy(), intents, tape)
    assert [row["reason"] for row in result["attempts"]] == [
        "expired",
        "missing_exit",
        "slots_full",
    ]
    assert result["daily"][0]["net"] is None


def test_exact_session_close_exit_and_later_opening_cash():
    orders = [order(minute=7), order(day=NEXT)]
    tape = [print_at(8), print_at(10, 90), print_at(1, 100, day=NEXT), print_at(3, 101, day=NEXT)]
    result = simulate(policy(), orders, tape)
    assert [r["net"] for r in result["daily"]] == [-100, 9]
    assert [a["shares"] for a in result["attempts"]] == [10, 9]
    assert result["drawdown_pct"] == 10
    assert result["ending_equity"] == 909


def test_expired_pending_never_takes_a_quote_or_slot_from_a_later_order():
    orders = [order(expires_at=stamp(2)), order(minute=2)]
    tape = [print_at(3), print_at(5)]
    result = simulate(policy(), orders, tape)
    assert result["complete"]
    assert [a["status"] for a in result["attempts"]] == ["unfilled", "filled"]
    assert result["attempts"][1]["entry_at"] == stamp(3)


def test_future_quote_cannot_alter_earlier_overlap_fills():
    orders = [order(expires_at=stamp(1)), order("B", minute=2)]
    tape = [print_at(3, 100, "B"), print_at(5, 100, "B")]
    no_tape = simulate(policy(), orders, tape)
    late = simulate(policy(), orders, tape + [print_at(8)])
    assert no_tape["attempts"][0]["net"] is None
    assert late["attempts"][0]["net"] == 0
    assert no_tape["attempts"][1] == late["attempts"][1]
