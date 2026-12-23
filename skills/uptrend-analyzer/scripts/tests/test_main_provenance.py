"""Provenance integration tests execute the real producer main."""

import json
from datetime import datetime, timedelta
from unittest import mock

import pytest
import uptrend_analyzer as analyzer
from helpers import make_all_timeseries, make_full_sector_summary
from test_uptrend_analyzer import _build_full_timeseries, _make_mock_fetcher


def run_main(output, run_id=None, invalid=False, omit_sector=False):
    rows = make_all_timeseries(n=25, base_ratio=0.28, slope=0.001)
    expected_date = rows[-1]["date"]
    summary = make_full_sector_summary()
    full_rows = _build_full_timeseries(rows, summary)
    fetcher = _make_mock_fetcher(full_rows, summary[:-1] if omit_sector else summary)
    if invalid:
        fetcher.get_latest_all.return_value = {"date": "not-a-date"}
    argv = ["uptrend_analyzer.py", "--output-dir", str(output)]
    if run_id is not None:
        argv += ["--run-id", run_id]
    with (
        mock.patch.object(analyzer, "UptrendDataFetcher", return_value=fetcher),
        mock.patch("sys.argv", argv),
    ):
        analyzer.main()
    report = next(output.glob("*.json"))
    return json.loads(report.read_text())["data_provenance"], expected_date


def test_main_records_primary_date_and_run(tmp_path):
    block, expected_date = run_main(tmp_path, "shared-run")
    assert block["run_id"] == "shared-run"
    assert block["as_of"] == expected_date
    assert datetime.fromisoformat(block["retrieved_at"]).utcoffset() == timedelta(0)
    assert block["endpoint"] == analyzer.TIMESERIES_URL
    assert "primary timeseries" in block["scope"]
    assert block["auxiliary_sources"][0]["as_of_verified"] is False
    for flag in ("adjusted", "point_in_time", "survivorship_free", "corporate_actions_handled"):
        assert block[flag] is False


def test_invalid_primary_date_writes_no_report(tmp_path):
    with pytest.raises(ValueError):
        run_main(tmp_path, "shared-run", invalid=True)
    assert list(tmp_path.iterdir()) == []


def test_default_run_id_is_unique(tmp_path):
    first, _ = run_main(tmp_path / "first")
    second, _ = run_main(tmp_path / "second")
    assert first["run_id"] and second["run_id"]
    assert first["run_id"] != second["run_id"]


@pytest.mark.parametrize("omit_sector", [False, True])
def test_report_output_contract(tmp_path, omit_sector):
    block, expected = run_main(tmp_path, "contract", omit_sector=omit_sector)
    (path,) = tmp_path.glob("*.json")
    report = json.loads(path.read_text(encoding="utf-8"))
    assert {
        "metadata",
        "components",
        "composite",
        "evaluation_coverage",
        "data_provenance",
    } <= report.keys()
    assert block["as_of"] == expected == report["metadata"]["latest_data_date"]
    assert report["evaluation_coverage"] == {
        "schema_version": "1.0",
        "universe_size": 12,
        "evaluated": 11 if omit_sector else 12,
        "not_evaluated": int(omit_sector),
        "not_evaluated_reasons": {"missing_data": 1} if omit_sector else {},
        "verdict": "partial" if omit_sector else "complete",
    }
    components = report["components"]
    breadth = components["market_breadth"]
    assert breadth["date"] == expected
    assert breadth["ratio"] == pytest.approx(0.304)
    assert breadth["ratio_pct"] == pytest.approx(30.4)
    composite = report["composite"]
    scores = composite["component_scores"]
    assert (
        set(scores)
        == set(components)
        == {
            "market_breadth",
            "sector_participation",
            "sector_rotation",
            "momentum",
            "historical_context",
        }
    )
    assert sum(row["weight"] for row in scores.values()) == pytest.approx(1)
    for name, row in scores.items():
        assert row["score"] == components[name]["score"]
        assert 0 <= row["score"] <= 100
        assert row["weighted_contribution"] == round(row["score"] * row["weight"], 1)
    assert type(composite["composite_score"]) in (int, float)
    assert 0 <= composite["composite_score"] <= 100
    assert isinstance(composite["zone"], str) and composite["zone"]


def test_no_primary_rows_cannot_publish_a_neutral_report(tmp_path):
    fetcher = _make_mock_fetcher([], [])
    with (
        mock.patch.object(analyzer, "UptrendDataFetcher", return_value=fetcher),
        mock.patch("sys.argv", ["uptrend_analyzer.py", "--output-dir", str(tmp_path)]),
        pytest.raises(SystemExit) as error,
    ):
        analyzer.main()
    assert error.value.code == 1
    fetcher.fetch_sector_summary.assert_not_called()
    assert not list(tmp_path.iterdir())
