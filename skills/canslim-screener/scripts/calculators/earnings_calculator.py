#!/usr/bin/env python3
"""
C Component - Current Quarterly Earnings Calculator

Calculates CANSLIM 'C' component score based on quarterly EPS and revenue growth.

O'Neil's Rule: "Look for companies whose current quarterly earnings per share
are up at least 18-20% compared to the same quarter the prior year."

Scoring:
- 100 points: EPS +50%+ YoY AND Revenue +25%+ YoY (explosive growth)
- 80 points: EPS +30-49% AND Revenue +15%+ (strong growth)
- 60 points: EPS +18-29% AND Revenue +10%+ (meets CANSLIM minimum)
- 40 points: EPS +10-17% (below threshold)
- 0 points: EPS <10% or negative
"""

import math
from datetime import date
from typing import Optional

_YEAR_AGO_MIN_DAYS = 350
_YEAR_AGO_MAX_DAYS = 380
_QUARTER_MIN_DAYS = 80
_QUARTER_MAX_DAYS = 100


def _extract_eps(statement: dict) -> Optional[float]:
    """Extract quarterly EPS as a finite number without dropping valid 0.0 values."""
    for field in ("eps", "epsdiluted", "netIncomePerShare"):
        value = statement.get(field)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            return value
    return None


def _parse_statement_date(statement) -> Optional[date]:
    """Parse a statement's ISO date prefix (YYYY-MM-DD), or None when unusable."""
    if not isinstance(statement, dict):
        return None
    value = statement.get("date")
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _validate_quarter_sequence(income_statements: list[dict]) -> Optional[str]:
    """Reject duplicated quarters or an elapsed time that disagrees with the row distance.

    Consecutive dated rows at indices ``i`` and ``j`` span ``j - i`` quarters, so the
    elapsed days must be within the per-quarter bounds multiplied by that distance.
    An undated row therefore cannot hide a missing or duplicated quarter.
    """
    seen = set()
    dated = []
    for index, row in enumerate(income_statements):
        when = _parse_statement_date(row)
        if when is None:
            continue
        if when in seen:
            return f"Duplicate quarterly period {when.isoformat()}"
        seen.add(when)
        dated.append((index, when))
    for (first_index, first), (second_index, second) in zip(dated, dated[1:]):
        distance = second_index - first_index
        gap = (first - second).days
        if gap <= 0:
            return "Quarterly statements are not in most-recent-first order"
        if not (_QUARTER_MIN_DAYS * distance <= gap <= _QUARTER_MAX_DAYS * distance):
            return (
                f"Quarterly statements are not consecutive quarters "
                f"({second.isoformat()} to {first.isoformat()} across {distance} rows)"
            )
    return None


def _select_year_ago_row(income_statements: list[dict]) -> tuple[Optional[dict], Optional[str]]:
    """Pick the same fiscal quarter one year before the latest row, by date.

    Allows a 52/53-week calendar tolerance around 12 months. Returns ``(row, None)``
    or ``(None, error)`` when the latest date is missing, the dated rows are
    duplicated or not consecutive quarters, or no year-ago row exists.
    """
    latest_date = _parse_statement_date(income_statements[0])
    if latest_date is None:
        return None, "Latest quarterly statement date missing or invalid"
    sequence_error = _validate_quarter_sequence(income_statements)
    if sequence_error:
        return None, sequence_error
    candidates = []
    for row in income_statements[1:]:
        when = _parse_statement_date(row)
        if when is None:
            continue
        delta = (latest_date - when).days
        if _YEAR_AGO_MIN_DAYS <= delta <= _YEAR_AGO_MAX_DAYS:
            candidates.append(row)
    if not candidates:
        return None, "Year-ago quarter not found within 12 months"
    if len(candidates) > 1:
        return None, "Ambiguous year-ago quarter: multiple candidates within 12 months"
    return candidates[0], None


