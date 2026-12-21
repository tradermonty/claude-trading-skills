#!/usr/bin/env python3
"""
Pair Trade Spread Analyzer

Analyzes a specific pair's spread behavior and generates trading signals.

Usage:
    uv run --with 'statsmodels>=0.14,<0.15' python \
        skills/pair-trade-screener/scripts/analyze_spread.py \
        --stock-a AAPL --stock-b MSFT

    uv run --with 'statsmodels>=0.14,<0.15' python \
        skills/pair-trade-screener/scripts/analyze_spread.py \
        --stock-a JPM \\
        --stock-b BAC \\
        --lookback-days 365 \\
        --entry-zscore 2.0 \\
        --exit-zscore 0.5

Requirements:
    Python 3.9+ and statsmodels>=0.14,<0.15

Author: Claude Trading Skills
Version: 1.0
"""

import argparse
import math
import os
import sys
import time

import numpy as np
import pandas as pd
from pair_fmp_client import FMPClient
from scipy import stats
from statsmodels_support import (
    MissingDependencyError,
    require_engle_granger,
    require_statsmodels,
)

# =============================================================================
# FMP API Functions
# =============================================================================


def get_api_key(args_api_key):
    """Get API key from args or environment variable"""
    if args_api_key:
        return args_api_key
    api_key = os.environ.get("FMP_API_KEY")
    if not api_key:
        print(
            "ERROR: FMP_API_KEY not found. Set environment variable or use --api-key",
            file=sys.stderr,
        )
        sys.exit(1)
    return api_key


def fetch_historical_prices(symbol, api_key, lookback_days=365, client=None):
    """Fetch historical dividend-adjusted prices for a symbol.

    Pass a shared ``client`` so both legs of the pair keep the daily-limit latch
    and endpoint failure state. The returned Series carries
    ``attrs["price_basis"]``: "dividend_adjusted", "adj_close" or raw "close".
    """
    if client is None:
        client = FMPClient(api_key=api_key)
    data = client.fetch_pair_history(symbol, lookback_days=lookback_days)
    if not data:
        print(f"ERROR: No data found for {symbol}", file=sys.stderr)
        return None

    # Extract historical prices
    historical = data["historical"][:lookback_days]
    historical = historical[::-1]  # Reverse to chronological order

    # Convert to pandas Series
    prices = pd.Series(
        [item.get("adjClose") or item["close"] for item in historical],  # stable shape compat
        index=[pd.to_datetime(item["date"]) for item in historical],
        name=symbol,
    )
    prices.attrs["price_basis"] = data.get("price_basis", "unknown")

    return prices


# =============================================================================
# Statistical Analysis
# =============================================================================


def calculate_hedge_ratio(prices_a, prices_b):
    """Calculate hedge ratio using OLS regression"""
    # Align dates
    common_dates = prices_a.index.intersection(prices_b.index)
    aligned_a = prices_a.loc[common_dates]
    aligned_b = prices_b.loc[common_dates]

    if (
        len(common_dates) < 2
        or aligned_a.nunique() < 2
        or aligned_b.nunique() < 2
        or not np.isfinite(aligned_a.to_numpy()).all()
        or not np.isfinite(aligned_b.to_numpy()).all()
    ):
        raise ValueError("at least two finite observations and non-constant prices are required")

    # Linear regression
    slope, intercept, r_value, p_value, std_err = stats.linregress(aligned_b, aligned_a)

    return {
        "beta": slope,
        "intercept": intercept,
        "r_value": r_value,
        "r_squared": r_value**2,
        "aligned_a": aligned_a,
        "aligned_b": aligned_b,
    }


def test_cointegration(spread):
    """Test for cointegration using the Engle-Granger two-step test.

    The spread is the residual of a regression fitted on the same data, so the
    statistic is compared with Engle-Granger critical values (MacKinnon, two
    variables with a constant) rather than the plain ADF unit-root values.
    """
    engle_granger = require_engle_granger()

    try:
        adf_statistic, p_value, critical_values = engle_granger(spread)
        return {
            "adf_statistic": adf_statistic,
            "p_value": p_value,
            "critical_values": critical_values,
            "is_cointegrated": bool(p_value < 0.05),
        }
    except Exception as e:
        print(f"ERROR: Cointegration test failed: {e}", file=sys.stderr)
        return None


def calculate_half_life(spread):
    """Estimate mean reversion half-life"""
    AutoReg, _ = require_statsmodels()

    try:
        model = AutoReg(spread.dropna(), lags=1)
        result = model.fit()
        phi = result.params.iloc[1]

        if phi >= 1.0 or phi <= 0:
            return None

        half_life = -np.log(2) / np.log(phi)
        return half_life
    except Exception:
        return None


