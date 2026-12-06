"""Synthetic Binance fixtures: consumer correctness, never live compatibility."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import requests
from crypto_regime_analyzer import run_analysis
from data_client import DataClient, MissingDependencyError

COHORT = ["BTC", "ETH", "SOL"]
VALID = [
    {"symbol": "BTCUSDT", "lastFundingRate": "0.0001"},
    {"symbol": "ETHUSDT", "lastFundingRate": "0.0002"},
]


def client_with_payload(tmp_path, monkeypatch, payload):
    client = DataClient(str(tmp_path), quiet=False)
    monkeypatch.setattr(client, "_get", lambda *a, **kw: payload)
    return client


@pytest.mark.parametrize(
    "bad", [None, True, False, "bad", "", "nan", "Infinity", "1e400", 10**400, 1.001, -1.001]
)
def test_bad_selected_rate_never_publishes_or_caches_valid_prefix(tmp_path, monkeypatch, bad):
    client = client_with_payload(
        tmp_path, monkeypatch, [*VALID, {"symbol": "SOLUSDT", "lastFundingRate": bad}]
    )
    assert client.fetch_funding(COHORT) == {}
    assert not list(tmp_path.glob("*.json"))


def test_bad_batch_is_unavailable_in_real_analysis(tmp_path, monkeypatch):
    client = client_with_payload(
        tmp_path, monkeypatch, [*VALID, {"symbol": "SOLUSDT", "lastFundingRate": "bad"}]
    )
    analysis = run_analysis(
        {
            "as_of": "2026-12-05T00:00:00Z",
            "series": {"BTC": [100 + i for i in range(400)]},
            "dominance_series": [],
            "funding": client.fetch_funding(COHORT),
        }
    )
    assert analysis["components"]["funding"]["data_available"] is False
    assert "funding" not in analysis["composite"]["effective_weights"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        None,
        "not rows",
        [*VALID, None],
        [*VALID, {}],
        [*VALID, {"symbol": ""}],
        [*VALID, {"symbol": "SOLUSDT"}],
        [*VALID, {"symbol": "BTCUSDT", "lastFundingRate": "0.0003"}],
    ],
)
def test_malformed_batch_and_selected_duplicates_are_not_cached(tmp_path, monkeypatch, payload):
    client = client_with_payload(tmp_path, monkeypatch, payload)
    assert client.fetch_funding(COHORT) == {}
    assert not list(tmp_path.glob("*.json"))


@pytest.mark.parametrize("rates", [("-1", "1"), (0, 0.0002), ("0", -0.0002)])
def test_valid_boundaries_and_numeric_forms_round_trip_cache(tmp_path, monkeypatch, rates):
    payload = [dict(row, lastFundingRate=rate) for row, rate in zip(VALID, rates)]
    # Non-selected delivery contracts can legitimately have empty funding.
    payload += [{"symbol": "BTCUSD_261225", "lastFundingRate": ""}]
    client = client_with_payload(tmp_path, monkeypatch, payload)
    expected = {"BTCUSDT": float(rates[0]), "ETHUSDT": float(rates[1])}
    assert client.fetch_funding(COHORT) == expected  # absent SOLUSDT is permitted
    cached = next(tmp_path.glob("*.json"))
    assert json.loads(cached.read_text()) == expected
    monkeypatch.setattr(client, "_get", lambda *a, **kw: pytest.fail("valid cache must be reused"))
    assert client.fetch_funding(list(reversed(COHORT))) == expected


@pytest.mark.parametrize(
    "cached",
    [
        {"BTCUSDT": True},
        {"BTCUSDT": "0.0001"},
        {"BTCUSDT": float("nan")},
        {"BTCUSDT": 10**400},
        {"BTCUSDT": 1.01},
        {"BTCUSDT": 0.0001, "OTHERUSDT": 0.0002},
        [0.0001],
        "bad",
        {},
    ],
)
def test_invalid_cache_is_refreshed_before_use(tmp_path, monkeypatch, cached):
    client = client_with_payload(tmp_path, monkeypatch, VALID)
    path = Path(client._cache_path(client._funding_cache_key(COHORT)))
    path.write_text(json.dumps(cached))
    assert client.fetch_funding(COHORT) == {"BTCUSDT": 0.0001, "ETHUSDT": 0.0002}
    assert json.loads(path.read_text()) == {"BTCUSDT": 0.0001, "ETHUSDT": 0.0002}


def test_corrupt_cache_recovers_without_publishing_old_bytes(tmp_path, monkeypatch):
    client = client_with_payload(tmp_path, monkeypatch, VALID)
    path = Path(client._cache_path(client._funding_cache_key(COHORT)))
    path.write_text("{broken")
    assert client.fetch_funding(COHORT) == {"BTCUSDT": 0.0001, "ETHUSDT": 0.0002}
    assert json.loads(path.read_text()) == {"BTCUSDT": 0.0001, "ETHUSDT": 0.0002}


def test_bad_refresh_never_returns_or_rewrites_invalid_cache(tmp_path, monkeypatch):
    client = client_with_payload(tmp_path, monkeypatch, [*VALID, {"symbol": "SOLUSDT"}])
    path = Path(client._cache_path(client._funding_cache_key(COHORT)))
    original = '{"BTCUSDT": true}'
    path.write_text(original)
    assert client.fetch_funding(COHORT) == {}
    assert path.read_text() == original


@pytest.mark.parametrize("status", [451, 429, 500])
def test_http_failure_degrades_without_caching(tmp_path, monkeypatch, status):
    client = DataClient(str(tmp_path), quiet=False)
    response = requests.Response()
    response.status_code = status
    monkeypatch.setattr(requests, "get", lambda *a, **kw: response)
    monkeypatch.setattr("data_client.time.sleep", lambda *_: None)
    assert client.fetch_funding(COHORT) == {}
    assert not list(tmp_path.glob("*.json"))


def test_transport_failure_has_fixed_diagnostic_and_no_cache(tmp_path, monkeypatch, capsys):
    client = DataClient(str(tmp_path), quiet=False)

    def fail(*args, **kwargs):
        raise requests.Timeout("UNTRUSTED_RESPONSE_TEXT")

    monkeypatch.setattr(requests, "get", fail)
    assert client.fetch_funding(COHORT) == {}
    assert "UNTRUSTED_RESPONSE_TEXT" not in capsys.readouterr().out
    assert not list(tmp_path.glob("*.json"))


def test_missing_dependency_still_propagates(tmp_path, monkeypatch):
    client = DataClient(str(tmp_path), quiet=True)
    monkeypatch.setattr("data_client.requests", None)
    with pytest.raises(MissingDependencyError):
        client.fetch_funding(COHORT)


def test_cache_write_failure_keeps_validated_optional_data(tmp_path, monkeypatch):
    client = client_with_payload(tmp_path, monkeypatch, VALID)

    def fail(*args):
        raise OSError("unwritable cache")

    monkeypatch.setattr(client, "_store", fail)
    assert client.fetch_funding(COHORT) == {"BTCUSDT": 0.0001, "ETHUSDT": 0.0002}


def test_unlisted_coingecko_symbols_do_not_abort_optional_funding(tmp_path, monkeypatch):
    client = client_with_payload(tmp_path, monkeypatch, VALID)
    assert client.fetch_funding([*COHORT, "UNI-V2", "A.B", "币"]) == {
        "BTCUSDT": 0.0001,
        "ETHUSDT": 0.0002,
    }


def test_isolated_marketplace_copy_contains_funding_boundary(tmp_path):
    root = Path(__file__).resolve().parents[4]
    source = root / "plugins/analysis/skills/crypto-regime-analyzer"
    copied = tmp_path / "crypto-regime-analyzer"
    shutil.copytree(source, copied)
    code = """
import sys
sys.path.insert(0, sys.argv[1])
from data_client import DataClient
from calculators.funding_calculator import calculate_funding_regime
client = DataClient(sys.argv[2], quiet=True)
client._get = lambda *a, **kw: [
    {'symbol': 'BTCUSDT', 'lastFundingRate': '0.0001'},
    {'symbol': 'ETHUSDT', 'lastFundingRate': '0.0002'},
    {'symbol': 'SOLUSDT', 'lastFundingRate': True},
]
funding = client.fetch_funding(['BTC', 'ETH', 'SOL'])
assert funding == {}
assert calculate_funding_regime(funding)['data_available'] is False
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", code, str(copied / "scripts"), str(tmp_path / "cache")],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
