"""Optional stalling days counted as distribution days (off by default).

FTD_STALLING_DD (on/off, default off), FTD_STALLING_MAX_GAIN_PCT (0..1.0, default 0.4) and
FTD_STALLING_REQUIRE_LOWER_HALF (on/off, default on). The stalling definition varies by source.
"""

import pytest
from rally_tracker import resolve_parameters
from test_stateful_replay import VOL, B, advance, distribution_bars, long_advance_history, run

DD = "FTD_STALLING_DD"
GAIN = "FTD_STALLING_MAX_GAIN_PCT"
HALF = "FTD_STALLING_REQUIRE_LOWER_HALF"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (DD, GAIN, HALF, "FTD_RESUME_NEW_HIGH"):
        monkeypatch.delenv(name, raising=False)


def stalling_bar(prev, gain_pct, *, vol=None, position=0.4, high_pad=0.01):
    """A bar whose close is gain_pct above prev, closing at `position` of its range."""
    close = prev["close"] * (1 + gain_pct / 100)
    low = close * 0.99
    high = low + (close - low) / position
    return B(close, low=low, high=high, vol=prev["volume"] + 1 if vol is None else vol)


def base_history():
    return long_advance_history(60, step=0.002)


def kinds(result):
    return [d["kind"] for d in result["cycle"]["active_distribution_days"]]


def test_defaults_are_off_and_reproduce_the_current_behavior():
    params = resolve_parameters()
    assert params["stalling_dd"] is False
    assert params["stalling_max_gain_pct"] == 0.4
    assert params["stalling_require_lower_half"] is True
    base = base_history()
    stall = stalling_bar(base[-1], 0.2)
    off = run(base + [stall])
    assert off["cycle"]["active_distribution_days"] == []
    assert off["cycle"]["parameters"]["stalling_dd"] is False
    plain = run(base + distribution_bars(base[-1]["close"], 3))
    assert kinds(plain) == ["distribution"] * 3  # normal DDs are marked, behavior unchanged


def test_a_stalling_day_is_counted_and_marked_when_on(monkeypatch):
    monkeypatch.setenv(DD, "on")
    base = base_history()
    result = run(base + [stalling_bar(base[-1], 0.2)])
    assert kinds(result) == ["stalling"]
    assert result["cycle"]["parameters"]["stalling_dd"] is True


@pytest.mark.parametrize(
    "gain,counts",
    [(0.4, True), (0.41, False), (0.0, True), (-0.19, True), (-0.2, "normal"), (-0.5, "normal")],
)
def test_gain_and_decline_boundaries(monkeypatch, gain, counts):
    monkeypatch.setenv(DD, "on")
    base = base_history()
    result = run(base + [stalling_bar(base[-1], gain)])
    if counts == "normal":
        assert kinds(result) == ["distribution"]  # a -0.2% day is a normal DD, never stalling
    elif counts:
        assert kinds(result) == ["stalling"]
    else:
        assert kinds(result) == []


def test_the_max_gain_knob_moves_the_boundary(monkeypatch):
    monkeypatch.setenv(DD, "on")
    monkeypatch.setenv(GAIN, "0.2")
    base = base_history()
    assert kinds(run(base + [stalling_bar(base[-1], 0.2)])) == ["stalling"]
    assert kinds(run(base + [stalling_bar(base[-1], 0.25)])) == []
    monkeypatch.setenv(GAIN, "1.0")
    assert kinds(run(base + [stalling_bar(base[-1], 1.0)])) == ["stalling"]


def test_equal_volume_is_not_a_stalling_day(monkeypatch):
    monkeypatch.setenv(DD, "on")
    base = base_history()
    equal = stalling_bar(base[-1], 0.2, vol=base[-1]["volume"])
    assert kinds(run(base + [equal])) == []


def test_the_lower_half_rule_on_and_off(monkeypatch):
    monkeypatch.setenv(DD, "on")
    base = base_history()
    lower = stalling_bar(base[-1], 0.2, position=0.4)
    exactly_half = stalling_bar(base[-1], 0.2, position=0.5)
    upper = stalling_bar(base[-1], 0.2, position=0.8)
    assert kinds(run(base + [lower])) == ["stalling"]
    assert kinds(run(base + [exactly_half])) == []  # strictly below 0.5
    assert kinds(run(base + [upper])) == []
    flat = B(
        base[-1]["close"] * 1.002, low=base[-1]["close"] * 1.002, high=base[-1]["close"] * 1.002
    )
    flat["volume"] = base[-1]["volume"] + 1
    assert kinds(run(base + [flat])) == []  # an invalid range is not a stalling day
    no_high = stalling_bar(base[-1], 0.2)
    del no_high["high"]
    assert kinds(run(base + [no_high])) == []
    monkeypatch.setenv(HALF, "off")
    assert kinds(run(base + [upper])) == ["stalling"]
    assert kinds(run(base + [flat])) == ["stalling"]
    assert resolve_parameters()["stalling_require_lower_half"] is False


def test_stalling_days_expire_like_normal_dds(monkeypatch):
    monkeypatch.setenv(DD, "on")
    base = base_history()
    stall = stalling_bar(base[-1], 0.2)
    quiet = advance(stall["close"], 25, step=0.0001)
    assert kinds(run(base + [stall] + quiet)) == ["stalling"]  # 25 sessions: still active
    assert kinds(run(base + [stall] + advance(stall["close"], 26, step=0.0001))) == []
    # a 5% higher high expires it earlier
    jump = B(stall["close"] * 1.03, high=stall["close"] * 1.052)
    assert kinds(run(base + [stall, jump])) == []


