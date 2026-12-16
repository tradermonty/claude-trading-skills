"""Recorded COT report contract, consumer fixture, and canary regression tests."""

import copy
import json
from pathlib import Path

import pytest

from scripts import check_provider_contracts
from scripts.provider_contracts import load_contracts, validate_rows

ROOT = Path(__file__).resolve().parents[2]
ENDPOINT = "commitment-of-traders-report"
FIELDS = [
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
NUMERIC_FIELDS = FIELDS[5:]


@pytest.fixture
def contract():
    return load_contracts(ROOT)[ENDPOINT]


def test_contract_uses_standalone_consumer_recording(contract):
    fixture_path = ROOT / "skills/cot-contrarian-detector/scripts/tests/fixtures/cot_report.json"
    assert contract.fixture == json.loads(fixture_path.read_text())
    assert contract.owners == ["cot-contrarian-detector"]
    assert contract.endpoint_path == "/stable/commitment-of-traders-report"
    assert contract.query == {"symbol": "ES", "from": "2026-09-01", "to": "2026-12-01"}
    assert validate_rows(contract, contract.fixture).ok


@pytest.mark.parametrize("field", FIELDS)
@pytest.mark.parametrize("mutation", ["missing", "renamed", "null", "wrong_type"])
def test_required_field_drift_is_fatal(contract, field, mutation):
    rows = copy.deepcopy(contract.fixture)
    row = rows[0]
    if mutation == "missing":
        del row[field]
    elif mutation == "renamed":
        row[field + "_renamed"] = row.pop(field)
    else:
        row[field] = None if mutation == "null" else {}
    assert not validate_rows(contract, rows).ok
    result = check_provider_contracts.run_canary(
        {ENDPOINT: contract}, lambda path, query: (200, rows)
    )[ENDPOINT]
    assert result["ok"] is False and result["anomalies"]


@pytest.mark.parametrize("field", NUMERIC_FIELDS)
@pytest.mark.parametrize("value", [True, "1", float("nan"), float("inf"), -float("inf"), 10**400])
def test_required_numeric_values_must_be_finite_numbers(contract, field, value):
    rows = copy.deepcopy(contract.fixture)
    rows[0][field] = value
    assert not validate_rows(contract, rows).ok


@pytest.mark.parametrize("bad_rows", [[], None, [{"long": 1, "short": 2}]])
def test_canary_continues_after_cot_report_failure(tmp_path, monkeypatch, bad_rows):
    contracts = {k: c for k, c in load_contracts(ROOT).items() if c.provider == "fmp"}
    calls = []

    def fetch(path, query):
        calls.append((path, query))
        contract = next(c for c in contracts.values() if c.endpoint_path == path)
        return 200, bad_rows if contract.endpoint == ENDPOINT else contract.fixture

    monkeypatch.setenv("FMP_API_KEY", "fixture-only")
    monkeypatch.setattr(check_provider_contracts, "_build_requests_fetch", lambda _: fetch)
    report_path = tmp_path / "report.json"
    assert check_provider_contracts.main(["canary", "--report", str(report_path)]) == 1
    report = json.loads(report_path.read_text())
    assert report["budget"] == {"max": len(contracts), "used": len(contracts)}
    assert len(calls) == len(contracts)
    assert report["contracts"][ENDPOINT]["ok"] is False
    assert all(entry["ok"] for name, entry in report["contracts"].items() if name != ENDPOINT)
    assert (
        calls.count(
            (
                "/stable/commitment-of-traders-report",
                {"symbol": "ES", "from": "2026-09-01", "to": "2026-12-01"},
            )
        )
        == 1
    )
