#!/usr/bin/env python3
"""
Tests for PEAD Screener modules.

Covers weekly candle conversion, breakout detection, liquidity scoring,
risk/reward calculation, composite scoring, pattern analysis, report
generation, Mode B validation, FMP client error handling, and edge cases.
"""

import json
import logging
import os
import sys
import tempfile
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pytest
from calculators.breakout_calculator import calculate_breakout
from calculators.liquidity_calculator import calculate_liquidity
from calculators.risk_reward_calculator import calculate_risk_reward
from calculators.weekly_candle_calculator import (
    analyze_weekly_pattern,
    daily_to_weekly,
)
from fmp_client import ApiCallBudgetExceeded, FMPClient
from price_bar_utils import PriceBarGap
from report_generator import generate_json_report, generate_markdown_report
from scorer import COMPONENT_WEIGHTS, calculate_composite_score
from screen_pead import (
    _ZERO_RESULT_REASONS,
    _get_candidates_mode_a,
    _get_candidates_mode_b,
    analyze_stock,
    calculate_price_gap,
    calculate_setup_quality,
    main,
    profile_market_cap,
    validate_input_json,
)


def test_breakout_boundary_scores_and_volume_fail_closed_paths():
    red = {"high": 100.0, "low": 95.0}
    confirmed = [{"volume": 200}, {"volume": 100}, {"volume": 100}]

    assert calculate_breakout(confirmed, {"high": 0}, 103)["score"] == 0.0
    assert calculate_breakout(confirmed, red, 103)["score"] == 100.0
    assert calculate_breakout(confirmed, red, 102)["score"] == 85.0
    assert calculate_breakout([{"volume": 200}], red, 101)["score"] == 70.0
    assert calculate_breakout([{"volume": 200}], red, 100.5)["score"] == 55.0
    no_prior_volume = [{"volume": 200}, {"volume": 0}, {"volume": 0}]
    assert calculate_breakout(no_prior_volume, red, 103)["volume_confirmation"] is False


def test_liquidity_boundary_scores_and_dollar_volume_fallback():
    assert calculate_liquidity([], 100)["score"] == 15.0
    assert calculate_liquidity([{"volume": 1_000_000, "close": 60}], 60)["score"] == 85.0
    assert calculate_liquidity([{"volume": 1_000_000, "close": 30}], 30)["score"] == 70.0

    with pytest.raises(PriceBarGap):
        calculate_liquidity([{"volume": 1_000_000, "close": 0}], 30)

    two_of_three = calculate_liquidity([{"volume": 500_000, "close": 100}], 100)
    assert two_of_three["score"] == 40.0
    assert two_of_three["passes_all"] is False


def test_risk_reward_scores_every_contract_boundary():
    red = {"high": 100.0, "low": 90.0}

    assert calculate_risk_reward(100, red, target_multiplier=3.0)["score"] == 100.0
    assert calculate_risk_reward(100, red, target_multiplier=2.5)["score"] == 85.0
    assert calculate_risk_reward(100, red, target_multiplier=2.0)["score"] == 70.0
    assert calculate_risk_reward(100, red, target_multiplier=1.5)["score"] == 50.0
    assert calculate_risk_reward(100, red, target_multiplier=1.0)["score"] == 25.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_daily_prices(
    n: int,
    start_date: str = "2026-02-01",
    base_price: float = 100.0,
    daily_change: float = 0.0,
    volume: int = 1_500_000,
    green: bool = True,
) -> list[dict]:
    """Generate synthetic daily price data (most-recent-first).

    Args:
        n: Number of trading days
        start_date: Earliest date in the series
        base_price: Starting price
        daily_change: Daily price change (additive)
        volume: Daily volume
        green: If True, close > open for each day
    """
    start = date.fromisoformat(start_date)
    prices = []
    for i in range(n):
        day = start + timedelta(days=i)
        # Skip weekends
        while day.weekday() >= 5:
            day += timedelta(days=1)
        p = base_price + daily_change * i
        o = p if green else p + 0.5
        c = p + 0.5 if green else p
        prices.append(
            {
                "date": day.strftime("%Y-%m-%d"),
                "open": round(o, 2),
                "high": round(max(o, c) + 1.0, 2),
                "low": round(min(o, c) - 1.0, 2),
                "close": round(c, 2),
                "volume": volume,
            }
        )
    # Return most-recent-first
    prices.reverse()
    return prices


def _make_weekly_candle(
    week_start: str,
    year: int,
    week: int,
    open_: float,
    high: float,
    low: float,
    close: float,
    volume: int = 5_000_000,
    partial: bool = False,
) -> dict:
    """Helper to build a weekly candle dict."""
    return {
        "week_start": week_start,
        "year": year,
        "week": week,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
        "is_green": close >= open_,
        "partial_week": partial,
        "trading_days": 3 if partial else 5,
    }


# ===========================================================================
# TestWeeklyCandleCalculator
# ===========================================================================


class TestWeeklyCandleCalculator:
    """Test daily_to_weekly conversion."""

    def test_daily_to_weekly_basic(self):
        """10 trading days -> 2 weekly candles."""
        # Create 10 days spanning 2 ISO weeks
        # Mon 2026-02-02 to Fri 2026-02-13 (week 6 and 7)
        prices = _make_daily_prices(10, start_date="2026-02-02", base_price=100.0)
        weekly = daily_to_weekly(prices)
        assert len(weekly) == 2
        # Most-recent-first
        assert weekly[0]["week"] >= weekly[1]["week"]
        # Each candle should have OHLCV
        for candle in weekly:
            assert "open" in candle
            assert "high" in candle
            assert "low" in candle
            assert "close" in candle
            assert "volume" in candle
            assert "is_green" in candle
            assert "trading_days" in candle

    def test_earnings_week_split(self):
        """Days before earnings_date are excluded from earnings week candle."""
        # Week of 2026-02-02 (Mon) to 2026-02-06 (Fri)
        # Earnings on Wednesday 2026-02-04
        prices = _make_daily_prices(5, start_date="2026-02-02", base_price=100.0)
        weekly = daily_to_weekly(prices, earnings_date="2026-02-04")
        # The earnings week should only have Wed-Fri (3 days)
        # Find the earnings week candle
        earnings_week = None
        for candle in weekly:
            iso = date(2026, 2, 4).isocalendar()
            if candle["year"] == iso[0] and candle["week"] == iso[1]:
                earnings_week = candle
                break
        assert earnings_week is not None
        assert earnings_week["trading_days"] == 3  # Wed, Thu, Fri

    def test_partial_week(self):
        """Current incomplete week is marked partial_week=True."""
        # Create prices where the latest day is a Wednesday (not Friday)
        # 2026-02-18 is a Wednesday
        prices = [
            {
                "date": "2026-02-18",
                "open": 100,
                "high": 102,
                "low": 99,
                "close": 101,
                "volume": 1000000,
            },
            {
                "date": "2026-02-17",
                "open": 99,
                "high": 101,
                "low": 98,
                "close": 100,
                "volume": 1000000,
            },
            {
                "date": "2026-02-16",
                "open": 98,
                "high": 100,
                "low": 97,
                "close": 99,
                "volume": 1000000,
            },
            # Previous week (complete)
            {
                "date": "2026-02-13",
                "open": 97,
                "high": 99,
                "low": 96,
                "close": 98,
                "volume": 1000000,
            },
            {
                "date": "2026-02-12",
                "open": 96,
                "high": 98,
                "low": 95,
                "close": 97,
                "volume": 1000000,
            },
            {
                "date": "2026-02-11",
                "open": 95,
                "high": 97,
                "low": 94,
                "close": 96,
                "volume": 1000000,
            },
            {
                "date": "2026-02-10",
                "open": 94,
                "high": 96,
                "low": 93,
                "close": 95,
                "volume": 1000000,
            },
            {
                "date": "2026-02-09",
                "open": 93,
                "high": 95,
                "low": 92,
                "close": 94,
                "volume": 1000000,
            },
        ]
        weekly = daily_to_weekly(prices)
        # Most recent week should be partial
        assert weekly[0]["partial_week"] is True
        # Previous week should not be partial
        assert weekly[1]["partial_week"] is False

    def test_iso_week_monday_start(self):
        """Verify weeks are grouped by ISO week (Monday start)."""
        # 2026-02-02 is a Monday
        prices = _make_daily_prices(5, start_date="2026-02-02", base_price=100.0)
        weekly = daily_to_weekly(prices)
        # Should produce exactly 1 week (Mon-Fri)
        assert len(weekly) == 1
        # week_start should be a Monday
        ws = date.fromisoformat(weekly[0]["week_start"])
        assert ws.weekday() == 0  # 0 = Monday

    def test_empty_input(self):
        """Empty daily prices returns empty weekly candles."""
        assert daily_to_weekly([]) == []


# ===========================================================================
# TestBreakoutCalculator
# ===========================================================================


class TestBreakoutCalculator:
    def test_breakout_detected(self):
        """Current price above red candle high -> breakout detected."""
        weekly = [
            _make_weekly_candle(
                "2026-02-16", 2026, 8, 100, 105, 99, 104, volume=6_000_000
            ),  # Green, current
            _make_weekly_candle("2026-02-09", 2026, 7, 102, 103, 97, 98, volume=4_000_000),  # Red
            _make_weekly_candle("2026-02-02", 2026, 6, 95, 102, 94, 101, volume=5_000_000),  # Green
        ]
        red_candle = {
            "high": 103,
            "low": 97,
            "open": 102,
            "close": 98,
            "week_start": "2026-02-09",
            "week_index": 1,
        }
        result = calculate_breakout(weekly, red_candle, current_price=104)
        assert result["is_breakout"] is True
        assert result["breakout_pct"] > 0

    def test_no_breakout(self):
        """Current price below red candle high -> no breakout."""
        weekly = [
            _make_weekly_candle("2026-02-16", 2026, 8, 100, 102, 99, 101, volume=4_000_000),
        ]
        red_candle = {
            "high": 103,
            "low": 97,
            "open": 102,
            "close": 98,
            "week_start": "2026-02-09",
            "week_index": 1,
        }
        result = calculate_breakout(weekly, red_candle, current_price=101)
        assert result["is_breakout"] is False
        assert result["score"] == 0.0

    def test_volume_confirmation(self):
        """Breakout with volume above 4-week average -> volume_confirmation=True."""
        weekly = [
            _make_weekly_candle(
                "2026-02-16", 2026, 8, 100, 107, 99, 106, volume=8_000_000
            ),  # High vol breakout
            _make_weekly_candle("2026-02-09", 2026, 7, 102, 103, 97, 98, volume=3_000_000),
            _make_weekly_candle("2026-02-02", 2026, 6, 95, 102, 94, 101, volume=3_000_000),
            _make_weekly_candle("2026-01-26", 2026, 5, 90, 96, 89, 95, volume=3_000_000),
            _make_weekly_candle("2026-01-19", 2026, 4, 88, 91, 87, 90, volume=3_000_000),
        ]
        red_candle = {
            "high": 103,
            "low": 97,
            "open": 102,
            "close": 98,
            "week_start": "2026-02-09",
            "week_index": 1,
        }
        result = calculate_breakout(weekly, red_candle, current_price=106)
        assert result["volume_confirmation"] is True
        assert result["score"] >= 85

    def test_no_red_candle(self):
        """No red candle -> score 0."""
        weekly = [_make_weekly_candle("2026-02-16", 2026, 8, 100, 105, 99, 104)]
        result = calculate_breakout(weekly, None, current_price=104)
        assert result["score"] == 0.0


