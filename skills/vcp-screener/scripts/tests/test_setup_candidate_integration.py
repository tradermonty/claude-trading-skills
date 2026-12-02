"""Integration of the setup-candidate tier into analyze_stock, the young-stock trend rule and the report."""

import os
import tempfile

from report_generator import generate_markdown_report
from screen_vcp import analyze_stock, young_stock_trend_ok
from test_setup_candidate_calculator import _bars, _line, _uptrend


def _quote(bars):
    closes = [b["close"] for b in bars]
    return {
        "price": closes[0],
        "yearHigh": max(b["high"] for b in bars),
        "yearLow": min(b["low"] for b in bars),
    }


def _cup_path():
    return (
        _uptrend(140, 50, 100)
        + _line(100, 75, 30)
        + _line(75, 99, 35)
        + _line(99, 94, 6)
        + [95.0, 96.0, 96.5]
    )


def test_analyze_stock_reports_setup_candidate():
    bars = _bars(_cup_path())
    spy = _bars(_line(300, 330, len(bars)))
    r = analyze_stock("TEST", bars, _quote(bars), spy, "Tech", "Test Corp")
    sc = r["setup_candidate"]
    assert sc["candidate"] is True
    assert sc["setup_type"] in ("vcp", "cup_with_handle")
    # the strict VCP contract is untouched and still reported separately
    assert "valid_vcp" in r and "vcp_pattern" in r


def test_young_stock_trend_rule():
    young_near_high = _bars(_line(20, 30, 40) + _line(30, 27, 10) + [28.0, 28.5])
    assert young_stock_trend_ok(young_near_high) is True
    young_far_below = _bars(_line(20, 30, 40) + _line(30, 18, 20))
    assert young_stock_trend_ok(young_far_below) is False
    too_short = _bars(_line(20, 30, 20))
    assert young_stock_trend_ok(too_short) is False
    old = _bars(_line(20, 30, 250))
    assert young_stock_trend_ok(old) is False


def test_analyze_stock_handles_young_stock():
    bars = _bars(
        _line(20, 30, 40) + _line(30, 26, 12) + _line(26, 29, 10) + _line(29, 28, 4) + [28.5]
    )
    spy = _bars(_line(300, 330, len(bars)))
    r = analyze_stock("YNG", bars, _quote(bars), spy, "Tech", "Young Corp")
    assert r is not None
    assert "setup_candidate" in r


def test_report_lists_setup_candidates():
    bars = _bars(_cup_path())
    spy = _bars(_line(300, 330, len(bars)))
    r = analyze_stock("CUPX", bars, _quote(bars), spy, "Tech", "Cup Corp")
    r.setdefault("entry_ready", False)
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "r.md")
        generate_markdown_report([r], {"generated_at": "2021-01-01", "funnel": {}}, out)
        text = open(out).read()
    assert "## Setup Candidates" in text
    assert "CUPX" in text.split("## Setup Candidates", 1)[1]