def _unavailable(error: str) -> dict:
    return {
        "score": 0,
        "error": error,
        "latest_qtr_eps_growth": None,
        "latest_qtr_revenue_growth": None,
        "latest_eps": None,
        "year_ago_eps": None,
        "latest_revenue": None,
        "year_ago_revenue": None,
        "interpretation": "Data unavailable",
    }


def calculate_quarterly_growth(income_statements: list[dict]) -> dict:
    """
    Calculate quarterly EPS and revenue growth (year-over-year)

    Args:
        income_statements: List of quarterly income statements from FMP API
                          (most recent quarter first, needs at least 5 quarters)

    Returns:
        Dict with:
            - score: 0-100 points
            - latest_qtr_eps_growth: YoY EPS growth percentage
            - latest_qtr_revenue_growth: YoY revenue growth percentage
            - latest_eps: Most recent quarterly EPS
            - year_ago_eps: EPS from same quarter last year
            - latest_revenue: Most recent quarterly revenue
            - year_ago_revenue: Revenue from same quarter last year
            - interpretation: Human-readable interpretation
            - error: Error message if calculation failed

    Example:
        >>> income_stmts = client.get_income_statement("NVDA", period="quarter", limit=8)
        >>> result = calculate_quarterly_growth(income_stmts)
        >>> print(f"C Score: {result['score']}, EPS Growth: {result['latest_qtr_eps_growth']:.1f}%")
    """
    # Validate input
    if not income_statements or len(income_statements) < 5:
        return _unavailable(
            "Insufficient quarterly data (need at least 5 quarters for YoY comparison)"
        )

    # Select the most recent quarter and the same fiscal quarter one year earlier
    # by date; a positional index picks the wrong quarter when a period is missing.
    latest = income_statements[0]
    year_ago, selection_error = _select_year_ago_row(income_statements)
    if year_ago is None:
        return _unavailable(selection_error)

    # Extract EPS (try multiple field names for compatibility, preserving 0.0)
    latest_eps = _extract_eps(latest)
    year_ago_eps = _extract_eps(year_ago)

    # Extract revenue
    latest_revenue = latest.get("revenue")
    year_ago_revenue = year_ago.get("revenue")

    # Validate extracted data
    if latest_eps is None or year_ago_eps is None:
        return {
            "score": 0,
            "error": "EPS data missing or invalid",
            "latest_qtr_eps_growth": None,
            "latest_qtr_revenue_growth": None,
            "latest_eps": latest_eps,
            "year_ago_eps": year_ago_eps,
            "latest_revenue": latest_revenue,
            "year_ago_revenue": year_ago_revenue,
            "interpretation": "EPS data unavailable",
        }

    if latest_revenue is None or year_ago_revenue is None or year_ago_revenue == 0:
        return {
            "score": 0,
            "error": "Revenue data missing or invalid",
            "latest_qtr_eps_growth": None,
            "latest_qtr_revenue_growth": None,
            "latest_eps": latest_eps,
            "year_ago_eps": year_ago_eps,
            "latest_revenue": latest_revenue,
            "year_ago_revenue": year_ago_revenue,
            "interpretation": "Revenue data unavailable",
        }

    revenue_growth = ((latest_revenue - year_ago_revenue) / year_ago_revenue) * 100

    # Calculate year-over-year growth.
    # Use abs() denominator only for genuine turnarounds (non-positive -> positive).
    # Narrowing a loss while still unprofitable (year_ago_eps < 0 and latest_eps <= 0)
    # or dropping from breakeven into a loss must not score as positive EPS growth.
    eps_growth: Optional[float]
    if year_ago_eps == 0:
        if latest_eps > 0:
            # Turnaround situation (breakeven to positive)
            eps_growth = 999.9  # Cap at very high growth
        elif latest_eps == 0:
            eps_growth = 0.0
        else:
            eps_growth = None
    elif year_ago_eps < 0 and latest_eps <= 0:
        eps_growth = None
    else:
        eps_growth = ((latest_eps - year_ago_eps) / abs(year_ago_eps)) * 100

    if eps_growth is None:
        score = 0
        interpretation = (
            f"Weak - Non-positive quarterly EPS "
            f"(EPS {latest_eps:+.2f} vs {year_ago_eps:+.2f} year-ago, "
            f"Revenue {revenue_growth:+.1f}%)"
        )
        quality_warning = None
    else:
        # Calculate score
        score = score_current_earnings(eps_growth, revenue_growth)

        # Generate interpretation
        interpretation = interpret_earnings_score(score, eps_growth, revenue_growth)

        # Quality check: flag if revenue growth significantly lags EPS growth.
        # Skip when year_ago_eps == 0 because eps_growth is a sentinel cap (999.9),
        # not a measured percentage growth rate.
        quality_warning = None
        if year_ago_eps != 0 and revenue_growth < (eps_growth * 0.5) and eps_growth > 20:
            quality_warning = (
                "Revenue growth significantly lags EPS growth - "
                "investigate earnings quality (potential buyback-driven)"
            )

    return {
        "score": score,
        "latest_qtr_eps_growth": round(eps_growth, 1) if eps_growth is not None else None,
        "latest_qtr_revenue_growth": round(revenue_growth, 1),
        "latest_eps": latest_eps,
        "year_ago_eps": year_ago_eps,
        "latest_revenue": latest_revenue,
        "year_ago_revenue": year_ago_revenue,
        "latest_qtr_date": latest.get("date"),
        "year_ago_qtr_date": year_ago.get("date"),
        "interpretation": interpretation,
        "quality_warning": quality_warning,
        "error": None,
    }


