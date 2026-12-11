"""Consumer contract tests for the trader-monty public CSV contracts (Issue #332).

Each test builds CSV text from a recorded contract fixture and feeds it to the
real consumer parser through a mocked HTTP layer (no live calls). Following
the FMP-consumer convention in ``test_provider_contracts.py``, the client
modules are loaded by path here so the skill suites never read ``config/``.

Two properties are pinned:

* the consumer parses the recorded fixture, and
* renaming any required column makes the consumer return an empty result and
  print exactly one ``schema drift: missing columns`` ERROR naming that
  column, with no per-line ``Skipping line`` WARN flood.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts.provider_contracts import load_contracts  # noqa: E402

CONTRACTS = load_contracts(REPO_ROOT)
DRIFT = "schema drift: missing columns"


def _load_module(rel_path: str):
    abs_path = REPO_ROOT / rel_path
    skill = abs_path.parent.parent.name.replace("-", "_")
    name = f"_public_csv_contracts_{skill}_{abs_path.stem}"
    sys.modules.pop(name, None)
    sys.path.insert(0, str(abs_path.parent))
    try:
        spec = importlib.util.spec_from_file_location(name, str(abs_path))
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(abs_path.parent))


def _csv_text(contract, rename: str | None = None) -> str:
    """Render the contract fixture as CSV text, optionally renaming one column."""
    header = list(contract.fixture[0])
    if rename is not None:
        header = [rename + "_renamed" if column == rename else column for column in header]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    for row in contract.fixture:
        writer.writerow(["" if row[column] is None else row[column] for column in row])
    return buffer.getvalue()


def _response(text: str):
    return SimpleNamespace(text=text, status_code=200, raise_for_status=lambda: None)


@pytest.fixture(scope="module")
def breadth():
    return _load_module("skills/market-breadth-analyzer/scripts/csv_client.py")


@pytest.fixture(scope="module")
def uptrend():
    return _load_module("skills/uptrend-analyzer/scripts/data_fetcher.py")


def _stderr_lines(capsys) -> list[str]:
    return [line for line in capsys.readouterr().err.splitlines() if line.strip()]


def _assert_single_drift_error(lines: list[str], column: str) -> None:
    drift = [line for line in lines if DRIFT in line]
    assert len(drift) == 1, lines
    assert column in drift[0], drift[0]
    assert not any("Skipping line" in line for line in lines), lines
    assert not any("Skipping summary line" in line for line in lines), lines


# --- market-breadth-analyzer (csv_client.py) -------------------------------

BREADTH_DETAIL = CONTRACTS["market-breadth-data"]
BREADTH_SUMMARY = CONTRACTS["market-breadth-summary"]


def _patch_breadth(monkeypatch, breadth, text):
    monkeypatch.setattr(breadth.requests, "get", lambda *a, **k: _response(text))


def test_breadth_detail_parses_fixture(monkeypatch, capsys, breadth):
    _patch_breadth(monkeypatch, breadth, _csv_text(BREADTH_DETAIL))
    rows = breadth.fetch_detail_csv()
    assert len(rows) == len(BREADTH_DETAIL.fixture)
    assert [r["Date"] for r in rows] == sorted(r["Date"] for r in BREADTH_DETAIL.fixture)
    by_date = {r["Date"]: r for r in BREADTH_DETAIL.fixture}
    for row in rows:
        recorded = by_date[row["Date"]]
        assert row["S&P500_Price"] == pytest.approx(recorded["S&P500_Price"])
        assert row["Breadth_200MA_Trend"] == recorded["Breadth_200MA_Trend"]
        assert row["Bearish_Signal"] is recorded["Bearish_Signal"]
    assert DRIFT not in capsys.readouterr().err


@pytest.mark.parametrize("column", sorted(BREADTH_DETAIL.required_fields))
def test_breadth_detail_required_column_rename_is_one_drift_error(
    monkeypatch, capsys, breadth, column
):
    _patch_breadth(monkeypatch, breadth, _csv_text(BREADTH_DETAIL, rename=column))
    assert breadth.fetch_detail_csv() == []
    _assert_single_drift_error(_stderr_lines(capsys), column)


def test_breadth_detail_drift_message_names_file(monkeypatch, capsys, breadth):
    _patch_breadth(monkeypatch, breadth, _csv_text(BREADTH_DETAIL, rename="Date"))
    breadth.fetch_detail_csv()
    assert "ERROR: market_breadth_data.csv schema drift: missing columns" in (
        capsys.readouterr().err
    )


def test_breadth_summary_parses_fixture(monkeypatch, capsys, breadth):
    _patch_breadth(monkeypatch, breadth, _csv_text(BREADTH_SUMMARY))
    summary = breadth.fetch_summary_csv()
    recorded = {r["Metric"]: r["Value"] for r in BREADTH_SUMMARY.fixture}
    assert set(summary) == set(recorded)
    for metric in BREADTH_SUMMARY.required_values["Metric"]:
        assert float(summary[metric]) == pytest.approx(recorded[metric])
    err = capsys.readouterr().err
    assert "missing metric" not in err and DRIFT not in err


@pytest.mark.parametrize("column", sorted(BREADTH_SUMMARY.required_fields))
def test_breadth_summary_required_column_rename_is_one_drift_error(
    monkeypatch, capsys, breadth, column
):
    _patch_breadth(monkeypatch, breadth, _csv_text(BREADTH_SUMMARY, rename=column))
    assert not breadth.fetch_summary_csv()
    _assert_single_drift_error(_stderr_lines(capsys), column)


@pytest.mark.parametrize("metric", BREADTH_SUMMARY.required_values["Metric"])
def test_breadth_summary_missing_metric_warns(monkeypatch, capsys, breadth, metric):
    contract_rows = [r for r in BREADTH_SUMMARY.fixture if r["Metric"] != metric]
    text = "Metric,Value\n" + "".join(f"{r['Metric']},{r['Value']}\n" for r in contract_rows)
    _patch_breadth(monkeypatch, breadth, text)
    summary = breadth.fetch_summary_csv()
    assert metric not in summary
    lines = _stderr_lines(capsys)
    warns = [line for line in lines if "market_breadth_summary.csv missing metric" in line]
    assert len(warns) == 1 and metric in warns[0], lines


# --- uptrend-analyzer (data_fetcher.py) ------------------------------------

UPTREND_TS = CONTRACTS["uptrend-ratio-timeseries"]
UPTREND_SECTOR = CONTRACTS["uptrend-sector-summary"]


def _fetcher(monkeypatch, uptrend, text):
    fetcher = uptrend.UptrendDataFetcher()
    monkeypatch.setattr(fetcher.session, "get", lambda *a, **k: _response(text))
    return fetcher


def test_uptrend_timeseries_parses_fixture(monkeypatch, capsys, uptrend):
    fetcher = _fetcher(monkeypatch, uptrend, _csv_text(UPTREND_TS))
    rows = fetcher.fetch_timeseries()
    assert len(rows) == len(UPTREND_TS.fixture)
    for parsed, recorded in zip(rows, UPTREND_TS.fixture):
        assert parsed["worksheet"] == recorded["worksheet"]
        assert parsed["date"] == recorded["date"]
        assert parsed["count"] == recorded["count"]
        assert parsed["total"] == recorded["total"]
        assert parsed["ratio"] == pytest.approx(recorded["ratio"])
        assert parsed["ma_10"] == (
            pytest.approx(recorded["ma_10"]) if recorded["ma_10"] is not None else None
        )
        assert parsed["slope"] == (
            pytest.approx(recorded["slope"]) if recorded["slope"] is not None else None
        )
    assert any(r["ma_10"] is None for r in rows)
    assert fetcher.get_latest_all() is not None
    assert DRIFT not in capsys.readouterr().err


@pytest.mark.parametrize("column", sorted(UPTREND_TS.required_fields))
def test_uptrend_timeseries_required_column_rename_is_one_drift_error(
    monkeypatch, capsys, uptrend, column
):
    fetcher = _fetcher(monkeypatch, uptrend, _csv_text(UPTREND_TS, rename=column))
    assert fetcher.fetch_timeseries() == []
    _assert_single_drift_error(_stderr_lines(capsys), column)


def test_uptrend_timeseries_drift_message_names_file(monkeypatch, capsys, uptrend):
    fetcher = _fetcher(monkeypatch, uptrend, _csv_text(UPTREND_TS, rename="ratio"))
    fetcher.fetch_timeseries()
    assert "ERROR: uptrend_ratio_timeseries.csv schema drift: missing columns" in (
        capsys.readouterr().err
    )


def test_uptrend_sector_summary_parses_fixture(monkeypatch, capsys, uptrend):
    fetcher = _fetcher(monkeypatch, uptrend, _csv_text(UPTREND_SECTOR))
    rows = fetcher.fetch_sector_summary()
    assert len(rows) == len(UPTREND_SECTOR.fixture)
    for parsed, recorded in zip(rows, UPTREND_SECTOR.fixture):
        assert parsed["Sector"] == recorded["Sector"]
        assert parsed["Ratio"] == pytest.approx(recorded["Ratio"])
        assert parsed["Status"] == recorded["Status"]
    assert DRIFT not in capsys.readouterr().err


@pytest.mark.parametrize("column", sorted(UPTREND_SECTOR.required_fields))
def test_uptrend_sector_summary_required_column_rename_is_one_drift_error(
    monkeypatch, capsys, uptrend, column
):
    fetcher = _fetcher(monkeypatch, uptrend, _csv_text(UPTREND_SECTOR, rename=column))
    assert fetcher.fetch_sector_summary() == []
    _assert_single_drift_error(_stderr_lines(capsys), column)


def test_uptrend_sector_summary_drift_message_names_file(monkeypatch, capsys, uptrend):
    fetcher = _fetcher(monkeypatch, uptrend, _csv_text(UPTREND_SECTOR, rename="Sector"))
    fetcher.fetch_sector_summary()
    assert "ERROR: sector_summary.csv schema drift: missing columns" in capsys.readouterr().err


# --- remaining owners (#968) -------------------------------------------------
#
# These four readers must give no result and one stated reason on drifted
# content, instead of dropping the bad row and publishing an older one.


def _series_rows(contract, worksheet: str | None = None) -> list[dict]:
    """Fixture rows in date order (the live files are strictly ascending)."""
    rows = [dict(r) for r in contract.fixture]
    if worksheet is not None:
        rows = [r for r in rows if r["worksheet"] == worksheet]
    return sorted(rows, key=lambda r: r.get("Date") or r.get("date"))


def _rows_text(rows: list[dict], rename: str | None = None) -> str:
    header = list(rows[0])
    names = [c + "_renamed" if c == rename else c for c in header]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(names)
    for row in rows:
        writer.writerow(["" if row[c] is None else row[c] for c in header])
    return buffer.getvalue()


def _corrupt_latest(rows: list[dict], column: str, value) -> str:
    rows = [dict(r) for r in rows]
    rows[-1][column] = value
    return _rows_text(rows)


class _Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _patch_urlopen(monkeypatch, module, text):
    monkeypatch.setattr(
        module.urllib.request, "urlopen", lambda *a, **k: _Body(text.encode("utf-8"))
    )


# market-top-detector (breadth_csv_client.py)


@pytest.fixture(scope="module")
def top():
    return _load_module("skills/market-top-detector/scripts/breadth_csv_client.py")


def _fetch_top(monkeypatch, top, text):
    monkeypatch.setattr(top.requests, "get", lambda *a, **k: _response(text))
    monkeypatch.setattr(
        top, "_check_data_freshness", lambda *a, **k: {"is_fresh": True, "days_old": 0}
    )
    return top.fetch_breadth_200dma()


def test_top_parses_fixture(monkeypatch, capsys, top):
    rows = _series_rows(BREADTH_DETAIL)
    result = _fetch_top(monkeypatch, top, _rows_text(rows))
    assert result["date"] == rows[-1]["Date"]
    assert result["value"] == round(rows[-1]["Breadth_Index_Raw"] * 100, 2)
    assert "ERROR" not in capsys.readouterr().err


@pytest.mark.parametrize("column", sorted(BREADTH_DETAIL.required_fields))
def test_top_required_column_rename_is_unavailable(monkeypatch, capsys, top, column):
    text = _rows_text(_series_rows(BREADTH_DETAIL), rename=column)
    assert _fetch_top(monkeypatch, top, text) is None
    _assert_single_drift_error(_stderr_lines(capsys), column)


@pytest.mark.parametrize(
    "column,value",
    [
        ("Breadth_Index_Raw", "N/A"),
        ("Breadth_Index_Raw", "nan"),
        ("Breadth_Index_200MA", "inf"),
        ("S&P500_Price", ""),
        ("Breadth_200MA_Trend", "up"),
        ("Bearish_Signal", "Y"),
        ("Date", "10/23/2026"),
    ],
)
def test_top_bad_latest_value_is_unavailable(monkeypatch, capsys, top, column, value):
    text = _corrupt_latest(_series_rows(BREADTH_DETAIL), column, value)
    assert _fetch_top(monkeypatch, top, text) is None
    err = capsys.readouterr().err
    assert "market_breadth_data.csv schema drift" in err and column in err


@pytest.mark.parametrize("change", ["reversed", "duplicate"])
def test_top_date_order_is_required(monkeypatch, capsys, top, change):
    rows = _series_rows(BREADTH_DETAIL)
    rows = rows[::-1] if change == "reversed" else rows + [rows[-1]]
    assert _fetch_top(monkeypatch, top, _rows_text(rows)) is None
    assert "not in ascending order" in capsys.readouterr().err


# breadth-chart-analyst (fetch_breadth_csv.py)


@pytest.fixture(scope="module")
def chart():
    return _load_module("skills/breadth-chart-analyst/scripts/fetch_breadth_csv.py")


def test_chart_parses_fixtures(monkeypatch, chart):
    breadth_rows = _series_rows(BREADTH_DETAIL)
    _patch_urlopen(monkeypatch, chart, _rows_text(breadth_rows))
    assert chart.fetch_breadth_data()[-1].date == breadth_rows[-1]["Date"]
    uptrend_rows = _series_rows(UPTREND_TS, "all")
    _patch_urlopen(monkeypatch, chart, _csv_text(UPTREND_TS))
    parsed = chart.fetch_uptrend_data()
    assert [r.date for r in parsed] == [r["date"] for r in uptrend_rows]
    assert parsed[0].ma_10 is None


@pytest.mark.parametrize("column", ["Date", "Breadth_Index_200MA", "Breadth_Index_8MA"])
def test_chart_breadth_renamed_column_raises(monkeypatch, chart, column):
    _patch_urlopen(monkeypatch, chart, _rows_text(_series_rows(BREADTH_DETAIL), rename=column))
    with pytest.raises(ValueError, match=f"missing columns \\[{column}\\]"):
        chart.fetch_breadth_data()


@pytest.mark.parametrize("value", ["N/A", "nan", "inf", ""])
def test_chart_breadth_bad_latest_value_raises(monkeypatch, chart, value):
    text = _corrupt_latest(_series_rows(BREADTH_DETAIL), "Breadth_Index_8MA", value)
    _patch_urlopen(monkeypatch, chart, text)
    with pytest.raises(ValueError, match="Breadth_Index_8MA"):
        chart.fetch_breadth_data()


@pytest.mark.parametrize("column", ["worksheet", "date", "ratio", "ma_10", "slope", "trend"])
def test_chart_uptrend_renamed_column_raises(monkeypatch, chart, column):
    _patch_urlopen(monkeypatch, chart, _csv_text(UPTREND_TS, rename=column))
    with pytest.raises(ValueError, match=f"missing columns \\[{column}\\]"):
        chart.fetch_uptrend_data()


@pytest.mark.parametrize(
    "column,value", [("ratio", "N/A"), ("ratio", ""), ("ratio", "nan"), ("slope", "inf")]
)
def test_chart_uptrend_bad_latest_value_raises(monkeypatch, chart, column, value):
    text = _corrupt_latest(_series_rows(UPTREND_TS, "all"), column, value)
    _patch_urlopen(monkeypatch, chart, text)
    with pytest.raises(ValueError, match=column):
        chart.fetch_uptrend_data()


def test_chart_date_order_is_required(monkeypatch, chart):
    _patch_urlopen(monkeypatch, chart, _rows_text(_series_rows(BREADTH_DETAIL)[::-1]))
    with pytest.raises(ValueError, match="not in ascending order"):
        chart.fetch_breadth_data()
    _patch_urlopen(monkeypatch, chart, _rows_text(_series_rows(UPTREND_TS, "all")[::-1]))
    with pytest.raises(ValueError, match="not in ascending order"):
        chart.fetch_uptrend_data()


# sector-analyst (analyze_sector_rotation.py, freshness read)


@pytest.fixture(scope="module")
def sector():
    return _load_module("skills/sector-analyst/scripts/analyze_sector_rotation.py")


def test_sector_freshness_parses_fixture(monkeypatch, sector):
    _patch_urlopen(monkeypatch, sector, _csv_text(UPTREND_TS))
    result = sector.check_freshness("https://example.invalid/ts.csv")
    assert result["date"] == max(r["date"] for r in UPTREND_TS.fixture)


@pytest.mark.parametrize("column", ["date", "ratio"])
def test_sector_renamed_column_is_unavailable(monkeypatch, sector, column):
    _patch_urlopen(monkeypatch, sector, _csv_text(UPTREND_TS, rename=column))
    result = sector.check_freshness("https://example.invalid/ts.csv")
    assert result["date"] is None and result["is_fresh"] is False
    assert f"missing columns [{column}]" in result["warning"]


@pytest.mark.parametrize(
    "column,value", [("ratio", "N/A"), ("ratio", "nan"), ("date", "10/23/2026")]
)
def test_sector_bad_value_is_unavailable(monkeypatch, sector, column, value):
    text = _corrupt_latest(_series_rows(UPTREND_TS, "all"), column, value)
    _patch_urlopen(monkeypatch, sector, text)
    result = sector.check_freshness("https://example.invalid/ts.csv")
    assert result["date"] is None and result["is_fresh"] is False
    assert column in result["warning"]


# theme-detector (uptrend_client.py)


@pytest.fixture(scope="module")
def theme():
    return _load_module("skills/theme-detector/scripts/uptrend_client.py")


def _fetch_theme(monkeypatch, theme, text):
    monkeypatch.setattr(theme.requests, "get", lambda *a, **k: _response(text))
    errors: list[str] = []
    return theme.fetch_sector_uptrend_data(errors=errors), errors


def test_theme_parses_fixture(monkeypatch, theme):
    result, errors = _fetch_theme(monkeypatch, theme, _csv_text(UPTREND_TS))
    assert set(result) == {"Technology", "Energy"} and errors == []


@pytest.mark.parametrize("column", ["worksheet", "date", "ratio", "ma_10", "slope", "trend"])
def test_theme_renamed_column_is_unavailable(monkeypatch, capsys, theme, column):
    result, errors = _fetch_theme(monkeypatch, theme, _csv_text(UPTREND_TS, rename=column))
    assert result == {}
    assert len(errors) == 1 and f"missing columns [{column}]" in errors[0]
    _assert_single_drift_error(_stderr_lines(capsys), column)


@pytest.mark.parametrize(
    "column,value",
    [("ratio", "N/A"), ("ratio", ""), ("ratio", "nan"), ("ma_10", "inf"), ("date", "bad")],
)
def test_theme_bad_value_is_unavailable(monkeypatch, theme, column, value):
    text = _corrupt_latest(_series_rows(UPTREND_TS, "sec_energy"), column, value)
    result, errors = _fetch_theme(monkeypatch, theme, text)
    assert result == {}
    assert len(errors) == 1 and column in errors[0]


def test_theme_date_order_is_required(monkeypatch, theme):
    row = _series_rows(UPTREND_TS, "sec_energy")[0]
    result, errors = _fetch_theme(monkeypatch, theme, _rows_text([row, row]))
    assert result == {} and "not in ascending order" in errors[0]


def test_theme_without_sector_rows_is_unavailable(monkeypatch, theme):
    text = _rows_text(_series_rows(UPTREND_TS, "all"))
    result, errors = _fetch_theme(monkeypatch, theme, text)
    assert result == {} and "no sector rows" in errors[0]


# malformed quoting and blank worksheet identifiers


def _unterminated_quote(text: str) -> str:
    """Open a quote on the next-to-last row that would swallow the latest one."""
    lines = [f"{line},x" for line in text.splitlines()]
    lines[-2] = f'{lines[-2][:-1]}"x'
    return "\n".join(lines) + "\n"


def test_top_unterminated_quote_is_unavailable(monkeypatch, capsys, top):
    text = _unterminated_quote(_rows_text(_series_rows(BREADTH_DETAIL)))
    assert _fetch_top(monkeypatch, top, text) is None
    assert "market_breadth_data.csv schema drift" in capsys.readouterr().err


def test_chart_unterminated_quote_raises(monkeypatch, chart):
    for fetch, rows in (
        (chart.fetch_breadth_data, _series_rows(BREADTH_DETAIL)),
        (chart.fetch_uptrend_data, _series_rows(UPTREND_TS, "all")),
        (chart.fetch_sector_data, _series_rows(BREADTH_DETAIL)),
    ):
        _patch_urlopen(monkeypatch, chart, _unterminated_quote(_rows_text(rows)))
        with pytest.raises(ValueError, match="unparsable CSV"):
            fetch()


def test_sector_unterminated_quote_is_unavailable(monkeypatch, capsys, sector):
    text = _unterminated_quote(_rows_text(_series_rows(UPTREND_TS, "all")))
    _patch_urlopen(monkeypatch, sector, text)
    result = sector.check_freshness("https://example.invalid/ts.csv")
    assert result["date"] is None and result["is_fresh"] is False
    with pytest.raises(SystemExit):
        sector.fetch_csv("https://example.invalid/summary.csv")
    assert "unparsable CSV" in capsys.readouterr().err


def test_theme_unterminated_quote_is_unavailable(monkeypatch, theme):
    row = _series_rows(UPTREND_TS, "sec_energy")[-1]
    rows = [{**row, "date": "2026-01-02"}, {**row, "date": "2026-01-05"}]
    text = _unterminated_quote(_rows_text(rows))
    result, errors = _fetch_theme(monkeypatch, theme, text)
    assert result == {} and len(errors) == 1


@pytest.mark.parametrize("value", ["", "  "])
def test_chart_blank_worksheet_raises(monkeypatch, chart, value):
    text = _corrupt_latest(_series_rows(UPTREND_TS, "all"), "worksheet", value)
    _patch_urlopen(monkeypatch, chart, text)
    with pytest.raises(ValueError, match="missing worksheet"):
        chart.fetch_uptrend_data()


@pytest.mark.parametrize("value", ["", "  "])
def test_theme_blank_worksheet_is_unavailable(monkeypatch, theme, value):
    text = _corrupt_latest(_series_rows(UPTREND_TS, "sec_energy"), "worksheet", value)
    result, errors = _fetch_theme(monkeypatch, theme, text)
    assert result == {} and "missing worksheet" in errors[0]


def _repeat_header(text: str, column: str) -> str:
    """Duplicate one column, preserving values so other validation cannot mask it."""
    rows = list(csv.reader(io.StringIO(text)))
    index = rows[0].index(column)
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    for row in rows:
        writer.writerow([*row, row[index]])
    return output.getvalue()


def test_top_repeated_header_is_unavailable(monkeypatch, capsys, top):
    text = _repeat_header(_rows_text(_series_rows(BREADTH_DETAIL)), "Date")
    assert _fetch_top(monkeypatch, top, text) is None
    assert "duplicate" in capsys.readouterr().err.lower()


def test_chart_repeated_header_raises(monkeypatch, chart):
    text = _repeat_header(_rows_text(_series_rows(BREADTH_DETAIL)), "Date")
    _patch_urlopen(monkeypatch, chart, text)
    with pytest.raises(ValueError, match="duplicate"):
        chart.fetch_breadth_data()


def test_chart_repeated_header_with_no_rows_raises(monkeypatch, chart):
    _patch_urlopen(monkeypatch, chart, "Date,Date\n")
    with pytest.raises(ValueError, match="duplicate"):
        chart.fetch_breadth_data()


def test_sector_repeated_header_is_unavailable(monkeypatch, sector):
    text = _repeat_header(_rows_text(_series_rows(UPTREND_TS, "all")), "date")
    _patch_urlopen(monkeypatch, sector, text)
    result = sector.check_freshness("https://example.invalid/ts.csv")
    assert result["date"] is None and result["is_fresh"] is False
    assert "duplicate" in result["warning"].lower()


def test_sector_summary_repeated_header_rejected(monkeypatch, capsys, sector):
    _patch_urlopen(monkeypatch, sector, "sector,ratio,ratio\nenergy,0.2,0.3\n")
    with pytest.raises(SystemExit):
        sector.fetch_csv("https://example.invalid/summary.csv")
    assert "duplicate" in capsys.readouterr().err.lower()


def test_theme_repeated_header_is_unavailable(monkeypatch, theme):
    text = _repeat_header(_rows_text(_series_rows(UPTREND_TS, "sec_energy")), "worksheet")
    result, errors = _fetch_theme(monkeypatch, theme, text)
    assert result == {} and len(errors) == 1
    assert "duplicate" in errors[0].lower()
