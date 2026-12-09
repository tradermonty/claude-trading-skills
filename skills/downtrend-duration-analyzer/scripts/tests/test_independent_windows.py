"""Regression tests for independent peak and trough windows (issue #956)."""

import json
import sys

import analyze_downtrends as adt
import pandas as pd
import pytest
from generate_histogram_html import generate_html


def prices(closes):
    return pd.DataFrame({"date": pd.date_range("2024-01-01", periods=len(closes)), "close": closes})


def test_larger_trough_window_suppresses_shallow_local_minimum():
    data = prices([104, 100, 99, 98, 97, 96, 97, 98, 95, 99, 100, 101, 102, 103])
    assert adt.detect_peaks_troughs(data, 2, 2)[1] == [5, 8]
    assert adt.detect_peaks_troughs(data, 2, 5)[1] == [8]


def test_smaller_trough_window_includes_both_valid_edges():
    data = prices([9, 1, 9, 10, 11, 10, 9, 1, 9])
    assert adt.detect_peaks_troughs(data, 3, 1)[1] == [1, 7]


def test_trough_window_changes_detected_downtrend():
    data = prices([100, 105, 110, 105, 95, 90, 99, 108, 85, 95, 100, 101, 102, 103])
    short = adt.detect_peaks_troughs(data, 2, 2)
    long = adt.detect_peaks_troughs(data, 2, 5)
    assert [item["trough_idx"] for item in adt.find_downtrends(data, *short)] == [5]
    assert adt.find_downtrends(data, *long) == []


@pytest.mark.parametrize("peak,trough", [(0, 2), (-1, 2), (2, 0), (2, -1), (1.5, 2)])
def test_rejects_invalid_windows(peak, trough):
    with pytest.raises(ValueError, match="window"):
        adt.detect_peaks_troughs(prices([1, 2, 1, 2, 1]), peak, trough)


@pytest.mark.parametrize("length,expected", [(10, [adt.INSUFFICIENT_HISTORY]), (11, [])])
def test_coverage_requires_history_for_both_windows(monkeypatch, length, expected):
    monkeypatch.setattr(
        adt, "fetch_historical_prices", lambda *a, **kw: prices(list(range(length)))
    )
    errors = []
    adt.analyze_symbol(
        "key", "AAA", "Energy", 1, "2024-01-01", "2024-02-01", 2, 5, 5, on_error=errors.append
    )
    assert errors == expected


@pytest.mark.parametrize(
    "length,verdict,evaluated", [(10, "not_evaluable", 0), (11, "complete", 1)]
)
def test_main_reports_coverage_for_larger_trough_window(
    monkeypatch, tmp_path, length, verdict, evaluated
):
    monkeypatch.setattr(adt, "fetch_stock_list", lambda *a, **kw: [{"symbol": "AAA"}])
    monkeypatch.setattr(
        adt, "fetch_historical_prices", lambda *a, **kw: prices(list(range(length)))
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "analyze_downtrends.py",
            "--api-key",
            "test",
            "--peak-window",
            "2",
            "--trough-window",
            "5",
            "--output-dir",
            str(tmp_path),
        ],
    )
    if verdict == "complete":
        adt.main()
    else:  # nothing evaluated and no downtrend: incomplete_evaluation, reports still written
        with pytest.raises(SystemExit) as exc:
            adt.main()
        assert exc.value.code == 1
    data = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert data["evaluation_coverage"]["verdict"] == verdict
    assert data["evaluation_coverage"]["evaluated"] == evaluated
    assert data["evaluation_coverage"]["not_evaluated_reasons"] == (
        {"insufficient_history": 1} if length == 10 else {}
    )


@pytest.mark.parametrize("flag", ["--peak-window", "--trough-window"])
def test_cli_rejects_nonpositive_window_before_fetch(monkeypatch, capsys, flag):
    monkeypatch.setattr(sys, "argv", ["analyze_downtrends.py", flag, "0"])
    with pytest.raises(SystemExit) as exc:
        adt.main()
    assert exc.value.code == 2
    assert "window" in capsys.readouterr().err


def test_html_shows_both_windows_and_legacy_fallback():
    data = {"parameters": {"peak_window": 2, "trough_window": 5}, "downtrends": []}
    html = generate_html(data)
    assert "Peak Window: 2 days" in html
    assert "Trough Window: 5 days" in html
    del data["parameters"]["trough_window"]
    assert "Trough Window: 2 days" in generate_html(data)
