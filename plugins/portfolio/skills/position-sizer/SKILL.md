---
name: position-sizer
description: Calculate risk-based position sizes for long stock trades. Use when user asks about position sizing, how many shares to buy, risk per trade, Kelly criterion, ATR-based sizing, fractional-share sizing, or portfolio risk allocation. Supports stop-loss distance calculation, volatility scaling, and sector concentration checks.
---

# Position Sizer

## Overview

Calculate the optimal number of shares to buy for a long stock trade based on risk management principles. Supports three sizing methods:

- **Fixed Fractional**: Risk a specified percentage of account equity per trade
- **ATR-Based**: Use Average True Range to set volatility-adjusted stop distances
- **Kelly Criterion**: Calculate mathematically optimal risk allocation from historical win/loss statistics

In shares mode, the script applies any supplied portfolio caps and defaults to whole shares. Kelly without an entry returns a risk budget only.

## When to Use

- User asks "how many shares should I buy?"
- User wants to calculate position size for a specific trade setup
- User mentions risk per trade, stop-loss sizing, or portfolio allocation
- User asks about Kelly Criterion or ATR-based position sizing
- User has a small account where whole-share rounding would under-deploy a defined risk budget
- User wants to check if a position fits within portfolio concentration limits

## Prerequisites

- No API keys required
- Python 3.9+ with standard library only

## Workflow

### Step 1: Gather Trade Parameters

Supply positive equity in dollars via `--account-size` and choose one method. Pass numeric values directly on the command line. Ask for missing inputs. The CLI has no default risk percentage.

| Method | Required inputs | Interpretation |
|---|---|---|
| Fixed Fractional | `--entry --stop --risk-pct` | Risk percentage is in percentage points, e.g. `1` for 1%. |
| ATR-Based | `--entry --atr --risk-pct` | Use positive ATR and an optional positive `--atr-multiplier` (default 2). |
| Kelly | `--win-rate --avg-win --avg-loss` | Win rate is strictly between 0 and 1. Supply positive win and loss magnitudes in the same units. Add `--entry` for shares and `--stop` for stop-based risk. Omit `--risk-pct`. |

Use finite numbers and positive entry, stop and risk percentage where applicable. A stop must be below entry. For broker-supported fractional trades, pass `--fractional` with optional `--share-precision` (0–8 decimal places, default 4).

If the user provides a stock ticker but not specific prices, use available tools to look up the current price and suggest entry/stop levels based on technical analysis.

### Step 2: Execute Position Sizer Script

Run from the repository root. From an installed skill directory, use `python3 scripts/position_sizer.py` with the same arguments.

```bash
# Fixed Fractional (most common)
python3 skills/position-sizer/scripts/position_sizer.py \
  --account-size 100000 \
  --entry 155 \
  --stop 148.50 \
  --risk-pct 1.0 \
  --output-dir reports/

# Fractional shares for small accounts or high-priced stocks
python3 skills/position-sizer/scripts/position_sizer.py \
  --account-size 1000 \
  --entry 155 \
  --stop 148.50 \
  --risk-pct 1.0 \
  --fractional \
  --share-precision 4 \
  --output-dir reports/

# ATR-Based
python3 skills/position-sizer/scripts/position_sizer.py \
  --account-size 100000 \
  --entry 155 \
  --atr 3.20 \
  --atr-multiplier 2.0 \
  --risk-pct 1.0 \
  --output-dir reports/

# Kelly Criterion (budget mode - no entry)
python3 skills/position-sizer/scripts/position_sizer.py \
  --account-size 100000 \
  --win-rate 0.55 \
  --avg-win 2.5 \
  --avg-loss 1.0 \
  --output-dir reports/

# Kelly Criterion (shares mode - with entry/stop)
python3 skills/position-sizer/scripts/position_sizer.py \
  --account-size 100000 \
  --entry 155 \
  --stop 148.50 \
  --win-rate 0.55 \
  --avg-win 2.5 \
  --avg-loss 1.0 \
  --output-dir reports/
```

### Step 3: Load Methodology Reference

Read `references/sizing_methodologies.md` to provide context on the chosen method, risk guidelines, and portfolio constraint best practices.

### Step 4: Calculate Multiple Scenarios

When comparing scenarios, use only methods for which the required inputs are available.
- Fixed Fractional at 0.5%, 1.0%, and 1.5% risk
- ATR-based at 1.5x, 2.0x, and 3.0x multipliers
- Present a comparison table showing shares, position value, and dollar risk for each

### Step 5: Apply Portfolio Constraints and Determine Final Size

Add constraints for share calculations when the user provides portfolio context. Supply caps and current sector exposure as percentages of equity. Confirm existing exposure before using a sector cap. The CLI assumes zero exposure if omitted and does not look up holdings from `--sector`.

