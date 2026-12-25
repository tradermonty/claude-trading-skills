"""Missing or unusable provider values must not read as a bullish measurement (#496)."""

import pytest
from calculators.market_calculator import calculate_market_direction
from calculators.supply_demand_calculator import calculate_supply_demand


def _market(vix_quote, *, close=100.0):
    history = [{"close": close}] * 60
    return calculate_market_direction(
        sp500_quote={"price": 105.0}, sp500_prices=history, vix_quote=vix_quote
    )


@pytest.mark.parametrize(
    "quote", [None, {}, {"price": None}, {"price": 0}, {"price": float("nan")}]
)
def test_unusable_vix_is_reported(quote):
    result = _market(quote)
    assert result["score"] == 90
    assert result["vix_level"] is None
    assert "VIX unavailable" in result["warning"]


def test_measured_vix_has_no_missing_warning():
    assert _market({"price": 20.0})["warning"] is None
    panic = _market({"price": 45.0})
    assert panic["score"] == 0
    assert "BEAR MARKET" in panic["warning"]


def test_bear_market_warning_wins_over_missing_vix():
    result = _market(None, close=150.0)
    assert result["score"] == 0
    assert "BEAR MARKET" in result["warning"]


def _bars(volume):
    return {
        "historical": [{"close": 101.0 if i % 2 else 100.0, "volume": volume} for i in range(60)]
    }


@pytest.mark.parametrize("volume", [0, None, float("nan")])
def test_unusable_volume_is_not_accumulation(volume):
    result = calculate_supply_demand(_bars(volume))
    assert result["error"]
    assert result["score"] == 0
    assert result["accumulation_detected"] is False


def test_measured_volume_still_scores():
    result = calculate_supply_demand(_bars(1000))
    assert result.get("error") is None
    assert result["up_down_ratio"] == 1.0
