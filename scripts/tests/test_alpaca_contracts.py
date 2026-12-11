"""Alpaca trading-API contracts: offline-only, consumer field drift (#966)."""

import copy
import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scripts import check_provider_contracts as cli
from scripts.provider_contracts import (
    load_contracts,
    validate_contract_file,
    validate_rows,
)

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = load_contracts(ROOT)
ASSETS, ACCOUNT, POSITIONS = (
    CONTRACTS[n] for n in ("alpaca-assets", "alpaca-account", "alpaca-positions")
)
ALL = (ASSETS, ACCOUNT, POSITIONS)
OWNERS = {
    "alpaca-assets": ["parabolic-short-trade-planner"],
    "alpaca-account": ["portfolio-manager"],
    "alpaca-positions": ["portfolio-manager"],
}


def _load(relpath, name):
    path = ROOT / relpath
    extra = [str(path.parent), str(path.parent.parent)]  # sibling and parent script modules
    sys.path[:0] = extra
    try:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for entry in extra:
            sys.path.remove(entry)
    return module


CONNECTION = _load("skills/portfolio-manager/scripts/check_alpaca_connection.py", "_t_alpaca_conn")
INVENTORY = _load(
    "skills/parabolic-short-trade-planner/scripts/adapters/alpaca_inventory_adapter.py",
    "_t_alpaca_inv",
)


def _response(payload, status=200):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = payload
    response.raise_for_status = MagicMock()
    return response


def _adapter(monkeypatch, payload):
    monkeypatch.setattr(INVENTORY.requests, "get", lambda *a, **k: _response(payload))
    return INVENTORY.AlpacaInventoryAdapter(
        api_key="k",
        secret_key="s",
        paper=True,  # pragma: allowlist secret
    )


@pytest.mark.parametrize("contract", ALL, ids=lambda c: c.endpoint)
def test_contract_is_registered_offline_only_and_valid(contract):
    assert contract.provider == "alpaca"
    assert contract.owners == OWNERS[contract.endpoint]
    assert "credential" in contract.offline_only
    assert "docs.alpaca.markets" in contract.recording
    assert validate_contract_file(contract, contract.owners) == []
    assert validate_contract_file(contract, ["other-skill"])
    blank = copy.deepcopy(contract)
    blank.offline_only = ""
    assert validate_contract_file(blank, contract.owners)


@pytest.mark.parametrize("contract", ALL, ids=lambda c: c.endpoint)
def test_fixture_matches_response_projection(contract):
    raw = contract.response_fixture
    rows = raw if isinstance(raw, list) else [raw]
    names = list(contract.required_fields)
    assert [{k: r[k] for k in names} for r in rows] == contract.fixture
    mutated = copy.deepcopy(contract)
    first = next(iter(mutated.required_fields))
    mutated.fixture[0][first] = "changed" if first != "shortable" else not mutated.fixture[0][first]
    assert validate_contract_file(mutated, contract.owners)


@pytest.mark.parametrize("contract", ALL, ids=lambda c: c.endpoint)
def test_no_account_identifier_or_key_in_contract_files(contract):
    text = contract.file_path.read_text(encoding="utf-8")
    assert "APCA-API" not in text  # no auth header names or key material in contract files


@pytest.mark.parametrize("contract", ALL, ids=lambda c: c.endpoint)
def test_renamed_or_retyped_field_fails_row_contract(contract):
    for name, spec in contract.required_fields.items():
        rows = copy.deepcopy(contract.fixture)
        rows[0][name + "_renamed"] = rows[0].pop(name)
        assert not validate_rows(contract, rows).ok, name
        wrong = {"str": 5, "bool": "false"}[spec["types"][0]]
        rows = copy.deepcopy(contract.fixture)
        rows[0][name] = wrong
        assert not validate_rows(contract, rows).ok, name


# --- parabolic-short-trade-planner: /v2/assets/{symbol} ---------------------


def test_assets_live_shape_with_both_borrow_fields_is_openable(monkeypatch):
    # A live paper response (2026-12-11) carries borrow_status and the legacy boolean.
    raw = copy.deepcopy(ASSETS.response_fixture)
    raw["easy_to_borrow"] = True
    status = _adapter(monkeypatch, raw).get_inventory_status("AAA")
    assert status["shortable"] is True and status["can_open_new_short"] is True


def test_assets_documented_borrow_status_alone_is_openable(monkeypatch):
    raw = copy.deepcopy(ASSETS.response_fixture)
    assert raw["borrow_status"] == "easy_to_borrow" and "easy_to_borrow" not in raw
    status = _adapter(monkeypatch, raw).get_inventory_status("AAA")
    assert status["easy_to_borrow"] is True and status["can_open_new_short"] is True


