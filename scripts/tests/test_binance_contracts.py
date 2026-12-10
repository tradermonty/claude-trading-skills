"""Binance USD-M funding contract: offline-only, consumer field drift (#966)."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

from scripts import check_provider_contracts as cli
from scripts.provider_contracts import (
    load_contracts,
    validate_contract_file,
    validate_rows,
)

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = load_contracts(ROOT)["premium-index"]
OWNERS = ["crypto-regime-analyzer"]
SYMBOLS = ["AAA", "BBB"]  # base assets; the consumer appends USDT


def _consumer():
    path = ROOT / "skills/crypto-regime-analyzer/scripts/binance_payloads.py"
    scripts_dir = str(path.parent)
    import sys

    sys.path.insert(0, scripts_dir)
    try:
        spec = importlib.util.spec_from_file_location("_test_binance_payloads", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(scripts_dir)
    return module


CONSUMER = _consumer()


def _raw():
    return copy.deepcopy(CONTRACT.response_fixture)


def test_contract_is_registered_offline_only_and_valid():
    assert CONTRACT.provider == "binance"
    assert CONTRACT.owners == OWNERS
    assert CONTRACT.endpoint_path == "/fapi/v1/premiumIndex"
    assert "451" in CONTRACT.offline_only
    assert "developers.binance.com" in CONTRACT.recording
    assert validate_contract_file(CONTRACT, OWNERS) == []
    assert validate_contract_file(CONTRACT, ["other-skill"])


def test_projection_of_raw_response_equals_fixture():
    projected = [{k: row[k] for k in ("symbol", "lastFundingRate")} for row in _raw()]
    assert projected == CONTRACT.fixture
    mutated = copy.deepcopy(CONTRACT)
    mutated.fixture[0]["symbol"] = "CHANGEDUSDT"
    assert validate_contract_file(mutated, OWNERS)


def test_non_object_raw_row_fails_the_contract_like_the_consumer():
    mutated = copy.deepcopy(CONTRACT)
    mutated.response_fixture.append(None)
    assert validate_contract_file(mutated, OWNERS)
    with pytest.raises(CONSUMER.FundingPayloadError, match="BINANCE_INVALID_ROW"):
        CONSUMER.funding_from_response(mutated.response_fixture, SYMBOLS)


def test_recorded_response_is_accepted_by_the_real_consumer():
    funding = CONSUMER.funding_from_response(_raw(), SYMBOLS)
    assert set(funding) == {"AAAUSDT", "BBBUSDT"}
    assert all(isinstance(v, float) for v in funding.values())


def test_offline_only_is_required_and_must_be_a_reason():
    missing = copy.deepcopy(CONTRACT)
    missing.offline_only = ""
    assert validate_contract_file(missing, OWNERS)
    bad = copy.deepcopy(CONTRACT)
    bad.offline_only = 5
    assert validate_contract_file(bad, OWNERS)


@pytest.mark.parametrize("field", ["symbol", "lastFundingRate"])
def test_renamed_field_fails_row_contract_and_consumer(field):
    rows = copy.deepcopy(CONTRACT.fixture)
    rows[0][field + "_renamed"] = rows[0].pop(field)
    assert not validate_rows(CONTRACT, rows).ok
    raw = _raw()
    raw[0][field + "_renamed"] = raw[0].pop(field)
    with pytest.raises(CONSUMER.FundingPayloadError):
        CONSUMER.funding_from_response(raw, SYMBOLS)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("symbol", 5),
        ("symbol", None),
        ("symbol", " AAAUSDT"),
        ("lastFundingRate", None),
        ("lastFundingRate", True),
        ("lastFundingRate", ["0.0001"]),
        ("lastFundingRate", "not-a-number"),
    ],
)
def test_type_change_fails_consumer(field, value):
    raw = _raw()
    raw[0][field] = value
    with pytest.raises(CONSUMER.FundingPayloadError):
        CONSUMER.funding_from_response(raw, SYMBOLS)


@pytest.mark.parametrize(
    ("field", "value"),
    [("symbol", 5), ("symbol", None), ("symbol", "  "), ("lastFundingRate", None)],
)
def test_type_change_fails_row_contract(field, value):
    rows = copy.deepcopy(CONTRACT.fixture)
    rows[0][field] = value
    assert not validate_rows(CONTRACT, rows).ok


def test_non_array_response_fails_consumer():
    with pytest.raises(CONSUMER.FundingPayloadError):
        CONSUMER.funding_from_response({"symbol": "AAAUSDT"}, SYMBOLS)


def test_offline_only_contract_is_excluded_from_live_selection():
    contracts = load_contracts(ROOT)
    assert "premium-index" in contracts
    assert "premium-index" not in cli._select_contracts(contracts, "all")
    assert cli._select_contracts(contracts, "binance") == {}


def test_canary_all_never_expects_or_probes_binance(tmp_path, monkeypatch):
    seen = []

    def fetch(contract):
        seen.append(contract.provider)
        return cli.FetchResult(200, contract.fixture)

    monkeypatch.setenv("FMP_API_KEY", "FAKEKEY123")
    monkeypatch.setattr(cli, "_build_requests_fetch", lambda key: lambda p, q: (200, []))
    monkeypatch.setattr(cli, "_legacy_fmp_adapter", lambda f: fetch)
    monkeypatch.setattr(cli, "_build_coingecko_fetch", lambda: fetch)
    monkeypatch.setattr(cli, "_build_public_csv_fetch", lambda: fetch)
    monkeypatch.setattr(cli, "_build_yfinance_fetch", lambda: fetch)
    monkeypatch.setattr(cli, "_build_fxmacrodata_fetch", lambda: fetch)
    report = tmp_path / "all.json"
    cli.main(["canary", "--provider", "all", "--report", str(report)])
    data = json.loads(report.read_text(encoding="utf-8"))
    assert "premium-index" not in data["contracts"]
    assert "binance" not in seen


def test_binance_is_not_a_canary_provider_choice(capsys):
    with pytest.raises(SystemExit):
        cli.main(["canary", "--provider", "binance"])


def test_check_command_validates_the_offline_contract(capsys):
    assert cli.main(["check"]) == 0
