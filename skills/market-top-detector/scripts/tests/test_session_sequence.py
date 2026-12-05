"""Session identity tests for the distribution-day count (issue #921)."""

import copy
from datetime import date, timedelta

from calculators.distribution_day_calculator import (
    _count_distribution_days,
    calculate_distribution_days,
)
from helpers import make_daily_bar
from report_generator import generate_markdown_report
from session_sequence import normalize_sessions


def _dated_history(n=40, dd_index=24):
    """Newest-first ISO-dated bars; row dd_index is a distribution day."""
    start = date(2026, 4, 30)
    bars = []
    for i in range(n):
        close = 100.0 + i * 0.5  # older rows are lower, so every day is up
        volume = 1_000_000
        if i == dd_index:
            close = 100.0 + (i + 1) * 0.5 - 1.0  # drops ~1% from the day before
            volume = 2_000_000
        bars.append(
            make_daily_bar(close, volume=volume, date=(start - timedelta(days=i)).isoformat())
        )
    return bars


def _with_duplicate(history, at):
    result = copy.deepcopy(history)
    result.insert(at + 1, copy.deepcopy(result[at]))
    return result


def test_exact_duplicate_dropped_and_counts_match_clean_history():
    clean = _dated_history()
    dup = _with_duplicate(clean, 3)
    clean_result = _count_distribution_days(clean, "S&P 500")
    # Sanity: without the fix the duplicate would push the DD out of the 25-day window.
    assert clean_result["distribution_days"] == 1
    result = _count_distribution_days(dup, "S&P 500")
    assert result["distribution_days"] == clean_result["distribution_days"]
    assert result["stalling_days"] == clean_result["stalling_days"]
    assert result["details"] == clean_result["details"]
    assert result["duplicate_dates_dropped"] == [clean[3]["date"]]
    assert "data_gaps" not in result


def test_conflicting_same_date_row_makes_index_unavailable_naming_date():
    history = _dated_history()
    conflict = copy.deepcopy(history[2])
    conflict["close"] += 1.0
    history.insert(3, conflict)
    result = _count_distribution_days(history, "S&P 500")
    assert result["data_available"] is False
    assert isinstance(result["data_gaps"], str)
    assert result["data_gaps"].startswith("Data error:")
    assert history[2]["date"] in result["data_gaps"]


def test_out_of_order_row_makes_index_unavailable_naming_date():
    history = _dated_history()
    history[5], history[6] = history[6], history[5]
    result = _count_distribution_days(history, "S&P 500")
    assert result["data_available"] is False
    assert result["data_gaps"].startswith("Data error:")
    assert history[5]["date"] in result["data_gaps"]


def test_defect_beyond_analyzed_window_is_not_judged():
    history = _dated_history(n=60)
    history[50], history[51] = history[51], history[50]
    assert "data_gaps" not in _count_distribution_days(history, "S&P 500")


def test_non_iso_labels_are_not_judged():
    sessions, report = normalize_sessions([{"date": "day-0", "close": 1}, {"date": "day-1"}])
    assert len(sessions) == 2 and report["error"] is None


def test_calculate_distribution_days_surfaces_dropped_dates():
    clean = _dated_history()
    dup = _with_duplicate(clean, 3)
    result = calculate_distribution_days(dup, clean)
    assert result.get("data_available", True) is not False
    assert result["sp500"]["duplicate_dates_dropped"] == [clean[3]["date"]]
    assert result["nasdaq"]["duplicate_dates_dropped"] == []
    assert result["effective_count"] == 1


def test_calculate_distribution_days_unavailable_names_the_date():
    clean = _dated_history()
    bad = copy.deepcopy(clean)
    bad[5], bad[6] = bad[6], bad[5]
    result = calculate_distribution_days(bad, clean)
    assert result.get("data_available") is False
    assert result["score"] == 50
    assert result["data_gaps"]["S&P 500"].startswith("Data error:")
    assert bad[5]["date"] in result["data_gaps"]["S&P 500"]


def _analysis(dd):
    return {
        "metadata": {"generated_at": "2026-04-30 10:00:00", "data_mode": "test"},
        "composite": {
            "composite_score": 45,
            "zone": "Orange",
            "zone_color": "orange",
            "risk_budget": "60-75%",
            "guidance": "Test guidance",
            "actions": [],
            "strongest_warning": {"label": "Distribution", "score": 80},
            "weakest_warning": {"label": "Sentiment", "score": 10},
            "data_quality": {"label": "test", "available_count": 1, "total_components": 1},
            "correlation_adjustment": [],
            "component_scores": {},
        },
        "components": {"distribution_days": dd},
    }


def test_report_names_dropped_duplicate_dates(tmp_path):
    clean = _dated_history()
    dd = calculate_distribution_days(_with_duplicate(clean, 3), clean)
    path = tmp_path / "report.md"
    generate_markdown_report(_analysis(dd), str(path))
    text = path.read_text()
    assert "duplicate" in text.lower()
    assert clean[3]["date"] in text


def test_report_names_anomaly_for_unavailable_component(tmp_path):
    clean = _dated_history()
    bad = copy.deepcopy(clean)
    bad[5], bad[6] = bad[6], bad[5]
    dd = calculate_distribution_days(bad, clean)
    path = tmp_path / "report.md"
    generate_markdown_report(_analysis(dd), str(path))
    text = path.read_text()
    assert "Data error:" in text
    assert bad[5]["date"] in text