def calculate_zscore_series(spread, window=90):
    """Calculate rolling z-score of spread"""
    rolling_mean = spread.rolling(window).mean()
    rolling_std = spread.rolling(window).std()

    zscore = (spread - rolling_mean) / rolling_std
    return zscore


def calculate_position_sizing(price_a, price_b, beta, portfolio_allocation=10000.0):
    """Size pair legs in share space for spread = Price_A - beta * Price_B.

    Price-level OLS beta has units of shares of B per 1 share of A. To hold
    ``n_B = beta * n_A`` shares within ``portfolio_allocation`` gross notional
    (``n_A * price_a + n_B * price_b == portfolio_allocation``), compute:

        shares_a = portfolio_allocation / (price_a + beta * price_b)
        shares_b = shares_a * beta

    Returns None when beta or any price/allocation input is non-finite or <= 0.
    """
    try:
        pa = float(price_a)
        pb = float(price_b)
        b = float(beta)
        alloc = float(portfolio_allocation)
    except (TypeError, ValueError):
        return None

    if not all(math.isfinite(v) and v > 0 for v in (pa, pb, b, alloc)):
        return None

    unit_notional = pa + b * pb
    if not math.isfinite(unit_notional) or unit_notional <= 0:
        return None

    shares_a = alloc / unit_notional
    shares_b = shares_a * b
    notional_a = shares_a * pa
    notional_b = shares_b * pb
    return {
        "shares_a": shares_a,
        "shares_b": shares_b,
        "notional_a": notional_a,
        "notional_b": notional_b,
        "gross_notional": notional_a + notional_b,
    }


# =============================================================================
# Analysis & Reporting
# =============================================================================


def generate_ascii_chart(zscore, width=60, height=15):
    """Generate ASCII chart of z-score over time"""
    # Filter out NaN values
    valid_z = zscore.dropna()

    if len(valid_z) == 0:
        return "No data available for chart"

    # Determine scale
    max_abs_z = max(abs(valid_z.min()), abs(valid_z.max()), 3.0)

    # Create chart
    lines = []
    title = f"Z-Score History (Last {len(valid_z)} days)"
    lines.append(f"\n{title:^{width}}")
    lines.append("-" * width)

    # Y-axis levels
    levels = np.linspace(max_abs_z, -max_abs_z, height)

    for level in levels:
        if abs(level) < 0.1:
            label = " 0.0 |"
        else:
            label = f"{level:4.1f} |"

        # Sample z-scores for this row
        row = label

        for i in range(width - len(label)):
            idx = int(i / (width - len(label)) * len(valid_z))
            z_value = valid_z.iloc[idx]

            # Determine character
            if abs(z_value - level) < max_abs_z / height:
                if abs(z_value) > 2.0:
                    char = "*"  # Extreme values
                elif abs(z_value) > 1.5:
                    char = "+"  # High values
                else:
                    char = "."  # Normal values
            elif abs(level) < 0.1:
                char = "-"  # Zero line
            elif abs(level - 2.0) < 0.1 or abs(level + 2.0) < 0.1:
                char = "="  # Entry thresholds
            else:
                char = " "

            row += char

        lines.append(row)

    lines.append(" " * (len(label) - 1) + "|" + "-" * (width - len(label)))
    lines.append(" " * len(label) + "Time →")

    return "\n".join(lines)


