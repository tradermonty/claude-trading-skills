"""Tests for the broader setup-candidate tier (VCP variant + cup-with-handle / cheat)."""

import pytest
from calculators.setup_candidate_calculator import calculate_setup_candidate


def _bars(closes, spread=0.01, start="2021-01-01"):
    """Build newest-first daily bars from an oldest-first close path."""
    from datetime import date, timedelta

    d0 = date.fromisoformat(start)
    out = []
    for i, c in enumerate(closes):
        out.append(
            {
                "date": (d0 + timedelta(days=i)).isoformat(),
                "open": c,
                "high": c * (1 + spread),
                "low": c * (1 - spread),
                "close": c,
                "volume": 1_000_000,
            }
        )
    return list(reversed(out))


def _line(a, b, n):
    """n points from a towards b (excluding b)."""
    return [a + (b - a) * i / n for i in range(n)]


def _uptrend(n=140, start=50.0, end=100.0):
    return _line(start, end, n)


def test_vcp_candidate_with_tightening_contractions():
    path = (
        _uptrend()
        + _line(100, 80, 15)  # T1 20%
        + _line(80, 99, 15)
        + _line(99, 90, 10)  # T2 ~9%
        + _line(90, 98.5, 10)
        + _line(98.5, 95, 6)  # T3 ~3.5%, unconfirmed final pullback
        + [96.5, 97.0]
    )
    r = calculate_setup_candidate(_bars(path))
    assert r["candidate"] is True
    assert r["setup_type"] == "vcp"
    assert r["vcp_traits"]["num_contractions"] >= 2
    assert r["pivot_price"] == pytest.approx(99.5, rel=0.03)
    assert -8.0 <= r["distance_to_pivot_pct"] <= 3.0


def test_cup_with_handle_candidate():
    path = (
        _uptrend(140, 50, 100)
        + _line(100, 75, 30)  # cup down 25%
        + _line(75, 99, 35)  # right side back near the lip
        + _line(99, 94, 6)  # handle ~5%, upper third
        + [95.0, 96.0, 96.5]
    )
    r = calculate_setup_candidate(_bars(path))
    assert r["candidate"] is True
    assert r["setup_type"] in ("vcp", "cup_with_handle")
    cup = r["cup"]
    assert cup is not None
    assert cup["entry_zone"] == "handle"
    assert 15 <= cup["depth_pct"] <= 35


def test_cheat_entry_in_middle_third():
    path = (
        _uptrend(140, 50, 100)
        + _line(100, 70, 30)  # cup down 30%
        + _line(70, 85, 20)  # recover into the middle third
        + _line(85, 81, 5)  # tight pause ~5%
        + [82.0, 83.0, 83.5, 84.0]
    )
    r = calculate_setup_candidate(_bars(path))
    assert r["cup"] is not None
    assert r["cup"]["entry_zone"] in ("cheat", "low_cheat")
    assert r["candidate"] is True
    # a tight pause after a deep first leg is also a two-contraction VCP; either label is fine,
    # but the cup details must still describe the cheat
    assert r["setup_type"] in ("vcp", "cup_with_handle")


def test_already_broken_out_is_not_a_candidate():
    path = (
        _uptrend(140, 50, 100)
        + _line(100, 75, 30)
        + _line(75, 99, 35)
        + _line(99, 94, 6)
        + _line(94, 118, 6)  # breaks out far above the handle high and the left lip
        + _line(118, 100, 4)  # and falls back: the base is spent, no fresh pause yet
    )
    r = calculate_setup_candidate(_bars(path))
    assert r["candidate"] is False


def test_downtrend_is_not_a_candidate():
    path = _line(100, 50, 260)
    r = calculate_setup_candidate(_bars(path))
    assert r["candidate"] is False
    assert r["setup_type"] is None


def test_far_below_pivot_is_not_a_candidate():
    path = _uptrend(140, 50, 100) + _line(100, 75, 30) + _line(75, 80, 10)
    r = calculate_setup_candidate(_bars(path))
    assert r["candidate"] is False


def test_short_history_does_not_crash():
    r = calculate_setup_candidate(_bars(_line(10, 12, 20)))
    assert r["candidate"] is False
    assert "error" in r


def test_empty_history():
    r = calculate_setup_candidate([])
    assert r["candidate"] is False
    assert r["error"]


def test_vcp_footprint_notation():
    path = (
        _uptrend()
        + _line(100, 80, 15)
        + _line(80, 99, 15)
        + _line(99, 90, 10)
        + _line(90, 98.5, 10)
        + _line(98.5, 95, 6)
        + [96.5, 97.0]
    )
    r = calculate_setup_candidate(_bars(path))
    fp = r["vcp_traits"]["footprint"]
    assert fp.endswith("T")
    assert "W" in fp and "/" in fp


def test_nonfinite_older_high_does_not_crash():
    bars = _bars(
        _uptrend(140, 50, 100)
        + _line(100, 75, 30)
        + _line(75, 99, 35)
        + _line(99, 94, 6)
        + [95.0, 96.0, 96.5]
    )
    bars[121]["high"] = float("inf")
    r = calculate_setup_candidate(bars)  # must not raise
    assert r["candidate"] in (True, False)
    bars[60]["low"] = float("nan")
    calculate_setup_candidate(bars)


def test_pause_needs_two_bars_after_the_high():
    base = _uptrend(140, 50, 100) + _line(100, 75, 30) + _line(75, 99, 35)
    one_after = calculate_setup_candidate(_bars(base + [99.5, 97.0]))
    # the high plus one more bar is too short a pause for a handle or cheat
    assert one_after["cup"] is None or one_after["cup"]["pause_bars"] >= 3
    two_after = calculate_setup_candidate(_bars(base + [99.5, 97.0, 97.5]))
    if two_after["cup"] is not None:
        # pause_bars counts the pause high itself, so the minimum is 3
        assert two_after["cup"]["pause_bars"] >= 3


def test_stale_older_pattern_does_not_hide_a_live_one():
    path = (
        _uptrend(60, 50, 100)
        # an older three-contraction pattern under 100 ...
        + _line(100, 80, 15)
        + _line(80, 99, 15)
        + _line(99, 90, 10)
        + _line(90, 98.5, 10)
        + _line(98.5, 95, 6)
        # ... that broke out (closes well above its pivot), so it is spent
        + _line(95, 110, 12)
        # a live two-contraction pattern from the new high
        + _line(110, 76, 20)  # ~31%
        + _line(76, 108, 25)
        + _line(108, 97, 10)  # ~10%
        + _line(97, 103.5, 6)
    )
    r = calculate_setup_candidate(_bars(path))
    assert r["candidate"] is True
    assert r["pivot_price"] == pytest.approx(108 * 1.01, rel=0.03)
