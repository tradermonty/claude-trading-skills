"""Breakouts today: early entry (tight-pause break on volume) and setup-pivot breakout."""

import json
import os
import tempfile

from calculators.breakout_today_calculator import (
    calculate_breakout_today,
    calculate_early_entry,
)
from report_generator import generate_json_report, generate_markdown_report

# --- Codex review fixes (defined before the helpers they use are called) ----


def test_early_entry_skips_a_loud_short_pause_for_a_quiet_longer_one():
    rows = _uptrend(80)
    rows += [(61.0, 59.5, 60.5, 400)] * 2  # older pause bars, quiet
    rows += [(61.0, 59.5, 60.5, 1200)] * 3  # newest 3 bars loud (3- and 4-day pauses fail volume)
    rows.append((61.8, 60.5, 61.6, 1700))
    r = calculate_early_entry(_bars(rows))
    assert r["pause_days"] == 5 and r["triggered_today"] is True


def test_overflowing_volume_is_unavailable_not_a_crash():
    from calculators.setup_rank_calculator import dollar_volume_50d

    bars = _with_pause(61.6, 1600)
    bars[30]["volume"] = 10**1000
    assert calculate_early_entry(bars)["data_available"] is False
    assert calculate_breakout_today(bars)["triggered_today"] is False
    assert dollar_volume_50d(bars) is None


def test_early_entry_works_with_51_bars():
    bars = _with_pause(61.6, 1600)[:51]
    r = calculate_early_entry(bars)
    assert r["data_available"] is True and r["triggered_today"] is True


def test_early_entry_reports_the_screening_bar_close():
    assert calculate_early_entry(_with_pause(61.6, 1600))["close"] == 61.6


def _bars(rows):
    """rows oldest-first as (high, low, close, volume); returns newest-first bars with dates."""
    out = []
    for i, (h, lo, c, v) in enumerate(rows):
        out.append(
            {
                "date": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}",
                "high": h,
                "low": lo,
                "close": c,
                "volume": v,
            }
        )
    return list(reversed(out))


def _uptrend(n, start=50.0, end=60.0, vol=1000):
    step = (end - start) / max(1, n - 1)
    return [
        (start + i * step + 0.5, start + i * step - 0.5, start + i * step, vol) for i in range(n)
    ]


def _with_pause(today_close, today_vol, pause_vol=700, pause_days=4, pause_high=61.0):
    rows = _uptrend(80)
    rows += [(pause_high, pause_high - 2.0, pause_high - 0.5, pause_vol)] * pause_days
    rows.append((today_close + 0.2, pause_high - 1.0, today_close, today_vol))
    return _bars(rows)


def test_early_entry_triggers_on_break_of_shortest_tight_pause_with_volume():
    r = calculate_early_entry(_with_pause(today_close=61.6, today_vol=1600))
    assert r["triggered_today"] is True
    assert r["pause_high"] == 61.0
    assert r["pause_days"] == 3  # the shortest qualifying pause
    assert r["trigger_volume_ratio"] >= 1.4


def test_early_entry_needs_volume_and_a_close_above_the_pause_high():
    assert calculate_early_entry(_with_pause(61.6, 1200))["triggered_today"] is False  # 1.2x volume
    assert (
        calculate_early_entry(_with_pause(60.9, 1600))["triggered_today"] is False
    )  # below pause high


def test_early_entry_needs_quiet_pause_volume():
    r = calculate_early_entry(_with_pause(61.6, 2000, pause_vol=1500))
    assert r["triggered_today"] is False


def test_early_entry_no_tight_pause():
    rows = _uptrend(80) + [(70.0, 55.0, 62.0, 900)] * 10 + [(64.0, 61.0, 63.5, 2000)]
    r = calculate_early_entry(_bars(rows))
    assert r["triggered_today"] is False
    assert r["pause_high"] is None


def test_early_entry_short_or_malformed_history_is_not_triggered():
    assert calculate_early_entry(_bars(_uptrend(40)))["data_available"] is False
    bars = _with_pause(61.6, 1600)
    bars[5]["volume"] = "n/a"
    r = calculate_early_entry(bars)
    assert r["data_available"] is False and r["triggered_today"] is False


def test_breakout_today_uses_yesterdays_setup_pivot(monkeypatch):
    import calculators.breakout_today_calculator as m

    seen = {}

    def fake(history):
        seen["first_date"] = history[0]["date"]
        return {"candidate": True, "pivot_price": 61.0, "setup_type": "cup_with_handle"}

    monkeypatch.setattr(m, "calculate_setup_candidate", fake)
    bars = _with_pause(61.6, 1600)
    r = calculate_breakout_today(bars)
    assert seen["first_date"] == bars[1]["date"]  # judged on yesterday's base
    assert r["triggered_today"] is True and r["pivot_price"] == 61.0
    assert calculate_breakout_today(_with_pause(61.6, 1100))["triggered_today"] is False


def test_breakout_today_without_yesterday_candidate(monkeypatch):
    import calculators.breakout_today_calculator as m

    monkeypatch.setattr(m, "calculate_setup_candidate", lambda h: {"candidate": False})
    r = calculate_breakout_today(_with_pause(61.6, 1600))
    assert r["triggered_today"] is False and r["pivot_price"] is None


def _result(sym, early=False, pivot=False):
    return {
        "symbol": sym,
        "valid_vcp": False,
        "composite_score": 50.0,
        "entry_ready": False,
        "price": 61.6,
        "setup_candidate": {"candidate": False},
        "early_entry": {
            "triggered_today": early,
            "pause_high": 61.0 if early else None,
            "trigger_volume_ratio": 1.6,
        },
        "breakout_today": {
            "triggered_today": pivot,
            "pivot_price": 61.2 if pivot else None,
            "volume_ratio": 1.6,
        },
    }


def test_report_lists_breakouts_today_with_finviz():
    results = [
        _result("EARLY", early=True),
        _result("PIVOT", pivot=True),
        _result("BOTH", True, True),
        _result("NONE"),
    ]
    with tempfile.TemporaryDirectory() as d:
        md, js = os.path.join(d, "r.md"), os.path.join(d, "r.json")
        generate_markdown_report(results, {"generated_at": "2026-11-30", "funnel": {}}, md)
        generate_json_report(results, {"generated_at": "2026-11-30"}, js)
        text = open(md).read()
        report = json.load(open(js))
    section = text.split("## Breakouts Today", 1)[1].split("\n---", 1)[0]
    for sym in ("EARLY", "PIVOT", "BOTH"):
        assert f"| {sym} |" in section
    assert "NONE" not in section
    urls = report["finviz_urls"]["breakouts_today"]
    assert len(urls) == 1 and set(urls[0].split("t=")[1].split(",")) == {"EARLY", "PIVOT", "BOTH"}


def test_breakout_table_uses_the_evaluated_close_not_the_quote():
    r = _result("BAR", early=True)
    r["price"] = 99.0
    r["early_entry"]["close"] = 102.0
    r["early_entry"]["pause_high"] = 101.0
    with tempfile.TemporaryDirectory() as d:
        md = os.path.join(d, "r.md")
        generate_markdown_report([r], {"generated_at": "2026-11-30", "funnel": {}}, md)
        row = [ln for ln in open(md) if ln.startswith("| BAR |")][0]
    assert "$102.00" in row and "+1.0%" in row