# ===========================================================================
# TestLiquidityCalculator
# ===========================================================================


class TestLiquidityCalculator:
    def test_passes_all(self):
        """High liquidity stock passes all thresholds."""
        prices = _make_daily_prices(20, base_price=150.0, volume=2_000_000)
        result = calculate_liquidity(prices, current_price=150.0)
        assert result["passes_all"] is True
        assert result["score"] >= 70

    def test_fails_one(self):
        """Moderate price stock fails only ADV20 threshold (price + volume pass)."""
        # Price=$15 passes ($10+), Volume=2M passes (1M+),
        # but ADV20=$15*2M=$30M barely above $25M — use lower volume to fail ADV20
        prices = _make_daily_prices(20, base_price=15.0, volume=500_000)
        calculate_liquidity(prices, current_price=15.0)
        # ADV20 = $15 * 500K = $7.5M < $25M (fail), volume 500K < 1M (fail), price $15 >= $10 (pass)
        # That's 1 of 3 pass -> score 15. Let's use params where exactly 2 pass.
        # Price=$15 (pass), Volume=2M (pass), ADV20=$15*2M=$30M (pass) -> all pass
        # Instead: price=$8 (fail), volume=5M (pass), ADV20=$8*5M=$40M (pass) -> 2 pass
        prices2 = _make_daily_prices(20, base_price=8.0, volume=5_000_000)
        result2 = calculate_liquidity(prices2, current_price=8.0)
        assert result2["passes_all"] is False
        assert result2["score"] == 40  # 2 of 3 pass (volume + ADV20, price fails)

    def test_fails_all(self):
        """Low price, low volume -> fails all."""
        prices = _make_daily_prices(20, base_price=3.0, volume=50_000)
        result = calculate_liquidity(prices, current_price=3.0)
        assert result["passes_all"] is False
        assert result["score"] == 15

    def test_high_adv20(self):
        """Very high dollar volume -> score 100."""
        prices = _make_daily_prices(20, base_price=200.0, volume=5_000_000)
        result = calculate_liquidity(prices, current_price=200.0)
        assert result["passes_all"] is True
        assert result["adv20_dollar"] > 100_000_000
        assert result["score"] == 100


# ===========================================================================
# TestRiskRewardCalculator
# ===========================================================================


class TestRiskRewardCalculator:
    def test_good_rr(self):
        """R:R >= 2.0 -> score 70."""
        red_candle = {"high": 100, "low": 95, "open": 100, "close": 96}
        result = calculate_risk_reward(
            current_price=101, red_candle=red_candle, target_multiplier=2.0
        )
        assert result["risk_reward_ratio"] == 2.0
        assert result["score"] == 70

    def test_poor_rr(self):
        """Small risk distance -> high R:R but very small absolute risk."""
        red_candle = {"high": 100, "low": 99.5, "open": 100, "close": 99.6}
        result = calculate_risk_reward(
            current_price=100.1, red_candle=red_candle, target_multiplier=2.0
        )
        assert result["risk_reward_ratio"] == 2.0
        assert result["score"] == 70

    def test_excellent_rr(self):
        """R:R >= 3.0 -> score 100."""
        red_candle = {"high": 100, "low": 95, "open": 100, "close": 96}
        result = calculate_risk_reward(
            current_price=101, red_candle=red_candle, target_multiplier=3.0
        )
        assert result["risk_reward_ratio"] == 3.0
        assert result["score"] == 100

    def test_no_red_candle(self):
        """No red candle -> default score 25."""
        result = calculate_risk_reward(current_price=100, red_candle=None)
        assert result["score"] == 25

    def test_stop_above_entry(self):
        """Stop >= entry (invalid) -> default score 25."""
        red_candle = {"high": 100, "low": 105, "open": 100, "close": 104}
        result = calculate_risk_reward(current_price=100, red_candle=red_candle)
        assert result["score"] == 25


# ===========================================================================
# TestScorer
# ===========================================================================


class TestScorer:
    def test_all_high_strong_setup(self):
        """All scores 100 -> Strong Setup."""
        result = calculate_composite_score(100, 100, 100, 100)
        assert result["composite_score"] == 100.0
        assert result["rating"] == "Strong Setup"

    def test_all_low_weak(self):
        """All scores 0 -> Weak."""
        result = calculate_composite_score(0, 0, 0, 0)
        assert result["composite_score"] == 0.0
        assert result["rating"] == "Weak"

    def test_weights_sum_to_1(self):
        """Verify component weights sum to 1.0."""
        total = sum(COMPONENT_WEIGHTS.values())
        assert abs(total - 1.0) < 0.001

    def test_mixed_scores_good(self):
        """Mixed scores in the Good range."""
        # 80*0.30 + 75*0.25 + 70*0.25 + 65*0.20 = 24 + 18.75 + 17.5 + 13 = 73.25
        result = calculate_composite_score(80, 75, 70, 65)
        assert 70 <= result["composite_score"] < 85
        assert result["rating"] == "Good Setup"

    def test_component_breakdown_present(self):
        """Result includes component breakdown."""
        result = calculate_composite_score(80, 70, 60, 50)
        assert "component_breakdown" in result
        assert len(result["component_breakdown"]) == 4

    def test_weakest_strongest(self):
        """Weakest and strongest components identified correctly."""
        result = calculate_composite_score(90, 80, 70, 60)
        assert result["weakest_component"] == "Risk/Reward"
        assert result["weakest_score"] == 60
        assert result["strongest_component"] == "Setup Quality"
        assert result["strongest_score"] == 90


# ===========================================================================
# TestWeeklyPattern
# ===========================================================================


class TestWeeklyPattern:
    """Test analyze_weekly_pattern stage classification."""

    def _build_candles_for_stage(self, stage: str) -> tuple:
        """Build weekly candles that produce the given stage."""
        # Earnings on 2026-02-02 (Monday, ISO week 6)
        earnings_date = "2026-02-02"

        if stage == "MONITORING":
            # All green candles after earnings, no red candle
            candles = [
                _make_weekly_candle("2026-02-09", 2026, 7, 105, 110, 104, 109),  # Green
                _make_weekly_candle(
                    "2026-02-02", 2026, 6, 100, 106, 99, 105
                ),  # Green (earnings week)
            ]
        elif stage == "SIGNAL_READY":
            # Red candle exists but no breakout
            candles = [
                _make_weekly_candle(
                    "2026-02-16", 2026, 8, 106, 108, 104, 105
                ),  # Green, below red high
                _make_weekly_candle(
                    "2026-02-09", 2026, 7, 109, 110, 104, 106
                ),  # Red (close < open)
                _make_weekly_candle(
                    "2026-02-02", 2026, 6, 100, 110, 99, 109
                ),  # Green (earnings week)
            ]
        elif stage == "BREAKOUT":
            # Red candle exists and current candle breaks above it
            candles = [
                _make_weekly_candle(
                    "2026-02-16", 2026, 8, 108, 115, 107, 114
                ),  # Green, above red high=110
                _make_weekly_candle("2026-02-09", 2026, 7, 109, 110, 104, 106),  # Red
                _make_weekly_candle(
                    "2026-02-02", 2026, 6, 100, 110, 99, 109
                ),  # Green (earnings week)
            ]
        elif stage == "EXPIRED":
            # More than 5 weeks since earnings
            candles = [
                _make_weekly_candle("2026-03-16", 2026, 12, 105, 108, 104, 107),
                _make_weekly_candle("2026-03-09", 2026, 11, 104, 107, 103, 106),
                _make_weekly_candle("2026-03-02", 2026, 10, 103, 106, 102, 105),
                _make_weekly_candle("2026-02-23", 2026, 9, 102, 105, 101, 104),
                _make_weekly_candle("2026-02-16", 2026, 8, 101, 104, 100, 103),
                _make_weekly_candle("2026-02-09", 2026, 7, 100, 103, 99, 102),
                _make_weekly_candle("2026-02-02", 2026, 6, 95, 101, 94, 100),  # Earnings week
            ]
        else:
            candles = []

        return candles, earnings_date

    def test_monitoring_stage(self):
        candles, earnings_date = self._build_candles_for_stage("MONITORING")
        result = analyze_weekly_pattern(candles, earnings_date)
        assert result["stage"] == "MONITORING"
        assert result["red_candle"] is None

    def test_signal_ready_stage(self):
        candles, earnings_date = self._build_candles_for_stage("SIGNAL_READY")
        result = analyze_weekly_pattern(candles, earnings_date)
        assert result["stage"] == "SIGNAL_READY"
        assert result["red_candle"] is not None
        assert result["is_breakout"] is False

    def test_breakout_stage(self):
        candles, earnings_date = self._build_candles_for_stage("BREAKOUT")
        result = analyze_weekly_pattern(candles, earnings_date)
        assert result["stage"] == "BREAKOUT"
        assert result["is_breakout"] is True
        assert result["breakout_pct"] > 0

    def test_expired_stage(self):
        candles, earnings_date = self._build_candles_for_stage("EXPIRED")
        result = analyze_weekly_pattern(candles, earnings_date, watch_weeks=5)
        assert result["stage"] == "EXPIRED"