def test_assets_hard_to_borrow_fails_closed(monkeypatch):
    raw = copy.deepcopy(ASSETS.response_fixture)
    raw["borrow_status"] = "hard_to_borrow"
    status = _adapter(monkeypatch, raw).get_inventory_status("AAA")
    assert status["shortable"] is True and status["can_open_new_short"] is False


def test_assets_renamed_shortable_changes_consumer_result(monkeypatch):
    raw = copy.deepcopy(ASSETS.response_fixture)
    raw["easy_to_borrow"] = True
    ok = _adapter(monkeypatch, raw).get_inventory_status("AAA")
    raw["shortable_renamed"] = raw.pop("shortable")
    drifted = _adapter(monkeypatch, raw).get_inventory_status("AAA")
    assert ok["can_open_new_short"] is True
    assert drifted["shortable"] is False and drifted["can_open_new_short"] is False


# --- portfolio-manager: /v2/account and /v2/positions ------------------------


def _run_account(monkeypatch, payload):
    monkeypatch.setattr(CONNECTION.requests, "get", lambda *a, **k: _response(payload))
    return CONNECTION.test_account_info("k", "s", "https://x")  # pragma: allowlist secret


def _run_positions(monkeypatch, payload):
    monkeypatch.setattr(CONNECTION.requests, "get", lambda *a, **k: _response(payload))
    return CONNECTION.test_positions("k", "s", "https://x")  # pragma: allowlist secret


def test_recorded_account_and_positions_pass_the_real_consumer(monkeypatch):
    assert _run_account(monkeypatch, copy.deepcopy(ACCOUNT.response_fixture)) is True
    assert _run_positions(monkeypatch, copy.deepcopy(POSITIONS.response_fixture)) is True


@pytest.mark.parametrize("name", list(ACCOUNT.required_fields))
def test_account_renamed_field_fails_consumer(monkeypatch, name):
    raw = copy.deepcopy(ACCOUNT.response_fixture)
    raw[name + "_renamed"] = raw.pop(name)
    assert _run_account(monkeypatch, raw) is False


@pytest.mark.parametrize("name", ["equity", "cash", "buying_power", "portfolio_value"])
@pytest.mark.parametrize("value", ["not-a-number", None, ["1"]])
def test_account_retyped_amount_fails_consumer(monkeypatch, name, value):
    raw = copy.deepcopy(ACCOUNT.response_fixture)
    raw[name] = value
    assert _run_account(monkeypatch, raw) is False


def test_account_payload_must_be_an_object(monkeypatch):
    assert _run_account(monkeypatch, [copy.deepcopy(ACCOUNT.response_fixture)]) is False


@pytest.mark.parametrize("name", list(POSITIONS.required_fields))
def test_positions_renamed_field_fails_consumer(monkeypatch, name):
    raw = copy.deepcopy(POSITIONS.response_fixture)
    raw[0][name + "_renamed"] = raw[0].pop(name)
    assert _run_positions(monkeypatch, raw) is False


@pytest.mark.parametrize(
    "name",
    ["qty", "avg_entry_price", "current_price", "market_value", "unrealized_pl", "unrealized_plpc"],
)
@pytest.mark.parametrize("value", ["not-a-number", None, ["1"]])
def test_positions_retyped_amount_fails_consumer(monkeypatch, name, value):
    raw = copy.deepcopy(POSITIONS.response_fixture)
    raw[0][name] = value
    assert _run_positions(monkeypatch, raw) is False


def test_positions_payload_must_be_a_list(monkeypatch):
    assert _run_positions(monkeypatch, POSITIONS.response_fixture[0]) is False


# --- offline-only handling ---------------------------------------------------


def test_offline_only_contracts_are_excluded_from_live_selection():
    for contract in ALL:
        assert contract.endpoint in CONTRACTS
        assert contract.endpoint not in cli._select_contracts(CONTRACTS, "all")
    assert cli._select_contracts(CONTRACTS, "alpaca") == {}


def test_alpaca_is_not_a_canary_provider_choice():
    with pytest.raises(SystemExit):
        cli.main(["canary", "--provider", "alpaca"])


def test_canary_all_never_expects_alpaca(tmp_path, monkeypatch):
    def fetch(contract):
        assert contract.provider != "alpaca"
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
    assert not {n for n in data["contracts"] if n.startswith("alpaca-")}