def score_current_earnings(eps_growth: float, revenue_growth: float) -> int:
    """
    Score C component based on quarterly EPS and revenue growth

    Args:
        eps_growth: Year-over-year EPS growth percentage
        revenue_growth: Year-over-year revenue growth percentage

    Returns:
        Score (0-100)

    Scoring Logic (from scoring_system.md):
    - 100: EPS >=50% AND Revenue >=25%  (explosive)
    - 80:  EPS 30-49% AND Revenue >=15% (strong)
    - 60:  EPS 18-29% AND Revenue >=10% (meets CANSLIM minimum)
    - 40:  EPS 10-17%                   (below threshold)
    - 0:   EPS <10%                     (weak/negative)
    """
    # Exceptional growth
    if eps_growth >= 50 and revenue_growth >= 25:
        return 100

    # Strong growth
    if eps_growth >= 30 and revenue_growth >= 15:
        return 80

    # Meets CANSLIM minimum (18%+ EPS growth)
    if eps_growth >= 18 and revenue_growth >= 10:
        return 60

    # Below threshold but positive
    if eps_growth >= 10:
        return 40

    # Weak or negative growth
    return 0


def interpret_earnings_score(score: int, eps_growth: float, revenue_growth: float) -> str:
    """
    Generate human-readable interpretation of C component score

    Args:
        score: Component score (0-100)
        eps_growth: YoY EPS growth percentage
        revenue_growth: YoY revenue growth percentage

    Returns:
        Interpretation string
    """
    if score >= 90:
        return (
            f"Exceptional - Explosive earnings acceleration "
            f"(EPS +{eps_growth:.1f}%, Revenue +{revenue_growth:.1f}%)"
        )

    elif score >= 70:
        return (
            f"Strong - Well above CANSLIM threshold "
            f"(EPS +{eps_growth:.1f}%, Revenue +{revenue_growth:.1f}%)"
        )

    elif score >= 50:
        return (
            f"Acceptable - Meets CANSLIM minimum 18% threshold "
            f"(EPS +{eps_growth:.1f}%, Revenue +{revenue_growth:.1f}%)"
        )

    elif score >= 30:
        return (
            f"Below threshold - Insufficient growth "
            f"(EPS +{eps_growth:.1f}%, Revenue +{revenue_growth:.1f}%)"
        )

    else:
        return (
            f"Weak - Does not meet CANSLIM criteria "
            f"(EPS {eps_growth:+.1f}%, Revenue {revenue_growth:+.1f}%)"
        )


