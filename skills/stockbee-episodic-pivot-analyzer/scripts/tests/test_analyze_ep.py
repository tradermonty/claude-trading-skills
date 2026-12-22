import json
import sys
from datetime import date, timedelta
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))

from analyze_ep import (  # noqa: E402
    FMPClient,
    analyze_candidate,
    classify_catalyst,
    events_from_earnings_json,
    events_from_events_json,
    find_event_index,
    load_momentum_enrichment,
    load_prices_json,
    price_stats_from_bars,
    sort_results,
)


def make_bars(symbol_move=True):
    bars = []
    close = 50.0
    for i in range(55):
        day = f"2026-03-{i + 1:02d}" if i < 31 else f"2026-04-{i - 30:02d}"
        bars.append(
            {
                "date": day,
                "open": close - 0.2,
                "high": close + 0.5,
                "low": close - 0.5,
                "close": close,
                "volume": 300000,
            }
        )
        close += 0.05
    # Event bar after a quiet prior run.
    bars.append(
        {
            "date": "2026-04-25",
            "open": 54.0,
            "high": 58.0,
            "low": 53.0,
            "close": 57.6,
            "volume": 3500000,
        }
    )
    return bars


def test_classify_guidance_keyword():
    catalyst, reasons = classify_catalyst(
        {"headline": "Company raises FY guidance after record demand"}
    )
    assert catalyst == "guidance_raise"
    assert reasons


def test_events_from_earnings_json_converts_results():
    data = {
        "schema_version": "1.0",
        "results": [{"symbol": "ABC", "earnings_date": "2026-04-25", "gap_pct": 7.5, "grade": "A"}],
    }
    events = events_from_earnings_json(data)
    assert len(events) == 1
    assert events[0]["symbol"] == "ABC"
    assert events[0]["catalyst_type"] == "earnings"
    assert events[0]["source_grade"] == "A"


def test_price_stats_compute_gap_volume_and_risk():
    bars = make_bars()
    stats = price_stats_from_bars("ABC", bars, "2026-04-25")
    assert stats.day_gain_pct and stats.day_gain_pct > 4
    assert stats.volume_ratio_50 and stats.volume_ratio_50 > 5
    assert stats.close_location_pct and stats.close_location_pct > 80
    assert stats.risk_pct_to_low and stats.risk_pct_to_low < 10


def test_fmp_historical_prices_keep_latest_stable_bars(monkeypatch):
    class FakeResponse:
        status_code = 200

        def json(self):
            return [
                {
                    "date": f"2026-01-{day:02d}",
                    "open": day,
                    "high": day,
                    "low": day,
                    "close": day,
                    "volume": day * 1000,
                }
                for day in range(1, 11)
            ]

    class FakeSession:
        headers = {}

        def get(self, url, params, timeout):  # noqa: ARG002
            return FakeResponse()

    monkeypatch.setenv("FMP_API_KEY", "test-key")
    client = FMPClient(api_key=None, max_api_calls=10)
    client.session = FakeSession()

    bars = client.get_historical_prices("ABC", days=3)

    assert [bar["date"] for bar in bars] == ["2026-01-08", "2026-01-09", "2026-01-10"]


def test_high_quality_ep_is_actionable_day1():
    bars = make_bars()
    event = {
        "symbol": "ABC",
        "event_date": "2026-04-25",
        "headline": "ABC raises guidance after record demand",
        "catalyst_type": "guidance_raise",
        "market_cap": 5_000_000_000,
    }
    result = analyze_candidate(event, {"ABC": bars}, {}, None, max_risk_pct=10.0)
    assert result["state"] == "ACTIONABLE_DAY1"
    assert result["rating"] in {"A", "A-"}
    assert result["ep_type"] == "GUIDANCE_EP"
    assert result["momentum_handoff"] is True


def test_wide_risk_high_score_goes_to_delayed_watch():
    bars = make_bars()
    bars[-1]["low"] = 45.0  # makes EP-day-low risk too wide
    event = {
        "symbol": "WIDE",
        "event_date": "2026-04-25",
        "headline": "WIDE receives FDA approval for breakthrough therapy",
        "catalyst_type": "fda_approval",
        "market_cap": 3_000_000_000,
    }
    result = analyze_candidate(event, {"WIDE": bars}, {}, None, max_risk_pct=10.0)
    assert result["state"] == "DELAYED_EP_WATCH"
    assert result["delayed_ep_watch"] is True
    assert "risk_too_wide_for_day1" in result["state_reasons"]


def test_unconfirmed_catalyst_is_watch_not_actionable():
    bars = make_bars()
    bars[-1]["open"] = 51.0
    bars[-1]["high"] = 52.0
    bars[-1]["low"] = 50.5
    bars[-1]["close"] = 51.2
    bars[-1]["volume"] = 300000
    event = {
        "symbol": "FDA",
        "event_date": "2026-04-25",
        "headline": "FDA approves new treatment",
        "catalyst_type": "fda_approval",
    }
    result = analyze_candidate(event, {"FDA": bars}, {}, None, max_risk_pct=10.0)
    assert result["state"] in {"CATALYST_WATCH", "REJECT"}
    assert result["state"] != "ACTIONABLE_DAY1"