# ===========================================================================
# TestReportGenerator
# ===========================================================================


class TestReportGenerator:
    def _make_result(self, symbol="TEST", stage="BREAKOUT", score=82.5):
        return {
            "symbol": symbol,
            "stage": stage,
            "earnings_date": "2026-02-15",
            "earnings_timing": "amc",
            "gap_pct": 6.3,
            "weeks_since_earnings": 2,
            "red_candle": {
                "high": 195.0,
                "low": 188.0,
                "week_start": "2026-02-17",
                "open": 194.0,
                "close": 189.0,
                "week_index": 1,
            },
            "current_price": 197.5,
            "breakout_pct": 1.28,
            "entry_price": 197.5,
            "stop_price": 188.0,
            "target_price": 216.5,
            "risk_pct": 4.81,
            "risk_reward_ratio": 2.0,
            "adv20_dollar": 45_000_000,
            "composite_score": score,
            "rating": "Good Setup" if score >= 70 else "Developing",
            "guidance": "Solid PEAD setup, standard position size",
            "components": {
                "setup_quality": {
                    "label": "Setup Quality",
                    "score": 90,
                    "weight": 0.30,
                    "weighted": 27.0,
                },
                "breakout_strength": {
                    "label": "Breakout Strength",
                    "score": 70,
                    "weight": 0.25,
                    "weighted": 17.5,
                },
                "liquidity": {"label": "Liquidity", "score": 85, "weight": 0.25, "weighted": 21.25},
                "risk_reward": {
                    "label": "Risk/Reward",
                    "score": 70,
                    "weight": 0.20,
                    "weighted": 14.0,
                },
            },
        }

    def test_json_structure(self):
        """JSON report has correct structure."""
        results = [self._make_result("AAPL", "BREAKOUT", 85)]
        metadata = {
            "generated_at": "2026-02-21 10:00:00",
            "lookback_days": 14,
            "watch_weeks": 5,
            "mode": "A",
            "api_stats": {"api_calls_made": 50, "budget_remaining": 150},
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            json_file = os.path.join(tmpdir, "test.json")
            generate_json_report(results, metadata, json_file)
            with open(json_file) as f:
                data = json.load(f)
            assert "metadata" in data
            assert "results" in data
            assert "summary" in data
            assert data["summary"]["breakout"] == 1

    def test_markdown_generation(self):
        """Markdown report generates without errors."""
        results = [
            self._make_result("AAPL", "BREAKOUT", 85),
            self._make_result("MSFT", "SIGNAL_READY", 65),
            self._make_result("GOOG", "MONITORING", 40),
        ]
        metadata = {
            "generated_at": "2026-02-21 10:00:00",
            "lookback_days": 14,
            "watch_weeks": 5,
            "mode": "A",
            "api_stats": {"api_calls_made": 50, "budget_remaining": 150},
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            md_file = os.path.join(tmpdir, "test.md")
            generate_markdown_report(results, metadata, md_file)
            with open(md_file) as f:
                content = f.read()
            assert "PEAD Screener Report" in content
            assert "BREAKOUT" in content
            assert "SIGNAL_READY" in content
            assert "MONITORING" in content
            assert "AAPL" in content
            assert "MSFT" in content
            assert "GOOG" in content

    def test_markdown_shows_timing_unknown_row_for_mode_a(self):
        results = [self._make_result("AAPL", "BREAKOUT", 85)]
        metadata = {
            "generated_at": "2026-02-21 10:00:00",
            "lookback_days": 14,
            "watch_weeks": 5,
            "mode": "A",
            "api_stats": {"api_calls_made": 50, "budget_remaining": 150},
            "timing_unknown_count": 2,
            "timing_candidates_total": 6,
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            md_file = os.path.join(tmpdir, "test.md")
            generate_markdown_report(results, metadata, md_file)
            with open(md_file) as f:
                content = f.read()
            assert "| Timing unknown | 2 of 6 |" in content

    def test_markdown_shows_timing_unknown_as_na_for_mode_b(self):
        results = [self._make_result("AAPL", "BREAKOUT", 85)]
        metadata = {
            "generated_at": "2026-02-21 10:00:00",
            "lookback_days": None,
            "watch_weeks": 5,
            "mode": "B",
            "api_stats": {"api_calls_made": 50, "budget_remaining": 150},
            "timing_unknown_count": None,
            "timing_candidates_total": None,
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            md_file = os.path.join(tmpdir, "test.md")
            generate_markdown_report(results, metadata, md_file)
            with open(md_file) as f:
                content = f.read()
            assert "| Timing unknown | n/a |" in content

    def test_stage_grouping(self):
        """Results are grouped by stage in the report."""
        results = [
            self._make_result("A", "MONITORING", 40),
            self._make_result("B", "BREAKOUT", 85),
            self._make_result("C", "SIGNAL_READY", 65),
        ]
        metadata = {
            "generated_at": "2026-02-21",
            "mode": "A",
            "watch_weeks": 5,
            "lookback_days": 14,
            "api_stats": {},
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            json_file = os.path.join(tmpdir, "test.json")
            generate_json_report(results, metadata, json_file)
            with open(json_file) as f:
                data = json.load(f)
            # First result should be BREAKOUT (highest priority)
            assert data["results"][0]["stage"] == "BREAKOUT"


# ===========================================================================
# TestValidateInputJson (Mode B Failure Cases)
# ===========================================================================


class TestValidateInputJson:
    def test_schema_version_mismatch(self):
        """schema_version '2.0' -> ValueError."""
        data = {
            "schema_version": "2.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-02-15",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "A",
                }
            ],
        }
        try:
            validate_input_json(data)
            raise AssertionError("Should have raised ValueError")
        except ValueError as e:
            assert "Schema version mismatch" in str(e)
            assert "2.0" in str(e)

    def test_missing_required_field(self, caplog):
        """Result missing 'symbol' -> skip + warning log."""
        data = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-02-15",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "A",
                },
                {
                    "earnings_date": "2026-02-16",  # Missing 'symbol'
                    "earnings_timing": "bmo",
                    "gap_pct": 3.0,
                    "grade": "B",
                },
            ],
        }
        with caplog.at_level(logging.WARNING):
            validated = validate_input_json(data)
        assert len(validated) == 1
        assert validated[0]["symbol"] == "AAPL"
        # Check warning was logged
        assert any("missing required fields" in r.message.lower() for r in caplog.records)

    def test_valid_input(self):
        """Proper schema '1.0' with all fields -> passes."""
        data = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-02-15",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "A",
                },
                {
                    "symbol": "MSFT",
                    "earnings_date": "2026-02-16",
                    "earnings_timing": "bmo",
                    "gap_pct": 3.5,
                    "grade": "B",
                },
            ],
        }
        validated = validate_input_json(data)
        assert len(validated) == 2

    def test_all_records_invalid(self):
        """All records missing fields -> ValueError (empty results)."""
        data = {
            "schema_version": "1.0",
            "results": [
                {"earnings_date": "2026-02-15"},  # Missing symbol, timing, gap, grade
                {"gap_pct": 5.0},  # Missing symbol, date, timing, grade
            ],
        }
        try:
            validate_input_json(data)
            raise AssertionError("Should have raised ValueError")
        except ValueError as e:
            assert "All" in str(e) and "records failed" in str(e)

    def test_invalid_timing_skipped(self, caplog):
        """Invalid earnings_timing value -> skip + warning."""
        data = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-02-15",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "A",
                },
                {
                    "symbol": "MSFT",
                    "earnings_date": "2026-02-16",
                    "earnings_timing": "invalid_timing",
                    "gap_pct": 3.0,
                    "grade": "B",
                },
            ],
        }
        with caplog.at_level(logging.WARNING):
            validated = validate_input_json(data)
        assert len(validated) == 1
        assert validated[0]["symbol"] == "AAPL"

    def test_invalid_grade_skipped(self, caplog):
        """Invalid grade value -> skip + warning."""
        data = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-02-15",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "A",
                },
                {
                    "symbol": "MSFT",
                    "earnings_date": "2026-02-16",
                    "earnings_timing": "bmo",
                    "gap_pct": 3.0,
                    "grade": "Z",
                },
            ],
        }
        with caplog.at_level(logging.WARNING):
            validated = validate_input_json(data)
        assert len(validated) == 1

    def test_gap_pct_string_skipped(self, caplog):
        """gap_pct as string -> skip + warning."""
        data = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-02-15",
                    "earnings_timing": "amc",
                    "gap_pct": "not_a_number",
                    "grade": "A",
                },
                {
                    "symbol": "MSFT",
                    "earnings_date": "2026-02-16",
                    "earnings_timing": "bmo",
                    "gap_pct": 3.0,
                    "grade": "B",
                },
            ],
        }
        with caplog.at_level(logging.WARNING):
            validated = validate_input_json(data)
        assert len(validated) == 1
        assert validated[0]["symbol"] == "MSFT"

    def test_empty_symbol_skipped(self, caplog):
        """Empty symbol string -> skip + warning."""
        data = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "",
                    "earnings_date": "2026-02-15",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "A",
                },
                {
                    "symbol": "MSFT",
                    "earnings_date": "2026-02-16",
                    "earnings_timing": "bmo",
                    "gap_pct": 3.0,
                    "grade": "B",
                },
            ],
        }
        with caplog.at_level(logging.WARNING):
            validated = validate_input_json(data)
        assert len(validated) == 1
        assert validated[0]["symbol"] == "MSFT"


# ===========================================================================
# TestCalculatePriceGap (Fix #1: actual price gap in Mode A)
# ===========================================================================


