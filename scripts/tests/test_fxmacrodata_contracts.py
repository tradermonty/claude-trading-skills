"""FXMacroData calendar contract, consumer field drift and keyless canary (#966)."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest
import requests

from scripts import check_provider_contracts as cli
from scripts.provider_contracts import (
    load_contracts,
    normalize_fxmacrodata,
    validate_contract_file,
    validate_rows,
)
from scripts.tests.test_coingecko_contracts import Response

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = load_contracts(ROOT)["calendar-usd"]
OWNERS = ["fxmacrodata-calendar"]


def _consumer():
    path = ROOT / "skills/fxmacrodata-calendar/scripts/fetch_calendar.py"
    spec = importlib.util.spec_from_file_location("_test_fx_fetch_calendar", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CONSUMER = _consumer()


def _raw():
    return copy.deepcopy(CONTRACT.response_fixture)


def test_contract_is_registered_and_valid():
    assert CONTRACT.provider == "fxmacrodata"
    assert CONTRACT.owners == OWNERS
    assert (CONTRACT.endpoint_path, CONTRACT.query) == ("/v1/calendar/usd", {"limit": "3"})
    assert validate_contract_file(CONTRACT, OWNERS) == []
    assert validate_contract_file(CONTRACT, ["other-skill"])


def test_recorded_raw_response_normalizes_to_exact_fixture():
    assert normalize_fxmacrodata(_raw()) == CONTRACT.fixture
    mutated = copy.deepcopy(CONTRACT)
    mutated.fixture[0]["release"] = "changed"
    assert validate_contract_file(mutated, OWNERS)


def test_recorded_response_is_accepted_by_the_real_consumer(monkeypatch):
    body = json.dumps(_raw()).encode()
    monkeypatch.delenv("FXMACRODATA_API_KEY", raising=False)
    seen = {}

    class Ctx:
        def __init__(self, data):
            self.data = data

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, *a):
            data, self.data = self.data, b""
            return data

    def fake_urlopen(request, timeout):
        seen["headers"] = {k.lower() for k in request.headers}
        return Ctx(body)

    monkeypatch.setattr(CONSUMER, "_urlopen", fake_urlopen)
    result = CONSUMER.fetch_calendar("usd", 3, 3)
    assert [e["release"] for e in result["events"]] == [r["release"] for r in CONTRACT.fixture]
    assert result["warnings"]  # keyless point_in_time_safe=false is a warning, not a failure
    assert "x-api-key" not in seen["headers"]


@pytest.mark.parametrize("field", ["announcement_datetime", "release", "market_tier"])
def test_renamed_event_field_fails_row_contract_consumer_and_normalizer(field):
    rows = copy.deepcopy(CONTRACT.fixture)
    rows[0][field + "_renamed"] = rows[0].pop(field)
    assert not validate_rows(CONTRACT, rows).ok
    raw = _raw()
    raw["data"][0][field + "_renamed"] = raw["data"][0].pop(field)
    with pytest.raises(ValueError):
        normalize_fxmacrodata(raw)
    with pytest.raises(RuntimeError):
        CONSUMER._validate_calendar_payload(raw, "USD", allow_point_in_time_unsafe=True)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("announcement_datetime", "1796792400"),
        ("announcement_datetime", 1796792400.5),
        ("announcement_datetime", True),
        ("announcement_datetime", None),
        ("release", 5),
        ("release", "  "),
        ("release", None),
        ("market_tier", "2"),
        ("market_tier", 2.0),
        ("market_tier", True),
        ("market_tier", 0),
        ("market_tier", 4),
    ],
)
def test_event_field_type_change_fails_contract_and_consumer(field, value):
    rows = copy.deepcopy(CONTRACT.fixture)
    rows[0][field] = value
    raw = _raw()
    raw["data"][0][field] = value
    with pytest.raises(ValueError):
        normalize_fxmacrodata(raw)
    with pytest.raises(RuntimeError):
        CONSUMER._validate_calendar_payload(raw, "USD", allow_point_in_time_unsafe=True)
    if field == "market_tier" and value in (0, 4):
        return  # the range rule lives in the consumer; the row contract checks type only
    assert not validate_rows(CONTRACT, rows).ok


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.pop("currency"),
        lambda p: p.update(currency="EUR"),
        lambda p: p.pop("data_quality"),
        lambda p: p["data_quality"].pop("source_type"),
        lambda p: p["data_quality"].update(source_type=1),
        lambda p: p["data_quality"].update(is_official="true"),
        lambda p: p["data_quality"].update(is_stale=True),
        lambda p: p["data_quality"].pop("point_in_time_safe"),
        lambda p: p.pop("data"),
        lambda p: p.update(data={}),
        lambda p: p.update(data=[]),
    ],
)
def test_top_level_field_drift_is_rejected(mutate):
    raw = _raw()
    mutate(raw)
    with pytest.raises(ValueError):
        normalize_fxmacrodata(raw)


def test_empty_normalized_rows_violate_non_empty_rule():
    assert not validate_rows(CONTRACT, []).ok


def test_canary_is_keyless_bounded_and_ok_on_recorded_shape(monkeypatch):
    monkeypatch.setenv("FXMACRODATA_API_KEY", "SHOULD-NOT-BE-SENT")
    response = Response(json.dumps(_raw()).encode())
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        return response

    monkeypatch.setattr(requests, "get", fake_get)
    result = cli.run_canary(
        {"calendar-usd": CONTRACT}, {"fxmacrodata": cli._build_fxmacrodata_fetch()}
    )["calendar-usd"]
    assert result["ok"] and result["status"] == 200 and result["rows"] == len(CONTRACT.fixture)
    assert len(calls) == 1 and response.closed
    url, kwargs = calls[0]
    assert url == "https://api.fxmacrodata.com/v1/calendar/usd"
    assert kwargs["params"] == {"limit": "3"}
    assert kwargs["allow_redirects"] is False and kwargs["timeout"] <= 30
    assert "headers" not in kwargs or not any(
        "key" in k.lower() for k in (kwargs.get("headers") or {})
    )
    assert "SHOULD-NOT-BE-SENT" not in json.dumps(result)


def test_canary_flags_renamed_field_as_fatal(monkeypatch):
    raw = _raw()
    raw["data"][0]["release_name"] = raw["data"][0].pop("release")
    response = Response(json.dumps(raw).encode())
    monkeypatch.setattr(requests, "get", lambda *a, **k: response)
    result = cli.run_canary(
        {"calendar-usd": CONTRACT}, {"fxmacrodata": cli._build_fxmacrodata_fetch()}
    )["calendar-usd"]
    assert not result["ok"] and response.closed
    assert {a["code"] for a in result["anomalies"]} == {"invalid_fxmacrodata_payload"}


def test_canary_non_200_and_transport_error(monkeypatch):
    monkeypatch.setattr(requests, "get", lambda *a, **k: Response(b"{}", status=429))
    fetch = cli._build_fxmacrodata_fetch()
    assert fetch(CONTRACT).status == 429

    def boom(*a, **k):
        raise requests.exceptions.ConnectionError("https://x?api_key=SECRET")

    monkeypatch.setattr(requests, "get", boom)
    result = fetch(CONTRACT)
    assert result.status == -1
    assert "SECRET" not in repr(result)


def test_canary_refuses_unknown_probe_configuration():
    changed = copy.deepcopy(CONTRACT)
    changed.query = {"limit": "100"}
    result = cli._build_fxmacrodata_fetch()(changed)
    assert result.status == -1
    assert result.extra_anomalies[0].code == "unsupported_probe_configuration"
    assert validate_contract_file(changed, OWNERS)


def test_cli_provider_flag_and_budget(tmp_path, monkeypatch, capsys):
    response = Response(json.dumps(_raw()).encode())
    calls = []
    monkeypatch.setattr(requests, "get", lambda *a, **k: calls.append(1) or response)
    report = tmp_path / "fx.json"
    assert cli.main(["canary", "--provider", "fxmacrodata", "--report", str(report)]) == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["provider"] == "fxmacrodata"
    assert set(data["contracts"]) == {"calendar-usd"}
    assert data["budget"] == {"max": 1, "used": 1}
    assert len(calls) == 1
    assert cli.main(["canary", "--provider", "fxmacrodata", "--max-calls", "0"]) == 1
    assert len(calls) == 1
