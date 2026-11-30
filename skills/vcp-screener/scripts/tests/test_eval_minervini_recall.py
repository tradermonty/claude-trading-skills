"""Tests for the Minervini 2021 recall benchmark harness (no network)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import eval_minervini_recall as ev  # noqa: E402


def _bars(n, start_close=100.0):
    """n daily bars, newest first, dates 2021-01-01 + i (calendar days are fine here)."""
    out = []
    for i in range(n):
        c = start_close + i * 0.1
        out.append(
            {
                "date": f"2021-{1 + i // 28:02d}-{1 + i % 28:02d}",
                "open": c,
                "high": c + 1,
                "low": c - 1,
                "close": c,
                "volume": 1e6,
            }
        )
    return out[::-1]


def test_load_entries_reads_bundled_csv():
    entries = ev.load_entries(ev.DEFAULT_ENTRIES)
    assert len(entries) == 21
    assert entries[0] == ("ANF", "2021-01-04")
    assert ("TSLA", "2021-09-24") in entries


def test_judging_sessions_exclude_entry_day_and_later():
    hist = _bars(100)
    days = ev.judging_sessions(hist, "2021-03-05", window=10)
    assert len(days) == 10
    assert all(d < "2021-03-05" for d in days)
    assert days == sorted(days, reverse=True)
    assert days[0] == "2021-03-04"


def test_evaluate_entry_counts_candidate_near_pivot():
    hist = _bars(300)
    spy = _bars(300)
    calls = []

    def fake_analyze(symbol, historical, quote, sp500_history, **kw):
        calls.append(historical[0]["date"])
        assert sp500_history[0]["date"] == historical[0]["date"]  # aligned, no lookahead
        close = historical[0]["close"]
        hit = historical[0]["date"] == "2021-10-03"
        return {
            "valid_vcp": hit,
            "vcp_pattern": {"pivot_price": close * 1.02},
            "trend_template": {"raw_score": 100},
        }

    res = ev.evaluate_entry("XYZ", "2021-10-05", hist, spy, analyze=fake_analyze, window=10)
    assert res["status"] == "candidate"
    assert res["hit_dates"] == ["2021-10-03"]
    assert max(calls) < "2021-10-05"


def test_evaluate_entry_rejects_far_from_pivot_and_reports_reason():
    hist = _bars(300)

    def fake_analyze(symbol, historical, quote, sp500_history, **kw):
        return {
            "valid_vcp": True,
            "vcp_pattern": {"pivot_price": historical[0]["close"] * 1.5, "error": None},
            "trend_template": {"raw_score": 100},
        }

    res = ev.evaluate_entry("XYZ", "2021-10-05", hist, hist, analyze=fake_analyze, window=5)
    assert res["status"] == "no_signal"
    assert res["sessions_checked"] == 5


def test_vcp_candidate_field_also_counts():
    hist = _bars(300)

    def fake_analyze(symbol, historical, quote, sp500_history, **kw):
        return {
            "valid_vcp": False,
            "vcp_candidate": True,
            "vcp_pattern": {"pivot_price": historical[0]["close"]},
            "trend_template": {},
        }

    assert (
        ev.evaluate_entry("XYZ", "2021-10-05", hist, hist, analyze=fake_analyze)["status"]
        == "candidate"
    )


def test_insufficient_history_is_not_a_miss():
    res = ev.evaluate_entry("NEW", "2021-02-01", _bars(20), _bars(20), analyze=lambda *a, **k: {})
    assert res["status"] == "insufficient_data"


def test_missing_history_is_reported():
    res = ev.evaluate_entry("GONE", "2021-02-01", [], _bars(20), analyze=lambda *a, **k: {})
    assert res["status"] == "no_data"


def test_summary_counts_by_status():
    s = ev.summarize(
        [
            {"status": "candidate"},
            {"status": "no_signal"},
            {"status": "no_data"},
            {"status": "candidate"},
        ]
    )
    assert s == {
        "candidate": 2,
        "no_signal": 1,
        "insufficient_data": 0,
        "no_data": 1,
        "evaluable": 3,
        "total": 4,
    }


def test_setup_candidate_tier_is_counted_separately():
    hist = _bars(300)

    def fake_analyze(symbol, historical, quote, sp500_history, **kw):
        hit = historical[0]["date"] == "2021-10-02"
        return {
            "valid_vcp": False,
            "vcp_pattern": {"pivot_price": None},
            "trend_template": {},
            "setup_candidate": {
                "candidate": hit,
                "setup_type": "cup_with_handle" if hit else None,
                "entry_zone": "handle" if hit else None,
                "distance_to_pivot_pct": -2.0 if hit else None,
            },
        }

    res = ev.evaluate_entry("XYZ", "2021-10-05", hist, hist, analyze=fake_analyze)
    assert res["status"] == "no_signal"  # strict tier unchanged
    assert res["setup_status"] == "candidate"
    assert res["setup_hit_dates"] == ["2021-10-02"]
    assert res["setup_types"] == ["cup_with_handle"]


def test_setup_tier_evaluates_shorter_histories():
    # 40 bars: too short for the strict tier (60) but enough for the setup tier (30)
    res = ev.evaluate_entry("NEW", "2021-02-12", _bars(40), _bars(40), analyze=lambda *a, **k: {})
    assert res["status"] == "insufficient_data"
    assert res["setup_status"] == "no_signal"


def test_summary_reports_setup_tier():
    s = ev.summarize(
        [
            {"status": "no_signal", "setup_status": "candidate"},
            {"status": "insufficient_data", "setup_status": "no_signal"},
        ]
    )
    assert s["setup"] == {
        "candidate": 1,
        "no_signal": 1,
        "insufficient_data": 0,
        "no_data": 0,
        "evaluable": 2,
    }


def _setup_analyze(dist):
    def fake(symbol, historical, quote, sp500_history, **kw):
        return {
            "valid_vcp": False,
            "vcp_pattern": {},
            "trend_template": {},
            "setup_candidate": {
                "candidate": True,
                "setup_type": "vcp",
                "entry_zone": "pivot",
                "distance_to_pivot_pct": dist,
            },
        }

    return fake


def test_setup_tier_respects_the_configured_band():
    hist = _bars(300)
    res = ev.evaluate_entry(
        "XYZ", "2021-10-05", hist, hist, analyze=_setup_analyze(-3.5), below_pct=0, above_pct=0
    )
    assert res["setup_status"] == "no_signal"
    res = ev.evaluate_entry("XYZ", "2021-10-05", hist, hist, analyze=_setup_analyze(-3.5))
    assert res["setup_status"] == "candidate"


def test_setup_tier_applies_the_young_stock_gate():
    # 134 bars, latest close far below the since-listing high: the screener would not admit it
    hist = _bars(134)
    for b in hist[:20]:
        for k in ("open", "high", "low", "close"):
            b[k] *= 0.6
    entry = "2021-05-20"
    res = ev.evaluate_entry("YNG", entry, hist, hist, analyze=_setup_analyze(-1.0))
    assert res["setup_status"] == "no_signal"


def test_strict_eligibility_is_per_session():
    # 65 bars before entry: the newest sessions have >= 60 bars, the oldest of ten do not
    hist = _bars(66)
    entry = hist[0]["date"]

    def fake(symbol, historical, quote, sp500_history, **kw):
        return {
            "valid_vcp": True,
            "vcp_pattern": {"pivot_price": historical[0]["close"]},
            "trend_template": {},
        }

    res = ev.evaluate_entry("XYZ", entry, hist, hist, analyze=fake, window=10)
    assert res["status"] == "candidate"
    assert all(len([b for b in hist if b["date"] <= d]) >= ev.MIN_BARS for d in res["hit_dates"])


def test_widened_band_reaches_detected_setups():
    hist = _bars(300)

    def fake(symbol, historical, quote, sp500_history, **kw):
        return {
            "valid_vcp": False,
            "vcp_pattern": {},
            "trend_template": {},
            "setup_candidate": {
                "candidate": False,  # outside the calculator's own -8% band
                "setup_type": "cup_with_handle",
                "entry_zone": "handle",
                "distance_to_pivot_pct": -9.99,
            },
        }

    res = ev.evaluate_entry("XYZ", "2021-10-05", hist, hist, analyze=fake, below_pct=12)
    assert res["setup_status"] == "candidate"
    res = ev.evaluate_entry("XYZ", "2021-10-05", hist, hist, analyze=fake)
    assert res["setup_status"] == "no_signal"


def test_unavailable_setup_data_is_not_a_miss():
    hist = _bars(300)

    def fake(symbol, historical, quote, sp500_history, **kw):
        return {
            "valid_vcp": False,
            "vcp_pattern": {},
            "trend_template": {},
            "setup_candidate": {
                "candidate": False,
                "setup_type": None,
                "data_available": False,
                "error": "bad",
            },
        }

    res = ev.evaluate_entry("XYZ", "2021-10-05", hist, hist, analyze=fake)
    assert res["setup_status"] == "no_data"
    s = ev.summarize([res])
    assert s["setup"]["evaluable"] == 0


def _real_cup_history():
    """400 newest-first bars: uptrend, cup, handle near the pivot (the real analyzer finds a setup)."""
    from test_setup_candidate_calculator import _bars, _line, _uptrend

    path = (
        _uptrend(260, 40, 100)
        + _line(100, 75, 30)
        + _line(75, 99, 35)
        + _line(99, 94, 6)
        + [95.0, 96.0, 96.5]
        + [96.6] * 69
    )
    return _bars(path, start="2020-01-01")


def test_real_analyzer_unavailable_sessions_are_not_misses():
    hist = _real_cup_history()
    entry = hist[0]["date"]
    spy = [{**b, "close": 300.0, "high": 301.0, "low": 299.0} for b in hist]
    for field in ("close", "high"):
        bad = [dict(b) for b in hist]
        bad[100][field] = None  # inside every consumed window
        res = ev.evaluate_entry("BAD", entry, bad, spy)  # must not raise
        assert res["status"] in ("no_data", "insufficient_data"), (field, res["status"])
        assert res["setup_status"] == "no_data", (field, res["setup_status"])
        s = ev.summarize([res])
        assert s["evaluable"] == 0 and s["setup"]["evaluable"] == 0


def test_narrow_band_still_finds_the_other_detected_setup():
    hist = _bars(300)

    def fake(symbol, historical, quote, sp500_history, **kw):
        close = historical[0]["close"]
        return {
            "valid_vcp": False,
            "vcp_pattern": {},
            "trend_template": {},
            "setup_candidate": {
                "candidate": True,
                "setup_type": "vcp",  # the calculator picked the VCP (-6.5%, inside its own band)
                "distance_to_pivot_pct": -6.49,
                "vcp_traits": {"pivot_price": close / (1 - 0.0649)},
                "cup": {"pivot": close / (1 - 0.0152), "entry_zone": "handle"},  # -1.5%
            },
        }

    res = ev.evaluate_entry("XYZ", "2021-10-05", hist, hist, analyze=fake, window=1, below_pct=2)
    assert res["setup_status"] == "candidate"
    assert res["setup_types"] == ["cup_with_handle"]


def test_real_calculator_exposes_both_pivots():
    from calculators.setup_candidate_calculator import calculate_setup_candidate
    from test_setup_candidate_calculator import _bars as cbars
    from test_setup_candidate_calculator import _line, _uptrend

    path = (
        _uptrend()
        + _line(100, 80, 15)
        + _line(80, 99, 15)
        + _line(99, 90, 10)
        + _line(90, 98.5, 10)
        + _line(98.5, 95, 6)
        + [96.5, 97.0]
    )
    r = calculate_setup_candidate(cbars(path))
    assert r["vcp_traits"]["pivot_price"] == r["pivot_price"]