def _acceleration_unknown(interpretation: str) -> dict:
    return {
        "trend": "unknown",
        "recent_growth": None,
        "prior_growth": None,
        "interpretation": interpretation,
    }


def detect_earnings_acceleration(income_statements: list[dict]) -> dict:
    """
    Detect if earnings are accelerating or decelerating (trend analysis)

    Year-ago quarters are selected by date (same fiscal quarter, 52/53-week
    tolerance), not by list position.

    Args:
        income_statements: List of quarterly income statements (recent first)

    Returns:
        Dict with:
            - trend: "accelerating", "stable", or "decelerating"
            - recent_growth: Most recent quarter YoY growth
            - prior_growth: Prior quarter YoY growth
            - interpretation: Trend description

    Note:
        Earnings acceleration (recent > prior) is bullish signal per O'Neil.
        Deceleration is early warning of potential weakness.
    """
    if len(income_statements) < 6:
        return _acceleration_unknown("Insufficient data for trend analysis")

    recent_year_ago, recent_error = _select_year_ago_row(income_statements)
    prior_year_ago, prior_error = _select_year_ago_row(income_statements[1:])
    if recent_year_ago is None or prior_year_ago is None:
        return _acceleration_unknown(recent_error or prior_error or "Year-ago quarter unavailable")

    # Most recent quarter vs its date-matched year-ago quarter
    recent_eps = _extract_eps(income_statements[0])
    recent_year_ago_eps = _extract_eps(recent_year_ago)
    prior_eps = _extract_eps(income_statements[1])
    prior_year_ago_eps = _extract_eps(prior_year_ago)
    if None in (recent_eps, recent_year_ago_eps, prior_eps, prior_year_ago_eps):
        return _acceleration_unknown("EPS data unavailable for trend analysis")
    recent_growth = (
        ((recent_eps - recent_year_ago_eps) / abs(recent_year_ago_eps)) * 100
        if recent_year_ago_eps
        else 0
    )
    prior_growth = (
        ((prior_eps - prior_year_ago_eps) / abs(prior_year_ago_eps)) * 100
        if prior_year_ago_eps
        else 0
    )

    # Determine trend
    if recent_growth > prior_growth + 5:  # 5% threshold for significance
        trend = "accelerating"
        interpretation = (
            f"Earnings accelerating ({recent_growth:.1f}% vs {prior_growth:.1f}% prior quarter)"
        )
    elif recent_growth < prior_growth - 5:
        trend = "decelerating"
        interpretation = f"Earnings decelerating ({recent_growth:.1f}% vs {prior_growth:.1f}% prior quarter) - Warning sign"
    else:
        trend = "stable"
        interpretation = (
            f"Earnings stable ({recent_growth:.1f}% vs {prior_growth:.1f}% prior quarter)"
        )

    return {
        "trend": trend,
        "recent_growth": round(recent_growth, 1),
        "prior_growth": round(prior_growth, 1),
        "interpretation": interpretation,
    }


