"""Tests for broker_short_inventory_adapter + alpaca_inventory_adapter."""

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Ensure adapters/ is on sys.path so `from alpaca_inventory_adapter` works.
ADAPTERS_DIR = Path(__file__).resolve().parents[1] / "adapters"
if str(ADAPTERS_DIR) not in sys.path:
    sys.path.insert(0, str(ADAPTERS_DIR))

from broker_short_inventory_adapter import (
    BrokerNotConfiguredError,
    ManualBrokerAdapter,
)


def _alpaca_response(*, shortable: bool, easy_to_borrow: bool) -> MagicMock:
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {
        "id": "asset-id",
        "class": "us_equity",
        "exchange": "NASDAQ",
        "symbol": "XYZ",
        "tradable": True,
        "shortable": shortable,
        "easy_to_borrow": easy_to_borrow,
    }
    resp.raise_for_status = MagicMock()
    return resp


def _alpaca_404_response() -> MagicMock:
    resp = MagicMock()
    resp.status_code = 404
    resp.json.return_value = {"code": 40410000, "message": "asset not found"}
    # raise_for_status() should NOT be invoked on the 404 path; if the
    # adapter calls it anyway, the test fails with this exception.
    resp.raise_for_status = MagicMock(
        side_effect=AssertionError("raise_for_status should not be called on 404")
    )
    return resp


def _make_alpaca():
    """Avoid importing the module at file scope so the patch below doesn't
    need to be active during collection."""
    from alpaca_inventory_adapter import AlpacaInventoryAdapter

    return AlpacaInventoryAdapter(
        api_key="key",  # pragma: allowlist secret
        secret_key="secret",  # pragma: allowlist secret
        paper=True,
    )


class TestManualAdapter:
    def test_manual_blocks_by_default(self):
        adapter = ManualBrokerAdapter()
        status = adapter.get_inventory_status("XYZ")
        assert status["can_open_new_short"] is False
        assert status["borrow_fee_manual_check_required"] is True
        assert status["manual_locate_required"] is True
        assert status["source"] == "manual"


class TestAlpacaAdapterETB:
    def test_etb_can_open_new_short(self):
        with patch(
            "requests.get", return_value=_alpaca_response(shortable=True, easy_to_borrow=True)
        ):
            adapter = _make_alpaca()
            status = adapter.get_inventory_status("XYZ")
        assert status["can_open_new_short"] is True
        assert status["shortable"] is True
        assert status["easy_to_borrow"] is True
        assert status["borrow_fee_apr"] == 0.0
        assert status["borrow_fee_manual_check_required"] is False
        assert status["manual_locate_required"] is True
        assert status["source"] == "alpaca_v2_assets"


class TestAlpacaAdapterHTB:
    def test_htb_cannot_open(self):
        with patch(
            "requests.get", return_value=_alpaca_response(shortable=True, easy_to_borrow=False)
        ):
            adapter = _make_alpaca()
            status = adapter.get_inventory_status("HTB")
        assert status["can_open_new_short"] is False
        assert status["borrow_fee_apr"] is None
        assert status["borrow_fee_manual_check_required"] is True

    def test_not_shortable_cannot_open(self):
        with patch(
            "requests.get", return_value=_alpaca_response(shortable=False, easy_to_borrow=False)
        ):
            adapter = _make_alpaca()
            status = adapter.get_inventory_status("LOCK")
        assert status["can_open_new_short"] is False
        assert status["shortable"] is False


def _alpaca_raw(body: dict) -> MagicMock:
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = {"symbol": "XYZ", "tradable": True, **body}
    resp.raise_for_status = MagicMock()
    return resp