def print_analysis_report(
    symbol_a,
    symbol_b,
    prices_a,
    prices_b,
    beta_result,
    spread,
    coint_result,
    half_life,
    zscore,
    current_zscore,
    entry_zscore,
    exit_zscore,
):
    """Print comprehensive analysis report"""

    print("\n" + "=" * 70)
    print(f"PAIR TRADE ANALYSIS: {symbol_a} / {symbol_b}")
    print("=" * 70)

    # Basic Statistics
    print("\n[ PAIR STATISTICS ]")
    print(f"  Stock A: {symbol_a}")
    print(f"  Stock B: {symbol_b}")
    print(f"  Data Points: {len(spread)}")
    print(f"  Date Range: {spread.index[0].date()} to {spread.index[-1].date()}")
    print(f"  Correlation: {beta_result['r_value']:.4f}")
    print(f"  R-squared: {beta_result['r_squared']:.4f}")
    print(f"  Hedge Ratio (Beta): {beta_result['beta']:.4f}")

    # Cointegration Results
    print("\n[ ENGLE-GRANGER COINTEGRATION TEST ]")
    print(f"  ADF Statistic: {coint_result['adf_statistic']:.4f}")
    print(f"  P-value: {coint_result['p_value']:.4f}")
    print("  Critical Values:")
    for key, value in coint_result["critical_values"].items():
        print(f"    {key}: {value:.4f}")

    if coint_result["is_cointegrated"]:
        print("  Result: ✅ COINTEGRATED (Engle-Granger p < 0.05)")
        if coint_result["p_value"] < 0.01:
            print("  Strength: ★★★ Very Strong")
        else:
            print("  Strength: ★★ Moderate")
    else:
        print("  Result: ❌ NOT COINTEGRATED (Engle-Granger p ≥ 0.05)")

    # Mean Reversion
    print("\n[ MEAN REVERSION ]")
    if half_life:
        print(f"  Half-Life: {half_life:.1f} days")
        if half_life < 30:
            print("  Speed: Fast (ideal for short-term trading)")
        elif half_life < 60:
            print("  Speed: Moderate (suitable for pair trading)")
        else:
            print("  Speed: Slow (requires patience)")
    else:
        print("  Half-Life: N/A (spread may not be mean-reverting)")

    # Spread Analysis
    print("\n[ SPREAD ANALYSIS ]")
    print(f"  Current Spread: {spread.iloc[-1]:.4f}")
    print(f"  Mean Spread: {spread.mean():.4f}")
    print(f"  Std Dev Spread: {spread.std():.4f}")
    print(f"  Min Spread: {spread.min():.4f} ({spread.idxmin().date()})")
    print(f"  Max Spread: {spread.max():.4f} ({spread.idxmax().date()})")

    # Z-Score
    print("\n[ Z-SCORE ]")
    print(f"  Current Z-Score: {current_zscore:.2f}")
    print(f"  Entry Threshold: ±{entry_zscore:.1f}")
    print(f"  Exit Threshold: ±{exit_zscore:.1f}")

    valid_z = zscore.dropna()
    print(f"  Historical Range: [{valid_z.min():.2f}, {valid_z.max():.2f}]")
    print(
        f"  Times above +{entry_zscore}: {sum(valid_z > entry_zscore)} days ({sum(valid_z > entry_zscore) / len(valid_z) * 100:.1f}%)"
    )
    print(
        f"  Times below -{entry_zscore}: {sum(valid_z < -entry_zscore)} days ({sum(valid_z < -entry_zscore) / len(valid_z) * 100:.1f}%)"
    )

    # Trade Signal
    print("\n[ TRADE SIGNAL ]")
    if not coint_result["is_cointegrated"]:
        print("  Signal: ⚠️ NO TRADE (pair not cointegrated)")
    elif abs(current_zscore) < entry_zscore:
        print(f"  Signal: ⏸ WAIT (|z| < {entry_zscore})")
        print("  Status: Spread within normal range, no trade signal")
    elif current_zscore >= entry_zscore:
        print("  Signal: 🔻 SHORT SPREAD")
        print(f"  Action: Short {symbol_a}, Long {symbol_b}")
        print(
            f"  Rationale: Z-score = {current_zscore:.2f} (>= {entry_zscore}) → {symbol_a} expensive relative to {symbol_b}"
        )
    else:  # current_zscore <= -entry_zscore
        print("  Signal: 🔺 LONG SPREAD")
        print(f"  Action: Long {symbol_a}, Short {symbol_b}")
        print(
            f"  Rationale: Z-score = {current_zscore:.2f} (<= -{entry_zscore}) → {symbol_a} cheap relative to {symbol_b}"
        )

    # Position Sizing (if signal exists)
    if coint_result["is_cointegrated"] and abs(current_zscore) >= entry_zscore:
        print("\n[ POSITION SIZING ]")
        portfolio_allocation = 10000  # Example $10k gross allocation
        print(f"  Example Allocation: ${portfolio_allocation:,}")

        price_a = float(prices_a.iloc[-1])
        price_b = float(prices_b.iloc[-1])
        sizing = calculate_position_sizing(
            price_a, price_b, beta_result["beta"], portfolio_allocation
        )
        if sizing is None:
            print(
                f"  Unavailable: non-positive hedge ratio (beta={beta_result['beta']:.4f}) "
                "or invalid latest prices; cannot construct a long/short hedge."
            )
        elif current_zscore >= entry_zscore:
            # Short A, Long B
            print(
                f"  SHORT {symbol_a}: ${sizing['notional_a']:,.0f} "
                f"({sizing['shares_a']:.2f} shares @ ${price_a:.2f})"
            )
            print(
                f"  LONG {symbol_b}: ${sizing['notional_b']:,.0f} "
                f"({sizing['shares_b']:.2f} shares @ ${price_b:.2f})"
            )
        else:
            # Long A, Short B
            print(
                f"  LONG {symbol_a}: ${sizing['notional_a']:,.0f} "
                f"({sizing['shares_a']:.2f} shares @ ${price_a:.2f})"
            )
            print(
                f"  SHORT {symbol_b}: ${sizing['notional_b']:,.0f} "
                f"({sizing['shares_b']:.2f} shares @ ${price_b:.2f})"
            )

        if sizing is not None:
            print(
                "  Share counts are fractional, shown to 2 decimals; "
                "dollar amounts use the unrounded sizes."
            )
        print("\n  Exit Conditions:")
        print(f"    - Primary: Z-score crosses {exit_zscore} (mean reversion)")
        print("    - Stop Loss: Z-score > ±3.0 (extreme divergence)")
        print("    - Time-based: No reversion after 90 days")

    # ASCII Chart
    if len(zscore.dropna()) > 0:
        print("\n[ Z-SCORE CHART ]")
        print(generate_ascii_chart(zscore))

    print("\n" + "=" * 70)


