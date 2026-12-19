"""Drift guard: the copied series code must behave like the auditor's code.

Documented divergence (review of PR 1087, R01): spa_io.read_csv_rows rejects a data row whose column
count differs from the header, while the auditor's copy reads the value column from such a row. This is
the intended CSV difference and it is pinned by test_ragged_rows_are_the_only_documented_divergence.
Calendar arithmetic also stops at date.min and date.max in this skill. Every shared vector in this file still has to give equal outputs. The auditor has the same defect; fixing
it there is a follow-up and this file must then drop the divergence test.

Acceptance mapping (plan section 3.1, PR 1):

| Requirement | Test |
|---|---|
| constants equal | test_constants_equal |
| shared vectors give equal outputs | test_drawdown_vector_matches, test_series_parse_and_validate_match, test_metrics_and_truncate_match, test_calendar_matches |
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest
import spa_io
import spa_series

AUDITOR_SCRIPTS = Path(__file__).resolve().parents[3] / "trading-strategy-auditor" / "scripts"


@pytest.fixture()
def auditor(monkeypatch):
    assert AUDITOR_SCRIPTS.is_dir(), "the auditor skill must be present in the repository"
    monkeypatch.syspath_prepend(str(AUDITOR_SCRIPTS))
    import auditor_io
    import auditor_series

    yield auditor_io, auditor_series
    for name in [m for m in sys.modules if m.startswith("auditor_")]:
        del sys.modules[name]


def test_constants_equal(auditor):
    aio, aser = auditor
    for name in ("MAX_ARTIFACT_BYTES", "MAX_TOTAL_BYTES", "MAX_CSV_ROWS"):
        assert getattr(spa_io, name) == getattr(aio, name)
    for name in ("PATH_RE", "HEX64_RE", "DATE_RE", "NUMBER_RE"):
        assert getattr(spa_io, name).pattern == getattr(aio, name).pattern
    assert spa_series.SERIES_PROBES == aser.SERIES_PROBES
    assert spa_series.ZERO_VOL_ABS == aser.ZERO_VOL_ABS
    assert spa_series.ZERO_VOL_REL == aser.ZERO_VOL_REL
    assert spa_series.MAX_LISTED == aser.MAX_LISTED
    assert spa_series.CALENDAR_END_SLACK_DAYS == aser.CALENDAR_END_SLACK_DAYS


def window(mod, navs):
    dates = [date(2024, 1, 1 + i) for i in range(len(navs))]
    return {
        "anchor_date": dates[0],
        "nav0": navs[0],
        "dates": dates[1:],
        "navs": navs[1:],
        "rets": [None] * (len(navs) - 1),
    }


@pytest.mark.parametrize("navs", [[100.0, 120.0, 90.0, 108.0], [100.0, 95.0, 100.0, 75.0]])
def test_drawdown_vector_matches(auditor, navs):
    _aio, aser = auditor
    mine = spa_series.max_drawdown(window(spa_series, navs))
    theirs = aser.max_drawdown(window(aser, navs))
    assert mine == theirs
    assert mine["max_drawdown"] == pytest.approx(0.25)


def csv_bytes(rows, head="date,net_return"):
    return (head + "\n" + "\n".join(rows) + "\n").encode()


def test_series_parse_and_validate_match(auditor):
    _aio, aser = auditor
    meta = {
        "value_column": "net_return",
        "flow_treatment": "none",
        "basis": "net",
        "initial_capital": 100.0,
        "start_date": "2024-01-01",
    }
    cases = {
        "clean": ["2024-01-02,0.01", "2024-01-03,-0.01", "2024-01-04,0.0"],
        "gap": ["2024-01-02,0.01", "2024-01-04,0.0"],
        "dup": ["2024-01-02,0.01", "2024-01-02,0.01"],
        "bad_value": ["2024-01-02,-1", "2024-01-03,0.0"],
    }
    for name, rows in cases.items():
        raw = csv_bytes(rows)
        mine = spa_series.parse_series_csv(raw)
        theirs = aser.parse_series_csv(raw)
        assert (mine.value_column, mine.rows, mine.structure_error) == (
            theirs.value_column,
            theirs.rows,
            theirs.structure_error,
        ), name
        cal_a = spa_series.Calendar("weekdays")
        cal_b = aser.Calendar("weekdays")
        p1, r1 = spa_series.validate_series(meta, mine, cal_a, None, set())
        p2, r2 = aser.validate_series(meta, theirs, cal_b, None, set())
        assert p1 == p2 and r1 == r2, name
    gap_mine = spa_series.validate_series(
        meta,
        spa_series.parse_series_csv(csv_bytes(cases["gap"])),
        spa_series.Calendar("weekdays"),
        None,
        {date(2024, 1, 3)},
    )
    assert [p["status"] for p in gap_mine[0] if p["id"] == "gaps"] == ["PASS"]
    both = csv_bytes(["2024-01-02,100,0.01"], head="date,nav,net_return")
    assert (
        spa_series.parse_series_csv(both).structure_error
        == aser.parse_series_csv(both).structure_error
    )


def test_metrics_and_truncate_match(auditor):
    _aio, aser = auditor
    meta = {"value_column": "net_return", "initial_capital": 100.0, "start_date": "2024-01-01"}
    rows = [(date(2024, 1, 2 + i), 0.001 * (i % 4 - 1), None) for i in range(10)]
    p_mine = spa_series.build_points(meta, rows)
    p_theirs = aser.build_points(meta, rows)
    assert p_mine == p_theirs
    w_mine = spa_series.truncate(p_mine, date(2024, 1, 1), date(2024, 1, 20))
    w_theirs = aser.truncate(p_theirs, date(2024, 1, 1), date(2024, 1, 20))
    assert w_mine == w_theirs
    assert spa_series.compute_metrics(w_mine, 252) == aser.compute_metrics(w_theirs, 252)
    assert spa_series.alignment(w_mine, w_mine) == aser.alignment(w_theirs, w_theirs)
    assert spa_series.zero_volatility(1e-16, 0.0) == aser.zero_volatility(1e-16, 0.0)
    assert spa_series.sample_stdev([0.1, 0.2, 0.4]) == aser.sample_stdev([0.1, 0.2, 0.4])


def test_calendar_matches(auditor):
    _aio, aser = auditor
    a = spa_series.Calendar("weekdays", holidays=[date(2024, 1, 3)])
    b = aser.Calendar("weekdays", holidays=[date(2024, 1, 3)])
    assert a.sessions_between(date(2024, 1, 1), date(2024, 1, 12)) == b.sessions_between(
        date(2024, 1, 1), date(2024, 1, 12)
    )
    assert a.last_session_on_or_before(date(2024, 1, 6)) == b.last_session_on_or_before(
        date(2024, 1, 6)
    )
    assert a.periods_per_year == b.periods_per_year == 252
    assert spa_io.parse_number("1e-3") == auditor[0].parse_number("1e-3")
    assert spa_io.parse_number("1_000") is None and auditor[0].parse_number("1_000") is None


def test_ragged_rows_are_the_only_documented_divergence(auditor):
    """R01: the auditor reads 1 from '1,000.00'; the skill rejects the row with its line number."""
    _aio, aser = auditor
    raw = b"date,nav\n2024-01-01,990.00\n2024-01-02,1,000.00\n2024-01-03,995.00\n"
    theirs = aser.parse_series_csv(raw)
    assert theirs.structure_error is None
    assert [r[1] for r in theirs.rows] == [990.0, 1.0, 995.0]
    mine = spa_series.parse_series_csv(raw)
    reason, detail = mine.structure_error
    assert reason == "ragged_row"
    assert detail == "line 3: expected 2 columns, found 3"
    # Short rows are rejected too, and well-formed files still agree row for row.
    short = b"date,nav,turnover\n2024-01-01,100\n"
    assert spa_series.parse_series_csv(short).structure_error[0] == "ragged_row"
    good = b"date,nav\n2024-01-01,990.00\n2024-01-02,1000.00\n"
    assert spa_series.parse_series_csv(good).rows == aser.parse_series_csv(good).rows


def test_calendar_date_limits():
    cal = spa_series.Calendar("all_days")
    assert cal.sessions_between(date.max, date.max) == [date.max]
    prior = date(9999, 12, 30)
    assert cal.next_session_after(prior) == date.max
    assert cal.next_session_after(prior, {date.max}) is None
    assert cal.next_session_after(date.max) is None
    assert (
        spa_series.Calendar("weekdays", holidays=[date.min]).last_session_on_or_before(date.min)
        is None
    )
    assert spa_series.Calendar("sessions_artifact", sessions=[date.min]).covers(date.min, date.min)