class TestCalculatePriceGap:
    """Test actual price gap calculation from daily OHLCV data."""

    def test_bmo_gap(self):
        """BMO: gap = open[earnings_date] / close[prev_day] - 1"""
        prices = [
            {
                "date": "2026-02-17",
                "open": 110.0,
                "high": 112.0,
                "low": 109.0,
                "close": 111.0,
                "volume": 1000000,
            },
            {
                "date": "2026-02-16",
                "open": 106.0,
                "high": 111.0,
                "low": 105.0,
                "close": 110.0,
                "volume": 3000000,
            },
            {
                "date": "2026-02-13",
                "open": 99.0,
                "high": 101.0,
                "low": 98.0,
                "close": 100.0,
                "volume": 1000000,
            },
        ]
        # BMO on 2026-02-16: gap = 106.0 / 100.0 - 1 = 6.0%
        gap = calculate_price_gap(prices, "2026-02-16", "bmo")
        assert gap == 6.0

    def test_amc_gap(self):
        """AMC: gap = open[next_day] / close[earnings_date] - 1"""
        prices = [
            {
                "date": "2026-02-17",
                "open": 108.0,
                "high": 110.0,
                "low": 107.0,
                "close": 109.0,
                "volume": 2000000,
            },
            {
                "date": "2026-02-16",
                "open": 99.0,
                "high": 101.0,
                "low": 98.0,
                "close": 100.0,
                "volume": 3000000,
            },
            {
                "date": "2026-02-13",
                "open": 98.0,
                "high": 100.0,
                "low": 97.0,
                "close": 99.0,
                "volume": 1000000,
            },
        ]
        # AMC on 2026-02-16: gap = 108.0 / 100.0 - 1 = 8.0%
        gap = calculate_price_gap(prices, "2026-02-16", "amc")
        assert gap == 8.0

    def test_unknown_timing_uses_amc(self):
        """Unknown timing falls back to AMC logic."""
        prices = [
            {
                "date": "2026-02-17",
                "open": 105.0,
                "high": 107.0,
                "low": 104.0,
                "close": 106.0,
                "volume": 1000000,
            },
            {
                "date": "2026-02-16",
                "open": 99.0,
                "high": 101.0,
                "low": 98.0,
                "close": 100.0,
                "volume": 3000000,
            },
        ]
        gap_amc = calculate_price_gap(prices, "2026-02-16", "amc")
        gap_unknown = calculate_price_gap(prices, "2026-02-16", "")
        assert gap_amc == gap_unknown

    def test_missing_earnings_date(self):
        """Earnings date not in data -> 0.0."""
        prices = [
            {"date": "2026-02-17", "open": 100.0, "close": 101.0},
        ]
        gap = calculate_price_gap(prices, "2099-12-31", "bmo")
        assert gap == 0.0

    def test_no_prev_day_bmo(self):
        """BMO with no previous day -> 0.0."""
        prices = [
            {"date": "2026-02-16", "open": 106.0, "close": 107.0},
        ]
        gap = calculate_price_gap(prices, "2026-02-16", "bmo")
        assert gap == 0.0


# ===========================================================================
# TestFMPClient (Error Handling)
# ===========================================================================


