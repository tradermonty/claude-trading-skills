"""Codex review round 4: binary float error must not drop a share on truncation."""

from vol_target_core import trade_quantity, weight_gap


def test_weight_gap_is_decimal_exact():
    assert weight_gap(0.30, 0.10) == 0.2


def test_whole_share_not_lost_to_float_error():
    out = trade_quantity(weight_gap(0.30, 0.10), 10000.0, 100.0, False, 0)
    assert (out["side"], out["trade_quantity"]) == ("BUY", 20)
    assert out["trade_notional"] == 2000.0


def test_fractional_quantity_not_lost_to_float_error():
    out = trade_quantity(weight_gap(0.30, 0.10), 10000.0, 100.0, True, 3)
    assert out["trade_quantity"] == 20.0


def test_sell_side_keeps_toward_zero_rounding():
    out = trade_quantity(weight_gap(0.10, 0.30), 10000.0, 30.0, False, 0)
    assert (out["side"], out["trade_quantity"]) == ("SELL", 66)
