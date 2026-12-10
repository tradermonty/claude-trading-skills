"""Issue #993: unavailable volume/revenue must not masquerade as a measurement."""

import copy
import json

import pytest
from calculators.growth_calculator import calculate_annual_growth
from calculators.new_highs_calculator import calculate_newness


def _quote(**overrides):
    return {"price": 110, "yearHigh": 110, "volume": 2_000_000, **overrides}


def _history():
    return {"historical": [{"volume": 9e9}] + [{"volume": 900_000} for _ in range(50)]}


def _annual():
    return [
        {"date": f"{2026 - i}-01-01", "eps": e, "revenue": e * 100}
        for i, e in enumerate((8, 4, 2, 1))
    ]


def test_stable_quote_uses_history_without_including_newest_bar():
    history = _history()
    before = copy.deepcopy(history)
    result = calculate_newness(_quote(), history)
    assert result["score"] == 100
    assert result["breakout_detected"] is True
    assert result["avg_volume"] == 900_000
    assert result["avg_volume_source"] == "history_50_excluding_newest"
    assert result["volume_ratio"] == 2.22
    assert result["error"] is None
    assert history == before


def test_valid_quote_average_does_not_depend_on_history():
    result = calculate_newness(_quote(avgVolume=900_000), {"historical": []})
    assert result["score"] == 100
    assert result["avg_volume_source"] == "quote"


@pytest.mark.parametrize(
    "bad", [None, True, False, "900000", float("nan"), float("inf"), 0, -1, 10**400]
)
def test_invalid_quote_average_recovers_only_from_valid_history(bad):
    result = calculate_newness(_quote(avgVolume=bad), _history())
    assert result["score"] == 100
    assert result["avg_volume_source"] == "history_50_excluding_newest"


def test_exact_volume_threshold_is_not_a_breakout():
    result = calculate_newness(_quote(volume=980_000, avgVolume=700_000))
    assert result["volume_ratio"] == 1.4
    assert result["breakout_detected"] is False


def test_measured_zero_reference_volume_is_included_in_the_mean():
    history = _history()
    history["historical"][1]["volume"] = 0
    result = calculate_newness(_quote(), history)
    assert result["avg_volume"] == 882_000
    assert result["error"] is None


@pytest.mark.parametrize(
    "history", [None, {}, {"historical": []}, {"historical": [{"volume": 900_000}] * 50}]
)
def test_unavailable_reference_is_not_a_measured_nonbreakout(history):
    result = calculate_newness(_quote(), history)
    assert result["score"] == 0
    assert result["error"]
    assert result["unavailable_input"] == "historical_volume"
    assert result["breakout_detected"] is None
    assert result["volume_ratio"] is None


@pytest.mark.parametrize(
    "bad", [None, True, False, "900000", float("nan"), float("inf"), -1, 10**400]
)
def test_bad_consumed_reference_is_not_skipped(bad):
    history = _history()
    history["historical"][25]["volume"] = bad
    history["historical"].extend([{"volume": 900_000}] * 40)
    result = calculate_newness(_quote(), history)
    assert result["error"]
    assert result["breakout_detected"] is None
    assert result["avg_volume"] is None
    json.dumps(result, allow_nan=False)


def test_zero_reference_and_zero_current_volume_have_different_meanings():
    empty = {"historical": [{"volume": 0}] * 90}
    assert calculate_newness(_quote(), empty)["error"]
    q = _quote(avgVolume=900_000)
    q["volume"] = 0
    measured = calculate_newness(q)
    assert measured["error"] is None
    assert measured["breakout_detected"] is False
    assert measured["volume_ratio"] == 0


@pytest.mark.parametrize("bad", [None, True, "2000000", float("nan"), float("inf"), -1])
def test_current_volume_failure_is_identified_separately(bad):
    q = _quote()
    q["volume"] = bad
    result = calculate_newness(q)
    assert result["error"]
    assert result["unavailable_input"] == "current_volume"
    assert result["breakout_detected"] is None
    json.dumps(result, allow_nan=False)


def test_unconsumed_old_reference_does_not_affect_average():
    history = _history()
    history["historical"].append({"volume": None})
    assert calculate_newness(_quote(), history)["score"] == 100


@pytest.mark.parametrize("index", range(4))
@pytest.mark.parametrize("bad", [None, True, False, "100", float("nan"), float("inf"), -1, 10**400])
def test_unknown_revenue_does_not_create_buyback_penalty(index, bad):
    rows = _annual()
    rows[index]["revenue"] = bad
    result = calculate_annual_growth(rows)
    assert result["score"] == 100
    assert result["eps_cagr_3yr"] == 100
    assert result["revenue_cagr_3yr"] is None
    assert result["revenue_values"][3 - index] is None
    assert result["error"]
    assert "unavailable" in result["quality_warning"].lower()
    assert "buyback-driven" not in result["quality_warning"]
    json.dumps(result, allow_nan=False)


def test_all_absent_revenue_stays_unknown():
    rows = _annual()
    for row in rows:
        row.pop("revenue")
    result = calculate_annual_growth(rows)
    assert result["score"] == 100
    assert result["revenue_values"] == [None] * 4
    assert result["revenue_cagr_3yr"] is None
    assert result["error"]


def test_measured_revenue_retains_penalty_and_zero_semantics():
    rows = _annual()
    assert calculate_annual_growth(rows)["score"] == 100
    for row in rows:
        row["revenue"] = 100
    flat = calculate_annual_growth(rows)
    assert flat["score"] == 82 and flat["error"] is None
    rows[0]["revenue"] = 0
    ending_zero = calculate_annual_growth(rows)
    assert ending_zero["revenue_cagr_3yr"] == -100
    assert ending_zero["score"] == 82 and ending_zero["error"] is None
    rows[-1]["revenue"] = 0
    undefined = calculate_annual_growth(rows)
    assert undefined["score"] == 100
    assert undefined["revenue_cagr_3yr"] is None and undefined["error"]


@pytest.mark.parametrize("eps", [0, -1])
def test_nonpositive_eps_remains_a_measured_rejection(eps):
    rows = _annual()
    rows[0]["eps"] = eps
    for row in rows:
        row.pop("revenue")
    result = calculate_annual_growth(rows)
    assert result["score"] == 0
    assert result["error"].startswith("Negative or zero EPS")
