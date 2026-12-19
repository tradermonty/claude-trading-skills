"""Exercise the same rolling detector and volume rule used at a real close."""

import sys

import pytest

from scripts.ftd_study.detector import decisions, detector_config, session_dates


@pytest.fixture(autouse=True)
def defaults(monkeypatch):
    for key in (
        "FTD_RESUME_NEW_HIGH",
        "FTD_CORRECTION_DD_COUNT",
        "FTD_CORRECTION_MIN_DRAWDOWN_PCT",
    ):
        monkeypatch.delenv(key, raising=False)


def _bar(day, price, volume=1000):
    return {
        "date": day,
        "open": price,
        "close": price,
        "high": price + 0.6,
        "low": price - 0.5,
        "volume": volume,
    }


@pytest.fixture
def rally():
    pytest.importorskip("pandas_market_calendars")
    dates = session_dates("2022-10-03", "2024-12-09")[-505:]
    bars = [_bar(day, 105.0) for day in dates]
    # A correction, a frozen low of 98.4 and three rising sessions.
    closes = [106.0, 104.0, 102.5, 101.0, 99.5, 98.9, 100.5, 100.7, 100.9, 102.5]
    for i, price in enumerate(closes, 490):
        bars[i] = _bar(dates[i], price)
    assert dates[497:500] == ["2024-11-27", "2024-11-29", "2024-12-02"]
    bars[497]["volume"] = 1200
    bars[498]["volume"] = 500
    bars[499]["volume"] = 1500
    return dates, bars


def test_frozen_defaults_and_imports(rally, monkeypatch):
    other_skill = object()
    monkeypatch.setitem(sys.modules, "rally_tracker", other_skill)
    before = sys.path[:]
    config = detector_config()
    assert config["lookback_sessions"] == 500
    assert config["parameters"]["ftd_day_start"] == 4
    assert len(config["sha256"]["post_ftd_monitor.py"]) == 64
    assert sys.modules["rally_tracker"] is other_skill
    assert sys.path == before


def test_reject_override_even_before_evaluation(monkeypatch):
    monkeypatch.setenv("FTD_CORRECTION_DD_COUNT", "7")
    with pytest.raises(ValueError, match="FTD_CORRECTION_DD_COUNT"):
        detector_config()


def test_event_score_frozen_before_day_five_and_not_recounted(rally):
    dates, bars = rally
    peer = [_bar(day, 100) for day in dates]
    series = {"^GSPC": bars, "^IXIC": peer}
    clean = decisions(dates, series)["^GSPC"]
    assert clean[498] == {"kind": "excluded", "reason": "warmup"}
    assert clean[499]["kind"] == "event"
    assert clean[499]["ftd_date"] == dates[499]
    assert clean[499]["rally_low"] == pytest.approx(98.4)
    assert clean[499]["score"] == 80
    assert clean[504]["score"] == 90
    assert all(row["state"] == "FTD_CONFIRMED" for row in clean[499:])
    assert sum(row["kind"] == "event" for row in clean) == 1

    # A distribution day changes the fifth-session reading only prospectively.
    bars[500] = _bar(dates[500], 102.1, 2000)
    revised = decisions(dates, series)["^GSPC"]
    assert revised[:500] == clean[:500]
    assert revised[504]["score"] < clean[504]["score"]


def test_early_close_volume_reference_and_later_confirmation(rally):
    dates, bars = rally
    bars[499]["volume"] = 1000  # Beats the half day but not the full Wednesday.
    bars[500] = _bar(dates[500], 104.5, 1500)
    rows = decisions(dates, {"^GSPC": bars, "QQQ": bars})
    assert rows["QQQ"][499]["kind"] == "control"
    assert rows["QQQ"][499]["stage"] == 4
    for symbol in rows:
        assert rows[symbol][500]["kind"] == "event"
        assert rows[symbol][500]["ftd_date"] == dates[500]
        assert rows[symbol][500]["stage"] == 5
    assert rows["^GSPC"][500]["score_source"] == "^GSPC"
    assert rows["QQQ"][500]["score"] is None


def test_resumed_high_does_not_confirm(rally):
    dates, bars = rally
    bars[499] = _bar(dates[499], 107.0, 1000)
    row = decisions(dates, {"^GSPC": bars, "^IXIC": bars})["^IXIC"][499]
    assert row["state"] == "UPTREND_RESUMED"
    assert row["kind"] == "other"
    assert row["score"] is None and row["ftd_date"] is None


def test_rally_low_touch_then_strict_breach(rally):
    dates, bars = rally
    bars[500]["low"] = bars[495]["low"]
    bars[501]["low"] = bars[495]["low"] - 0.01
    rows = decisions(dates, {"^GSPC": bars, "^IXIC": bars})["^GSPC"]
    assert rows[500]["state"] == "FTD_CONFIRMED"
    assert rows[501]["state"] == "FTD_INVALIDATED"


def test_missing_or_mixed_session_blocks_both_readings(rally):
    dates, bars = rally
    peer = bars.copy()
    peer[498] = None
    pair = {"^GSPC": bars, "^IXIC": peer}
    for rows in decisions(dates, pair).values():
        assert rows[499] == {"kind": "excluded", "reason": "missing_bar"}
    peer[498] = bars[497]
    for rows in decisions(dates, pair).values():
        assert rows[499] == {"kind": "excluded", "reason": "misaligned_bar"}
    with pytest.raises(ValueError, match="complete XNYS"):
        shortened = dates[:498] + dates[499:]
        decisions(shortened, {"^GSPC": bars[1:], "^IXIC": bars[1:]})