# Example usage and testing
if __name__ == "__main__":
    print("Testing Earnings Calculator (C Component)...\n")

    # Test case 1: Exceptional growth (should score 100)
    test_data_exceptional = [
        {"date": "2023-06-30", "eps": 2.70, "revenue": 13507000000},  # Q2 2023
        {"date": "2023-03-31", "eps": 1.09, "revenue": 7192000000},
        {"date": "2022-12-31", "eps": 0.88, "revenue": 6051000000},
        {"date": "2022-09-30", "eps": 0.58, "revenue": 5931000000},
        {"date": "2022-06-30", "eps": 0.51, "revenue": 6704000000},  # Q2 2022 (year-ago)
    ]

    result1 = calculate_quarterly_growth(test_data_exceptional)
    print("Test 1: Exceptional Growth (NVDA-like)")
    print(f"  Score: {result1['score']}/100")
    print(f"  EPS Growth: {result1['latest_qtr_eps_growth']}%")
    print(f"  Revenue Growth: {result1['latest_qtr_revenue_growth']}%")
    print(f"  Interpretation: {result1['interpretation']}\n")

    # Test case 2: Meets minimum (should score 60)
    test_data_minimum = [
        {"date": "2023-06-30", "eps": 1.20, "revenue": 10500000000},
        {"date": "2023-03-31", "eps": 1.15, "revenue": 10200000000},
        {"date": "2022-12-31", "eps": 1.10, "revenue": 10000000000},
        {"date": "2022-09-30", "eps": 1.05, "revenue": 9800000000},
        {"date": "2022-06-30", "eps": 1.00, "revenue": 9500000000},  # +20% EPS, +10.5% revenue
    ]

    result2 = calculate_quarterly_growth(test_data_minimum)
    print("Test 2: Meets CANSLIM Minimum")
    print(f"  Score: {result2['score']}/100")
    print(f"  EPS Growth: {result2['latest_qtr_eps_growth']}%")
    print(f"  Revenue Growth: {result2['latest_qtr_revenue_growth']}%")
    print(f"  Interpretation: {result2['interpretation']}\n")

    # Test case 3: Below threshold (should score 40)
    test_data_weak = [
        {"date": "2023-06-30", "eps": 1.12, "revenue": 10200000000},
        {"date": "2023-03-31", "eps": 1.08, "revenue": 10100000000},
        {"date": "2022-12-31", "eps": 1.05, "revenue": 10000000000},
        {"date": "2022-09-30", "eps": 1.02, "revenue": 9900000000},
        {"date": "2022-06-30", "eps": 1.00, "revenue": 9800000000},  # +12% EPS, +4% revenue
    ]

    result3 = calculate_quarterly_growth(test_data_weak)
    print("Test 3: Below Threshold")
    print(f"  Score: {result3['score']}/100")
    print(f"  EPS Growth: {result3['latest_qtr_eps_growth']}%")
    print(f"  Revenue Growth: {result3['latest_qtr_revenue_growth']}%")
    print(f"  Interpretation: {result3['interpretation']}\n")

    # Test case 4: Turnaround (negative to positive EPS)
    test_data_turnaround = [
        {"date": "2023-06-30", "eps": 0.50, "revenue": 10000000000},
        {"date": "2023-03-31", "eps": 0.20, "revenue": 9500000000},
        {"date": "2022-12-31", "eps": -0.10, "revenue": 9000000000},
        {"date": "2022-09-30", "eps": -0.30, "revenue": 8500000000},
        {"date": "2022-06-30", "eps": -0.40, "revenue": 8000000000},  # Turnaround situation
    ]

    result4 = calculate_quarterly_growth(test_data_turnaround)
    print("Test 4: Turnaround (Negative to Positive)")
    print(f"  Score: {result4['score']}/100")
    print(f"  EPS Growth: {result4['latest_qtr_eps_growth']}%")
    print(f"  Revenue Growth: {result4['latest_qtr_revenue_growth']}%")
    print(f"  Interpretation: {result4['interpretation']}\n")

    # Test acceleration detection
    print("Test 5: Acceleration Detection")
    accel = detect_earnings_acceleration(test_data_exceptional)
    print(f"  Trend: {accel['trend']}")
    print(f"  Recent growth: {accel['recent_growth']}%")
    print(f"  Prior growth: {accel['prior_growth']}%")
    print(f"  Interpretation: {accel['interpretation']}")

    print("\n✓ All tests completed")