class TestFMPClient:
    @patch("fmp_client.requests.Session")
    def test_api_429(self, mock_session_class):
        """Mock 429 -> rate_limit_reached, returns None."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.text = "Rate limit exceeded"
        mock_session.get.return_value = mock_response
        mock_session_class.return_value = mock_session

        client = FMPClient(api_key="test_key", max_api_calls=200)
        client.session = mock_session
        client.max_retries = 0  # Don't retry for test speed

        result = client.get_earnings_calendar("2026-02-01", "2026-02-15")
        assert result is None
        assert client.rate_limit_reached is True

    @patch("fmp_client.requests.Session")
    def test_api_timeout(self, mock_session_class):
        """Mock Timeout -> returns None."""
        import requests as req

        mock_session = MagicMock()
        mock_session.get.side_effect = req.exceptions.Timeout("Connection timed out")
        mock_session_class.return_value = mock_session

        client = FMPClient(api_key="test_key", max_api_calls=200)
        client.session = mock_session

        result = client.get_historical_prices("AAPL", days=90)
        assert result is None

    def test_budget_exceeded(self):
        """Raises ApiCallBudgetExceeded when budget exhausted."""
        client = FMPClient(api_key="test_key", max_api_calls=0)
        try:
            client._rate_limited_get("https://example.com/api/v3/test")
            raise AssertionError("Should have raised ApiCallBudgetExceeded")
        except ApiCallBudgetExceeded as e:
            assert "budget exhausted" in str(e).lower()


class TestFMPHistoricalNormalizer:
    """Cover stable/historical-price-eod/full flat-list normalization (Issue #64)."""

    @staticmethod
    def _mock_response(status_code, json_payload):
        resp = MagicMock()
        resp.status_code = status_code
        resp.json.return_value = json_payload
        resp.text = ""
        return resp

    @staticmethod
    def _make_client(mock_session):
        client = FMPClient(api_key="test_key", max_api_calls=200)
        client.session = mock_session
        client.max_retries = 0
        return client

    @patch("fmp_client.requests.Session")
    def test_eod_flat_list_truncated_to_days(self, mock_session_class):
        """Contract: returned historical is truncated to `days` rows.

        The new EOD endpoint ignores `timeseries` and returns full history.
        The normalizer must truncate so callers receive at most N rows,
        preserving the legacy v3 `timeseries=N` contract.
        """
        mock_session = MagicMock()
        mock_session.get.return_value = self._mock_response(
            200,
            [
                {
                    "symbol": "SPY",
                    "date": f"2026-04-{30 - i:02d}",
                    "open": 500.0,
                    "high": 502.0,
                    "low": 499.0,
                    "close": 500.0 + i,
                    "volume": 1_000_000,
                }
                for i in range(5)
            ],
        )
        mock_session_class.return_value = mock_session
        client = self._make_client(mock_session)

        result = client.get_historical_prices("SPY", days=2)
        assert result is not None
        # API returned 5 rows but we requested days=2; normalizer must truncate
        assert len(result["historical"]) == 2, (
            f"expected truncation to 2 rows, got {len(result['historical'])}"
        )
        # Most recent first preserved
        assert result["historical"][0]["date"] == "2026-04-30"
        assert result["historical"][1]["date"] == "2026-04-29"

    @patch("fmp_client.requests.Session")
    def test_eod_flat_list_normalized(self, mock_session_class):
        """New stable EOD flat list -> v3-compat dict with historical[]."""
        mock_session = MagicMock()
        mock_session.get.return_value = self._mock_response(
            200,
            [
                {
                    "symbol": "SPY",
                    "date": "2026-04-29",
                    "open": 500.0,
                    "high": 502.0,
                    "low": 499.0,
                    "close": 501.0,
                    "volume": 1_000_000,
                },
                {
                    "symbol": "SPY",
                    "date": "2026-04-28",
                    "open": 498.0,
                    "high": 501.0,
                    "low": 497.0,
                    "close": 500.0,
                    "volume": 1_100_000,
                },
            ],
        )
        mock_session_class.return_value = mock_session
        client = self._make_client(mock_session)

        result = client.get_historical_prices("SPY", days=2)
        assert result is not None
        assert result["symbol"] == "SPY"
        assert len(result["historical"]) == 2
        assert result["historical"][0]["date"] == "2026-04-29"
        assert result["historical"][0]["close"] == 501.0
        assert "symbol" not in result["historical"][0], (
            "row-level symbol should be stripped to mirror v3 shape"
        )

    @patch("fmp_client.requests.Session")
    def test_empty_list_falls_back_via_falsy_path(self, mock_session_class):
        """Empty list response is caught by `if not data: continue` before normalizer."""
        mock_session = MagicMock()
        mock_session.get.return_value = self._mock_response(200, [])
        mock_session_class.return_value = mock_session
        client = self._make_client(mock_session)

        result = client.get_historical_prices("SPY", days=2)
        # Both stable and v3 fallback see empty/None -> final result None
        assert result is None

    @patch("fmp_client.requests.Session")
    def test_eod_symbol_mismatch_rejected(self, mock_session_class):
        """List with no matching symbol -> normalizer returns None, fallback exhausted."""
        mock_session = MagicMock()
        mock_session.get.return_value = self._mock_response(
            200,
            [{"symbol": "QQQ", "date": "2026-04-29", "open": 1.0, "close": 1.0}],
        )
        mock_session_class.return_value = mock_session
        client = self._make_client(mock_session)

        result = client.get_historical_prices("SPY", days=2)
        assert result is None

    @patch("fmp_client.requests.Session")
    def test_eod_row_without_symbol_field(self, mock_session_class):
        """Single-symbol endpoint may omit per-row 'symbol' -> treat as requested symbol."""
        mock_session = MagicMock()
        mock_session.get.return_value = self._mock_response(
            200,
            [
                {"date": "2026-04-29", "open": 500.0, "close": 501.0},
                {"date": "2026-04-28", "open": 498.0, "close": 500.0},
            ],
        )
        mock_session_class.return_value = mock_session
        client = self._make_client(mock_session)

        result = client.get_historical_prices("SPY", days=2)
        assert result is not None
        assert result["symbol"] == "SPY"
        assert len(result["historical"]) == 2
        assert result["historical"][0]["close"] == 501.0

    @patch("fmp_client.requests.Session")
    def test_eod_index_symbol_normalized(self, mock_session_class):
        """Dot/dash normalization (BRK.B vs BRK-B style) works."""
        mock_session = MagicMock()
        mock_session.get.return_value = self._mock_response(
            200,
            [{"symbol": "BRK.B", "date": "2026-04-29", "open": 400.0, "close": 401.0}],
        )
        mock_session_class.return_value = mock_session
        client = self._make_client(mock_session)

        result = client.get_historical_prices("BRK-B", days=1)
        assert result is not None
        assert result["historical"][0]["close"] == 401.0

    @patch("fmp_client.requests.Session")
    def test_legacy_v3_dict_passthrough(self, mock_session_class):
        """v3 fallback dict shape passes normalizer untouched."""
        mock_session = MagicMock()
        mock_session.get.return_value = self._mock_response(
            200,
            {"symbol": "SPY", "historical": [{"date": "2026-04-29", "close": 501.0}]},
        )
        mock_session_class.return_value = mock_session
        client = self._make_client(mock_session)

        result = client.get_historical_prices("SPY", days=1)
        assert result is not None
        assert result["historical"][0]["close"] == 501.0

    @patch("fmp_client.requests.Session")
    def test_legacy_historicalStockList_still_works(self, mock_session_class):
        """historicalStockList batch shape still handled by existing branch."""
        mock_session = MagicMock()
        mock_session.get.return_value = self._mock_response(
            200,
            {
                "historicalStockList": [
                    {"symbol": "SPY", "historical": [{"date": "2026-04-29", "close": 501.0}]},
                    {"symbol": "QQQ", "historical": [{"date": "2026-04-29", "close": 400.0}]},
                ]
            },
        )
        mock_session_class.return_value = mock_session
        client = self._make_client(mock_session)

        result = client.get_historical_prices("SPY", days=1)
        assert result is not None
        assert result["symbol"] == "SPY"
        assert result["historical"][0]["close"] == 501.0

    @patch("fmp_client.requests.Session")
    def test_url_uses_eod_endpoint(self, mock_session_class):
        """Regression: stable URL must be /historical-price-eod/full, not /historical-price-full."""
        mock_session = MagicMock()
        mock_session.get.return_value = self._mock_response(
            200,
            [{"symbol": "SPY", "date": "2026-04-29", "close": 1.0}],
        )
        mock_session_class.return_value = mock_session
        client = self._make_client(mock_session)

        client.get_historical_prices("SPY", days=1)
        # First call should hit the new EOD URL with from/to params (not timeseries)
        first_call = mock_session.get.call_args_list[0]
        url = first_call[0][0]
        params = first_call[1]["params"]
        assert "historical-price-eod/full" in url
        assert "historical-price-full" not in url.replace("historical-price-eod/full", "")
        assert params.get("symbol") == "SPY"
        assert "from" in params and "to" in params
        assert "timeseries" not in params, (
            "timeseries must be converted to from/to since stable EOD ignores timeseries"
        )


# ===========================================================================
# TestPartialWeekBoundary
# ===========================================================================


class TestPartialWeekBoundary:
    def test_friday_only_week(self):
        """Single Friday -> valid partial weekly candle."""
        # 2026-02-20 is a Friday
        prices = [
            {
                "date": "2026-02-20",
                "open": 100,
                "high": 102,
                "low": 99,
                "close": 101,
                "volume": 1000000,
            },
        ]
        weekly = daily_to_weekly(prices)
        assert len(weekly) == 1
        # It's the only day in the week, and it's Friday (day 5 in ISO)
        # Since isocalendar day_of_week is 5 (Friday), it should NOT be partial
        assert weekly[0]["trading_days"] == 1
        assert weekly[0]["open"] == 100
        assert weekly[0]["close"] == 101

    def test_monday_earnings_bmo(self):
        """Monday BMO earnings -> earnings week starts Monday (full week)."""
        # 2026-02-16 is a Monday
        prices = _make_daily_prices(5, start_date="2026-02-16", base_price=100.0)
        weekly = daily_to_weekly(prices, earnings_date="2026-02-16")
        # Earnings on Monday BMO -> include Monday and all subsequent days
        assert len(weekly) == 1
        assert weekly[0]["trading_days"] == 5  # Full week Mon-Fri


# ===========================================================================
# TestSetupQuality
# ===========================================================================


class TestSetupQuality:
    """Test calculate_setup_quality scoring."""

    def test_large_gap_breakout(self):
        """10%+ gap with BREAKOUT stage -> high score."""
        pattern = {"stage": "BREAKOUT", "weeks_since_earnings": 2, "red_candle": None}
        score = calculate_setup_quality(10.0, pattern)
        assert score == 100  # 50 (gap) + 50 (breakout)

    def test_small_gap_monitoring(self):
        """3% gap with MONITORING early -> moderate score."""
        pattern = {"stage": "MONITORING", "weeks_since_earnings": 1, "red_candle": None}
        score = calculate_setup_quality(3.0, pattern)
        assert score == 45  # 20 (gap) + 25 (monitoring early)

    def test_expired_stage(self):
        """EXPIRED stage -> only gap points."""
        pattern = {"stage": "EXPIRED", "weeks_since_earnings": 6, "red_candle": None}
        score = calculate_setup_quality(5.0, pattern)
        assert score == 30  # 30 (gap) + 0 (expired)


# ===========================================================================
# TestAnalyzeStock (Integration)
# ===========================================================================


class TestAnalyzeStock:
    """Integration test for analyze_stock."""

    def test_basic_analysis(self):
        """analyze_stock returns expected structure."""
        # Create daily prices spanning 3+ weeks
        prices = _make_daily_prices(30, start_date="2026-01-19", base_price=100.0, daily_change=0.5)
        result = analyze_stock(
            symbol="TEST",
            daily_prices=prices,
            earnings_date="2026-01-19",
            earnings_timing="bmo",
            gap_pct=5.0,
            current_price=115.0,
            watch_weeks=5,
        )
        assert result is not None
        assert result["symbol"] == "TEST"
        assert "stage" in result
        assert "composite_score" in result
        assert "rating" in result
        assert "components" in result

    def test_insufficient_data(self):
        """Very few data points -> returns None."""
        prices = _make_daily_prices(2, start_date="2026-02-18", base_price=100.0)
        result = analyze_stock(
            symbol="TEST",
            daily_prices=prices,
            earnings_date="2026-02-18",
            earnings_timing="bmo",
            gap_pct=5.0,
            current_price=101.0,
        )
        assert result is None


# ===========================================================================
# TestModeACandidates (Issue #328: /stable profile returns marketCap, not mktCap)
# ===========================================================================


class TestProfileMarketCap:
    def test_prefers_stable_key(self):
        assert profile_market_cap({"marketCap": 10, "mktCap": 20}) == 10.0

    def test_falls_back_to_legacy_key(self):
        assert profile_market_cap({"mktCap": 5e9}) == 5e9

    def test_none_stable_uses_legacy(self):
        assert profile_market_cap({"marketCap": None, "mktCap": 5e9}) == 5e9

    def test_missing_or_none_is_zero(self):
        assert profile_market_cap({}) == 0.0
        assert profile_market_cap({"marketCap": None}) == 0.0

    def test_numeric_string_is_parsed(self):
        assert profile_market_cap({"marketCap": "74687168040"}) == 74687168040.0

    def test_garbage_is_zero_not_crash(self):
        assert profile_market_cap({"marketCap": "n/a"}) == 0.0
        assert profile_market_cap({"marketCap": "n/a", "mktCap": 5e9}) == 5e9

    def test_negative_is_preserved(self):
        assert profile_market_cap({"marketCap": -100}) == -100.0

    def test_non_finite_is_zero(self):
        """float("nan")/float("inf") parse cleanly but would bypass the `<` floor."""
        assert profile_market_cap({"marketCap": "nan"}) == 0.0
        assert profile_market_cap({"marketCap": "inf"}) == 0.0
        assert profile_market_cap({"marketCap": float("nan")}) == 0.0
        assert profile_market_cap({"marketCap": float("inf"), "mktCap": 5e9}) == 5e9


class TestModeACandidates:
    """_get_candidates_mode_a must keep candidates whose /stable profile has marketCap."""

    @staticmethod
    def _args(min_market_cap=1_000_000_000, lookback_days=5):
        args = MagicMock()
        args.min_market_cap = min_market_cap
        args.lookback_days = lookback_days
        return args

    @staticmethod
    def _client(profile):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {"AAPL": profile}
        client.get_api_stats.return_value = {"budget_remaining": 100, "rate_limit_reached": False}
        return client

    def test_issue_328_regression_stable_profile_is_kept(self):
        client = self._client(
            {"symbol": "AAPL", "marketCap": 3_500_000_000_000, "exchange": "NASDAQ"}
        )
        result, reason = _get_candidates_mode_a(client, self._args())
        assert reason is None
        assert len(result) == 1
        assert result[0]["symbol"] == "AAPL"
        assert result[0]["market_cap"] == 3_500_000_000_000
        assert result[0]["earnings_timing"] == "amc"
        assert result[0]["gap_pct"] is None

    def test_calendar_budget_exhaustion_is_a_zero_result_reason(self):
        """Per-day calendar chunking (#672) costs lookback+1 calls; a small
        --max-api-calls must not escape as a traceback."""
        client = FMPClient(api_key="test_key", max_api_calls=5)
        client.RATE_LIMIT_DELAY = 0
        resp = MagicMock()
        resp.status_code = 200
        resp.json.return_value = []
        client.session.get = MagicMock(return_value=resp)

        result, reason = _get_candidates_mode_a(client, self._args(lookback_days=14))

        assert result == []
        assert reason == "calendar_budget_exhausted"
        exit_code, _level, message = _ZERO_RESULT_REASONS[reason]
        assert exit_code == 1
        assert "--max-api-calls" in message

    def test_legacy_v3_profile_is_kept(self):
        client = self._client(
            {"symbol": "AAPL", "mktCap": 3_500_000_000_000, "exchangeShortName": "NASDAQ"}
        )
        result, reason = _get_candidates_mode_a(client, self._args())
        assert len(result) == 1
        assert reason is None

    def test_below_min_market_cap_is_dropped(self):
        client = self._client({"symbol": "AAPL", "marketCap": 999_999_999})
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "all_below_market_cap_floor"

    def test_null_market_cap_is_dropped_not_crash(self):
        client = self._client({"symbol": "AAPL", "marketCap": None})
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "profiles_missing_required_field:marketCap"

    def test_non_numeric_market_cap_is_dropped_not_crash(self):
        client = self._client({"symbol": "AAPL", "marketCap": "n/a"})
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "profiles_missing_required_field:marketCap"

    def test_missing_profile_is_dropped(self):
        client = self._client({"symbol": "AAPL", "marketCap": 3e12})
        client.get_company_profiles.return_value = {}
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "no_profiles_returned"

    @staticmethod
    def _client_with_time(time_value, profile=None):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": time_value}
        ]
        client.get_company_profiles.return_value = {
            "AAPL": profile or {"symbol": "AAPL", "marketCap": 3_500_000_000_000}
        }
        client.get_api_stats.return_value = {"budget_remaining": 100, "rate_limit_reached": False}
        return client

    def test_null_time_normalizes_to_unknown_not_empty_string(self):
        """Issue #352: `time: null` (unconfirmed session) must become the
        canonical 'unknown', matching what Mode B's validate_input_json
        requires -- not an empty string."""
        client = self._client_with_time(None)
        result, reason = _get_candidates_mode_a(client, self._args())
        assert reason is None
        assert result[0]["earnings_timing"] == "unknown"

    def test_bmo_time_normalizes_to_bmo(self):
        client = self._client_with_time("bmo")
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result[0]["earnings_timing"] == "bmo"

    def test_amc_time_normalizes_to_amc(self):
        client = self._client_with_time("amc")
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result[0]["earnings_timing"] == "amc"

    def test_missing_time_key_normalizes_to_unknown(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [{"symbol": "AAPL", "date": "2026-09-03"}]
        client.get_company_profiles.return_value = {
            "AAPL": {"symbol": "AAPL", "marketCap": 3_500_000_000_000}
        }
        client.get_api_stats.return_value = {"budget_remaining": 100, "rate_limit_reached": False}
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result[0]["earnings_timing"] == "unknown"


# ===========================================================================
# TestZeroResultReasons (Issue #332: ZERO_RESULT_REASON codes for both modes)
# ===========================================================================


class TestModeAZeroResultReasons:
    """_get_candidates_mode_a reason codes, evaluated in the documented order."""

    @staticmethod
    def _args(min_market_cap=1_000_000_000, lookback_days=5):
        args = MagicMock()
        args.min_market_cap = min_market_cap
        args.lookback_days = lookback_days
        return args

    def test_no_earnings_rows_when_calendar_empty(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = []
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "no_earnings_rows"

    def test_no_earnings_rows_when_no_symbols(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [{"date": "2026-09-03", "time": "amc"}]
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "no_earnings_rows"

    def test_calendar_fetch_failed_when_calendar_is_none(self):
        """A failed fetch (None body) must not look like a quiet day."""
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = None
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "calendar_fetch_failed"
        exit_code, level, _ = _ZERO_RESULT_REASONS[reason]
        assert (exit_code, level) == (1, "ERROR")

    def test_calendar_fetch_failed_when_calendar_is_non_list(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = {"error": "Bad Request"}
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "calendar_fetch_failed"

    def test_malformed_rows_are_ignored_not_crash(self):
        """Non-dict rows are never dereferenced; symbols-empty stays benign."""
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = ["x", None, {"foo": 1}]
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "no_earnings_rows"

    def test_profiles_budget_exhausted_when_budget_remaining_zero(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {}
        client.get_api_stats.return_value = {"budget_remaining": 0, "rate_limit_reached": False}
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "profiles_budget_exhausted"

    def test_profiles_budget_exhausted_when_rate_limit_reached(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {}
        client.get_api_stats.return_value = {"budget_remaining": 5, "rate_limit_reached": True}
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "profiles_budget_exhausted"

    def test_no_profiles_returned_when_budget_remains(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {}
        client.get_api_stats.return_value = {"budget_remaining": 50, "rate_limit_reached": False}
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "no_profiles_returned"

    def test_missing_required_field_market_cap_when_key_absent_from_all_profiles(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {"AAPL": {"exchange": "NASDAQ"}}
        client.get_api_stats.return_value = {"budget_remaining": 50, "rate_limit_reached": False}
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "profiles_missing_required_field:marketCap"

    def test_all_below_market_cap_floor_when_key_present_but_low(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {
            "AAPL": {"marketCap": 1_000, "exchange": "NASDAQ"}
        }
        client.get_api_stats.return_value = {"budget_remaining": 50, "rate_limit_reached": False}
        result, reason = _get_candidates_mode_a(client, self._args(min_market_cap=1_000_000_000))
        assert result == []
        assert reason == "all_below_market_cap_floor"

    def test_missing_required_field_market_cap_when_all_values_null(self):
        """Key present but null/non-numeric for every profile must still be
        classified as missing-field, not as an ordinary below-floor day
        (review round 1)."""
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"},
            {"symbol": "MSFT", "date": "2026-09-03", "time": "amc"},
        ]
        client.get_company_profiles.return_value = {
            "AAPL": {"marketCap": None, "exchange": "NASDAQ"},
            "MSFT": {"marketCap": "n/a", "exchange": "NASDAQ"},
        }
        client.get_api_stats.return_value = {"budget_remaining": 50, "rate_limit_reached": False}
        result, reason = _get_candidates_mode_a(client, self._args())
        assert result == []
        assert reason == "profiles_missing_required_field:marketCap"


class TestModeBZeroResultReasons:
    def test_no_input_candidates_when_grade_filter_excludes_all(self, tmp_path):
        payload = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-09-03",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "D",
                }
            ],
        }
        json_path = tmp_path / "candidates.json"
        json_path.write_text(json.dumps(payload))

        args = MagicMock()
        args.candidates_json = str(json_path)
        args.min_grade = "A"

        result, reason = _get_candidates_mode_b(args)
        assert result == []
        assert reason == "no_input_candidates"

    def test_non_empty_candidates_have_no_reason(self, tmp_path):
        payload = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-09-03",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "A",
                }
            ],
        }
        json_path = tmp_path / "candidates.json"
        json_path.write_text(json.dumps(payload))

        args = MagicMock()
        args.candidates_json = str(json_path)
        args.min_grade = "B"

        result, reason = _get_candidates_mode_b(args)
        assert len(result) == 1
        assert reason is None


class TestFixtureConsumerFieldContracts:
    """D4: pin profile_market_cap and the Mode A marketCap reason against a
    sanitized live /stable/profile fixture row (Issue #332)."""

    FIXTURE_PROFILE = {
        "symbol": "AAPL",
        "price": 319.97,
        "marketCap": 4699513299320,
        "beta": 1.086,
        "lastDividend": 1.06,
        "exchangeFullName": "NASDAQ Global Select",
        "exchange": "NASDAQ",
        "industry": "Consumer Electronics",
        "sector": "Technology",
        "country": "US",
    }

    def test_profile_market_cap_matches_fixture(self):
        assert profile_market_cap(self.FIXTURE_PROFILE) == 4699513299320

    def test_profile_market_cap_legacy_alias(self):
        assert profile_market_cap({"mktCap": 5e9}) == 5e9

    def test_profile_market_cap_empty_profile_is_zero(self):
        assert profile_market_cap({}) == 0.0

    def test_mode_a_reason_when_marketcap_renamed(self):
        renamed = dict(self.FIXTURE_PROFILE)
        renamed["mktCap"] = renamed.pop("marketCap")
        # mktCap alias keeps the candidate (legacy key path), so drop the
        # legacy key entirely to reproduce the #328 field-rename signature.
        del renamed["mktCap"]

        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {"AAPL": renamed}
        client.get_api_stats.return_value = {"budget_remaining": 50, "rate_limit_reached": False}

        args = MagicMock()
        args.min_market_cap = 2_000_000_000
        args.lookback_days = 5

        result, reason = _get_candidates_mode_a(client, args)
        assert result == []
        assert reason == "profiles_missing_required_field:marketCap"


class TestTimingMetadata:
    """Issue #352: metadata carries timing_unknown_count / timing_candidates_total
    / timing_source for Mode A, and None for all three in Mode B."""

    @patch("screen_pead.FMPClient")
    def test_mode_a_reports_timing_unknown_count_and_source(self, mock_client_class, tmp_path):
        client = mock_client_class.return_value
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "bmo"},
            {"symbol": "MSFT", "date": "2026-09-03", "time": "amc"},
            {"symbol": "GOOG", "date": "2026-09-03", "time": None},
        ]
        client.get_company_profiles.return_value = {
            "AAPL": {"marketCap": 3e12, "exchange": "NASDAQ"},
            "MSFT": {"marketCap": 2e12, "exchange": "NASDAQ"},
            "GOOG": {"marketCap": 1.5e12, "exchange": "NASDAQ"},
        }
        prices = [
            {
                "date": "2026-09-03",
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.5,
                "volume": 1_000_000,
            }
        ] * 10
        client.get_historical_prices.return_value = {"historical": prices}
        client.get_api_stats.return_value = {
            "api_calls_made": 4,
            "budget_remaining": 100,
            "rate_limit_reached": False,
        }

        argv = ["screen_pead.py", "--api-key", "test-key", "--output-dir", str(tmp_path)]
        with patch.object(sys, "argv", argv):
            main()

        json_files = list(tmp_path.glob("pead_screener_*.json"))
        assert len(json_files) == 1
        data = json.loads(json_files[0].read_text())
        metadata = data["metadata"]
        assert metadata["timing_candidates_total"] == 3
        assert metadata["timing_unknown_count"] == 1
        assert metadata["timing_source"] == "fmp_stable_includeReportTimes"

    @patch("screen_pead._get_candidates_mode_a")
    @patch("screen_pead.FMPClient")
    def test_mode_a_timing_counts_only_candidates_surviving_budget_trim(
        self, mock_client_class, mock_get_candidates, tmp_path
    ):
        """Regression: timing_candidates_total/timing_unknown_count must be
        counted AFTER the Phase 1.5 budget trim, not before it -- otherwise
        the reported denominator includes candidates that never reach
        Phase 2 analysis at all."""
        mock_get_candidates.return_value = (
            [
                {
                    "symbol": "A",
                    "earnings_date": "2026-09-03",
                    "earnings_timing": "bmo",
                    "gap_pct": None,
                    "market_cap": 5e9,
                },
                {
                    "symbol": "B",
                    "earnings_date": "2026-09-03",
                    "earnings_timing": "unknown",
                    "gap_pct": None,
                    "market_cap": 4e9,
                },
                {
                    "symbol": "C",
                    "earnings_date": "2026-09-03",
                    "earnings_timing": "unknown",
                    "gap_pct": None,
                    "market_cap": 3e9,
                },
                {
                    "symbol": "D",
                    "earnings_date": "2026-09-03",
                    "earnings_timing": "amc",
                    "gap_pct": None,
                    "market_cap": 2e9,
                },
            ],
            None,
        )
        client = mock_client_class.return_value
        prices = [
            {
                "date": "2026-09-03",
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.5,
                "volume": 1_000_000,
            }
        ] * 10
        client.get_historical_prices.return_value = {"historical": prices}
        # budget_remaining (2) is lower than the candidate count (4), so the
        # Phase 1.5 trim branch executes and keeps only the first 2 (A, B).
        client.get_api_stats.return_value = {
            "api_calls_made": 1,
            "budget_remaining": 2,
            "rate_limit_reached": False,
        }

        argv = ["screen_pead.py", "--api-key", "test-key", "--output-dir", str(tmp_path)]
        with patch.object(sys, "argv", argv):
            main()

        json_files = list(tmp_path.glob("pead_screener_*.json"))
        assert len(json_files) == 1
        data = json.loads(json_files[0].read_text())
        metadata = data["metadata"]
        # Trimmed population is [A (bmo), B (unknown)], not the original 4.
        assert metadata["timing_candidates_total"] == 2
        assert metadata["timing_unknown_count"] == 1

    def test_mode_b_leaves_timing_metadata_none(self, tmp_path):
        payload = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-09-03",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "A",
                }
            ],
        }
        json_path = tmp_path / "candidates.json"
        json_path.write_text(json.dumps(payload))

        with patch("screen_pead.FMPClient") as mock_client_class:
            client = mock_client_class.return_value
            prices = [
                {
                    "date": "2026-09-03",
                    "open": 100.0,
                    "high": 101.0,
                    "low": 99.0,
                    "close": 100.5,
                    "volume": 1_000_000,
                }
            ] * 10
            client.get_historical_prices.return_value = {"historical": prices}
            client.get_api_stats.return_value = {
                "api_calls_made": 1,
                "budget_remaining": 100,
                "rate_limit_reached": False,
            }

            argv = [
                "screen_pead.py",
                "--api-key",
                "test-key",
                "--output-dir",
                str(tmp_path),
                "--candidates-json",
                str(json_path),
            ]
            with patch.object(sys, "argv", argv):
                main()

        json_files = list(tmp_path.glob("pead_screener_*.json"))
        assert len(json_files) == 1
        data = json.loads(json_files[0].read_text())
        metadata = data["metadata"]
        assert metadata["timing_candidates_total"] is None
        assert metadata["timing_unknown_count"] is None
        assert metadata["timing_source"] is None


