"""Hand-calculated flow examples for the intraday market state builder."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from radar_flow import flow_features
from radar_state import build_snapshot

OPEN = datetime(2026, 3, 12, 9, 30, tzinfo=timezone(timedelta(hours=-4)))


def event(at, received=None, **fields):
    return {
        "timestamp": OPEN + timedelta(seconds=at),
        "received_at": OPEN + timedelta(seconds=received if received is not None else at),
        **fields,
    }


def quote(at, bid=99.99, ask=100.01, received=None):
    return event(at, received, type="quote", id=f"q-{at}-{bid}-{ask}", revision=0, bid=bid, ask=ask)


def trade(at, price, size, received=None):
    return event(at, received, type="trade", price=price, size=size)


def features(*events, end=30, age=5):
    return flow_features(events, OPEN + timedelta(seconds=end), age, 60, OPEN)


def test_observed_rate_and_signed_volume():
    out = features(quote(25), trade(26, 100.01, 10), trade(27, 99.99, 4), trade(28, 100, 2))
    assert out == {
        "quote_status": "ok",
        "quote_at": "2026-03-12T13:30:25Z",
        "quote_received_at": "2026-03-12T13:30:25Z",
        "spread_usd": 0.02,
        "spread_bps": 2.0,
        "trade_at": "2026-03-12T13:30:28Z",
        "trade_received_at": "2026-03-12T13:30:28Z",
        "trade_count": 3,
        "trades_per_min": 6,
        "signed_volume": 6,
        "unknown_volume": 2,
        "method": "quote_midpoint",
    }


def test_ohlcv_only():
    out = features()
    assert out["quote_status"] == "missing"
    assert all(value is None for key, value in out.items() if key not in ("quote_status", "method"))


def test_receipt_and_event_clocks_and_permutations():
    events = [
        quote(25),
        quote(26, 101, 102, received=30),  # Too late for the print.
        trade(27, 100.01, 8, received=29),
        quote(28, 102, 103),  # Known when the trade arrived, but happened after it.
        trade(29, 102.01, 3, received=31),  # Arrives after snapshot.
        quote(31),
    ]
    out = features(*events)
    assert out == features(*reversed(events))
    assert out["signed_volume"] == 8
    assert out["unknown_volume"] == 0
    assert out["trade_received_at"].endswith("29Z")
    assert out["quote_at"].endswith("28Z")
    assert out["spread_bps"] == pytest.approx(10_000 / 102.5)


def test_tied_quotes_do_not_use_input_order():
    events = [quote(26, 100, 101, received=28), quote(26), trade(29, 100.01, 20)]
    out = features(*events)
    assert out == features(*reversed(events))
    assert out["quote_status"] == "ambiguous"
    assert out["quote_received_at"].endswith("28Z")
    assert out["spread_usd"] is out["signed_volume"] is None
    assert out["unknown_volume"] == 20


def test_same_time_quote_received_later_does_not_sign_earlier_print():
    # A quote with the same event timestamp but a later receipt is unavailable.
    out = features(quote(28, received=29), trade(28, 100.01, 10))
    assert out["quote_status"] == "ok"
    assert out["signed_volume"] is None
    assert out["unknown_volume"] == 10


def test_each_print_matches_the_quote_revision_known_by_its_receipt():
    first = quote(26)
    correction = dict(quote(26, 101, 102, received=28), id=first["id"], revision=2)
    older_revision = dict(quote(26, 98, 99, received=29), id=first["id"], revision=1)
    events = [
        quote(25, 101.19, 101.21),
        first,
        correction,
        older_revision,
        trade(26, 100.01, 20, received=27),
        trade(28, 100.01, 3),
        trade(29, 100.01, 5),
    ]
    out = features(*events)
    assert out == features(*reversed(events))
    assert out["quote_status"] == "ok"
    assert out["spread_usd"] == 1
    assert out["quote_received_at"].endswith("28Z")
    assert out["signed_volume"] == 20 - 3 - 5
    assert out["unknown_volume"] == 0


def test_visible_events_preserve_the_original_quote_for_prior_trades():
    path = Path(__file__).resolve().parents[2] / "assets" / "replay.json"
    packet = json.loads(path.read_text(encoding="utf-8"))
    original = next(e for e in packet["events"] if e["id"] == "q1")
    packet["events"].append(
        dict(original, revision=1, received_at="2025-01-10T14:35:12Z", bid=101.2, ask=101.4)
    )
    flow = build_snapshot(packet)["rows"][0]["flow"]
    assert flow["quote_received_at"] == "2025-01-10T14:35:12Z"
    assert flow["spread_usd"] == 0.2
    assert flow["signed_volume"] == 20
    assert flow["unknown_volume"] == 10


def test_same_midpoint_is_unknown_and_offsetting_classified_prints_are_zero():
    events = [quote(25, 0.1, 0.2), trade(26, 0.15, 6), trade(27, 0.2, 2), trade(27, 0.1, 2, 28)]
    out = features(*events)
    assert out["signed_volume"] == 0
    assert out["unknown_volume"] == 6
    assert out["trade_received_at"].endswith("28Z")
    assert out == features(*reversed(events))


def test_age_at_print_and_snapshot_are_independent():
    out = features(quote(10), trade(15, 99.99, 4), trade(16, 100.01, 10))
    assert out["quote_status"] == "stale"
    assert out["spread_bps"] is out["spread_usd"] is None
    assert out["signed_volume"] == -4
    assert out["unknown_volume"] == 10


def test_open_and_window_boundaries():
    assert features(quote(-1), trade(-1, 100.01, 3), trade(0, 100.01, 4), end=0) == {
        **features(end=0),
        "trade_at": "2026-03-12T13:30:00Z",
        "trade_received_at": "2026-03-12T13:30:00Z",
        "trade_count": 1,
        "unknown_volume": 4,
    }
    out = features(trade(10, 100, 4), trade(70, 101, 6), end=70)
    assert out["trade_count"] == out["trades_per_min"] == 1
    assert out["unknown_volume"] == 6
    assert out["signed_volume"] is None


def test_locked_quote_is_zero_spread_but_cannot_sign_trade():
    out = features(quote(28, 100, 100), trade(29, 101, 3))
    assert out["spread_bps"] == out["spread_usd"] == 0
    assert out["signed_volume"] is None
    assert out["unknown_volume"] == 3