def test_events_json_and_prices_json_roundtrip(tmp_path):
    events_path = tmp_path / "events.json"
    prices_path = tmp_path / "prices.json"
    events_path.write_text(
        json.dumps(
            {
                "events": [
                    {"symbol": "ABC", "event_date": "2026-04-25", "headline": "ABC raises guidance"}
                ]
            }
        ),
        encoding="utf-8",
    )
    prices_path.write_text(json.dumps({"prices": {"ABC": make_bars()}}), encoding="utf-8")
    events = events_from_events_json(json.loads(events_path.read_text()))
    prices = load_prices_json(str(prices_path))
    assert events[0]["catalyst_type"] == "guidance_raise"
    assert "ABC" in prices


def test_sort_results_prioritizes_actionable_over_score():
    rows = [
        {"symbol": "B", "state": "DELAYED_EP_WATCH", "composite_score": 99},
        {"symbol": "A", "state": "ACTIONABLE_DAY1", "composite_score": 80},
    ]
    assert sort_results(rows)[0]["symbol"] == "A"


def _make_amc_bars(pre_bar, reaction_bar=None):
    bars = []
    d = date(2024, 11, 15)
    while len(bars) < 55:
        if d.weekday() < 5 and d < date(2025, 2, 5):
            bars.append(
                {
                    "date": d.isoformat(),
                    "open": 100.0,
                    "high": 101.0,
                    "low": 99.0,
                    "close": 100.0,
                    "volume": 500_000,
                }
            )
        d += timedelta(days=1)
    bars.append({"date": "2025-02-05", **pre_bar})
    if reaction_bar is not None:
        bars.append({"date": "2025-02-06", **reaction_bar})
    return bars


def test_find_event_index_amc_advances_to_next_session_and_returns_none_if_absent():
    bars = [{"date": "2025-02-04"}, {"date": "2025-02-05"}, {"date": "2025-02-06"}]
    for timing in ("amc", "AMC", "after_hours", "after-market-close", "after close"):
        assert find_event_index(bars, "2025-02-05", timing=timing) == 2

    # Weekend gap: Friday AMC -> Monday reaction bar
    weekend_bars = [{"date": "2025-02-06"}, {"date": "2025-02-07"}, {"date": "2025-02-10"}]
    assert find_event_index(weekend_bars, "2025-02-07", timing="amc") == 2

    # No post-release bar yet: must return None rather than pre-earnings bar
    assert find_event_index(bars[:2], "2025-02-05", timing="amc") is None

    # BMO / unspecified / unknown keep exact-date match
    for timing in ("bmo", "BMO", None, "unknown"):
        assert find_event_index(bars, "2025-02-05", timing=timing) == 1


def test_analyze_candidate_amc_uses_next_session_reaction_bar_matching_bmo():
    """Wed AMC release (2025-02-05) must score Thu Day 1 EP bar (2025-02-06), matching Thu BMO (#1239)."""
    bars = _make_amc_bars(
        pre_bar={"open": 101.0, "high": 101.5, "low": 99.5, "close": 99.8, "volume": 450_000},
        reaction_bar={
            "open": 110.0,
            "high": 115.5,
            "low": 109.5,
            "close": 115.0,
            "volume": 5_000_000,
        },
    )
    ev_amc = events_from_earnings_json(
        {
            "results": [
                {
                    "symbol": "ACME",
                    "earnings_date": "2025-02-05",
                    "earnings_timing": "amc",
                    "gap_pct": 10.22,
                    "grade": "A",
                    "composite_score": 88.0,
                    "market_cap": 5_000_000_000,
                }
            ]
        }
    )[0]
    ev_bmo = events_from_earnings_json(
        {
            "results": [
                {
                    "symbol": "ACME",
                    "earnings_date": "2025-02-06",
                    "earnings_timing": "bmo",
                    "gap_pct": 10.22,
                    "grade": "A",
                    "composite_score": 88.0,
                    "market_cap": 5_000_000_000,
                }
            ]
        }
    )[0]

    res_amc = analyze_candidate(ev_amc, {"ACME": bars}, {}, None, max_risk_pct=10.0)
    res_bmo = analyze_candidate(ev_bmo, {"ACME": bars}, {}, None, max_risk_pct=10.0)

    assert res_amc["price_event_date"] == "2025-02-06"
    assert res_amc["state"] == "ACTIONABLE_DAY1"
    assert res_amc["composite_score"] == res_bmo["composite_score"]
    assert res_amc["volume_ratio_50"] == res_bmo["volume_ratio_50"]
    assert res_amc["close_location_pct"] == res_bmo["close_location_pct"]
    assert res_amc["trade_plan_inputs"] == res_bmo["trade_plan_inputs"]