class TestMainZeroResultExitCodes:
    """Drive main() end-to-end with a mocked FMPClient for each exit code."""

    @staticmethod
    def _argv(tmpdir, extra=None):
        argv = ["screen_pead.py", "--api-key", "test-key", "--output-dir", str(tmpdir)]
        return argv + (extra or [])

    @patch("screen_pead.FMPClient")
    def test_mode_a_no_earnings_rows_exits_0(self, mock_client_class, tmp_path, capsys):
        client = mock_client_class.return_value
        client.get_earnings_calendar.return_value = []

        with patch.object(sys, "argv", self._argv(tmp_path)):
            with pytest.raises(SystemExit) as exc_info:
                main()

        assert exc_info.value.code == 0
        err = capsys.readouterr().err
        assert "ZERO_RESULT_REASON=no_earnings_rows" in err

    @patch("screen_pead.FMPClient")
    def test_mode_a_no_profiles_returned_exits_1(self, mock_client_class, tmp_path, capsys):
        client = mock_client_class.return_value
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {}
        client.get_api_stats.return_value = {"budget_remaining": 50, "rate_limit_reached": False}

        with patch.object(sys, "argv", self._argv(tmp_path)):
            with pytest.raises(SystemExit) as exc_info:
                main()

        assert exc_info.value.code == 1
        err = capsys.readouterr().err
        assert "ZERO_RESULT_REASON=no_profiles_returned" in err

    @patch("screen_pead.FMPClient")
    def test_mode_a_profiles_budget_exhausted_exits_1(self, mock_client_class, tmp_path, capsys):
        client = mock_client_class.return_value
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {}
        client.get_api_stats.return_value = {"budget_remaining": 0, "rate_limit_reached": False}

        with patch.object(sys, "argv", self._argv(tmp_path)):
            with pytest.raises(SystemExit) as exc_info:
                main()

        assert exc_info.value.code == 1
        err = capsys.readouterr().err
        assert "ZERO_RESULT_REASON=profiles_budget_exhausted" in err  # pragma: allowlist secret

    @pytest.mark.parametrize("max_calls", [1, 2, 3])
    def test_mode_a_profile_fetch_budget_exception_exits_cleanly(
        self, max_calls, tmp_path, capsys, monkeypatch
    ):
        client = FMPClient(api_key="test-key", max_api_calls=max_calls)
        client.RATE_LIMIT_DELAY = 0
        calendar = MagicMock(status_code=200)
        calendar.json.return_value = [
            {"symbol": symbol, "date": "2026-09-03", "time": "bmo"}
            for symbol in ("AAPL", "MSFT", "GOOG")
        ]
        empty_screener = MagicMock(status_code=200)
        empty_screener.json.return_value = []

        def respond(url, params, timeout):
            if url.endswith("/earnings-calendar"):
                return calendar
            if url.endswith("/company-screener"):
                return empty_screener
            assert url.endswith("/profile")
            response = MagicMock(status_code=200)
            response.json.return_value = [
                {"symbol": params["symbol"], "marketCap": 3e12, "exchange": "NASDAQ"}
            ]
            return response

        get = MagicMock(side_effect=respond)
        monkeypatch.setattr(client.session, "get", get)
        with patch("screen_pead.FMPClient", return_value=client):
            # gh-672: the calendar endpoint now costs one call per day, so a
            # zero-lookback window keeps it at exactly one call; max_calls=1
            # exhausts before /company-screener, and max_calls=2..3 exhaust in
            # the fallback /profile loop after /company-screener returns [].
            with patch.object(
                sys,
                "argv",
                self._argv(tmp_path, ["--lookback-days", "0", "--max-api-calls", str(max_calls)]),
            ):
                with pytest.raises(SystemExit) as exc_info:
                    main()

        assert exc_info.value.code == 1
        captured = capsys.readouterr()
        reason_line = "ZERO_RESULT_REASON=profiles_budget_exhausted"  # pragma: allowlist secret
        assert reason_line in captured.err
        assert (
            "ERROR: API budget was exhausted before company profile fetching completed"
            in captured.err
        )
        assert "Traceback" not in captured.err
        assert get.call_count == max_calls
        assert sum(key.startswith("profile_") for key in client.cache) == max(0, max_calls - 2)
        assert not list(tmp_path.iterdir())

    @patch("screen_pead.FMPClient")
    def test_mode_a_missing_marketcap_field_exits_1(self, mock_client_class, tmp_path, capsys):
        client = mock_client_class.return_value
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {"AAPL": {"exchange": "NASDAQ"}}
        client.get_api_stats.return_value = {"budget_remaining": 50, "rate_limit_reached": False}

        with patch.object(sys, "argv", self._argv(tmp_path)):
            with pytest.raises(SystemExit) as exc_info:
                main()

        assert exc_info.value.code == 1
        err = capsys.readouterr().err
        assert "ZERO_RESULT_REASON=profiles_missing_required_field:marketCap" in err

    @patch("screen_pead.FMPClient")
    def test_mode_a_all_below_market_cap_floor_exits_0(self, mock_client_class, tmp_path, capsys):
        client = mock_client_class.return_value
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-09-03", "time": "amc"}
        ]
        client.get_company_profiles.return_value = {
            "AAPL": {"marketCap": 1_000, "exchange": "NASDAQ"}
        }
        client.get_api_stats.return_value = {"budget_remaining": 50, "rate_limit_reached": False}

        with patch.object(sys, "argv", self._argv(tmp_path, ["--min-market-cap", "1000000000"])):
            with pytest.raises(SystemExit) as exc_info:
                main()

        assert exc_info.value.code == 0
        err = capsys.readouterr().err
        assert "ZERO_RESULT_REASON=all_below_market_cap_floor" in err

    @patch("screen_pead.FMPClient")
    def test_mode_b_no_input_candidates_exits_0(self, mock_client_class, tmp_path, capsys):
        payload = {
            "schema_version": "1.0",
            "results": [
                {
                    "symbol": "AAPL",
                    "earnings_date": "2026-09-03",
                    "earnings_timing": "amc",
                    "gap_pct": 5.0,
                    "grade": "D",
                }
            ],
        }
        json_path = tmp_path / "candidates.json"
        json_path.write_text(json.dumps(payload))

        with patch.object(
            sys,
            "argv",
            self._argv(tmp_path, ["--candidates-json", str(json_path), "--min-grade", "A"]),
        ):
            with pytest.raises(SystemExit) as exc_info:
                main()

        assert exc_info.value.code == 0
        err = capsys.readouterr().err
        assert "ZERO_RESULT_REASON=no_input_candidates" in err


