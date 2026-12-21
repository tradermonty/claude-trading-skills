"""Verify the bundled Kanchi instructions on synthetic data, using the actual CLIs."""

import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2] / "skills"
MONITOR = ROOT / "kanchi-dividend-review-monitor"
TAX = ROOT / "kanchi-dividend-us-tax-accounting"
QUEUE = MONITOR / "scripts/build_review_queue.py"
SHEET = TAX / "scripts/build_tax_planning_sheet.py"


def run_cli(script, tmp_path, *args):
    return subprocess.run(
        [sys.executable, "-I", "-S", str(script), *args],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=15,
    )


def _complete_review_holding(ticker):
    return {
        "ticker": ticker,
        "instrument_type": "stock",
        "dividend": {
            "latest_regular": 1.0,
            "prior_regular": 1.0,
            "is_missing": False,
            "flags": {
                "cut_flag": False,
                "variable_policy_flag": False,
                "freeze_flag": False,
                "special_dividend_flag": False,
            },
        },
        "cashflow": {"fcf": 100.0, "dividends_paid": 50.0},
        "balance_sheet": {
            "net_debt_history": [1000.0, 900.0, 800.0],
            "interest_coverage_history": [5.0, 5.5],
        },
        "filings": {"recent_text": "8-K filed. Routine quarterly update."},
        "operations": {
            "revenue_cagr_5y": 3.0,
            "margin_trend": "flat",
            "guidance_trend": "flat",
            "dividend_growth_stalled": False,
        },
    }


def test_review_queue_cli_and_schema(tmp_path):
    source = tmp_path / "input.json"
    holdings = [_complete_review_holding(f"DEMO{i}") for i in range(1, 6)]
    holdings[1]["dividend"]["flags"]["freeze_flag"] = True
    holdings[2]["dividend"]["is_missing"] = True
    holdings[3]["cashflow"]["coverage_ratio_history"] = [0.5, 0.85]
    holdings[4]["balance_sheet"]["interest_coverage_history"] = [3, 2.4]
    holdings.append({"ticker": "DEMO6"})
    source.write_text(json.dumps({"as_of": "2026-01-15", "holdings": holdings}))
    result = run_cli(QUEUE, tmp_path, "--input", source)
    assert result.returncode == 0, result.stderr
    stem = tmp_path / "reports/review_queue_20260115"
    report = json.loads(stem.with_suffix(".json").read_text())
    schema = json.loads((MONITOR / "references/review-queue.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    validator.validate(report)
    assert datetime.fromisoformat(report["generated_at"]).utcoffset() == timedelta(0)
    assert report["as_of"] == "2026-01-15"
    assert report["summary"] == {"OK": 1, "INSUFFICIENT_DATA": 1, "WARN": 3, "REVIEW": 1}
    assert [row["status"] for row in report["results"]] == [
        "OK",
        "WARN",
        "REVIEW",
        "WARN",
        "WARN",
        "INSUFFICIENT_DATA",
    ]
    assert [row["findings"][0]["trigger"] for row in report["results"][1:5]] == [
        "T6",
        "T1",
        "T2",
        "T3",
    ]
    assert [f["status"] for f in report["results"][5]["findings"]] == ["NOT_EVALUATED"] * 6
    assert "| DEMO2 | WARN | T6 |" in stem.with_suffix(".md").read_text()
    del report["results"][1]["findings"][0]["evidence"]
    assert not validator.is_valid(report)


def test_tax_cli_csv_and_markdown(tmp_path):
    source = tmp_path / "input.json"
    source.write_text('{"holdings": [{"ticker": "DEMO", "instrument_type": "stock"}]}')
    result = run_cli(SHEET, tmp_path, "--input", source, "--as-of", "2026-01-15")
    assert result.returncode == 0, result.stderr
    stem = tmp_path / "reports/tax_planning_sheet_2026-01-15"
    with stem.with_suffix(".csv").open(newline="") as stream:
        (row,) = csv.DictReader(stream)
    assert list(row) == [
        "ticker",
        "instrument_type",
        "account_type",
        "hold_days_in_window",
        "classification",
        "location_hint",
        "note",
    ]
    assert row["hold_days_in_window"] == ""
    assert row["classification"] == "assumption_required"
    assert row["classification"] in stem.with_suffix(".md").read_text()


@pytest.mark.parametrize("script", [SHEET, QUEUE], ids=["tax", "monitor"])
def test_usage_and_invalid_holdings_fail_before_reports(script, tmp_path):
    source = tmp_path / "input.json"
    source.write_text('{"holdings": {}}')
    assert run_cli(script, tmp_path).returncode == 2
    invalid = run_cli(script, tmp_path, "--input", source)
    assert invalid.returncode == 1
    assert "holdings" in invalid.stderr
    assert not (tmp_path / "reports").exists()