def test_analyze_candidate_amc_detects_day1_fade_on_next_session():
    """Failed gap-and-crap on Thu Day 1 after calm Wed pre-earnings bar must flag fade (#1239)."""
    bars = _make_amc_bars(
        pre_bar={"open": 99.0, "high": 100.5, "low": 98.8, "close": 100.3, "volume": 1_600_000},
        reaction_bar={
            "open": 110.5,
            "high": 111.0,
            "low": 94.0,
            "close": 95.0,
            "volume": 6_000_000,
        },
    )
    ev_amc = events_from_earnings_json(
        {
            "results": [
                {
                    "symbol": "ACME",
                    "earnings_date": "2025-02-05",
                    "earnings_timing": "amc",
                    "gap_pct": 10.22,
                    "grade": "A",
                    "composite_score": 88.0,
                    "market_cap": 5_000_000_000,
                }
            ]
        }
    )[0]

    res = analyze_candidate(ev_amc, {"ACME": bars}, {}, None, max_risk_pct=10.0)

    assert res["price_event_date"] == "2025-02-06"
    assert res["state"] == "DELAYED_EP_WATCH"
    assert "fade_deduction_applied" in res["state_reasons"]
    assert "weak_close_location" in res["state_reasons"]
    assert res["trade_plan_inputs"]["entry_reference"] == 95.0
    assert res["trade_plan_inputs"]["stop_reference"] == 94.0


def test_analyze_candidate_amc_without_next_bar_does_not_substitute_pre_earnings_bar():
    """If no post-release session exists yet for AMC, do not score the pre-earnings bar (#1239)."""
    bars = _make_amc_bars(
        pre_bar={"open": 101.0, "high": 101.5, "low": 99.5, "close": 99.8, "volume": 450_000},
        reaction_bar=None,
    )
    ev_amc = events_from_earnings_json(
        {
            "results": [
                {
                    "symbol": "ACME",
                    "earnings_date": "2025-02-05",
                    "earnings_timing": "amc",
                    "gap_pct": 10.22,
                    "grade": "A",
                }
            ]
        }
    )[0]

    res = analyze_candidate(ev_amc, {"ACME": bars}, {}, None, max_risk_pct=10.0)

    assert res["price_event_date"] is None
    assert res["close"] is None
    assert res["volume"] is None
    assert res["trade_plan_inputs"]["stop_reference"] is None


def test_analyze_candidate_amc_matches_momentum_enrichment_on_reaction_date():
    """AMC candidate should enrich from Day 1 reaction date rather than pre-earnings date (#1239)."""
    bars = _make_amc_bars(
        pre_bar={"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 500_000},
        reaction_bar={
            "open": 110.0,
            "high": 115.0,
            "low": 109.0,
            "close": 114.5,
            "volume": 4_000_000,
        },
    )
    ev_amc = events_from_earnings_json(
        {
            "results": [
                {
                    "symbol": "ACME",
                    "earnings_date": "2025-02-05",
                    "earnings_timing": "amc",
                    "gap_pct": 10.0,
                    "grade": "A",
                }
            ]
        }
    )[0]
    momentum = {
        ("ACME", "2025-02-05"): {
            "close": 99.0,
            "stop_reference": 98.0,
            "trigger_types": ["pre_earnings_noise"],
        },
        ("ACME", "2025-02-06"): {
            "close": 114.8,
            "stop_reference": 109.2,
            "trigger_types": ["ep_day1_burst"],
        },
    }

    res = analyze_candidate(ev_amc, {"ACME": bars}, momentum, None, max_risk_pct=10.0)
    assert res["price_event_date"] == "2025-02-06"
    assert res["close"] == 114.8
    assert res["trade_plan_inputs"]["stop_reference"] == 109.2


def test_amc_loader_requires_exact_observed_reaction_date(tmp_path):
    source = tmp_path / "momentum.json"
    event = {"symbol": "ACME", "event_date": "2025-02-05", "earnings_timing": "amc"}
    pre = {"open": 100, "high": 101, "low": 98, "close": 99, "volume": 500000}
    reaction = {"open": 110, "high": 116, "low": 109, "close": 115, "volume": 4000000}
    for date_value in ("2025-02-05", "2025-02-07", None):
        row = {"symbol": "ACME", "setup_date": date_value, "close": 99, "stop_reference": 98}
        source.write_text(json.dumps({"results": [row]}), encoding="utf-8")
        enrichment = load_momentum_enrichment(str(source))
        for bar in (None, reaction):
            bars = _make_amc_bars(pre, bar)
            result = analyze_candidate(event, {"ACME": bars}, enrichment, None, max_risk_pct=10)
            assert result["price_event_date"] == ("2025-02-06" if bar else None)
            assert result["close"] == (115 if bar else None)
            assert result["trade_plan_inputs"]["stop_reference"] == (109 if bar else None)
    assert find_event_index(bars, None, timing="amc") is None