class TestMarketCapUniverseModeA:
    """Issue #970: Mode A fetches market-cap universe in one /stable/company-screener
    call and resolves missing earnings symbols with per-symbol /stable/profile."""

    @staticmethod
    def _args(min_market_cap=500_000_000, lookback_days=0):
        args = MagicMock()
        args.min_market_cap = min_market_cap
        args.lookback_days = lookback_days
        return args

    def test_fmp_client_get_market_cap_universe_queries_screener_and_caches(self, monkeypatch):
        client = FMPClient(api_key="test-key", max_api_calls=10)
        client.RATE_LIMIT_DELAY = 0

        resp = MagicMock(status_code=200)
        resp.json.return_value = [
            {
                "symbol": "AAPL",
                "marketCap": 3_500_000_000_000,
                "sector": "Technology",
                "exchangeShortName": "NASDAQ",
            },
            {
                "symbol": "MSFT",
                "marketCap": 3_100_000_000_000,
                "sector": "Technology",
                "exchangeShortName": "NASDAQ",
            },
        ]
        get = MagicMock(return_value=resp)
        monkeypatch.setattr(client.session, "get", get)

        universe = client.get_market_cap_universe(500_000_000.0)
        assert universe is not None
        assert set(universe) == {"AAPL", "MSFT"}
        assert universe["AAPL"]["marketCap"] == 3_500_000_000_000
        get.assert_called_once_with(
            "https://financialmodelingprep.com/stable/company-screener",
            params={"marketCapMoreThan": 500_000_000, "limit": 10000},
            timeout=30,
        )

        # Second call hits cache without another HTTP request
        cached = client.get_market_cap_universe(500_000_000.0)
        assert cached == universe
        assert get.call_count == 1

    @pytest.mark.parametrize(
        "payload,limit",
        [
            ([], 10000),
            ({"Error Message": "Restricted"}, 10000),
            ("invalid", 10000),
            ([{"marketCap": 1_000_000_000}], 10000),
            (
                [
                    {"symbol": "AAPL", "marketCap": 3e12},
                    {"symbol": "MSFT", "marketCap": 2e12},
                ],
                2,
            ),
        ],
    )
    def test_fmp_client_get_market_cap_universe_returns_none_when_unusable_or_truncated(
        self, payload, limit, monkeypatch
    ):
        client = FMPClient(api_key="test-key", max_api_calls=10)
        client.RATE_LIMIT_DELAY = 0
        resp = MagicMock(status_code=200)
        resp.json.return_value = payload
        monkeypatch.setattr(client.session, "get", MagicMock(return_value=resp))

        assert client.get_market_cap_universe(500_000_000, limit=limit) is None

    def test_mode_a_filters_large_earnings_season_in_one_screener_call(self, monkeypatch):
        """1,100 earnings symbols complete within the default 200-call budget."""
        client = FMPClient(api_key="test-key", max_api_calls=200)
        client.RATE_LIMIT_DELAY = 0

        earnings_rows = [
            {"symbol": f"SYM{i:04d}", "date": "2026-12-06", "time": "amc"} for i in range(1100)
        ]
        screener_rows = [
            {"symbol": row["symbol"], "marketCap": 2_000_000_000} for row in earnings_rows
        ]
        called_urls = []

        def respond(url, params, timeout):
            called_urls.append(url)
            r = MagicMock(status_code=200)
            if url.endswith("/earnings-calendar"):
                r.json.return_value = earnings_rows
            elif url.endswith("/company-screener"):
                r.json.return_value = screener_rows
            else:
                raise AssertionError(f"unexpected endpoint called: {url}")
            return r

        monkeypatch.setattr(client.session, "get", MagicMock(side_effect=respond))

        candidates, reason = _get_candidates_mode_a(client, self._args(lookback_days=0))
        assert reason is None
        assert {c["symbol"] for c in candidates} == {row["symbol"] for row in earnings_rows}
        assert client.api_calls_made == 2
        assert all(not u.endswith("/profile") for u in called_urls)

    def test_mode_a_absent_symbols_are_profile_checked_before_reporting_below_floor(
        self, monkeypatch
    ):
        """A screener omission is not evidence that an earnings symbol is too small."""
        client = FMPClient(api_key="test-key", max_api_calls=50)
        client.RATE_LIMIT_DELAY = 0

        def respond(url, params, timeout):
            r = MagicMock(status_code=200)
            if url.endswith("/earnings-calendar"):
                r.json.return_value = [{"symbol": "TINY", "date": "2026-12-06", "time": "bmo"}]
            elif url.endswith("/company-screener"):
                r.json.return_value = [{"symbol": "AAPL", "marketCap": 3_500_000_000_000}]
            elif url.endswith("/profile"):
                assert params["symbol"] == "TINY"
                r.json.return_value = [{"symbol": "TINY", "marketCap": 100_000_000}]
            else:
                raise AssertionError(f"unexpected endpoint: {url}")
            return r

        monkeypatch.setattr(client.session, "get", MagicMock(side_effect=respond))

        candidates, reason = _get_candidates_mode_a(client, self._args(lookback_days=0))
        assert candidates == []
        assert reason == "all_below_market_cap_floor"

    def test_mode_a_falls_back_to_per_symbol_profiles_on_truncation(self, monkeypatch):
        """When screener response hits limit (possibly truncated), fall back to /profile."""
        client = FMPClient(api_key="test-key", max_api_calls=50)
        client.RATE_LIMIT_DELAY = 0
        trunc_rows = [{"symbol": f"U{i}", "marketCap": 1_000_000_000} for i in range(10000)]

        def respond(url, params, timeout):
            r = MagicMock(status_code=200)
            if url.endswith("/earnings-calendar"):
                r.json.return_value = [{"symbol": "ADRSYM", "date": "2026-12-06", "time": "amc"}]
            elif url.endswith("/company-screener"):
                r.json.return_value = trunc_rows
            elif url.endswith("/profile"):
                r.json.return_value = [{"symbol": "ADRSYM", "marketCap": 900_000_000}]
            else:
                raise AssertionError(f"unexpected endpoint: {url}")
            return r

        monkeypatch.setattr(client.session, "get", MagicMock(side_effect=respond))

        candidates, reason = _get_candidates_mode_a(client, self._args(lookback_days=0))
        assert reason is None
        assert len(candidates) == 1
        assert candidates[0]["symbol"] == "ADRSYM"
        assert client.api_calls_made == 3

    def test_mode_a_screener_budget_exhaustion_maps_to_profiles_budget_exhausted(self, monkeypatch):
        client = FMPClient(api_key="test-key", max_api_calls=1)
        client.RATE_LIMIT_DELAY = 0
        cal = MagicMock(status_code=200)
        cal.json.return_value = [{"symbol": "AAPL", "date": "2026-12-06", "time": "amc"}]
        monkeypatch.setattr(client.session, "get", MagicMock(return_value=cal))

        candidates, reason = _get_candidates_mode_a(client, self._args(lookback_days=0))
        assert candidates == []
        assert reason == "profiles_budget_exhausted"

    def test_partial_universe_fetches_only_missing_earnings_symbols(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-12-06"},
            {"symbol": "MSFT", "date": "2026-12-06"},
        ]
        universe = {"MSFT": {"marketCap": 2e9}, "OTHER": {"marketCap": 3e9}}
        client.get_market_cap_universe.return_value = universe
        client.get_company_profiles.return_value = {"AAPL": {"marketCap": 1e9}}

        candidates, reason = _get_candidates_mode_a(client, self._args())

        assert reason is None
        assert {c["symbol"] for c in candidates} == {"AAPL", "MSFT"}
        client.get_company_profiles.assert_called_once_with(["AAPL"])
        assert "AAPL" not in universe  # Keep the client's cached map unchanged.

    @pytest.mark.parametrize(
        "bad_row",
        [
            {"marketCap": None},
            {"marketCap": None, "mktCap": None},
            {"marketCap": "n/a"},
            {"marketCap": float("nan")},
            {"marketCap": float("inf")},
            {},
        ],
    )
    def test_universe_row_without_usable_cap_is_backfilled(self, bad_row):
        # Both paths must agree: per-symbol profiles alone yield A and B, so a
        # bulk row for B whose cap is unusable must not silently drop B.
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "A", "date": "2026-12-06"},
            {"symbol": "B", "date": "2026-12-06"},
        ]
        client.get_market_cap_universe.return_value = {"A": {"marketCap": 2e9}, "B": bad_row}
        client.get_company_profiles.return_value = {"B": {"marketCap": 2e9}}

        candidates, reason = _get_candidates_mode_a(client, self._args(min_market_cap=1e9))

        assert reason is None
        assert {c["symbol"] for c in candidates} == {"A", "B"}
        client.get_company_profiles.assert_called_once_with(["B"])

    def test_universe_row_below_floor_is_not_refetched(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [{"symbol": "A", "date": "2026-12-06"}]
        client.get_market_cap_universe.return_value = {"A": {"marketCap": 5e8}}

        candidates, reason = _get_candidates_mode_a(client, self._args(min_market_cap=1e9))

        assert candidates == []
        assert reason == "all_below_market_cap_floor"
        client.get_company_profiles.assert_not_called()

    @pytest.mark.parametrize("earning_cap", [None, {}])
    def test_unrelated_cap_cannot_hide_missing_earnings_cap(self, earning_cap):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [{"symbol": "AAPL", "date": "2026-12-06"}]
        client.get_market_cap_universe.return_value = {
            "AAPL": {"marketCap": earning_cap},
            "OTHER": {"marketCap": 3e9},
        }
        # The unusable bulk row is re-fetched per symbol; the re-fetch fails.
        client.get_company_profiles.return_value = {}

        candidates, reason = _get_candidates_mode_a(client, self._args())

        assert candidates == []
        assert reason == "profiles_missing_required_field:marketCap"
        client.get_company_profiles.assert_called_once_with(["AAPL"])

    def test_partial_universe_missing_profile_is_not_below_floor(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [{"symbol": "AAPL", "date": "2026-12-06"}]
        client.get_market_cap_universe.return_value = {"OTHER": {"marketCap": 3e9}}
        client.get_company_profiles.return_value = {}

        candidates, reason = _get_candidates_mode_a(client, self._args())

        assert candidates == []
        assert reason == "profiles_missing_required_field:marketCap"
        client.get_company_profiles.assert_called_once_with(["AAPL"])

    def test_partial_universe_fallback_budget_failure_rejects_partial_selection(self):
        client = MagicMock()
        client.get_api_stats.return_value = {}
        client.get_earnings_calendar.return_value = [
            {"symbol": "AAPL", "date": "2026-12-06"},
            {"symbol": "MSFT", "date": "2026-12-06"},
        ]
        client.get_market_cap_universe.return_value = {"MSFT": {"marketCap": 2e9}}
        client.get_company_profiles.side_effect = ApiCallBudgetExceeded("exhausted")

        candidates, reason = _get_candidates_mode_a(client, self._args())

        assert candidates == []
        assert reason == "profiles_budget_exhausted"
        client.get_company_profiles.assert_called_once_with(["AAPL"])

    @pytest.mark.parametrize("covered_earnings", [False, True])
    def test_partial_universe_rate_limit_rejects_partial_selection(
        self, monkeypatch, covered_earnings
    ):
        client = FMPClient(api_key="test-key", max_api_calls=50)
        client.max_retries = 0
        client.RATE_LIMIT_DELAY = 0
        earnings = [{"symbol": "AAPL", "date": "2026-12-06"}]
        if covered_earnings:
            earnings.append({"symbol": "MSFT", "date": "2026-12-06"})
        monkeypatch.setattr(client, "get_earnings_calendar", lambda *args: earnings)
        monkeypatch.setattr(
            client,
            "get_market_cap_universe",
            lambda *args: {"MSFT": {"marketCap": 2e9}, "OTHER": {"marketCap": 3e9}},
        )
        response = MagicMock(status_code=429)
        response.headers = {}
        monkeypatch.setattr(client.session, "get", MagicMock(return_value=response))

        candidates, reason = _get_candidates_mode_a(client, self._args())

        assert candidates == []
        assert reason == "profiles_budget_exhausted"
        assert client.get_api_stats()["rate_limit_reached"] is True
