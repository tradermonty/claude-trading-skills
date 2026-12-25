"""Credential, path and unchecked-input safety (#496)."""

import copy
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Ensure adapters/ is on sys.path so that the module also runs on its own.
ADAPTERS_DIR = Path(__file__).resolve().parents[1] / "adapters"
if str(ADAPTERS_DIR) not in sys.path:
    sys.path.insert(0, str(ADAPTERS_DIR))

import alpaca_inventory_adapter as inventory
import alpaca_market_data_adapter as market_data
import generate_pre_market_plan as phase2
from broker_short_inventory_adapter import BrokerNotConfiguredError
from intraday_state_store import state_path as intraday_state_path
from ssr_state_tracker import save_state, state_path
from test_evaluation_coverage_parabolic import _dry_run, _fixture_file, _symbol
from test_generate_pre_market_plan import _phase1_json

ADAPTERS = [inventory.AlpacaInventoryAdapter, market_data.AlpacaMarketDataAdapter]


@pytest.mark.parametrize("adapter", ADAPTERS)
def test_trailing_newline_is_stripped(adapter, monkeypatch):
    monkeypatch.setenv("ALPACA_API_KEY", "id\n")
    monkeypatch.setenv("ALPACA_SECRET_KEY", " FAKE \n")
    assert adapter()._headers() == {"APCA-API-KEY-ID": "id", "APCA-API-SECRET-KEY": "FAKE"}


@pytest.mark.parametrize("adapter", ADAPTERS)
@pytest.mark.parametrize("secret", ["FAKE\nVALUE", "FAKE\u3000VALUE", "FAKE VALUE"])
def test_unusable_credential_is_refused_without_printing_it(adapter, secret):
    with pytest.raises(BrokerNotConfiguredError) as error:
        adapter(api_key="id", secret_key=secret)  # pragma: allowlist secret
    assert "FAKE" not in str(error.value)


def test_symbol_cannot_change_the_alpaca_endpoint():
    adapter = inventory.AlpacaInventoryAdapter(api_key="id", secret_key="FAKE")
    with patch.object(inventory.requests, "get") as get:
        get.return_value.status_code = 404
        adapter.get_inventory_status("../account")
        assert get.call_args.args[0].endswith("/v2/assets/..%2Faccount")
        adapter.get_inventory_status("BRK.B")
        assert get.call_args.args[0].endswith("/v2/assets/BRK.B")


@pytest.mark.parametrize("name", ["/../../../escaped", "..\\..\\escaped"])
def test_state_files_stay_in_their_directory(tmp_path, name):
    state_dir = tmp_path / "state"
    saved = save_state(state_dir, name, "2026-04-30", {})
    assert saved.parent == state_dir and saved.is_file()
    assert "\\" not in saved.name
    assert intraday_state_path(state_dir, name, "2026-04-30").parent == state_dir


def test_regular_ticker_keeps_its_state_file_name(tmp_path):
    assert state_path(tmp_path, "BRK.B", "2026-04-30").name == "ssr_state_BRK.B_2026-04-30.json"


@pytest.mark.parametrize("cap", [None, 0, float("nan"), "5B"])
def test_profile_without_market_cap_is_not_evaluated(tmp_path, capsys, cap):
    xyz = _symbol("XYZ")
    xyz["profile"] = {**xyz["profile"], "mktCap": cap}
    rc, _out, _err, report, _md = _dry_run(tmp_path, capsys, _fixture_file(tmp_path, [xyz]))
    assert rc == 0
    (candidate,) = report["candidates"]
    assert candidate["evaluation_unavailable"] == {"profile": "missing_data"}
    assert candidate["market_cap_usd"] is None
    assert report["evaluation_coverage"]["verdict"] == "not_evaluable"


@pytest.mark.parametrize("field", ["open", "high", "low", "close", "volume"])
@pytest.mark.parametrize("value", [None, float("nan"), -1])
def test_unusable_recent_input_is_invalid_data_not_a_rejection(tmp_path, capsys, field, value):
    bad = _symbol("XYZ")
    bad["bars"] = copy.deepcopy(bad["bars"])
    bad["bars"][5][field] = value
    fixture = _fixture_file(tmp_path, [bad, _symbol("CALM")])
    rc, _out, err, report, _md = _dry_run(tmp_path, capsys, fixture)
    assert rc == 1
    assert "ZERO_RESULT_REASON=price_fetch_incomplete" in err
    assert report["evaluation_coverage"]["not_evaluated_reasons"] == {"invalid_data": 1}


def test_old_open_and_volume_gaps_do_not_drop_a_candidate(tmp_path, capsys):
    xyz = _symbol("XYZ")
    assert len(xyz["bars"]) > 21
    xyz["bars"][-1].update(open=0, volume=None)  # oldest bar: input is recent-first
    rc, _out, _err, report, _md = _dry_run(tmp_path, capsys, _fixture_file(tmp_path, [xyz]))
    assert rc == 0
    assert report["candidates_total"] == 1
    assert report["evaluation_coverage"]["verdict"] == "complete"


def test_phase2_blocks_on_unverified_phase1_input(tmp_path):
    source = _phase1_json(tmp_path)
    with open(source, encoding="utf-8") as stream:
        payload = json.load(stream)
    payload["candidates"][0]["evaluation_unavailable"] = {"profile": "rate_limited"}
    with open(source, "w", encoding="utf-8") as stream:
        json.dump(payload, stream)
    args = ["--candidates-json", source, "--broker", "none", "--output-dir", str(tmp_path / "out")]
    assert phase2.main([*args, "--ssr-state-dir", str(tmp_path / "ssr")]) == 0
    (report,) = (tmp_path / "out").glob("*.json")
    (plan,) = json.loads(report.read_text(encoding="utf-8"))["plans"]
    assert "phase1_profile_unverified:rate_limited" in plan["blocking_manual_reasons"]
    assert plan["trade_allowed_without_manual"] is False
