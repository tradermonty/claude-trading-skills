"""Session identity regression through provider normalization and reporting."""

from copy import deepcopy
from datetime import date

import pytest
from fmp_client import _normalize_eod_flat_list
from ftd_detector import _serialize_index
from helpers import make_rally_history
from history_dates import validate_history
from post_ftd_monitor import assess_post_ftd_health
from rally_tracker import get_market_state
from report_generator import generate_json_report, generate_markdown_report


def test_duplicate_does_not_create_ftd_and_is_reported(tmp_path):
    bars, *_ = make_rally_history(decline_pct=5.0, down_days=5, rally_days=3)
    original = deepcopy(bars)
    bars.insert(-1, dict(bars[-2]))
    normalized = _normalize_eod_flat_list(list(reversed(bars)), "SPY")["historical"]
    state = get_market_state(normalized, normalized)
    assert state["combined_state"] == "RALLY_ATTEMPT"
    assert state["sp500"]["rally_attempt"]["current_day_count"] == 3
    for history in (bars, original):
        assessed = assess_post_ftd_health(deepcopy(state), history, history)
        assert assessed["sp500"]["data_quality"]["duplicate_rows_dropped"] == 1
        report = {
            "sp500": _serialize_index(assessed["sp500"]),
            "nasdaq": _serialize_index(assessed["nasdaq"]),
            "market_state": assessed,
            "data_quality": assessed["data_quality"],
        }
        generate_markdown_report(report, str(tmp_path / "report.md"))
        generate_json_report(report, str(tmp_path / "report.json"))
        assert "duplicate session" in (tmp_path / "report.md").read_text()
        assert bars[-2]["date"] in (tmp_path / "report.md").read_text()


@pytest.mark.parametrize("kind", ["conflict", "order", "future", "invalid"])
def test_invalid_dates_make_index_unavailable(kind):
    bars, *_ = make_rally_history(rally_days=3)
    if kind == "conflict":
        bars.insert(-1, {**bars[-2], "close": 1})
    elif kind == "order":
        bars[-1], bars[-2] = bars[-2], bars[-1]
    elif kind == "future":
        bars[-1]["date"] = "2999-01-01"
    else:
        bars[-1]["date"] = "2020-02-30"
    state = get_market_state(list(reversed(bars)), list(reversed(bars)))
    assert state["data_gap"] is True
    assert state["combined_state"] == "NO_SIGNAL"
    assert "date" in state["sp500"]["error"]


def test_date_boundary_and_no_mutation():
    bars = [{"date": "2020-01-01"}, {"date": "2020-01-01"}]
    before = deepcopy(bars)
    unique, audit, error = validate_history(bars, as_of=date(2020, 1, 1))
    assert error is None and len(unique) == 1 and audit["duplicate_rows_dropped"] == 1
    assert bars == before
    assert validate_history(bars, as_of=date(2019, 12, 31))[2] == "Future session date: 2020-01-01"


@pytest.mark.parametrize("kind", ["conflict", "order", "future"])
def test_post_health_rejects_dates_and_clears_current_confirmation(kind):
    bars, *_ = make_rally_history(rally_days=3)
    index = {"state": "FTD_CONFIRMED", "market_status": "confirmed_uptrend"}
    state = {
        "sp500": dict(index),
        "nasdaq": dict(index),
        "combined_state": "FTD_CONFIRMED",
        "dual_confirmation": True,
    }
    if kind == "conflict":
        bars.insert(-1, {**bars[-2], "close": 1})
    elif kind == "order":
        bars[-1], bars[-2] = bars[-2], bars[-1]
    else:
        bars[-1]["date"] = "2999-01-01"
    result = assess_post_ftd_health(state, bars, bars)
    assert result["combined_state"] == "NO_SIGNAL"
    for key in ("sp500", "nasdaq"):
        assert result[key]["state"] == "NO_SIGNAL"
        assert result[key]["market_status"] is None
        assert result[key]["data_gap"] is True