class TestAlpacaAdapterBorrowFields:
    """#1009: the live response carries borrow_status and the legacy boolean."""

    @pytest.mark.parametrize(
        "body, can_open",
        [
            # Live paper shape on 2026-12-11: both fields, agreeing.
            ({"shortable": True, "borrow_status": "easy_to_borrow", "easy_to_borrow": True}, True),
            # Documented shape only.
            ({"shortable": True, "borrow_status": "easy_to_borrow"}, True),
            ({"shortable": True, "borrow_status": "hard_to_borrow"}, False),
            # Legacy boolean only.
            ({"shortable": True, "easy_to_borrow": True}, True),
            # Disagreeing fields fail closed.
            ({"shortable": True, "borrow_status": "hard_to_borrow", "easy_to_borrow": True}, False),
            (
                {"shortable": True, "borrow_status": "easy_to_borrow", "easy_to_borrow": False},
                False,
            ),
            # Neither field, or an unknown value, fails closed.
            ({"shortable": True}, False),
            ({"shortable": True, "borrow_status": "unknown"}, False),
            ({"shortable": True, "easy_to_borrow": "true"}, False),
        ],
    )
    def test_borrow_status_and_legacy_boolean(self, body, can_open):
        with patch("requests.get", return_value=_alpaca_raw(body)):
            status = _make_alpaca().get_inventory_status("XYZ")
        assert status["can_open_new_short"] is can_open
        assert status["easy_to_borrow"] is can_open

    @pytest.mark.parametrize("value", ["false", "true", 1, None])
    def test_non_boolean_shortable_is_not_shortable(self, value):
        body = {"shortable": value, "borrow_status": "easy_to_borrow", "easy_to_borrow": True}
        with patch("requests.get", return_value=_alpaca_raw(body)):
            status = _make_alpaca().get_inventory_status("XYZ")
        assert status["shortable"] is False
        assert status["can_open_new_short"] is False


class TestAlpacaAdapterErrors:
    def test_missing_credentials_raises(self, monkeypatch):
        from alpaca_inventory_adapter import AlpacaInventoryAdapter

        monkeypatch.delenv("ALPACA_API_KEY", raising=False)
        monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
        with pytest.raises(BrokerNotConfiguredError):
            AlpacaInventoryAdapter()

    def test_http_error_propagates(self):
        bad = MagicMock()
        bad.raise_for_status.side_effect = RuntimeError("HTTP 500")
        with patch("requests.get", return_value=bad):
            adapter = _make_alpaca()
            with pytest.raises(RuntimeError):
                adapter.get_inventory_status("XYZ")


class TestAlpacaAdapter404:
    def test_404_returns_asset_not_found_dict(self):
        with patch("requests.get", return_value=_alpaca_404_response()):
            adapter = _make_alpaca()
            status = adapter.get_inventory_status("XXXXXFAKE")
        # The blocking-reason surface must remain intact: can_open_new_short
        # is False so manual_reasons.py maps to borrow_inventory_unavailable.
        assert status["can_open_new_short"] is False
        assert status["shortable"] is False
        assert status["easy_to_borrow"] is False
        assert status["borrow_fee_apr"] is None
        assert status["borrow_fee_manual_check_required"] is True
        assert status["manual_locate_required"] is True
        assert status["source"] == "alpaca_v2_assets"
        assert status["error"] == "asset_not_found"
        # checked_at must still be present so callers can log freshness.
        assert "checked_at" in status

    def test_non_404_http_error_still_propagates(self):
        # Sanity check: 5xx must NOT be silently swallowed.
        bad = MagicMock()
        bad.status_code = 500
        bad.raise_for_status.side_effect = RuntimeError("HTTP 500")
        with patch("requests.get", return_value=bad):
            adapter = _make_alpaca()
            with pytest.raises(RuntimeError):
                adapter.get_inventory_status("XYZ")


class TestManualLocateAlwaysTrue:
    def test_etb_still_requires_manual_locate(self):
        with patch(
            "requests.get", return_value=_alpaca_response(shortable=True, easy_to_borrow=True)
        ):
            adapter = _make_alpaca()
            status = adapter.get_inventory_status("XYZ")
        # Even on ETB names, the trader must confirm locate at the broker.
        # This is the contractual safety net.
        assert status["manual_locate_required"] is True