```bash
python3 skills/position-sizer/scripts/position_sizer.py \
  --account-size 100000 \
  --entry 155 \
  --stop 148.50 \
  --risk-pct 1.0 \
  --max-position-pct 10 \
  --max-sector-pct 30 \
  --current-sector-exposure 22 \
  --output-dir reports/
```

Explain which constraint is binding and why it limits the position.

### Step 6: Generate Position Report

For Kelly budget mode, present the Half Kelly percentage and dollar budget. Ask for an entry before sizing shares. In shares mode include the following details.

- Method used and rationale
- Exact share count and position value
- Stop-loss price, dollar risk and percentage of account when available. With Kelly and no stop, state that stop-based risk is unknown.
- Any binding constraints
- Risk management reminders (portfolio heat, loss-cutting discipline)
- Small-account reminders: fractional shares do not remove broker minimums, spread/slippage, commissions/fees, margin limits, borrow availability, or day-trading controls

## Output Format

On exit 0, read the two report paths printed to stdout. `--output-dir` defaults to `reports/` relative to the working directory. Match `position_sizer_YYYY-MM-DD_HHMMSS_<run-id>.json` and `.md` by the entire stem. A zero budget or zero shares is a valid result.

On any nonzero exit, stop and report the stderr diagnostic. Exit 2 indicates usage errors such as missing mode flags or non-finite arguments. Exit 1 covers invalid sizing values and report write failures. Correct the inputs or output location before retrying. Never substitute an earlier run's files.

In ATR mode, the script rounds the derived stop to cents and uses the distance from entry to that reported stop for share sizing and `final_risk_*`. The rounded stop must be positive and below entry. In risk-percentage mode (no Kelly inputs), when both `--stop` and `--atr` are supplied, the ATR-derived stop appears in `parameters.stop_price` and takes precedence over `--stop`. Final risk dollars and percentages in this mode round half-up to two places.

Kelly uses the unrounded Half Kelly fraction for both the dollar budget and share count. With an entry price, the script divides the budget by the entry-to-stop distance or by the entry price if the stop is absent. Kelly ignores ATR inputs. Kelly percentages retain extra precision in the reports, and final risk dollars round half-up to cents.

### JSON Report

See [the v1.0 output schema](references/position-sizer.schema.json) for both modes. Only the active method in `calculations` has a value. If present, `exact_input_decimals` preserves Kelly input digits for replay.

- `budget` returns `recommended_risk_budget` and `recommended_risk_budget_pct` without share or cap fields.
- `shares` returns the final size after caps. Without a stop, both `final_risk_*` fields are null and `risk_note` explains why. A null `binding_constraint` indicates no binding cap was reported.

The first Fixed Fractional command above produces this JSON.

```json
{
  "schema_version": "1.0",
  "mode": "shares",
  "parameters": {
    "entry_price": 155.0,
    "account_size": 100000,
    "stop_price": 148.50,
    "risk_pct": 1.0
  },
  "calculations": {
    "fixed_fractional": {
      "method": "fixed_fractional",
      "shares": 153,
      "risk_per_share": 6.50,
      "dollar_risk": 1000.0,
      "stop_price": 148.50
    },
    "atr_based": null,
    "kelly": null
  },
  "constraints_applied": [],
  "final_recommended_shares": 153,
  "final_position_value": 23715.0,
  "final_risk_dollars": 994.50,
  "final_risk_pct": 0.99,
  "binding_constraint": null
}
```

### Markdown Report

The Markdown report summarizes the parameters and the active method. It shows either the Kelly budget or the final share recommendation, applicable caps and risk details.

## Resources

- `references/sizing_methodologies.md`: Comprehensive guide to Fixed Fractional, ATR-based, and Kelly Criterion methods with examples, comparison table, and risk management principles
- `scripts/position_sizer.py`: Main calculation script (CLI interface)

## Key Principles

1. **Survival first**: Position sizing is about surviving losing streaks, not maximizing winners
2. **The 1% rule**: Confirm the risk percentage with the user before using the 1% example. Never exceed 2% without exceptional reason
3. **Default to whole shares**: Existing workflows remain integer-share by default
4. **Floor, never round up**: Whole-share mode floors to an integer; fractional mode floors to the requested precision so risk and concentration budgets are not exceeded
5. **Strictest constraint wins**: When multiple limits apply, the tightest one determines final size
6. **Half Kelly**: Never use full Kelly in practice; half Kelly captures 75% of growth with far less risk
7. **Portfolio heat**: Total open risk should not exceed 6-8% of account equity
8. **Intraday rules are broker-specific**: FINRA replaced the old pattern-day-trader day-count and $25,000 minimum-equity requirements with intraday margin standards effective 2026-06-04, with broker phase-in allowed through 2027-10-20. Check the broker's current rules before repeated same-day trading in a margin account.
9. **Asymmetry of losses**: A 50% loss requires a 100% gain to recover; size accordingly