def mixed_distribution(n_normal, n_stalling):
    """n_normal down days (-1.5%) and n_stalling stalling days (+0.1%), volume rising."""
    bars = base_history()
    out, prev = [], bars[-1]
    order = ["n", "s"] * max(n_normal, n_stalling)
    normal_left, stalling_left = n_normal, n_stalling
    for kind in order:
        if kind == "n" and normal_left:
            normal_left -= 1
            close = prev["close"] * 0.985
            bar = B(close, vol=prev["volume"] + 1000)
        elif kind == "s" and stalling_left:
            stalling_left -= 1
            bar = stalling_bar(prev, 0.1)
        else:
            continue
        out.append(bar)
        prev = bar
    return bars + out


def test_stalling_days_push_the_count_to_the_pressure_and_correction_thresholds(monkeypatch):
    five_total = mixed_distribution(3, 2)
    six_total = mixed_distribution(4, 2)
    off = run(five_total)
    assert len(off["cycle"]["active_distribution_days"]) == 3  # only the 3 normal DDs
    assert "distribution" not in off["cycle"]["pressure_reasons"]
    assert run(six_total)["state"] == "FTD_CONFIRMED"  # 4 normal DDs: under the thresholds
    monkeypatch.setenv(DD, "on")
    pressured = run(five_total)
    assert len(pressured["cycle"]["active_distribution_days"]) == 5
    assert sorted(set(kinds(pressured))) == ["distribution", "stalling"]
    assert pressured["market_status"] == "uptrend_under_pressure"
    assert "distribution" in pressured["cycle"]["pressure_reasons"]
    ended = run(six_total)
    assert ended["state"] == "CORRECTION"
    assert ended["cycle"]["previous_ftd"]["end_reason"] == "distribution"


@pytest.mark.parametrize("value", ["yes", "1", "true"])
def test_invalid_on_off_values_warn_and_use_the_default(monkeypatch, capsys, value):
    monkeypatch.setenv(DD, value)
    monkeypatch.setenv(HALF, value)
    params = resolve_parameters()
    assert params["stalling_dd"] is False
    assert params["stalling_require_lower_half"] is True
    err = capsys.readouterr().err
    assert DD in err and HALF in err


@pytest.mark.parametrize("value", ["-0.1", "1.01", "nan", "abc"])
def test_invalid_max_gain_values_warn_and_use_the_default(monkeypatch, capsys, value):
    monkeypatch.setenv(GAIN, value)
    assert resolve_parameters()["stalling_max_gain_pct"] == 0.4
    assert GAIN in capsys.readouterr().err


@pytest.mark.parametrize("value,expected", [("0", 0.0), ("1.0", 1.0), ("0.25", 0.25)])
def test_valid_max_gain_values(monkeypatch, value, expected):
    monkeypatch.setenv(GAIN, value)
    assert resolve_parameters()["stalling_max_gain_pct"] == expected


def test_vol_constant_is_exposed():
    assert VOL == 1_000_000


def test_stalling_after_early_close_uses_previous_full_session_volume(monkeypatch):
    """After a half day (#892), stalling volume compares against the last full session."""
    from rally_tracker import _Replay

    monkeypatch.setenv(DD, "on")

    def make_bar(d, close, vol):
        return {
            "date": d,
            "open": close,
            "close": close,
            "high": close + 0.6,
            "low": close - 0.4,
            "volume": vol,
        }

    def step_after_half_day(monday_vol):
        bars = [
            make_bar("2025-11-25", 100.0, 1_000_000),
            make_bar("2025-11-26", 100.0, 1_000_000),  # last full session
            make_bar("2025-11-28", 100.0, 400_000),  # Black Friday early close
            make_bar("2025-12-01", 100.2, monday_vol),  # +0.2%, lower-half close
        ]
        replay = _Replay(bars, 0)
        replay.phase = "confirmed"
        replay.status = "confirmed"
        replay.ref_low = 90.0
        replay.peak_close = 100.0
        replay.peak_idx = 0
        replay.dds = []
        replay.ftd = {"ftd_low": 90.0}
        replay.ftd_low_breached = False
        replay.regained_sma = False
        replay._step_confirmed(3)
        return replay.dds

    # 900k beats the 400k half day, but not the 1M last full session -> not stalling.
    assert step_after_half_day(900_000) == []
    # 1.1M beats the 1M last full session -> stalling with previous_full_session reference.
    dds = step_after_half_day(1_100_000)
    assert len(dds) == 1
    assert dds[0]["kind"] == "stalling"
    assert dds[0]["volume_reference"] == {
        "basis": "previous_full_session",
        "date": "2025-11-26",
    }


@pytest.mark.parametrize(
    "field, offset, expected",
    [("low", 0.1, []), ("high", -0.1, []), ("low", 0, ["stalling"]), ("high", 0, [])],
)
def test_stalling_close_relative_to_range(monkeypatch, field, offset, expected):
    base = base_history()
    bar = stalling_bar(base[-1], 0.2)
    bar[field] = bar["close"] + offset
    assert kinds(run(base + [bar])) == []
    monkeypatch.setenv(DD, "on")
    assert kinds(run(base + [bar])) == expected


@pytest.mark.parametrize("field", ["high", "low", "close"])
def test_nonnumeric_stalling_fields(monkeypatch, field):
    monkeypatch.setenv(DD, "on")
    base = base_history()
    bar = stalling_bar(base[-1], 0.2)
    bar[field] = str(bar[field])
    result = run(base + [bar])
    if field == "high":
        assert kinds(result) == []
    else:
        assert result["data_gap"] is True
