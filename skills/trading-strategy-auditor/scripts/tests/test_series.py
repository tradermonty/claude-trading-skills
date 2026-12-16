"""Series validation, alignment and formula tests."""

import math
from datetime import date

import auditor_series as sres
import pytest


def _window_from_nav(navs, start=date(2024, 1, 1), step_days=1):
    dates = [date.fromordinal(start.toordinal() + i * step_days) for i in range(len(navs))]
    points = [
        (d, n, None if i == 0 else n / navs[i - 1] - 1.0)
        for i, (d, n) in enumerate(zip(dates, navs))
    ]
    return sres.truncate(points, dates[0], dates[-1])


def test_known_nav_path_drawdown_and_cumulative():
    """Issue example: NAV 100, 120, 90, 108 -> 25% peak-to-trough, +8% cumulative."""
    window = _window_from_nav([100.0, 120.0, 90.0, 108.0])
    m = sres.compute_metrics(window, 252)
    assert m["max_drawdown"] == pytest.approx(0.25, abs=1e-12)
    assert m["total_return"] == pytest.approx(0.08, abs=1e-12)
    assert m["peak_date"] == "2024-01-02"
    assert m["trough_date"] == "2024-01-03"
    assert m["recovery_date"] is None
    assert m["cagr"] is None  # three days is under one year


def test_returns_series_matches_nav_path():
    """A net_return series reproduces the same drawdown and cumulative return."""
    rets = [0.2, -0.25, 0.2]
    dates = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4)]
    meta = {"value_column": "net_return", "initial_capital": 100.0, "start_date": "2024-01-01"}
    rows = [(d, r, None) for d, r in zip(dates, rets)]
    points = sres.build_points(meta, rows)
    window = sres.truncate(points, date(2024, 1, 1), date(2024, 1, 4))
    m = sres.compute_metrics(window, 252)
    assert m["max_drawdown"] == pytest.approx(0.25, abs=1e-12)
    assert m["total_return"] == pytest.approx(0.08, abs=1e-12)


def test_nav_anchor_and_return_date_alignment():
    """Row k > 0 yields a return dated on row k; row 0 has no return."""
    window = _window_from_nav([100.0, 110.0, 121.0])
    assert window["dates"] == [date(2024, 1, 2), date(2024, 1, 3)]
    assert window["anchor_date"] == date(2024, 1, 1)
    assert [round(r, 12) for r in sres.window_returns(window)] == [0.1, 0.1]


def test_period_truncation_anchor():
    dates = [date(2024, 1, d) for d in (2, 3, 4, 5, 8)]
    navs = [100.0, 101.0, 102.0, 103.0, 104.0]
    points = [(d, n, None) for d, n in zip(dates, navs)]
    w = sres.truncate(points, date(2024, 1, 3), date(2024, 1, 5))
    assert w["anchor_date"] == date(2024, 1, 3)
    assert w["nav0"] == 101.0
    assert w["dates"] == [date(2024, 1, 4), date(2024, 1, 5)]


def test_period_truncation_no_anchor_returns_none():
    points = [(date(2024, 1, 5), 100.0, None)]
    assert sres.truncate(points, date(2024, 1, 2), date(2024, 1, 9)) is None


def test_short_period_cagr_not_tested():
    window = _window_from_nav([100.0, 101.0, 102.0])
    assert sres.compute_metrics(window, 252)["cagr"] is None


def test_cagr_over_one_year_uses_act_365_25():
    navs = [100.0, 150.0]
    window = _window_from_nav(navs, step_days=730)
    m = sres.compute_metrics(window, 252)
    expected = 1.5 ** (365.25 / 730) - 1.0
    assert m["cagr"] == pytest.approx(expected, abs=1e-12)


def test_sharpe_zero_risk_free_sample_stdev():
    rets = [0.01, -0.01, 0.02, 0.0]
    mean = math.fsum(rets) / 4
    sd = math.sqrt(math.fsum((r - mean) ** 2 for r in rets) / 3)
    navs = [100.0]
    for r in rets:
        navs.append(navs[-1] * (1 + r))
    m = sres.compute_metrics(_window_from_nav(navs), 252)
    assert m["sharpe"] == pytest.approx(mean / sd * math.sqrt(252), abs=1e-9)


def test_parse_series_rejects_gross_return_and_both_columns():
    assert sres.parse_series_csv(b"date,gross_return\n2024-01-02,0.1\n").structure_error
    assert sres.parse_series_csv(b"date,nav,net_return\n2024-01-02,1,0.1\n").structure_error
    assert sres.parse_series_csv(b"date\n2024-01-02\n").structure_error
    assert sres.parse_series_csv(b"date,nav,nav\n2024-01-02,1,1\n").structure_error


@pytest.mark.parametrize("bad", ["nan", "inf", "1e309", "1_000", " 1 ", "", "0", "-5"])
def test_nav_values_rejected(bad):
    data = sres.parse_series_csv(f"date,nav\n2024-01-02,{bad}\n".encode())
    assert data.bad_values == 1


def test_net_return_bound():
    data = sres.parse_series_csv(b"date,net_return\n2024-01-02,-1\n2024-01-03,-0.99\n")
    assert data.bad_values == 1


@pytest.mark.parametrize("bad", ["20240102", "2024-1-2", "2024-02-30", "2024-01-02\n"])
def test_date_formats_rejected(bad):
    assert sres.parse_date(bad) is None


def test_extra_columns_listed_by_name_only():
    data = sres.parse_series_csv(b"date,nav,secret_col\n2024-01-02,100,abc\n")
    assert data.extra_columns == ["secret_col"]


def test_calendar_weekdays_and_holidays():
    cal = sres.Calendar("weekdays", holidays=[date(2024, 1, 3)])
    assert not cal.is_session(date(2024, 1, 6))
    assert not cal.is_session(date(2024, 1, 3))
    assert cal.last_session_on_or_before(date(2024, 1, 7)) == date(2024, 1, 5)
    assert len(cal.sessions_between(date(2024, 1, 1), date(2024, 1, 5))) == 4


def test_alignment_reports_differences():
    a = _window_from_nav([100.0, 101.0, 102.0])
    b = _window_from_nav([100.0, 101.0])
    ok, diffs = sres.alignment(a, b)
    assert not ok and diffs == ["2024-01-03"]
