"""Recorded FMP COT report rows through the standalone consumer boundary.

The fixture keeps the field names and types of a live
/stable/commitment-of-traders-report response (recorded 2026-12-16). These
tests fail if a field the consumer reads is renamed, nulled or changes type,
even when the provider still answers HTTP 200.
"""

import copy
import json
import sys
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock

import pytest

SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

from screen_cot_crowding import CotClient, analyze_market  # noqa: E402

FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures/cot_report.json"
READ_FIELDS = [
    "symbol",
    "date",
    "name",
    "sector",
    "contractUnits",
    "openInterestAll",
    "noncommPositionsLongAll",
    "noncommPositionsShortAll",
    "pctOfOiNoncommLongAll",
    "pctOfOiNoncommShortAll",
    "tradersNoncommLongAll",
    "tradersNoncommShortAll",
]


def recorded_rows():
    return json.loads(FIXTURE_PATH.read_text())


def args():
    # The fixture holds 3 weekly rows, so use lookbacks it can satisfy.
    return Namespace(
        lookback_weeks=3, short_lookback_weeks=2, threshold_high=90.0, threshold_low=10.0
    )


def test_fixture_carries_every_field_the_consumer_reads():
    rows = recorded_rows()
    assert len(rows) == 3
    assert all(set(READ_FIELDS) <= set(row) for row in rows)


def test_report_request_and_recorded_rows_reach_the_analysis():
    rows = recorded_rows()
    client = CotClient(api_key="fixture-only")
    client._rate_limited_get = Mock(return_value=copy.deepcopy(rows))
    got, error = client.get_report("ES", "2026-09-01", "2026-12-01")
    assert error is None and got == rows
    client._rate_limited_get.assert_called_once_with(
        "https://financialmodelingprep.com/stable/commitment-of-traders-report",
        params={"symbol": "ES", "from": "2026-09-01", "to": "2026-12-01"},
        quiet=True,
    )
    result = analyze_market("ES", got, None, args())
    newest = max(rows, key=lambda r: r["date"])
    assert result["status"] == "ok"
    assert result["data_date"] == newest["date"][:10]
    assert result["net_position"] == (
        newest["noncommPositionsLongAll"] - newest["noncommPositionsShortAll"]
    )
    assert result["open_interest"] == newest["openInterestAll"]
    assert result["name"] == newest["name"]
    assert result["sector"] == newest["sector"]
    assert result["contract_units"] == newest["contractUnits"]
    assert result["pct_oi_long"] == newest["pctOfOiNoncommLongAll"]
    assert result["pct_oi_short"] == newest["pctOfOiNoncommShortAll"]
    assert result["traders_long"] == newest["tradersNoncommLongAll"]
    assert result["traders_short"] == newest["tradersNoncommShortAll"]


# symbol is identity only: the consumer keys results by the requested symbol.
@pytest.mark.parametrize("field", [f for f in READ_FIELDS if f != "symbol"])
@pytest.mark.parametrize("mutation", ["renamed", "null", "wrong_type"])
def test_field_drift_changes_the_analysis_not_silently_passes(field, mutation):
    """Every field the consumer reads must be observable in its output.

    A renamed, nulled or retyped field that leaves the result identical would
    mean the consumer ignores it, so the contract would be guarding nothing.
    """
    baseline = analyze_market("ES", recorded_rows(), None, args())
    rows = recorded_rows()
    for row in rows:
        if mutation == "renamed":
            row[field + "_renamed"] = row.pop(field)
        else:
            row[field] = None if mutation == "null" else {}
    try:
        drifted = analyze_market("ES", rows, None, args())
    except TypeError:
        # An unhashable date crashes the consumer loudly, which is not silent.
        return
    assert drifted != baseline