# =============================================================================
# Main
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Analyze spread behavior for a specific stock pair",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument("--stock-a", type=str, required=True, help="First stock ticker symbol")
    parser.add_argument("--stock-b", type=str, required=True, help="Second stock ticker symbol")
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=365,
        help="Historical data lookback period (default: 365)",
    )
    parser.add_argument(
        "--entry-zscore", type=float, default=2.0, help="Z-score threshold for entry (default: 2.0)"
    )
    parser.add_argument(
        "--exit-zscore", type=float, default=0.0, help="Z-score threshold for exit (default: 0.0)"
    )
    parser.add_argument("--api-key", type=str, help="FMP API key (or set FMP_API_KEY env variable)")

    args = parser.parse_args()

    if args.stock_a.upper() == args.stock_b.upper():
        parser.error("--stock-a and --stock-b must be different symbols")
    if args.lookback_days < 90:
        parser.error("--lookback-days must be at least 90")
    if not math.isfinite(args.entry_zscore) or args.entry_zscore <= 0:
        parser.error("--entry-zscore must be finite and greater than 0")
    if not math.isfinite(args.exit_zscore) or args.exit_zscore < 0:
        parser.error("--exit-zscore must be finite and greater than or equal to 0")
    if args.exit_zscore >= args.entry_zscore:
        parser.error("--exit-zscore must be less than --entry-zscore")

    # Get API key
    api_key = get_api_key(args.api_key)

    # Fetch price data
    print(f"\nFetching price data for {args.stock_a} and {args.stock_b}...")

    client = FMPClient(api_key=api_key)  # shared by both legs
    prices_a = fetch_historical_prices(args.stock_a, api_key, args.lookback_days, client=client)
    if not client.rate_limit_reached:
        time.sleep(0.3)  # Rate limiting
    prices_b = fetch_historical_prices(args.stock_b, api_key, args.lookback_days, client=client)

    if prices_a is None or prices_b is None:
        sys.exit(1)

    basis_a = prices_a.attrs.get("price_basis", "unknown")
    basis_b = prices_b.attrs.get("price_basis", "unknown")
    print(f"Price basis: {args.stock_a}={basis_a}, {args.stock_b}={basis_b}")
    if "close" in (basis_a, basis_b):
        print(
            "WARN: raw close prices (not dividend-adjusted) are in use; "
            "hedge ratio and half-life may be distorted by dividends.",
            file=sys.stderr,
        )
        if basis_a != basis_b:
            print("WARN: mixed price bases between the two legs.", file=sys.stderr)

    # Calculate hedge ratio
    beta_result = calculate_hedge_ratio(prices_a, prices_b)

    # Calculate spread
    spread = beta_result["aligned_a"] - (beta_result["beta"] * beta_result["aligned_b"])

    # Test cointegration
    coint_result = test_cointegration(spread)
    if not coint_result:
        sys.exit(1)

    # Calculate half-life
    half_life = calculate_half_life(spread)

    # Calculate z-score
    zscore = calculate_zscore_series(spread, window=90)
    current_zscore = zscore.iloc[-1] if not pd.isna(zscore.iloc[-1]) else None
    if current_zscore is None or not math.isfinite(current_zscore):
        raise RuntimeError("could not calculate a finite z-score from the available price history")

    # Print report
    print_analysis_report(
        args.stock_a,
        args.stock_b,
        prices_a,
        prices_b,
        beta_result,
        spread,
        coint_result,
        half_life,
        zscore,
        current_zscore,
        args.entry_zscore,
        args.exit_zscore,
    )


def cli():
    """Run the command-line interface without exposing a traceback to users."""
    try:
        main()
    except MissingDependencyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except (RuntimeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())
